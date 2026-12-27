import asyncio
from weakref import WeakValueDictionary

import discord

from civilwarhelper.db import parties
from civilwarhelper.ui.emojis import get_position_button_emoji
from civilwarhelper.ui.formatting.party import (
    format_party_recruitment,
    format_started_party,
)

_party_update_locks: WeakValueDictionary[tuple[int, int], asyncio.Lock] = (
    WeakValueDictionary()
)


def get_party_update_lock(guild_id: int, party_id: int) -> asyncio.Lock:
    key = (guild_id, party_id)
    lock = _party_update_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _party_update_locks[key] = lock
    return lock

class PartyRecruitmentView(discord.ui.View):
    def __init__(
        self,
        party: dict,
        *,
        guild: discord.Guild | None = None,
        update_lock: asyncio.Lock | None = None,
    ):
        super().__init__(timeout=None)
        self.party = party
        self._update_lock = (
            update_lock
            if update_lock is not None
            else get_party_update_lock(party["guild_id"], party["party_id"])
        )

        guild_id = party["guild_id"]
        party_id = party["party_id"]
        candidates = parties.get_registered_party_candidates(guild_id, party_id)

        # Discord 드롭다운은 선택지를 최대 25개까지 표시합니다.
        visible = candidates[:24] if len(candidates) > 25 else candidates
        registered_options = [
            discord.SelectOption(
                label=(candidate["discord_nickname"] or "이름 없음")[:100],
                value=str(candidate["discord_user_id"]),
            )
            for candidate in visible
        ]
        if len(candidates) > 25:
            registered_options.append(
                discord.SelectOption(label="더 보기", value="more")
            )

        self.add_registered_member.disabled = not registered_options
        self.add_registered_member.options = registered_options or [
            discord.SelectOption(label="등록된 추가 후보가 없습니다", value="unavailable")
        ]

        members = parties.get_party_members(guild_id, party_id)
        remove_options = [
            _party_member_option(guild, member["discord_user_id"])
            for member in members
            if member["member_type"] == "active"
            and member["discord_user_id"] != party["leader_user_id"]
        ]
        self.remove_party_member.disabled = not remove_options
        self.remove_party_member.options = remove_options or [
            discord.SelectOption(label="제외할 파티원이 없습니다", value="unavailable")
        ]

    def _roster_leader_error(self, interaction: discord.Interaction) -> str | None:
        guild_id = interaction.guild_id
        if guild_id is None or guild_id != self.party["guild_id"]:
            return "이 서버의 파티가 아닙니다."

        party = parties.get_party(guild_id, self.party["party_id"])
        if party is None or party["status"] != "recruiting":
            return "현재 모집 중인 파티가 아닙니다."
        if interaction.user.id != party["leader_user_id"]:
            return "현재 파티장만 이 메뉴를 사용할 수 있습니다."
        return None


    @discord.ui.button(
        label="파티 참가",
        style=discord.ButtonStyle.success,
        custom_id="party:recruitment:join",
    )
    async def join_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._change_membership(interaction, join=True)

    @discord.ui.button(
        label="참가 취소",
        style=discord.ButtonStyle.secondary,
        custom_id="party:recruitment:leave",
    )
    async def leave_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._change_membership(interaction, join=False)

    @discord.ui.button(
        label="⚙️ 모집 관리",
        style=discord.ButtonStyle.primary,
        custom_id="party:recruitment:manage",
    )
    async def manage_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        lobby_message = interaction.message
        guild_id = interaction.guild_id
        if lobby_message is None or guild_id is None or guild_id != self.party["guild_id"]:
            await interaction.response.send_message(
                "이 파티의 모집 글에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        party = parties.get_party(guild_id, self.party["party_id"])
        error = _party_management_error(interaction, party)
        if error is not None:
            await interaction.response.send_message(error, ephemeral=True)
            return

        await interaction.response.send_message(
            f"**파티 #{party['party_number']} 모집 관리**",
            view=PartyRecruitmentManageView(self, lobby_message),
            ephemeral=True,
        )

    @discord.ui.select(
        placeholder="주 / 부 포지션 설정",
        custom_id="party:recruitment:position",
        row=1,
        options=[
            discord.SelectOption(label="주 포지션 설정", value="main"),
            discord.SelectOption(label="부 포지션 설정", value="sub"),
        ],
    )
    async def choose_position_slot(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        guild_id = interaction.guild_id
        lobby_message = interaction.message
        if guild_id != self.party["guild_id"] or lobby_message is None:
            await interaction.response.send_message(
                "이 파티의 모집 글에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        party_id = self.party["party_id"]
        party = parties.get_party(guild_id, party_id)
        if party is None or party["status"] != "recruiting":
            await interaction.response.send_message(
                "현재 모집 중인 파티가 아닙니다.", ephemeral=True
            )
            return

        members = parties.get_party_members(guild_id, party_id)
        if not any(
            member["discord_user_id"] == interaction.user.id
            and member["member_type"] == "active"
            for member in members
        ):
            await interaction.response.send_message(
                "먼저 파티에 참가해 주세요.", ephemeral=True
            )
            return

        slot = select.values[0]
        label = "주 포지션" if slot == "main" else "부 포지션"
        await interaction.response.send_message(
            f"설정할 **{label}**을 선택하세요.",
            view=PartyPositionChoiceView(
                self, lobby_message, interaction.user.id, party["game"], slot
            ),
            ephemeral=True,
        )

    @discord.ui.select(
        placeholder="[파티장 전용] 등록된 서버원 추가",
        custom_id="party:recruitment:add_registered_member",
        row=3,
    )
    async def add_registered_member(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        guild_id = interaction.guild_id
        lobby_message = interaction.message
        if guild_id != self.party["guild_id"] or lobby_message is None:
            await interaction.response.send_message(
                "이 파티의 모집 글에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        party_id = self.party["party_id"]
        error = self._roster_leader_error(interaction)

        if error is not None:
            await interaction.response.send_message(error, ephemeral=True)
            return

        selected = select.values[0]
        if selected == "more":
            # 앞에서 바로 고를 수 있는 24명을 제외한 나머지만 보여줍니다.
            candidates = parties.get_registered_party_candidates(guild_id, party_id)[24:]
            if not candidates:
                await interaction.response.send_message(
                    "추가로 표시할 등록 후보가 없습니다.", ephemeral=True
                )
                return

            view = PartyRegisteredMemberView(
                self, lobby_message, interaction.user.id, candidates
            )
            await interaction.response.send_message(
                view.prompt(), view=view, ephemeral=True
            )
            return

        if not selected.isdecimal():
            await interaction.response.send_message(
                "추가할 서버원을 선택해 주세요.", ephemeral=True
            )
            return

        await self._change_membership(
            interaction,
            join=True,
            target_user_id=int(selected),
            registered_only=True,
        )

    @discord.ui.select(
        placeholder="[파티장 전용] 파티에서 제외할 파티원",
        custom_id="party:recruitment:remove_member",
        row=4,
    )
    async def remove_party_member(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        selected = select.values[0]
        if not selected.isdecimal():
            await interaction.response.send_message(
                "제외할 파티원을 선택해 주세요.", ephemeral=True
            )
            return

        await self._change_membership(
            interaction, join=False, target_user_id=int(selected)
        )

    async def _change_membership(
        self,
        interaction: discord.Interaction,
        *,
        join: bool,
        target_user_id: int | None = None,
        registered_only: bool = False,
    ) -> None:
        guild_id = interaction.guild_id
        lobby_message = interaction.message
        if guild_id is None or lobby_message is None or guild_id != self.party["guild_id"]:
            await interaction.response.send_message(
                "이 파티의 모집 글에서만 사용할 수 있습니다.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        if target_user_id is not None:
            error = self._roster_leader_error(interaction)
            if error is not None:
                await interaction.response.send_message(error, ephemeral=True)
                return

        if registered_only:
            guild = interaction.guild
            if guild is None or target_user_id is None:
                await interaction.edit_original_response(
                    content="추가할 서버원을 확인하지 못했습니다."
                )
                return

            # 프로필은 남아 있지만 서버를 떠난 사람은 추가하지 않습니다.
            try:
                await guild.fetch_member(target_user_id)
            except discord.NotFound:
                await interaction.edit_original_response(
                    content="이 사용자는 현재 서버에 없어서 추가할 수 없습니다."
                )
                return
            except discord.HTTPException:
                await interaction.edit_original_response(
                    content="서버원 정보를 확인하지 못했습니다. 잠시 후 다시 시도해 주세요."
                )
                return

        async with self._update_lock:
            success, notice = parties.change_party_membership(
                guild_id,
                self.party["party_id"],
                interaction.user.id if target_user_id is None else target_user_id,
                join=join,
                actor_id=interaction.user.id if target_user_id is not None else None,
                is_admin=False,
                registered_only=registered_only,
            )
            if success:
                if target_user_id is not None:
                    notice = (
                        "선택한 서버원을 파티에 추가했습니다."
                        if join
                        else "선택한 파티원을 제외했습니다."
                    )

                try:
                    await self._refresh_recruitment_roster(lobby_message)
                except discord.HTTPException:
                    notice += "\n명단 변경은 저장됐지만 공개 모집 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice)

    async def _refresh_recruitment_roster(
        self, lobby_message: discord.Message
    ) -> None:
        # 호출하는 쪽에서 이미 같은 파티의 잠금을 잡고 있습니다.
        guild_id = self.party["guild_id"]
        party_id = self.party["party_id"]
        party = parties.get_party(guild_id, party_id)
        if party is None or party["status"] != "recruiting":
            return

        members = parties.get_party_members(guild_id, party_id)
        await lobby_message.edit(
            content=format_party_recruitment(party, members),
            view=PartyRecruitmentView(
                party,
                guild=lobby_message.guild,
                update_lock=self._update_lock,
            ),
            allowed_mentions=discord.AllowedMentions.none(),
        )

def _party_management_error(
    interaction: discord.Interaction, party: dict | None
) -> str | None:
    if party is None or party["status"] != "recruiting":
        return "현재 모집 중인 파티가 아닙니다."
    if interaction.guild_id != party["guild_id"]:
        return "이 서버의 파티가 아닙니다."
    if interaction.user.id != party["leader_user_id"] and not interaction.permissions.manage_guild:
        return "파티장 또는 서버 관리자만 모집을 관리할 수 있습니다."
    return None


class PartyRecruitmentManageView(discord.ui.View):
    def __init__(
        self,
        recruitment_view: PartyRecruitmentView,
        lobby_message: discord.Message,
    ) -> None:
        super().__init__(timeout=300)
        self.recruitment_view = recruitment_view
        self.lobby_message = lobby_message

    @discord.ui.button(label="파티 출발", style=discord.ButtonStyle.success)
    async def start_party(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._finish_recruitment(interaction, start=True)

    @discord.ui.button(label="모집 취소", style=discord.ButtonStyle.danger)
    async def cancel_recruitment(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._finish_recruitment(interaction, start=False)

    async def _finish_recruitment(
        self, interaction: discord.Interaction, *, start: bool
    ) -> None:
        source = self.recruitment_view.party
        guild_id = source["guild_id"]
        party_id = source["party_id"]

        if interaction.guild_id != guild_id:
            await interaction.response.send_message(
                "이 서버의 파티가 아닙니다.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        # 참가나 시간 조정이 공개 글을 수정하는 중이면 끝날 때까지 기다립니다.
        async with self.recruitment_view._update_lock:
            current_party = parties.get_party(guild_id, party_id)
            error = _party_management_error(interaction, current_party)

            if error is not None:
                notice = error
            else:
                party = parties.finish_party_recruitment(
                    guild_id,
                    party_id,
                    interaction.user.id,
                    start=start,
                    is_admin=interaction.permissions.manage_guild,
                )
                if party is None:
                    notice = "모집 상태나 권한이 바뀌어 처리하지 못했습니다."
                else:
                    try:
                        if start:
                            members = parties.get_party_members(guild_id, party_id)
                            await self.lobby_message.edit(
                                content=None,
                                embed=format_started_party(party, members),
                                view=StartedPartyView(
                                    party,
                                    members,
                                    guild=self.lobby_message.guild,
                                    update_lock=self.recruitment_view._update_lock,
                                ),
                                allowed_mentions=discord.AllowedMentions.none(),
                            )
                            notice = "파티가 출발했습니다."
                        else:
                            await self.lobby_message.edit(
                                content=f"**파티 #{party['party_number']}**\n모집이 취소되었습니다.",
                                embed=None,
                                view=None,
                                allowed_mentions=discord.AllowedMentions.none(),
                            )
                            notice = "파티 모집을 취소했습니다."
                    except discord.HTTPException:
                        result = "출발" if start else "모집 취소"
                        notice = f"{result} 처리는 저장됐지만 공개 모집 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice)

    @discord.ui.button(label="🕒 시간 조정", style=discord.ButtonStyle.secondary)
    async def adjust_time(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        source = self.recruitment_view.party
        party = parties.get_party(source["guild_id"], source["party_id"])
        error = _party_management_error(interaction, party)
        if error is not None:
            await interaction.response.send_message(error, ephemeral=True)
            return

        await interaction.response.send_modal(
            PartyTimeAdjustmentModal(
                self.recruitment_view,
                self.lobby_message,
                party["preferred_start_time"],
            )
        )


class PartyTimeAdjustmentModal(discord.ui.Modal):
    def __init__(
        self,
        recruitment_view: PartyRecruitmentView,
        lobby_message: discord.Message,
        current_time: str | None,
    ):
        super().__init__(title="파티 희망 시간 조정")
        self.recruitment_view = recruitment_view
        self.lobby_message = lobby_message
        self.preferred_time = discord.ui.TextInput(
            label="희망 시간 (선택)",
            default=current_time,
            placeholder="빈칸으로 제출하면 모이면 바로 출발",
            required=False,
            max_length=50,
        )
        self.add_item(self.preferred_time)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        source = self.recruitment_view.party
        guild_id = source["guild_id"]
        party_id = source["party_id"]

        if interaction.guild_id != guild_id:
            await interaction.response.send_message(
                "이 서버의 파티가 아닙니다.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        # 참가 버튼과 시간 조정이 같은 공개 글을 순서대로 갱신합니다.
        async with self.recruitment_view._update_lock:
            saved = parties.update_party_preferred_start_time(
                guild_id,
                party_id,
                interaction.user.id,
                self.preferred_time.value.strip() or None,
                is_admin=interaction.permissions.manage_guild,
            )

            if not saved:
                notice = "모집이 끝났거나 관리 권한이 없어 희망 시간을 바꾸지 못했습니다."
            else:
                notice = "희망 시간을 변경했습니다."
                party = parties.get_party(guild_id, party_id)
                if party is not None and party["status"] == "recruiting":
                    members = parties.get_party_members(guild_id, party_id)
                    try:
                        await self.lobby_message.edit(
                            content=format_party_recruitment(party, members),
                            allowed_mentions=discord.AllowedMentions.none(),
                        )
                    except discord.HTTPException:
                        notice += "\n시간은 저장됐지만 공개 모집 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice)

class StartedPartyView(discord.ui.View):
    def __init__(
        self,
        party: dict,
        members: list[dict],
        *,
        guild: discord.Guild | None,
        update_lock: asyncio.Lock | None = None,
    ):
        super().__init__(timeout=None)
        self.guild_id = party["guild_id"]
        self.party_id = party["party_id"]
        self._update_lock = (
            update_lock
            if update_lock is not None
            else get_party_update_lock(self.guild_id, self.party_id)
        )

        super().__init__(timeout=None)
        self.guild_id = party["guild_id"]
        self.party_id = party["party_id"]
        self._update_lock = update_lock if update_lock is not None else asyncio.Lock()

        active_ids = [
            member["discord_user_id"]
            for member in members
            if member["member_type"] == "active"
        ]
        if len(active_ids) >= 2:
            self.position_swap.options = [
                _party_member_option(guild, user_id) for user_id in active_ids
            ]
        else:
            self.position_swap.disabled = True
            self.position_swap.options = [
                discord.SelectOption(label="현재 파티원이 2명 이상 필요합니다", value="first"),
                discord.SelectOption(label="선택할 수 없습니다", value="second"),
            ]

        outgoing_ids = [
            member["discord_user_id"]
            for member in members
            if member["member_type"] == "active"
            and member["discord_user_id"] != party["leader_user_id"]
        ]
        has_reserves = any(member["member_type"] == "reserve" for member in members)

        if outgoing_ids and has_reserves:
            self.reserve_swap.options = [
                _party_member_option(guild, user_id) for user_id in outgoing_ids
            ]
        else:
            self.reserve_swap.disabled = True
            reason = "교체할 파티원이 없습니다" if not outgoing_ids else "예비 인원이 없습니다"
            self.reserve_swap.options = [
                discord.SelectOption(label=reason, value="unavailable"),
            ]

    @discord.ui.button(
        label="파티창으로 돌아가기",
        style=discord.ButtonStyle.secondary,
        custom_id="party:started:reopen",
    )
    async def reopen_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle_action(interaction, "reopen")

    @discord.ui.button(
        label="파티 해산",
        style=discord.ButtonStyle.danger,
        custom_id="party:started:disband",
    )
    async def disband_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle_action(interaction, "disband")

    @discord.ui.button(
        label="예비 인원 참가",
        style=discord.ButtonStyle.success,
        custom_id="party:started:reserve",
    )
    async def reserve_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._handle_action(interaction, "reserve")

    @discord.ui.select(
        placeholder="[파티장 전용] 포지션 스왑 · 파티원 2명 선택",
        custom_id="party:started:position_swap",
        min_values=2,
        max_values=2,
        row=1,
    )
    async def position_swap(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        lobby_message = interaction.message
        if interaction.guild_id != self.guild_id or lobby_message is None:
            await interaction.response.send_message(
                "이 파티의 공개 글에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        values = select.values
        if len(values) != 2 or not all(value.isdecimal() for value in values):
            await interaction.response.send_message(
                "현재 파티원 두 명을 선택해 주세요.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        async with self._update_lock:
            success, notice = parties.swap_party_positions(
                self.guild_id,
                self.party_id,
                interaction.user.id,
                int(values[0]),
                int(values[1]),
                is_admin=interaction.permissions.manage_guild,
            )
            if success:
                try:
                    await self._refresh_message(lobby_message)
                except discord.HTTPException:
                    notice += "\n교환은 저장됐지만 공개 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice)

    @discord.ui.select(
        placeholder="예비 인원 스왑 · 교체할 파티원 선택",
        custom_id="party:started:reserve_swap",
        row=2,
    )
    async def reserve_swap(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        lobby_message = interaction.message
        if interaction.guild_id != self.guild_id or lobby_message is None:
            await interaction.response.send_message(
                "이 파티의 공개 글에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        party = parties.get_party(self.guild_id, self.party_id)
        if party is None or party["status"] != "started":
            await interaction.response.send_message(
                "출발한 파티에서만 교체할 수 있습니다.", ephemeral=True
            )
            return

        if interaction.user.id != party["leader_user_id"] and not interaction.permissions.manage_guild:
            await interaction.response.send_message(
                "파티장 또는 서버 관리자만 교체할 수 있습니다.", ephemeral=True
            )
            return

        outgoing_id = int(select.values[0])
        members = parties.get_party_members(self.guild_id, self.party_id)
        if outgoing_id == party["leader_user_id"] or not any(
            member["discord_user_id"] == outgoing_id and member["member_type"] == "active"
            for member in members
        ):
            await interaction.response.send_message(
                "현재 교체할 수 있는 파티원이 아닙니다.", ephemeral=True
            )
            return

        reserve_ids = [
            member["discord_user_id"]
            for member in members
            if member["member_type"] == "reserve"
        ]
        if not reserve_ids:
            await interaction.response.send_message(
                "현재 예비 인원이 없습니다.", ephemeral=True
            )
            return

        view = PartyReserveSwapView(
            self, lobby_message, interaction.user.id, outgoing_id, reserve_ids
        )
        await interaction.response.send_message(
            view.prompt(),
            view=view,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _handle_action(
        self, interaction: discord.Interaction, action: str
    ) -> None:
        lobby_message = interaction.message
        if interaction.guild_id != self.guild_id or lobby_message is None:
            await interaction.response.send_message(
                "이 파티의 공개 글에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        async with self._update_lock:
            if action == "reserve":
                success, notice = parties.join_party_reserve(
                    self.guild_id, self.party_id, interaction.user.id
                )
            else:
                success = parties.change_started_party_status(
                    self.guild_id,
                    self.party_id,
                    interaction.user.id,
                    reopen=action == "reopen",
                    is_admin=interaction.permissions.manage_guild,
                )
                if not success:
                    notice = "출발한 파티의 파티장 또는 서버 관리자만 처리할 수 있습니다."
                elif action == "reopen":
                    notice = "파티 모집창으로 돌아갔습니다."
                else:
                    notice = "파티를 해산했습니다."

            if success:
                try:
                    await self._refresh_message(lobby_message)
                except discord.HTTPException:
                    notice += "\n변경은 저장됐지만 공개 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice)

    async def _refresh_message(self, lobby_message: discord.Message) -> None:
        party = parties.get_party(self.guild_id, self.party_id)
        if party is None:
            return

        allowed_mentions = discord.AllowedMentions.none()
        if party["status"] == "closed":
            await lobby_message.edit(
                content=f"**파티 #{party['party_number']}**\n파티가 해산되었습니다.",
                embed=None,
                view=None,
                allowed_mentions=allowed_mentions,
            )
            return

        members = parties.get_party_members(self.guild_id, self.party_id)
        if party["status"] == "recruiting":
            await lobby_message.edit(
                content=format_party_recruitment(party, members),
                embed=None,
                view=PartyRecruitmentView(party, guild=lobby_message.guild, update_lock=self._update_lock),
                allowed_mentions=allowed_mentions,
            )
        else:
            await lobby_message.edit(
                content=None,
                embed=format_started_party(party, members),
                view=StartedPartyView(
                    party,
                    members,
                    guild=lobby_message.guild,
                    update_lock=self._update_lock,
                ),
                allowed_mentions=allowed_mentions,
            )

def _party_member_option(
    guild: discord.Guild | None, user_id: int
) -> discord.SelectOption:
    member = guild.get_member(user_id) if guild is not None else None
    return discord.SelectOption(
        label=(member.display_name if member else f"사용자 {user_id}")[:100],
        value=str(user_id),
        description=f"Discord ID: {user_id}",
    )


class PartyReserveSwapView(discord.ui.View):
    PAGE_SIZE = 25

    def __init__(
        self,
        started_view: StartedPartyView,
        lobby_message: discord.Message,
        requester_id: int,
        outgoing_id: int,
        reserve_ids: list[int],
    ):
        super().__init__(timeout=300)
        self.started_view = started_view
        self.lobby_message = lobby_message
        self.requester_id = requester_id
        self.outgoing_id = outgoing_id
        self.reserve_ids = reserve_ids
        self.page = 0
        self.page_count = (len(reserve_ids) + self.PAGE_SIZE - 1) // self.PAGE_SIZE
        self._set_page_options()

    def _set_page_options(self) -> None:
        start = self.page * self.PAGE_SIZE
        self.pick_reserve.options = [
            _party_member_option(self.lobby_message.guild, user_id)
            for user_id in self.reserve_ids[start : start + self.PAGE_SIZE]
        ]
        self.previous_page.disabled = self.page == 0
        self.next_page.disabled = self.page + 1 >= self.page_count

    def prompt(self) -> str:
        return (
            f"<@{self.outgoing_id}> 님 대신 들어올 예비 인원을 선택하세요.\n"
            f"기존 파티원은 예비 명단으로 이동하지 않습니다. "
            f"({self.page + 1}/{self.page_count} 페이지)"
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.guild_id == self.started_view.guild_id
            and interaction.user.id == self.requester_id
        ):
            return True

        await interaction.response.send_message(
            "교체 화면을 연 사람만 선택할 수 있습니다.", ephemeral=True
        )
        return False

    @discord.ui.select(placeholder="[파티장 전용] 들어올 예비 인원 선택", row=0)
    async def pick_reserve(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        reserve_id = int(select.values[0])
        await interaction.response.defer()

        async with self.started_view._update_lock:
            success, notice = parties.replace_party_member_with_reserve(
                self.started_view.guild_id,
                self.started_view.party_id,
                interaction.user.id,
                self.outgoing_id,
                reserve_id,
                is_admin=interaction.permissions.manage_guild,
            )
            if success:
                try:
                    await self.started_view._refresh_message(self.lobby_message)
                except discord.HTTPException:
                    notice += "\n교체는 저장됐지만 공개 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice, view=None)
        self.stop()

    @discord.ui.button(label="이전", style=discord.ButtonStyle.secondary, row=1)
    async def previous_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.page = max(0, self.page - 1)
        self._set_page_options()
        await interaction.response.edit_message(
            content=self.prompt(), view=self, allowed_mentions=discord.AllowedMentions.none()
        )

    @discord.ui.button(label="다음", style=discord.ButtonStyle.secondary, row=1)
    async def next_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.page = min(self.page_count - 1, self.page + 1)
        self._set_page_options()
        await interaction.response.edit_message(
            content=self.prompt(), view=self, allowed_mentions=discord.AllowedMentions.none()
        )

class PartyPositionChoiceView(discord.ui.View):
    def __init__(
        self,
        recruitment_view: PartyRecruitmentView,
        lobby_message: discord.Message,
        requester_id: int,
        game: str,
        slot: str,
    ):
        super().__init__(timeout=300)
        self.recruitment_view = recruitment_view
        self.lobby_message = lobby_message
        self.requester_id = requester_id
        self.slot = slot
        self.pick_position.options = [
            discord.SelectOption(
                label=position,
                value=position,
                emoji=get_position_button_emoji(game, position),
            )
            for position in parties.PARTY_POSITIONS[game]
        ] + [discord.SelectOption(label="미정 (설정 지우기)", value="unset")]

    @discord.ui.select(placeholder="포지션 선택")
    async def pick_position(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        source = self.recruitment_view.party
        guild_id = source["guild_id"]
        party_id = source["party_id"]
        if interaction.guild_id != guild_id or interaction.user.id != self.requester_id:
            await interaction.response.send_message(
                "선택창을 연 사람만 설정할 수 있습니다.", ephemeral=True
            )
            return

        selected = select.values[0]
        await interaction.response.defer()

        async with self.recruitment_view._update_lock:
            success, notice = parties.update_party_member_position(
                guild_id,
                party_id,
                interaction.user.id,
                slot=self.slot,
                position=None if selected == "unset" else selected,
            )
            if success:
                party = parties.get_party(guild_id, party_id)
                if party is not None and party["status"] == "recruiting":
                    members = parties.get_party_members(guild_id, party_id)
                    try:
                        await self.lobby_message.edit(
                            content=format_party_recruitment(party, members),
                            allowed_mentions=discord.AllowedMentions.none(),
                        )
                    except discord.HTTPException:
                        notice += "\n설정은 저장됐지만 공개 모집 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice, view=None)
        self.stop()

class PartyRegisteredMemberView(discord.ui.View):
    PAGE_SIZE = 25

    def __init__(
        self,
        recruitment_view: PartyRecruitmentView,
        lobby_message: discord.Message,
        requester_id: int,
        candidates: list[dict],
    ):
        super().__init__(timeout=300)
        self.recruitment_view = recruitment_view
        self.lobby_message = lobby_message
        self.requester_id = requester_id
        self.candidates = candidates
        self.page = 0
        self.page_count = (len(candidates) + self.PAGE_SIZE - 1) // self.PAGE_SIZE
        self._set_page_options()

    def _set_page_options(self) -> None:
        start = self.page * self.PAGE_SIZE
        self.pick_member.options = [
            discord.SelectOption(
                label=(candidate["discord_nickname"] or "이름 없음")[:100],
                value=str(candidate["discord_user_id"]),
                description=f"Discord ID: {candidate['discord_user_id']}",
            )
            for candidate in self.candidates[start : start + self.PAGE_SIZE]
        ]
        self.previous_page.disabled = self.page == 0
        self.next_page.disabled = self.page + 1 >= self.page_count

    def prompt(self) -> str:
        return f"추가할 서버원을 선택하세요. ({self.page + 1}/{self.page_count} 페이지)"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        source = self.recruitment_view.party
        if (
            interaction.guild_id != source["guild_id"]
            or interaction.user.id != self.requester_id
        ):
            await interaction.response.send_message(
                "목록을 연 사람만 사용할 수 있습니다.", ephemeral=True
            )
            return False

        party = parties.get_party(source["guild_id"], source["party_id"])
        error = self.recruitment_view._roster_leader_error(interaction)
        if error is not None:
            await interaction.response.send_message(error, ephemeral=True)
            return False

        return True

    @discord.ui.select(placeholder="[파티장 전용] 등록된 서버원 선택", row=0)
    async def pick_member(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "서버 안에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        user_id = int(select.values[0])
        await interaction.response.defer()

        # 예전에 프로필을 등록했지만 서버를 떠난 사람은 추가하지 않습니다.
        try:
            await guild.fetch_member(user_id)
        except discord.NotFound:
            await interaction.edit_original_response(
                content="이 사용자는 현재 서버에 없어서 추가할 수 없습니다.",
                view=None,
            )
            self.stop()
            return
        except discord.HTTPException:
            await interaction.edit_original_response(
                content="서버원 정보를 확인하지 못했습니다. 잠시 후 다시 시도해 주세요.",
            )
            return

        party_id = self.recruitment_view.party["party_id"]
        async with self.recruitment_view._update_lock:
            success, notice = parties.change_party_membership(
                guild.id,
                party_id,
                user_id,
                join=True,
                actor_id=interaction.user.id,
                is_admin=False,
                registered_only=True,
            )
            if success:
                notice = "등록된 서버원을 파티에 추가했습니다."
                try:
                    await self.recruitment_view._refresh_recruitment_roster(
                        self.lobby_message
                    )
                except discord.HTTPException:
                    notice += "\n추가는 저장됐지만 공개 모집 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice, view=None)
        self.stop()

    @discord.ui.button(label="이전", style=discord.ButtonStyle.secondary, row=1)
    async def previous_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.page = max(0, self.page - 1)
        self._set_page_options()
        await interaction.response.edit_message(content=self.prompt(), view=self)

    @discord.ui.button(label="다음", style=discord.ButtonStyle.secondary, row=1)
    async def next_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.page = min(self.page_count - 1, self.page + 1)
        self._set_page_options()
        await interaction.response.edit_message(content=self.prompt(), view=self)

class PartyRemoveMemberView(discord.ui.View):
    def __init__(
        self,
        recruitment_view: PartyRecruitmentView,
        lobby_message: discord.Message,
        requester_id: int,
        member_ids: list[int],
    ):
        super().__init__(timeout=300)
        self.recruitment_view = recruitment_view
        self.lobby_message = lobby_message
        self.requester_id = requester_id
        self.pick_member.options = [
            _party_member_option(lobby_message.guild, user_id)
            for user_id in member_ids
        ]

    @discord.ui.select(placeholder="제외할 파티원 선택")
    async def pick_member(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        source = self.recruitment_view.party
        guild_id = source["guild_id"]
        party_id = source["party_id"]
        if interaction.guild_id != guild_id or interaction.user.id != self.requester_id:
            await interaction.response.send_message(
                "목록을 연 사람만 사용할 수 있습니다.", ephemeral=True
            )
            return

        target_user_id = int(select.values[0])
        await interaction.response.defer()

        async with self.recruitment_view._update_lock:
            success, notice = parties.change_party_membership(
                guild_id,
                party_id,
                target_user_id,
                join=False,
                actor_id=interaction.user.id,
                is_admin=interaction.permissions.manage_guild,
            )
            if success:
                notice = "선택한 파티원을 제외했습니다."
                party = parties.get_party(guild_id, party_id)
                if party is not None and party["status"] == "recruiting":
                    members = parties.get_party_members(guild_id, party_id)
                    try:
                        await self.lobby_message.edit(
                            content=format_party_recruitment(party, members),
                            allowed_mentions=discord.AllowedMentions.none(),
                        )
                    except discord.HTTPException:
                        notice += "\n제외는 저장됐지만 공개 모집 글을 갱신하지 못했습니다."

        await interaction.edit_original_response(content=notice, view=None)
        self.stop()