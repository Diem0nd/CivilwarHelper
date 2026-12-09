import discord
from discord import app_commands

from civilwarhelper import db as database
from civilwarhelper.config.tiers import normalize_guest_tier
from civilwarhelper.ui.emojis import get_custom_emoji
from civilwarhelper.ui.formatting.profile import format_user_profile_card
from civilwarhelper.ui.views.profile_manage import (
    CustomTierBaseSelect,
    CustomTierDivisionSelect,
    ProfileMainPositionSelect,
    ProfileSubPositionSelect,
    UserProfileManageView,
    _needs_division,
)


class GuestCreateModal(discord.ui.Modal):
    def __init__(self, guild_id: int, game_value: str, game_label: str):
        super().__init__(title=f"{game_label} 게스트 생성")
        self.guild_id = guild_id
        self.game_value = game_value
        self.game_label = game_label

        self.nickname_input = discord.ui.TextInput(
            label="닉네임",
            placeholder="예: 외부게스트1",
            required=True,
            max_length=30,
        )
        self.tier_input = discord.ui.TextInput(
            label="티어",
            placeholder=(
                "예: 골드2, Gold IV, 마스터, 언랭"
                if game_value == "lol"
                else "예: 다이아3, Diamond 2, 불멸1, 언랭"
            ),
            required=True,
            max_length=30,
        )
        pos_placeholder = (
            "TOP / JUNGLE / MID / BOT / SUPPORT (또는 미정)"
            if game_value == "lol"
            else "Duelist / Initiator / Controller / Sentinel / Flex (또는 미정)"
        )
        self.position_input = discord.ui.TextInput(
            label="포지션",
            placeholder=pos_placeholder,
            required=False,
            default="미정",
            max_length=30,
        )

        self.add_item(self.nickname_input)
        self.add_item(self.tier_input)
        self.add_item(self.position_input)

    async def on_submit(self, interaction: discord.Interaction):
        nick = self.nickname_input.value.strip()
        tier_raw = self.tier_input.value.strip() or "Unranked"
        normalized_tier = normalize_guest_tier(tier_raw, self.game_value)

        if normalized_tier is None:
            examples = (
                "`골드2`, `Gold IV`, `마스터`, `언랭`"
                if self.game_value == "lol"
                else "`다이아3`, `Diamond 2`, `불멸1`, `언랭`"
            )
            await interaction.response.send_message(
                f"**{self.game_label}**의 올바른 티어를 입력해 주세요.\n"
                f"입력 예시: {examples}\n"
                "`/게스트생성`을 다시 실행해 주세요.",
                ephemeral=True,
            )
            return

        pos_raw = self.position_input.value.strip() or "미정"

        pos_map_lol = {
            "TOP": "TOP", "탑": "TOP",
            "JUNGLE": "JUNGLE", "JGL": "JUNGLE", "정글": "JUNGLE",
            "MID": "MID", "미드": "MID",
            "BOT": "BOT", "ADC": "BOT", "BOTTOM": "BOT", "원딜": "BOT", "바텀": "BOT",
            "SUPPORT": "SUPPORT", "SUP": "SUPPORT", "서폿": "SUPPORT", "서포터": "SUPPORT",
        }
        pos_map_val = {
            "DUELIST": "Duelist", "DUEL": "Duelist", "타격대": "Duelist",
            "INITIATOR": "Initiator", "INIT": "Initiator", "척후대": "Initiator",
            "CONTROLLER": "Controller", "CTRL": "Controller", "전략가": "Controller",
            "SENTINEL": "Sentinel", "SENT": "Sentinel", "감시자": "Sentinel",
            "FLEX": "Flex", "플렉스": "Flex",
        }
        if self.game_value == "lol":
            normalized_pos = pos_map_lol.get(pos_raw.upper(), pos_raw)
        else:
            normalized_pos = pos_map_val.get(pos_raw.upper(), pos_raw)

        guest_profile = database.create_guest_profile(
            guild_id=self.guild_id,
            game=self.game_value,
            guest_nickname=nick,
            tier_text=normalized_tier,
            position_text=normalized_pos,
        )

        card_text = format_user_profile_card(guest_profile, True, "게스트 프로필 생성됨")
        await interaction.response.send_message(
            content=(
                f"👤 **{self.game_label} 임시 게스트 프로필이 생성되었습니다!**\n"
                "*(내전 모집창의 `[주최자 전용] 등록된 서버원 직접 참가시키기` 드롭다운에서 내전에 추가할 수 있습니다.)*\n\n"
                f"{card_text}"
            ),
            ephemeral=True,
        )


class GuestSelectDropdown(discord.ui.Select):
    def __init__(self, parent_view: "GuestProfileManageView"):
        self.parent_view = parent_view
        options: list[discord.SelectOption] = []
        for g in parent_view.guests[:25]:
            uid = g["discord_user_id"]
            nick = g.get("discord_nickname") or f"게스트({abs(uid)})"
            tier = g.get("custom_tier") or g.get("solo_tier") or g.get("competitive_tier") or "Unranked"
            pos = g.get("main_position") or "미정"
            options.append(
                discord.SelectOption(
                    label=f"👤 {nick}"[:100],
                    description=f"티어: {tier} | 포지션: {pos}"[:100],
                    value=str(uid),
                    default=(uid == parent_view.target_user_id),
                )
            )

        super().__init__(
            placeholder="👤 조회/수정할 게스트 선택...",
            min_values=1,
            max_values=1,
            options=options,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction):
        pv = self.parent_view
        selected_uid = int(self.values[0])
        prof = database.get_user_profile(pv.guild_id, selected_uid, pv.game)
        if not prof:
            await interaction.response.send_message("이미 삭제된 게스트 프로필입니다.", ephemeral=True)
            return

        pv.target_user_id = selected_uid
        pv.profile = prof
        custom_tier = (prof.get("custom_tier") or "").strip()
        pv.selected_tier_base = custom_tier.split()[0] if custom_tier else None
        pv.rebuild_components()
        await interaction.response.edit_message(
            content=format_user_profile_card(prof, True, "게스트 프로필 관리"),
            view=pv,
        )


class GuestDeleteButton(discord.ui.Button):
    def __init__(self, parent_view: "GuestProfileManageView", row: int = 4):
        super().__init__(
            label="🗑️ 이 게스트 프로필 삭제",
            style=discord.ButtonStyle.danger,
            row=row,
        )
        self.parent_view = parent_view

    async def callback(self, interaction: discord.Interaction):
        pv = self.parent_view
        nick = pv.profile.get("discord_nickname") or "게스트"
        database.delete_user_profile(pv.guild_id, pv.target_user_id, pv.game)
        pv.guests = database.get_guest_profiles(pv.guild_id, pv.game)

        if not pv.guests:
            await interaction.response.edit_message(
                content=f"🗑️ 게스트 **{nick}** 프로필을 삭제했습니다. (남아있는 게스트가 없습니다.)",
                view=None,
            )
            return

        pv.profile = pv.guests[0]
        pv.target_user_id = pv.profile["discord_user_id"]
        custom_tier = (pv.profile.get("custom_tier") or "").strip()
        pv.selected_tier_base = custom_tier.split()[0] if custom_tier else None
        pv.rebuild_components()
        await interaction.response.edit_message(
            content=f"🗑️ 게스트 **{nick}** 삭제 완료!\n\n" + format_user_profile_card(pv.profile, True, "게스트 프로필 관리"),
            view=pv,
        )

class GuestEditModeButton(discord.ui.Button):
    def __init__(self, parent_view: "GuestProfileManageView"):
        self.parent_view = parent_view
        super().__init__(
            label="🏅 티어 수정" if parent_view.show_positions else "🎯 포지션 수정",
            style=discord.ButtonStyle.secondary,
            row=4,
        )

    async def callback(self, interaction: discord.Interaction):
        pv = self.parent_view
        pv.show_positions = not pv.show_positions
        pv.rebuild_components()
        await interaction.response.edit_message(view=pv)


class GuestProfileManageView(UserProfileManageView):
    def __init__(self, guild_id: int, game: str, guests: list[dict]):
        self.guests = guests
        self.show_positions = False
        first_profile = guests[0]
        super().__init__(
            guild_id=guild_id,
            target_user_id=first_profile["discord_user_id"],
            game=game,
            profile=first_profile,
        )

    def rebuild_components(self) -> None:
        self.clear_items()
        self.add_item(GuestSelectDropdown(self))  # row 0

        if self.show_positions:
            main_select = ProfileMainPositionSelect(self)
            main_select.row = 1
            self.add_item(main_select)

            sub_select = ProfileSubPositionSelect(self)
            sub_select.row = 2
            self.add_item(sub_select)
        else:
            tier_select = CustomTierBaseSelect(self)
            tier_select.row = 1
            self.add_item(tier_select)

            if self.selected_tier_base and _needs_division(
                self.game, self.selected_tier_base
            ):
                div_select = CustomTierDivisionSelect(self)
                div_select.row = 2
                self.add_item(div_select)

        self.add_item(GuestEditModeButton(self))
        self.add_item(GuestDeleteButton(self, row=4))


@app_commands.command(
    name="게스트생성",
    description="서버에 없는 외부 인원을 내전에 참여시키기 위한 임시 게스트(허수아비) 프로필을 생성합니다.",
)
@app_commands.guild_only()
@app_commands.describe(game="게스트를 생성할 게임을 선택하세요 (League of Legends 또는 VALORANT)")
@app_commands.choices(
    game=[
        app_commands.Choice(name="League of Legends", value="lol"),
        app_commands.Choice(name="VALORANT", value="valorant"),
    ]
)
async def create_guest_command(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
):
    if interaction.guild_id is None:
        await interaction.response.send_message("이 명령어는 디스코드 서버 안에서만 사용할 수 있습니다.", ephemeral=True)
        return

    modal = GuestCreateModal(
        guild_id=interaction.guild_id,
        game_value=game.value,
        game_label=game.name,
    )
    await interaction.response.send_modal(modal)


@app_commands.command(
    name="게스트프로필",
    description="생성된 게스트 프로필을 조회하고 티어/포지션을 수정하거나 삭제합니다.",
)
@app_commands.guild_only()
@app_commands.describe(game="조회할 게임을 선택하세요 (League of Legends 또는 VALORANT)")
@app_commands.choices(
    game=[
        app_commands.Choice(name="League of Legends", value="lol"),
        app_commands.Choice(name="VALORANT", value="valorant"),
    ]
)
async def guest_profile_command(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
):
    if interaction.guild_id is None:
        await interaction.response.send_message("이 명령어는 디스코드 서버 안에서만 사용할 수 있습니다.", ephemeral=True)
        return

    selected_game = game.value
    game_label = "League of Legends" if selected_game == "lol" else "VALORANT"
    guests = database.get_guest_profiles(interaction.guild_id, selected_game)

    if not guests:
        await interaction.response.send_message(
            f"{get_custom_emoji('AThinking', 'ℹ️')} 현재 생성된 **{game_label}** 게스트 프로필이 없습니다.\n"
            "`/게스트생성` 명령어로 게스트를 먼저 생성해 주세요.",
            ephemeral=True,
        )
        return

    view = GuestProfileManageView(guild_id=interaction.guild_id, game=selected_game, guests=guests)
    card_text = format_user_profile_card(view.profile, True, "게스트 프로필 관리")
    await interaction.response.send_message(content=card_text, view=view, ephemeral=True)


def setup(tree: app_commands.CommandTree) -> None:
    tree.add_command(create_guest_command)
    tree.add_command(guest_profile_command)