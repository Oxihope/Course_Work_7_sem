from __future__ import annotations

from app.core.config import PROJECT_ROOT

SAMPLE = PROJECT_ROOT / "examples" / "sample_api"


def test_health(client) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["llm_provider"] == "stub"
    assert payload["rules"] >= 1


def test_generate_and_download_artifacts(client) -> None:
    response = client.post("/api/v1/generate", json={"source_path": str(SAMPLE)})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["generated"] == 5
    run_id = report["run_id"]

    runs = client.get("/api/v1/runs")
    assert runs.status_code == 200
    assert any(item["run_id"] == run_id for item in runs.json())

    markdown = client.get(f"/api/v1/runs/{run_id}/markdown")
    assert markdown.status_code == 200
    assert "### POST /users" in markdown.text

    openapi = client.get(f"/api/v1/runs/{run_id}/openapi")
    assert openapi.status_code == 200
    assert openapi.json()["openapi"] == "3.0.3"


def test_invalid_source_path_returns_400(client) -> None:
    response = client.post("/api/v1/generate", json={"source_path": "does/not/exist"})
    assert response.status_code == 400


def test_actualize_endpoint(client) -> None:
    generated = client.post("/api/v1/generate", json={"source_path": str(SAMPLE)})
    assert generated.status_code == 200
    run_id = generated.json()["run_id"]

    response = client.post(
        "/api/v1/actualize",
        json={"source_path": str(SAMPLE), "previous_run_id": run_id},
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["unchanged"] == 5
    assert report["diff"] is not None


def test_generate_can_filter_endpoints(client) -> None:
    response = client.post(
        "/api/v1/generate",
        json={"source_path": str(SAMPLE), "endpoint_ids": ["POST /users"]},
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["endpoints_total"] == 1
    assert report["generated"] == 1
    assert [item["endpoint_id"] for item in report["endpoint_results"]] == ["POST /users"]


def test_directories(client) -> None:
    response = client.get("/api/v1/directories")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["root"] == "examples"
    assert "examples/sample_api" in payload["directories"]
