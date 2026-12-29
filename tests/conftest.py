"""Settings shared by all tests."""

import os
import sys
import tempfile

import pytest

# Run the Qt tests without a display, as CI does. On a real desktop the keyboard tests wait for a
# window focus that a background process never gets, so they time out. Set QT_QPA_PLATFORM
# explicitly (for example to "cocoa") to override.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# On Windows, Qt has no fonts without a display unless it is told where they are. It then draws
# every character as a wide box, and the layout tests see widths that no user gets.
if sys.platform == "win32":
    os.environ.setdefault(
        "QT_QPA_FONTDIR", os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "Fonts")
    )


@pytest.fixture(scope="session", autouse=True)
def _private_temp_dir(tmp_path_factory: pytest.TempPathFactory):
    """Give each pytest-xdist worker its own temporary directory.

    The GUI stylesheet writes its icons to a fixed place in the temporary directory, so parallel
    workers would otherwise overwrite files that another worker is reading.
    """
    previous = tempfile.tempdir
    tempfile.tempdir = str(tmp_path_factory.mktemp("tempdir"))
    yield
    tempfile.tempdir = previous
