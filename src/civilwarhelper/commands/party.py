import discord
import asyncio
import logging

from datetime import datetime, timedelta, timezone
from discord import app_commands

from civilwarhelper.db.mentions import get_recruitment_mention_role_id
from civilwarhelper.db import parties
from civilwarhelper.ui.formatting.party import format_party_recruitment
from civilwarhelper.ui.views.party_manage import PartyRecruitmentView
from civilwarhelper.ui.views.party_list import PartyListView
from civilwarhelper.ui.formatting.party import (
    format_party_recruitment,
    format_started_party,
)
from civilwarhelper.ui.views.party_manage import (
    PartyRecruitmentView,
    StartedPartyView,
    get_party_update_lock,
)


class PartyCreationTimeModal(discord.ui.Modal):
    def __init__(self, game: str):
        super().__init__(title="파티 희망 시간")
        self.game = game
        self.preferred_time = discord.ui.TextInput(
            label="희망 시간 (선택)",
            placeholder="예: 오늘 오후 9시 / 빈칸이면 모이면 바로 출발",
            required=False,
            max_length=50,
        )
        self.add_item(self.preferred_time)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild_id
        if guild_id is None:
            await interaction.response.send_message(
                "이 명령어는 디스코드 서버 안에서만 사용할 수 있습니다.",
                ephemeral=True,
            )
            return

        guild = interaction.guild
        channel = interaction.channel
        if guild is None or not isinstance(channel, discord.abc.Messageable):
            await interaction.response.send_message(
                "이 채널에는 파티 모집 글을 올릴 수 없습니다.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        party = parties.create_party(
            guild_id=guild_id,
            game=self.game,
            leader_user_id=interaction.user.id,
            preferred_start_time=self.preferred_time.value.strip() or None,
        )
        party_id = party["party_id"]
        lock = get_party_update_lock(guild_id, party_id)

        async with lock:
            members = parties.get_party_members(guild_id, party_id)
            content = format_party_recruitment(party, members)

            mention_role_id = get_recruitment_mention_role_id(
                guild_id, party["game"]
            )
            mention_text = ""
            allowed_mentions = discord.AllowedMentions.none()

            if mention_role_id is None:
                mention_text = "@everyone"
                allowed_mentions = discord.AllowedMentions(
                    everyone=True,
                    roles=False,
                    users=False,
                    replied_user=False,
                )
            else:
                mention_role = guild.get_role(mention_role_id)
                if mention_role is not None and not mention_role.is_default():
                    mention_text = mention_role.mention
                    allowed_mentions = discord.AllowedMentions(
                        everyone=False,
                        roles=[mention_role],
                        users=False,
                        replied_user=False,
                    )

            if mention_text:
                body_limit = 2000 - len(mention_text) - 1
                if len(content) > body_limit:
                    content = content[:body_limit - 4] + "\n..."
                content = f"{mention_text}\n{content}"

            try:
                message = await channel.send(
                    content=content,
                    view=PartyRecruitmentView(party, guild=guild, update_lock=lock),
                    allowed_mentions=allowed_mentions,
                )
            except discord.HTTPException:
                # 공개 글을 올리지 못한 파티가 /파티목록에 남지 않게 닫습니다.
                parties.close_party(
                    guild_id,
                    interaction.user.id,
                    party_number=party["party_number"],
                )
                await interaction.edit_original_response(
                    content="파티 모집 글을 올리지 못했습니다. 봇의 채널 권한을 확인해 주세요.",
                )
                return

            logging.getLogger(__name__).warning(
                "파티 모집 멘션 확인: party_id=%s game=%s "
                "role_configured=%s prefix_added=%s "
                "discord_everyone=%s discord_role_count=%s",
                party_id,
                party["game"],
                mention_role_id is not None,
                bool(mention_text),
                message.mention_everyone,
                len(message.role_mentions),
            )

            parties.set_party_lobby_message(
                guild_id=guild_id,
                party_id=party_id,
                channel_id=message.channel.id,
                message_id=message.id,
            )

        await interaction.edit_original_response(
            content=f"파티를 생성했습니다. [파티창 열기]({message.jump_url})",
        )


@app_commands.command(
    name="파티생성",
    description="리그 오브 레전드 또는 발로란트 5인큐 파티를 모집합니다.",
)
@app_commands.guild_only()
@app_commands.rename(game="게임")
@app_commands.describe(game="모집할 게임을 선택하세요.")
@app_commands.choices(
    game=[
        app_commands.Choice(name="League of Legends", value="lol"),
        app_commands.Choice(name="VALORANT", value="valorant"),
    ]
)
async def create_party_command(
    interaction: discord.Interaction,
    game: app_commands.Choice[str],
) -> None:
    await interaction.response.send_modal(PartyCreationTimeModal(game.value))

@app_commands.command(name="파티장양도", description="다른 현재 파티원에게 파티장을 넘깁니다.")
@app_commands.guild_only()
@app_commands.rename(new_leader="새파티장", party_number="파티번호")
@app_commands.describe(
    new_leader="파티장을 맡을 현재 파티원",
    party_number="내가 파티장인 진행 중 파티가 여러 개라면 입력하세요.",
)
async def transfer_party_command(
    interaction: discord.Interaction,
    new_leader: discord.Member,
    party_number: int | None = None,
) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "서버 안에서만 사용할 수 있습니다.", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)

    party, notice = parties.transfer_party_leadership(
        guild.id,
        interaction.user.id,
        new_leader.id,
        party_number=party_number,
    )
    if party is not None:
        try:
            refreshed = await _refresh_active_party_lobby(guild, party["party_id"])
        except discord.HTTPException:
            refreshed = False

        if not refreshed:
            notice += "\n양도는 저장됐지만 공개 파티 글을 갱신하지 못했습니다."

    await interaction.edit_original_response(content=notice)


async def _refresh_active_party_lobby(guild: discord.Guild, party_id: int) -> bool:
    lock = get_party_update_lock(guild.id, party_id)

    async with lock:
        party = parties.get_party(guild.id, party_id)
        if party is None:
            return False
        if party["status"] == "closed":
            return True  # 이미 닫힌 글은 다시 열지 않습니다.

        channel_id = party["lobby_channel_id"]
        message_id = party["lobby_message_id"]
        if channel_id is None or message_id is None:
            return False

        channel = guild.get_channel_or_thread(channel_id) or await guild.fetch_channel(channel_id)
        if not isinstance(channel, discord.abc.Messageable):
            return False

        message = await channel.fetch_message(message_id)
        members = parties.get_party_members(guild.id, party_id)
        allowed_mentions = discord.AllowedMentions.none()

        if party["status"] == "recruiting":
            await message.edit(
                content=format_party_recruitment(party, members),
                embed=None,
                view=PartyRecruitmentView(party, guild=guild, update_lock=lock),
                allowed_mentions=allowed_mentions,
            )
        else:
            await message.edit(
                content=None,
                embed=format_started_party(party, members),
                view=StartedPartyView(party, members, guild=guild, update_lock=lock),
                allowed_mentions=allowed_mentions,
            )

        return True

@app_commands.command(name="파티종료", description="모집 중이거나 출발한 파티를 종료합니다.")
@app_commands.guild_only()
@app_commands.rename(party_number="파티번호")
@app_commands.describe(party_number="종료할 파티 번호. 내 파티가 하나라면 생략할 수 있습니다.")

async def close_party_command(
    interaction: discord.Interaction,
    party_number: int | None = None,
) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "서버 안에서만 사용할 수 있습니다.", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)

    party, notice = parties.close_party(
        guild.id,
        interaction.user.id,
        party_number=party_number,
        is_admin=interaction.permissions.manage_guild,
    )
    if party is not None:
        try:
            refreshed = await _mark_party_lobby_closed(guild, party["party_id"])
        except discord.NotFound:
            notice += "\n기존 공개 파티 글이나 채널은 찾을 수 없었습니다."
        except discord.HTTPException:
            notice += "\n종료는 저장됐지만 공개 파티 글을 갱신하지 못했습니다."
        else:
            if not refreshed:
                notice += "\n종료는 저장됐지만 공개 파티 글을 갱신하지 못했습니다."

    await interaction.edit_original_response(content=notice)


async def _mark_party_lobby_closed(
    guild: discord.Guild,
    party_id: int,
    *,
    reason: str = "파티가 종료되었습니다.",
) -> bool:

    lock = get_party_update_lock(guild.id, party_id)
    async with lock:
        party = parties.get_party(guild.id, party_id)
        if party is None or party["status"] != "closed":
            return False

        channel_id = party["lobby_channel_id"]
        message_id = party["lobby_message_id"]
        if channel_id is None or message_id is None:
            return False

        channel = guild.get_channel_or_thread(channel_id) or await guild.fetch_channel(channel_id)
        if not isinstance(channel, discord.abc.Messageable):
            return False

        message = await channel.fetch_message(message_id)
        await message.edit(
            content=f"**파티 #{party['party_number']}**\n{reason}",
            embed=None,
            view=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return True

@app_commands.command(name="파티목록", description="이 서버의 진행 중인 파티를 확인합니다.")
@app_commands.guild_only()

async def list_parties_command(interaction: discord.Interaction) -> None:
    guild_id = interaction.guild_id
    if guild_id is None:
        await interaction.response.send_message(
            "서버 안에서만 사용할 수 있습니다.", ephemeral=True
        )
        return

    rows = parties.list_active_parties(guild_id)
    if not rows:
        await interaction.response.send_message(
            "이 서버에 진행 중인 파티가 없습니다.", ephemeral=True
        )
        return

    view = PartyListView(guild_id, rows)
    await interaction.response.send_message(
        view.render(),
        view=view if view.page_count > 1 else None,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )

async def _close_expired_party_lobbies(client: discord.Client) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=18)).isoformat()

    for row in parties.list_parties_for_maintenance(cutoff=cutoff):
        guild_id = row["guild_id"]
        party_id = row["party_id"]

        # 참가·시간 변경·출발과 같은 잠금을 사용합니다.
        async with get_party_update_lock(guild_id, party_id):
            closed = parties.close_expired_party(guild_id, party_id, cutoff=cutoff)

        if not closed:
            continue

        guild = client.get_guild(guild_id)
        if guild is None:
            continue

        # 이 함수가 자체적으로 같은 잠금을 잡으므로 잠금 블록 밖에서 호출합니다.
        try:
            refreshed = await _mark_party_lobby_closed(
                guild,
                party_id,
                reason="모집이 종료되었습니다. (생성 후 18시간 경과)",
            )
            if not refreshed:
                logging.warning("자동 마감한 파티의 공개 글 위치가 없습니다: %s", party_id)
        except discord.HTTPException as exc:
            logging.warning("파티 자동 마감 글 갱신 실패: %s (%s)", party_id, exc)


async def run_party_maintenance(client: discord.Client) -> None:
    await client.wait_until_ready()
    await _close_expired_party_lobbies(client)

    # 재시작 직후 한 번만, 아직 진행 중인 파티의 공개 글을 복구합니다.
    for row in parties.list_parties_for_maintenance():
        guild = client.get_guild(row["guild_id"])
        if guild is None:
            continue

        party_id = row["party_id"]
        try:
            refreshed = await _refresh_active_party_lobby(guild, party_id)
            if not refreshed:
                logging.warning("복구할 파티의 공개 글 위치가 없습니다: %s", party_id)
        except discord.HTTPException as exc:
            logging.warning("파티 공개 글 복구 실패: %s (%s)", party_id, exc)

    while not client.is_closed():
        await asyncio.sleep(60)
        await client.wait_until_ready()
        await _close_expired_party_lobbies(client)

def setup(tree: app_commands.CommandTree) -> None:
    tree.add_command(create_party_command)
    tree.add_command(transfer_party_command)
    tree.add_command(close_party_command)
    tree.add_command(list_parties_command)