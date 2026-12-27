import discord

from civilwarhelper.ui.emojis import get_position_emoji

def format_party_recruitment(party: dict, members: list[dict]) -> str:
    game_label = {
        "lol": "League of Legends",
        "valorant": "VALORANT",
    }[party["game"]]
    leader_id = party["leader_user_id"]
    preferred_time = party["preferred_start_time"] or "모이면 바로 출발"
    active_members = [member for member in members if member["member_type"] == "active"]

    lines = [
        f"**{game_label} 5인큐 모집 · 파티 #{party['party_number']}**",
        f"파티장: <@{leader_id}>",
        f"희망 시간: {preferred_time}",
        f"참가 인원: **{len(active_members)}/5**",
        "",
        "**현재 파티 명단**",
    ]
    for number, member in enumerate(active_members, start=1):
        user_id = member["discord_user_id"]
        leader_label = " (파티장)" if user_id == leader_id else ""
        main = get_position_emoji(party["game"], member["main_position"], fallback="▫️")
        sub = get_position_emoji(party["game"], member["sub_position"], fallback="▫️")
        lines.append(f"{number}. <@{user_id}>{leader_label} · 주: {main} / 부: {sub}")

    return "\n".join(lines)

def format_started_party(party: dict, members: list[dict]) -> discord.Embed:
    is_lol = party["game"] == "lol"
    active_members = [member for member in members if member["member_type"] == "active"]
    reserve_members = [member for member in members if member["member_type"] == "reserve"]
    leader_id = party["leader_user_id"]
    position_label = "라인" if is_lol else "포지션"

    def member_line(member: dict) -> str:
        user_id = member["discord_user_id"]
        leader_label = " (파티장)" if user_id == leader_id else ""
        position = (
            member["assigned_position"]
            if member["member_type"] == "active"
            else member["main_position"]
        )
        icon = get_position_emoji(party["game"], position, fallback="▫️")
        return f"<@{user_id}>{leader_label} · {position_label}: {icon}"
    
    reserve_lines = [member_line(member) for member in reserve_members]
    visible_lines = []
    for line in reserve_lines:
        if len("\n".join([*visible_lines, line])) > 1000:
            break
        visible_lines.append(line)

    hidden_count = len(reserve_lines) - len(visible_lines)
    if hidden_count:
        visible_lines.append(f"외 {hidden_count}명")

    embed = discord.Embed(
        title="LEAGUE OF LEGENDS PARTY" if is_lol else "VALORANT PARTY",
        color=0xEDDC91 if is_lol else 0xFF4655,
        description=(
            "파티 상태: **출발**\n"
            f"파티장: <@{leader_id}>\n"
            f"참가 인원: **{len(active_members)}/5**"
        ),
    )
    embed.set_author(name="파티가 출발했습니다.")
    embed.add_field(
        name="현재 파티 명단",
        value="\n".join(member_line(member) for member in active_members) or "없음",
        inline=True,
    )
    embed.add_field(
        name="예비 인원 명단",
        value="\n".join(visible_lines) or "없음",
        inline=False,
    )
    embed.set_thumbnail(
        url=(
            "https://cdn.discordapp.com/attachments/588007251130843144/"
            "1580405393782218894/d1b11d5e4dbae547ac0d651476cec488.jpg"
            "?ex=6b1b5ab8&is=6b1a0938"
            "&hm=92272b5ecd20943584b7e60420d4585b2ab72d51627233a6fc4c28326e029273&"
            if is_lol
            else "https://cdn.discordapp.com/attachments/588007251130843144/"
            "1580245491671896114/0e1e29a7c6ddb918.png"
            "?ex=6b1ac5cc&is=6b19744c"
            "&hm=c4fbe84a3f1c4a52a50812b1754a9cbe7d9e3c27e3c307001ef3ebfbb8ac4cb7&"
        ),
    )
    embed.set_footer(text=f"파티 #{party['party_number']}")
    return embed