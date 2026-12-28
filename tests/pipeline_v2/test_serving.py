"""The facade (Serving): the store completed from the pack's ``cache/``, then a CV.

No key, no network: the fake HTTP client inside a real ``ModelSelector`` answers every role, with
the fake replies of the step tests (the compile by :func:`v2_helpers.cut`, the tree by
``test_tree``'s, the pool by ``test_pool``'s). The example candidate's pack, the shipped market.
"""

from __future__ import annotations

import json
import shutil

import pytest
from pipeline_helpers import EXAMPLE_CANDIDATE, FakeLLM, section, user_text
from test_pool import answer as pool_answer
from test_pool import sized
from test_tree import answer as tree_answer
from v2_helpers import cut

from common.errors import BadPartError
from common.sink import Sink
from pipeline_v2 import ROLES, PipelineV2, resources_dir
from pipeline_v2.facade import prompts, template

needs_latex = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="pdflatex not installed")

JD = b"Cloud Engineer. We need Kubernetes and Agile, and Terraform would help."


class Recorder(Sink):
    """A sink that keeps everything it is handed."""

    def __init__(self) -> None:
        self.statuses: list = []
        self.outputs: list = []

    def status(self, status: str, detail: str = "") -> None:
        self.statuses.append(status)

    def store(self, output) -> None:
        self.outputs.append(output)

    def names(self, location: str) -> list:
        return [o.name for o in self.outputs if o.location == location]

    def cache(self) -> dict:
        """What the client keeps in the server folder's ``cache/``, as the pack sends it back."""
        return {f"cache/{o.name}": o.content.encode() for o in self.outputs if o.location == "CACHE"}


def pack() -> dict:
    return {p.name: p.read_bytes() for p in EXAMPLE_CANDIDATE.iterdir()}


MARKER = "% pack template marker"


def marked_template() -> bytes:
    """The shipped template with a line of its own in front, so a CV that used the pack's is told apart."""
    return (MARKER + "\n" + (resources_dir() / "resume.tex.jinja").read_text(encoding="utf-8")).encode()


def fake() -> FakeLLM:
    """Every role answered: the store's calls by the step tests' fakes, the job's with no edits."""
    llm = FakeLLM(roles=ROLES)

    def compile_reply(body: dict) -> str:
        text = user_text(body)
        if text.startswith("EXPERIENCE:\n"):
            return cut(body)
        if "MARKET TERMS" in text or text.startswith("TREE:\n"):
            return tree_answer(body)
        return pool_answer(body)

    requirements = [
        {"id": 1, "requirement": "Kubernetes", "keywords": ["Kubernetes"], "importance": 100, "node": "1.1.1"},
        {"id": 2, "requirement": "Agile", "keywords": ["Agile"], "importance": 80, "node": "2.1.1"},
    ]
    llm["compile"].replies = [compile_reply]
    llm["review"].replies = ["OK"]
    llm["allocate"].replies = [
        json.dumps({"title": "Cloud Engineer", "requirements": [{**r, "relation": "same"} for r in requirements]})
    ]
    llm["varnish"].replies = [
        json.dumps({"experiences": {}, "edits": [], "titles": {}}),
        json.dumps({"replacements": []}),
    ]
    llm["headline"].replies = [json.dumps({"job_title": "Cloud Engineer", "sentence": ""})]
    llm["highlight"].replies = [lambda body: json.dumps(section(body, "CV"))]
    return llm


def store_calls(llm: FakeLLM) -> int:
    return len(llm["compile"].calls) + len(llm["review"].calls)


def test_prompts_keeps_shipped_when_pack_has_none():
    shipped = {"allocate": "ALLOCATE PROMPT", "highlight": "HIGHLIGHT PROMPT"}
    result = prompts({}, shipped)
    assert result == shipped


def test_prompts_replaces_with_pack_file():
    shipped = {"allocate": "ALLOCATE PROMPT", "highlight": "HIGHLIGHT PROMPT"}
    pack = {"sys_prompt_allocate.txt": b"MY ALLOCATE"}
    result = prompts(pack, shipped)
    assert result == {"allocate": "MY ALLOCATE", "highlight": "HIGHLIGHT PROMPT"}


def test_prompts_strips_bom():
    shipped = {"allocate": "ALLOCATE PROMPT"}
    pack = {"sys_prompt_allocate.txt": "﻿MY ALLOCATE".encode("utf-8")}
    result = prompts(pack, shipped)
    assert result["allocate"] == "MY ALLOCATE"


def test_prompts_ignores_unknown_sys_prompt_files():
    shipped = {"allocate": "ALLOCATE PROMPT"}
    pack = {"sys_prompt_unknown.txt": b"UNKNOWN"}
    result = prompts(pack, shipped)
    assert result == shipped


def test_prompts_raises_on_non_utf8_file():
    shipped = {"allocate": "ALLOCATE PROMPT"}
    pack = {"sys_prompt_allocate.txt": b"\xff\xfe\x00"}
    with pytest.raises(BadPartError, match="sys_prompt_allocate.txt"):
        prompts(pack, shipped)


@needs_latex
def test_a_pack_sys_prompt_allocate_txt_overrides_the_shipped_prompt(tmp_path):
    built = Recorder()
    PipelineV2(llm=fake()).cv(pack(), {"job_description.txt": JD}, {}, tmp_path / "a", built)
    (tmp_path / "b").mkdir()
    llm, sink = fake(), Recorder()
    my_allocate = b"MY ALLOCATE PROMPT"
    override_pack = {**pack(), **built.cache(), "sys_prompt_allocate.txt": my_allocate}
    PipelineV2(llm=llm).cv(override_pack, {"job_description.txt": JD}, {}, tmp_path / "b", sink)
    system = next(m["content"] for m in llm["allocate"].calls[0]["messages"] if m["role"] == "system")
    assert system.startswith(my_allocate.decode("utf-8"))
    assert not system.startswith((resources_dir() / "sys_prompt_allocate.txt").read_text(encoding="utf-8"))


def test_template_keeps_shipped_when_pack_has_none():
    assert template({}, "SHIPPED") == "SHIPPED"


def test_template_replaces_with_pack_file():
    assert template({"resume.tex.jinja": b"MINE"}, "SHIPPED") == "MINE"


@needs_latex
def test_a_pack_template_replaces_the_shipped_one_in_a_render(tmp_path):
    built = Recorder()
    PipelineV2(llm=fake()).cv(pack(), {"job_description.txt": JD}, {}, tmp_path / "a", built)
    document = next(o.content for o in built.outputs if o.name == "cv.json").encode()
    (tmp_path / "b").mkdir()
    sink = Recorder()
    PipelineV2(llm=fake()).render(
        {**pack(), "resume.tex.jinja": marked_template()}, {"cv.json": document}, tmp_path / "b", sink
    )
    assert MARKER in next(o.content for o in sink.outputs if o.name == "cv.tex")


@needs_latex
def test_a_pack_template_replaces_the_shipped_one_in_a_cv(tmp_path):
    built = Recorder()
    PipelineV2(llm=fake()).cv(pack(), {"job_description.txt": JD}, {}, tmp_path / "a", built)
    (tmp_path / "b").mkdir()
    sink = Recorder()
    marked = {**pack(), **built.cache(), "resume.tex.jinja": marked_template()}
    PipelineV2(llm=fake()).cv(marked, {"job_description.txt": JD}, {}, tmp_path / "b", sink)
    assert MARKER in next(o.content for o in sink.outputs if o.name == "cv.tex")


@needs_latex
def test_a_full_cache_makes_no_store_call_and_writes_a_cv(tmp_path):
    built = Recorder()
    PipelineV2(llm=fake()).cv(pack(), {"job_description.txt": JD}, {}, tmp_path / "a", built)
    assert built.names("CACHE") == ["items.json", "tree.json", "items.json", "pool.json"]
    (tmp_path / "b").mkdir()
    llm, sink = fake(), Recorder()
    summary = PipelineV2(llm=llm).cv({**pack(), **built.cache()}, {"job_description.txt": JD}, {}, tmp_path / "b", sink)
    assert store_calls(llm) == 0
    system = next(m["content"] for m in llm["highlight"].calls[0]["messages"] if m["role"] == "system")
    assert (resources_dir() / "sys_prompt_highlight.txt").read_text(encoding="utf-8").strip() in system
    assert sink.names("CACHE") == []
    assert sink.statuses == ["Job reading", "Content choice", "Polish", "Highlight", "Page layout"]
    steps = [f"steps/{n}.json" for n in ("allocation", "plan", "varnish")]
    assert sink.names("CV") == [*steps, "cv.json", "cv.tex", "cv.pdf"]
    pdf = next(o.content for o in sink.outputs if o.name == "cv.pdf")
    assert pdf.startswith(b"%PDF") and summary.startswith("done, ") and summary.endswith("2 page(s)")
    document = json.loads(next(o.content for o in sink.outputs if o.name == "cv.json"))
    assert document["name"] == json.loads((EXAMPLE_CANDIDATE / "candidate_data.json").read_text())["name"]


@needs_latex
def test_a_ladder_bullet_that_fills_another_rung_moves_there_and_pool_json_is_stored_again(tmp_path):
    built = Recorder()
    PipelineV2(llm=fake()).cv(pack(), {"job_description.txt": JD}, {}, tmp_path / "a", built)
    pool = json.loads(built.cache()["cache/pool.json"])
    story = pool["experiences"][0]["stories"][0]
    assert story["ladder"][0]["id"] == f"{story['story']}.r1.a"
    story["ladder"][0]["text"] = sized("Ran", 110)  # 2 lines on rung 1
    (tmp_path / "b").mkdir()
    sink = Recorder()
    cache = {**built.cache(), "cache/pool.json": json.dumps(pool).encode()}
    PipelineV2(llm=fake()).cv({**pack(), **cache}, {"job_description.txt": JD}, {}, tmp_path / "b", sink)
    assert sink.names("CACHE") == ["pool.json"]
    stored = json.loads(sink.cache()["cache/pool.json"])
    ladder = stored["experiences"][0]["stories"][0]["ladder"]
    assert [r["id"] for r in ladder if r["text"] == sized("Ran", 110)] == [f"{story['story']}.r2.c"]


@needs_latex
def test_render_compiles_the_jobs_cv_json_with_the_v2_template(tmp_path):
    built = Recorder()
    PipelineV2(llm=fake()).cv(pack(), {"job_description.txt": JD}, {}, tmp_path / "a", built)
    document = next(o.content for o in built.outputs if o.name == "cv.json").encode()
    (tmp_path / "b").mkdir()
    sink = Recorder()
    PipelineV2(llm=fake()).render(pack(), {"cv.json": document, "cv.tex": b"ignored"}, tmp_path / "b", sink)
    assert [o.name for o in sink.outputs] == ["cv.tex", "cv.pdf"]


@needs_latex
def test_a_pack_with_no_signature_image_compiles_with_the_blank_one(tmp_path):
    bare = {name: blob for name, blob in pack().items() if not name.endswith(".png")}
    sink = Recorder()
    PipelineV2(llm=fake()).cv(bare, {"job_description.txt": JD}, {}, tmp_path, sink)
    assert next(o.content for o in sink.outputs if o.name == "cv.pdf").startswith(b"%PDF")


@needs_latex
def test_a_missing_items_file_builds_the_tree_again_so_the_leaves_are_new(tmp_path):
    built = Recorder()
    PipelineV2(llm=fake()).cv(pack(), {"job_description.txt": JD}, {}, tmp_path / "a", built)
    cache = {name: blob for name, blob in built.cache().items() if name != "cache/items.json"}
    (tmp_path / "b").mkdir()
    sink = Recorder()
    PipelineV2(llm=fake()).cv({**pack(), **cache}, {"job_description.txt": JD}, {}, tmp_path / "b", sink)
    assert sink.names("CACHE") == ["items.json", "tree.json", "items.json"]
    stored = json.loads(sink.cache()["cache/items.json"])
    assert any(item["leaves"] for item in stored["items"])
