from contextlib import closing
from datetime import datetime, timezone

from civilwarhelper.db.connection import get_connection
from civilwarhelper.db.profiles import get_user_profile


def create_guest_profile(
    guild_id: int,
    game: str,
    guest_nickname: str,
    tier_text: str,
    position_text: str,
) -> dict:
    """서버에 없는 임시 게스트(허수아비) 프로필을 고유 음수 ID(-1001, -1002...)로 생성합니다."""
    with closing(get_connection()) as conn:
        try:
            now = datetime.now(timezone.utc).isoformat()
            row = conn.execute(
                "SELECT MIN(discord_user_id) AS min_id FROM profiles WHERE guild_id = ? AND discord_user_id < 0",
                (guild_id,),
            ).fetchone()
            min_id = row["min_id"] if row and row["min_id"] is not None else -1000
            guest_user_id = int(min_id) - 1

            clean_tier = tier_text.strip() if tier_text and tier_text.strip() else "Unranked"
            clean_pos = position_text.strip() if position_text and position_text.strip() else "미정"

            solo_tier = clean_tier if game == "lol" else None
            comp_tier = clean_tier if game != "lol" else None

            conn.execute(
                """
                INSERT INTO profiles (
                    guild_id, discord_user_id, game,
                    discord_nickname, riot_game_name, riot_tagline, server_location,
                    puuid, solo_tier, flex_tier, competitive_tier, custom_tier,
                    main_position, sub_position, created_at, updated_at, last_api_sync
                )
                VALUES (?, ?, ?, ?, ?, 'GUEST', 'Guest', NULL, ?, NULL, ?, ?, ?, NULL, ?, ?, NULL)
                """,
                (
                    guild_id,
                    guest_user_id,
                    game,
                    guest_nickname,
                    guest_nickname,
                    solo_tier,
                    comp_tier,
                    clean_tier,
                    clean_pos,
                    now,
                    now,
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    return get_user_profile(guild_id, guest_user_id, game)  # type: ignore


def get_guest_profiles(guild_id: int, game: str) -> list[dict]:
    """해당 서버 및 게임에 등록된 게스트(discord_user_id < 0) 프로필 목록을 반환합니다."""
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT
                guild_id, discord_user_id, game,
                discord_nickname, riot_game_name, riot_tagline, server_location,
                puuid, solo_tier, flex_tier, competitive_tier, custom_tier,
                main_position, sub_position, created_at, updated_at, last_api_sync
            FROM profiles
            WHERE guild_id = ? AND game = ? AND discord_user_id < 0
            ORDER BY discord_nickname COLLATE NOCASE ASC, discord_user_id DESC
            """,
            (guild_id, game),
        ).fetchall()
        return [dict(r) for r in rows]
