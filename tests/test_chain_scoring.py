from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from film_pipeline import chain_scoring, reporting
from workbench.app import app


@pytest.fixture
def rubric_csv(tmp_path: Path, monkeypatch) -> Path:
    path = tmp_path / "rubric-scores.csv"
    monkeypatch.setattr(reporting, "rubric_csv_path", lambda _root=None: path)
    return path


def test_scene_ids() -> None:
    assert chain_scoring.scene_id_for_segment("pip-story", 10) == "pip-story::seg_010"
    assert chain_scoring.comparison_event_id_for_segment("pip-story", 10) == "chain:pip-story:seg_010"


def test_segment_acceptance() -> None:
    dims = {d: 4.0 for d in chain_scoring.dimension_ids()}
    assert chain_scoring.segment_acceptance(dims) is True
    dims["motion"] = 2.5
    assert chain_scoring.segment_acceptance(dims) is False


def test_wide_csv_import_and_export(rubric_csv: Path, tmp_path: Path, monkeypatch) -> None:
    from film_pipeline import segment_manifest

    pid = "score-proj"
    project_dir = tmp_path / pid
    project_dir.mkdir(parents=True)
    manifest = {
        "project_id": pid,
        "segment_count": 2,
        "segments": [
            {"index": 0, "ok": True, "output_path": "/tmp/a.mp4"},
            {"index": 1, "ok": True, "output_path": "/tmp/b.mp4"},
        ],
    }
    (project_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(segment_manifest, "projects_root", lambda: tmp_path)

    csv_text = (
        "project_id,shot_number,reviewer_name,narrative,visual,motion,prompt_fidelity,production_ready,notes\n"
        "score-proj,1,Ada,4,4,4,4,4,ok\n"
    )
    stats = chain_scoring.import_chain_rubric_wide_csv(csv_text)
    assert stats["saved"] == 5

    scores = chain_scoring.build_chain_results(pid, reviewer_name="Ada")
    assert scores["segments"][0]["scores"]["narrative"] == 4.0
    assert scores["segments"][0]["pass"] is True

    exported = chain_scoring.export_chain_rubric_wide_csv(pid, reviewer_name="Ada")
    assert "score-proj" in exported
    assert "Ada" in exported


def test_chain_results_api(rubric_csv: Path, tmp_path: Path, monkeypatch) -> None:
    from film_pipeline import segment_manifest

    pid = "api-proj"
    project_dir = tmp_path / pid
    project_dir.mkdir(parents=True)
    manifest = {
        "project_id": pid,
        "segment_count": 1,
        "segments": [{"index": 0, "ok": True, "output_path": "/tmp/a.mp4"}],
    }
    (project_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(segment_manifest, "projects_root", lambda: tmp_path)

    client = TestClient(app)
    resp = client.get(f"/api/film/chain-results/{pid}")
    assert resp.status_code == 200
    assert resp.json()["segments"][0]["shot_number"] == 1

    batch = {
        "project_id": pid,
        "reviewer_name": "Bob",
        "segments": [
            {
                "index": 0,
                "scores": {d: 4.0 for d in chain_scoring.dimension_ids()},
                "notes": "fine",
            }
        ],
    }
    resp = client.post("/api/film/chain-results/rubric-batch", json=batch)
    assert resp.status_code == 200
    resp = client.get(f"/api/film/chain-results/{pid}?reviewer_name=Bob")
    assert resp.json()["segments"][0]["pass"] is True
