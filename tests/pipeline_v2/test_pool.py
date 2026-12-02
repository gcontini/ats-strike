"""The pool (S3): derived values, each ladder bullet on the rung it fills, the file, and the writer's
two fan-outs; and its review (S4).

No key, no network, no terminal: the writer runs on :class:`FakeLLM`, whose fake transport sits
inside a real ``ModelSelector``. Everything runs on the hand-made store of ``conftest.py`` with one
long story (``long_items``, ``long_tree``, ``long_profile``).
"""

from __future__ import annotations

import json
import time
from datetime import date

import pytest

from common.errors import ModelOutputError
from pipeline_v2 import ROLES, Pool, PoolReviewer, PoolWriter, pool_dump, resources_dir, settle_pool
from pipeline_v2.pool import batches, json_object
from pipeline_v2.pool_review import dumps, pieces_of
from pipeline_v2.tree_store import item_leaves
from pipeline_v2.pool_store import (
    Bullet,
    ExperiencePool,
    Frame,
    Group,
    Line,
    Skill,
    StoryPool,
    career_years,
    item_weights,
    lines,
    numbers,
    piece_nodes,
    story_work,
)

from pipeline_helpers import FakeLLM, tool_completion, user_text

TODAY = date(2026, 11, 19)


def sized(first: str, n: int) -> str:
    """A text of exactly ``n`` characters starting with ``first``."""
    text = (first + " the platform work" + " and more of it" * 30)[:n]
    return text[:-1] + "." if text.endswith(" ") else text[:-1] + "x"


# --- a clean hand-made pool ----------------------------------------------------------------------------
def rung(sid: str, r: int, w: str, covers, first=None) -> Bullet:
    size = {1: 80, 2: 150, 3: 250}[r]
    return Bullet(
        id=f"{sid}.r{r}.{w}",
        text=sized(first or ("Moved" if w == "a" else "I moved"), size),
        covers=list(covers),
    )


def ladder(sid: str, covers) -> list:
    return [rung(sid, r, w, covers) for r in (1, 2, 3) for w in ("a", "b")]


def clean_pool() -> Pool:
    s01 = StoryPool(
        story="e0.s01",
        ladder=ladder("e0.s01", ["e0.i03", "e0.i04", "e0.i05", "e0.i06", "e0.i07", "e0.i08"]),
        groups=[
            Group(
                id="e0.s01.g1",
                bullets=[
                    Bullet(id="e0.s01.g1.1", text=sized("Moved", 250), covers=["e0.i03", "e0.i04", "e0.i05"]),
                    Bullet(id="e0.s01.g1.2", text=sized("Then", 150), covers=["e0.i06", "e0.i07", "e0.i08"]),
                ],
            )
        ],
    )
    s02 = StoryPool(story="e0.s02", ladder=ladder("e0.s02", ["e0.i09", "e0.i10"]))
    s03 = StoryPool(
        story="e0.s03",
        ladder=[rung("e0.s03", 1, "a", ["e0.i11"]), rung("e0.s03", 1, "b", ["e0.i11"])],
    )
    e0 = ExperiencePool(
        experience=0,
        role_summary=Line(
            text="A team of five runs the payments platform of a retail bank.", uses=["e0.i01", "e0.i02"]
        ),
        compact=Line(text="Moved a bank's payments platform to Kubernetes.", uses=["e0.i04", "e0.i01"]),
        stories=[s01, s02, s03],
    )
    e1 = ExperiencePool(
        experience=1,
        role_summary=Line(text="An online shop selling garden tools.", uses=["e1.i01"]),
        compact=Line(text="Built the checkout pages of an online shop in Java.", uses=["e1.i02"]),
        stories=[StoryPool(story="e1.s01", ladder=ladder("e1.s01", ["e1.i02", "e1.i03"]))],
    )
    names = [("Kubernetes", "1.1.1"), ("Docker", "1.1.2"), ("Terraform", "1.2.1"), ("K8s operations", "1.1.1")]
    skills = [Skill(id=f"k{k:02d}", text=names[k % 4][0], nodes=[names[k % 4][1]]) for k in range(1, 26)]
    frames = [
        Frame(
            id=f"f{k}",
            family="Platform engineering",
            text="<<job_title>> with 11 years of work since 2015 on bank and shop platforms. "
            + sized("Moved", 150)
            + " Strong in <<keywords>>. <<sentence>>",
            uses=["e0.i04"],
        )
        for k in range(1, 5)
    ]
    return Pool(experiences=[e0, e1], skills=skills, frames=frames)


# --- derived values ------------------------------------------------------------------------------------
def test_lines_of_a_bullet_and_of_a_role_summary():
    assert (lines("x" * 96), lines("x" * 97), lines("x" * 192), lines("x" * 193)) == (1, 2, 2, 3)
    assert lines("x" * 100, 100) == 1 and lines("x" * 101, 100) == 2


def test_nodes_take_the_highest_level_with_context_clamped(long_items):
    leaves = item_leaves(long_items)
    assert piece_nodes(["e0.i01", "e0.i04", "e0.i05"], leaves) == {"1.1.1": 3, "1.1.2": 1, "2.1.1": 1}
    assert piece_nodes(["e0.i03"], leaves) == {}


def test_an_item_weighs_as_its_duty(long_items):
    weights = item_weights(long_items)
    assert "e0.i01" not in weights  # an item of the role summary
    assert (weights["e0.i11"], weights["e0.i09"]) == (1, 2)


def test_numbers_in_digits_and_words():
    assert numbers("Cut 3 hours to 40 minutes for Twelve teams and 1,500 users of e1 in S3 24/7") == [
        ("3", "3"),
        ("40", "40"),
        ("Twelve", "12"),
        ("1,500", "1,500"),
        ("24", "24"),
        ("7", "7"),
    ]


def test_career_years_count_present_to_today(long_profile):
    assert career_years(long_profile, TODAY) == 11  # March 2015 to November 2026: 141 months
    assert career_years(long_profile, date(2027, 2, 19)) == 12
    long_profile["experiences"][0]["dates"] = "sometime"
    assert career_years(long_profile, TODAY) == 4  # the readable one: 58 months


def test_story_work_counts_actions_and_results(long_items):
    assert story_work(long_items) == {"e0.s01": 5, "e0.s02": 2, "e0.s03": 1, "e1.s01": 2}


# --- the rungs --------------------------------------------------------------------------------------
def test_a_bullet_moves_up_or_down_to_the_rung_its_text_fills():
    pool = clean_pool()
    assert settle_pool(pool) == (pool, [])
    ladder = pool.experiences[0].stories[1].ladder  # e0.s02: r1.a, r1.b, r2.a, r2.b, r3.a, r3.b
    ladder[0].text = sized("Ran", 110)  # 2 lines
    ladder[4].text = sized("Ran", 300)  # over 3 lines: stays on rung 3
    ladder[5].text = sized("Ran", 90)  # 1 line
    settled, moves = settle_pool(pool)
    assert moves == [("e0.s02.r1.a", "e0.s02.r2.c"), ("e0.s02.r3.b", "e0.s02.r1.a")]
    assert [(r.id, len(r.text)) for r in settled.experiences[0].stories[1].ladder] == [
        ("e0.s02.r1.a", 90),
        ("e0.s02.r1.b", 80),
        ("e0.s02.r2.a", 150),
        ("e0.s02.r2.b", 150),
        ("e0.s02.r2.c", 110),
        ("e0.s02.r3.a", 300),
    ]


def test_the_file_survives_a_round_trip_one_piece_per_line():
    pool = clean_pool()
    text = pool_dump(pool)
    assert Pool.model_validate_json(text) == pool
    assert '{"id": "e0.s02.r1.a", "text": ' in text
    assert all(line.count('"text"') <= 1 for line in text.splitlines())


# --- the writer ---------------------------------------------------------------------------------------
def kind(body: dict) -> str:
    text = user_text(body)
    return "experience" if "EXPERIENCE CONTEXT:" in text else "ladder" if "\nSTORIES:\n" in text else "profile"


def experience_reply(body: dict) -> str:
    text = user_text(body)
    context = text.split("EXPERIENCE CONTEXT:\n")[1].split("\n\nITEMS:")[0].splitlines()
    action = next(line.split()[0] for line in text.split("ITEMS:\n")[1].splitlines() if "[action" in line)
    e = action.split(".")[0]
    return json.dumps(
        {
            "role_summary": {"text": f"The {e} team ran the platform.", "uses": [x.split()[0] for x in context]},
            "compact": {"text": "Built the platform.", "uses": [action]},
        }
    )


def story_blocks(body: dict) -> list:
    """(story id, LONG?, item ids) of each story in a ladder call."""
    out = []
    for block in user_text(body).split("\nSTORIES:\n")[1].split("\n\n"):
        head, _anchor, *items = block.splitlines()
        out.append((head.split()[0].rstrip(":"), "(LONG" in head, [x.split()[0] for x in items]))
    return out


def rung_text(sid: str, r: int, w: str) -> str:
    """A rung's text that fills its lines: "e0.s01 r1 a" on rung 1, padded to 150 and 250 characters above."""
    return f"{sid} r{r} {w}" if r == 1 else sized(f"{sid} r{r} {w}", {2: 150, 3: 250}[r])


def ladder_reply(body: dict, groups_for_all: bool = False, skip: str = "") -> str:
    stories = []
    for sid, long, ids in story_blocks(body):
        if sid == skip:
            continue
        b = {"covers": ids[-1:]}
        stories.append(
            {
                "id": sid,
                "ladder": [
                    {"rung": r, "wording": w, "text": rung_text(sid, r, w), **b} for r in (1, 2, 3) for w in ("a", "b")
                ],
                "groups": [{"group": 1, "text": f"{sid} g1.1", **b}, {"group": 1, "text": f"{sid} g1.2", **b}]
                if long or groups_for_all
                else [],
            }
        )
    return json.dumps({"stories": stories})


def profile_reply(body: dict) -> str:
    leaves = user_text(body).split("PROVEN LEAVES:\n")[1].split("\n\n")[0].splitlines()
    return json.dumps(
        {
            "skills": [{"text": " ".join(x.split()[1:]).split(" |")[0], "nodes": [x.split()[0]]} for x in leaves],
            "frames": [{"family": "Platform", "text": "<<job_title>> <<keywords>> <<sentence>>", "uses": ["e0.i04"]}],
        }
    )


def answer(body: dict) -> str:
    return {"experience": experience_reply, "ladder": ladder_reply, "profile": profile_reply}[kind(body)](body)


def fake(reply=answer) -> FakeLLM:
    llm = FakeLLM(roles=ROLES)
    llm["compile"].replies = [reply]
    return llm


def writer(llm) -> PoolWriter:
    def prompt(name: str) -> str:
        return (resources_dir() / f"sys_prompt_pool_{name}.txt").read_text(encoding="utf-8")

    return PoolWriter(
        llm=llm,
        experience_prompt=prompt("experience"),
        ladder_prompt=prompt("ladder"),
        profile_prompt=prompt("profile"),
        rules=prompt("rules"),
    )


def write(llm, items, tree, profile, **kwargs) -> Pool:
    return writer(llm).write(items, tree, profile, today=TODAY, **kwargs)


def kinds(llm) -> list:
    return [kind(c) for c in llm["compile"].calls]


def test_batches_put_a_long_story_alone_and_the_others_in_even_calls_of_four(long_items):
    stories = long_items.experiences[0].stories
    work = story_work(long_items)
    assert [[s.id for s in b] for b in batches(stories, work)] == [["e0.s01"], ["e0.s02", "e0.s03"]]
    many = [stories[1].model_copy(update={"id": f"e0.s{k:02d}"}) for k in range(1, 6)]
    assert [len(b) for b in batches(many, {s.id: 2 for s in many})] == [3, 2]
    assert [len(b) for b in batches(many[:4], {s.id: 2 for s in many})] == [4]


def test_a_first_write_makes_experience_calls_then_ladder_calls_and_one_profile_call(
    long_items, long_tree, long_profile
):
    llm = fake()
    pool = write(llm, long_items, long_tree, long_profile)
    assert kinds(llm)[:2] == ["experience", "experience"]
    assert sorted(kinds(llm)[2:]) == ["ladder", "ladder", "ladder", "profile"]
    assert [r.id for r in pool.experiences[0].stories[0].ladder] == [
        f"e0.s01.r{r}.{w}" for r in (1, 2, 3) for w in ("a", "b")
    ]
    assert [[b.id for b in g.bullets] for g in pool.experiences[0].stories[0].groups] == [
        ["e0.s01.g1.1", "e0.s01.g1.2"]
    ]
    assert [k.id for k in pool.skills] == ["k01", "k02", "k03", "k04"] and pool.frames[0].id == "f1"
    system = llm["compile"].calls[0]["messages"][0]["content"]
    assert system.startswith("You write two lines") and "SENTENCE VARIETY" in system


def test_each_ladder_call_sees_its_role_summary_its_setting_and_only_its_stories(long_items, long_tree, long_profile):
    llm = fake()
    write(llm, long_items, long_tree, long_profile)
    seen = []
    for call in (c for c in llm["compile"].calls if kind(c) == "ladder"):
        text = user_text(call)
        ids = [sid for sid, _, _ in story_blocks(call)]
        e = ids[0].split(".")[0]
        assert all(sid.startswith(e + ".") for sid in ids)
        assert f"ROLE SUMMARY: The {e} team ran the platform.\nIt states: " in text
        setting = text.split("SETTING:\n")[1].split("\n\nSTORIES:")[0].splitlines()
        assert [x.split()[0] for x in setting] == [
            i.id for i in long_items.items if i.experience == int(e[1:]) and i.type == "context"
        ]
        seen += ids
    assert sorted(seen) == ["e0.s01", "e0.s02", "e0.s03", "e1.s01"]
    first = next(c for c in llm["compile"].calls if kind(c) == "ladder" and story_blocks(c)[0][0] == "e0.s01")
    assert "It states: e0.i01, e0.i02" in user_text(first)
    assert "e0.s01 (LONG): Move to Kubernetes\n  ANCHOR: e0.i04\n  e0.i03 [context]" in user_text(first)


def test_a_long_story_is_alone_in_its_call(long_items, long_tree, long_profile):
    llm = fake()
    write(llm, long_items, long_tree, long_profile)
    calls = [[sid for sid, _, _ in story_blocks(c)] for c in llm["compile"].calls if kind(c) == "ladder"]
    assert ["e0.s01"] in calls and ["e0.s02", "e0.s03"] in calls


def test_answers_land_on_their_own_experience_whatever_order_the_calls_finish(long_items, long_tree, long_profile):
    def slow_first(body):
        if kind(body) == "experience":
            time.sleep(0.1 if "e0.i" in user_text(body) else 0)
        elif kind(body) == "ladder":
            time.sleep(0.1 if story_blocks(body)[0][0].startswith("e0") else 0)
        return answer(body)

    pool = write(fake(slow_first), long_items, long_tree, long_profile)
    assert [b.experience for b in pool.experiences] == [0, 1]
    assert pool.experiences[0].role_summary.text == "The e0 team ran the platform."
    assert pool.experiences[1].role_summary.text == "The e1 team ran the platform."
    assert [s.story for s in pool.experiences[0].stories] == ["e0.s01", "e0.s02", "e0.s03"]
    assert [s.story for s in pool.experiences[1].stories] == ["e1.s01"]


def test_a_group_of_a_short_story_is_dropped(long_items, long_tree, long_profile):
    pool = write(
        fake(lambda body: ladder_reply(body, groups_for_all=True) if kind(body) == "ladder" else answer(body)),
        long_items,
        long_tree,
        long_profile,
    )
    e0 = pool.experiences[0]
    assert len(e0.stories[0].groups) == 1 and e0.stories[1].groups == [] and e0.stories[2].groups == []


def test_a_rung_that_fills_fewer_lines_moves_to_the_rung_it_fills(long_items, long_tree, long_profile):
    def thin(body):
        if kind(body) != "ladder":
            return answer(body)
        reply = json.loads(ladder_reply(body))
        for s in reply["stories"]:
            for r in s["ladder"]:
                if r["rung"] == 3:
                    r["text"] = sized("Moved", 190 if r["wording"] == "a" else 200)  # a: 2 lines; b: 3
                if s["id"] == "e0.s03" and r["rung"] == 2:
                    r["text"] = sized("Ran", 90)  # both: 1 line
        return json.dumps(reply)

    e0 = write(fake(thin), long_items, long_tree, long_profile).experiences[0]
    assert [r.id for r in e0.stories[1].ladder] == [
        "e0.s02.r1.a",
        "e0.s02.r1.b",
        "e0.s02.r2.a",
        "e0.s02.r2.b",
        "e0.s02.r2.c",
        "e0.s02.r3.b",
    ]
    assert e0.stories[1].ladder[4].text == sized("Moved", 190)
    # e0.s03: both rung-2 bullets move to rung 1 (c, d); the 2-line r3.a then takes rung 2's free a
    assert [r.id.split(".", 2)[2] for r in e0.stories[2].ladder] == ["r1.a", "r1.b", "r1.c", "r1.d", "r2.a", "r3.b"]


def test_a_second_bullet_for_a_rung_is_kept_when_the_first_moves_down(long_items, long_tree, long_profile):
    def twice(body):
        if kind(body) != "ladder":
            return answer(body)
        reply = json.loads(ladder_reply(body))
        for s in reply["stories"]:
            if s["id"] == "e0.s02":
                first = next(r for r in s["ladder"] if (r["rung"], r["wording"]) == (2, "a"))
                s["ladder"].append(dict(first, text=sized("Ran", 150)))  # a second r2.a, 2 lines
                first["text"] = sized("Ran", 90)  # the first r2.a fills 1 line
        return json.dumps(reply)

    e0 = write(fake(twice), long_items, long_tree, long_profile).experiences[0]
    ladder = {r.id: r.text for r in e0.stories[1].ladder}
    assert (ladder["e0.s02.r1.c"], ladder["e0.s02.r2.a"]) == (sized("Ran", 90), sized("Ran", 150))


def test_a_fourth_group_and_a_second_rung_are_dropped(long_items, long_tree, long_profile):
    def many(body):
        if kind(body) != "ladder":
            return answer(body)
        reply = json.loads(ladder_reply(body))
        for s in reply["stories"]:
            s["ladder"].append(dict(s["ladder"][0], text="again"))
            s["groups"] = [dict(b, group=n) for n in (1, 2, 3, 4) for b in s["groups"]]
        return json.dumps(reply)

    e0 = write(fake(many), long_items, long_tree, long_profile).experiences[0]
    assert [g.id for g in e0.stories[0].groups] == ["e0.s01.g1", "e0.s01.g2", "e0.s01.g3"]
    assert [r.text for r in e0.stories[0].ladder if r.id == "e0.s01.r1.a"] == ["e0.s01 r1 a"]


def test_a_reply_missing_a_story_goes_back_once(long_items, long_tree, long_profile):
    asked = []

    def forgetful(body):
        if kind(body) == "ladder" and story_blocks(body)[0][0] == "e0.s02":
            asked.append(body)
            return ladder_reply(body, skip="e0.s03") if len(asked) == 1 else ladder_reply(body)
        return answer(body)

    llm = fake(forgetful)
    pool = write(llm, long_items, long_tree, long_profile)
    assert len(asked) == 2 and len(llm["compile"].calls) == 7
    assert (
        "Your previous reply was rejected:\n- story e0.s03 is missing: write it" in asked[1]["messages"][-1]["content"]
    )
    assert [s.story for s in pool.experiences[0].stories] == ["e0.s01", "e0.s02", "e0.s03"]


def test_json_object_says_where_the_json_breaks():
    assert json_object('```json\n{"a": [1]}\n```') == {"a": [1]}
    with pytest.raises(ValueError) as caught:
        json_object('{"groups": [[{"text": "x"}]}]')
    assert str(caught.value) == (
        "- the JSON breaks at character 27: Expecting ',' delimiter. "
        'Around it: ...{"groups": [[{"text": "x"}]<<HERE>>}]...'
    )
    with pytest.raises(ValueError, match="it is not a JSON object"):
        json_object("[1, 2]")


def test_a_broken_json_goes_back_once_with_where_it_breaks(long_items, long_tree, long_profile):
    sent = []

    def mismatched(body):
        if kind(body) == "ladder" and story_blocks(body)[0][0] == "e0.s01":
            sent.append(body)
            if len(sent) == 1:
                return ladder_reply(body).replace("}]}]}", "}]}]")
        return answer(body)

    llm = fake(mismatched)
    write(llm, long_items, long_tree, long_profile)
    assert len(sent) == 2 and len(llm["compile"].calls) == 7
    assert "- the JSON breaks at character" in sent[1]["messages"][-1]["content"]


def test_a_reply_that_stays_wrong_fails_with_stage_bullet_writing(long_items, long_tree, long_profile):
    def bad_rung(body):
        if kind(body) != "ladder":
            return answer(body)
        reply = json.loads(ladder_reply(body))
        reply["stories"][0]["ladder"][0]["rung"] = 4
        reply["stories"][0]["ladder"][1]["wording"] = "c"
        return json.dumps(reply)

    with pytest.raises(ModelOutputError) as caught:
        write(fake(bad_rung), long_items, long_tree, long_profile)
    assert caught.value.stage == "Bullet writing"
    assert "rung 4 (1, 2 or 3)" in str(caught.value) and "wording 'c' (a or b)" in str(caught.value)


def test_every_call_is_counted(long_items, long_tree, long_profile):
    w = writer(fake())
    w.write(long_items, long_tree, long_profile, today=TODAY)
    assert w.usage.calls == 6
    assert (w.usage.input_tokens, w.usage.thinking_tokens, w.usage.output_tokens) == (66, 12, 120)


def test_a_failed_call_is_counted_too(long_items, long_tree, long_profile):
    w = writer(fake(lambda body: answer(body) if kind(body) != "profile" else json.dumps({"skills": []})))
    with pytest.raises(ModelOutputError):
        w.write(long_items, long_tree, long_profile, today=TODAY)
    assert w.usage.calls >= 2 + 2  # the experience calls, the profile call twice


# --- the review (S4) -----------------------------------------------------------------------------------
def reviewing(replacements: list) -> FakeLLM:
    """The validation role: on e0's first round, ``replacements`` (duty 1 is the compact line, duty 2
    e0.s01.r1.a); every other round, and e1, "OK"."""
    llm = FakeLLM(roles=ROLES)

    def answer(body: dict):
        text = user_text(body)
        if "Example Bank" in text and "ATTEMPT: 1\n" in text:
            return tool_completion("fake-validation", [("replace_in_duties", r) for r in replacements])
        return "OK"

    llm["review"].replies = [answer]
    return llm


def review(llm, items, tree, profile):
    prompt = (resources_dir() / "sys_prompt_pool_review.txt").read_text(encoding="utf-8")
    return PoolReviewer(llm=llm, prompt=prompt).review(clean_pool(), profile)


def test_a_replacement_is_applied_to_the_piece_and_nothing_else(long_items, long_tree, long_profile):
    fix = {"old": "Moved a bank's", "new": "Took a bank's", "duty": 1, "reason": "Syntax: x"}
    llm = reviewing([fix])
    pool, asked = review(llm, long_items, long_tree, long_profile)
    before = clean_pool()

    assert pool.experiences[0].compact.text == "Took a bank's payments platform to Kubernetes."
    assert pool.experiences[0].compact.uses == before.experiences[0].compact.uses
    assert pool.experiences[0].stories == before.experiences[0].stories
    assert pool.experiences[1] == before.experiences[1]
    assert asked == 1
    first = next(
        c for c in llm["review"].calls if "Example Bank" in user_text(c) and "ATTEMPT: 1\n" in user_text(c)
    )
    shown = user_text(first)
    assert '"duty_ids": [\n    "e0.compact",\n    "e0.s01.r1.a"' in shown
    assert dumps(long_profile["experiences"][0]) in shown and "Example Shop" not in shown  # its own experience
    assert first["tools"][0]["function"]["name"] == "replace_in_duties"
    assert len(llm["review"].calls) == 3  # e0 twice (the fix, then OK), e1 once


def test_a_replacement_is_refused_on_each_piece_whose_line_count_it_changes(long_items, long_tree, long_profile):
    """Without a duty the call hits every wording a of e0: each rung 1 would fill 2 lines and keeps its
    text; rungs 2 and 3 and the group bullet still fit and change. The refusal goes back to the model."""
    old = "Moved the platform work"
    llm = reviewing([{"old": old, "new": old + " for the retail bank"}])
    pool, _ = review(llm, long_items, long_tree, long_profile)

    def texts(block) -> dict:
        return {b.id: b.text for s in block.stories for b in [*s.ladder, *(x for g in s.groups for x in g.bullets)]}

    before, after = texts(clean_pool().experiences[0]), texts(pool.experiences[0])
    assert sorted(i for i in after if after[i] != before[i]) == [
        "e0.s01.g1.1",
        "e0.s01.r2.a",
        "e0.s01.r3.a",
        "e0.s02.r2.a",
        "e0.s02.r3.a",
    ]
    retry = next(c for c in llm["review"].calls if "ATTEMPT: 2\n" in user_text(c))
    assert (
        "FAILED REPLACEMENTS:\n'Moved the platform work' refused in duty 2: it would fill 2 printed line(s), "
        "more than 1 (100 characters, 96 a line); duty 10: " in user_text(retry)
    )


def test_a_bullet_a_replacement_shortens_moves_to_the_rung_it_fills(long_items, long_tree, long_profile):
    """Only more lines are refused. e0.s02.r2.a cut to one line goes in, and at the end of the review
    it moves to rung 1 as its first free wording, c, by the writer's rule."""
    two_lines = clean_pool().experiences[0].stories[1].ladder[2]
    assert two_lines.id == "e0.s02.r2.a" and lines(two_lines.text) == 2
    llm = reviewing([{"old": two_lines.text[23:], "new": ".", "duty": 12}])
    pool, _ = review(llm, long_items, long_tree, long_profile)

    assert not any("FAILED REPLACEMENTS" in user_text(c) for c in llm["review"].calls)
    ladder = pool.experiences[0].stories[1].ladder
    assert [r.id for r in ladder] == [
        "e0.s02.r1.a",
        "e0.s02.r1.b",
        "e0.s02.r1.c",
        "e0.s02.r2.b",
        "e0.s02.r3.a",
        "e0.s02.r3.b",
    ]
    assert (ladder[2].text, ladder[2].covers) == ("Moved the platform work.", two_lines.covers)


def test_a_bullet_the_review_empties_is_dropped_and_the_pool_reads_back(long_items, long_tree, long_profile):
    """An emptied ladder bullet and an emptied group bullet are dropped, not moved to a rung 0, so the
    stored pool.json reads back; a group left with no bullet goes too."""
    before = clean_pool().experiences[0]
    pieces = pieces_of(before)
    rung = next(i for i, p in enumerate(pieces) if p["id"] == "e0.s02.r2.a")
    group = next((s, g) for s in before.stories for g in s.groups)
    emptied = [{"old": pieces[rung]["text"], "new": "", "duty": rung}]
    emptied += [{"old": b.text, "new": "", "duty": [p["id"] for p in pieces].index(b.id)} for b in group[1].bullets]
    pool, _ = review(reviewing(emptied), long_items, long_tree, long_profile)

    stories = {s.story: s for s in pool.experiences[0].stories}
    assert "e0.s02.r2.a" not in [r.id for r in stories["e0.s02"].ladder]
    assert group[1].id not in [g.id for g in stories[group[0].story].groups]
    assert Pool.model_validate_json(pool.model_dump_json()) == pool
