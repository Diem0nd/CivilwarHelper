import discord

from civilwarhelper import db as database
from civilwarhelper.config.positions import LOL_COMBINED_POSITION_LABELS, LOL_STANDARD_POSITIONS, VAL_COMBINED_POSITION_LABELS, VAL_STANDARD_POSITIONS
from civilwarhelper.services.balance import assign_teams_with_balance
from civilwarhelper.ui.formatting.board import format_matchmaking_embed
from civilwarhelper.ui.formatting.inhouse import format_inhouse_session_detail
from civilwarhelper.ui.formatting.profile import _format_short_position
from civilwarhelper.ui.emojis import get_custom_emoji, get_position_button_emoji

class OrganizerUserSearchSelect(discord.ui.UserSelect):
    """[4번 기능] 서버원을 실시간 검색하여 내전에 추가 (미등록 유저는 자동으로 뉴비 고정 추가)"""

    def __init__(self, remaining_slots: int, custom_id: str | None = None):
        is_disabled = remaining_slots <= 0
        super().__init__(
            placeholder=(
                "🔍 [주최자 전용] 서버원 검색해서 추가 (미등록 유저는 뉴비로 추가)"
                if not is_disabled
                else "🔍 [주최자 전용] 모집 인원이 가득 찼습니다 (10/10)"
            ),
            min_values=1,
            max_values=min(10, max(1, remaining_slots)),
            disabled=is_disabled,
            row=2,
            custom_id=custom_id,
        )

    async def callback(self, interaction: discord.Interaction):
        view: InhouseRecruitmentView = self.view  # type: ignore
        await interaction.response.defer()

        session = database.get_inhouse_session_by_id(view.guild_id, view.session_id)
        if not session:
            await interaction.followup.send("이미 종료된 내전입니다.", ephemeral=True)
            return

        if interaction.user.id != session["organizer_user_id"]:
            await interaction.followup.send("주최자만 다른 서버원을 직접 추가할 수 있습니다.", ephemeral=True)
            return

        added_registered: list[str] = []
        added_newbies: list[str] = []
        failed_msgs: list[str] = []

        for user in self.values:
            if user.bot:
                failed_msgs.append(f"{user.display_name}: 봇은 내전에 추가할 수 없습니다.")
                continue

            display_name = user.display_name if isinstance(user, discord.Member) else user.name
            prof = database.get_user_profile(view.guild_id, user.id, view.game)
            ok, msg = database.add_inhouse_participant(
                guild_id=view.guild_id,
                session_id=view.session_id,
                discord_user_id=user.id,
                allow_newbie=True,
                discord_nickname=display_name,
            )
            if ok:
                if prof is None:
                    added_newbies.append(display_name)
                else:
                    added_registered.append(display_name)
            else:
                failed_msgs.append(f"{display_name}: {msg}")

        await view.refresh_lobby_message(interaction)

        result_lines: list[str] = []
        if added_registered:
            result_lines.append(f"✅ **등록 멤버 추가**: {', '.join(added_registered)}")
        if added_newbies:
            result_lines.append(f"🌱 **미등록 멤버(뉴비 고정) 추가**: {', '.join(added_newbies)}")
        if failed_msgs:
            result_lines.append("⚠️ " + " / ".join(failed_msgs))

        await interaction.followup.send(
            "\n".join(result_lines) if result_lines else "추가된 인원이 없습니다.",
            ephemeral=True,
        )

class OrganizerAddRegisteredSelect(discord.ui.Select):
    def __init__(
        self,
        unjoined_profiles: list[dict],
        remaining_slots: int,
        custom_id: str | None = None,
        game: str = "lol",
    ):
        options: list[discord.SelectOption] = []
        for prof in unjoined_profiles[:25]:
            uid = prof["discord_user_id"]
            nick = prof.get("discord_nickname") or str(uid)
            is_guest = int(uid) < 0 or prof.get("riot_tagline") == "GUEST"
            riot_id = "👤 게스트" if is_guest else f"{prof.get('riot_game_name', 'Unknown')}#{prof.get('riot_tagline', '0000')}"

            if game == "lol":
                tier = prof.get("custom_tier") or prof.get("solo_tier") or prof.get("flex_tier") or "UNRANKED"
                pos = prof.get("main_position") or "미정"
                desc_text = f"{riot_id} | {tier} | {pos}"[:100]
            else:
                tier = prof.get("custom_tier") or prof.get("competitive_tier") or "UNRANKED"
                desc_text = f"{riot_id} | {tier}"[:100]

            prefix = "👤" if is_guest else "➕"
            options.append(
                discord.SelectOption(
                    label=f"{prefix} {nick}"[:100],
                    description=desc_text,
                    value=str(uid),
                )
            )


        if not options or remaining_slots <= 0:
            options = [discord.SelectOption(label="추가 가능한 미참가 등록 서버원이 없습니다", value="none")]
            super().__init__(
                placeholder="➕ [주최자 전용] 추가 가능한 미참가 서버원이 없습니다",
                min_values=1,
                max_values=1,
                options=options,
                disabled=True,
                row=3,
                custom_id=custom_id,
            )
        else:
            super().__init__(
                placeholder=f"➕ [주최자 전용] 등록된 서버원 직접 참가시키기 ({len(options)}명 대기 중)",
                min_values=1,
                max_values=min(len(options), max(1, remaining_slots)),
                options=options,
                disabled=False,
                row=3,
                custom_id=custom_id,
            )

    async def callback(self, interaction: discord.Interaction):
        view: InhouseRecruitmentView = self.view  # type: ignore
        await interaction.response.defer()

        session = database.get_inhouse_session_by_id(view.guild_id, view.session_id)
        if not session:
            await interaction.followup.send("이미 종료된 내전입니다.", ephemeral=True)
            return

        if interaction.user.id != session["organizer_user_id"]:
            await interaction.followup.send("주최자만 다른 서버원을 직접 추가할 수 있습니다.", ephemeral=True)
            return

        added_count = 0
        for val in self.values:
            if val == "none":
                continue
            ok, _ = database.add_inhouse_participant(view.guild_id, view.session_id, int(val))
            if ok:
                added_count += 1

        await view.refresh_lobby_message(interaction)
        await interaction.followup.send(f"✅ 선택한 서버원 {added_count}명을 내전 명단에 추가했습니다.", ephemeral=True)

class RecruitmentKickParticipantSelect(discord.ui.Select):
    def __init__(self, participants: list[dict], custom_id: str | None = None):
        options: list[discord.SelectOption] = []
        for idx, p in enumerate(participants[:25], start=1):
            uid = p["discord_user_id"]
            name = p.get("discord_nickname") or p.get("riot_game_name") or str(uid)
            riot_tag = p.get("riot_tagline") or ""
            riot_str = f"{p.get('riot_game_name', '')}#{riot_tag}" if riot_tag else "미등록"
            primary_pos = _format_short_position(p.get("preferred_position") or p.get("main_position"), "lol")

            options.append(
                discord.SelectOption(
                    label=f"{idx}. {name} ({primary_pos})"[:100],
                    description=f"Riot: {riot_str}"[:100],
                    value=str(uid),
                )
            )

        disabled = len(options) == 0
        if disabled:
            options.append(discord.SelectOption(label="현재 참가자가 없습니다", value="none"))

        super().__init__(
            placeholder="🚫 [주최자 전용] 내전에서 제외할 참가자 선택...",
            min_values=1,
            max_values=1,
            options=options,
            disabled=disabled,
            row=4,
            custom_id=custom_id,
        )

    async def callback(self, interaction: discord.Interaction):
        view: InhouseRecruitmentView = self.view  # type: ignore
        await interaction.response.defer()

        session = database.get_inhouse_session_by_id(view.guild_id, view.session_id)
        if session is None:
            await interaction.followup.send("이미 종료된 내전입니다.", ephemeral=True)
            return

        is_organizer = interaction.user.id == session["organizer_user_id"]
        is_admin = isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.manage_guild
        if not (is_organizer or is_admin):
            await interaction.followup.send("내전 주최자 또는 서버 관리자만 인원을 제외할 수 있습니다.", ephemeral=True)
            return

        if self.values[0] == "none":
            return

        target_user_id = int(self.values[0])
        success, message = database.remove_inhouse_participant(view.guild_id, view.session_id, target_user_id)
        if not success:
            await interaction.followup.send(message, ephemeral=True)
            return

        await view.refresh_lobby_message(interaction)
        await interaction.followup.send(f"{get_custom_emoji('ACharting', '✅')} <@{target_user_id}> 님을 내전 참가자 목록에서 제외했습니다.", ephemeral=True)


class RecruitmentTeamGroupSelect(discord.ui.Select):
    def __init__(
        self,
        participants: list[dict],
        team_groups: list[list[int]],
        custom_id: str | None = None,
        recruitment_view: "InhouseRecruitmentView | None" = None,
        lobby_message: discord.Message | None = None,
    ):
        self.recruitment_view = recruitment_view
        self.lobby_message = lobby_message
        options: list[discord.SelectOption] = []

        if team_groups:
            options.append(
                discord.SelectOption(
                    label="🔄 모든 같은 팀 묶기 예약 초기화",
                    description="현재 설정된 같은 팀 묶기 예약을 모두 해제합니다.",
                    value="CLEAR_GROUPS",
                )
            )

        user_group_label: dict[int, str] = {}
        for g_idx, g in enumerate(team_groups):
            g_letter = chr(ord("A") + g_idx)
            for uid in g:
                user_group_label[int(uid)] = f"[그룹 {g_letter}] "

        for idx, p in enumerate(participants[:24], start=1):
            uid = int(p["discord_user_id"])
            name = p.get("discord_nickname") or p.get("riot_game_name") or str(uid)
            primary_pos = _format_short_position(p.get("preferred_position") or p.get("main_position"), "lol")
            g_prefix = user_group_label.get(uid, "")

            options.append(
                discord.SelectOption(
                    label=f"{idx}. {g_prefix}{name} ({primary_pos})"[:100],
                    description="2명 이상 함께 선택하면 같은 팀으로 묶입니다.",
                    value=str(uid),
                )
            )

        disabled = len(participants) < 2 and not team_groups
        if not options:
            options.append(discord.SelectOption(label="참가자가 2명 이상일 때 묶기가 가능합니다", value="none"))

        super().__init__(
            placeholder="🤝 [주최자 전용] 같은 팀으로 묶을 참가자 2~5명 선택 (또는 초기화)...",
            min_values=1,
            max_values=min(5, len(options)) if not disabled else 1,
            options=options,
            disabled=disabled,
            row=0,
            custom_id=custom_id or discord.utils.MISSING,
        )

    async def callback(self, interaction: discord.Interaction):
        r_view = self.recruitment_view
        if r_view is None:
            return

        await interaction.response.defer(ephemeral=True)

        session = database.get_inhouse_session_by_id(r_view.guild_id, r_view.session_id)
        if session is None:
            await interaction.followup.send("이미 종료된 내전입니다.", ephemeral=True)
            return

        if interaction.user.id != session["organizer_user_id"]:
            await interaction.followup.send("같은 팀 묶기 예약은 **내전 주최자**만 설정할 수 있습니다.", ephemeral=True)
            return

        if "CLEAR_GROUPS" in self.values:
            database.clear_session_team_groups(r_view.guild_id, r_view.session_id)
            await self._refresh_main_lobby(r_view)
            await interaction.followup.send("🔄 모든 같은 팀 묶기 예약을 초기화했습니다.", ephemeral=True)
            return

        selected_uids = [int(v) for v in self.values if v != "none"]
        if len(selected_uids) < 2:
            await interaction.followup.send(
                f"{get_custom_emoji('ALose', '⚠️')} 같은 팀으로 묶으려면 드롭다운에서 **한 번에 2명 이상(최대 5명)**을 함께 체크해 주세요!",
                ephemeral=True,
            )
            return

        ok, msg, _ = database.add_or_update_session_team_group(r_view.guild_id, r_view.session_id, selected_uids)
        if not ok:
            await interaction.followup.send(f"❌ {msg}", ephemeral=True)
            return

        await self._refresh_main_lobby(r_view)
        mentions = ", ".join(f"<@{u}>" if u > 0 else f"게스트({abs(u)})" for u in selected_uids)
        await interaction.followup.send(f"🤝 {mentions} 님을 같은 팀으로 예약했습니다!", ephemeral=True)

    async def _refresh_main_lobby(self, r_view: "InhouseRecruitmentView"):
        session = database.get_inhouse_session_by_id(r_view.guild_id, r_view.session_id)
        if session and self.lobby_message is not None:
            r_view.session = session
            participants = database.get_inhouse_participants_with_profiles(r_view.guild_id, r_view.session_id)
            r_view.participant_count = len(participants)
            r_view.rebuild_components()
            text = format_inhouse_session_detail(session, participants)
            try:
                await self.lobby_message.edit(
                    content=text,
                    view=r_view,
                    allowed_mentions=discord.AllowedMentions(users=True),
                )
            except discord.HTTPException:
                pass


class TeamGroupPopupView(discord.ui.View):
    def __init__(
        self,
        recruitment_view: "InhouseRecruitmentView",
        participants: list[dict],
        team_groups: list[list[int]],
        lobby_message: discord.Message | None,
    ):
        super().__init__(timeout=180)
        self.recruitment_view = recruitment_view
        self.add_item(
            RecruitmentTeamGroupSelect(
                participants=participants,
                team_groups=team_groups,
                recruitment_view=recruitment_view,
                lobby_message=lobby_message,
            )
        )

class SelfPositionCombinedSelect(discord.ui.Select):
    def __init__(self, game: str, custom_id: str | None = None):
        pos_list = LOL_COMBINED_POSITION_LABELS if game == "lol" else VAL_COMBINED_POSITION_LABELS

        options = [
            discord.SelectOption(
                label=f"주 포지션: {lbl}",
                value=f"MAIN:{val}",
                emoji=get_position_button_emoji(game, val),
            )
            for val, lbl in pos_list
        ]
        options += [
            discord.SelectOption(
                label=f"부 포지션: {lbl}",
                value=f"SUB:{val}",
                emoji=get_position_button_emoji(game, val),
            )
            for val, lbl in pos_list
        ]
        options.append(discord.SelectOption(label="부 포지션: 선택안함 (초기화)", value="SUB:NONE"))

        super().__init__(
            placeholder="🎯 내 주 포지션 / 부 포지션 설정 (주+부 동시 선택 가능)...",
            min_values=1,
            max_values=2,
            options=options,
            row=1,
            custom_id=custom_id,
        )

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        view: InhouseRecruitmentView = self.view  # type: ignore

        chosen_mains = [v.split(":", 1)[1] for v in self.values if v.startswith("MAIN:")]
        chosen_subs = [v.split(":", 1)[1] for v in self.values if v.startswith("SUB:")]

        if len(chosen_mains) > 1 or len(chosen_subs) > 1:
            await interaction.followup.send("⚠️ 주 포지션 1개와 부 포지션 1개씩만 선택해 주세요.", ephemeral=True)
            return

        if chosen_mains:
            success, msg = database.update_inhouse_participant_position(
                view.guild_id, view.session_id, interaction.user.id, chosen_mains[0]
            )
            if not success:
                await interaction.followup.send(msg, ephemeral=True)
                return

        if chosen_subs:
            sub_val = None if chosen_subs[0] == "NONE" else chosen_subs[0]
            success, msg = database.update_inhouse_participant_sub_position(
                view.guild_id, view.session_id, interaction.user.id, sub_val
            )
            if not success:
                await interaction.followup.send(msg, ephemeral=True)
                return

        await view.refresh_lobby_message(interaction)

class NewbieJoinConfirmView(discord.ui.View):
    """프로필 미등록 유저가 내전 참가를 눌렀을 때 안내문과 함께 표시되는 뉴비 참가 확인 View"""

    def __init__(self, recruitment_view: "InhouseRecruitmentView", lobby_message: discord.Message | None):
        super().__init__(timeout=180)
        self.recruitment_view = recruitment_view
        self.lobby_message = lobby_message

    @discord.ui.button(label="🌱 뉴비(임시)로 참가하기", style=discord.ButtonStyle.success)
    async def confirm_newbie_join(self, interaction: discord.Interaction, button: discord.ui.Button):
        display_name = interaction.user.display_name if isinstance(interaction.user, discord.Member) else interaction.user.name
        success, message = database.add_inhouse_participant(
            guild_id=self.recruitment_view.guild_id,
            session_id=self.recruitment_view.session_id,
            discord_user_id=interaction.user.id,
            allow_newbie=True,
            discord_nickname=display_name,
        )
        if not success:
            await interaction.response.edit_message(content=f"❌ {message}", view=None)
            self.stop()
            return

        await interaction.response.edit_message(
            content="🌱 **뉴비(임시 역할)**로 내전에 참가되었습니다! (티어: `UNRANKED` / 포지션: `미정`)",
            view=None,
        )
        self.stop()

        # 원본 모집창 메시지 새로고침
        session = database.get_inhouse_session_by_id(self.recruitment_view.guild_id, self.recruitment_view.session_id)
        if session and self.lobby_message is not None:
            self.recruitment_view.session = session
            participants = database.get_inhouse_participants_with_profiles(
                self.recruitment_view.guild_id, self.recruitment_view.session_id
            )
            self.recruitment_view.participant_count = len(participants)
            self.recruitment_view.rebuild_components()
            text = format_inhouse_session_detail(session, participants)
            try:
                await self.lobby_message.edit(
                    content=text,
                    view=self.recruitment_view,
                    allowed_mentions=discord.AllowedMentions(users=True),
                )
            except discord.HTTPException:
                pass

    @discord.ui.button(label="취소", style=discord.ButtonStyle.secondary)
    async def cancel_newbie_join(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="내전 참가를 취소했습니다.", view=None)
        self.stop()

class InhouseRecruitmentView(discord.ui.View):
    def __init__(self, guild_id: int, session: dict, participant_count: int = 0):
        super().__init__(timeout=None)
        self.guild_id = guild_id
        self.session = session
        self.session_id = session["session_id"]
        self.game = session["game"]
        self.participant_count = participant_count
        self.rebuild_components()

    def rebuild_components(self):
        self.clear_items()
        is_full = self.participant_count >= 10
        sid = self.session_id
        remaining = max(0, 10 - self.participant_count)

        join_btn = discord.ui.Button(
            label="🎮 내전 참가" if not is_full else "🔒 모집 마감 (10/10)",
            style=discord.ButtonStyle.success if not is_full else discord.ButtonStyle.secondary,
            disabled=is_full,
            row=0,
            custom_id=f"inhouse:{sid}:join",
        )
        join_btn.callback = self.join_callback
        self.add_item(join_btn)

        leave_btn = discord.ui.Button(
            label="🚪 참가 취소",
            style=discord.ButtonStyle.danger,
            row=0,
            custom_id=f"inhouse:{sid}:leave",
        )
        leave_btn.callback = self.leave_callback
        self.add_item(leave_btn)

        group_btn = discord.ui.Button(
            label="🤝 같은 팀 묶기",
            style=discord.ButtonStyle.secondary,
            row=0,
            custom_id=f"inhouse:{sid}:group_btn",
        )
        group_btn.callback = self.open_team_group_callback
        self.add_item(group_btn)

        manage_btn = discord.ui.Button(
            label="⚙️ 모집 관리",
            style=discord.ButtonStyle.secondary,
            row=0,
            custom_id=f"inhouse:{sid}:manage",
        )
        manage_btn.callback = self.open_recruitment_manage_callback
        self.add_item(manage_btn)

        # row 1: 포지션 선택 (LoL 전용)
        if self.game == "lol":
            self.add_item(SelfPositionCombinedSelect(self.game, custom_id=f"inhouse:{sid}:position"))

        # row 2: [4번 기능] 서버원 실시간 검색 추가 (미등록 유저는 자동으로 뉴비 고정)
        self.add_item(
            OrganizerUserSearchSelect(
                remaining_slots=remaining,
                custom_id=f"inhouse:{sid}:user_search_add",
            )
        )

        # row 3: 등록된 서버원 / 👤 게스트 목록에서 추가
        unjoined = (
            database.get_unjoined_registered_profiles(self.guild_id, sid, self.game)
            if not is_full
            else []
        )
        self.add_item(
            OrganizerAddRegisteredSelect(
                unjoined_profiles=unjoined,
                remaining_slots=remaining,
                custom_id=f"inhouse:{sid}:add",
                game=self.game,
            )
        )

        # row 4: 참가자 제외
        current_participants = database.get_inhouse_participants_with_profiles(self.guild_id, sid)
        self.add_item(RecruitmentKickParticipantSelect(participants=current_participants, custom_id=f"inhouse:{sid}:kick"))

    async def open_team_group_callback(self, interaction: discord.Interaction):
        session = database.get_inhouse_session_by_id(self.guild_id, self.session_id)
        if session is None:
            await interaction.response.send_message("이미 종료된 내전입니다.", ephemeral=True)
            return

        if interaction.user.id != session["organizer_user_id"]:
            await interaction.response.send_message("같은 팀 묶기 예약은 **내전 주최자**만 설정할 수 있습니다.", ephemeral=True)
            return

        current_participants = database.get_inhouse_participants_with_profiles(self.guild_id, self.session_id)
        team_groups = database.get_session_team_groups(self.guild_id, self.session_id)
        if len(current_participants) < 2 and not team_groups:
            await interaction.response.send_message("참가자가 2명 이상일 때 같은 팀 묶기가 가능합니다.", ephemeral=True)
            return

        popup_view = TeamGroupPopupView(
            recruitment_view=self,
            participants=current_participants,
            team_groups=team_groups,
            lobby_message=interaction.message,
        )
        await interaction.response.send_message(
            "🤝 **같은 팀으로 묶을 참가자(2~5명)를 아래 드롭다운에서 함께 선택해 주세요:**",
            view=popup_view,
            ephemeral=True,
        )

    async def refresh_lobby_message(self, interaction: discord.Interaction):
        session = database.get_inhouse_session_by_id(self.guild_id, self.session_id)
        if session is None:
            closed_text = format_inhouse_session_detail(self.session, [], is_closed=True, closed_reason="모집 종료")
            if interaction.message is not None:
                await interaction.message.edit(content=closed_text, view=None)
            else:
                await interaction.edit_original_response(content=closed_text, view=None)
            return

        self.session = session
        participants = database.get_inhouse_participants_with_profiles(self.guild_id, self.session_id)
        self.participant_count = len(participants)
        self.rebuild_components()

        text = format_inhouse_session_detail(session, participants)
        mentions = discord.AllowedMentions(users=True)
        if interaction.message is not None:
            await interaction.message.edit(content=text, view=self, allowed_mentions=mentions)
        else:
            await interaction.edit_original_response(content=text, view=self, allowed_mentions=mentions)

    async def join_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        success, message = database.add_inhouse_participant(self.guild_id, self.session_id, interaction.user.id)
        if not success:
            if message == "NEED_NEWBIE_CONFIRM":
                game_label = "League of Legends" if self.game == "lol" else "VALORANT"
                guide_text = (
                    f"⚠️ **아직 {game_label} 프로필이 등록되지 않은 상태입니다.**\n\n"
                    "지금 바로 **뉴비(임시 역할)**로 내전에 참여하시겠습니까?\n"
                    "• **적용 랭크:** `UNRANKED` (언랭)\n"
                    "• **초기 포지션:** `미정` (참가 후 모집창에서 포지션 변경 가능)\n"
                    "• **안내사항:** 뉴비 참가는 일시적인 역할이므로 내전을 진행하더라도 **`/프로필`에 내전 전적(승패 기록)이 남지 않습니다.**\n"
                    "*(정식 프로필과 전적 기록을 원하시면 `/등록` 명령어를 먼저 이용해 주세요!)*"
                )
                confirm_view = NewbieJoinConfirmView(recruitment_view=self, lobby_message=interaction.message)
                await interaction.followup.send(guide_text, view=confirm_view, ephemeral=True)
                return

            await interaction.followup.send(message, ephemeral=True)
            return
        await self.refresh_lobby_message(interaction)

    async def leave_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        success, message = database.remove_inhouse_participant(self.guild_id, self.session_id, interaction.user.id)
        if not success:
            await interaction.followup.send(message, ephemeral=True)
            return
        await self.refresh_lobby_message(interaction)

    async def cancel_recruitment_callback(
        self,
        interaction: discord.Interaction,
        *,
        lobby_message: discord.Message,
    ):
        await interaction.response.defer()

        session = database.get_inhouse_session_by_id(self.guild_id, self.session_id)
        if not session or session.get("status") != "open" or session.get("match_started"):
            await interaction.followup.send(
                "현재 모집 중인 내전이 아닙니다.", ephemeral=True
            )
            return

        if not self._can_manage_recruitment(interaction, session):
            await interaction.followup.send(
                "내전 주최자 또는 서버 관리자만 사용할 수 있습니다.", ephemeral=True
            )
            return

        participants = database.get_inhouse_participants_with_profiles(
            self.guild_id, self.session_id
        )
        database.delete_inhouse_session(self.guild_id, self.session_id)

        closed_text = format_inhouse_session_detail(
            session=session,
            participants=participants,
            is_closed=True,
            closed_reason="모집 취소 및 종료",
        )

        await lobby_message.edit(
            content=closed_text,
            embed=None,
            view=None,
            allowed_mentions=discord.AllowedMentions(users=True),
        )

        await interaction.edit_original_response(
            content="모집을 취소했습니다.",
            view=None,
        )

    def _can_manage_recruitment(
        self, interaction: discord.Interaction, session: dict
    ) -> bool:
        return (
            interaction.user.id == session["organizer_user_id"]
            or (
                isinstance(interaction.user, discord.Member)
                and interaction.user.guild_permissions.manage_guild
            )
        )

    async def open_recruitment_manage_callback(
        self, interaction: discord.Interaction
    ) -> None:
        session = database.get_inhouse_session_by_id(self.guild_id, self.session_id)
        if not session or session.get("status") != "open" or session.get("match_started"):
            await interaction.response.send_message(
                "현재 모집 중인 내전이 아닙니다.", ephemeral=True
            )
            return

        if not self._can_manage_recruitment(interaction, session):
            await interaction.response.send_message(
                "내전 주최자 또는 서버 관리자만 사용할 수 있습니다.", ephemeral=True
            )
            return

        # 지금 누른 버튼이 붙어 있는 원래 공개 모집 메시지입니다.
        lobby_message = interaction.message
        if lobby_message is None:
            await interaction.response.send_message(
                "공개 모집 메시지를 찾을 수 없습니다.", ephemeral=True
            )
            return

        manage_view = discord.ui.View(timeout=300)
        start_button = discord.ui.Button(
            label="🚀 내전 시작", style=discord.ButtonStyle.success
        )
        cancel_button = discord.ui.Button(
            label="🛑 모집 취소", style=discord.ButtonStyle.danger
        )

        async def start_from_panel(button_interaction: discord.Interaction) -> None:
            await self.start_callback(button_interaction, lobby_message=lobby_message)

        async def cancel_from_panel(button_interaction: discord.Interaction) -> None:
            await self.cancel_recruitment_callback(
                button_interaction, lobby_message=lobby_message
            )

        start_button.callback = start_from_panel
        cancel_button.callback = cancel_from_panel
        manage_view.add_item(start_button)
        manage_view.add_item(cancel_button)

        recruitment_view = self

        class AdjustRecruitmentTimeModal(discord.ui.Modal):
            def __init__(self, current_time: str | None):
                super().__init__(title="내전 희망 시간 조정")
                self.preferred_time = discord.ui.TextInput(
                    label="희망 시간 (선택)",
                    placeholder="빈칸으로 제출하면 모이면 바로 출발",
                    default=current_time,
                    required=False,
                    max_length=50,
                )
                self.add_item(self.preferred_time)

            async def on_submit(self, modal_interaction: discord.Interaction) -> None:
                await modal_interaction.response.defer(ephemeral=True, thinking=True)

                guild_id = recruitment_view.guild_id
                session_id = recruitment_view.session_id
                current = database.get_inhouse_session_by_id(guild_id, session_id)

                if not current or current.get("status") != "open" or current.get("match_started"):
                    await modal_interaction.edit_original_response(
                        content="현재 모집 중인 내전이 아닙니다."
                    )
                    return

                if not recruitment_view._can_manage_recruitment(modal_interaction, current):
                    await modal_interaction.edit_original_response(
                        content="내전 주최자 또는 서버 관리자만 사용할 수 있습니다."
                    )
                    return

                new_time = self.preferred_time.value.strip() or None
                if not database.update_inhouse_preferred_start_time(
                    guild_id, session_id, new_time
                ):
                    await modal_interaction.edit_original_response(
                        content="현재 모집 중인 내전이 아니어서 시간을 변경하지 못했습니다."
                    )
                    return

                current["preferred_start_time"] = new_time
                participants = database.get_inhouse_participants_with_profiles(
                    guild_id, session_id
                )

                try:
                    await lobby_message.edit(
                        content=format_inhouse_session_detail(current, participants),
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                except discord.HTTPException:
                    await modal_interaction.edit_original_response(
                        content="시간은 저장했지만 공개 모집 메시지를 갱신하지 못했습니다."
                    )
                    return

                await modal_interaction.edit_original_response(
                    content="희망 시간을 변경했습니다."
                )

        async def open_time_modal(button_interaction: discord.Interaction) -> None:
            current = database.get_inhouse_session_by_id(self.guild_id, self.session_id)

            if not current or current.get("status") != "open" or current.get("match_started"):
                await button_interaction.response.send_message(
                    "현재 모집 중인 내전이 아닙니다.", ephemeral=True
                )
                return

            if not self._can_manage_recruitment(button_interaction, current):
                await button_interaction.response.send_message(
                    "내전 주최자 또는 서버 관리자만 사용할 수 있습니다.",
                    ephemeral=True,
                )
                return

            await button_interaction.response.send_modal(
                AdjustRecruitmentTimeModal(current.get("preferred_start_time"))
            )

        time_button = discord.ui.Button(
            label="🕒 시간 조정",
            style=discord.ButtonStyle.secondary,
        )
        time_button.callback = open_time_modal
        manage_view.add_item(time_button)


        await interaction.response.send_message(
            f"**civilwar #{session['civilwar_number']} 모집 관리**",
            view=manage_view,
            ephemeral=True,
        )

    async def start_callback(
        self,
        interaction: discord.Interaction,
        *,
        lobby_message: discord.Message,
    ):
        await interaction.response.defer()

        session = database.get_inhouse_session_by_id(self.guild_id, self.session_id)
        if not session or session.get("status") != "open" or session.get("match_started"):
            await interaction.followup.send(
                "현재 모집 중인 내전이 아닙니다.", ephemeral=True
            )
            return

        if not self._can_manage_recruitment(interaction, session):
            await interaction.followup.send(
                "내전 주최자 또는 서버 관리자만 사용할 수 있습니다.", ephemeral=True
            )
            return

        participants = database.get_inhouse_participants_with_profiles(self.guild_id, self.session_id)
        if len(participants) != 10:
            await interaction.followup.send(
                f"참가자가 10명이어야 시작할 수 있습니다. (현재 {len(participants)}/10)",
                ephemeral=True,
            )
            return

        positions = LOL_STANDARD_POSITIONS if session["game"] == "lol" else VAL_STANDARD_POSITIONS
        balance_settings = database.get_session_balance_settings(self.guild_id, self.session_id, positions)

        occupied_slots: set[tuple[str, str]] = set()
        assigned_members = []
        unassigned_members = []

        for p in participants:
            team = p.get("assigned_team")
            pos = p.get("assigned_position")
            if team in ("RED", "BLUE") and pos in positions and (team, pos) not in occupied_slots:
                occupied_slots.add((team, pos))
                assigned_members.append(p)
            else:
                unassigned_members.append(p)

        # 기존 배정 인원이 7명 이상 남아있으면 빈 슬롯만 채움
        if len(assigned_members) >= 7:
            all_slots = [(team, pos) for team in ("RED", "BLUE") for pos in positions]
            empty_slots = [slot for slot in all_slots if slot not in occupied_slots]

            if unassigned_members and empty_slots:
                assignments = [
                    {
                        "discord_user_id": p.get("discord_user_id", p.get("user_id")),
                        "user_id": p.get("discord_user_id", p.get("user_id")),
                        "assigned_team": p["assigned_team"],
                        "assigned_position": p["assigned_position"],
                    }
                    for p in assigned_members
                ]

                remaining_slots = list(empty_slots)
                remaining_members = list(unassigned_members)

                for p in list(remaining_members):
                    desired_raw = p.get("desired_position") or p.get("main_position") or ""
                    desired_list = [x.strip() for x in str(desired_raw).split(",") if x.strip()]
                    matched_slot = None
                    for want_pos in desired_list:
                        matched_slot = next((s for s in remaining_slots if s[1].lower() == want_pos.lower()), None)
                        if matched_slot:
                            break

                    if matched_slot:
                        uid = p.get("discord_user_id", p.get("user_id"))
                        assignments.append(
                            {
                                "discord_user_id": uid,
                                "user_id": uid,
                                "assigned_team": matched_slot[0],
                                "assigned_position": matched_slot[1],
                            }
                        )
                        remaining_slots.remove(matched_slot)
                        remaining_members.remove(p)

                for p, slot in zip(remaining_members, remaining_slots):
                    uid = p.get("discord_user_id", p.get("user_id"))
                    assignments.append(
                        {
                            "discord_user_id": uid,
                            "user_id": uid,
                            "assigned_team": slot[0],
                            "assigned_position": slot[1],
                        }
                    )

                database.save_team_assignments(self.guild_id, self.session_id, assignments)
        else:
            team_groups = database.get_session_team_groups(self.guild_id, self.session_id)
            assignments = assign_teams_with_balance(
                participants=participants,
                game=session["game"],
                balance_settings=balance_settings,
                team_groups=team_groups,
            )
            database.save_team_assignments(self.guild_id, self.session_id, assignments)

        database.set_inhouse_match_started(self.guild_id, self.session_id, True)
        updated_participants = database.get_inhouse_participants_with_profiles(self.guild_id, self.session_id)

        await lobby_message.edit(
            content=None,
            embed=format_matchmaking_embed(session, updated_participants, balance_settings),
            view=InhouseTeamManageView(
                self.guild_id, session, updated_participants, balance_settings
            ),
            allowed_mentions=discord.AllowedMentions(users=True),
        )

        await interaction.edit_original_response(
            content="내전을 시작했습니다.",
            view=None,
        )

# 순환참조 방지용 하단 import
from civilwarhelper.ui.views.team_manage import InhouseTeamManageView  # noqa: E402