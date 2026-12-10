import re

# 리그 오브 레전드(LoL) 밸런싱용 티어 기본 점수 (IV~I 4단계)
LOL_TIER_BASE_SCORE = {
    "UNRANKED": 12.0,
    "IRON": 4.0,
    "BRONZE": 8.0,
    "SILVER": 12.0,
    "GOLD": 16.0,
    "PLATINUM": 20.0,
    "EMERALD": 24.0,
    "DIAMOND": 28.0,
    "MASTER": 34.0,
    "GRANDMASTER": 38.0,
    "CHALLENGER": 42.0,
}

# 발로란트(VALORANT) 밸런싱용 티어 기본 점수 (1~3 3단계, 다이아몬드 < 초월자 < 불멸 < 레디언트)
VAL_TIER_BASE_SCORE = {
    "UNRANKED": 12.0,
    "IRON": 4.0,
    "BRONZE": 8.0,
    "SILVER": 12.0,
    "GOLD": 16.0,
    "PLATINUM": 20.0,
    "DIAMOND": 24.0,
    "ASCENDANT": 28.0,
    "IMMORTAL": 34.0,
    "RADIANT": 40.0,
}

# 하위 호환성 유지용 통합 점수표
TIER_BASE_SCORE = {
    **LOL_TIER_BASE_SCORE,
    **VAL_TIER_BASE_SCORE,
    "DIAMOND": 28.0,
}

DIVISION_BONUS = {
    "IV": 1.0,
    "III": 2.0,
    "II": 3.0,
    "I": 4.0,
    "1": 1.0,
    "2": 2.0,
    "3": 3.0,
}

LOL_TIER_NAMES_ORDERED = [
    "Unranked", "Iron", "Bronze", "Silver", "Gold",
    "Platinum", "Emerald", "Diamond", "Master", "Grandmaster", "Challenger",
]

VAL_TIER_NAMES_ORDERED = [
    "Unranked", "Iron", "Bronze", "Silver", "Gold",
    "Platinum", "Diamond", "Ascendant", "Immortal", "Radiant",
]

# 발로 경쟁전 티어 번호 매핑용 (3~26이 아이언1~불멸3, 27이 레디언트)
VAL_DIVIDED_TIERS = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "DIAMOND", "ASCENDANT", "IMMORTAL"]

_GUEST_TIER_ALIASES = {
    "언랭": "UNRANKED",
    "언랭크": "UNRANKED",
    "아이언": "IRON",
    "브론즈": "BRONZE",
    "실버": "SILVER",
    "골드": "GOLD",
    "플래티넘": "PLATINUM",
    "플래티늄": "PLATINUM",
    "플래": "PLATINUM",
    "플레": "PLATINUM",
    "플레티넘": "PLATINUM",
    "플레티늄": "PLATINUM",
    "에메랄드": "EMERALD",
    "에매랄드": "EMERALD",
    "애매랄드": "EMERALD",
    "에메": "EMERALD",
    "에매": "EMERALD",
    "애매": "EMERALD",
    "다이아몬드": "DIAMOND",
    "다이아": "DIAMOND",
    "마스터": "MASTER",
    "그랜드마스터": "GRANDMASTER",
    "그마": "GRANDMASTER",
    "챌린저": "CHALLENGER",
    "초월자": "ASCENDANT",
    "초월": "ASCENDANT",
    "초": "ASCENDANT",
    "불멸": "IMMORTAL",
    "불": "IMMORTAL",
    "레디언트": "RADIANT",
    "레디": "RADIANT",
}

_LOL_GUEST_DIVISIONS = {
    "1": "I",
    "2": "II",
    "3": "III",
    "4": "IV",
}


def normalize_guest_tier(tier_text: str, game: str) -> str | None:
    """게스트 티어를 저장 형식으로 변환합니다. 유효하지 않으면 None을 반환합니다."""
    if game == "lol":
        tier_names = LOL_TIER_NAMES_ORDERED
    elif game == "valorant":
        tier_names = VAL_TIER_NAMES_ORDERED
    else:
        return None

    # '그랜드 마스터', '골드 2', 'Diamond 3'처럼 공백이 있는 입력도 허용합니다.
    compact = "".join(tier_text.upper().split())
    if not compact:
        return "Unranked"

    match = re.fullmatch(r"([A-Z가-힣]+?)(IV|III|II|I|[0-9]+)?", compact)
    if match is None:
        return None

    base_raw, division = match.groups()
    base = _GUEST_TIER_ALIASES.get(base_raw, base_raw)
    display_name = next((name for name in tier_names if name.upper() == base), None)
    if display_name is None:
        return None

    # 기존처럼 세부 단계 없이 등급만 입력하는 것도 허용합니다.
    if division is None:
        return display_name

    if game == "lol":
        if base in {"UNRANKED", "MASTER", "GRANDMASTER", "CHALLENGER"}:
            return None
        division = _LOL_GUEST_DIVISIONS.get(division, division)
        if division not in _LOL_GUEST_DIVISIONS.values():
            return None
    else:
        if base not in VAL_DIVIDED_TIERS or division not in {"1", "2", "3"}:
            return None

    return f"{display_name} {division}"