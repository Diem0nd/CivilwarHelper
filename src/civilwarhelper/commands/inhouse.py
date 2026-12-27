import discord
from discord import app_commands

from civilwarhelper import db as database
from civilwarhelper.ui.formatting.inhouse import format_inhouse_session_detail
from civilwarhelper.ui.lobby import mark_lobby_message_closed, resolve_organizer_target_session, sync_lobby_message_if_exists
from civilwarhelper.ui.views.inhouse_list import InhouseListView
from civilwarhelper.ui.views.recruitment import InhouseRecruitmentView
from civilwarhelper.ui.emojis import get_custom_emoji
from civilwarhelper.db.mentions import get_recruitment_mention_role_id
from civilwarhelper.ui.views.mention import RecruitmentMentionSettingsView
from civilwarhelper.ui.views.voicechannels import VoiceChannelResetView, VoiceChannelSettingsView

@app_commands.command(
    name="멘션설정",
    description="게임별 내전 모집 알림 역할을 설정합니다.",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.rename(game="게임")
@app_commands.describe(game="모집 멘션을 설정할 게임을 선택하세요")
@app_commands.choices(
    game=[
        app_commands.Choice(name="League of Legends", value="lol"),
        app_commands.Choice(name="VALORANT", value="valorant"),
    ]
)
async def recruitment_mention_settings(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
) -> None:
    if interaction.guild_id is None or not interaction.permissions.manage_guild:
        await interaction.response.send_message(
            "이 명령어는 서버 관리 권한이 있는 사람만 사용할 수 있습니다.",
            ephemeral=True,
        )
        return

    view = RecruitmentMentionSettingsView(
        guild_id=interaction.guild_id,
        requester_id=interaction.user.id,
        game=game.value,
        game_label=game.name,
    )
    await interaction.response.send_message(
        f"**{game.name}** 모집에 사용할 역할을 선택하거나 기본 멘션으로 되돌리세요.",
        view=view,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )

class InhouseCreationTimeModal(discord.ui.Modal):
    def __init__(self, game: app_commands.Choice[str]):
        super().__init__(title="내전 희망 시간")
        self.game = game
        self.preferred_time = discord.ui.TextInput(
            label="희망 시간 (선택)",
            placeholder="예: 오늘 오후 9시 / 빈칸이면 모이면 바로 출발",
            required=False,
            max_length=50,
        )
        self.add_item(self.preferred_time)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await _create_inhouse_after_time_input(
            interaction,
            self.game,
            self.preferred_time.value.strip() or None,
        )

@app_commands.command(
    name="내전생성",
    description="League of Legends 또는 VALORANT 내전(10인) 모집 로비를 생성합니다.",
)
@app_commands.guild_only()
@app_commands.describe(game="게임을 선택하세요 (League of Legends 또는 VALORANT)")
@app_commands.choices(
    game=[
        app_commands.Choice(name="League of Legends", value="lol"),
        app_commands.Choice(name="VALORANT", value="valorant"),
    ]
)
async def create_inhouse(
    interaction: discord.Interaction, 
    game: app_commands.Choice[str]
):
    await interaction.response.send_modal(InhouseCreationTimeModal(game))


async def _create_inhouse_after_time_input(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
    preferred_start_time: str | None,
) -> None:

    if interaction.guild_id is None or interaction.guild is None:
        await interaction.response.send_message("이 명령어는 디스코드 서버 안에서만 사용할 수 있습니다.", ephemeral=True)
        return

    active_sessions = database.get_active_inhouse_sessions(interaction.guild.id)
    existing_sessions = [
        s for s in active_sessions
        if s.get("organizer_user_id") == interaction.user.id
    ]
    if existing_sessions:
        cur_s = existing_sessions[0]
        cur_game_label = "League of Legends" if cur_s["game"] == "lol" else "VALORANT"
        await interaction.response.send_message(
            f"{get_custom_emoji('ALose', '❌')} 이미 주최 중인 내전(**`civilwar #{cur_s['civilwar_number']}`** - {cur_game_label})이 있습니다!\n"
            "새로운 내전을 모집하려면 기존 내전을 먼저 취소하거나 종료해 주세요.",
            ephemeral=True,
        )
        return

    mention_role_id = get_recruitment_mention_role_id(interaction.guild_id, game.value)

    session = database.create_inhouse_session(
        guild_id=interaction.guild_id,
        game=game.value,
        organizer_user_id=interaction.user.id,
        preferred_start_time=preferred_start_time,
    )

    participants = database.get_inhouse_participants_with_profiles(interaction.guild.id, session["session_id"])
    view = InhouseRecruitmentView(interaction.guild.id, session, participant_count=len(participants))
    content = format_inhouse_session_detail(session, participants)

    mention_text = ""
    if mention_role_id is None:
        mention_text = "@everyone"
        allowed_mentions = discord.AllowedMentions(
            everyone=True,
            roles=False,
            users=False,
            replied_user=False,
        )
    else:
        mention_role = interaction.guild.get_role(mention_role_id)
        if mention_role is None or mention_role.is_default():
            # 삭제된 역할은 @everyone으로 대체하지 않습니다.
            allowed_mentions = discord.AllowedMentions.none()
        else:
            mention_text = mention_role.mention
            allowed_mentions = discord.AllowedMentions(
                everyone=False,
                roles=[mention_role],
                users=False,
                replied_user=False,
            )

    if mention_text:
        # 멘션 줄을 추가하더라도 Discord 메시지 2000자 제한을 넘지 않도록 합니다.
        body_limit = 2000 - len(mention_text) - 1
        if len(content) > body_limit:
            content = content[:body_limit - 4] + "\n..."
        content = f"{mention_text}\n{content}"

    await interaction.response.send_message(
        content=content,
        view=view,
        allowed_mentions=allowed_mentions,
    )

    sent_message = await interaction.original_response()
    database.set_session_lobby_message(
        guild_id=interaction.guild_id,
        session_id=session["session_id"],
        channel_id=sent_message.channel.id,
        message_id=sent_message.id,
    )


async def inhouse_add(
    interaction: discord.Interaction,
    member: discord.Member,
    civilwar_number: int | None = None,
):
    if interaction.guild_id is None:
        return

    session, error_msg = resolve_organizer_target_session(
        guild_id=interaction.guild_id,
        user_id=interaction.user.id,
        civilwar_number=civilwar_number,
    )
    if session is None:
        await interaction.response.send_message(error_msg, ephemeral=True)
        return

    success, message = database.add_inhouse_participant(
        guild_id=interaction.guild_id,
        session_id=session["session_id"],
        discord_user_id=member.id,
    )
    if not success:
        await interaction.response.send_message(message, ephemeral=True)
        return

    participants = database.get_inhouse_participants_with_profiles(interaction.guild_id, session["session_id"])
    cw_num = session["civilwar_number"]
    await interaction.response.send_message(
        f"**civilwar #{cw_num}**에 {member.mention} 님이 추가되었습니다. (현재 참가자: {len(participants)}/10)",
        allowed_mentions=discord.AllowedMentions(users=True),
    )
    await sync_lobby_message_if_exists(interaction.guild, session["session_id"])


@app_commands.command(
    name="주최자양도",
    description="내전 주최자 권한을 다른 멤버에게 양도합니다.",
)
@app_commands.guild_only()
@app_commands.describe(
    new_organizer="새 주최자가 될 멤버를 선택하세요.",
    civilwar_number="내전 번호 (예: civilwar #1이면 1 입력)",
)
async def inhouse_transfer(
    interaction: discord.Interaction,
    new_organizer: discord.Member,
    civilwar_number: int | None = None,
):
    if interaction.guild_id is None:
        return

    session, error_msg = resolve_organizer_target_session(
        guild_id=interaction.guild_id,
        user_id=interaction.user.id,
        civilwar_number=civilwar_number,
    )
    if session is None:
        await interaction.response.send_message(error_msg, ephemeral=True)
        return

    database.transfer_inhouse_organizer(
        guild_id=interaction.guild_id,
        session_id=session["session_id"],
        new_organizer_user_id=new_organizer.id,
    )

    cw_num = session["civilwar_number"]
    await interaction.response.send_message(
        f"**civilwar #{cw_num}**의 주최자가 {interaction.user.mention} 님에서 {new_organizer.mention} 님으로 변경되었습니다.",
        allowed_mentions=discord.AllowedMentions(users=True),
    )
    await sync_lobby_message_if_exists(interaction.guild, session["session_id"])

@app_commands.command(
    name="내전목록",
    description="현재 진행 중인 내전 목록과 참가자를 확인합니다.",
)
@app_commands.guild_only()
async def inhouse_list(interaction: discord.Interaction):
    if interaction.guild_id is None:
        return

    sessions = database.get_active_inhouse_sessions(interaction.guild_id)
    if not sessions:
        await interaction.response.send_message("현재 진행 중인 내전이 없습니다.", ephemeral=True)
        return

    if len(sessions) == 1:
        session = sessions[0]
        participants = database.get_inhouse_participants_with_profiles(interaction.guild_id, session["session_id"])
        await interaction.response.send_message(
            format_inhouse_session_detail(session, participants),
            allowed_mentions=discord.AllowedMentions(users=True),
        )
        return

    lines = [f"진행 중인 내전이 {len(sessions)}개 있습니다. 어떤 내전을 보시겠습니까?"]
    lines.extend(f"civilwar #{s['civilwar_number']}" for s in sessions)

    await interaction.response.send_message(
        "\n".join(lines),
        view=InhouseListView(interaction.guild_id, sessions),
        allowed_mentions=discord.AllowedMentions(users=True),
    )


@app_commands.command(
    name="내전종료",
    description="진행 중인 내전 세션을 종료합니다.",
)
@app_commands.guild_only()
@app_commands.describe(civilwar_number="종료할 내전 번호 (주최 중인 내전이 1개면 생략 가능)")
async def end_inhouse(interaction: discord.Interaction, civilwar_number: int | None = None):
    if interaction.guild is None or interaction.guild_id is None:
        await interaction.response.send_message("이 명령어는 디스코드 서버 안에서만 사용할 수 있습니다.", ephemeral=True)
        return

    sessions = database.get_active_inhouse_sessions(interaction.guild_id)
    if not sessions:
        await interaction.response.send_message("현재 진행 중인 내전이 없습니다.", ephemeral=True)
        return

    target_session = None
    if civilwar_number is not None:
        target_session = database.get_inhouse_session_by_number(interaction.guild_id, civilwar_number)
        if target_session is None:
            await interaction.response.send_message(f"`civilwar #{civilwar_number}` 내전은 진행 중이 아닙니다.", ephemeral=True)
            return
    else:
        my_sessions = [s for s in sessions if s["organizer_user_id"] == interaction.user.id]
        if len(my_sessions) == 1:
            target_session = my_sessions[0]
        elif len(sessions) == 1:
            target_session = sessions[0]
        else:
            active_numbers = ", ".join(f"#{s['civilwar_number']}" for s in sessions)
            await interaction.response.send_message(
                f"진행 중인 내전이 여러 개입니다 ({active_numbers}). `civilwar_number`를 지정해 주세요.",
                ephemeral=True,
            )
            return

    is_organizer = target_session["organizer_user_id"] == interaction.user.id
    is_admin = isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.manage_guild
    if not (is_organizer or is_admin):
        await interaction.response.send_message(
            f"`civilwar #{target_session['civilwar_number']}` 주최자(또는 서버 관리자)만 내전을 종료할 수 있습니다.",
            ephemeral=True,
        )
        return

    participants = database.get_inhouse_participants_with_profiles(interaction.guild_id, target_session["session_id"])
    deleted = database.delete_inhouse_session(interaction.guild_id, target_session["session_id"])
    if not deleted:
        await interaction.response.send_message("내전 종료 처리에 실패했습니다.", ephemeral=True)
        return

    await mark_lobby_message_closed(
        guild=interaction.guild,
        session=target_session,
        participants=participants,
        reason="모집 종료",
    )
    await interaction.response.send_message(
        f"{get_custom_emoji('ACharting', '🛑')} **civilwar #{target_session['civilwar_number']}** 내전이 종료되었습니다. (모집 종료 처리 완료)",
    )

def _voice_game_choices() -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name="League of Legends", value="lol"),
        app_commands.Choice(name="VALORANT", value="valorant"),
        app_commands.Choice(name="ALL", value="all"),
    ]


@app_commands.command(name="통화방설정", description="내전의 RED·BLUE 팀 통화방을 설정합니다.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.rename(game="게임")
@app_commands.describe(game="설정할 게임을 선택하세요. ALL은 게임별 설정보다 우선합니다.")
@app_commands.choices(game=_voice_game_choices())
async def inhouse_voice_settings(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
) -> None:
    if interaction.guild_id is None or not interaction.permissions.manage_guild:
        await interaction.response.send_message(
            "서버 관리 권한이 있는 사람만 사용할 수 있습니다.", ephemeral=True
        )
        return

    view = VoiceChannelSettingsView(
        guild_id=interaction.guild_id,
        requester_id=interaction.user.id,
        game=game.value,
        game_label=game.name,
    )
    await interaction.response.send_message(
        content=view.format_status_message(),
        view=view,
        ephemeral=True,
    )


@app_commands.command(name="통화방초기화", description="선택한 범위의 내전 통화방 설정을 초기화합니다.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.rename(game="게임")
@app_commands.describe(game="ALL은 공통 설정만, 입력하지 않으면 서버의 모든 설정을 초기화합니다.")
@app_commands.choices(game=_voice_game_choices())
async def inhouse_voice_reset(
    interaction: discord.Interaction,
    game: app_commands.Choice[str] | None = None,
) -> None:
    if interaction.guild_id is None or not interaction.permissions.manage_guild:
        await interaction.response.send_message(
            "서버 관리 권한이 있는 사람만 사용할 수 있습니다.", ephemeral=True
        )
        return

    if game is None:
        prompt = "이 서버의 **모든 내전 통화방 설정**을 초기화할까요?"
    elif game.value == "all":
        prompt = "**ALL 공통 설정만** 초기화할까요? 게임별 설정은 유지됩니다."
    else:
        prompt = f"**{game.name}** 통화방 설정만 초기화할까요?"

    view = VoiceChannelResetView(
        guild_id=interaction.guild_id,
        requester_id=interaction.user.id,
        game=game.value if game is not None else None,
    )
    await interaction.response.send_message(content=prompt, view=view, ephemeral=True)

def setup(tree: app_commands.CommandTree) -> None:
    tree.add_command(create_inhouse)
    tree.add_command(recruitment_mention_settings)
    tree.add_command(inhouse_transfer)
    tree.add_command(inhouse_list)
    tree.add_command(end_inhouse)
    tree.add_command(inhouse_voice_settings)
    tree.add_command(inhouse_voice_reset)
