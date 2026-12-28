"""A package's shipped files, and a deployment's copies of them."""

from __future__ import annotations

import pytest

from common.defaults import Defaults


@pytest.mark.parametrize("package, folder", [("shared", "shared"), ("pipeline_v1", "v1")])
def test_a_deployments_copy_wins_and_the_rest_falls_back(monkeypatch, tmp_path, package, folder):
    defaults = Defaults(package, folder)
    shipped = defaults.text("models.toml")
    (tmp_path / folder).mkdir()
    (tmp_path / folder / "other.txt").write_text("MINE", encoding="utf-8")
    monkeypatch.setenv("ATS_RESOURCES", str(tmp_path))
    assert defaults.text("other.txt") == "MINE"
    assert defaults.text("models.toml") == shipped


def test_a_file_in_neither_place_is_a_packaging_bug():
    with pytest.raises(FileNotFoundError, match="nothing.txt"):
        Defaults("shared", "shared").path("nothing.txt")
