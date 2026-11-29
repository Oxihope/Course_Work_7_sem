from __future__ import annotations

from app.core.config import PROJECT_ROOT
from app.models.domain import EndpointSpec, ParameterLocation, ParameterSpec
from app.services.actualization.diff import diff_specs, endpoint_fingerprint
from app.services.parser.ast_parser import AstParser

SAMPLE = PROJECT_ROOT / "examples" / "sample_api"


def test_diff_detects_added_changed_removed() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    old_spec = spec.model_copy(deep=True)

    changed_spec = spec.model_copy(deep=True)
    user_endpoint = next(item for item in changed_spec.endpoints if item.id == "GET /users/{user_id}")
    user_endpoint.parameters[0].annotation = "str"
    changed_spec.endpoints.append(
        EndpointSpec(
            id="GET /extra",
            method="GET",
            path="/extra",
            function_name="extra",
            parameters=[
                ParameterSpec(name="q", annotation="str", location=ParameterLocation.QUERY)
            ],
        )
    )
    changed_spec.endpoints = [item for item in changed_spec.endpoints if item.id != "GET /health"]

    diff = diff_specs(old_spec, changed_spec)
    assert {entry.endpoint_id for entry in diff.added} == {"GET /extra"}
    assert {entry.endpoint_id for entry in diff.changed} == {"GET /users/{user_id}"}
    assert {entry.endpoint_id for entry in diff.removed} == {"GET /health"}
    assert any(entry.endpoint_id == "POST /users" for entry in diff.unchanged)


def test_fingerprint_is_stable_for_same_endpoint() -> None:
    spec = AstParser().parse_repo(SAMPLE)
    endpoint = next(item for item in spec.endpoints if item.id == "POST /users")
    assert endpoint_fingerprint(endpoint, spec) == endpoint_fingerprint(endpoint, spec)
