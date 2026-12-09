from contextlib import closing

from civilwarhelper.db.connection import get_connection


def set_inhouse_voice_channels(
    guild_id: int,
    game: str,
    red_channel_id: int,
    blue_channel_id: int,
) -> None:
    with closing(get_connection()) as conn:
        conn.execute(
            """
            INSERT INTO inhouse_voice_channels (
                guild_id, game, red_channel_id, blue_channel_id
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT (guild_id, game) DO UPDATE SET
                red_channel_id = excluded.red_channel_id,
                blue_channel_id = excluded.blue_channel_id
            """,
            (guild_id, game, red_channel_id, blue_channel_id),
        )
        conn.commit()


def get_effective_inhouse_voice_channels(
    guild_id: int,
    game: str,
) -> tuple[str, int, int] | None:
    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT game, red_channel_id, blue_channel_id
            FROM inhouse_voice_channels
            WHERE guild_id = ? AND game IN ('all', ?)
            ORDER BY CASE WHEN game = 'all' THEN 0 ELSE 1 END
            LIMIT 1
            """,
            (guild_id, game),
        ).fetchone()

    if row is None:
        return None

    return str(row["game"]), int(row["red_channel_id"]), int(row["blue_channel_id"])


def reset_inhouse_voice_channels(guild_id: int, game: str | None) -> None:
    with closing(get_connection()) as conn:
        if game is None:
            conn.execute(
                "DELETE FROM inhouse_voice_channels WHERE guild_id = ?",
                (guild_id,),
            )
        else:
            conn.execute(
                "DELETE FROM inhouse_voice_channels WHERE guild_id = ? AND game = ?",
                (guild_id, game),
            )
        conn.commit()