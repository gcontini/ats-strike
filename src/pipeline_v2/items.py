"""Base items and stories: the profile's experiences cut by the ``compile`` role, one call each.

Each call sees one experience (title, company, dates, context, role summary and its numbered
duties) and nothing else of the profile. Its reply is plain JSON, validated here: a reply that
does not validate goes back once with what was wrong, then fails. Code then numbers the items,
checks every source span against the profile, drops what it cannot trust (logged with its reason),
puts experience-level context in the experience's list and dissolves a story the reply gave no
action or result (one that lost them to drops is kept). What is wrong but harmless stays.
"""

from __future__ import annotations

import json
import logging
import operator
from dataclasses import fields
from datetime import date
from threading import Lock
from typing import Annotated, Any, Dict, Iterable, List, Literal, Mapping, Optional, Tuple, TypedDict, Union

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, ValidationError, model_validator

from common.errors import ModelOutputError
from common.models import ModelSelector, Usage
from common.observability import stage

from .store import (
    DutyWeight,
    ExperienceItems,
    Item,
    Items,
    Story,
    check_sources,
    coverage,
    is_work,
    months,
)

logger = logging.getLogger("pipeline_v2.items")

ROLE = "compile"
STAGE = "Profile breakdown"
#: The experience's fields the call is shown; nothing else of the profile.
SHOWN = ("title", "company", "dates", "context", "role_summary", "duties")

TYPES = ("context", "action", "result")
AGENCIES = ("led", "did", "supported", "")

Built = Tuple[ExperienceItems, List[Item]]


# --- the reply ------------------------------------------------------------------
class ReplyItem(BaseModel):
    """Type and agency are plain strings here: a bad one drops the item, not the reply."""

    n: int
    duty: int
    type: str
    text: str
    source: List[str] = []
    agency: str = ""
    scope: str = ""
    tech: List[str] = []
    tags: List[str] = []
    story: int  # 0 = experience context


class ReplyStory(BaseModel):
    n: int
    title: str
    anchor: List[int] = []


class ReplyDuty(BaseModel):
    duty: int
    weight: Literal[1, 2, 3]
    why: str = ""


class Reply(BaseModel):
    items: List[ReplyItem]
    stories: List[ReplyStory]
    duties: List[ReplyDuty]

    @model_validator(mode="after")
    def _numbers(self) -> "Reply":
        for what, ns in (("item", [i.n for i in self.items]), ("story", [s.n for s in self.stories])):
            twice = sorted({n for n in ns if ns.count(n) > 1})
            if twice:
                raise ValueError(f"{what} numbers used twice: {twice}")
        if 0 in {s.n for s in self.stories}:
            raise ValueError("story 0 means experience context: number stories from 1")
        return self


def describe(error: ValidationError) -> str:
    """One line per problem, worded for the model."""
    return "\n".join(f"- {'.'.join(map(str, e['loc'])) or '(whole reply)'}: {e['msg']}" for e in error.errors())


# --- pure ---------------------------------------------------------------------------
def shown(exp: Mapping[str, Any]) -> Dict[str, Any]:
    """What the call sees of one experience."""
    return {key: exp.get(key, "") for key in SHOWN}


def add_usage(total: Usage, usage: Usage, lock: Lock) -> None:
    """Add one call's usage to a total that calls running side by side share."""
    with lock:
        for f in fields(Usage):
            setattr(total, f.name, getattr(total, f.name) + getattr(usage, f.name))


def cost(usage: Usage) -> str:
    """What a step's model calls cost, for its log line."""
    return (
        f"{usage.calls} call(s), {usage.seconds:.0f}s, tokens {usage.input_tokens} in, "
        f"{usage.thinking_tokens} thinking, {usage.output_tokens} out"
    )


def in_order(answers: List[Tuple[int, Any]]) -> List[Any]:
    """A fanned-out step's answers, back in the order they were sent."""
    return [answer for _, answer in sorted(answers, key=lambda pair: pair[0])]


def _drop_reason(exp: Mapping[str, Any], raw: ReplyItem, stories: Iterable[int]) -> Optional[str]:
    n_duties = len(exp.get("duties") or [])
    if raw.type not in TYPES:
        return f"bad type {raw.type!r}"
    if raw.agency not in AGENCIES:
        return f"bad agency {raw.agency!r}"
    if not -1 <= raw.duty < n_duties:
        return f"unknown duty {raw.duty}"
    if raw.story != 0 and raw.story not in stories:
        return f"unknown story {raw.story}"
    if raw.story == 0 and raw.type != "context":
        return f"an {raw.type} outside any story"
    if not raw.source:
        return "no source"
    bad = check_sources(exp, raw)
    if bad:
        return f"span not verbatim: {bad}"
    return None


def build_experience(exp: Mapping[str, Any], reply: Union[Reply, Mapping[str, Any]], today: date) -> Built:
    """One experience's store entry and items, from the model's reply.

    Items and stories are numbered in reply order, kept ones only. A story's items are its
    context first, then its actions and results, each in profile order. ``story: 0`` and the
    context of a story to which the reply gave no action or result go to the experience's context list.
    """
    reply = Reply.model_validate(reply)
    e = exp["id"]
    story_ns = [s.n for s in reply.stories]

    kept: List[Tuple[ReplyItem, int]] = []  # (item, its story's n; 0 = experience context)
    for raw in reply.items:
        reason = _drop_reason(exp, raw, story_ns)
        if reason:
            logger.info("  e%s: dropped item %s (%s): %s", e, raw.n, reason, raw.text)
        else:
            kept.append((raw, raw.story))

    # A story to which the reply gave no action or result is dissolved into the experience context.
    # One that lost them to drops is kept, with its items.
    has_work = {raw.story for raw in reply.items if raw.type in ("action", "result")}
    kept = [(raw, s if s in has_work else 0) for raw, s in kept]
    stories = [s for s in reply.stories if s.n in has_work]
    story_id = {s.n: f"e{e}.s{k:02d}" for k, s in enumerate(stories, 1)}
    item_id = {raw.n: f"e{e}.i{k:02d}" for k, (raw, _) in enumerate(kept, 1)}

    items = [
        Item(
            id=item_id[raw.n],
            experience=e,
            duty=raw.duty,
            type=raw.type,
            text=raw.text,
            source=raw.source,
            agency=raw.agency,
            scope=raw.scope,
            tech=raw.tech,
            tags=raw.tags,
            story=story_id.get(s),
        )
        for raw, s in kept
    ]

    def profile_order(group: List[Item]) -> List[str]:
        return [i.id for i in sorted(group, key=lambda i: i.duty)]  # stable: reply order within a duty

    built_stories = []
    for s in stories:
        members = [i for i in items if i.story == story_id[s.n]]
        built_stories.append(
            Story(
                id=story_id[s.n],
                experience=e,
                title=s.title,
                items=profile_order([i for i in members if not is_work(i)])
                + profile_order([i for i in members if is_work(i)]),
                anchor=[item_id[n] for n in s.anchor if n in item_id],
            )
        )

    weights: Dict[int, DutyWeight] = {}
    for d in reply.duties:
        if 0 <= d.duty < len(exp.get("duties") or []) and d.duty not in weights:
            weights[d.duty] = DutyWeight(duty=d.duty, weight=d.weight, why=d.why)

    entry = ExperienceItems(
        id=e,
        months=months(exp.get("dates", ""), today),
        weights=[weights[d] for d in sorted(weights)],
        context=profile_order([i for i in items if i.story is None]),
        stories=built_stories,
        coverage=round(coverage(exp, items), 3),
    )
    return entry, items


# --- the graph ------------------------------------------------------------------------
class ItemsState(TypedDict, total=False):
    """The experiences to compile, and their answers, each tagged with its position."""

    todo: List[Tuple[int, dict]]
    today: date
    answers: Annotated[List[Tuple[int, Built]], operator.add]
    compiled: List[Built]


class ItemCompiler:
    """Cuts a profile's experiences into base items and stories."""

    def __init__(self, *, llm: ModelSelector, system_prompt: str) -> None:
        self.llm = llm
        self.system_prompt = system_prompt
        #: Every model call of every compile, failed ones included.
        self.usage = Usage()
        self._lock = Lock()

    def compile(self, profile: Mapping[str, Any], *, today: date) -> Items:
        """The store's items for ``profile``: every experience compiled, one call each, side by side."""
        todo = [(n, dict(exp)) for n, exp in enumerate(profile["experiences"])]
        built = self._graph().invoke({"todo": todo, "today": today})["compiled"] if todo else []
        return Items(
            experiences=[x for x, _ in built],
            items=[i for _, its in built for i in its],
        )

    def _graph(self):
        """START -> compile (one per experience) -> collect -> END"""
        graph = StateGraph(ItemsState)
        graph.add_node("compile", self._compile)
        graph.add_node("collect", self._collect)
        graph.add_conditional_edges(START, self._each_experience, ["compile"])
        graph.add_edge("compile", "collect")
        graph.add_edge("collect", END)
        return graph.compile()

    def _each_experience(self, state: ItemsState) -> List[Send]:
        return [
            Send("compile", {"position": n, "experience": exp, "today": state["today"]}) for n, exp in state["todo"]
        ]

    def _compile(self, task: dict) -> dict:
        exp = task["experience"]
        usage = Usage()
        try:
            with stage(STAGE):
                built = build_experience(exp, self._ask(exp, usage), task["today"])
        finally:
            add_usage(self.usage, usage, self._lock)
        entry, items = built
        logger.info(
            f"e{exp['id']}: {len(items)} items, {len(entry.stories)} stories, "
            f"{entry.coverage:.0%} covered; {cost(usage)}"
        )
        return {"answers": [(task["position"], built)]}

    def _collect(self, state: ItemsState) -> dict:
        return {"compiled": in_order(state["answers"])}

    def _ask(self, exp: Mapping[str, Any], usage: Usage) -> Reply:
        """The reply for one experience; one that does not validate goes back once."""
        messages = [{"role": "user", "content": "EXPERIENCE:\n" + json.dumps(shown(exp), ensure_ascii=False, indent=1)}]
        for attempt in (1, 2):
            raw = self.llm.call_llm(ROLE, dict, self.system_prompt, messages, usage=usage)
            try:
                return Reply.model_validate(raw)
            except ValidationError as error:
                problem = describe(error)
            logger.warning("  ✗ [%s] e%s: reply %d/2 does not validate:\n%s", ROLE, exp["id"], attempt, problem)
            messages += [
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                {
                    "role": "user",
                    "content": f"Your previous reply was rejected:\n{problem}\n\n"
                    "Reply again with the complete, corrected output only.",
                },
            ]
        raise ModelOutputError(f"{ROLE}: experience {exp['id']}: the reply does not validate:\n{problem}", stage=STAGE)


__all__ = ["ItemCompiler", "Reply", "add_usage", "build_experience", "cost", "describe", "in_order", "shown"]
