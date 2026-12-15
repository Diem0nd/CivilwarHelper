import discord

from civilwarhelper import db as database
from civilwarhelper.config.games import draft_rule_name
from civilwarhelper.config.positions import LOL_STANDARD_POSITIONS, POSITION_SHORT_LABEL, VAL_STANDARD_POSITIONS
from civilwarhelper.services.balance import _extract_player_tier_and_score, _get_comparison_symbol
from civilwarhelper.services.team_names import SESSION_CUSTOM_TEAM_NAMES
from civilwarhelper.ui.emojis import get_custom_emoji, get_position_emoji, get_tier_emoji
from civilwarhelper.services.val_map import get_or_assign_valorant_map


def format_fearless_section(
    guild_id: int,
    session_id: int,
    game: str = "lol",
    is_finished: bool = False,
) -> str:
    state = database.get_fearless_state(guild_id, session_id)
    current_set = state["current_set"]
    results_data: dict = state.get("results", {})

    red_wins = sum(1 for v in results_data.values() if v == "RED")
    blue_wins = sum(1 for v in results_data.values() if v == "BLUE")

    playing_emoji = get_custom_emoji("APlaying", "🔥")
    win_emoji = get_custom_emoji("AWin", "WIN")
    fearless_emoji = get_custom_emoji("AFearless", "⛔")

    if is_finished:
        done = [int(k) for k in results_data if str(k).isdigit()]
        final_cnt = max(done) if done else 0
        status_line = f"{playing_emoji} **진행 결과 : {final_cnt}세트 (SCORE {red_wins} : {blue_wins})**"
    else:
        status_line = f"{playing_emoji} **현재 진행도 : {current_set}세트 (SCORE {red_wins} : {blue_wins})**"

    lines = ["", status_line]

    for s_num in sorted(results_data.keys(), key=int):
        sq = "🟥" if results_data[s_num] == "RED" else "🟦"
        lines.append(f"└ {s_num}세트 : {sq} {win_emoji}")

    rule = draft_rule_name(game)
    lines.append("")
    if not state["enabled"]:
        lines.append(f"{fearless_emoji} **{rule} : OFF**")
        return "\n".join(lines)

    lines.append(f"{fearless_emoji} **{rule} : ON**")
    sets_data: dict = state["sets"]

    for set_num in sorted(sets_data.keys(), key=int):
        rec = sets_data[set_num]
        if game != "lol":
            maps_str = ", ".join(rec.get("maps", [])) or "없음"
            line = f"{set_num}세트 맵 밴 : 🗺️ - ({maps_str})"
            if rec.get("extra"):
                line += f" / 🚫 - ({', '.join(rec['extra'])})"
            lines.append(line)
            continue

        red_str = ", ".join(rec.get("red", [])) or "없음"
        blue_str = ", ".join(rec.get("blue", [])) or "없음"
        line = f"{set_num}세트 피어리스 : 🟥 - ({red_str}) / 🟦 - ({blue_str})"
        if rec.get("extra"):
            line += f" / 🚫 - ({', '.join(rec['extra'])})"
        lines.append(line)

    return "\n".join(lines)


def _fit_board_field(text: str) -> str:
    """임베드 필드가 길면 이모지나 멘션 태그를 자르지 않고 줄 단위로 생략합니다."""
    text = text.strip()
    if not text:
        return "없음"
    if len(text) <= 1024:
        return text

    notice = "… 나머지 내용은 표시 길이 제한으로 생략했습니다."
    lines = []
    used = len(notice)
    for line in text.splitlines():
        if used + len(line) + 1 > 1024:
            break
        lines.append(line)
        used += len(line) + 1

    return "\n".join([*lines, notice])


def format_matchmaking_embed(
    session: dict,
    participants: list[dict],
    balance_settings: dict[str, str] | None = None,
    is_finished: bool = False,
) -> discord.Embed:
    # 기존 호출부와 인자를 맞춥니다. 점수 계산은 기존과 같은 함수를 사용합니다.
    game = session.get("game", "lol")
    is_lol = game == "lol"
    guild_id = session.get("guild_id", 0)
    session_id = session["session_id"]
    civilwar_number = session.get("civilwar_number") or session_id

    custom_names = SESSION_CUSTOM_TEAM_NAMES.get((guild_id, session_id), {})
    red_name = custom_names.get("RED") or "RED 팀"
    blue_name = custom_names.get("BLUE") or "BLUE 팀"

    status = "종료" if is_finished else "진행 중"
    description = [
        f"경기 상태 : **{status}**",
        f"주최자 : <@{session['organizer_user_id']}>",
        f"참가 인원 : **{len(participants)}/10**",
    ]

    if not is_lol:
        current_map = get_or_assign_valorant_map(guild_id, session_id, reroll=False)
        if current_map is None:
            description.append("🗺️ 이번 세트 배정 맵 : 추첨 가능한 맵이 없습니다.")
        else:
            description.append(f"🗺️ 이번 세트 배정 맵 : **{current_map}**")

    embed = discord.Embed(
        title="LEAGUE OF LEGENDS CIVILWAR" if is_lol else "VALORANT CIVILWAR",
        color=0xEDDC91 if is_lol else 0xFF4655,
        description="\n".join(description),
    )
    embed.set_author(
        name="내전이 종료되었습니다." if is_finished else "내전이 진행 중입니다."
    )
    embed.set_thumbnail(
        url=(
            "https://cdn.discordapp.com/attachments/588007251130843144/"
            "1580405393782218894/d1b11d5e4dbae547ac0d651476cec488.jpg"
            "?ex=6b1b5ab8&is=6b1a0938"
            "&hm=92272b5ecd20943584b7e60420d4585b2ab72d51627233a6fc4c28326e029273&"
            if is_lol else
            "https://cdn.discordapp.com/attachments/588007251130843144/"
            "1580245491671896114/0e1e29a7c6ddb918.png"
            "?ex=6b1ac5cc&is=6b19744c"
            "&hm=c4fbe84a3f1c4a52a50812b1754a9cbe7d9e3c27e3c307001ef3ebfbb8ac4cb7&"
        )
    )
    embed.set_footer(text=f"내전 #{civilwar_number}")

    teams: dict[str, list[dict]] = {"RED": [], "BLUE": []}
    for p in participants:
        side = str(p.get("team_side") or p.get("assigned_team") or "").upper()
        if side in teams:
            teams[side].append(p)

    def player_label(p: dict | None) -> str:
        if not p:
            return "미배정"
        uid = int(p.get("discord_user_id", p.get("user_id", 0)))
        if uid < 0 or p.get("riot_tagline") == "GUEST":
            nick = p.get("discord_nickname") or p.get("riot_game_name") or f"게스트({abs(uid)})"
            return f"👤 **{nick}**"
        return f"<@{uid}>"

    def team_field(players: list[dict]) -> tuple[str, float]:
        if is_lol:
            by_position = {
                str(p.get("assigned_position") or p.get("primary_position") or ""): p
                for p in players
            }
            rows = [
                (POSITION_SHORT_LABEL.get(pos, pos.upper()), by_position.get(pos))
                for pos in LOL_STANDARD_POSITIONS
            ]
        else:
            ranked = sorted(
                players,
                key=lambda p: _extract_player_tier_and_score(p, game)[1],
                reverse=True,
            )
            rows = [
                (str(idx + 1), ranked[idx] if idx < len(ranked) else None)
                for idx in range(5)
            ]

        lines = []
        total = 0.0
        for label, p in rows:
            tier, score = _extract_player_tier_and_score(p, game)
            total += score
            if is_lol:
                position_marker = get_position_emoji(game, label) or "▫️"
            else:
                position_marker = f"**[{label}]**"

            lines.append(f"{position_marker} {player_label(p)} · {tier}")


        return _fit_board_field("\n".join(lines)), total

    red_roster, total_red = team_field(teams["RED"])
    blue_roster, total_blue = team_field(teams["BLUE"])
    embed.add_field(name=f"🟥 {red_name}"[:80], value=red_roster, inline=True)
    embed.add_field(name=f"🟦 {blue_name}"[:80], value=blue_roster, inline=True)

    team_sym = _get_comparison_symbol(total_red, total_blue, strong_threshold=4.0)
    embed.add_field(
        name="밸런스 점수",
        value=f"🟥 **{total_red:.1f}** {team_sym} 🟦 **{total_blue:.1f}**",
        inline=False,
    )

    # 기존 포맷터에서 세트 결과와 밴 기록은 빈 줄 하나로 구분됩니다.
    sections = format_fearless_section(
        guild_id, session_id, game=game, is_finished=is_finished
    ).strip()
    results, _, bans = sections.partition("\n\n")

    embed.add_field(name="세트 결과", value=_fit_board_field(results), inline=False)
    embed.add_field(
        name="피어리스" if is_lol else "맵 밴",
        value=_fit_board_field(bans),
        inline=False,
    )
    return embed