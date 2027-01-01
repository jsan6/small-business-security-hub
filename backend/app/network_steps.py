"""The steps the Network page walks someone through, by their short names.

The words are on the page (frontend/src/data/networkSteps.ts, and NotMine.tsx).
Only which steps are done is kept here, on the device.
"""

# After "Not mine", in this order.
NOT_MINE = ("block", "wifi_password", "reconnect")

# "Protect it", by type of device. A computer gets the checker and a phone its
# own check, so they aren't here; nor is what we don't know the type of. A
# printer or storage on the guest network couldn't be used from your computers.
_SMART = ("update", "password", "guest")
CHECKLISTS = {
    "camera": ("update", "password", "two_step", "guest"),
    "doorbell": ("update", "password", "two_step", "guest"),
    "lock": ("update", "password", "two_step", "guest"),
    "tv": _SMART, "streaming": _SMART, "speaker": _SMART, "plug": _SMART, "light": _SMART,
    "hub": _SMART, "thermostat": _SMART, "appliance": _SMART,
    "console": ("update", "password"), "printer": ("update", "password"),
    "storage": ("update", "password"), "extender": ("update", "password"),
}

# "I've updated it", about a known weakness: any device can have one (weaknesses.py).
UPDATED = "known"

KEYS = frozenset({UPDATED, *NOT_MINE}).union(*CHECKLISTS.values())


def checklist(kind: str, is_router: bool) -> tuple[str, ...]:
    """What to do for this device. The router has steps of its own on the page."""
    return () if is_router else CHECKLISTS.get(kind, ())
