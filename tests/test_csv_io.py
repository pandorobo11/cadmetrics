from __future__ import annotations

import csv
from dataclasses import fields, replace
import os
from pathlib import Path

import pytest

from cadmetrics.csv_io import CSV_FIELDS, SECTION_CSV_FIELDS, write_rows_csv
from cadmetrics.types import MeasurementRow


def test_csv_writer_preserves_schema_order_and_special_serialization(tmp_path: Path) -> None:
    output = tmp_path / "results.csv"
    row = replace(
        _row(),
        step_components=(1, 3),
        step_component_names=("Body", "Tail"),
        warnings=("first", "second"),
    )

    write_rows_csv(output, [row])

    with output.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        records = list(reader)
    assert reader.fieldnames == CSV_FIELDS
    assert set(reader.fieldnames) == {item.name for item in fields(MeasurementRow)}
    assert records[0]["file"] == "model.step"
    assert records[0]["pitch_deg"] == ""
    assert records[0]["attitude"] == ""
    assert records[0]["is_watertight"] == "True"
    assert records[0]["step_components"] == "1,3"
    assert records[0]["step_component_names"] == "Body; Tail"
    assert records[0]["warnings"] == "first; second"


def test_csv_columns_run_from_the_input_to_the_results_and_the_record() -> None:
    """Scripts may read columns by position, so a new order has to be a deliberate change."""
    assert (
        CSV_FIELDS
        == (
            "file step_components step_component_names step_component_mode "
            "input_unit output_unit axis_map "
            "attitude alpha_deg beta_deg roll_deg pitch_deg direction_x direction_y direction_z "
            "projected_area centroid_u centroid_v centroid_x centroid_y centroid_z "
            "volume surface_area newly_exposed_surface_area base_area is_watertight "
            "x_min x_max y_min y_max z_min z_max "
            "mesh_deflection angular_deflection base_tolerance method "
            "load_elapsed_sec elapsed_sec cadmetrics_version cadmetrics_hash warnings"
        ).split()
    )
    assert SECTION_CSV_FIELDS[:7] == CSV_FIELDS[:7]


@pytest.mark.parametrize("link_kind", ["symbolic", "hard"])
def test_csv_writer_rejects_alias_of_input_path(tmp_path: Path, link_kind: str) -> None:
    source = tmp_path / "model.step"
    source.write_bytes(b"STEP source data")
    alias = tmp_path / "results.csv"
    if link_kind == "symbolic":
        alias.symlink_to(source)
    else:
        os.link(source, alias)

    with pytest.raises(ValueError, match="must not overwrite an input CAD file"):
        write_rows_csv(alias, [_row()], protected_paths=[source])

    assert source.read_bytes() == b"STEP source data"


def test_csv_writer_preserves_existing_output_when_rows_fail(tmp_path: Path) -> None:
    output = tmp_path / "results.csv"
    output.write_text("existing output\n", encoding="utf-8")

    def failing_rows():
        yield _row()
        raise RuntimeError("row generation failed")

    with pytest.raises(RuntimeError, match="row generation failed"):
        write_rows_csv(output, failing_rows())

    assert output.read_text(encoding="utf-8") == "existing output\n"
    assert list(tmp_path.glob(".results.csv.*.tmp")) == []


def _row() -> MeasurementRow:
    return MeasurementRow(
        file="model.step",
        input_unit="m",
        output_unit="m",
        roll_deg=0.0,
        alpha_deg=0.0,
        beta_deg=0.0,
        volume=1.0,
        surface_area=6.0,
        projected_area=1.0,
        is_watertight=True,
    )
