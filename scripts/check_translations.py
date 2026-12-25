"""Check or update the Japanese translations of the user documentation.

Without options, report every paragraph in ``docs/*.rst`` whose translation in
``docs/locale/ja/LC_MESSAGES/*.po`` is missing, out of date, or no longer used.
With ``--update``, bring the ``.po`` files in line with the English pages. A changed paragraph keeps
its old translation, marked ``fuzzy``, until someone revises it and removes the mark.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path

from babel.messages.catalog import Catalog, Message
from babel.messages.pofile import read_po, write_po

ROOT = Path(__file__).resolve().parents[1]
LOCALE = Path("locale") / "ja" / "LC_MESSAGES"
# No dates or tool versions, so that an update without changes leaves the files as they are.
HEADER = r"""# Japanese translations for the cadmetrics documentation.
msgid ""
msgstr ""
"Project-Id-Version: cadmetrics\n"
"Language: ja\n"
"MIME-Version: 1.0\n"
"Content-Type: text/plain; charset=utf-8\n"
"Content-Transfer-Encoding: 8bit\n"
"Plural-Forms: nplurals=1; plural=0;\n"

"""


def build_templates(docs: Path, output: Path) -> dict[str, Catalog]:
    """Extract the translatable text of every English page."""
    result = subprocess.run(
        # The translations are not needed here, and Sphinx would compile them into docs/.
        [sys.executable, "-m", "sphinx", "-q", "-W", "-b", "gettext", "-D", "locale_dirs="]
        + ["-d", str(output / ".doctrees"), str(docs), str(output)],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(f"Could not read the documentation:\n{result.stderr}")
    # Sphinx also extracts the text of docs/_templates, but the theme already translates it.
    return {
        path.stem: read_catalog(path)
        for path in sorted(output.glob("*.pot"))
        if (docs / f"{path.stem}.rst").is_file()
    }


def read_catalog(path: Path) -> Catalog:
    with path.open("rb") as stream:
        return read_po(stream, locale="ja", abort_invalid=True)


def write_catalog(path: Path, catalog: Catalog) -> None:
    buffer = BytesIO()
    write_po(
        buffer,
        catalog,
        width=0,
        omit_header=True,
        no_location=True,
        ignore_obsolete=True,
        include_previous=True,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((HEADER + buffer.getvalue().decode("utf-8").strip("\n") + "\n").encode())


def check(docs: Path) -> list[str]:
    """Return one line per problem."""
    problems = []
    with tempfile.TemporaryDirectory() as temporary:
        templates = build_templates(docs, Path(temporary))
    translations = {path.stem: path for path in sorted((docs / LOCALE).glob("*.po"))}
    for page in sorted(templates.keys() - translations.keys()):
        problems.append(f"{page}.po: missing")
    for page in sorted(translations.keys() - templates.keys()):
        problems.append(f"{page}.po: there is no page {page}.rst")
    for page in sorted(templates.keys() & translations.keys()):
        translated = _messages(read_catalog(translations[page]))
        english = _messages(templates[page])
        for text in english:
            message = translated.get(text)
            if message is None or not message.string:
                problems.append(f"{page}.po: not translated: {text}")
            elif message.fuzzy:
                problems.append(f"{page}.po: needs revision (fuzzy): {text}")
        problems += [
            f"{page}.po: not in the English page: {text}"
            for text in translated
            if text not in english
        ]
    return problems


def update(docs: Path) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        templates = build_templates(docs, Path(temporary))
    for page, template in templates.items():
        path = docs / LOCALE / f"{page}.po"
        catalog = read_catalog(path) if path.is_file() else Catalog(locale="ja")
        catalog.update(template)
        write_catalog(path, catalog)


def _messages(catalog: Catalog) -> dict[str, Message]:
    return {str(message.id): message for message in catalog if message.id}


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("--update", action="store_true", help="update the .po files")
    if parser.parse_args().update:
        update(ROOT / "docs")
    problems = check(ROOT / "docs")
    print("\n".join(problems) or "Translations are up to date.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
