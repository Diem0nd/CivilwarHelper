import logging
from typing import TYPE_CHECKING, cast

import discord

from civilwarhelper import db as database
from civilwarhelper.db.voicechannels import (
    get_effective_inhouse_voice_channels,
    reset_inhouse_voice_channels,
    set_inhouse_voice_channels,
)

if TYPE_CHECKING:
    from civilwarhelper.ui.views.team_manage import InhouseTeamManageView


class VoiceChannelAdminView(discord.ui.View):
    def __init__(self, guild_id: int, requester_id: int):
        super().__init__(timeout=180)
        self.guild_id = guild_id
        self.requester_id = requester_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.guild_id != self.guild_id
            or interaction.user.id != self.requester_id
            or not interaction.permissions.manage_guild
        ):
            await interaction.response.send_message(
                "이 명령어를 실행한 서버 관리자만 변경할 수 있습니다.",
                ephemeral=True,
            )
            return False
        return True


class VoiceChannelSettingsView(VoiceChannelAdminView):
    def __init__(self, guild_id: int, requester_id: int, game: str, game_label: str):
        super().__init__(guild_id, requester_id)
        self.game = game
        self.game_label = game_label
        self.red_channel_id: int | None = None
        self.blue_channel_id: int | None = None

    def format_status_message(self) -> str:
        red = f"<#{self.red_channel_id}>" if self.red_channel_id else "선택 안 함"
        blue = f"<#{self.blue_channel_id}>" if self.blue_channel_id else "선택 안 함"
        return (
            f"🔊 **{self.game_label} 팀 통화방 설정**\n"
            f"🟥 RED: {red}\n"
            f"🟦 BLUE: {blue}\n\n"
            "두 채널을 선택한 뒤 **저장**을 눌러주세요."
        )

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.voice],
        placeholder="🟥 RED 통화방 선택",
        row=0,
    )
    async def select_red(
        self, interaction: discord.Interaction, select: discord.ui.ChannelSelect
    ) -> None:
        self.red_channel_id = select.values[0].id
        await interaction.response.edit_message(content=self.format_status_message())

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.voice],
        placeholder="🟦 BLUE 통화방 선택",
        row=1,
    )
    async def select_blue(
        self, interaction: discord.Interaction, select: discord.ui.ChannelSelect
    ) -> None:
        self.blue_channel_id = select.values[0].id
        await interaction.response.edit_message(content=self.format_status_message())

    @discord.ui.button(label="저장", style=discord.ButtonStyle.success, row=2)
    async def save(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self.is_finished():
            await interaction.response.send_message("이미 종료된 설정창입니다.", ephemeral=True)
            return

        guild = interaction.guild
        red = guild.get_channel(self.red_channel_id) if guild and self.red_channel_id else None
        blue = guild.get_channel(self.blue_channel_id) if guild and self.blue_channel_id else None

        if not isinstance(red, discord.VoiceChannel) or not isinstance(blue, discord.VoiceChannel):
            await interaction.response.send_message(
                "RED와 BLUE의 유효한 음성 채널을 각각 선택해 주세요.",
                ephemeral=True,
            )
            return

        if red.id == blue.id:
            await interaction.response.send_message(
                "RED와 BLUE는 서로 다른 통화방을 선택해야 합니다.",
                ephemeral=True,
            )
            return

        set_inhouse_voice_channels(self.guild_id, self.game, red.id, blue.id)
        self.stop()
        await interaction.response.edit_message(
            content=(
                f"✅ **{self.game_label}** 팀 통화방을 저장했습니다.\n"
                f"🟥 RED: {red.mention}\n"
                f"🟦 BLUE: {blue.mention}"
            ),
            view=None,
        )


class VoiceChannelResetView(VoiceChannelAdminView):
    def __init__(self, guild_id: int, requester_id: int, game: str | None):
        super().__init__(guild_id, requester_id)
        self.game = game

    @discord.ui.button(label="초기화 확인", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        if self.is_finished():
            await interaction.response.send_message("이미 종료된 확인창입니다.", ephemeral=True)
            return

        reset_inhouse_voice_channels(self.guild_id, self.game)
        self.stop()

        if self.game is None:
            content = "✅ 이 서버의 모든 내전 통화방 설정을 초기화했습니다."
        elif self.game == "all":
            content = "✅ `ALL` 공통 설정을 초기화했습니다. 이제 저장된 게임별 설정을 사용합니다."
        else:
            content = "✅ 선택한 게임의 통화방 설정을 초기화했습니다. `ALL` 설정은 변경하지 않았습니다."

        await interaction.response.edit_message(content=content, view=None)

# 같은 내전의 이동 작업이 동시에 두 번 실행되지 않도록 합니다.
_active_voice_moves: set[tuple[int, int]] = set()


class MoveTeamVoiceChannelsButton(discord.ui.Button):
    def __init__(self, session_id: int):
        super().__init__(
            label="🔊 팀 통화방 이동",
            style=discord.ButtonStyle.primary,
            row=0,
            custom_id=f"inhouse-match:{session_id}:voice-move",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = cast("InhouseTeamManageView", self.view)
        guild = interaction.guild
        if guild is None or guild.id != view.guild_id:
            await interaction.response.send_message(
                "이 내전이 열려 있는 서버에서만 사용할 수 있습니다.",
                ephemeral=True,
            )
            return

        # 여러 명을 이동시키는 동안 상호작용이 만료되지 않도록 먼저 응답합니다.
        await interaction.response.defer(ephemeral=True, thinking=True)

        session = database.get_inhouse_session_by_id(guild.id, view.session_id)
        if (
            not session
            or session.get("status") not in ("open", "recruiting")
            or not session.get("match_started")
        ):
            await interaction.edit_original_response(
                content="진행 중인 내전에서만 팀 통화방으로 이동할 수 있습니다."
            )
            return

        # 화면을 만들 당시의 주최자가 아니라 DB의 현재 주최자를 확인합니다.
        if interaction.user.id != session["organizer_user_id"]:
            await interaction.edit_original_response(
                content="이 내전의 주최자만 팀 통화방 이동을 실행할 수 있습니다."
            )
            return

        key = (guild.id, view.session_id)
        if key in _active_voice_moves:
            await interaction.edit_original_response(
                content="이 내전의 팀 통화방 이동이 이미 진행 중입니다."
            )
            return

        _active_voice_moves.add(key)
        try:
            content = await self._move_members(guild, session)
            await interaction.edit_original_response(
                content=content,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        finally:
            _active_voice_moves.discard(key)

    async def _move_members(self, guild: discord.Guild, session: dict) -> str:
        settings = get_effective_inhouse_voice_channels(guild.id, session["game"])
        if settings is None:
            return "설정된 팀 통화방이 없습니다. 서버 관리자에게 `/통화방설정`을 요청해 주세요."

        scope, red_channel_id, blue_channel_id = settings
        scope_label = {
            "all": "ALL",
            "lol": "League of Legends",
            "valorant": "VALORANT",
        }.get(scope, scope)

        red_channel = guild.get_channel(red_channel_id)
        blue_channel = guild.get_channel(blue_channel_id)

        if not isinstance(red_channel, discord.VoiceChannel) or not isinstance(
            blue_channel, discord.VoiceChannel
        ):
            return (
                f"**{scope_label}** 설정의 RED 또는 BLUE 통화방을 찾을 수 없습니다.\n"
                "`/통화방설정`에서 채널을 다시 지정해 주세요."
            )

        bot_member = guild.me
        if bot_member is not None:
            blocked_channels = [
                channel.mention
                for channel in (red_channel, blue_channel)
                if not channel.permissions_for(bot_member).connect
            ]
            if blocked_channels:
                return (
                    "봇에 다음 목적지 채널의 **연결** 권한이 없어 이동을 시작하지 않았습니다: "
                    + ", ".join(blocked_channels)
                )

        participants = database.get_inhouse_participants_with_profiles(
            guild.id, session["session_id"]
        )
        destinations = {"RED": red_channel, "BLUE": blue_channel}

        moved = 0
        already_there = 0
        not_connected = 0
        guests = 0
        unassigned = 0
        not_in_server = 0
        failures: list[str] = []

        for p in participants:
            raw_uid = p.get("discord_user_id", p.get("user_id"))
            if raw_uid is None:
                unassigned += 1
                continue

            uid = int(raw_uid)
            if uid <= 0 or p.get("riot_tagline") == "GUEST":
                guests += 1
                continue

            side = str(p.get("team_side") or p.get("assigned_team") or "").upper()
            destination = destinations.get(side)
            if destination is None:
                unassigned += 1
                continue

            member = guild.get_member(uid)
            if member is None:
                # 멤버 캐시에 없다고 해서 음성 미접속자로 간주하지 않습니다.
                try:
                    member = await guild.fetch_member(uid)
                except discord.NotFound:
                    not_in_server += 1
                    continue
                except discord.HTTPException as error:
                    failures.append(f"<@{uid}> — 서버 멤버 조회 실패")
                    logging.warning("통화방 이동 멤버 조회 실패 (uid=%s): %s", uid, error)
                    continue

            voice = member.voice
            if voice is None or voice.channel is None:
                not_connected += 1
                continue

            if voice.channel.id == destination.id:
                already_there += 1
                continue

            try:
                await member.move_to(destination, reason="CivilwarHelper 내전 팀 통화방 이동")
            except discord.Forbidden as error:
                failures.append(f"<@{uid}> — 이동 권한 부족")
                logging.warning("통화방 이동 권한 부족 (uid=%s): %s", uid, error)
            except discord.HTTPException as error:
                failures.append(f"<@{uid}> — 이동 요청 실패")
                logging.warning("통화방 이동 실패 (uid=%s): %s", uid, error)
            else:
                moved += 1

        lines = [
            f"🔊 **팀 통화방 이동 결과** · 적용 설정: **{scope_label}**",
            f"🟥 RED: {red_channel.mention} | 🟦 BLUE: {blue_channel.mention}",
            f"**이동 {moved}명** · 이미 목적지 {already_there}명 · 음성 미접속 {not_connected}명",
            f"게스트 제외 {guests}명 · 배정 또는 ID 없음 {unassigned}명 · 서버에 없음 {not_in_server}명",
        ]
        if failures:
            lines.append(f"**실패 {len(failures)}명**")
            lines.extend(f"- {failure}" for failure in failures)

        return "\n".join(lines)