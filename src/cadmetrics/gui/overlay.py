"""The panel of values drawn in the upper-left corner of the 3D view and its saved images.

Qt draws the panel into an image, because a VTK text actor has one font size and no columns.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from PySide6 import QtCore, QtGui

from cadmetrics.gui.gui_types import OverlayContent

VALUE_FONT_SIZE = 12
HEADLINE_FONT_SIZE = 22
_PADDING = 10
_COLUMN_GAP = 14
_ROW_GAP = 3
_HEADLINE_GAP = 8
# The label column never takes more than this share of the panel.
_MAX_LABEL_FRACTION = 0.5
_MAX_LINES_PER_VALUE = 3
_TEXT_COLOR = "#17212b"
_MUTED_TEXT_COLOR = "#52606d"
_PANEL_COLOR = QtGui.QColor(255, 255, 255, 235)
_BORDER_COLOR = QtGui.QColor("#cfd8e1")


@dataclass(frozen=True)
class _Line:
    text: str
    font: QtGui.QFont
    color: str
    x: float
    y: float


@dataclass(frozen=True)
class OverlayLayout:
    """Placed lines, in logical pixels from the top left of the panel."""

    lines: tuple[_Line, ...]
    width: float
    height: float


def fit_overlay(
    content: OverlayContent, font: QtGui.QFont, max_width: float, max_height: float
) -> OverlayLayout | None:
    """Place the content, leaving out what a small view has no room for; None if nothing fits."""
    for candidate in _shorter_versions(content):
        layout = _place(candidate, font, max_width)
        if layout.lines and layout.height <= max_height:
            return layout
    return None


def draw_overlay(layout: OverlayLayout, ratio: float) -> QtGui.QImage:
    """Draw the panel with ``ratio`` image pixels to a logical pixel."""
    image = QtGui.QImage(
        round(layout.width * ratio),
        round(layout.height * ratio),
        QtGui.QImage.Format.Format_ARGB32_Premultiplied,
    )
    image.fill(_PANEL_COLOR)
    image.setDevicePixelRatio(ratio)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
    painter.setPen(QtGui.QPen(_BORDER_COLOR, 1))
    painter.drawRect(QtCore.QRectF(0.5, 0.5, layout.width - 1, layout.height - 1))
    for line in layout.lines:
        painter.setFont(line.font)
        painter.setPen(QtGui.QColor(line.color))
        baseline = line.y + QtGui.QFontMetricsF(line.font).ascent()
        painter.drawText(QtCore.QPointF(line.x, baseline), line.text)
    painter.end()
    return image


def overlay_actor(image: QtGui.QImage, left: float, top: float) -> Any:
    """Return a VTK actor that shows the image with its top-left corner at a viewport pixel."""
    from vtkmodules.util.numpy_support import numpy_to_vtk
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkImageData, vtkPolyData
    from vtkmodules.vtkRenderingCore import vtkPolyDataMapper2D, vtkTexture, vtkTexturedActor2D

    image = image.convertToFormat(QtGui.QImage.Format.Format_RGBA8888)
    width, height = image.width(), image.height()
    # VTK counts rows from the bottom.
    pixels = np.frombuffer(image.constBits(), np.uint8).reshape(height, width, 4)[::-1]
    data = vtkImageData()
    data.SetDimensions(width, height, 1)
    data.GetPointData().SetScalars(numpy_to_vtk(pixels.reshape(-1, 4), deep=True))
    texture = vtkTexture()
    texture.SetInputData(data)
    texture.InterpolateOff()
    texture.RepeatOff()

    # Whole pixels keep the text sharp.
    x0, y1 = round(left), round(top)
    corners = ((x0, y1 - height), (x0 + width, y1 - height), (x0 + width, y1), (x0, y1))
    points = vtkPoints()
    cells = vtkCellArray()
    cells.InsertNextCell(4)
    for index, (x, y) in enumerate(corners):
        points.InsertNextPoint(x, y, 0.0)
        cells.InsertCellPoint(index)
    panel = vtkPolyData()
    panel.SetPoints(points)
    panel.SetPolys(cells)
    coordinates = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
    panel.GetPointData().SetTCoords(numpy_to_vtk(coordinates, deep=True))
    mapper = vtkPolyDataMapper2D()
    mapper.SetInputData(panel)
    actor = vtkTexturedActor2D()
    actor.SetMapper(mapper)
    actor.SetTexture(texture)
    return actor


def _shorter_versions(content: OverlayContent) -> Iterator[OverlayContent]:
    """Yield the content with fewer and fewer rows, then without the note and the caption."""
    yield content
    for kept in range(len(content.rows) - 1, -1, -1):
        hidden = len(content.rows) - kept
        more = (f"… {hidden} more value{'s' if hidden > 1 else ''}", "")
        yield replace(content, rows=(*content.rows[:kept], more))
    yield replace(content, rows=())
    if content.headline:
        yield replace(content, rows=(), note="")
        yield OverlayContent(headline=content.headline)


def _place(content: OverlayContent, base: QtGui.QFont, max_width: float) -> OverlayLayout:
    normal = _font(base, VALUE_FONT_SIZE)
    large = _font(base, HEADLINE_FONT_SIZE, QtGui.QFont.Weight.DemiBold)
    room = max(max_width - 2 * _PADDING, 1.0)
    lines: list[_Line] = []
    y = float(_PADDING)

    def add(text: str, font: QtGui.QFont, color: str, x: float, width: float, top: float) -> float:
        """Add wrapped text and return the y below it."""
        height = QtGui.QFontMetricsF(font).height()
        for part in _wrap(text, font, width):
            lines.append(_Line(part, font, color, _PADDING + x, top))
            top += height
        return top

    if content.caption:
        y = add(content.caption, normal, _MUTED_TEXT_COLOR, 0.0, room, y)
    if content.headline:
        y = add(content.headline, large, _TEXT_COLOR, 0.0, room, y)
    if lines and content.rows:
        y += _HEADLINE_GAP
    paired = [label for label, value in content.rows if value]
    label_width = min(
        max((_text_width(label, normal) for label in paired), default=0.0),
        room * _MAX_LABEL_FRACTION,
    )
    value_x = label_width + _COLUMN_GAP
    for label, value in content.rows:
        if value:
            below_label = add(label, normal, _MUTED_TEXT_COLOR, 0.0, label_width, y)
            below_value = add(value, normal, _TEXT_COLOR, value_x, max(room - value_x, 1.0), y)
            y = max(below_label, below_value)
        else:
            y = add(label, normal, _MUTED_TEXT_COLOR, 0.0, room, y)
        y += _ROW_GAP
    if content.rows:
        y -= _ROW_GAP
    if content.note:
        if lines:
            y += _HEADLINE_GAP
        y = add(content.note, normal, _TEXT_COLOR, 0.0, room, y)
    right = max((line.x + _text_width(line.text, line.font) for line in lines), default=0.0)
    return OverlayLayout(tuple(lines), np.ceil(right + _PADDING), np.ceil(y + _PADDING))


def _font(base: QtGui.QFont, size: int, weight: QtGui.QFont.Weight | None = None) -> QtGui.QFont:
    font = QtGui.QFont(base)
    font.setPixelSize(size)
    font.setWeight(QtGui.QFont.Weight.Normal if weight is None else weight)
    return font


def _text_width(text: str, font: QtGui.QFont) -> float:
    return QtGui.QFontMetricsF(font).horizontalAdvance(text)


def _wrap(text: str, font: QtGui.QFont, width: float) -> list[str]:
    """Break text into lines, inside a word if needed, and elide what is still too long."""
    # Qt also counts what slanted letters stick out, so it could wrap the label that sets the
    # width of its column.
    if _text_width(text, font) <= width:
        return [text]
    layout = QtGui.QTextLayout(text, font)
    option = QtGui.QTextOption()
    option.setWrapMode(QtGui.QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    starts: list[int] = []
    layout.beginLayout()
    while (line := layout.createLine()).isValid():
        line.setLineWidth(width)
        starts.append(line.textStart())
    layout.endLayout()
    # Qt counts UTF-16 units, so an emoji or a rare kanji is two of them.
    encoded = text.encode("utf-16-le", "surrogatepass")

    def between(start: int, end: int | None) -> str:
        stop = None if end is None else 2 * end
        return encoded[2 * start : stop].decode("utf-16-le", "surrogatepass")

    parts = [between(*ends).rstrip() for ends in zip(starts, [*starts[1:], None])]
    if len(parts) > _MAX_LINES_PER_VALUE:
        rest = between(starts[_MAX_LINES_PER_VALUE - 1], None)
        elided = QtGui.QFontMetricsF(font).elidedText(
            rest, QtCore.Qt.TextElideMode.ElideRight, width
        )
        parts = [*parts[: _MAX_LINES_PER_VALUE - 1], elided]
    return parts
