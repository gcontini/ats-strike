"""The pipeline's face, over a real ModelSelector with a fake transport."""

from __future__ import annotations

import json
import shutil

import httpx
import pytest

from pipeline_helpers import EXAMPLE_CANDIDATE
from v05_helpers import sample_cv_data

from common.errors import PipelineError
from common.sink import Output, Sink
from pipeline_v05 import PipelineV05

needs_latex = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="pdflatex not installed")
JD = {"job_description.txt": b"x" * 1200}


def own_prompt(text: str, *inputs: str) -> bytes:
    """A pack's prompt override: its text, then the inputs it declares."""
    block = "".join(f"{name}: an input\n" for name in inputs)
    return f"{text}\n\nInputs:\n{block}\nRules.\n".encode()


class Recorder(Sink):
    """A sink that keeps everything it is handed."""

    def __init__(self) -> None:
        self.statuses: list[str] = []
        self.outputs: list[Output] = []

    def status(self, status: str, detail: str = "") -> None:
        self.statuses.append(status)

    def store(self, output: Output) -> None:
        self.outputs.append(output)

    def named(self, name: str) -> Output:
        return next(o for o in self.outputs if o.name == name)


@pytest.fixture(scope="module")
def example_pack() -> dict:
    """The example candidate's folder, as a client packs it."""
    return {path.name: path.read_bytes() for path in EXAMPLE_CANDIDATE.iterdir()}


@pytest.fixture
def pipeline(fake_llm) -> PipelineV05:
    return PipelineV05(llm=fake_llm)


def a_good_run(fake_llm, **overrides) -> None:
    """The writer writes, the reviewer approves, the highlighter bolds."""
    fake_llm["cv"].replies = [sample_cv_data(**overrides).model_dump_json()]
    fake_llm["review"].replies = ["OK"]
    fake_llm["highlight"].replies = [sample_cv_data(**{**overrides, "summary": "**Bold** summary."}).model_dump_json()]


def no_model_was_called(fake_llm) -> bool:
    return all(not role.calls for role in fake_llm.roles.values())


# --- writing a CV -------------------------------------------------------------
@needs_latex
def test_a_written_cv_stores_the_document_the_tex_and_the_pdf_and_no_step(pipeline, fake_llm, example_pack, tmp_path):
    a_good_run(fake_llm)
    sink = Recorder()
    summary = pipeline.cv(example_pack, JD, {}, tmp_path, sink)

    assert sink.statuses[0] == "generate" and "highlight" in sink.statuses
    assert [(o.location, o.type, o.name) for o in sink.outputs] == [
        ("CV", "step", "cv.json"),
        ("CV", "step", "cv.tex"),
        ("CV", "cv", "cv.pdf"),
    ]
    assert sink.named("cv.pdf").content.startswith(b"%PDF")
    document = json.loads(sink.named("cv.json").content)
    assert document["summary"] == "**Bold** summary."
    assert document["name"] == json.loads(example_pack["candidate_data.json"])["name"]
    assert r"\documentclass" in sink.named("cv.tex").content
    assert "tokens used=" in summary and "page(s)" in summary


def test_a_cv_that_does_not_render_still_stores_the_document(pipeline, fake_llm, example_pack, tmp_path):
    a_good_run(fake_llm)
    pack = {**example_pack, "resume.tex.jinja": b"{{ name.not_there.at_all }}"}
    sink = Recorder()
    with pytest.raises(PipelineError):
        pipeline.cv(pack, JD, {}, tmp_path, sink)
    assert [o.name for o in sink.outputs] == ["cv.json"]
    assert json.loads(sink.named("cv.json").content)["job_title"]


@needs_latex
def test_the_document_is_indented_json_with_its_accents_kept(pipeline, fake_llm, example_pack, tmp_path):
    a_good_run(fake_llm, job_title="Ingénieur")
    sink = Recorder()
    pipeline.cv(example_pack, JD, {}, tmp_path, sink)
    text = sink.named("cv.json").content
    assert "Ingénieur" in text
    assert text == json.dumps(json.loads(text), indent=2, ensure_ascii=False)


@needs_latex
@pytest.mark.parametrize("role", ["cv", "review", "highlight"])
def test_a_role_s_extra_body_replaces_its_settings_and_no_other_s(pipeline, fake_llm, example_pack, tmp_path, role):
    a_good_run(fake_llm)
    settings = {"extra_body": {role: {"temperature": 1.5, "presence_penalty": 0.5}}}
    pipeline.cv(example_pack, JD, settings, tmp_path, Recorder())

    for name, fake in fake_llm.roles.items():
        sent = (fake.calls[0].get("temperature"), fake.calls[0].get("presence_penalty"))
        assert sent == ((1.5, 0.5) if name == role else (None, None)), name


@needs_latex
def test_pages_reaches_the_page_check(pipeline, fake_llm, example_pack, tmp_path):
    """A CV over one page and under two: too long only for ``pages = 1``."""
    experiences = sample_cv_data().model_dump()["experiences"]
    for experience in experiences:
        experience["duties"] = ["Moved the billing database to a managed cluster, with no downtime. " * 2] * 7
    a_good_run(fake_llm, experiences=experiences)
    assert "2 page(s)" in pipeline.cv(example_pack, JD, {}, tmp_path, Recorder())
    assert len(fake_llm["cv"].calls) == 1

    pipeline.cv(example_pack, JD, {"pages": 1}, tmp_path, Recorder())
    assert "past the mandatory 1-page limit" in fake_llm["cv"].last_prompt


@needs_latex
def test_the_pack_prompts_are_the_ones_used(pipeline, fake_llm, example_pack, tmp_path):
    a_good_run(fake_llm)
    pack = {
        **example_pack,
        "sys_prompt_cv.txt": own_prompt("MY OWN PROMPT", "CANDIDATE_PROFILE", "JOB_DESCRIPTION"),
        "sys_prompt_review.txt": b"MY OWN REVIEW",
    }
    pipeline.cv(pack, JD, {}, tmp_path, Recorder())
    assert fake_llm["cv"].calls[0]["messages"][0]["content"].startswith("MY OWN PROMPT")
    assert fake_llm["review"].calls[0]["messages"][0]["content"].startswith("MY OWN REVIEW")


@needs_latex
def test_a_file_the_cv_prompt_declares_is_shown_to_the_cv_model(pipeline, fake_llm, example_pack, tmp_path):
    """How an input is added: a file in the server folder, and its name in the
    prompt's Inputs block. No code knows it."""
    a_good_run(fake_llm)
    pack = {
        **example_pack,
        "sys_prompt_cv.txt": own_prompt("WRITE", "PRECOMPILED_CV1", "JOB_DESCRIPTION"),
        "precompiled_cv1.md": b"SENTINEL CV",
    }
    pipeline.cv(pack, JD, {}, tmp_path, Recorder())

    user = fake_llm["cv"].calls[0]["messages"][1]["content"]
    assert "PRECOMPILED_CV1:\nSENTINEL CV\n" in user
    assert user.index("PRECOMPILED_CV1:") < user.index("JOB_DESCRIPTION:\nxxx")
    assert "CANDIDATE_PROFILE:" not in user  # not declared, not sent


def test_a_declared_input_with_no_file_fails_before_any_model_call(pipeline, fake_llm, example_pack, tmp_path):
    a_good_run(fake_llm)
    pack = {**example_pack, "sys_prompt_cv.txt": own_prompt("WRITE", "PRECOMPILED_CV1")}
    with pytest.raises(PipelineError) as failure:
        pipeline.cv(pack, JD, {}, tmp_path, Recorder())
    assert failure.value.kind == "missing_part"
    assert "precompiled_cv1.*" in str(failure.value)
    assert no_model_was_called(fake_llm)


@needs_latex
def test_no_model_is_ever_shown_the_candidate_data(pipeline, fake_llm, example_pack, tmp_path):
    """It is in the pack so the page count is real, and it goes to the template only."""
    a_good_run(fake_llm)
    data = {"name": "Jordan Rivera", "email": "SENTINEL@nowhere.invalid"}
    pack = {**example_pack, "candidate_data.json": json.dumps(data).encode()}
    sink = Recorder()
    pipeline.cv(pack, JD, {}, tmp_path, sink)

    for role in fake_llm.roles.values():
        assert "SENTINEL" not in json.dumps([call["messages"] for call in role.calls])
    assert json.loads(sink.named("cv.json").content)["email"] == "SENTINEL@nowhere.invalid"


def test_a_missing_pack_file_fails_before_any_model_call(pipeline, fake_llm, example_pack, tmp_path):
    a_good_run(fake_llm)
    pack = {k: v for k, v in example_pack.items() if k != "candidate_data.json"}
    with pytest.raises(PipelineError) as failure:
        pipeline.cv(pack, JD, {}, tmp_path, Recorder())
    assert failure.value.kind == "missing_part"
    assert no_model_was_called(fake_llm)


@pytest.mark.parametrize("settings", [{"pages": 0}, {"extra_body": {"cv": "hot"}}])
def test_a_bad_setting_fails_before_any_model_call(pipeline, fake_llm, example_pack, tmp_path, settings):
    a_good_run(fake_llm)
    with pytest.raises(PipelineError) as failure:
        pipeline.cv(example_pack, JD, settings, tmp_path, Recorder())
    assert failure.value.kind == "bad_part"
    assert no_model_was_called(fake_llm)


# --- rendering ----------------------------------------------------------------
@needs_latex
@pytest.mark.parametrize("call", ["render", "cv"])
def test_a_document_is_rendered_into_a_tex_and_a_pdf(pipeline, fake_llm, example_pack, tmp_path, sample_document, call):
    job = {**JD, "cv.json": json.dumps(sample_document).encode()}
    sink = Recorder()
    if call == "render":
        pipeline.render(example_pack, job, tmp_path, sink)
    else:
        assert "page(s)" in pipeline.cv(example_pack, job, {}, tmp_path, sink)

    assert [(o.type, o.name) for o in sink.outputs] == [("step", "cv.tex"), ("cv", "cv.pdf")]
    assert sink.outputs[1].content.startswith(b"%PDF")
    assert no_model_was_called(fake_llm)


@needs_latex
def test_a_tex_is_compiled_into_a_pdf_only(pipeline, fake_llm, tmp_path):
    tex = "\\documentclass{article}\\begin{document}Edited By Hand\\end{document}"
    sink = Recorder()
    pipeline.cv({}, {"job_description.txt": b"x", "cv.tex": tex.encode()}, {}, tmp_path, sink)
    assert [(o.type, o.name) for o in sink.outputs] == [("cv", "cv.pdf")]
    assert no_model_was_called(fake_llm)


@needs_latex
def test_the_document_wins_over_the_tex(pipeline, tmp_path, sample_document):
    job = {"cv.json": json.dumps(sample_document).encode(), "cv.tex": b"not latex at all"}
    sink = Recorder()
    pipeline.render({}, job, tmp_path, sink)
    assert "Staff Platform Engineer" in sink.named("cv.tex").content


def test_a_render_needs_something_to_render(pipeline, tmp_path):
    with pytest.raises(PipelineError) as failure:
        pipeline.render({}, {"job_description.txt": b"x"}, tmp_path, Recorder())
    assert failure.value.kind == "missing_part"


# --- failing ------------------------------------------------------------------
@pytest.mark.parametrize(
    "error, kind",
    [
        (httpx.ConnectError("http://provider.invalid is down"), "provider_unreachable"),
        (httpx.ReadTimeout("http://provider.invalid is slow"), "provider_timeout"),
    ],
)
def test_a_provider_error_leaves_as_a_pipeline_error_without_its_body(
    pipeline, fake_llm, example_pack, tmp_path, error, kind
):
    """LangChain raises its own subclasses: the message names the type, never the body."""
    fake_llm["cv"].error = error
    with pytest.raises(PipelineError) as failure:
        pipeline.cv(example_pack, JD, {}, tmp_path, Recorder())
    assert failure.value.kind == kind
    assert str(failure.value).startswith("the model endpoint failed: ")
    assert "provider.invalid" not in str(failure.value)


def test_info_names_each_roles_model(pipeline):
    info = pipeline.info()
    assert info["models"]["review"] == "fake-review"
    assert isinstance(info["pdflatex"], bool)
