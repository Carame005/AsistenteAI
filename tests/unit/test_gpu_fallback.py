"""Cambio del modelo a CPU cuando un juego ocupa la GPU."""

from __future__ import annotations

from pathlib import Path

from localcompanion.ai.gpu_fallback import CPU_LAYERS, GPU_LAYERS, FallbackPolicy, game_is_open
from localcompanion.perception.window_info import WindowInfo


def test_policy_ignores_busy_gpu_without_a_game() -> None:
    policy = FallbackPolicy(hold_seconds=8)
    assert policy.desired_layers(now=0, util=100, game_open=False, on_cpu=False, busy=False) is None
    assert (
        policy.desired_layers(now=20, util=100, game_open=False, on_cpu=False, busy=False) is None
    )


def test_policy_moves_to_cpu_after_hold() -> None:
    policy = FallbackPolicy(hold_seconds=8)
    assert policy.desired_layers(now=0, util=100, game_open=True, on_cpu=False, busy=False) is None
    assert policy.desired_layers(now=7, util=100, game_open=True, on_cpu=False, busy=False) is None
    assert (
        policy.desired_layers(now=8, util=100, game_open=True, on_cpu=False, busy=False)
        == CPU_LAYERS
    )


def test_policy_waits_until_the_turn_is_idle() -> None:
    policy = FallbackPolicy(hold_seconds=8)
    policy.desired_layers(now=0, util=100, game_open=True, on_cpu=False, busy=False)
    assert policy.desired_layers(now=9, util=100, game_open=True, on_cpu=False, busy=True) is None
    assert policy.desired_layers(now=10, util=100, game_open=True, on_cpu=False, busy=False) is None
    assert (
        policy.desired_layers(now=18, util=100, game_open=True, on_cpu=False, busy=False)
        == CPU_LAYERS
    )


def test_policy_returns_to_gpu_when_usage_stays_low() -> None:
    policy = FallbackPolicy(hold_seconds=8)
    assert policy.desired_layers(now=0, util=12, game_open=False, on_cpu=True, busy=False) is None
    assert (
        policy.desired_layers(now=8, util=12, game_open=False, on_cpu=True, busy=False)
        == GPU_LAYERS
    )


def test_policy_stays_on_cpu_while_the_game_keeps_the_gpu_busy() -> None:
    policy = FallbackPolicy(hold_seconds=8)
    assert policy.desired_layers(now=0, util=100, game_open=True, on_cpu=True, busy=False) is None
    assert policy.desired_layers(now=20, util=100, game_open=True, on_cpu=True, busy=False) is None


def test_comments_wait_while_gpu_is_saturated() -> None:
    policy = FallbackPolicy()
    assert policy.comments_deferred(util=100, on_cpu=False, switching=False)
    assert not policy.comments_deferred(util=100, on_cpu=True, switching=False)
    assert policy.comments_deferred(util=10, on_cpu=False, switching=True)
    assert not policy.comments_deferred(util=20, on_cpu=False, switching=False)


def test_fullscreen_window_counts_as_an_open_game(tmp_path: Path) -> None:
    window = WindowInfo(
        title="Petit Planet",
        executable=r"C:\Games\PetitPlanet.exe",
        pid=29892,
        rect=(0, 0, 2560, 1440),
    )
    assert game_is_open(
        tmp_path,
        windows=[window],
        monitor_rect=(0, 0, 2560, 1440),
    )
    editor = WindowInfo(
        title="Editor",
        executable=r"C:\Tools\code.exe",
        pid=10,
        rect=(0, 0, 2560, 1440),
    )
    assert not game_is_open(
        tmp_path,
        windows=[editor],
        monitor_rect=(0, 0, 2560, 1440),
    )
