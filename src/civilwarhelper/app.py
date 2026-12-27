import logging

import asyncio
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands

from civilwarhelper import db as database
from civilwarhelper.commands import admin, general, guestprofile, inhouse, party, profile
from civilwarhelper.config.positions import LOL_STANDARD_POSITIONS, VAL_STANDARD_POSITIONS
from civilwarhelper.config.settings import DISCORD_TOKEN, TEST_GUILD_IDS
from civilwarhelper.ui.emojis import load_custom_emojis
from civilwarhelper.ui.lobby import mark_lobby_message_closed
from civilwarhelper.ui.views.recruitment import InhouseRecruitmentView
from civilwarhelper.ui.views.team_manage import InhouseTeamManageView


class CivilwarHelper(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.command_tree = self.tree

    async def setup_hook(self):
        if TEST_GUILD_IDS:
            for gid in TEST_GUILD_IDS:
                guild = discord.Object(id=gid)
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
                print(f"테스트 서버({gid}) 커맨드 동기화 완료")
            self.tree.clear_commands(guild=None)
            await self.tree.sync()
            print("글로벌 중복 커맨드 정리 완료")
        else:
            await self.tree.sync()
            print("글로벌 커맨드 동기화 완료")


bot = CivilwarHelper()


async def restore_lobby_view(guild: discord.Guild, session: dict) -> None:
    # 봇 재시작 시 열려있는 내전 메시지에 버튼/셀렉트 다시 연결
    message_id = session.get("lobby_message_id")
    channel_id = session.get("lobby_channel_id")
    if not message_id or not channel_id:
        return

    session_id = int(session["session_id"])
    participants = database.get_inhouse_participants_with_profiles(guild.id, session_id)

    if session.get("match_started"):
        positions = LOL_STANDARD_POSITIONS if session["game"] == "lol" else VAL_STANDARD_POSITIONS
        view = InhouseTeamManageView(
            guild_id=guild.id,
            session=session,
            participants=participants,
            balance_settings=database.get_session_balance_settings(guild.id, session_id, positions),
        )
    else:
        view = InhouseRecruitmentView(
            guild_id=guild.id,
            session=session,
            participant_count=len(participants),
        )

    bot.add_view(view, message_id=int(message_id))

    try:
        channel = guild.get_channel(int(channel_id)) or await guild.fetch_channel(int(channel_id))
        if not isinstance(channel, discord.abc.Messageable):
            return
        msg = await channel.fetch_message(int(message_id))
        await msg.edit(view=view)
    except discord.HTTPException as e:
        logging.debug("로비 뷰 갱신 실패 (session=%s): %s", session_id, e)

async def auto_close_expired_inhouse_sessions() -> None:
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            now = datetime.now(timezone.utc)
            for guild in bot.guilds:
                for session in database.get_active_inhouse_sessions(guild.id):
                    # 이미 게임이 시작된 내전은 자동 종료하지 않음
                    if session.get("match_started"):
                        continue

                    created_at_str = session.get("created_at")
                    if not created_at_str:
                        continue

                    try:
                        created_at = datetime.fromisoformat(created_at_str)
                        if created_at.tzinfo is None:
                            created_at = created_at.replace(tzinfo=timezone.utc)
                    except ValueError:
                        continue

                    # 생성 후 18시간이 지났으면 자동 종료
                    if now - created_at >= timedelta(hours=18):
                        session_id = int(session["session_id"])
                        participants = database.get_inhouse_participants_with_profiles(guild.id, session_id)
                        deleted = database.delete_inhouse_session(guild.id, session_id)
                        if deleted:
                            await mark_lobby_message_closed(
                                guild=guild,
                                session=session,
                                participants=participants,
                                reason="모집 종료 (18시간 경과 자동 종료)",
                            )
                            logging.info(
                                "18시간 경과로 내전 자동 종료 완료 (guild=%s, civilwar #%s)",
                                guild.id,
                                session.get("civilwar_number"),
                            )
        except Exception:
            logging.exception("18시간 경과 내전 자동 종료 작업 중 오류 발생")

        # 1시간(3600초)마다 반복 확인
        await asyncio.sleep(3600)

async def on_ready():
    await load_custom_emojis(bot)
    if not getattr(bot, "_recruitment_views_registered", False):
        for guild in bot.guilds:
            for session in database.get_active_inhouse_sessions(guild.id):
                try:
                    await restore_lobby_view(guild, session)
                except Exception:
                    logging.exception("로비 뷰 복원 실패 (session=%s)", session.get("session_id"))
        bot._recruitment_views_registered = True
        asyncio.create_task(auto_close_expired_inhouse_sessions())
        asyncio.create_task(party.run_party_maintenance(bot))
    print(f"로그인 완료: {bot.user}")


async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError,
):
    orig = getattr(error, "original", error)
    print(f"[명령어 오류] {orig!r}")

    msg = "명령어 처리 중 오류가 발생했습니다. 콘솔 로그를 확인해 주세요."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except discord.HTTPException as e:
        print(f"오류 응답 전송 실패: {e!r}")


bot.event(on_ready)
bot.tree.error(on_app_command_error)
for _mod in (general, profile, guestprofile, inhouse, party, admin):
    _mod.setup(bot.tree)


def main() -> None:
    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_TOKEN 환경변수가 없습니다.")

    database.initialize_database()
    bot.run(DISCORD_TOKEN)
