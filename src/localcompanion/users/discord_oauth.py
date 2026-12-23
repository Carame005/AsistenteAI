"""Vinculación de Discord mediante OAuth2 con scope identify."""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from localcompanion.users.secrets import oauth_client_id, oauth_client_secret

logger = logging.getLogger(__name__)

REDIRECT_HOST = "127.0.0.1"
REDIRECT_PORT = 8765
REDIRECT_URI = f"http://{REDIRECT_HOST}:{REDIRECT_PORT}/callback"
AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
TOKEN_URL = "https://discord.com/api/oauth2/token"
USER_URL = "https://discord.com/api/users/@me"


class DiscordLinkError(RuntimeError):
    """No se pudo verificar la cuenta de Discord."""


def prepare_oauth() -> tuple[str, str, str]:
    """Prepara la URL de OAuth2. No abre Discord si falta el client id."""
    client_id = oauth_client_id()
    if not client_id:
        raise DiscordLinkError(
            "Falta el Client ID de la aplicación. Cópialo del portal de Discord, "
            "en OAuth2, y guárdalo en data/discord_client_id.txt."
        )
    if not client_id.isdigit():
        raise DiscordLinkError(
            "El Client ID tiene que ser el número de la aplicación de Discord. "
            "Está en el portal, en OAuth2. El ID de tu cuenta no sirve para abrir la vinculación."
        )
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .decode("ascii")
        .rstrip("=")
    )
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "response_type": "code",
            "scope": "identify",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZE_URL}?{query}", state, verifier


def link_owner_discord() -> str:
    """Abre el navegador, verifica la cuenta y devuelve el Discord User ID."""
    url, state, verifier = prepare_oauth()
    code = _wait_for_code(url, state)
    token = _exchange_code(code, verifier)
    user_id = _fetch_user_id(token)
    logger.info("OAuth2 de Discord completado")
    return user_id


def _wait_for_code(url: str, expected_state: str) -> str:
    result: dict[str, str] = {}
    ready = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_error(404)
                return
            query = parse_qs(parsed.query)
            result["code"] = (query.get("code") or [""])[0]
            result["state"] = (query.get("state") or [""])[0]
            result["error"] = (query.get("error") or [""])[0]
            body = b"Ya puedes volver a LocalCompanion."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            ready.set()

        def log_message(self, _format: str, *_args: object) -> None:
            return

    try:
        server = HTTPServer((REDIRECT_HOST, REDIRECT_PORT), Handler)
    except OSError as exc:
        raise DiscordLinkError(
            "No se pudo abrir el puerto local 8765 para recibir la respuesta de Discord."
        ) from exc
    thread = threading.Thread(target=server.serve_forever, name="discord-oauth", daemon=True)
    thread.start()
    try:
        webbrowser.open(url)
        if not ready.wait(180):
            raise DiscordLinkError("Discord no devolvió la autorización a tiempo")
    finally:
        server.shutdown()
        thread.join(timeout=2)
    if result.get("error"):
        raise DiscordLinkError("Discord rechazó la vinculación")
    if result.get("state") != expected_state:
        raise DiscordLinkError("La respuesta de Discord no coincide con esta vinculación")
    code = result.get("code", "")
    if not code:
        raise DiscordLinkError("Discord no devolvió un código de autorización")
    return code


def _exchange_code(code: str, verifier: str) -> str:
    data = {
        "client_id": oauth_client_id(),
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "code_verifier": verifier,
    }
    secret = oauth_client_secret()
    if secret:
        data["client_secret"] = secret
    try:
        response = httpx.post(TOKEN_URL, data=data, timeout=20)
    except httpx.HTTPError as exc:
        raise DiscordLinkError("No se pudo hablar con Discord") from exc
    if response.status_code >= 400:
        raise DiscordLinkError("Discord no aceptó el código de autorización")
    try:
        payload = response.json()
        token = str(payload.get("access_token", "")).strip() if isinstance(payload, dict) else ""
    except ValueError as exc:
        raise DiscordLinkError("Discord no devolvió un token de acceso") from exc
    if not token:
        raise DiscordLinkError("Discord no devolvió un token de acceso")
    return token


def _fetch_user_id(token: str) -> str:
    try:
        response = httpx.get(
            USER_URL,
            headers={"Authorization": f"Bearer {token}"},
            timeout=20,
        )
    except httpx.HTTPError as exc:
        raise DiscordLinkError("No se pudo leer la identidad de Discord") from exc
    if response.status_code >= 400:
        raise DiscordLinkError("Discord no confirmó la identidad")
    try:
        payload = response.json()
        user_id = str(payload.get("id", "")).strip() if isinstance(payload, dict) else ""
    except ValueError as exc:
        raise DiscordLinkError("Discord no devolvió un identificador válido") from exc
    if not user_id.isdigit():
        raise DiscordLinkError("Discord no devolvió un identificador válido")
    return user_id
