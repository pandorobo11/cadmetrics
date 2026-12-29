"""Input widgets used by the control panel."""

from __future__ import annotations

import math
import re

from PySide6 import QtCore, QtGui, QtWidgets

from cadmetrics.sweep import SweepRange, parse_sweep_values


class FlexibleDoubleSpinBox(QtWidgets.QDoubleSpinBox):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        # Values are typed; Up/Down keys and the wheel still step a focused field.
        self.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        # Wheel input must not grab focus, or scrolling the panel would edit values.
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

    def textFromValue(self, value: float) -> str:  # noqa: N802
        text = f"{value:.{self.decimals()}f}".rstrip("0").rstrip(".")
        return text if "." in text else f"{text}.0"

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:  # noqa: N802
        if not self.hasFocus():
            event.ignore()  # Let the scroll area scroll instead of changing the value.
            return
        super().wheelEvent(event)


_SCIENTIFIC_PARTIAL_RE = re.compile(r"^[+-]?(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d*)?|\.)?$")
_EXPONENT_ZERO_RE = re.compile(r"e([+-])0+(\d)")


class ScientificDoubleSpinBox(FlexibleDoubleSpinBox):
    """Decimal field that formats small magnitudes like ``1e-6`` and accepts ``e`` notation."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        # Commit only on Return or focus loss so typing "1e-13" or "1e-" never commits a prefix.
        self.setKeyboardTracking(False)

    def textFromValue(self, value: float) -> str:  # noqa: N802
        text = f"{value:.12g}"
        return _EXPONENT_ZERO_RE.sub(r"e\1\2", text)

    def valueFromText(self, text: str) -> float:  # noqa: N802
        try:
            return float(text.strip())
        except ValueError:
            return self.value()

    def validate(  # noqa: N802
        self, text: str, pos: int
    ) -> tuple[QtGui.QValidator.State, str, int]:
        stripped = text.strip()
        if stripped.startswith("-") and self.minimum() >= 0.0:
            return QtGui.QValidator.State.Invalid, text, pos
        if not _SCIENTIFIC_PARTIAL_RE.match(stripped):
            return QtGui.QValidator.State.Invalid, text, pos
        try:
            value = float(stripped)
        except ValueError:
            return QtGui.QValidator.State.Intermediate, text, pos
        if not math.isfinite(value):
            return QtGui.QValidator.State.Invalid, text, pos
        if self.minimum() <= value <= self.maximum():
            return QtGui.QValidator.State.Acceptable, text, pos
        # Allow intermediate out-of-range typing such as "0." on the way to "0.001".
        if value >= 0.0 and self.minimum() >= 0.0:
            return QtGui.QValidator.State.Intermediate, text, pos
        return QtGui.QValidator.State.Invalid, text, pos

    def stepBy(self, steps: int) -> None:  # noqa: N802
        if not steps:
            return
        editor = self.lineEdit()
        if editor is not None:
            state, _, _ = self.validate(editor.text(), 0)
            if state != QtGui.QValidator.State.Acceptable:
                return
            self.interpretText()
        value = self.value()
        direction = 1 if steps > 0 else -1
        for _ in range(abs(steps)):
            if value <= 0.0:
                decade = self.minimum() if self.minimum() > 0.0 else 1.0
            else:
                exponent = math.floor(math.log10(value))
                decade = 10.0**exponent
                if direction < 0 and math.isclose(value, decade, rel_tol=1e-9):
                    decade = 10.0 ** (exponent - 1)
            stepped = value + direction * decade
            # Round to 12 significant digits so decade steps stay free of binary float noise.
            stepped = float(f"{stepped:.12g}")
            value = max(self.minimum(), min(self.maximum(), stepped))
        self.setValue(value)


class PanelSpinBox(QtWidgets.QSpinBox):
    """Whole-number field styled like the decimal fields."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._even_only = False
        self.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

    def set_even_only(self, enabled: bool) -> None:
        self._even_only = enabled
        self.setSingleStep(2 if enabled else 1)

    def stepBy(self, steps: int) -> None:  # noqa: N802
        if self._even_only and steps:
            value = self.value()
            direction = 1 if steps > 0 else -1
            if value % 2:
                target = value + direction + (steps - direction) * 2
            else:
                target = value + steps * 2
            low = self.minimum() + (self.minimum() % 2)
            high = self.maximum() - (self.maximum() % 2)
            if low <= high:
                self.setValue(max(low, min(high, target)))
                return
        super().stepBy(steps)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:  # noqa: N802
        if not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)


class PanelComboBox(QtWidgets.QComboBox):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        # A list view lets the stylesheet size and highlight popup items consistently.
        self.setView(QtWidgets.QListView())
        # A view set before the stylesheet applies would keep a menu popup's hidden scroll bar.
        self.view().setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def wheelEvent(self, event: QtGui.QWheelEvent) -> None:  # noqa: N802
        if not self.hasFocus():
            event.ignore()
            return
        super().wheelEvent(event)


class PathLineEdit(QtWidgets.QLineEdit):
    """Line edit that reports focus changes, so a loaded path can show compactly."""

    focus_changed = QtCore.Signal(bool)

    def focusInEvent(self, event: QtGui.QFocusEvent) -> None:  # noqa: N802
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.focus_changed.emit(False)


def refresh_style(widget: QtWidgets.QWidget, name: str, value: object) -> None:
    """Set a property that the stylesheet selects on, and restyle the widget if it changed."""
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class SegmentedControl(QtWidgets.QFrame):
    """A row of buttons that picks one option, with the QComboBox methods the panel needs."""

    currentIndexChanged = QtCore.Signal(int)  # noqa: N815

    def __init__(self, parent: QtWidgets.QWidget | None = None, *, compact: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("segmentedControl")
        self.setProperty("compact", compact)
        self._data: list[object] = []
        self._index = -1
        self._layout = QtWidgets.QHBoxLayout(self)
        self._layout.setContentsMargins(2, 2, 2, 2)
        self._layout.setSpacing(2)
        self._group = QtWidgets.QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.idToggled.connect(self._on_toggled)

    def addItem(  # noqa: N802
        self, text: str, data: object = None, tooltip: str = ""
    ) -> QtWidgets.QToolButton:
        button = QtWidgets.QToolButton()
        button.setObjectName("segmentButton")
        button.setText(text)
        button.setToolTip(tooltip)
        button.setCheckable(True)
        button.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed
        )
        # With a wide font, shorten the text instead of widening the panel: it does not scroll
        # sideways, so the options on the right would be out of reach.
        button.setMinimumWidth(24)
        self._group.addButton(button, len(self._data))
        self._data.append(data)
        self._layout.addWidget(button, 1)
        if self._index < 0:
            button.setChecked(True)
        return button

    def button(self, index: int) -> QtWidgets.QAbstractButton:
        return self._group.button(index)

    def count(self) -> int:
        return len(self._data)

    def currentIndex(self) -> int:  # noqa: N802
        return self._index

    def currentData(self) -> object:  # noqa: N802
        return self._data[self._index] if self._index >= 0 else None

    def findData(self, data: object) -> int:  # noqa: N802
        return self._data.index(data) if data in self._data else -1

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if 0 <= index < len(self._data):
            self._group.button(index).setChecked(True)

    def _on_toggled(self, index: int, checked: bool) -> None:
        if checked and index != self._index:
            self._index = index
            self.currentIndexChanged.emit(index)


class FittedScrollArea(QtWidgets.QScrollArea):
    """Scroll area as tall as its content, which scrolls only when there is less room."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Maximum
        )

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        content = self.widget()
        if content is None:
            return super().sizeHint()
        return content.sizeHint() + QtCore.QSize(1, 1) * (2 * self.frameWidth())

    def viewportEvent(self, event: QtCore.QEvent) -> bool:  # noqa: N802
        if event.type() == QtCore.QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().viewportEvent(event)


ANGLE_DECIMALS = 6


def angle_field(value: float) -> FlexibleDoubleSpinBox:
    field = FlexibleDoubleSpinBox()
    field.setRange(-1.0e6, 1.0e6)
    field.setDecimals(ANGLE_DECIMALS)
    field.setSingleStep(1.0)
    field.setValue(value)
    field.setMinimumWidth(60)
    field.setSuffix("°")
    return field


def format_angle(value: float) -> str:
    """An angle with the precision of the angle fields, without trailing zeros."""
    # Adding 0.0 turns -0.0 into 0.0.
    text = f"{round(value, ANGLE_DECIMALS) + 0.0:.{ANGLE_DECIMALS}f}"
    return f"{text.rstrip('0').rstrip('.')}°"


class CaptionedField(QtWidgets.QWidget):
    """A field with its label above it."""

    def __init__(self, text: str, field: QtWidgets.QWidget) -> None:
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self._field = field
        self._label = QtWidgets.QLabel()
        self._label.setObjectName("fieldCaption")
        self._label.setBuddy(field)
        self._label.setMinimumWidth(1)  # A long caption does not widen its field.
        layout.addWidget(self._label)
        layout.addWidget(field)
        self.set_caption(text)

    def set_caption(self, text: str) -> None:
        self._label.setText(text)
        self._field.setAccessibleName(text)


class SweepAxisInput(QtWidgets.QWidget):
    """One angle of a sweep: a single value, or a range with a step."""

    changed = QtCore.Signal()

    def __init__(
        self,
        name: str,
        *,
        range_end: float,
        range_step: float,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.name = name
        self._default_range = (range_end, range_step)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        top = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel(name)
        title.setObjectName("axisTitle")
        self.kind = SegmentedControl(compact=True)
        self.kind.addItem("Single", "single", f"Calculate one {name.lower()} value.")
        self.kind.addItem("Range", "range", f"Calculate several {name.lower()} values.")
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(self.kind)
        layout.addLayout(top)

        # The first field is the angle in Single and the start of the sweep in Range.
        self.start = angle_field(0.0)
        self.end = angle_field(range_end)
        self.step = angle_field(range_step)
        self.step.setToolTip("Increment between sweep values.")
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self._start_box = CaptionedField("Angle", self.start)
        self._range_boxes = (CaptionedField("To", self.end), CaptionedField("Step", self.step))
        for box in (self._start_box, *self._range_boxes):
            row.addWidget(box, 1)
        layout.addLayout(row)
        # Always takes a line, so the fields below rarely move while the user types. Longer
        # text wraps: the panel does not scroll sideways.
        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("axisNote")
        layout.addWidget(self.note)
        self.kind.currentIndexChanged.connect(self._on_kind_changed)
        for field in (self.start, self.end, self.step):
            field.valueChanged.connect(self._on_edited)
        self._sync()

    @property
    def is_range(self) -> bool:
        return self.kind.currentData() == "range"

    def values(self) -> tuple[float, float, float]:
        """Start, end, and step of the sweep; a single value has the same start and end."""
        if self.is_range:
            return self.start.value(), self.end.value(), self.step.value()
        return self.start.value(), self.start.value(), 1.0

    def set_values(self, start: float, end: float, step: float) -> None:
        """Show a sweep, as a single value when it starts and ends at the same angle."""
        with QtCore.QSignalBlocker(self):
            self.start.setValue(start)
            if start != end:
                self.end.setValue(end)
                self.step.setValue(step)
            self.kind.setCurrentIndex(self.kind.findData("single" if start == end else "range"))
            if start != end:
                # Switching to Range can replace an unusable range; show the requested one.
                self.end.setValue(end)
                self.step.setValue(step)
        self._sync()
        self.changed.emit()

    def count(self) -> int:
        """Number of values. Raises ValueError when the range is invalid."""
        return SweepRange(*self.values()).count

    def problem(self) -> str | None:
        """Why the range is invalid, or None."""
        try:
            self.count()
        except ValueError as exc:
            reason = str(exc).rstrip(".")
            return f"{reason[:1].upper()}{reason[1:]}."
        return None

    def _on_kind_changed(self, _index: int) -> None:
        if self.is_range and (self.problem() is not None or self.count() < 2):
            # The kept range does not go with the single angle, so start from a usable one.
            span, step = self._default_range
            with QtCore.QSignalBlocker(self):
                self.end.setValue(self.start.value() + span)
                self.step.setValue(step)
        self._on_edited()

    def _on_edited(self, *_args: object) -> None:
        self._sync()
        self.changed.emit()

    def _sync(self) -> None:
        self._start_box.set_caption("From" if self.is_range else "Angle")
        for box in self._range_boxes:
            box.setVisible(self.is_range)
        problem = self.problem()
        self.note.setText(problem or self._summary())
        self.note.setToolTip(problem or "")
        refresh_style(self.note, "invalid", problem is not None)
        refresh_style(self.step, "invalid", problem is not None)

    def _summary(self) -> str:
        if not self.is_range:
            return ""
        values = parse_sweep_values(SweepRange(*self.values()).spec)
        shown = [format_angle(value) for value in values]
        if len(shown) > 5:
            shown = [*shown[:3], "…", shown[-1]]
        plural = "s" if len(values) != 1 else ""
        return f"{', '.join(shown).replace('…,', '…')}  ·  {len(values):,} value{plural}"
