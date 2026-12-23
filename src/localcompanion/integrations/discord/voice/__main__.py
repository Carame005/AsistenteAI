"""CLI de la prueba de recepción. No transcribe ni responde."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from localcompanion.integrations.discord.voice.consent import ConsentRequired
from localcompanion.integrations.discord.voice.secrets import read_bot_token
from localcompanion.integrations.discord.voice.session import run_probe


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prueba aislada de recepción de audio en un canal de voz de Discord."
    )
    parser.add_argument("--channel-id", type=int, required=True, help="ID del canal de voz")
    parser.add_argument("--seconds", type=float, default=20.0, help="Segundos de escucha")
    parser.add_argument(
        "--consent",
        action="store_true",
        help="Confirma que los participantes aceptaron que se procese su audio",
    )
    parser.add_argument(
        "--reconnect",
        action="store_true",
        help="Tras la primera escucha, desconecta y vuelve a entrar",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("discord.ext.voice_recv").setLevel(logging.INFO)
    args = build_parser().parse_args(argv)
    try:
        result = asyncio.run(
            run_probe(
                token=read_bot_token(),
                channel_id=args.channel_id,
                seconds=args.seconds,
                consent=args.consent,
                reconnect=args.reconnect,
            )
        )
    except ConsentRequired as exc:
        print(exc)
        return 2
    except Exception as exc:
        print(f"La prueba no terminó: {type(exc).__name__}: {exc}")
        return 1

    print(f"entro={result.joined}")
    print(f"escucho={result.listening}")
    print(f"dave_listo={result.dave_ready}")
    print(f"reconecto={result.reconnected}")
    print(f"desconectado={result.disconnected}")
    for line in result.ledger.summary_lines():
        print(line)
    if not result.ledger.speakers:
        print("No llegó audio identificado. La recepción en vivo sigue sin validarse.")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
