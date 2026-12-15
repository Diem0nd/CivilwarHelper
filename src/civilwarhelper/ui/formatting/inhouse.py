import re
import discord

from civilwarhelper import db as database
from civilwarhelper.ui.formatting.profile import _format_short_position, _format_tier_with_custom_emoji
from civilwarhelper.config.positions import POSITION_SHORT_LABEL
from civilwarhelper.ui.emojis import get_position_emoji
from civilwarhelper.ui.emojis import get_custom_emoji


def _format_participant_mention(p: dict) -> str:
    uid = int(p.get("discord_user_id", p.get("user_id", 0)))
    if uid < 0 or p.get("riot_tagline") == "GUEST":
        nick = p.get("discord_nickname") or p.get("riot_game_name") or f"게스트({abs(uid)})"
        return f"👤 **{nick}**"
    return f"<@{uid}>"

def _lol_recruitment_rank_key(tier: str | None) -> tuple[int, int]:
    ranks = (
        "IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM",
        "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER",
    )
    divisions = {"IV": 1, "III": 2, "II": 3, "I": 4, "4": 1, "3": 2, "2": 3, "1": 4}
    parts = (tier or "").strip().upper().split()

    if not parts or parts[0] not in ranks:
        return (0, 0)

    division = divisions.get(parts[1], 0) if len(parts) >= 2 else 0
    return (ranks.index(parts[0]) + 1, division)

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
        status_badge = "🟢 모집 중" if count < 10 else "🌕 모집 완료 (시작 대기 중)"
        status_header = f"{get_custom_emoji('ACivilwar', '📢')} **현재 civilwar #{civilwar_num} ({game_label}) 참가자**"
        status_line = f"상태 : {status_badge}"

    lines.extend([
        status_header,
        f"{status_line} | 주최자 : {organizer_mention} | 참가자 : **{count}/10**",
    ])

    if is_closed or session.get("status") != "open":
        return "\n".join(lines)

    preferred_time = (session.get("preferred_start_time") or "").strip()
    if preferred_time:
        preferred_time = discord.utils.escape_markdown(
            preferred_time.replace("@", "@\u200b")
        )
    else:
        preferred_time = "모이면 바로 출발"

    lines.append(f"🕒 **희망 시간** : {preferred_time}")
    header_lines_end = len(lines)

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

    participant_lines_start = len(lines)
    if participants:
        lines.append("")
        for idx, p in enumerate(participants, start=1):
            user_mention = _format_participant_mention(p)
            riot_name = p.get("riot_game_name") or "Unknown"
            riot_tag = p.get("riot_tagline") or "Unknown"
            uid = int(p.get("discord_user_id", p.get("user_id", 0)))

            if uid < 0 or riot_tag == "GUEST":
                id_badge = "**[👤 게스트]**"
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
                main_key = str(raw_main or "").strip()
                if main_key.casefold() in ("", "미정", "fill"):
                    main_pos = "▫️"
                else:
                    main_label = POSITION_SHORT_LABEL.get(main_key, main_key.upper())
                    main_pos = get_position_emoji("lol", main_label) or "▫️"

                sub_raw = str(p.get("sub_position") or "").strip()
                if sub_raw.casefold() in ("", "선택안함", "미정", "fill"):
                    pos_display = main_pos
                else:
                    sub_label = POSITION_SHORT_LABEL.get(sub_raw, sub_raw.upper())
                    sub_pos = get_position_emoji("lol", sub_label) or "▫️"
                    pos_display = f"{main_pos} / {sub_pos}"

                solo_raw = (p.get("solo_tier") or "").strip()
                flex_raw = (p.get("flex_tier") or "").strip()
                solo_key = _lol_recruitment_rank_key(solo_raw)
                flex_key = _lol_recruitment_rank_key(flex_raw)

                if solo_key == flex_key == (0, 0):
                    rank_label, rank_raw = "랭크", "Unranked"
                elif flex_key > solo_key:
                    rank_label, rank_raw = "자유", flex_raw
                else:
                    rank_label, rank_raw = "솔로", solo_raw

                rank_tier = _format_tier_with_custom_emoji(rank_raw, "lol")
                lines.append(
                    f"{idx}. {user_mention} {id_badge} "
                    f"({custom_prefix}{rank_label}:{rank_tier} | **{pos_display}**)"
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

    # 최초 모집 메시지의 @everyone 또는 역할 멘션이 붙을 공간을 남깁니다.
    limit = 1970
    result = "\n".join(lines)
    if len(result) <= limit:
        return result

    # 참가자 줄은 그대로 두고, 가장 길어질 수 있는 같은 팀 예약부터 생략합니다.
    header_lines = lines[:header_lines_end]
    participant_lines = lines[participant_lines_start:]
    result = "\n".join(header_lines + participant_lines)
    if len(result) <= limit:
        return result

    # 그래도 길면 커스텀 이모지 태그 전체를 제거합니다.
    # 참가자 이름, Riot ID, 티어 텍스트와 포지션은 그대로 둡니다.
    compact_lines = []
    for line in participant_lines:
        if game == "lol":
            # 줄 끝의 포지션 아이콘은 삭제 대신 짧은 기본 기호로 바꿉니다.
            line = re.sub(
                r" \| \*\*([^*\n]*)\*\*\)$",
                lambda match: " | **"
                + re.sub(r"<a?:[A-Za-z0-9_]+:\d+>", "▫️", match.group(1))
                + "**)",
                line,
            )

        compact_lines.append(re.sub(r"<a?:[A-Za-z0-9_]+:\d+>", "", line))

    # 예외적으로 긴 데이터에서도 마지막 참가자 줄을 중간에서 자르지 않습니다.
    return "\n".join(
        header_lines
        + ["", "ℹ️ 표시 길이 제한으로 참가자 이름만 표시합니다."]
        + [
            f"{idx}. {_format_participant_mention(p)}"
            for idx, p in enumerate(participants, start=1)
        ]
    )
