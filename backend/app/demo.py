"""The demo's switch: SECURITY_HUB_DEMO=1 opens it at /demo. It's off by default.

That's all the server has to do with it. The demo's people and devices are made up and
come with the page (frontend/src/demo/): it asks this server nothing, so there's no way
from there to anybody's data, and nothing anyone does there arrives here.
"""

import os


def demo_on() -> bool:
    return os.getenv("SECURITY_HUB_DEMO", "").strip().lower() in {"1", "true", "yes", "on"}
