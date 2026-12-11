"""Persistent JSON high-score storage."""

from __future__ import annotations

import json
import pathlib
from dataclasses import asdict, dataclass

import entities

MAX_ENTRIES = 10


def default_score_path() -> pathlib.Path:
    try:
        return pathlib.Path.home() / ".roguelike_scores.json"
    except (RuntimeError, OSError):
        return pathlib.Path(".roguelike_scores.json")


SCORE_PATH: pathlib.Path = default_score_path()


@dataclass(frozen=True)
class ScoreEntry:
    name: str
    score: int
    floor: int
    level: int
    gold: int
    turns: int


def _rank(entry: ScoreEntry) -> tuple[int, int, str]:
    return (-entry.score, entry.turns, entry.name.lower())


def _sanitize_name(name: object) -> str:
    text = str(name)
    text = "".join(ch for ch in text if 32 <= ord(ch) < 127)
    text = text.strip()[:12]
    return text or "Adventurer"


def load_scores(
    path: pathlib.Path = SCORE_PATH,
) -> list[ScoreEntry]:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return []

    try:
        data = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return []

    if isinstance(data, dict):
        raw_entries = data.get("scores", [])
    elif isinstance(data, list):
        raw_entries = data
    else:
        return []

    if not isinstance(raw_entries, list):
        return []

    entries: list[ScoreEntry] = []
    for raw in raw_entries:
        if not isinstance(raw, dict):
            continue
        try:
            entries.append(
                ScoreEntry(
                    name=_sanitize_name(raw["name"]),
                    score=max(0, int(raw["score"])),
                    floor=max(1, int(raw["floor"])),
                    level=max(1, int(raw["level"])),
                    gold=max(0, int(raw["gold"])),
                    turns=max(0, int(raw["turns"])),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue

    entries.sort(key=_rank)
    return entries[:MAX_ENTRIES]


def is_high_score(
    score: int,
    scores: list[ScoreEntry],
    limit: int = MAX_ENTRIES,
) -> bool:
    ranked = sorted(scores, key=_rank)[:limit]
    if len(ranked) < limit:
        return True
    return score > ranked[-1].score


def add_score(
    entry: ScoreEntry,
    path: pathlib.Path = SCORE_PATH,
    *,
    limit: int = MAX_ENTRIES,
) -> tuple[list[ScoreEntry], bool]:
    entries = load_scores(path)
    entries.append(entry)
    entries.sort(key=_rank)
    entries = entries[:limit]

    payload = {
        "version": 1,
        "scores": [asdict(score) for score in entries],
    }
    tmp_path = path.with_name(path.name + ".tmp")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(
            json.dumps(payload, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp_path.replace(path)
        return entries, True
    except OSError:
        return entries, False
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


def final_score(
    player: entities.Player,
    turns: int,
) -> int:
    return (
        player.gold_earned * 5
        + player.floor * 100
        + player.level * 50
        + player.xp * 2
    )


def format_scores(
    scores: list[ScoreEntry],
) -> list[str]:
    if not scores:
        return ["No scores yet."]

    lines = ["  #  NAME          SCORE  FLOOR   LV  GOLD  TURNS"]
    for index, entry in enumerate(scores, start=1):
        lines.append(
            f"{index:3d}. {entry.name:<12} {entry.score:>6} "
            f"{entry.floor:>6} {entry.level:>3} "
            f"{entry.gold:>5} {entry.turns:>6}"
        )
    return lines
