"""Security Hub device checker: reads a device's security settings, read-only.

It never changes settings, never runs remote commands, and never reads
files, browsing, messages or location. If you turn it on, it can also list the
devices on your home network, and check which doors are open on the ones you
choose. See agent/README.md.
"""

CHECKER_VERSION = "0.5.0"
