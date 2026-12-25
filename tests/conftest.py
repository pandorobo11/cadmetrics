"""Run the Qt tests without a display, as CI does.

On a real desktop the keyboard tests wait for a window focus that a background process never
gets, so they time out. Set QT_QPA_PLATFORM explicitly (for example to "cocoa") to override.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
