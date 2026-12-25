from __future__ import annotations

import io
import shutil
import tempfile
import tomllib
from pathlib import Path

JAPANESE_SITE_DIR = "ja"


def build_documentation_site(project_root: Path, site_dir: Path, *, strict: bool = False) -> None:
    """Build the user documentation site with Sphinx.

    The English site is built from ``docs/*.rst`` into ``site_dir``, and the Japanese site from the
    same pages and the translations in ``docs/locale/ja`` into ``site_dir/ja``. An existing
    ``site_dir`` is replaced. ``strict`` turns warnings, such as broken links, into errors.
    """
    project_root = project_root.resolve()
    site_dir = site_dir.resolve()
    if project_root.is_relative_to(site_dir):
        raise ValueError(f"The documentation output would replace the project: {site_dir}")
    if site_dir.exists():
        shutil.rmtree(site_dir)

    with tempfile.TemporaryDirectory(prefix="cadmetrics-docs-build-") as temporary:
        # Sphinx writes compiled translations next to the sources, so build from a copy.
        source_dir = Path(temporary) / "docs"
        shutil.copytree(project_root / "docs", source_dir, ignore=shutil.ignore_patterns("*.mo"))
        metadata = project_root / "samples" / "metadata.json"
        if metadata.is_file():
            (Path(temporary) / "samples").mkdir()
            shutil.copy2(metadata, Path(temporary) / "samples")
        for language, output_dir in (("en", site_dir), ("ja", site_dir / JAPANESE_SITE_DIR)):
            warnings = _run_sphinx(
                source_dir,
                output_dir,
                Path(temporary) / f"doctrees-{language}",
                language=language,
                release=_project_version(project_root),
            )
            if strict and warnings:
                raise RuntimeError(f"Documentation build reported warnings:\n{warnings}")


def _run_sphinx(
    source_dir: Path, output_dir: Path, doctree_dir: Path, *, language: str, release: str
) -> str:
    try:
        from sphinx.application import Sphinx
        from sphinx.util.docutils import docutils_namespace, patch_docutils
    except ImportError as exc:
        raise RuntimeError(
            "Building the documentation requires Sphinx. Run: uv sync --extra step --extra gui"
        ) from exc

    warnings = io.StringIO()
    with patch_docutils(str(source_dir)), docutils_namespace():
        app = Sphinx(
            srcdir=source_dir,
            confdir=source_dir,
            outdir=output_dir,
            doctreedir=doctree_dir,
            buildername="html",
            confoverrides={
                "language": language,
                "release": release,
                "version": release,
                "html_title": f"cadmetrics {release}",
            },
            status=None,
            warning=warnings,
        )
        app.build()
    return warnings.getvalue()


def _project_version(project_root: Path) -> str:
    with (project_root / "pyproject.toml").open("rb") as stream:
        return str(tomllib.load(stream)["project"]["version"])
