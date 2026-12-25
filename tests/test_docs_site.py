from __future__ import annotations

import importlib.util
import json
import re
import shutil
from pathlib import Path
from types import ModuleType

import pytest

from cadmetrics.docs_site import build_documentation_site

ROOT = Path(__file__).resolve().parents[1]


def test_site_contains_every_page_in_both_languages(tmp_path: Path) -> None:
    site_dir = tmp_path / "site"

    build_documentation_site(ROOT, site_dir, strict=True)

    pages = {path.stem for path in (ROOT / "docs").glob("*.rst")}
    for root in (site_dir, site_dir / "ja"):
        assert (root / "_images" / "gui-main.png").is_file()
        assert {path.stem for path in root.glob("*.html")} - {"genindex", "search"} == pages
    index = (site_dir / "index.html").read_text(encoding="utf-8")
    assert 'href="gui.html"' in index
    assert 'href="ja/index.html"' in index
    japanese_gui = (site_dir / "ja" / "gui.html").read_text(encoding="utf-8")
    assert '<html lang="ja"' in japanese_gui
    assert 'href="../gui.html"' in japanese_gui
    # The browser looks up compound words without splitting them.
    search_index = (site_dir / "ja" / "searchindex.js").read_text(encoding="utf-8")
    terms = json.loads(search_index[search_index.index("{") : search_index.rindex("}") + 1])[
        "terms"
    ]
    for word in ("投影面積", "横滑り角", "ロール角"):
        assert len(terms[word]) > 1, word
    # Links to a section work after changing languages.
    for page in pages:
        english, japanese = (
            re.findall(
                r'<section id="([^"]+)"', (root / f"{page}.html").read_text(encoding="utf-8")
            )
            for root in (site_dir, site_dir / "ja")
        )
        assert japanese == english, page


def test_every_paragraph_is_translated() -> None:
    assert _check_translations().check(ROOT / "docs") == []


def test_changed_paragraph_needs_a_revised_translation(tmp_path: Path) -> None:
    docs = _project(tmp_path) / "docs"
    script = _check_translations()
    assert script.check(docs) == []
    page = docs / "index.rst"
    page.write_text(
        page.read_text(encoding="utf-8").replace("0.5 mm", "0.2 mm") + "\nNew text.\n",
        encoding="utf-8",
    )
    catalog = docs / script.LOCALE / "index.po"

    script.update(docs)

    assert script.check(docs) == [
        "index.po: needs revision (fuzzy): The default mesh size is 0.2 mm.",
        "index.po: not translated: New text.",
    ]
    assert "既定のメッシュの大きさは 0.5 mm です。" in catalog.read_text(encoding="utf-8")
    assert not list(docs.rglob("*.mo"))


def test_translated_site_replaces_an_existing_one(tmp_path: Path) -> None:
    project = _project(tmp_path / "project")
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "stale.html").touch()

    build_documentation_site(project, site_dir, strict=True)

    japanese = (site_dir / "ja" / "index.html").read_text(encoding="utf-8")
    assert "既定のメッシュの大きさは 0.5 mm です。" in japanese
    assert "cadmetrics 1.2.3" in japanese
    assert not (site_dir / "stale.html").exists()
    assert not list(project.rglob("*.mo"))


def test_strict_build_rejects_broken_links(tmp_path: Path) -> None:
    project = _project(tmp_path / "project")
    (project / "docs" / "index.rst").write_text("Home\n====\n\n:doc:`missing`\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="missing"):
        build_documentation_site(project, tmp_path / "site", strict=True)


def test_output_directory_cannot_replace_the_project(tmp_path: Path) -> None:
    project = _project(tmp_path / "project")

    with pytest.raises(ValueError, match="would replace the project"):
        build_documentation_site(project, tmp_path)

    assert (project / "docs" / "index.rst").is_file()


def _project(root: Path) -> Path:
    docs = root / "docs"
    shutil.copytree(ROOT / "docs" / "_templates", docs / "_templates")
    shutil.copy2(ROOT / "docs" / "conf.py", docs)
    (root / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n', encoding="utf-8")
    (docs / "index.rst").write_text(
        "Home\n====\n\nThe default mesh size is 0.5 mm.\n", encoding="utf-8"
    )
    catalog = docs / "locale" / "ja" / "LC_MESSAGES" / "index.po"
    catalog.parent.mkdir(parents=True)
    catalog.write_text(
        'msgid ""\nmsgstr "Content-Type: text/plain; charset=utf-8\\n"\n\n'
        'msgid "Home"\nmsgstr "ホーム"\n\n'
        'msgid "The default mesh size is 0.5 mm."\n'
        'msgstr "既定のメッシュの大きさは 0.5 mm です。"\n',
        encoding="utf-8",
    )
    return root


def _check_translations() -> ModuleType:
    path = ROOT / "scripts" / "check_translations.py"
    spec = importlib.util.spec_from_file_location("check_translations", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
