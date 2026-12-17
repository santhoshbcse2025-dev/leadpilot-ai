"""Lead lifecycle state machine enforced strictly in code.

Core statuses (assignment §4.1 example set):
  New -> Qualifying -> Scored -> Follow-up Sent -> Handed Over / Closed / Opted-out

Documented extensions:
  - Awaiting Reply (from starter code): isolates leads waiting on clarification replies so the
    24h clarification timeout job only targets unanswered clarifications.
  - Booked (Stage 2 extension): distinguishes Hot leads who confirmed a consultation slot
    (with simulated Meet link) from Closed (parked/nurture/resolved) leads.
"""

TRANSITIONS = {
    "New": {"Qualifying"},
    "Qualifying": {"Scored", "Handed Over"},
    "Scored": {"Awaiting Reply", "Follow-up Sent", "Handed Over", "Booked", "Closed", "Qualifying"},
    "Awaiting Reply": {"Qualifying", "Scored", "Handed Over", "Closed"},
    "Follow-up Sent": {"Qualifying", "Booked", "Handed Over", "Closed"},
    "Booked": {"Qualifying", "Handed Over", "Closed"},
    "Handed Over": {"Closed", "Scored", "Qualifying"},
    "Closed": {"Qualifying"},
    "Opted-out": set(),
}


class InvalidTransition(ValueError):
    pass


def check(current: str, new: str) -> str:
    if current != new and new != "Opted-out" and new not in TRANSITIONS[current]:
        raise InvalidTransition(f"{current} -> {new}")
    return new
