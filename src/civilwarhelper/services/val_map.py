import random

# 세션별 커스텀 팀 이름 메모리 캐시: {(guild_id, session_id): {"RED": "...", "BLUE": "..."}}
SESSION_CUSTOM_TEAM_NAMES: dict[tuple[int, int], dict[str, str]] = {}

# 발로란트 내전 세션별 현재 배정된 맵 캐시: {(guild_id, session_id): "어센트 (Ascent)"}
SESSION_VALORANT_MAP: dict[tuple[int, int], str] = {}

VALORANT_MAPS: list[str] = [
    "어센트 (Ascent)",
    "바인드 (Bind)",
    "헤이븐 (Haven)",
    "스플릿 (Split)",
    "아이스박스 (Icebox)",
    "브리즈 (Breeze)",
    "프랙처 (Fracture)",
    "펄 (Pearl)",
    "로터스 (Lotus)",
    "선셋 (Sunset)",
    "어비스 (Abyss)",
    "코로드 (Corrode)",
    "서밋 (Summit)",
]

def _map_name_key(value: str) -> str:
    return " ".join(value.strip().strip("()").split()).casefold()


def normalize_valorant_map_name(value: str) -> str | None:
    """한글명, 영문명, 전체 표기를 VALORANT_MAPS의 표기로 통일합니다."""
    key = _map_name_key(value)
    if not key:
        return None

    for map_name in VALORANT_MAPS:
        korean, _, english = map_name.partition(" (")
        if key in {
            _map_name_key(korean),
            _map_name_key(english),
            _map_name_key(map_name),
        }:
            return map_name

    return None


def get_or_assign_valorant_map(
    guild_id: int,
    session_id: int,
    reroll: bool = False,
) -> str | None:
    from civilwarhelper import db as database

    key = (guild_id, session_id)
    current = SESSION_VALORANT_MAP.get(key)
    state = database.get_fearless_state(guild_id, session_id)

    banned_maps: set[str] = set()
    if state["enabled"]:
        current_set = int(state["current_set"])
        for set_number, record in state["sets"].items():
            if not str(set_number).isdigit() or int(set_number) > current_set:
                continue

            for field in ("maps", "extra"):
                for raw_name in record.get(field) or []:
                    map_name = normalize_valorant_map_name(raw_name)
                    if map_name is not None:
                        banned_maps.add(map_name)

    allowed_maps = [name for name in VALORANT_MAPS if name not in banned_maps]
    if not allowed_maps:
        SESSION_VALORANT_MAP.pop(key, None)
        return None

    if not reroll and current in allowed_maps:
        return current

    # 가능하면 현재 맵을 피하되, 허용 맵이 하나뿐이면 그 맵을 사용합니다.
    candidates = [name for name in allowed_maps if name != current] or allowed_maps
    chosen = random.choice(candidates)
    SESSION_VALORANT_MAP[key] = chosen
    return chosen
