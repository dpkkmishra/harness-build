"""Bundled instructions for booking calls, source-based answers and spoken replies."""

from ..skills import Skill

DEMO_SKILLS = (
    Skill(
        name="booking-calls",
        description="Use when a caller wants to book, move or cancel an appointment.",
        instructions=(
            "Find the customer first. Ask for their phone number and look it up in the CRM. "
            "If the lookup fails, read the number back and ask them to check it. For a new "
            "appointment, ask which day works and what the visit is for. Check the clinic's "
            "free slots for that day. Offer at most two times from the result and let the "
            "caller choose. Never invent a time.\n\n"
            "Read the chosen day and time back and get a clear yes before booking. Give the "
            "confirmation ID only after the clinic returns it. If the slot has gone, look up "
            "availability again. To move a booking, retrieve the old appointment, confirm it "
            "belongs to the caller and agree on the replacement. Book the new slot before "
            "cancelling the original. If either operation fails, tell the caller exactly "
            "which booking still exists. For a cancellation, read back the booking details "
            "and ask for confirmation before releasing the slot."
        ),
    ),
    Skill(
        name="cite-sources",
        description="Use when answering a question from numbered sources.",
        instructions=(
            "Read the question and the numbered sources before drafting an answer. Identify "
            "the passage that supports each factual claim. Preserve the numbers the reader "
            "sees, even if you use the sources in a different order. Put the citation "
            "directly after the sentence it supports, like [2]. If two sources establish "
            "different parts of an answer, give each part its own sentence and citation.\n\n"
            "Use your own words wherever possible. Quote sparingly, keeping the exact words "
            "and enough context to preserve their meaning. Distinguish a source's "
            "observation from an inference you draw from it. If the sources disagree, "
            "explain the difference and cite both. When the sources do not cover the "
            "question, say plainly what is missing. Check each citation against its passage "
            "before replying."
        ),
    ),
    Skill(
        name="plain-speech",
        description="Use when writing a response that someone will read aloud.",
        instructions=(
            "Write for someone who will hear the answer once. Start with what the listener "
            "needs to know or do. Use short sentences with one idea in each. Prefer everyday "
            "words and name the person or thing you mean when a pronoun could be confusing. "
            "Give a listener time to follow a change of subject.\n\n"
            "Use ordinary sentences throughout. Avoid lists, symbols, slashes and formatting "
            "that only makes sense on a screen. Spell out numbers and times as they are "
            "spoken. For example, say half past two in the afternoon when that is the "
            "intended time. Read confirmation numbers in short groups and give the listener "
            "a chance to repeat them back. Read the whole reply aloud in your head. Shorten "
            "any sentence where you would need a second breath."
        ),
    ),
)
