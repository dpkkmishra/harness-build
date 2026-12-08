"""A deterministic appointment API backed by one workspace's slot book."""

from pydantic import JsonValue

from ..actions import ApiAction, ApiResponse
from ._schema import string_inputs
from .mcp_servers import CrmServer

CLINIC_ACTIONS = (
    ApiAction(
        name="find_slots",
        description="List available appointments for a weekday (mon to fri).",
        method="GET",
        path="/slots",
        input_schema=string_inputs("day"),
    ),
    ApiAction(
        name="book_appointment",
        description="Book a free time for a customer and return the appointment ID.",
        method="POST",
        path="/appointments",
        input_schema=string_inputs("customer_id", "day", "time", "reason"),
    ),
    ApiAction(
        name="get_appointment",
        description="Look up a booking by its confirmation ID.",
        method="GET",
        path="/appointments/{appointment_id}",
        input_schema=string_inputs("appointment_id"),
    ),
    ApiAction(
        name="cancel_appointment",
        description="Cancel a booking and release its slot.",
        method="DELETE",
        path="/appointments/{appointment_id}",
        input_schema=string_inputs("appointment_id"),
    ),
)

_SLOTS = {
    "mon": ("09:00", "11:30", "14:00"),
    "tue": ("10:00", "15:30"),
    "wed": ("09:30", "13:00"),
    "thu": ("11:00", "14:30"),
    "fri": ("09:00", "12:30"),
}


class ClinicApi:
    """Keep bookings and deterministic confirmation IDs for a single clinic."""

    name = "clinic-api"

    def __init__(self, crm: CrmServer | None = None) -> None:
        self._crm = crm if crm is not None else CrmServer()
        self._bookings: dict[str, dict[str, JsonValue]] = {}
        self._next_id = 1

    def _available(self, day: str) -> list[str]:
        taken = [item["time"] for item in self._bookings.values() if item["day"] == day]
        return [slot for slot in _SLOTS[day] if slot not in taken]

    def _book(self, body: dict[str, JsonValue]) -> ApiResponse:
        customer, day, slot, reason = (
            body.get(key) for key in ("customer_id", "day", "time", "reason")
        )
        if not isinstance(customer, str) or not self._crm.has_customer(customer):
            return ApiResponse(status=404, body="Unknown customer.")
        if not isinstance(day, str) or day not in _SLOTS or slot not in _SLOTS[day]:
            return ApiResponse(status=422, body="Invalid day or time.")
        if not isinstance(reason, str) or not 1 <= len(reason) <= 1000:
            return ApiResponse(status=422, body="Give a reason of 1 to 1,000 characters.")
        if slot not in self._available(day):
            return ApiResponse(status=409, body="This time is taken.")
        identifier = f"apt-{self._next_id}"
        self._next_id += 1
        self._bookings[identifier] = {
            "appointment_id": identifier,
            "customer_id": customer,
            "day": day,
            "time": slot,
            "reason": reason,
        }
        return ApiResponse(status=201, body=self._bookings[identifier])

    async def request(
        self, method: str, path: str, *, query: dict[str, str], body: dict[str, JsonValue] | None
    ) -> ApiResponse:
        """Handle the four declared actions in memory."""
        if method == "GET" and path == "/slots":
            day = query.get("day", "")
            if day not in _SLOTS:
                return ApiResponse(status=422, body="Invalid day.")
            return ApiResponse(status=200, body={"day": day, "slots": self._available(day)})
        if method == "POST" and path == "/appointments":
            return self._book(body or {})
        prefix = "/appointments/"
        if path.startswith(prefix):
            identifier = path.removeprefix(prefix)
            if identifier in self._bookings:
                if method == "GET":
                    return ApiResponse(status=200, body=self._bookings[identifier])
                if method == "DELETE":
                    del self._bookings[identifier]
                    return ApiResponse(status=204)
        return ApiResponse(status=404, body="Appointment not found.")
