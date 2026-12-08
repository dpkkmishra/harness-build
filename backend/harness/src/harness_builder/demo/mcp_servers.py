"""A small customer directory served through the MCP tool contract."""

import json

from pydantic import JsonValue

from ..mcp import McpResult, McpTool
from ._schema import string_inputs

_CUSTOMERS = (
    ("c1", "Pip Starlingmoon", "555-0101", "Annual checkup"),
    ("c2", "Moxie Cloudberry", "555-0102", "Follow-up visit"),
    ("c3", "Ziggy Fizzfern", "555-0103", "First appointment"),
    ("c4", "Asha Rao", "555-0104", "Follow-up visit"),
)


class CrmServer:
    """Look up synthetic customers, read visits and keep notes in one workspace."""

    name = "crm"
    tools = (
        McpTool(
            name="lookup_customer",
            read_only=True,
            description="Find a customer by phone number.",
            input_schema=string_inputs("phone"),
        ),
        McpTool(
            name="recent_visits",
            read_only=True,
            description="Read a customer's recent visit history.",
            input_schema=string_inputs("customer_id"),
        ),
        McpTool(
            name="add_note",
            description="Append a short note to a customer record.",
            input_schema=string_inputs("customer_id", "text"),
        ),
    )

    def __init__(self) -> None:
        self._notes: dict[str, list[str]] = {identifier: [] for identifier, *_ in _CUSTOMERS}

    def has_customer(self, identifier: str) -> bool:
        """Check whether an appointment can refer to this customer."""
        return identifier in self._notes

    async def list_tools(self) -> tuple[McpTool, ...]:
        """Advertise the three operations in stable order."""
        return self.tools

    async def call_tool(self, name: str, arguments: dict[str, JsonValue]) -> McpResult:
        """Return a customer record, visit list or note confirmation."""
        if name not in ("lookup_customer", "recent_visits", "add_note"):
            return McpResult(text="Unknown CRM tool.", is_error=True)
        for identifier, customer, phone, visit in _CUSTOMERS:
            if name == "lookup_customer":
                if phone == arguments.get("phone"):
                    return McpResult(
                        text=json.dumps(
                            {
                                "customer_id": identifier,
                                "name": customer,
                                "phone": phone,
                                "notes": self._notes[identifier],
                            }
                        )
                    )
            elif identifier == arguments.get("customer_id"):
                if name == "recent_visits":
                    return McpResult(text=json.dumps([visit]))
                text = arguments.get("text")
                notes = self._notes[identifier]
                if not isinstance(text, str) or not 1 <= len(text) <= 500 or len(notes) >= 50:
                    return McpResult(
                        text="A record holds 50 notes of 1 to 500 characters.", is_error=True
                    )
                notes.append(text)
                return McpResult(text=f"Saved note {len(notes)} for {customer}.")
        return McpResult(text="Unknown customer.", is_error=True)
