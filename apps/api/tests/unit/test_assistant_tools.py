"""The assistant's tool registry: schemas offered to the model, tools per role, and the
checks `execute` makes before anything runs (no database needed for these)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from app.assistant import tools
from app.assistant.tools import ToolContext
from app.identity.permissions import ROLE_PERMISSIONS, RoleName
from app.identity.principal import Principal


def principal(role: RoleName) -> Principal:
    return Principal(
        user_id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        email="x@test.example",
        full_name="Test User",
        role=role,
        permissions=ROLE_PERMISSIONS[role],
        customer_id=uuid.uuid4() if role is RoleName.CUSTOMER else None,
    )


def context(role: RoleName) -> ToolContext:
    return ToolContext(
        session=None,
        principal=principal(role),
        conversation_id=uuid.uuid4(),
        action_ttl_minutes=30,
    )


class TestRegistry:
    def test_schemas_are_plain_json_schema(self) -> None:
        for tool in tools.TOOLS:
            schema: dict[str, Any] = dict(tool.spec().schema)
            assert schema["type"] == "object", tool.name
            assert "$defs" not in str(schema), tool.name
            assert schema.get("additionalProperties") is False, tool.name
        preview = dict(tools.BY_NAME["quotation_preview"].spec().schema)
        assert preview["properties"]["items"]["items"]["properties"]["quantity"]["maximum"] == 100

    def test_no_tool_changes_orders_or_runs_sql(self) -> None:
        names = {t.name for t in tools.TOOLS}
        assert not {n for n in names if "order" in n or "sql" in n or "update" in n}

    @pytest.mark.parametrize(
        ("role", "expected"),
        [
            (
                RoleName.CUSTOMER,
                {
                    "search_products",
                    "get_product",
                    "compare_products",
                    "get_questionnaire",
                    "recommend",
                    "explain_recommendation",
                    "search_documents",
                    "quotation_preview",
                    "my_tickets",
                    "draft_enquiry",
                },
            ),
            (
                RoleName.TECHNICIAN,
                {
                    "search_products",
                    "get_product",
                    "compare_products",
                    "search_documents",
                    "my_tickets",
                },
            ),
        ],
    )
    def test_tools_per_role(self, role: RoleName, expected: set[str]) -> None:
        assert {t.name for t in tools.tools_for(principal(role))} == expected

    def test_staff_cannot_draft_enquiries(self) -> None:
        for role in (RoleName.ADMIN, RoleName.SALES_EXECUTIVE):
            assert "draft_enquiry" not in {t.name for t in tools.tools_for(principal(role))}


class TestExecuteChecks:
    async def test_unknown_and_forbidden_tools_do_not_run(self) -> None:
        ctx = context(RoleName.TECHNICIAN)
        unknown = await tools.execute(ctx, "run_sql", {"sql": "DROP TABLE users"})
        assert unknown.is_error
        forbidden = await tools.execute(ctx, "quotation_preview", {"items": []})
        assert forbidden.is_error
        assert "not available" in forbidden.data["error"]

    async def test_invalid_input_is_reported_field_by_field(self) -> None:
        ctx = context(RoleName.CUSTOMER)
        outcome = await tools.execute(
            ctx, "quotation_preview", {"items": [{"product": "SOL-KIT-3KW", "quantity": 500}]}
        )
        assert outcome.is_error
        assert outcome.data["problems"][0]["field"] == "items.0.quantity"
        extra = await tools.execute(ctx, "search_products", {"query": "kit", "sql": "x"})
        assert extra.data["problems"][0]["field"] == "sql"


class TestHelpers:
    @pytest.mark.parametrize(
        ("text", "category"),
        [
            ("solar panels for my roof", "solar"),
            ("4 cameras for the shop", "cctv"),
            ("RO purifier for hard water", "purifier"),
            ("solar powered camera", None),
            ("something nice", None),
        ],
    )
    def test_infer_category(self, text: str, category: str | None) -> None:
        assert tools.infer_category(text) == category

    def test_words(self) -> None:
        assert tools.words("Show me the best 3kW solar KIT under 2 lakh") == [
            "3kw",
            "solar",
            "kit",
            "lakh",
        ]
