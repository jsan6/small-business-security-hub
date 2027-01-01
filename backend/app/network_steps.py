"""The steps the Network page walks someone through, by their short names.

The words are on the page (frontend/src/data/networkSteps.ts). Only which steps
are done is kept here, on the device.
"""

# After "Not mine", in this order.
NOT_MINE = ("block", "wifi_password", "reconnect")

KEYS = frozenset(NOT_MINE)
