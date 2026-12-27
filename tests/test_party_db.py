import sqlite3
from contextlib import closing
import pytest

from civilwarhelper.db import parties, schema


@pytest.fixture
def connect_to_test_db(tmp_path, monkeypatch):
    def connect():
        conn = sqlite3.connect(tmp_path / "party-test.sqlite3")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    monkeypatch.setattr(schema, "get_connection", connect)
    monkeypatch.setattr(parties, "get_connection", connect)
    schema.initialize_database()
    return connect

def test_create_party_adds_leader_as_active_member(connect_to_test_db):


    party = parties.create_party(100, "lol", 200, "오늘 오후 9시")
    second_party = parties.create_party(100, "valorant", 201)
    other_server_party = parties.create_party(101, "lol", 202)

    assert party["status"] == "recruiting"
    assert party["preferred_start_time"] == "오늘 오후 9시"
    assert party["party_number"] == 1
    assert second_party["party_number"] == 2
    assert other_server_party["party_number"] == 1

    with closing(connect_to_test_db()) as conn:
        members = conn.execute(
            """
            SELECT discord_user_id, member_type
            FROM party_members
            WHERE party_id = ?
            """,
            (party["party_id"],),
        ).fetchall()

    assert [tuple(member) for member in members] == [(200, "active")]

def test_party_rejects_sixth_member_and_fills_vacancy(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200)["party_id"]

    # 파티장 1명 + 추가 참가자 4명 = 5명
    for user_id in (201, 202, 203, 204):
        success, _ = parties.change_party_membership(100, party_id, user_id, join=True)
        assert success

    success, _ = parties.change_party_membership(100, party_id, 205, join=True)
    assert not success
    assert len(parties.get_party_members(100, party_id)) == 5

    # 한 사람이 나가면 빈자리에 다른 사람이 들어갈 수 있습니다.
    success, _ = parties.change_party_membership(100, party_id, 201, join=False)
    assert success

    success, _ = parties.change_party_membership(100, party_id, 205, join=True)
    assert success

    member_ids = {
        member["discord_user_id"]
        for member in parties.get_party_members(100, party_id)
    }
    assert member_ids == {200, 202, 203, 204, 205}


def test_party_rejects_duplicate_join(connect_to_test_db):
    party_id = parties.create_party(100, "valorant", 200)["party_id"]

    success, _ = parties.change_party_membership(100, party_id, 201, join=True)
    assert success

    success, _ = parties.change_party_membership(100, party_id, 201, join=True)
    assert not success

    members = parties.get_party_members(100, party_id)
    assert [member["discord_user_id"] for member in members].count(201) == 1


def test_party_leader_cannot_leave_before_transfer(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200)["party_id"]

    success, notice = parties.change_party_membership(100, party_id, 200, join=False)

    assert not success
    assert "/파티장양도" in notice
    members = parties.get_party_members(100, party_id)
    assert [member["discord_user_id"] for member in members] == [200]

@pytest.mark.parametrize(
    ("start", "actor_id", "is_admin", "expected_status"),
    [
        (True, 200, False, "started"),
        (False, 201, True, "closed"),
    ],
)
def test_only_authorized_user_can_finish_recruitment(
    connect_to_test_db, start, actor_id, is_admin, expected_status
):
    party_id = parties.create_party(100, "lol", 200)["party_id"]

    assert parties.finish_party_recruitment(
        100, party_id, 201, start=start, is_admin=False
    ) is None
    assert parties.get_party(100, party_id)["status"] == "recruiting"

    result = parties.finish_party_recruitment(
        100, party_id, actor_id, start=start, is_admin=is_admin
    )
    assert result is not None
    assert result["status"] == expected_status
    assert parties.get_party(100, party_id)["status"] == expected_status

    assert parties.finish_party_recruitment(
        100, party_id, 200, start=not start, is_admin=False
    ) is None

def test_reserve_join_requires_started_party_and_rejects_duplicates(connect_to_test_db):
    party_id = parties.create_party(100, "valorant", 200)["party_id"]

    assert not parties.join_party_reserve(100, party_id, 201)[0]

    assert parties.finish_party_recruitment(
        100, party_id, 200, start=True, is_admin=False
    ) is not None

    assert not parties.join_party_reserve(100, party_id, 200)[0]
    assert not parties.join_party_reserve(101, party_id, 201)[0]
    assert parties.join_party_reserve(100, party_id, 201)[0]
    assert not parties.join_party_reserve(100, party_id, 201)[0]

    members = parties.get_party_members(100, party_id)
    assert {m["discord_user_id"]: m["member_type"] for m in members} == {
        200: "active",
        201: "reserve",
    }

def test_reopen_preserves_members_and_disband_closes_party(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200, "오늘 오후 9시")["party_id"]
    assert parties.finish_party_recruitment(
        100, party_id, 200, start=True, is_admin=False
    ) is not None
    assert parties.join_party_reserve(100, party_id, 201)[0]
    before = parties.get_party_members(100, party_id)

    assert not parties.change_started_party_status(
        100, party_id, 201, reopen=True, is_admin=False
    )
    assert parties.change_started_party_status(
        100, party_id, 200, reopen=True, is_admin=False
    )
    party = parties.get_party(100, party_id)
    assert party["status"] == "recruiting"
    assert party["preferred_start_time"] == "오늘 오후 9시"
    assert parties.get_party_members(100, party_id) == before

    assert parties.finish_party_recruitment(
        100, party_id, 200, start=True, is_admin=False
    ) is not None
    assert parties.change_started_party_status(
        100, party_id, 202, reopen=False, is_admin=True
    )
    assert parties.get_party(100, party_id)["status"] == "closed"
    assert not parties.join_party_reserve(100, party_id, 203)[0]

def test_reserve_replacement_removes_outgoing_member(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200)["party_id"]
    assert parties.change_party_membership(100, party_id, 201, join=True)[0]
    assert parties.finish_party_recruitment(
        100, party_id, 200, start=True, is_admin=False
    ) is not None
    assert parties.join_party_reserve(100, party_id, 202)[0]

    assert parties.replace_party_member_with_reserve(
        100, party_id, 200, 201, 202, is_admin=False
    )[0]

    members = parties.get_party_members(100, party_id)
    assert {member["discord_user_id"]: member["member_type"] for member in members} == {
        200: "active",
        202: "active",
    }
    assert parties.join_party_reserve(100, party_id, 201)[0]


def test_reserve_replacement_checks_permission_and_protects_leader(connect_to_test_db):
    party_id = parties.create_party(100, "valorant", 200)["party_id"]
    assert parties.change_party_membership(100, party_id, 201, join=True)[0]
    assert parties.finish_party_recruitment(
        100, party_id, 200, start=True, is_admin=False
    ) is not None
    assert parties.join_party_reserve(100, party_id, 202)[0]
    before = parties.get_party_members(100, party_id)

    assert not parties.replace_party_member_with_reserve(
        100, party_id, 201, 201, 202, is_admin=False
    )[0]
    assert not parties.replace_party_member_with_reserve(
        100, party_id, 203, 200, 202, is_admin=True
    )[0]
    assert not parties.replace_party_member_with_reserve(
        100, party_id, 200, 201, 999, is_admin=False
    )[0]
    assert parties.get_party_members(100, party_id) == before

    assert parties.replace_party_member_with_reserve(
        100, party_id, 203, 201, 202, is_admin=True
    )[0]

@pytest.mark.parametrize(
    ("game", "main", "sub", "wrong_position"),
    [
        ("lol", "탑", "정글", "타격대"),
        ("valorant", "플렉스", "감시자", "미드"),
    ],
)
def test_party_member_position_rules(
    connect_to_test_db, game, main, sub, wrong_position
):
    party_id = parties.create_party(100, game, 200)["party_id"]

    def set_position(user_id, slot, position):
        return parties.update_party_member_position(
            100, party_id, user_id, slot=slot, position=position
        )[0]

    assert not set_position(201, "main", main)
    assert not set_position(200, "main", wrong_position)
    assert set_position(200, "main", main)
    assert set_position(200, "sub", sub)

    member = parties.get_party_members(100, party_id)[0]
    assert (member["main_position"], member["sub_position"]) == (main, sub)

    assert set_position(200, "sub", None)
    member = parties.get_party_members(100, party_id)[0]
    assert (member["main_position"], member["sub_position"]) == (main, None)

    assert parties.finish_party_recruitment(
        100, party_id, 200, start=True, is_admin=False
    ) is not None
    assert not set_position(200, "main", None)

def test_swap_party_positions_changes_only_assignments(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200)["party_id"]
    assert parties.change_party_membership(100, party_id, 201, join=True)[0]
    assert parties.update_party_member_position(
        100, party_id, 200, slot="main", position="탑"
    )[0]
    assert parties.update_party_member_position(
        100, party_id, 201, slot="sub", position="정글"
    )[0]

    assert parties.finish_party_recruitment(
        100, party_id, 200, start=True, is_admin=False
    ) is not None
    assert parties.join_party_reserve(100, party_id, 202)[0]

    assert not parties.swap_party_positions(
        100, party_id, 201, 200, 201, is_admin=False
    )[0]
    assert not parties.swap_party_positions(
        100, party_id, 200, 200, 202, is_admin=False
    )[0]
    assert parties.swap_party_positions(
        100, party_id, 200, 200, 201, is_admin=False
    )[0]

    members = {
        member["discord_user_id"]: member
        for member in parties.get_party_members(100, party_id)
    }
    assert members[200]["assigned_position"] is None
    assert members[200]["main_position"] == "탑"
    assert members[201]["assigned_position"] == "탑"
    assert members[201]["main_position"] is None
    assert members[201]["sub_position"] == "정글"

def test_add_server_member_checks_permission_and_capacity(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200)["party_id"]
    assert parties.change_party_membership(100, party_id, 201, join=True)[0]

    def add_member(actor_id, target_id, *, is_admin=False):
        return parties.change_party_membership(
            100,
            party_id,
            target_id,
            join=True,
            actor_id=actor_id,
            is_admin=is_admin,
        )[0]

    assert not add_member(201, 202)  # 일반 참가자
    assert add_member(200, 202)     # 파티장
    assert not add_member(200, 202)  # 중복 추가
    assert add_member(210, 203, is_admin=True)  # 서버 관리자
    assert add_member(200, 204)
    assert not add_member(210, 205, is_admin=True)  # 5명 제한

    assert {
        member["discord_user_id"]
        for member in parties.get_party_members(100, party_id)
    } == {200, 201, 202, 203, 204}

def test_registered_party_candidates_and_addition(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200)["party_id"]

    with closing(connect_to_test_db()) as conn:
        with conn:
            conn.executemany(
                """
                INSERT INTO profiles (
                    guild_id, discord_user_id, game, discord_nickname,
                    riot_game_name, riot_tagline, server_location,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, 'Test', 'KR1', 'kr', 'test', 'test')
                """,
                [
                    (100, 200, "lol", "파티장"),
                    (100, 201, "lol", "추가 가능"),
                    (100, 202, "valorant", "다른 게임"),
                    (101, 203, "lol", "다른 서버"),
                ],
            )

    def candidate_ids():
        return [
            row["discord_user_id"]
            for row in parties.get_registered_party_candidates(100, party_id)
        ]

    def add_registered(actor_id, target_id):
        return parties.change_party_membership(
            100,
            party_id,
            target_id,
            join=True,
            actor_id=actor_id,
            registered_only=True,
        )[0]

    assert candidate_ids() == [201]
    assert not add_registered(202, 201)
    assert not add_registered(200, 202)
    assert not add_registered(200, 203)
    assert add_registered(200, 201)
    assert candidate_ids() == []

def test_remove_party_member_checks_permissions_and_protects_leader(connect_to_test_db):
    party_id = parties.create_party(100, "lol", 200)["party_id"]
    assert parties.change_party_membership(100, party_id, 201, join=True)[0]
    assert parties.change_party_membership(100, party_id, 202, join=True)[0]

    def remove(actor_id, target_id, *, is_admin=False):
        return parties.change_party_membership(
            100,
            party_id,
            target_id,
            join=False,
            actor_id=actor_id,
            is_admin=is_admin,
        )[0]

    assert not remove(201, 202)  # 일반 파티원은 다른 사람을 제외할 수 없음
    assert not remove(999, 200, is_admin=True)  # 관리자도 파티장은 제외할 수 없음
    assert remove(200, 201)  # 파티장
    assert not remove(200, 201)  # 이미 제외된 사람
    assert remove(999, 202, is_admin=True)  # 서버 관리자
    assert [
        member["discord_user_id"]
        for member in parties.get_party_members(100, party_id)
    ] == [200]

@pytest.mark.parametrize("started", [False, True])
def test_party_leader_transfer_preserves_roster(connect_to_test_db, started):
    party_id = parties.create_party(100, "lol", 200)["party_id"]
    assert parties.change_party_membership(100, party_id, 201, join=True)[0]

    if started:
        assert parties.finish_party_recruitment(
            100, party_id, 200, start=True, is_admin=False
        ) is not None
        assert parties.join_party_reserve(100, party_id, 202)[0]
        assert parties.transfer_party_leadership(100, 200, 202)[0] is None

    before = parties.get_party_members(100, party_id)
    assert parties.transfer_party_leadership(100, 201, 200)[0] is None

    updated, _ = parties.transfer_party_leadership(100, 200, 201)
    assert updated is not None
    assert parties.get_party(100, party_id)["leader_user_id"] == 201
    assert parties.get_party_members(100, party_id) == before

    if not started:
        assert not parties.change_party_membership(100, party_id, 201, join=False)[0]
        assert parties.change_party_membership(100, party_id, 200, join=False)[0]

def test_party_leader_transfer_requires_number_when_ambiguous(connect_to_test_db):
    first = parties.create_party(100, "lol", 200)
    second = parties.create_party(100, "valorant", 200)
    assert parties.change_party_membership(100, second["party_id"], 201, join=True)[0]

    updated, notice = parties.transfer_party_leadership(100, 200, 201)
    assert updated is None
    assert "파티번호" in notice

    updated, _ = parties.transfer_party_leadership(
        100, 200, 201, party_number=second["party_number"]
    )
    assert updated is not None
    assert updated["party_id"] == second["party_id"]
    assert parties.get_party(100, first["party_id"])["leader_user_id"] == 200

def test_party_leader_can_close_own_recruiting_party(connect_to_test_db):
    party = parties.create_party(100, "lol", 200)

    assert parties.close_party(
        100, 201, party_number=party["party_number"]
    )[0] is None
    assert parties.get_party(100, party["party_id"])["status"] == "recruiting"

    closed, _ = parties.close_party(100, 200)
    assert closed is not None
    assert parties.get_party(100, party["party_id"])["status"] == "closed"
    assert parties.close_party(100, 200, party_number=party["party_number"])[0] is None


def test_party_close_requires_number_for_multiple_parties_or_admin(connect_to_test_db):
    recruiting = parties.create_party(100, "lol", 200)
    started = parties.create_party(100, "valorant", 200)
    assert parties.finish_party_recruitment(
        100, started["party_id"], 200, start=True, is_admin=False
    ) is not None

    closed, notice = parties.close_party(100, 200)
    assert closed is None
    assert "파티번호" in notice

    assert parties.close_party(100, 999, is_admin=True)[0] is None

    closed, _ = parties.close_party(
        100, 999, party_number=started["party_number"], is_admin=True
    )
    assert closed is not None
    assert parties.get_party(100, started["party_id"])["status"] == "closed"
    assert parties.get_party(100, recruiting["party_id"])["status"] == "recruiting"

def test_party_list_shows_only_active_parties_in_server(connect_to_test_db):
    started = parties.create_party(100, "valorant", 200)
    older_recruiting = parties.create_party(100, "lol", 201)
    newer_recruiting = parties.create_party(100, "lol", 202)
    closed = parties.create_party(100, "lol", 203)
    parties.create_party(101, "lol", 204)

    assert parties.change_party_membership(
        100, started["party_id"], 205, join=True
    )[0]
    assert parties.finish_party_recruitment(
        100, started["party_id"], 200, start=True, is_admin=False
    ) is not None
    assert parties.join_party_reserve(100, started["party_id"], 206)[0]
    assert parties.close_party(
        100, 203, party_number=closed["party_number"]
    )[0] is not None

    rows = parties.list_active_parties(100)
    assert [
        (row["party_number"], row["status"], row["active_count"])
        for row in rows
    ] == [
        (newer_recruiting["party_number"], "recruiting", 1),
        (older_recruiting["party_number"], "recruiting", 1),
        (started["party_number"], "started", 2),
    ]

def test_party_expiry_closes_only_overdue_recruitment(connect_to_test_db):
    expired = parties.create_party(100, "lol", 200)
    fresh = parties.create_party(100, "lol", 201)
    started = parties.create_party(100, "valorant", 202)

    cutoff = "2026-01-01T00:00:00+00:00"

    with closing(connect_to_test_db()) as conn:
        with conn:
            conn.executemany(
                "UPDATE party_sessions SET created_at = ? WHERE party_id = ?",
                [
                    (cutoff, expired["party_id"]),
                    ("2026-01-01T00:00:01+00:00", fresh["party_id"]),
                    (cutoff, started["party_id"]),
                ],
            )

    assert [
        row["party_id"] for row in parties.list_parties_for_maintenance(cutoff=cutoff)
    ] == [expired["party_id"], started["party_id"]]

    # 후보를 읽은 뒤 출발한 파티는 자동 마감 대상에서 제외됩니다.
    assert parties.finish_party_recruitment(
        100, started["party_id"], 202, start=True, is_admin=False
    ) is not None
    assert not parties.close_expired_party(100, started["party_id"], cutoff=cutoff)
    assert not parties.close_expired_party(100, fresh["party_id"], cutoff=cutoff)

    assert parties.close_expired_party(100, expired["party_id"], cutoff=cutoff)
    assert not parties.close_expired_party(100, expired["party_id"], cutoff=cutoff)
    assert parties.get_party(100, expired["party_id"])["status"] == "closed"
    assert [
        row["party_id"] for row in parties.list_parties_for_maintenance()
    ] == [fresh["party_id"], started["party_id"]]