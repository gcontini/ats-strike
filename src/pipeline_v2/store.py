"""The store's first layer: base items and stories, and the checks the compile runs on them.

The profile's experiences cut into numbered base items (context, action, result), grouped into
stories (S1). The Skill tree then sets each item's ``leaves`` (S2). Everything later is built from
this file, never from the profile.

The checks here are pure: values in, values out. They live with the shapes the compile
(:mod:`.items`) builds.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, Iterable, List, Literal, Mapping, Optional

from pydantic import BaseModel, ConfigDict

#: English month names, and their three-letter forms.
MONTHS = {
    name: n
    for n, full in enumerate(
        (
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ),
        1,
    )
    for name in (full, full[:3])
}
DATES = re.compile(r"^\s*([a-z]+)\.?\s+(\d{4})\s*(?:--|–|—)\s*(?:([a-z]+)\.?\s+(\d{4})|(present))\s*$", re.I)


class _Strict(BaseModel):
    """A key the shape does not know is an error: a typo in a hand edit must not vanish."""

    model_config = ConfigDict(extra="forbid")


class Item(_Strict):
    id: str  # "e0.i07"
    experience: int
    duty: int  # -1 = role_summary
    type: Literal["context", "action", "result"]
    text: str
    source: List[str]  # verbatim spans, checked in code
    agency: Literal["led", "did", "supported", ""] = ""
    scope: str = ""
    tech: List[str] = []
    tags: List[str] = []
    story: Optional[str] = None  # None = experience-level context
    leaves: Dict[str, int] = {}  # leaf id -> level 1-3, set by the Skill tree


class Story(_Strict):
    id: str  # "e0.s02"
    experience: int
    title: str
    items: List[str]  # context first, then actions and results in profile order
    anchor: List[str]  # 1-2 item ids
    merged: List[str] = []  # former story ids, set by hand


class DutyWeight(_Strict):
    duty: int
    weight: Literal[1, 2, 3]
    why: str  # a few words, for the gate


class ExperienceItems(_Strict):
    id: int
    months: Optional[int]  # from dates; None when unreadable (reported)
    weights: List[DutyWeight]  # one per profile duty
    context: List[str]  # experience-level context item ids
    stories: List[Story]
    coverage: float  # share of the duties' characters under a source span


class Items(_Strict):
    experiences: List[ExperienceItems]
    items: List[Item]


# --- pure checks --------------------------------------------------------------
def squash(text: str) -> str:
    """Whitespace normalized, for substring checks."""
    return re.sub(r"\s+", " ", text).strip()


def source_text(exp: Mapping[str, Any], duty: int) -> str:
    """The text an item of this duty comes from; "" for a duty the experience does not have."""
    if duty == -1:
        return exp.get("role_summary") or ""
    duties = exp.get("duties") or []
    return duties[duty] if 0 <= duty < len(duties) else ""


def check_sources(exp: Mapping[str, Any], item: Any) -> List[str]:
    """The spans of ``item`` (an :class:`Item`, or anything with ``duty`` and ``source``) that are
    verbatim neither in its duty nor anywhere else in the experience.

    Whitespace does not count. A span from another duty of the same experience passes, as in S0.
    """
    own = squash(source_text(exp, item.duty))
    whole = squash(" ".join([exp.get("role_summary") or "", *(exp.get("duties") or [])]))
    return [s for s in item.source if squash(s) not in own and squash(s) not in whole]


def coverage(exp: Mapping[str, Any], items: Iterable[Item]) -> float:
    """Share of the duties' characters that some source span covers (the role summary does not count)."""
    spans = [squash(s) for item in items for s in item.source if squash(s)]
    covered = total = 0
    for duty in exp.get("duties") or []:
        text = squash(duty)
        mask = [False] * len(text)
        for span in spans:
            at = text.find(span)
            if at >= 0:
                mask[at : at + len(span)] = [True] * len(span)
        covered += sum(mask)
        total += len(text)
    return covered / total if total else 1.0


def months(dates: str, today: date) -> Optional[int]:
    """Months of "Month YYYY -- Month YYYY", both months counted; "present" counts to ``today``.

    None when the dates cannot be read, or end before they start: reported, never guessed.
    """
    found = DATES.match(dates or "")
    if not found:
        return None
    start_month, start_year, end_month, end_year, present = found.groups()
    start = MONTHS.get(start_month.lower())
    if present:
        end, end_year = today.month, today.year
    else:
        end = MONTHS.get(end_month.lower())
    if start is None or end is None:
        return None
    count = (int(end_year) * 12 + end) - (int(start_year) * 12 + start) + 1
    return count if count > 0 else None


def is_work(item: Item) -> bool:
    """An action or a result: what a story is made of."""
    return item.type in ("action", "result")


def _plain(value: Any) -> str:
    """A profile field as text: a list (a title given several ways) joined with " / "."""
    return " / ".join(map(str, value)) if isinstance(value, list) else str(value or "")


__all__ = [
    "DutyWeight",
    "ExperienceItems",
    "Item",
    "Items",
    "Story",
    "check_sources",
    "coverage",
    "months",
]
