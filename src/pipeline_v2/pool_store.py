"""The store's third layer: the pool, everything a CV prints from the experiences, written once.

Per story a ladder of bullets at 1, 2 and 3 printed lines in two wordings each, and for a long
story up to three groups; per experience a role summary and a compact line; for the profile, skill
phrases and summary frames (S3). Code picks from it per job later; here nothing is chosen.

The file holds the texts and what each one rests on, by item id: a bullet's ``covers`` (the items
whose whole statement the reader learns: action, result and its story's context), a role summary's,
compact line's or frame's ``uses`` (every item it takes a fact from). A ladder bullet's id names
its rung and wording ("e1.s03.r2.a": rung 2, wording a); every load puts each one on the rung its
text fills (:func:`settle_pool`), so a hand edit is placed at the next run.

Pure: values in, values out.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from string import ascii_lowercase
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .store import DATES, MONTHS, Items, _plain, _Strict, is_work
from .tree_store import Tree, leaf_links

#: Characters a printed line holds: a bullet's, and a paragraph's (role summary, compact line).
#: Measured on resources/v2/resume.tex.jinja by S7 (2026-11-19): 96 miscounts 1 of the pool's 165
#: bullets, where 98 counted 3 a line short.
BULLET_LINE = 96
ROLE_LINE = 100
#: A story with this many action and result items is long: only a long story gets groups.
LONG = 5
MAX_GROUPS = 3

_WORDS = {
    w: n
    for n, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen twenty".split()
    )
}
_NUMBER = re.compile(r"(?<![A-Za-z0-9.,])\d+(?:[.,]\d+)*|\b(?:" + "|".join(_WORDS) + r")\b", re.I)


# --- shapes -------------------------------------------------------------------------------
class Line(_Strict):
    """A role summary or a compact line."""

    text: str
    uses: List[str]


class Bullet(_Strict):
    id: str  # "e1.s03.r2.a" on a ladder (rung 2, wording a), "e1.s03.g1.2" in a group
    text: str
    covers: List[str] = []  # the items it tells in full: its leaves and the duties it tells come from them


class Group(_Strict):
    id: str  # "e1.s03.g1"
    bullets: List[Bullet]  # printed whole, in this order


class StoryPool(_Strict):
    story: str
    ladder: List[Bullet]
    groups: List[Group] = []


class ExperiencePool(_Strict):
    experience: int
    role_summary: Line
    compact: Line
    stories: List[StoryPool]


class Skill(_Strict):
    id: str  # "k01"
    text: str
    nodes: List[str]


class Frame(_Strict):
    id: str  # "f1"
    family: str
    text: str  # with the three slots
    uses: List[str]


class Pool(_Strict):
    experiences: List[ExperiencePool]
    skills: List[Skill]
    frames: List[Frame]


# --- derived values -------------------------------------------------------------------------
def lines(text: str, width: int = BULLET_LINE) -> int:
    """Printed lines: ``ceil(chars / width)``; pass :data:`ROLE_LINE` for a role summary."""
    return math.ceil(len(text) / width)


def item_leaves(tree: Tree, items: Items) -> Dict[str, Dict[str, int]]:
    """item id -> {leaf id: level}, a context item's links already clamped to 1 (S2's ``leaf_links``)."""
    out: Dict[str, Dict[str, int]] = {}
    for leaf, linked in leaf_links(tree, items).items():
        for iid, lvl in linked.items():
            out.setdefault(iid, {})[leaf] = lvl
    return out


def piece_nodes(ids: Iterable[str], leaves: Mapping[str, Mapping[str, int]]) -> Dict[str, int]:
    """The leaves of a piece's items (a bullet's ``covers``, a compact line's ``uses``), each at the
    highest level among them."""
    out: Dict[str, int] = {}
    for iid in ids:
        for leaf, lvl in leaves.get(iid, {}).items():
            out[leaf] = max(lvl, out.get(leaf, 0))
    return dict(sorted(out.items(), key=lambda p: [int(x) for x in p[0].split(".") if x.isdigit()]))


def item_weights(items: Items) -> Dict[str, int]:
    """item id -> the weight of the duty it comes from; an item of the role summary has none."""
    weight = {(x.id, w.duty): w.weight for x in items.experiences for w in x.weights}
    return {i.id: weight[(i.experience, i.duty)] for i in items.items if (i.experience, i.duty) in weight}


def numbers(text: str) -> List[Tuple[str, str]]:
    """Every number of ``text``, in digits or as a word up to twenty: (as written, its value)."""
    out = []
    for m in _NUMBER.finditer(text):
        written = m.group()
        out.append((written, str(_WORDS[written.lower()]) if written.lower() in _WORDS else written))
    return out


def _month_span(dates: str, today: date) -> Optional[Tuple[int, int]]:
    """The first and last month of "Month YYYY -- Month YYYY" as year * 12 + month; None if unreadable."""
    found = DATES.match(dates or "")
    if not found:
        return None
    start_month, start_year, end_month, end_year, present = found.groups()
    start = MONTHS.get(start_month.lower())
    end = today.month if present else MONTHS.get((end_month or "").lower())
    if start is None or end is None:
        return None
    first, last = int(start_year) * 12 + start, (today.year if present else int(end_year)) * 12 + end
    return (first, last) if last >= first else None


def career_years(profile: Mapping[str, Any], today: date) -> int:
    """Whole years from the earliest start to the latest end, "present" counting to ``today``."""
    spans = [s for s in (_month_span(_plain(e.get("dates")), today) for e in profile["experiences"]) if s]
    if not spans:
        return 0
    return (max(s[1] for s in spans) - min(s[0] for s in spans) + 1) // 12


# --- what a pool holds -------------------------------------------------------------------------
def story_work(items: Items) -> Dict[str, int]:
    """story id -> its action and result items."""
    by_id = {i.id: i for i in items.items}
    return {
        s.id: sum(is_work(by_id[iid]) for iid in s.items if iid in by_id) for x in items.experiences for s in x.stories
    }


def ladder_and_group_bullets(block: ExperiencePool) -> List[Bullet]:
    return [b for s in block.stories for b in [*s.ladder, *(x for g in s.groups for x in g.bullets)]]


def rung_of(bullet_id: str) -> int:
    """A ladder bullet's rung, from its id: "e1.s03.r2.a" is on rung 2."""
    return int(bullet_id.split(".")[-2][1:])


def fills(text: str) -> int:
    """The rung a ladder bullet's text fills: its printed lines, 1 to 3."""
    return min(max(lines(text), 1), 3)


def settle_ladder(story: str, ladder: Sequence[Bullet]) -> Tuple[List[Bullet], List[Tuple[str, str]]]:
    """The ladder with every bullet on the rung its text fills (:func:`fills`): one that fills more
    or fewer lines than its rung moves there as the first free wording letter, its id following;
    sorted by id. Also each move, (old id, new id)."""
    kept = [r for r in ladder if fills(r.text) == rung_of(r.id)]
    moves: List[Tuple[str, str]] = []
    for r in sorted((r for r in ladder if fills(r.text) != rung_of(r.id)), key=lambda r: r.id):
        taken = {x.id for x in kept}
        new = next(bid for w in ascii_lowercase if (bid := f"{story}.r{fills(r.text)}.{w}") not in taken)
        kept.append(r.model_copy(update={"id": new}))
        moves.append((r.id, new))
    return sorted(kept, key=lambda x: x.id), moves


def settle_pool(pool: Pool) -> Tuple[Pool, List[Tuple[str, str]]]:
    """The pool with every ladder settled (:func:`settle_ladder`); also every move."""
    moves: List[Tuple[str, str]] = []
    blocks = []
    for block in pool.experiences:
        stories = []
        for s in block.stories:
            ladder, moved = settle_ladder(s.story, s.ladder)
            stories.append(s.model_copy(update={"ladder": ladder}))
            moves += moved
        blocks.append(block.model_copy(update={"stories": stories}))
    return pool.model_copy(update={"experiences": blocks}), moves


def _dump(value: Any, pad: str) -> str:
    """JSON with one piece per line: a dict holding a ``text`` is written on one line."""
    if isinstance(value, dict) and value and "text" not in value:
        inner = ",\n".join(f"{pad} {json.dumps(k)}: {_dump(v, pad + ' ')}" for k, v in value.items())
        return "{\n" + inner + "\n" + pad + "}"
    if isinstance(value, list) and any(isinstance(v, (dict, list)) for v in value):
        inner = ",\n".join(f"{pad} {_dump(v, pad + ' ')}" for v in value)
        return "[\n" + inner + "\n" + pad + "]"
    return json.dumps(value, ensure_ascii=False)


def pool_dump(pool: Pool) -> str:
    """The file's text: one piece per line, so a hand edit and a diff stay readable."""
    return _dump(pool.model_dump(), "") + "\n"


__all__ = [
    "BULLET_LINE",
    "Bullet",
    "ExperiencePool",
    "Frame",
    "Group",
    "Line",
    "Pool",
    "ROLE_LINE",
    "Skill",
    "StoryPool",
    "career_years",
    "fills",
    "item_leaves",
    "item_weights",
    "ladder_and_group_bullets",
    "lines",
    "numbers",
    "piece_nodes",
    "pool_dump",
    "rung_of",
    "settle_ladder",
    "settle_pool",
    "story_work",
]
