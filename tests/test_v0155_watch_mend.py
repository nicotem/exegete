# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: the comparison with QualCoder's code loads what each of its
functions uses (`scripts/qualcoder_parity.py`).

QualCoder's newest code reads a text file with helpers and values beside
the function, in its own module, text_decoding.py, and the weekly watch
(.github/workflows/qualcoder-watch.yml) stopped from 15 December 2026
with a NameError: the script took the function alone. It now takes,
from the same file, every function, class and value the function uses,
and the file's imports from Python's standard library, and runs them in
the file's order at the file's own lines. Where QualCoder's code has
moved, the run stops before any of it runs, with a message that names
what moved and where QualCoder's tree defines it now (LayoutChanged).
`--check` exits 2 when it cannot compare, which the watch tells from the
1 of an outcome that changed.

The trees here are small stand-ins written for these tests, laid out as
QualCoder lays out its code; none of QualCoder's code is in them. That
the script runs against QualCoder's own trees is shown by
test_against_a_live_qualcoder_tree: in CI's parity job at QualCoder 4.0,
and in the watch at QualCoder's newest code.
"""

import json
import os
import shutil
import subprocess
import sys
import textwrap
import traceback
from pathlib import Path

import pytest

from test_v0151_library_checks import _steps

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import qualcoder_parity as parity  # noqa: E402

DECODING = "text_decoding.py"
DECODE = "decode_text_with_best_encoding"


def _tree(tmp_path, files):
    """A QualCoder checkout holding `files` in src/qualcoder: the
    checkout and the package folder."""
    tree = tmp_path / "QualCoder"
    src = tree / "src" / "qualcoder"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text("", encoding="utf-8")
    for name, text in files.items():
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    return tree, src


# A text_decoding.py in the newest code's form: a future import, imports
# from the standard library and from another library, values, helpers,
# and an annotation that names a class imported only for type checkers.
HELPERS_BESIDE = '''\
    from __future__ import annotations

    from itertools import islice
    import locale
    from typing import TYPE_CHECKING

    from charset_normalizer import from_bytes

    if TYPE_CHECKING:
        from charset_normalizer import CharsetMatch

    PAGES = ("cp1252", "latin_1")
    FIRST = PAGES[0]


    def _page(best: CharsetMatch | None) -> str:
        if best is not None and best.encoding in PAGES:
            return best.encoding
        system = locale.getpreferredencoding(False).lower()
        return system if system in PAGES else FIRST


    def decode_text_with_best_encoding(import_file, trust_language=True):
        with open(import_file, "rb") as handle:
            raw = handle.read()
        try:
            return raw.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            page = _page(from_bytes(bytes(islice(raw, 4096))).best())
            return raw.decode(page), page
    '''


def test_a_function_with_helpers_beside_it_runs(tmp_path):
    """The NameError of the watch's runs from 15 December 2026: the
    function is taken with its helper, the values and the imports it
    uses, while the annotation, which Python does not evaluate here,
    asks for nothing."""
    from charset_normalizer import from_bytes
    _, src = _tree(tmp_path, {DECODING: HELPERS_BESIDE})
    ns = parity._load(src / DECODING, [DECODE], {"from_bytes": from_bytes})
    document = tmp_path / "cp1252.txt"
    document.write_bytes("Café résumé, naïve.\n".encode("cp1252") * 3)
    text, page = ns[DECODE](document)
    assert page in ("cp1252", "latin_1")
    assert text.startswith("Caf") and "sum" in text
    assert {"_page", "PAGES", "FIRST", "islice", "locale"} <= set(ns)
    # Only what the function uses: the class for type checkers, the
    # switch and the other library's import are not taken.
    assert not {"CharsetMatch", "TYPE_CHECKING", "annotations"} & set(ns)


def test_a_failure_in_qualcoders_code_names_its_own_line(tmp_path):
    """Each statement is compiled at its place in QualCoder's file, so a
    traceback names the file's own lines."""
    _, src = _tree(tmp_path, {"helpers.py": '''\
        """A module."""

        import re


        def _fail(text):
            raise ValueError(text)


        def extract(text):
            return _fail(re.escape(text))
        '''})
    ns = parity._load(src / "helpers.py", ["extract"], {})
    with pytest.raises(ValueError) as caught:
        ns["extract"]("x")
    frames = [(frame.filename, frame.lineno)
              for frame in traceback.extract_tb(caught.value.__traceback__)]
    assert (str(src / "helpers.py"), 11) in frames
    assert (str(src / "helpers.py"), 7) in frames


MOVED = [
    # A helper now imported from another of QualCoder's modules
    ({DECODING: '''\
         from .code_pages import best_page

         def decode_text_with_best_encoding(import_file):
             return best_page(import_file)
         ''',
      "code_pages.py": "def best_page(import_file):\n    return ''\n"},
     DECODING, None,
     "decode_text_with_best_encoding in text_decoding.py uses best_page, "
     "which text_decoding.py imports at line 1 (from .code_pages import "
     "best_page); this script takes code only from the files it names, "
     "and gives QualCoder's functions other libraries by hand. "
     "QualCoder's tree defines best_page in code_pages.py."),
    # A helper's own helper, gone to another file
    ({DECODING: '''\
         def _page(raw):
             return LATIN_PAGES[0]

         def decode_text_with_best_encoding(import_file):
             return _page(import_file)
         ''',
      "pages/latin.py": "LATIN_PAGES = ('cp1252',)\n"},
     DECODING, None,
     "_page (taken for decode_text_with_best_encoding) in text_decoding.py "
     "uses LATIN_PAGES, which text_decoding.py does not define. "
     "QualCoder's tree defines LATIN_PAGES in pages/latin.py."),
    # A library this script does not give by hand
    ({DECODING: '''\
         import chardet

         def decode_text_with_best_encoding(import_file):
             return chardet.detect(import_file)
         '''},
     DECODING, None,
     "decode_text_with_best_encoding in text_decoding.py uses chardet, "
     "which text_decoding.py imports at line 1 (import chardet)"),
    # The file gone, its function in another
    ({"io/decoding.py": "def decode_text_with_best_encoding(f):\n"
                        "    return ''\n"},
     DECODING, None,
     "QualCoder's tree has no text_decoding.py, from which this script "
     "takes decode_text_with_best_encoding. QualCoder's tree defines "
     "decode_text_with_best_encoding in io/decoding.py."),
    # The function gone from its file
    ({DECODING: "def decode_bytes(raw):\n    return ''\n"},
     DECODING, None,
     "text_decoding.py no longer defines decode_text_with_best_encoding. "
     "No file in QualCoder's tree defines decode_text_with_best_encoding."),
    # The class gone, its method in another
    ({"manage_files.py": '''\
         class DialogFiles:
             def convert_odt_to_text(self, import_file):
                 return ""
         '''},
     "manage_files.py", "DialogManageFiles",
     "manage_files.py no longer defines the class DialogManageFiles, from "
     "which this script takes convert_odt_to_text. QualCoder's tree "
     "defines convert_odt_to_text in manage_files.py, class DialogFiles."),
    # A method that now needs its instance
    ({"manage_files.py": '''\
         class DialogManageFiles:
             def convert_odt_to_text(self, import_file):
                 return self.read_odt(import_file)
         '''},
     "manage_files.py", "DialogManageFiles",
     "convert_odt_to_text in manage_files.py, class DialogManageFiles, now "
     "uses self, which this script cannot give it: it runs the method "
     "without its class."),
    # A value changed by a statement of another kind
    ({DECODING: '''\
         PAGES = ["cp1252"]
         PAGES.append("cp1250")

         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         '''},
     DECODING, None,
     "text_decoding.py changes PAGES at line 2, in a statement this script "
     "does not run."),
]


@pytest.mark.parametrize("files, name, cls, message", MOVED, ids=[
    "helper-imported", "helper-of-a-helper", "library", "file-gone",
    "function-gone", "class-gone", "method-uses-self", "value-changed"])
def test_code_that_moved_is_named(tmp_path, files, name, cls, message):
    """Where QualCoder's code is no longer where, or as, the script takes
    it: a plain message, before any of it runs."""
    _, src = _tree(tmp_path, files)
    asked = "convert_odt_to_text" if cls else DECODE
    with pytest.raises(parity.LayoutChanged) as caught:
        parity._load(src / name, [asked], {}, cls=cls)
    assert message in str(caught.value)


def test_a_folder_without_qualcoder_is_named(tmp_path):
    with pytest.raises(parity.LayoutChanged,
                       match="There is no QualCoder source under"):
        parity._source_dir(tmp_path)


@pytest.mark.parametrize("files, reason", [
    ({"html_parser.py": "def html_to_text(html):\n    return html\n"},
     "The comparison could not run. QualCoder's tree has no docx.py, from "
     "which this script takes nsprefixes, opendocx, getdocumenttext."),
    ({"html_parser.py": "LIMIT = 1 // 0\n\n"
                        "def html_to_text(html):\n    return html[:LIMIT]\n"},
     "The comparison could not run. ZeroDivisionError:"),
], ids=["file-gone", "error-as-it-loads"])
def test_the_check_exits_2_when_it_cannot_compare(tmp_path, monkeypatch,
                                                  capsys, files, reason):
    """Exit 2, not the 1 an uncaught error gives, which the watch took
    for outcomes that changed; the reason in the step summary, with
    QualCoder's commit."""
    tree, _ = _tree(tmp_path, dict(files, **{"manage_files.py": ""}))
    recorded = tmp_path / "expected.json"
    recorded.write_text(json.dumps({"files": {}}), encoding="utf-8")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert parity.main(["--qualcoder", str(tree), "--commit", "abc1234",
                        "--check", str(recorded)]) == 2
    text = summary.read_text(encoding="utf-8")
    assert "QualCoder's source at commit abc1234." in text
    assert reason in text
    assert "outcomes changed" not in text
    assert reason in capsys.readouterr().err


needs_bash = pytest.mark.skipif(
    os.name == "nt" or shutil.which("bash") is None,
    reason="the watch's step runs in bash on Ubuntu")


@needs_bash
@pytest.mark.parametrize("code, annotation", [
    (0, None),
    (1, "::notice title=QualCoder parity watch::QualCoder's newest code "
        "stores different text"),
    (2, "::warning title=QualCoder parity watch::The comparison with "
        "QualCoder's newest code could not run"),
], ids=["same", "changed", "could-not-run"])
def test_the_watch_tells_a_difference_from_no_comparison(code, annotation):
    """The watch's last step, run in bash as GitHub runs it, with the
    script's exit stood in for: a notice for a difference, a warning
    when no comparison was made, and green each time, since the run is
    red through the tests alone."""
    step = _steps("qualcoder-watch.yml", "qualcoder-watch")[
        "What QualCoder's newest code stores differently"].splitlines()
    start = next(i for i, row in enumerate(step) if row.strip() == "run: |")
    script = textwrap.dedent("\n".join(step[start + 1:]))
    assert "python scripts/qualcoder_parity.py" in script
    stand_ins = f"python() {{ return {code}; }}\ngit() {{ echo abc1234; }}\n"
    done = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c",
         stand_ins + script],
        capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    annotations = [row for row in done.stdout.splitlines()
                   if row.startswith("::")]
    assert annotations == ([] if annotation is None else annotations[:1])
    if annotation is not None:
        assert len(annotations) == 1
        assert annotations[0].startswith(annotation)
