"""What the highlighter keeps of a reply, and what a failed call leaves."""

from __future__ import annotations

import httpx
import pytest
from pipeline_helpers import FakeLLM

from common.highlight import Highlighter, keep_words


def test_keep_words_takes_markers_and_nothing_else():
    old = {"summary": "A Kubernetes engineer.", "duties": ["Ran Go.|1-80"]}
    marked = {"summary": "A **Kubernetes** engineer.", "duties": ["Ran *Go*.|1-80"]}
    assert keep_words(marked, old) == marked
    assert keep_words({"summary": "A K8s engineer.", "duties": ["Ran *Go*.|1-80"]}, old)["summary"] == (
        "A Kubernetes engineer."
    )
    assert keep_words({"summary": "A engineer.", "duties": ["Ran Go.|1-80|2-10"]}, old)["duties"] == ["Ran Go.|1-80"]
    assert keep_words({"summary": "x"}, old)["duties"] == old["duties"]


@pytest.mark.parametrize("reply, error", [("not json", None), ("", httpx.ConnectError("down"))])
def test_a_highlighter_that_fails_leaves_the_cv_unmarked(reply, error):
    llm = FakeLLM()
    llm["highlight"].replies, llm["highlight"].error = [reply], error
    cv = {"summary": "A Kubernetes engineer."}
    assert Highlighter(llm, "mark", "highlight").highlight([], cv, []) == cv
