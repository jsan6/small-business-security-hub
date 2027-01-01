"""Security Hub device checker: reads a device's security settings, read-only.

It never changes settings, never runs remote commands, and never reads your
files, browsing, messages or location. It notes the versions of a few well-known apps (apps.py). If you turn it on, it can also list the
devices on your home network, and check which doors are open on the ones you
choose. See agent/README.md.
"""

CHECKER_VERSION = "0.6.0"
