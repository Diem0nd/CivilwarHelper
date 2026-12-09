from contextlib import closing

from civilwarhelper.db.connection import get_connection


def get_recruitment_mention_role_id(guild_id: int, game: str) -> int | None:
    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT role_id
            FROM inhouse_recruitment_mentions
            WHERE guild_id = ? AND game = ?
            """,
            (guild_id, game),
        ).fetchone()

    return int(row["role_id"]) if row is not None else None


def set_recruitment_mention_role_id(
    guild_id: int,
    game: str,
    role_id: int | None,
) -> None:
    with closing(get_connection()) as conn:
        if role_id is None:
            conn.execute(
                """
                DELETE FROM inhouse_recruitment_mentions
                WHERE guild_id = ? AND game = ?
                """,
                (guild_id, game),
            )
        else:
            conn.execute(
                """
                INSERT INTO inhouse_recruitment_mentions (guild_id, game, role_id)
                VALUES (?, ?, ?)
                ON CONFLICT (guild_id, game)
                DO UPDATE SET role_id = excluded.role_id
                """,
                (guild_id, game, role_id),
            )

        conn.commit()