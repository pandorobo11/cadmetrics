from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import numpy as np

from cadmetrics.gui.jobs import CalculationRequest
from cadmetrics.load_options import ModelLoadOptions


class OperationState(StrEnum):
    IDLE = "idle"
    LOADING = "loading"
    CALCULATING = "calculating"
    CANCELLING = "cancelling"


@dataclass(frozen=True)
class ViewerOptions:
    transparent_shape: bool = False
    mesh_edges: bool = False
    feature_edges: bool = True
    show_projection_arrow: bool = True
    show_centroid: bool = True
    show_base_face: bool = False
    show_newly_exposed_surface: bool = True
    show_overlay: bool = False
    detailed_overlay: bool = False
    show_grid: bool = True


@dataclass(frozen=True)
class ModelLoadKey:
    files: tuple[Path, ...]
    options: ModelLoadOptions
    # (modification time in ns, size) of each file, or None when it cannot be read, so
    # a file overwritten under the same name is loaded again.
    file_signatures: tuple[tuple[int, int] | None, ...] = ()

    @classmethod
    def from_request(cls, request: CalculationRequest) -> ModelLoadKey:
        raw_files = request.file if isinstance(request.file, tuple) else (request.file,)
        files = tuple(Path(path).expanduser().resolve() for path in raw_files)
        return cls(
            files=files,
            options=request.load_options(),
            file_signatures=tuple(file_signature(path) for path in files),
        )


def file_signature(path: Path) -> tuple[int, int] | None:
    """Return (mtime_ns, size) of a file, or None when it cannot be read."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


@dataclass(frozen=True)
class OverlayContent:
    """The values that the panel in the 3D view shows."""

    # What the headline value is, such as "Projected area  ·  Alpha 45°  ·  Beta 0°".
    caption: str = ""
    # The value of the selected result, in large type.
    headline: str = ""
    rows: tuple[tuple[str, str], ...] = ()
    # A remark on the values, which stays when the rows do not fit.
    note: str = ""


@dataclass(frozen=True, eq=False)
class SectionDisplay:
    """One cutting plane to draw in the 3D view."""

    # Closed outline polylines in model coordinates.
    loops: tuple[np.ndarray, ...]
    # The plane is ``direction . q = x0`` for points ``q = axes @ p`` in wind axes.
    direction: tuple[float, float, float]
    x0: float
    # Where the section is and its area with the unit, for the overlay.
    place: str = ""
    area: str = ""
    # Rows are the wind axes in model coordinates; None for the model axes.
    axes: np.ndarray | None = None
    # The request that produced this section, so stale selections render their own inputs.
    request: CalculationRequest | None = None
