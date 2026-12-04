"""架构回归：验证本次明确要求的依赖边界与旧路径清理。"""

import ast
from pathlib import Path

APP = Path(__file__).parents[1] / "app"


def imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            result.append(node.module or "")
        elif isinstance(node, ast.Import):
            result.extend(alias.name for alias in node.names)
    return result


WORKSPACE_AGENTS = ("conversation_assistant", "due_diligence", "anti_money_laundering")


def test_agent_does_not_depend_on_services_or_store():
    for agent in WORKSPACE_AGENTS:
        for path in (APP / "agents" / agent).rglob("*.py"):
            assert not any(
                module.startswith(("app.services", "app.infrastructure.conversation"))
                for module in imports(path)
            ), path


def test_common_context_is_domain_independent():
    assert not any(
        module.startswith(("app.agents", "app.services"))
        for module in imports(APP / "nodes" / "llm" / "context.py")
    )


def test_workspace_agents_do_not_depend_on_each_other():
    for agent in WORKSPACE_AGENTS:
        other_agents = tuple(f"app.agents.{other}" for other in WORKSPACE_AGENTS if other != agent)
        for path in (APP / "agents" / agent).rglob("*.py"):
            assert not any(
                module.startswith(other_agents) for module in imports(path)
            ), path


def test_store_does_not_import_http_views():
    assert "app.schemas.conversation" not in imports(
        APP / "infrastructure" / "conversation" / "postgres_store.py"
    )
    assert "app.schemas.conversation" not in imports(APP / "schemas" / "conversation_session.py")


def test_service_has_no_private_agent_orchestration():
    services = set((APP / "services" / "client").glob("conversation_*.py"))
    assert {path.name for path in services} == {
        "conversation_deletion_service.py",
        "conversation_run_service.py",
        "conversation_service.py",
        "conversation_upload_service.py",
    }
    for path in services:
        assert not any(module.startswith("app.agents") for module in imports(path)), path


def test_client_admin_and_identity_have_separate_entry_modules():
    for layer, area, forbidden in (
        ("api", "client", ("app.api.admin",)),
        ("api", "admin", ("app.api.client",)),
        ("api", "identity", ("app.api.client", "app.api.admin")),
        ("services", "client", ("app.services.admin",)),
        ("services", "admin", ("app.services.client",)),
        ("services", "identity", ("app.services.client", "app.services.admin")),
    ):
        files = tuple((APP / layer / area).glob("*.py"))
        assert files, (layer, area)
        for path in files:
            assert not any(module.startswith(forbidden) for module in imports(path)), path


def test_legacy_intent_entry_is_removed():
    assert not (APP / "agents" / "conversation_assistant" / "intent.py").exists()


def test_shared_memory_and_resources_have_no_agent_policy_dependency():
    for path in (
        APP / "nodes" / "llm" / "memory.py",
        APP / "infrastructure" / "conversation" / "checkpoints.py",
        APP / "schemas" / "conversation_turn.py",
    ):
        assert not any(
            module.startswith(("app.agents", "app.services"))
            for module in imports(path)
        ), path
    source = (APP / "infrastructure" / "conversation" / "postgres_store.py").read_text(
        encoding="utf-8"
    )
    assert "async def snapshot(" not in source
    assert "continuation" not in source
