"""The competence tree: shaped by one ``compile`` call, then linked to the items one experience at a time.

The shape call sees every item, the market list and the profile's fixed sections (skills list,
certifications, languages) and returns the nodes. Code checks them: a first reply with a structural
fault (an id twice, a missing parent, a fourth level, a node with no children), a compound name or
a term the market asks often that no node carries goes back once with all of them; the second
reply fails on a structural fault only. Code then sets ``outside`` on the leaves the fixed sections
name literally. Then one attach call per experience, side by side, sees
the whole tree and that experience's items, context included, and returns each item's leaves.
Code drops a link it cannot use, with its reason, and clamps a context item's link to level 1.
"""

from __future__ import annotations

import json
import logging
import operator
from threading import Lock
from typing import (
    Annotated,
    Any,
    Callable,
    Dict,
    List,
    Mapping,
    Sequence,
    Tuple,
    TypedDict,
    TypeVar,
)

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, ValidationError, field_validator

from common.errors import ModelOutputError
from common.models import ModelSelector, Usage
from common.observability import stage

from .items import add_usage, cost, describe, in_order
from .store import Items
from .tree_store import (
    Market,
    Node,
    Tree,
    is_compound,
    level,
    propose_outside,
    structure_faults,
    unasked,
    with_leaves,
)

logger = logging.getLogger("pipeline_v2.tree")

ROLE = "compile"
STAGE = "Skill tree"

T = TypeVar("T")

#: An experience's links: item id -> {leaf id: level}.
Links = Dict[str, Dict[str, int]]


# --- what the calls see ----------------------------------------------------------------
def shape_input(
    items: Items, market: Market, *, skills: Sequence[str] = (), certifications: Sequence[str] = (), languages: str = ""
) -> str:
    """The shape call's user message."""
    item_lines = "\n".join(
        f"{i.id} [{i.type}] {i.text} | tags: {', '.join(i.tags)}" + (f" | tech: {', '.join(i.tech)}" if i.tech else "")
        for i in items.items
    )
    term_lines = "\n".join(
        f"{t.term} | jobs {t.jobs} | asked {100 * t.asked:.1f}% | share {100 * t.share:.1f}%" for t in market.terms
    )
    names = sorted({r.name for r in market.requirements})
    return (
        f"ITEMS:\n{item_lines}\n\n"
        f"FIXED SECTIONS:\nSkills list: {'; '.join(skills) or '-'}\n"
        f"Certifications: {'; '.join(certifications) or '-'}\nLanguages: {languages or '-'}\n\n"
        f"MARKET TERMS (jobs: of {market.build_jobs} sampled job descriptions; asked and share: of "
        f"{market.corpus_jobs}):\n{term_lines}\n\n"
        f"MARKET REQUIREMENTS:\n" + "\n".join(names)
    )


def tree_lines(nodes: Sequence[Node]) -> str:
    """One line per node: id, name, aliases, counts-as terms."""
    return "\n".join(
        f"{n.id} {n.name}"
        + (f" | aliases: {', '.join(n.aliases)}" if n.aliases else "")
        + (f" | counts as: {', '.join(n.counts_as)}" if n.counts_as else "")
        for n in nodes
    )


def attach_input(nodes: Sequence[Node], items: Items, experience: int) -> str:
    """An attach call's user message: the whole tree, and one experience's items."""
    item_lines = "\n".join(
        f"{i.id} [{i.type}, {i.agency or '-'}] {i.text}" + (f" | tech: {', '.join(i.tech)}" if i.tech else "")
        for i in items.items
        if i.experience == experience
    )
    return f"TREE:\n{tree_lines(nodes)}\n\nITEMS:\n{item_lines}"


# --- the replies --------------------------------------------------------------------------
class ReplyNode(BaseModel):
    id: str
    name: str
    aliases: List[str] = []
    counts_as: List[str] = []
    proven: bool = False

    @field_validator("id", mode="before")
    @classmethod
    def _text(cls, value: Any) -> Any:
        return str(value) if isinstance(value, (int, float)) else value


class ShapeReply(BaseModel):
    nodes: List[ReplyNode]


class AttachReply(BaseModel):
    attach: Dict[str, Any]


def _key(node_id: str) -> List[int]:
    return [int(x) if x.isdigit() else 0 for x in node_id.split(".")]


def shape_nodes(raw: Any) -> List[Node]:
    """The nodes of a shape reply, sorted parents before children, not yet checked. Raises
    ``ValueError`` when the reply is not a list of nodes at all."""
    try:
        reply = ShapeReply.model_validate(raw)
    except ValidationError as error:
        raise ValueError(describe(error)) from None
    return sorted(
        (
            Node(id=n.id.strip(), name=n.name.strip(), aliases=n.aliases, counts_as=n.counts_as, shape_proven=n.proven)
            for n in reply.nodes
        ),
        key=lambda n: _key(n.id),
    )


def parse_shape(raw: Any) -> List[Node]:
    """The nodes of a shape reply. Raises ``ValueError`` with the faults that make it unusable;
    naming faults (a compound name, an asked term no node carries) are :func:`naming_faults`."""
    nodes = shape_nodes(raw)
    faults = structure_faults(nodes)
    if faults:
        raise ValueError("\n".join(f"- {f}" for f in faults))
    return nodes


def naming_faults(nodes: Sequence[Node], market: Market) -> str:
    """What the first shape reply gets back besides its structural faults: compound names, and the
    terms the market asks often that no node carries; "" when there are none."""
    compound = [n for n in nodes if is_compound(n.name)]
    missing = unasked(nodes, market)
    if not (compound or missing):
        return ""
    lines = ["Fix these names too."]
    if compound:
        lines += [
            "Compound names: give each node one plain term, and make the other part another node "
            "or an alias where it is the same thing:"
        ]
        lines += [f"- {n.id} {n.name}" for n in compound]
    if missing:
        lines += [
            "Terms job descriptions ask often that no node carries. Add each that is a skill or a "
            "competence as a name, alias or counts-as term of the node where it belongs, as a ghost "
            "leaf (proven false) if the items cannot prove it. Skip degrees, job titles, language "
            "levels and travel:"
        ]
        lines += [
            f"- {t.term} | jobs {t.jobs} | asked {100 * t.asked:.1f}% | share {100 * t.share:.1f}%" for t in missing
        ]
    return "\n".join(lines)


def build_links(attach: Mapping[str, Any], nodes: Sequence[Node], items: Items, experience: int) -> Links:
    """One experience's links from an attach reply: a link to an unknown item, an unknown node or a
    non-leaf, or with a bad level, is dropped and logged with its reason; a context link above 1 is clamped."""
    known = {n.id for n in nodes}
    own = {i.id: i for i in items.items if i.experience == experience}
    links: Dict[str, Dict[str, int]] = {}
    for iid, leaves in attach.items():
        if not isinstance(leaves, Mapping):
            logger.info("  e%s: dropped links of %s (not an object of leaves): %s", experience, iid, leaves)
            continue
        for leaf, lvl in leaves.items():
            reason = None
            if iid not in own:
                reason = "not an item of this experience"
            elif leaf not in known:
                reason = "unknown node"
            elif level(leaf) != 3:
                reason = "not a leaf"
            elif isinstance(lvl, bool) or lvl not in (1, 2, 3):
                reason = "bad level"
            if reason:
                logger.info("  e%s: dropped link %s -> %s at %s (%s)", experience, iid, leaf, lvl, reason)
                continue
            links.setdefault(iid, {})[leaf] = 1 if own[iid].type == "context" else lvl
    return {iid: links[iid] for iid in own if iid in links}


# --- the graph ----------------------------------------------------------------------------
class AttachState(TypedDict, total=False):
    """The experiences to attach, the tree and items they are attached to, and the answers."""

    todo: List[Tuple[int, int]]  # (position, experience id)
    nodes: List[Node]
    items: Items
    answers: Annotated[List[Tuple[int, Links]], operator.add]
    attached: List[Links]


class TreeBuilder:
    """Shapes the competence tree from the items and the market, and links each experience's
    items to its leaves."""

    def __init__(self, *, llm: ModelSelector, shape_prompt: str, attach_prompt: str) -> None:
        self.llm = llm
        self.shape_prompt = shape_prompt
        self.attach_prompt = attach_prompt
        #: Every model call of every build, failed ones included.
        self.usage = Usage()
        self._lock = Lock()

    def build(
        self,
        items: Items,
        market: Market,
        *,
        skills: Sequence[str] = (),
        certifications: Sequence[str] = (),
        languages: str = "",
    ) -> Tuple[Tree, Items]:
        """The tree, and the items with their leaves: the shape, then one attach call per experience, side by side."""
        nodes = self._shape(items, market, skills, certifications, languages)
        todo = [(n, x.id) for n, x in enumerate(items.experiences)]
        blocks = self._graph().invoke({"todo": todo, "nodes": nodes, "items": items})["attached"] if todo else []
        links = {iid: leaves for block in blocks for iid, leaves in block.items()}
        return Tree(nodes=nodes), with_leaves(items, links)

    # --- the shape --------------------------------------------------------------------
    def _shape(
        self, items: Items, market: Market, skills: Sequence[str], certifications: Sequence[str], languages: str
    ) -> List[Node]:
        usage = Usage()
        user = shape_input(items, market, skills=skills, certifications=certifications, languages=languages)
        try:
            with stage(STAGE):
                nodes = self._ask_shape(user, market, usage)
        finally:
            add_usage(self.usage, usage, self._lock)
        outside = propose_outside(nodes, skills, certifications, languages)
        nodes = [n.model_copy(update={"outside": outside[n.id]}) if n.id in outside else n for n in nodes]
        count = {k: sum(level(n.id) == k for n in nodes) for k in (1, 2, 3)}
        logger.info(
            f"shape: {len(nodes)} nodes ({count[1]} disciplines, {count[2]} competences, {count[3]} leaves, "
            f"{sum(level(n.id) == 3 and not n.shape_proven for n in nodes)} expected ghosts), "
            f"{len(outside)} outside; {cost(usage)}"
        )
        return nodes

    def _ask_shape(self, user: str, market: Market, usage: Usage) -> List[Node]:
        """The shape's nodes. The first reply goes back once with its structural faults and its
        naming faults together; the second fails on a structural fault only."""
        messages = [{"role": "user", "content": user}]
        raw = self.llm.call_llm(ROLE, dict, self.shape_prompt, messages, usage=usage)
        try:
            nodes = shape_nodes(raw)
        except ValueError as error:
            problem = str(error)
        else:
            faults = "\n".join(f"- {f}" for f in structure_faults(nodes))
            naming = naming_faults(nodes, market)
            if not (faults or naming):
                return nodes
            problem = "\n\n".join(x for x in (faults, naming) if x)
        logger.warning("  ✗ [%s] shape: reply 1/2 sent back:\n%s", ROLE, problem)
        messages += [
            {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
            {
                "role": "user",
                "content": f"Your previous reply was rejected:\n{problem}\n\n"
                "Reply again with the complete, corrected output only.",
            },
        ]
        raw = self.llm.call_llm(ROLE, dict, self.shape_prompt, messages, usage=usage)
        try:
            return parse_shape(raw)
        except ValueError as error:
            raise ModelOutputError(f"{ROLE}: tree shape: the reply was rejected:\n{error}", stage=STAGE) from None

    # --- the attach graph ------------------------------------------------------------
    def _graph(self):
        """START -> attach (one per experience) -> collect -> END"""
        graph = StateGraph(AttachState)
        graph.add_node("attach", self._attach)
        graph.add_node("collect", self._collect)
        graph.add_conditional_edges(START, self._each_experience, ["attach"])
        graph.add_edge("attach", "collect")
        graph.add_edge("collect", END)
        return graph.compile()

    def _each_experience(self, state: AttachState) -> List[Send]:
        return [
            Send("attach", {"position": n, "experience": e, "nodes": state["nodes"], "items": state["items"]})
            for n, e in state["todo"]
        ]

    def _attach(self, task: dict) -> dict:
        e, nodes, items = task["experience"], task["nodes"], task["items"]
        usage = Usage()
        try:
            with stage(STAGE):
                reply = self._ask(self.attach_prompt, attach_input(nodes, items, e), _parse_attach, f"e{e}", usage)
                block = build_links(reply, nodes, items, e)
        finally:
            add_usage(self.usage, usage, self._lock)
        work = [i.id for i in items.items if i.experience == e and i.type in ("action", "result")]
        logger.info(
            f"e{e}: {sum(map(len, block.values()))} links, {sum(i not in block for i in work)} of "
            f"{len(work)} action and result items unlinked; {cost(usage)}"
        )
        return {"answers": [(task["position"], block)]}

    def _collect(self, state: AttachState) -> dict:
        return {"attached": in_order(state["answers"])}

    # --- one call -----------------------------------------------------------------------
    def _ask(self, prompt: str, user: str, parse: Callable[[Any], T], what: str, usage: Usage) -> T:
        """The parsed reply; one that does not parse goes back once with what was wrong, then fails."""
        messages = [{"role": "user", "content": user}]
        for attempt in (1, 2):
            raw = self.llm.call_llm(ROLE, dict, prompt, messages, usage=usage)
            try:
                return parse(raw)
            except ValueError as error:
                problem = str(error)
            logger.warning("  ✗ [%s] %s: reply %d/2 rejected:\n%s", ROLE, what, attempt, problem)
            messages += [
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                {
                    "role": "user",
                    "content": f"Your previous reply was rejected:\n{problem}\n\n"
                    "Reply again with the complete, corrected output only.",
                },
            ]
        raise ModelOutputError(f"{ROLE}: tree {what}: the reply was rejected:\n{problem}", stage=STAGE)



def _parse_attach(raw: Any) -> Dict[str, Any]:
    try:
        return AttachReply.model_validate(raw).attach
    except ValidationError as error:
        raise ValueError(describe(error)) from None


__all__ = [
    "TreeBuilder",
    "attach_input",
    "build_links",
    "naming_faults",
    "parse_shape",
    "shape_input",
    "shape_nodes",
    "tree_lines",
]
