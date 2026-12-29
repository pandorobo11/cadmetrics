from __future__ import annotations

import tempfile
from pathlib import Path


def spinbox_arrow_image_urls() -> tuple[str, str, str, str]:
    asset_dir = Path(tempfile.gettempdir()) / "cadmetrics-gui-assets"
    asset_dir.mkdir(parents=True, exist_ok=True)
    up, down = "M1.5 5 L5 1.5 L8.5 5", "M1.5 1 L5 4.5 L8.5 1"
    assets = (
        ("chevron-up.svg", up, "#4f5d6b"),
        ("chevron-down.svg", down, "#4f5d6b"),
        ("chevron-up-disabled.svg", up, "#b3bcc6"),
        ("chevron-down-disabled.svg", down, "#b3bcc6"),
    )
    urls: list[str] = []
    for filename, path, color in assets:
        asset = asset_dir / filename
        asset.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" '
            'viewBox="0 0 10 6">'
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.5" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>',
            encoding="utf-8",
        )
        urls.append(asset.as_posix())
    return urls[0], urls[1], urls[2], urls[3]


def disclosure_arrow_image_urls() -> tuple[str, str]:
    asset_dir = Path(tempfile.gettempdir()) / "cadmetrics-gui-assets"
    asset_dir.mkdir(parents=True, exist_ok=True)
    assets = (
        ("disclosure-right.svg", "6", "10", "0 0 6 10", "M1 1 L5 5 L1 9 Z"),
        ("disclosure-down.svg", "10", "6", "0 0 10 6", "M1 1 L9 1 L5 5 Z"),
    )
    urls: list[str] = []
    for filename, width, height, view_box, path in assets:
        asset = asset_dir / filename
        asset.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="{view_box}"><path d="{path}" fill="#657383"/></svg>',
            encoding="utf-8",
        )
        urls.append(asset.as_posix())
    return urls[0], urls[1]


def checkbox_check_image_urls() -> tuple[str, str]:
    asset_dir = Path(tempfile.gettempdir()) / "cadmetrics-gui-assets"
    asset_dir.mkdir(parents=True, exist_ok=True)
    assets = (
        ("check-on.svg", "#ffffff"),
        ("check-on-disabled.svg", "#7d8895"),
    )
    urls: list[str] = []
    for filename, color in assets:
        asset = asset_dir / filename
        asset.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" '
            'viewBox="0 0 16 16"><path d="M4 8.5 L7 11.5 L12 5" fill="none" '
            f'stroke="{color}" stroke-width="2" stroke-linecap="round" '
            'stroke-linejoin="round"/></svg>',
            encoding="utf-8",
        )
        urls.append(asset.as_posix())
    return urls[0], urls[1]


def with_spinbox_assets(stylesheet: str) -> str:
    up, down, up_disabled, down_disabled = spinbox_arrow_image_urls()
    replacements = {
        "__SPIN_UP_URL__": up,
        "__SPIN_DOWN_URL__": down,
        "__SPIN_UP_DISABLED_URL__": up_disabled,
        "__SPIN_DOWN_DISABLED_URL__": down_disabled,
    }
    check_on, check_on_disabled = checkbox_check_image_urls()
    replacements["__CHECK_ON_URL__"] = check_on
    replacements["__CHECK_ON_DISABLED_URL__"] = check_on_disabled
    for placeholder, url in replacements.items():
        stylesheet = stylesheet.replace(placeholder, url)
    return stylesheet


APPLICATION_STYLESHEET = """
QWidget { color: #202832; font-size: 13px; font-weight: 400; }
QWidget#controlPanel, QWidget#panelHeader, QWidget#panelTabRow, QWidget#panelPage {
    background: #ffffff;
}
/* Controls share one 34px height: min-height + vertical padding + 1px borders. */
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {
    min-height: 28px; max-height: 28px; border: 1px solid #bcc6d0; border-radius: 6px;
    padding: 2px 7px; background: #ffffff; selection-background-color: #2f78c4;
}
QLineEdit:hover, QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover {
    border-color: #93a2b2;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {
    border: 2px solid #2f78c4; padding: 1px 6px;
}
QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled {
    background: #f4f6f8; border-color: #d5dbe1; color: #7b8590;
}
/* Open a plain list, not a menu. The menu-like popup of the macOS and Fusion styles can
   keep its scroll arrows after they are no longer needed, which hides rows of a short list. */
QComboBox { padding-right: 26px; combobox-popup: 0; }
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right;
    width: 24px; border: 0; background: transparent;
}
QComboBox::down-arrow { image: url("__SPIN_DOWN_URL__"); width: 10px; height: 6px; }
QComboBox::down-arrow:disabled { image: url("__SPIN_DOWN_DISABLED_URL__"); }
QComboBox QAbstractItemView {
    border: 1px solid #c7d0da; border-radius: 6px; padding: 4px; background: #ffffff;
    outline: 0; selection-background-color: #e3eefb; selection-color: #10263d;
}
QComboBox QAbstractItemView::item { min-height: 26px; padding: 0 8px; border-radius: 4px; }
QComboBox QAbstractItemView::item:hover { background: #eef3f8; }
QComboBox QAbstractItemView::item:selected { background: #dcebfb; color: #10263d; }
QDoubleSpinBox, QSpinBox { padding-right: 7px; }
QPushButton {
    min-height: 24px; border: 1px solid #bcc6d0; border-radius: 6px;
    padding: 4px 14px; background: #f8fafc; color: #1f2933; font-weight: 500;
}
QPushButton:hover { background: #eef3f8; border-color: #93a2b2; }
QPushButton:pressed { background: #e3eaf2; border-color: #8798aa; }
/* Thicker focus borders give up the same amount of padding so sizes stay fixed. */
QPushButton:focus { border: 2px solid #2f78c4; padding: 3px 13px; }
QToolButton:focus { border: 2px solid #2f78c4; }
QPushButton:disabled { background: #e9edf1; border-color: #cdd4dc; color: #66707b; }
QPushButton#primaryButton { background: #256fb4; border-color: #1e609e; color: white; }
QPushButton#primaryButton:hover { background: #1f65a5; }
QPushButton#primaryButton:pressed { background: #184f85; border-color: #143f6a; }
QPushButton#primaryButton:focus { border: 2px solid #0f3d6b; padding: 3px 13px; }
QPushButton#primaryButton:disabled {
    background: #e9edf1; border-color: #cdd4dc; color: #66707b;
}
QPushButton#applyButton { background: #e8f1fb; border-color: #2f78c4; color: #154f86; }
QPushButton#applyButton:hover { background: #dcebfa; }
QPushButton#applyButton:disabled {
    background: #e9edf1; border-color: #cdd4dc; color: #66707b;
}
QPushButton#dangerButton { background: #fff7f5; border-color: #d8a59a; color: #9f3b2f; }
QPushButton#dangerButton:hover { background: #ffece8; border-color: #c98a7d; }
QPushButton#dangerButton:pressed { background: #fbdcd5; }
QPushButton#dangerButton:disabled {
    background: #e9edf1; border-color: #cdd4dc; color: #66707b;
}
QCheckBox { min-height: 28px; spacing: 8px; }
QCheckBox:focus { color: #165f9f; }
QCheckBox:disabled { color: #7b8590; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid #98a6b4;
    border-radius: 4px; background: #ffffff;
}
QCheckBox::indicator:checked {
    background: #2f78c4; border-color: #2f78c4; image: url("__CHECK_ON_URL__");
}
QCheckBox::indicator:disabled { background: #edf0f3; border-color: #d5dbe1; }
QCheckBox::indicator:checked:disabled {
    background: #dde3ea; border-color: #c3ccd6; image: url("__CHECK_ON_DISABLED_URL__");
}
QToolButton#sectionToggle {
    min-height: 24px; border: 1px solid transparent; border-radius: 6px; background: #ffffff;
    font-weight: 500; padding: 3px 4px; text-align: left;
}
QToolButton#sectionToggle:hover { background: #eef3f8; }
/* One choice out of a few: a single frame with the chosen option filled. */
QFrame#segmentedControl { border: 1px solid #d5dbe1; border-radius: 8px; background: #ffffff; }
QToolButton#segmentButton {
    min-height: 26px; padding: 0 10px; border: 1px solid transparent; border-radius: 6px;
    background: transparent; color: #53606d;
}
QFrame#segmentedControl[compact="true"] QToolButton#segmentButton {
    min-height: 18px; padding: 0 8px; font-size: 12px;
}
QToolButton#segmentButton:hover { background: #eef3f8; }
QToolButton#segmentButton:checked { background: #dfe5eb; color: #17212b; font-weight: 600; }
QToolButton#segmentButton:focus { border: 1px solid #2f78c4; }
QToolButton#segmentButton:disabled { color: #8a949f; }
QToolButton#segmentButton:checked:disabled { background: #e9edf1; color: #66707b; }
QToolButton#linkButton {
    min-height: 20px; padding: 0 6px; border: 1px solid transparent; border-radius: 5px;
    background: transparent; color: #1f65a5; font-weight: 600; font-size: 12px;
}
QToolButton#linkButton:hover { background: #eef3f8; }
QToolButton#linkButton:focus { border-color: #2f78c4; }
QToolButton#linkButton:disabled { color: #8a949f; }
/* The loaded model reads as a title; its frame appears when it can be edited. */
QLineEdit#modelField { font-weight: 600; border-color: transparent; padding-left: 0; }
QLineEdit#modelField:hover { border-color: #bcc6d0; padding-left: 7px; }
QLineEdit#modelField:focus { border: 2px solid #2f78c4; padding: 1px 6px; font-weight: 400; }
QLineEdit#modelField:disabled { background: #ffffff; color: #53606d; }
QTabBar#panelTabs { background: #ffffff; }
QFrame#panelTabLine { background: #dfe4ea; }
QTabBar#panelTabs::tab {
    background: #ffffff; color: #53606d; border: 0; border-bottom: 2px solid transparent;
    padding: 7px 2px; margin-right: 16px;
}
QTabBar#panelTabs::tab:hover { color: #17212b; }
QTabBar#panelTabs::tab:selected { color: #17212b; font-weight: 600; border-bottom-color: #256fb4; }
QTabBar#panelTabs::tab:focus { color: #165f9f; }
QLabel#axisTitle { font-weight: 600; color: #17212b; }
QLabel#fieldCaption { color: #5f6b78; font-size: 12px; }
QLabel#axisNote { color: #5f6b78; font-size: 12px; }
QLabel#axisNote[invalid="true"] { color: #a23b32; }
QDoubleSpinBox[invalid="true"] { border-color: #a23b32; }
QWidget#pendingBar { background: #fff4d8; border-top: 1px solid #ecdcb0; }
QLabel#pendingLabel { color: #7a4c0e; font-size: 12px; }
QFrame#detailsPopup { background: #ffffff; border: 1px solid #c7d0da; border-radius: 8px; }
QWidget#displayOptions { background: #ffffff; }
QWidget#componentListContent { background: #ffffff; }
/* One sub-heading style: column headings, groups, and section sub-groups. */
QLabel#subheadingLabel { color: #5f6b78; font-size: 12px; font-weight: 600; }
QProgressBar {
    min-height: 8px; max-height: 8px; border: 0; border-radius: 4px; background: #dce2e8;
}
QProgressBar::chunk { border-radius: 4px; background: #256fb4; }
QTextEdit { border: 1px solid #c7d0d9; border-radius: 6px; background: white; padding: 7px; }
QTableView {
    selection-background-color: #bfdcfa;
    selection-color: #10263d; alternate-background-color: #f6f8fa;
    background: white; border: 0;
}
QTableView[stale="true"] { color: #8a949f; }
QTableView[stale="true"]::item:selected { color: #5b6672; }
QHeaderView::section {
    min-height: 24px; padding: 4px 8px; border: 0; border-bottom: 1px solid #dfe4ea;
    background: #ffffff; color: #53606d; font-weight: 600;
}
/* Above the text: at the right edge it would cover the unit of a right-aligned header. */
QHeaderView::up-arrow, QHeaderView::down-arrow {
    subcontrol-origin: border; subcontrol-position: top center; width: 10px; height: 6px;
}
QHeaderView::up-arrow { image: url("__SPIN_UP_URL__"); }
QHeaderView::down-arrow { image: url("__SPIN_DOWN_URL__"); }
/* A thin line, with room beside it to grab. */
QSplitter::handle { background: #ffffff; }
QSplitter::handle:horizontal { border-left: 1px solid #dfe4ea; }
QSplitter::handle:vertical { border-top: 1px solid #dfe4ea; }
QSplitter::handle:hover { background: #eef3f8; }
QStatusBar { border-top: 1px solid #dfe4ea; background: #ffffff; }
QStatusBar QLabel { color: #53606d; padding-left: 12px; }
QScrollArea { border: 0; background: #ffffff; }
QLabel#modelSummaryLabel { color: #53606d; font-size: 12px; }
QLabel#operationLabel { color: #165f9f; font-size: 12px; font-weight: 600; }
QLabel#resultsStaleLabel {
    color: #925c12; background: #fff4d8; border-radius: 5px; padding: 5px 7px;
}
QLabel#validationMessageLabel { color: #a23b32; font-size: 12px; }
QLabel#validationMessageLabel[severity="hint"] { color: #5f6b78; }
QLabel#fieldHint { color: #5f6b78; font-size: 12px; }
QWidget#metricsBar { background: #ffffff; }
QLabel#metricCaption { color: #5f6b78; font-size: 12px; }
QLabel#metricResult { color: #17212b; font-size: 28px; font-weight: 600; }
QLabel#metricValue { color: #17212b; font-size: 15px; font-weight: 600; }
QLabel#metricResult[stale="true"], QLabel#metricValue[stale="true"] { color: #8a949f; }
QWidget#startScreen { background: #ffffff; }
QFrame#dropArea { background: #f7f9fb; border: 2px dashed #bcc6d0; border-radius: 14px; }
QFrame#dropArea[active="true"] { background: #e8f1fb; border-color: #2f78c4; }
QLabel#startTitle { color: #17212b; font-size: 22px; font-weight: 600; }
QWidget#viewerToolbar { background: #ffffff; border-bottom: 1px solid #dfe4ea; }
/* Toolbar buttons show a frame only for the keyboard focus. */
QToolButton#viewButton {
    min-height: 24px; padding: 1px 6px; border: 1px solid transparent;
    border-radius: 6px; background: transparent; color: #1f2933; font-weight: 500;
}
QPushButton#toolbarButton {
    min-height: 24px; padding: 1px 10px; border: 1px solid transparent;
    background: transparent; color: #1f65a5;
}
QPushButton#toolbarButton:hover { background: #eef3f8; }
QPushButton#toolbarButton:pressed { background: #e2eaf2; }
QPushButton#toolbarButton:focus { border: 1px solid #2f78c4; }
QPushButton#toolbarButton:disabled { background: transparent; color: #8a949f; }
QToolButton#viewButton[menu="true"] { padding-right: 20px; }
QToolButton#viewButton::menu-indicator {
    image: url("__SPIN_DOWN_URL__"); width: 10px; height: 6px;
    subcontrol-origin: padding; subcontrol-position: center right; right: 6px;
}
QToolButton#viewButton:hover { background: #eef3f8; }
QToolButton#viewButton:pressed { background: #e2eaf2; }
QToolButton#viewButton:checked { background: #dfe5eb; }
QToolButton#viewButton:focus { border: 1px solid #2f78c4; }
QToolButton#viewButton:disabled { color: #8a949f; }
QLabel#sectionSummaryLabel { color: #3b4754; font-size: 12px; }
QLabel#sectionWarningLabel {
    color: #925c12; background: #fff4d8; border-radius: 5px; padding: 4px 7px; font-size: 12px;
}
QWidget#resultToolbar, QWidget#staleBanner, QWidget#chartOptions, QWidget#sectionSummary {
    background: #ffffff;
}
QLabel#resultCountLabel { color: #5f6872; font-weight: 500; }
QLabel#emptyStateTitle { color: #344150; font-size: 16px; font-weight: 600; }
QLabel#emptyStateMessage { color: #58636f; font-size: 13px; }
/* Menus and tooltips stay light in macOS Dark Mode, matching the rest of the window. */
QMenu {
    background: #ffffff; color: #202832; border: 1px solid #c7d0da; border-radius: 6px;
    padding: 4px;
}
QMenu::item {
    background: transparent; color: #202832; padding: 5px 20px 5px 12px; border-radius: 4px;
}
QMenu::item:selected { background: #dcebfb; color: #10263d; }
QMenu::item:disabled { background: transparent; color: #8a949f; }
QMenu::separator { height: 1px; background: #e2e7ec; margin: 4px 6px; }
QToolTip {
    background: #ffffff; color: #202832; border: 1px solid #c7d0da; padding: 4px 6px;
}
"""


def application_stylesheet() -> str:
    return with_spinbox_assets(APPLICATION_STYLESHEET)
