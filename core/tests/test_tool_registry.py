"""Testes unitários do ToolRegistry (§31)."""
import pytest

from core.tool_registry import ToolRegistry
from integrations.base import ErrorCode, IntegrationAdapter, RiskLevel, ToolCapability, ToolResult


class _FakeAdapter(IntegrationAdapter):
    provider = "fake"
    name = "fake"

    def connect(self, user):
        return ToolResult.ok(self.name, "connect")

    def disconnect(self, user):
        return ToolResult.ok(self.name, "disconnect")

    def health_check(self, user):
        return ToolResult.ok(self.name, "health_check", data={"status": "connected"})

    def capabilities(self):
        return [
            ToolCapability(
                name="fake.echo",
                description="Ecoa os parâmetros recebidos.",
                risk_level=RiskLevel.QUERY,
                requires_approval=False,
            )
        ]

    def execute(self, user, operation, parameters):
        if operation == "echo":
            return ToolResult.ok(self.name, operation, data=parameters)
        return ToolResult.fail(self.name, operation, ErrorCode.NOT_SUPPORTED, "não suportado")


@pytest.fixture
def registry():
    reg = ToolRegistry()
    reg.register(_FakeAdapter())
    return reg


def test_find_capability(registry):
    cap = registry.find_capability("fake.echo")
    assert cap is not None
    assert cap.risk_level == RiskLevel.QUERY
    assert cap.requires_approval is False


def test_execute_known_tool(registry):
    result = registry.execute(user=None, tool_operation="fake.echo", parameters={"a": 1})
    assert result.success is True
    assert result.data == {"a": 1}


def test_execute_unknown_tool_never_returns_success(registry):
    result = registry.execute(user=None, tool_operation="unknown.op", parameters={})
    assert result.success is False
    assert result.error.code == ErrorCode.INTEGRATION_UNAVAILABLE


def test_execute_invalid_format(registry):
    result = registry.execute(user=None, tool_operation="no_dot_here", parameters={})
    assert result.success is False
    assert result.error.code == ErrorCode.VALIDATION_ERROR


def test_execute_unsupported_operation_never_fakes_success(registry):
    result = registry.execute(user=None, tool_operation="fake.does_not_exist", parameters={})
    assert result.success is False
    assert result.error.code == ErrorCode.NOT_SUPPORTED
