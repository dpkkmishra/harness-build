"""The Northwind Clinic software handbook, held entirely in memory."""

from ..retrieval import Embedder, HashEmbedder, HybridRetriever, Passage


def _entry(identifier: str, title: str, text: str) -> Passage:
    return Passage(id=identifier, source=title, text=text)


KNOWLEDGE = (
    _entry(
        "monthly-refunds",
        "Monthly plan refunds",
        "Monthly plan holders often ask how long they have to request a refund. "
        "Ask billing within seven days of the charge.",
    ),
    _entry(
        "annual-refunds",
        "Annual plan refunds",
        "Ask for a refund on an annual plan within thirty days of the charge. "
        "Billing returns the full annual fee to the original payment method.",
    ),
    _entry(
        "hardware-warranty",
        "Hardware warranty",
        "Northwind Clinic hardware has a two-year warranty covering manufacturing defects. "
        "Give support the device serial number to request a replacement.",
    ),
    _entry(
        "support-hours",
        "Support hours",
        "Support staff answer questions Monday through Friday, nine to five Eastern time. "
        "A separate incident team monitors outages around the clock.",
    ),
    _entry(
        "shipping",
        "Shipping times",
        "Hardware ships within two business days of payment. "
        "Standard delivery takes another three to five business days.",
    ),
    _entry(
        "retention",
        "Data retention",
        "Northwind Clinic software retains account data for thirty days after cancellation. "
        "After that window the deletion process starts automatically.",
    ),
    _entry(
        "starter",
        "Starter pricing",
        "The Starter tier costs twenty dollars per month for one practitioner. "
        "It includes scheduling and appointment reminders.",
    ),
    _entry(
        "team",
        "Team pricing",
        "The Team tier costs sixty dollars per month for up to five practitioners. "
        "Staff share a calendar and can transfer appointments.",
    ),
    _entry(
        "enterprise",
        "Enterprise pricing",
        "The Enterprise tier has custom pricing based on clinic size. "
        "It includes single sign-on and a dedicated account manager.",
    ),
    _entry(
        "cancellation",
        "Cancelling a subscription",
        "An owner can cancel a subscription from the billing page. "
        "Access continues until the end of the paid period.",
    ),
    _entry(
        "uptime",
        "Uptime promise",
        "Northwind Clinic software promises 99.9 percent monthly uptime. "
        "Report missed uptime targets to billing to request a service credit.",
    ),
    _entry(
        "onboarding",
        "Onboarding staff",
        "An administrator invites staff by email and assigns a role. "
        "New staff practise scheduling in a training calendar before seeing real appointments.",
    ),
    _entry(
        "exports",
        "Exporting data",
        "An administrator can export appointment data as a CSV from Settings. "
        "The download is available for twenty-four hours.",
    ),
    _entry(
        "payment",
        "Accepted payment methods",
        "Billing accepts major credit cards for all subscriptions. "
        "Enterprise customers can also pay invoices by bank transfer.",
    ),
    _entry(
        "accessibility",
        "Accessibility",
        "The scheduling calendar supports keyboard navigation and screen readers. "
        "Staff can enable larger text and high contrast in their profile.",
    ),
)


def demo_retriever(embedder: Embedder | None = None) -> HybridRetriever:
    """Build an offline handbook retriever with a replaceable embedding provider."""
    return HybridRetriever(KNOWLEDGE, HashEmbedder() if embedder is None else embedder)
