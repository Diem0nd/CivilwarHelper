import os
import subprocess
import sys
from pathlib import Path

from civilwarhelper.app import bot

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_COMMANDS = [
    "핑", "등록", "롤프로필", "발로프로필", "갱신", "도움",
    "게스트생성", "게스트프로필",
    "통화방설정", "통화방초기화", "멘션설정",
    "내전생성", "등록해제", "주최자양도",
    "파티생성", "파티장양도", "파티종료", "파티목록",
    "내전목록", "내전종료",
    "프로필", "전적초기화", "가위바위보", "주사위",
]


def test_all_slash_commands_are_registered():
    actual_commands = sorted(command.name for command in bot.tree.get_commands())
    assert actual_commands == sorted(EXPECTED_COMMANDS)


def test_error_handler_is_installed():
    assert bot.tree.on_error.__name__ == "on_app_command_error"


def test_app_imports_without_token_or_network():
    env = {k: v for k, v in os.environ.items() if k != "DISCORD_TOKEN"}
    env["DISCORD_TOKEN"] = ""
    result = subprocess.run(
        [sys.executable, "-c", "import civilwarhelper.app"],
        cwd=ROOT,
        env={**env, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr