from collections import Counter

import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from app import main
from app.core.config import Settings
from app.schemas.document_export import DOCX_MEDIA_TYPE

BUSINESS_ROUTES = {
    "/due-diligence/cases": "GET POST",
    "/due-diligence/cases/{case_id}": "GET PATCH",
    "/due-diligence/cases/{case_id}/materials": "POST",
    "/due-diligence/cases/{case_id}/materials/{material_id}": "PATCH",
    "/due-diligence/cases/{case_id}/materials/{material_id}/{variant}": "GET",
    "/due-diligence/cases/{case_id}/runs": "POST",
    "/due-diligence/cases/{case_id}/review": "PATCH",
    "/due-diligence/cases/{case_id}/analysis": "PATCH",
    "/due-diligence/cases/{case_id}/details/{kind}": "GET",
    "/due-diligence/cases/{case_id}/reports": "POST",
    "/due-diligence/cases/{case_id}/reports/{version}/{variant}": "GET",
    "/agents": "GET",
    "/agents/{agent_id}/graph": "GET",
    "/models": "GET",
    "/reviews": "POST",
    "/documents/export/docx": "POST",
    "/sessions": "GET POST",
    "/sessions/{session_id}": "GET DELETE",
    "/sessions/{session_id}/files": "POST",
    "/sessions/{session_id}/files/{file_id}/preview": "GET",
    "/sessions/{session_id}/messages": "POST",
    "/sessions/{session_id}/runs/{run_id}": "GET",
    "/sessions/{session_id}/runs/{run_id}/cancel": "POST",
    "/sessions/{session_id}/runs/{run_id}/events": "GET",
    "/users/me": "GET PATCH",
    "/users/me/avatar": "GET POST DELETE",
    "/auth/register": "POST",
    "/auth/login": "POST",
    "/auth/me": "GET",
    "/auth/logout": "POST",
    "/auth/password": "POST",
    "/admin/users": "GET POST",
    "/admin/users/{user_id}": "GET PATCH",
    "/admin/users/{user_id}/avatar": "GET",
    "/admin/users/{user_id}/password-reset": "POST",
    "/admin/users/{user_id}/roles": "PUT",
    "/admin/roles": "GET POST",
    "/admin/roles/{role_id}": "PATCH",
    "/admin/audit-events": "GET",
    "/admin/agents": "GET",
    "/admin/agents/{agent_id}": "PATCH",
    "/admin/monitoring/overview": "GET",
    "/admin/monitoring/invocations": "GET",
    "/admin/monitoring/invocations/{invocation_id}": "GET",
    "/admin/user-sync/source": "GET",
    "/admin/user-sync/batches": "GET POST",
    "/admin/user-sync/batches/{batch_id}": "GET",
    "/admin/user-sync/batches/{batch_id}/items": "GET",
    "/admin/user-sync/batches/{batch_id}/apply": "POST",
}


@pytest.fixture(params=["/api/v1", "/test-api/v2"])
def route_contract(request, monkeypatch):
    prefix = request.param
    monkeypatch.setattr(main, "configure_logging", lambda settings: None)
    app = main.create_app(Settings(_env_file=None, api_prefix=prefix))
    expected = {
        (method, prefix + path)
        for path, methods in BUSINESS_ROUTES.items()
        for method in methods.split()
    } | {("GET", "/health/live"), ("GET", "/health/ready")}
    assert len(expected) == 62
    return app, expected, prefix


def test_app_routes_match_contract(route_contract):
    app, expected, _ = route_contract
    actual = Counter(
        (method, context.path)
        for context in iter_route_contexts(app.routes)
        if isinstance(context.original_route, APIRoute)
        for method in context.methods
    )
    assert actual == Counter(expected)


def test_openapi_operations_match_contract(route_contract):
    app, expected, prefix = route_contract
    paths = app.openapi()["paths"]
    actual = {(method.upper(), path) for path, operations in paths.items() for method in operations}
    assert actual == expected
    assert "202" in paths[prefix + "/sessions/{session_id}/messages"]["post"]["responses"]
    assert "201" in paths[prefix + "/sessions/{session_id}/files"]["post"]["responses"]
    assert "204" in paths[prefix + "/sessions/{session_id}"]["delete"]["responses"]
    assert "text/markdown" in paths[prefix + "/reviews"]["post"]["responses"]["200"]["content"]
    export_content = paths[prefix + "/documents/export/docx"]["post"]["responses"]["200"]["content"]
    assert DOCX_MEDIA_TYPE in export_content
