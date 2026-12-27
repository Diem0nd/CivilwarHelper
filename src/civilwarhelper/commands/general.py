import asyncio
import logging
import random

import discord
from discord import app_commands

from civilwarhelper.ui.emojis import get_custom_emoji
from civilwarhelper.ui.views.rps import RPSGameView
from civilwarhelper.ui.views.dice import DiceGameView


@app_commands.command(name="핑", description="봇이 정상 작동하는지 확인합니다.")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message("# 퐁! " + get_custom_emoji("APing", "🏓"))


@app_commands.command(name="가위바위보", description="RED / BLUE 두 진영 대표가 가위바위보로 진영이나 선공을 결정합니다.")
async def rps_command(interaction: discord.Interaction):
    view = RPSGameView(host_user=interaction.user)
    await interaction.response.send_message(
        content=view.format_status_message(),
        view=view,
        allowed_mentions=discord.AllowedMentions(users=True),
    )


@app_commands.command(
    name="주사위",
    description="RED와 BLUE 대표가 각각 6주사위를 굴려 주사위 대전을 합니다.",
)
async def dice_command(interaction: discord.Interaction):
    view = DiceGameView(host_user=interaction.user)
    await interaction.response.send_message(
        content=view.format_status_message(),
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
    )
    view.message = await interaction.original_response()


@app_commands.command(name="도움", description="내전 도우미 봇의 전체 명령어 목록과 사용 방법을 안내합니다.")
async def help_command(interaction: discord.Interaction):
    help_text = "\n".join(
        [
            f"# {get_custom_emoji('ACharting', '📘')} 내전 도우미 (CivilwarHelper) 사용 가이드",
            "",
            "### 1️⃣ 기본 사용 순서 (처음이신 분 필독!)",
            "1. **`/등록`**으로 본인의 **롤(LoL)** 또는 **발로란트** 계정(`닉네임#태그`)을 등록합니다.",
            "2. **`/프로필`**에서 선호 포지션이나 체감 티어(권한 보유 시)를 설정합니다.",
            "3. 주최자가 **`/내전생성`**으로 모집 로비를 열면 **[내전 참가]** 버튼을 눌러 합류합니다.",
            "",
            "---",
            "### 👤 프로필 및 계정 관리",
            "- **`/등록`**: 서버 멤버의 LoL 또는 VALORANT 계정을 등록하거나 수정합니다.",
            "- **`/프로필`**: 게임 프로필(실제·체감 티어, 선호 포지션, 내전 전적)을 확인하고 수정합니다.",
            "- **`/롤프로필`**: 등록된 LoL 멤버 프로필을 드롭다운으로 조회합니다.",
            "- **`/발로프로필`**: 등록된 VALORANT 멤버 프로필을 드롭다운으로 조회합니다.",
            "- **`/갱신`**: 게임과 대상 멤버를 지정해 해당 멤버의 최신 프로필 정보를 Riot API에서 불러옵니다.",
            "- **`/등록해제`**: 등록된 게임 프로필을 삭제합니다.",
            "",
            "### 👤 게스트 관리",
            "- **`/게스트생성`**: 서버 외부 인원을 위한 임시 게스트 프로필을 만듭니다. 티어는 `골드2`, `다이아3`처럼 한글로도 입력할 수 있습니다.",
            "- **`/게스트프로필`**: 게스트를 조회하고 티어·포지션을 수정하거나 삭제합니다.",
            "",
            "### ⚔️ 내전 진행 및 관리",
            "- **`/내전생성`**: LoL 또는 VALORANT 내전 모집 로비를 생성합니다.",
            "- **`/내전목록`**: 현재 내전 목록과 참가자 현황을 확인합니다.",
            "- **`/주최자양도`**: 현재 내전의 주최자 권한을 다른 멤버에게 넘깁니다.",
            "- **`/내전종료`**: 진행 중인 내전을 종료합니다. (주최자 또는 서버 관리자)",
            "- **[🔊 팀 통화방 이동]**: 내전 진행창에서 주최자가 누르면, 서버 음성 채널에 접속한 참가자를 현재 팀 배정에 따라 이동시킵니다.",
            "",
            "### 🎮 5인큐 파티 모집 및 관리",
            "- **`/파티생성`**: LoL 또는 발로란트 5인큐 모집창을 엽니다. 희망 시간은 선택 사항입니다.",
            "- **`/파티목록`**: 이 서버의 모집 중·출발한 파티를 확인하고 파티창을 엽니다.",
            "- **`/파티장양도`**: 다른 현재 파티원에게 파티장을 넘깁니다. 예비 인원에게는 넘길 수 없습니다.",
            "- **`/파티종료`**: 모집 중이거나 출발한 파티를 종료합니다. (파티장 또는 서버 관리자)",
            "- **모집·출발**: 최대 5명까지 참가할 수 있고, 5명이 모이지 않아도 출발할 수 있습니다. 생성 후 18시간이 지난 모집은 자동 마감됩니다.",
            "- **출발 후**: 현재 파티원이 아닌 사람은 예비 인원으로 참가할 수 있습니다. 파티장이나 서버 관리자는 포지션 또는 예비 인원을 교체할 수 있습니다.",
            "",
            "### 🎲 미니게임 및 유틸리티",
            "- **`/가위바위보`**: RED·BLUE 대표가 가위바위보로 진영이나 선공을 결정합니다.",
            "- **`/주사위`**: RED·BLUE 대표가 참가하면 각각 1~6을 굴립니다. 높은 쪽이 승리하고, 같은 눈이면 무승부입니다.",
            "- **`/핑`**: 봇의 응답 속도를 확인합니다.",
            "- **`/도움`**: 명령어 안내를 표시합니다.",
            "",
            "### 🛠️ 관리자 전용",
            "- **`/멘션설정`**: 내전과 5인큐 파티가 함께 사용하는 게임별 모집 알림 역할을 지정합니다. 설정하지 않은 게임은 `@everyone`을 사용합니다.",
            "- **`/통화방설정`**: 게임별 RED·BLUE 팀 음성 채널을 지정합니다. `ALL`은 게임별 설정보다 우선합니다.",
            "- **`/통화방초기화`**: 선택한 설정을 지웁니다. `ALL`을 선택하면 공통 설정만 지워 게임별 설정으로 돌아가고, 게임을 생략하면 서버의 모든 통화방 설정을 지웁니다.",
            "- **`/전적초기화`**: 내전 통산 승률 및 밸런스별 전적 기록을 초기화합니다.",
        ]
    )

    await interaction.response.send_message(
        embed=discord.Embed(description=help_text),
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )

def setup(tree: app_commands.CommandTree) -> None:
    tree.add_command(ping)
    tree.add_command(rps_command)
    tree.add_command(dice_command)
    tree.add_command(help_command)