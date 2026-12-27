from contextlib import closing
from datetime import datetime, timezone

from civilwarhelper.db.connection import get_connection


def create_party(
    guild_id: int,
    game: str,
    leader_user_id: int,
    preferred_start_time: str | None = None,
) -> dict:
    with closing(get_connection()) as conn:
        with conn:
            # 두 사람이 동시에 파티를 만들어도 같은 번호를 받지 않게 합니다.
            conn.execute("BEGIN IMMEDIATE")

            now = datetime.now(timezone.utc).isoformat()
            number_row = conn.execute(
                """
                SELECT COALESCE(MAX(party_number), 0) + 1 AS next_number
                FROM party_sessions
                WHERE guild_id = ?
                """,
                (guild_id,),
            ).fetchone()
            party_number = number_row["next_number"]

            cursor = conn.execute(
                """
                INSERT INTO party_sessions (
                    guild_id, party_number, game, leader_user_id,
                    preferred_start_time, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    guild_id, party_number, game, leader_user_id,
                    preferred_start_time, now, now,
                ),
            )
            party_id = cursor.lastrowid

            conn.execute(
                """
                INSERT INTO party_members (
                    party_id, discord_user_id, member_type, joined_at
                )
                VALUES (?, ?, 'active', ?)
                """,
                (party_id, leader_user_id, now),
            )

            party = conn.execute(
                "SELECT * FROM party_sessions WHERE party_id = ?",
                (party_id,),
            ).fetchone()

        return dict(party)

def get_party_members(guild_id: int, party_id: int) -> list[dict]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT
                m.*,
                pr.discord_user_id IS NOT NULL AS has_game_profile,
                pr.solo_tier,
                pr.flex_tier,
                pr.competitive_tier,
                pr.custom_tier
            FROM party_members AS m
            JOIN party_sessions AS s
              ON s.party_id = m.party_id
            LEFT JOIN profiles AS pr
              ON pr.guild_id = s.guild_id
             AND pr.game = s.game
             AND pr.discord_user_id = m.discord_user_id
            WHERE s.guild_id = ? AND m.party_id = ?
            ORDER BY m.joined_at ASC, m.discord_user_id ASC
            """,
            (guild_id, party_id),
        ).fetchall()
        return [dict(row) for row in rows]


def set_party_lobby_message(
    guild_id: int,
    party_id: int,
    channel_id: int,
    message_id: int,
) -> None:
    with closing(get_connection()) as conn:
        with conn:
            conn.execute(
                """
                UPDATE party_sessions
                SET lobby_channel_id = ?, lobby_message_id = ?
                WHERE guild_id = ? AND party_id = ?
                """,
                (channel_id, message_id, guild_id, party_id),
            )

def change_party_membership(
    guild_id: int,
    party_id: int,
    user_id: int,
    *,
    join: bool,
    actor_id: int | None = None,
    is_admin: bool = False,
    registered_only: bool = False,
) -> tuple[bool, str]:
    with closing(get_connection()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            party = conn.execute(
                """
                SELECT status, leader_user_id, game
                FROM party_sessions
                WHERE guild_id = ? AND party_id = ?
                """,
                (guild_id, party_id),
            ).fetchone()

            if party is None or party["status"] != "recruiting":
                return False, "현재 모집 중인 파티가 아닙니다."

            if (
                actor_id is not None
                and actor_id != party["leader_user_id"]
                and not is_admin
            ):
                action = "추가" if join else "제외"
                return False, f"파티장 또는 서버 관리자만 다른 서버원을 {action}할 수 있습니다."
            
            member = conn.execute(
                """
                SELECT member_type FROM party_members
                WHERE party_id = ? AND discord_user_id = ?
                """,
                (party_id, user_id),
            ).fetchone()

            if join:
                if registered_only:
                    profile = conn.execute(
                        """
                        SELECT 1 FROM profiles
                        WHERE guild_id = ? AND discord_user_id = ? AND game = ?
                        """,
                        (guild_id, user_id, party["game"]),
                    ).fetchone()
                    if profile is None:
                        return False, "이 게임에 등록된 프로필이 없습니다."
                    
                if member is not None:
                    return False, "이미 이 파티에 참가 중입니다."

                count = conn.execute(
                    """
                    SELECT COUNT(*) FROM party_members
                    WHERE party_id = ? AND member_type = 'active'
                    """,
                    (party_id,),
                ).fetchone()[0]

                if count >= 5:
                    return False, "파티가 가득 찼습니다. (5/5)"

                conn.execute(
                    """
                    INSERT INTO party_members (
                        party_id, discord_user_id, member_type, joined_at
                    )
                    VALUES (?, ?, 'active', ?)
                    """,
                    (party_id, user_id, datetime.now(timezone.utc).isoformat()),
                )
                return True, "파티에 참가했습니다."

            if user_id == party["leader_user_id"]:
                if actor_id is not None:
                    return False, "파티장은 제외할 수 없습니다. 먼저 `/파티장양도`가 필요합니다."
                return False, "파티장은 먼저 `/파티장양도`로 권한을 넘겨야 합니다."

            if member is None or member["member_type"] != "active":
                return False, "이 파티에 참가 중이 아닙니다."

            conn.execute(
                """
                DELETE FROM party_members
                WHERE party_id = ? AND discord_user_id = ?
                """,
                (party_id, user_id),
            )
            return True, "파티 참가를 취소했습니다."

def get_party(guild_id: int, party_id: int) -> dict | None:
    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT * FROM party_sessions
            WHERE guild_id = ? AND party_id = ?
            """,
            (guild_id, party_id),
        ).fetchone()
        return dict(row) if row is not None else None


def update_party_preferred_start_time(
    guild_id: int,
    party_id: int,
    user_id: int,
    preferred_start_time: str | None,
    *,
    is_admin: bool,
) -> bool:
    with closing(get_connection()) as conn:
        with conn:
            result = conn.execute(
                """
                UPDATE party_sessions
                SET preferred_start_time = ?, updated_at = ?
                WHERE guild_id = ? AND party_id = ?
                  AND status = 'recruiting'
                  AND (leader_user_id = ? OR ? = 1)
                """,
                (
                    preferred_start_time,
                    datetime.now(timezone.utc).isoformat(),
                    guild_id,
                    party_id,
                    user_id,
                    int(is_admin),
                ),
            )
            return result.rowcount == 1

def finish_party_recruitment(
    guild_id: int,
    party_id: int,
    user_id: int,
    *,
    start: bool,
    is_admin: bool,
) -> dict | None:
    new_status = "started" if start else "closed"

    with closing(get_connection()) as conn:
        with conn:
            result = conn.execute(
                """
                UPDATE party_sessions
                SET status = ?, updated_at = ?
                WHERE guild_id = ? AND party_id = ?
                  AND status = 'recruiting'
                  AND (leader_user_id = ? OR ? = 1)
                """,
                (
                    new_status,
                    datetime.now(timezone.utc).isoformat(),
                    guild_id,
                    party_id,
                    user_id,
                    int(is_admin),
                ),
            )
            if result.rowcount != 1:
                return None

            if start:
                conn.execute(
                    """
                    UPDATE party_members
                    SET assigned_position = main_position
                    WHERE party_id = ? AND member_type = 'active'
                    """,
                    (party_id,),
                )

            row = conn.execute(
                "SELECT * FROM party_sessions WHERE guild_id = ? AND party_id = ?",
                (guild_id, party_id),
            ).fetchone()
            return dict(row)

def change_started_party_status(
    guild_id: int,
    party_id: int,
    user_id: int,
    *,
    reopen: bool,
    is_admin: bool,
) -> bool:
    new_status = "recruiting" if reopen else "closed"
    with closing(get_connection()) as conn:
        with conn:
            result = conn.execute(
                """
                UPDATE party_sessions
                SET status = ?, updated_at = ?
                WHERE guild_id = ? AND party_id = ?
                  AND status = 'started'
                  AND (leader_user_id = ? OR ? = 1)
                """,
                (
                    new_status,
                    datetime.now(timezone.utc).isoformat(),
                    guild_id,
                    party_id,
                    user_id,
                    int(is_admin),
                ),
            )
            return result.rowcount == 1


def join_party_reserve(
    guild_id: int, party_id: int, user_id: int
) -> tuple[bool, str]:
    with closing(get_connection()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            party = conn.execute(
                """
                SELECT status FROM party_sessions
                WHERE guild_id = ? AND party_id = ?
                """,
                (guild_id, party_id),
            ).fetchone()
            if party is None or party["status"] != "started":
                return False, "출발한 파티에만 예비 인원으로 참가할 수 있습니다."

            member = conn.execute(
                """
                SELECT member_type FROM party_members
                WHERE party_id = ? AND discord_user_id = ?
                """,
                (party_id, user_id),
            ).fetchone()
            if member is not None:
                if member["member_type"] == "active":
                    return False, "이미 현재 파티원입니다."
                return False, "이미 예비 명단에 있습니다."

            conn.execute(
                """
                INSERT INTO party_members (
                    party_id, discord_user_id, member_type, joined_at
                )
                VALUES (?, ?, 'reserve', ?)
                """,
                (party_id, user_id, datetime.now(timezone.utc).isoformat()),
            )
            return True, "예비 인원으로 참가했습니다."

def replace_party_member_with_reserve(
    guild_id: int,
    party_id: int,
    actor_id: int,
    outgoing_id: int,
    reserve_id: int,
    *,
    is_admin: bool,
) -> tuple[bool, str]:
    with closing(get_connection()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            party = conn.execute(
                """
                SELECT status, leader_user_id
                FROM party_sessions
                WHERE guild_id = ? AND party_id = ?
                """,
                (guild_id, party_id),
            ).fetchone()

            if party is None or party["status"] != "started":
                return False, "출발한 파티에서만 교체할 수 있습니다."
            if actor_id != party["leader_user_id"] and not is_admin:
                return False, "파티장 또는 서버 관리자만 교체할 수 있습니다."
            if outgoing_id == party["leader_user_id"]:
                return False, "파티장은 교체할 수 없습니다. 먼저 `/파티장양도`를 해 주세요."

            outgoing = conn.execute(
                """
                SELECT assigned_position
                FROM party_members
                WHERE party_id = ? AND discord_user_id = ? AND member_type = 'active'
                """,
                (party_id, outgoing_id),
            ).fetchone()
            reserve = conn.execute(
                """
                SELECT 1 FROM party_members
                WHERE party_id = ? AND discord_user_id = ? AND member_type = 'reserve'
                """,
                (party_id, reserve_id),
            ).fetchone()

            if outgoing is None or reserve is None:
                return False, "명단이 바뀌었습니다. 교체할 두 사람을 다시 선택해 주세요."

            conn.execute(
                "DELETE FROM party_members WHERE party_id = ? AND discord_user_id = ?",
                (party_id, outgoing_id),
            )
            conn.execute(
                """
                UPDATE party_members
                SET member_type = 'active', assigned_position = ?
                WHERE party_id = ? AND discord_user_id = ?
                """,
                (outgoing["assigned_position"], party_id, reserve_id),
            )

            return True, "예비 인원 교체를 완료했습니다."

PARTY_POSITIONS = {
    "lol": ("탑", "정글", "미드", "원딜", "서포터"),
    "valorant": ("타격대", "척후대", "전략가", "감시자", "플렉스"),
}


def update_party_member_position(
    guild_id: int,
    party_id: int,
    user_id: int,
    *,
    slot: str,
    position: str | None,
) -> tuple[bool, str]:
    column = {"main": "main_position", "sub": "sub_position"}.get(slot)
    if column is None:
        return False, "주 포지션 또는 부 포지션을 선택해 주세요."

    with closing(get_connection()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            party = conn.execute(
                """
                SELECT game, status FROM party_sessions
                WHERE guild_id = ? AND party_id = ?
                """,
                (guild_id, party_id),
            ).fetchone()

            if party is None or party["status"] != "recruiting":
                return False, "모집 중인 파티에서만 포지션을 바꿀 수 있습니다."

            if position is not None and position not in PARTY_POSITIONS[party["game"]]:
                return False, "이 게임에서 선택할 수 없는 포지션입니다."

            # column에는 위에서 정한 두 컬럼 이름만 들어갑니다.
            result = conn.execute(
                f"""
                UPDATE party_members
                SET {column} = ?
                WHERE party_id = ? AND discord_user_id = ?
                  AND member_type = 'active'
                """,
                (position, party_id, user_id),
            )
            if result.rowcount != 1:
                return False, "현재 파티원만 포지션을 설정할 수 있습니다."

            label = "주 포지션" if slot == "main" else "부 포지션"
            return True, f"{label}을(를) **{position or '미정'}**으로 설정했습니다."

def swap_party_positions(
    guild_id: int,
    party_id: int,
    actor_id: int,
    first_user_id: int,
    second_user_id: int,
    *,
    is_admin: bool,
) -> tuple[bool, str]:
    if first_user_id == second_user_id:
        return False, "서로 다른 파티원 두 명을 선택해 주세요."

    with closing(get_connection()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            party = conn.execute(
                """
                SELECT status, leader_user_id FROM party_sessions
                WHERE guild_id = ? AND party_id = ?
                """,
                (guild_id, party_id),
            ).fetchone()

            if party is None or party["status"] != "started":
                return False, "출발한 파티에서만 포지션을 바꿀 수 있습니다."
            if actor_id != party["leader_user_id"] and not is_admin:
                return False, "파티장 또는 서버 관리자만 포지션을 바꿀 수 있습니다."

            rows = conn.execute(
                """
                SELECT discord_user_id, assigned_position
                FROM party_members
                WHERE party_id = ? AND member_type = 'active'
                  AND discord_user_id IN (?, ?)
                """,
                (party_id, first_user_id, second_user_id),
            ).fetchall()

            positions = {
                row["discord_user_id"]: row["assigned_position"] for row in rows
            }
            if len(positions) != 2:
                return False, "명단이 바뀌었습니다. 현재 파티원 두 명을 다시 선택해 주세요."

            conn.executemany(
                """
                UPDATE party_members
                SET assigned_position = ?
                WHERE party_id = ? AND discord_user_id = ?
                """,
                [
                    (positions[second_user_id], party_id, first_user_id),
                    (positions[first_user_id], party_id, second_user_id),
                ],
            )
            return True, "두 파티원의 배정 포지션을 교환했습니다."

def get_registered_party_candidates(guild_id: int, party_id: int) -> list[dict]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT profile.discord_user_id, profile.discord_nickname
            FROM party_sessions AS party
            JOIN profiles AS profile
              ON profile.guild_id = party.guild_id
             AND profile.game = party.game
            WHERE party.guild_id = ? AND party.party_id = ?
              AND party.status = 'recruiting'
              AND NOT EXISTS (
                  SELECT 1 FROM party_members AS member
                  WHERE member.party_id = party.party_id
                    AND member.discord_user_id = profile.discord_user_id
              )
            ORDER BY profile.discord_nickname COLLATE NOCASE, profile.discord_user_id
            """,
            (guild_id, party_id),
        ).fetchall()
        return [dict(row) for row in rows]

def transfer_party_leadership(
    guild_id: int,
    actor_id: int,
    new_leader_id: int,
    *,
    party_number: int | None = None,
) -> tuple[dict | None, str]:
    if actor_id == new_leader_id:
        return None, "다른 현재 파티원을 선택해 주세요."

    with closing(get_connection()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                """
                SELECT * FROM party_sessions
                WHERE guild_id = ?
                  AND leader_user_id = ?
                  AND status IN ('recruiting', 'started')
                  AND (? IS NULL OR party_number = ?)
                LIMIT 2
                """,
                (guild_id, actor_id, party_number, party_number),
            ).fetchall()

            if not rows:
                return None, "본인이 파티장인 진행 중 파티를 찾지 못했습니다."
            if len(rows) > 1:
                return None, "파티가 여러 개입니다. `파티번호`를 입력해 주세요."

            party = dict(rows[0])
            party_id = party["party_id"]
            target = conn.execute(
                """
                SELECT 1 FROM party_members
                WHERE party_id = ? AND discord_user_id = ?
                  AND member_type = 'active'
                """,
                (party_id, new_leader_id),
            ).fetchone()
            if target is None:
                return None, "예비 인원이 아닌 현재 파티원에게만 양도할 수 있습니다."

            updated_at = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """
                UPDATE party_sessions
                SET leader_user_id = ?, updated_at = ?
                WHERE party_id = ?
                """,
                (new_leader_id, updated_at, party_id),
            )
            party["leader_user_id"] = new_leader_id
            party["updated_at"] = updated_at
            return party, f"파티 #{party['party_number']}의 파티장을 양도했습니다."

def close_party(
    guild_id: int,
    actor_id: int,
    *,
    party_number: int | None = None,
    is_admin: bool = False,
) -> tuple[dict | None, str]:
    with closing(get_connection()) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            if party_number is None:
                rows = conn.execute(
                    """
                    SELECT * FROM party_sessions
                    WHERE guild_id = ? AND leader_user_id = ?
                      AND status IN ('recruiting', 'started')
                    LIMIT 2
                    """,
                    (guild_id, actor_id),
                ).fetchall()
                if not rows:
                    return None, "본인이 파티장인 진행 중 파티가 없습니다."
                if len(rows) > 1:
                    return None, "파티가 여러 개입니다. `파티번호`를 입력해 주세요."
                party = dict(rows[0])
            else:
                row = conn.execute(
                    """
                    SELECT * FROM party_sessions
                    WHERE guild_id = ? AND party_number = ?
                      AND status IN ('recruiting', 'started')
                    """,
                    (guild_id, party_number),
                ).fetchone()
                if row is None:
                    return None, "해당 번호의 진행 중 파티가 없습니다."
                party = dict(row)

            if party["leader_user_id"] != actor_id and not is_admin:
                return None, "파티장 또는 서버 관리자만 종료할 수 있습니다."

            updated_at = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """
                UPDATE party_sessions
                SET status = 'closed', updated_at = ?
                WHERE guild_id = ? AND party_id = ?
                """,
                (updated_at, guild_id, party["party_id"]),
            )
            party["status"] = "closed"
            party["updated_at"] = updated_at
            return party, f"파티 #{party['party_number']}을 종료했습니다."

def list_active_parties(guild_id: int) -> list[dict]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT
                party.party_number,
                party.game,
                party.status,
                party.leader_user_id,
                party.lobby_channel_id,
                party.lobby_message_id,
                (
                    SELECT COUNT(*)
                    FROM party_members AS member
                    WHERE member.party_id = party.party_id
                      AND member.member_type = 'active'
                ) AS active_count
            FROM party_sessions AS party
            WHERE party.guild_id = ?
              AND party.status IN ('recruiting', 'started')
            ORDER BY
                CASE party.status WHEN 'recruiting' THEN 0 ELSE 1 END,
                party.party_number DESC
            """,
            (guild_id,),
        ).fetchall()
        return [dict(row) for row in rows]

def list_parties_for_maintenance(*, cutoff: str | None = None) -> list[dict]:
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT guild_id, party_id
            FROM party_sessions
            WHERE status IN ('recruiting', 'started')
              AND (? IS NULL OR (status = 'recruiting' AND created_at <= ?))
            ORDER BY party_id
            """,
            (cutoff, cutoff),
        ).fetchall()
        return [dict(row) for row in rows]


def close_expired_party(guild_id: int, party_id: int, *, cutoff: str) -> bool:
    with closing(get_connection()) as conn:
        with conn:
            result = conn.execute(
                """
                UPDATE party_sessions
                SET status = 'closed', updated_at = ?
                WHERE guild_id = ? AND party_id = ?
                  AND status = 'recruiting'
                  AND created_at <= ?
                """,
                (datetime.now(timezone.utc).isoformat(), guild_id, party_id, cutoff),
            )
            return result.rowcount == 1