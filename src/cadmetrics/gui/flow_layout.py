"""A layout that wraps its items onto more rows instead of shrinking them."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets


class FlowLayout(QtWidgets.QLayout):
    """Lay out items left to right at their size hints, wrapping onto a new row when needed.

    Text widths depend on the platform's fonts, so a row of buttons that fits on one platform can
    overflow on another. Instead of squeezing the buttons below their size hints (which clips
    their labels), this layout starts a new row. Expanding spacer items (``addStretch``) absorb
    the spare width of their row, and spacers are dropped at the start of a row.
    """

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[QtWidgets.QLayoutItem] = []

    def addItem(self, item: QtWidgets.QLayoutItem) -> None:  # noqa: N802
        self._items.append(item)

    def addSpacing(self, size: int) -> None:  # noqa: N802
        self.addItem(
            QtWidgets.QSpacerItem(
                size, 0, QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Minimum
            )
        )

    def addStretch(self) -> None:  # noqa: N802
        self.addItem(
            QtWidgets.QSpacerItem(
                0, 0, QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Minimum
            )
        )

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QtWidgets.QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QtWidgets.QLayoutItem | None:  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> QtCore.Qt.Orientation:  # noqa: N802
        return QtCore.Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QtCore.QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QtCore.QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, apply=True)

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802
        """The natural size: every item on a single row."""
        items = self._visible_items()
        width = sum(item.sizeHint().width() for item in items)
        width += self._spacing_total(items)
        height = max((item.sizeHint().height() for item in items), default=0)
        return self._with_margins(width, height)

    def minimumSize(self) -> QtCore.QSize:  # noqa: N802
        """Wide enough for the widest item, so wrapping never has to clip a label."""
        items = self._visible_items()
        width = max((item.sizeHint().width() for item in items if not _is_spacer(item)), default=0)
        height = max((item.sizeHint().height() for item in items), default=0)
        return self._with_margins(width, height)

    def _visible_items(self) -> list[QtWidgets.QLayoutItem]:
        return [item for item in self._items if _is_spacer(item) or not item.isEmpty()]

    def _spacing(self) -> int:
        spacing = self.spacing()
        return max(spacing, 0)

    def _spacing_total(self, items: list[QtWidgets.QLayoutItem]) -> int:
        return sum(
            self._spacing()
            for previous, item in zip(items, items[1:], strict=False)
            if not _is_spacer(previous) and not _is_spacer(item)
        )

    def _with_margins(self, width: int, height: int) -> QtCore.QSize:
        margins = self.contentsMargins()
        return QtCore.QSize(
            width + margins.left() + margins.right(), height + margins.top() + margins.bottom()
        )

    def _rows(self, available: int) -> list[list[QtWidgets.QLayoutItem]]:
        rows: list[list[QtWidgets.QLayoutItem]] = []
        row: list[QtWidgets.QLayoutItem] = []
        used = 0
        for item in self._visible_items():
            width = item.sizeHint().width()
            if not row:
                if _is_spacer(item):
                    continue  # A row never starts with a gap.
                row, used = [item], width
                continue
            gap = 0 if _is_spacer(item) or _is_spacer(row[-1]) else self._spacing()
            if used + gap + width > available and not _is_spacer(item):
                rows.append(row)
                row, used = [item], width
            else:
                row.append(item)
                used += gap + width
        if row:
            rows.append(row)
        return rows

    def _do_layout(self, rect: QtCore.QRect, *, apply: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        rows = self._rows(area.width())
        y = area.y()
        for index, row in enumerate(rows):
            if index:
                y += self._spacing()
            height = max(item.sizeHint().height() for item in row)
            if apply:
                self._place_row(row, area, y, height)
            y += height
        return y - rect.y() + margins.bottom()

    def _place_row(
        self, row: list[QtWidgets.QLayoutItem], area: QtCore.QRect, y: int, height: int
    ) -> None:
        while row and _is_spacer(row[-1]):
            row = row[:-1]
        widths = [min(item.sizeHint().width(), area.width()) for item in row]
        spare = area.width() - sum(widths) - self._spacing_total(row)
        stretches = [
            index
            for index, item in enumerate(row)
            if _is_spacer(item) and item.expandingDirections() & QtCore.Qt.Orientation.Horizontal
        ]
        if spare > 0 and stretches:
            share, extra = divmod(spare, len(stretches))
            for order, index in enumerate(stretches):
                widths[index] += share + (1 if order < extra else 0)
        x = area.x()
        for index, (item, width) in enumerate(zip(row, widths, strict=True)):
            if index and not _is_spacer(item) and not _is_spacer(row[index - 1]):
                x += self._spacing()
            item_height = min(item.sizeHint().height(), height)
            top = y + (height - item_height) // 2
            item.setGeometry(QtCore.QRect(x, top, width, item_height))
            x += width


def _is_spacer(item: QtWidgets.QLayoutItem) -> bool:
    return item.spacerItem() is not None
