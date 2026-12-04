from civilwarhelper import db as database
from civilwarhelper.ui.formatting.profile import _format_short_position, _format_tier_with_custom_emoji
from civilwarhelper.ui.emojis import get_custom_emoji


def _format_participant_mention(p: dict) -> str:
    uid = int(p.get("discord_user_id", p.get("user_id", 0)))
    if uid < 0 or p.get("riot_tagline") == "GUEST":
        nick = p.get("discord_nickname") or p.get("riot_game_name") or f"게스트({abs(uid)})"
        return f"🤖 **{nick}**"
    return f"<@{uid}>"


def format_inhouse_session_detail(
    session: dict,
    participants: list[dict],
    is_closed: bool = False,
    closed_reason: str = "모집 종료",
) -> str:
    civilwar_num = session["civilwar_number"]
    game = session["game"]
    game_label = "League of Legends" if game == "lol" else "VALORANT"
    organizer_mention = f"<@{session['organizer_user_id']}>"
    count = len(participants)

    lines: list[str] = []
    if is_closed or session.get("status") != "open":
        status_header = f"🛑 **[{closed_reason}] civilwar #{civilwar_num} ({game_label})**"
        status_line = f"상태 : **{closed_reason}**"
    else:
        lines.append("@everyone")
        status_badge = "🟢 모집 중" if count < 10 else "🌕 모집 완료 (시작 대기 중)"
        status_header = f"{get_custom_emoji('ACivilwar', '📢')} **현재 civilwar #{civilwar_num} ({game_label}) 참가자**"
        status_line = f"상태 : {status_badge}"

    lines.extend([
        status_header,
        f"{status_line} | 주최자 : {organizer_mention} | 참가자 : **{count}/10**",
    ])

    team_groups = database.get_session_team_groups(session["guild_id"], session["session_id"])
    if team_groups:
        uid_to_name = {
            int(p.get("discord_user_id", p.get("user_id", 0))): _format_participant_mention(p)
            for p in participants
        }
        group_strs = [
            f"`그룹{i}`(" + ", ".join(uid_to_name.get(int(u), f"<@{u}>") for u in g) + ")"
            for i, g in enumerate(team_groups, 1)
        ]
        lines.append("🙌 **같은 팀 예약** : " + " / ".join(group_strs))

    if participants:
        lines.append("")
        for idx, p in enumerate(participants, start=1):
            user_mention = _format_participant_mention(p)
            riot_name = p.get("riot_game_name") or "Unknown"
            riot_tag = p.get("riot_tagline") or "Unknown"
            uid = int(p.get("discord_user_id", p.get("user_id", 0)))

            if uid < 0 or riot_tag == "GUEST":
                id_badge = "**[🤖 게스트]**"
            elif riot_tag == "NEWBIE":
                id_badge = "**[🌱 뉴비]**"
            else:
                id_badge = f"`{riot_name}#{riot_tag}`"

            custom_raw = (p.get("custom_tier") or "").strip()
            custom_prefix = (
                f"체감:{_format_tier_with_custom_emoji(custom_raw, game)} | "
                if custom_raw
                else ""
            )

            if game == "lol":
                raw_main = p.get("preferred_position") or p.get("main_position")
                if not raw_main or str(raw_main).strip() in ("미정", "Fill"):
                    main_pos = "미정"
                else:
                    main_pos = _format_short_position(raw_main, game)

                sub_raw = (p.get("sub_position") or "").strip()
                pos_display = (
                    f"{main_pos}/{_format_short_position(sub_raw, game)}"
                    if sub_raw and sub_raw not in ("선택안함", "미정")
                    else main_pos
                )

                solo_tier = _format_tier_with_custom_emoji(p.get("solo_tier"), "lol")
                flex_tier = _format_tier_with_custom_emoji(p.get("flex_tier"), "lol")
                lines.append(
                    f"{idx}. {user_mention} {id_badge} "
                    f"({custom_prefix}솔로:{solo_tier} / 자유:{flex_tier} | **{pos_display}**)"
                )
            else:
                # 발로란트 내전: 역할 분담 없이 티어만 깔끔하게 표시
                comp_tier = _format_tier_with_custom_emoji(p.get("competitive_tier"), "valorant")
                lines.append(
                    f"{idx}. {user_mention} {id_badge} "
                    f"({custom_prefix}티어:{comp_tier})"
                )
    elif not is_closed:
        lines.append(f"\n{get_custom_emoji('AThinking', 'ℹ️')} 아직 참가자가 없습니다. 아래 [🎮 내전 참가] 버튼을 눌러 참여하세요!*")

    result = "\n".join(lines)
    # 디스코드 메시지 2000자 제한 방어
    if len(result) > 1990:
        result = result[:1985] + "\n..."
    return result
