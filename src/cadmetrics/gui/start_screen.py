"""What the window shows until the first model is opened."""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtWidgets

from cadmetrics.gui.panel_widgets import refresh_style
from cadmetrics.samples import samples_dir

# (button label, tooltip, files in the sample folder)
START_SAMPLES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Satellite", "Open satellite.step, a single body.", ("satellite/satellite.step",)),
    (
        "Boxes in two files",
        "Open box_pair_a.step and box_pair_b.step, with four components in all.",
        (
            "multi_file_step_components/box_pair_a.step",
            "multi_file_step_components/box_pair_b.step",
        ),
    ),
)


class StartScreen(QtWidgets.QWidget):
    """A large drop area, and samples for a first try. The window itself accepts the drop."""

    open_requested = QtCore.Signal()
    more_samples_requested = QtCore.Signal()
    # A tuple of sample paths.
    sample_requested = QtCore.Signal(object)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("startScreen")
        # Without it, a subclass of QWidget ignores the stylesheet's background.
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground)
        center = QtCore.Qt.AlignmentFlag.AlignHCenter
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(18)
        layout.addStretch(1)
        self.drop_area = QtWidgets.QFrame()
        self.drop_area.setObjectName("dropArea")
        self.drop_area.setMaximumWidth(640)
        drop = QtWidgets.QVBoxLayout(self.drop_area)
        drop.setContentsMargins(32, 56, 32, 56)
        drop.setSpacing(14)
        self.title = QtWidgets.QLabel("Drop an STL or STEP file here")
        self.title.setObjectName("startTitle")
        self.hint = QtWidgets.QLabel("Drop several files to measure them as one model.")
        self.hint.setObjectName("emptyStateMessage")
        for label in (self.title, self.hint):
            label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            drop.addWidget(label)
        self.open_button = QtWidgets.QPushButton("Open…")
        self.open_button.setObjectName("primaryButton")
        self.open_button.setToolTip("Choose one or more STL or STEP files.")
        self.open_button.clicked.connect(self.open_requested)
        drop.addSpacing(4)
        drop.addWidget(self.open_button, 0, center)
        # Side stretches center the area and let it grow up to its maximum width.
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.drop_area, 8)
        row.addStretch(1)
        layout.addLayout(row)

        self.samples = QtWidgets.QWidget()
        samples = QtWidgets.QHBoxLayout(self.samples)
        samples.setContentsMargins(0, 0, 0, 0)
        samples.setSpacing(6)
        label = QtWidgets.QLabel("Or try a sample:")
        label.setObjectName("emptyStateMessage")
        samples.addWidget(label)
        self.sample_buttons: list[QtWidgets.QToolButton] = []
        for text, tooltip, paths in _available_samples():
            button = self._link(text, tooltip)
            button.clicked.connect(
                lambda _checked=False, paths=paths: self.sample_requested.emit(paths)
            )
            samples.addWidget(button)
            self.sample_buttons.append(button)
        self.more_samples_button = self._link("More…", "Choose a file in the sample folder.")
        self.more_samples_button.clicked.connect(self.more_samples_requested)
        samples.addWidget(self.more_samples_button)
        self.samples.setVisible(bool(self.sample_buttons))
        layout.addWidget(self.samples, 0, center)
        layout.addStretch(1)

    def set_drag_active(self, active: bool) -> None:
        """Highlight the drop area while model files are dragged over the window."""
        refresh_style(self.drop_area, "active", active)

    @staticmethod
    def _link(text: str, tooltip: str) -> QtWidgets.QToolButton:
        button = QtWidgets.QToolButton()
        button.setObjectName("linkButton")
        button.setText(text)
        button.setToolTip(tooltip)
        return button


def _available_samples() -> list[tuple[str, str, tuple[Path, ...]]]:
    """The start samples whose files are all present."""
    try:
        directory = samples_dir()
    except FileNotFoundError:
        return []
    samples = [
        (text, tooltip, tuple(directory / name for name in names))
        for text, tooltip, names in START_SAMPLES
    ]
    return [sample for sample in samples if all(path.is_file() for path in sample[2])]
