from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from cadmetrics.gui.control_panel import FlexibleDoubleSpinBox, PanelComboBox  # noqa: E402
from cadmetrics.gui.styles import application_stylesheet  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _stylesheet_warnings(app, stylesheet: str) -> list[str]:
    messages: list[str] = []

    def handler(mode: QtMsgType, context, message: str) -> None:
        messages.append(message)

    previous = qInstallMessageHandler(handler)
    try:
        # Style a local parent only: styling the whole QApplication re-polishes
        # every live widget from other tests and is slow.
        parent = QWidget()
        parent.setStyleSheet(stylesheet)
        layout = QVBoxLayout(parent)
        for widget in (QPushButton(), QCheckBox(), QTableWidget()):
            layout.addWidget(widget)
        parent.grab()
    finally:
        qInstallMessageHandler(previous)
    return [m for m in messages if "stylesheet" in m.lower() or "parse" in m.lower()]


def test_stylesheet_has_no_parse_warnings(app):
    # The check itself must notice a broken stylesheet.
    assert _stylesheet_warnings(app, "QPushButton { color: ; ")
    assert not _stylesheet_warnings(app, application_stylesheet())


def test_disabled_primary_button_differs_from_enabled(app):
    parent = QWidget()
    parent.setStyleSheet(application_stylesheet())
    button = QPushButton("Run Sweep", parent)
    button.setObjectName("primaryButton")
    button.resize(120, 34)
    enabled = button.grab().toImage()
    button.setEnabled(False)
    disabled = button.grab().toImage()
    assert enabled.pixelColor(4, 17) != disabled.pixelColor(4, 17)


def test_buttonless_spinbox_text_field_fills_the_box(app):
    # PySide6 6.12.0 shrank this field to 1px, hiding the value text.
    parent = QWidget()
    parent.setStyleSheet(application_stylesheet())
    field = FlexibleDoubleSpinBox(parent)
    field.resize(86, 34)
    parent.show()
    app.processEvents()
    try:
        assert field.lineEdit().width() >= field.width() - 20
    finally:
        parent.close()


def test_disabled_checkbox_text_is_muted(app):
    parent = QWidget()
    parent.setStyleSheet(application_stylesheet())
    checkbox = QCheckBox("Mirror-symmetric", parent)
    checkbox.resize(180, 32)
    enabled = checkbox.grab().toImage()
    checkbox.setEnabled(False)
    disabled = checkbox.grab().toImage()
    # Sample the text region to the right of the indicator box.
    text_pixels_differ = any(
        enabled.pixelColor(x, y) != disabled.pixelColor(x, y)
        for x in range(30, 140, 2)
        for y in range(6, 26, 2)
    )
    assert text_pixels_differ
    assert "QCheckBox:disabled" in application_stylesheet()


def _visible_rows(combo: PanelComboBox) -> int:
    view = combo.view()
    area = view.viewport().rect()
    rows = (view.visualRect(combo.model().index(row, 0)) for row in range(combo.count()))
    return sum(area.contains(rect) for rect in rows)


def test_short_dropdown_shows_every_row_after_a_brief_resize(app):
    # A menu-like popup kept its scroll arrows here, leaving one row of a two-row list.
    parent = QWidget()
    parent.setStyleSheet(application_stylesheet())
    combo = PanelComboBox(parent)
    combo.addItems(["B-Rep (default)", "Mesh"])
    combo.resize(260, 34)
    parent.show()
    combo.showPopup()
    app.processEvents()
    try:
        assert _visible_rows(combo) == 2
        popup = combo.view().window()
        height = popup.height()
        popup.resize(popup.width(), height - 10)
        app.processEvents()
        assert _visible_rows(combo) < 2
        popup.resize(popup.width(), height)
        app.processEvents()
        assert _visible_rows(combo) == 2
    finally:
        combo.hidePopup()
        parent.close()


def test_long_dropdown_has_a_scroll_bar(app):
    parent = QWidget()
    combo = PanelComboBox(parent)
    combo.addItems([f"item {index}" for index in range(30)])
    parent.setStyleSheet(application_stylesheet())
    parent.show()
    combo.showPopup()
    app.processEvents()
    try:
        assert combo.view().verticalScrollBar().isVisible()
    finally:
        combo.hidePopup()
        parent.close()


def test_sort_arrow_does_not_cover_a_right_aligned_header(app):
    table = QTableWidget(1, 1)
    table.setStyleSheet(application_stylesheet())
    table.setHorizontalHeaderLabels(["Projected area (m²)"])
    alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    table.horizontalHeaderItem(0).setTextAlignment(alignment)
    table.setColumnWidth(0, 170)
    header = table.horizontalHeader()
    header.setSortIndicatorShown(True)
    header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    table.show()
    app.processEvents()
    try:
        plain = header.grab().toImage()
        for order in (Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder):
            header.setSortIndicator(0, order)
            app.processEvents()
            arrow = header.grab().toImage()
            changed = {
                (x, y)
                for x in range(plain.width())
                for y in range(plain.height())
                if plain.pixelColor(x, y) != arrow.pixelColor(x, y)
            }
            assert changed
            # The arrow keeps to a blank strip, so every changed pixel was background before.
            background = plain.pixelColor(plain.width() // 2, 2)
            assert all(plain.pixelColor(x, y) == background for x, y in changed)
    finally:
        table.close()
