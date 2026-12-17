TRANSITIONS = {
    "New": {"Qualifying"},
    "Qualifying": {"Scored", "Handed Over"},
    "Scored": {"Awaiting Reply", "Follow-up Sent", "Handed Over", "Closed", "Qualifying"},
    "Awaiting Reply": {"Qualifying", "Handed Over", "Closed"},
    "Follow-up Sent": {"Qualifying", "Handed Over", "Closed"},
    "Handed Over": {"Closed"},
    "Closed": {"Qualifying"},
    "Opted-out": set(),
}


class InvalidTransition(ValueError):
    pass


def check(current: str, new: str) -> str:
    if current != new and new != "Opted-out" and new not in TRANSITIONS[current]:
        raise InvalidTransition(f"{current} -> {new}")
    return new
