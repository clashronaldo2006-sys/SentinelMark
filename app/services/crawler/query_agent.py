from __future__ import annotations

from datetime import datetime
from itertools import cycle, product
from pathlib import Path
import re


PIRACY_MODIFIERS = [
    "full match",
    "full replay",
    "watch free",
    "free stream",
    "HD",
    "watch online",
    "no copyright",
    "telegram link",
    "uncut",
    "mirror upload",
]

TIME_MODIFIERS = [
    "today",
    "latest",
    "live",
    "replay",
    "full upload",
]

PLATFORM_HINTS = [
    "",
    "youtube",
    "livestream",
    "download",
]

QUERY_PATTERNS = [
    "{base} {piracy} {time} {platform}",
    "{base} {time} {piracy} {platform}",
    "{base} {platform} {piracy} {time}",
    "{piracy} {base} {time} {platform}",
]


def _normalize_token(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _title_variants(asset_meta: dict) -> list[str]:
    title = _normalize_token(str(asset_meta.get("title") or asset_meta.get("name") or ""))
    event = _normalize_token(str(asset_meta.get("event") or ""))
    teams = asset_meta.get("teams") or []
    players = asset_meta.get("players") or []
    original_filename = _normalize_token(Path(str(asset_meta.get("original_filename") or "")).stem.replace("_", " "))

    tokens: list[str] = []
    if title:
        tokens.append(title)
    if event and event not in tokens:
        tokens.append(event)
    if isinstance(teams, str):
        teams = [teams]
    for team in teams:
        team_name = _normalize_token(str(team))
        if team_name and team_name not in tokens:
            tokens.append(team_name)
    for player in players:
        player_name = _normalize_token(str(player))
        if player_name and player_name not in tokens:
            tokens.append(player_name)
    if original_filename and original_filename not in tokens:
        tokens.append(original_filename)
    return tokens


def _time_tokens(now: datetime) -> list[str]:
    return [
        str(now.year),
        now.strftime("%B %Y"),
        now.strftime("%b %Y"),
        now.strftime("%d %B %Y"),
    ]


def build_queries(asset_meta: dict, n: int = 15, now: datetime | None = None) -> list[str]:
    """Generate diverse search queries from asset metadata and time context."""

    current_time = now or datetime.utcnow()
    base_terms = _title_variants(asset_meta)
    if not base_terms:
        return []

    queries: list[str] = []
    seen: set[str] = set()
    pattern_cycle = cycle(QUERY_PATTERNS)

    for base_term, piracy_term, time_term, platform_hint in product(
        base_terms,
        PIRACY_MODIFIERS,
        TIME_MODIFIERS + _time_tokens(current_time),
        PLATFORM_HINTS,
    ):
        pattern = next(pattern_cycle)
        query = _normalize_token(
            pattern.format(base=base_term, piracy=piracy_term, time=time_term, platform=platform_hint)
        )
        if query and query not in seen:
            queries.append(query)
            seen.add(query)
        if len(queries) >= n:
            break

    if len(queries) < n:
        for base_term in base_terms:
            if base_term not in seen:
                queries.append(base_term)
                seen.add(base_term)
            if len(queries) >= n:
                break

    return queries


def extract_asset_terms(name: str) -> dict[str, object]:
    """Infer lightweight teams and player-like tokens from a user-facing asset name."""

    normalized = _normalize_token(name)
    parts = re.split(r"\bvs\b|[-|:]", normalized, flags=re.IGNORECASE)
    teams = [_normalize_token(part) for part in parts if _normalize_token(part)]
    players = [token for token in re.findall(r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+", normalized) if token not in teams]

    return {
        "title": normalized,
        "teams": teams[:2],
        "players": players[:4],
    }
