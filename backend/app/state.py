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
