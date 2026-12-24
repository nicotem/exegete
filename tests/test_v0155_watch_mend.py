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
moved, or a statement the script leaves out could change what the
function uses in a way the script reads (its docstring says which ways,
and which it does not read), the run stops before any of it runs, with
a message that names what changed and, where it can, where QualCoder's
package defines it now (LayoutChanged).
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
import string
import subprocess
import sys
import textwrap
import traceback
import types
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
     "QualCoder's package defines best_page in code_pages.py."),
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
     "QualCoder's package defines LATIN_PAGES in pages/latin.py."),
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
     "takes decode_text_with_best_encoding. QualCoder's package defines "
     "decode_text_with_best_encoding in io/decoding.py."),
    # The function gone from its file
    ({DECODING: "def decode_bytes(raw):\n    return ''\n"},
     DECODING, None,
     "text_decoding.py no longer defines decode_text_with_best_encoding. "
     "No module of QualCoder's package defines "
     "decode_text_with_best_encoding."),
    # The class gone, its method in another
    ({"manage_files.py": '''\
         class DialogFiles:
             def convert_odt_to_text(self, import_file):
                 return ""
         '''},
     "manage_files.py", "DialogManageFiles",
     "manage_files.py no longer defines the class DialogManageFiles, from "
     "which this script takes convert_odt_to_text. QualCoder's package "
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
     "text_decoding.py may change PAGES at line 2, in a statement this "
     "script does not run (PAGES.append('cp1250')), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    # Review round 1: a helper defined only inside a block at the top,
    # which was reported as defined nowhere
    ({DECODING: '''\
         import locale

         if hasattr(locale, "getencoding"):
             def _system_page():
                 return locale.getencoding()

         def decode_text_with_best_encoding(import_file):
             return _system_page()
         '''},
     DECODING, None,
     "decode_text_with_best_encoding in text_decoding.py uses _system_page, "
     "which text_decoding.py defines only inside the if block at line 3, "
     "which this script does not run."),
    # Review round 1: a static method, which was reported as one that uses
    # its first parameter
    ({"manage_files.py": '''\
         class DialogManageFiles:
             @staticmethod
             def convert_odt_to_text(import_file):
                 return import_file
         '''},
     "manage_files.py", "DialogManageFiles",
     "convert_odt_to_text in manage_files.py, class DialogManageFiles, is "
     "now a static method, which this script runs as a method without its "
     "class, giving None for self."),
    # Review round 1: a value moved into a block of another module, which
    # was reported as defined nowhere
    ({DECODING: '''\
         def decode_text_with_best_encoding(import_file):
             return LATIN_PAGES[0]
         ''',
      "pages/latin.py": "import sys\n\nif sys.platform:\n"
                        "    LATIN_PAGES = ('cp1252',)\n"},
     DECODING, None,
     "decode_text_with_best_encoding in text_decoding.py uses LATIN_PAGES, "
     "which text_decoding.py does not define. QualCoder's package defines "
     "LATIN_PAGES in pages/latin.py."),
]


@pytest.mark.parametrize("files, name, cls, message", MOVED, ids=[
    "helper-imported", "helper-of-a-helper", "library", "file-gone",
    "function-gone", "class-gone", "method-uses-self", "value-changed",
    "helper-inside-a-block", "static-method", "moved-into-a-block"])
def test_code_that_moved_is_named(tmp_path, files, name, cls, message):
    """Where QualCoder's code is no longer where, or as, the script takes
    it: a plain message, before any of it runs."""
    _, src = _tree(tmp_path, files)
    asked = "convert_odt_to_text" if cls else DECODE
    with pytest.raises(parity.LayoutChanged) as caught:
        parity._load(src / name, [asked], {}, cls=cls)
    assert message in str(caught.value)


def _imported(path):
    """The names of QualCoder's file `path` as QualCoder's own import
    gives them: the whole file run as a module of its package."""
    names = {"__name__": f"qualcoder.{path.stem}", "__file__": str(path)}
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"),
         names)
    return names


# Review round 1, the major: statements at the top of QualCoder's file
# that the script does not run, and that change what the function uses
# without naming it, or that bind a name. The old script let each of them
# through: the function ran with the value as first written, and the
# comparison read the file as QualCoder 4.0 did.
UNRUN = [
    # The review's measured case: a list filled by one call to a helper
    ("list-filled-by-a-helper", DECODING, DECODE, '''\
         DOS_PAGES = []


         def _add_pages(*pages):
             DOS_PAGES.extend(pages)


         _add_pages("cp437", "cp775", "cp850", "cp852", "cp857", "cp858")


         def decode_text_with_best_encoding(import_file):
             return len(DOS_PAGES)
         ''', 6,
     "text_decoding.py calls _add_pages at line 8, in a statement this "
     "script does not run (_add_pages('cp437', 'cp775', 'cp850', 'cp852', "
     "'cp857', 'cp858')), so decode_text_with_best_encoding could work "
     "differently here than in QualCoder."),
    # The review's second case: a table of languages filled by calls
    ("table-filled-by-calls", DECODING, DECODE, '''\
         LANGUAGE_PAGES = {}


         def _pages_for(page, *languages):
             for language in languages:
                 LANGUAGE_PAGES[language] = page


         _pages_for("cp1252", "English", "French")
         _pages_for("cp1250", "Polish", "Czech")


         def decode_text_with_best_encoding(import_file):
             return LANGUAGE_PAGES.get("Polish", "cp1252")
         ''', "cp1250",
     "text_decoding.py calls _pages_for at line 9, in a statement this "
     "script does not run (_pages_for('cp1252', 'English', 'French')), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    # An assignment, which the old script let through unchecked
    ("assignment-calls-a-helper", DECODING, DECODE, '''\
         PAGES = ["cp1252"]


         def _also(page):
             PAGES.append(page)


         _ = _also("cp1250")


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''', "cp1250",
     "text_decoding.py calls _also at line 8, in a statement this script "
     "does not run (_also('cp1250')), so decode_text_with_best_encoding "
     "could work differently here than in QualCoder."),
    ("assignment-changes-a-value", DECODING, DECODE, '''\
         PAGES = ["cp1252"]
         _ = PAGES.extend(["cp1250"])


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''', "cp1250",
     "text_decoding.py may change PAGES at line 2, in a statement this "
     "script does not run (PAGES.extend(['cp1250'])), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    ("decorator-registers", DECODING, DECODE, '''\
         PAGES = {}


         def _register(language):
             def add(function):
                 PAGES[language] = function()
                 return function
             return add


         @_register("Polish")
         def _polish():
             return "cp1250"


         def decode_text_with_best_encoding(import_file):
             return PAGES.get("Polish", "cp1252")
         ''', "cp1250",
     "text_decoding.py calls _register at line 11, in a statement this "
     "script does not run (_register('Polish')), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    ("class-body-calls-a-helper", DECODING, DECODE, '''\
         PAGES = ["cp1252"]


         def _also(page):
             PAGES.append(page)


         class _Setup:
             _also("cp1250")


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''', "cp1250",
     "text_decoding.py calls _also at line 9, in a statement this script "
     "does not run (_also('cp1250')), so decode_text_with_best_encoding "
     "could work differently here than in QualCoder."),
    ("except-block-sets-a-value", DECODING, DECODE, '''\
         SHARE = 0.9

         try:
             import exegete_absent_library
         except ImportError:
             SHARE = 0.5


         def decode_text_with_best_encoding(import_file):
             return SHARE
         ''', 0.5,
     "text_decoding.py may change SHARE at line 3, in a statement this "
     "script does not run (try:), so decode_text_with_best_encoding could "
     "work differently here than in QualCoder."),
    ("try-imports-a-value", DECODING, DECODE, '''\
         from json import dumps as encode

         try:
             from pickle import dumps as encode
         except ImportError:
             pass


         def decode_text_with_best_encoding(import_file):
             return encode([import_file])[:1]
         ''', b"\x80",
     "text_decoding.py may change encode at line 3, in a statement this "
     "script does not run (try:), so decode_text_with_best_encoding could "
     "work differently here than in QualCoder."),
    # An import of every name of a module that is not QualCoder's, whose
    # names the script cannot know without importing it
    ("import-of-every-name", DECODING, DECODE, '''\
         digits = "0123"

         from string import *


         def decode_text_with_best_encoding(import_file):
             return digits
         ''', "0123456789",
     "text_decoding.py may change any name at line 3, in a statement this "
     "script does not run (from string import *), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    # A class body that sets a value of a library the function uses
    ("class-body-sets-a-library-value", DECODING, DECODE, '''\
         import string


         class _Setup:
             string.digits = "01"


         def decode_text_with_best_encoding(import_file):
             return string.digits
         ''', "01",
     "text_decoding.py may change string at line 5, in a statement this "
     "script does not run (string.digits = '01'), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    # html_parser.py, which the old script ran whole before v0.15.5
    ("html-parser", "html_parser.py", "html_to_text", '''\
         ENTITIES = {}


         def _add(name, text):
             ENTITIES[name] = text


         _add("nbsp", " ")


         def html_to_text(html):
             for name, text in ENTITIES.items():
                 html = html.replace(f"&{name};", text)
             return html
         ''', "a b",
     "html_parser.py calls _add at line 8, in a statement this script does "
     "not run (_add('nbsp', ' ')), so html_to_text could work differently "
     "here than in QualCoder."),
]


@pytest.mark.parametrize(
    "name, function, text, imported, message",
    [case[1:] for case in UNRUN], ids=[case[0] for case in UNRUN])
def test_a_statement_not_run_that_could_change_a_value_stops_the_run(
        tmp_path, monkeypatch, name, function, text, imported, message):
    """A statement at the top of QualCoder's file that the script does
    not run, and that changes what the function uses as QualCoder imports
    the file: QualCoder's import (the whole file run) reads otherwise
    than the function as the script would load it, and the run stops
    with a message naming the line, not with a reading as QualCoder 4.0's.
    Before review round 1 every case loaded without a stop but the
    `except` block, which names the value it sets."""
    # the class body's case sets string.digits: put back after the test
    monkeypatch.setattr(string, "digits", string.digits)
    _, src = _tree(tmp_path, {name: text})
    argument = "a&nbsp;b" if function == "html_to_text" else "x"
    assert _imported(src / name)[function](argument) == imported
    with pytest.raises(parity.LayoutChanged) as caught:
        parity._load(src / name, [function], {})
    assert str(caught.value) == message


# Review round 2, the major: statements at the top of QualCoder's file
# that the script does not run, and that run code defined at the file's
# top without a call written with parentheses: a decorator, a method or a
# lambda handed to a call, a class made by a base or a metaclass defined
# there.
# Each adds the code page "cp1250" to the list the function reads; the
# script before review round 2 loaded each without a stop, and the
# function read "cp1252", the list as first written.
OWN_CODE = [
    ("decorator-calls-a-helper", '''\
         PAGES = ["cp1252"]


         def _also(function):
             PAGES.append(function())
             return function


         @_also
         def _polish():
             return "cp1250"


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py calls _also at line 9, in a statement this script "
     "does not run (@_also), so decode_text_with_best_encoding could work "
     "differently here than in QualCoder."),
    ("decorator-is-a-method-of-the-value", '''\
         class _Pages(list):
             def register(self, function):
                 self.append(function())
                 return function


         PAGES = _Pages(["cp1252"])


         @PAGES.register
         def _polish():
             return "cp1250"


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py may change PAGES at line 10, in a statement this "
     "script does not run (@PAGES.register), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    ("decorator-of-a-method", '''\
         PAGES = ["cp1252"]


         def _also(function):
             PAGES.append(function(None))
             return function


         class _Pages:
             @_also
             def polish(self):
                 return "cp1250"


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py calls _also at line 10, in a statement this script "
     "does not run (@_also), so decode_text_with_best_encoding could work "
     "differently here than in QualCoder."),
    ("decorator-of-a-class", '''\
         PAGES = ["cp1252"]


         def _also(cls):
             PAGES.append(cls.page)
             return cls


         @_also
         class _Polish:
             page = "cp1250"


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py calls _also at line 9, in a statement this script "
     "does not run (@_also), so decode_text_with_best_encoding could work "
     "differently here than in QualCoder."),
    ("builtin-handed-a-method", '''\
         PAGES = ["cp1252"]
         _ = list(map(PAGES.append, ["cp1250"]))


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py passes PAGES.append to a call at line 2, in a "
     "statement this script does not run (map(PAGES.append, ['cp1250'])), "
     "so decode_text_with_best_encoding could work differently here than "
     "in QualCoder."),
    ("builtin-handed-a-lambda", '''\
         PAGES = ["cp1252"]
         _ = list(map(lambda page: PAGES.append(page), ["cp1250"]))


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py passes a lambda to a call at line 2, in a statement "
     "this script does not run (map(lambda page: PAGES.append(page), "
     "['cp1250'])), so decode_text_with_best_encoding could work "
     "differently here than in QualCoder."),
    ("class-on-a-base-of-the-file", '''\
         PAGES = ["cp1252"]


         class _Pages:
             def __init_subclass__(cls):
                 PAGES.append(cls.page)


         class _Polish(_Pages):
             page = "cp1250"


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py builds the class _Polish on _Pages at line 9, in a "
     "statement this script does not run (class _Polish(_Pages):), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    ("class-with-a-metaclass-of-the-file", '''\
         PAGES = ["cp1252"]


         class _Registered(type):
             def __init__(cls, name, bases, body):
                 super().__init__(name, bases, body)
                 PAGES.append(body["page"])


         class _Polish(metaclass=_Registered):
             page = "cp1250"


         def decode_text_with_best_encoding(import_file):
             return PAGES[-1]
         ''',
     "text_decoding.py builds the class _Polish with _Registered at line "
     "10, in a statement this script does not run (class "
     "_Polish(metaclass=_Registered):), so decode_text_with_best_encoding "
     "could work differently here than in QualCoder."),
]


@pytest.mark.parametrize("text, message", [case[1:] for case in OWN_CODE],
                         ids=[case[0] for case in OWN_CODE])
def test_a_statement_not_run_that_runs_code_defined_at_the_top_stops_the_run(
        tmp_path, text, message):
    """A statement at the top of QualCoder's file that the script does
    not run, and that runs code defined at the file's top (a function or
    class bound directly there, or a method of a value bound there) as
    QualCoder imports the file with no call written with parentheses:
    QualCoder's import reads "cp1250", and the run stops with a message
    naming the line, not with the reading of the list as first written."""
    _, src = _tree(tmp_path, {DECODING: text})
    assert _imported(src / DECODING)[DECODE]("x") == "cp1250"
    with pytest.raises(parity.LayoutChanged) as caught:
        parity._load(src / DECODING, [DECODE], {})
    assert str(caught.value) == message


def test_a_value_read_from_beside_the_file_reads_as_in_qualcoder(
        tmp_path, monkeypatch):
    """QualCoder's file reads a value from a file beside it, by its own
    path, as manage_files.py's `Path(__file__)` does: the script gives
    the file's path as `__file__`, whole, so the function reads what
    QualCoder's import reads, from any folder. Before review round 2 the
    run ended with a NameError (row 11)."""
    _, src = _tree(tmp_path, {DECODING: '''\
        from pathlib import Path


        def decode_text_with_best_encoding(import_file):
            return PAGES[-1]


        PAGES = (Path(__file__).parent / "pages.txt").read_text(
            encoding="utf-8").split()
        ''', "pages.txt": "cp1252 cp1250\n"})
    assert _imported(src / DECODING)[DECODE]("x") == "cp1250"
    monkeypatch.chdir(src.parent)
    ns = parity._load(Path(src.name) / DECODING, [DECODE], {})
    assert ns[DECODE]("x") == "cp1250"
    monkeypatch.chdir(tmp_path)
    assert Path(ns["__file__"]).is_absolute()
    assert Path(ns["__file__"]).read_text(encoding="utf-8") == (
        src / DECODING).read_text(encoding="utf-8")


# Statements of the kinds QualCoder's files hold at their top that do
# nothing to what the function uses: a docstring, imports, a block for
# type checkers, the optional import of vlc (manage_files.py 78-84 and
# helpers.py 63-66 in QualCoder's newest code), a logger, a path, values
# made from one the function uses by a builtin and by a literal's
# method, a class on a library's class with a method made static by a
# decorator without parentheses (manage_files.py's), a function the
# script does not take, a decorator from the standard library, and a
# block that runs only when the file is run as a program.
HARMLESS = '''\
    """A module of QualCoder's, in the form of its files."""
    from __future__ import annotations

    from functools import lru_cache
    from html.parser import HTMLParser
    import logging
    from pathlib import Path
    import sys
    from typing import TYPE_CHECKING

    if TYPE_CHECKING:
        from collections.abc import Sequence

    vlc = None
    try:
        import vlc
    except Exception as e:
        import logging as _logging
        _logging.getLogger(__name__).debug(f"vlc is not available: {e}")

    logger = logging.getLogger(__name__)
    path = Path(__file__).resolve().parent
    PAGES = ("cp1252", "cp1250")
    KNOWN = frozenset(PAGES)
    LISTED = ", ".join(PAGES)


    class _Tags(HTMLParser):
        """A class this script does not take."""
        kinds = frozenset({"p", "div"})

        def handle_starttag(self, tag, attrs, seen=None):
            pass

        @staticmethod
        def _page(index):
            return index


    @lru_cache(maxsize=1)
    def _first(pages: Sequence[str] = ("cp437",)) -> str:
        return pages[0]


    @lru_cache(maxsize=4)
    def _page(index):
        return PAGES[index]


    def decode_text_with_best_encoding(import_file):
        return _page(len(str(import_file)) % 2)


    if __name__ == "__main__":
        print(decode_text_with_best_encoding(sys.argv[1]))
    '''


def test_statements_that_change_nothing_it_uses_do_not_stop_the_run(
        tmp_path):
    """The other side of the major: what QualCoder's files hold at their
    top today does not stop the run, and the function reads as
    QualCoder's import of the whole file does. A block that runs only
    when the file is run as a program, which calls the function, stopped
    the run before review round 1 (row 5)."""
    _, src = _tree(tmp_path, {DECODING: HARMLESS})
    ns = parity._load(src / DECODING, [DECODE], parity._ns())
    imported = _imported(src / DECODING)
    for document in ("ab", "abc"):
        assert ns[DECODE](document) == imported[DECODE](document)
    assert ns[DECODE]("abc") == "cp1250"
    assert not {"_Tags", "_first", "vlc", "path", "KNOWN",
                "LISTED"} & set(ns)


@pytest.mark.parametrize("pages, message", [
    ('PAGES = ["cp1250"]\n',
     "text_decoding.py may change PAGES at line 3, in a statement this "
     "script does not run (from .pages import *), so "
     "decode_text_with_best_encoding could work differently here than in "
     "QualCoder."),
    ('TAGS = ["p"]\n_PAGES = ["cp1250"]\n', None),
], ids=["binds-a-value-it-uses", "binds-none-of-them"])
def test_an_import_of_every_name_of_a_qualcoder_module(tmp_path, pages,
                                                       message):
    """`from .html_parser import *`, as QualCoder's manage_files.py has
    it: the script reads the names the module's file binds, those that
    do not start with an underscore, and stops only when one of them is
    a value the function takes from its own file (review round 1)."""
    _, src = _tree(tmp_path, {DECODING: '''\
        PAGES = ["cp1252"]

        from .pages import *


        def decode_text_with_best_encoding(import_file):
            return PAGES[-1]
        ''', "pages.py": pages})
    if message is None:
        ns = parity._load(src / DECODING, [DECODE], {})
        assert ns[DECODE]("x") == "cp1252"
        return
    with pytest.raises(parity.LayoutChanged) as caught:
        parity._load(src / DECODING, [DECODE], {})
    assert str(caught.value) == message


@pytest.mark.parametrize("files, message", [
    ({DECODING: '''\
         def from_bytes(raw):
             return [raw.decode("cp1250")]


         def decode_text_with_best_encoding(import_file):
             return from_bytes(b"\\xb3")[0]
         '''},
     "decode_text_with_best_encoding in text_decoding.py uses from_bytes, "
     "which text_decoding.py defines itself at line 1, while this script "
     "gives from_bytes by hand."),
    ({DECODING: '''\
         from .detection import from_bytes


         def decode_text_with_best_encoding(import_file):
             return from_bytes(import_file)
         ''',
      "detection.py": "def from_bytes(raw):\n    return []\n"},
     "decode_text_with_best_encoding in text_decoding.py uses from_bytes, "
     "which text_decoding.py imports from QualCoder's package at line 1, "
     "while this script gives from_bytes by hand."),
], ids=["defined-in-the-file", "imported-from-qualcoder"])
def test_the_files_own_version_of_a_name_given_by_hand_stops_the_run(
        tmp_path, files, message):
    """Review round 1, row 4: the names the script gives by hand
    (charset-normalizer's from_bytes here) were set aside before the file
    was read, so the file's own version of one was never run, without a
    stop."""
    from charset_normalizer import from_bytes
    _, src = _tree(tmp_path, files)
    with pytest.raises(parity.LayoutChanged) as caught:
        parity._load(src / DECODING, [DECODE], {"from_bytes": from_bytes})
    assert str(caught.value) == message


@pytest.mark.parametrize("files, name, function, package, message", [
    # The EPUB reader's import of html_to_text (helpers.py 397 in
    # QualCoder's newest code), from a module it has moved to
    ({"helpers.py": '''\
         def extract_epub_fulltext(filepath):
             from .text_utils import html_to_text
             return html_to_text(filepath)
         ''',
      "text_utils.py": "def html_to_text(html):\n    return html\n"},
     "helpers.py", "extract_epub_fulltext", "qualcoder",
     "extract_epub_fulltext in helpers.py imports qualcoder.text_utils at "
     "line 2 (from .text_utils import html_to_text), for which this script "
     "has no stand-in. QualCoder's package defines html_to_text in "
     "text_utils.py."),
    ({"helpers.py": '''\
         def extract_epub_fulltext(filepath):
             from .html_parser import html_to_text, strip_tags
             return strip_tags(html_to_text(filepath))
         ''',
      "html_parser.py": "def strip_tags(html):\n    return html\n"},
     "helpers.py", "extract_epub_fulltext", "qualcoder",
     "extract_epub_fulltext in helpers.py imports strip_tags from "
     "qualcoder.html_parser at line 2 (from .html_parser import "
     "html_to_text, strip_tags), which this script's stand-in does not "
     "give. QualCoder's package defines strip_tags in html_parser.py."),
    ({DECODING: '''\
         def decode_text_with_best_encoding(import_file):
             from .code_pages import best_page
             return best_page(import_file)
         ''',
      "code_pages.py": "def best_page(import_file):\n    return ''\n"},
     DECODING, DECODE, None,
     "decode_text_with_best_encoding in text_decoding.py imports from "
     "QualCoder's package at line 2 (from .code_pages import best_page), "
     "which this script cannot give it: it runs the code outside "
     "QualCoder's package. QualCoder's package defines best_page in "
     "code_pages.py."),
    ({DECODING: '''\
         def decode_text_with_best_encoding(import_file):
             import exegete_absent_library
             return exegete_absent_library.decode(import_file)
         '''},
     DECODING, DECODE, None,
     "decode_text_with_best_encoding in text_decoding.py imports "
     "exegete_absent_library at line 2 (import exegete_absent_library), "
     "which is not installed here."),
], ids=["module-moved", "name-not-in-the-stand-in",
        "relative-outside-the-package", "library-not-installed"])
def test_an_import_of_a_module_neither_supplied_nor_installed_stops_the_run(
        tmp_path, monkeypatch, files, name, function, package, message):
    """Review round 1, row 6: an import inside a function the script
    takes was not checked before the function ran. The EPUB reader's
    import from a moved module failed as it ran, and the comparison
    recorded ModuleNotFoundError for blocks.epub as a new difference in
    QualCoder's code; a relative import in the decoding function failed
    without naming the module or the line. With the stand-ins for
    QualCoder's package that `QualCoder.__init__` sets. The run stops on
    a module of QualCoder's with no stand-in, a name the stand-in does
    not give, a relative import outside the package and a library not
    installed; whether an installed library, or Python's own, holds the
    module or the name imported is not checked (review round 3)."""
    _, src = _tree(tmp_path, files)
    stand_in = types.ModuleType("qualcoder")
    stand_in.__path__ = []
    parser = types.ModuleType("qualcoder.html_parser")
    parser.html_to_text = str
    monkeypatch.setitem(sys.modules, "qualcoder", stand_in)
    monkeypatch.setitem(sys.modules, "qualcoder.html_parser", parser)
    ns = ({"__package__": package, "__name__": f"{package}.{name[:-3]}"}
          if package else {})
    with pytest.raises(parity.LayoutChanged) as caught:
        parity._load(src / name, [function], ns)
    assert str(caught.value) == message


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
