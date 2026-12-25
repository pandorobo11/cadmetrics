# cadmetrics

`cadmetrics` measures CAD models for aerodynamic and drag-area work. Give it an STL or STEP file
and it calculates the model's volume, surface area, base area, and projected area from any
direction, including sweeps over ranges of angles.

You can use it three ways: a desktop GUI, a command-line tool, and a Python library. All three give
the same results.

![cadmetrics GUI showing a satellite STEP sweep](docs/assets/gui-main.png)

## Features

- Reads STL (ASCII and binary) and STEP (`.step`, `.stp`) files
- Calculates volume, surface area, base area (the flat rear faces), and model bounds
- Calculates projected area (the silhouette area) for any direction, counting overlapping parts
  once, together with the silhouette's center
- Sweeps angle of attack / sideslip or roll / pitch ranges
- Calculates the cross-sectional area distribution for area-rule studies, including Mach planes,
  with a wave-drag estimate compared with the ideal Sears-Haack body
- Treats several files as one model, and lets you include, exclude, or subtract STEP components
- Shows the model and results in an interactive 3D view and chart
- Saves results as CSV, including the settings and cadmetrics version used

## Install

cadmetrics needs Python 3.12 to 3.14. On macOS, the GUI also needs macOS 14.4 or newer.

cadmetrics is distributed on GitHub, not on PyPI. Download the `.whl` file of the latest version from
[Releases](../../releases), then run this in the folder that contains it, with `X.Y.Z` replaced by
the version in the file name:

```bash
pip install "./cadmetrics-X.Y.Z-py3-none-any.whl[step,gui]"
```

This installs STEP support and the GUI. If you need less, change the part in square brackets:

| after the file name | what you get |
|---|---|
| nothing | CLI and Python API, STL files only |
| `[step]` | adds STEP files |
| `[gui]` | adds the GUI |
| `[all]` | everything, same as `[step,gui]` |

To update, download the new `.whl` file and run the same command.

## Quick start

Follow [Getting Started](docs/getting-started.rst) for a step-by-step walkthrough with a bundled
sample model, or jump straight in:

- **GUI**: run `cadmetrics-gui`, open a model (`File` > `Open Sample…` to try a sample), set the
  angles, and click `Run Sweep`.
- **CLI**:

  ```bash
  cadmetrics measure model.step
  cadmetrics sweep model.step --alpha 0:90:5 --beta -10:10:5 --out sweep.csv
  cadmetrics sections model.step --mach 1.6 --out sections.csv
  ```

- **Python**:

  ```python
  from cadmetrics import measure, project, sweep

  metrics = measure("model.step")
  row = project("model.step", attitude="alpha-beta", alpha_deg=10)
  rows = sweep("model.step", attitude="alpha-beta", alpha_deg="0:90:5", beta_deg="-10:10:5")
  ```

## Before you start

- cadmetrics uses **X aft, Y right, Z up**. If your model uses other axes, set the axis map.
- STL files have no unit and are read as **meters** by default. Set the input unit to `mm` if
  your STL was exported in millimeters.
- Projected area is calculated from a triangle mesh. The default is tuned for speed; use the
  precise setting for final numbers.

[Key Concepts](docs/concepts.rst) explains these in a few minutes.

## Documentation

Start Here:

- [Getting Started](docs/getting-started.rst): install and run your first measurement
- [Key Concepts](docs/concepts.rst): what cadmetrics measures, axes, units, and components

Guides:

- [Using the GUI](docs/gui.rst)
- [Using the CLI](docs/cli.rst)
- [Using Python](docs/api.rst)
- [Common Tasks](docs/common-tasks.rst): short recipes for everyday problems
- [Cross Sections and the Area Rule](docs/sections.rst)

Reference:

- [Attitude Angles](docs/attitude.rst)
- [Result Columns](docs/results.rst)
- [Accuracy and Mesh Settings](docs/accuracy.rst)
- [Area Rule Background](docs/area-rule-background.rst)
- [Troubleshooting](docs/troubleshooting.rst)
- [Sample Models](docs/samples.rst)
- [Glossary](docs/glossary.rst)

The documentation is available in English and Japanese. In the GUI, `Help` > `Documentation` opens
it offline; use the link at the top of each page to change languages (on a narrow screen, it is in the menu).

## Development

Developer documentation, including the macOS development app, release steps, and internal
design notes, is in the `devdocs/` folder of the source repository.

## License

MIT. See [LICENSE](LICENSE).
