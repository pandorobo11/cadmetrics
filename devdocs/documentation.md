# Documentation

cadmetrics keeps two kinds of documentation:

- `README.md` and `docs/`: user documentation. It explains how to use cadmetrics in plain
  language and is bundled into the package as the site opened by the GUI's `Help` >
  `Documentation`.
- `devdocs/`: developer documentation. Internal mechanisms, validation records, build and release
  steps, and other details that users do not need to get their work done.

When a behavior needs both, describe what the user sees and what to do about it in `docs/`, and the
mechanism in `devdocs/`. Pages in `docs/` must not link into `devdocs/`, because `devdocs/` is not
part of the bundled site.

## Writing user docs

- Write for engineers who want to get a measurement done, not for people reading the code.
- Prefer short sentences and everyday words. Explain a technical term the first time it appears.
- Start each page with what the reader can do, then how. Put rarely needed detail last.
- Use the labels exactly as they appear in the GUI and CLI.
- Explain each topic fully on one page only, and link to it from the others with a sentence or two.
- Leave out implementation detail such as library calls, internal tolerances, and validation
  heuristics; put it in `devdocs/` instead.

## English and Japanese pages

The English pages, `docs/*.rst`, are the source. The Japanese site is built from the same pages and
the translations in `docs/locale/ja/LC_MESSAGES/<page>.po`, which hold one entry per paragraph,
heading, list item, and table cell.

After changing an English page:

1. Update the translation files:

   ```bash
   uv run python scripts/check_translations.py --update
   ```

2. Edit the entries that the command lists. A new paragraph has an empty `msgstr`. A changed one
   keeps its old translation and is marked `fuzzy`; revise the text, then delete the `#, fuzzy`
   line and the `#|` lines that show the old English.
3. Run the command again until it reports that the translations are up to date. The test suite
   runs the same check, so a missing or outdated translation fails CI.

Rules for translations:

- Keep code, options, column names, messages, and GUI labels untranslated. Code blocks are not in
  the `.po` files; both languages show the same code, so keep comments in it short.
- Keep roles such as ``:doc:`...` `` and translate only their link text. Markup next to Japanese
  text needs a space or `\ ` (`\\ ` in the `.po` file) in between.
- Use the same Japanese term for the same English term across pages;
  [`glossary.po`](../docs/locale/ja/LC_MESSAGES/glossary.po) is the reference for terms.
- `README.md` and `README.ja.md` are separate from the site and are not covered by the check.
  Change both together, and `docs/index.rst` when the overview or the page list changes.

To link to a section of another page, put a label such as `.. _concepts-units:` before its heading
and use ``:ref:`Units <concepts-units>` ``. Add a new page to the `toctree` in `docs/index.rst`,
which defines the sidebar.

## Bundled documentation site

`src/cadmetrics/docs_site.py` builds the site with Sphinx, English into the site root and Japanese
into `ja/`. Both sites have the same page paths and section IDs, so the language link at the top of
each page can point to the same page in the other language.

- `docs/conf.py`: Sphinx configuration. It also adds Japanese compound words to the search index,
  because the browser does not split what the reader types.
- `docs/_templates/`: the sidebar and the language link. These two files and the
  `pydata-sphinx-theme` options are the same as in the optiseed manual, so that both manuals look
  alike; change them in both projects.

The documentation test builds in strict mode, so any Sphinx warning, such as a broken link or a
page missing from the sidebar, fails the test suite.

The GUI's `Help` > `Documentation` opens the Japanese site when the system language is Japanese,
and the English site otherwise.

How the site reaches users:

- During `uv build`, `hatch_build.py` builds the site into `.hatch-build/cadmetrics-docs-site` and
  includes it in the wheel as `cadmetrics/_docs_site`.
- When the GUI runs from a checkout, `Help` > `Documentation` rebuilds the site from the checkout
  into a temporary directory, so edits are visible without reinstalling.

From the repository root, build the same site locally with:

```bash
uv run python -c "from pathlib import Path; from cadmetrics.docs_site import build_documentation_site; build_documentation_site(Path.cwd(), Path('site'))"
```

Open `site/index.html` in a browser, or open `Help` > `Documentation` in a GUI started from the
checkout. Use this builder rather than calling `sphinx-build` directly: it builds both languages and
keeps Sphinx's compiled translations out of `docs/`.

## Images

Images live in `docs/assets/`. Both languages use the same files, so do not add words to an image;
use numbers or symbols and explain them on the page. Show only the part of the window that the text needs, so
that fewer GUI changes make an image out of date.

Every `gui-*.png` image comes from one script. Run it on a desktop after a GUI change that is visible in them:

```bash
uv run python scripts/capture_gui_images.py
```

It opens the GUI, sets up each state with the bundled samples, and overwrites `docs/assets/gui-*.png`.
Commit only the images whose content changed, because every version stays in the git history.

- `gui-start.png`: the start screen shown before a model is opened
- `gui-main.png`: the whole window with an alpha sweep, used in the README and on the home page
- `gui-layout.png`: the same window with numbered parts
- `gui-chart-lines.png`: the chart of a sweep over two angles
- `gui-sections.png`: a cutting plane and the section area chart
- `gui-direction.png`: the projection direction arrow and the centroid marker
- `gui-components.png`: the component list and its two previews

Three explanatory figures come from another script, which needs no desktop. Edit the script, not the
SVG files:

```bash
uv run python scripts/draw_doc_figures.py
```

- `section-area.svg`: a winged body and its area distribution, calculated by cadmetrics
- `cutting-planes.svg`: the cutting planes at and above Mach 1, and the roll angle
- `mesh-error.svg`: the area error of coarse and fine meshes

`attitude-angles.svg` is drawn by hand; edit the file directly.

## Sample models

The `samples/` directory contains deterministic CAD fixtures. Regenerate them with:

```bash
uv run python scripts/generate_samples.py
```

Analytic STEP samples declare millimeter units and are generated at 1000x their meter dimensions,
so the default `--unit auto --output-unit m` reports the same meter-based values as the STL
fixtures. `samples/metadata.json` is the machine-readable list of expected values.
