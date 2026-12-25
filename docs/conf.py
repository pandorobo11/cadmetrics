"""Sphinx configuration, used by ``cadmetrics.docs_site``.

The theme, sidebar, and language switch match the optiseed manual.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from sphinx.search.ja import SearchJapanese

if TYPE_CHECKING:
    from sphinx.application import Sphinx

project = "cadmetrics"
copyright = "2026, cadmetrics contributors"

locale_dirs = ["locale/"]
gettext_compact = False

templates_path = ["_templates"]

html_theme = "pydata_sphinx_theme"
html_theme_options = {
    "navbar_center": [],
    "navbar_end": ["language-switcher", "theme-switcher", "navbar-icon-links"],
}
html_sidebars = {"**": ["sidebar-collapse.html", "site-navigation.html"]}

_KANJI = "一-鿿々"
_KATAKANA = "ァ-ヴー"
_COMPOUNDS = (
    # 投影面積, スイープ
    re.compile(rf"[{_KANJI}]{{3,}}|[{_KATAKANA}]{{3,}}"),
    # ロール角, 横滑り角: katakana with kanji, or kanji joined by one kana that is not a particle
    re.compile(
        rf"(?:[{_KANJI}{_KATAKANA}]|(?<=[{_KANJI}])[いえきけしせちみめりれげ](?=[{_KANJI}])){{3,}}"
    ),
)


class SearchJapaneseCompounds(SearchJapanese):
    """Also index compound words such as 投影面積 as a whole.

    Sphinx splits the page text into 投影 and 面積, but the browser looks up what the reader typed
    without splitting it, so the compound itself would not be found.
    """

    def split(self, input: str) -> list[str]:
        words = super().split(input)
        for pattern in _COMPOUNDS:
            words.extend(pattern.findall(input))
        return words


def setup(app: Sphinx) -> None:
    app.add_search_language(SearchJapaneseCompounds)
