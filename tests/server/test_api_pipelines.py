"""One set of URLs for every pipeline: the ``pipeline`` field says which one makes the CV."""

from __future__ import annotations

import pytest
from common.pipeline import Pipeline
from cv_server.api.deps import PIPELINES
from server_helpers import POSTING, StubPipeline, a_job, files, read_events, start_cv


@pytest.fixture
def v2(app_state) -> StubPipeline:
    other = StubPipeline()
    other.info = lambda: {"models": {"compile": "stub-compile"}, "pdflatex": True}
    app_state.pipelines["v2"] = other
    return other


@pytest.fixture
def client(app_state, v2):
    from fastapi.testclient import TestClient

    from cv_server.api.app import create_app

    with TestClient(create_app(state=app_state)) as test_client:
        yield test_client


def test_every_pipeline_served_implements_the_interface():
    assert set(PIPELINES) == {"v1", "v2"}
    assert all(issubclass(kind, Pipeline) for kind in PIPELINES.values())


def test_the_field_names_the_pipeline_that_writes_and_renders(client, stub, v2):
    assert read_events(client, start_cv(client, pipeline="v2"))[-1][1] == "done"
    render = client.post("/v3/cv/render", files=files(job={"cv.json": b"{}"}), data={"pipeline": "v2"})
    assert render.status_code == 200
    assert [c[0] for c in v2.calls] == ["cv", "render"]
    assert stub.calls == []


@pytest.mark.parametrize("path", ["/v3/cv", "/v3/cv/render"])
@pytest.mark.parametrize("data", [{}, {"pipeline": "v9"}])
def test_a_missing_or_unknown_pipeline_is_a_400_that_lists_them(client, stub, v2, app_state, path, data):
    response = client.post(path, files=a_job(**{"cv.json": b"{}"}), data=data)
    assert response.status_code == 400
    assert response.json()["error"].startswith("bad_part: part 'pipeline' must be one of v1, v2; got ")
    assert stub.calls == v2.calls == []
    assert list(app_state.settings.work_root.iterdir()) == [], "no session was started"


def test_detection_analysis_and_letter_take_no_pipeline(client, stub, shared, v2):
    detect = client.post("/v3/jd/detect", files=files(job={"job_description.txt": POSTING}))
    assert detect.json()["data"] == {"is_job_description": True}
    assert client.post("/v3/jd/analysis", files=a_job()).json()["data"]["analysis"] == shared.analysis
    assert client.post("/v3/letter", files=a_job()).json()["data"]["text"] == shared.text
    assert [c[0] for c in shared.calls] == ["detect", "analyze", "letter"]
    assert stub.calls == v2.calls == []


@pytest.mark.parametrize("prefix", ["/v1", "/v2"])
def test_a_pipeline_has_no_url_of_its_own(client, prefix):
    assert client.post(f"{prefix}/cv", files=a_job(), data={"pipeline": "v1"}).status_code == 404
    assert client.post(f"{prefix}/letter", files=a_job()).status_code == 404


def test_health_reports_every_pipeline_and_the_shared_calls(client):
    models = client.get("/healthz").json()["data"]["models"]
    assert models == {"v1.cv": "stub-cv", "v2.compile": "stub-compile", "shared.detect": "stub-detect"}


def test_two_pipelines_write_the_same_posting_as_two_sessions(client, stub, v2):
    """The client puts the pipeline in the id; the server finds a session by its id alone."""
    for pipeline in ("v1", "v2"):
        start_cv(client, pipeline=pipeline, request_id=f"posting-{pipeline}")
        assert read_events(client, f"posting-{pipeline}")[-1][1] == "done"
    assert [c[0] for c in stub.calls] == [c[0] for c in v2.calls] == ["cv"]
    assert client.delete("/v3/cv?all").json()["data"] == {"deleted": 2, "running": 0}
