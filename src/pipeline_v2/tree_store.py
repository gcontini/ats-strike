"""The store's second layer: one competence tree shared by every CV, and the market it is named by.

Three levels (discipline "4", competence "4.1", leaf "4.1.2"), named the way job descriptions
name things. Each experience's items are linked to the leaves they prove (S2), and the links are
kept on the items (``Item.leaves``), not here. The file holds the nodes: what the calls and the
user decided, hand notes included. What follows from the nodes and the items — each leaf's
status, the market's frequencies — is recomputed on every load (:func:`leaf_status`), so it is
current after a hand edit.

Pure: values in, values out.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Mapping, Optional, Sequence

from .store import Item, Items, _Strict, squash
from .terms import has_term, norm

#: A market term asked this often must be some node's name, alias or counts-as term.
OFTEN_SHARE = 0.05
OFTEN_JOBS = 3
#: Statuses, best first.
STATUSES = ("proven", "weak", "ghost")

_COMPOUND = re.compile(r"\s&\s|\sand\s|(?<=\w{4})/(?=\w{4})", re.I)


# --- the market ---------------------------------------------------------------------
class MarketTerm(_Strict):
    term: str  # the most common spelling
    jobs: int  # build runs whose key points list it
    asked: float  # share of corpus analyses listing it
    share: float  # share of corpus JD texts containing it (has_term)


class MarketRequirement(_Strict):
    name: str
    importance: int
    keywords: List[str]


class Market(_Strict):
    build_jobs: int
    corpus_jobs: int
    excluded: Dict[str, int]  # {"test": 50, "held_out": 10, "duplicates": n}
    terms: List[MarketTerm]
    requirements: List[MarketRequirement]


# --- the tree -----------------------------------------------------------------------
class Node(_Strict):
    id: str  # "4", "4.1", "4.1.2"
    name: str  # one plain market term, English
    aliases: List[str] = []  # the same thing, English and Italian
    counts_as: List[str] = []  # narrower things that prove it; never swapped
    shape_proven: bool = False  # what the shape call expected: a check, not a status
    outside: str = ""  # where the profile shows it outside the experiences
    confirmed: bool = False  # set by hand: the user backs a weak leaf


class Tree(_Strict):
    nodes: List[Node]  # parents before children


# --- small pure helpers -------------------------------------------------------------
def level(node_id: str) -> int:
    return node_id.count(".") + 1


def parent(node_id: str) -> Optional[str]:
    return node_id.rsplit(".", 1)[0] if "." in node_id else None


def terms_of(node: Node, counts_as: bool = True) -> List[str]:
    """The node's name and aliases, and its counts-as terms unless ``counts_as`` is false."""
    return [node.name, *node.aliases, *(node.counts_as if counts_as else [])]


def market_order(term: MarketTerm) -> tuple:
    """The market list's order: the most common in the corpus texts first."""
    return (-term.share, -term.jobs, -term.asked, term.term.lower())


def with_profile(market: Market, items: Items, skills: Sequence[str]) -> Market:
    """The market the shape call reads: the corpus part shipped in ``resources/v2/market.json``,
    joined with the profile's own terms — the items' tech and the skills list, each skill whole.

    A term the corpus part holds keeps its counts. One it does not hold is added with none: its
    counts would come from the job descriptions, which the server does not have. Its spelling is
    the one the profile uses most.
    """
    have = {norm(t.term) for t in market.terms}
    spellings: Dict[str, Counter] = defaultdict(Counter)
    for term in [t for i in items.items for t in i.tech] + list(skills):
        key = norm(term)
        if key and key not in have:
            spellings[key][term.strip()] += 1
    added = [MarketTerm(term=squash(c.most_common(1)[0][0]), jobs=0, asked=0.0, share=0.0) for c in spellings.values()]
    return market.model_copy(update={"terms": sorted([*market.terms, *added], key=market_order)})


def is_compound(name: str) -> bool:
    """ " & ", " and ", or a "/" between two words longer than 3 characters ("CI/CD" passes)."""
    return bool(_COMPOUND.search(name))


def _work(item: Optional[Item]) -> bool:
    return item is not None and item.type in ("action", "result")


def item_leaves(items: Items) -> Dict[str, Dict[str, int]]:
    """item id -> {leaf id: level}; a context item's level clamped to 1, a hand edit may set more."""
    return {
        i.id: {leaf: min(lvl, 1) if i.type == "context" else lvl for leaf, lvl in i.leaves.items()}
        for i in items.items
        if i.leaves
    }


def leaf_links(items: Items) -> Dict[str, Dict[str, int]]:
    """leaf id -> {item id: level}: :func:`item_leaves` turned round."""
    out: Dict[str, Dict[str, int]] = defaultdict(dict)
    for iid, leaves in item_leaves(items).items():
        for leaf, lvl in leaves.items():
            out[leaf][iid] = lvl
    return dict(out)


def with_leaves(items: Items, links: Mapping[str, Mapping[str, int]]) -> Items:
    """The items with their leaves set from ``links`` (item id -> {leaf id: level}); an item that
    ``links`` does not name has none."""
    return items.model_copy(
        update={"items": [i.model_copy(update={"leaves": dict(links.get(i.id, {}))}) for i in items.items]}
    )


# --- status (decision 3) --------------------------------------------------------------
def leaf_status(tree: Tree, items: Items) -> Dict[str, str]:
    """Every node's status, computed, never taken from the model.

    - proven: a level-3 link from an action or result; two or more action or result items at
      any level; ``outside``; or ``confirmed``.
    - weak: exactly one action or result item at level 1 or 2; or context items only.
    - ghost: nothing.

    A competence or discipline takes the best status among its children.
    """
    by_id = {i.id: i for i in items.items}
    linked = leaf_links(items)
    status: Dict[str, str] = {}
    for node in tree.nodes:
        if level(node.id) != 3:
            continue
        mine = linked.get(node.id, {})
        work = {iid: lvl for iid, lvl in mine.items() if _work(by_id.get(iid))}
        if node.outside or node.confirmed or len(work) >= 2 or 3 in work.values():
            status[node.id] = "proven"
        elif mine:
            status[node.id] = "weak"
        else:
            status[node.id] = "ghost"
    for node in sorted(tree.nodes, key=lambda n: -level(n.id)):
        if level(node.id) < 3:
            children = [status[c.id] for c in tree.nodes if parent(c.id) == node.id and c.id in status]
            status[node.id] = min(children, key=STATUSES.index) if children else "ghost"
    return {n.id: status[n.id] for n in tree.nodes}


# --- outside (decision 6) ---------------------------------------------------------------
def propose_outside(
    nodes: Iterable[Node], skills: Sequence[str], certifications: Sequence[str], languages: str
) -> Dict[str, str]:
    """leaf id -> where the profile shows it outside the experiences: a leaf whose name or alias
    occurs in the skills list, a certification's name, or the languages line."""
    out: Dict[str, str] = {}
    for node in nodes:
        if level(node.id) != 3:
            continue
        terms = terms_of(node, counts_as=False)
        if any(has_term(t, skill) for t in terms for skill in skills):
            out[node.id] = "skills list"
            continue
        cert = next((c for c in certifications if any(has_term(t, c) for t in terms)), None)
        if cert is not None:
            out[node.id] = f"certification: {cert}"
        elif any(has_term(t, languages) for t in terms):
            out[node.id] = "languages"
    return out


# --- checks ------------------------------------------------------------------------------
def unasked(nodes: Iterable[Node], market: Market) -> List[MarketTerm]:
    """Market terms asked often (``share`` >= 5% or ``jobs`` >= 3) that equal no node's name, alias
    or counts-as term, case and spaces normalized."""
    carried = {norm(t) for n in nodes for t in terms_of(n)}
    return [t for t in market.terms if (t.share >= OFTEN_SHARE or t.jobs >= OFTEN_JOBS) and norm(t.term) not in carried]


def structure_faults(nodes: Sequence[Node]) -> List[str]:
    """The faults that make a tree unusable: an id twice, a bad id, a fourth level, a missing
    parent, a child before its parent, a discipline or competence with no children."""
    faults: List[str] = []
    seen: set = set()
    for node in nodes:
        if node.id in seen:
            faults.append(f"{node.id}: two nodes have this id")
        if not re.fullmatch(r"[1-9]\d*(\.[1-9]\d*){0,2}", node.id):
            faults.append(
                f"{node.id}: not an id of the form 4, 4.1 or 4.1.2"
                if node.id.count(".") < 3
                else f"{node.id}: deeper than three levels"
            )
        elif parent(node.id) is not None and parent(node.id) not in seen:
            ids = {n.id for n in nodes}
            faults.append(
                f"{node.id}: listed before its parent {parent(node.id)}"
                if parent(node.id) in ids
                else f"{node.id}: no parent {parent(node.id)}"
            )
        seen.add(node.id)
    has_children = {parent(n.id) for n in nodes}
    faults += [f"{n.id} {n.name}: no children" for n in nodes if level(n.id) < 3 and n.id not in has_children]
    return faults


def tree_dump(tree: Tree) -> str:
    """The file's text: one node per line, so a hand edit and a diff stay readable."""
    nodes = ",\n".join("  " + json.dumps(n.model_dump(), ensure_ascii=False) for n in tree.nodes)
    return f'{{\n "nodes": [\n{nodes}\n ]\n}}\n'


__all__ = [
    "Market",
    "MarketRequirement",
    "MarketTerm",
    "Node",
    "Tree",
    "item_leaves",
    "leaf_links",
    "leaf_status",
    "level",
    "market_order",
    "parent",
    "propose_outside",
    "structure_faults",
    "tree_dump",
    "unasked",
    "with_leaves",
    "with_profile",
]
