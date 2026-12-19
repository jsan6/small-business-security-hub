"""Which macOS versions still get security updates. Update this when Apple ships a new one.

Apple doesn't publish a formal support policy. In practice it releases
security fixes for the current major version and the two before it, as its
security releases page shows: https://support.apple.com/en-us/100100
The oldest of the three sometimes gets fewer fixes than the newest.

When a new major version comes out (usually September), add it and drop the
oldest, then change AS_OF.
"""

AS_OF = "2026-12-19"
SOURCE = "https://support.apple.com/en-us/100100"

# Major version numbers, newest first. (Apple went from macOS 15 to 26 in 2025.)
SUPPORTED_MACOS_MAJORS = (27, 26, 15)
