# SPDX-License-Identifier: LGPL-3.0-or-later
"""Database interface for Qualcoder .qda files."""

import ast
import bisect
import errno
import locale
import math
import ntpath
import os
import sqlite3
import stat
import sys
import threading
from pathlib import Path
from typing import (Optional, List, Dict, Any, Callable, Iterator,
                    NamedTuple, Sequence, Tuple, Union)
import json
import re
import time
import random
import getpass
import logging
import hashlib
import unicodedata
import uuid
import shutil
from datetime import datetime
from contextlib import closing, contextmanager

from . import change_record, doc_readers, env_settings, names
from .file_kinds import (
    ProjectFileKindError,
    is_kind,
    kind_word,
    nonblocking_opener,
    odd_kind,
)
from .memo_privacy import (
    PERSONAL_NOTE_MARK,
    extract_ai_memo,
    merge_public_memo,
    neutralize_marker,
    rewrite_public_memo,
    split_public_private_memo,
)

logger = logging.getLogger(__name__)

# Configuration constants
DEFAULT_LIMIT = 50
MAX_LIMIT = 5000
# Schemas verified for reading AND writing: v14 (QualCoder 3.8.x) through
# v17 (QualCoder 4.0, released 2 October 2026, tag 4.0 at b95e021). The
# release writes v17 exactly as the 4.0-Beta and the August master commit
# 9bddf17 did (the QualCoder 4.0 format check of 6 October 2026); the line
# citations in this code stay at 9bddf17 (CONTRIBUTING.md) until they are
# re-read. The version string is INFORMATIONAL: the write
# gate and every version-dependent recipe key on capability probes (column
# and table existence, SchemaCapabilities below), exactly as upstream's own
# migration ladder does (master __main__.py:2296-2346). The one place the
# string still has teeth is the forward guard: a version newer than the
# verified ceiling refuses writes unless explicitly overridden, because
# probes prove the columns we know about, never the absence of a future
# semantic change.
SUPPORTED_DB_VERSIONS = ['v14', 'v15', 'v16', 'v17']
MAX_VERIFIED_SCHEMA = 17
# The QualCoder this server is verified against, as researchers are told it
# (the owner's ruling of 6 October 2026: the release, not a commit), and the
# commit of its tag, which the create-project oracle was made from.
VERIFIED_QUALCODER = "QualCoder 4.0"
VERIFIED_QUALCODER_COMMIT = "b95e021"
# QualCoder's form for the schema value, matched whole: `v` and one to
# four of the digits 0 to 9 (not `\d`, which takes any script's
# digits), read the same way by the log, the answers and the write gate.
_VERSION_IN_FORM_RE = re.compile(r"v([0-9]{1,4})")
# Environment override for the forward guard (v18+/unparseable versions);
# the earlier spelling is read too, until v1.0 (env_settings).
ALLOW_UNKNOWN_SCHEMA_ENV = names.SETTINGS["allow_unknown_schema"][0]


class SchemaCapabilities:
    """What this database can do, derived from column/table EXISTENCE.

    Probed once per connection (one sqlite_master scan plus PRAGMA
    table_info per probed table). All QualCoder migrations v14 to v17 are
    purely additive, so existence is a sound and stable discriminator
    (master __main__.py:2296-2346). Marks in comments are informational;
    behaviour keys on the individual booleans, never on the version string.
    """

    def __init__(self, has_coder_names=False, has_av_bookmarks=False,
                 has_avbookmarktextpos=False, has_supercid=False,
                 has_graph_labels=False, has_gr_memo_item=False,
                 has_coder_visibility=False, tables=frozenset(),
                 visibility_incomplete=False):
        self.has_coder_names = has_coder_names          # v14 floor
        self.has_av_bookmarks = has_av_bookmarks        # v15 (informational)
        self.has_avbookmarktextpos = has_avbookmarktextpos  # v15 repair
        self.has_supercid = has_supercid                # v16 SUB-CODES switch
        self.has_graph_labels = has_graph_labels        # v17 (informational)
        self.has_gr_memo_item = has_gr_memo_item        # v17 (informational)
        # Per-coder visibility (P1-3): coder_names.visibility column AND
        # ALL FOUR *_visible views (VISIBILITY_VIEWS below), created
        # together in the project database on 4.0 project open
        # (app.py:1499-1562 at pin 9bddf17), so the setting travels with
        # the project. Every partial state probes False, including the
        # one this used to accept: the column plus SOME of the views.
        # That partial state is what made the capability a lie, because
        # a read whose view is missing has no filtered source to use
        # (fix round 4, the hidden-coder class at its root).
        self.has_coder_visibility = has_coder_visibility
        # The column WITHOUT the whole view set, down to and including
        # no views at all: the project DECLARES that it can hide coders
        # and this server cannot reproduce what QualCoder shows. Not the
        # same as a pre-4.0 project, which declares nothing by not
        # having the column, so it must not be treated as one:
        # `update_coder_names` adds the column and creates the four
        # views in one routine that runs on every project open at 3.8.2
        # and at master alike (app.py:1448-1569, __main__.py:2422 at
        # 9bddf17), so anything short of the four is a project someone
        # has taken views out of, which is the hostile-collaborator case
        # the threat model names. This used to require at least ONE
        # surviving view, which meant ZERO views probed as no capability
        # and every path opened: an attacker got MORE access by removing
        # MORE (fix round 5). Visibility-sensitive reads fail closed on
        # it (see _visible_source); nothing else about the project is
        # refused.
        self.visibility_incomplete = visibility_incomplete
        self.tables = frozenset(tables)                 # for guarded cleanups

    def table_exists(self, name: str) -> bool:
        return name in self.tables

    def visibility_declared(self) -> bool:
        """Whether this project says a coder can be hidden in it.

        True for a complete 4.0 visibility set AND for a damaged one.
        The ONE predicate every "does visibility apply here?" decision
        asks, so no consumer has to work the answer out from the objects
        again (fix round 4): the difference between the two true cases
        is decided once, in `_visible_source`, and nowhere else.
        """
        return self.has_coder_visibility or self.visibility_incomplete

    def to_dict(self) -> Dict[str, bool]:
        return {
            "has_coder_names": self.has_coder_names,
            "has_av_bookmarks": self.has_av_bookmarks,
            "has_avbookmarktextpos": self.has_avbookmarktextpos,
            "has_supercid": self.has_supercid,
            "has_graph_labels": self.has_graph_labels,
            "has_gr_memo_item": self.has_gr_memo_item,
            "has_coder_visibility": self.has_coder_visibility,
        }

# Columns this server reads or writes that older QualCoder schemas lack.
# If any are missing, the project must first be opened once in QualCoder 3.8
# or newer, which adds both columns and commits as it opens (3.8.2's
# `__main__.py` 2765 to 2772 and 2812 to 2822; 4.0's, tag `4.0`, 2530 to
# 2531 and 2577 to 2578): no save is needed, and Exegete does not migrate.
# code_text.important: added in schema v3; project.codername: added in v5
# and selected unconditionally by get_project_info.
REQUIRED_COLUMNS = {
    "code_text": ["important"],
    "project": ["codername"],
}

# The four coder-visibility views QualCoder 4.0 creates in ONE transaction
# when it opens a project (app.py:1518-1561 at 9bddf17). The capability
# requires the WHOLE set, not a representative member of it: with only
# some present, the reads whose view is missing have no filtered source,
# and a server that still believes it is filtering publishes hidden
# coders' work and their names while saying it does not. This constant is
# the single place that decides what "the project can hide a coder" means.
VISIBILITY_VIEWS = frozenset({
    "code_text_visible", "code_image_visible",
    "code_av_visible", "annotation_visible",
})

# QualCoder's code colour palette: 120 upper-case #RRGGBB strings, laid out
# as 12 rows of 10 (color_selector.py:52-65 at master 9bddf17; byte-identical
# at 3.8.2, color_selector.py:53-66). New codes get a random pick from this
# palette, exactly like codes created in the QualCoder GUI, and colours the
# AI supplies are snapped onto it (snap_to_palette below).
QUALCODER_COLORS = [
    "#F5F6CE", "#F2F5A9", "#F4FA58", "#F7FE2E", "#DDE600", "#F8ECE0", "#F6E3CE", "#F5D0A9", "#F7BE81", "#FAAC58",
    "#F5ECCE", "#F3E2A9", "#F5DA81", "#F7D358", "#FACC2E", "#FFE2CC", "#FFC599", "#FFA866", "#FF8B33", "#FF6F00",
    "#F8E6E0", "#F6D8CE", "#F5BCA9", "#F79F81", "#FA8258", "#FADCCC", "#F5B999", "#F09666", "#EB7333", "#E65100",
    "#F8E0E0", "#F6CECE", "#F5A9A9", "#F78181", "#FA5858", "#F0D1D1", "#E2A4A4", "#D37676", "#C54949", "#B71C1C",
    "#F2D6CE", "#E5AE9D", "#D8866D", "#CB5E3C", "#BF360C", "#E7CEDB", "#CF9EB8", "#B76E95", "#9F3E72", "#880E4F",
    "#F8E0E6", "#F6CED8", "#F5A9BC", "#F7819F", "#FA5882", "#F8E0F7", "#F6CEF5", "#F5A9F2", "#F781F3", "#FA58F4",
    "#D1DED2", "#A3BEA5", "#769E78", "#487E4B", "#1B5E20", "#DEE9E4", "#BED3C9", "#9EBDAE", "#7EA793", "#5E9179",
    "#CEF6E3", "#A9F5D0", "#81F7BE", "#58FAAC", "#00FF7F", "#E0F8E0", "#CEF6CE", "#A9F5A9", "#81F781", "#58FA58",
    "#D0F5A9", "#BEF781", "#ACFA58", "#9AFE2E", "#80FF00", "#CEF6F5", "#A9F5F2", "#81F7F3", "#58FAF4", "#00F0F0",
    "#E4D3F5", "#CAA8EB", "#B07CE1", "#9651D7", "#7D26CD", "#ECE0F8", "#E3CEF6", "#D0A9F5", "#BE81F7", "#AC58FA",
    "#DADAF5", "#B5B5EC", "#9090E3", "#6B6BDA", "#4646D1", "#CEE3F6", "#A9D0F5", "#81BEF7", "#3498DB", "#5882FA",
    "#CEDAEC", "#9EB5D9", "#6D91C6", "#3D6CB3", "#0D47A1", "#E8E8E8", "#D8D8D8", "#C8C8C8", "#B8B8B8", "#A8A8A8",
]

# Strict #RRGGBB: '#zzzzzz' passed an older prefix/length check but renders
# black or undefined in QualCoder's QColor and luminance arithmetic.
HEX_COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}")


def validate_color(color: Any) -> str:
    """Return color unchanged when it is a strict #RRGGBB string, else raise.

    Deliberate deviation from QualCoder 4.0's MCP server, which silently
    replaces an invalid colour with a random palette member
    (ai_mcp_server.py:3336-3344 at 9bddf17): a refused argument is more
    honest than a silent random pick (D5 section 3.1).
    """
    if not isinstance(color, str) or not HEX_COLOR_RE.fullmatch(color):
        raise ValueError(f"color must be hex format #RRGGBB, got {color}")
    return color


def snap_to_palette(color: str) -> str:
    """Nearest QualCoder palette colour, by QualCoder's own rule.

    A close port of QualCoder's own color_matcher
    (color_selector.py:144-162 at master 9bddf17; identical body at 3.8.2,
    color_selector.py:145-163): the same arithmetic and the same scan,
    with the input upper-cased and the length guard dropped (below).
    NOTICE lists it. color_matcher is the function QualCoder 4.0's own MCP
    server applies to every colour a model supplies on create
    (ai_mcp_server.py:3336-3344) and QualCoder applies on REFI-QDA import
    (refi.py:236-241). The arithmetic is kept exactly: distance is the
    MEAN ABSOLUTE RGB difference (|dr| + |dg| + |db|) / 3, the palette is
    scanned in order with a strict less-than, so on a tie the lowest
    palette index wins, and the result is the palette string, therefore
    upper case whatever the case of the input. A palette member maps to
    itself. The metric ignores saturation, so a pure grey often lands on
    a pale hue rather than one of the five palette greys ('#FFFFFF' ->
    '#F8E0F7', '#000000' -> '#1B5E20'); that quirk is upstream's and is
    kept as parity, not improved.

    Precondition: color already passed validate_color. Upstream is not
    identical on a malformed value and the difference is deliberate:
    color_matcher opens with `if len(hex_color) != 7: return "#D8D8D8"`,
    so upstream substitutes light grey for 'red', '#FFF' or '#12345' and
    raises only for a 7-character value that is not hex ('#GGHHII').
    This port carries no length guard, which is the same
    refuse-rather-than-substitute stance as validate_color (D5 section
    3.1): it raises when a slice is not hex ('red', '#FFF') and snaps a
    short all-hex value as if it were a colour ('#12345' lands on
    '#1B5E20'). Every call site validates first, so neither outcome is
    reachable through a tool; tests/test_v012_palette_idempotent.py
    records the measured difference so this claim cannot drift.
    """
    color = color.upper()
    test_r = int(color[1:3], 16)
    test_g = int(color[3:5], 16)
    test_b = int(color[5:7], 16)
    best_color, best_diff = "#D8D8D8", 255.0
    for candidate in QUALCODER_COLORS:
        r = int(candidate[1:3], 16)
        g = int(candidate[3:5], 16)
        b = int(candidate[5:7], 16)
        diff = (abs(r - test_r) + abs(g - test_g) + abs(b - test_b)) / 3
        if diff < best_diff:
            best_color, best_diff = candidate, diff
    return best_color


def normalize_name(name: Any) -> str:
    """Collapse whitespace runs to one space and strip; '' for non-strings.

    QualCoder 4.0's own MCP server applies this to every code, category
    and case name it stores or compares (ai_mcp_server.py:1391, 1470,
    1832, 2284 at 9bddf17). str.split() treats every Unicode whitespace
    character as a separator, so tab and no-break-space runs collapse too.
    """
    if not isinstance(name, str):
        return ""
    return " ".join(name.split())


# A run of more than this many non-starters is put in canonical order
# before the fold's normalisation (fix round 1, the security gate's
# E3-S1): UAX #15's stream-safe bound, the pseudonymiser's LONG_RUN.
LONG_MARK_RUN = 30
_NFD_RUN_PATTERN: Optional["re.Pattern[str]"] = None


def _nfd_run_pattern() -> "re.Pattern[str]":
    """Runs of more than 30 characters whose canonical decomposition is
    all non-starters (combining class above 0), as one compiled pattern,
    built once per process on the first text that is not ASCII.

    The NFD counterpart of the pseudonymiser's `_ordered_runs` pattern,
    which reads NFKD and so counts compatibility characters (a halfwidth
    voiced mark) that are starters to NFC. Here a character is in a run
    only when NFD itself would sort it, so ordering the run in advance
    is exactly what NFC's own reordering does.
    """
    global _NFD_RUN_PATTERN
    pattern = _NFD_RUN_PATTERN
    if pattern is None:
        combining = unicodedata.combining
        decomposition = unicodedata.decomposition
        ranges: List[List[int]] = []
        for code_point in range(0x110000):
            char = chr(code_point)
            if combining(char):
                parts = unicodedata.normalize("NFD", char)
            else:
                mapping = decomposition(char)
                if not mapping or mapping.startswith("<"):
                    continue
                parts = unicodedata.normalize("NFD", char)
            if not all(combining(part) for part in parts):
                continue
            if ranges and ranges[-1][1] == code_point - 1:
                ranges[-1][1] = code_point
            else:
                ranges.append([code_point, code_point])
        cls = "".join(
            re.escape(chr(low)) if low == high
            else re.escape(chr(low)) + "-" + re.escape(chr(high))
            for low, high in ranges)
        pattern = _NFD_RUN_PATTERN = re.compile(
            f"[{cls}]{{{LONG_MARK_RUN + 1},}}")
    return pattern


def _order_run(match: "re.Match[str]") -> str:
    """One long run, decomposed and sorted by combining class, stably:
    what NFD's canonical reordering does to it."""
    parts = [part for char in match.group(0)
             for part in unicodedata.normalize("NFD", char)]
    parts.sort(key=unicodedata.combining)
    return "".join(parts)


def _ordered_mark_runs(text: str) -> str:
    """`text` with every run of more than 30 non-starters put in canonical
    order in advance, so NFC reads it in one pass (fix round 1, E3-S1).

    CPython's canonical reordering inside `unicodedata.normalize` is an
    insertion sort, quadratic in the length of a run of combining marks
    out of order: a crafted 64,000-character segment cost a search 3.5
    seconds, and the server answers nothing else while a search runs.
    Sorting such a run stably by combining class leaves NFD of the text,
    and so NFC, exactly as it was (a stable sort of a sequence whose
    contiguous block is already stably sorted gives the same result);
    only the cost changes. Ordinary text never has a run of more than a
    few marks and is returned as it stands.
    """
    if text.isascii():
        return text
    return _nfd_run_pattern().sub(_order_run, text)


def fold_text(text: str) -> str:
    """Text as the case-insensitive searches compare it (v0.14).

    Unicode NFC, then Python's case folding (Unicode's default case
    folding, which is not locale-aware: Turkish dotted and dotless i do
    not meet i and I, and "ß" meets "ss"), then NFC again, the fold
    `documents_name_key` applies to file names. Long runs of combining
    marks are put in canonical order first, so the cost is linear
    (`_ordered_mark_runs`); ASCII text is lowered directly, which is the
    same fold.
    """
    if text.isascii():
        return text.lower()
    return unicodedata.normalize(
        "NFC", unicodedata.normalize(
            "NFC", _ordered_mark_runs(text)).casefold())


def text_contains(haystack: Any, needle: Any) -> bool:
    """Whether `needle` occurs in `haystack`, letter case ignored by
    Unicode's default case folding (claims audit item 13).

    SQLite's LIKE, which search_coded_text, query_by_attribute's
    'contains' and search_memos used, folds only the 26 ASCII letters:
    "über" did not find "Über", "école" did not find "École". QualCoder's
    own searches use LIKE and share that limit (report_codes.py:1723,
    :1852 at 9bddf17); this is a named departure in the researcher's
    favour. `%` and `_` are ordinary characters here. A caller that
    tests many texts folds the needle once and uses `folded_contains`.
    """
    if not isinstance(haystack, str) or not isinstance(needle, str):
        return False
    return fold_text(needle) in fold_text(haystack)


def folded_contains(haystack: Any, folded_needle: str) -> bool:
    """Whether an already folded needle occurs in `haystack`, folded.

    Fix round 1 (E3-S1): the needle used to be folded again for every
    row, so a crafted 10,000-character query cost seconds per hundred
    rows; it is folded once by the caller now.
    """
    if not isinstance(haystack, str):
        return False
    return folded_needle in fold_text(haystack)


def _stored_text(value: Any, codec: str) -> Optional[str]:
    """A stored value as text: bytes decoded with replacement, so a note
    that is not valid in the database's encoding reads with U+FFFD in
    place of its damaged bytes rather than failing the whole query (fix
    round 1, E3-S2)."""
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode(codec, "replace")
    return value if isinstance(value, str) else str(value)


def _text_contains_function(holder: Dict[str, str]):
    """The `qc_text_contains(CAST(column AS BLOB), folded_needle)` SQL
    function for one connection. `holder["codec"]` is the database's text
    encoding, set once the connection is open. It runs in this process
    and changes nothing in the project file."""
    def qc_text_contains(stored: Any, folded_needle: Any) -> int:
        text = _stored_text(stored, holder.get("codec", "utf-8"))
        if text is None or not isinstance(folded_needle, str):
            return 0
        return 1 if folded_needle in fold_text(text) else 0
    return qc_text_contains


def finite_number(text: Any) -> Optional[float]:
    """The number an attribute value is, or None when it is not one.

    Python's `float()` after stripping, as QualCoder's own numeric check
    (cases.py:733-736, manage_files.py:1253-1258 at 9bddf17), with three
    exceptions, each a value `float()` accepts that SQLite's CAST, and so
    QualCoder's attribute report, reads as another number: underscores
    ("1_000" is 1000 to Python and 1 to SQLite), non-finite values ("nan",
    "inf", "Infinity", all 0 to SQLite) and digits outside ASCII (a
    full-width "５" is 5 to Python and 0 to SQLite). Used by set_attribute's
    check and by query_by_attribute's comparisons, so what one accepts the
    other compares (v0.14, claims audit item 11).

    One rule for a stored value and a probe (fix round 2): space of any
    kind around the number is stripped first, with Python's `str.strip()`,
    which is what QualCoder's windows do to a value typed in (cases.py:706,
    manage_files.py:1233 at 9bddf17) and what set_attribute stores. So
    "40" followed by a no-break space, which QualCoder's survey import can
    store as it stands, is 40 here, as it is to QualCoder's report; a
    leading no-break space, which the report reads as 0, is 40 here too,
    a departure in the direction of what was typed.
    """
    if not isinstance(text, str):
        return None
    t = text.strip()
    if not t or "_" in t or not t.isascii():
        return None
    try:
        value = float(t)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def name_key(name: Any) -> str:
    """Comparison key for the duplicate-name rule (owner ruling X2).

    Whitespace-normalised, then Unicode NFC, then casefold(): 'Coping'
    and 'coping' are the same name, so are 'Émotion' and 'émotion' and
    the NFD spelling of either. Broader than QualCoder 4.0's
    lower(name)=lower(?) (ai_mcp_server.py:1409-1412, 1501-1505,
    2293-2296), which folds ASCII letters only; the stricter direction
    is the safer one for a codebook (D5 section 3.2).
    """
    return nfc_ordered(normalize_name(name)).casefold()


def nfc_ordered(text: str) -> str:
    """NFC of `text`, with long runs of combining marks put in canonical
    order first (`_ordered_mark_runs`), so the cost is linear (fix round
    2, the security re-verification's name-resolution-quadratic): NFC of
    a crafted 64,000-character name cost 1.8 s, and a name is normalised
    for every row a lookup compares it with. The result is NFC of `text`
    exactly. Used by `name_key` and by the name comparisons in
    `_find_existing_by_name` and `_resolve_case_argument`."""
    return unicodedata.normalize("NFC", _ordered_mark_runs(text))


# QualCoder holds no database lock while a project is merely open (see
# the comment above QUALCODER_LOCK_FILENAME), so a busy database means a
# program is writing to it, and the message names no program as the
# only cause (v0.15.0).
DB_LOCKED_MESSAGE = (
    "The project database is busy: another program is writing to it "
    "(another conversation using Exegete, a sync or backup service, or "
    "QualCoder if you use it). Wait a moment and try again; if it goes "
    "on, close the project in the program that has it open."
)


# The server's marking of the tools the current tool set does not
# register (server._mark_unregistered), which the server installs here
# when it loads. A text in this module that names a tool goes through
# `_mark_unregistered`, so it is marked where it is written, as the
# server's own texts are (tests/test_v014_server_wide.py pins that every
# text a core tool can reach is). Before the server loads there is no
# tool set, and the text is left as it is.
_unregistered_marker: Callable[[str], str] = lambda text: text


def _mark_unregistered(text: str) -> str:
    """`text` with each tool the current tool set lacks marked."""
    return _unregistered_marker(text)


class CoderVisibilityUnreadable(RuntimeError):
    """`coder_names` did not answer on a project that has the capability.

    The read-side twin of the fail-closed posture `_row_is_visible`
    takes for writes, and for the same causes (schema drift, damage to
    the coder_names pages, a locked database). A caller whose ANSWER
    depends on who is hidden must refuse rather than treat everyone as
    visible: the permissive reading publishes a hidden coder's work.
    """


def coder_is_hidden(visibility: Optional[Dict[str, int]],
                    name: Optional[str]) -> bool:
    """Whether `name` is a coder this project hides.

    The ONE reading of a `coder_visibility_map()` result. The rule is
    the views' rule: a row of 0 hides; a name with no row is visible
    (app.py:1530-1540); a project with no capability hides nobody, which
    is what `None` means here.

    A predicate rather than ten copies of `visibility.get(n, 1) == 0`
    spelled out at the call sites. They agreed today, but the
    hidden-coder class recurred four times on exactly this pattern: a
    rule carried in the heads of the callers rather than written once
    beside the data it reads (fix round 4). An unreadable state is NOT
    represented here: callers that must tell "hidden" from "cannot
    tell" catch CoderVisibilityUnreadable, which is raised before a map
    exists to ask.
    """
    if visibility is None or name is None:
        return False
    return visibility.get(name, 1) == 0


class DatabaseLockedError(RuntimeError):
    """Raised when the SQLite database is locked by another process."""


class UnsupportedSchemaError(RuntimeError):
    """Raised when the project database schema is too old for this server."""


# Two refusals with one source of words each (v0.15.1): move_category's
# own, said again by the tool's check before any lock; and delete_code's
# own, for a caller of this module that passes no cascade (the tool
# always deletes the whole branch since cascade left it in 0.15.1).
CATEGORY_CYCLE_REFUSAL = (
    "That move would make the category its own ancestor (a cycle), which "
    "would cut it and its codes off from the code tree; refusing.")
SUBCODES_NEED_CASCADE = (
    "{count} sub-code(s) will also be deleted. Move the sub-codes first if "
    "they are needed, or call again with cascade=true to delete the whole "
    "branch and all its codings.")


# The safety sentence of every text that sends the researcher to copy a
# backup back by hand, which is the way while the database will not
# open and no tool can restore (v0.15.1, fix round 1): a backup put in
# the project's place would leave it without its recordings, which
# Exegete's backups leave out (MEDIA_FOLDERS), and a backup that holds
# the folders (an earlier version's, or QualCoder's) would replace the
# project's. Said of the backups made from 0.15.1 on, since one made by
# an earlier version holds the folders as they were then (fix round 2).
BACKUP_BY_HAND_KEEPS_MEDIA = (
    "To copy one back, copy everything in it except any audio or video "
    "folder into the project folder, leaving the project's own audio and "
    "video folders where they are: Exegete's backups made from 0.15.1 on "
    "leave those folders out, and one made earlier holds them as they "
    "were then, so a backup put in the project's place would leave the "
    "project without its recordings, or without those added since.")


# The plain refusal of a database whose project table has no row (v0.14,
# the create-project study's finding 7): not a usable QualCoder project.
NO_PROJECT_ROW_MESSAGE = (
    "This project's database has no project record (its project table is "
    "empty), so it is not a usable project, and neither Exegete nor "
    "QualCoder will open it. If it was left by a project creation that did not "
    "finish, it may be deleted by hand; otherwise restore it from a "
    "backup. " + BACKUP_BY_HAND_KEEPS_MEDIA)


# The way through for a project from a QualCoder older than 3.8, which
# Exegete cannot bring up to date (v0.15.0, DESIGN_lock_2.md, section 2).
# The refusals name QualCoder because the project's schema shows that
# QualCoder made it, and only QualCoder 3.8 or newer can bring it up to
# date; the route for a researcher without QualCoder comes with it, and so
# does its cost: QualCoder writes the coder name set in it into every
# project it opens (3.8.2 `__main__.py` 3028 to 3029 and 1250 to 1256; 4.0,
# tag `4.0`, `__main__.py` 2870 to 2871 and `app.py` 1607 to 1613).
# Whether a project can be written is worked out as it is selected, so
# the route ends by selecting it again (gate review, round 1). It names
# set_project_coder_name, so each refusal that gives it marks the name
# where the tool set lacks it (_mark_unregistered).
OLDER_QUALCODER_ROUTE = (
    "QualCoder 3.8 or newer, if you use it, brings such a project up to "
    "date the first time it opens it, with no need to save: open the "
    "project there once, close it, then select it again in Exegete. If "
    "you do not use QualCoder, someone who does and is allowed to see "
    "this project's data (whoever shared it with you, for example) can do "
    "this and send you the updated copy. As it opens a project, QualCoder "
    "writes the coder name set in it into the project, as its current "
    "coder and in its list of coders, so that person's name is added to "
    "your project unless they first set their coder name in QualCoder to "
    "yours (and back afterwards). Once you have the copy, "
    "set_project_coder_name can put your name in place of theirs while "
    "nothing is recorded under their name.")

# A way on that needs no QualCoder at all, after the route in both
# refusals of an older project (whole-branch review, round 1: the route
# above runs through someone's QualCoder, and the owner's rule is never
# to send the researcher to QualCoder as the only way through). It names
# the two tools, so that where the tool set lacks them (core) the refusal
# marks them, as it marks set_project_coder_name (round 2).
NO_QUALCODER_ROUTE = (
    "Without QualCoder at all, a new project made with create_project, the "
    "original documents brought in with import_documents, is a way on, "
    "without this project's coding.")


class DatabaseOpenError(ValueError):
    """A well-formed project location whose data.qda SQLite would not open.

    Raised by validate_qda_path for the non-locked OperationalError and
    the DatabaseError cases (a locked database is DatabaseLockedError).
    It lets callers tell "the database refused to open" (genuine
    corruption, or the hot journal a QualCoder 4.0 window leaves
    mid-write, which fails a read-only open exactly like corruption)
    apart from a plain wrong path. A ValueError subclass, so every
    existing handler keeps working unchanged (QA round 1, F3).
    """


def _sqlite_ro_uri(path: Union[str, Path]) -> str:
    """Build a valid read-only SQLite file: URI for the given path.

    ``f"file:{path}?mode=ro"`` is a POSIX-only shortcut: on Windows a path is
    ``C:\\Users\\...`` (backslashes + a drive colon), which is not a valid
    file: URI and makes sqlite3 fail to open the database. ``Path.as_uri()``
    produces a spec-compliant, percent-encoded URI from an absolute path
    (``file:///C:/Users/...`` on Windows, ``file:///Users/...`` on POSIX);
    the read-only query parameter is appended to that.
    """
    return f"{Path(path).resolve().as_uri()}?mode=ro"


def _sqlite_ro_immutable_uri(path: Union[str, Path]) -> str:
    """`_sqlite_ro_uri` with `immutable=1`: SQLite reads the main file as
    it stands, takes no lock and makes no side file beside it (no
    journal, no -wal, no -shm). Only for a database no program writes,
    a backup, and only once its side files have been checked
    (`unclean_backup_side_files`, `backup_database_is_link`): immutable
    would read the main file without a journal or WAL file that holds
    what was committed (v0.15.1, the form the earlier names' read used)."""
    return _sqlite_ro_uri(path) + "&immutable=1"


# SQLite's own words for a busy and a locked database (v0.15.4)
_SQLITE_LOCK_WORDS = ("database is locked", "database table is locked")


def sqlite_says(e: BaseException, codes: Tuple[int, ...],
                words: Tuple[str, ...]) -> bool:
    """Whether SQLite gave this error one of these primary result codes
    (v0.15.4): by its `sqlite_errorcode`, the extended code, whose low
    byte is the primary one, which every error SQLite raises carries from
    Python 3.11. An error with none, one Python's module makes itself (a
    text that is not UTF-8, whose message quotes it), counts only when
    its whole message is one of SQLite's `words` for those codes, never
    by a word inside it: the project's text can hold any word."""
    code = getattr(e, "sqlite_errorcode", None)
    if isinstance(code, int) and not isinstance(code, bool):
        return (code & 0xFF) in codes
    return str(e) in words


def _is_locked_error(e: sqlite3.Error) -> bool:
    """Whether a sqlite3 error says the database is busy or locked:
    SQLITE_BUSY or SQLITE_LOCKED, read from SQLite's own code
    (`sqlite_says`, v0.15.4)."""
    return sqlite_says(e, _SQLITE_BUSY_CODES, _SQLITE_LOCK_WORDS)


# ----------------------------------------------------------------------------
# QualCoder application-level lock protocol (project_in_use.lock)
#
# QualCoder holds NO SQLite lock while a project is merely open — its only
# concurrency control is a lock file with a 5-second heartbeat, considered
# stale after 30 seconds (QualCoder 3.8.2 __main__.py:131-171). SQLite-level
# lock detection therefore says nothing about whether QualCoder has the
# project open; writes into a live QualCoder session succeed at the SQLite
# level and are then silently corrupted by QualCoder's snapshot-based text
# editor or deleted by its open-time hygiene. Every MCP write must respect
# this lock file.
# ----------------------------------------------------------------------------

QUALCODER_LOCK_FILENAME = "project_in_use.lock"
QUALCODER_LOCK_TIMEOUT = 30.0  # seconds; QualCoder __main__.py:131 — do not change
LOCK_READ_MAX_BYTES = 4096  # a real lock is two short lines; cap the read
# Exegete refreshes its own lock file this often while it holds it, as
# QualCoder 3.8.2's heartbeat does (__main__.py:133), so that a write of
# any length is never read as a lock file left behind (v0.15.1)
LOCK_REFRESH_SECONDS = 5.0
# No wait, join or mutex of that refresh lasts longer than this
LOCK_WAIT_LIMIT_SECONDS = 10.0
# The lock state of a lock file that is not a regular file (v0.15.1): a
# named pipe, a socket, a device or a folder at its name, never opened
# for reading. Every write to the database is refused while it is
# there; reads go on, and so do Exegete's writes to its own files in
# the project folder (exegete.json, the names list to fill in).
# A departure from QualCoder 3.8.2, which opens the file without looking
# at it (__main__.py 2640), and waits for ever at a named pipe.
LOCK_NOT_A_FILE = "not_a_file"


def qualcoder_open_message(holder: Optional[str]) -> str:
    """The refusal of every write while the lock file is active.

    Exegete writes the same file during each of its own writes
    (`hold_project_lock`) and keeps it fresh for the whole write
    (v0.15.1), so an active lock file means QualCoder 3.8.2 has the
    project open or another conversation using Exegete is writing to it;
    the message names both (v0.15.0).
    """
    return (
        f"This project is in use by another program: its lock file is "
        f"active (user {holder or 'unknown'}), so QualCoder 3.8.2 has it "
        f"open, or another conversation using Exegete is writing to it. "
        f"Ask the researcher to close it in QualCoder, or wait a moment; "
        f"once get_current_project shows qualcoder_open false, retry."
    )


def lock_not_a_file_message(kind: str) -> str:
    """The refusal of every write while the lock file is not a regular
    file (v0.15.1): its name and kind, nothing changed, reads go on, and
    the way through."""
    return (
        f"This project's lock file, {QUALCODER_LOCK_FILENAME}, "
        f"{is_kind(kind)}, so Exegete made no change to the project. "
        f"Reads go on as usual; moving that entry out of the project "
        f"folder lets changes go ahead."
    )


def lock_not_a_file_warning(kind: str) -> str:
    """The same state in an answer that refuses nothing (select_project,
    get_current_project, start_coding_session)."""
    return (
        f"This project's lock file, {QUALCODER_LOCK_FILENAME}, "
        f"{is_kind(kind)}. Reads work; every change to the project's "
        f"database will be refused until that entry is moved out of the "
        f"project folder."
    )


class _LockNotAFile(Exception):
    """The opened lock file is not a regular file: a named pipe, say,
    put at its name after the first look."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


@contextmanager
def _open_lock_file(path: Path, mode: str):
    """Exegete's own lock file opened without waiting, and given to the
    caller only once the opened file is known to be regular (v0.15.1),
    for the refresh, the check before a commit and the end of a write.

    Anything else put at its name during the write raises `_LockNotAFile`
    naming its kind: a named pipe by the opened file's own `fstat` (or,
    opened "r+", which a pipe cannot be, by a look after the failed
    open), a folder or a socket, which fail at the open, by that look.
    A missing file raises FileNotFoundError, any other failure its own
    OSError, as a plain `open` does."""
    try:
        f = open(path, mode, encoding="utf-8", errors="replace",
                 opener=nonblocking_opener)
    except FileNotFoundError:
        raise
    except OSError:
        kind = odd_kind(path, follow=True)
        if kind is not None:
            raise _LockNotAFile(kind) from None
        raise
    with f:
        kind_mode = os.fstat(f.fileno()).st_mode
        if not stat.S_ISREG(kind_mode):
            raise _LockNotAFile(kind_word(kind_mode))
        yield f


def qualcoder_lock_state(project_dir: Union[str, Path]) -> tuple:
    """Read QualCoder's project_in_use.lock heartbeat.

    The lock file contains two lines: the username and an epoch timestamp,
    refreshed every 5 seconds while QualCoder has the project open.

    Returns:
        (state, holder) where state is 'absent', 'active' (heartbeat within
        30 s, QualCoder is running with this project open) or 'stale'
        (QualCoder crashed or the file is unreadable), or, for the fourth
        state, (LOCK_NOT_A_FILE, kind): the name holds a named pipe, a
        socket, a device or a folder, which is never read (v0.15.1).
    """
    lock = Path(project_dir) / QUALCODER_LOCK_FILENAME
    if not lock.exists():
        return "absent", None
    # Looked at before it is opened (v0.15.1): opening a named pipe for
    # reading waits until a program writes to it. A link is read
    # through, as before, so its kind is the kind of what it leads to.
    kind = odd_kind(lock, follow=True)
    if kind is not None:
        return LOCK_NOT_A_FILE, kind

    def _read():
        # Read only a bounded prefix: a real lock is two short lines
        # (username + epoch). A crafted/corrupt multi-gigabyte lock in a
        # shared project must not be slurped into memory (SEC S-3).
        # Opened without waiting, and read only once the opened file is
        # known to be regular: an entry put at the name after the look
        # above is answered at once, never read (v0.15.1).
        with open(lock, "r", encoding="utf-8", errors="replace",
                  opener=nonblocking_opener) as f:
            mode = os.fstat(f.fileno()).st_mode
            if not stat.S_ISREG(mode):
                raise _LockNotAFile(kind_word(mode))
            head = f.read(LOCK_READ_MAX_BYTES)
        lines = head.splitlines()
        return lines[0], time.time() - float(lines[1])

    try:
        holder, age = _read()
    except _LockNotAFile as e:
        return LOCK_NOT_A_FILE, e.kind
    except Exception:
        # QualCoder itself retries once after 0.5 s (__main__.py:2647-2651)
        time.sleep(0.5)
        try:
            holder, age = _read()
        except _LockNotAFile as e:
            return LOCK_NOT_A_FILE, e.kind
        except Exception:
            # Unreadable lock = treated as a dead process, like QualCoder's
            # own break-the-lock fallback (__main__.py:2652-2656)
            return "stale", "unknown"

    return ("active" if age <= QUALCODER_LOCK_TIMEOUT else "stale"), holder


# ----------------------------------------------------------------------------
# QC 4.0 GUI-open heuristics (P1-5)
#
# QualCoder 4.0 deleted the project_in_use.lock protocol entirely (no
# matches in the pinned tree at 9bddf17), so the lock gate above is blind
# against a 4.0 GUI. These heuristics give the concurrency ladder a
# best-effort WARN signal. They are HEURISTICS: wording must always say
# "appears", they never hard-refuse on their own, and the C7
# in-transaction text fingerprints remain the write-time backstop.
# Signals evaluated against the pinned source:
# - data.qda sidecars: 4.0 connects plainly (no WAL pragma), so a
#   data.qda-journal exists only during an active write or after a
#   crash; -wal/-shm would mean some tool switched the DB to WAL mode.
# - ai_data/search.sqlite-wal/-shm: the AI vector store opens
#   search.sqlite in WAL mode (ai_vectorstore.py:472-477), but every
#   connection is per-operation and closed in a finally block (the
#   open-time index check or build in _open_db, imports, deletes, chat
#   retrieval; ai_mcp_server.py opens per request as well), and SQLite
#   removes -wal/-shm on the last clean close. The sidecars therefore
#   mean RECENT ACTIVITY (vectorstore work in flight, which can run
#   for minutes on a large project) or an unclean exit, never that an
#   idle window has the project open. An idle 4.0 window with no
#   recent AI activity leaves no file trace at all and is visible only
#   to the process scan below (QA round 1, F2).
# - ai_data/chat_history.sqlite mtime: the chat panel keeps this store
#   open and writes on every message (ai_chat.py:1682-1718); both
#   QualCoder 3.8.2 and 4.0 also CREATE it on a project's first open, AI
#   enabled or not (3.8.2 ai_chat.py:181-214 from __main__.py:3034; 4.0
#   ai_chat.py:1677-1718 from __main__.py:2444), and 4.0 adds a column
#   the first time it opens a 3.8.2 file (3.8.2 ai_chat.py:191-197).
#   A later open leaves an existing file as it is (the QA gate of brief
#   C measured it in both builds). So a recent mtime means a first open,
#   or the chat used, in either build; it is not worded as a 4.0 or AI
#   signal (v0.14). v0.15.0: a recent change is also seen just after
#   QualCoder has closed (the owner's sitting of 11 October 2026: a false
#   "APPEARS to be open" a minute after QualCoder closed). No write at
#   closing was found in 4.0's close path at the tag 4.0, which only
#   closes the connection (__main__.py:2990-2991, ai_chat.py:1793-1796,
#   1744-1753 and 1732-1742), so the change may be the session's own
#   last write. Either way it says nothing about an open window once
#   QualCoder has closed. So the sign is left out when the process scan
#   ran, could read programs' command lines and found no QualCoder, and
#   no line that may be one (ProcessScan.found_none); the file then
#   counts as a trace in the project's history with QualCoder
#   (qualcoder_history.py). Where the scan was not asked for, could not
#   run, saw program names only (Windows' tasklist, which cannot see a
#   QualCoder run from Python; psutil when a Python's command line was
#   withheld; a Linux sandbox with a process list of its own, or WSL,
#   which lists none of Windows' programs), found a line that may be a
#   QualCoder it could not read (a path holding a space), or found a
#   QualCoder, the sign is given as before.
# - A best-effort local process scan for a running QualCoder
#   (platform-guarded, optional, cached; never a hard dependency and
#   never allowed to crash or block, including on Windows CI runners).
# ----------------------------------------------------------------------------

# Recency window for the mtime signals. In-flight vectorstore work keeps
# rewriting the WAL (age near zero) and every chat message commits to the
# chat store, so the window's only job is to separate "activity in the
# last little while" from the leftover of an earlier crash. Fifteen
# minutes keeps a user who used the AI a short while ago (and most
# plausibly still has the window open) on the warn side without treating
# last week's crash leftover as activity; nothing in the pinned source
# argues for a tighter or looser value (re-examined in QA round 1, F2).
GUI_SIGNAL_FRESH_SECONDS = 15 * 60
_PROCESS_SCAN_CACHE_SECONDS = 5.0
# "at": the monotonic time of the last scan (None before the first);
# "scan": what it gave, None included (v0.15.0)
_process_scan_cache: Dict[str, Any] = {"at": None, "scan": None}


def _mtime_age_seconds(path: Path) -> Optional[float]:
    try:
        return max(0.0, time.time() - path.stat().st_mtime)
    except OSError:
        return None


# How a running QualCoder shows in a process list: a PROGRAM whose name
# holds "qualcoder" once this server's own names are taken out (the
# installed `qualcoder` entry point, QualCoder.app's `QualCoder`,
# QualCoder.exe, and the names QualCoder's releases publish, which a
# one-file program keeps as it runs: `Win_Qualcoder-4.0-beta_PORTABLE.exe`,
# `QualCoder-4.0-beta-linux-executable`, `QualCoder_3_8_2_Win_Portable.exe`,
# `QualCoder_3_8_2_ubuntu`), or a Python running QualCoder's package or its
# __main__.py. Until v0.14 any command line holding the word "qualcoder"
# counted once this server's own names were blanked out, so a shell or an
# editor that merely mentioned it (the create-project study measured it:
# test runs, a `tail` of the host's "mcp-server-qualcoder.log") gave a
# false "APPEARS to be open in QualCoder". The rule reads the program's
# name, not its arguments; fix round 1 of brief C widened it from the
# exact name `qualcoder`, which missed the release downloads.
# v0.14.1: `exegete` as well as both old spellings, which 0.14 copies and
# the old name's command still run under. Only the program's own file
# name is read, never its folder or arguments, so the extension's folder
# (local.mcpb.niccol-tempini.qualcoder-mcp) cannot count either way.
_OWN_NAMES = (names.COMMAND, names.OLD_COMMAND, names.OLD_PACKAGE)
_QUALCODER_MODULES = ("qualcoder", "qualcoder.__main__")
_QUALCODER_SCRIPTS = ("qualcoder", "qualcoder.py", "qualcoder-script.py")
_PYTHON_OPTIONS_WITH_A_VALUE = ("-W", "-X", "-Q")
_EXE_RE = re.compile(r"^(.*?\.exe)(?=\s|$)", re.IGNORECASE)
_APP_RE = re.compile(r"^(.*?\.app/Contents/MacOS/\S+)", re.IGNORECASE)


def _program_and_arguments(line: str) -> Tuple[str, List[str]]:
    """Split a process line into its program and its arguments. A
    program path may hold spaces ("C:\\Program Files\\...\\x.exe", an
    app bundle); `tasklist /fo csv` gives the program's name, quoted,
    first."""
    text = line.strip()
    if text.startswith('"'):
        program, _, rest = text[1:].partition('"')
        # `tasklist` goes on with a comma and the next field; a quoted
        # program path in a command line, with its arguments
        return program, ([] if rest.startswith(",") else rest.split())
    for pattern in (_EXE_RE, _APP_RE):
        match = pattern.match(text)
        if match:
            return match.group(1).strip('"'), text[match.end():].split()
    tokens = text.split()
    return (tokens[0], tokens[1:]) if tokens else ("", [])


def _is_a_python(name: str) -> bool:
    """Whether a program's own file name (no folder, `.exe` taken off,
    in any letter case) is a Python, or Windows' launcher (`py -m
    qualcoder`, as QualCoder's own README says to start it on
    Windows)."""
    return name.startswith("python") or name in ("py", "pyw")


def _program_name(program: str) -> str:
    """A program's own file name, in lower case, `.exe` taken off."""
    name = program.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    return name[:-4] if name.endswith(".exe") else name


def _process_is_qualcoder(line: str) -> bool:
    """Whether one process line is a running QualCoder (see above)."""
    program, arguments = _program_and_arguments(line)
    return _program_is_qualcoder(program, arguments)


def _program_is_qualcoder(program: str, arguments: List[str]) -> bool:
    """Whether a program and its arguments are a running QualCoder: the
    rule above, given the program apart (psutil's `cmdline[0]`, or what
    `_program_and_arguments` reads off a line)."""
    name = _program_name(program)
    own_names_out = name
    for own in _OWN_NAMES:
        own_names_out = own_names_out.replace(own, "")
    if "qualcoder" in own_names_out:
        return True
    if not _is_a_python(name):
        return False
    index = 0
    while index < len(arguments):
        token = arguments[index]
        if token == "-m":
            return (index + 1 < len(arguments)
                    and arguments[index + 1].lower() in _QUALCODER_MODULES)
        if token.startswith("-m") and len(token) > 2:
            return token[2:].lower() in _QUALCODER_MODULES
        if token == "-c":
            return False
        if token in _PYTHON_OPTIONS_WITH_A_VALUE:
            index += 2
            continue
        if token.startswith("-"):
            index += 1
            continue
        script = token.replace("\\", "/").lower()
        return (script.rsplit("/", 1)[-1] in _QUALCODER_SCRIPTS
                or script.endswith("qualcoder/__main__.py"))
    return False


def _filter_qualcoder_processes(lines) -> List[str]:
    """Pure filter: the process lines that are a running QualCoder.

    This server's own names ("exegete", "qualcoder_mcp", "qualcoder-mcp")
    never match, because the program or module must be QualCoder's own.
    """
    hits = []
    for line in lines:
        if not isinstance(line, str):
            continue
        try:
            if _process_is_qualcoder(line):
                hits.append(line.strip()[:200])
        except Exception:
            continue
    return hits


# A looser reading of a process line (v0.15.0), used only to decide
# whether a scan that found no QualCoder is trusted to say that none is
# running, never to give the process sign. `ps` gives a command
# line as one string, and the rule above takes its first word as the
# program, so a QualCoder in a folder whose path holds a space is not
# recognised: a Python ("/Users/x/My Apps/env/bin/python3 -m qualcoder"),
# its `qualcoder` script, or one of QualCoder's Linux downloads
# ("/home/x/Research Tools/QualCoder-4.0-beta-linux-executable"). With
# Exegete's own names taken out, a line may be such a QualCoder when it
# holds `-m qualcoder` (or `-mqualcoder`) or a word ending in
# `qualcoder/__main__.py`, `/bin/qualcoder` or `\Scripts\qualcoder`
# (`.exe` aside), or when the rule above says yes once the words that a
# space may have split are joined again (fix round 2): the program's,
# when the line begins with a path (`/`, `~`, `./`, `../` or a drive such
# as `C:\`), and a Python's script's. A word that begins another one (an
# option, or a path of its own) is never joined to the word before it,
# and a program is joined only up to a word that holds a slash (a space
# in a folder's name, not in the program's own), so `tail -f
# .../mcp-server-qualcoder.log` and `vim /x/qualcoder/notes.txt` stay
# out. A word made only of hyphens is no option there: it is part of a
# folder's name such as "Apps - Linux" or "OneDrive - University" (fix
# round 3, as are `./` and `../`). Still read as no QualCoder: a folder
# name with a word that begins with a hyphen or a tilde ("Apps -old",
# "Apps ~old"), a program started by a relative path that does not begin
# with `./` or `../` (a bare first word may be an editor's name, as in
# `less .qualcoder/QualCoder.log`), and a space in the program's own
# name. A line that does not hold "qualcoder" is not read further.
_MAY_BE_QUALCODER_MODULE = re.compile(r"-m\s*qualcoder")
_MAY_BE_QUALCODER_ENDINGS = ("qualcoder/__main__.py", "/bin/qualcoder",
                             "/scripts/qualcoder")
# At most this many words of a line are joined again: a bound on the
# work for a long command line.
_MAY_BE_QUALCODER_WORDS = 32
_BEGINS_A_PATH = re.compile(r"^(?:[/~]|\.\.?/|[a-z]:[\\/])",
                            re.IGNORECASE)


def _begins_another_word(word: str) -> bool:
    """Whether a word cannot be the rest of a path that a space split:
    an option, or a path of its own. A word made only of hyphens is
    neither (fix round 3)."""
    return ((word.startswith("-") and word.strip("-") != "")
            or bool(_BEGINS_A_PATH.match(word)))


def _python_script_index(arguments: List[str]) -> Optional[int]:
    """Where a Python's script is among its arguments, found as
    `_program_is_qualcoder` finds it; None when there is none (`-m`,
    `-c`, or options only)."""
    index = 0
    while index < len(arguments):
        token = arguments[index]
        if token == "-c" or token.startswith("-m"):
            return None
        if token in _PYTHON_OPTIONS_WITH_A_VALUE:
            index += 2
            continue
        if token.startswith("-"):
            index += 1
            continue
        return index
    return None


def _qualcoder_once_joined(words: List[str]) -> bool:
    """Whether the rule above says yes once the words that a space may
    have split are joined again (see above)."""
    words = words[:_MAY_BE_QUALCODER_WORDS]
    if not words:
        return False
    programs = [1]
    if _BEGINS_A_PATH.match(words[0]):
        end = 1
        while end < len(words) and not _begins_another_word(words[end]):
            end += 1
            if "/" in words[end - 1].replace("\\", "/"):
                programs.append(end)
    for end in programs:
        program, arguments = " ".join(words[:end]), words[end:]
        if _program_is_qualcoder(program, arguments):
            return True
        if not _is_a_python(_program_name(program)):
            continue
        # a Python's script, in a folder whose path holds a space
        script = _python_script_index(arguments)
        if script is None:
            continue
        stop = script + 1
        while (stop < len(arguments)
               and not _begins_another_word(arguments[stop])):
            stop += 1
            joined = (arguments[:script]
                      + [" ".join(arguments[script:stop])]
                      + arguments[stop:])
            if _program_is_qualcoder(program, joined):
                return True
    return False


def _may_be_qualcoder(line: str) -> bool:
    """Whether one process line may be a QualCoder the rule above cannot
    read (see above). Never raises."""
    try:
        text = line.casefold().replace("\\", "/")
        for own in _OWN_NAMES:
            text = text.replace(own, "")
        if "qualcoder" not in text:
            return False
        if _MAY_BE_QUALCODER_MODULE.search(text):
            return True
        for word in text.split():
            word = word.strip("\"'")
            if word.endswith(".exe"):
                word = word[:-4]
            if word.endswith(_MAY_BE_QUALCODER_ENDINGS):
                return True
        return _qualcoder_once_joined(line.split())
    except Exception:
        return False


def _possible_miss(lines) -> bool:
    """Whether a line that is not a QualCoder by the rule above may still
    be one by the looser reading."""
    for line in lines:
        if isinstance(line, str) and _may_be_qualcoder(line) \
                and not _filter_qualcoder_processes([line]):
            return True
    return False


def _listing_lines(output: str, own_pid: int, windows: bool) -> List[str]:
    """The process lines of a `ps -axo pid=,args=` listing, this process
    left out, or of `tasklist /fo csv /nh` (whose rows the filter reads
    as they are; this server runs as a Python there, which never
    counts)."""
    if windows:
        return output.splitlines()
    lines: List[str] = []
    for row in output.splitlines():
        pid, _, args = row.strip().partition(" ")
        if pid.isdigit() and int(pid) == own_pid:
            continue
        lines.append(args)
    return lines


class ProcessScan(NamedTuple):
    """What one look at this computer's processes saw (v0.15.0).

    `hits`: the process lines that are a QualCoder, as
    `_filter_qualcoder_processes` gives them. `saw_command_lines`: True
    when the listing could read programs' command lines (`ps -axo
    pid=,args=`; psutil, when at least one process gave its own and no
    Python withheld its), so that a QualCoder run from Python could have
    been seen; False for Windows' `tasklist /fo csv /nh`, the listing
    there when psutil is absent, which gives program names only (a
    QualCoder started with `py -m qualcoder`, as QualCoder's README
    starts it on Windows, shows as py.exe or python.exe and is never
    seen), for psutil when a process named like a Python gave no command
    line, and on Linux in a sandbox with a process list of its own or
    inside WSL (`_sees_only_its_own_processes`). `possible_miss`: a line
    that is not a hit may still be a QualCoder by the looser reading
    (`_may_be_qualcoder`), such as one run from a folder whose path
    holds a space.
    """
    hits: Tuple[str, ...]
    saw_command_lines: bool
    possible_miss: bool = False

    @property
    def found_none(self) -> bool:
        """The one case where the scan's negative is trusted: it could
        read command lines, found no QualCoder, and found no line that
        may be one."""
        return (self.saw_command_lines and not self.hits
                and not self.possible_miss)


def _scan_from_listing(output: str, own_pid: int,
                       windows: bool) -> Optional[ProcessScan]:
    """What a `ps` listing (`windows` False) or a `tasklist` listing
    (`windows` True) shows; None for an empty listing, which says
    nothing. A pure function, so the `tasklist` path is tested on every
    platform."""
    if not output or not output.strip():
        return None
    lines = _listing_lines(output, own_pid, windows)
    return ProcessScan(tuple(_filter_qualcoder_processes(lines)),
                       not windows, _possible_miss(lines))


# Files that say that this process runs in a sandbox whose process list
# holds its own processes only (a Flatpak app's, a Docker or Podman
# container's), on Linux: a QualCoder running on the computer outside it
# is not in the listing (v0.15.0).
_OWN_PROCESS_LIST_MARKERS = ("/.flatpak-info", "/.dockerenv",
                             "/run/.containerenv")


def _inside_wsl(release: Optional[str] = None,
                environ: Optional[Dict[str, str]] = None) -> bool:
    """Whether this Linux runs inside WSL (Windows Subsystem for Linux),
    whose `ps` lists WSL's own programs and none of Windows', so a
    QualCoder running on Windows is never in the listing (fix round 2):
    the kernel's release name holds "microsoft" in WSL 1 and 2, and WSL
    sets WSL_DISTRO_NAME (read through env_settings, or from `environ`
    when one is given). No file is read."""
    if release is None:
        release = os.uname().release
    if environ is None:
        named = env_settings.wsl_distribution()
    else:
        named = bool(environ.get("WSL_DISTRO_NAME"))
    return "microsoft" in release.casefold() or named


def _sees_only_its_own_processes(platform: Optional[str] = None,
                                 release: Optional[str] = None,
                                 environ: Optional[Dict[str, str]] = None
                                 ) -> bool:
    """On Linux, whether one of the files above is there, or this is
    WSL (`_inside_wsl`). Never raises."""
    try:
        if not (platform or sys.platform).startswith("linux"):
            return False
        return (any(os.path.exists(marker)
                    for marker in _OWN_PROCESS_LIST_MARKERS)
                or _inside_wsl(release, environ))
    except Exception:
        return False


def _psutil_scan(psutil: Any, own_pid: int) -> Optional[ProcessScan]:
    """What psutil's list of processes shows; None when it lists none.
    Each program is read from its `cmdline[0]` and its arguments from the
    rest, never from the list joined and split again, which cut a path
    holding a space. A process that gives no command line is read by its
    name; when that name is a Python's, the scan counts as names only,
    since such a Python may be a QualCoder."""
    hits: List[str] = []
    listed = 0
    saw_command_lines = False
    python_unread = False
    possible_miss = False
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if proc.info.get("pid") == own_pid:
                continue
            cmdline = [str(part) for part in
                       (proc.info.get("cmdline") or [])]
            name = str(proc.info.get("name") or "")
            listed += 1
            if cmdline:
                saw_command_lines = True
                line = " ".join(cmdline)
                if _program_is_qualcoder(cmdline[0], cmdline[1:]):
                    hits.append(line.strip()[:200])
                elif _may_be_qualcoder(line):
                    possible_miss = True
                continue
            if _is_a_python(_program_name(name)):
                python_unread = True
            if _program_is_qualcoder(name, []):
                hits.append(name.strip()[:200])
        except Exception:
            continue
    if not listed:
        return None
    return ProcessScan(tuple(hits), saw_command_lines and not python_unread,
                       possible_miss)


def _qualcoder_process_scan() -> Optional[ProcessScan]:
    """Best-effort scan for running QualCoder processes (cached).

    psutil when available, else one short-lived ps/tasklist call with a
    hard timeout. This process itself is left out. None when the scan
    could not run: any exception, a timeout, a listing call that exits
    with an error or prints nothing, or psutil listing no process
    (v0.15.0: until then a failed scan answered "no hits", which a
    caller could not tell from a scan that saw every process and found
    none). On Linux in a sandbox with a process list of its own, or
    inside WSL, it counts as names only. The answer, None included, is kept for
    _PROCESS_SCAN_CACHE_SECONDS. It never raises.
    """
    now = time.monotonic()
    cached_at = _process_scan_cache["at"]
    if cached_at is not None and \
            now - cached_at < _PROCESS_SCAN_CACHE_SECONDS:
        return _process_scan_cache["scan"]
    scan: Optional[ProcessScan] = None
    own_pid = os.getpid()
    try:
        try:
            import psutil  # optional, never a hard dependency
        except ImportError:
            psutil = None
        if psutil is not None:
            scan = _psutil_scan(psutil, own_pid)
        else:
            import subprocess
            windows = os.name == "nt"
            if windows:
                cmd = ["tasklist", "/fo", "csv", "/nh"]
            else:
                cmd = ["ps", "-axo", "pid=,args="]
            completed = subprocess.run(
                cmd, capture_output=True, timeout=3, check=False)
            if completed.returncode == 0:
                scan = _scan_from_listing(
                    completed.stdout.decode("utf-8", errors="replace"),
                    own_pid, windows)
        if scan is not None and scan.saw_command_lines \
                and _sees_only_its_own_processes():
            scan = scan._replace(saw_command_lines=False)
    except Exception:
        scan = None
    _process_scan_cache["at"] = now
    _process_scan_cache["scan"] = scan
    return scan


def qualcoder_gui_signals(project_dir: Union[str, Path],
                          include_process_scan: bool = True) -> List[str]:
    """Best-effort signals that QualCoder may have this project open.

    Returns human-readable signal descriptions (empty when nothing
    suggests an open GUI). Heuristic by design: a signal means the
    project APPEARS to be open, never that it certainly is. The
    file-based signals are traces of recent activity (a hot write,
    recent AI indexing or chat); an idle window leaves none, so only
    the process scan can see one. With `include_process_scan` the scan
    runs first, and a recent change to the chat history is left out when
    the scan could read programs' command lines and found no QualCoder
    (`ProcessScan.found_none`; v0.15.0, see above). This function never
    raises.
    """
    signals: List[str] = []
    try:
        project = Path(project_dir)
        # The scan runs first: what it saw decides the chat sign (3)
        scan = _qualcoder_process_scan() if include_process_scan else None
        none_where_it_could_see = scan is not None and scan.found_none

        # 1. Hot write on the project database itself
        for sidecar in ("data.qda-journal", "data.qda-wal", "data.qda-shm"):
            if (project / sidecar).exists():
                signals.append(
                    f"the project database has an active or interrupted "
                    f"write ({sidecar} present)")
                break

        # 2. Recent activity on the 4.0 AI search index (its WAL
        #    sidecars exist only while vectorstore work is in flight or
        #    after an unclean exit; never proof of an open window)
        ai_data = project / "ai_data"
        for sidecar in ("search.sqlite-wal", "search.sqlite-shm"):
            sc_path = ai_data / sidecar
            if sc_path.exists():
                age = _mtime_age_seconds(sc_path)
                if age is not None and age <= GUI_SIGNAL_FRESH_SECONDS:
                    signals.append(
                        "the QualCoder 4.0 AI search index shows recent "
                        f"activity ({sidecar} present and recently "
                        "written: AI indexing appears to be under way, "
                        "or the last exit was unclean)")
                else:
                    signals.append(
                        "the QualCoder 4.0 AI search index has a leftover "
                        f"{sidecar} (an interrupted index build or an "
                        "unclean exit)")
                break

        # 3. Recent AI chat activity, left out when a scan that could
        #    have seen a QualCoder run from Python found none: the change
        #    then says nothing about an open window (v0.15.0, above)
        chat = ai_data / "chat_history.sqlite"
        age = _mtime_age_seconds(chat) if chat.exists() else None
        if age is not None and age <= GUI_SIGNAL_FRESH_SECONDS \
                and not none_where_it_could_see:
            signals.append(
                f"the project's chat history file "
                f"(ai_data/chat_history.sqlite) was modified "
                f"{int(age // 60)} minute(s) ago; QualCoder 3.8.2 and 4.0 "
                f"both create it on a project's first open, and it "
                f"changes when their AI chat is used")

        # 4. A QualCoder process is running on this machine
        if scan is not None and scan.hits:
            signals.append(
                f"a process that looks like QualCoder is running on "
                f"this computer ({len(scan.hits)} match(es))")
    except Exception as e:  # never let a heuristic break a tool
        logger.debug(f"GUI-open heuristics failed: {error_label(e)}")
    return signals


class ProjectLock:
    """Exegete's hold on a project's lock file, kept fresh (v0.15.1).

    While Exegete holds the file it rewrites the time in it every
    `LOCK_REFRESH_SECONDS`, as QualCoder 3.8.2's heartbeat does, so a
    write of any length reads as active to QualCoder 3.8.2 and to a
    second copy of Exegete; at the end the file is removed only if it
    still holds Exegete's own lines.

    `text` is the two lines last confirmed written (the user, then the
    time to six decimals, so every write has one length and nothing is
    ever cut); `trying` the lines of a write whose outcome an error left
    unknown, also counted as Exegete's. Its truth value is `held`:
    whether Exegete made the file for this write. Every touch of the file
    happens under one mutex; no wait, join or mutex lasts past
    `LOCK_WAIT_LIMIT_SECONDS`.

    Departures from QualCoder's heartbeat (3.8.2 `__main__.py` 151 to
    159, and its removal, 2552 to 2560), named: QualCoder opens the file
    with "w" and writes `str(time.time())`, and removes whatever file is
    there, once; Exegete opens it with "r+", never creating or emptying
    it, writes the time to six decimals (which QualCoder's `float()`
    reads, 2643), never writes over, or removes, another program's
    lines, and on Windows tries a refused removal again for about a
    second (v0.15.3, `end`).
    """

    def __init__(self, path: Union[str, Path]):
        self.path = Path(path)
        self.text: Optional[str] = None
        self.trying: Optional[str] = None
        self._user: Optional[str] = None
        self._mutex = threading.Lock()
        self._stopped = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._logged: set = set()

    @property
    def held(self) -> bool:
        return self.text is not None

    def __bool__(self) -> bool:
        return self.held

    def _lines(self) -> str:
        return f"{self._user}\n{time.time():.6f}"

    def _log_once(self, key, message: str, *args) -> None:
        # Each kind once per hold; the kind only, never the error's
        # message, which names the project's path (v0.14)
        if key in self._logged:
            return
        self._logged.add(key)
        logger.warning(message, *args)

    def create(self) -> None:
        """Make the file with mode "x" and Exegete's two lines.

        The lines are computed before the open, so a user name that
        cannot be found leaves nothing behind; a write that fails after
        the file was made removes the file Exegete has just made.

        Raises:
            FileExistsError: another program made the file first
            OSError: the file could not be made or written
        """
        self._user = getpass.getuser()
        lines = self._lines()
        made = False
        try:
            with open(self.path, "x", encoding="utf-8") as f:
                made = True
                # Same two-line format QualCoder writes
                # (__main__.py:2546-2547)
                f.write(lines)
        except BaseException:
            if made:
                try:
                    self.path.unlink()
                except OSError:
                    pass
            raise
        self.text = lines

    def start(self) -> None:
        """Start the refresh, a daemon thread."""
        thread = threading.Thread(target=self._run,
                                  name="exegete-lock-refresh", daemon=True)
        thread.start()
        self._thread = thread

    def _run(self) -> None:
        while not self._stopped.wait(LOCK_REFRESH_SECONDS):
            try:
                if not self.refresh_once():
                    return
            except Exception as e:  # never let the refresh raise
                self._log_once(("refresh", error_label(e)),
                               "The project lock file's refresh failed, "
                               "retried: %s", error_label(e))

    def refresh_once(self) -> bool:
        """Rewrite the time in the file if it still holds Exegete's lines.

        Returns False when the refresh should end: stopped, the file
        gone, or another program's lines in it.
        """
        if self._stopped.is_set():
            return False
        if not self._mutex.acquire(timeout=LOCK_WAIT_LIMIT_SECONDS):
            return True
        try:
            if self._stopped.is_set():
                return False
            try:
                # "r+" never creates the file nor empties it; anything
                # but a regular file at the name is not Exegete's file,
                # never waited on (v0.15.1)
                with _open_lock_file(self.path, "r+") as f:
                    seen = f.read(LOCK_READ_MAX_BYTES)
                    if seen == self.trying:
                        self.text, self.trying = seen, None
                    elif seen != self.text:
                        self._log_once(
                            "another", "The project lock file holds another "
                            "program's lines; Exegete stops refreshing it")
                        return False
                    lines = self._lines()
                    self.trying = lines
                    f.seek(0)
                    f.write(lines)
                self.text, self.trying = lines, None
                return True
            except _LockNotAFile as e:
                # The kind is one of `kind_word`'s fixed words, never a path
                kind = e.kind
                self._log_once(
                    ("not_a_file", kind), "The project lock file %s; "
                    "Exegete stops refreshing it", is_kind(kind))
                return False
            except FileNotFoundError as e:
                self._log_once(
                    "gone", "The project lock file was removed during a "
                    "write; Exegete stops refreshing it: %s", error_label(e))
                return False
            except OSError as e:
                # Disk full, permission, a file held on Windows, or one
                # pending deletion there: the last lines kept, retried
                self._log_once(
                    ("retry", error_label(e)), "Could not refresh the "
                    "project lock file, retried: %s", error_label(e))
                return True
        finally:
            self._mutex.release()

    def _whose(self) -> str:
        """"ours", "another", "gone" or "unreadable": what the file holds.

        Exegete's lines are taken before and after the read, so a refresh
        running beside it is never mistaken for another program's lines.
        The file is closed before this returns.

        Raises:
            _LockNotAFile: anything but a regular file is at the name, a
                named pipe say, never waited on (v0.15.1)
        """
        before = (self.text, self.trying)
        try:
            with _open_lock_file(self.path, "r") as f:
                seen = f.read(LOCK_READ_MAX_BYTES)
        except FileNotFoundError:
            return "gone"
        except OSError:
            return "unreadable"
        return "ours" if seen in before + (self.text, self.trying) \
            else "another"

    def still_ours(self) -> bool:
        """Whether the file still holds Exegete's lines, for the check
        before a commit; a file gone is not Exegete's.

        Unreadable, or the mutex not taken: read once more after 0.5
        seconds (`qualcoder_lock_state`'s wait), not waiting on the
        mutex again; still so, the file counts as Exegete's while the
        time last confirmed written is within `QUALCODER_LOCK_TIMEOUT` of
        now, since only a stale lock is taken over. Anything but a
        regular file at the name is not Exegete's (v0.15.1): the check
        before the commit then refuses in its words. Never raises
        OSError.
        """
        if not self.held:
            return False
        whose = "unreadable"
        try:
            if self._mutex.acquire(timeout=LOCK_WAIT_LIMIT_SECONDS):
                try:
                    whose = self._whose()
                finally:
                    self._mutex.release()
            if whose == "unreadable":
                time.sleep(0.5)
                whose = self._whose()
        except _LockNotAFile:
            return False
        if whose == "unreadable":
            confirmed = float(self.text.splitlines()[1])
            return time.time() - confirmed <= QUALCODER_LOCK_TIMEOUT
        return whose == "ours"

    def stop(self) -> None:
        """Stop the refresh: the flag, then the join. Safe to repeat."""
        self._stopped.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(LOCK_WAIT_LIMIT_SECONDS)

    def end(self) -> None:
        """Stop the refresh, then remove the file only if it still reads
        as Exegete's; otherwise leave it, with one log line by kind.

        On Windows a removal refused with PermissionError, as it is while
        another copy of Exegete reads the file, is tried again after each
        of `_RENAME_WAITS`, about a second in all, the file read again
        before each try and removed only while it still reads as
        Exegete's (v0.15.3); gone meanwhile, the end is quiet. Nothing but
        an interrupt leaves this method: it runs once the write has
        committed."""
        self.stop()
        # Without the mutex if it is not taken: a stuck refresh never
        # creates the file, so the read before the removal still holds
        got = self._mutex.acquire(timeout=LOCK_WAIT_LIMIT_SECONDS)
        try:
            if self._reads_as_ours_at_end(again_if_unreadable=True,
                                          gone_said=True):
                self._remove_at_end()
        finally:
            if got:
                self._mutex.release()

    def _reads_as_ours_at_end(self, again_if_unreadable: bool,
                              gone_said: bool) -> bool:
        """Whether the file still reads as Exegete's at the end of a
        write; when it does not, the one log line by kind (a file gone,
        only when `gone_said`). Never raises but for an interrupt."""
        try:
            whose = self._whose()
            if whose == "unreadable" and again_if_unreadable:
                time.sleep(0.5)
                whose = self._whose()
        except _LockNotAFile as e:
            # A named pipe, say, put at the name during the write:
            # never waited on, never removed (v0.15.1). The kind is
            # one of `kind_word`'s fixed words, never a path
            kind = e.kind
            logger.warning("The project lock file %s; it was left in "
                           "place at the end of a write", is_kind(kind))
            return False
        except Exception:
            whose = "unreadable"
        if whose == "unreadable":
            logger.warning("The project lock file could not be read at "
                           "the end of a write; it was left in place")
        elif whose == "another":
            logger.warning("The project lock file holds another "
                           "program's lines at the end of a write; it "
                           "was left in place")
        elif whose == "gone" and gone_said:
            logger.warning("The project lock file was already gone at "
                           "the end of a write")
        return whose == "ours"

    def _remove_at_end(self) -> None:
        """The removal, once the file reads as Exegete's: tried again on
        Windows alone (`_RETRY_LOCK_REMOVAL`), where a refusal while
        another program reads the file passes in moments. On Linux and
        macOS a refused removal comes from the folder's permissions or a
        flag, which a second of tries would not change: one warning, at
        once, as before."""
        for wait in _RENAME_WAITS + (None,):
            # The read before has closed its file, so that on Windows
            # the removal is not refused by Exegete's own handle
            try:
                self.path.unlink()
                return
            except PermissionError as e:
                refused = e
                if wait is None or not _RETRY_LOCK_REMOVAL:
                    break
            except OSError as e:
                refused = e
                break
            time.sleep(wait)
            if not self._reads_as_ours_at_end(again_if_unreadable=False,
                                              gone_said=False):
                return
        # The kind only (v0.14): the error's text is the lock file's
        # path, the project folder's name in it.
        logger.warning("Could not remove project lock file: %s",
                       error_label(refused))


@contextmanager
def hold_project_lock(project_dir: Union[str, Path]):
    """Hold QualCoder's project lock for the duration of an MCP write.

    Mirrors QualCoder's own protocol: refuse when the lock is active; when
    it is absent, create it (username + epoch, mode 'x') so a QualCoder
    launched mid-write politely refuses to open the project, and keep it
    fresh every `LOCK_REFRESH_SECONDS` for the whole write (v0.15.1); at
    the end remove it only if it still holds Exegete's lines. A stale
    foreign lock is left alone (QualCoder's next open shows its "not
    properly closed" prompt) and we proceed WITHOUT holding or
    refreshing; callers must re-check the lock state immediately before
    committing.

    Yields:
        A `ProjectLock`, true when the lock is held by us, false when
        proceeding over a stale foreign lock.

    Raises:
        DatabaseLockedError: If QualCoder has the project open, or the
            lock file's name holds something other than a regular file
            (v0.15.1), refused before anything is made
    """
    project_dir = Path(project_dir)
    lock = ProjectLock(project_dir / QUALCODER_LOCK_FILENAME)

    state, holder = qualcoder_lock_state(project_dir)
    if state == "active":
        raise DatabaseLockedError(qualcoder_open_message(holder))
    if state == LOCK_NOT_A_FILE:
        raise DatabaseLockedError(lock_not_a_file_message(holder))

    if state == "absent":
        try:
            lock.create()
        except FileExistsError:
            # Race: someone created the lock between check and create
            state2, holder2 = qualcoder_lock_state(project_dir)
            if state2 == "active":
                raise DatabaseLockedError(qualcoder_open_message(holder2)) from None
            if state2 == LOCK_NOT_A_FILE:
                raise DatabaseLockedError(
                    lock_not_a_file_message(holder2)) from None
            # stale — leave the file alone and proceed unheld
        except OSError as e:
            logger.warning("Could not create project lock file: %s",
                           error_label(e))

    try:
        if lock.held:
            lock.start()
        yield lock
    finally:
        if lock.held:
            lock.end()

def position_safe(fulltext: str) -> bool:
    """Check whether Qt (GUI) and code-point positions coincide for a text.

    QualCoder stores offsets from two coordinate systems into the same
    pos0/pos1 columns: code-point offsets (every programmatic path, all
    reports, this server) and Qt document offsets (manual GUI coding).
    They coincide iff the text contains no \r\n sequences and no astral
    code points (> U+FFFF, e.g. most emoji). On "unsafe" files,
    GUI-created rows drift and MCP-written rows may render shifted or
    unhighlighted in the QualCoder GUI (upstream-documented emoji bug;
    ground truth: text-positions.md §7).
    """
    return "\r\n" not in fulltext and all(ord(c) <= 0xFFFF for c in fulltext)


def sqlite_error_label(error: BaseException) -> str:
    """A database error as a log line may carry it: the class of the
    SQLite error and SQLite's name for it, and nothing of its message.

    A trigger in the project can make an error's message whatever it
    computes from a row, a note's private part included (Brief 2 fix
    round 1, Security S-6), so the message is never logged by the
    pseudonymisation run. `sqlite_errorname` exists from Python 3.11;
    before it the class stands alone. `error` may be the SQLite error or
    one raised while handling it, whose cause or context is then used;
    anything else gives its own class name (fix round 2, RS-3 a).
    """
    for candidate in (error, error.__cause__, error.__context__):
        if isinstance(candidate, sqlite3.Error):
            name = getattr(candidate, "sqlite_errorname", None)
            return (f"{type(candidate).__name__} {name}" if name
                    else type(candidate).__name__)
    return type(error).__name__


def _version_for_log(version: Any) -> str:
    """A project's `databaseversion` as a log line may carry it: the
    value when it has QualCoder's shape (`v` and up to four digits, 0 to
    9), otherwise a fixed phrase. The field is the project's own text."""
    if isinstance(version, str) and _VERSION_IN_FORM_RE.fullmatch(version):
        return version
    return "(a value not in QualCoder's form, withheld)"


def _version_for_answer(version: Any) -> Optional[str]:
    """A project's `databaseversion` as an answer may repeat it: the value
    when it has `_version_for_log`'s shape (`v` and one to four digits,
    0 to 9), otherwise None (NULL, empty or anything else). The field is
    the project's own text, and a trigger or a damaged project can put a
    note's private part or a participant's name in it, so a refusal or a
    warning repeats it only in QualCoder's form, as the log does
    (DESIGN_lock_2.md, section 3; built with not presuming QualCoder,
    piece 7, v0.15.0)."""
    if isinstance(version, str) and _VERSION_IN_FORM_RE.fullmatch(version):
        return version
    return None


# What the answers that describe a project give for a schema value that is
# not in QualCoder's form (ruling 77, 14 October 2026).
VERSION_NOT_IN_FORM = "not in QualCoder's form"


def version_for_details(version: Any) -> Optional[str]:
    """A project's `databaseversion` as the answers that describe the
    project report it (`select_project`, `get_current_project`,
    `get_project_summary` and the project's information resource): the
    value when `_version_for_answer` lets an answer repeat it, None when
    the field is NULL (there is nothing to repeat), and otherwise the fixed
    phrase `VERSION_NOT_IN_FORM`. The field is the project's own text, so
    these answers take the same care as the log and the refusals (ruling
    77); nothing Exegete decides depends on the value."""
    if version is None:
        return None
    said = _version_for_answer(version)
    return said if said is not None else VERSION_NOT_IN_FORM


def error_label(error: BaseException) -> str:
    """Any error as a log line may carry it: its kind and a short name,
    never its message (v0.14, one rule for every log line).

    A SQLite error, or one raised while handling it, is labelled by
    `sqlite_error_label`. An `OSError` is its class and the symbolic
    name of its errno (`PermissionError EACCES`), because its message
    names the file, and a path carries the project folder's name, which
    in a single-case study is the participant's. Anything else is its
    class alone.
    """
    for candidate in (error, error.__cause__, error.__context__):
        if isinstance(candidate, sqlite3.Error):
            return sqlite_error_label(candidate)
    if isinstance(error, OSError):
        name = errno.errorcode.get(error.errno) \
            if isinstance(error.errno, int) else None
        return (f"{type(error).__name__} {name}" if name
                else type(error).__name__)
    return type(error).__name__


def error_text(error: BaseException) -> str:
    """An error as an answer may carry it (v0.14): the errors this server
    raises (`ValueError`, `TypeError`, `RuntimeError` and their kinds) by
    their message, which it writes; a SQLite error, an `OSError` and any
    other kind as `error_label` gives it.

    SQLite's message is never used. A trigger in the project can make it
    whatever it computes from a row, a note's private part included, and
    a note or a name stored as bytes that are not UTF-8 makes Python's
    sqlite3 quote the whole value in it; either would reach the AI
    provider in an answer. A wrapper this server raises while handling a
    SQLite error carries the label, never the message, so its own
    message is safe to use. An error of another kind is not one this
    server raises, and nothing says its message is free of the
    project's text.
    """
    if isinstance(error, (sqlite3.Error, OSError)):
        return error_label(error)
    if isinstance(error, (ValueError, TypeError, RuntimeError)):
        return str(error)
    return error_label(error)


def _raise_query_error(e: sqlite3.Error, where: str, message: str,
                       error_type: type = RuntimeError) -> None:
    """Convert a sqlite3 error from a query into a typed, sanitised error.

    Locked databases get a distinct, actionable error; everything else is
    logged by its kind and SQLite's name for it, never its message (v0.14:
    a trigger or a note that is not UTF-8 can make the message a note),
    and re-raised as a generic sanitised RuntimeError, or as `error_type`
    (a RuntimeError of its own) for a caller that must tell it apart.
    """
    if isinstance(e, sqlite3.OperationalError) and _is_locked_error(e):
        raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
    logger.error("Database error in %s: %s", where, sqlite_error_label(e))
    raise error_type(message) from None

# Workspace configuration. Users should work in this folder to keep
# MCP-modified projects separate from originals.

# The variable that names another workspace (v0.14): the Claude Desktop
# extension's "folder for projects" setting fills it, because
# `~/Documents` is synced by iCloud (Desktop and Documents) and by
# OneDrive (Known Folder Move) on many researchers' computers, and a
# project folder that a sync service rewrites under the server is a
# risk to the data. Blank means not set.
WORKSPACE_ENV = names.SETTINGS["workspace"][0]
# Set to 1 by a host whose form always fills the workspace (the desktop
# extension, fix round 1): a blank value then stops the server instead
# of falling back to the standard workspace inside ~/Documents, the
# synced folder the setting exists to avoid.
WORKSPACE_REQUIRED_ENV = names.SETTINGS["workspace_required"][0]
# Both are read under either spelling (v0.14.1), through env_settings;
# a message names the spelling the host's configuration used.


def standard_workspace() -> Path:
    """`~/Documents/Exegete projects`: the workspace when
    EXEGETE_WORKSPACE is not set, resolved at call time (v0.14.1; until
    0.14.0, `earlier_standard_workspace()`)."""
    return Path.home() / "Documents" / names.WORKSPACE_FOLDER


def earlier_standard_workspace() -> Path:
    """`~/Documents/Qualcoder MCP Projects`, the workspace until 0.14.0.
    Never moved or emptied; the project listing still finds its projects,
    since it walks ~/Documents."""
    return Path.home() / "Documents" / names.OLD_WORKSPACE_FOLDER


def earlier_workspace_holds_projects() -> bool:
    """Whether the earlier workspace holds a project (a `*.qda` entry at
    its top level, where copies and new projects were made). Never
    raises: a folder that cannot be read counts as holding none."""
    try:
        with os.scandir(earlier_standard_workspace()) as entries:
            return any(entry.name.lower().endswith(".qda")
                       for entry in entries)
    except OSError:
        return False


def workspace_setting_problem() -> Optional[str]:
    """Why EXEGETE_WORKSPACE cannot be used, or None (also when it
    is not set). Checked at start-up, where a bad value stops the server,
    and again by `default_workspace`; the text names no path, as the
    other start-up errors do not."""
    workspace = env_settings.read("workspace")
    raw, name = workspace.value, workspace.name
    if raw is None or not raw.strip():
        required = env_settings.read("workspace_required")
        if (required.value or "").strip() == "1":
            return (f"{name} is empty, and this host requires a "
                    f"folder for projects ({required.name}=1): "
                    f"choose one in the host's settings (in Claude Desktop, "
                    f"the extension's Folder for projects). Exegete does "
                    f"not fall back to ~/Documents, which iCloud or OneDrive "
                    f"may sync.")
        return None
    try:
        given = Path(raw).expanduser()
    except (RuntimeError, ValueError):
        return (f"{name} is not a folder path Exegete can "
                f"use; check the folder in the host's configuration.")
    if not given.is_absolute():
        return (f"{name} must be a full path or one starting "
                f"with ~ (the home folder); a relative path would be read "
                f"from Exegete's own working folder. Check the folder "
                f"in the host's configuration.")
    return None


def default_workspace() -> Path:
    """The folder `copy_project_to_workspace` copies into and
    `create_project` creates in when none is given.

    The folder EXEGETE_WORKSPACE names, `~` expanded, when it is
    set and not blank; otherwise `standard_workspace()`. Either way it is
    resolved at CALL time. Until 0.12 this was a module constant computed
    once at import, so a process that redirected HOME afterwards, which
    is what the test sandbox does, still copied into the home the
    interpreter started with: the suite had deposited 93
    `test_project_<timestamp>.qda` folders in the researcher's own
    workspace before anyone noticed. A test that needs another folder
    redirects HOME or patches this function (the sandbox also clears the
    variable), and `tests/test_suite_hygiene.py` pins that the redirect
    takes effect. A value that is not a usable path raises ValueError
    (the server refuses to start with one, so this is the late guard).
    """
    problem = workspace_setting_problem()
    if problem is not None:
        raise ValueError(problem)
    raw = env_settings.value("workspace")
    if raw is None or not raw.strip():
        return standard_workspace()
    return Path(raw).expanduser()


def _detect_file_type(mediapath: str) -> str:
    """Detect file type from QualCoder mediapath prefix convention.

    QualCoder uses path prefixes to indicate file type:
    - NULL/empty: text created in QualCoder
    - /docs/ or docs: : imported/linked text document
    - /images/ or images: : image file
    - /audio/ or audio: : audio file
    - /video/ or video: : video file
    """
    if not mediapath:
        return "text"
    if mediapath.startswith('/docs/') or mediapath.startswith('docs:'):
        if mediapath.lower().endswith('.pdf'):
            return "pdf"
        return "text"
    if mediapath.startswith('/images/') or mediapath.startswith('images:'):
        return "image"
    if mediapath.startswith('/audio/') or mediapath.startswith('audio:'):
        return "audio"
    if mediapath.startswith('/video/') or mediapath.startswith('video:'):
        return "video"
    return "media"


# ----------------------------------------------------------------------------
# PDFs whose stored text cannot be read, searched or coded (v0.14 guard
# rails; PDF coding study, sections 3.1 and 8; owner ruling 7)
#
# QualCoder stores a PDF's text in `source.fulltext`, extracted at import.
# Two kinds of PDF source carry no usable text:
# - no text layer: QualCoder 4.0 imports a scanned PDF anyway and stores
#   one line break per page (manage_files.py:3301-3308 at pin 9bddf17);
#   the text is empty or only whitespace;
# - the PDF file itself: QualCoder 3.8.2, when pdfminer returned no text,
#   fell through to decoding the file as plain text (3.8.2
#   manage_files.py:2010-2020), so the row holds the PDF's bytes (a
#   4,323,940-character row with 102,993 NUL characters in the study).
#   Master repairs such a row in place with its PDF view's Restructure.
# Recognising the second is a HEURISTIC, named as one wherever it is
# reported: the PDF header '%PDF-' within the first 1,024 characters
# (where the PDF format allows it). A real text layer that quotes a PDF
# header near its start would be taken for one, and QualCoder 4.0's
# Restructure would not change it (its own extraction would quote the
# same header). NUL characters alone are no longer a sign (fix round 1):
# over 390 real PDFs (QA gate, `qa-brief-d-evidence/pdf/`) every one of
# 121 rows 3.8.2's fallback would store began with the header, while
# the only row with NULs and no header was a real text layer (two NULs
# from pdfminer in 14,210 characters of TeX Live's `inriafonts.pdf`);
# QualCoder 4.0 strips NULs as it extracts (pdf_utils.py:118). A PDF
# that is only partly scanned cannot be recognised without a PDF engine
# (study, 3.2), which this server does not have.
# ----------------------------------------------------------------------------
PDF_NO_TEXT_LAYER = "no_text_layer"
PDF_STORED_AS_TEXT = "pdf_file_stored_as_text"
PDF_HEADER_WINDOW = 1024

PDF_PROBLEM_MESSAGES = {
    PDF_NO_TEXT_LAYER: (
        "This PDF has no text layer (a scanned PDF, or pages that are "
        "images): no text was stored for it, so there is nothing "
        "here to read, search or code as text. To code its words, run OCR "
        "on the PDF outside Exegete (it bundles none) and "
        "import the result as a text file. (QualCoder, if you use it, can "
        "code it only by drawing areas in its PDF view.)"),
    PDF_STORED_AS_TEXT: (
        "QualCoder 3.8.2 appears to have stored this PDF file itself as "
        "its text (recognised by a heuristic: the PDF header near the "
        "start of the stored text), so the stored text is withheld here "
        "and this file is not searched, coded or linked to a case. To repair it in place, open the file in QualCoder 4.0's "
        "PDF view and accept 'Restructure' (the file keeps its id, "
        "attributes and case links). To code its words, run OCR on the "
        "PDF outside Exegete (it bundles none) and import "
        "the result as a text file."),
}


def pdf_text_problem(text: Any) -> Optional[str]:
    """Why a PDF source's stored text is unusable, or None.

    Call it only for a source `_detect_file_type` calls "pdf". Returns
    PDF_STORED_AS_TEXT (a heuristic, see above), PDF_NO_TEXT_LAYER, or
    None for a PDF with a text layer. A value stored as bytes (a damaged
    or hand-made row) is read as UTF-8 with replacement characters.
    """
    if text is None:
        return PDF_NO_TEXT_LAYER
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8", "replace")
    elif not isinstance(text, str):
        text = str(text)
    if "%PDF-" in text[:PDF_HEADER_WINDOW]:
        return PDF_STORED_AS_TEXT
    if not text.strip():
        return PDF_NO_TEXT_LAYER
    return None


def unusable_pdf_block(problem: str) -> Dict[str, Any]:
    """What a read or a refusal says about an unusable PDF."""
    return {
        "reason": problem,
        "recognised_by": ("heuristic" if problem == PDF_STORED_AS_TEXT
                          else "the stored text is empty or only "
                               "whitespace"),
        "message": PDF_PROBLEM_MESSAGES[problem],
    }


def unusable_pdf_link_refusal(name: Any, problem: str) -> str:
    """Why `link_file_to_case` refuses a PDF with no usable text (fix
    round 1): a whole-file link to it would carry the stored file, or
    nothing, as the case's text."""
    return (f"File '{name}' is a PDF with no usable text ({problem}), so "
            f"it is not linked to a case here: a case link covers a "
            f"file's text, and this file has none Exegete can use. "
            f"{PDF_PROBLEM_MESSAGES[problem]} QualCoder, if you use it, "
            f"can still link it to the case.")


def project_database_path(path: Path) -> Path:
    """select_project's rule of kind and name, which the project listing
    shares (v0.15.4): the data.qda of `path`, a path already resolved, as
    `validate_qda_path` resolves it, so that a link is judged where it
    leads. Read from the file system's own data; nothing is opened.

    Returns:
        The data.qda: inside `path`, a folder whose name ends in
        lower-case `.qda`, or `path` itself, the data.qda inside one

    Raises:
        FileNotFoundError: the folder holds no data.qda
        ValueError: any other kind or name, in select_project's words
    """
    # Handle different path formats. QualCoder can ONLY open a directory
    # whose name ends in lowercase '.qda' and that contains a 'data.qda'
    # SQLite file (QualCoder 3.8.2 __main__.py:306, 2635) — accepting
    # anything else (bare .qda files, uppercase .QDA) produces "projects"
    # QualCoder can never open.
    if path.is_dir():
        # Path is a directory - look for data.qda inside
        if path.suffix == '.qda':
            # This is a .qda project folder
            data_file = path / "data.qda"
            if not data_file.exists():
                raise FileNotFoundError(f"No data.qda file found in project folder: {path}")
            if not data_file.is_file():
                raise ValueError(f"data.qda exists but is not a file: {data_file}")
            path = data_file
        elif path.suffix.lower() == '.qda':
            raise ValueError(
                f"Project folder must have a lowercase .qda extension "
                f"(QualCoder cannot open '{path.name}')"
            )
        else:
            raise ValueError(f"Directory must have .qda extension: {path}")
    elif path.is_file():
        # Path is a file - only the data.qda inside a .qda project folder
        # is a valid QualCoder database
        if path.name != "data.qda":
            raise ValueError(
                f"Invalid file: must be the data.qda inside a .qda project "
                f"folder, got {path.name}"
            )
        if path.parent.suffix != '.qda':
            raise ValueError(
                f"data.qda must live inside a project folder ending in "
                f"lowercase .qda (got '{path.parent.name}')"
            )
    else:
        raise ValueError(f"Path is neither a file nor a directory: {path}")
    return path


def validate_qda_path(db_path: str) -> Path:
    """Validate that the path is a legitimate Qualcoder project.

    Qualcoder projects can be either:
    - A .qda folder containing data.qda file (standard structure)
    - A direct path to data.qda file

    Args:
        db_path: Path to validate (can be project folder or data.qda file)

    Returns:
        Resolved Path object to the data.qda file

    Raises:
        ValueError: If path is invalid
        FileNotFoundError: If database file doesn't exist
        ProjectFileKindError: If a side file of SQLite's beside the
            database is not a regular file (v0.15.1), before SQLite
            opens anything
    """
    try:
        # Resolve to absolute path, following symlinks
        path = Path(db_path).resolve(strict=False)
    except (OSError, RuntimeError) as e:
        raise ValueError(f"Invalid path: {e}")

    # Check if path exists
    if not path.exists():
        raise FileNotFoundError(f"Path not found: {path}")

    path = project_database_path(path)

    # SQLite's side files, looked at before SQLite opens them (v0.15.1):
    # a named pipe there would make every open wait for ever
    odd = odd_database_side_file(path)
    if odd is not None:
        raise ProjectFileKindError(odd)

    # Basic SQLite validation (read-only check)
    conn = None
    try:
        conn = sqlite3.connect(_sqlite_ro_uri(path), uri=True)
        cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1")
        cursor.fetchone()
    except sqlite3.OperationalError as e:
        # A locked database is NOT corrupted: report it distinctly
        if _is_locked_error(e):
            raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
        raise DatabaseOpenError(
            f"Cannot open SQLite database: {sqlite_error_label(e)}")
    except sqlite3.DatabaseError as e:
        raise DatabaseOpenError(
            f"Invalid or corrupted SQLite database: {sqlite_error_label(e)}")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    return path


def normalize_coder(coder: Optional[str]) -> Optional[str]:
    """Normalise an explicit coder filter: None or blank means no filter.

    QualCoder 4.0's own AI strips coder names and drops empty ones
    before choosing the base table over the visible view (ai_chat.py at
    pin 9bddf17), so a blank coder must read the visible view exactly
    like an absent one rather than filter the base tables by owner ''.
    A non-string value passes through for validate_string to reject
    (QA round 1, F10).
    """
    if coder is None:
        return None
    if isinstance(coder, str):
        stripped = coder.strip()
        return stripped if stripped else None
    return coder


def validate_limit(limit: int, max_limit: int = MAX_LIMIT) -> int:
    """Validate and cap limit parameter.

    Args:
        limit: Requested limit
        max_limit: Maximum allowed limit

    Returns:
        Validated limit value

    Raises:
        ValueError: If limit is invalid
    """
    if not isinstance(limit, int):
        raise TypeError(f"Limit must be an integer, got {type(limit).__name__}")

    if limit < 1:
        raise ValueError(f"Limit must be positive, got {limit}")

    if limit > max_limit:
        logger.warning(f"Limit {limit} exceeds maximum {max_limit}, capping to {max_limit}")
        return max_limit

    return limit


MAX_STRING_LENGTH = 10000  # Maximum allowed string length for user inputs
MAX_TEXT_CONTENT_LENGTH = 1_000_000  # Maximum text content for file import (approx 1MB)
# Journal titles: QualCoder restricts to letters/digits/underscore/space/hyphen
# (journals.py:662 and :787, ^[\ \w-]+$). QualCoder's validator is PCRE2
# whose \w is
# ASCII-only, so re.ASCII keeps us from accepting names (e.g. accented or CJK
# letters) that the GUI would refuse (QA5-2).
JOURNAL_NAME_RE = re.compile(r"^[ \w-]+$", re.ASCII)


def _reject_if_too_long(value: str, param_name: str,
                        max_length: int = MAX_TEXT_CONTENT_LENGTH) -> None:
    """Reject an over-length write instead of silently truncating it.

    validate_string() truncates at MAX_STRING_LENGTH, which is fine for
    short identifiers but would silently corrupt a long memo/journal on
    round-trip (QualCoder imposes no length limit). Memo/journal WRITES use
    this to fail loudly instead (memos-journals.md §6.7).
    """
    if len(value) > max_length:
        raise ValueError(
            f"{param_name} is too long ({len(value)} characters; limit "
            f"{max_length}). Shorten it rather than have it silently truncated."
        )


def validate_string(value: str, param_name: str = "value",
                    max_length: int = MAX_STRING_LENGTH) -> str:
    """Validate a string parameter.

    Args:
        value: The string to validate
        param_name: Parameter name for error messages
        max_length: Maximum allowed length (default: MAX_STRING_LENGTH)

    Returns:
        The validated (and possibly truncated) string

    Raises:
        TypeError: If not a string
    """
    if not isinstance(value, str):
        raise TypeError(f"{param_name} must be a string, got {type(value).__name__}")

    if len(value) > max_length:
        logger.warning(
            f"{param_name} length {len(value)} exceeds maximum {max_length}, truncating"
        )
        return value[:max_length]

    return value


# QualCoder 4.0's built-in assistant writes under this exact string
# (ai_mcp_server.py:85 at 9bddf17). Defined here, the layer with no
# internal dependencies, and re-exported by project_settings, so ONE
# constant describes that assistant (H3) without a circular import.
KNOWN_AI_ASSISTANT_OWNER = "AI Agent"

# The line that marks a coding the researcher dictated: the first line
# of its memo, which apply_codings writes for an item recorded with
# dictated set to true (the owner's wording, 24 December 2026). The
# current wording comes first. A wording that has reached any build
# given to anyone is never removed, and a new one goes first, so the
# codings marked before keep counting. Defined here, with the helpers
# below, so the apply, set_memo's guard, the counts and the comparison of
# codings read one definition.
DICTATED_MARKS = ("Dictated code",)


def is_dictated(memo: Any) -> bool:
    """Whether a coding's memo is marked as dictated.

    True when the memo, as text, equals one of DICTATED_MARKS, or begins
    with one followed by a line break ("\\n" or "\\r"), letter case as
    written. Anything that is not text is not marked. dictated_sql is
    the same test in SQL.
    """
    return _marked_with(memo) is not None


def _marked_with(memo: Any) -> Optional[str]:
    """The wording of DICTATED_MARKS a memo is marked with, as is_dictated
    reads it, or None."""
    if not isinstance(memo, str):
        return None
    for mark in DICTATED_MARKS:
        if memo == mark or memo.startswith((mark + "\n", mark + "\r")):
            return mark
    return None


# Characters that show nothing, set aside when a line is read as the mark
# (v0.15.5): the byte order mark and the zero-width characters
_UNSEEN_BESIDE_A_MARK = dict.fromkeys(map(ord, "\ufeff\u200b\u200c\u200d"
                                                "\u2060"))


def dictated_mark_lines(text: Any) -> List[Tuple[int, str]]:
    """The lines of a text that a person reads as the line marking a
    coding, each as (its index among the text's lines, the line as
    written).

    A text's lines are those str.splitlines finds (a lone "\\r"
    included). A line reads as the mark when, with the byte order mark
    and the zero-width characters removed, every white-space character
    (a no-break space included) made a space, runs of spaces made one,
    the ends trimmed and letter case set aside, it is one of
    DICTATED_MARKS alone, or followed, after any spaces, by a character
    that is neither a letter nor a digit: so "Dictated code." and
    "Dictated code: she said so" read as the mark, and "Dictated codes",
    "Dictated code names differ" and "a dictated code, as she said" do
    not. Anything that is not text has none.
    """
    if not isinstance(text, str):
        return []
    marks = [mark.casefold() for mark in DICTATED_MARKS]
    found: List[Tuple[int, str]] = []
    for index, line in enumerate(text.splitlines()):
        read = " ".join(line.translate(_UNSEEN_BESIDE_A_MARK).split()
                        ).casefold()
        for mark in marks:
            rest = read[len(mark):].lstrip(" ")
            if read.startswith(mark) and not (rest and rest[0].isalnum()):
                found.append((index, line))
                break
    return found


def has_dictated_mark(text: Any) -> bool:
    """Whether one of a text's own lines reads as the line that marks a
    coding, as dictated_mark_lines finds such lines (v0.15.5: the
    wording alone or followed by a character that is neither a letter
    nor a digit, white space, characters that show nothing and letter
    case set aside). The two words inside a sentence pass. It is true of
    every text is_dictated reads as marked, so a reason it passes cannot
    give a memo read as marked.
    """
    return bool(dictated_mark_lines(text))


def dictated_sql(alias: str = "ct") -> Tuple[str, List[Any]]:
    """is_dictated in SQL, for a query on code_text under ``alias``.

    Returns the condition and its parameters: one
    ``(COALESCE(memo,'') = ? OR substr(COALESCE(memo,''),1,?) IN (?,?))``
    per wording, joined by OR. NULL is not marked; a BLOB or a number
    never equals text, so neither is marked, as in is_dictated.
    """
    if not isinstance(alias, str) or not alias.isidentifier():
        raise ValueError("alias must be an SQL identifier")
    memo = f"COALESCE({alias}.memo, '')"
    clauses: List[str] = []
    params: List[Any] = []
    for mark in DICTATED_MARKS:
        clauses.append(f"({memo} = ? OR substr({memo}, 1, ?) IN (?, ?))")
        params.extend([mark, len(mark) + 1, mark + "\n", mark + "\r"])
    return "(" + " OR ".join(clauses) + ")", params


def _group_takes(group: str, dictated: Any) -> bool:
    """Whether a side of compare_coders whose group is `group` takes a
    coding, `dictated` being dictated_sql's column for it (v0.15.5):
    "all" takes every coding, "dictated" the marked, "ai_assisted" the
    rest."""
    return group == "all" or (group == "dictated") == bool(dictated)


def ai_split_sql(ai_names: Sequence[str], counted: str,
                 distinct: bool = False) -> Tuple[str, List[Any]]:
    """The AI-assisted share of a count of codings under the alias ``ct``,
    as two more columns of the count's own SELECT (v0.15.5).

    ``ai_assisted`` counts the rows whose owner is one of ``ai_names`` and
    whose memo is not marked as dictated (dictated_sql); ``dictated`` the
    rows whose owner is one of them and whose memo is. Each counts
    ``counted``, what the count itself counts (``s.id``, or ``ct.ctid``
    with ``distinct``), so a part counts only rows the count counts and
    the two together never pass it. Returns the two columns, each after a
    comma, and their parameters in the statement's order; nothing when no
    name is given.
    """
    names = [ai_names] if isinstance(ai_names, str) else list(ai_names)
    if not names:
        return "", []
    owners = "ct.owner IN (" + ", ".join("?" for _ in names) + ")"
    marked, marked_params = dictated_sql("ct")
    count = "COUNT(DISTINCT " if distinct else "COUNT("
    sql = (f", {count}CASE WHEN {owners} AND NOT {marked} "
           f"THEN {counted} END) AS ai_assisted"
           f", {count}CASE WHEN {owners} AND {marked} "
           f"THEN {counted} END) AS dictated")
    return sql, [*names, *marked_params, *names, *marked_params]


# set_memo's two refusals on a coding's memo (v0.15.5), {mark} the
# wording concerned: on a coding marked as dictated, a memo that would
# not be stored marked; on any other coding, a memo that would be stored
# marked, or that adds a line read as the mark, or moves one to the
# first line. Fixed words, with no memo text, so the refusal tells
# nothing of the memo. Here, as hidden_coder_refusal is, since texts.py
# imports this module
DICTATED_MEMO_KEEP = (
    "Nothing was written: this coding's memo begins with the line "
    "\"{mark}\", which marks it as dictated by the researcher. Begin the "
    "new memo with that line, exactly as it is, followed by a line break.")
DICTATED_MEMO_ADD = (
    "Nothing was written: this coding's memo does not begin with the line "
    "\"{mark}\", which marks a coding as dictated by the researcher. "
    "set_memo never adds that line, or a line that reads like it, and "
    "never moves one to the first line: keep any such line the memo "
    "already holds exactly as it is, and add none.")


def _dictated_memo_refusal(stored: Any, memo: str) -> Optional[str]:
    """set_memo's guard on a coding's memo (v0.15.5): the refusal, or
    None when the memo may be written.

    It reads the memo set_memo will store, merge_public_memo of the
    stored memo and the new one, as the write computes it. On a coding
    whose stored memo is_dictated, DICTATED_MEMO_KEEP when the memo to be
    stored would not be read as marked. On any other coding,
    DICTATED_MEMO_ADD when it would be, or when a line of the new memo's
    public part that dictated_mark_lines finds is not, as written, a
    line of the stored memo's public part, or is its first line without
    being that part's first line: a line of the researcher's that reads
    like the mark stays as it is, and none is added or moved to the top.
    """
    to_store = merge_public_memo(stored, memo)
    mark = _marked_with(stored)
    if mark is not None:
        if is_dictated(to_store):
            return None
        return DICTATED_MEMO_KEEP.format(mark=mark)
    refusal = DICTATED_MEMO_ADD.format(mark=DICTATED_MARKS[0])
    if is_dictated(to_store):
        return refusal
    held = extract_ai_memo(stored).splitlines()
    for index, line in dictated_mark_lines(extract_ai_memo(memo)):
        if line not in held or (index == 0 and held[:1] != [line]):
            return refusal
    return None


# Coder names appear in every coding row and in QualCoder's coder lists;
# 80 characters is generous for a display name and short enough to keep
# those lists readable (P1-2).
MAX_CODER_NAME_LENGTH = 80

# The two format characters a name may contain. Category Cf is refused
# AS A CLASS, and these two are the exception, because they carry
# orthographic meaning: U+200C ZWNJ and U+200D ZWJ are required in
# Persian and Indic spelling (and in emoji sequences), where leaving
# them out spells a different word (S-H2).
#
# Everything else in Cf is refused. The rule used to be a hand-listed
# bidi set, which accepted 161 of Unicode 15.1's 170 format characters,
# 34 of them in the BMP; three of those, U+061C ARABIC LETTER MARK,
# U+200E LEFT-TO-RIGHT MARK and U+200F RIGHT-TO-LEFT MARK, are in
# Unicode's own Bidi_Control set, so the docstring below and the README
# sentence that both promised "no bidirectional formatting characters"
# were false as written. The rest are as bad for the purpose the
# configurable name exists to serve: U+FEFF, U+200B and U+2060 render as
# nothing at all, so a name carrying one is INDISTINGUISHABLE from the
# researcher's own in QualCoder's coder list, its visibility toggle, its
# reports and this server's comparison tool, and attribution is the
# whole point of the setting (fix round 4).
#
# Deliberately NOT done here: Unicode normalisation. NFC and NFD
# spellings of one name remain two owners, because `coder_names.name` is
# TEXT UNIQUE under SQLite's binary collation and QualCoder compares the
# bytes; normalising on our side would write a row QualCoder's own
# dialogs would not match.
_ORTHOGRAPHIC_FORMAT_CHARS = frozenset("‌‍")  # ZWNJ, ZWJ


def forbidden_display_char(value: str) -> Optional[str]:
    """Name the first class of forbidden character in `value`, or None.

    One rule, used for coder names, for the notes stored beside them and
    for the MRU path hint: text this server echoes into a conversation or
    writes into an `owner` column must be plain, visible, single-line.
    """
    for ch in value:
        cat = unicodedata.category(ch)
        if cat == "Cc":
            return "control characters (newlines, tabs or similar)"
        if cat in ("Zl", "Zp"):
            return "line or paragraph separator characters"
        if cat == "Cf" and ch not in _ORTHOGRAPHIC_FORMAT_CHARS:
            return ("invisible formatting characters (bidirectional "
                    "controls, zero-width spaces and the like)")
    return None


def _forbidden_coder_name_char(name: str) -> Optional[str]:
    """Name the first class of forbidden character in a coder name, or None."""
    return forbidden_display_char(name)


# The names of codes, categories and cases (v0.15.3). A NEW name, one a
# create or a rename would write, may not hold a character no one sees
# on screen, and one that matches another name of its kind only once
# such characters are left out is refused (server._new_name_refusal and
# server._rename_collision); names already in a project are never
# checked, so they are read, listed and renamed as they are.
#
# The characters: controls (Cc), format characters (Cf) and lone
# surrogates (Cs), by the running interpreter's tables, and Unicode's
# Default_Ignorable_Code_Point, by the pseudonymiser's table, which is
# one Unicode version on every interpreter (pseudonymise.py,
# DEFAULT_IGNORABLE_RANGES). Two kinds are kept where they shape the
# characters beside them: U+200C and U+200D between two characters
# outside ASCII that are themselves kept (Persian and Indic spelling,
# emoji sequences), and a variation selector, or the Mongolian vowel
# separator, straight after a visible character outside ASCII (a CJK
# variant, a symbol's emoji form, a Mongolian letter's form). A name of
# such characters alone is refused at its first, which has nothing
# before it.
NAME_JOINERS = frozenset("\u200c\u200d")       # ZWNJ, ZWJ
NAME_SELECTOR_RANGES = (
    (0x180B, 0x180F),      # the Mongolian free variation selectors and
                           # the Mongolian vowel separator between them
    (0xFE00, 0xFE0F),      # VARIATION SELECTOR-1 to -16
    (0xE0100, 0xE01EF),    # VARIATION SELECTOR-17 to -256
)


# The controls (category Cc) and the lone surrogates (Cs), which are
# fixed ranges in every Unicode version
_NAME_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")


def _name_selector(code_point: int) -> bool:
    return any(low <= code_point <= high
               for low, high in NAME_SELECTOR_RANGES)


def _unseen_in_name(name: str) -> List[Tuple[int, bool]]:
    """Each character of `name` that no one sees on screen, as (its
    index, whether the rule above keeps it there), in order."""
    if name.isascii():
        # In ASCII such characters are the controls alone, which are
        # exactly the characters str.isprintable refuses there
        if name.isprintable():
            return []
        return [(index, False) for index, ch in enumerate(name)
                if not ch.isprintable()]
    from . import pseudonymise
    # Most names hold none: two searches, the controls and the lone
    # surrogates, then the pseudonymiser's own class of the ignorable
    # table and category Cf, find that faster than a look at each
    # character, which a duplicate check makes for every row it reads
    if _NAME_CONTROLS.search(name) is None and \
            pseudonymise._unseen_pattern().search(name) is None:
        return []
    unseen = [unicodedata.category(ch) in ("Cc", "Cf", "Cs")
              or pseudonymise.is_default_ignorable(ord(ch)) for ch in name]
    kept: List[bool] = []
    found: List[Tuple[int, bool]] = []
    last = len(name) - 1
    for index, ch in enumerate(name):
        if not unseen[index]:
            kept.append(True)
            continue
        keep = False
        if ch in NAME_JOINERS:
            keep = (0 < index < last
                    and ord(name[index - 1]) > 0x7F and kept[index - 1]
                    and ord(name[index + 1]) > 0x7F
                    and not unseen[index + 1])
        elif _name_selector(ord(ch)):
            keep = (index > 0 and ord(name[index - 1]) > 0x7F
                    and not unseen[index - 1])
        kept.append(keep)
        found.append((index, keep))
    return found


def name_character_problem(value: str) -> Optional[Tuple[int, str]]:
    """The first character of a new code, category or case name that no
    one sees on screen and the rule above does not keep, as (its
    position, counting from 1, and its code, such as "U+200B"), or None.

    `value` is the name as normalize_name leaves it, so a tab or a line
    break between two words is a space by then, as it is in the name
    stored."""
    for index, keep in _unseen_in_name(value):
        if not keep:
            return index + 1, f"U+{ord(value[index]):04X}"
    return None


def name_without_refused(value: str) -> str:
    """`value` without the characters name_character_problem refuses,
    its spacing normalised again: what a refusal offers instead."""
    drop = {index for index, keep in _unseen_in_name(value) if not keep}
    return normalize_name("".join(ch for index, ch in enumerate(value)
                                  if index not in drop))


def name_shown_with_codes(value: Any) -> str:
    """`value` with each character no one sees on screen written as its
    code in angle brackets ("Cop<U+200B>ing"), for a refusal's words; a
    value that is not text is shown as ''."""
    if not isinstance(value, str):
        return ""
    unseen = {index for index, _ in _unseen_in_name(value)}
    if not unseen:
        return value
    return "".join(f"<U+{ord(ch):04X}>" if index in unseen else ch
                   for index, ch in enumerate(value))


def visible_name_key(value: Any) -> str:
    """The duplicate-name rule's key with every character no one sees on
    screen left out, the joiners and selectors the rule above keeps
    included: two names with one such key look the same in every list.

    In this order: normalize_name, so that a tab between two words is a
    space and never joins them ("Coping\\tStrategies" keys as "coping
    strategies"); then the removal; then name_key, which normalises the
    spacing again and applies NFC after the removal, so that "e", U+200B
    and U+0301, which NFC leaves as they are, key as "é"."""
    name = normalize_name(value)
    drop = {index for index, _ in _unseen_in_name(name)}
    if drop:
        name = "".join(ch for index, ch in enumerate(name)
                       if index not in drop)
    return name_key(name)


# Attribute names (v0.15.4) follow the rule above on characters no one
# sees, but are compared exactly, by Exegete and by QualCoder's own
# dialogs: letter case, spacing and Unicode form are kept, and so is the
# name as stored, its outer spaces stripped and nothing else. A tab or a
# line break inside a new attribute name is refused as a control, since
# the name keeps its spacing as typed.
def attribute_name_without_unseen(value: Any, kept_too: bool = True) -> str:
    """`value` without its outer spaces and without the characters no one
    sees on screen: every one of them, kept or not, for the key two
    attribute names are compared by (two names with one key look the
    same in every list), or only those the rule refuses when `kept_too`
    is false, for what a refusal offers instead. '' for a value that is
    not text."""
    if not isinstance(value, str):
        return ""
    drop = {index for index, keep in _unseen_in_name(value)
            if kept_too or not keep}
    if drop:
        value = "".join(ch for index, ch in enumerate(value)
                        if index not in drop)
    return value.strip()


# File names (v0.13, rename dossier 3.3, items 1 to 4): one rule set for
# every file name this server writes, shared by import_text_file and
# rename_file. QualCoder's own rename dialog checks only that the name is
# not exactly an existing one (add_item_name.py:72-82 at 9bddf17; :74-84
# at 3.8.2), but QualCoder then joins the name into paths (delete, export,
# text replacement, the REFI-QDA export) and writes it as a file name on
# export, with suffixes (a text with no stored path is exported as
# '<name>.txt'). 200 bytes in UTF-8 leaves room for those suffixes under
# the usual 255-byte file-name limit, and keeps a paging cursor that
# carries the name under its 1,024-character cap: the cursor's worst case
# comes from two-byte and four-byte letters, which reach 200 bytes at or
# under 100 characters, so a limit in characters would add nothing to
# either reason (fix round 1, QA-1: 200 ASCII characters make a
# 393-character cursor). There is no limit in characters.
MAX_FILE_NAME_BYTES = 200


def file_name_is_invalid_upstream(name: Any) -> bool:
    """QualCoder master's own test for an invalid file name.

    Manage Files renames such a file to `unnamed_file_<id>` at every
    table load (manage_files.py:1963-1971 at 9bddf17), transcribed:
    `name.strip('.') == '' or name.strip() == ''`.
    """
    if not isinstance(name, str):
        return False
    return name.strip('.') == '' or name.strip() == ''


# Names Windows cannot store as a file (fix round 1, S-2 and S-1): a
# project travels between machines, and QualCoder's Manage Files export
# opens `<export folder>/<entry name>` with no handler (master
# manage_files.py:3484-3549), so on Windows such a name fails part-way
# through an export or, for a device name, writes to the device. Win32
# also drops a trailing dot or space from a name, so `x.docx.` would stand
# for another file's `x.docx` there. Microsoft's reserved device names,
# as stems with any extension, in any letter case; its list includes the
# digit 0, the superscript digits 1 to 3, and the console names CONIN$
# and CONOUT$ (fix round 2, R1-6; Python 3.13's ntpath.isreserved
# reserves them too).
_WINDOWS_FORBIDDEN_CHARACTERS = frozenset('<>|?*"')
_WINDOWS_DEVICE_STEMS = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{port}{digit}" for port in ("COM", "LPT")
       for digit in "0123456789\u00b9\u00b2\u00b3"})


def windows_name_rule(name: str) -> Optional[str]:
    """Which Windows rule `name` breaks, or None: "windows_characters"
    (< > | ? * or \"), "windows_ending" (a trailing dot or space) or
    "windows_device" (a device name as the stem, any extension)."""
    if any(ch in _WINDOWS_FORBIDDEN_CHARACTERS for ch in name):
        return "windows_characters"
    if name.endswith(('.', ' ')):
        return "windows_ending"
    if name.split('.')[0].rstrip(' ').upper() in _WINDOWS_DEVICE_STEMS:
        return "windows_device"
    return None


_WINDOWS_FILE_NAME_TEXT = {
    "windows_characters": (
        "A file name must not contain < > | ? * or \" (Windows cannot "
        "store them, and QualCoder's export writes the name as a file)."),
    "windows_ending": (
        "A file name must not end with a dot or a space (Windows drops "
        "them, so there the name would stand for another file)."),
    "windows_device": (
        "A file name must not be a Windows device name (CON, PRN, AUX, "
        "NUL, CONIN$, CONOUT$, COM0 to COM9, LPT0 to LPT9, or COM or LPT "
        "followed by a superscript 1, 2 or 3, with any extension): "
        "Windows cannot store it as a file."),
}


def windows_name_problem(name: str) -> Optional[str]:
    """Why Windows cannot store `name` as a file, or None."""
    rule = windows_name_rule(name)
    return None if rule is None else _WINDOWS_FILE_NAME_TEXT[rule]


def file_name_rule(name: str) -> Optional[Tuple[str, Any]]:
    """The first file-name rule `name` breaks, as (rule, detail), or None.

    One rule set with two wordings: `file_name_problem` words it for a
    file, and `new_project.project_name_problem` for a project folder
    (v0.14), so the two cannot drift apart. The rules, in order: "empty"
    (empty, spaces only or dots only); "invisible" (detail: the class of
    character, from forbidden_display_char); "surrogate"; "path" ('/',
    '\\', '..' or ':'); the three Windows rules of windows_name_rule;
    "too_long" (detail: the size in bytes, over MAX_FILE_NAME_BYTES).
    """
    if file_name_is_invalid_upstream(name):
        return ("empty", None)
    bad = forbidden_display_char(name)
    if bad is not None:
        return ("invisible", bad)
    if any(unicodedata.category(ch) == "Cs" for ch in name):
        return ("surrogate", None)
    if '/' in name or '\\' in name or '..' in name or ':' in name:
        return ("path", None)
    windows = windows_name_rule(name)
    if windows is not None:
        return (windows, None)
    size = len(name.encode("utf-8"))
    if size > MAX_FILE_NAME_BYTES:
        return ("too_long", size)
    return None


def file_name_problem(name: str) -> Optional[str]:
    """The first reason `name` may not be a file name, or None.

    `name` is the candidate as it will be stored: stripped at both ends
    and NFC-normalised by the caller. Refused, in this order: empty,
    spaces only or dots only (QualCoder master's own invalid-name test);
    control, line or paragraph separator and invisible format characters
    (forbidden_display_char, with its two orthographic exceptions); an
    unpaired surrogate, which SQLite cannot store as text; the path
    characters '/', '\\', '..' and ':'; a name Windows cannot store
    (windows_name_problem: < > | ? * ", a trailing dot or space, a device
    name); over MAX_FILE_NAME_BYTES bytes in UTF-8. Refused, never
    truncated. The rules are `file_name_rule`'s.
    """
    broken = file_name_rule(name)
    if broken is None:
        return None
    rule, detail = broken
    if rule == "empty":
        return ("A file name must not be empty, spaces only or dots only "
                "(QualCoder itself renames such a file unnamed_file_<id>).")
    if rule == "invisible":
        return f"A file name must not contain {detail}."
    if rule == "surrogate":
        return ("A file name must not contain an unpaired surrogate "
                "character.")
    if rule == "path":
        return ("A file name must not contain path separators ('/' or "
                "'\\'), '..' or ':', because QualCoder joins the name into "
                "file paths.")
    if rule in _WINDOWS_FILE_NAME_TEXT:
        return _WINDOWS_FILE_NAME_TEXT[rule]
    return (f"A file name must be at most {MAX_FILE_NAME_BYTES} bytes "
            f"in UTF-8 (this one has {detail}).")


def refi_declared_text_type(name: str) -> str:
    """The file type QualCoder's REFI-QDA export declares for a text with
    no stored path, read from its entry name (refi.py:3160-3168 at
    9bddf17, transcribed): the text after the last dot, 'txt' when there
    is no dot, and 'txt' for 'transcribed'. A type other than 'txt' in
    any letter case is declared as a rich-text file (:2600-2606)."""
    suffix = name.split('.')[-1] if '.' in name else 'txt'
    return 'txt' if suffix == 'transcribed' else suffix


def stored_path_extension(mediapath: Optional[str]) -> str:
    """The extension of a stored path's last component ('.mp3'), or ''.
    Both separators are read, so a linked Windows path works too."""
    if not mediapath:
        return ''
    last = re.split(r"[\\/]", mediapath)[-1]
    return '.' + last.rsplit('.', 1)[1] if '.' in last else ''


# The operators QualCoder writes into a saved display's rows (master
# manage_files.py:1169, :1176, :1183; 3.8.2 :591, :601, :615).
_SAVED_DISPLAY_OPERATORS = ("=", "like", "hide")


def saved_display_values(tblrows: Any) -> List[str]:
    """What a saved Manage Files display is read for (fix round 2, R2-1;
    fix round 3, B-1, B-2, B-8). QualCoder saves its rows joined by two
    tabs, each row '<column>\t<operator>\t<value>' (master
    manage_files.py:752, :1169, :1176, :1183; 3.8.2 :191, :591, :601,
    :615). When every row has exactly that shape, only the values are
    read, so the column names and operators ('Case', 'Name', 'like',
    'hide') are never read as a label. Anything else is read whole, the
    conservative reading: QualCoder itself writes rows it cannot split
    back, a value that begins with a tab or holds two tabs in a row, and
    3.8.2 writes a cancelled 'like' row with an empty value."""
    if not isinstance(tblrows, str):
        return []
    values = []
    for row in tblrows.split("\t\t"):
        parts = row.split("\t")
        if len(parts) != 3 or not parts[0] or not parts[2] or \
                parts[1] not in _SAVED_DISPLAY_OPERATORS:
            return [tblrows]
        values.append(parts[2])
    return values


# The operators QualCoder offers for a saved filter's condition (master
# report_attributes.py:710-712; 3.8.2 the same lines): a condition with
# any other word there is not in QualCoder's shape (fix round 4, F3B-3).
_SAVED_FILTER_OPERATORS = ("<", ">", "<=", ">=", "=", "!=", "in", "not in",
                           "between", "like")
# The two attribute types a condition carries (master
# report_attributes.py:44, :292, :301; 3.8.2 :45, :291, :300): a
# condition with any other word there is not in QualCoder's shape
# (v0.15.3)
_SAVED_FILTER_TYPES = ("character", "numeric")

# A saved filter longer than this is read whole rather than parsed: a
# filter QualCoder saves is a few hundred characters, and literal_eval's
# cost grows with its input.
SAVED_FILTER_PARSE_LIMIT = 20_000


def saved_filter_values(text: Any) -> List[str]:
    """The values a saved attribute filter compares with (R2-1).
    QualCoder saves the text of a Python list (master
    report_attributes.py:139-161, :265-310): a first item
    ['BOOLEAN_OR'] or ['BOOLEAN_AND'], then one
    [name, 'case' or 'file', type, operator, [values]] per condition,
    character values in single quotes (3.8.2 report_attributes.py:147,
    :269-309, the same). When the text has exactly that shape (the
    second item 'case' or 'file', the operator one of QualCoder's, the
    name text, the type one of QualCoder's two, 'character' or 'numeric'
    (master report_attributes.py:44, :292, :301; 3.8.2 :45, :291, :300;
    v0.15.3), the values a list of text; fix round 4,
    F3B-3), only the values are read, so QualCoder's own words (BOOLEAN_OR, AND, case,
    character, like) are never read as a label. Anything else, a list of
    another shape included, is read whole, the conservative reading
    (fix round 3, B-2)."""
    if not isinstance(text, str):
        return []
    if len(text) > SAVED_FILTER_PARSE_LIMIT:
        return [text]
    try:
        parsed = ast.literal_eval(text)
    except (ValueError, SyntaxError, MemoryError, RecursionError,
            TypeError):
        return [text]
    if not (isinstance(parsed, list) and parsed and
            parsed[0] in (["BOOLEAN_OR"], ["BOOLEAN_AND"])):
        return [text]
    values: List[str] = []
    for item in parsed[1:]:
        if not (isinstance(item, list) and len(item) == 5
                and all(isinstance(part, str) for part in item[:4])
                and item[1] in ("case", "file")
                and item[2] in _SAVED_FILTER_TYPES
                and item[3] in _SAVED_FILTER_OPERATORS
                and isinstance(item[4], list)
                and all(isinstance(value, str) for value in item[4])):
            return [text]
        for value in item[4]:
            if len(value) >= 2 and value[0] == value[-1] == "'":
                value = value[1:-1]
            values.append(value)
    return values


def sqlite_text_codec(encoding: Any) -> str:
    """The Python codec for the text encoding SQLite's `PRAGMA encoding`
    names (fix round 4, F3B-1): the bytes of `CAST(... AS BLOB)` are in
    the database's own encoding."""
    return {"UTF-16le": "utf-16-le", "UTF-16be": "utf-16-be",
            "UTF-16": "utf-16"}.get(encoding, "utf-8")


def documents_name_key(name: str) -> str:
    """How the strictest disk QualCoder may open a project on compares two
    file names (fix round 1, S-1): Unicode NFC, letter case folded
    (macOS and Windows fold it by default), and trailing dots and spaces
    dropped (Windows drops them)."""
    folded = unicodedata.normalize(
        "NFC", unicodedata.normalize("NFC", name).casefold())
    return folded.rstrip(". ")


def documents_clash_message(name: str, entry: Optional[str] = None) -> str:
    """The refusal for a text entry named after a file already in the
    project's documents/ folder (rename dossier 3.3, item 5)."""
    if entry is None or entry == name:
        held = f"a file called '{name}'"
    else:
        held = (f"'{entry}', which is the same file as '{name}' on a disk "
                f"that ignores letter case or drops a trailing dot or "
                f"space (macOS and Windows by default)")
    return (f"The project's documents folder already holds {held}. "
            f"QualCoder finds a text's stored copy there by the entry's "
            f"name when it deletes, exports or replaces the text, so it "
            f"would treat that file as this entry's. Choose another name.")


# The document on the setting (v0.15.5): a text file of its own for what
# the researcher tells the assistant in passing about the setting of the
# study, kept apart from interviews and from notes collected in the
# field. add_to_setting_document finds it by this exact name and creates
# it at the first entry with this memo; each entry goes at its end under
# a heading, its date and time as QualCoder writes a date, then whose
# words it holds.
SETTING_DOCUMENT_NAME = "The setting, as told to the assistant.txt"
SETTING_DOCUMENT_MEMO = (
    "What the researcher has told the assistant about the setting of the "
    "study, kept here with their agreement; not notes collected in the "
    "field. Each entry gives its date and time, and whether it holds the "
    "researcher's own words or the assistant's summary that they agreed.")
SETTING_HEADINGS = {
    "researcher": "in the researcher's own words:",
    "summary": "the assistant's summary, agreed by the researcher:",
}
_SETTING_HEADING_DATE_RE = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
_SETTING_LONE_SURROGATE_RE = re.compile("[\ud800-\udfff]")
_NOTHING_ADDED = " Nothing was added."
SETTING_WORDS_REFUSAL = (
    'words must be "researcher" (the researcher\'s own words, copied '
    'unchanged) or "summary" (your summary of what they said, which they '
    'have agreed).' + _NOTHING_ADDED)
SETTING_EMPTY_REFUSAL = "entry must not be empty." + _NOTHING_ADDED
SETTING_ENTRY_TOO_LONG_REFUSAL = (
    "entry is longer than 1,000,000 characters." + _NOTHING_ADDED)
SETTING_SURROGATE_REFUSAL = (
    "entry must not contain an unpaired surrogate character, which a "
    "project cannot store as text." + _NOTHING_ADDED)
# A character past U+FFFF, as most emoji are, counts as two in
# QualCoder's window and as one in Exegete (position_safe): stored, it
# would set the places of codings apart in this document for good, since
# the document only grows.
SETTING_WIDE_CHARACTER_REFUSAL = (
    "entry holds a character beyond U+FFFF, such as an emoji, so if the "
    "project is opened in QualCoder, codings after it in the document "
    "would show shifted there. Offer the researcher the entry without it."
    + _NOTHING_ADDED)
SETTING_DOCUMENT_FULL_REFUSAL = (
    "The document on the setting would pass 1,000,000 characters with "
    "this entry. Ask the researcher whether to rename it (rename_file): "
    "the next entry then starts a new one." + _NOTHING_ADDED)
SETTING_NOT_ADDED_TO_REFUSAL = (
    f"A file named '{SETTING_DOCUMENT_NAME}' is in the project but is not "
    f"a file Exegete adds to (an imported document whose original is kept "
    f"in the project, a PDF, a picture, a recording, or a document kept "
    f"outside the project). Ask the researcher whether to rename it "
    f"(rename_file): the next entry then starts a new document."
    + _NOTHING_ADDED)
# A call whose answer never came back may be made again: the same entry
# under the same kind of heading at the document's end is refused, so
# that it is not stored twice
SETTING_REPEATED_REFUSAL = (
    "The document on the setting already ends with this entry, under the "
    "same kind of heading, which a call whose answer did not come back "
    "may have added: read the end of the document "
    "(read_file_with_codings) to see it." + _NOTHING_ADDED)


def setting_words(words: Any) -> Optional[str]:
    """`words` as add_to_setting_document reads it, "researcher" or
    "summary" (spaces and letter case aside), or None for anything
    else."""
    if isinstance(words, str) and words.strip().lower() in SETTING_HEADINGS:
        return words.strip().lower()
    return None


def setting_entry_as_stored(entry: Any) -> str:
    """An entry for the document on the setting as it is stored: a
    byte-order mark at its start removed and its line ends made "\\n", as
    import_text_file does, then its outer blank space removed.

    Raises:
        ValueError: the refusal, ending "Nothing was added."
        TypeError: an entry that is not text
    """
    if not isinstance(entry, str):
        raise TypeError("entry must be a string")
    text = entry[1:] if entry.startswith("\ufeff") else entry
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError(SETTING_EMPTY_REFUSAL)
    if len(text) > MAX_TEXT_CONTENT_LENGTH:
        raise ValueError(SETTING_ENTRY_TOO_LONG_REFUSAL)
    if _SETTING_LONE_SURROGATE_RE.search(text):
        raise ValueError(SETTING_SURROGATE_REFUSAL)
    if not position_safe(text):
        raise ValueError(SETTING_WIDE_CHARACTER_REFUSAL)
    return text


# The closing clause of every ending refusal (owner ruling of 2026-09-23,
# dossier question 1, option b): QualCoder's own Rename can still do it.
# v0.15.0 (not presuming QualCoder, piece 7): it says first that Exegete
# leaves a name's ending as it is, and why, in words true for a name that
# would gain, lose or swap an ending (documents review, round 1), and
# names QualCoder's Rename for those who use it.
_ENDING_STILL_POSSIBLE = (
    " Exegete leaves a name's ending as it is, to protect the project's "
    "links and exports. If you use QualCoder and the change is wanted "
    "all the same, its own Rename can make it (Manage Files, the name's "
    "right-click menu, \"Rename database entry\").")


def file_ending_problem(old: str, new: str, mediapath: Optional[str],
                        recording_names: Sequence[str],
                        earlier: Sequence[str] = ()) -> Optional[str]:
    """The ending rule of rename_file, or None: refuse only a change of an
    ending QualCoder acts on (owner ruling of 2026-09-23, option b).

    `recording_names` are the names of the recordings whose transcript
    link (av_text_id) points at this file; empty when it is no
    transcript. Every other name changes freely: a name with no
    recognised ending ('Thomas.Jones') has no rule.

    `earlier` are names this file had before (its stored file's own
    name): restoring an ending one of them had is not refused (the lead's
    ruling on QA-4), where the rule is about gaining an ending ('.pdf'
    either way, '.transcribed', a declared file type) or swapping a
    transcript's '.txt' and '.transcribed'. Losing both of a transcript's endings, or a media
    file's stored extension, is refused whatever came before, because
    that is the change that breaks QualCoder's link or export.
    """
    earlier = [e for e in earlier if isinstance(e, str)]
    if recording_names:
        endings = (".txt", ".transcribed")
        for ending in endings:
            if not old.endswith(ending) or new.endswith(ending):
                continue
            other = endings[1 - endings.index(ending)]
            if not new.endswith(other):
                return (f"This file is the transcript of "
                        f"'{recording_names[0]}', and its name must keep "
                        f"the ending '{ending}' exactly, letter case "
                        f"included: QualCoder 4.0 treats a transcript whose "
                        f"name does not end in '.txt' or '.transcribed' as a "
                        f"broken link, drops it, and gives the recording a "
                        f"new, empty transcript the next time it is opened."
                        + _ENDING_STILL_POSSIBLE)
            if not any(e.endswith(other) for e in earlier):
                # The swap keeps QualCoder 4.0's link (both endings pass
                # its test); what QualCoder acts on is the by-name
                # '.transcribed' pairing (fix round 1, QA-2).
                return (f"This file is the transcript of "
                        f"'{recording_names[0]}', and its name must keep "
                        f"the ending '{ending}': QualCoder's REFI-QDA export "
                        f"and file summary pair a recording with an entry "
                        f"ending in '.transcribed' by name, and export a "
                        f"'.transcribed' entry only as that pairing, so "
                        f"swapping '{ending}' for '{other}' changes how "
                        f"QualCoder exports and pairs this transcript."
                        + _ENDING_STILL_POSSIBLE)
    new_pdf = new.lower().endswith('.pdf')
    if old.lower().endswith('.pdf') != new_pdf and not any(
            e.lower().endswith('.pdf') == new_pdf for e in earlier):
        verb = "gain" if new_pdf else "lose"
        return (f"The name would {verb} the ending '.pdf': QualCoder's "
                f"REFI-QDA export decides from that ending whether a "
                f"document is exported as a PDF." + _ENDING_STILL_POSSIBLE)
    if (new.endswith('.transcribed') and not old.endswith('.transcribed')
            and not any(e.endswith('.transcribed') for e in earlier)):
        return ("The name would gain the ending '.transcribed': QualCoder's "
                "REFI-QDA export exports such an entry only as the "
                "transcript of the recording whose name it extends, and "
                "otherwise not at all, and its file summary pairs them by "
                "name." + _ENDING_STILL_POSSIBLE)
    kind = _detect_file_type(mediapath or "")
    ext = stored_path_extension(mediapath)
    if (kind in ("image", "audio", "video") and ext
            and old.lower().endswith(ext.lower())
            and not new.lower().endswith(ext.lower())):
        return (f"This {kind} file's name must keep its ending '{ext}' "
                f"(letter case aside): QualCoder exports an image, audio or "
                f"video file under its entry name, so the ending becomes "
                f"the exported file's type." + _ENDING_STILL_POSSIBLE)
    if not mediapath:
        before = refi_declared_text_type(old)
        after = refi_declared_text_type(new)
        if (before.lower() == 'txt' and after.lower() != 'txt'
                and not any(refi_declared_text_type(e).lower()
                            == after.lower() for e in earlier)):
            return (f"This text has no stored file, and QualCoder's REFI-QDA "
                    f"export declares its file type from the name: it is "
                    f"declared plain text now, and '{new}' would declare it "
                    f"a '{after}' file. Keep the ending '.txt', or no dot "
                    f"at all." + _ENDING_STILL_POSSIBLE)
    return None


def validate_coder_name(value: Any, param_name: str = "owner") -> str:
    """The one rule set for every coder name this server writes (P1-2).

    Shared by the EXEGETE_AI_CODER_NAME configuration and the
    tool-supplied owner arguments (apply_codings, import_text_file), so
    no owner column can receive what the configured name may not be
    (S-H3): the name is stripped, must be non-empty, at most
    MAX_CODER_NAME_LENGTH characters, plain single-line VISIBLE text
    (no Unicode control characters, C1 included; no line or paragraph
    separators; no format characters of category Cf, which covers every
    bidirectional control and every zero-width character), and must not
    contain the '#####' memo-privacy marker, because coder names are
    written verbatim into merge provenance memos (S-M1). Ordinary names
    in any script are accepted, and so are the two format characters
    that spell a word rather than hide one: ZWNJ and ZWJ.

    Returns:
        The stripped name.

    Raises:
        ValueError: With param_name in the message, on any violation.
    """
    if not isinstance(value, str):
        raise ValueError(f"{param_name} must be a string")
    name = value.strip()
    if not name:
        raise ValueError(f"{param_name} must be a non-empty coder name")
    if len(name) > MAX_CODER_NAME_LENGTH:
        raise ValueError(
            f"{param_name} is {len(name)} characters long; the maximum is "
            f"{MAX_CODER_NAME_LENGTH}. Coder names appear in every coding "
            f"row and in the project's coder lists; keep them short.")
    forbidden = _forbidden_coder_name_char(name)
    if forbidden is not None:
        raise ValueError(
            f"{param_name} contains {forbidden}; a coder name must be "
            f"plain single-line text.")
    if PERSONAL_NOTE_MARK in name:
        raise ValueError(
            f"{param_name} contains '{PERSONAL_NOTE_MARK}', which QualCoder "
            f"4.0 reserves as the private-memo marker. Coder names are "
            f"written into merge provenance notes, so the marker is refused.")
    return name


# The tables QualCoder harvests coder names from when it opens a project
# and fills `coder_names` (app.py:1480-1494 at 9bddf17; the 3.8.2 tag has
# the same statement at __main__.py:1230-1244, identical apart from line
# endings, master's app.py being CRLF). Kept in upstream's own order so
# the two lists can be compared by eye. Every use is guarded by
# SchemaCapabilities.table_exists, because older schemas lack some of them.
HARVEST_OWNER_TABLES = (
    "code_image", "code_text", "code_av", "code_name", "code_cat", "cases",
    "case_text", "attribute", "attribute_type", "source", "annotation",
    "journal", "manage_files_display", "files_filter",
)

# What "recorded under a coder name" covers when the researcher's own
# coder name is corrected (v0.15.0, set_project_coder_name): each kind an
# answer names, in this order, and the probes that find it. The owner
# columns are the harvest list above, every one of them; a memo is
# covered by its row's owner, except the note a merge leaves in the
# surviving code's or category's memo ("Coder: {name}," in merge_codes
# and merge_category), which `table.memo` probes find exactly.
CODER_NAME_RECORD_KINDS = (
    ("codings", ("code_text", "code_image", "code_av")),
    ("annotations", ("annotation",)),
    ("cases or case links", ("cases", "case_text")),
    ("journal entries", ("journal",)),
    ("codes or categories", ("code_name", "code_cat")),
    ("files", ("source",)),
    ("attributes", ("attribute", "attribute_type")),
    ("file-list views saved by QualCoder",
     ("manage_files_display", "files_filter")),
    ("merge notes in memos that name it", ("code_name.memo",
                                           "code_cat.memo")),
)


class CoderNameRecordsUnreadable(RuntimeError):
    """A table did not answer whether work is recorded under a coder name.

    Not "not found": the correction of a coder name is refused on it,
    because a change made on a guess could change whose work the record
    shows (v0.15.0)."""


class CoderListUnreadable(RuntimeError):
    """The project's coder list (`coder_names`) did not answer whether a
    name has a row, so what correcting the coder name would do to it is
    not known (v0.15.0). A RuntimeError, with the message every other
    reader of the list gives, for callers that know no more."""


def coder_name_record_kinds(found: Dict[str, bool]) -> List[str]:
    """The kinds of record `coder_name_records` found, in the answer's
    order, each named once and never counted."""
    return [kind for kind, probes in CODER_NAME_RECORD_KINDS
            if any(found.get(probe) for probe in probes)]

# A note recorded beside a project's AI coder name (v0.12, D7 1.2): the
# host and model version a researcher wants to remember about a choice.
# Longer than a coder name because it is prose, short enough to keep the
# sidecar small and the conversation readable.
MAX_CODER_NOTE_LENGTH = 500


def validate_coder_note(value: Any, param_name: str = "note") -> str:
    """The rule set for the note stored beside an AI coder name.

    A sibling of validate_coder_name with the same character rules and a
    longer limit: the note is echoed into the conversation and written
    into a file that travels with the project, so it must be plain
    single-line text and must not carry the '#####' private-memo marker,
    which would make a note look like a private zone it is not. Empty is
    allowed; the note is optional. The model the assistant reports at a
    coding session's start is checked by the same rule (v0.15.5), the
    same text kept for the same purpose.

    Returns:
        The stripped note.

    Raises:
        ValueError: With param_name in the message, on any violation.
    """
    if not isinstance(value, str):
        raise ValueError(f"{param_name} must be a string")
    note = value.strip()
    if len(note) > MAX_CODER_NOTE_LENGTH:
        raise ValueError(
            f"{param_name} is {len(note)} characters long; the maximum is "
            f"{MAX_CODER_NOTE_LENGTH}. Keep it to a short reminder, such "
            f"as the host and model version.")
    forbidden = _forbidden_coder_name_char(note)
    if forbidden is not None:
        raise ValueError(
            f"{param_name} contains {forbidden}; it must be plain "
            f"single-line text.")
    if PERSONAL_NOTE_MARK in note:
        raise ValueError(
            f"{param_name} contains '{PERSONAL_NOTE_MARK}', which QualCoder "
            f"4.0 reserves as the private-memo marker. It is echoed back "
            f"into the conversation, so the marker is refused.")
    return note


# The largest value sqlite3 will bind to an INTEGER column. Above it the
# driver raises OverflowError, which is an ArithmeticError and therefore
# not in the server's _tool_guard except list, so an id one step too large
# left the tool as an MCP protocol error instead of the tool's own error
# envelope (v0.12 Batch A, fix round 3, S7).
SQLITE_MAX_INT = 2 ** 63 - 1


def validate_id(id_value: int, param_name: str = "id") -> int:
    """Validate an ID parameter.

    The upper bound is SQLite's, not an arbitrary one: a row id cannot
    exceed it, so a larger value is a caller error to be reported, the
    way a negative one is, rather than a driver exception raised deep
    inside a parameterised query.

    Args:
        id_value: The ID to validate
        param_name: Parameter name for error messages

    Returns:
        The validated ID

    Raises:
        TypeError: If not an integer
        ValueError: If negative, or larger than SQLite's 64-bit INTEGER
    """
    if not isinstance(id_value, int):
        raise TypeError(f"{param_name} must be an integer, got {type(id_value).__name__}")

    if id_value < 0:
        raise ValueError(f"{param_name} must be non-negative, got {id_value}")

    if id_value > SQLITE_MAX_INT:
        raise ValueError(
            f"{param_name} must be at most {SQLITE_MAX_INT}, got {id_value}")

    return id_value


# P1-4 backup parity (verdict d): project copies include ai_data/ whole
# (whole-tree copytree), because it holds NON-REGENERABLE user data (the
# prompt library ai_prompts/ + ai_prompts.yaml and the AI chat history,
# chat_history.sqlite), while excluding exactly QualCoder's own backup
# ignore set (save_backup, app.py:1619-1625 at pin 9bddf17): the
# regenerable vector-search DB search.sqlite and sqlite sidecar files.
# search.sqlite also duplicates full source plaintext
# (ai_vectorstore.py:479-552), so excluding it keeps backups from
# multiplying plaintext copies. We add *.lock on top: QualCoder's own
# 3.8.x backups exclude *.lock too (__main__.py:1371,1378) and a copied
# lock file triggers its "not properly closed" prompt.
QUALCODER_BACKUP_IGNORE_PATTERNS = (
    "search.sqlite",
    "search.sqlite-*",
    "*.sqlite-shm",
    "*.sqlite-wal",
    "*.sqlite-journal",
)
BACKUP_IGNORE_PATTERNS = ("*.lock",) + QUALCODER_BACKUP_IGNORE_PATTERNS

# The folder QualCoder 3.8.2 and 4.0 keep their AI state in. QualCoder's
# own New Project makes only images, audio, video and documents (4.0
# __main__.py:2193-2201, at the tag 4.0); its open makes ai_data, and in
# 4.0 makes it twice at once: open_project starts the vector store's
# background loading (__main__.py:2893), which makes the folder for
# search.sqlite (ai_vectorstore.py:576-577), then calls init_ai_chat
# (__main__.py:2895), which checks for the folder and makes it without
# exist_ok on the main thread (ai_chat.py:1693-1695). On a project with
# no ai_data yet the two race and the open can end in FileExistsError.
# A departure, named (v0.15.0): Exegete makes an empty ai_data when it
# creates a project (new_project.write_project), and when a copy into
# the workspace has none (copy_project_to_workspace), so that QualCoder
# 4.0's first open finds it. Exegete never writes in the folder, so an
# empty one is no sign that QualCoder has opened the project
# (qualcoder_history.ai_data_found).
AI_DATA_FOLDER = "ai_data"

# The project's audio and video folders, which QualCoder makes for a new
# project (4.0 __main__.py:2194-2201, at the tag 4.0) and again when it
# opens one (__main__.py:2879-2884), and into which its import copies
# recordings (manage_files.py:3048-3053 and 3064-3067). A departure, named
# (v0.15.1, the owner's decision of 27 September 2026): Exegete's backups
# leave both folders out, whatever is at their names, and a restore keeps
# the project's own, never taking the backup's (server._kept_by_restore).
# QualCoder's save_backup keeps media unless its `backup_av_files`
# setting (on by default, app.py:1376) is off, and then leaves out six
# file endings wherever they are (app.py:1745-1752). Exegete never writes
# in either folder, so a backup taken before a change has no copy of
# them to lose; a workspace copy keeps them.
MEDIA_FOLDERS = ("audio", "video")


def top_entry_named(top: Union[str, Path], name: str,
                    names: Tuple[str, ...]) -> bool:
    """Whether `name`, a top-level entry of a project folder or of a
    backup (`top`), is at one of `names` as the disk takes names: letter
    case folded on macOS and Windows (as `private_files` compares the
    Exegete folder's name), exactly elsewhere, or, where the system
    compares names exactly and the disk does not (Linux on a disk that
    ignores letter case), another spelling the disk takes for that name:
    the same entry, by device and inode, read with `lstat`, never
    following a link. The one test a backup's leave-out and a restore's
    keep both make, so the two never disagree (v0.15.1). Never raises."""
    from . import private_files
    for wanted in names:
        if private_files._same_name(name, wanted, None):
            return True
        if name.casefold() != wanted.casefold():
            continue
        try:
            info = os.lstat(Path(top) / name)
            own = os.lstat(Path(top) / wanted)
        except (OSError, ValueError):
            continue
        if info.st_ino and (info.st_dev, info.st_ino) == (own.st_dev,
                                                         own.st_ino):
            return True
    return False


def is_media_folder_entry(top: Union[str, Path], name: str) -> bool:
    """Whether a top-level entry of a project folder or of a backup is at
    the audio or the video folder's name (MEDIA_FOLDERS), whatever it is:
    a folder, a file, a link or a junction. Never raises."""
    return top_entry_named(top, name, MEDIA_FOLDERS)


def is_sessions_folder_entry(top: Union[str, Path], name: str) -> bool:
    """Whether a top-level entry of a project folder or of a backup is at
    the name of the project's sessions folder
    (`private_files.SESSIONS_FOLDER`, v0.15.4), whatever it is, matched
    by `top_entry_named`: the one test a restore's keep
    (server._kept_by_restore) and the leave-out of the sessions'
    temporary files from backups and copies make. Never raises."""
    from . import private_files
    return top_entry_named(top, name, (private_files.SESSIONS_FOLDER,))


def _copy_ignore(project_root: Union[str, Path], skipped: List[str],
                 database_copied: bool = False,
                 exclude_real: Optional[set] = None,
                 leave_out_top: Tuple[str, ...] = (),
                 leave_out_names_leftovers: bool = False,
                 leave_out_project_id: bool = False):
    """The ignore callback shared by backup_project and copy_project_to_workspace.

    Applies BACKUP_IGNORE_PATTERNS and additionally skips any entry that
    is a symlink whose real path does not lie under the project's real
    path, or that dangles. Owner-approved deviation from QualCoder's
    save_backup (a plain copytree that dereferences every link, app.py:1628
    at pin 9bddf17): a hostile or shared project folder must not pull
    files from outside the project into a backup or workspace copy, and a
    dangling link must not abort the copy (S-P1). Symlinks resolving inside
    the project keep the previous behaviour (dereferenced into a real copy),
    with one exception: an in-project DIRECTORY link whose target is a
    folder the copy is already inside (documents/up -> .., a link to any
    ancestor, or two folders linking to each other) is a symlink loop.
    copytree would re-enter that folder and nest the whole project into
    itself until the OS symlink-follow limit stopped it, so such a link is
    skipped and reported too; the check covers the whole traversal path
    from the project root down to the current folder, not only the
    current folder's ancestors as seen through one link (fix round 3).
    Skipped entries are appended to `skipped` as project-relative paths.

    With `database_copied` (v0.14), `data.qda` and its side files at the
    project root are left out too: the caller has already written the
    database into the copy by `_copy_database`. `exclude_real` (fix round
    1) names, by real path, the file a linked `data.qda` points to and
    its side files, which the copy has already taken consistently.

    `leave_out_top` (v0.15.1; a backup passes MEDIA_FOLDERS) names
    entries at the project's top that are left out whatever they are, a
    link or a junction included, matched by `top_entry_named`: never
    copied, never followed, never reported as skipped.

    In the project's sessions folder alone (v0.15.4; its name matched by
    `is_sessions_folder_entry`), a session's temporary file
    (`session_<id>.json.<random>.tmp`, `private_files.is_session_temporary`)
    is left out too, by backups and workspace copies alike: the save
    that made it replaces it within the instant, and a copy meeting it
    gone would fail whole. So is the temporary file of the project's id
    (`Project id.txt.<random>.tmp`, `private_files.is_project_id_temporary`),
    for the same reason. BACKUP_IGNORE_PATTERNS, which QualCoder's own
    set is held to, stays as it is.

    With `leave_out_project_id` (v0.15.4; a workspace copy passes it, a
    backup never), the project's id in that folder
    (`private_files.PROJECT_ID_FILE`, matched by `top_entry_named`) is
    left out too, whatever it is: the copy makes an id of its own at its
    first start or save, so that the sessions it carries read there as
    having come with the project and a decision in one never changes
    which approvals count in the other. A backup keeps the id, so that a
    restore of it keeps the sessions' seals.

    With `leave_out_names_leftovers` (v0.15.4; a workspace copy passes
    it, a backup never), every entry at the project's top whose name has
    the form of a temporary copy of the names list (`_NAMES_LIST_LEFTOVER`,
    matched whole, as written) is left out too, whatever it is and however old:
    never copied, never followed, never reported as skipped. A backup
    copies such a file while it is under an hour old, and sweeps older
    ones from the project first (`sweep_names_list_leftovers`).
    """
    from . import private_files
    root_real = os.path.normcase(os.path.realpath(project_root))
    patterns = shutil.ignore_patterns(*BACKUP_IGNORE_PATTERNS)
    root_norm = os.path.normcase(os.path.abspath(project_root))

    def _in_sessions_folder(dirpath) -> bool:
        parent = os.path.normcase(os.path.abspath(os.path.dirname(
            os.fspath(dirpath))))
        return parent == root_norm and is_sessions_folder_entry(
            project_root, os.path.basename(os.fspath(dirpath)))

    def _traversal_realpaths(dirpath):
        """Real paths of every folder copytree is inside at `dirpath`:
        the project root and each step of the (possibly link-routed)
        path down to dirpath. A directory link whose target is one of
        these would make the copy re-enter a folder it is already in."""
        seen = {root_real}
        rel = os.path.relpath(dirpath, project_root)
        cur = os.fspath(project_root)
        if rel != os.curdir:
            for part in rel.split(os.sep):
                cur = os.path.join(cur, part)
                seen.add(os.path.normcase(os.path.realpath(cur)))
        return seen

    def _ignore(dirpath, names):
        ignored = set(patterns(dirpath, names))
        at_top = os.path.normcase(os.path.abspath(dirpath)) == root_norm
        if database_copied and at_top:
            ignored.update(n for n in names if n in DATABASE_FILES)
        if not at_top and _in_sessions_folder(dirpath):
            ignored.update(n for n in names
                           if private_files.is_session_temporary(n)
                           or private_files.is_project_id_temporary(n))
            if leave_out_project_id:
                ignored.update(
                    n for n in names
                    if top_entry_named(dirpath, n,
                                       (private_files.PROJECT_ID_FILE,)))
        if leave_out_top and at_top:
            # Before the links are looked at, so a link at one of these
            # names is left out, not reported as skipped
            ignored.update(n for n in names
                           if top_entry_named(project_root, n,
                                              leave_out_top))
        if leave_out_names_leftovers and at_top:
            # The same, for the names list's temporary copies, which hold
            # the real names (v0.15.4)
            ignored.update(n for n in names
                           if _NAMES_LIST_LEFTOVER.fullmatch(n) is not None)
        if exclude_real:
            ignored.update(
                n for n in names
                if os.path.normcase(os.path.realpath(
                    os.path.join(dirpath, n))) in exclude_real)
        on_path = None
        for name in names:
            if name in ignored:
                continue
            full = os.path.join(dirpath, name)
            if not os.path.islink(full):
                continue
            target = os.path.normcase(os.path.realpath(full))
            inside = (target == root_real
                      or target.startswith(root_real + os.sep))
            if inside and os.path.exists(full):
                if not os.path.isdir(full):
                    continue  # in-project file link: copied as before
                if on_path is None:
                    on_path = _traversal_realpaths(dirpath)
                if target not in on_path:
                    continue  # in-project directory link: copied as before
                reason = "it points back into a folder already being copied"
            else:
                reason = "it points outside the project or dangles"
            ignored.add(name)
            rel = os.path.relpath(full, project_root)
            skipped.append(rel)
            # The count and the reason, never the path: MCP hosts keep
            # the server's log on disk, and a linked media folder can be
            # named after a participant (fix round 4, R3). The path is in
            # the result, where the tool that took the backup decides
            # what may be shown.
            logger.warning(
                f"Skipping a symlink in project copy ({len(skipped)} "
                f"skipped so far): {reason}. The path is in the result, "
                f"not in the log.")
        return ignored

    return _ignore


# ----------------------------------------------------------------------------
# Backups made consistently (v0.14; the undo study's check, lead's ruling
# of 2026-09-25)
#
# A backup used to be one copytree of the project folder, which copied
# `data.qda` byte by byte and its side files with it: QualCoder's own
# ignore set, which ours reproduces, matches `*.sqlite-*` files only
# (app.py:1619-1625 at pin 9bddf17), never `data.qda-journal`, `-wal` or
# `-shm`. A backup taken while another program was inside a write
# carried that program's journal, and what it yields then depends on the
# platform: opened read-only it fails on newer SQLite ("attempt to write
# a readonly database"), opened as immutable it can show an edit that
# was never committed, or a malformed database. So `data.qda` is now
# copied by SQLite's own online backup, all pages in one step under one
# read lock, which holds exactly what was last committed whatever
# another program is doing; the side files are never copied; the rest
# of the folder is copied as before. A departure from QualCoder's
# save_backup (a plain copytree), named here and in the documents. The
# copy is written in rollback-journal mode whatever the source's mode,
# so a backup is one self-contained file.
#
# A database SQLite cannot read (not a database, or damaged) cannot be
# copied that way; it is copied as a file, with any side files beside
# it, and such a copy is named unclean by `list_backups` when it carries
# a journal. A database another program keeps locked past
# BACKUP_BUSY_SECONDS raises DatabaseLockedError: nothing is copied.
#
# A `data.qda` that is a link (fix round 1; QualCoder never makes one,
# but the server accepts it): one resolving to a file inside the project
# is copied the same way, from the file it points to, and that file and
# its side files are left out of the rest of the copy, whose `data.qda`
# is then a plain file (copytree would have followed the link and
# copied the bytes, with no lock, beside the other program's journal
# under the target's own name). One pointing outside the project, or to
# nothing, raises BackupWithoutDatabaseError: the copy would hold no
# database, so nothing is copied and no write proceeds on it.
# ----------------------------------------------------------------------------
DATABASE_SIDE_FILES = ("data.qda-journal", "data.qda-wal", "data.qda-shm")
DATABASE_FILES = ("data.qda",) + DATABASE_SIDE_FILES
# A backup whose database has one of these beside it was taken while a
# write was in flight (or before this release): the journal holds pages
# of an uncommitted write, the WAL committed pages not yet in the file.
UNCLEAN_BACKUP_SIDE_FILES = ("data.qda-journal", "data.qda-wal")
_SIDE_SUFFIXES = ("-journal", "-wal", "-shm")


class BackupWithoutDatabaseError(OSError):
    """The project's data.qda is a link outside the project, or to
    nothing: a backup or copy would hold no database (fix round 1)."""


BACKUP_WITHOUT_DATABASE_MESSAGE = (
    "This project's data.qda is a link to a file outside the project "
    "folder (or to nothing), so a backup or copy of the project would not "
    "hold its database; nothing was written or copied. Put the database "
    "file itself in the project folder, where a project keeps it, and "
    "retry.")


class BackupNameTooLongError(OSError):
    """No backup could be made because the project's name is too long for
    the names Exegete gives its backups (v0.15.5): a backup is first made
    under a hidden name 45 characters longer than the project's
    (`_partial_backup_name`), which a name of more than 210 characters, or
    on Linux's own file systems, which count bytes, of more than 210
    bytes, can take past what a file system allows
    (`backup_name_too_long`). It carries its fixed message alone, never a
    name or a path."""


BACKUP_NAME_TOO_LONG_MESSAGE = (
    "No backup could be made because this project's name is too long for "
    "the names Exegete gives its backups, so nothing was changed. The "
    "project can still be read, and a copy of it under a shorter name can "
    "be backed up and changed.")


def _side_file_is_live(path: str) -> bool:
    """A side file that SQLite would act on: a link, or a file with
    something in it (an empty journal or WAL file is ignored by SQLite,
    fix round 1). Read by `lstat` (v0.15.1): a link, or anything that is
    not a regular file (a named pipe, a folder), counts as live, so a
    backup holding one is never taken for clean."""
    try:
        info = os.lstat(path)
    except (OSError, ValueError):
        return False
    if not stat.S_ISREG(info.st_mode):
        return True
    return info.st_size > 0


# What SQLite keeps under each side file's suffix, for the refusal below
_SIDE_FILE_ROLES = {"-journal": "journal", "-wal": "write-ahead log",
                    "-shm": "shared-memory file"}


def odd_database_side_file(data_qda: Union[str, Path]) -> Optional[str]:
    """The refusal for a side file of SQLite's that is not a regular
    file, or None when there is none (v0.15.1).

    SQLite opens `data.qda-journal`, `-wal` and `-shm` beside a database
    without asking, and a named pipe there makes it wait for ever. Each
    is looked at by `lstat` beside `data_qda` and, when `data_qda` is a
    link, beside the file it leads to (where SQLite names them, as
    `unclean_backup_side_files` reads them); a link there counts too.
    Nothing is opened. The words name no path and fit a project, a
    backup and a copy's source alike; a link gets no advice to move it,
    since it may lead to a journal SQLite needs to finish an earlier
    write, and a regular journal is never refused.
    """
    base = os.fspath(data_qda)
    places = [(base, False)]
    try:
        if os.path.islink(base):
            places.append((os.path.realpath(base), True))
    except (OSError, ValueError):
        pass
    for database, beside_target in places:
        for suffix in _SIDE_SUFFIXES:
            kind = odd_kind(database + suffix)
            if kind is None:
                continue
            role = _SIDE_FILE_ROLES[suffix]
            if beside_target:
                what = (f"The entry whose name ends in {suffix} beside "
                        f"the file data.qda links to")
            else:
                what = f"The entry data.qda{suffix} beside data.qda"
            text = (f"{what} {is_kind(kind)}, so Exegete opened and "
                    f"changed nothing: SQLite keeps the database's {role} "
                    f"under that name.")
            if kind == "a link":
                text += (" A link there may lead to a journal SQLite needs "
                         "to finish an earlier write, so moving it is not "
                         "suggested; it is worth finding where it leads "
                         "first.")
            else:
                text += (" Moving that entry out of its folder lets "
                         "Exegete open the database.")
            return text
    return None


def backup_database_is_link(folder: Union[str, Path]) -> bool:
    """Whether a backup's data.qda is itself a link (fix round 1)."""
    try:
        return os.path.islink(os.path.join(os.fspath(folder), "data.qda"))
    except (OSError, ValueError):
        return False
BACKUP_BUSY_SECONDS = 15.0
_SQLITE_BUSY_CODES = (5, 6)   # SQLITE_BUSY, SQLITE_LOCKED


# How a backup is dated (v0.14, the claims audit's item 3): from the
# time in its name, which is when it was taken. The folder's own date is
# not: a copy inherits the project folder's modification time, so a
# restore's safety backup, taken before the restore touches the folder,
# showed the date the project was last written, days old, and
# prune_backups offered to delete it as old. This server names a backup
# `<project>_backup_<YYYYmmdd_HHMMSS>.qda`, `_2`, `_3` and so on when a
# second one is taken in the same second (`backup_project`); QualCoder
# names its own `<project>_BKUP_<YYYYmmdd_HH>.qda`, to the hour
# (app.py `save_backup`, 1600-1612 at 9bddf17), and orders them by name
# (__main__.py `delete_backup_folders`, 2562-2592).
_MCP_BACKUP_STAMP = re.compile(r"(\d{8}_\d{6})(?:_(\d+))?(?![0-9])")
_QUALCODER_BACKUP_STAMP = re.compile(r"(\d{8}_\d{2})(?![0-9])")


def backup_time_from_name(name: str, prefix: str,
                          to_the_hour: bool = False
                          ) -> Optional[Tuple[datetime, int]]:
    """(when it was taken, its counter) read from a backup folder's name,
    or None when the name does not carry a time.

    `prefix` is `<project>_backup_` or `<project>_BKUP_`; `to_the_hour`
    reads QualCoder's form. The counter is 1 for the first backup of a
    second and N for the one named `_N`, so sorting by (when, counter)
    puts the backups of one second in the order they were taken.
    """
    if not name.startswith(prefix):
        return None
    rest = name[len(prefix):]
    match = (_QUALCODER_BACKUP_STAMP if to_the_hour
             else _MCP_BACKUP_STAMP).match(rest)
    if match is None:
        return None
    try:
        when = datetime.strptime(match.group(1), "%Y%m%d_%H" if to_the_hour
                                 else "%Y%m%d_%H%M%S")
    except ValueError:
        return None
    counter = 1 if to_the_hour or not match.group(2) else int(match.group(2))
    return when, counter


# How far ahead of the clock a backup's name may be and still date it
# (fix round 1): a name later than this was not written by this clock (a
# folder from another machine, a clock set wrong, a hand-made name), and
# believed it would stay the newest backup until that time came, taking
# the prune floor from the real newest.
BACKUP_NAME_FUTURE_SLACK_SECONDS = 300

BACKUP_DATED_BY_NAME = "name"
BACKUP_DATED_BY_FOLDER = "folder"
BACKUP_NAME_IN_THE_FUTURE = "folder (name in the future)"


# The whole name of a backup this server made (fix round 2):
# backup_project's <project>_backup_YYYYmmdd_HHMMSS, its _2, _3 for a
# second in one second, and restore_backup's _prerestore on its safety
# copy. Nothing else may follow: a Finder duplicate ("... copy.qda") or
# a name someone added to ("..._keep.qda") is not one of this server's,
# and prune_backups never removes it.
_THIS_SERVERS_BACKUP_REST = re.compile(
    r"\d{8}_\d{6}(?:_\d+)?(?:_prerestore)?\.qda")


def is_this_servers_backup_name(name: str, prefix: str) -> bool:
    """Whether a folder name is one this server gives its backups."""
    return (name.startswith(prefix) and _THIS_SERVERS_BACKUP_REST
            .fullmatch(name[len(prefix):]) is not None)


def backup_sort_key(entry: Path, prefix: str, to_the_hour: bool = False,
                    now: Optional[datetime] = None
                    ) -> Tuple[datetime, int, str]:
    """(when, counter, dated from) for a backup folder: the time in its
    name when it has one and it is not ahead of the clock, the folder's
    modification time otherwise; "dated from" says which
    (BACKUP_DATED_BY_NAME, BACKUP_DATED_BY_FOLDER or
    BACKUP_NAME_IN_THE_FUTURE)."""
    stamp = backup_time_from_name(entry.name, prefix, to_the_hour)
    folder_time = None
    if stamp is not None:
        now = now or datetime.now()
        if (stamp[0] - now).total_seconds() <= \
                BACKUP_NAME_FUTURE_SLACK_SECONDS:
            return stamp[0], stamp[1], BACKUP_DATED_BY_NAME
        folder_time = datetime.fromtimestamp(entry.stat().st_mtime)
        return folder_time, 1, BACKUP_NAME_IN_THE_FUTURE
    folder_time = datetime.fromtimestamp(entry.stat().st_mtime)
    return folder_time, 1, BACKUP_DATED_BY_FOLDER


def unclean_backup_side_files(folder: Union[str, Path]) -> List[str]:
    """The side files that make a backup folder unclean, by name: a
    journal or a WAL file beside its `data.qda` that is not empty (a
    link counts too, and from v0.15.1 anything that is not a regular
    file, as does a shared-memory file that is not one), and, when
    `data.qda` is a link, one beside the file it points to (fix round
    1: SQLite names a linked database's journal after the target)."""
    out = []
    base = os.fspath(folder)
    for name in UNCLEAN_BACKUP_SIDE_FILES:
        if _side_file_is_live(os.path.join(base, name)):
            out.append(name)
    # The shared-memory file too when it is not a regular file (v0.15.1):
    # SQLite opens it, and a named pipe there would make it wait
    if odd_kind(os.path.join(base, "data.qda-shm")) is not None:
        out.append("data.qda-shm")
    if backup_database_is_link(folder):
        try:
            real = os.path.realpath(os.path.join(base, "data.qda"))
        except (OSError, ValueError):
            return out
        for suffix in ("-journal", "-wal"):
            if _side_file_is_live(real + suffix):
                out.append(os.path.basename(real) + suffix)
        if odd_kind(real + "-shm") is not None:
            out.append(os.path.basename(real) + "-shm")
    return out


class _BackupBusy(Exception):
    """The source database stayed locked past BACKUP_BUSY_SECONDS."""


def _copy_database(source: Path, dest: Path,
                   report: Optional[Dict[str, Any]] = None,
                   copy_as_file: bool = True) -> None:
    """Write `source` (a project's data.qda) into `dest` consistently.

    SQLite's online backup, all pages in one step, from a read-only
    connection: the step holds a read lock for the whole copy, so the
    copy is one committed state. While
    another program holds the write lock the step returns busy; Python
    retries, and past BACKUP_BUSY_SECONDS this gives up with
    DatabaseLockedError. A database SQLite cannot read is copied as a
    file with its side files (see above), and `report` says so; without
    `copy_as_file` (v0.15.1, a write's backup under the write's lock)
    it raises OSError instead.
    """
    deadline = time.monotonic() + BACKUP_BUSY_SECONDS

    def progress(status, remaining, total):
        if status in _SQLITE_BUSY_CODES and time.monotonic() > deadline:
            raise _BackupBusy()

    try:
        # Read-only: the backup never changes the project it copies. A
        # journal left by a crash (a hot journal) is not rolled back
        # here; SQLite refuses the read and the file copy below keeps
        # the database and its journal as they are.
        with closing(sqlite3.connect(
                _sqlite_ro_uri(source), uri=True,
                timeout=min(5.0, BACKUP_BUSY_SECONDS))) as src:
            with closing(sqlite3.connect(os.fspath(dest))) as dst:
                src.backup(dst, pages=-1, progress=progress)
                # One self-contained file, whatever the source's mode
                dst.execute("PRAGMA journal_mode=DELETE").fetchall()
        return
    except _BackupBusy:
        raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
    except sqlite3.OperationalError as e:
        if getattr(e, "sqlite_errorcode", None) in _SQLITE_BUSY_CODES or \
                _is_locked_error(e):
            raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
        failure = sqlite_error_label(e)
    except sqlite3.DatabaseError as e:
        failure = sqlite_error_label(e)
    if not copy_as_file:
        raise OSError(f"SQLite could not copy the database: {failure}")
    # Not readable as a database: the bytes as they are, side files too
    for name in ("-journal", "-wal", "-shm", ""):
        try:
            os.unlink(os.fspath(dest) + name)
        except FileNotFoundError:
            pass
    shutil.copy2(source, dest)
    for suffix in _SIDE_SUFFIXES:
        side = source.with_name(source.name + suffix)
        if side.is_file() and not side.is_symlink():
            shutil.copy2(side, dest.with_name(dest.name + suffix))
    if report is not None:
        report["database_copied_as_file"] = failure


def _copy_project_tree(source: Path, dest: Path, skipped: List[str],
                       report: Optional[Dict[str, Any]] = None,
                       database_later: bool = False,
                       leave_out_top: Tuple[str, ...] = (),
                       leave_out_names_leftovers: bool = False,
                       leave_out_project_id: bool = False
                       ) -> Optional[Path]:
    """Copy a project folder into `dest`, an empty folder the caller has
    just claimed (and removes on any failure): the database
    consistently, the rest as before. A data.qda that is a link inside
    the project is copied from the file it points to, which is then left
    out with its side files; one pointing outside the project, or to
    nothing, raises BackupWithoutDatabaseError before anything is
    written (fix round 1).

    With `database_later` (v0.15.1, a backup's two steps) the database
    is not copied here: the link checks are made as before, the
    database and its side files are left out of the copy, and the file
    to copy it from is returned, for `StartedBackup.finish` to copy by
    `_copy_database` (None when the project has no data.qda).

    `leave_out_top` names the entries at the project's top left out of
    the copy, whatever they are (`_copy_ignore`): a backup passes
    MEDIA_FOLDERS, a workspace copy nothing. `leave_out_names_leftovers`
    leaves out the names list's temporary copies at the top, whatever
    their age, and `leave_out_project_id` the project's id in its
    sessions folder (`_copy_ignore`): a workspace copy passes both
    (v0.15.4)."""
    database = source / "data.qda"
    exclude_real: set = set()
    database_source: Optional[Path] = None
    if database.is_symlink():
        root_real = os.path.normcase(os.path.realpath(source))
        real = os.path.realpath(database)
        inside = os.path.normcase(real).startswith(root_real + os.sep)
        if not inside or not os.path.isfile(real):
            raise BackupWithoutDatabaseError(BACKUP_WITHOUT_DATABASE_MESSAGE)
        database_source = Path(real)
        exclude_real = {os.path.normcase(real + suffix)
                        for suffix in ("",) + _SIDE_SUFFIXES}
    elif database.is_file():
        database_source = database
    if database_source is not None and not database_later:
        _copy_database(database_source, dest / "data.qda", report)
    if database_source is not None and report is not None and \
            database_source is not database:
        report["database_from_link"] = True
    shutil.copytree(
        source, dest, dirs_exist_ok=True,
        ignore=_copy_ignore(source, skipped,
                            database_copied=database_source is not None,
                            exclude_real=exclude_real,
                            leave_out_top=leave_out_top,
                            leave_out_names_leftovers=(
                                leave_out_names_leftovers),
                            leave_out_project_id=leave_out_project_id))
    _withhold_exegete_folder_links(source, skipped, report)
    return database_source if database_later else None


def _withhold_exegete_folder_links(source: Path, skipped: List[str],
                                   report: Optional[Dict[str, Any]]) -> None:
    """Take the skipped links in a project's Exegete folder out of
    `skipped`, and count them in the report
    ("skipped_symlinks_in_exegete_folder"), never named (v0.15.0): a
    name the researcher gives an entry there may hold a participant's
    name, and the folder's listing counts its entries without naming
    them (private_files). Every other skipped link stays named."""
    from . import private_files
    kept: List[str] = []
    withheld = 0
    for rel in skipped:
        try:
            inside = private_files.in_a_projects_folder(Path(source) / rel)
        except Exception:                               # noqa: BLE001
            inside = True       # not known: counted, never named
        if inside:
            withheld += 1
        else:
            kept.append(rel)
    skipped[:] = kept
    if report is not None:
        if withheld:
            report["skipped_symlinks_in_exegete_folder"] = withheld
        else:
            report.pop("skipped_symlinks_in_exegete_folder", None)


# ----------------------------------------------------------------------------
# A backup made whole before it takes its name (v0.15.1, from the
# methods review of 20 October 2026)
#
# A backup used to be claimed under its final name and filled in place,
# and removed only when an exception was raised: a process ended during
# the copy (a host quitting, a power cut) left a folder that list_backups
# listed as the newest, prune_backups could keep over the last whole one,
# and restore_backup accepted. It is now filled under a hidden name,
# `.<project>_backup_<time>_partial_<8 hex>.qda`, which nothing lists (a
# leading dot, so neither the `<project>_backup_` nor the `_BKUP_` prefix
# matches; `_backup_` and `.qda` in it, so the project list passes it by
# as a backup), and given its name by one rename within the folder once
# its database is in: a backup under its name is whole. A rename never
# replaces a folder already under the chosen name: one there takes the
# next counter (on Linux and macOS a folder made empty in the instant
# between the check and the rename is the one case a rename replaces).
# A hidden folder left by a process that ended is removed by the next
# backup of that project once its time is BACKUP_LEFTOVER_SECONDS old:
# never sooner, since another copy of Exegete may still be filling it.
#
# A prune takes a backup out of the listing by giving it this name before
# it removes it (v0.15.5, `remove_backup_folder`), so what a removal
# stopped partway leaves is under it too: nothing lists or restores it,
# and the sweep removes what it can of it, an hour after the prune at the
# earliest. On Windows the sweep hands the disk each path in its long
# form (`disk_path`), since the name is longer than the backup's, so that
# such remains go whatever their paths' length.
#
# Its two steps (v0.15.1, the backup's moment): `start_backup` claims
# the hidden folder and copies everything but the database, outside
# SQLite's lock; `StartedBackup.finish` copies the database by SQLite's
# own copy and names the folder, under the write's lock, so the backup
# holds the state the write's checks saw; `abandon` removes it.
# `backup_project` does both at once.
# ----------------------------------------------------------------------------
BACKUP_LEFTOVER_SECONDS = 3600
_PARTIAL_BACKUP_REST = re.compile(
    r"_backup_(\d{8}_\d{6})_partial_[0-9a-f]{8}\.qda")
# On Windows a folder another program holds a handle in (a virus scanner
# reading a file just written) cannot be renamed for a moment: the waits
# before each new try, about a second in all.
_RENAME_WAITS = (0.05, 0.1, 0.2, 0.25, 0.4)
# The same waits before each new try to remove the project's lock file
# at the end of a write, on Windows alone (v0.15.3, `ProjectLock.end`):
# there a removal is refused while another program, a second copy of
# Exegete say, has the file open, which passes in moments. On Linux and
# macOS a refused removal comes from the folder's permissions or a
# flag, which waiting would not change. A switch the tests set.
_RETRY_LOCK_REMOVAL = os.name == "nt"
_BACKUP_NAME_TRIES = 1000


def is_partial_backup_name(name: str, stem: str) -> bool:
    """Whether a folder name is one a backup of the project called
    `stem` has while it is being made."""
    prefix = f".{stem}"
    return (name.startswith(prefix) and _PARTIAL_BACKUP_REST
            .fullmatch(name[len(prefix):]) is not None)


def sweep_partial_backups(project_path: Union[str, Path],
                          now: Optional[datetime] = None) -> int:
    """Remove the hidden folders of this project's backups left
    unfinished by a process that ended, once the time in their name is
    more than BACKUP_LEFTOVER_SECONDS old; return how many went. A link
    is never followed or removed, and a failure is passed over: a
    leftover is never listed, so it waits for the next sweep."""
    folder = Path(project_path)
    if folder.name == "data.qda":
        folder = folder.parent
    now = now or datetime.now()
    removed = 0
    try:
        entries = list(os.scandir(folder.parent))
    except OSError:
        return 0
    for entry in entries:
        if not is_partial_backup_name(entry.name, folder.stem):
            continue
        stamp = _PARTIAL_BACKUP_REST.fullmatch(
            entry.name[len(folder.stem) + 1:]).group(1)
        try:
            when = datetime.strptime(stamp, "%Y%m%d_%H%M%S")
            if (now - when).total_seconds() <= BACKUP_LEFTOVER_SECONDS:
                continue
            if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                continue
        except (OSError, ValueError):
            continue
        shutil.rmtree(disk_path(entry.path), ignore_errors=True)
        if not os.path.lexists(disk_path(entry.path)):
            removed += 1
    if removed:
        logger.info("Removed %d backup folder(s) left unfinished", removed)
    return removed


# The name of a temporary copy of the names list (v0.15.3): the copy a
# save, its undo or a pseudonymisation run writes beside pseudonyms.json
# (PSEUDONYMS_JSON_NAME) before renaming it into place, as tempfile names
# it, its eight characters from tempfile's own alphabet. The name is
# Exegete's alone: QualCoder writes pseudonyms.json in place, with no
# temporary name (4.0, pseudonyms.py 92-93 and 111-112). Matched whole
# and in lower case, so a file of another name, `.bak` after it say,
# stays.
_NAMES_LIST_LEFTOVER = re.compile(r"pseudonyms\.json\.[a-z0-9_]{8}\.tmp")


def sweep_names_list_leftovers(project_path: Union[str, Path],
                               now: Optional[float] = None) -> int:
    """Remove, at the project folder's top, the temporary copies of the
    names list left behind when a process ended while a save, its undo
    or a pseudonymisation run had one (a pseudonymisation run's stays
    too when it is stopped between its commit and its rename), once
    last modified more than BACKUP_LEFTOVER_SECONDS ago, never sooner,
    since another copy of Exegete may still be writing one; return how
    many went (v0.15.3).

    Only a regular file whose name is exactly a copy's goes: a link, a
    folder and any other name stay. The age is the time since the epoch
    less the file's own, never local times. Every failure (the folder
    unreadable, a copy gone or held open meanwhile) is passed over, so
    the sweep never raises and a leftover waits for the next backup. One
    log line gives the count alone."""
    folder = Path(project_path)
    if folder.name == "data.qda":
        folder = folder.parent
    now = time.time() if now is None else now
    removed = 0
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return 0
    for entry in entries:
        if _NAMES_LIST_LEFTOVER.fullmatch(entry.name) is None:
            continue
        try:
            found = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(found.st_mode) \
                    or now - found.st_mtime <= BACKUP_LEFTOVER_SECONDS:
                continue
            os.unlink(entry.path)
        except OSError:
            continue
        removed += 1
    if removed:
        logger.info("Removed %d temporary copy file(s) of the names list "
                    "left unfinished", removed)
    return removed


def _keep_folder_time(source: Path, dest: Path) -> None:
    """Give the backup's folder the project's times again, as the copy
    of the tree left them before the database was written into it (a
    copy inherits the project folder's modification time)."""
    try:
        st = os.stat(source)
        os.utime(dest, ns=(st.st_atime_ns, st.st_mtime_ns))
    except OSError:
        pass


def _rename_folder(partial: Path, final: Path) -> None:
    """One rename; on Windows, a refusal while another program holds a
    handle in the folder is tried again for about a second."""
    for wait in _RENAME_WAITS + (None,):
        try:
            os.rename(partial, final)
            return
        except FileExistsError:
            raise
        except PermissionError:
            if wait is None or os.name != "nt" or os.path.lexists(final):
                raise
            time.sleep(wait)


# ----------------------------------------------------------------------------
# A backup removed in two steps (v0.15.5)
#
# A backup removed in place, whose removal stops partway, keeps its
# name: it is still listed, and still accepted for a restore while its
# database remains, though it may lack files. remove_backup_folder first
# gives the folder the hidden name of a backup being made, by one rename
# within its folder, which takes it out of every listing and out of
# restore_backup's reach at once, on every system; then it removes it.
# A rename refused leaves the backup whole, as it was. What a removal
# stopped after the rename leaves stays under the hidden name, which
# nothing lists or restores, and a later backup's sweep removes what it
# can of it once its time is BACKUP_LEFTOVER_SECONDS old.
#
# A backup's files are its own copies (copy2), and they carry the
# project's marks: on Windows the read-only attribute, on macOS a lock,
# and on macOS and Linux a folder's mode. Such a mark stops a removal, so
# when the first removal stops, the marks inside the renamed folder alone
# are cleared and the folder is removed once more. The clearing never
# goes into, through or onto a link or a junction, and never touches a
# file with a second hard link, whose marks it shares with a file
# elsewhere: the project, every other backup and whatever a link reaches
# keep theirs.
#
# The hidden name is up to 18 characters longer than the backup's (a
# full stop, "_partial_" and eight hex digits, less any counter such as
# "_2"). On Windows a path past 259 characters is out of reach unless
# long paths are switched on, so every path is handed to the disk in
# Windows' long form, which that limit does not hold.
# ----------------------------------------------------------------------------

# What remove_backup_folder did with a backup
REMOVAL_REMOVED = "removed"         # renamed, then removed whole
REMOVAL_GONE = "gone"               # not there to remove
REMOVAL_LEFT_WHOLE = "left_whole"   # not renamed: as it was, under its name
REMOVAL_LINK = "link"               # a link or a junction, left as it is
REMOVAL_REMAINS = "remains"         # renamed, then removed in part

# Windows' tag for a junction (stat's IO_REPARSE_TAG_MOUNT_POINT, which
# Python defines on Windows alone), as shutil.rmtree tells one. Not every
# reparse point is a link: a cloud drive's placeholder (OneDrive's) is
# one too.
_JUNCTION_TAG = 0xA0000003
# The user's lock and append-only flags on macOS (uchg and uappnd)
_USER_LOCK_FLAGS = stat.UF_IMMUTABLE | stat.UF_APPEND
# A mark is never cleared through a link where the system can say so
# (macOS; Windows from Python 3.13); elsewhere `os.lstat` alone guards it
_NO_FOLLOW_CHMOD: Dict[str, Any] = (
    {"follow_symlinks": False}
    if os.chmod in os.supports_follow_symlinks else {})
_NO_FOLLOW_CHFLAGS: Dict[str, Any] = (
    {"follow_symlinks": False}
    if getattr(os, "chflags", None) in os.supports_follow_symlinks else {})


class BackupRemoval(NamedTuple):
    """What `remove_backup_folder` did with one backup (v0.15.5).

    `outcome`: REMOVAL_REMOVED, REMOVAL_GONE, REMOVAL_LEFT_WHOLE,
    REMOVAL_LINK or REMOVAL_REMAINS. `error`: the error met, if any; for
    remains, the first removal's. `hidden`: for remains, the folder
    under the hidden name, in the form the backup's path was given."""
    outcome: str
    error: Optional[BaseException] = None
    hidden: Optional[Path] = None


def windows_long_form(path: Union[str, Path]) -> str:
    r"""Windows' long form of an absolute path (v0.15.5), which Windows
    does not hold to 259 characters: `\\?\` before a drive's path, as in
    `\\?\C:\Users\you\Study_backup_20261118_120000.qda`, and `\\?\UNC\`
    in place of a share's two leading backslashes, as in
    `\\?\UNC\server\share\Study_backup_20261118_120000.qda`. Formed by
    ntpath's rules on every system, so that its test runs everywhere; a
    path already in the long form, or in the device form `\\.\`, is left
    as it is."""
    text = os.fspath(path)
    if text.startswith(("\\\\?\\", "\\\\.\\")):
        return text
    full = ntpath.abspath(text)
    if full.startswith(("\\\\?\\", "\\\\.\\")):
        return full
    if full.startswith("\\\\"):
        return "\\\\?\\UNC\\" + full[2:]
    return "\\\\?\\" + full


def disk_path(path: Union[str, Path]) -> str:
    """A path as it is handed to the disk where its length could pass
    Windows' limit (v0.15.5): on Windows its long form
    (`windows_long_form`), elsewhere as it is."""
    return windows_long_form(path) if os.name == "nt" else os.fspath(path)


def _partial_backup_name(stem: str, timestamp: str) -> str:
    """The hidden name of a backup of the project called `stem` while it
    is being made, `.<stem>_backup_<timestamp>_partial_<8 hex>.qda`,
    which `is_partial_backup_name` matches: `start_backup` gives it to
    the backup it begins (v0.15.1), and `remove_backup_folder` to the
    backup it takes out of the listing (v0.15.5)."""
    return f".{stem}_backup_{timestamp}_partial_{uuid.uuid4().hex[:8]}.qda"


def backup_name_too_long(name: str, error: Optional[BaseException],
                         windows: Optional[bool] = None) -> bool:
    """Whether a backup could not take the name `name` for its length
    (v0.15.5): the error says so (ENAMETOOLONG), or, on Windows, which
    reports a name too long as another error, the name passes the 255
    UTF-16 units its file systems allow. Never a count of bytes, which
    macOS, and a Windows disk read from Linux, do not count by.
    `windows` is this system's by default, an argument for the tests."""
    if isinstance(error, OSError) and error.errno == errno.ENAMETOOLONG:
        return True
    if not (os.name == "nt" if windows is None else windows):
        return False
    try:
        return len(name.encode("utf-16-le", "surrogatepass")) // 2 > 255
    except UnicodeError:
        return False


def _is_link_or_junction(found: os.stat_result) -> bool:
    """Whether `os.lstat` saw a link, or on Windows a junction, told by
    its reparse tag as shutil.rmtree tells one."""
    return (stat.S_ISLNK(found.st_mode)
            or getattr(found, "st_reparse_tag", 0) == _JUNCTION_TAG)


def _still_there(path: str) -> bool:
    """Whether a path is on the disk: `os.lstat` sees it, or fails for any
    reason but its absence, so that a path that cannot be looked at is
    never taken for gone."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


def _clear_marks(path: str, found: os.stat_result) -> None:
    """Take off a plain file's or folder's marks that stop its removal,
    each failure passed over: on Windows the read-only attribute; on
    macOS the user's lock and append-only flags; on macOS and Linux a
    folder's missing owner read, write or search permission."""
    if os.name == "nt":
        if getattr(found, "st_file_attributes", 0) \
                & stat.FILE_ATTRIBUTE_READONLY:
            try:
                os.chmod(path, stat.S_IWRITE, **_NO_FOLLOW_CHMOD)
            except OSError:
                pass
        return
    flags = getattr(found, "st_flags", 0)
    if flags & _USER_LOCK_FLAGS and hasattr(os, "chflags"):
        try:
            os.chflags(path, flags & ~_USER_LOCK_FLAGS, **_NO_FOLLOW_CHFLAGS)
        except OSError:
            pass
    mode = stat.S_IMODE(found.st_mode)
    if stat.S_ISDIR(found.st_mode) and (mode & stat.S_IRWXU) != stat.S_IRWXU:
        try:
            os.chmod(path, mode | stat.S_IRWXU, **_NO_FOLLOW_CHMOD)
        except OSError:
            pass


def _clear_backup_marks(
        top: str,
        clear: Callable[[str, os.stat_result], None] = _clear_marks
) -> None:
    """Clear the marks that stop a removal inside a folder that
    `remove_backup_folder` has renamed (v0.15.5): from the folder itself
    down, each folder's marks before it is read, by `os.scandir` and
    `os.lstat`. Only what `os.lstat` shows to be a plain file or folder
    is touched: never a link or a junction, nor anything through one,
    and never a file with a second hard link (`st_nlink` read by
    `os.lstat`, for files alone: an `os.scandir` entry gives 0 on
    Windows, and a folder's is usually 2 or more elsewhere). Every
    failure is passed over. `clear` takes each entry's marks off:
    `_clear_marks` for the prune; `clear_copy_marks` passes
    `_clear_copy_marks`."""
    try:
        folders = [(top, os.lstat(top))]
    except OSError:
        return
    while folders:
        folder, found = folders.pop()
        if _is_link_or_junction(found) or not stat.S_ISDIR(found.st_mode):
            continue
        clear(folder, found)
        try:
            with os.scandir(folder) as entries:
                paths = [entry.path for entry in entries]
        except OSError:
            continue
        for path in paths:
            try:
                found = os.lstat(path)
            except OSError:
                continue
            if _is_link_or_junction(found):
                continue
            if stat.S_ISDIR(found.st_mode):
                folders.append((path, found))
            elif stat.S_ISREG(found.st_mode) and found.st_nlink <= 1:
                clear(path, found)


def _clear_copy_marks(path: str, found: os.stat_result) -> None:
    """Take off a copied plain file's or folder's marks that stop
    Exegete's changes in it (v0.15.5): those `_clear_marks` takes off,
    then on macOS and Linux a plain file's missing owner write
    permission. Every other permission bit and flag is kept, so a file
    or folder only its owner may read stays so. Each failure is passed
    over."""
    _clear_marks(path, found)
    if os.name == "nt" or not stat.S_ISREG(found.st_mode):
        return
    mode = stat.S_IMODE(found.st_mode)
    if not mode & stat.S_IWUSR:
        try:
            os.chmod(path, mode | stat.S_IWUSR, **_NO_FOLLOW_CHMOD)
        except OSError:
            pass


def clear_copy_marks(top: Union[str, Path]) -> None:
    """Take the marks that stop Exegete's changes off what a copy has
    just made, the copy whole (v0.15.5). `shutil.copytree` and
    `shutil.copy2` give every copy its source's marks: on Windows the
    read-only attribute, on macOS the lock and append-only flags, and on
    macOS and Linux the permission bits; copied from a backup or from a
    locked or read-only project, they refuse the database's writes and
    the removals a later restore makes. A plain file at `top` with one
    link is cleared by itself; anything else by the prune's walk
    (`_clear_backup_marks`), which never touches a link or a junction,
    anything through one, or a file with a second hard link. Logs
    nothing; every failure is passed over."""
    path = os.fspath(top)
    try:
        found = os.lstat(path)
    except OSError:
        return
    if stat.S_ISREG(found.st_mode) and found.st_nlink <= 1:
        _clear_copy_marks(path, found)
    else:
        _clear_backup_marks(path, _clear_copy_marks)


def _refuses_changes(folder: Path) -> bool:
    """Whether a project folder refuses the changes Exegete makes in it
    (v0.15.5): it carries macOS's lock or append-only flag
    (`_USER_LOCK_FLAGS`), or this account may not write in it or search
    it, as `os.access` reads it (`project_settings.folder_is_writable`'s
    test). On Windows `os.access` reads no folder's read-only attribute
    and no flag is there, so this is never so; nor when the folder
    cannot be looked at, which the copy then meets."""
    try:
        flags = getattr(os.stat(folder), "st_flags", 0)
    except OSError:
        return False
    return bool(flags & _USER_LOCK_FLAGS) or not os.access(
        os.fspath(folder), os.W_OK | os.X_OK)


def remove_backup_folder(path: Union[str, Path],
                         stem: str) -> BackupRemoval:
    """Remove a backup's folder in two steps, so that a removal that
    stops partway never leaves it under its name (v0.15.5). `stem` is
    the project folder's stem, which the hidden name carries.

    1. The path is looked at without following a link: absent, GONE;
       the look refused, LEFT_WHOLE; a link, or on Windows a junction,
       LINK, left as it is; anything but a folder, LEFT_WHOLE. A folder
       is renamed within its folder to the hidden name of a backup being
       made, with this moment's time, which nothing lists or restores.
       A refused rename is judged by the disk, never by the error's
       kind: the old path still there, or not to be looked at,
       LEFT_WHOLE; gone, with the hidden name there, a rename after all;
       both gone, GONE.
    2. The renamed folder is removed; when that stops, the marks inside
       it are cleared (`_clear_backup_marks`) and it is removed once
       more, every error passed over. Still there: REMAINS, with the
       hidden folder's path; else REMOVED.

    On Windows every path goes to the disk in its long form. Nothing is
    logged here, so the hidden name reaches no log line; the caller logs
    what it may of the backup's. An OSError is returned, never raised.
    """
    given = Path(path)
    old = disk_path(given)
    try:
        found = os.lstat(old)
    except FileNotFoundError:
        return BackupRemoval(REMOVAL_GONE)
    except OSError as e:
        return BackupRemoval(REMOVAL_LEFT_WHOLE, e)
    if _is_link_or_junction(found):
        return BackupRemoval(REMOVAL_LINK)
    if not stat.S_ISDIR(found.st_mode):
        return BackupRemoval(REMOVAL_LEFT_WHOLE, NotADirectoryError(
            errno.ENOTDIR, os.strerror(errno.ENOTDIR)))
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for _ in range(_BACKUP_NAME_TRIES):
        hidden = given.parent / _partial_backup_name(stem, timestamp)
        if not os.path.lexists(disk_path(hidden)):
            break
    else:
        return BackupRemoval(REMOVAL_LEFT_WHOLE, FileExistsError(
            errno.EEXIST, "No free hidden name for the backup"))
    error: Optional[BaseException] = None
    try:
        _rename_folder(Path(old), Path(disk_path(hidden)))
    except OSError as e:
        if _still_there(old):
            return BackupRemoval(REMOVAL_LEFT_WHOLE, e)
        if not _still_there(disk_path(hidden)):
            return BackupRemoval(REMOVAL_GONE, e)
        error = e       # renamed after all
    return _remove_renamed(hidden, error)


def _remove_renamed(hidden: Path,
                    error: Optional[BaseException]) -> BackupRemoval:
    """The second of `remove_backup_folder`'s steps: remove the folder
    under its hidden name, clearing its marks and trying once more when
    the first removal stops; the outcome is read from the disk."""
    target = disk_path(hidden)
    try:
        shutil.rmtree(target)
    except OSError as e:
        error = e
        _clear_backup_marks(target)
        try:
            shutil.rmtree(target, ignore_errors=True)
        except OSError:
            pass
    if _still_there(target):
        return BackupRemoval(REMOVAL_REMAINS, error, hidden)
    return BackupRemoval(REMOVAL_REMOVED, error)


def _name_backup(partial: Path, project_path: Path) -> Path:
    """Give a whole backup its name: `<project>_backup_<time>.qda`, the
    time of this moment, `_2`, `_3` and so on when that name is taken.
    A folder already under a name is never replaced (QA F2 / SEC D-3,
    S-H5): the rename to it fails and the next counter is tried."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for counter in range(1, _BACKUP_NAME_TRIES + 1):
        name = (f"{project_path.stem}_backup_{timestamp}.qda" if counter == 1
                else f"{project_path.stem}_backup_{timestamp}_{counter}.qda")
        final = project_path.parent / name
        if os.path.lexists(final):
            continue
        try:
            _rename_folder(partial, final)
        except OSError:
            if os.path.lexists(final) and os.path.isdir(partial):
                continue    # taken in the meantime: the next counter
            raise
        return final
    raise FileExistsError(errno.EEXIST, "No free name for the backup")


class StartedBackup:
    """A backup begun by `start_backup`: everything but the database
    copied into a folder under a hidden name. `finish` copies the
    database and gives the folder its name; `abandon` removes it. The
    first of the two to run settles it; the other then does nothing."""

    def __init__(self, project_path: Path, partial: Path,
                 database_source: Optional[Path], skipped: List[str],
                 report: Optional[Dict[str, Any]]):
        self.project_path = project_path
        self.partial = partial
        self.path: Optional[Path] = None
        self._database_source = database_source
        self._skipped = skipped
        self._report = report
        self._settled = False

    def finish(self, copy_as_file: bool = True) -> Path:
        """Copy the database into the backup and give it its name.

        Without `copy_as_file` (a write's backup, taken under the
        write's own lock), a database SQLite cannot copy is not copied
        as a file: the file copy opens and closes the database file
        outside SQLite, which on Linux and macOS drops every lock the
        process holds on it. The backup then fails and is removed.

        Raises:
            DatabaseLockedError: Another program kept the database locked
            OSError: The backup failed; it is removed
        """
        if self._settled:
            raise RuntimeError("This backup is already finished or "
                               "abandoned.")
        try:
            if self._database_source is not None:
                _copy_database(self._database_source,
                               self.partial / "data.qda", self._report,
                               copy_as_file=copy_as_file)
            _keep_folder_time(self.project_path, self.partial)
            final = _name_backup(self.partial, self.project_path)
        except DatabaseLockedError:
            # Another program kept the database locked (v0.14): no
            # backup, so nothing may be written; said as the lock it is
            logger.error("Failed to create backup: the database stayed "
                         "locked")
            self.abandon()
            raise
        except Exception as e:
            logger.error(f"Failed to create backup: {error_label(e)}")
            self.abandon()
            raise OSError(f"Backup failed: {error_label(e)}") from None
        self._settled = True
        self.path = final
        suffix = final.name[len(self.project_path.stem):]
        logger.info("Backup created successfully: (project folder name "
                    "withheld)%s", suffix)
        if self._report is not None:
            self._report["skipped_symlinks"] = self._skipped
        return final

    def abandon(self) -> None:
        """Remove the backup's folder, unless it is finished. A removal
        that fails leaves it under its hidden name, never listed, for a
        later backup's sweep."""
        if self._settled:
            return
        self._settled = True
        shutil.rmtree(self.partial, ignore_errors=True)


def start_backup(project_path: Union[str, Path],
                 report: Optional[Dict[str, Any]] = None) -> StartedBackup:
    """The first of a backup's two steps (v0.15.1): claim a folder under
    a hidden name beside the project and copy into it everything
    `backup_project` copies but the database. Leftovers of earlier
    backups are swept first, and the names list's temporary copies left
    by a write that did not end (v0.15.3), so the backup holds none
    over an hour old.

    Raises:
        FileNotFoundError: If project doesn't exist
        BackupWithoutDatabaseError: data.qda links outside the project
        BackupNameTooLongError: the hidden name is too long for the disk
            (`backup_name_too_long`); nothing was made
        PermissionError: EACCES, with no path, when the project folder
            is locked, append-only or cannot be written to (v0.15.5;
            macOS and Linux, never on Windows); nothing was swept or made
        OSError: If the copy fails; nothing is left under the backup's
            name, and the folder is removed
    """
    project_path = Path(project_path)

    # If given path to data.qda, get the parent folder
    if project_path.name == "data.qda":
        project_path = project_path.parent

    if not project_path.exists():
        raise FileNotFoundError(f"Project not found: {project_path}")

    if not project_path.is_dir():
        raise ValueError(f"Project path must be a directory: {project_path}")

    # A project folder Exegete cannot write in (v0.15.5) is refused
    # before anything is swept, claimed or copied: the change a backup
    # comes before cannot be made there, and the backup's folder would
    # take the project folder's marks and stay beside it. The error
    # carries no path, and its line no name.
    if _refuses_changes(project_path):
        logger.error("Failed to create backup: the project folder is "
                     "locked or cannot be written to")
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))

    sweep_partial_backups(project_path)
    sweep_names_list_leftovers(project_path)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    partial = project_path.parent / _partial_backup_name(project_path.stem,
                                                         timestamp)

    # The seventh route (re-verification R-5). A backup folder's name is
    # `<project folder stem>_backup_<timestamp>.qda`, so logging it in
    # full logs the project folder's own name, and a single-case study
    # is called after its participant. Fix round 1 closed that name out
    # of the journal row, the journal body, the manifest's two paths and
    # the file label; this pair of lines was missed, and the audit that
    # claimed to have followed every route to a log did not reach it.
    #
    # It is shared with every other backup-taking tool, so it is closed
    # here rather than in the flagship, and it is closed by dropping the
    # part that carries the name rather than the line: what identifies
    # WHICH backup among a project's backups is the timestamped suffix,
    # and that is what is kept. The folder lives beside the project, so
    # nothing that could be found before is unfindable now. The hidden
    # name is never logged.
    #
    # The `Failed to create backup` lines log the error's kind only
    # (v0.14): its text can carry the whole path, and the kind with the
    # system's name for it (`PermissionError EACCES`) says what failed.
    logger.info("Creating backup: (project folder name withheld)_backup_%s",
                timestamp)

    skipped: List[str] = []
    try:
        # The claim: an atomic mkdir, before anything is written
        partial.mkdir()
    except FileExistsError as e:
        # The folder appeared under someone else's hand and is never
        # ours to remove (S-H5)
        logger.error("Failed to create backup: %s", error_label(e))
        raise OSError(f"Backup failed: {error_label(e)}") from None
    except OSError as e:
        logger.error("Failed to create backup: %s", error_label(e))
        # A name too long for the hidden name (v0.15.5): said as such,
        # since no backup of this project can be made until its name is
        # shorter; nothing was made
        if backup_name_too_long(partial.name, e):
            raise BackupNameTooLongError(
                BACKUP_NAME_TOO_LONG_MESSAGE) from None
        raise OSError(f"Backup failed: {error_label(e)}") from None
    except Exception as e:
        logger.error(f"Failed to create backup: {error_label(e)}")
        raise OSError(f"Backup failed: {error_label(e)}") from None
    try:
        database_source = _copy_project_tree(project_path, partial, skipped,
                                             report, database_later=True,
                                             leave_out_top=MEDIA_FOLDERS)
    except BackupWithoutDatabaseError:
        # The copy would hold no database (fix round 1): no backup, so
        # nothing may be written
        logger.error("Failed to create backup: data.qda links outside "
                     "the project")
        shutil.rmtree(partial, ignore_errors=True)
        raise
    except Exception as e:
        logger.error(f"Failed to create backup: {error_label(e)}")
        # Never leave a partial tree behind (S-H5); one a removal misses
        # stays under its hidden name, never listed
        shutil.rmtree(partial, ignore_errors=True)
        raise OSError(f"Backup failed: {error_label(e)}") from None
    return StartedBackup(project_path, partial, database_source, skipped,
                         report)


def backup_project(project_path: Union[str, Path],
                   report: Optional[Dict[str, Any]] = None) -> Path:
    """Create a timestamped backup of a Qualcoder project: both of a
    backup's steps at once (`start_backup`, then `finish`).

    The whole project tree is copied, ai_data/ included, minus
    BACKUP_IGNORE_PATTERNS (QualCoder's own backup ignore set plus
    *.lock; see the constant above) and the audio and video folders
    (MEDIA_FOLDERS, v0.15.1); the database by SQLite's own copy.
    Symlinks pointing outside the project folder, dangling symlinks, and
    in-project symlink loops are skipped rather than followed (S-P1, see
    _copy_ignore).

    Args:
        project_path: Path to the .qda project folder
        report: Optional dict; on success receives "skipped_symlinks",
                the project-relative paths of skipped symlinks

    Returns:
        Path to the backup folder

    Raises:
        FileNotFoundError: If project doesn't exist
        PermissionError: EACCES, as `start_backup` raises it, when the
            project folder is locked, append-only or cannot be written
            to; nothing was made
        OSError: If backup fails
    """
    return start_backup(project_path, report).finish()


def copy_project_to_workspace(
    source_path: Union[str, Path],
    workspace: Optional[Union[str, Path]] = None,
    new_name: Optional[str] = None,
    report: Optional[Dict[str, Any]] = None
) -> Path:
    """Copy a Qualcoder project to the MCP workspace for safe modification.

    P1-4: the copy carries the whole tree, ai_data/ included (prompt
    library and chat history are user data), minus
    BACKUP_IGNORE_PATTERNS, the same set project backups use: the
    regenerable search.sqlite (QualCoder rebuilds it on open), sqlite
    sidecar files that may be mid-write, and lock files (a copied
    project_in_use.lock would trigger QualCoder's "not properly
    closed" prompt on the copy). Symlinks pointing outside the project
    folder, dangling symlinks, and in-project symlink loops are skipped
    rather than followed (S-P1, see _copy_ignore). A copy that holds no
    ai_data then gets an empty one (v0.15.0, AI_DATA_FOLDER). The names
    list's temporary copies at the project's top, with the real names in
    them, are left out whatever their age (v0.15.4), where a backup
    copies one under an hour old; the original is only read.

    Args:
        source_path: Path to the source .qda project
        workspace: Workspace directory (defaults to default_workspace())
        new_name: Optional new name for the project
        report: Optional dict; on success receives "skipped_symlinks",
                the project-relative paths of skipped symlinks

    Returns:
        Path to the copied project in workspace

    Raises:
        FileNotFoundError: If source doesn't exist
        ValueError: If new_name is not a plain filename
        OSError: If copy fails
    """
    source_path = Path(source_path)

    # If given path to data.qda, get the parent folder
    if source_path.name == "data.qda":
        source_path = source_path.parent

    if not source_path.exists():
        raise FileNotFoundError(f"Source project not found: {source_path}")

    # Setup workspace
    if workspace is None:
        workspace = default_workspace()
    else:
        workspace = Path(workspace)

    workspace.mkdir(parents=True, exist_ok=True)

    # Determine destination name. new_name is untrusted (model-supplied):
    # it must be a plain filename, never a path that escapes the workspace
    # (SEC S-1 — separators/'..'/absolute/control chars all rejected, the
    # same confinement every other file-writing tool in this server uses).
    if new_name:
        if not isinstance(new_name, str) or not new_name.strip():
            raise ValueError("new_name must be a non-empty string")
        candidate = unicodedata.normalize("NFC", new_name.strip())
        if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in candidate):
            raise ValueError("new_name must not contain control characters")
        if ('/' in candidate or '\\' in candidate or '..' in candidate
                or candidate != Path(candidate).name):
            raise ValueError(
                "new_name must be a plain filename without path separators "
                "or '..'"
            )
        dest_name = candidate if candidate.endswith('.qda') else f"{candidate}.qda"
    else:
        dest_name = source_path.name

    dest_path = workspace / dest_name

    # Check if destination already exists
    if dest_path.exists():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest_name = f"{dest_path.stem}_{timestamp}.qda"
        dest_path = workspace / dest_name

    # Defense in depth: the resolved destination MUST stay inside the
    # workspace, whatever new_name was
    workspace_resolved = workspace.resolve()
    dest_resolved = dest_path.resolve()
    if workspace_resolved != dest_resolved.parent and \
            workspace_resolved not in dest_resolved.parents:
        raise ValueError("refusing to copy the project outside the workspace")

    # The destination's name is the project's (or one the caller chose),
    # so it stays out of the log (v0.14); the result names it.
    logger.info("Copying project to workspace (folder name withheld)")

    skipped: List[str] = []
    try:
        dest_path.mkdir()
    except FileExistsError as e:
        # The destination appeared under someone else's hand between the
        # existence check and the copy; never touch it (S-H5)
        logger.error("Failed to copy project: %s", error_label(e))
        raise OSError(f"Copy failed: {error_label(e)}") from None
    except Exception as e:
        logger.error(f"Failed to copy project: {error_label(e)}")
        raise OSError(f"Copy failed: {error_label(e)}") from None
    try:
        # The database consistently, as a backup is made (v0.14): a copy
        # taken while QualCoder writes holds what was last committed.
        # Unlike a backup, it leaves out every temporary copy of the names
        # list, however young (v0.15.4): the original is only read; and
        # the project's id, so that the copy makes its own and the
        # sessions it carries read there as having come with the project.
        # The copy whole then loses the marks it took from the original
        # (v0.15.5): a locked or read-only project gives a copy that can
        # be changed, and one that fails can be removed
        try:
            _copy_project_tree(source_path, dest_path, skipped, report,
                               leave_out_names_leftovers=True,
                               leave_out_project_id=True)
        finally:
            clear_copy_marks(dest_path)
        # A copy with no ai_data gets an empty one, as create_project
        # makes (AI_DATA_FOLDER: spares QualCoder 4.0 a race on its first
        # open); one the copy carries is left as it is
        if not os.path.lexists(dest_path / AI_DATA_FOLDER):
            (dest_path / AI_DATA_FOLDER).mkdir()
        logger.info("Project copied successfully (folder name withheld)")
        if report is not None:
            report["skipped_symlinks"] = skipped
        return dest_path
    except DatabaseLockedError:
        logger.error("Failed to copy project: the database stayed locked")
        shutil.rmtree(dest_path, ignore_errors=True)
        raise
    except BackupWithoutDatabaseError:
        logger.error("Failed to copy project: data.qda links outside the "
                     "project")
        shutil.rmtree(dest_path, ignore_errors=True)
        raise
    except Exception as e:
        logger.error(f"Failed to copy project: {error_label(e)}")
        # Never leave a partial project copy behind (S-H5)
        shutil.rmtree(dest_path, ignore_errors=True)
        raise OSError(f"Copy failed: {error_label(e)}") from None


def memo_has_private_zone(memo: Any) -> bool:
    """Whether a stored memo carries a '#####' private section."""
    return split_public_private_memo(memo)[1] != ""


PSEUDONYMS_JSON_NAME = "pseudonyms.json"
# How each of the reader's four refusals opens (v0.15.0): the project's
# list, in QualCoder's format, whichever program wrote it.
_NAMES_LIST_UNREADABLE = (
    f"The project's names list ({PSEUDONYMS_JSON_NAME}, a list of "
    f"{{original, pseudonym}} entries in QualCoder's format) could not "
    f"be read")


class NamesListEncodingError(ValueError):
    """The reader's refusal of a names list in neither UTF-8 nor this
    machine's default encoding, the one of its refusals that sends the
    researcher to a text editor (v0.15.4): its own kind, so that an
    answer giving it can add the warning about editors with an AI
    assistant of their own. A `ValueError` still, words unchanged."""


# The sidecar is a short list of short strings. A megabyte is orders of
# magnitude past any real one and stops a mistaken or hostile file being
# read into memory whole.
PSEUDONYMS_JSON_MAX_BYTES = 1024 * 1024


def _read_pseudonyms_json_bytes(path: Path) -> Tuple[bytes, int]:
    """The bytes of pseudonyms.json, read only if it is a regular file,
    and the permission bits of the file they were read from.

    Opened non-blocking and checked with `fstat` before anything is read,
    so a FIFO (or a device, or a directory) at that name is refused at
    once rather than stopping the server until something writes to it,
    and a file larger than the limit is refused by its size rather than
    read whole first; at most the limit and one byte are ever read, so a
    file that grows after the check is refused too (Brief 2 fix round 1,
    Security S-5). Every refusal is value-free. The permission bits come
    from the same `fstat` of the descriptor that was read, so a name
    swapped for a link after the read cannot lend another file's mode to
    the save (fix round 2, RS-2).
    """
    too_large = (f"{PSEUDONYMS_JSON_NAME} is larger than "
                 f"{PSEUDONYMS_JSON_MAX_BYTES} bytes and was not read.")
    flags = (os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
             | getattr(os, "O_BINARY", 0))
    fd = os.open(str(path), flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(
                f"{PSEUDONYMS_JSON_NAME} in the project folder is not a "
                f"regular file and was not read.")
        if info.st_size > PSEUDONYMS_JSON_MAX_BYTES:
            raise ValueError(too_large)
        chunks: List[bytes] = []
        remaining = PSEUDONYMS_JSON_MAX_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    finally:
        os.close(fd)
    raw = b"".join(chunks)
    if len(raw) > PSEUDONYMS_JSON_MAX_BYTES:
        raise ValueError(too_large)
    return raw, stat.S_IMODE(info.st_mode)


def pseudonyms_json_fingerprint(folder: Union[str, Path]) -> Optional[str]:
    """What the `pseudonyms.json` in `folder` is, for comparison only.

    None when there is none; the SHA-256 of its bytes when it is a
    regular file this reader takes (`_read_pseudonyms_json_bytes`: no
    FIFO, nothing past the size limit); "link" for a symbolic link,
    which is not followed; "unreadable" for anything else there. The
    bytes are never returned. Used to say when a restore makes the
    project's file appear, disappear or change, and which backups hold
    one the project does not (Brief 2, merge fix M3). Never raises.
    """
    try:
        path = Path(folder) / PSEUDONYMS_JSON_NAME
        if not os.path.lexists(str(path)):
            return None
        if path.is_symlink():
            return "link"
        raw, _mode = _read_pseudonyms_json_bytes(path)
        return hashlib.sha256(raw).hexdigest()
    except Exception:                                   # noqa: BLE001
        return "unreadable"


# What a restore's preview counts in the project now and in the backup
# (v0.15.1): each kind of row by the format's own tables, every coder's
# rows together. Codings are the text, image and audio-video codings
# together.
PROJECT_COUNT_TABLES = (
    ("files", ("source",)),
    ("codes", ("code_name",)),
    ("categories", ("code_cat",)),
    ("codings", ("code_text", "code_image", "code_av")),
    ("cases", ("cases",)),
    ("annotations", ("annotation",)),
    ("journal_entries", ("journal",)),
)


def project_counts(folder: Union[str, Path], immutable: bool = False
                   ) -> Optional[Dict[str, Optional[int]]]:
    """How many rows of each kind (`PROJECT_COUNT_TABLES`) the project, or
    the backup, in `folder` holds: every coder's rows, no coder named.
    A kind whose table the schema lacks is None (codings: when it lacks
    all three tables).

    Never waits: the database is opened read-only with no wait on
    another program's lock, so a database being written, or one that
    cannot be opened, gives None, as a whole. A backup (`immutable`) is
    opened immutable too, so no side file is ever made beside its
    database; the caller has refused an unclean backup, or one whose
    database is a link, first. Never raises."""
    data = Path(folder) / "data.qda"
    try:
        uri = (_sqlite_ro_immutable_uri(data) if immutable
               else _sqlite_ro_uri(data))
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as con:
            tables = {row[0].lower() for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            counts: Dict[str, Optional[int]] = {}
            for kind, names in PROJECT_COUNT_TABLES:
                present = [name for name in names if name in tables]
                counts[kind] = (sum(
                    con.execute(f'SELECT COUNT(*) FROM "{name}"')
                    .fetchone()[0] for name in present)
                    if present else None)
            return counts
    except Exception:                                   # noqa: BLE001
        return None


def read_project_pseudonyms(project_folder: Union[str, Path]
                            ) -> Tuple[List[Dict[str, str]], str]:
    """QualCoder's own `pseudonyms.json`, read the way it is written.

    Upstream writes the file with `json.dump(..., indent=2)` through an
    `open(path, 'w')` that names NO encoding (`pseudonyms.py:92`, and it
    reads it back the same way at `:122`), so what is on disk is whatever
    the platform default was on the machine that wrote it: UTF-8 on macOS
    and Linux, typically cp1252 on Windows. A reader that assumes UTF-8
    therefore fails on a file a Windows QualCoder wrote with an accented
    name in it.

    So the bytes are decoded as UTF-8 first, with a leading byte-order
    mark stripped if there is one, and as the platform default only if
    that fails. Which one worked is RETURNED rather than guessed at,
    because the answer matters to anyone comparing our counts with
    QualCoder's.

    The path is built from the resolved project folder and never from a
    caller's string, and a symlink pointing out of the project is
    refused rather than followed (the S-P1 rule the backup copier
    already applies).

    Returns (entries, encoding_used); entries carry exactly `original`
    and `pseudonym`, and any other key upstream or a future version adds
    is ignored on read, never rewritten.

    Raises:
        FileNotFoundError: no sidecar in this project.
        ValueError: the file is not QualCoder's list of entries.
    """
    entries, encoding, _data, _mode = read_project_pseudonyms_with_raw(
        project_folder)
    return entries, encoding


def read_project_pseudonyms_with_raw(project_folder: Union[str, Path]
                                     ) -> Tuple[List[Dict[str, str]], str,
                                                List[Any], int]:
    """`read_project_pseudonyms`, the list exactly as parsed, and the
    permission bits of the file read.

    The save into the file (Brief 2) writes the existing entries back
    verbatim, extra keys included, from this one read rather than from a
    second read of the file, and gives the new file the mode of the one
    it read, taken from the descriptor it read rather than from the path
    afterwards (fix round 2, RS-2).
    """
    folder = Path(project_folder)
    path = folder / PSEUDONYMS_JSON_NAME
    if not os.path.lexists(str(path)):
        raise FileNotFoundError(
            f"{PSEUDONYMS_JSON_NAME} was not found in the project folder.")
    if path.is_symlink():
        try:
            inside = path.resolve().is_relative_to(folder.resolve())
        except (OSError, AttributeError):
            inside = False
        if not inside:
            raise ValueError(
                f"{PSEUDONYMS_JSON_NAME} in the project folder is a link to "
                f"a file outside the project and was not read.")
    raw, mode = _read_pseudonyms_json_bytes(path)
    try:
        text = raw.decode("utf-8-sig")
        encoding = "utf-8-sig" if raw[:3] == b"\xef\xbb\xbf" else "utf-8"
    except UnicodeDecodeError:
        encoding = locale.getpreferredencoding(False)
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            raise NamesListEncodingError(
                f"{_NAMES_LIST_UNREADABLE}: it is neither UTF-8 nor this "
                f"machine's default encoding ({encoding}). A file written "
                f"on Windows, by QualCoder or another program, is usually "
                f"in the Windows default encoding, which this machine "
                f"cannot read; ask the researcher to open it in a text "
                f"editor and save it as UTF-8.") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        # `msg` names the syntax problem and the position; it never
        # carries a value out of the file.
        raise ValueError(
            f"{_NAMES_LIST_UNREADABLE}: {e.msg} at line {e.lineno}."
        ) from None
    if not isinstance(data, list):
        raise ValueError(
            f"{_NAMES_LIST_UNREADABLE}: the file holds a "
            f"{type(data).__name__}, not a list.")
    entries: List[Dict[str, str]] = []
    for index, item in enumerate(data):
        if not isinstance(item, dict) or not isinstance(
                item.get("original"), str) or not isinstance(
                item.get("pseudonym"), str):
            raise ValueError(
                f"{_NAMES_LIST_UNREADABLE}: entry {index} is not an object "
                f"with two text values.")
        entries.append({"original": item["original"],
                        "pseudonym": item["pseudonym"]})
    return entries, encoding, data, mode


def hidden_coder_refusal(kind: str, row_id: int,
                         override: str = "allow_hidden_coder") -> str:
    """Count-free, name-free refusal for a hidden coder's row (Tier 2).

    Says only that the target belongs to a coder currently hidden in
    QualCoder and that the override is required; never the coder's name,
    never how many coders are hidden. Its very presence discloses that
    the row belongs to a hidden coder, a trade the owner accepted and
    PRIVACY.md documents.
    """
    return (f"{kind} {row_id} belongs to a coder the project hides; "
            f"nothing was changed. Pass {override}=true to change it "
            f"anyway, or ask the researcher to unhide the coder in "
            f"QualCoder.")


def private_note_refusal(kind: str, row_id: int,
                         override: str = "confirm_private_note_deletion"
                         ) -> str:
    """Content-free refusal for deleting a row that carries a private note.

    Says only that the row carries a '#####' private note the assistant
    cannot see and that the override is required; never quotes, counts or
    characterises the note (S-P2). Its very presence discloses that a
    private note exists on the row, a trade the owner accepted and
    PRIVACY.md documents.
    """
    # The marker itself is deliberately not spelled out here: tool output
    # stays marker-free, so a marker in any result always means a leak
    return (f"{kind} {row_id} carries a private note (a memo section the "
            f"assistant cannot see); nothing was deleted. Pass "
            f"{override}=true to delete it anyway; a backup is taken "
            f"first.")


def _append_provenance_block(target_memo: Any, block: str) -> str:
    """Place a merge provenance block into a target memo (P1-1 recipe).

    Upstream's GUI merges compute (target_memo + block).strip()
    (code_tree.py:1413 for categories, :1521-1538 for codes at pin
    9bddf17). This server applies the same recipe to the target's PUBLIC
    zone only: with no '#####' suffix on the target the result is
    byte-identical to upstream; with one, the block lands before the
    marker and the private suffix survives verbatim at the end, re-joined
    by the whitespace run that separated it. The block itself may carry
    the source memo whole, marker included: anything after a marker the
    SOURCE brought along stays AI-hidden in the target, exactly where
    upstream puts it. Shared by merge_codes and merge_category so the
    two can never drift (S-M2).
    """
    target_public, target_private = split_public_private_memo(
        target_memo or "")
    if target_private == "":
        return (target_public + block).strip()
    trimmed = target_public.rstrip(" \t\r\n")
    separator = target_public[len(trimmed):]
    return (target_public + block).strip() + separator + target_private


def escape_like_pattern(pattern: str) -> str:
    """Escape SQLite LIKE wildcards in user input.

    Args:
        pattern: User input string

    Returns:
        Escaped pattern safe for LIKE queries
    """
    if not isinstance(pattern, str):
        raise TypeError(f"Pattern must be a string, got {type(pattern).__name__}")

    # Escape backslash first, then wildcards
    pattern = pattern.replace('\\', '\\\\')
    pattern = pattern.replace('%', '\\%')
    pattern = pattern.replace('_', '\\_')
    return pattern


# ======================================================================
# The record of a change (v0.15.2): the capture's SQL
# ======================================================================
# The rows a write touches are found by TEMP triggers on the write
# connection, inside the write's own transaction, and nothing is stored
# in the project's file: QualcoderDatabase.start_capture and
# finish_capture below, change_record.py for the record itself. The
# project's names are data: each table's and column's name is read with
# its name bound as a parameter and enters the capture's SQL only through
# `_quoted`; a table is logged by its number in the capture's own list,
# never by its name. The SQL fragments that start with no statement word
# are raw strings, which the texts check reads as code, not as prose.

CAPTURE_PREFIX = "exegete_capture_"
CAPTURE_LOG = CAPTURE_PREFIX + "log"
CAPTURE_FUNCTION = "exegete_row_digest"
CAPTURE_SAVEPOINT = "exegete_capture"
# The format's tables whose rows hold positions in a file's text, by the
# file's id in `fid`: the record keeps a digest of each such file's text
POSITIONED_TABLES = frozenset({"code_text", "annotation", "case_text"})
# The format's one-row table, and its column digested apart from the rest
# of the row (QualCoder 4.0 writes it at every open; undo sets it aside)
ONE_ROW_TABLE = "project"
ONE_ROW_APART = "codername"


class _NotRecorded(Exception):
    """A capture that cannot give a record (a value it could not digest,
    a row without a key, trusted_schema left on); the write goes ahead
    unrecorded. Made by `_not_recorded`, which logs the reason."""


def _not_recorded(reason: str) -> _NotRecorded:
    logger.info("This change is not recorded: %s", reason)
    return _NotRecorded()


class CaptureTable(NamedTuple):
    """One table of a capture, as `_capture_tables` reads it."""
    number: int                  # the table's number in the capture's list
    name: str
    columns: Tuple[str, ...]     # digested, in order (`apart` left out)
    key: Optional[str]           # the key's column
    key_kind: str                # "integer", "digest", "one_row" or "none"
    apart: Optional[str]         # the column digested apart
    fid: Optional[str]           # the column holding the file's id


def _quoted(name: str) -> str:
    """A name read from the project as SQL takes it: in double quotes,
    each double quote doubled. The only way a project's name enters the
    capture's SQL."""
    return '"' + str(name).replace('"', '""') + '"'


def _capture_refusal(conn) -> Optional[str]:
    """Why the project's file keeps the capture out, or None.

    A trigger of the project's own: recursive_triggers could let it fire
    itself to SQLite's depth limit and fail the write, or write rows it
    does not write today (neither QualCoder 3.8.2 nor 4.0 makes one, nor
    does Exegete). An object of the project's whose SQL names the
    capture's function: trusted_schema keeps a view or a DEFAULT from
    calling it, but SQLite checks a generated column or a CHECK
    constraint when it reads the schema, which the write connection has
    read before the capture sets trusted_schema off, so the setting
    alone does not keep them from calling it."""
    if conn.execute("SELECT count(*) FROM main.sqlite_master "
                    "WHERE type = 'trigger'").fetchone()[0]:
        return "the project holds triggers of its own"
    if conn.execute("SELECT count(*) FROM main.sqlite_master "
                    "WHERE instr(lower(sql), ?) > 0",
                    (CAPTURE_FUNCTION,)).fetchone()[0]:
        return "the project's schema names the capture's function"
    return None


def _pragma_value(conn, pragma: str) -> Optional[int]:
    """A setting's value, None where this SQLite does not know it."""
    row = conn.execute(f"PRAGMA {pragma}").fetchone()
    return None if row is None else row[0]


def _trusted_schema(conn) -> Optional[int]:
    """trusted_schema read back; SQLite before 3.31 ignores the setting
    and gives nothing."""
    return _pragma_value(conn, "trusted_schema")


def _unique_columns(conn, table: str) -> List[str]:
    """The columns that hold a unique value each, alone: the primary
    key's index first, then a UNIQUE constraint's, then a unique index's
    (partial ones left out), each family by its index's name."""
    rank = {"pk": 0, "u": 1, "c": 2}
    indexes = sorted(
        (row for row in conn.execute(
            'SELECT name, "unique", origin, partial '
            "FROM pragma_index_list(?, 'main')", (table,)).fetchall()
         if row[1] and not row[3]),
        key=lambda row: (rank.get(row[2], 3), str(row[0])))
    found = []
    for index in indexes:
        columns = conn.execute("SELECT name FROM pragma_index_info(?, 'main')",
                               (index[0],)).fetchall()
        if len(columns) == 1 and columns[0][0] is not None:
            found.append(columns[0][0])
    return found


def _capture_table(conn, number: int, name: str) -> CaptureTable:
    info = conn.execute("SELECT name, type, pk FROM pragma_table_info"
                        "(?, 'main') ORDER BY cid", (name,)).fetchall()
    columns = [row[0] for row in info]
    lowered = {str(column).lower(): column for column in columns}
    apart = fid = key = None
    if str(name).lower() == ONE_ROW_TABLE:
        key_kind = "one_row"
        apart = lowered.get(ONE_ROW_APART)
    else:
        primary = [row for row in info if row[2]]
        if len(primary) == 1 and \
                str(primary[0][1] or "").strip().upper() == "INTEGER":
            key, key_kind = primary[0][0], "integer"
        else:
            unique = _unique_columns(conn, name)
            key, key_kind = (unique[0], "digest") if unique else (None, "none")
        if str(name).lower() in POSITIONED_TABLES and key_kind == "integer":
            fid = lowered.get("fid")
    return CaptureTable(number, name,
                        tuple(c for c in columns if c != apart), key,
                        key_kind, apart, fid)


def _capture_tables(conn) -> List[CaptureTable]:
    """Every table of the project but SQLite's own, numbered in name
    order."""
    names = [row[0] for row in conn.execute(
        "SELECT name FROM main.sqlite_master WHERE type = 'table' "
        "ORDER BY name").fetchall()
        if not str(row[0]).lower().startswith("sqlite_")]
    return [_capture_table(conn, number, name)
            for number, name in enumerate(names, start=1)]


def _digest_sql(label: str, columns: Sequence[str], prefix: str) -> str:
    """The SQL function over columns, each as its type and its bytes:
    `CAST(... AS BLOB)` so nothing is decoded on the way."""
    parts = "".join(rf", typeof({prefix}{_quoted(column)}), "
                    rf"CAST({prefix}{_quoted(column)} AS BLOB)"
                    for column in columns)
    return f"{CAPTURE_FUNCTION}('{label}'{parts})"


def _key_sql(table: CaptureTable, prefix: str) -> str:
    """A row's key in the log: the integer key as it is; a unique name
    digested (NULL when the value is NULL, which no record can hold); the
    one-row table's, and a table without a key, 0."""
    if table.key_kind == "integer":
        return f"{prefix}{_quoted(table.key)}"
    if table.key_kind == "digest":
        column = f"{prefix}{_quoted(table.key)}"
        return (rf"(CASE WHEN {column} IS NULL THEN NULL ELSE "
                rf"{_digest_sql('key', [table.key], prefix)} END)")
    return "0"


def _apart_sql(table: CaptureTable, prefix: str) -> str:
    return ("NULL" if table.apart is None
            else _digest_sql("apart", [table.apart], prefix))


def _fid_sql(table: CaptureTable, prefix: str) -> str:
    return "NULL" if table.fid is None else f"{prefix}{_quoted(table.fid)}"


def _log_insert(number: int, key: str, kind: str, old: str, apart: str,
                fid: str, condition: str = "") -> str:
    """One row into the log, unless the row's key is logged already, so
    each row's first firing is kept. The log, an INSERT's target inside a
    trigger, is named unqualified, as SQLite requires there; a TEMP
    trigger finds it in temp first.

    The key is looked up with a unary plus, which takes away a column's
    affinity and leaves its value as it is. Compared with a key column of
    integer affinity, the log's `k`, which has no declared type, would be
    given numeric affinity, and the log's index would then serve `t`
    alone: every firing would read the table's whole log, and the
    capture's time would grow with the square of the rows a change
    touches."""
    return (f'INSERT INTO "{CAPTURE_LOG}" (t, k, kind, old, apart, fid) '
            f"SELECT {number}, {key}, {kind}, {old}, {apart}, {fid} "
            f"WHERE {condition}NOT EXISTS (SELECT 1 FROM "
            f'temp."{CAPTURE_LOG}" WHERE t = {number} AND k = +{key});')


def _trigger_statements(table: CaptureTable) -> List[str]:
    """The three TEMP triggers on one table. An update that changes a key
    logs the old key as removed and the new one as added; an update or a
    deletion logs the old row's digest, made inside the trigger, so no
    old value is stored, even in SQLite's temporary storage. A temporary
    trigger's own name cannot be qualified (SQLite refuses it): TEMP
    names its schema."""
    n, on = table.number, f"main.{_quoted(table.name)}"
    old_key, new_key = _key_sql(table, "OLD."), _key_sql(table, "NEW.")
    old_row = _digest_sql("row", table.columns, "OLD.")
    old_apart, old_fid = _apart_sql(table, "OLD."), _fid_sql(table, "OLD.")
    added = _log_insert(n, new_key, "'i'", "NULL", "NULL",
                        _fid_sql(table, "NEW."))
    head = f'CREATE TEMP TRIGGER "{CAPTURE_PREFIX}{n}_'
    return [
        rf'{head}i" AFTER INSERT ON {on} BEGIN {added} END',
        rf'{head}u" AFTER UPDATE ON {on} BEGIN '
        + _log_insert(n, old_key, rf"CASE WHEN {old_key} IS {new_key} THEN "
                      rf"'u' ELSE 'd' END", old_row, old_apart, old_fid)
        + " " + _log_insert(n, new_key, "'i'", "NULL", "NULL",
                            _fid_sql(table, "NEW."),
                            f"{old_key} IS NOT {new_key} AND ")
        + " END",
        rf'{head}d" AFTER DELETE ON {on} BEGIN '
        + _log_insert(n, old_key, "'d'", old_row, old_apart, old_fid)
        + " END"]


def _standing_triggers(conn) -> List[str]:
    """The capture's TEMP triggers that stand on the connection."""
    return [row[0] for row in conn.execute(
        "SELECT name FROM temp.sqlite_master WHERE type = 'trigger' "
        "AND substr(name, 1, ?) = ?",
        (len(CAPTURE_PREFIX), CAPTURE_PREFIX)).fetchall()]


def _drop_capture_objects(conn) -> None:
    """Drop the capture's TEMP triggers, then its log (its index goes
    with it)."""
    for name in _standing_triggers(conn):
        conn.execute(f"DROP TRIGGER IF EXISTS temp.{_quoted(name)}")
    conn.execute(f'DROP TABLE IF EXISTS temp."{CAPTURE_LOG}"')


def _end_capture(conn, before: Tuple[Optional[int], Optional[int]],
                 drop: bool = True, registered: bool = True) -> None:
    """Take the capture away: its TEMP objects when `drop` (a capture
    half made is taken back by its savepoint instead), then its function,
    when `registered`, once no trigger of it stands (a trigger calling a
    function gone fails its write), then the two settings as they were,
    which a savepoint does not hold. Python's sqlite3 has no call that
    unregisters a function: registered as None it refuses every call,
    which is what its removal is for."""
    if conn is None:
        return
    try:
        if drop:
            _drop_capture_objects(conn)
        standing = bool(_standing_triggers(conn))
    except sqlite3.Error:
        standing = True
    if registered and not standing:
        try:
            conn.create_function(CAPTURE_FUNCTION, -1, None)
        except sqlite3.Error:
            pass
    trusted, recursive = before
    for pragma, value in (("recursive_triggers", recursive),
                          ("trusted_schema", trusted)):
        if isinstance(value, int):
            try:
                conn.execute(f"PRAGMA {pragma} = {1 if value else 0}")
            except sqlite3.Error:
                pass


def _rows_now(conn, table: CaptureTable) -> Dict[Any, Tuple]:
    """Each logged row of a table read again by its key, the same way the
    triggers read it: key -> (row digest, apart digest, file id)."""
    row_sql = _digest_sql("row", table.columns, "r.")
    if table.key_kind == "integer":
        key = f"r.{_quoted(table.key)}"
        return {row[0]: tuple(row[1:]) for row in conn.execute(
            f"SELECT {key}, {row_sql}, NULL, {_fid_sql(table, 'r.')} "
            f"FROM main.{_quoted(table.name)} AS r WHERE {key} IN "
            f'(SELECT k FROM temp."{CAPTURE_LOG}" WHERE t = ?)',
            (table.number,)).fetchall()}
    if table.key_kind == "digest":
        return {row[0]: tuple(row[1:]) for row in conn.execute(
            f"SELECT {_key_sql(table, 'r.')}, {row_sql}, NULL, NULL "
            f"FROM main.{_quoted(table.name)} AS r").fetchall()
            if row[0] is not None}
    if table.key_kind == "one_row":
        rows = conn.execute(
            f"SELECT {row_sql}, {_apart_sql(table, 'r.')}, NULL "
            f"FROM main.{_quoted(table.name)} AS r").fetchall()
        if len(rows) > 1:
            raise _not_recorded("the one-row table holds more than one "
                                "row")
        return {0: tuple(rows[0])} if rows else {}
    return {}


def _text_digests(conn, files: Sequence[int]) -> List[Dict[str, Any]]:
    """Each file's text, by its id, as a digest of its bytes; None for a
    file that is not there."""
    texts = []
    for fid in files:
        row = conn.execute(
            f"SELECT {_digest_sql('text', ['fulltext'], '')} "
            f'FROM main."source" WHERE "id" = ?', (fid,)).fetchone()
        value = None if row is None else row[0]
        if value == change_record.UNREADABLE:
            raise _not_recorded("a file's text could not be digested")
        texts.append({"file": fid, "digest": value})
    return texts


def _checked_key(table: CaptureTable, key: Any) -> Any:
    """A logged key as a record may keep it: an integer, or a digest."""
    if table.key_kind == "one_row":
        return None
    if table.key_kind == "integer" and isinstance(key, int) \
            and not isinstance(key, bool):
        return key
    if table.key_kind == "digest" and isinstance(key, str) \
            and change_record.HEX_32.fullmatch(key):
        return key
    raise _not_recorded("a row without a key a record can keep")


def _captured(conn, tables: Sequence[CaptureTable]) -> Dict[str, Any]:
    """What the log holds, as the record keeps it: each touched row by
    table and key, its digest before and after (None for absent), a row
    with equal digests dropped; the touched tables' keys and columns; the
    digests of the files' texts under rows with positions."""
    by_number = {table.number: table for table in tables}
    logged = conn.execute(
        f'SELECT t, k, kind, old, apart, fid FROM temp."{CAPTURE_LOG}" '
        "ORDER BY rowid").fetchall()
    now = {number: _rows_now(conn, by_number[number])
           for number in sorted({row[0] for row in logged})}
    rows, touched, files = [], {}, set()
    for number, key, kind, old, apart, fid in logged:
        table = by_number[number]
        kept_key = _checked_key(table, key)
        after = now[number].get(0 if table.key_kind == "one_row" else key)
        entry = {"table": table.name, "key": kept_key,
                 "before": None if kind == "i" else old,
                 "after": None if after is None else after[0]}
        if table.apart is not None:
            entry["apart_before"] = None if kind == "i" else apart
            entry["apart_after"] = None if after is None else after[1]
        digests = [value for field, value in entry.items()
                   if field not in ("table", "key")]
        if change_record.UNREADABLE in digests:
            raise _not_recorded("a value could not be digested")
        if entry["before"] == entry["after"] and \
                entry.get("apart_before") == entry.get("apart_after"):
            continue
        rows.append(entry)
        touched[table.name] = table
        if table.fid is not None:
            for value in (fid, None if after is None else after[2]):
                if value is None:
                    continue
                if not isinstance(value, int) or isinstance(value, bool):
                    raise _not_recorded("a file id a record cannot keep")
                files.add(value)
    return {"tables": {name: _table_entry(table)
                       for name, table in touched.items()},
            "rows": rows, "texts": _text_digests(conn, sorted(files))}


def _table_entry(table: CaptureTable) -> Dict[str, Any]:
    entry = {"key": table.key, "key_kind": table.key_kind,
             "columns": list(table.columns)}
    if table.apart is not None:
        entry["apart"] = table.apart
    return entry


def _register_capture_function(conn, function) -> None:
    """Registered as qc_text_contains is: deterministic where this Python
    and SQLite allow it. A generated column could then call it, which
    `_capture_refusal` and trusted_schema prevent."""
    try:
        conn.create_function(CAPTURE_FUNCTION, -1, function,
                             deterministic=True)
    except (TypeError, sqlite3.NotSupportedError):
        conn.create_function(CAPTURE_FUNCTION, -1, function)


class _Capture(NamedTuple):
    tables: List[CaptureTable]
    before: Tuple[Optional[int], Optional[int]]
    secret: str


# ======================================================================
# A pseudonymisation run's content (v0.15.2): the whole project as the
# run left it
# ======================================================================
# A run is undone only while nothing has been written to the project
# since it (the owner's rule), so its record keeps, for each of the
# project's own tables, a keyed digest of its columns' names and the
# sorted list of its rows' digests, each row read as the capture reads
# it (`typeof` and `CAST(... AS BLOB)`, nothing decoded), so that a
# column added to a table with no rows counts too. Sorted, so that
# neither a row's place in the file nor the order of a scan counts:
# QualCoder runs VACUUM each time it opens a project (qc40 __main__.py
# 2865 to 2867, qc382 3023 to 3024, at b95e021). QualCoder's
# bookkeeping when it opens a project is set aside (qc40 app.py 1555 to
# 1677, __main__.py 2866 to 2871): the project row's coder name, which
# the capture sets aside already, and in the coder list a name added or
# made visible again. The coder list's own names are kept each by its
# row's digest, so that one removed or hidden since still counts.

CODER_LIST_TABLE = "coder_names"
CODER_LIST_VISIBILITY = "visibility"


class ContentRow(NamedTuple):
    """One row as a run's content reads it."""
    key: Any                    # its key as a record keeps it
    digest: str                 # as the capture's triggers make it
    if_hidden: Optional[str]    # a visible coder's row, digested hidden


def is_coder_list(table: CaptureTable) -> bool:
    """The coder list, keyed by its names: its rows are compared by name,
    so that QualCoder's additions are set aside."""
    return (str(table.name).lower() == CODER_LIST_TABLE
            and table.key_kind == "digest")


def content_rows(conn, table: CaptureTable, fn) -> Iterator[ContentRow]:
    """Each row of a table, read as the capture reads it: its key as a
    record keeps it (the integer key, a unique column's digest, None for
    the one-row table and a table without a key) and its digest over the
    capture's columns, `fn` being change_record.row_function. A row of
    the coder list whose visibility is 1 is also digested as if it were
    0, which tells a name made visible again. Raises ValueError for a
    value that cannot be digested, sqlite3.Error for a read that fails."""
    columns = list(table.columns)
    if not columns:
        return
    lowered = [str(column).lower() for column in columns]
    key_at = (lowered.index(str(table.key).lower())
              if table.key_kind == "digest" else None)
    shown_at = (lowered.index(CODER_LIST_VISIBILITY)
                if is_coder_list(table) and CODER_LIST_VISIBILITY in lowered
                else None)
    head = (f"r.{_quoted(table.key)}" if table.key_kind == "integer"
            else "NULL")
    parts = ", ".join(rf"typeof(r.{_quoted(c)}), CAST(r.{_quoted(c)} AS BLOB)"
                      for c in columns)
    cursor = conn.cursor()
    try:
        cursor.row_factory = None
        for row in cursor.execute(
                f"SELECT {head}, {parts} FROM main.{_quoted(table.name)} "
                f"AS r"):
            pairs = []
            for i in range(len(columns)):
                kind, raw = row[1 + 2 * i], row[2 + 2 * i]
                if raw is not None and not isinstance(raw, bytes):
                    raw = bytes(raw)
                pairs.append((kind, raw))
            digest = fn("row", *(v for pair in pairs for v in pair))
            if digest == change_record.UNREADABLE:
                raise ValueError("a value could not be digested")
            key: Any = None
            if table.key_kind == "integer":
                key = row[0]
            elif key_at is not None:
                key = fn("key", *pairs[key_at])
                if pairs[key_at][0] == "null" or \
                        key == change_record.UNREADABLE:
                    raise ValueError("a key could not be digested")
            if_hidden = None
            if shown_at is not None and pairs[shown_at] == ("integer", b"1"):
                hidden = list(pairs)
                hidden[shown_at] = ("integer", b"0")
                if_hidden = fn("row", *(v for pair in hidden for v in pair))
            yield ContentRow(key, digest, if_hidden)
    finally:
        cursor.close()


def project_content(conn, secret: str,
                    tables: Optional[Sequence[CaptureTable]] = None
                    ) -> Dict[str, Any]:
    """The project's content as a run's record keeps it: {"tables": each
    table's name to the keyed digest of its columns and its rows'
    digests, sorted (`table_content`), the coder list left out; "coders":
    each name of the coder list, by its key's digest, to its row's
    digest}. Reads every table; raises as `content_rows` does."""
    fn = change_record.row_function(secret)
    tables = _capture_tables(conn) if tables is None else tables
    found: Dict[str, str] = {}
    coders: Dict[str, str] = {}
    for table in tables:
        if is_coder_list(table):
            for row in content_rows(conn, table, fn):
                coders[row.key] = row.digest
            continue
        found[table.name] = table_content(
            secret, table, (row.digest for row in content_rows(conn, table,
                                                               fn)))
    return {"tables": found, "coders": coders}


def table_content(secret: str, table: CaptureTable, digests) -> str:
    """One table's digest in a run's content: its columns' names, as the
    capture digests them, and its rows' digests, sorted."""
    return change_record.digest(secret, "content",
                                [list(table.columns), sorted(digests)])


class QualcoderDatabase:
    """Interface to read data from a Qualcoder SQLite database."""

    # The module's one definition, also reachable from a database.
    dictated_sql = staticmethod(dictated_sql)

    def __init__(self, db_path: str, read_only: bool = True):
        """Initialise connection to Qualcoder database.

        Args:
            db_path: Path to the .qda database file or project folder
            read_only: Open in read-only mode (default: True).
                      Write access requires explicit read_only=False.

        Raises:
            ValueError: If path validation fails
            FileNotFoundError: If database file doesn't exist
        """
        # Validate path before opening
        self.db_path = validate_qda_path(db_path)
        self.read_only = read_only
        # Coder visibility arriving after this connection opened (v0.14):
        # whether any read or naming decision has seen the declaration
        # (kept, one way, `_visibility_is_declared_now`), and whether a
        # read has seen QualCoder's whole view set with it (kept once
        # whole; a partial set is read again, `_visibility_in_force`).
        self._declaration_seen = False
        self._visibility_arrived = False
        self._arrived_views: frozenset = frozenset()

        try:
            if read_only:
                # Open in read-only mode via URI to prevent accidental writes
                self.conn = sqlite3.connect(_sqlite_ro_uri(self.db_path), uri=True)
            else:
                self.conn = sqlite3.connect(str(self.db_path), uri=False)
            self.conn.row_factory = sqlite3.Row  # Access columns by name
            # The case-insensitive searches' comparison (v0.14, claims
            # audit item 13), in Python on every platform's SQLite. The
            # column is passed as CAST(... AS BLOB) and decoded here, in
            # the database's own encoding (read once the schema checks
            # pass), with replacement (fix round 1, E3-S2)
            self._text_codec = {"codec": "utf-8"}
            contains = _text_contains_function(self._text_codec)
            try:
                self.conn.create_function("qc_text_contains", 2,
                                          contains, deterministic=True)
            except (TypeError, sqlite3.NotSupportedError):
                self.conn.create_function("qc_text_contains", 2,
                                          contains)
            # Enable foreign key constraints
            self.conn.execute("PRAGMA foreign_keys = ON")
            # Set busy timeout for concurrent access (5 seconds)
            self.conn.execute("PRAGMA busy_timeout = 5000")
        except sqlite3.OperationalError as e:
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            raise RuntimeError(
                f"Failed to open database: {sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            raise RuntimeError(
                f"Failed to open database: {sqlite_error_label(e)}") from None

        try:
            # Validate this is a Qualcoder database
            self._validate_schema()

            # Check database version
            self._check_version()

            # Probe schema capabilities (column/table existence: the real
            # gate)
            self._probe_capabilities()

            # Gate on required columns (older QualCoder schemas lack them)
            self._check_required_columns()

            # The text encoding the search function decodes a blob in
            try:
                self._text_codec["codec"] = sqlite_text_codec(
                    self.conn.execute("PRAGMA encoding").fetchone()[0])
            except sqlite3.Error:
                pass
        except BaseException:
            # A refused database is closed at once rather than left to
            # the collector: on Windows an open handle keeps its folder
            # from being moved or removed (v0.14).
            self.close()
            raise

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
        return False

    def close(self):
        """Explicitly close the database connection."""
        if hasattr(self, 'conn') and self.conn:
            try:
                self.conn.close()
            except Exception as e:
                logger.warning("Error closing database connection: %s",
                               error_label(e))
            finally:
                self.conn = None

    def __del__(self):
        """Close database connection on cleanup."""
        self.close()

    def _validate_schema(self):
        """Verify this is a Qualcoder database with required tables."""
        required_tables = ['project', 'code_name', 'code_text', 'source', 'cases']
        try:
            cursor = self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            existing_tables = {row[0] for row in cursor.fetchall()}

            missing_tables = set(required_tables) - existing_tables
            if missing_tables:
                raise ValueError(
                    f"Not a project database in QualCoder's format: "
                    f"missing tables {missing_tables}"
                )
        except sqlite3.OperationalError as e:
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            raise RuntimeError(
                f"Failed to validate database schema: "
                f"{sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            raise RuntimeError(
                f"Failed to validate database schema: "
                f"{sqlite_error_label(e)}") from None

    def _check_version(self):
        """Check database version and log warnings if unsupported.

        Also records whether project.about identifies the database as a
        QualCoder project; QualCoder's own open check requires the
        substring "QualCoder" in about and refuses otherwise with "This is
        not a QualCoder database" (__main__.py:2698-2709, COMPAT V3).
        """
        self.db_version = None
        self.qualcoder_about_ok = True
        try:
            cursor = self.conn.execute("SELECT databaseversion, about FROM project")
            row = cursor.fetchone()
            if row is None:
                # QualCoder refuses such a project (its open check finds
                # no row), and every write refusal here gave advice about
                # upgrading that could not apply (v0.14).
                raise UnsupportedSchemaError(NO_PROJECT_ROW_MESSAGE)
            if row:
                version = row[0]
                self.db_version = version
                self.qualcoder_about_ok = "QualCoder" in (row[1] or "")
                if version not in SUPPORTED_DB_VERSIONS:
                    # The value only when it has QualCoder's shape (`v`
                    # and digits): the field is the project's own, and a
                    # trigger can copy a note, private part included, or
                    # a participant's name into it (v0.14 fix round 1,
                    # Security secB-2).
                    logger.warning(
                        "Untested database version: %s. Supported "
                        "versions: %s", _version_for_log(version),
                        SUPPORTED_DB_VERSIONS)
                else:
                    logger.info(f"Connected to the project database, version {version}")
        except sqlite3.OperationalError as e:
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.warning("Could not determine database version: %s",
                           sqlite_error_label(e))
        except sqlite3.Error as e:
            logger.warning("Could not determine database version: %s",
                           sqlite_error_label(e))

    def _probe_capabilities(self):
        """Populate self.capabilities from column/table existence.

        One sqlite_master scan plus PRAGMA table_info on the probed tables.
        Additive migrations make existence a stable discriminator; the
        probes mirror upstream's own detection (e.g. master probes
        sub-code support by selecting supercid, __main__.py:2326-2329).
        """
        self.capabilities = SchemaCapabilities()
        try:
            tables = {row[0] for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
            ).fetchall()}

            def cols(table):
                if table not in tables:
                    return set()
                return {r[1] for r in self.conn.execute(
                    f"PRAGMA table_info({table})").fetchall()}

            project_cols = cols("project")
            code_cols = cols("code_name")
            line_cols = cols("gr_cdct_line_item")
            coder_cols = cols("coder_names")
            self.capabilities = SchemaCapabilities(
                has_coder_names="coder_names" in tables,
                has_av_bookmarks="avbookmarkfile" in project_cols,
                has_avbookmarktextpos="avbookmarktextpos" in project_cols,
                has_supercid="supercid" in code_cols,
                has_graph_labels="label" in line_cols,
                has_gr_memo_item="gr_memo_item" in tables,
                # Column AND the WHOLE view set, never a version string
                # (P1-3). The sqlite_master scan above includes views.
                has_coder_visibility=("visibility" in coder_cols
                                      and VISIBILITY_VIEWS <= tables),
                # The COLUMN is the declaration; the views are how much
                # of it survives. This used to require at least one
                # surviving view, which made ZERO views probe as no
                # capability at all and opened everything the third
                # state exists to close: an attacker got more access by
                # removing MORE (fix round 5).
                visibility_incomplete=("visibility" in coder_cols
                                       and not VISIBILITY_VIEWS <= tables),
                tables=tables,
            )
        except sqlite3.OperationalError as e:
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.warning("Could not probe schema capabilities: %s",
                           sqlite_error_label(e))
        except sqlite3.Error as e:
            logger.warning("Could not probe schema capabilities: %s",
                           sqlite_error_label(e))

    def _unknown_future_schema(self) -> bool:
        """True when databaseversion names a schema newer than the verified
        ceiling, or does not parse as v{N} at all. The probes prove the
        columns we know about; they cannot prove the absence of a future
        semantic change (v16 changed the MEANING of catid rows without
        touching a column we write), so the unknown is refused, not
        allowlisted.

        The value is read as the answers read it (_version_for_answer),
        and anything not in QualCoder's form is unknown: a line break
        after it, digits of another script, a value that is not text or
        one too long to read as a number. So the gate never takes for a
        verified schema a value the answers call not in QualCoder's form,
        and never fails on one (gate review, security, round 1)."""
        version = _version_for_answer(self.db_version)
        if version is None:
            return True
        return int(version[1:]) > MAX_VERIFIED_SCHEMA

    def write_support(self):
        """(supported, reason, overridden) for writing to this database.

        Capability-probe gate (S1): v14 floor = the coder_names table
        exists (upstream's own v14 trigger); anything at or above the
        floor is writable through the verified ceiling. Versions beyond
        the ceiling (or unparseable version strings) are refused unless
        the EXEGETE_ALLOW_UNKNOWN_SCHEMA=1 environment override is
        set, in which case writes proceed but carry a prominent warning.
        """
        caps = getattr(self, "capabilities", None)
        if caps is None or not caps.has_coder_names:
            # The route names a tool, marked where the set lacks it
            return (False,
                    _mark_unregistered(
                        "This project uses a pre-v14 schema, from a "
                        "QualCoder older than 3.8: Exegete reads it but "
                        "does not write to it, and cannot bring it up to "
                        "date itself. " + OLDER_QUALCODER_ROUTE + " "
                        + NO_QUALCODER_ROUTE),
                    False)
        if self._unknown_future_schema():
            if env_settings.value("allow_unknown_schema") == "1":
                return (True, self._unknown_schema_warning(), True)
            # The value is repeated only in QualCoder's form; any other
            # value is the project's own text (_version_for_answer).
            version = _version_for_answer(self.db_version)
            if version is not None:
                said = (f"This project reports database schema "
                        f"'{version}', newer than the schemas Exegete is "
                        f"verified against (v14 through "
                        f"v{MAX_VERIFIED_SCHEMA}, up to "
                        f"{VERIFIED_QUALCODER}). ")
            else:
                said = (f"This project's database schema value is missing "
                        f"or not in QualCoder's form (`v` and up to four "
                        f"digits), so it is not repeated here, and Exegete "
                        f"cannot tell whether the project uses one of the "
                        f"schemas it is verified against (v14 through "
                        f"v{MAX_VERIFIED_SCHEMA}, up to "
                        f"{VERIFIED_QUALCODER}). ")
            # Such a value is no sign of a newer QualCoder (a trigger or a
            # damaged project can put it there), so the safer way through,
            # a backup from before, comes before the override (documents
            # review, round 1). restore_backup is marked where a tool set
            # lacks it.
            safer = ("" if version is not None else _mark_unregistered(
                "If the value was changed by mistake, a backup from before "
                "has it (list_backups, restore_backup). "))
            return (False,
                    said +
                    "Writes are refused to protect the data. " + safer +
                    f"Set {ALLOW_UNKNOWN_SCHEMA_ENV}=1 in Exegete's "
                    f"environment to override at your own risk.",
                    False)
        return (True, None, False)

    def _unknown_schema_warning(self) -> str:
        variable = env_settings.read('allow_unknown_schema').name
        version = _version_for_answer(self.db_version)
        if version is not None:
            # A schema newer than v17 is a sign: only a newer QualCoder
            # writes one (not presuming QualCoder, piece 7).
            return (f"Warning: this project reports database schema "
                    f"'{version}', newer than the verified ceiling "
                    f"(v{MAX_VERIFIED_SCHEMA}, {VERIFIED_QUALCODER}); "
                    f"writes proceeded only because {variable}=1 is set. "
                    f"Verify results (in the newer QualCoder that upgraded "
                    f"the project, for example) and keep backups.")
        # A value not in QualCoder's form is no sign of a newer QualCoder.
        return (f"Warning: this project's database schema value is missing "
                f"or not in QualCoder's form (`v` and up to four digits), "
                f"so it is not repeated here, and Exegete cannot tell "
                f"whether the project is within the verified ceiling "
                f"(v{MAX_VERIFIED_SCHEMA}, {VERIFIED_QUALCODER}); writes "
                f"proceeded only because {variable}=1 is set. Verify "
                f"results and keep backups.")

    def schema_write_warning(self):
        """The override warning when writing to an unknown-future schema,
        else None. Every write result must carry it (plan section 1.2)."""
        supported, reason, overridden = self.write_support()
        if supported and overridden:
            return reason
        return None

    def _check_required_columns(self):
        """Ensure the schema has the columns this server reads and writes.

        Older QualCoder schemas (pre-3.8 / pre-v14) lack columns such as
        code_text.important, which every coding read and write here uses.
        Rather than crashing mid-operation (or half-working), refuse the
        connection, saying how such a project is brought up to date.

        Raises:
            UnsupportedSchemaError: If any required column is missing
        """
        try:
            for table, columns in REQUIRED_COLUMNS.items():
                cursor = self.conn.execute(f"PRAGMA table_info({table})")
                existing = {row[1] for row in cursor.fetchall()}
                missing = [c for c in columns if c not in existing]
                if missing:
                    # The value only in QualCoder's form: the field is the
                    # project's own text (_version_for_answer).
                    version = _version_for_answer(self.db_version)
                    schema = (
                        f"database schema {version}" if version is not None
                        else "its database schema value is missing or not "
                             "in QualCoder's form, so it is not repeated "
                             "here")
                    columns_said = ', '.join(
                        table + '.' + c for c in missing)
                    if version is not None and int(version[1:]) >= 14:
                        # A value from v14 on is a schema that has these
                        # columns, so the project is not from before 3.8:
                        # it may have been damaged or altered. QualCoder
                        # adds a missing column as it opens a project,
                        # whatever the value (3.8.2 `__main__.py` 2768 to
                        # 2818; 4.0, tag `4.0`, 2527 to 2580), so the
                        # route holds (whole-branch review, round 1, and
                        # FIX_older-projects_R1.md, the lead's first
                        # point). The backup tools need a selected
                        # project, so a backup is reached by selecting it.
                        said = (
                            f"This project reports database schema "
                            f"{version} but lacks column(s) {columns_said}, "
                            f"which that schema has, so it may have been "
                            f"damaged or altered; Exegete cannot read it as "
                            f"it is or repair it itself. A copy from before "
                            f"the change may have them: a backup folder "
                            f"beside it, for example, copied back by hand "
                            f"while no program has the project open. "
                            + BACKUP_BY_HAND_KEEPS_MEDIA + " Otherwise, ")
                    else:
                        # "Appears": the missing columns are the sign, and
                        # a damaged copy can lack them too (documents
                        # review, round 1).
                        said = (
                            f"This project appears to have been made with a "
                            f"QualCoder older than 3.8 ({schema}; missing "
                            f"column(s) {columns_said}), and Exegete cannot "
                            f"read it as it is or bring it up to date "
                            f"itself. ")
                    # The route names a tool, marked where the set lacks
                    # it; the way on without QualCoder at all follows.
                    raise UnsupportedSchemaError(_mark_unregistered(
                        said + OLDER_QUALCODER_ROUTE + " "
                        + NO_QUALCODER_ROUTE))
        except sqlite3.OperationalError as e:
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            raise RuntimeError(
                f"Failed to check database schema: "
                f"{sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            raise RuntimeError(
                f"Failed to check database schema: "
                f"{sqlite_error_label(e)}") from None

    def get_project_info(self) -> Dict[str, Any]:
        """Get project metadata."""
        cursor = self.conn.execute(
            "SELECT databaseversion, date, memo, about, codername FROM project"
        )
        row = cursor.fetchone()
        if row:
            return {
                # In QualCoder's form only (ruling 77)
                "database_version": version_for_details(
                    row["databaseversion"]),
                "date": row["date"],
                "memo": row["memo"],
                "about": row["about"],
                "coder_name": row["codername"]
            }
        return {}

    # ------------------------------------------------------------------
    # C7: data-precondition re-check for text-anchored writes.
    # The lock gate detects released QualCoder (3.x) only; QualCoder 4.0
    # development builds removed the lock protocol entirely, so a
    # concurrent editor there is undetectable. Verifying that the
    # fulltext still matches what positions were validated against,
    # INSIDE the write transaction (after the write statements have
    # taken SQLite's reserved lock, so no other writer can slip in
    # afterwards), converts the undetectable-writer race into a
    # detectable data-precondition failure for the one write class that
    # can actually corrupt (the snapshot-rewrite editor,
    # edit_textfile.py:596). Probes data, not versions: works against
    # any QualCoder.
    # ------------------------------------------------------------------

    @staticmethod
    def fingerprint_of_text(text: str):
        """(length, sha256) of a fulltext, as captured at validation."""
        return (len(text),
                hashlib.sha256(text.encode("utf-8")).hexdigest())

    def fulltext_fingerprint(self, file_id: int):
        """Current (length, sha256) of a file's fulltext, or None."""
        row = self.conn.execute(
            "SELECT fulltext FROM source WHERE id = ?", (file_id,)
        ).fetchone()
        if row is None or row[0] is None:
            return None
        return self.fingerprint_of_text(row[0])

    def verify_fulltext_unchanged(self, file_id: int, fingerprint) -> None:
        """Raise if the file's fulltext no longer matches the captured
        fingerprint (C7).

        Call it inside the write transaction. WHERE inside depends on
        what the write does to the text, and both placements are in use:

        - a write that only ANCHORS to the text (a coding, an
          annotation, a case link) calls it after its own statements and
          before the commit, because its inserts do not change the text
          and the last possible moment is the strongest one;
        - a write that REWRITES the text calls it before its first
          statement, because the fingerprint it holds is of the OLD
          text and its own update would make the comparison meaningless.
          The v0.12 pseudonymisation is the only write of that kind.

        Either placement is only a check at all if the fingerprint comes
        from a DIFFERENT read from the one this call makes. A caller that
        passes a fingerprint it computed on this connection inside this
        transaction is comparing a read to itself, which is what the
        flagship did until fix round 1 (QA F-3): pass the fingerprint
        captured when the operation was prepared.

        Either way it is the RESERVED lock, taken by `begin_immediate`,
        that makes the check mean anything: between it and the commit no
        other writer can commit against the text.
        """
        current = self.fulltext_fingerprint(file_id)
        if current != fingerprint:
            raise ValueError(
                f"The text of file id {file_id} changed while this write "
                f"was being prepared: another program edited it (another "
                f"conversation using Exegete, or QualCoder if the "
                f"researcher uses it). Nothing was written: re-read the "
                f"file and retry. If get_current_project's "
                f"qualcoder_gui_signals lists signs of a QualCoder window, "
                f"ask the researcher to close it first.")

    def _hierarchy_maps(self):
        """(codes, cats) lookup maps for path/chain building.

        codes: cid -> {name, catid, supercid} (supercid None when the
        column is absent, i.e. v14/v15); cats: catid -> {name, supercatid}.

        The names are read as blobs and decoded with replacement (fix
        round 3): these maps give a code its path and its category in an
        answer, and every code and category is read to build them, so a
        damaged name elsewhere used to fail the read of an undamaged
        code (the code report, removed in 0.15.1). Read-only: no write
        takes a name from here.
        """
        caps = getattr(self, "capabilities", None)
        has_supercid = caps is not None and caps.has_supercid
        if has_supercid:
            code_rows = self.conn.execute(
                "SELECT cid, CAST(name AS BLOB) AS name, catid, supercid "
                "FROM code_name").fetchall()
        else:
            code_rows = self.conn.execute(
                "SELECT cid, CAST(name AS BLOB) AS name, catid "
                "FROM code_name").fetchall()
        codes = {}
        for row in code_rows:
            codes[row["cid"]] = {
                "name": self._decoded(row["name"]),
                "catid": row["catid"],
                "supercid": row["supercid"] if has_supercid else None,
            }
        cats = {}
        for row in self.conn.execute(
                "SELECT catid, CAST(name AS BLOB) AS name, supercatid "
                "FROM code_cat").fetchall():
            cats[row["catid"]] = {"name": self._decoded(row["name"]),
                                  "supercatid": row["supercatid"]}
        return codes, cats

    def _top_ancestor_cid(self, cid, codes) -> int:
        """Walk supercid to the top ancestor CODE (cycle-safe)."""
        seen = set()
        current = cid
        while current in codes and current not in seen:
            seen.add(current)
            parent = codes[current]["supercid"]
            if parent is None or parent not in codes:
                return current
            current = parent
        return current

    def effective_category(self, cid, maps=None):
        """(catid, name) of the code's TOP ANCESTOR code's category, how
        master attributes sub-code counts (reports.py:287-313). (None,
        None) for uncategorised chains; identical to the direct category
        on v14/v15 (no supercid)."""
        codes, cats = maps if maps is not None else self._hierarchy_maps()
        top = self._top_ancestor_cid(cid, codes)
        catid = codes.get(top, {}).get("catid")
        if catid is None or catid not in cats:
            return None, None
        return catid, cats[catid]["name"]

    def code_path(self, cid, maps=None) -> str:
        """Rendered location like master's memo.py:255-274:
        "Category > Sub-category > Parent code > Code"."""
        codes, cats = maps if maps is not None else self._hierarchy_maps()
        code_names = []
        seen = set()
        current = cid
        while current in codes and current not in seen:
            seen.add(current)
            code_names.append(codes[current]["name"])
            parent = codes[current]["supercid"]
            if parent is None:
                break
            current = parent
        top = current
        cat_names = []
        catid = codes.get(top, {}).get("catid")
        cseen = set()
        while catid in cats and catid not in cseen:
            cseen.add(catid)
            cat_names.append(cats[catid]["name"])
            catid = cats[catid]["supercatid"]
        return " > ".join(list(reversed(cat_names))
                          + list(reversed(code_names)))

    # ------------------------------------------------------------------
    # P1-3: coder-visibility reads. When the project carries QualCoder's
    # per-coder visibility state (probe: coder_names.visibility column
    # plus ALL FOUR views of VISIBILITY_VIEWS, created together in the
    # project DB at app.py:1499-1562), coded-segment reads and analytics
    # go through the *_visible views by default so this server reads
    # what the user sees in QualCoder. An explicit coder filter reads
    # the base tables instead (upstream does the same, ai_chat.py:3922);
    # file exports pass honor_visibility=False for QualCoder
    # export/report parity (upstream's reports and refi.py read base
    # tables). Pre-4.0 projects lack the objects and always read base
    # tables: that is the graceful degradation the doctrine asks for,
    # and it is a WHOLE-project property, decided once by the probe
    # (their server errors on a missing view, ai_mcp_server.py:5281-5283).
    # What is NOT graceful degradation, and used to happen here, is a
    # project that probes capable and then reads a base table for the
    # one view it lacks: that publishes the hidden coder the caller was
    # told had been filtered out. See _visible_source.
    # ------------------------------------------------------------------

    def _visible_source(self, base: str, view: str,
                        honor_visibility: bool = True) -> str:
        """The table or view a read should select from.

        On a project that declares no visibility at all, or with
        `honor_visibility=False` (the export-parity reads), the base
        table: nothing is hidden there, and nothing claims otherwise.

        On a project that DECLARES visibility, the view or nothing.
        Falling back to the base table is what let this class recur four
        times: the fallback was silent, every caller kept its "hidden
        coders are filtered" wording, and the base table answered with
        the hidden coder's rows and their name. Two states reach the
        raise, and they are indistinguishable in effect:

        - the probe found the whole view set and one is gone NOW, so it
          was dropped after this connection was opened;
        - the probe found the column and fewer than four views, none of
          them included, so the project cannot be filtered as QualCoder
          filters it. QualCoder creates the four together with the
          column, so this is a project views have been taken out of, and
          taking ALL of them out must not buy more than taking three
          (fix round 5).

        Raising is the posture `_row_is_visible` already takes for a view
        that is present but cannot answer. No caller opts into it and no
        caller can opt out, which is the point: one rule, decided here,
        never at the call sites (fix round 4).
        """
        if not honor_visibility:
            return base
        whole = self._visibility_in_force()
        if whole is None:
            return base
        caps = getattr(self, "capabilities", None)
        present = (caps.table_exists(view) if caps is not None
                   and caps.visibility_declared()
                   else view in getattr(self, "_arrived_views", ()))
        if not (whole and present):
            # Exegete's own projects have these views (new_project.py),
            # so a missing one is damage. QualCoder 4.0 recreates them:
            # its open_project calls update_coder_names (__main__.py
            # 2869-2870 at tag 4.0, b95e021), which creates the four
            # with CREATE VIEW IF NOT EXISTS (app.py 1555-1669).
            raise CoderVisibilityUnreadable(_mark_unregistered(
                "Could not determine coder visibility for this project: "
                "one of its coder-visibility views is missing, so the "
                "project is damaged. A backup made before the damage "
                "still has the views: restoring it (list_backups, "
                "restore_backup) takes the project back to that "
                "backup's state, all but its Exegete, audio and video "
                "folders, which a restore keeps; QualCoder 4.0, if you "
                "use it, recreates the views when it opens the "
                "project."))
        return view

    def _visibility_in_force(self) -> Optional[bool]:
        """Whether this project can hide a coder, asked on every read.

        None: it declares no visibility, and nothing is hidden. True: it
        declares it and has QualCoder's whole view set. False: it
        declares it without the whole set, which the read refuses.

        A declaration present when the connection opened is the probe's
        answer and is never withdrawn (the one-way rule of
        `_visibility_is_declared_now`). Without one, the declaration is
        re-read here, on every read (v0.14): QualCoder creates the
        column and its four views on every project open, under this
        server's long-lived connection, and until then a read went to
        the base tables and could return a hidden coder's row, with its
        owner, until the project was selected again. The cost is that
        re-read, one `PRAGMA table_info(coder_names)` per read on a
        project without the declaration.

        Once the declaration has been seen, by a read or by a decision
        that names a coder, it is never withdrawn (one memory for both,
        fix round 1, QA F3). The views are kept only once the whole set
        has been seen; a partial set refuses this read and is read again
        on the next (QA F2). QualCoder commits the column before the
        views, so a read can land between the two; keeping that partial
        answer refused every later read until the project was selected
        again. A view dropped after the whole set was seen fails the
        read that selects from it, as for a declaration present at
        connect.
        """
        caps = getattr(self, "capabilities", None)
        if caps is not None and caps.visibility_declared():
            return caps.has_coder_visibility
        if getattr(self, "_visibility_arrived", False):
            return True
        if not self._visibility_is_declared_now(say_a_lock=True):
            return None
        try:
            views = {row[0] for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'view'")}
        except sqlite3.Error as e:
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.error("Could not read the coder-visibility views: %s",
                         sqlite_error_label(e))
            raise CoderVisibilityUnreadable(
                "Could not determine coder visibility for this project "
                "(its coder-visibility views could not be read)") from None
        self._arrived_views = frozenset(views & VISIBILITY_VIEWS)
        whole = VISIBILITY_VIEWS <= views
        if whole:
            self._visibility_arrived = True
        return whole

    def visibility_applies(self) -> bool:
        """Whether reads on this project are shaped by coder visibility
        now: declared when the connection opened, or since."""
        return self._visibility_in_force() is not None

    def has_coder_visibility_now(self) -> bool:
        """The capability `has_coder_visibility` as it stands now: the
        declaration with QualCoder's whole view set, when the connection
        opened or since (v0.14)."""
        return bool(self._visibility_in_force())

    def code_text_source(self, honor_visibility: bool = True) -> str:
        return self._visible_source("code_text", "code_text_visible",
                                    honor_visibility)

    def _naming_source(self, base: str, view: str) -> str:
        """The table or view a decision that NAMES a coder reads from.

        Since v0.14 exactly `_visible_source`, which re-reads the
        declaration on every read. Until then `_visible_source` kept the
        connect-time answer and only the decisions that name a coder
        re-read it here (the pseudonymisation preview's owner breakdown,
        the cascade previews' `by_owner` and `discarded_by_owner`: fix
        round 3, B3), so a read tool returned a hidden coder's row after
        the project gained the capability. Kept as a name so those call
        sites still say what they decide. One tightening against the
        v0.13 form: a declaration that arrived without QualCoder's whole
        view set is refused whichever view is asked for, as it is for a
        declaration present at connect.
        """
        return self._visible_source(base, view)

    def hidden_coder_count(self) -> int:
        """How many coders this project currently hides (0 without the
        visibility capability). Used for result disclosure; hidden
        coders' NAMES are never disclosed."""
        if not self.visibility_applies():
            return 0
        try:
            # DISTINCT, for the same reason coder_visibility_map folds:
            # the count is of CODERS, and a coder_names table that
            # arrived without its UNIQUE constraint can hold a name
            # twice. COUNT(*) would report two hidden coders where the
            # views hide one (fix round 4).
            row = self.conn.execute(
                "SELECT COUNT(DISTINCT name) FROM coder_names "
                "WHERE visibility = 0"
            ).fetchone()
            return int(row[0]) if row else 0
        except sqlite3.Error:
            return 0

    # ------------------------------------------------------------------
    # Novelty filter: the spans a search should treat as already coded
    # (v0.12 B4, D4 3.1). Upstream's own definition, applied to our rows.
    # ------------------------------------------------------------------

    def excluded_span_mask(self, code_ids: List[int],
                           file_ids: Optional[List[int]] = None,
                           coder: Optional[str] = None
                           ) -> Dict[int, Any]:
        """Per file, the merged spans of the codes to exclude.

        QualCoder 4.0's own search excludes a candidate span when it
        overlaps any coding of a listed code in the same file, half-open,
        so adjacency is not overlap (`ai_mcp_server.py:5245-5257` at
        9bddf17), and it drops rows whose `pos1 <= pos0` (`:5212`). Both
        rules are reproduced here.

        The exclusion SOURCE is a documented deviation: upstream reads
        the base table (`:5228`), which would let a hidden coder's
        codings suppress a passage the user cannot see, turning this
        filter into an oracle for hidden work. Ours reads what the caller
        may see: the base table on projects without the coder-visibility
        capability, the visible view where it exists, and the visible
        view UNION the named coder's own rows when an explicit `coder`
        override is in force (the X1 read rule).

        Returns:
            {file_id: (starts, ends)} with each file's spans merged into
            a sorted disjoint list. Touching spans are merged too:
            overlapping the union is the same question as overlapping any
            member.

        Raises:
            RuntimeError / DatabaseLockedError: a query failure is an
            ERROR for the call, never an empty mask (D4 3.1.3). A filter
            that silently turned itself off would report coded passages
            as novel, which is the opposite of what the caller asked.
        """
        if not code_ids:
            return {}
        coder = self._validate_coder(coder)
        source = self.code_text_source(coder is None)
        placeholders = ",".join("?" for _ in code_ids)
        file_clause = ""
        file_params: tuple = ()
        if file_ids:
            file_clause = (" AND fid IN ("
                           + ",".join("?" for _ in file_ids) + ")")
            file_params = tuple(file_ids)
        where = f"WHERE cid IN ({placeholders}) AND pos1 > pos0{file_clause}"
        base_params = tuple(code_ids) + file_params
        sql = f"SELECT fid, pos0, pos1 FROM {source} {where}"
        params = base_params
        visible_view = self.code_text_source(True)
        if coder is not None and visible_view != "code_text":
            # The override reads the visible view UNION the named coder's
            # own rows, so the mask covers exactly the rows the caller's
            # search can see and no more (D4 3.1.2, the X1 read rule).
            sql = (f"SELECT fid, pos0, pos1 FROM {visible_view} {where} "
                   f"UNION "
                   f"SELECT fid, pos0, pos1 FROM code_text {where} "
                   f"AND owner = ?")
            params = base_params + base_params + (coder,)
        try:
            rows = self.conn.execute(sql, params).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(
                e, "excluded_span_mask",
                "Could not read the codings the novelty filter excludes; "
                "nothing was searched")
        by_file: Dict[int, List[tuple]] = {}
        for row in rows:
            by_file.setdefault(int(row["fid"]), []).append(
                (int(row["pos0"]), int(row["pos1"])))
        mask: Dict[int, Any] = {}
        for fid, spans in by_file.items():
            spans.sort()
            starts: List[int] = []
            ends: List[int] = []
            for start, end in spans:
                if starts and start <= ends[-1]:
                    ends[-1] = max(ends[-1], end)
                else:
                    starts.append(start)
                    ends.append(end)
            mask[fid] = (starts, ends)
        return mask

    @staticmethod
    def span_is_excluded(mask_entry, start: int, end: int) -> bool:
        """Whether `[start, end)` overlaps a merged exclusion span.

        `bisect` on the merged list, so a candidate costs O(log R) rather
        than upstream's linear scan over every excluded coding
        (`ai_mcp_server.py:5251-5256`). Half-open throughout: a candidate
        that begins exactly where an excluded span ends does not overlap
        it.
        """
        if not mask_entry or end <= start:
            return False
        starts, ends = mask_entry
        i = bisect.bisect_right(starts, start) - 1
        if i >= 0 and ends[i] > start:
            return True
        return i + 1 < len(starts) and starts[i + 1] < end

    def unknown_code_ids(self, code_ids: List[int]) -> List[int]:
        """Which of these code ids do not exist, sorted.

        Unknown ids are refused rather than ignored (D4 3.1.4): a
        silently dropped id would make the caller believe passages are
        novel when they are not.
        """
        if not code_ids:
            return []
        placeholders = ",".join("?" for _ in code_ids)
        try:
            rows = self.conn.execute(
                f"SELECT cid FROM code_name WHERE cid IN ({placeholders})",
                tuple(code_ids)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "unknown_code_ids",
                               "Failed to check the code ids")
        known = {int(r["cid"]) for r in rows}
        return sorted(set(code_ids) - known)

    def unknown_file_ids(self, file_ids: List[int]) -> List[int]:
        """Which of these file ids do not exist, sorted."""
        if not file_ids:
            return []
        placeholders = ",".join("?" for _ in file_ids)
        try:
            rows = self.conn.execute(
                f"SELECT id FROM source WHERE id IN ({placeholders})",
                tuple(file_ids)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "unknown_file_ids",
                               "Failed to check the file ids")
        known = {int(r["id"]) for r in rows}
        return sorted(set(file_ids) - known)

    def code_names_for_ids(self, code_ids: List[int]) -> List[str]:
        """The stored names of these codes, in the order given."""
        if not code_ids:
            return []
        placeholders = ",".join("?" for _ in code_ids)
        try:
            rows = self.conn.execute(
                f"SELECT cid, name FROM code_name WHERE cid IN "
                f"({placeholders})", tuple(code_ids)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "code_names_for_ids",
                               "Failed to read the code names")
        by_id = {int(r["cid"]): r["name"] for r in rows}
        return [by_id[c] for c in code_ids if c in by_id]

    def known_owner_presence(self, names: List[str]) -> Dict[str, bool]:
        """Whether each named owner already appears in this project.

        A restricted EXISTS probe, one name at a time, over the fourteen
        tables QualCoder itself harvests coder names from (app.py:1480-1494
        at 9bddf17), guarded by table existence so an older schema without
        `files_filter` or `manage_files_display` answers rather than
        raising. It never selects DISTINCT owner: the caller learns
        yes/no about names it already knows (the project's AI names, or a
        name the user just typed) and can never enumerate a human or a
        hidden coder (D7 9.2). Rows hidden by a visibility setting count,
        because the question is whether the NAME is in use.
        """
        caps = getattr(self, "capabilities", None)
        answer: Dict[str, bool] = {}
        for name in names:
            found = False
            for table in HARVEST_OWNER_TABLES:
                if caps is not None and not caps.table_exists(table):
                    continue
                try:
                    row = self.conn.execute(
                        f"SELECT 1 FROM {table} WHERE owner = ? LIMIT 1",
                        (name,)).fetchone()
                except sqlite3.Error:
                    continue
                if row is not None:
                    found = True
                    break
            answer[name] = found
        return answer

    def coder_name_records(self, name: str) -> Dict[str, bool]:
        """Whether work is recorded under this one coder name, probe by
        probe (CODER_NAME_RECORD_KINDS), for the correction of the
        researcher's own coder name (v0.15.0).

        Each probe is a restricted EXISTS for the name given, never a
        list of owners, so nothing here can enumerate a coder, hidden or
        not. Owners are compared exactly; a merge note is found with
        `instr`, which is exact too, where `LIKE` would ignore letter
        case and read `%` and `_` as wildcards, and a NULL memo matches
        nothing. A table the schema lacks is not probed (False); a table
        that does not answer raises CoderNameRecordsUnreadable, unlike
        `known_owner_presence`, which reads such a table as "not found".
        """
        caps = getattr(self, "capabilities", None)
        found: Dict[str, bool] = {}
        for _, probes in CODER_NAME_RECORD_KINDS:
            for probe in probes:
                table, _, column = probe.partition(".")
                if caps is not None and not caps.table_exists(table):
                    found[probe] = False
                    continue
                if column:
                    sql = (f"SELECT 1 FROM {table} WHERE instr({column}, "
                           f"'Coder: ' || ? || ',') > 0 LIMIT 1")
                else:
                    sql = f"SELECT 1 FROM {table} WHERE owner = ? LIMIT 1"
                try:
                    row = self.conn.execute(sql, (name,)).fetchone()
                except sqlite3.Error as e:
                    logger.error("Database error in coder_name_records: %s",
                                 sqlite_error_label(e))
                    raise CoderNameRecordsUnreadable(
                        "a table of the project did not answer") from None
                found[probe] = row is not None
        return found

    def coder_list_has(self, name: str) -> bool:
        """Whether the name has a row in `coder_names` (False when the
        project has no such table). Presence only: who is hidden is read
        by `coder_visibility_map` alone. Raises CoderListUnreadable when
        the table does not answer (DatabaseLockedError when it is
        locked)."""
        caps = getattr(self, "capabilities", None)
        if caps is not None and not caps.table_exists("coder_names"):
            return False
        try:
            row = self.conn.execute(
                "SELECT 1 FROM coder_names WHERE name = ? LIMIT 1",
                (name,)).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "coder_list_has",
                               "Could not read this project's coder list",
                               error_type=CoderListUnreadable)
        return row is not None

    def coder_list_change(self, old: Optional[str], new: str) -> str:
        """What changing the project's coder name from `old` to `new`
        does to `coder_names`: "renamed" (the old name's row takes the
        new name, keeping its visibility), "removed_old" (the new name
        already has a row, so the old one goes), "added" (the old name
        has none, so the new name's row is added, visible) or
        "unchanged" (the new name already has a row and the old none, or
        the project has no coder list). Read-only."""
        caps = getattr(self, "capabilities", None)
        if caps is not None and not caps.table_exists("coder_names"):
            return "unchanged"
        has_old = old is not None and self.coder_list_has(old)
        has_new = self.coder_list_has(new)
        if has_old:
            return "removed_old" if has_new else "renamed"
        return "unchanged" if has_new else "added"

    def preview_coder_name_change(self, new: str) -> Dict[str, Any]:
        """What set_project_coder_name would do (read-only): the current
        name (None for '' or NULL), the new one, what the change does to
        `project` and `coder_names`, and the kinds of record that carry
        the current name. No probe runs when there is no current name.
        Raises CoderNameRecordsUnreadable when a table does not answer."""
        current = (self.get_project_info() or {}).get("coder_name") or None
        kinds = (coder_name_record_kinds(self.coder_name_records(current))
                 if current is not None else [])
        return {
            "current_coder_name": current,
            "new_coder_name": new,
            "project_coder_name": {"from": current, "to": new},
            "coder_list": self.coder_list_change(current, new),
            "recorded_under_current_name": kinds,
        }

    def fingerprint_coder_name_change(self, new: str) -> Dict[str, Any]:
        """The state a correction's token signs beside its preview: the
        current name as stored, both names' rows in `coder_names`
        (present, visibility), and a yes or no for each probe of the
        current name, so that work recorded under it after the preview,
        or the name changed meanwhile, refuses the change."""
        stored = (self.get_project_info() or {}).get("coder_name")
        current = stored or None
        try:
            visibility: Any = self.coder_visibility_map()
        except CoderVisibilityUnreadable:
            visibility = "unreadable"

        def row(name):
            if name is None:
                return None
            return [self.coder_list_has(name),
                    visibility.get(name) if isinstance(visibility, dict)
                    else visibility]
        return {
            "stored": stored,
            "rows": [row(current), row(new)],
            "probes": ({} if current is None
                       else self.coder_name_records(current)),
        }

    def change_project_coder_name(self, old: Optional[str], new: str,
                                  auto_commit: bool = True) -> Dict[str, Any]:
        """Set the project's own coder name to `new` (v0.15.0).

        It sets `project.codername`, as QualCoder's own settings
        do; in `coder_names`, when the table exists, the old name's row
        is renamed to the new one, keeping its visibility, or removed
        when the new name already has a row, or, when the old name has
        none, the new name's row is added with visibility 1, as
        create_project adds it (without the visibility column, the name
        alone). Nothing else changes. The caller has checked that nothing
        is recorded under `old`.
        """
        self._require_write_access()
        try:
            change = self.coder_list_change(old, new)
            self.conn.execute("UPDATE project SET codername = ?", (new,))
            if change == "renamed":
                self.conn.execute(
                    "UPDATE coder_names SET name = ? WHERE name = ?",
                    (new, old))
            elif change == "removed_old":
                self.conn.execute("DELETE FROM coder_names WHERE name = ?",
                                  (old,))
            elif change == "added":
                columns = {r[1] for r in self.conn.execute(
                    "PRAGMA table_info(coder_names)").fetchall()}
                if "visibility" in columns:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO coder_names (name, "
                        "visibility) VALUES (?, 1)", (new,))
                else:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO coder_names (name) "
                        "VALUES (?)", (new,))
            if auto_commit:
                self.conn.commit()
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "change_project_coder_name",
                               "Failed to change the project's coder name")
        logger.info("Changed the project's own coder name (coder list: %s)",
                    change)
        return {"coder_list": change}

    def owner_case_variant(self, name: str) -> Optional[str]:
        """An existing owner that differs from `name` by letter case only.

        A heuristic for the setter's warning, nothing more: SQLite's
        `lower()` folds ASCII only, so a difference in a non-ASCII script
        may go unmentioned. Decisions are never taken on this; coder
        names are compared exactly everywhere (X2). Returns the stored
        spelling of the first such owner found, or None.
        """
        caps = getattr(self, "capabilities", None)
        for table in HARVEST_OWNER_TABLES:
            if caps is not None and not caps.table_exists(table):
                continue
            try:
                row = self.conn.execute(
                    f"SELECT owner FROM {table} "
                    f"WHERE owner IS NOT NULL AND lower(owner) = lower(?) "
                    f"AND owner <> ? LIMIT 1", (name, name)).fetchone()
            except sqlite3.Error:
                continue
            if row is not None and row[0]:
                return str(row[0])
        return None

    def _visibility_is_declared_now(self, say_a_lock: bool = False) -> bool:
        """Whether `coder_names` declares per-coder visibility, re-read.

        The capability set is probed once, when the connection opens
        (`_probe_capabilities`). That is right for every other
        capability it caches: they are additive schema, they say what
        this server CAN do, and a stale answer costs a feature. This one
        says what this server may DISCLOSE, and it is stale exactly when
        it matters. QualCoder creates `coder_names.visibility` and its
        four views on EVERY project open (app.py:1448-1569), under
        exactly the long-lived read connection this server holds. With
        the server connected first, the preview named a hidden coder and
        reported `override_required: false`; the execute then refused
        with `project_changed`, so nothing was written, but the
        disclosure had already happened, and "never name a hidden coder"
        is an owner-ruled invariant (X1).

        The one per-project read of the declaration: the decisions that
        name a coder call it directly, and since v0.14 every read calls
        it too, through `_visible_source` (`_visibility_in_force`); the
        flagship reads its span rows from the base tables in either
        case. One `PRAGMA table_info` per call, and only on projects
        that had no declaration when the connection opened and on which
        no call has seen one since.

        ONE-WAY, and this is the whole design. A declaration that was
        there at connect time, or that any call has seen since (fix
        round 1 of v0.14, QA F3: one memory for the reads and the
        naming decisions), is never withdrawn by this re-read, only
        added. QualCoder's migration is additive: the column and the
        views arrive and never leave, so a declaration that disappears
        under a live connection is damage, drift, or a concurrent
        rebuild, and the answer to those is `CoderVisibilityUnreadable`
        from the table read below, not "this project hides nobody". A
        two-way re-read reintroduces fix round 5's own defect, in which
        removing MORE of the visibility schema bought MORE access; it
        is measured to do so, at
        `TestTheVisibilityTableFailsClosed` and
        `TestNoSiteDecidesVisibilityPermissively`.

        On a project with no `coder_names` table the PRAGMA returns no
        rows, which is the same "no capability" the probe records. If
        the PRAGMA itself fails, who may be named cannot be decided and
        the answer is `CoderVisibilityUnreadable`, the same posture the
        table read below takes. This used to return False, on the
        reasoning that the caller reads the table next and fails closed
        there; but False is "no capability", and on that answer the
        caller never reads the table at all, so a lock landing on this
        one statement named the hidden coder and reported that no
        override was needed (fix round 3, S1: the last fail-open branch
        in the visibility design).
        """
        caps = getattr(self, "capabilities", None)
        if caps is not None and caps.visibility_declared():
            return True
        if getattr(self, "_declaration_seen", False):
            return True
        try:
            columns = {row[1] for row in self.conn.execute(
                "PRAGMA table_info(coder_names)").fetchall()}
        except sqlite3.Error as e:
            # A read asks for a lock to be said as one (v0.14: every read
            # now re-reads this, and a locked database is not a damaged
            # one). A decision that calls this directly keeps the posture
            # below ("cannot be decided"); one that goes through
            # `_naming_source` is a read here and says a lock as a lock.
            # Closed either way.
            if say_a_lock and _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.error(f"Could not re-read the coder visibility "
                         f"declaration: {sqlite_error_label(e)}")
            raise CoderVisibilityUnreadable(
                "Could not determine coder visibility for this project "
                "(its coder-visibility declaration could not be read)"
            ) from None
        if "visibility" in columns:
            self._declaration_seen = True
            return True
        return False

    def coder_visibility_map(self) -> Optional[Dict[str, int]]:
        """{name: visibility} for the whole `coder_names` table.

        None when the project has no visibility capability (nothing is
        hidden there). Raises `CoderVisibilityUnreadable` when the
        capability is present but the table does not answer, so a caller
        whose answer depends on who is hidden fails closed the way
        `_row_is_visible` does for writes. A row with a NULL visibility
        counts as visible, as the views do (app.py:1530-1540).

        This is the ONLY per-project read of `coder_names.visibility`
        that decides anything. A per-name sibling used to sit beside it
        and answered None for BOTH "no capability" and "the table did
        not answer"; `None != 0` reads as visible, so five call sites in
        turn published a hidden coder when the table was damaged. It has
        been removed rather than documented, and
        `tests/test_qc40_visibility.py` pins that no second reader comes
        back. Read-only either way: Exegete writes `coder_names` only
        when it creates a project and when the researcher's own coder
        name is corrected (set_project_coder_name, v0.15.0); QualCoder
        enrols the other names through its own harvest the next time it
        opens the project (app.py:1480-1494).

        The declaration is re-read here rather than taken from the
        connect-time probe; `_visibility_is_declared_now` says why.
        """
        if not self._visibility_is_declared_now():
            return None
        try:
            rows = self.conn.execute(
                "SELECT name, visibility FROM coder_names").fetchall()
        except sqlite3.Error as e:
            logger.error("Database error in coder_visibility_map: %s",
                         sqlite_error_label(e))
            raise CoderVisibilityUnreadable(
                "Could not determine coder visibility for this project "
                "(its coder-visibility table did not answer)") from None

        def _visibility(value):
            if value is None:
                return 1              # NULL counts as visible (app.py:1530-1540)
            try:
                return int(value)
            except (TypeError, ValueError):
                # The table answered, but not with the integer its own
                # schema declares. Eligibility still cannot be decided,
                # and int() would otherwise raise ValueError past every
                # caller's `except CoderVisibilityUnreadable`. The text
                # is value-free: nothing read out of the project is
                # echoed back to the model.
                raise CoderVisibilityUnreadable(
                    "Could not determine coder visibility for this project "
                    "(its coder-visibility table did not answer)") from None

        # Fold duplicates the way the VIEWS fold them. QualCoder's own
        # DDL is `WHERE NOT EXISTS (SELECT 1 FROM coder_names c WHERE
        # c.name = t.owner AND c.visibility = 0)` (app.py:1518-1561), so
        # ANY row with visibility 0 hides that coder. A dict
        # comprehension keeps the LAST row instead, which on a
        # coder_names table that arrived without its UNIQUE constraint
        # (upstream creates it with one, but never re-adds it to a table
        # that already exists, and this server never writes that table)
        # disagrees with the views that do the actual filtering: the
        # rows vanish and the NAME is published beside the count of what
        # vanished. Once a 0 is seen for a name, no later row can undo
        # it, which is what NOT EXISTS says; any other value is "not
        # hidden" and its exact number is immaterial to every caller.
        folded: Dict[str, int] = {}
        for r in rows:
            if r["name"] is None:
                continue
            key = str(r["name"])
            value = _visibility(r["visibility"])
            if folded.get(key) == 0:
                continue
            folded[key] = value
        return folded

    def _row_is_visible(self, base: str, view: str, id_col: str,
                        row_id: int) -> bool:
        """Whether a row the AI targets by id is one the user sees.

        True on projects without the visibility capability (nothing is
        hidden there); otherwise the row must appear in the *_visible
        view. A missing view is no longer a reason to answer True: the
        probe requires the whole set, so one gone at read time is an
        ERROR from `_visible_source`, not a visible row (fix round 4).
        A view that is present but cannot be queried (schema drift,
        damage to the coder_names pages, a
        locked database) is an ERROR, never a visible row: the guard
        fails closed, so a write can neither proceed with the Tier 2
        refusal and the Tier 1 redaction switched off, nor mislabel an
        unreadable state as a hidden coder (which would let the override
        write through it). Table, view and column names come from fixed
        internal constants, never from input (S-MAJ).
        """
        source = self._visible_source(base, view)
        if source == base:
            return True
        try:
            row = self.conn.execute(
                f"SELECT 1 FROM {source} WHERE {id_col} = ?", (row_id,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(
                e, "_row_is_visible",
                "Could not determine whether this row's coder is hidden "
                "(the project's coder-visibility view did not answer); "
                "nothing was changed")
        return row is not None

    def coding_is_visible(self, coding_id: int) -> bool:
        """True unless a visibility setting hides this coding's coder."""
        return self._row_is_visible("code_text", "code_text_visible",
                                    "ctid", coding_id)

    def annotation_is_visible(self, annotation_id: int) -> bool:
        """True unless a visibility setting hides this annotation's coder."""
        return self._row_is_visible("annotation", "annotation_visible",
                                    "anid", annotation_id)

    def existing_row_status(self, kind: str,
                            row_id: int) -> Optional[Dict[str, bool]]:
        """What guards apply to an existing coding or annotation row.

        Returns None when the row does not exist, otherwise
        {"hidden": <owned by a coder the project hides>,
         "private_note": <memo carries a '#####' section>}. The server's
        pre-checks and the write methods' own checks read the same
        booleans, so they can never disagree (Tier 2, S-P2).
        """
        if kind == "coding":
            row = self.get_coding(row_id)
            visible = self.coding_is_visible
        elif kind == "annotation":
            row = self.get_annotation(row_id)
            visible = self.annotation_is_visible
        else:
            raise ValueError(f"unknown row kind: {kind}")
        if row is None:
            return None
        return {"hidden": not visible(row_id),
                "private_note": memo_has_private_zone(row.get("memo"))}

    def _count_private_notes(self, table: str, where: str, params) -> int:
        """Rows of a fixed internal table matching `where` whose memo
        carries a private note. Count only; contents never leave (S-P2)."""
        try:
            row = self.conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE ({where}) "
                f"AND memo IS NOT NULL AND instr(memo, ?) > 0",
                tuple(params) + (PERSONAL_NOTE_MARK,)).fetchone()
        except sqlite3.Error:
            return 0
        return int(row[0]) if row else 0

    def _hidden_codings_affected(self, where: str,
                                 params) -> Optional[int]:
        """How many coding rows (text, av, image) matching `where` belong
        to coders the project hides; None without the visibility
        capability (Tier 2 cascade previews). Count only, never names.
        A view that is present but cannot be queried is an error, and so
        now is one that is missing (the same fail-closed rule as
        _row_is_visible): a preview must never report fewer hidden rows
        than the cascade would remove. This used to `continue` past a
        missing view, which undercounted by a whole modality in silence
        (fix round 4). Keyed on the declaration as it is NOW rather than
        as it was at connect, so a coder hidden after this server
        connected is counted here and gates the execute (fix round 3,
        B3)."""
        if not self._visibility_is_declared_now():
            return None
        total = 0
        for base, view in (("code_text", "code_text_visible"),
                           ("code_av", "code_av_visible"),
                           ("code_image", "code_image_visible")):
            self._naming_source(base, view)       # raises if it is gone
            try:
                all_n = self.conn.execute(
                    f"SELECT COUNT(*) FROM {base} WHERE ({where})",
                    tuple(params)).fetchone()[0]
                seen_n = self.conn.execute(
                    f"SELECT COUNT(*) FROM {view} WHERE ({where})",
                    tuple(params)).fetchone()[0]
            except sqlite3.Error as e:
                _raise_query_error(
                    e, "_hidden_codings_affected",
                    "Could not count the hidden coders' codings this "
                    "operation would affect (a coder-visibility view did "
                    "not answer); nothing was changed")
            total += max(0, int(all_n) - int(seen_n))
        return total

    @staticmethod
    def _validate_coder(coder: Optional[str]) -> Optional[str]:
        """Validate an explicit coder filter argument.

        None and blank values mean "no filter" and read the visible
        view (upstream parity, see normalize_coder; QA round 1, F10).
        """
        coder = normalize_coder(coder)
        if coder is None:
            return None
        return validate_string(coder, "coder")

    def list_codes(self) -> List[Dict[str, Any]]:
        """Get all codes with their categories.

        Returns:
            List of codes with id, name, memo, category, color, owner, date
        """
        cursor = self.conn.execute("""
            SELECT
                c.cid,
                c.name,
                c.memo,
                c.color,
                c.owner,
                c.date,
                cat.name as category_name,
                cat.catid as category_id
            FROM code_name c
            LEFT JOIN code_cat cat ON c.catid = cat.catid
            ORDER BY cat.name, c.name
        """)

        caps = getattr(self, "capabilities", None)
        has_supercid = caps is not None and caps.has_supercid
        maps = self._hierarchy_maps() if has_supercid else None
        code_map = maps[0] if maps else {}

        codes = []
        for row in cursor.fetchall():
            entry = {
                "id": row["cid"],
                "name": row["name"],
                "memo": row["memo"] or "",
                "color": row["color"],
                "owner": row["owner"],
                "date": row["date"],
                "category": row["category_name"],
                "category_id": row["category_id"]
            }
            if has_supercid:
                # S5: a sub-code is never presented as merely
                # "category: null" — its real location is exposed
                supercid = code_map.get(row["cid"], {}).get("supercid")
                entry["parent_code_id"] = supercid
                entry["parent_code_name"] = (
                    code_map.get(supercid, {}).get("name")
                    if supercid is not None else None)
                entry["path"] = self.code_path(row["cid"], maps)
            codes.append(entry)
        return codes

    def list_categories(self) -> List[Dict[str, Any]]:
        """Get all code categories with hierarchy.

        Returns:
            List of categories with id, name, memo, parent info
        """
        cursor = self.conn.execute("""
            SELECT
                catid,
                name,
                memo,
                owner,
                date,
                supercatid
            FROM code_cat
            ORDER BY name
        """)

        categories = []
        for row in cursor.fetchall():
            categories.append({
                "id": row["catid"],
                "name": row["name"],
                "memo": row["memo"] or "",
                "owner": row["owner"],
                "date": row["date"],
                "parent_id": row["supercatid"]
            })
        return categories

    def get_code_details(self, code_id: int) -> Optional[Dict[str, Any]]:
        """Get detailed information about a specific code.

        Args:
            code_id: The code ID (cid)

        Returns:
            Code details including statistics, or None if not found

        Raises:
            TypeError: If code_id is not an integer
            ValueError: If code_id is negative
            RuntimeError: If database operation fails
        """
        code_id = validate_id(code_id, "code_id")

        try:
            cursor = self.conn.execute("""
                SELECT
                    c.cid,
                    c.name,
                    c.memo,
                    c.color,
                    c.owner,
                    c.date,
                    cat.name as category_name
                FROM code_name c
                LEFT JOIN code_cat cat ON c.catid = cat.catid
                WHERE c.cid = ?
            """, (code_id,))

            row = cursor.fetchone()
            if not row:
                return None

            # Count coded segments — joined to source so orphaned codings
            # (deleted files) are excluded, consistent with
            # get_coded_text_segments (QA F8). P1-3: counts go through the
            # visibility views when the project has them, so they agree
            # with what the listing tools return.
            ct_source = self.code_text_source()
            ci_source = self._visible_source("code_image",
                                             "code_image_visible")
            ca_source = self._visible_source("code_av", "code_av_visible")
            text_count = self.conn.execute(
                f"SELECT COUNT(*) as cnt FROM {ct_source} ct "
                f"JOIN source s ON ct.fid = s.id WHERE ct.cid = ?",
                (code_id,)
            ).fetchone()["cnt"]

            image_count = self.conn.execute(
                f"SELECT COUNT(*) as cnt FROM {ci_source} ci "
                f"JOIN source s ON ci.id = s.id WHERE ci.cid = ?",
                (code_id,)
            ).fetchone()["cnt"]

            av_count = self.conn.execute(
                f"SELECT COUNT(*) as cnt FROM {ca_source} ca "
                f"JOIN source s ON ca.id = s.id WHERE ca.cid = ?",
                (code_id,)
            ).fetchone()["cnt"]

            details = {
                "id": row["cid"],
                "name": row["name"],
                "memo": row["memo"] or "",
                "color": row["color"],
                "owner": row["owner"],
                "date": row["date"],
                "category": row["category_name"],
                "statistics": {
                    "text_segments": text_count,
                    "image_segments": image_count,
                    "av_segments": av_count,
                    "total": text_count + image_count + av_count
                }
            }
            caps = getattr(self, "capabilities", None)
            if caps is not None and caps.has_supercid:
                maps = self._hierarchy_maps()
                supercid = maps[0].get(code_id, {}).get("supercid")
                details["parent_code_id"] = supercid
                details["parent_code_name"] = (
                    maps[0].get(supercid, {}).get("name")
                    if supercid is not None else None)
                details["path"] = self.code_path(code_id, maps)
            return details
        except sqlite3.Error as e:
            _raise_query_error(e, "get_code_details", "Failed to retrieve code details")

    def get_coded_text_segments(self, code_id: int, limit: int = 100,
                                coder: Optional[str] = None,
                                honor_visibility: bool = True
                                ) -> List[Dict[str, Any]]:
        """Get text segments coded with a specific code.

        Args:
            code_id: The code ID (cid)
            limit: Maximum number of segments to return (max 5000)
            coder: Explicit coder filter; reads the BASE table filtered
                   to this owner (P1-3 override, as upstream)
            honor_visibility: Read through code_text_visible when the
                   project has the coder-visibility capability
                   (default True;
                   file exports pass False for export parity)

        Returns:
            List of coded text segments with context

        Raises:
            TypeError: If parameters are wrong type
            ValueError: If parameters are invalid
            RuntimeError: If database operation fails
        """
        code_id = validate_id(code_id, "code_id")
        limit = validate_limit(limit)
        coder = self._validate_coder(coder)
        source = self.code_text_source(honor_visibility and coder is None)
        owner_sql = " AND ct.owner = ?" if coder is not None else ""
        params = ((code_id, coder, limit) if coder is not None
                  else (code_id, limit))

        try:
            cursor = self.conn.execute(f"""
                SELECT
                    ct.ctid,
                    ct.seltext,
                    ct.pos0,
                    ct.pos1,
                    ct.memo,
                    ct.owner,
                    ct.date,
                    ct.important,
                    s.name as file_name,
                    s.id as file_id
                FROM {source} ct
                JOIN source s ON ct.fid = s.id
                WHERE ct.cid = ?{owner_sql}
                ORDER BY s.name, ct.pos0
                LIMIT ?
            """, params)

            segments = []
            for row in cursor.fetchall():
                segments.append({
                    "id": row["ctid"],
                    "text": row["seltext"],
                    "position_start": row["pos0"],
                    "position_end": row["pos1"],
                    "memo": row["memo"] or "",
                    "owner": row["owner"],
                    "date": row["date"],
                    "important": bool(row["important"]),
                    "file_name": row["file_name"],
                    "file_id": row["file_id"]
                })
            return segments
        except sqlite3.Error as e:
            _raise_query_error(e, "get_coded_text_segments", "Failed to retrieve coded text segments")

    def coded_segment_keys(self, code_id: int, coder: Optional[str] = None,
                           file_ids: Optional[List[int]] = None,
                           honor_visibility: bool = True
                           ) -> List[Dict[str, Any]]:
        """The ordering keys of every coding of one code, without its text.

        The sampling strategies of D4 3.3.1 order a code's codings four
        different ways, and a cursor resumes at a position in that order,
        so the whole ordered list has to exist before a page can be cut
        out of it. Fetching ids and keys first, sorting in Python and
        then fetching only the page's full rows keeps that cheap: no
        window functions (so every SQLite build behaves the same), one
        code path for all four strategies, and the text of rows nobody
        will see is never read.
        """
        code_id = validate_id(code_id, "code_id")
        coder = self._validate_coder(coder)
        source = self.code_text_source(honor_visibility and coder is None)
        where = ["ct.cid = ?"]
        params: List[Any] = [code_id]
        if coder is not None:
            where.append("ct.owner = ?")
            params.append(coder)
        if file_ids:
            where.append("ct.fid IN (" + ",".join("?" for _ in file_ids) + ")")
            params.extend(file_ids)
        try:
            rows = self.conn.execute(f"""
                SELECT ct.ctid, ct.fid, ct.pos0, ct.pos1, ct.date,
                       s.name as file_name
                FROM {source} ct
                JOIN source s ON ct.fid = s.id
                WHERE {" AND ".join(where)}
            """, tuple(params)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "coded_segment_keys",
                               "Failed to read the coded segments")
        return [{"ctid": int(r["ctid"]), "file_id": int(r["fid"]),
                 "file_name": r["file_name"] or "",
                 "pos0": int(r["pos0"]), "pos1": int(r["pos1"]),
                 "date": r["date"] or ""} for r in rows]

    def coded_segments_by_ctids(self, ctids: List[int],
                                honor_visibility: bool = True,
                                coder: Optional[str] = None
                                ) -> Dict[int, Dict[str, Any]]:
        """The full rows for one page of ctids, keyed by ctid.

        Chunked at 500 placeholders, well under SQLite's default variable
        limit of 999, so a page of any size this server allows is one or
        two queries. The visibility source is the same one the keys came
        from, so a row that has become invisible between the two queries
        is simply absent rather than smuggled in.
        """
        if not ctids:
            return {}
        coder = self._validate_coder(coder)
        source = self.code_text_source(honor_visibility and coder is None)
        out: Dict[int, Dict[str, Any]] = {}
        for start in range(0, len(ctids), 500):
            chunk = ctids[start:start + 500]
            placeholders = ",".join("?" for _ in chunk)
            try:
                rows = self.conn.execute(f"""
                    SELECT ct.ctid, ct.seltext, ct.pos0, ct.pos1, ct.memo,
                           ct.owner, ct.date, ct.important,
                           s.name as file_name, s.id as file_id
                    FROM {source} ct
                    JOIN source s ON ct.fid = s.id
                    WHERE ct.ctid IN ({placeholders})
                """, tuple(chunk)).fetchall()
            except sqlite3.Error as e:
                _raise_query_error(e, "coded_segments_by_ctids",
                                   "Failed to read the coded segments")
            for row in rows:
                out[int(row["ctid"])] = {
                    "id": row["ctid"],
                    "text": row["seltext"],
                    "position_start": row["pos0"],
                    "position_end": row["pos1"],
                    "memo": row["memo"] or "",
                    "owner": row["owner"],
                    "date": row["date"],
                    "important": bool(row["important"]),
                    "file_name": row["file_name"],
                    "file_id": row["file_id"],
                }
        return out

    def count_codings_for_code(self, code_id: int,
                               honor_visibility: bool = True,
                               file_ids: Optional[Sequence[int]] = None
                               ) -> int:
        """Count a code's text codings (visible view or base table),
        joined to source like the listing so counts agree with it, on
        the files of file_ids when it is given (v0.15.4, the claims
        audit's point 44: get_coded_segments' count of the codings it
        leaves out for a hidden coder covered every file)."""
        code_id = validate_id(code_id, "code_id")
        source = self.code_text_source(honor_visibility)
        params: List[Any] = [code_id]
        file_sql = ""
        if file_ids:
            fids = [validate_id(f, "file_id") for f in file_ids]
            file_sql = f" AND ct.fid IN ({','.join('?' * len(fids))})"
            params.extend(fids)
        try:
            row = self.conn.execute(
                f"SELECT COUNT(*) FROM {source} ct "
                f"JOIN source s ON ct.fid = s.id WHERE ct.cid = ?{file_sql}",
                params
            ).fetchone()
            return int(row[0]) if row else 0
        except sqlite3.Error as e:
            _raise_query_error(e, "count_codings_for_code",
                               "Failed to count codings")

    def unusable_pdf_problem(self, file_id: int) -> Optional[str]:
        """`pdf_text_problem` for one source when it is a PDF, else None."""
        try:
            row = self.conn.execute(
                "SELECT mediapath FROM source WHERE id = ?",
                (int(file_id),)).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "unusable_pdf_problem",
                               "Failed to read the source")
        if row is None or _detect_file_type(row["mediapath"]) != "pdf":
            return None
        return self.pdf_text_problems([int(file_id)]).get(int(file_id))

    def non_text_coding_counts(self, code_ids: Optional[Sequence[int]] = None,
                               file_ids: Optional[Sequence[int]] = None,
                               coder: Optional[str] = None,
                               honor_visibility: bool = True,
                               by_code: bool = False) -> Dict[str, Any]:
        """Region and audio/video codings a text read does not show (v0.14).

        Region codings are `code_image` rows (an area on a PDF page or an
        image); audio/video codings are `code_av` rows. Counted as the
        delete previews count them (the rows themselves, no join), in the
        scope the calling read has: these codes, these files, one coder
        from the base table, or the visible coders when the project
        hides some. Returns {"region": n, "audio_video": m}, or with
        `by_code` those two per code id.
        """
        coder = self._validate_coder(coder)
        totals = {"region": 0, "audio_video": 0}
        per_code: Dict[int, Dict[str, int]] = {}
        for key, base, view in (("region", "code_image", "code_image_visible"),
                                ("audio_video", "code_av", "code_av_visible")):
            table = self._visible_source(base, view,
                                         honor_visibility and coder is None)
            where: List[str] = []
            params: List[Any] = []
            if code_ids is not None:
                ids = [int(c) for c in code_ids]
                if not ids:
                    continue
                where.append("cid IN (" + ",".join("?" for _ in ids) + ")")
                params.extend(ids)
            if file_ids is not None:
                fids = [int(f) for f in file_ids]
                if not fids:
                    continue
                where.append("id IN (" + ",".join("?" for _ in fids) + ")")
                params.extend(fids)
            if coder is not None:
                where.append("owner = ?")
                params.append(coder)
            clause = (" WHERE " + " AND ".join(where)) if where else ""
            try:
                rows = self.conn.execute(
                    f"SELECT cid, COUNT(*) FROM {table}{clause} GROUP BY cid",
                    tuple(params)).fetchall()
            except sqlite3.Error as e:
                _raise_query_error(e, "non_text_coding_counts",
                                   "Failed to count region and audio/video "
                                   "codings")
            for cid, n in rows:
                totals[key] += int(n)
                if by_code and cid is not None:
                    per_code.setdefault(int(cid), {"region": 0,
                                                   "audio_video": 0})
                    per_code[int(cid)][key] += int(n)
        if by_code:
            return {"totals": totals, "per_code": per_code}
        return totals

    def list_files(self) -> List[Dict[str, Any]]:
        """Get all source files in the project.

        Returns:
            List of files with metadata
        """
        cursor = self.conn.execute("""
            SELECT id, name, memo, owner, date, mediapath
            FROM source
            ORDER BY name
        """)

        files = []
        rows = cursor.fetchall()
        problems = self.pdf_text_problems(
            [row["id"] for row in rows
             if _detect_file_type(row["mediapath"]) == "pdf"])
        for row in rows:
            entry = {
                "id": row["id"],
                "name": row["name"],
                "memo": row["memo"] or "",
                "owner": row["owner"],
                "date": row["date"],
                "type": _detect_file_type(row["mediapath"]),
                "media_path": row["mediapath"]
            }
            # A PDF with no usable text is named in the list (v0.14)
            if row["id"] in problems:
                entry["unusable_pdf"] = problems[row["id"]]
            files.append(entry)
        return files

    def pdf_text_problems(self, file_ids: Sequence[int]) -> Dict[int, str]:
        """`pdf_text_problem` for each of these PDF sources, by id, for
        those that have one, without reading every PDF's whole text.

        Reads the first bytes of each stored text as bytes (so a row that
        is not UTF-8 cannot take the list down; fix round 1) and decodes
        them with replacement characters: 4 bytes a character at most, so
        the first 1,024 characters are always whole. A whole text is read
        only when those bytes are all whitespace and the text is longer.
        Agrees with `pdf_text_problem` on the whole text (tested).
        """
        out: Dict[int, str] = {}
        ids = [int(i) for i in file_ids]
        head_bytes = 4 * PDF_HEADER_WINDOW
        for start in range(0, len(ids), 500):
            chunk = ids[start:start + 500]
            marks = ",".join("?" for _ in chunk)
            try:
                rows = self.conn.execute(
                    f"SELECT id, fulltext IS NULL AS missing, "
                    f"substr(CAST(fulltext AS BLOB), 1, {head_bytes}) "
                    f"AS head, "
                    f"length(CAST(fulltext AS BLOB)) AS nbytes "
                    f"FROM source WHERE id IN ({marks})",
                    tuple(chunk)).fetchall()
            except sqlite3.Error as e:
                _raise_query_error(e, "pdf_text_problems",
                                   "Failed to read the PDF sources")
            for row in rows:
                fid = int(row["id"])
                if row["missing"]:
                    out[fid] = PDF_NO_TEXT_LAYER
                    continue
                raw = bytes(row["head"] or b"")
                head = raw.decode("utf-8", "replace")
                if "%PDF-" in head[:PDF_HEADER_WINDOW]:
                    out[fid] = PDF_STORED_AS_TEXT
                    continue
                if head.strip():
                    continue
                if len(raw) < (row["nbytes"] or 0):
                    try:
                        whole = self.conn.execute(
                            "SELECT CAST(fulltext AS BLOB) FROM source "
                            "WHERE id = ?", (fid,)).fetchone()[0]
                    except sqlite3.Error as e:
                        _raise_query_error(e, "pdf_text_problems",
                                           "Failed to read the PDF sources")
                    problem = pdf_text_problem(bytes(whole or b""))
                    if problem is not None:
                        out[fid] = problem
                    continue
                out[fid] = PDF_NO_TEXT_LAYER
        return out

    def get_file_content(self, file_id: int) -> Optional[Dict[str, Any]]:
        """Get the content of a text file.

        Args:
            file_id: The file ID

        Returns:
            File content and metadata

        Raises:
            TypeError: If file_id is not an integer
            ValueError: If file_id is negative
            RuntimeError: If database operation fails
        """
        file_id = validate_id(file_id, "file_id")

        try:
            cursor = self.conn.execute("""
                SELECT
                    id,
                    name,
                    fulltext,
                    memo,
                    owner,
                    date,
                    mediapath
                FROM source
                WHERE id = ?
            """, (file_id,))

            row = cursor.fetchone()
            if not row:
                return None

            # Count codes in this file (P1-3: through code_text_visible
            # when present, so the files resource agrees with the
            # visibility-honoring reads; QA round 1, F11)
            code_count = self.conn.execute(
                f"SELECT COUNT(DISTINCT cid) as cnt "
                f"FROM {self.code_text_source()} WHERE fid = ?",
                (file_id,)
            ).fetchone()["cnt"]

            file_type = _detect_file_type(row["mediapath"])
            content = row["fulltext"] or ""
            problem = (pdf_text_problem(row["fulltext"])
                       if file_type == "pdf" else None)
            if problem == PDF_STORED_AS_TEXT:
                # Never returned (v0.14): it is the PDF file's own bytes
                content = ""
            result = {
                "id": row["id"],
                "name": row["name"],
                "content": content,
                "memo": row["memo"] or "",
                "owner": row["owner"],
                "date": row["date"],
                "media_path": row["mediapath"],
                # An unusable PDF is not a text source (v0.14): every
                # coding path that checks this refuses it
                "is_text": file_type in ("text", "pdf") and problem is None,
                # False when the text contains \r\n or astral characters:
                # QualCoder's GUI positions diverge on such files (QA2-4)
                "position_safe": position_safe(content),
                "code_count": code_count
            }
            if problem is not None:
                result["unusable_pdf"] = unusable_pdf_block(problem)
            return result
        except sqlite3.Error as e:
            _raise_query_error(e, "get_file_content", "Failed to retrieve file content")

    def get_file_with_coding(self, file_id: int) -> Optional[Dict[str, Any]]:
        """Get a file with all its coded segments for rich context analysis.

        This method retrieves the full text along with all coding information,
        allowing AI analysis that considers both coded segments and full context.

        Args:
            file_id: The file ID

        Returns:
            Dictionary with:
            - file_info: Basic file metadata
            - full_text: Complete file text
            - coded_segments: All coded segments with positions, codes, memos
            - codes_used: Summary of codes applied to this file
            - annotations: Any annotations on the file

        Raises:
            TypeError: If file_id is not an integer
            ValueError: If file_id is negative
            RuntimeError: If database operation fails
        """
        file_id = validate_id(file_id, "file_id")

        try:
            # Get file info
            file_cursor = self.conn.execute("""
                SELECT
                    id,
                    name,
                    fulltext,
                    mediapath,
                    memo,
                    owner,
                    date
                FROM source
                WHERE id = ?
            """, (file_id,))

            file_row = file_cursor.fetchone()
            if not file_row:
                return None

            file_type = _detect_file_type(file_row["mediapath"])
            full_text = file_row["fulltext"] or ""
            problem = (pdf_text_problem(file_row["fulltext"])
                       if file_type == "pdf" else None)
            if problem == PDF_STORED_AS_TEXT:
                full_text = ""  # never returned (v0.14)
            is_text = file_type in ("text", "pdf") and problem is None

            # Get all coded segments for this file (P1-3: through the
            # visibility view when the project has one, so this analysis
            # view matches what the user sees in QualCoder)
            segments_cursor = self.conn.execute(f"""
                SELECT
                    ct.ctid,
                    ct.pos0,
                    ct.pos1,
                    ct.seltext,
                    ct.memo as segment_memo,
                    ct.owner,
                    ct.date,
                    ct.important,
                    c.cid,
                    c.name as code_name,
                    c.color as code_color,
                    cat.name as category_name
                FROM {self.code_text_source()} ct
                JOIN code_name c ON ct.cid = c.cid
                LEFT JOIN code_cat cat ON c.catid = cat.catid
                WHERE ct.fid = ?
                ORDER BY ct.pos0
            """, (file_id,))

            coded_segments = []
            codes_used = {}

            for seg_row in segments_cursor.fetchall():
                segment = {
                    "segment_id": seg_row["ctid"],
                    "position_start": seg_row["pos0"],
                    "position_end": seg_row["pos1"],
                    "text": seg_row["seltext"],
                    "memo": seg_row["segment_memo"] or "",
                    "owner": seg_row["owner"],
                    "date": seg_row["date"],
                    "important": bool(seg_row["important"]),
                    "code": {
                        "id": seg_row["cid"],
                        "name": seg_row["code_name"],
                        "color": seg_row["code_color"],
                        "category": seg_row["category_name"]
                    }
                }
                coded_segments.append(segment)

                # Track codes used
                code_name = seg_row["code_name"]
                if code_name not in codes_used:
                    codes_used[code_name] = {
                        "count": 0,
                        "category": seg_row["category_name"],
                        "color": seg_row["code_color"]
                    }
                codes_used[code_name]["count"] += 1

            # Get annotations (P1-3: annotation_visible when present)
            annotations_cursor = self.conn.execute(f"""
                SELECT
                    anid,
                    pos0,
                    pos1,
                    memo,
                    owner,
                    date
                FROM {self._visible_source("annotation",
                                           "annotation_visible")}
                WHERE fid = ?
                ORDER BY pos0
            """, (file_id,))

            annotations = []
            for ann_row in annotations_cursor.fetchall():
                annotations.append({
                    "annotation_id": ann_row["anid"],
                    "position_start": ann_row["pos0"],
                    "position_end": ann_row["pos1"],
                    # GUI-created annotations always have a non-empty memo,
                    # but REFI-imported rows can carry '' or NULL
                    # (cases-attributes.md §7.5) — tolerate and normalize
                    "memo": ann_row["memo"] or "",
                    "owner": ann_row["owner"],
                    "date": ann_row["date"]
                })

            result = {
                "file_info": {
                    "id": file_row["id"],
                    "name": file_row["name"],
                    "type": file_type,
                    "is_text": is_text,
                    "memo": file_row["memo"] or "",
                    "owner": file_row["owner"],
                    "date": file_row["date"]
                },
                "full_text": full_text,
                "coded_segments": coded_segments,
                "codes_used": codes_used,
                "annotations": annotations,
                "statistics": {
                    "total_segments": len(coded_segments),
                    "unique_codes": len(codes_used),
                    "total_annotations": len(annotations),
                    "text_length": len(full_text)
                }
            }
            if problem is not None:
                result["file_info"]["unusable_pdf"] = \
                    unusable_pdf_block(problem)
            return result

        except sqlite3.Error as e:
            _raise_query_error(e, "get_file_with_coding", "Failed to retrieve file with coding")

    def list_cases(self) -> List[Dict[str, Any]]:
        """Get all cases in the project.

        Returns:
            List of cases with metadata
        """
        cursor = self.conn.execute("""
            SELECT
                caseid,
                name,
                memo,
                owner,
                date
            FROM cases
            ORDER BY name
        """)

        cases = []
        for row in cursor.fetchall():
            # Count text segments for this case
            text_count = self.conn.execute(
                "SELECT COUNT(*) as cnt FROM case_text WHERE caseid = ?",
                (row["caseid"],)
            ).fetchone()["cnt"]

            cases.append({
                "id": row["caseid"],
                "name": row["name"],
                "memo": row["memo"] or "",
                "owner": row["owner"],
                "date": row["date"],
                "text_segment_count": text_count
            })
        return cases

    def list_case_links(self) -> List[Dict[str, Any]]:
        """Every link between a case and a file, as stored (the REFI-QDA
        export's read, v0.15.3): a whole-file link and a link to part of
        a file alike, from the base table, with no check of positions.

        Raises:
            RuntimeError: a read that failed (the busy text when the
            database is busy)
        """
        try:
            rows = self.conn.execute(
                "SELECT id, caseid, fid, pos0, pos1 FROM case_text "
                "ORDER BY caseid, fid, id").fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "list_case_links",
                               "Failed to retrieve the case links")
        return [{"id": row["id"], "case_id": row["caseid"],
                 "file_id": row["fid"], "pos0": row["pos0"],
                 "pos1": row["pos1"]} for row in rows]

    def get_case_details(self, case_id: int) -> Optional[Dict[str, Any]]:
        """Get detailed information about a specific case.

        Args:
            case_id: The case ID

        Returns:
            Case details with associated text segments
        """
        cursor = self.conn.execute("""
            SELECT
                caseid,
                name,
                memo,
                owner,
                date
            FROM cases
            WHERE caseid = ?
        """, (case_id,))

        row = cursor.fetchone()
        if not row:
            return None

        # A PDF with no usable text gives no text for its links (fix
        # round 1): the excerpt of a PDF that 3.8.2 stored as the file
        # itself is the file's own bytes, up to its first NUL, or whole
        # when it has none. The rule is the file read's
        # (`pdf_text_problems`); the excerpt is never selected.
        linked = self.conn.execute(
            "SELECT DISTINCT s.id, s.mediapath FROM case_text ct "
            "JOIN source s ON ct.fid = s.id WHERE ct.caseid = ?",
            (case_id,)).fetchall()
        problems = self.pdf_text_problems(
            [r["id"] for r in linked
             if _detect_file_type(r["mediapath"]) == "pdf"])
        withheld = sorted(problems)
        marks = ",".join("?" for _ in withheld) or "NULL"

        # Get associated text segments
        segments_cursor = self.conn.execute(f"""
            SELECT
                ct.id,
                ct.pos0,
                ct.pos1,
                ct.memo,
                s.name as file_name,
                s.id as file_id,
                CASE WHEN s.id IN ({marks}) THEN NULL
                     ELSE substr(s.fulltext, ct.pos0 + 1, ct.pos1 - ct.pos0)
                END as text_excerpt
            FROM case_text ct
            JOIN source s ON ct.fid = s.id
            WHERE ct.caseid = ?
            ORDER BY s.name, ct.pos0
        """, (*withheld, case_id))

        segments = []
        for seg_row in segments_cursor.fetchall():
            segment = {
                "id": seg_row["id"],
                "file_name": seg_row["file_name"],
                "file_id": seg_row["file_id"],
                "position_start": seg_row["pos0"],
                "position_end": seg_row["pos1"],
                "text": seg_row["text_excerpt"] or "",
                "memo": seg_row["memo"] or ""
            }
            problem = problems.get(seg_row["file_id"])
            if problem is not None:
                segment["text"] = ""
                segment["unusable_pdf"] = unusable_pdf_block(problem)
            segments.append(segment)

        return {
            "id": row["caseid"],
            "name": row["name"],
            "memo": row["memo"] or "",
            "owner": row["owner"],
            "date": row["date"],
            "text_segments": segments
        }

    # The total order paged reads walk (D4 3.2.6). COALESCE wraps the
    # nullable source name so a NULL name (the unnamed-source case of QA
    # F5) sorts deterministically first instead of by SQLite's NULL
    # placement, and the trailing ids make the order total, which is what
    # a keyset cursor needs: with ties, a page boundary could otherwise
    # skip or repeat a row.
    # The file name is ordered, and its keyset compared, as its stored
    # bytes (fix round 3): SQLite's BINARY order for text is memcmp of
    # those bytes in the database's own encoding, and a blob compares by
    # memcmp too, so the order is the same as before in UTF-8 and UTF-16
    # alike; and the cursor carries the bytes (hex), so a name that is
    # not valid in the encoding pages exactly. Round 2 bound the bytes as
    # CAST(? AS TEXT), which SQLite reads as UTF-8 whatever the database's
    # encoding: in a UTF-16 project pages repeated, rows were skipped and
    # a novelty search spun for ever.
    CODED_TEXT_ORDER = ("CAST(COALESCE(s.name,'') AS BLOB)", "s.id",
                        "ct.pos0", "ct.pos1", "ct.ctid")

    @staticmethod
    def _keyset_predicate(columns) -> str:
        """The expanded lexicographic "strictly after this key" predicate.

        `(a > ?) OR (a = ? AND b > ?) OR ...` rather than SQLite's
        row-value comparison syntax, which needs SQLite 3.15 and is not
        worth requiring of whatever SQLite a researcher's Python was
        built against. Parameters are bound in the order the clauses
        appear; `_keyset_params` builds them.
        """
        clauses = []
        for i, col in enumerate(columns):
            equals = " AND ".join(f"{c} = ?" for c in columns[:i])
            greater = f"{col} > ?"
            clauses.append(f"({equals} AND {greater})" if equals
                           else f"({greater})")
        return "(" + " OR ".join(clauses) + ")"

    @staticmethod
    def _keyset_params(columns, key) -> tuple:
        params: List[Any] = []
        for i in range(len(columns)):
            params.extend(key[:i])
            params.append(key[i])
        return tuple(params)

    def _text_codec_name(self) -> str:
        """The database's text encoding as a Python codec."""
        return getattr(self, "_text_codec", {}).get("codec", "utf-8")

    def _decoded(self, value: Any) -> Any:
        """A value selected as `CAST(... AS BLOB)`, decoded with
        replacement (fix round 2): the answers of the three searches read
        their text columns this way, so a damaged row that matches reads
        with U+FFFD where its damaged bytes are, rather than failing the
        whole search. Read-only answers only: a write never reads a
        value this way, so it never writes replaced bytes back."""
        if isinstance(value, (bytes, bytearray, memoryview)):
            return bytes(value).decode(self._text_codec_name(), "replace")
        return value

    @staticmethod
    def _key_hex(value: Any) -> str:
        """A text column's stored bytes as hex, for a keyset cursor (fix
        round 3): bytes carried as bytes, in any encoding, damaged or
        not."""
        if isinstance(value, (bytes, bytearray, memoryview)):
            return bytes(value).hex()
        return ""

    def search_coded_text(self, query: str, code_name: Optional[str] = None,
                          limit: int = DEFAULT_LIMIT,
                          coder: Optional[str] = None,
                          after: Optional[Sequence[Any]] = None,
                          code_id: Optional[int] = None
                          ) -> List[Dict[str, Any]]:
        """Search for coded text segments.

        Args:
            query: Text to search for (letter case ignored by Unicode's
                   default case folding, `fold_text`; % and _ are
                   literal)
            code_name: Optional code name to filter by
            limit: Maximum results to return (max 5000)
            code_id: Optional code id to filter by, instead of a name
                   (fix round 3: the tool resolves the name once and
                   filters by the id, so a damaged name elsewhere, or the
                   code's own, cannot fail or miss the search)
            coder: Explicit coder filter; reads the BASE table filtered
                   to this owner (P1-3 override). Default reads through
                   code_text_visible when the project has the
                   coder-visibility capability
            after: Keyset position from a cursor: return only rows that
                   sort strictly after this (file name, file id, pos0,
                   pos1, ctid) tuple, in the same total order (D4 3.2.6);
                   the file name is its stored bytes as hex (fix round 3)

        Returns:
            List of matching coded segments

        Raises:
            TypeError: If parameters are wrong type
            ValueError: If parameters are invalid
            RuntimeError: If database operation fails
        """
        # Validate and escape inputs
        query = validate_string(query, "query")
        limit = validate_limit(limit)
        coder = self._validate_coder(coder)
        source = self.code_text_source(coder is None)

        where = ["qc_text_contains(CAST(ct.seltext AS BLOB), ?)"]
        params: List[Any] = [fold_text(query)]
        if code_id is not None:
            where.append("ct.cid = ?")
            params.append(validate_id(code_id, "code_id"))
        elif code_name:
            code_name = validate_string(code_name, "code_name")
            where.append("c.name = ?")
            params.append(code_name)
        if coder is not None:
            where.append("ct.owner = ?")
            params.append(coder)
        if after is not None:
            # after[0] is the file name's stored bytes as hex (the cursor
            # key); the name column is compared as a blob
            key = list(after)
            key[0] = bytes.fromhex(key[0]) if isinstance(key[0], str) \
                else bytes(key[0] or b"")
            where.append(self._keyset_predicate(self.CODED_TEXT_ORDER))
            params.extend(self._keyset_params(self.CODED_TEXT_ORDER, key))
        order = ", ".join(self.CODED_TEXT_ORDER)

        try:
            # Text columns as blobs, decoded with replacement (fix round
            # 2): a damaged row that matches no longer fails the search
            cursor = self.conn.execute(f"""
                SELECT
                    ct.ctid,
                    CAST(ct.seltext AS BLOB) AS seltext,
                    ct.pos0,
                    ct.pos1,
                    CAST(ct.memo AS BLOB) AS memo,
                    CAST(ct.owner AS BLOB) AS owner,
                    CAST(ct.date AS BLOB) AS date,
                    ct.fid,
                    CAST(s.name AS BLOB) as file_name,
                    CAST(COALESCE(s.name, '') AS BLOB) AS file_name_key,
                    CAST(c.name AS BLOB) as code_name,
                    CAST(c.color AS BLOB) as code_color
                FROM {source} ct
                JOIN source s ON ct.fid = s.id
                JOIN code_name c ON ct.cid = c.cid
                WHERE {" AND ".join(where)}
                ORDER BY {order}
                LIMIT ?
            """, tuple(params) + (limit,))

            results = []
            dec = self._decoded
            for row in cursor.fetchall():
                results.append({
                    "id": row["ctid"],
                    "text": dec(row["seltext"]),
                    "position_start": row["pos0"],
                    "position_end": row["pos1"],
                    "memo": dec(row["memo"]) or "",
                    "owner": dec(row["owner"]),
                    "date": dec(row["date"]),
                    "file_id": row["fid"],
                    "file_name": dec(row["file_name"]),
                    "code_name": dec(row["code_name"]),
                    "code_color": dec(row["code_color"]),
                    # The file name's stored bytes, for the cursor; the
                    # tool removes it before answering
                    "_file_name_key": self._key_hex(row["file_name_key"]),
                })
            return results
        except sqlite3.Error as e:
            _raise_query_error(e, "search_coded_text", "Failed to search coded text")

    def count_coded_text_matches(self, query: str,
                                 code_name: Optional[str] = None,
                                 coder: Optional[str] = None,
                                 code_id: Optional[int] = None) -> int:
        """How many rows the same search matches in total (one COUNT)."""
        query = validate_string(query, "query")
        coder = self._validate_coder(coder)
        source = self.code_text_source(coder is None)
        where = ["qc_text_contains(CAST(ct.seltext AS BLOB), ?)"]
        params: List[Any] = [fold_text(query)]
        if code_id is not None:
            where.append("ct.cid = ?")
            params.append(validate_id(code_id, "code_id"))
        elif code_name:
            code_name = validate_string(code_name, "code_name")
            where.append("c.name = ?")
            params.append(code_name)
        if coder is not None:
            where.append("ct.owner = ?")
            params.append(coder)
        try:
            row = self.conn.execute(f"""
                SELECT COUNT(*) FROM {source} ct
                JOIN source s ON ct.fid = s.id
                JOIN code_name c ON ct.cid = c.cid
                WHERE {" AND ".join(where)}
            """, tuple(params)).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "count_coded_text_matches",
                               "Failed to count coded text matches")
        return int(row[0]) if row else 0

    # ------------------------------------------------------------------
    # Coder comparison (v0.12 B3, D2): QualCoder's two dialogs as one read
    # ------------------------------------------------------------------
    # The unit of analysis is one CHARACTER of one text file: for a given
    # code, each coder either coded that character or did not. QualCoder's
    # own report counts a character once per SEGMENT (reports.py:1061-1095
    # at 9bddf17), so two overlapping segments of the same code by the same
    # coder count that stretch twice and inflate its numbers; we count each
    # character once per coder and DISCLOSE the difference rather than
    # absorbing it, because a researcher comparing coders is entitled to
    # know why our number differs from the dialog's.

    @staticmethod
    def _merge_spans(spans: Sequence[Sequence[int]]) -> List[List[int]]:
        """Merge a coder's spans into a sorted disjoint list.

        Set semantics: the same character coded twice with the same code
        by the same coder is one decision, not two.
        """
        ordered = sorted((int(a), int(b)) for a, b in spans if b > a)
        merged: List[List[int]] = []
        for start, end in ordered:
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        return merged

    @staticmethod
    def _span_length(spans: Sequence[Sequence[int]]) -> int:
        return sum(b - a for a, b in spans)

    @staticmethod
    def _intersection_length(a_spans: Sequence[Sequence[int]],
                             b_spans: Sequence[Sequence[int]]) -> int:
        """Characters in both sets, by a two-pointer sweep over merged
        disjoint lists (both are sorted, so this is linear)."""
        total = 0
        i = j = 0
        while i < len(a_spans) and j < len(b_spans):
            start = max(a_spans[i][0], b_spans[j][0])
            end = min(a_spans[i][1], b_spans[j][1])
            if end > start:
                total += end - start
            if a_spans[i][1] <= b_spans[j][1]:
                i += 1
            else:
                j += 1
        return total

    @staticmethod
    def _span_difference(a_spans: Sequence[Sequence[int]],
                         b_spans: Sequence[Sequence[int]]
                         ) -> List[List[int]]:
        """The runs of `a_spans` that `b_spans` does not cover, both
        merged disjoint lists, in order (linear, as above)."""
        runs: List[List[int]] = []
        j = 0
        for start, end in a_spans:
            while j < len(b_spans) and b_spans[j][1] <= start:
                j += 1
            k = j
            while k < len(b_spans) and b_spans[k][0] < end:
                if b_spans[k][0] > start:
                    runs.append([start, b_spans[k][0]])
                start = max(start, b_spans[k][1])
                k += 1
            if start < end:
                runs.append([start, end])
        return runs

    @staticmethod
    def _differing_passages(a_spans: Sequence[Sequence[int]],
                            b_spans: Sequence[Sequence[int]]
                            ) -> List[Tuple[int, int, List[List[int]],
                                            List[List[int]]]]:
        """The passages where two sides' codings of one code in one file
        differ, in file order.

        A passage is a stretch of the characters either side coded,
        joined where they overlap or touch, that the two sides did not
        both code throughout (COMPARISON_METHOD["differing_passages"]).
        Each is `(start, end, a_only, b_only)`: the stretch, then the
        runs of it that side a alone coded and those that side b alone
        coded, each a list of `[start, end]`. Each side is merged
        first, so a character one side coded twice counts once, as in
        coded_a, coded_b and both. The two sides are whatever the caller
        compares: nothing here knows whose codings they are.
        """
        merged_a = QualcoderDatabase._merge_spans(a_spans)
        merged_b = QualcoderDatabase._merge_spans(b_spans)
        a_only = QualcoderDatabase._span_difference(merged_a, merged_b)
        b_only = QualcoderDatabase._span_difference(merged_b, merged_a)
        passages = []
        i = j = 0
        # Each run lies inside one stretch of the union, and the union's
        # stretches are disjoint and in order, so one pass hands each run
        # to its stretch.
        for start, end in QualcoderDatabase._merge_spans(merged_a
                                                         + merged_b):
            runs_a: List[List[int]] = []
            while i < len(a_only) and a_only[i][1] <= end:
                runs_a.append(a_only[i])
                i += 1
            runs_b: List[List[int]] = []
            while j < len(b_only) and b_only[j][1] <= end:
                runs_b.append(b_only[j])
                j += 1
            if runs_a or runs_b:
                passages.append((start, end, runs_a, runs_b))
        return passages

    @staticmethod
    def _has_same_coder_overlap(spans: Sequence[Sequence[int]]) -> bool:
        """Whether a coder's own spans of one code overlap in one file.

        Adjacency is not overlap: `[0,10)` and `[10,20)` share no
        character, and QualCoder's own counting agrees there.
        """
        ordered = sorted((int(a), int(b)) for a, b in spans if b > a)
        for k in range(1, len(ordered)):
            if ordered[k][0] < ordered[k - 1][1]:
                return True
        return False

    def comparison_scope(self, code_ids: Optional[List[int]] = None,
                         file_ids: Optional[List[int]] = None,
                         case_ids: Optional[List[int]] = None
                         ) -> Dict[str, Any]:
        """The files and codes a comparison covers.

        Files with `fulltext IS NOT NULL` (`reports.py:877`), which
        includes imported documents and PDFs and excludes image and A/V
        sources; empty texts are in scope and contribute zero characters.
        Codes ordered by `lower(name)` then cid, as QualCoder orders its
        own report.
        """
        where = ["fulltext IS NOT NULL"]
        params: List[Any] = []
        if file_ids:
            where.append("id IN (" + ",".join("?" for _ in file_ids) + ")")
            params.extend(file_ids)
        if case_ids:
            # Whole files linked to a case through case_text, QualCoder's
            # own "Show case files" scoping
            # (report_compare_coder_file.py:212-215)
            where.append("id IN (SELECT fid FROM case_text WHERE caseid IN ("
                         + ",".join("?" for _ in case_ids) + "))")
            params.extend(case_ids)
        try:
            files = self.conn.execute(
                f"SELECT id, name, LENGTH(fulltext) AS n FROM source "
                f"WHERE {' AND '.join(where)} ORDER BY COALESCE(name,''), id",
                tuple(params)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "comparison_scope",
                               "Failed to read the files in scope")
        code_where = ""
        code_params: tuple = ()
        if code_ids:
            code_where = (" WHERE cid IN ("
                          + ",".join("?" for _ in code_ids) + ")")
            code_params = tuple(code_ids)
        try:
            codes = self.conn.execute(
                f"SELECT cid, name, catid FROM code_name{code_where} "
                f"ORDER BY lower(name), cid", code_params).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "comparison_scope",
                               "Failed to read the codes in scope")
        return {
            "files": [{"file_id": int(r["id"]), "file_name": r["name"] or "",
                       "characters": int(r["n"] or 0)} for r in files],
            "codes": [{"code_id": int(r["cid"]), "code_name": r["name"],
                       "catid": r["catid"]} for r in codes],
        }

    def text_file_ids(self, file_ids: Sequence[int]) -> set:
        """Which of these files carry text (`fulltext IS NOT NULL`).

        `get_file_content` maps a NULL fulltext to the empty string, so it
        cannot answer this question; a comparison has to tell "an empty
        text file" (in scope, zero characters) from "an audio file" (not
        in scope at all, and an error when named explicitly).
        """
        if not file_ids:
            return set()
        marks = ",".join("?" for _ in file_ids)
        try:
            rows = self.conn.execute(
                f"SELECT id FROM source WHERE id IN ({marks}) "
                f"AND fulltext IS NOT NULL", tuple(file_ids)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "text_file_ids",
                               "Failed to read the files in scope")
        return {int(r["id"]) for r in rows}

    def passage_texts(self, file_ids: Sequence[int]
                      ) -> Dict[int, Tuple[str, Optional[str]]]:
        """The stored text of each of these files, by id, for the
        passages of a page of compare_coders: `(text, problem)`, where
        `problem` is `pdf_text_problem`'s for a PDF whose stored text is
        unusable, whose text is then "" so that a PDF file's own bytes
        never leave here, as `get_file_content` withholds them.

        One statement for every file, reading id, text and media path
        only, never a memo, an owner or a count. The text is read as its
        bytes and decoded with replacement characters, so a row that is
        not UTF-8 cannot take the page down; a UTF-8 text decodes to the
        same characters, in which its positions are counted.
        """
        ids = sorted({int(i) for i in file_ids})
        if not ids:
            return {}
        marks = ",".join("?" for _ in ids)
        try:
            rows = self.conn.execute(
                f"SELECT id, CAST(fulltext AS BLOB) AS fulltext, mediapath "
                f"FROM source WHERE id IN ({marks})", tuple(ids)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "passage_texts",
                               "Failed to read the files' text")
        out: Dict[int, Tuple[str, Optional[str]]] = {}
        for row in rows:
            text = bytes(row["fulltext"] or b"").decode("utf-8", "replace")
            problem = (pdf_text_problem(text)
                       if _detect_file_type(row["mediapath"]) == "pdf"
                       else None)
            out[int(row["id"])] = ("" if problem else text, problem)
        return out

    def comparison_spans(self, coder_a: str, coder_b: str,
                         code_ids: List[int], file_ids: List[int],
                         honor_visibility: bool = False,
                         groups: Sequence[str] = ("all", "all")
                         ) -> Tuple[Dict[Any, Dict[str, List[List[int]]]],
                                    Dict[str, int]]:
        """Raw spans per (code, file) per coder, and the codings each side
        left out.

        Read from the BASE table for the two NAMED owners: both coders are
        explicit, which is the read override v0.11 already defines, and
        the server layer decides whether naming a hidden coder was
        allowed before we get here.

        `groups` says which of its codings each side takes (v0.15.5):
        "all" every coding under its name, "ai_assisted" those not marked
        as dictated, "dictated" those marked, the mark read by
        dictated_sql inside the statement, so no memo reaches Python.
        When a group is not "all", each entry also holds "whole_a" and
        "whole_b", every coding under each name, a side's pairs being the
        same lists as in its whole list, and the second value returned
        counts, per side, the codings under its name in these codes and
        files that the side did not take. With both groups "all" the
        statements and the entries are those before 0.15.5.

        With one name as both coders (0.15.5), the mark decides each
        coding's side, read in the same statement: a coding not marked as
        dictated goes to side a, a marked one to side b, so each is on
        exactly one side and in that side's whole list alone.
        """
        left_out = {"a": 0, "b": 0}
        if not code_ids or not file_ids:
            return {}, left_out
        out: Dict[Any, Dict[str, List[List[int]]]] = {}
        source = self.code_text_source(honor_visibility)
        group_a, group_b = groups
        same_name = coder_a == coder_b
        split = same_name or (group_a, group_b) != ("all", "all")
        marked, marked_params = dictated_sql("ct") if split else ("", [])
        for start in range(0, len(code_ids), 500):
            chunk = code_ids[start:start + 500]
            marks = ",".join("?" for _ in chunk)
            for fstart in range(0, len(file_ids), 500):
                fchunk = file_ids[fstart:fstart + 500]
                fmarks = ",".join("?" for _ in fchunk)
                if split:
                    statement = (
                        f"SELECT ct.cid, ct.fid, ct.pos0, ct.pos1, ct.owner, "
                        f"{marked} AS dictated FROM {source} AS ct "
                        f"WHERE ct.cid IN ({marks}) AND ct.fid IN ({fmarks}) "
                        f"AND ct.owner IN (?, ?)")
                else:
                    statement = (
                        f"SELECT cid, fid, pos0, pos1, owner FROM {source} "
                        f"WHERE cid IN ({marks}) AND fid IN ({fmarks}) "
                        f"AND owner IN (?, ?)")
                try:
                    rows = self.conn.execute(
                        statement,
                        tuple(marked_params) + tuple(chunk) + tuple(fchunk)
                        + (coder_a, coder_b)
                    ).fetchall()
                except sqlite3.Error as e:
                    _raise_query_error(
                        e, "comparison_spans",
                        "Failed to read the codings to compare")
                for row in rows:
                    key = (int(row["cid"]), int(row["fid"]))
                    if same_name:
                        side = "b" if row["dictated"] else "a"
                    else:
                        side = "a" if row["owner"] == coder_a else "b"
                    pair = [int(row["pos0"]), int(row["pos1"])]
                    if not split:
                        entry = out.setdefault(key, {"a": [], "b": []})
                        entry[side].append(pair)
                        continue
                    entry = out.setdefault(key, {"a": [], "b": [],
                                                 "whole_a": [], "whole_b": []})
                    entry["whole_" + side].append(pair)
                    group = group_a if side == "a" else group_b
                    if _group_takes(group, row["dictated"]):
                        entry[side].append(pair)
                    else:
                        left_out[side] += 1
        return out, left_out

    def files_with_text_codings_by(self, sides: Sequence[Tuple[str, str]],
                                   file_ids: List[int]) -> List[set]:
        """Which of these files each side has any text coding in, of any
        code, from the BASE table (the coders are named, as in
        comparison_spans). compare_coders uses it to name the files where
        only one of the two coded anything: there, every character counts
        as a "no" for the other, who may never have coded the file.

        Each side is (coder, group), the group read as comparison_spans
        reads it (v0.15.5); one set per side, in their order. With every
        group "all" the statement is the one before 0.15.5."""
        out: List[set] = [set() for _ in sides]
        if not sides or not file_ids:
            return out
        coders = [owner for owner, _ in sides]
        omarks = ",".join("?" for _ in coders)
        split = any(group != "all" for _, group in sides)
        marked, marked_params = dictated_sql("ct") if split else ("", [])
        for start in range(0, len(file_ids), 500):
            chunk = file_ids[start:start + 500]
            fmarks = ",".join("?" for _ in chunk)
            if split:
                statement = (
                    f"SELECT DISTINCT ct.owner, ct.fid, {marked} AS dictated "
                    f"FROM code_text AS ct WHERE ct.fid IN ({fmarks}) "
                    f"AND ct.owner IN ({omarks})")
            else:
                statement = (
                    f"SELECT DISTINCT owner, fid FROM code_text "
                    f"WHERE fid IN ({fmarks}) AND owner IN ({omarks})")
            try:
                rows = self.conn.execute(
                    statement,
                    tuple(marked_params) + tuple(chunk) + tuple(coders)
                ).fetchall()
            except sqlite3.Error as e:
                _raise_query_error(e, "files_with_text_codings_by",
                                   "Failed to read which files are coded")
            for row in rows:
                for index, (owner, group) in enumerate(sides):
                    if row["owner"] == owner and (
                            group == "all"
                            or _group_takes(group, row["dictated"])):
                        out[index].add(int(row["fid"]))
        return out

    def coders_with_text_codings_including_hidden(self) -> List[str]:
        """Every owner with at least one text coding, sorted, HIDDEN
        CODERS INCLUDED.

        It reads the base table on purpose: compare_coders has to be
        able to confirm that a coder named under allow_hidden_coder=true
        exists at all, and the eligible-coder listing has to be able to
        say how many coders it is not naming. Both of those need the
        full set.

        The name carries the warning because nothing else can: this is
        the one read left in the package that hands a hidden coder's
        NAME to the layer above, and every caller must filter it with
        `coder_is_hidden` before anything reaches the conversation. It
        used to be called `coders_with_text_codings`, which read as
        though it were safe (fix round 4, the class audit).
        """
        try:
            rows = self.conn.execute(
                "SELECT DISTINCT owner FROM code_text "
                "WHERE owner IS NOT NULL AND owner != '' "
                "ORDER BY owner").fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "coders_with_text_codings_including_hidden",
                               "Failed to read the project's coders")
        return [r["owner"] for r in rows]

    # ------------------------------------------------------------------
    # The checks a read makes before it answers (fix round 3): each tests
    # the exact id, name or owner in SQL, reading no other row, and the
    # whole lists below are read only to write a refusal's listing or
    # near miss, their text as blobs decoded with replacement. So a
    # damaged row the read never answers with cannot fail it (the QA and
    # Security re-verifications' damaged-row-prereads).
    # ------------------------------------------------------------------

    def _coding_tables(self) -> List[str]:
        tables = {r[0] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        return [t for t in ("code_text", "code_image", "code_av")
                if t in tables]

    def coder_has_codings(self, coder: str) -> bool:
        """Whether `coder` owns a text, region or audio/video coding,
        tested in SQL on that owner alone, hidden coders included."""
        try:
            return any(self.conn.execute(
                f"SELECT 1 FROM {table} WHERE owner = ? LIMIT 1",
                (coder,)).fetchone() is not None
                for table in self._coding_tables())
        except sqlite3.Error as e:
            _raise_query_error(e, "coder_has_codings",
                               "Failed to read the project's coders")

    def case_exists(self, case_id: int) -> bool:
        """Whether a case with this id exists, reading no other row."""
        try:
            return self.conn.execute(
                "SELECT 1 FROM cases WHERE caseid = ?",
                (case_id,)).fetchone() is not None
        except sqlite3.Error as e:
            _raise_query_error(e, "case_exists", "Failed to read the cases")

    def code_ids_and_names(self) -> List[Dict[str, Any]]:
        """Every code's id and name, the name read as a blob and decoded
        with replacement: what a code-name lookup compares, and nothing
        else (no memo, no category, no hierarchy)."""
        try:
            return [{"id": r[0], "name": self._decoded(r[1]) or ""}
                    for r in self.conn.execute(
                        "SELECT cid, CAST(name AS BLOB) FROM code_name "
                        "ORDER BY cid")]
        except sqlite3.Error as e:
            _raise_query_error(e, "code_ids_and_names",
                               "Failed to read the codes")

    def attribute_type_domains(self, name: str) -> List[str]:
        """The domains ('case', 'file', 'journal') of the attribute type
        with exactly this name, reading no other row."""
        try:
            return [self._decoded(r[0]) for r in self.conn.execute(
                "SELECT CAST(caseOrFile AS BLOB) FROM attribute_type "
                "WHERE name = ?", (name,))]
        except sqlite3.Error as e:
            _raise_query_error(e, "attribute_type_domains",
                               "Failed to retrieve attribute types")

    def attribute_type_names(self) -> List[Dict[str, Any]]:
        """Every attribute type's name and domain, as blobs decoded with
        replacement, for a refusal's listing and near miss."""
        try:
            return [{"name": self._decoded(r[0]) or "",
                     "applies_to": self._decoded(r[1])}
                    for r in self.conn.execute(
                        "SELECT CAST(name AS BLOB), CAST(caseOrFile AS BLOB) "
                        "FROM attribute_type ORDER BY name")]
        except sqlite3.Error as e:
            _raise_query_error(e, "attribute_type_names",
                               "Failed to retrieve attribute types")

    def coders_with_codings_including_hidden(self) -> List[str]:
        """Every owner of a text, region or audio/video coding, sorted,
        HIDDEN CODERS INCLUDED.

        What a read's `coder` argument is checked against (v0.14, claims
        audit item 12): a name with no coding anywhere in the project is
        refused, where it used to answer zero as though that coder had
        coded nothing. It reads the base tables, as an explicit coder
        filter does, and carries the same warning as
        `coders_with_text_codings_including_hidden`: a caller must filter
        it with `coder_is_hidden` before any name reaches the
        conversation.
        """
        names = set()
        try:
            # Owners as blobs decoded with replacement (fix round 3): this
            # list is read only for a refusal's listing, and a damaged
            # owner must not fail the read it refuses for
            for table in self._coding_tables():
                names.update(self._decoded(r[0]) for r in self.conn.execute(
                    f"SELECT DISTINCT CAST(owner AS BLOB) FROM {table} "
                    f"WHERE owner IS NOT NULL AND owner != ''"))
        except sqlite3.Error as e:
            _raise_query_error(e, "coders_with_codings_including_hidden",
                               "Failed to read the project's coders")
        return sorted(names)

    def get_coding_frequencies(self, coder: Optional[str] = None,
                               honor_visibility: bool = True,
                               ai_names: Sequence[str] = ()
                               ) -> Dict[str, Any]:
        """Get frequency counts for all codes.

        Args:
            coder: Explicit coder filter; counts the BASE table rows of
                   this owner only (P1-3 override)
            honor_visibility: Count through code_text_visible when the
                   project has the coder-visibility capability
                   (default True;
                   exports pass False for parity)
            ai_names: The project's AI coder names (v0.15.5). Given, each
                   code's count is split, in the same statement and over
                   the same rows, into ai_assisted and dictated
                   (ai_split_sql), with their totals; not given, the
                   answer is as before

        Returns:
            Dictionary with code frequencies
        """
        coder = self._validate_coder(coder)
        source = self.code_text_source(honor_visibility and coder is None)
        owner_sql = " AND ct.owner = ?" if coder is not None else ""
        split_sql, split_params = ai_split_sql(ai_names, "s.id")
        # The split's parameters first: its columns come before the join
        params = (*split_params, *((coder,) if coder is not None else ()))
        # COUNT(s.id): orphaned codings (fid pointing at a deleted source)
        # are excluded, consistent with get_coded_text_segments — previously
        # counting and listing tools disagreed on the same code (QA F8)
        cursor = self.conn.execute(f"""
            SELECT
                c.cid,
                c.name,
                c.color,
                cat.name as category,
                COUNT(s.id) as text_count{split_sql}
            FROM code_name c
            LEFT JOIN code_cat cat ON c.catid = cat.catid
            LEFT JOIN {source} ct ON c.cid = ct.cid{owner_sql}
            LEFT JOIN source s ON ct.fid = s.id
            GROUP BY c.cid, c.name, c.color, cat.name
            ORDER BY text_count DESC, c.name
        """, params)

        caps = getattr(self, "capabilities", None)
        has_supercid = caps is not None and caps.has_supercid
        maps = self._hierarchy_maps() if has_supercid else None

        frequencies = []
        for row in cursor.fetchall():
            entry = {
                "code_id": row["cid"],
                "code_name": row["name"],
                "code_color": row["color"],
                "category": row["category"],
                "frequency": row["text_count"]
            }
            if split_sql:
                entry["ai_assisted"] = row["ai_assisted"]
                entry["dictated"] = row["dictated"]
            if has_supercid:
                # S6: attribute each code to its TOP ANCESTOR code's
                # category, as master's frequencies report does
                # (reports.py:287-313); counts stay per-cid
                _catid, cat_name = self.effective_category(row["cid"], maps)
                entry["category"] = cat_name
            frequencies.append(entry)

        total = sum(f["frequency"] for f in frequencies)

        result: Dict[str, Any] = {"total_coded_segments": total}
        if split_sql:
            result["total_ai_assisted"] = sum(
                f["ai_assisted"] for f in frequencies)
            result["total_dictated"] = sum(f["dictated"] for f in frequencies)
        result["codes"] = frequencies
        return result

    # The twelve places a note lives, in the order search_memos reads
    # them (v0.14, claims audit item 14: it read code notes, file notes
    # and annotations only, three of these twelve). Each entry is the
    # result's `type`, the table or visibility view, and the SELECT's
    # columns and joins; `memo` is the note column. The coding and
    # annotation rows go through QualCoder's visibility views where the
    # project declares them, as annotations already did, so a hidden
    # coder's note is not returned. They are the twelve note fields the
    # pseudonymisation preview counts.
    #
    # A region coding's row gives its id as `region_coding_id`, an
    # audio/video coding's as `av_coding_id`, and `id` null, as the project
    # memo's and the attribute types' rows already have (v0.15.4):
    # delete_coding and set_memo's 'coding' target take a text coding's
    # number, and under `id` such a row's number named another coding, a
    # text one, which they then removed or changed. No tool takes the two
    # keys.
    _MEMO_SECTIONS = (
        ("project", None,
         "SELECT NULL AS id, 'Project memo' AS name, "
         "CAST(memo AS BLOB) AS memo, NULL AS owner, "
         "CAST(date AS BLOB) AS date FROM project WHERE {match}"),
        ("code", None,
         "SELECT cid AS id, CAST(name AS BLOB) AS name, "
         "CAST(memo AS BLOB) AS memo, CAST(owner AS BLOB) AS owner, "
         "CAST(date AS BLOB) AS date FROM code_name "
         "WHERE {match} ORDER BY cid"),
        ("category", None,
         "SELECT catid AS id, CAST(name AS BLOB) AS name, "
         "CAST(memo AS BLOB) AS memo, CAST(owner AS BLOB) AS owner, "
         "CAST(date AS BLOB) AS date FROM code_cat "
         "WHERE {match} ORDER BY catid"),
        ("file", None,
         "SELECT id, CAST(name AS BLOB) AS name, "
         "CAST(memo AS BLOB) AS memo, CAST(owner AS BLOB) AS owner, "
         "CAST(date AS BLOB) AS date FROM source "
         "WHERE {match} ORDER BY id"),
        ("case", None,
         "SELECT caseid AS id, CAST(name AS BLOB) AS name, "
         "CAST(memo AS BLOB) AS memo, CAST(owner AS BLOB) AS owner, "
         "CAST(date AS BLOB) AS date FROM cases "
         "WHERE {match} ORDER BY caseid"),
        ("attribute_type", None,
         "SELECT NULL AS id, CAST(name AS BLOB) AS name, "
         "CAST(memo AS BLOB) AS memo, CAST(owner AS BLOB) AS owner, "
         "CAST(date AS BLOB) AS date, "
         "CAST(caseOrFile AS BLOB) AS applies_to FROM attribute_type "
         "WHERE {match} ORDER BY name"),
        ("coding", ("code_text", "code_text_visible"),
         "SELECT t.ctid AS id, CAST(c.name AS BLOB) AS name, "
         "CAST(t.memo AS BLOB) AS memo, CAST(t.owner AS BLOB) AS owner, "
         "CAST(t.date AS BLOB) AS date, t.fid AS file_id, "
         "CAST(s.name AS BLOB) AS file_name, t.pos0 AS position_start, "
         "t.pos1 AS position_end FROM {source} t "
         "LEFT JOIN code_name c ON t.cid = c.cid "
         "LEFT JOIN source s ON t.fid = s.id "
         "WHERE {match} ORDER BY t.ctid"),
        ("region_coding", ("code_image", "code_image_visible"),
         "SELECT NULL AS id, t.imid AS region_coding_id, "
         "CAST(c.name AS BLOB) AS name, "
         "CAST(t.memo AS BLOB) AS memo, CAST(t.owner AS BLOB) AS owner, "
         "CAST(t.date AS BLOB) AS date, t.id AS file_id, "
         "CAST(s.name AS BLOB) AS file_name FROM {source} t "
         "LEFT JOIN code_name c ON t.cid = c.cid "
         "LEFT JOIN source s ON t.id = s.id "
         "WHERE {match} ORDER BY t.imid"),
        ("av_coding", ("code_av", "code_av_visible"),
         "SELECT NULL AS id, t.avid AS av_coding_id, "
         "CAST(c.name AS BLOB) AS name, "
         "CAST(t.memo AS BLOB) AS memo, CAST(t.owner AS BLOB) AS owner, "
         "CAST(t.date AS BLOB) AS date, t.id AS file_id, "
         "CAST(s.name AS BLOB) AS file_name FROM {source} t "
         "LEFT JOIN code_name c ON t.cid = c.cid "
         "LEFT JOIN source s ON t.id = s.id "
         "WHERE {match} ORDER BY t.avid"),
        ("case_link", None,
         "SELECT t.id AS id, CAST(cs.name AS BLOB) AS name, "
         "CAST(t.memo AS BLOB) AS memo, CAST(t.owner AS BLOB) AS owner, "
         "CAST(t.date AS BLOB) AS date, t.fid AS file_id, "
         "CAST(s.name AS BLOB) AS file_name, t.pos0 AS position_start, "
         "t.pos1 AS position_end FROM case_text t "
         "LEFT JOIN cases cs ON t.caseid = cs.caseid "
         "LEFT JOIN source s ON t.fid = s.id "
         "WHERE {match} ORDER BY t.id"),
        ("annotation", ("annotation", "annotation_visible"),
         "SELECT a.anid AS id, CAST(s.name AS BLOB) AS name, "
         "CAST(a.memo AS BLOB) AS memo, CAST(a.owner AS BLOB) AS owner, "
         "CAST(a.date AS BLOB) AS date, a.fid AS file_id, "
         "a.pos0 AS position_start, a.pos1 AS position_end "
         "FROM {source} a JOIN source s ON a.fid = s.id "
         "WHERE {match} ORDER BY a.anid"),
        ("journal", None,
         "SELECT jid AS id, CAST(name AS BLOB) AS name, "
         "CAST(jentry AS BLOB) AS memo, CAST(owner AS BLOB) AS owner, "
         "CAST(date AS BLOB) AS date FROM journal "
         "WHERE {match} ORDER BY jid"),
    )

    def search_memos(self, query: str, limit: int = DEFAULT_LIMIT) -> List[Dict[str, Any]]:
        """Search every memo and note in the project (the twelve memo
        columns; the text on QualCoder's saved graphs is not read).

        Args:
            query: Text to search for (letter case ignored by Unicode's
                   default case folding, `fold_text`; % and _ are
                   literal)
            limit: Maximum results, 1 to 5000; a larger one is refused

        Returns:
            List of matching notes, each with its `type` (one of the
            twelve in `_MEMO_SECTIONS`), id, name, public memo text,
            owner and date, and where it sits when it belongs to a
            coding, a case link or an annotation (file, positions). A
            region coding's id is under `region_coding_id` and an
            audio/video coding's under `av_coding_id`, their `id` null:
            no tool takes either key

        Raises:
            TypeError: If parameters are wrong type
            ValueError: If parameters are invalid
            RuntimeError: If database operation fails
        """
        query = validate_string(query, "query")
        # A limit above MAX_LIMIT is refused, as 0 is, rather than cut
        # (v0.15.4, the claims audit's point 27): cut without a word, it
        # broke the promise that fewer results than limit means nothing
        # was left out. validate_limit, which cuts, serves other reads.
        if isinstance(limit, int) and not isinstance(limit, bool) \
                and limit > MAX_LIMIT:
            raise ValueError(
                f"Limit must be at most {MAX_LIMIT}, got {limit}")
        limit = validate_limit(limit)
        folded = fold_text(query)   # once, not per row (fix round 1)

        # The owner of a note whose coder is hidden in QualCoder is
        # reported as "(hidden coder)", as the cascade previews report a
        # code's owner (fix round 1, the security gate's E3-S3). The
        # views leave out a hidden coder's coding notes and annotations;
        # the other ten kinds have no view in QualCoder, and a case link
        # note's owner reached no read before this search. One
        # visibility read for the call; when it cannot be read every
        # owner is masked (fail closed, as _mask_hidden_owner does).
        try:
            visibility = self.coder_visibility_map()
            mask_all = False
        except CoderVisibilityUnreadable:
            visibility, mask_all = None, True

        def owner_shown(owner):
            if owner is None:
                return None
            if mask_all or (visibility is not None
                            and coder_is_hidden(visibility, owner)):
                return "(hidden coder)"
            return owner

        results: List[Dict[str, Any]] = []

        # Memo privacy ('#####'): match against the PUBLIC part only and
        # return the public part only. The SQL filter over the full column
        # (the same fold, `qc_text_contains`) is a SUPERSET filter, since
        # the public part is a prefix of the column, and carries NO LIMIT:
        # the cap is enforced in Python only after the public-part check,
        # so a row whose match lives only in the private suffix never
        # consumes result budget. result_count therefore depends on public
        # content alone (and result_count < limit means the search was
        # exhaustive, as on the pre-privacy code), which is what keeps
        # the search from being a count oracle on private content
        # (QA round 1, F1). A journal entry follows the same convention.
        try:
            tables = {r[0] for r in self.conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type IN ('table', 'view')")}
            for kind, visible, sql in self._MEMO_SECTIONS:
                if len(results) >= limit:
                    break
                if visible is not None:
                    if visible[0] not in tables:
                        continue
                    # QualCoder's visibility view where the project
                    # declares it; raises rather than falling back
                    source = self._visible_source(*visible)
                else:
                    source = None
                    table = sql.split(" FROM ", 1)[1].split()[0]
                    if table not in tables:
                        continue
                column = "memo" if kind != "journal" else "jentry"
                prefix = {"coding": "t.", "region_coding": "t.",
                          "av_coding": "t.", "case_link": "t.",
                          "annotation": "a."}.get(kind, "")
                match = (f"qc_text_contains(CAST({prefix}{column} AS "
                         f"BLOB), ?)")
                cursor = self.conn.execute(
                    sql.format(source=source, match=match), (folded,))
                for row in cursor:
                    # Every text column arrives as a blob and is decoded
                    # with replacement (fix round 2), so a damaged note
                    # that matches is returned rather than failing the
                    # search; the private part is dropped before the
                    # check, as before, so a word only there, damaged or
                    # not, answers exactly as a word found nowhere
                    public = extract_ai_memo(self._decoded(row["memo"]) or "")
                    if not folded_contains(public, folded):
                        continue
                    item = {"type": kind}
                    item.update({k: self._decoded(row[k])
                                 for k in row.keys()})
                    item["memo"] = public
                    item["owner"] = owner_shown(item.get("owner"))
                    results.append(item)
                    if len(results) >= limit:
                        break
            return results
        except sqlite3.Error as e:
            _raise_query_error(e, "search_memos", "Failed to search memos")

    def search_files(
        self,
        pattern: str,
        search_filename: bool = True,
        search_content: bool = False,
        case_sensitive: bool = False,
        limit: int = DEFAULT_LIMIT,
        context_chars: int = 100,
        max_matches_per_file: int = 5,
        exclude_mask: Optional[Dict[int, Any]] = None,
        after: Optional[Sequence[Any]] = None,
    ) -> Dict[str, Any]:
        """Search for files by name and content (file memos: search_memos,
        since 0.15.1).

        This is a comprehensive search method that can search in different parts
        of the file data and aggregates results showing where matches were found.

        Args:
            pattern: Text to search for
            search_filename: Search in file names (default: True)
            search_content: Search in file content/fulltext (default: False)
            case_sensitive: Case-sensitive matching (default: False)
            limit: Maximum number of files to return (default: DEFAULT_LIMIT)
            context_chars: Characters of context around content matches (default: 100)
            max_matches_per_file: Content matches kept per file (1 to 50,
                default 5). Matches are tested in text order and only the
                ones that survive the novelty filter count towards it.
            exclude_mask: Merged spans per file from excluded_span_mask; a
                content match overlapping one is not a match (D4 3.1)
            after: Keyset position from a cursor: skip files up to and
                including this (name, id) pair

        Returns:
            Dictionary containing:
            - search_parameters: Dict of search settings used
            - performance_info: Dict with search performance details
            - total_files_searched: Number of files examined
            - total_matches: Number of files with matches
            - results: List of matching files with detailed match information
        """
        limit = validate_limit(limit)

        if not pattern:
            return {
                "search_parameters": {},
                "total_matches": 0,
                "results": []
            }

        try:
            # Get all files. COALESCE plus the id makes the scan order
            # total, which is what the keyset cursor resumes against; a
            # NULL name sorts first, as it did before (D4 3.2.6).
            file_where = ""
            file_params: tuple = ()
            if after is not None:
                file_where = (" WHERE " + self._keyset_predicate(
                    ("COALESCE(name,'')", "id")))
                file_params = self._keyset_params(
                    ("COALESCE(name,'')", "id"), after)
            # A file's text is read only for a content search (v0.15.4,
            # the claims audit's point 51): a search of the names alone
            # read every file's text, though only `name` is searched
            text_column = ("fulltext" if search_content
                           else "NULL AS fulltext")
            cursor = self.conn.execute(f"""
                SELECT
                    id,
                    name,
                    {text_column},
                    mediapath,
                    owner,
                    date
                FROM source{file_where}
                ORDER BY COALESCE(name,''), id
            """, file_params)

            all_files = cursor.fetchall()
            results = []
            files_searched = 0
            files_skipped_no_text = 0
            # PDFs with no usable text: not content-searched, and named,
            # so a search that finds nothing there is not a false "not
            # found" (v0.14)
            unusable_pdfs: List[Dict[str, Any]] = []
            total_excluded = 0
            files_all_excluded = 0
            last_key = None

            search_pattern = pattern if case_sensitive else pattern.lower()
            # Content matches are found on the ORIGINAL text, so their
            # offsets are true by construction. Searching a lower-cased
            # copy and using the index as a position is wrong: str.lower()
            # is not length preserving (U+0130, the Turkish dotted capital
            # I, lowercases to two code points), so every occurrence
            # before a match shifted that match, the novelty mask was
            # tested against the wrong span and the absolute anchors
            # pointed at the wrong characters (QA round 1, F5). This is
            # also what upstream's own regex search does, which
            # strengthens the parity claim rather than weakening it.
            content_regex = re.compile(
                re.escape(pattern), 0 if case_sensitive else re.IGNORECASE)

            for row in all_files:
                files_searched += 1
                matched_in = {
                    "filename": False,
                    "content": False
                }
                matches = []
                match_count = 0

                # Search filename (a NULL name must not abort the search;
                # QA F5: one unnamed row previously killed every query)
                raw_name = row["name"] or ""
                if search_filename:
                    file_name = raw_name if case_sensitive else raw_name.lower()
                    if search_pattern in file_name:
                        matched_in["filename"] = True
                        matches.append({
                            "location": "filename",
                            "preview": raw_name
                        })
                        match_count += 1

                # Search content of ANY source that has text — this includes
                # imported documents and PDFs (mediapath '/docs/...'), which
                # were previously skipped silently, producing false negatives
                # (QA F10). Sources without text (image/audio/video) are
                # counted so the caller can see what was not searched.
                content_found = 0
                content_excluded = 0
                content_shown = 0
                if search_content:
                    file_text = row["fulltext"] or ""
                    problem = (pdf_text_problem(row["fulltext"])
                               if _detect_file_type(row["mediapath"])
                               == "pdf" else None)
                    if problem is not None:
                        unusable_pdfs.append({
                            "file_id": row["id"], "file_name": raw_name,
                            "reason": problem})
                        file_text = ""
                    elif not file_text:
                        files_skipped_no_text += 1
                    mask_entry = (exclude_mask or {}).get(row["id"])

                    # Find content matches. Every occurrence is counted
                    # (content_matches_found), the novelty filter is
                    # applied BEFORE the per-file cap (D4 3.1.5) so the
                    # cap is spent on novel matches, and the scan stops
                    # once the cap is full unless there is still counting
                    # to do for the filter's disclosure.
                    start_pos = 0

                    while True:
                        found = content_regex.search(file_text, start_pos)
                        if found is None:
                            break
                        pos = found.start()
                        # Both ends from the match, never from
                        # len(pattern): under IGNORECASE a match can be a
                        # different length from the pattern it matched.
                        match_end = found.end()
                        content_found += 1
                        if mask_entry is not None and self.span_is_excluded(
                                mask_entry, pos, match_end):
                            content_excluded += 1
                            start_pos = pos + 1
                            continue
                        if content_shown >= max_matches_per_file:
                            start_pos = pos + 1
                            continue

                        matched_in["content"] = True

                        # Extract context
                        context_start = max(0, pos - context_chars)
                        context_end = min(len(file_text), match_end + context_chars)
                        preview = file_text[context_start:context_end]

                        if context_start > 0:
                            preview = "..." + preview
                        if context_end < len(file_text):
                            preview = preview + "..."

                        matches.append({
                            "location": "content",
                            "position": pos,
                            # Absolute anchors, so a hit can become a
                            # coding without guesswork (D4 3.4).
                            # preview_start is the position of the first
                            # character AFTER any leading ellipsis.
                            "match_start": pos,
                            "match_end": match_end,
                            "match_text": file_text[pos:match_end],
                            "preview_start": context_start,
                            "preview": preview
                        })

                        content_shown += 1
                        match_count += 1
                        start_pos = pos + 1

                    total_excluded += content_excluded
                    if content_found and content_shown == 0 and \
                            content_excluded == content_found and \
                            not matched_in["filename"]:
                        # Nothing novel in this file: not a result, but
                        # counted: "every match already coded" is an
                        # answer. A file listed for its name is not
                        # counted as well (v0.15.4, the claims audit's
                        # point 49): its entry gives its content counts
                        files_all_excluded += 1

                # If any matches, add to results
                if any(matched_in.values()):
                    file_type = _detect_file_type(row["mediapath"])

                    entry = {
                        "file_id": row["id"],
                        "file_name": row["name"],
                        "file_type": file_type,
                        "matched_in": matched_in,
                        "match_count": match_count,
                        "matches": matches
                    }
                    if search_content:
                        entry["content_matches_found"] = content_found
                        entry["content_matches_excluded"] = content_excluded
                        entry["content_matches_shown"] = content_shown
                    results.append(entry)
                    last_key = [raw_name, int(row["id"])]

                if len(results) >= limit:
                    break

            # Performance info
            performance_info = {
                "files_examined": files_searched,
                "searched_content": search_content
            }

            if search_content:
                performance_info["note"] = "Content search can be slow for many files"
                performance_info["files_skipped_no_text"] = files_skipped_no_text
                if files_skipped_no_text:
                    performance_info["skip_note"] = (
                        f"{files_skipped_no_text} source(s) without text content "
                        f"(e.g. image/audio/video) were not content-searched"
                    )
                performance_info["files_skipped_unusable_pdf"] = \
                    len(unusable_pdfs)
                if unusable_pdfs:
                    performance_info["unusable_pdfs_not_searched"] = \
                        unusable_pdfs
                    # The clause on a PDF stored as the file itself, which
                    # names QualCoder, only when a listed file has that
                    # reason: the reason is the sign
                    stored_as_text = ""
                    if any(u.get("reason") == PDF_STORED_AS_TEXT
                           for u in unusable_pdfs):
                        stored_as_text = (
                            f"; {PDF_STORED_AS_TEXT} is a PDF that QualCoder "
                            f"3.8.2 stored as the file itself, recognised by "
                            f"a heuristic; QualCoder 4.0's 'Restructure' in "
                            f"its PDF view can repair it")
                    performance_info["unusable_pdf_note"] = (
                        f"{len(unusable_pdfs)} PDF source(s) were not "
                        f"content-searched, so finding nothing in them "
                        f"means nothing: {PDF_NO_TEXT_LAYER} is a PDF with "
                        f"no text layer (OCR it outside Exegete and "
                        f"import the result){stored_as_text}. "
                        f"A search of any PDF covers its text layer only.")

            logger.info(f"File search found {len(results)} matches (searched {files_searched} files)")

            return {
                "search_parameters": {
                    "pattern": pattern,
                    "searched_filename": search_filename,
                    "searched_content": search_content,
                    "case_sensitive": case_sensitive
                },
                "performance_info": performance_info,
                "total_files_searched": files_searched,
                "total_matches": len(results),
                "results": results,
                # Paging bookkeeping for the server layer, stripped from
                # the tool result: whether the scan ran out of files, the
                # key of the last file returned, and the filter's totals.
                "_scan": {
                    "exhausted": len(results) < limit,
                    "last_key": last_key,
                    "files_examined": files_searched,
                    "content_matches_excluded": total_excluded,
                    "files_with_all_matches_excluded": files_all_excluded,
                },
            }

        except sqlite3.Error as e:
            _raise_query_error(e, "search_files", "Failed to search files")

    def count_media_codings(self) -> Dict[str, int]:
        """Count the project's audio/video and image codings.

        REFI export covers text codings only; the export tool uses these
        counts to disclose what a mixed project loses (track6 finding).
        """
        try:
            av = self.conn.execute(
                "SELECT COUNT(*) FROM code_av").fetchone()[0]
            image = self.conn.execute(
                "SELECT COUNT(*) FROM code_image").fetchone()[0]
            return {"av": av, "image": image}
        except sqlite3.Error as e:
            _raise_query_error(e, "count_media_codings",
                               "Failed to count media codings")

    def get_journal_entries(self) -> List[Dict[str, Any]]:
        """Get all journal entries.

        Returns:
            List of journal entries
        """
        cursor = self.conn.execute("""
            SELECT
                jid,
                name,
                jentry,
                date,
                owner
            FROM journal
            ORDER BY date DESC
        """)

        entries = []
        for row in cursor.fetchall():
            entries.append({
                "id": row["jid"],
                "name": row["name"],
                "content": row["jentry"],
                "date": row["date"],
                "owner": row["owner"]
            })
        return entries

    # ============================================================================
    # ATTRIBUTES - Demographics and metadata
    # ============================================================================

    def list_attribute_types(self) -> List[Dict[str, Any]]:
        """Get all attribute type definitions.

        Returns:
            List of attribute types with their properties
        """
        try:
            cursor = self.conn.execute("""
                SELECT
                    name,
                    date,
                    owner,
                    memo,
                    caseOrFile,
                    valuetype
                FROM attribute_type
                ORDER BY name
            """)

            attributes = []
            for row in cursor.fetchall():
                attributes.append({
                    "name": row["name"],
                    "date": row["date"],
                    "owner": row["owner"],
                    "memo": row["memo"] or "",
                    # Real domain set is 'case' | 'file' | 'journal' — there
                    # is no 'both' anywhere in QualCoder (cases-attributes.md
                    # §1; the old comment here claiming 'both' was wrong)
                    "applies_to": row["caseOrFile"],
                    "value_type": row["valuetype"]  # 'character' or 'numeric'
                })
            return attributes
        except sqlite3.Error as e:
            _raise_query_error(e, "list_attribute_types", "Failed to retrieve attribute types")

    def list_attribute_values(self) -> List[Dict[str, Any]]:
        """Every attribute value, of cases, files and journal entries
        alike, as stored (the REFI-QDA export's read, v0.15.3).

        Raises:
            RuntimeError: a read that failed (the busy text when the
            database is busy)
        """
        try:
            rows = self.conn.execute(
                "SELECT name, attr_type, id, value FROM attribute "
                "ORDER BY attr_type, id, name").fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "list_attribute_values",
                               "Failed to retrieve the attribute values")
        return [{"name": row["name"], "attr_type": row["attr_type"],
                 "id": row["id"], "value": row["value"]} for row in rows]

    def get_file_attributes(self, file_id: int) -> List[Dict[str, Any]]:
        """Get all attributes for a specific file (`_entity_attributes`).

        Args:
            file_id: The file ID

        Returns:
            List of attributes with names and values
        """
        file_id = validate_id(file_id, "file_id")
        return self._entity_attributes("file", file_id, "get_file_attributes",
                                       "Failed to retrieve file attributes")

    def get_case_attributes(self, case_id: int) -> List[Dict[str, Any]]:
        """Get all attributes for a specific case (`_entity_attributes`).

        Args:
            case_id: The case ID

        Returns:
            List of attributes with names and values
        """
        case_id = validate_id(case_id, "case_id")
        return self._entity_attributes("case", case_id, "get_case_attributes",
                                       "Failed to retrieve case attributes")

    def _entity_attributes(self, kind: str, entity_id: int, operation: str,
                           failure: str) -> List[Dict[str, Any]]:
        """The attributes of one case or file (`kind`), by name: each row
        stored for it, and each attribute type of that kind it has no row
        for, with the value "" and no attribute_id, date or owner.

        A missing row reads as unset (v0.15.4, the claims audit's point
        34), as QualCoder reads it: QualCoder 4.0 writes a row holding ""
        for every case or file when an attribute is created
        (attributes.py 135-148), fills in a missing one when its Cases or
        Files screen opens (cases.py 229-250, manage_files.py 1802-1823),
        and its coding report reads one as "" (report_codes.py 976-994).
        Such a row is missing in a project written by a program that does
        not do the same. A value stored as null reads as "" too, its row
        keeping its attribute_id. query_by_attribute reads both the same
        way.
        """
        try:
            cursor = self.conn.execute("""
                SELECT
                    a.attrid,
                    a.name,
                    ifnull(a.value, '') AS value,
                    a.date,
                    a.owner,
                    at.valuetype,
                    at.memo
                FROM attribute a
                JOIN attribute_type at ON a.name = at.name
                WHERE a.attr_type = ? AND a.id = ?
                UNION ALL
                SELECT NULL, at.name, '', NULL, NULL, at.valuetype, at.memo
                FROM attribute_type at
                WHERE at.caseOrFile = ? AND NOT EXISTS (
                    SELECT 1 FROM attribute a
                    WHERE a.attr_type = ? AND a.id = ? AND a.name = at.name)
                ORDER BY 2
            """, (kind, entity_id, kind, kind, entity_id))

            attributes = []
            for row in cursor.fetchall():
                attributes.append({
                    "attribute_id": row["attrid"],
                    "name": row["name"],
                    "value": row["value"],
                    "value_type": row["valuetype"],
                    "memo": row["memo"] or "",
                    "date": row["date"],
                    "owner": row["owner"]
                })
            return attributes
        except sqlite3.Error as e:
            _raise_query_error(e, operation, failure)

    # Operator -> SQL condition over the attribute value, for the two
    # operators still filtered in SQL. The SQL text is selected from this
    # FIXED mapping (never user input); values are bound as parameters.
    # The numeric operators are compared in Python (v0.14, claims audit
    # item 11): a bare CAST(value AS REAL) read every text that does not
    # start with a number as 0.0 and "34 years" as 34.0, so "under 18"
    # found "unknown" and "n/a" on a character attribute. A value that
    # is not there, its row missing or its value null, reads as ""
    # (v0.15.4, the claims audit's point 34; `_entity_attributes`).
    _ATTRIBUTE_OPERATORS = {
        "equals": "ifnull(a.value, '') = ?",
        "contains": "qc_text_contains(CAST(ifnull(a.value, '') AS BLOB), ?)",
        "gt": None,
        "gte": None,
        "lt": None,
        "lte": None,
    }
    _NUMERIC_TESTS = {
        "gt": lambda v, probe: v > probe,
        "gte": lambda v, probe: v >= probe,
        "lt": lambda v, probe: v < probe,
        "lte": lambda v, probe: v <= probe,
        "equals": lambda v, probe: v == probe,
    }

    def query_by_attribute(self, attr_name: str, attr_value: str,
                           attr_type: str = "case",
                           operator: str = "equals") -> List[Dict[str, Any]]:
        """The matching cases or files (see `attribute_query`)."""
        return self.attribute_query(attr_name, attr_value, attr_type,
                                    operator)["results"]

    def attribute_query(self, attr_name: str, attr_value: str,
                        attr_type: str = "case",
                        operator: str = "equals") -> Dict[str, Any]:
        """Query cases or files by attribute value, and say what was left out.

        Args:
            attr_name: The attribute name to filter by
            attr_value: The attribute value to match (a finite number for
                        the gt/gte/lt/lte operators)
            attr_type: 'case' or 'file'
            operator: 'equals' (exact match, default; compares numerically
                      for numeric attributes so '5' finds '5.0'; '' finds
                      unset attributes), 'contains' (case-insensitive
                      substring), or 'gt'/'gte'/'lt'/'lte' (numeric
                      comparison of the values that are finite numbers)

        A case or file with no row for an attribute of attr_type's kind,
        or a row whose value is null, reads as '', unset, as QualCoder
        reads a missing row (`_entity_attributes`; v0.15.4, the claims
        audit's point 34): '' finds it, and a numeric comparison counts
        it as unset. Before, the query joined the rows that exist, so ''
        missed it and the count left it out.

        Returns:
            {"results": [...], "value_type": ..., and for a numeric
            comparison "numeric": {"compared", "not_numbers", "unset"}}.
            A numeric comparison compares only values that are finite
            numbers (`finite_number`), on a character attribute too, and
            counts the others: "not_numbers" (such as "unknown", "n/a",
            "34 years") and "unset" (''). QualCoder's attribute report
            casts a numeric attribute in SQL, where a value reads as the
            number it begins with ("34 years" as 34) or as 0 when it
            begins with none ("unknown"), and compares a character
            attribute as text (report_attributes.py:357-358, :401-402 at
            9bddf17); this is a named departure in the researcher's
            favour.
        """
        if not isinstance(attr_name, str) or not isinstance(attr_value, str):
            raise TypeError("attr_name and attr_value must be strings")

        if attr_type not in ['case', 'file']:
            raise ValueError("attr_type must be 'case' or 'file'")

        if operator not in self._ATTRIBUTE_OPERATORS:
            raise ValueError(
                f"operator must be one of: "
                f"{', '.join(sorted(self._ATTRIBUTE_OPERATORS))}"
            )

        try:
            vt_row = self.conn.execute(
                "SELECT valuetype, caseOrFile FROM attribute_type "
                "WHERE name = ?",
                (attr_name,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "query_by_attribute",
                               "Failed to query by attribute")
        value_type = vt_row["valuetype"] if vt_row else None
        # Every case or file is read, those without a row as unset, only
        # for an attribute of attr_type's own kind: a name of the other
        # kind, which the tool refuses first, reads the rows it has, as
        # before
        join = ("LEFT JOIN" if vt_row is not None
                and vt_row["caseOrFile"] == attr_type else "JOIN")

        probe: Optional[float] = None
        condition = self._ATTRIBUTE_OPERATORS[operator]
        bound: List[Any] = [attr_name]
        if operator in ("gt", "gte", "lt", "lte"):
            probe = finite_number(attr_value)
            if probe is None:
                raise ValueError(
                    f"attr_value must be a finite number for operator "
                    f"'{operator}' (such as \"30\" or \"4.5\"; not "
                    f"\"nan\", \"inf\", underscores or digits outside 0 "
                    f"to 9), got '{attr_value}'"
                )
        elif operator == "contains":
            bound.append(fold_text(attr_value))
        elif (operator == "equals" and attr_value != ""
              and value_type == "numeric"):
            # Numeric attributes: compare numerically so '5' finds '5.0'
            # (values are stored as TEXT; plain string equality would miss
            # every formatting variant). '' keeps string semantics: it is
            # how unset attributes are found. A probe that is not a finite
            # number is refused, as for the other four operators (fix round
            # 2): string equality used to answer it, so a full-width "１２"
            # found nothing beside a stored "12" and said nothing.
            probe = finite_number(attr_value)
            if probe is None:
                raise ValueError(
                    f"attr_value must be a finite number for operator "
                    f"'equals' on the numeric attribute '{attr_name}' (such "
                    f"as \"30\" or \"4.5\"; not \"nan\", \"inf\", "
                    f"underscores or digits outside 0 to 9), or \"\" for "
                    f"unset values, got '{attr_value}'. Stored values that "
                    f"are not numbers are counted in values_left_out; "
                    f"operator 'contains' finds them by their text."
                )
        else:
            bound.append(attr_value)
        numeric = probe is not None
        if attr_type == 'case':
            table, key, id_key = "cases", "caseid", "case_id"
        else:
            table, key, id_key = "source", "id", "file_id"
        dec = self._decoded
        out: Dict[str, Any] = {"value_type": value_type}
        results = []
        try:
            if not numeric:
                # One query, filtered in SQL; every text column as a blob
                # decoded with replacement (fix round 2), so a damaged
                # row that matches is returned rather than failing
                rows = self.conn.execute(f"""
                    SELECT x.{key} AS eid, CAST(x.name AS BLOB) AS name,
                           CAST(x.memo AS BLOB) AS memo,
                           CAST(ifnull(a.value, '') AS BLOB) AS attr_value
                    FROM {table} x
                    {join} attribute a ON x.{key} = a.id
                        AND a.attr_type = '{attr_type}' AND a.name = ?
                    WHERE {condition}
                    ORDER BY x.name
                """, bound).fetchall()
                for row in rows:
                    results.append({
                        id_key: row["eid"],
                        "name": dec(row["name"]),
                        "memo": dec(row["memo"]) or "",
                        "attribute_value": dec(row["attr_value"]),
                    })
                out["results"] = results
                return out

            # A numeric comparison reads every value of the attribute, as
            # a blob decoded with replacement, in the entities' name order
            # (a damaged value is then not a number, left out and
            # counted, rather than failing the query), and reads names
            # and memos only for the rows that match (fix round 2)
            rows = self.conn.execute(f"""
                SELECT x.{key} AS eid, CAST(a.value AS BLOB) AS attr_value
                FROM {table} x
                {join} attribute a ON x.{key} = a.id
                    AND a.attr_type = '{attr_type}' AND a.name = ?
                ORDER BY x.name
            """, bound).fetchall()
            counts = {"compared": 0, "not_numbers": 0, "unset": 0}
            test = self._NUMERIC_TESTS[operator]
            matched = []
            for row in rows:
                raw = dec(row["attr_value"])
                if raw is None or str(raw).strip() == "":
                    counts["unset"] += 1
                    continue
                number = finite_number(str(raw))
                if number is None:
                    counts["not_numbers"] += 1
                    continue
                counts["compared"] += 1
                if test(number, probe):
                    matched.append((row["eid"], raw))
            details: Dict[Any, Any] = {}
            ids = sorted({eid for eid, _ in matched})
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                marks = ",".join("?" for _ in chunk)
                for row in self.conn.execute(
                        f"SELECT {key} AS eid, CAST(name AS BLOB) AS name, "
                        f"CAST(memo AS BLOB) AS memo FROM {table} "
                        f"WHERE {key} IN ({marks})", chunk):
                    details[row["eid"]] = (dec(row["name"]),
                                           dec(row["memo"]) or "")
            for eid, raw in matched:
                name, memo = details.get(eid, (None, ""))
                results.append({id_key: eid, "name": name, "memo": memo,
                                "attribute_value": raw})
        except sqlite3.Error as e:
            _raise_query_error(e, "query_by_attribute",
                               "Failed to query by attribute")
        out["results"] = results
        out["numeric"] = counts
        return out

    # ========================================================================
    # REPORT-EXPORT READS (v0.8 phase B) — QualCoder-parity row sources
    # ========================================================================

    def get_codebook_frequencies(self) -> Dict[int, int]:
        """Per-code coding counts exactly as QualCoder's Codebook export
        computes them (codebook.py:249-267): code_text + code_image +
        code_av rows, ALL coders, ALL files, no filters, no source join
        (orphaned codings count, as upstream)."""
        try:
            cursor = self.conn.execute("""
                SELECT cid, COUNT(*) AS n FROM (
                    SELECT cid FROM code_text
                    UNION ALL SELECT cid FROM code_image
                    UNION ALL SELECT cid FROM code_av
                ) GROUP BY cid
            """)
            return {row["cid"]: row["n"] for row in cursor.fetchall()}
        except sqlite3.Error as e:
            _raise_query_error(e, "get_codebook_frequencies",
                               "Failed to compute codebook frequencies")

    def get_raw_coding_counts(self) -> List[Dict[str, Any]]:
        """Per-(code, coder) raw row counts over all three coding tables,
        the exact number source of QualCoder's Code Frequencies report
        (reports.py:177-280): no source join (orphaned fids count), one
        count per coding row regardless of length or medium."""
        try:
            cursor = self.conn.execute("""
                SELECT cid, owner, COUNT(*) AS n FROM (
                    SELECT cid, owner FROM code_text
                    UNION ALL SELECT cid, owner FROM code_image
                    UNION ALL SELECT cid, owner FROM code_av
                ) GROUP BY cid, owner
            """)
            return [{"code_id": row["cid"], "owner": row["owner"],
                     "count": row["n"]} for row in cursor.fetchall()]
        except sqlite3.Error as e:
            _raise_query_error(e, "get_raw_coding_counts",
                               "Failed to compute coding counts")

    def get_coding_report_rows(
        self,
        code_ids: Optional[List[int]] = None,
        file_ids: Optional[List[int]] = None,
        case_ids: Optional[List[int]] = None,
        coder: str = "",
        search_text: str = "",
        important: bool = False,
    ) -> List[Dict[str, Any]]:
        """Text-coding rows for the coded-segments report, using the exact
        SQL semantics of QualCoder's Coding Report (report_codes.py).

        File mode (no case_ids, :1504-1519): one row per code_text row,
        joined to code_name and source; ordered code name, file name,
        pos0. Case mode (:1628-1649): joined through case_text with the
        CONTAINMENT rule (a coding belongs to a case iff fully inside
        one of the case's case_text spans on the same fid
        (pos0 >= case.pos0 AND pos1 <= case.pos1)), ordered code name,
        case name. Coder filter is an EXACT owner match (never LIKE) of
        the coder as normalize_coder reads it, so a blank coder is every
        coder (v0.15.5); search_text is a seltext substring; important
        filters important=1. Text codings only (image/AV excluded,
        disclosed by the caller). Orphaned codings are excluded by the
        source join, exactly as upstream.
        """
        if coder is not None and not isinstance(coder, str):
            raise TypeError("coder must be a string")
        coder = normalize_coder(coder)
        if search_text is not None and not isinstance(search_text, str):
            raise TypeError("search_text must be a string")
        params: List[Any] = []
        where = []
        if code_ids:
            code_ids = [validate_id(c, "code_id") for c in code_ids]
            where.append(
                f"code_name.cid IN ({','.join('?' * len(code_ids))})")
            params.extend(code_ids)
        if file_ids:
            file_ids = [validate_id(f, "file_id") for f in file_ids]
            where.append(
                f"source.id IN ({','.join('?' * len(file_ids))})")
            params.extend(file_ids)
        if coder:
            where.append("code_text.owner = ?")
            params.append(coder)
        if search_text:
            where.append("code_text.seltext LIKE ? ESCAPE '\\'")
            params.append(f"%{escape_like_pattern(search_text)}%")
        if important:
            where.append("code_text.important = 1")

        try:
            if case_ids:
                case_ids = [validate_id(c, "case_id") for c in case_ids]
                where.append(
                    f"cases.caseid IN ({','.join('?' * len(case_ids))})")
                params.extend(case_ids)
                sql = f"""
                    SELECT code_name.name AS codename, code_name.cid,
                           code_name.color,
                           cases.name AS casename, cases.caseid,
                           source.name AS filename, source.id AS fid,
                           code_text.pos0, code_text.pos1,
                           code_text.seltext, code_text.owner,
                           code_text.ctid,
                           ifnull(code_text.memo, '') AS coded_memo
                    FROM code_text
                    JOIN code_name ON code_name.cid = code_text.cid
                    JOIN source ON code_text.fid = source.id
                    JOIN case_text ON case_text.fid = code_text.fid
                    JOIN cases ON cases.caseid = case_text.caseid
                    WHERE (code_text.pos0 >= case_text.pos0
                           AND code_text.pos1 <= case_text.pos1)
                      {"AND " + " AND ".join(where) if where else ""}
                    ORDER BY code_name.name, cases.name, code_text.pos0
                """
            else:
                sql = f"""
                    SELECT code_name.name AS codename, code_name.cid,
                           code_name.color,
                           source.name AS filename, source.id AS fid,
                           code_text.pos0, code_text.pos1,
                           code_text.seltext, code_text.owner,
                           code_text.ctid,
                           ifnull(code_text.memo, '') AS coded_memo
                    FROM code_text
                    JOIN code_name ON code_name.cid = code_text.cid
                    JOIN source ON code_text.fid = source.id
                    {"WHERE " + " AND ".join(where) if where else ""}
                    ORDER BY code_name.name, source.name, code_text.pos0
                """
            cursor = self.conn.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as e:
            _raise_query_error(e, "get_coding_report_rows",
                               "Failed to build the coding report")

    # ============================================================================
    # CO-OCCURRENCE ANALYSIS - Codes appearing together
    # ============================================================================

    def find_code_cooccurrences(self, code_id: int, window_size: int = 0,
                                coder: Optional[str] = None
                                ) -> List[Dict[str, Any]]:
        """Find codes that appear together with a specific code.

        Args:
            code_id: The code ID to find co-occurrences for
            window_size: If 0, finds codes in same segment (overlap).
                        If > 0, finds codes within N characters
            coder: Explicit coder filter; analyses the BASE table rows
                   of this owner only (P1-3 override). Default reads
                   through code_text_visible when the project has QC
                   the project's coder visibility.

        Returns:
            List of codes that co-occur with counts
        """
        code_id = validate_id(code_id, "code_id")
        coder = self._validate_coder(coder)

        if not isinstance(window_size, int) or window_size < 0:
            raise ValueError("window_size must be a non-negative integer")

        # The old SQL self-join on code_text was O(n^2) in codings-per-file
        # (3.2 s at 12k codings in one dense document — track6). The user DB
        # schema is QualCoder's and must not gain indexes, so the join is
        # built in Python instead: one pass to group rows by fid, then a
        # sorted-array bisect per candidate row — O(n log n) per file.
        # The relation rule is QualCoder's own (v0.14, claims audit item
        # 15): spans are half-open, so window_size == 0 counts a pair
        # that shares at least one character, the co-occurrence report's
        # overlap (report_cooccurrence.py:1392-1406 at 9bddf17: "<= so
        # touching segments (0 shared chars) are not counted as
        # Overlap"; that report counts exact, inclusion and overlap
        # only, :1175-1190), and window_size N counts a pair whose gap,
        # from the end of the earlier coding to the start of the later,
        # is at most N characters (0 when they overlap), the distance
        # the Code relations report gives (report_relations.py:422-432). It used to count
        # closed intervals at 0 (touching codings counted) and, at N, a
        # pair whose START positions were at most N apart, so a long
        # coding ending just before another began was not found. NULL
        # positions never match.
        source = self.code_text_source(coder is None)
        owner_sql = " AND ct.owner = ?" if coder is not None else ""
        owner_inner = " AND owner = ?" if coder is not None else ""
        params = ((code_id, coder, coder) if coder is not None
                  else (code_id,))
        try:
            rows = self.conn.execute(f"""
                SELECT ct.cid, ct.fid, ct.pos0, ct.pos1
                FROM {source} ct
                WHERE ct.fid IN (
                    SELECT DISTINCT fid FROM {source} WHERE cid = ?{owner_inner}
                ){owner_sql}
            """, params).fetchall()

            # Group by file, separating target-code rows from candidates
            targets_by_fid: Dict[Any, List] = {}
            others_by_fid: Dict[Any, List] = {}
            for r in rows:
                pos0, pos1 = r["pos0"], r["pos1"]
                if not isinstance(pos0, int) or not isinstance(pos1, int):
                    continue  # damaged row; SQL NULL comparisons never matched
                if pos1 < pos0:
                    continue  # damaged row: it ends before it starts
                if r["cid"] == code_id:
                    targets_by_fid.setdefault(r["fid"], []).append((pos0, pos1))
                elif r["cid"] is not None:
                    others_by_fid.setdefault(r["fid"], []).append(
                        (r["cid"], pos0, pos1))

            counts: Dict[int, int] = {}
            for fid, targets in targets_by_fid.items():
                others = others_by_fid.get(fid)
                if not others:
                    continue
                starts = sorted(p0 for p0, _ in targets)
                ends = sorted(p1 for _, p1 in targets)
                for cid, o0, o1 in others:
                    if window_size == 0 and o1 == o0:
                        # A coding with no characters (QualCoder writes
                        # none): the rule, pair by pair
                        n = sum(1 for t0, t1 in targets
                                if (t0 == o0 and t1 == o1)
                                or not (t1 <= o0 or t0 >= o1))
                    elif window_size == 0:
                        # Not proximity (t1 <= o0 or t0 >= o1): at least
                        # one shared character. Targets with t0 < o1,
                        # minus those with t1 <= o0, a subset of them
                        # since t0 <= t1 <= o0 < o1.
                        n = (bisect.bisect_left(starts, o1)
                             - bisect.bisect_right(ends, o0))
                    else:
                        # Gap at most N: t0 <= o1 + N and t1 >= o0 - N.
                        # Targets with t0 <= o1 + N, minus those with
                        # t1 < o0 - N (a subset of them, since t0 <= t1).
                        n = (bisect.bisect_right(starts, o1 + window_size)
                             - bisect.bisect_left(ends, o0 - window_size))
                    if n > 0:
                        counts[cid] = counts.get(cid, 0) + n

            code_info = {c["id"]: c for c in self.list_codes()}
            cooccurrences = []
            for cid, n in counts.items():
                info = code_info.get(cid)
                if info is None:
                    continue  # orphaned cid — the old JOIN dropped these too
                cooccurrences.append({
                    "code_id": cid,
                    "code_name": info["name"],
                    "color": info["color"],
                    "category": info["category"],
                    "cooccurrence_count": n,
                })
            cooccurrences.sort(key=lambda c: c["cooccurrence_count"],
                               reverse=True)
            return cooccurrences
        except sqlite3.Error as e:
            _raise_query_error(e, "find_code_cooccurrences", "Failed to find co-occurrences")

    # ============================================================================
    # CASE-CODE MATRIX - Cross-tabulation
    # ============================================================================

    def get_case_code_matrix(self, coder: Optional[str] = None,
                             honor_visibility: bool = True,
                             ai_names: Sequence[str] = ()
                             ) -> Dict[str, Any]:
        """Get a matrix showing which codes appear in which cases.

        Args:
            coder: Explicit coder filter; counts the BASE table rows of
                   this owner only (P1-3 override)
            honor_visibility: Count through code_text_visible when the
                   project has the coder-visibility capability
                   (default True;
                   the CSV export passes False for parity)
            ai_names: The project's AI coder names (v0.15.5). Given, each
                   cell is split, in the same statement and over the same
                   rows, into ai_assisted and dictated (ai_split_sql),
                   keyed as matrix, a cell at zero left out; not given,
                   the answer is as before

        Returns:
            Dictionary with cases, codes, and matrix data
        """
        coder = self._validate_coder(coder)
        source = self.code_text_source(honor_visibility and coder is None)
        owner_sql = " AND ct.owner = ?" if coder is not None else ""
        split_sql, split_params = ai_split_sql(ai_names, "ct.ctid",
                                               distinct=True)
        # The split's parameters first: its columns come before the join
        params = (*split_params, *((coder,) if coder is not None else ()))
        try:
            # Get all cases
            cases_cursor = self.conn.execute("""
                SELECT caseid, name
                FROM cases
                ORDER BY name
            """)
            cases = [{"id": row["caseid"], "name": row["name"]}
                    for row in cases_cursor.fetchall()]

            # Get all codes
            codes_cursor = self.conn.execute("""
                SELECT cid, name
                FROM code_name
                ORDER BY name
            """)
            codes = [{"id": row["cid"], "name": row["name"]}
                    for row in codes_cursor.fetchall()]

            # Get the matrix data. Each coding counts once for a case: a
            # coding inside two overlapping spans of one case joins two
            # case_text rows, and COUNT(*) counted it twice (v0.15.4, the
            # claims audit's point 42), as it did in get_codes_by_case and
            # get_cases_by_code below
            matrix_cursor = self.conn.execute(f"""
                SELECT
                    cs.caseid,
                    ct.cid,
                    COUNT(DISTINCT ct.ctid) as count{split_sql}
                FROM case_text cs
                JOIN {source} ct ON cs.fid = ct.fid{owner_sql}
                    -- full CONTAINMENT, matching QualCoder's own reports
                    -- (report_codes.py:1640). The end-of-file caveat is
                    -- PER ROW, not per version: on an old-convention
                    -- whole-file link (pos1 = len-1) a coding including
                    -- the file's last character is excluded; on a
                    -- pos1 = len row it is included
                    AND ct.pos0 >= cs.pos0 AND ct.pos1 <= cs.pos1
                GROUP BY cs.caseid, ct.cid
            """, params)

            matrix = {}
            ai_assisted: Dict[Any, Dict[Any, int]] = {}
            dictated: Dict[Any, Dict[Any, int]] = {}
            for row in matrix_cursor.fetchall():
                case_id = row["caseid"]
                code_id = row["cid"]
                if case_id not in matrix:
                    matrix[case_id] = {}
                matrix[case_id][code_id] = row["count"]
                if split_sql:
                    for part, cells in (("ai_assisted", ai_assisted),
                                        ("dictated", dictated)):
                        if row[part]:
                            cells.setdefault(case_id, {})[code_id] = row[part]

            result = {
                "cases": cases,
                "codes": codes,
                "matrix": matrix
            }
            if split_sql:
                result["ai_assisted"] = ai_assisted
                result["dictated"] = dictated
            return result
        except sqlite3.Error as e:
            _raise_query_error(e, "get_case_code_matrix", "Failed to generate case-code matrix")

    def get_codes_by_case(self, case_id: int,
                          coder: Optional[str] = None,
                          ai_names: Sequence[str] = ()
                          ) -> List[Dict[str, Any]]:
        """Get all codes that appear in a specific case.

        Args:
            case_id: The case ID
            coder: Explicit coder filter; counts the BASE table rows of
                   this owner only (P1-3 override). Default counts
                   through code_text_visible when the project has QC
                   the project's coder visibility.
            ai_names: The project's AI coder names (v0.15.5). Given, each
                   occurrence_count is split, in the same statement and
                   over the same rows, into ai_assisted and dictated
                   (ai_split_sql); not given, the answer is as before

        Returns:
            List of codes with occurrence counts
        """
        case_id = validate_id(case_id, "case_id")
        coder = self._validate_coder(coder)
        source = self.code_text_source(coder is None)
        owner_sql = " AND ct.owner = ?" if coder is not None else ""
        split_sql, split_params = ai_split_sql(ai_names, "ct.ctid",
                                               distinct=True)
        # The split's parameters first: its columns come before the WHERE
        params = (*split_params, case_id,
                  *((coder,) if coder is not None else ()))

        try:
            cursor = self.conn.execute(f"""
                SELECT
                    c.cid,
                    c.name as code_name,
                    c.color,
                    cat.name as category_name,
                    COUNT(DISTINCT ct.ctid) as occurrence_count{split_sql}
                FROM case_text cs
                JOIN {source} ct ON cs.fid = ct.fid
                    -- full CONTAINMENT, matching QualCoder's own reports
                    -- (report_codes.py:1640). The end-of-file caveat is
                    -- PER ROW, not per version: on an old-convention
                    -- whole-file link (pos1 = len-1) a coding including
                    -- the file's last character is excluded; on a
                    -- pos1 = len row it is included
                    AND ct.pos0 >= cs.pos0 AND ct.pos1 <= cs.pos1
                JOIN code_name c ON ct.cid = c.cid
                LEFT JOIN code_cat cat ON c.catid = cat.catid
                WHERE cs.caseid = ?{owner_sql}
                GROUP BY c.cid, c.name, c.color, cat.name
                ORDER BY occurrence_count DESC
            """, params)

            codes = []
            for row in cursor.fetchall():
                entry = {
                    "code_id": row["cid"],
                    "code_name": row["code_name"],
                    "color": row["color"],
                    "category": row["category_name"],
                    "occurrence_count": row["occurrence_count"]
                }
                if split_sql:
                    entry["ai_assisted"] = row["ai_assisted"]
                    entry["dictated"] = row["dictated"]
                codes.append(entry)

            return codes
        except sqlite3.Error as e:
            _raise_query_error(e, "get_codes_by_case", "Failed to get codes by case")

    def get_cases_by_code(self, code_id: int,
                          coder: Optional[str] = None,
                          ai_names: Sequence[str] = ()
                          ) -> List[Dict[str, Any]]:
        """Get all cases that contain a specific code.

        Args:
            code_id: The code ID
            coder: Explicit coder filter; counts the BASE table rows of
                   this owner only (P1-3 override). Default counts
                   through code_text_visible when the project has QC
                   the project's coder visibility.
            ai_names: The project's AI coder names (v0.15.5). Given, each
                   occurrence_count is split, in the same statement and
                   over the same rows, into ai_assisted and dictated
                   (ai_split_sql, on the coding's memo, never the
                   case's); not given, the answer is as before

        Returns:
            List of cases with occurrence counts
        """
        code_id = validate_id(code_id, "code_id")
        coder = self._validate_coder(coder)
        source = self.code_text_source(coder is None)
        owner_sql = " AND ct.owner = ?" if coder is not None else ""
        split_sql, split_params = ai_split_sql(ai_names, "ct.ctid",
                                               distinct=True)
        # The split's parameters first: its columns come before the WHERE
        params = (*split_params, code_id,
                  *((coder,) if coder is not None else ()))

        try:
            cursor = self.conn.execute(f"""
                SELECT
                    cs.caseid,
                    c.name as case_name,
                    c.memo,
                    COUNT(DISTINCT ct.ctid) as occurrence_count{split_sql}
                FROM case_text cs
                JOIN {source} ct ON cs.fid = ct.fid
                    -- full CONTAINMENT, matching QualCoder's own reports
                    -- (report_codes.py:1640). The end-of-file caveat is
                    -- PER ROW, not per version: on an old-convention
                    -- whole-file link (pos1 = len-1) a coding including
                    -- the file's last character is excluded; on a
                    -- pos1 = len row it is included
                    AND ct.pos0 >= cs.pos0 AND ct.pos1 <= cs.pos1
                JOIN cases c ON cs.caseid = c.caseid
                WHERE ct.cid = ?{owner_sql}
                GROUP BY cs.caseid, c.name, c.memo
                ORDER BY occurrence_count DESC
            """, params)

            cases = []
            for row in cursor.fetchall():
                entry = {
                    "case_id": row["caseid"],
                    "case_name": row["case_name"],
                    "memo": row["memo"] or "",
                    "occurrence_count": row["occurrence_count"]
                }
                if split_sql:
                    entry["ai_assisted"] = row["ai_assisted"]
                    entry["dictated"] = row["dictated"]
                cases.append(entry)

            return cases
        except sqlite3.Error as e:
            _raise_query_error(e, "get_cases_by_code", "Failed to get cases by code")

    # ============================================================================
    # GUID Management for REFI-QDA Export
    # ============================================================================

    def generate_deterministic_guid(self, entity_type: str, entity_id: Union[int, str]) -> str:
        """Generate consistent GUID for Qualcoder entities.

        Uses UUID v5 (namespace-based) to generate deterministic GUIDs that
        will be consistent across multiple exports for the same entity.

        Args:
            entity_type: Type of entity ("code", "file", "user", "coding", "case")
            entity_id: The ID or name of the entity

        Returns:
            UUID string that will be consistent for this entity
        """
        # Create a namespace UUID from the project path
        # This ensures GUIDs are unique to this project
        project_hash = hashlib.sha256(str(self.db_path).encode()).hexdigest()[:32]

        # Format as valid UUID
        namespace_str = f"{project_hash[:8]}-{project_hash[8:12]}-{project_hash[12:16]}-{project_hash[16:20]}-{project_hash[20:32]}"
        namespace = uuid.UUID(namespace_str)

        # Generate UUID v5 based on entity type and ID
        entity_string = f"{entity_type}_{entity_id}"
        return str(uuid.uuid5(namespace, entity_string))

    def get_code_guids(self) -> Dict[int, str]:
        """Get mapping of code_id -> GUID for all codes.

        Returns:
            Dict mapping code_id (cid) to GUID (UUID string)
        """
        try:
            cursor = self.conn.execute("SELECT cid FROM code_name")
            guids = {}
            for row in cursor.fetchall():
                code_id = row["cid"]
                guids[code_id] = self.generate_deterministic_guid("code", code_id)
            return guids
        except sqlite3.Error as e:
            _raise_query_error(e, "get_code_guids", "Failed to get code GUIDs")

    def get_file_guids(self) -> Dict[int, str]:
        """Get mapping of file_id -> GUID for all source files.

        Returns:
            Dict mapping file_id (id) to GUID (UUID string)
        """
        try:
            cursor = self.conn.execute("SELECT id FROM source")
            guids = {}
            for row in cursor.fetchall():
                file_id = row["id"]
                guids[file_id] = self.generate_deterministic_guid("file", file_id)
            return guids
        except sqlite3.Error as e:
            _raise_query_error(e, "get_file_guids", "Failed to get file GUIDs")

    def get_case_guids(self) -> Dict[int, str]:
        """Get mapping of case_id -> GUID for all cases.

        Returns:
            Dict mapping case_id (caseid) to GUID (UUID string)
        """
        try:
            cursor = self.conn.execute("SELECT caseid FROM cases")
            guids = {}
            for row in cursor.fetchall():
                case_id = row["caseid"]
                guids[case_id] = self.generate_deterministic_guid("case", case_id)
            return guids
        except sqlite3.Error as e:
            _raise_query_error(e, "get_case_guids", "Failed to get case GUIDs")

    def get_or_create_user_guid(self, username: str) -> str:
        """Get or create GUID for a user.

        Args:
            username: The coder name

        Returns:
            UUID string for this user
        """
        return self.generate_deterministic_guid("user", username)

    # ============================================================================
    # WRITE OPERATIONS
    # ============================================================================
    # These methods modify the database. Users should work on project copies
    # in the workspace (~/Documents/Exegete projects/)

    def _require_write_access(self) -> None:
        """Check that database was opened with write access on a v14 schema.

        Writes are only supported against the tested v14 schema (QualCoder
        3.8.x). Older versions may connect for reading, but pre-v14 schemas
        differ in ways that make writes unsafe (e.g. pre-v4 lacks the
        code_text unique constraint, silently losing duplicate protection).

        Raises:
            RuntimeError: If database is in read-only mode
            UnsupportedSchemaError: If the schema is older than v14
        """
        supported, reason, _overridden = self.write_support()
        if not supported:
            raise UnsupportedSchemaError(reason)
        if self.read_only:
            raise RuntimeError(
                "Database is in read-only mode: this connection cannot "
                "write. Every write tool opens the project for writing "
                "itself, so this is an internal error; select the project "
                "again with select_project and retry."
            )

    def _rollback_own_transaction(self, auto_commit: bool) -> None:
        """Roll back after a failed statement, but only if it is ours.

        `auto_commit=False` means a caller is running this write inside a
        transaction of its own, and a helper that rolls that back
        discards work it knows nothing about. The v0.12 flagship is the
        case that made this real: its journal entry is written inside the
        rewrite's transaction, so a rollback here threw away the whole
        pseudonymisation while the tool still reported success (QA F-2).
        The caller's own `_perform_write` rolls back on every exit path,
        so nothing is left in flight either way.
        """
        if auto_commit:
            try:
                self.conn.rollback()
            except Exception:
                pass

    def add_coding(
        self,
        file_id: int,
        code_id: int,
        start_pos: int,
        end_pos: int,
        selected_text: str,
        owner: str,
        memo: Optional[str] = None,
        important: Optional[int] = None,
        auto_commit: bool = True
    ) -> int:
        """Add a new coding to a text segment.

        Args:
            file_id: ID of the file being coded
            code_id: ID of the code being applied
            start_pos: Starting character position
            end_pos: Ending character position
            selected_text: The actual text being coded
            owner: Name of the coder (e.g., "AI Coding Assistant")
            memo: Optional memo explaining the coding
            important: Importance flag - stored as 1 or NULL
                       (QualCoder's domain is {NULL, 1}, never 0)
            auto_commit: Commit after insert (default True). Set False for batch operations.

        Returns:
            The ctid (coding ID) of the newly created coding

        Raises:
            ValueError: If validation fails
            RuntimeError: If database is read-only or operation fails
        """
        self._require_write_access()
        # Validate inputs
        file_id = validate_id(file_id, "file_id")
        code_id = validate_id(code_id, "code_id")

        if not isinstance(start_pos, int) or start_pos < 0:
            raise ValueError(f"start_pos must be non-negative integer, got {start_pos}")

        if not isinstance(end_pos, int) or end_pos <= start_pos:
            raise ValueError(f"end_pos must be greater than start_pos ({start_pos}), got {end_pos}")

        if not owner or not isinstance(owner, str):
            raise ValueError("owner must be a non-empty string")

        # Verify file exists
        file_check = self.conn.execute("SELECT id FROM source WHERE id = ?", (file_id,)).fetchone()
        if not file_check:
            raise ValueError(f"File ID {file_id} does not exist")

        # Verify code exists
        code_check = self.conn.execute("SELECT cid FROM code_name WHERE cid = ?", (code_id,)).fetchone()
        if not code_check:
            raise ValueError(f"Code ID {code_id} does not exist")

        # Get file content and enforce write invariants:
        # - text codings only on text sources that have text content (QA F6:
        #   junk codings on image/audio/video sources were accepted silently)
        # - positions in range, and selected_text must equal the file text at
        #   [start_pos:end_pos] (QA F7): QualCoder renders highlights from the
        #   positions, so a mismatch makes the project display the wrong text
        file_content = self.get_file_content(file_id)
        fulltext = (file_content or {}).get("content") or ""
        if not fulltext or not (file_content or {}).get("is_text"):
            raise ValueError(
                f"File ID {file_id} is not a text source with text content - "
                f"text codings can only be added to text files"
            )
        content_length = len(fulltext)
        if end_pos > content_length:
            raise ValueError(f"end_pos ({end_pos}) exceeds file length ({content_length})")
        actual_text = fulltext[start_pos:end_pos]
        if actual_text != selected_text:
            def _snip(t: str) -> str:
                return t if len(t) <= 80 else t[:80] + "…"
            raise ValueError(
                f"selected_text does not match the file text at positions "
                f"{start_pos}-{end_pos}. File contains: '{_snip(actual_text)}' "
                f"- provided: '{_snip(selected_text)}'"
            )

        # Current timestamp
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Memo privacy ('#####'): a fresh AI-written memo is reduced to its
        # public part, so an AI write can never create a private zone
        # (upstream applies _memo_update_text on every create)
        memo = extract_ai_memo(memo or "")

        try:
            cursor = self.conn.execute("""
                INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, date, memo, important)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (code_id, file_id, selected_text, start_pos, end_pos, owner, date_str, memo,
                  1 if important else None))

            if auto_commit:
                self.conn.commit()

            ctid = cursor.lastrowid
            logger.info(f"Added coding: ctid={ctid}, file={file_id}, code={code_id}, pos={start_pos}-{end_pos}")
            return ctid

        except sqlite3.IntegrityError as e:
            self.conn.rollback()
            # Check for unique constraint violation
            if "unique" in str(e).lower():
                raise ValueError(f"Coding already exists at this position for this coder") from None
            raise RuntimeError(
                f"Failed to add coding: {sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            self.conn.rollback()
            # A second writer's lock, said plainly, as `_raise_query_error`
            # says it: SQLite's own words for it are its message (v0.14).
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.error("Database error in add_coding: %s",
                         sqlite_error_label(e))
            raise RuntimeError(
                f"Failed to add coding: {sqlite_error_label(e)}") from None

    def find_text_coding(self, code_id: int, file_id: int, start_pos: int,
                         end_pos: int, owner: str) -> Optional[int]:
        """ctid of an identical text coding, or None.

        Reads the BASE table on purpose: code_text's unique constraint
        (cid, fid, pos0, pos1, owner) lives there (__main__.py:1819-1821
        at 9bddf17, 3.8.2 __main__.py:2379-2381), so a row that QualCoder
        a coder visibility setting hides would still make an insert fail.
        Mirrors the per-coding already_exists check of 4.0's own MCP
        server (ai_mcp_server.py:1602-1619).
        """
        row = self.conn.execute(
            "SELECT ctid FROM code_text WHERE cid = ? AND fid = ? "
            "AND pos0 = ? AND pos1 = ? AND owner = ?",
            (code_id, file_id, start_pos, end_pos, owner)
        ).fetchone()
        return int(row["ctid"]) if row else None

    def check_add_code(self, category_id: Optional[int] = None,
                       parent_code_id: Optional[int] = None
                       ) -> Tuple[Optional[int], Optional[int]]:
        """add_code's checks of where the code goes, which only read: the
        category exists; a parent code, never with a category, on a
        project with sub-codes, exists. add_code calls it first, and
        create_code calls it before any lock and again under SQLite's
        write lock, before its backup's database is copied (v0.15.1), so
        a category or a parent code removed meanwhile is refused with no
        backup. Returns the two ids, validated.

        Raises:
            ValueError: the refusal, in add_code's words
        """
        # Validate category if provided
        if category_id is not None:
            category_id = validate_id(category_id, "category_id")
            cat_check = self.conn.execute(
                "SELECT catid FROM code_cat WHERE catid = ?", (category_id,)
            ).fetchone()
            if not cat_check:
                raise ValueError(f"Category ID {category_id} does not exist")

        # Sub-code creation (S10, v16+ only): parent code XOR category,
        # mirroring upstream's own MCP contract (ai_mcp_server.py:963-975,
        # 1480-1525; GUI insert code_tree.py:753-756)
        if parent_code_id is not None:
            if category_id is not None:
                raise ValueError(
                    "A code cannot have both a parent code and a category; "
                    "give parent_code_id or category_id, not both")
            caps = getattr(self, "capabilities", None)
            if caps is None or not caps.has_supercid:
                # The sign is the project's format, not the program that
                # saved it last: Exegete writes to such a project without
                # changing its schema. The route that works now comes
                # first; QualCoder 4.0 only as a choice (documents review,
                # round 1).
                raise ValueError(
                    "Sub-codes need a project with schema v16 or newer "
                    "(the code_name.supercid column); this project does "
                    "not have it. This project is in an older format of "
                    "QualCoder's, from before sub-codes (schema older than "
                    "v16), and Exegete cannot bring a project up to date "
                    "yet. The code can be created now at the top level, or "
                    "in a category with create_code's category; QualCoder "
                    "4.0, if you use it, brings the project up to date "
                    "when it opens it.")
            parent_code_id = validate_id(parent_code_id, "parent_code_id")
            parent_check = self.conn.execute(
                "SELECT cid FROM code_name WHERE cid = ?", (parent_code_id,)
            ).fetchone()
            if not parent_check:
                raise ValueError(
                    f"Parent code ID {parent_code_id} does not exist")
        return category_id, parent_code_id

    def add_code(
        self,
        name: str,
        owner: str,
        memo: Optional[str] = None,
        category_id: Optional[int] = None,
        color: Optional[str] = None,
        parent_code_id: Optional[int] = None,
        auto_commit: bool = True
    ) -> int:
        """Add a new code to the project.

        Args:
            name: Code name (must be unique)
            owner: Name of the person creating the code
            memo: Optional description/definition of the code
            category_id: Optional category ID to place code in
            color: Hex colour code #RRGGBB (default: random pick from
                   QualCoder's own palette, like GUI-created codes)
            auto_commit: Commit immediately (default True). Pass False to
                         defer the commit to the caller (batch/lock recheck).

        Returns:
            The cid (code ID) of the newly created code

        Raises:
            ValueError: If validation fails
            RuntimeError: If database is read-only or operation fails
        """
        self._require_write_access()
        # Collapse whitespace runs and strip, refusing whitespace-only names
        # (QA5-3; QualCoder 4.0's own normalisation, normalize_name),
        # consistent with add_category/rename_code/rename_category
        name = normalize_name(name)
        if not name:
            raise ValueError("name must be a non-empty string")
        validate_string(name, "name")

        if not owner or not isinstance(owner, str):
            raise ValueError("owner must be a non-empty string")

        category_id, parent_code_id = self.check_add_code(
            category_id, parent_code_id)

        # Default to a random QualCoder palette colour (what the GUI does);
        # a supplied colour is validated strictly, then snapped onto the
        # palette by QualCoder's own nearest-colour rule (snap_to_palette),
        # so every code this server writes carries a palette colour, as
        # every GUI-created code does
        if color is None:
            color = random.choice(QUALCODER_COLORS)
        else:
            color = snap_to_palette(validate_color(color))

        # Current timestamp
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Memo privacy ('#####'): new memos are public-text only (see
        # add_coding)
        memo = extract_ai_memo(memo or "")

        try:
            if parent_code_id is not None:
                cursor = self.conn.execute("""
                    INSERT INTO code_name
                        (name, memo, catid, owner, date, color, supercid)
                    VALUES (?, ?, NULL, ?, ?, ?, ?)
                """, (name, memo, owner, date_str, color,
                      parent_code_id))
            else:
                cursor = self.conn.execute("""
                    INSERT INTO code_name (name, memo, catid, owner, date, color)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (name, memo, category_id, owner, date_str, color))

            if auto_commit:
                self.conn.commit()

            cid = cursor.lastrowid
            logger.info("Added code: cid=%s, category=%s", cid, category_id)
            return cid

        except sqlite3.IntegrityError as e:
            self.conn.rollback()
            if "unique" in str(e).lower():
                raise ValueError(f"Code name '{name}' already exists") from None
            raise RuntimeError(
                f"Failed to add code: {sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            self.conn.rollback()
            # A second writer's lock, said plainly, as `_raise_query_error`
            # says it: SQLite's own words for it are its message (v0.14).
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.error("Database error in add_code: %s",
                         sqlite_error_label(e))
            raise RuntimeError(
                f"Failed to add code: {sqlite_error_label(e)}") from None

    def add_memo_to_coding(self, coding_id: int, memo: str, owner: str) -> None:
        """Add or update memo on an existing coding.

        Args:
            coding_id: The ctid of the coding
            memo: Memo text to add
            owner: Name of person adding memo

        Raises:
            ValueError: If validation fails
            RuntimeError: If database is read-only or operation fails
        """
        self._require_write_access()
        coding_id = validate_id(coding_id, "coding_id")

        if not isinstance(memo, str):
            raise ValueError("memo must be a string")

        # Verify coding exists (and read the memo for the privacy merge)
        coding_check = self.conn.execute(
            "SELECT ctid, memo FROM code_text WHERE ctid = ?", (coding_id,)
        ).fetchone()
        if not coding_check:
            raise ValueError(f"Coding ID {coding_id} does not exist")

        # Memo privacy ('#####'): preserve any private suffix, drop any
        # marker in the AI-provided text (see set_memo)
        stored_memo = merge_public_memo(coding_check["memo"], memo)

        try:
            # Content-only: QualCoder's coded-text memo edit updates ONLY
            # memo, never date or owner (code_text.py:1636 /
            # code_in_all_files.py:399; memos-journals.md §2.4, gotcha #1).
            # The previous version stamped date — a fingerprint that mutated
            # the coding's "coded on" timestamp.
            self.conn.execute(
                "UPDATE code_text SET memo = ? WHERE ctid = ?",
                (stored_memo, coding_id)
            )

            self.conn.commit()
            logger.info(f"Updated memo for coding {coding_id}")

        except sqlite3.Error as e:
            self.conn.rollback()
            # A second writer's lock, said plainly, as `_raise_query_error`
            # says it: SQLite's own words for it are its message (v0.14).
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.error("Database error in add_memo_to_coding: %s",
                         sqlite_error_label(e))
            raise RuntimeError(
                f"Failed to update memo: {sqlite_error_label(e)}") from None

    def get_coding(self, coding_id: int) -> Optional[Dict[str, Any]]:
        """Get a single coded segment (code_text row) by its ctid.

        Args:
            coding_id: The ctid of the coding

        Returns:
            Coding details with code and file names, or None if not found
        """
        coding_id = validate_id(coding_id, "coding_id")
        try:
            row = self.conn.execute("""
                SELECT
                    ct.ctid, ct.cid, ct.fid, ct.seltext, ct.pos0, ct.pos1,
                    ct.owner, ct.date, ct.memo, ct.important,
                    c.name as code_name,
                    s.name as file_name
                FROM code_text ct
                LEFT JOIN code_name c ON ct.cid = c.cid
                LEFT JOIN source s ON ct.fid = s.id
                WHERE ct.ctid = ?
            """, (coding_id,)).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "get_coding", "Failed to retrieve coding")

        if not row:
            return None
        return {
            "coding_id": row["ctid"],
            "code_id": row["cid"],
            "code_name": row["code_name"],
            "file_id": row["fid"],
            "file_name": row["file_name"],
            "text": row["seltext"],
            "position_start": row["pos0"],
            "position_end": row["pos1"],
            "memo": row["memo"] or "",
            "owner": row["owner"],
            "date": row["date"],
            "important": bool(row["important"]),
        }

    def check_delete_coding(self, coding_id: int,
                            allow_hidden_coder: bool = False,
                            confirm_private_note_deletion: bool = False
                            ) -> Dict[str, Any]:
        """`delete_coding`'s checks, which only read (v0.15.1): the
        coding exists, and a hidden coder's row or a private note is
        not deleted without its override. `delete_coding` calls it
        first; the tool calls it again on the write connection under
        SQLite's write lock, before the backup's database is copied, so
        that a refusal leaves no backup.

        Returns:
            What the write uses: the coding ("existing"), whether its
            coder is visible and whether its memo carries a private note

        Raises:
            ValueError: the refusal, in `delete_coding`'s words
        """
        existing = self.get_coding(coding_id)
        if existing is None:
            raise ValueError(f"Coding ID {coding_id} does not exist")
        visible = self.coding_is_visible(coding_id)
        private = memo_has_private_zone(existing.get("memo"))
        refusals = []
        if not visible and not allow_hidden_coder:
            refusals.append(hidden_coder_refusal("Coding", coding_id))
        if private and not confirm_private_note_deletion:
            refusals.append(private_note_refusal("Coding", coding_id))
        if refusals:
            raise ValueError(" ".join(refusals))
        return {"existing": existing, "visible": visible, "private": private}

    def delete_coding(self, coding_id: int, auto_commit: bool = True,
                      allow_hidden_coder: bool = False,
                      confirm_private_note_deletion: bool = False
                      ) -> Dict[str, Any]:
        """Delete a single coded segment (code_text row).

        This removes ONE coding (the assignment of a code to a text span),
        never the code itself or the source file.

        Refuses (ValueError) a row owned by a coder the project hides
        unless allow_hidden_coder (Tier 2), and a row whose memo carries a
        '#####' private note unless confirm_private_note_deletion (S-P2);
        both refusals are reported in one message when both apply. The
        server pre-checks the same conditions before any backup.

        Args:
            coding_id: The ctid of the coding to delete
            auto_commit: Commit immediately (default True). Pass False when
                         the caller wants to re-check preconditions (e.g.
                         the QualCoder lock file) before committing.
            allow_hidden_coder: Explicit override for a hidden coder's row
            confirm_private_note_deletion: Explicit override for a row that
                         carries a private note

        Returns:
            The details of the deleted coding. When the row belongs to a
            coder the project hides (coder visibility, P1-3), only its
            ids come back, matching upstream's ids-only echo
            (ai_mcp_server.py:2243-2280): owner, code name, span, text
            and memo of a hidden coder never enter the conversation.

        Raises:
            ValueError: If the coding does not exist
            RuntimeError: If database is read-only or the delete fails
        """
        self._require_write_access()
        checked = self.check_delete_coding(
            coding_id, allow_hidden_coder, confirm_private_note_deletion)
        existing, visible, private = (checked["existing"], checked["visible"],
                                      checked["private"])

        try:
            self.conn.execute(
                "DELETE FROM code_text WHERE ctid = ?", (coding_id,)
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Deleted coding ctid={coding_id}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "delete_coding", "Failed to delete coding")

        if not visible:
            result = {
                "coding_id": existing["coding_id"],
                "code_id": existing["code_id"],
                "file_id": existing["file_id"],
                "hidden_coder_row": True,
            }
        else:
            result = dict(existing)
        if private:
            # Existence only, never content (the memo echo is stripped by
            # the server's _ai_json anyway)
            result["private_note_removed"] = True
        return result

    def validate_text_file_import(
        self,
        name: str,
        content: str,
        owner: str,
        memo: str = ""
    ) -> str:
        """Validate inputs for import_text_file without writing anything.

        Safe to call on a read-only connection. The server calls this BEFORE
        upgrading to read-write and creating a backup, so rejected imports
        never produce a full-project backup copy (SEC D-2).

        Args:
            name: Filename with extension
            content: Full text content
            owner: Creator name
            memo: Optional file memo

        Returns:
            The normalised (NFC, stripped) filename to store

        Raises:
            ValueError: If any input is invalid or the filename exists
            TypeError: If content is not a string
        """
        # Validate name
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")
        # Normalize so visually identical names compare equal (SEC D-1)
        name = unicodedata.normalize("NFC", name.strip())
        # The file-name rules shared with rename_file (v0.13): control
        # and invisible characters (they bypass both the duplicate
        # pre-check and the UNIQUE(name) constraint while displaying as an
        # existing filename, SEC D-1), path characters and the length
        # limit, refused rather than truncated.
        problem = file_name_problem(name)
        if problem is not None:
            raise ValueError(problem)
        if '.' not in name:
            raise ValueError("filename must have an extension (e.g., .txt)")

        # Validate content
        if not isinstance(content, str):
            raise TypeError("content must be a string")
        if not content.strip():
            raise ValueError("content must not be empty")
        # Emptiness must also hold AFTER the BOM/CRLF normalization the
        # write path applies: U+FEFF is not stripped by str.strip(), so
        # BOM-only content previously passed validation and produced an
        # empty, uncodable source (QA2-1)
        normalized = content[1:] if content.startswith("\ufeff") else content
        if not normalized.strip():
            raise ValueError(
                "content must not be empty (it contains only a byte-order "
                "mark and/or whitespace)"
            )
        if len(content) > MAX_TEXT_CONTENT_LENGTH:
            raise ValueError(
                f"content length {len(content)} exceeds maximum "
                f"{MAX_TEXT_CONTENT_LENGTH}"
            )

        # Validate owner: the same rules as the configured AI coder name
        # (defense in depth behind the server's check, S-H3)
        validate_coder_name(owner, "owner")

        # Validate memo
        if memo:
            validate_string(memo, "memo")

        # Check name uniqueness
        try:
            existing = self.conn.execute(
                "SELECT id FROM source WHERE name = ?", (name,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "validate_text_file_import",
                               "Failed to validate import")
        if existing:
            raise ValueError(
                f"A file named '{name}' already exists (id={existing['id']})"
            )
        clash = self.documents_name_taken(name)
        if clash is not None:
            raise ValueError(documents_clash_message(name, clash))

        return name

    def _insert_source_row(self, name: str, fulltext: str,
                           mediapath: Optional[str], memo: str, owner: str,
                           date_str: str) -> Tuple[int, int]:
        """The write steps shared by import_text_file and the document
        import (0.14.3): the source row, then one empty value for each
        file attribute type, with the same owner and date, as QualCoder's
        own import writes them (manage_files.py 3352-3376 at 9bddf17).
        Returns (file id, attribute values written). Raises
        sqlite3.Error; the caller owns the transaction."""
        cursor = self.conn.execute("""
            INSERT INTO source (name, fulltext, mediapath, memo, owner, date)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (name, fulltext, mediapath, memo, owner, date_str))
        file_id = cursor.lastrowid
        # Placeholders for file-type attribute types, driven by
        # caseOrFile='file' exactly like QualCoder's own file writers. The
        # real domain set is case|file|journal; 'both' does not exist
        # (cases-attributes.md section 1).
        attr_types = self.conn.execute(
            "SELECT name FROM attribute_type WHERE caseOrFile = 'file'"
        ).fetchall()
        for attr_type_row in attr_types:
            self.conn.execute("""
                INSERT INTO attribute (name, attr_type, value, id, date, owner)
                VALUES (?, 'file', '', ?, ?, ?)
            """, (attr_type_row["name"], file_id, date_str, owner))
        return file_id, len(attr_types)

    def insert_imported_document(self, name: str, fulltext: str,
                                 mediapath: str, memo: str,
                                 owner: str) -> Dict[str, Any]:
        """One document's row for import_documents (0.14.3),
        in the caller's transaction (no commit here).

        The text arrives as QualCoder's import would store it, already
        normalised for its format (a PDF's not at all), so nothing is done
        to it here. The checks are QualCoder's emptiness test (exactly
        empty text refused; text of spaces goes in, as a scanned PDF's
        line breaks do), Exegete's name rules and length limit, and the
        owner's rules; the name must be new.
        """
        self._require_write_access()
        if not isinstance(name, str) or file_name_problem(name) is not None:
            raise ValueError("The file's name cannot be used in a project.")
        if not isinstance(fulltext, str) or fulltext == "":
            raise ValueError("The document's text is empty.")
        if len(fulltext) > MAX_TEXT_CONTENT_LENGTH:
            raise ValueError("The document's text is over the length limit.")
        if not isinstance(mediapath, str) or mediapath != "/docs/" + name:
            raise ValueError("The stored path must be the project's own "
                             "folder of originals.")
        validate_coder_name(owner, "owner")
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            file_id, attributes = self._insert_source_row(
                name, fulltext, mediapath, memo or "", owner, date_str)
        except sqlite3.IntegrityError:
            raise ValueError("A file with this name is already in the "
                             "project.") from None
        except sqlite3.Error as e:
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            raise
        return {"id": file_id, "name": name, "date": date_str,
                "owner": owner, "attributes_created": attributes}

    def import_text_file(
        self,
        name: str,
        content: str,
        owner: str,
        memo: str = "",
        auto_commit: bool = True
    ) -> Dict[str, Any]:
        """Import text content as a new source file in the QualCoder project.

        Creates a new source record with mediapath=NULL, matching QualCoder's
        "create text file" behaviour. Also creates attribute placeholders for
        any existing file-type attribute types.

        Args:
            name: Filename with extension (e.g., "interview_04.txt")
            content: Full text content of the file
            owner: Creator name for attribution
            memo: Optional description/memo for the file
            auto_commit: Whether to commit immediately (default True)

        Returns:
            Dict with id, name, content_length, owner, date, attributes_created

        Raises:
            RuntimeError: If database is read-only or write fails
            ValueError: If inputs are invalid or filename already exists
            TypeError: If content is not a string
        """
        self._require_write_access()

        # Full validation (raises on any problem); returns the normalized name
        name = self.validate_text_file_import(name, content, owner, memo)

        # Normalize the text the way QualCoder's own import pipeline leaves
        # it: strip one leading BOM (manage_files.py:2015-2016) and store
        # LF-only newlines (every converter path emits \n, and QualCoder's
        # editor rewrites CRLF to \n on any in-app edit). CRLF content
        # would otherwise create a file where GUI and code-point positions
        # diverge from birth (text-positions.md RISK-TP2).
        if content.startswith("\ufeff"):
            content = content[1:]
        # Master normalizes BOTH \r\n and lone \r on every non-PDF text
        # import (manage_files.py:3337-3343); upstream parity (P7/T13)
        content = content.replace("\r\n", "\n").replace("\r", "\n")

        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Memo privacy ('#####'): new memos are public-text only (see
        # add_coding). The file CONTENT is untouched: fulltext is data,
        # not a memo.
        memo = extract_ai_memo(memo or "")

        try:
            file_id, attributes = self._insert_source_row(
                name, content, None, memo, owner, date_str)

            if auto_commit:
                self.conn.commit()

            logger.info("Imported text file: id=%s, length=%s", file_id,
                        len(content))
            return {
                "id": file_id,
                "name": name,
                "content_length": len(content),
                "owner": owner,
                "date": date_str,
                "attributes_created": attributes
            }

        except sqlite3.IntegrityError as e:
            self.conn.rollback()
            if "unique" in str(e).lower():
                raise ValueError(
                    f"A file named '{name}' already exists"
                ) from None
            raise RuntimeError(
                f"Failed to import text file: "
                f"{sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            self.conn.rollback()
            # A second writer's lock, said plainly, as `_raise_query_error`
            # says it: SQLite's own words for it are its message (v0.14).
            if _is_locked_error(e):
                raise DatabaseLockedError(DB_LOCKED_MESSAGE) from None
            logger.error("Database error in import_text_file: %s",
                         sqlite_error_label(e))
            raise RuntimeError(
                f"Failed to import text file: "
                f"{sqlite_error_label(e)}") from None

    def check_add_to_setting_document(self, entry: str, words: str,
                                      owner: str) -> Dict[str, Any]:
        """`add_to_setting_document`'s checks, which only read (v0.15.5):
        `words`, the entry as stored, the owner, and the document on the
        setting, found by its exact name. `add_to_setting_document` calls
        it first, inside the write; the tool calls it on the read-only
        connection, then again on the write connection under SQLite's
        write lock, before the backup's database is copied, so that a
        refusal leaves no backup.

        With no document, the entry will create one, unless the
        project's documents folder holds a file QualCoder would take for
        its stored copy. A document with a stored path (an imported
        original, a PDF, a picture, a recording, a linked file) is
        refused; one with neither text nor a stored path is taken as
        empty. The text the entry goes after is read here, so the write's
        own call reads it under SQLite's write lock.

        Returns:
            What the write uses: the document's id (None for a new one),
            the entry as stored, the heading, the date, the earlier text's
            length and the text the document will hold

        Raises:
            ValueError: the refusal, ending "Nothing was added."
            TypeError: an entry that is not text
            RuntimeError: a read that failed
        """
        kind = setting_words(words)
        if kind is None:
            raise ValueError(SETTING_WORDS_REFUSAL)
        text = setting_entry_as_stored(entry)
        validate_coder_name(owner, "owner")
        try:
            row = self.conn.execute(
                "SELECT id, fulltext, mediapath FROM source WHERE name = ?",
                (SETTING_DOCUMENT_NAME,)).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "add_to_setting_document",
                               "Failed to read the document on the setting")
        if row is None:
            clash = self.documents_name_taken(SETTING_DOCUMENT_NAME)
            if clash is not None:
                raise ValueError(documents_clash_message(
                    SETTING_DOCUMENT_NAME, clash) + _NOTHING_ADDED)
            earlier = ""
        else:
            earlier = row["fulltext"]
            if earlier is None:
                earlier = ""
            if row["mediapath"] or not isinstance(earlier, str):
                raise ValueError(SETTING_NOT_ADDED_TO_REFUSAL)
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        heading = f"{date_str}, {SETTING_HEADINGS[kind]}"
        # The same entry under the same kind of heading at the end: the
        # heading's own line, then the entry, then the end of the text
        tail = f", {SETTING_HEADINGS[kind]}\n{text}\n"
        if earlier.endswith(tail):
            before = earlier[:len(earlier) - len(tail)]
            if _SETTING_HEADING_DATE_RE.fullmatch(
                    before[before.rfind("\n") + 1:]):
                raise ValueError(SETTING_REPEATED_REFUSAL)
        if not earlier:
            separator = ""
        elif earlier.endswith("\n"):
            separator = "\n"
        else:
            separator = "\n\n"
        document = f"{earlier}{separator}{heading}\n{text}\n"
        if len(document) > MAX_TEXT_CONTENT_LENGTH:
            raise ValueError(SETTING_DOCUMENT_FULL_REFUSAL)
        return {"file_id": None if row is None else row["id"],
                "entry": text, "heading": heading, "date": date_str,
                "earlier_length": len(earlier), "text": document}

    def add_to_setting_document(self, entry: str, words: str, owner: str,
                                auto_commit: bool = True) -> Dict[str, Any]:
        """Add an entry at the end of the document on the setting
        (v0.15.5), creating the document at the first entry as
        import_text_file creates a file (a source row with no stored path,
        the memo, the owner and the date, and a placeholder for each file
        attribute).

        A case's link to the whole document grows with it: every link
        that link_file_to_case reads as whole (`pos0` at most 0 and `pos1`
        at least the earlier length less one, a span past the end
        included) ends at the new length less one where it ended at the
        earlier length less one, and at the new length otherwise.
        Codings and notes are not touched, nor the name, memo, owner and
        date of a document that exists. The log line gives ids and
        lengths only.

        Returns:
            Dict with the document's id and name, created, the entry's and
            the document's lengths in characters, the heading, and the
            number of case links extended

        Raises:
            ValueError: the refusal, ending "Nothing was added."
            RuntimeError: If the database is read-only or the write fails
        """
        self._require_write_access()
        checked = self.check_add_to_setting_document(entry, words, owner)
        file_id, document = checked["file_id"], checked["text"]
        extended = 0
        try:
            if file_id is None:
                file_id, _ = self._insert_source_row(
                    SETTING_DOCUMENT_NAME, document, None,
                    SETTING_DOCUMENT_MEMO, owner, checked["date"])
            else:
                self.conn.execute(
                    "UPDATE source SET fulltext = ? WHERE id = ?",
                    (document, file_id))
                earlier = checked["earlier_length"]
                links = self.conn.execute(
                    "SELECT id, pos1 FROM case_text WHERE fid = ? "
                    "AND pos0 <= 0 AND pos1 >= ?",
                    (file_id, max(0, earlier - 1))).fetchall()
                for link in links:
                    end = (len(document) - 1 if link["pos1"] == earlier - 1
                           else len(document))
                    self.conn.execute(
                        "UPDATE case_text SET pos1 = ? WHERE id = ?",
                        (end, link["id"]))
                extended = len(links)
            if auto_commit:
                self.conn.commit()
        except sqlite3.Error as e:
            self._rollback_own_transaction(auto_commit)
            _raise_query_error(e, "add_to_setting_document",
                               "Failed to add the entry to the document on "
                               "the setting")
        logger.info("Added to the document on the setting: id=%s, "
                    "entry length=%s, length=%s, case links extended=%s",
                    file_id, len(checked["entry"]), len(document), extended)
        return {"id": file_id, "name": SETTING_DOCUMENT_NAME,
                "created": checked["file_id"] is None,
                "entry_length": len(checked["entry"]),
                "document_length": len(document),
                "heading": checked["heading"],
                "case_links_extended": extended}

    def check_link_file_to_case(self, case_id: int, file_id: int,
                                owner: str) -> Dict[str, Any]:
        """`link_file_to_case`'s checks, which only read (v0.15.1): the
        owner, the case, the file, a PDF with no usable text, and a link
        that exists. `link_file_to_case` calls it first; the tool calls
        it again on the write connection under SQLite's write lock,
        before the backup's database is copied, so that a refusal leaves
        no backup.

        Returns:
            What the write uses: the ids, the case's and the file's
            names, and the whole-file span

        Raises:
            ValueError: the refusal, in `link_file_to_case`'s words
            RuntimeError: a read that failed
        """
        case_id = validate_id(case_id, "case_id")
        file_id = validate_id(file_id, "file_id")
        if not owner or not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner must be a non-empty string")

        try:
            case_row = self.conn.execute(
                "SELECT caseid, name FROM cases WHERE caseid = ?", (case_id,)
            ).fetchone()
            file_row = self.conn.execute(
                "SELECT id, name, fulltext FROM source WHERE id = ?", (file_id,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "link_file_to_case", "Failed to link file to case")

        if not case_row:
            raise ValueError(f"Case ID {case_id} does not exist")
        if not file_row:
            raise ValueError(f"File ID {file_id} does not exist")
        problem = self.unusable_pdf_problem(file_id)
        if problem is not None:
            raise ValueError(unusable_pdf_link_refusal(file_row["name"],
                                                       problem))

        # Whole-file span. Write convention standardized on
        # pos1 = len(fulltext): master's unified choice
        # (case_file_manager.py:208-210) and already 3.8.2's own file
        # manager convention (3.8.2:manage_files.py:755-764). The old
        # 3.8.2 case-manager convention (len-1) coexists in real data;
        # the duplicate pre-check below treats both as the same link.
        fulltext = file_row["fulltext"]
        pos0 = 0
        pos1 = len(fulltext) if fulltext else 0

        try:
            # Overlap-aware duplicate check (cases-attributes.md §2.6):
            # upstream has TWO conflicting whole-file conventions — the case
            # file manager writes pos1 = len(fulltext)-1, while Manage Files
            # "Assign case" and survey import write pos1 = len(fulltext) —
            # and each GUI path's own probe only matches its own convention,
            # silently double-linking across paths. case_text has NO unique
            # constraint, so this app-side probe is the only protection:
            # treat ANY existing row that already covers the whole file
            # (either convention, or a superset span) as a duplicate.
            # (0, len-1) and (0, len) are the SAME whole-file link (W12):
            # the threshold is the smaller convention so either spelling,
            # from any QualCoder version or this server, is caught.
            dedupe_floor = max(0, pos1 - 1)
            existing = self.conn.execute(
                "SELECT id, pos0, pos1 FROM case_text WHERE caseid = ? "
                "AND fid = ? AND pos0 <= 0 AND pos1 >= ?",
                (case_id, file_id, dedupe_floor)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "link_file_to_case",
                               "Failed to link file to case")
        if existing:
            convention = ""
            if (existing["pos0"], existing["pos1"]) != (pos0, pos1):
                convention = (
                    f" (existing span {existing['pos0']}-"
                    f"{existing['pos1']}, QualCoder's other whole-file "
                    f"convention)"
                )
            raise ValueError(
                f"File '{file_row['name']}' is already linked to case "
                f"'{case_row['name']}'{convention}"
            )
        return {"case_id": case_id, "case_name": case_row["name"],
                "file_id": file_id, "file_name": file_row["name"],
                "pos0": pos0, "pos1": pos1}

    def link_file_to_case(
        self,
        case_id: int,
        file_id: int,
        owner: str,
        auto_commit: bool = True
    ) -> Dict[str, Any]:
        """Link a whole source file to a case (QualCoder case_text row).

        Writes one case_text row with pos0=0 and pos1=len(fulltext) for
        text sources (the convention QualCoder master unified on, and the
        one 3.8.2's file manager already used), or pos0=pos1=0 for
        non-text sources. 3.8.2's case file manager wrote len-1; the
        duplicate check treats both spellings as the same link. Without
        this row the file is invisible to every case-based analysis.

        case_text has NO unique constraint, so the duplicate check here is
        the only protection against double-linking (matching QualCoder's
        app-side check).

        Args:
            case_id: The case to link to
            file_id: The source file to link
            owner: Coder name for attribution
            auto_commit: Commit immediately (default True)

        Returns:
            Dict with case/file names and the linked span

        Raises:
            ValueError: If the case or file doesn't exist, or the link
                        already exists
            RuntimeError: If database is read-only or the insert fails
        """
        self._require_write_access()
        checked = self.check_link_file_to_case(case_id, file_id, owner)
        case_id, file_id = checked["case_id"], checked["file_id"]
        pos0, pos1 = checked["pos0"], checked["pos1"]

        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            self.conn.execute(
                "INSERT INTO case_text (caseid, fid, pos0, pos1, owner, date, memo) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (case_id, file_id, pos0, pos1, owner, date_str, "")
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Linked file {file_id} to case {case_id} ({pos0}-{pos1})")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "link_file_to_case", "Failed to link file to case")

        return {
            "case_id": case_id,
            "case_name": checked["case_name"],
            "file_id": file_id,
            "file_name": checked["file_name"],
            "position_start": pos0,
            "position_end": pos1,
        }

    # ========================================================================
    # MEMO WRITE OPERATIONS
    # ========================================================================
    # Memo-bearing objects and their (table, id column, name column). Every
    # target row uses a `memo TEXT` column that QualCoder stores as '' (empty
    # string), never NULL, on creation (schema-writes.md §2.1/§3). Clearing a
    # memo therefore stores '' to match.
    _MEMO_TARGETS = {
        "code": ("code_name", "cid", "name"),
        "category": ("code_cat", "catid", "name"),
        "file": ("source", "id", "name"),
        "coding": ("code_text", "ctid", None),
        "case": ("cases", "caseid", "name"),
    }

    def check_set_memo(self, target_type: str, target_id: Optional[int],
                       memo: str, allow_hidden_coder: bool = False
                       ) -> Dict[str, Any]:
        """`set_memo`'s checks, which only read (v0.15.1): the kind, the
        memo as text and its length, the target (for the project, its
        record), a hidden coder's coding, and on a coding the line that
        marks it as dictated (v0.15.5). `set_memo` calls it first; the
        tool calls it on the read-only connection before the write, for
        a coding, and again on the write connection under SQLite's write
        lock, before the backup's database is copied, so that a refusal
        leaves no backup.

        Returns:
            What the write uses: the target's id, its label and the
            memo stored on it now

        Raises:
            ValueError: the refusal, in `set_memo`'s words
            RuntimeError: a read that failed
        """
        if target_type not in self._MEMO_TARGETS and target_type != "project":
            raise ValueError(
                f"target_type must be one of: "
                f"{', '.join(sorted([*self._MEMO_TARGETS, 'project']))}"
            )
        if not isinstance(memo, str):
            raise ValueError("memo must be a string")
        # Reject over-length rather than silently truncate (memos have no
        # length limit in QualCoder; validate_string would truncate — a
        # silent corruption of the user's note, memos-journals.md §6.7/#8)
        _reject_if_too_long(memo, "memo")
        if target_type == "project":
            try:
                row = self.conn.execute("SELECT memo FROM project").fetchone()
            except sqlite3.Error as e:
                _raise_query_error(e, "set_memo", "Failed to set memo")
            if row is None:
                # restore_backup is marked where a tool set lacks it
                raise ValueError(_mark_unregistered(
                    "This project has no project record, so it has no "
                    "project memo, and it is not a usable project in "
                    "Exegete or in QualCoder. Nothing was written; a backup "
                    "made before the record was lost has it (list_backups, "
                    "restore_backup)."))
            return {"target_id": None, "label": "project",
                    "memo": row["memo"]}
        target_id = validate_id(target_id, "target_id")

        table, id_col, name_col = self._MEMO_TARGETS[target_type]

        # Verify the row exists, capture a label for the confirmation, and
        # read the existing memo for the privacy-preserving merge
        select_cols = (f"{name_col}, memo" if name_col else f"{id_col}, memo")
        try:
            row = self.conn.execute(
                f"SELECT {select_cols} FROM {table} WHERE {id_col} = ?",
                (target_id,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "set_memo", "Failed to set memo")
        if not row:
            raise ValueError(
                f"{target_type.capitalize()} ID {target_id} does not exist"
            )
        if target_type == "coding":
            # The visibility query runs with or without the override, as
            # in delete_coding / update_annotation / delete_annotation: a
            # view that cannot answer raises (R1 fail-closed rule), so the
            # override never writes through an unreadable state. Codes,
            # categories, files and cases have no per-coder visibility
            # and never consult the view.
            visible = self.coding_is_visible(target_id)
            if not visible and not allow_hidden_coder:
                raise ValueError(hidden_coder_refusal("Coding", target_id))
            # The line that marks a coding as dictated (v0.15.5): kept at
            # the head of a marked coding's memo, never added to another
            refusal = _dictated_memo_refusal(row["memo"], memo)
            if refusal is not None:
                raise ValueError(refusal)
        return {"target_id": target_id,
                "label": row[0] if name_col else f"{target_type} {target_id}",
                "memo": row["memo"]}

    def set_memo(
        self,
        target_type: str,
        target_id: int,
        memo: str,
        auto_commit: bool = True,
        allow_hidden_coder: bool = False
    ) -> Dict[str, Any]:
        """Set (or clear) the memo on a memo-bearing object.

        Args:
            target_type: One of 'code', 'category', 'file', 'coding',
                  'case', or 'project' (the project memo, v0.14)
            target_id: The row id (cid/catid/source id/ctid/caseid);
                  not used for 'project', which has one memo
            memo: The memo text. '' clears it (QualCoder's empty-string
                  convention; memos are never NULL).
            auto_commit: Commit immediately (default True)
            allow_hidden_coder: For target_type 'coding' only: explicit
                  override to write on a coding owned by a coder the
                  project hides (Tier 2); refused otherwise

        Returns:
            Dict describing the updated object

        Raises:
            ValueError: If target_type/id is invalid or the row doesn't exist
            RuntimeError: If database is read-only or the update fails
        """
        self._require_write_access()
        found = self.check_set_memo(target_type, target_id, memo,
                                    allow_hidden_coder)
        if target_type == "project":
            return self._set_project_memo(memo, found["memo"], auto_commit)
        target_id, label = found["target_id"], found["label"]
        table, id_col = self._MEMO_TARGETS[target_type][:2]

        # Memo privacy (QC 4.0 '#####' convention): replace only the
        # AI-visible public text; an existing private suffix survives
        # verbatim, and a marker in the NEW text is dropped (an AI write
        # can never create, read, replace, or delete the private zone).
        # Mirrors upstream ai_memo.merge_public_memo semantics exactly.
        stored_memo = merge_public_memo(found["memo"], memo)
        public_memo = extract_ai_memo(stored_memo)

        # Content-only: QualCoder's memo edits for code_name/code_cat/source/
        # code_text/cases touch ONLY the memo column — never date, never
        # owner (memos-journals.md §2, §5.1; the summary table). '' clears
        # the memo, matching QualCoder's empty-string convention (never NULL).
        # (code_av is the one date-on-edit exception upstream, but it is not
        # one of these targets.)
        try:
            self.conn.execute(
                f"UPDATE {table} SET memo = ? WHERE {id_col} = ?",
                (stored_memo, target_id)
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Set memo on {target_type} {target_id}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "set_memo", "Failed to set memo")

        # The result echoes only the public text (silent strip): echoing
        # the stored memo would hand the private suffix back to the AI.
        return {
            "target_type": target_type,
            "target_id": target_id,
            "label": label,
            "memo": public_memo,
            "cleared": public_memo == "",
        }

    def _set_project_memo(self, memo: str, existing: Any, auto_commit: bool
                          ) -> Dict[str, Any]:
        """The project memo (v0.14): the project row's `memo`, written
        with QualCoder's own statement, `update project set memo=?`
        (__main__.py:1953 at the pin; the project has one row). As for
        every other memo, only the public part is replaced: the private
        part after '#####' survives verbatim and is never returned.
        QualCoder 4.0's own assistant reads the public part as the
        project's context (ai_chat.py:2731). `existing` is the memo
        `check_set_memo` read from the project record, which it refuses
        when there is none."""
        stored_memo = merge_public_memo(existing, memo)
        public_memo = extract_ai_memo(stored_memo)
        try:
            self.conn.execute("UPDATE project SET memo = ?", (stored_memo,))
            if auto_commit:
                self.conn.commit()
            logger.info("Set the project memo")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "set_memo", "Failed to set memo")
        return {
            "target_type": "project",
            "target_id": None,
            "label": "project",
            "memo": public_memo,
            "cleared": public_memo == "",
        }

    def check_add_journal_entry(self, name: str, entry: str, owner: str
                                ) -> Dict[str, str]:
        """`add_journal_entry`'s checks, which only read (v0.15.1): the
        name, the entry as text and its length, the owner, a name in
        use. `add_journal_entry` calls it first; the tool calls it again
        on the write connection under SQLite's write lock, before the
        backup's database is copied, so that a refusal leaves no backup.

        Returns:
            The name and the entry as the write stores them: the name
            without its outer spaces, the entry's public part

        Raises:
            ValueError: the refusal, in `add_journal_entry`'s words
            RuntimeError: a read that failed
        """
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")
        name = name.strip()
        # QualCoder's journal-name charset: letters, digits, underscore,
        # space, hyphen (journals.py:662 and :787; memos-journals.md §6.4).
        # Enforce it
        # so MCP journals are GUI-editable. The letters are A to Z alone
        # (JOURNAL_NAME_RE is ASCII), as the refusal says since v0.15.5
        # (the claims audit's point 24), where it said "letters"
        if not JOURNAL_NAME_RE.match(name):
            raise ValueError(
                "journal name may contain only letters A to Z without "
                "accents, digits, spaces, underscores and hyphens"
            )
        _reject_if_too_long(name, "name", max_length=MAX_STRING_LENGTH)
        if not isinstance(entry, str):
            raise ValueError("entry must be a string")
        # Journals routinely exceed 10k chars; reject over-length rather than
        # silently truncate (memos-journals.md §6.7)
        _reject_if_too_long(entry, "entry")
        # Memo privacy ('#####'): journal entries follow the same
        # convention as memos on read, so AI-written entries are reduced
        # to their public part too - the AI can never author journal text
        # it cannot later read back
        entry = extract_ai_memo(entry)
        if not owner or not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner must be a non-empty string")

        # App-side duplicate pre-check (journal has unique(name) in the real
        # v14 schema; this also protects on schemas that lack the constraint)
        try:
            existing = self.conn.execute(
                "SELECT jid FROM journal WHERE name = ?", (name,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "add_journal_entry",
                               "Failed to add journal entry")
        if existing:
            raise ValueError(f"A journal entry named '{name}' already exists")
        return {"name": name, "entry": entry}

    def add_journal_entry(
        self,
        name: str,
        entry: str,
        owner: str,
        auto_commit: bool = True
    ) -> Dict[str, Any]:
        """Add a research journal entry.

        Args:
            name: Journal entry name/title (must be unique; journal has
                  unique(name))
            entry: The journal text (jentry)
            owner: Coder name for attribution
            auto_commit: Commit immediately (default True)

        Returns:
            Dict with the new entry's id, name and date

        Raises:
            ValueError: If validation fails or the name already exists
            RuntimeError: If database is read-only or the insert fails
        """
        self._require_write_access()
        checked = self.check_add_journal_entry(name, entry, owner)
        name, entry = checked["name"], checked["entry"]

        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            cursor = self.conn.execute(
                "INSERT INTO journal (name, jentry, date, owner) "
                "VALUES (?, ?, ?, ?)",
                (name, entry, date_str, owner)
            )
            if auto_commit:
                self.conn.commit()
            jid = cursor.lastrowid
            logger.info("Added journal entry: jid=%s", jid)
        except sqlite3.IntegrityError as e:
            self._rollback_own_transaction(auto_commit)
            if "unique" in str(e).lower():
                raise ValueError(
                    f"A journal entry named '{name}' already exists"
                ) from None
            raise RuntimeError(
                f"Failed to add journal entry: "
                f"{sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            self._rollback_own_transaction(auto_commit)
            _raise_query_error(e, "add_journal_entry",
                               "Failed to add journal entry")

        return {"id": jid, "name": name, "date": date_str, "owner": owner}

    # ========================================================================
    # CODEBOOK WRITE OPERATIONS (non-destructive)
    # ========================================================================

    def _get_code_row(self, code_id: int):
        row = self.conn.execute(
            "SELECT cid, name, catid, color FROM code_name WHERE cid = ?",
            (code_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Code ID {code_id} does not exist")
        return row

    def _get_category_row(self, category_id: int):
        row = self.conn.execute(
            "SELECT catid, name, supercatid FROM code_cat WHERE catid = ?",
            (category_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Category ID {category_id} does not exist")
        return row

    def check_category_exists(self, category_id: int) -> None:
        """Refuse a category id that names no category, in the words the
        write methods use (v0.15.1): a tool that resolved a category's
        name before any lock looks its id up again under SQLite's write
        lock, before its backup's database is copied, so a category
        removed meanwhile is refused with no backup."""
        self._get_category_row(category_id)

    def rename_code(self, code_id: int, new_name: str,
                    auto_commit: bool = True) -> Dict[str, Any]:
        """Rename a code (code_name.name, unique among codes).

        Exact-name collision check only; the case-insensitive rule (owner
        ruling X2) is applied by the tool layer before this is reached.
        """
        self._require_write_access()
        code_id = validate_id(code_id, "code_id")
        new_name = normalize_name(new_name)
        if not new_name:
            raise ValueError("new_name must be a non-empty string")
        validate_string(new_name, "new_name")
        try:
            old = self._get_code_row(code_id)
            # Pre-check the unique(name) collision (code-edits.md gotcha #14):
            # QualCoder relies on an app-side pre-check, not the DB exception.
            clash = self.conn.execute(
                "SELECT cid FROM code_name WHERE name = ? AND cid <> ?",
                (new_name, code_id)
            ).fetchone()
            if clash:
                raise ValueError(f"A code named '{new_name}' already exists")
            self.conn.execute(
                "UPDATE code_name SET name = ? WHERE cid = ?",
                (new_name, code_id)
            )
            if auto_commit:
                self.conn.commit()
            # The id only (v0.13): the host keeps this log on disk.
            logger.info(f"Renamed code {code_id}")
        except sqlite3.IntegrityError as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            if "unique" in str(e).lower():
                raise ValueError(f"A code named '{new_name}' already exists") from None
            raise RuntimeError(
                f"Failed to rename code: {sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "rename_code", "Failed to rename code")
        return {"code_id": code_id, "old_name": old["name"], "new_name": new_name}

    def recolor_code(self, code_id: int, color: str,
                     auto_commit: bool = True) -> Dict[str, Any]:
        """Set a code's colour (strict #RRGGBB, snapped onto the palette).

        The stored value is the nearest QualCoder palette colour to the
        request (snap_to_palette); new_color in the result is that value.
        """
        self._require_write_access()
        code_id = validate_id(code_id, "code_id")
        color = snap_to_palette(validate_color(color))
        try:
            old = self._get_code_row(code_id)
            self.conn.execute(
                "UPDATE code_name SET color = ? WHERE cid = ?", (color, code_id)
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Recoloured code {code_id} -> {color}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "recolor_code", "Failed to recolour code")
        return {"code_id": code_id, "name": old["name"],
                "old_color": old["color"], "new_color": color}

    # ------------------------------------------------------------------
    # Sub-code hierarchy helpers (v16+ code_name.supercid; master parity)
    # ------------------------------------------------------------------

    def _supercid_children(self) -> Dict[int, List[int]]:
        """parent cid -> child cids map; empty when supercid is absent."""
        caps = getattr(self, "capabilities", None)
        if caps is None or not caps.has_supercid:
            return {}
        children: Dict[int, List[int]] = {}
        for row in self.conn.execute(
                "SELECT cid, supercid FROM code_name "
                "WHERE supercid IS NOT NULL").fetchall():
            children.setdefault(row[1], []).append(row[0])
        return children

    def code_is_descendant(self, candidate_cid: int,
                           ancestor_cid: int) -> bool:
        """True if candidate is the ancestor itself or one of its
        transitive sub-codes (upstream code_tree.py:619-641; cycle-safe)."""
        if candidate_cid == ancestor_cid:
            return True
        children = self._supercid_children()
        stack = list(children.get(ancestor_cid, []))
        seen = set()
        while stack:
            cid = stack.pop()
            if cid == candidate_cid:
                return True
            if cid in seen:
                continue
            seen.add(cid)
            stack.extend(children.get(cid, []))
        return False

    # ------------------------------------------------------------------
    # Collateral: whose work a cascade would take with it (v0.12 B2, D3 3.7)
    # ------------------------------------------------------------------

    def collateral_for_cids(self, cids: Sequence[int],
                            ai_coder_names: Sequence[str],
                            row_owner: Optional[str] = None,
                            row_owner_key: str = "code_row_owner",
                            discarded_cid_pair: Optional[Tuple[int, int]] = None
                            ) -> Dict[str, Any]:
        """Whose codings a cascade over `cids` would remove.

        A preview that says "20 codings" does not tell the researcher
        whether those are theirs, this server's, or a colleague's, and
        that is the question that decides whether the operation is
        acceptable. Per-owner counts come from the VISIBLE source, so
        hidden coders are never enumerated by name; their rows are
        counted once, anonymously, through `_hidden_codings_affected`,
        which stays fail-closed.

        `ai_coder_names` is the caller's set of names this server treats
        as its own work (the one helper of H3, resolved in the server
        layer); rows under those names are folded into `ai_owned_codings`
        and never appear as `by_owner` entries.

        `by_owner` NAMES coders, so it reads from `_naming_source`, which
        re-reads the declaration per call the way the flagship's own
        preview does (fix round 3, B3).
        """
        ai_names = set(ai_coder_names)
        tables = (("code_text", "code_text_visible", "text"),
                  ("code_av", "code_av_visible", "av"),
                  ("code_image", "code_image_visible", "image"))
        per_owner: Dict[str, Dict[str, int]] = {}
        visible_total = 0
        if cids:
            marks = ",".join("?" for _ in cids)
            for base, view, label in tables:
                source = self._naming_source(base, view)
                try:
                    rows = self.conn.execute(
                        f"SELECT owner, COUNT(*) AS n FROM {source} "
                        f"WHERE cid IN ({marks}) GROUP BY owner",
                        tuple(cids)).fetchall()
                except sqlite3.Error as e:
                    _raise_query_error(
                        e, "collateral_for_cids",
                        "Could not read whose codings this operation would "
                        "affect; nothing was changed")
                for row in rows:
                    owner = row["owner"] or ""
                    entry = per_owner.setdefault(
                        owner, {"owner": owner, "codings": 0, "text": 0,
                                "av": 0, "image": 0})
                    entry[label] += int(row["n"])
                    entry["codings"] += int(row["n"])
                    visible_total += int(row["n"])

        hidden = None
        if cids:
            marks = ",".join("?" for _ in cids)
            hidden = self._hidden_codings_affected(f"cid IN ({marks})",
                                                   list(cids))
        elif self._visibility_is_declared_now():
            hidden = 0

        ai_owned = sum(e["codings"] for o, e in per_owner.items()
                       if o in ai_names)
        total_affected = visible_total + (hidden or 0)
        by_owner = sorted(
            (dict(e) for o, e in per_owner.items() if o not in ai_names),
            key=lambda e: (-e["codings"], e["owner"]))
        for entry in by_owner:
            if entry["owner"] == KNOWN_AI_ASSISTANT_OWNER:
                # A heuristic label, not a fact about who typed: rows
                # under QualCoder 4.0's own assistant string that this
                # project has not adopted as its own AI name.
                entry["known_ai_assistant"] = True
        block: Dict[str, Any] = {
            "ai_coder_names": list(ai_coder_names),
            "ai_owned_codings": ai_owned,
            "other_owned_codings": max(0, total_affected - ai_owned),
            "by_owner": by_owner[:20],
        }
        if len(by_owner) > 20:
            block["more_owners"] = len(by_owner) - 20
        if hidden is not None:
            block["hidden_coder_codings"] = hidden
        if row_owner is not None:
            block[row_owner_key] = self._mask_hidden_owner(row_owner)
        if discarded_cid_pair is not None:
            block["discarded_by_owner"] = self._discarded_by_owner(
                *discarded_cid_pair)
        return block

    def _mask_hidden_owner(self, owner: Optional[str]) -> Optional[str]:
        """A code or category row's owner, masked when that coder is hidden.

        QualCoder's visibility views cover codings and annotations only
        (app.py:1517-1560), so a hidden coder's name can legitimately
        appear as a code owner in QualCoder's own tree, and `list_codes`
        still returns it. This NEW block is more careful than that: it
        reports "(hidden coder)" rather than the name (ruling Q6). A
        disclosure rule, not a gate.

        Fail-closed, like every other visibility decision (F4 and the
        class it belongs to): on a project whose capability probes true
        but whose `coder_names` does not answer, who is hidden cannot be
        decided, so the mask goes ON rather than off. The permissive
        per-name read answers None there, and `None == 0` is False, so
        the name would be published instead. Masking a visible owner
        costs a label; publishing a hidden one breaches X1.
        """
        if owner is None:
            return None
        try:
            visibility = self.coder_visibility_map()
        except CoderVisibilityUnreadable:
            return "(hidden coder)"
        if visibility is None:
            return owner              # no capability: nothing is hidden
        return "(hidden coder)" if coder_is_hidden(visibility, owner) else owner

    def _discarded_by_owner(self, from_code_id: int,
                            into_code_id: int) -> List[Dict[str, Any]]:
        """Whose source codings a merge discards as duplicates.

        The discarded duplicate is the one irreversible part of a merge
        (its memo and important flag are lost), so the preview says whose
        it is. Visible owners only, by the same rule as `by_owner`, and
        from the same per-call source.
        """
        source = self._naming_source("code_text", "code_text_visible")
        try:
            rows = self.conn.execute(
                f"SELECT s.owner AS owner, COUNT(*) AS n FROM {source} s "
                f"WHERE s.cid = ? AND EXISTS ("
                f"  SELECT 1 FROM {source} d WHERE d.cid = ? AND d.fid = s.fid"
                f"  AND d.pos0 = s.pos0 AND d.pos1 = s.pos1 "
                f"  AND d.owner = s.owner) GROUP BY s.owner",
                (from_code_id, into_code_id)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(
                e, "_discarded_by_owner",
                "Could not read whose codings this merge would discard; "
                "nothing was changed")
        return sorted(({"owner": r["owner"] or "", "codings": int(r["n"])}
                       for r in rows),
                      key=lambda e: (-e["codings"], e["owner"]))

    # ------------------------------------------------------------------
    # Fingerprint rows: the identity of what a preview covered (D3 3.2)
    # ------------------------------------------------------------------

    def _row_digest_rows(self, sql: str, params: Sequence[Any]) -> List[list]:
        try:
            rows = self.conn.execute(sql, tuple(params)).fetchall()
        except sqlite3.Error as e:
            _raise_query_error(
                e, "_row_digest_rows",
                "Could not read the rows this operation would affect; "
                "nothing was changed")
        return [[(v if not isinstance(v, bytes) else v.hex()) for v in row]
                for row in rows]

    def _coding_rows_for_cids(self, cids: Sequence[int]) -> Dict[str, Any]:
        """Ids, spans, ownership and memo FLAGS of the codings in scope.

        Always the BASE tables: hidden rows are inside the blast radius,
        so they must be inside the digest, or a change to one of them
        would not invalidate the token that covers it. Memo TEXT never
        enters the payload, on principle; `has_memo` and `has_private`
        are booleans (D3 3.2).
        """
        if not cids:
            return {}
        marks = ",".join("?" for _ in cids)
        mark = PERSONAL_NOTE_MARK
        params = list(cids) + [mark]
        return {
            "code_text": self._row_digest_rows(
                f"SELECT ctid, cid, fid, pos0, pos1, owner, important, "
                f"(memo IS NOT NULL AND memo != ''), "
                f"(memo IS NOT NULL AND instr(memo, ?) > 0) "
                f"FROM code_text WHERE cid IN ({marks}) ORDER BY ctid",
                [mark] + list(cids)),
            "code_av": self._row_digest_rows(
                f"SELECT avid, cid, id, pos0, pos1, owner, "
                f"(memo IS NOT NULL AND memo != ''), "
                f"(memo IS NOT NULL AND instr(memo, ?) > 0) "
                f"FROM code_av WHERE cid IN ({marks}) ORDER BY avid",
                [mark] + list(cids)),
            "code_image": self._row_digest_rows(
                f"SELECT imid, cid, id, x1, y1, width, height, owner, "
                f"(memo IS NOT NULL AND memo != ''), "
                f"(memo IS NOT NULL AND instr(memo, ?) > 0) "
                f"FROM code_image WHERE cid IN ({marks}) ORDER BY imid",
                [mark] + list(cids)),
        }

    def _code_rows_for_cids(self, cids: Sequence[int]) -> List[list]:
        if not cids:
            return []
        marks = ",".join("?" for _ in cids)
        supercid = ("supercid" if getattr(self, "capabilities", None)
                    is not None and self.capabilities.has_supercid
                    else "NULL")
        return self._row_digest_rows(
            f"SELECT cid, name, catid, {supercid}, owner, "
            f"(memo IS NOT NULL AND memo != ''), "
            f"(memo IS NOT NULL AND instr(memo, ?) > 0) "
            f"FROM code_name WHERE cid IN ({marks}) ORDER BY cid",
            [PERSONAL_NOTE_MARK] + list(cids))

    def _category_rows(self, catids: Sequence[int]) -> List[list]:
        if not catids:
            return []
        marks = ",".join("?" for _ in catids)
        return self._row_digest_rows(
            f"SELECT catid, name, supercatid, owner, "
            f"(memo IS NOT NULL AND memo != ''), "
            f"(memo IS NOT NULL AND instr(memo, ?) > 0) "
            f"FROM code_cat WHERE catid IN ({marks}) ORDER BY catid",
            [PERSONAL_NOTE_MARK] + list(catids))

    def fingerprint_rows_delete_code(self, code_id: int) -> Dict[str, Any]:
        branch = self.get_branch_cids(code_id)
        rows = {"codes": self._code_rows_for_cids(branch)}
        rows.update(self._coding_rows_for_cids(branch))
        return rows

    def fingerprint_rows_merge_codes(self, from_code_id: int,
                                     into_code_id: int) -> Dict[str, Any]:
        rows = {"source_code": self._code_rows_for_cids([from_code_id]),
                "destination_code": self._code_rows_for_cids([into_code_id])}
        rows.update(self._coding_rows_for_cids([from_code_id]))
        # The source's whole branch, which the merge carries under the
        # target (v16+): a sub-code at any depth added, renamed or moved
        # away after the preview makes the token stale instead of
        # travelling without a fresh preview (v0.14, claims audit item 9;
        # the whole branch since fix round 1, E3-S5, as delete_code's
        # fingerprint already covers).
        caps = getattr(self, "capabilities", None)
        if caps is not None and caps.has_supercid:
            below = [cid for cid in self.get_branch_cids(from_code_id)
                     if cid != from_code_id]
            rows["source_branch"] = (self._row_digest_rows(
                f"SELECT cid, name, catid, supercid FROM code_name "
                f"WHERE cid IN ({','.join('?' for _ in below)}) "
                f"ORDER BY cid", tuple(below)) if below else [])
        # The words of the source memo, which a v16+ merge carries into
        # the target's memo and a v14/v15 merge deletes: a digest of its
        # stored bytes, never the text (fingerprint_rows' principle), so
        # a memo reworded after the preview makes the token stale (fix
        # round 1, E3-S5)
        memo = self.conn.execute(
            "SELECT CAST(memo AS BLOB) FROM code_name WHERE cid = ?",
            (from_code_id,)).fetchone()
        rows["source_memo_words"] = hashlib.sha256(
            bytes(memo[0] or b"") if memo is not None else b"").hexdigest()
        rows["collisions"] = self._row_digest_rows(
            "SELECT s.ctid FROM code_text s WHERE s.cid = ? AND EXISTS ("
            "  SELECT 1 FROM code_text d WHERE d.cid = ? AND d.fid = s.fid "
            "  AND d.pos0 = s.pos0 AND d.pos1 = s.pos1 AND d.owner = s.owner)"
            " ORDER BY s.ctid", (from_code_id, into_code_id))
        return rows

    def fingerprint_rows_category(self, category_id: int,
                                  into_category_id: Optional[int] = None
                                  ) -> Dict[str, Any]:
        rows: Dict[str, Any] = {
            "category": self._category_rows([category_id]),
            "child_codes": self._row_digest_rows(
                "SELECT cid, name, catid FROM code_name WHERE catid = ? "
                "ORDER BY cid", (category_id,)),
            "child_categories": self._row_digest_rows(
                "SELECT catid, name, supercatid FROM code_cat "
                "WHERE supercatid = ? ORDER BY catid", (category_id,)),
        }
        if into_category_id is not None:
            rows["destination"] = self._category_rows([into_category_id])
        return rows

    def code_owner(self, code_id: int) -> Optional[str]:
        """The owner of one code row, or None when it does not exist."""
        try:
            row = self.conn.execute(
                "SELECT owner FROM code_name WHERE cid = ?",
                (code_id,)).fetchone()
        except sqlite3.Error:
            return None
        return row["owner"] if row else None

    def category_owner(self, category_id: int) -> Optional[str]:
        """The owner of one category row, or None when it does not exist."""
        try:
            row = self.conn.execute(
                "SELECT owner FROM code_cat WHERE catid = ?",
                (category_id,)).fetchone()
        except sqlite3.Error:
            return None
        return row["owner"] if row else None

    def begin_immediate(self) -> None:
        """Take SQLite's RESERVED lock before re-reading what we will change.

        The write connection uses the legacy transaction control with a
        five-second busy timeout (:1173-1178), so an explicit BEGIN
        IMMEDIATE either acquires the lock or fails inside the existing
        sqlite3.Error handling. Used by the token guard to close the
        window between the read-only fingerprint and the mutation (H2);
        the flagship reuses it.

        Since v0.15.1 every write takes it before its backup's database
        is copied (`server._perform_write`), so a call inside the
        transaction that started does nothing: SQLite refuses a BEGIN
        within a transaction.
        """
        self._require_write_access()
        if self.conn.in_transaction:
            return
        self.conn.execute("BEGIN IMMEDIATE")

    def get_branch_cids(self, root_cid: int) -> List[int]:
        """The code plus every transitive sub-code, read fresh from the DB
        (upstream code_tree.py:796-818; iterative, cycle-safe). On schemas
        without supercid this is just [root_cid]."""
        caps = getattr(self, "capabilities", None)
        if caps is None or not caps.has_supercid:
            return [root_cid]
        rows = self.conn.execute(
            "SELECT cid, supercid FROM code_name").fetchall()
        cids = [root_cid]
        i = 0
        while i < len(cids):
            for cid, supercid in rows:
                if supercid == cids[i] and cid not in cids:
                    cids.append(cid)
            i += 1
        return cids

    def _cleanup_graph_rows_for_cid(self, cid: int) -> None:
        """Master-parity saved-graph cleanup after a code disappears
        (code_tree.py:855-858, 1567-1570). Part of the v16+ recipe set:
        gated on the supercid probe so v14/v15 deletes stay byte-exact
        with QualCoder 3.8.2 (which leaves graph rows alone), and
        additionally guarded by table existence."""
        caps = getattr(self, "capabilities", None)
        if caps is None or not caps.has_supercid:
            return
        if caps.table_exists("gr_cdct_text_item"):
            self.conn.execute(
                "DELETE FROM gr_cdct_text_item WHERE cid = ?", (cid,))
        if caps.table_exists("gr_cdct_line_item"):
            self.conn.execute(
                "DELETE FROM gr_cdct_line_item WHERE fromcid = ? OR tocid = ?",
                (cid, cid))
        if caps.table_exists("gr_free_line_item"):
            self.conn.execute(
                "DELETE FROM gr_free_line_item WHERE fromcid = ? OR tocid = ?",
                (cid, cid))

    def _code_graph_preview(self, cids: Sequence[int]
                            ) -> Optional[Dict[str, Any]]:
        """What `_cleanup_graph_rows_for_cid` would remove for these codes.

        The same gate (v16 and later, only the tables that exist) and the
        same rows: each code's node, and every line from or to one of the
        codes, each line counted once. None when nothing on a saved graph
        is removed, as `_saved_graph_preview` answers for a category
        (v0.14, claims audit item 9: the code previews said nothing of
        these rows).
        """
        caps = getattr(self, "capabilities", None)
        if caps is None or not caps.has_supercid or not cids:
            return None
        marks = ",".join("?" for _ in cids)
        cids = list(cids)
        nodes = lines = 0
        if caps.table_exists("gr_cdct_text_item"):
            nodes = self.conn.execute(
                f"SELECT COUNT(*) FROM gr_cdct_text_item "
                f"WHERE cid IN ({marks})", cids).fetchone()[0]
        for table in ("gr_cdct_line_item", "gr_free_line_item"):
            if caps.table_exists(table):
                lines += self.conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE fromcid IN "
                    f"({marks}) OR tocid IN ({marks})",
                    cids + cids).fetchone()[0]
        if not nodes and not lines:
            return None
        return {
            "code_nodes": nodes,
            "lines": lines,
            "note": "QualCoder saved graphs: the node of each code that "
                    "goes, and every line from or to one, are removed, as "
                    "QualCoder 4.0's own delete and merge remove them.",
        }

    # A category's own rows in QualCoder's saved graphs (v0.14): its node,
    # which has no cid, and the lines that end on that node, whose cid at
    # that end is NULL. A code node and a line to a code node store the
    # code's category too (view_graph.py:2040, saved at :4959-4963 and
    # :5020-5023 at pin 9bddf17), so matching on catid alone, as master's
    # own category statements do (code_tree.py:987-989, :1425-1427),
    # would also take the nodes and lines of the codes a merge keeps.
    _CATEGORY_GRAPH_ROWS = (
        ("gr_cdct_text_item", "cid IS NULL AND catid = ?", 1),
        ("gr_cdct_line_item",
         "(fromcatid = ? AND fromcid IS NULL) OR "
         "(tocatid = ? AND tocid IS NULL)", 2),
        ("gr_free_line_item",
         "(fromcatid = ? AND fromcid IS NULL) OR "
         "(tocatid = ? AND tocid IS NULL)", 2),
    )

    def _category_graph_rows(self, catid: int,
                             delete: bool = False) -> Dict[str, int]:
        """Count, or delete, a category's own saved-graph rows.

        Same gate as `_cleanup_graph_rows_for_cid`: projects at v16 and
        later only (the supercid probe), so a v14 or v15 category delete
        or merge stays byte-exact with QualCoder 3.8.2, which cleans no
        graph row; and only the tables that exist. Returns the number of
        category nodes and lines (on both line tables) found, or removed
        when `delete` is true; both zero when the gate is shut.

        A departure from QualCoder, named: no master path deletes a
        category shallowly AND cleans its graph rows (the Code Organiser,
        the AI undo and master's MCP server clean nothing), and master's
        own category merge matches rows by catid alone, which erases the
        nodes and lines of the codes it keeps (GRAPHS_STUDY finding 5).
        Without this, QualCoder 4.0's Graph window reports "Category does
        not exist" on every load, and the next category given the same
        number silently takes over the node (finding 6).
        """
        counts = {"category_nodes": 0, "lines": 0}
        caps = getattr(self, "capabilities", None)
        if caps is None or not caps.has_supercid:
            return counts
        for table, where, n_args in self._CATEGORY_GRAPH_ROWS:
            if not caps.table_exists(table):
                continue
            args = (catid,) * n_args
            key = ("category_nodes" if table == "gr_cdct_text_item"
                   else "lines")
            if delete:
                cur = self.conn.execute(
                    f"DELETE FROM {table} WHERE {where}", args)
                counts[key] += max(0, cur.rowcount)
            else:
                counts[key] += self.conn.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE {where}",
                    args).fetchone()[0]
        return counts

    def _saved_graph_preview(self, catid: int) -> Optional[Dict[str, Any]]:
        """The preview's word on saved graphs, or None when nothing on a
        saved graph is removed (no rows, or a v14/v15 project)."""
        counts = self._category_graph_rows(catid)
        if not counts["category_nodes"] and not counts["lines"]:
            return None
        return {
            **counts,
            "note": "QualCoder saved graphs: the category's own node and "
                    "the lines that end on it are removed, so QualCoder's "
                    "Graph window does not report a missing category on "
                    "every load. The category's codes, their nodes and "
                    "their lines stay on the graphs.",
        }

    def move_code_to_category(self, code_id: int,
                              category_id: Optional[int],
                              auto_commit: bool = True) -> Dict[str, Any]:
        """Move a code into a category (or None = uncategorised)."""
        self._require_write_access()
        code_id = validate_id(code_id, "code_id")
        if category_id is not None:
            category_id = validate_id(category_id, "category_id")
        old_parent = None
        try:
            old = self._get_code_row(code_id)
            if category_id is not None:
                self._get_category_row(category_id)  # existence check
            caps = getattr(self, "capabilities", None)
            if caps is not None and caps.has_supercid:
                # The parent code this move detaches it from, named in
                # the result (v0.14, claims audit item 19)
                old_parent = self.conn.execute(
                    "SELECT p.cid, p.name FROM code_name c "
                    "JOIN code_name p ON c.supercid = p.cid "
                    "WHERE c.cid = ?", (code_id,)).fetchone()
                # S2: parent pointers are mutually exclusive; every move
                # writes BOTH in one statement (upstream code_tree.py:
                # 1235/1245; open-time repair would otherwise DISCARD our
                # catid on a sub-code, __main__.py:2380-2381)
                self.conn.execute(
                    "UPDATE code_name SET catid = ?, supercid = NULL "
                    "WHERE cid = ?",
                    (category_id, code_id)
                )
            else:
                self.conn.execute(
                    "UPDATE code_name SET catid = ? WHERE cid = ?",
                    (category_id, code_id)
                )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Moved code {code_id} to category {category_id}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "move_code_to_category",
                               "Failed to move code")
        return {"code_id": code_id, "name": old["name"],
                "old_category_id": old["catid"], "new_category_id": category_id,
                "old_parent_code_id": old_parent[0] if old_parent else None,
                "old_parent_code": old_parent[1] if old_parent else None}

    def add_category(self, name: str, owner: str,
                     supercatid: Optional[int] = None,
                     memo: Optional[str] = None,
                     auto_commit: bool = True) -> Dict[str, Any]:
        """Create a code category (code_cat)."""
        self._require_write_access()
        name = normalize_name(name)
        if not name:
            raise ValueError("name must be a non-empty string")
        validate_string(name, "name")
        if not owner or not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner must be a non-empty string")
        if memo:
            validate_string(memo, "memo")
        if supercatid is not None:
            supercatid = validate_id(supercatid, "supercatid")

        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Memo privacy ('#####'): new memos are public-text only (see
        # add_coding)
        memo = extract_ai_memo(memo or "")
        try:
            if supercatid is not None:
                self._get_category_row(supercatid)  # parent must exist
            cursor = self.conn.execute(
                "INSERT INTO code_cat (name, owner, date, memo, supercatid) "
                "VALUES (?, ?, ?, ?, ?)",
                (name, owner, date_str, memo, supercatid)
            )
            if auto_commit:
                self.conn.commit()
            catid = cursor.lastrowid
            logger.info("Added category: catid=%s", catid)
        except sqlite3.IntegrityError as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            if "unique" in str(e).lower():
                raise ValueError(f"A category named '{name}' already exists") from None
            raise RuntimeError(
                f"Failed to add category: {sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "add_category", "Failed to add category")
        return {"id": catid, "name": name, "supercatid": supercatid}

    def rename_category(self, category_id: int, new_name: str,
                        auto_commit: bool = True) -> Dict[str, Any]:
        """Rename a category (code_cat.name, unique among categories).

        Exact-name collision check only; the case-insensitive rule (owner
        ruling X2) is applied by the tool layer before this is reached.
        """
        self._require_write_access()
        category_id = validate_id(category_id, "category_id")
        new_name = normalize_name(new_name)
        if not new_name:
            raise ValueError("new_name must be a non-empty string")
        validate_string(new_name, "new_name")
        try:
            old = self._get_category_row(category_id)
            # Pre-check the global, case-sensitive unique(name) collision
            # (category-tree.md §2, gotcha #3)
            clash = self.conn.execute(
                "SELECT catid FROM code_cat WHERE name = ? AND catid <> ?",
                (new_name, category_id)
            ).fetchone()
            if clash:
                raise ValueError(f"A category named '{new_name}' already exists")
            self.conn.execute(
                "UPDATE code_cat SET name = ? WHERE catid = ?",
                (new_name, category_id)
            )
            if auto_commit:
                self.conn.commit()
            # The id only (v0.13): the host keeps this log on disk.
            logger.info(f"Renamed category {category_id}")
        except sqlite3.IntegrityError as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            if "unique" in str(e).lower():
                raise ValueError(f"A category named '{new_name}' already exists") from None
            raise RuntimeError(
                f"Failed to rename category: "
                f"{sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "rename_category", "Failed to rename category")
        return {"category_id": category_id, "old_name": old["name"],
                "new_name": new_name}

    def would_create_category_cycle(self, category_id: int,
                                    new_supercatid: Optional[int]) -> bool:
        """Check whether reparenting category_id under new_supercatid cycles.

        QualCoder's coding-tree move guards only the direct self-loop and its
        open-time hygiene never detects cycles (category-tree.md §3a/§5), so a
        reparent can silently make categories and all their codes vanish from
        the tree. This is the full id-based ancestor walk QualCoder lacks
        (category-tree.md §7).
        """
        if new_supercatid is None:
            return False  # top level is always safe
        if new_supercatid == category_id:
            return True  # direct self-loop
        ancestor = new_supercatid
        seen: set = set()
        while ancestor is not None:
            if ancestor == category_id:
                return True  # walking up reaches the moved node -> cycle
            if ancestor in seen:
                return True  # already-corrupt data: treat as unsafe
            seen.add(ancestor)
            row = self.conn.execute(
                "SELECT supercatid FROM code_cat WHERE catid = ?", (ancestor,)
            ).fetchone()
            if row is None:
                return False  # dangling parent -> not a cycle
            ancestor = row[0]
        return False

    def move_category(self, category_id: int,
                      new_supercatid: Optional[int],
                      auto_commit: bool = True) -> Dict[str, Any]:
        """Reparent a category (set supercatid), refusing any cycle.

        new_supercatid=None moves the category to the top level.
        """
        self._require_write_access()
        category_id = validate_id(category_id, "category_id")
        if new_supercatid is not None:
            new_supercatid = validate_id(new_supercatid, "new_supercatid")
        try:
            old = self._get_category_row(category_id)
            if new_supercatid is not None:
                self._get_category_row(new_supercatid)  # parent must exist
            if self.would_create_category_cycle(category_id, new_supercatid):
                raise ValueError(CATEGORY_CYCLE_REFUSAL)
            self.conn.execute(
                "UPDATE code_cat SET supercatid = ? WHERE catid = ?",
                (new_supercatid, category_id)
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Moved category {category_id} under {new_supercatid}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "move_category", "Failed to move category")
        return {"category_id": category_id, "name": old["name"],
                "old_supercatid": old["supercatid"],
                "new_supercatid": new_supercatid}

    # ---- Destructive codebook ops (preview counts + guarded mutations) ----

    def preview_merge_codes(self, from_code_id: int,
                            into_code_id: int) -> Dict[str, Any]:
        """Count what a merge would move/discard (read-only preview)."""
        from_code_id = validate_id(from_code_id, "from_code_id")
        into_code_id = validate_id(into_code_id, "into_code_id")
        if from_code_id == into_code_id:
            raise ValueError("Cannot merge a code into itself")
        # S3 cycle guard (v16+): merging into one of the source's own
        # descendant sub-codes would orphan the chain (upstream refuses,
        # code_tree.py:1505-1510). No-op on schemas without supercid.
        if self.code_is_descendant(into_code_id, from_code_id):
            raise ValueError(
                "Cannot merge a code into itself or one of its own "
                "sub-codes")
        src = self._get_code_row(from_code_id)
        dest = self._get_code_row(into_code_id)
        text_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_text WHERE cid = ?", (from_code_id,)
        ).fetchone()[0]
        av_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_av WHERE cid = ?", (from_code_id,)
        ).fetchone()[0]
        img_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_image WHERE cid = ?", (from_code_id,)
        ).fetchone()[0]
        # Collisions: source text codings the destination already has at the
        # same (fid,pos0,pos1,owner) — these source rows are DISCARDED
        collisions = self.conn.execute(
            "SELECT COUNT(*) FROM code_text s WHERE s.cid = ? AND EXISTS ("
            "  SELECT 1 FROM code_text d WHERE d.cid = ? AND d.fid = s.fid "
            "  AND d.pos0 = s.pos0 AND d.pos1 = s.pos1 AND d.owner = s.owner)",
            (from_code_id, into_code_id)
        ).fetchone()[0]
        preview = {
            "from_code": {"id": from_code_id, "name": src["name"]},
            "into_code": {"id": into_code_id, "name": dest["name"]},
            "text_codings_reassigned": text_n - collisions,
            "text_codings_discarded_as_duplicates": collisions,
            "av_codings_reassigned": av_n,
            "image_codings_reassigned": img_n,
        }
        # S-P2 (c): private notes this merge REMOVES, count only: the
        # discarded duplicate codings, plus the source code's own memo on
        # schemas where it is not carried into the target (v14/v15; on
        # v16+ the provenance block carries it whole)
        private_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_text s WHERE s.cid = ? "
            "AND s.memo IS NOT NULL AND instr(s.memo, ?) > 0 AND EXISTS ("
            "  SELECT 1 FROM code_text d WHERE d.cid = ? AND d.fid = s.fid "
            "  AND d.pos0 = s.pos0 AND d.pos1 = s.pos1 AND d.owner = s.owner)",
            (from_code_id, PERSONAL_NOTE_MARK, into_code_id)
        ).fetchone()[0]
        caps = getattr(self, "capabilities", None)
        if not (caps is not None and caps.has_supercid):
            private_n += self._count_private_notes(
                "code_name", "cid = ?", (from_code_id,))
        preview["private_notes_affected"] = int(private_n)
        # Tier 2: source codings owned by hidden coders that this merge
        # reassigns or discards (4.0 projects only), count only
        hidden = self._hidden_codings_affected("cid = ?", (from_code_id,))
        if hidden is not None:
            preview["hidden_coder_codings_affected"] = hidden
        preview.update(self._merge_codes_codebook_preview(
            from_code_id, src, dest, caps))
        return preview

    def _merge_codes_codebook_preview(self, from_code_id: int, src, dest,
                                      caps) -> Dict[str, Any]:
        """What a code merge does to the codebook, besides the codings.

        v0.14, claims audit item 9: the preview listed the codings and
        their owners only, while the merge also changes the codebook. On
        a v16+ project (QualCoder 4.0) it appends the source code's memo,
        private section included, to the target's memo under a provenance
        line, moves the source's sub-codes under the target and removes
        the source's saved-graph rows; on a v14/v15 project (3.8.2) the
        source code's memo goes with its row. Both are QualCoder's own
        behaviour (master code_tree.py:1521-1570 at 9bddf17; qc382
        code_text.py:2772-2820), kept and now said. Memo text is never
        quoted: only whether there is one.
        """
        memo_row = self.conn.execute(
            "SELECT memo FROM code_name WHERE cid = ?",
            (from_code_id,)).fetchone()
        has_memo = bool(memo_row is not None
                        and (memo_row[0] or "").strip())
        carried = caps is not None and bool(caps.has_supercid)
        out: Dict[str, Any] = {
            "source_memo_carried_to_target": carried,
            "source_code_has_memo": has_memo,
        }
        if carried:
            note = (f"The target code's memo changes: a line "
                    f"'[Merged from code: {src['name']}, Coder: ..., "
                    f"Merger date: ...]' naming the source code, its "
                    f"owner and the date is added to the memo of "
                    f"'{dest['name']}'")
            note += (", followed by the source code's whole memo, its "
                     "'#####' private section included (which stays "
                     "private)" if has_memo else
                     " (the source code has no memo to carry)")
            note += (". It lands before any private section the target "
                     "has.")
            subcodes = [
                {"id": r[0], "name": r[1]} for r in self.conn.execute(
                    "SELECT cid, name FROM code_name WHERE supercid = ? "
                    "ORDER BY name, cid", (from_code_id,)).fetchall()]
            out["subcodes_moved_to_target"] = subcodes
            if subcodes:
                out["subcodes_note"] = (
                    f"{len(subcodes)} sub-code(s) of '{src['name']}' move "
                    f"under '{dest['name']}', with their own sub-codes; "
                    f"their codings stay theirs.")
            graphs = self._code_graph_preview([from_code_id])
            if graphs is not None:
                out["saved_graph_rows_removed"] = graphs
        elif has_memo:
            note = ("On this project's older schema (from before "
                    "sub-codes) the source code's memo is deleted with its "
                    "row; the backup made first keeps a copy. Copy "
                    "anything you need from it before the merge.")
        else:
            note = "The source code has no memo; nothing is carried."
        out["source_memo_note"] = note
        return out

    def merge_codes(self, from_code_id: int, into_code_id: int,
                    auto_commit: bool = True) -> Dict[str, Any]:
        """Merge one code into another (code-edits.md §6).

        Lossy BY DESIGN, matching QualCoder exactly: on a code_text UNIQUE
        (cid,fid,pos0,pos1,owner) collision the destination row wins untouched
        and the source row is DELETED (no memo-concat, no important OR-ing).
        code_av/code_image have no unique constraint and are reassigned
        unconditionally (no dedup; true duplicates can result, as upstream).
        The source code_name row is deleted last. One atomic transaction.
        """
        self._require_write_access()
        preview = self.preview_merge_codes(from_code_id, into_code_id)
        try:
            # 1. code_text: pre-delete colliders (destination wins), then
            #    bulk-reassign the survivors. Set-based equivalent of
            #    QualCoder's per-row try/except loop (code-edits.md §6.8).
            self.conn.execute(
                "DELETE FROM code_text WHERE cid = ? AND EXISTS ("
                "  SELECT 1 FROM code_text d WHERE d.cid = ? "
                "  AND d.fid = code_text.fid AND d.pos0 = code_text.pos0 "
                "  AND d.pos1 = code_text.pos1 AND d.owner = code_text.owner)",
                (from_code_id, into_code_id)
            )
            self.conn.execute(
                "UPDATE code_text SET cid = ? WHERE cid = ?",
                (into_code_id, from_code_id)
            )
            # 2 & 3. code_av / code_image: no unique constraint -> reassign
            #        unconditionally (no dedup, matching QualCoder)
            self.conn.execute(
                "UPDATE code_av SET cid = ? WHERE cid = ?",
                (into_code_id, from_code_id)
            )
            self.conn.execute(
                "UPDATE code_image SET cid = ? WHERE cid = ?",
                (into_code_id, from_code_id)
            )
            # 4 (v16+). Master-parity extras, gated on the supercid probe:
            #    reparent the source's sub-codes onto the target (S3, no
            #    orphans: code_tree.py:1564-1566), append the provenance
            #    block to the target memo (code_tree.py:1521-1538), and
            #    clean saved-graph rows for the dead cid. On v14/v15 the
            #    3.8.2-parity recipe stays byte-exact (no memo concat).
            caps = getattr(self, "capabilities", None)
            subcodes_reparented = 0
            provenance_memo_added = False
            if caps is not None and caps.has_supercid:
                cur = self.conn.execute(
                    "UPDATE code_name SET supercid = ?, catid = NULL "
                    "WHERE supercid = ?",
                    (into_code_id, from_code_id))
                subcodes_reparented = cur.rowcount
                source_row = self.conn.execute(
                    "SELECT name, memo, owner FROM code_name WHERE cid = ?",
                    (from_code_id,)).fetchone()
                target_memo_row = self.conn.execute(
                    "SELECT memo FROM code_name WHERE cid = ?",
                    (into_code_id,)).fetchone()
                if source_row is not None and target_memo_row is not None:
                    merge_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    source_memo = (source_row["memo"] or "").strip()
                    # The name and owner components carry no privacy
                    # semantics, so a '#####' inside them is neutralized
                    # before it can plant a private zone in the target
                    # (S-M1). Only the source MEMO may legitimately carry
                    # the marker.
                    block = (f"\n\n[Merged from code: "
                             f"{neutralize_marker(source_row['name'])}, "
                             f"Coder: {neutralize_marker(source_row['owner'])}, "
                             f"Merger date: {merge_date}]")
                    if source_memo:
                        block += f"\n{source_memo}"
                    # Memo privacy ('#####'): the provenance block lands in
                    # the TARGET memo's public zone, before any private
                    # suffix, which survives verbatim at the end. Without a
                    # suffix this is byte-identical to the 3.8.2/master
                    # parity recipe. The source memo travels whole (its own
                    # suffix included, so nothing private is destroyed);
                    # any marker it carries keeps everything after it
                    # hidden from AI reads. Recipe shared with
                    # merge_category (_append_provenance_block).
                    new_memo = _append_provenance_block(
                        target_memo_row["memo"], block)
                    self.conn.execute(
                        "UPDATE code_name SET memo = ? WHERE cid = ?",
                        (new_memo, into_code_id))
                    provenance_memo_added = True
                self._cleanup_graph_rows_for_cid(from_code_id)
            # 5. delete the merged-away code definition
            self.conn.execute(
                "DELETE FROM code_name WHERE cid = ?", (from_code_id,)
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Merged code {from_code_id} into {into_code_id}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "merge_codes", "Failed to merge codes")
        result = {"merged": True, **preview}
        if subcodes_reparented:
            result["subcodes_reparented_to_target"] = subcodes_reparented
        if provenance_memo_added:
            result["provenance_memo_added"] = True
        return result

    def preview_delete_code(self, code_id: int) -> Dict[str, Any]:
        """Count the coded data a code delete would destroy (read-only).

        On v16+ (supercid probe) the preview always reports the WHOLE
        BRANCH: the code plus every transitive sub-code, and coding counts
        over all branch cids, so the confirm gate never undercounts the
        blast radius (S4; upstream get_branch_cids code_tree.py:796-818).
        """
        code_id = validate_id(code_id, "code_id")
        code = self._get_code_row(code_id)
        branch = self.get_branch_cids(code_id)
        marks = ",".join("?" * len(branch))
        text_n = self.conn.execute(
            f"SELECT COUNT(*) FROM code_text WHERE cid IN ({marks})", branch
        ).fetchone()[0]
        av_n = self.conn.execute(
            f"SELECT COUNT(*) FROM code_av WHERE cid IN ({marks})", branch
        ).fetchone()[0]
        img_n = self.conn.execute(
            f"SELECT COUNT(*) FROM code_image WHERE cid IN ({marks})", branch
        ).fetchone()[0]
        preview = {
            "code": {"id": code_id, "name": code["name"]},
            "text_codings_to_delete": text_n,
            "av_codings_to_delete": av_n,
            "image_codings_to_delete": img_n,
            "total_codings_to_delete": text_n + av_n + img_n,
        }
        # S-P2 (c): how many rows about to die carry a '#####' private
        # note (the code rows themselves plus every coding), count only
        where = f"cid IN ({marks})"
        preview["private_notes_affected"] = sum(
            self._count_private_notes(t, where, branch)
            for t in ("code_name", "code_text", "code_av", "code_image"))
        # Tier 2: how many of the codings belong to hidden coders (on
        # projects with the coder-visibility capability), count only,
        # never names
        hidden = self._hidden_codings_affected(where, branch)
        if hidden is not None:
            preview["hidden_coder_codings_affected"] = hidden
        graphs = self._code_graph_preview(branch)
        if graphs is not None:
            preview["saved_graph_rows_removed"] = graphs
        if len(branch) > 1:
            names = self.conn.execute(
                f"SELECT name FROM code_name WHERE cid IN ({marks}) "
                f"AND cid != ?", branch + [code_id]).fetchall()
            preview["subcode_count"] = len(branch) - 1
            preview["subcodes"] = sorted(r[0] for r in names)
            preview["note"] = (
                f"{len(branch) - 1} sub-code(s) hang under this code. "
                f"Deleting deletes the whole branch and all its codings "
                f"with one approval: this preview's token covers every "
                f"code of the branch, so approving this preview approves "
                f"the branch. Move the sub-codes first if they are "
                f"needed.")
        return preview

    def delete_code(self, code_id: int, cascade: bool = False,
                    auto_commit: bool = True) -> Dict[str, Any]:
        """Delete a code AND all its codings (code-edits.md §7; S4 on v16+).

        Bulk data destruction, matching QualCoder: removes the code_name row
        plus every code_text/code_av/code_image row for the cid. On v16+
        (supercid probe), a code with sub-codes is REFUSED unless
        cascade=True, which then deletes the WHOLE BRANCH and its codings
        in one transaction exactly as upstream (code_tree.py:820-883),
        including saved-graph row cleanup per deleted cid. No delete may
        ever leave a dangling supercid. recently_used_codes is left alone
        (W14: no project-table writes; QualCoder self-heals). Categories,
        annotations and case links are never touched. Atomic.
        """
        self._require_write_access()
        preview = self.preview_delete_code(code_id)
        branch = self.get_branch_cids(code_id)
        if len(branch) > 1 and not cascade:
            raise ValueError(SUBCODES_NEED_CASCADE.format(
                count=len(branch) - 1))
        try:
            for cid in branch:
                self.conn.execute("DELETE FROM code_text WHERE cid = ?", (cid,))
                self.conn.execute("DELETE FROM code_av WHERE cid = ?", (cid,))
                self.conn.execute("DELETE FROM code_image WHERE cid = ?", (cid,))
                self.conn.execute("DELETE FROM code_name WHERE cid = ?", (cid,))
                self._cleanup_graph_rows_for_cid(cid)
            if auto_commit:
                self.conn.commit()
            logger.info(f"Deleted code branch {branch} and its codings")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "delete_code", "Failed to delete code")
        result = {"deleted": True, **preview}
        if len(branch) > 1:
            result["branch_deleted"] = True
        return result

    def preview_delete_category(self, category_id: int) -> Dict[str, Any]:
        """Count what a category delete would reparent (read-only)."""
        category_id = validate_id(category_id, "category_id")
        cat = self._get_category_row(category_id)
        codes_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_name WHERE catid = ?", (category_id,)
        ).fetchone()[0]
        subcats_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_cat WHERE supercatid = ?", (category_id,)
        ).fetchone()[0]
        preview = {
            "category": {"id": category_id, "name": cat["name"]},
            "codes_moved_to_top_level": codes_n,
            "subcategories_moved_to_top_level": subcats_n,
            # S-P2 (c): the only row removed is the category itself
            "private_notes_affected": self._count_private_notes(
                "code_cat", "catid = ?", (category_id,)),
            "note": "Deleting a category removes the category alone: "
                    "its codes and direct sub-categories move to the top "
                    "level (never deleted, never reparented to a "
                    "grandparent). Coded data is untouched.",
        }
        graphs = self._saved_graph_preview(category_id)
        if graphs is not None:
            preview["saved_graph_rows_removed"] = graphs
        if self._visibility_is_declared_now():
            # No coding rows are touched, so none of a hidden coder's
            preview["hidden_coder_codings_affected"] = 0
        return preview

    def delete_category(self, category_id: int,
                        auto_commit: bool = True) -> Dict[str, Any]:
        """Delete a category, reparenting its children to top level.

        Shallow and non-destructive to codes (category-tree.md §4): codes in
        the category get catid=NULL, direct sub-categories get
        supercatid=NULL, then the category row is deleted and a dangling-
        parent sweep runs. Coded data is never touched.
        """
        self._require_write_access()
        preview = self.preview_delete_category(category_id)
        try:
            self.conn.execute(
                "UPDATE code_name SET catid = NULL WHERE catid = ?",
                (category_id,)
            )
            self.conn.execute(
                "UPDATE code_cat SET supercatid = NULL WHERE supercatid = ?",
                (category_id,)
            )
            self.conn.execute(
                "DELETE FROM code_cat WHERE catid = ?", (category_id,)
            )
            # Safety sweep: null any now-dangling supercatid (matches
            # QualCoder's post-delete + open-time hygiene)
            self.conn.execute(
                "UPDATE code_cat SET supercatid = NULL WHERE supercatid IS "
                "NOT NULL AND supercatid NOT IN (SELECT catid FROM code_cat)"
            )
            # The category's own saved-graph rows, v16 and later (v0.14)
            self._category_graph_rows(category_id, delete=True)
            if auto_commit:
                self.conn.commit()
            logger.info(f"Deleted category {category_id}, reparented children")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "delete_category", "Failed to delete category")
        return {"deleted": True, **preview}

    # ========================================================================
    # ANNOTATIONS (v0.8 D1 — memos-journals.md §4: the memo IS the
    # annotation; no empty state exists)
    # ========================================================================

    def list_annotations(self) -> List[Dict[str, Any]]:
        """Every annotation, as stored (the REFI-QDA export's read,
        v0.15.3): from the base table, every coder's, positions unchecked
        (a row may hold NULL, which the table allows).

        Raises:
            RuntimeError: a read that failed (the busy text when the
            database is busy)
        """
        try:
            rows = self.conn.execute(
                "SELECT anid, fid, pos0, pos1, memo, owner, date "
                "FROM annotation ORDER BY anid").fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "list_annotations",
                               "Failed to retrieve the annotations")
        return [{"annotation_id": row["anid"], "file_id": row["fid"],
                 "position_start": row["pos0"], "position_end": row["pos1"],
                 "memo": row["memo"] or "", "owner": row["owner"],
                 "date": row["date"]} for row in rows]

    def get_annotation(self, annotation_id: int) -> Optional[Dict[str, Any]]:
        """Get one annotation by anid (with its file name)."""
        annotation_id = validate_id(annotation_id, "annotation_id")
        try:
            row = self.conn.execute(
                "SELECT a.anid, a.fid, a.pos0, a.pos1, a.memo, a.owner, "
                "a.date, s.name AS file_name "
                "FROM annotation a LEFT JOIN source s ON a.fid = s.id "
                "WHERE a.anid = ?", (annotation_id,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "get_annotation",
                               "Failed to retrieve annotation")
        if not row:
            return None
        return {
            "annotation_id": row["anid"],
            "file_id": row["fid"],
            "file_name": row["file_name"],
            "position_start": row["pos0"],
            "position_end": row["pos1"],
            # REFI-born rows can carry '' or NULL memos (cases-attributes.md
            # §7.5) — tolerate on read; our writers never create them
            "memo": row["memo"] or "",
            "owner": row["owner"],
            "date": row["date"],
        }

    def check_add_annotation(self, file_id: int, start_pos: int,
                             end_pos: int, memo: str, owner: str
                             ) -> Dict[str, Any]:
        """`add_annotation`'s checks, which only read (v0.15.1): the
        note, the owner, the positions, the file and its text, a span
        past the end, and an annotation already there or overlapping.
        `add_annotation` calls it first; the tool calls it again on the
        write connection under SQLite's write lock, before the backup's
        database is copied, so that a refusal leaves no backup.

        Returns:
            What the write uses: the file's id and name, its text, and
            the note's public part

        Raises:
            ValueError: the refusal, in `add_annotation`'s words
            RuntimeError: a read that failed
        """
        file_id = validate_id(file_id, "file_id")
        if not isinstance(memo, str) or not memo.strip():
            raise ValueError(
                "memo must be a non-empty string: an annotation is its "
                "note, so there is no empty annotation"
            )
        _reject_if_too_long(memo, "memo")
        # Memo privacy ('#####'): new memos are public-text only (see
        # add_coding). An annotation must still have text after that.
        memo = extract_ai_memo(memo)
        if not memo.strip():
            raise ValueError(
                "annotation text is empty after removing the '#####' "
                "private-note marker: text from the marker onward is "
                "reserved for the researcher's own notes and is never "
                "written by AI tools"
            )
        if not owner or not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner must be a non-empty string")
        if (not isinstance(start_pos, int) or isinstance(start_pos, bool)
                or not isinstance(end_pos, int) or isinstance(end_pos, bool)):
            raise ValueError("start_pos and end_pos must be integers")
        if start_pos < 0 or end_pos <= start_pos:
            raise ValueError(
                f"positions must satisfy 0 <= start_pos < end_pos, got "
                f"{start_pos}-{end_pos}"
            )

        file_content = self.get_file_content(file_id)
        if file_content is None:
            raise ValueError(f"File ID {file_id} does not exist")
        fulltext = file_content.get("content") or ""
        if not file_content.get("is_text") or not fulltext:
            raise ValueError(
                f"File ID {file_id} is not a text source with text content - "
                f"annotations attach to text spans"
            )
        if end_pos > len(fulltext):
            raise ValueError(
                f"end_pos ({end_pos}) exceeds file length ({len(fulltext)})"
            )

        try:
            # unique(fid,pos0,pos1,owner) pre-check for a clean error
            existing = self.conn.execute(
                "SELECT anid FROM annotation WHERE fid = ? AND pos0 = ? "
                "AND pos1 = ? AND owner = ?",
                (file_id, start_pos, end_pos, owner)
            ).fetchone()
            if existing:
                raise ValueError(
                    f"An annotation by '{owner}' already exists on this exact "
                    f"span (anid={existing['anid']}); edit it with "
                    f"update_annotation instead"
                )
            # Overlap check (cases-attributes.md §7.1): the GUI never
            # creates a second annotation overlapping an existing one by
            # the same coder — it switches to editing the existing one.
            # The DB only blocks exact duplicates, but overlapping rows
            # are hazardous in the GUI (its clear-path deletes by pos0
            # alone, taking collateral) and its bold-range display merges
            # them. Mirror the GUI: refuse and point at the existing row.
            overlapping = self.conn.execute(
                "SELECT anid, pos0, pos1 FROM annotation WHERE fid = ? "
                "AND owner = ? AND pos0 < ? AND pos1 > ? ORDER BY pos0",
                (file_id, owner, end_pos, start_pos)
            ).fetchone()
            if overlapping:
                raise ValueError(
                    f"An annotation by '{owner}' already overlaps this span "
                    f"(anid={overlapping['anid']}, "
                    f"{overlapping['pos0']}-{overlapping['pos1']}). "
                    f"QualCoder never keeps overlapping annotations by one "
                    f"coder; edit the existing one with update_annotation, "
                    f"or delete it first"
                )
        except sqlite3.Error as e:
            _raise_query_error(e, "add_annotation", "Failed to add annotation")
        return {"file_id": file_id, "file_name": file_content["name"],
                "fulltext": fulltext, "memo": memo}

    def add_annotation(self, file_id: int, start_pos: int, end_pos: int,
                       memo: str, owner: str,
                       auto_commit: bool = True) -> Dict[str, Any]:
        """Create an annotation on a text span.

        QualCoder contract (memos-journals.md §4.1): insert ONLY when the
        memo is non-empty; an annotation never exists with memo='' (the
        memo is the annotation). Positions are character offsets into the
        file's fulltext; unique(fid,pos0,pos1,owner) is pre-checked
        app-side for a clean error.
        """
        self._require_write_access()
        checked = self.check_add_annotation(file_id, start_pos, end_pos,
                                            memo, owner)
        file_id, memo = checked["file_id"], checked["memo"]
        fulltext = checked["fulltext"]

        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            cursor = self.conn.execute(
                "INSERT INTO annotation (fid, pos0, pos1, memo, owner, date) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (file_id, start_pos, end_pos, memo, owner, date_str)
            )
            # C7: the INSERT above took the write lock; re-verify the
            # fulltext the positions were validated against before commit
            self.verify_fulltext_unchanged(
                file_id, self.fingerprint_of_text(fulltext))
            if auto_commit:
                self.conn.commit()
            anid = cursor.lastrowid
            logger.info(f"Added annotation anid={anid} on file {file_id}")
        except ValueError:
            raise
        except sqlite3.IntegrityError:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise ValueError(
                "An annotation already exists on this exact span"
            ) from None
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "add_annotation", "Failed to add annotation")

        return {
            "annotation_id": anid,
            "file_id": file_id,
            "file_name": checked["file_name"],
            "position_start": start_pos,
            "position_end": end_pos,
            "memo": memo,
            "owner": owner,
            "date": date_str,
        }

    def check_update_annotation(self, annotation_id: int, memo: str,
                                allow_hidden_coder: bool = False
                                ) -> Dict[str, Any]:
        """`update_annotation`'s checks, which only read (v0.15.1): the
        note as text and its length, the annotation, and a hidden
        coder's row. `update_annotation` calls it first; the tool calls
        it again on the write connection under SQLite's write lock,
        before the backup's database is copied, so that a refusal leaves
        no backup.

        Returns:
            What the write uses: the annotation ("existing") and whether
            its coder is visible

        Raises:
            ValueError: the refusal, in `update_annotation`'s words
            RuntimeError: a read that failed
        """
        if not isinstance(memo, str):
            raise ValueError("memo must be a string")
        _reject_if_too_long(memo, "memo")
        existing = self.get_annotation(annotation_id)
        if existing is None:
            raise ValueError(f"Annotation ID {annotation_id} does not exist")
        visible = self.annotation_is_visible(annotation_id)
        if not visible and not allow_hidden_coder:
            raise ValueError(hidden_coder_refusal("Annotation", annotation_id))
        return {"existing": existing, "visible": visible}

    def update_annotation(self, annotation_id: int, memo: str,
                          auto_commit: bool = True,
                          allow_hidden_coder: bool = False
                          ) -> Dict[str, Any]:
        """Edit an annotation's note by anid; an EMPTY memo DELETES the row.

        QualCoder contract (memos-journals.md §4.2/§4.3): annotation is one
        of the three date-on-edit objects (memo AND date updated; owner and
        the span untouched); clearing the memo deletes the annotation;
        never leave an empty one. Keyed by anid, never pos0 (the upstream
        delete-by-pos0 bug is documented; do not replicate it).

        Refuses (ValueError) a row owned by a coder the project hides
        unless allow_hidden_coder (Tier 2). Clearing never destroys a
        private note (the row is kept), so no private-note override
        applies here.
        """
        self._require_write_access()
        checked = self.check_update_annotation(annotation_id, memo,
                                               allow_hidden_coder)
        existing, visible = checked["existing"], checked["visible"]

        # Memo privacy ('#####'): replace only the public text; a private
        # suffix the researcher put on this annotation survives verbatim
        # and is never echoed back
        stored_memo = merge_public_memo(existing.get("memo"), memo)
        public_memo = extract_ai_memo(stored_memo)

        if not stored_memo.strip():
            # Clear = delete (matches QualCoder exactly). Only reached
            # when there is no private suffix: clearing the public text of
            # an annotation that carries one keeps the row (deleting it
            # would destroy the researcher's private note).
            # Guards already passed above: the hidden-coder override was
            # honored, and a row reaching this point has no private note
            return {**self.delete_annotation(
                        annotation_id, auto_commit=auto_commit,
                        allow_hidden_coder=True,
                        confirm_private_note_deletion=True),
                    "deleted_because_cleared": True}

        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            self.conn.execute(
                "UPDATE annotation SET memo = ?, date = ? WHERE anid = ?",
                (stored_memo, date_str, annotation_id)
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Updated annotation anid={annotation_id}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "update_annotation",
                               "Failed to update annotation")
        if not visible:
            # Hidden coder's row (coder visibility): echo ids plus the
            # public text the AI itself just supplied, never the row's
            # owner, span or file name (S-MAJ). A deliberate departure:
            # QualCoder 4.0's own server answers an annotation's update
            # and delete with its position and owner as well
            # (ai_mcp_server.py:2324-2336, 2370-2380 at tag 4.0; the
            # 9bddf17 pin had no annotation tools); PRIVACY.md, "Coder
            # visibility", gives the reason
            result = {"annotation_id": existing["annotation_id"],
                      "file_id": existing["file_id"],
                      "memo": public_memo, "date": date_str,
                      "updated": True, "hidden_coder_row": True}
        else:
            result = {**existing, "memo": public_memo, "date": date_str,
                      "updated": True}
        if public_memo == "":
            # Public text cleared but the row was kept for its private
            # suffix; from the AI's side the note reads as cleared
            result["cleared"] = True
        return result

    def check_delete_annotation(self, annotation_id: int,
                                allow_hidden_coder: bool = False,
                                confirm_private_note_deletion: bool = False
                                ) -> Dict[str, Any]:
        """`delete_annotation`'s checks, which only read (v0.15.1): the
        annotation exists, and a hidden coder's row or a private note is
        not deleted without its override. `delete_annotation` calls it
        first; the tool calls it again on the write connection under
        SQLite's write lock, before the backup's database is copied, so
        that a refusal leaves no backup.

        Returns:
            What the write uses: the annotation ("existing"), whether
            its coder is visible and whether its note carries a private
            section

        Raises:
            ValueError: the refusal, in `delete_annotation`'s words
            RuntimeError: a read that failed
        """
        existing = self.get_annotation(annotation_id)
        if existing is None:
            raise ValueError(f"Annotation ID {annotation_id} does not exist")
        visible = self.annotation_is_visible(annotation_id)
        private = memo_has_private_zone(existing.get("memo"))
        refusals = []
        if not visible and not allow_hidden_coder:
            refusals.append(hidden_coder_refusal("Annotation", annotation_id))
        if private and not confirm_private_note_deletion:
            refusals.append(private_note_refusal("Annotation", annotation_id))
        if refusals:
            raise ValueError(" ".join(refusals))
        return {"existing": existing, "visible": visible, "private": private}

    def delete_annotation(self, annotation_id: int,
                          auto_commit: bool = True,
                          allow_hidden_coder: bool = False,
                          confirm_private_note_deletion: bool = False
                          ) -> Dict[str, Any]:
        """Delete an annotation by anid (never by pos0; see §4.3 gotcha).

        A hidden coder's row (coder visibility) echoes ids only (S-MAJ)
        and is refused without allow_hidden_coder (Tier 2); a row whose
        note carries a '#####' private section is refused without
        confirm_private_note_deletion (S-P2). Both refusals are reported
        in one message when both apply.
        """
        self._require_write_access()
        checked = self.check_delete_annotation(
            annotation_id, allow_hidden_coder, confirm_private_note_deletion)
        existing, visible, private = (checked["existing"], checked["visible"],
                                      checked["private"])
        try:
            self.conn.execute(
                "DELETE FROM annotation WHERE anid = ?", (annotation_id,)
            )
            if auto_commit:
                self.conn.commit()
            logger.info(f"Deleted annotation anid={annotation_id}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "delete_annotation",
                               "Failed to delete annotation")
        if not visible:
            result = {"annotation_id": existing["annotation_id"],
                      "file_id": existing["file_id"],
                      "deleted": True, "hidden_coder_row": True}
        else:
            result = {**existing, "deleted": True}
        if private:
            result["private_note_removed"] = True
        return result

    # ========================================================================
    # MERGE CATEGORY (v0.8 D1 — category-tree.md §9)
    # ========================================================================

    def preview_merge_category(self, from_category_id: int,
                               into_category_id: Optional[int]
                               ) -> Dict[str, Any]:
        """Count what a category merge would reparent (read-only)."""
        from_category_id = validate_id(from_category_id, "from_category_id")
        src_cat = self._get_category_row(from_category_id)
        if into_category_id is not None:
            into_category_id = validate_id(into_category_id,
                                           "into_category_id")
            if into_category_id == from_category_id:
                raise ValueError("Cannot merge a category into itself")
            dest = self._get_category_row(into_category_id)
            # Target must not be a DESCENDANT of the source (the cycle-guard
            # intent of QualCoder's picker, id-based; category-tree.md §9)
            if self.would_create_category_cycle(from_category_id,
                                                into_category_id):
                raise ValueError(
                    "Cannot merge a category into a category below it; "
                    "that would cut its branch off from the code tree"
                )
            target_desc = {"id": into_category_id, "name": dest["name"]}
        else:
            target_desc = {"id": None, "name": "(top level)"}

        codes_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_name WHERE catid = ?",
            (from_category_id,)
        ).fetchone()[0]
        subcats_n = self.conn.execute(
            "SELECT COUNT(*) FROM code_cat WHERE supercatid = ?",
            (from_category_id,)
        ).fetchone()[0]
        carries_memo = self._category_merge_carries_memo(into_category_id)
        if carries_memo:
            # QualCoder's own category merge (code_tree.py:1413 at
            # 9bddf17), cited in the answer until v0.15.0 (piece 8, fix
            # round 1)
            memo_note = (" The source category's memo is carried into the "
                         "target category's memo under a provenance note; "
                         "a '#####' private section on the target stays "
                         "private.")
        elif into_category_id is None:
            memo_note = (" Merging to the top level removes the source "
                         "category's memo with its row; the mandatory backup "
                         "keeps a copy.")
        else:
            memo_note = (" On this project's older schema (from before "
                         "sub-codes) the source category's memo is removed "
                         "with its row; the mandatory backup keeps a copy.")
        preview = {
            "from_category": {"id": from_category_id, "name": src_cat["name"]},
            "into_category": target_desc,
            "codes_reparented": codes_n,
            "subcategories_reparented": subcats_n,
            "source_memo_carried_to_target": carries_memo,
            # S-P2 (c): the source memo is the only memo this merge can
            # remove, and only when it is not carried
            "private_notes_affected": (
                0 if carries_memo else self._count_private_notes(
                    "code_cat", "catid = ?", (from_category_id,))),
            "note": "Merging a category moves its codes and direct "
                    "sub-categories under the target (codings are "
                    "untouched, since a coding belongs to a code, not to "
                    "a category), then deletes the source category."
                    + memo_note,
        }
        graphs = self._saved_graph_preview(from_category_id)
        if graphs is not None:
            preview["saved_graph_rows_removed"] = graphs
        if self._visibility_is_declared_now():
            preview["hidden_coder_codings_affected"] = 0
        return preview

    def _category_merge_carries_memo(self,
                                     into_category_id: Optional[int]) -> bool:
        """Whether merge_category carries the source memo into the target.

        Master parity (code_tree.py:1395-1413 at pin 9bddf17, landed
        post-3.8.2): the source category's memo is appended to a REAL
        target's memo under a provenance block, never when merging to the
        top level. Gated on the supercid probe exactly like merge_codes'
        provenance block, so v14/v15 projects stay byte-exact with
        QualCoder 3.8.2 (the v17 WS rule) and the two merge tools follow
        one consistent recipe (S-M2).
        """
        caps = getattr(self, "capabilities", None)
        return (into_category_id is not None
                and caps is not None and bool(caps.has_supercid))

    def merge_category(self, from_category_id: int,
                       into_category_id: Optional[int],
                       auto_commit: bool = True) -> Dict[str, Any]:
        """Merge one category into another (or into the top level).

        QualCoder recipe (category-tree.md §9): codes with catid=source ->
        target; sub-categories with supercatid=source -> target; delete the
        source code_cat row; dangling-supercatid sweep. into_category_id of
        None moves everything to the top level (QualCoder's blank option).
        Codings are never touched.

        Master parity extra (S-M2), gated like merge_codes' provenance
        block: on v16+ schemas a merge into a real target appends
        "[Merged from category: ..., Coder: ..., Merger date: ...]" plus
        the whole source memo to the target's memo (code_tree.py:1413),
        placed with the shared _append_provenance_block recipe so a
        '#####' private section on the target survives verbatim and one
        the source carries stays AI-hidden where upstream puts it.
        """
        self._require_write_access()
        preview = self.preview_merge_category(from_category_id,
                                              into_category_id)
        provenance_memo_added = False
        try:
            if self._category_merge_carries_memo(into_category_id):
                source_row = self.conn.execute(
                    "SELECT name, memo, owner FROM code_cat WHERE catid = ?",
                    (from_category_id,)).fetchone()
                target_memo_row = self.conn.execute(
                    "SELECT memo FROM code_cat WHERE catid = ?",
                    (into_category_id,)).fetchone()
                if source_row is not None and target_memo_row is not None:
                    merge_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    source_memo = (source_row["memo"] or "").strip()
                    # Name and owner neutralized as in merge_codes (S-M1);
                    # only the source MEMO may carry the marker
                    block = (f"\n\n[Merged from category: "
                             f"{neutralize_marker(source_row['name'])}, "
                             f"Coder: {neutralize_marker(source_row['owner'])}, "
                             f"Merger date: {merge_date}]")
                    if source_memo:
                        block += f"\n{source_memo}"
                    new_memo = _append_provenance_block(
                        target_memo_row["memo"], block)
                    self.conn.execute(
                        "UPDATE code_cat SET memo = ? WHERE catid = ?",
                        (new_memo, into_category_id))
                    provenance_memo_added = True
            self.conn.execute(
                "UPDATE code_name SET catid = ? WHERE catid = ?",
                (into_category_id, from_category_id)
            )
            self.conn.execute(
                "UPDATE code_cat SET supercatid = ? WHERE supercatid = ?",
                (into_category_id, from_category_id)
            )
            self.conn.execute(
                "DELETE FROM code_cat WHERE catid = ?", (from_category_id,)
            )
            self.conn.execute(
                "UPDATE code_cat SET supercatid = NULL WHERE supercatid IS "
                "NOT NULL AND supercatid NOT IN (SELECT catid FROM code_cat)"
            )
            # The source category's own saved-graph rows, v16 and later,
            # and only those: the kept codes' nodes and lines stay, which
            # master's catid-only statements would erase (v0.14)
            self._category_graph_rows(from_category_id, delete=True)
            if auto_commit:
                self.conn.commit()
            logger.info(f"Merged category {from_category_id} into "
                        f"{into_category_id}")
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "merge_category",
                               "Failed to merge category")
        result = {"merged": True, **preview}
        if provenance_memo_added:
            result["provenance_memo_added"] = True
        return result

    # ========================================================================
    # CASES (v0.8 D1 — schema-writes.md §5.1)
    # ========================================================================

    def add_case(self, name: str, owner: str, memo: Optional[str] = None,
                 auto_commit: bool = True) -> Dict[str, Any]:
        """Create a case (participant/subject).

        QualCoder contract (schema-writes.md §5.1): INSERT INTO cases with
        memo='' default (never NULL), unique(name) pre-checked app-side,
        then one empty attribute placeholder row per existing CASE
        attribute type (attr_type='case', attribute.id = the new caseid).
        """
        self._require_write_access()
        name = normalize_name(name)
        if not name:
            raise ValueError("name must be a non-empty string")
        validate_string(name, "name")
        if not owner or not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner must be a non-empty string")
        if memo:
            _reject_if_too_long(memo, "memo")
        # Memo privacy ('#####'): new memos are public-text only (see
        # add_coding)
        memo = extract_ai_memo(memo or "")

        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            existing = self.conn.execute(
                "SELECT caseid FROM cases WHERE name = ?", (name,)
            ).fetchone()
            if existing:
                raise ValueError(f"A case named '{name}' already exists")

            cursor = self.conn.execute(
                "INSERT INTO cases (name, memo, owner, date) "
                "VALUES (?, ?, ?, ?)",
                (name, memo, owner, date_str)
            )
            case_id = cursor.lastrowid

            # Attribute placeholders for case attribute types — the exact
            # rows QualCoder's own add_case writes (cases.py:584-590,
            # driven by caseOrFile='case'). The real domain set is
            # case|file|journal; 'both' does not exist anywhere in
            # QualCoder (cases-attributes.md §1), so no superset matching.
            attr_types = self.conn.execute(
                "SELECT name FROM attribute_type WHERE caseOrFile = 'case'"
            ).fetchall()
            for attr_type_row in attr_types:
                self.conn.execute(
                    "INSERT INTO attribute (name, attr_type, value, id, "
                    "date, owner) VALUES (?, 'case', '', ?, ?, ?)",
                    (attr_type_row["name"], case_id, date_str, owner)
                )

            if auto_commit:
                self.conn.commit()
            logger.info("Added case: caseid=%s", case_id)
        except ValueError:
            raise
        except sqlite3.IntegrityError:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise ValueError(f"A case named '{name}' already exists") from None
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "add_case", "Failed to add case")

        return {
            "id": case_id,
            "name": name,
            "memo": memo or "",
            "owner": owner,
            "date": date_str,
            "attributes_created": len(attr_types),
        }

    def _rename_row(self, table: str, id_col: str, row_id: int,
                    new_name: str, kind: str, tool: str,
                    auto_commit: bool) -> str:
        """`UPDATE <table> SET name = ? WHERE <id_col> = ?` and nothing
        else, after an exact-duplicate pre-check; the old name returned.

        The one write both renames make (v0.13, rename dossier 3.2 and
        3.3): no date, no owner, no memo, no other table, as QualCoder's
        Manage Cases (cases.py:718-719 at 9bddf17; :647-648 at 3.8.2) and
        Manage Files (manage_files.py:1501-1503; :786-788). The log line
        carries the id only: the host keeps this server's log on disk, and
        a case or file named after a participant is why these tools exist.
        """
        try:
            old = self.conn.execute(
                f"SELECT name FROM {table} WHERE {id_col} = ?",
                (row_id,)).fetchone()
            if old is None:
                raise ValueError(f"{kind.capitalize()} ID {row_id} does not "
                                 f"exist")
            clash = self.conn.execute(
                f"SELECT {id_col} FROM {table} WHERE name = ? AND "
                f"{id_col} <> ?", (new_name, row_id)).fetchone()
            if clash:
                raise ValueError(f"A {kind} named '{new_name}' already "
                                 f"exists (id {clash[0]})")
            self.conn.execute(
                f"UPDATE {table} SET name = ? WHERE {id_col} = ?",
                (new_name, row_id))
            if auto_commit:
                self.conn.commit()
            logger.info(f"Renamed {kind} {row_id}")
        except sqlite3.IntegrityError as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            if "unique" in str(e).lower():
                raise ValueError(f"A {kind} named '{new_name}' already "
                                 f"exists") from None
            raise RuntimeError(
                f"Failed to rename {kind}: {sqlite_error_label(e)}") from None
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, tool, f"Failed to rename {kind}")
        return old["name"]

    def rename_case(self, case_id: int, new_name: str,
                    auto_commit: bool = True) -> Dict[str, Any]:
        """Rename a case (cases.name, unique among cases); nothing else.

        The name is normalised as create_case normalises it. Exact-name
        collision check only; the duplicate-names rule is applied by the
        tool layer before this is reached. No length limit, as Manage
        Cases has none (validate_string's return is not used, as for
        codes).
        """
        self._require_write_access()
        case_id = validate_id(case_id, "case_id")
        new_name = normalize_name(new_name)
        if not new_name:
            raise ValueError("new_name must be a non-empty string")
        validate_string(new_name, "new_name")
        old = self._rename_row("cases", "caseid", case_id, new_name,
                               "case", "rename_case", auto_commit)
        return {"case_id": case_id, "old_name": old, "new_name": new_name}

    def rename_file(self, file_id: int, new_name: str,
                    auto_commit: bool = True) -> Dict[str, Any]:
        """Rename a file's entry (source.name, unique); nothing else.

        Nothing on disk is renamed, and the stored path, owner and date
        are untouched, as QualCoder's "Rename database entry". The name is
        stripped and NFC-normalised and must pass file_name_problem
        (defence in depth: the tool layer applies it, and the rules that
        read the project, before this is reached).
        """
        self._require_write_access()
        file_id = validate_id(file_id, "file_id")
        if not isinstance(new_name, str):
            raise TypeError("new_name must be a string")
        new_name = unicodedata.normalize("NFC", new_name.strip())
        problem = file_name_problem(new_name)
        if problem is not None:
            raise ValueError(problem)
        old = self._rename_row("source", "id", file_id, new_name, "file",
                               "rename_file", auto_commit)
        return {"file_id": file_id, "old_name": old, "new_name": new_name}

    def case_name_rows(self) -> List[Dict[str, Any]]:
        """Every case's id and name, one light query (the rename
        pre-check; list_cases runs a count query per case)."""
        return [{"id": r["caseid"], "name": r["name"]} for r in
                self.conn.execute("SELECT caseid, name FROM cases")]

    def file_name_rows(self) -> List[Dict[str, Any]]:
        """Every file's id, name, stored path and transcript link, one
        light query (the rename pre-check)."""
        return [{"id": r["id"], "name": r["name"],
                 "mediapath": r["mediapath"], "av_text_id": r["av_text_id"]}
                for r in self.conn.execute(
                    "SELECT id, name, mediapath, av_text_id FROM source "
                    "ORDER BY id")]

    def documents_listing(self) -> List[str]:
        """The names in the project's documents/ folder ([] when it is
        missing or unreadable). The one place the documents/ rule reads
        the disk, so a test can stand in any listing."""
        try:
            return os.listdir(Path(self.db_path).parent / "documents")
        except OSError:
            return []

    def documents_clash(self, name: str,
                        own_names: Sequence[str] = ()) -> Optional[str]:
        """The file in documents/ that an entry called `name` would stand
        for on the strictest disk QualCoder may open the project on, or
        None; a file in `own_names` (this entry's own copies) excepted.

        QualCoder finds a text's stored copy by its entry name (3.8.2
        Delete and Export; master's Delete for no stored path, text
        replacement and "move to linked"; the REFI-QDA export for no
        stored path), so an entry named after another file there would be
        treated as that file. The comparison is the worst platform's,
        never this server's own disk (fix round 1, S-1): a project renamed
        here on a disk that keeps letter case may be opened by QualCoder
        on one that folds it (macOS and Windows by default), and Windows
        drops a trailing dot or space. So both names are compared under
        documents_name_key. An 8.3 short name (`BETA_I~1.DOC`) is not
        modelled. Only names are compared: nothing is joined into a path.
        """
        clashes = self.documents_clashes(name, own_names)
        return clashes[0] if clashes else None

    def documents_clashes(self, name: str,
                          own_names: Sequence[str] = ()) -> List[str]:
        """Every file documents_clash could answer, sorted."""
        key = documents_name_key(name)
        own = {unicodedata.normalize("NFC", n) for n in own_names
               if isinstance(n, str)}
        return [entry for entry in sorted(self.documents_listing())
                if documents_name_key(entry) == key
                and unicodedata.normalize("NFC", entry) not in own]

    def documents_name_taken(self, name: str) -> Optional[str]:
        """documents_clash with no own copy (a new entry has none)."""
        return self.documents_clash(name)

    @staticmethod
    def own_stored_names(mediapath: Optional[str],
                         name: Any) -> List[str]:
        """The names in documents/ that are this text's own copy: the
        stored path's file for '/docs/', the entry's own name when there
        is no stored path (QualCoder finds it by that name), none for a
        linked 'docs:' file. Names only (S-7: a legacy stored name with a
        NUL or a path character is compared, never joined or stat-ed)."""
        if not mediapath:
            return [name] if isinstance(name, str) else []
        if mediapath.startswith('/docs/'):
            return [mediapath[len('/docs/'):]]
        return []

    # The saved places QualCoder keeps by text, which a rename does not
    # reach, each with its tables in QualCoder 4.0's schema (the names
    # new_project.TABLES carries, with its citation). v0.15.0, not
    # presuming QualCoder, piece 11.
    SAVED_PLACES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
        ("saved_graphs", ("graph",)),
        ("saved_displays_and_filters",
         ("manage_files_display", "files_filter")),
        ("saved_queries", ("stored_sql",)),
    )

    def saved_places_in_use(self) -> Dict[str, bool]:
        """Whether each saved place holds a row (v0.15.0): saved_graphs
        (`graph`), saved_displays_and_filters (`manage_files_display` or
        `files_filter`) and saved_queries (`stored_sql`).

        One `SELECT 1 ... LIMIT 1` per table the probed schema has, the
        names from SAVED_PLACES alone: no column of any row is read and
        nothing is written. A table this schema lacks says False; a read
        that fails says True, so a text that names the place keeps it
        (saying more is the safe direction)."""
        found: Dict[str, bool] = {}
        for key, tables in self.SAVED_PLACES:
            in_use = False
            for table in tables:
                if not self.capabilities.table_exists(table):
                    continue
                try:
                    row = self.conn.execute(
                        f'SELECT 1 FROM "{table}" LIMIT 1').fetchone()
                except sqlite3.Error as e:
                    logger.debug("A saved place could not be read: %s",
                                 sqlite_error_label(e))
                    in_use = True
                    break
                if row is not None:
                    in_use = True
                    break
            found[key] = in_use
        return found

    def old_name_left_in(self, kind: str, row_id: int, old_name: str,
                         mediapath: Optional[str] = None) -> Dict[str, Any]:
        """Where the old name of a renamed case or file still shows, among
        the saved places QualCoder keeps by text rather than by id.

        A HEURISTIC: the old name as a whole word, ignoring letter case
        (both sides NFC and casefolded), where letters and digits make up
        a word, so '_', '-', '.' and spaces separate words (fix round 1,
        QA-6: a short label such as 'AS' is no longer found inside 'Case'
        or 'Thomas'). Unlike the pseudonymisation rewrite's rule, '_'
        separates here, because a file named after a case is typically
        'Thomas_P01_interview.txt' or 'Survey_Thomas_P01'. Each count is
        present only when not zero, and a table this schema lacks is
        skipped. Saved graph labels are this row's own nodes
        (gr_case_text_item or gr_file_text_item); saved table displays
        (each display's name, and the value field of each of its rows)
        and saved filters (each filter's name, and the values of each of
        its conditions) are the whole project's, read without
        QualCoder's own words where the row has QualCoder's exact saved
        shape and whole otherwise (fix rounds 2 and 3, R2-1, B-1 to B-3:
        a case called OR is not counted in every filter saved as
        BOOLEAN_OR); a saved row that is not UTF-8, or that is stored as
        a blob, is decoded tolerantly (B-6; v0.15.3); file_ids are the
        other files whose name holds the old name, for a file with a
        stored path without the stored file's extension ('Thomas.pdf'
        finds its pages 'Thomas_p1.jpg'), otherwise whole ('Thomas.Jones'
        is not read as 'Thomas'). Ids and counts only, never a name.
        """
        def key(value: Any) -> str:
            return (unicodedata.normalize("NFC", value).casefold()
                    if isinstance(value, str) else "")

        def whole_word(name: str):
            return re.compile(r"(?<![^\W_])" + re.escape(key(name))
                              + r"(?![^\W_])")

        found: Dict[str, Any] = {}
        if not key(old_name).strip():
            return found
        pattern = whole_word(old_name)

        def present(table: str) -> bool:
            return self.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
                "name = ?", (table,)).fetchone() is not None

        table, id_col = {"case": ("gr_case_text_item", "caseid"),
                         "file": ("gr_file_text_item", "fid")}[kind]
        def read_rows(columns: str, table_name: str, where: str,
                      args: tuple) -> List[tuple]:
            """The rows as text; only when that read raises (a saved row
            stored as text in no valid encoding, fix round 3, B-6), the
            database's own bytes, decoded tolerantly with the codec its
            `PRAGMA encoding` names (fix round 4, F3B-1: a UTF-16
            database's bytes are not UTF-8). A value the text read gives
            as bytes, one stored as a blob, is decoded the same way
            (v0.15.3), so it is counted too, and no byte can raise here,
            inside the rename's write, after its backup."""
            try:
                rows = self.conn.execute(
                    f"SELECT {columns} FROM {table_name}{where}",
                    args).fetchall()
            except sqlite3.Error:
                rows = None
            if rows is not None and not any(
                    isinstance(v, bytes) for row in rows for v in row):
                return rows
            codec = sqlite_text_codec(
                self.conn.execute("PRAGMA encoding").fetchone()[0])
            if rows is not None:
                return [tuple(v.decode(codec, "replace")
                              if isinstance(v, bytes) else v for v in row)
                        for row in rows]
            blobs = ", ".join(f"CAST({c.strip()} AS BLOB)"
                              for c in columns.split(","))
            return [tuple(v.decode(codec, "replace")
                          if isinstance(v, bytes) else v for v in row)
                    for row in self.conn.execute(
                        f"SELECT {blobs} FROM {table_name}{where}", args)]

        # Each place, and what of a row is read: a saved display's and a
        # saved filter's own name too (fix round 3, B-3), whole.
        places = (
            ("saved_graph_labels", table, "displaytext",
             f" WHERE {id_col} = ?", (row_id,),
             lambda label: [label]),
            ("saved_table_displays", "manage_files_display",
             "name, tblrows", "", (),
             lambda name, rows: [name] + saved_display_values(rows)),
            ("saved_filters", "files_filter", "name, filter", "", (),
             lambda name, text: [name] + saved_filter_values(text)),
        )
        for label, place, columns, where, args, parts in places:
            if not present(place):
                continue
            hits = sum(1 for row in read_rows(columns, place, where, args)
                       if any(pattern.search(key(part))
                              for part in parts(*row)))
            if hits:
                found[label] = hits

        stem = old_name
        ext = stored_path_extension(mediapath) if kind == "file" else ""
        if ext and len(old_name) > len(ext) and \
                old_name.lower().endswith(ext.lower()):
            stem = old_name[:-len(ext)]
        if key(stem).strip():
            stem_pattern = whole_word(stem)
            ids = [fid for fid, name in self.conn.execute(
                       "SELECT id, name FROM source ORDER BY id")
                   if not (kind == "file" and fid == row_id)
                   and stem_pattern.search(key(name))]
            if ids:
                found["file_ids"] = ids
        return found

    # Reserved attribute names (cases-attributes.md §3.3): QualCoder's own
    # dialog reserves the singular forms, but its RIS importer actually
    # creates Ref_Authors (plural) — an upstream inconsistency. Reserve BOTH
    # spellings so a user-created attribute can never collide with the RIS
    # importer's later insert-if-missing.
    RESERVED_ATTRIBUTE_NAMES = frozenset({
        "Ref_Type", "Ref_Author", "Ref_Authors", "Ref_Title", "Ref_Year",
        "Ref_Journal",
    })

    # attribute_type.caseOrFile / attribute.attr_type domain -> the entity
    # table each domain's overloaded attribute.id points into
    # (cases-attributes.md §1). There is no 'both'.
    _ATTRIBUTE_DOMAINS = {
        "case": ("cases", "caseid"),
        "file": ("source", "id"),
        "journal": ("journal", "jid"),
    }

    def check_add_attribute_type(self, name: str, owner: str,
                                 applies_to: str,
                                 value_type: str = "character",
                                 memo: Optional[str] = None
                                 ) -> Dict[str, str]:
        """`add_attribute_type`'s checks, which only read (v0.15.1): the
        name, the owner, the domain, the kind of value, the reserved
        names, the memo's length, and a name in use. `add_attribute_type`
        calls it first; the tool calls it again on the write connection
        under SQLite's write lock, before the backup's database is
        copied, so that a refusal leaves no backup.

        Returns:
            The name and the memo as the write stores them: the name
            without its outer spaces, the memo's public part

        Raises:
            ValueError: the refusal, in `add_attribute_type`'s words
            RuntimeError: a read that failed
        """
        if not name or not isinstance(name, str) or not name.strip():
            raise ValueError("name must be a non-empty string")
        name = name.strip()
        validate_string(name, "name")
        if not owner or not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner must be a non-empty string")
        if applies_to not in self._ATTRIBUTE_DOMAINS:
            # The method still takes 'journal', QualCoder's third domain,
            # but create_attribute_type refuses it first (0.15.1), so the
            # refusal offers the two it takes (v0.15.5, the claims audit's
            # leftover beside point 32)
            raise ValueError(
                "applies_to must be 'case' or 'file' (there is no 'both')"
            )
        if value_type not in ("character", "numeric"):
            raise ValueError("value_type must be 'character' or 'numeric'")
        if name in self.RESERVED_ATTRIBUTE_NAMES:
            raise ValueError(
                f"'{name}' is reserved for QualCoder's reference importer "
                f"(Ref_* attributes are created automatically by RIS/nbib "
                f"import); choose another name"
            )
        if memo:
            _reject_if_too_long(memo, "memo")
        # Memo privacy ('#####'): new memos are public-text only (see
        # add_coding)
        memo = extract_ai_memo(memo or "")

        try:
            existing = self.conn.execute(
                "SELECT name, caseOrFile FROM attribute_type WHERE name = ?",
                (name,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "add_attribute_type",
                               "Failed to add attribute type")
        if existing:
            raise ValueError(
                f"An attribute named '{name}' already exists (as a "
                f"{existing['caseOrFile']} attribute); attribute names "
                f"are global across cases, files and journals"
            )
        self._check_new_attribute_name(name, applies_to)
        return {"name": name, "memo": memo}

    def _check_new_attribute_name(self, name: str, applies_to: str) -> None:
        """The rule on characters no one sees on screen, for a new
        attribute name (v0.15.4; `attribute_name_without_unseen`): the
        name may hold none that the rule refuses, nor equal another
        attribute's name, of any kind, once every such character is left
        out of both. Names already in the project are never checked.

        Raises:
            ValueError: the refusal, in the words the names of codes,
                categories and cases are refused with, naming the other
                attribute and its kind; Exegete has no tool to rename an
                attribute, so none is offered
            RuntimeError: a read that failed
        """
        problem = name_character_problem(name)
        if problem is not None:
            position, code = problem
            cleaned = attribute_name_without_unseen(name, kept_too=False)
            raise ValueError(
                f"The name '{name_shown_with_codes(name)}' holds {code} at "
                f"position {position} (counting from 1), a character that "
                f"usually shows nothing on screen. A new name may not hold "
                f"one, since the name could then look like a name it is "
                f"not." + (f" Without such characters it reads "
                           f"'{cleaned}'." if cleaned else ""))
        key = attribute_name_without_unseen(name)
        if not key:
            return
        try:
            rows = self.conn.execute(
                "SELECT name, caseOrFile FROM attribute_type").fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "add_attribute_type",
                               "Failed to add attribute type")
        twins = [row for row in rows
                 if isinstance(row["name"], str) and row["name"] != name
                 and attribute_name_without_unseen(row["name"]) == key]
        if not twins:
            return

        def shown(row):
            kind = row["caseOrFile"]
            label = (f"the {kind} attribute" if isinstance(kind, str) and kind
                     else "the attribute")
            return f"{label} '{name_shown_with_codes(row['name'])}'"

        if len(twins) == 1:
            row = twins[0]
            way_on = ("Use that attribute, or choose another name."
                      if row["caseOrFile"] == applies_to else
                      "Attribute names are global across cases, files and "
                      "journals, so choose another name.")
            raise ValueError(
                f"Once characters that usually show nothing on screen are "
                f"left out, {shown(row)} has the name '{name}', so the two "
                f"could look the same in a list. Nothing was created. "
                f"{way_on}")
        listed = "; ".join(shown(row) for row in twins)
        raise ValueError(
            f"Once characters that usually show nothing on screen are left "
            f"out, {len(twins)} attributes ({listed}) have the name "
            f"'{name}', so they could look the same in a list. Nothing was "
            f"created. Attribute names are global across cases, files and "
            f"journals, so choose another name.")

    def add_attribute_type(self, name: str, owner: str, applies_to: str,
                           value_type: str = "character",
                           memo: Optional[str] = None,
                           auto_commit: bool = True) -> Dict[str, Any]:
        """Define a new attribute (cases-attributes.md §3.1/§3.2).

        Writes the attribute_type row exactly as every QualCoder entry
        point does, then performs the placeholder back-fill: one empty
        ('' value) attribute row per existing entity of the domain. The
        back-fill is load-bearing; QualCoder's GUI table, exports and
        sorting assume every entity has a row for every attribute of its
        domain, and the case-side auto-heal is a no-op in 3.8.2, so
        skipping it here would leave cases silently dropped from
        attribute joins.

        Attribute names are GLOBAL (attribute_type.name is the primary
        key across all three domains). Both Ref_Author and Ref_Authors
        spellings are reserved (upstream reserves only the singular but
        its RIS importer creates the plural).
        """
        self._require_write_access()
        checked = self.check_add_attribute_type(name, owner, applies_to,
                                                value_type, memo)
        name, memo = checked["name"], checked["memo"]

        entity_table, entity_id_col = self._ATTRIBUTE_DOMAINS[applies_to]
        date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            self.conn.execute(
                "INSERT INTO attribute_type (name, date, owner, memo, "
                "caseOrFile, valuetype) VALUES (?, ?, ?, ?, ?, ?)",
                (name, date_str, owner, memo or "", applies_to, value_type)
            )

            # Placeholder back-fill (§3.2): value='' (never NULL), one row
            # per existing entity of this domain
            entity_ids = self.conn.execute(
                f"SELECT {entity_id_col} FROM {entity_table}"
            ).fetchall()
            for row in entity_ids:
                self.conn.execute(
                    "INSERT INTO attribute (name, value, id, attr_type, "
                    "date, owner) VALUES (?, '', ?, ?, ?, ?)",
                    (name, row[0], applies_to, date_str, owner)
                )

            if auto_commit:
                self.conn.commit()
            logger.info("Added an attribute type (%s/%s), %s placeholder(s)",
                        applies_to, value_type, len(entity_ids))
        except sqlite3.IntegrityError:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise ValueError(
                f"An attribute named '{name}' already exists; attribute "
                f"names are global across cases, files and journals"
            ) from None
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "add_attribute_type",
                               "Failed to add attribute type")

        return {
            "name": name,
            "applies_to": applies_to,
            "value_type": value_type,
            "memo": memo or "",
            "owner": owner,
            "date": date_str,
            "placeholders_created": len(entity_ids),
        }

    def check_set_attribute_value(self, target_type: str, target_id: int,
                                  attr_name: str, value: str, owner: str
                                  ) -> Dict[str, Any]:
        """`set_attribute_value`'s checks, which only read (v0.15.1): the
        kind of target, the attribute's name, the value as text and its
        length, the owner, the target and the attribute exist and fit,
        and a numeric attribute's value is a number. `set_attribute_value`
        calls it first; the tool calls it again on the write connection
        under SQLite's write lock, before the backup's database is
        copied, so that a refusal leaves no backup. A rule only the
        database applies still fails at the write.

        Returns:
            What the write uses: the target's id, the attribute's name
            and the value without their outer spaces, the target's row
            ("entity") and the attribute's ("attribute")

        Raises:
            ValueError: the refusal, in `set_attribute_value`'s words
            RuntimeError: a read that failed
        """
        if target_type not in self._ATTRIBUTE_DOMAINS:
            # 'journal' is refused first by set_attribute (0.15.1), as by
            # create_attribute_type above (v0.15.5)
            raise ValueError("target_type must be 'case' or 'file'")
        target_id = validate_id(target_id, "target_id")
        if not isinstance(attr_name, str) or not attr_name.strip():
            raise ValueError("attr_name must be a non-empty string")
        attr_name = attr_name.strip()
        if not isinstance(value, str):
            raise ValueError("value must be a string ('' clears/unsets)")
        value = value.strip()
        _reject_if_too_long(value, "value")
        if not owner or not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner must be a non-empty string")

        entity_table, entity_id_col = self._ATTRIBUTE_DOMAINS[target_type]
        try:
            entity = self.conn.execute(
                f"SELECT {entity_id_col} AS eid, name FROM {entity_table} "
                f"WHERE {entity_id_col} = ?", (target_id,)
            ).fetchone()
            if not entity:
                raise ValueError(
                    f"{target_type.capitalize()} ID {target_id} does not exist"
                )

            att = self.conn.execute(
                "SELECT valuetype, caseOrFile FROM attribute_type "
                "WHERE name = ?", (attr_name,)
            ).fetchone()
        except sqlite3.Error as e:
            _raise_query_error(e, "set_attribute_value",
                               "Failed to set attribute value")
        if not att:
            raise ValueError(
                f"Attribute '{attr_name}' does not exist; create it "
                f"first with create_attribute_type"
            )
        if att["caseOrFile"] != target_type:
            raise ValueError(
                f"'{attr_name}' is a {att['caseOrFile']} attribute; it "
                f"cannot be set on a {target_type}"
            )
        if att["valuetype"] == "numeric" and value != "" \
                and finite_number(value) is None:
            raise ValueError(
                f"'{attr_name}' is a numeric attribute and '{value}' "
                f"is not a number Exegete can compare: give "
                f"digits, optionally with a sign, a decimal point or "
                f"an exponent (\"30\", \"4.5\", \"1e3\"); not "
                f"\"nan\" or \"inf\", not underscores, not digits "
                f"outside 0 to 9. QualCoder blanks or reverts a value "
                f"that is not a number, with a warning; Exegete "
                f"refuses it, so nothing changes. Pass '' to unset."
            )
        return {"target_id": target_id, "attr_name": attr_name,
                "value": value, "entity": entity, "attribute": att}

    def set_attribute_value(self, target_type: str, target_id: int,
                            attr_name: str, value: str, owner: str,
                            auto_commit: bool = True) -> Dict[str, Any]:
        """Set an attribute value for a case, file or journal.

        QualCoder contract (cases-attributes.md §4.1/§4.2): input is
        stripped; the domain-filtered valuetype gates numeric values;
        the write is insert-if-missing then update, keyed
        (id, name, attr_type); never assume the placeholder row exists
        (QualCoder's case-side placeholder heal is a no-op in 3.8.2).
        Every path writes the value with this server's owner and the
        date (v0.14, claims audit item 18), as QualCoder's case path does
        (cases.py:741-750 at 9bddf17; 3.8.2 cases.py:670-679). A named
        departure: QualCoder's file and
        journal edits write the value alone (manage_files.py:1259,
        :2257, journals.py:827 at 9bddf17), so a placeholder QualCoder
        made kept "Researcher" and its old date under the AI's value,
        and get_file_attributes named the researcher as its owner, while
        README promises every row this server writes carries the AI
        coder name. QualCoder reads a value's owner only to list coders
        in its charts window (view_charts.py:84).

        Deliberate deviation (documented): a non-castable value for a
        numeric attribute is REJECTED with an error; QualCoder blanks or
        reverts such a value, with a warning, as set_attribute's
        description says (v0.15.5, the claims audit's leftover beside
        point 35). '' itself is the canonical "unset" and is always
        accepted.
        """
        self._require_write_access()
        checked = self.check_set_attribute_value(target_type, target_id,
                                                 attr_name, value, owner)
        target_id, attr_name = checked["target_id"], checked["attr_name"]
        value = checked["value"]
        entity, att = checked["entity"], checked["attribute"]

        try:
            date_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            existing = self.conn.execute(
                "SELECT attrid, value FROM attribute "
                "WHERE id = ? AND name = ? AND attr_type = ?",
                (target_id, attr_name, target_type)
            ).fetchone()
            if existing is None:
                # Insert-if-missing: placeholder rows can be absent
                # (older writers, no-op case heal) — §3.8/§4.1
                self.conn.execute(
                    "INSERT INTO attribute (name, value, id, attr_type, "
                    "date, owner) VALUES (?, ?, ?, ?, ?, ?)",
                    (attr_name, value, target_id, target_type, date_str,
                     owner)
                )
                previous = None
            else:
                # Every domain refreshes owner and date, as QualCoder's
                # case path does (cases.py:741-750 at 9bddf17); its file
                # and journal paths write the value alone, a departure
                # named above
                self.conn.execute(
                    "UPDATE attribute SET value = ?, date = ?, owner = ? "
                    "WHERE attrid = ?",
                    (value, date_str, owner, existing["attrid"])
                )
                previous = existing["value"]

            if auto_commit:
                self.conn.commit()
            logger.info("Set an attribute on %s %s", target_type,
                        target_id)
        except sqlite3.Error as e:
            try:
                self.conn.rollback()
            except Exception:
                pass
            _raise_query_error(e, "set_attribute_value",
                               "Failed to set attribute value")

        return {
            "target_type": target_type,
            "target_id": target_id,
            "target_name": entity["name"],
            "attribute": attr_name,
            "value_type": att["valuetype"],
            "value": value,
            "owner": owner,
            "previous_value": (previous if previous is not None
                               else "" if existing else None),
            "row_created": existing is None,
        }

    def start_backup_before_write(self) -> StartedBackup:
        """The first step of a write's backup (v0.15.1): the project
        copied but its database, outside SQLite's lock
        (`start_backup`). `backup_before_write` finishes it once the
        write holds SQLite's lock; the caller abandons it when the write
        stops before that.

        Raises:
            BackupWithoutDatabaseError, OSError: as `start_backup`
        """
        self.last_backup_report = {}
        self._started_backup = start_backup(
            self.db_path, report=self.last_backup_report)
        return self._started_backup

    def abandon_backup_before_write(self) -> None:
        """Remove the backup `start_backup_before_write` began, when the
        write stops before `backup_before_write` finishes it: a refused
        write leaves no backup. Nothing when none is pending."""
        started = getattr(self, "_started_backup", None)
        self._started_backup = None
        if started is not None:
            started.abandon()

    def backup_before_write(self) -> Path:
        """Create a backup of the current project before making changes:
        the backup `start_backup_before_write` began, finished (its
        database copied by SQLite under the write's lock, then its
        name), or a whole backup at once when none was begun.

        The copy report (skipped outward or dangling symlinks, S-P1) is
        kept on self.last_backup_report for the caller to surface, and
        the folder on self.last_backup_path, for a write that has to name
        its own backup from INSIDE the transaction (the flagship's
        journal entry, which is written there so the database and its
        audit record are consistent in every outcome).

        Returns:
            Path to the backup folder

        Raises:
            OSError: If backup fails
        """
        started = getattr(self, "_started_backup", None)
        self._started_backup = None
        if started is None:
            self.last_backup_report = {}
            self.last_backup_path = backup_project(
                self.db_path, report=self.last_backup_report)
            return self.last_backup_path
        self.last_backup_path = started.finish(copy_as_file=False)
        return self.last_backup_path

    # ======================================================================
    # THE RECORD OF A CHANGE (v0.15.2): the capture around a write
    # ======================================================================

    def start_capture(self, secret: str) -> bool:
        """Start finding the rows this write touches, keyed with `secret`:
        on the write connection, inside the transaction the backup's
        moment opened (BEGIN IMMEDIATE), before the change.

        No capture, and nothing changed on the connection, when the
        project's file holds a trigger of its own or an object whose SQL
        names the capture's function (`_capture_refusal`). Otherwise,
        inside a savepoint rolled back to on any failure, so that a
        capture half made is taken back whole: trusted_schema off and
        read back, so that a view or a DEFAULT of the project's cannot
        call the function (any value but 0, as on a SQLite before 3.31,
        means no capture); the function; recursive_triggers on, so that
        a row a REPLACE removes is seen; the TEMP log, with no
        constraint, since a conflict clause on the statement that fires a
        trigger overrides the trigger's own; the TEMP triggers on every
        table. True when the capture runs; False when the write goes
        ahead unrecorded. Raises nothing.
        """
        self._capture = None
        conn = self.conn
        try:
            if conn is None or not conn.in_transaction:
                return False
            refusal = _capture_refusal(conn)
            if refusal is not None:
                logger.info("This change is not recorded: %s", refusal)
                return False
            before = (_pragma_value(conn, "trusted_schema"),
                      _pragma_value(conn, "recursive_triggers"))
            conn.execute(f"SAVEPOINT {CAPTURE_SAVEPOINT}")
        except sqlite3.Error as e:
            logger.warning("This change is not recorded: %s", error_label(e))
            return False
        registered = False
        try:
            conn.execute("PRAGMA trusted_schema = OFF")
            if _trusted_schema(conn) != 0:
                raise _not_recorded("trusted_schema did not go off")
            _register_capture_function(conn,
                                       change_record.row_function(secret))
            registered = True
            conn.execute("PRAGMA recursive_triggers = ON")
            tables = _capture_tables(conn)
            conn.execute(f'CREATE TEMP TABLE temp."{CAPTURE_LOG}" '
                         "(t INTEGER, k, kind TEXT, old TEXT, apart TEXT, "
                         "fid)")
            conn.execute(f'CREATE INDEX temp."{CAPTURE_LOG}_key" '
                         f'ON "{CAPTURE_LOG}" (t, k)')
            for table in tables:
                for statement in _trigger_statements(table):
                    conn.execute(statement)
            conn.execute(f"RELEASE {CAPTURE_SAVEPOINT}")
        except Exception as e:
            try:
                conn.execute(f"ROLLBACK TO {CAPTURE_SAVEPOINT}")
                conn.execute(f"RELEASE {CAPTURE_SAVEPOINT}")
            except sqlite3.Error:
                pass
            _end_capture(conn, before, drop=False, registered=registered)
            if not isinstance(e, _NotRecorded):
                logger.warning("This change is not recorded: %s",
                               error_label(e))
            return False
        self._capture = _Capture(tables, before, secret)
        return True

    def finish_capture(self, content: bool = False
                       ) -> Optional[Dict[str, Any]]:
        """What the capture found, then the capture taken away: after the
        change, before the lock's re-check and the commit.

        Each touched row is read again by its key, the same way the
        triggers read it, its digest or None when it is gone; a row
        whose digests are equal (an update to the same value) is dropped;
        for a row with positions, a digest of its file's text, read as
        bytes too. {"tables", "rows", "texts"}, "rows" empty when nothing
        changed; with `content` (a pseudonymisation run, v0.15.2), also
        "content", every table as the change left it (`project_content`).
        None when no capture ran or it cannot give a record, the content
        included, and the write goes ahead unrecorded. Raises nothing.
        """
        capture = getattr(self, "_capture", None)
        self._capture = None
        if capture is None:
            return None
        conn = self.conn
        try:
            found = _captured(conn, capture.tables)
            if content and found["rows"]:
                found["content"] = project_content(conn, capture.secret,
                                                   capture.tables)
            return found
        except _NotRecorded:
            return None
        except Exception as e:
            logger.warning("This change is not recorded: %s", error_label(e))
            return None
        finally:
            _end_capture(conn, capture.before)

    # ======================================================================
    # PSEUDONYMISATION (v0.12 flagship, D1): plan, preview, residue, write
    # ======================================================================
    #
    # The engine in `pseudonymise.py` decides WHAT happens to a string and
    # to a span; everything here is about which rows are in scope, what the
    # preview says, and the order the writes go in. The split is what lets
    # the parity oracles drive the engine with no database at all.
    #
    # One rule runs through all of it: the remap reads the BASE tables, not
    # the visibility views. A hidden coder's spans share the coordinate
    # system this run rewrites, so leaving them where they were would
    # silently corrupt that coder's work; upstream's own editor is
    # owner-blind for the same reason (code_text.py:6174 selects every
    # coder's rows). What keeps the promise is the OUTPUT: names come from
    # the visibility map through `coder_is_hidden`, and a hidden coder is
    # only ever a count.

    def pseudonymise_sources(self, file_ids: Optional[Sequence[int]] = None
                             ) -> Tuple[List[Dict[str, Any]],
                                        List[Dict[str, Any]]]:
        """The text sources a run may rewrite, and the ones it may not.

        Eligibility is decided by DATA, never by a file-type label: a
        source with stored text that is not a PDF can be rewritten, which
        is exactly the gate QualCoder's own editor applies
        (`code_text.py:5673-5684` refuses a PDF and nothing else). So an
        audio or video row, whose fulltext is NULL, is skipped as having
        no text, while the transcript beside it is ordinary text and is
        in scope.

        Returns (eligible, skipped); a skipped entry carries a machine
        readable `reason` and never fails the preview.
        """
        try:
            rows = self.conn.execute(
                "SELECT id, name, fulltext, mediapath FROM source "
                "ORDER BY id").fetchall()
        except sqlite3.Error as e:
            _raise_query_error(e, "pseudonymise_sources",
                               "Could not read this project's files")
        by_id = {int(row["id"]): row for row in rows}
        if file_ids is None:
            wanted = sorted(by_id)
        else:
            wanted = [int(fid) for fid in file_ids]

        eligible: List[Dict[str, Any]] = []
        skipped: List[Dict[str, Any]] = []
        for fid in wanted:
            row = by_id.get(fid)
            if row is None:
                skipped.append({"file_id": fid,
                                "reason": "unknown_file_id"})
                continue
            name = row["name"]
            mediapath = row["mediapath"] or ""
            if str(mediapath).lower().endswith(".pdf"):
                skipped.append({"file_id": fid, "name": name,
                                "reason": "pdf_source"})
                continue
            text = row["fulltext"]
            if not isinstance(text, str) or text == "":
                skipped.append({"file_id": fid, "name": name,
                                "reason": "no_fulltext"})
                continue
            eligible.append({"file_id": fid, "name": name, "text": text,
                             "through_markers": doc_readers.leaves_markers(
                                 mediapath)})
        return eligible, skipped

    def _pseudonymise_rows(self, file_id: int) -> Dict[str, List[Dict]]:
        """Every span row of one file, from the BASE tables.

        `important`, `owner` and the two memo FLAGS travel with each row
        because the authorisation token digests them; memo TEXT never
        does, on principle (D3 3.2).
        """
        mark = PERSONAL_NOTE_MARK
        out: Dict[str, List[Dict]] = {}
        try:
            out["code_text"] = [
                {"id": r[0], "cid": r[1], "pos0": r[2], "pos1": r[3],
                 "seltext": r[4], "owner": r[5], "important": r[6],
                 "has_memo": bool(r[7]), "has_private": bool(r[8])}
                for r in self.conn.execute(
                    "SELECT ctid, cid, pos0, pos1, seltext, owner, important, "
                    "(memo IS NOT NULL AND memo != ''), "
                    "(memo IS NOT NULL AND instr(memo, ?) > 0) "
                    "FROM code_text WHERE fid = ? ORDER BY ctid",
                    (mark, file_id)).fetchall()]
            out["annotation"] = [
                {"id": r[0], "pos0": r[1], "pos1": r[2], "owner": r[3],
                 "has_memo": bool(r[4]), "has_private": bool(r[5])}
                for r in self.conn.execute(
                    "SELECT anid, pos0, pos1, owner, "
                    "(memo IS NOT NULL AND memo != ''), "
                    "(memo IS NOT NULL AND instr(memo, ?) > 0) "
                    "FROM annotation WHERE fid = ? ORDER BY anid",
                    (mark, file_id)).fetchall()]
            out["case_text"] = [
                {"id": r[0], "caseid": r[1], "pos0": r[2], "pos1": r[3],
                 "owner": r[4], "has_memo": bool(r[5]),
                 "has_private": bool(r[6])}
                for r in self.conn.execute(
                    "SELECT id, caseid, pos0, pos1, owner, "
                    "(memo IS NOT NULL AND memo != ''), "
                    "(memo IS NOT NULL AND instr(memo, ?) > 0) "
                    "FROM case_text WHERE fid = ? ORDER BY id",
                    (mark, file_id)).fetchall()]
        except sqlite3.Error as e:
            _raise_query_error(
                e, "_pseudonymise_rows",
                "Could not read the coded rows this run would move; "
                "nothing was changed")
        return out

    # Which tables a hidden coder can own a row in. QualCoder creates
    # exactly four visibility views (app.py:1518-1561 at 9bddf17) and
    # `case_text` has none, so a case link is never hidden and never
    # enters the hidden-coder accounting.
    PSEUDONYMISE_HIDEABLE = ("code_text", "annotation")

    def pseudonymise_plan(self, compiled, overlap_policy: str,
                          file_ids: Optional[Sequence[int]] = None,
                          occurrence_key: Optional[bytes] = None,
                          leave: Optional[Sequence[str]] = None,
                          leave_numbers: Optional[Sequence[int]] = None,
                          numbering: Optional[str] = None,
                          phrases: Optional[Sequence[Any]] = None
                          ) -> Dict[str, Any]:
        """Everything one run would do, computed without writing anything.

        The same function builds the plan on the read-only connection for
        the preview and again on the write connection inside the
        transaction, so what is signed and what is written are two
        answers to the same question rather than a question and its hash.
        It is deliberately NOT cached between those calls: a cached plan
        is a plan computed against text that may have moved, which is the
        one failure this tool cannot afford.

        Each file keeps the occurrences as found, `found` (every
        replacement the mapping makes, in text order), beside
        `replacements`, the ones the run makes. With `occurrence_key`
        (occurrences.id_key, v0.15.3) each file gains `occurrence_ids`:
        each occurrence's full id, in the order of `found`, from the
        file's id, its text's SHA-256 and the span, so every phase that
        builds the plan from the same text gives the same ids. Nothing
        signed reads them.

        With `leave` (occurrences.canonical_leave's list of ids, v0.15.3)
        the occurrences the ids name are left as they are: each file
        gains `left_at` (their places in `found`, each once), `left`
        (their number), `unmatched` and `ambiguous` (the ids that name
        no occurrence or more than one) and `left_new_spans` (each left
        occurrence's place in the new text), and `replacements` is
        `found` without them, so the signed effect, the rows' maps, the
        new text, the write, the run record and the journal see the
        shorter list alone. The overlap diagnostic reads `found`, the
        same with a list as without. A file whose every occurrence is
        left stays in the plan, with no replacement and its text as it
        was; a file with no occurrence is not in it, as without a list.
        A list needs the key the ids are made with, so a list without
        one raises rather than being set aside unread.

        With the key each file also gains `numbering`, its list's code
        (occurrences.numbering, v0.15.4). With `leave_numbers`
        (occurrences.canonical_numbers' numbers) and the `numbering` they
        were read against, where that is the file's, each number names
        the occurrence at its place in `found` (number 1 the first) and
        joins the places the ids name, each once; numbers past the last
        occurrence go to `numbers_past`. Where the numbering differs,
        the numbers name nothing and the file says `numbering_changed`.
        Numbers are a list as ids are (occurrences.list_given): whatever
        reads `left_at`, `left` or `left_new_spans` reads them alike.

        With `phrases` (pseudonymise.validate_phrases' phrases to keep,
        v0.15.4), matched afresh in each file's text as stored and, in a
        Word, OpenDocument or RTF file, through its markers too, an
        occurrence as found that lies wholly inside an occurrence of a
        phrase is left as a list leaves one: each file gains `kept_at`
        (their places in `found`), `kept` (the number of those no id or
        number also leaves) and `phrases` (for each phrase, by its
        number, `occurs`, `keeps` and `cut`, the names that overlap one of
        its occurrences, lie inside none and are replaced), and
        `left_new_spans` covers the occurrences kept as well as those a
        list leaves. A name that runs past a phrase is still replaced.
        The plan carries the phrases as `keep_phrases`, for the note
        plan. Without phrases, or with none, nothing here changes.

        A file left with no replacement, by a list, by phrases or by both,
        stays in the plan for its counts, but its rows are neither read
        nor mapped, as a file with no match has none: its three row
        tables are present and empty, so no row of it is counted, clamped
        or asked about, and the write and the run record pass over it.
        """
        from . import occurrences
        from . import pseudonymise as engine

        leave = list(leave or ())
        numbers = list(leave_numbers or ())
        phrases = tuple(phrases or ())
        given = occurrences.list_given(leave, numbers)
        if given and occurrence_key is None:
            raise ValueError("A list of occurrences to leave needs a plan "
                             "made with an occurrence key")
        eligible, skipped = self.pseudonymise_sources(file_ids)
        visibility = self.coder_visibility_map()
        files: List[Dict[str, Any]] = []
        digest_files: List[List[Any]] = []
        for source in eligible:
            text = source["text"]
            length, sha = self.fingerprint_of_text(text)
            digest_files.append([source["file_id"], length, sha])
            # A Word, OpenDocument or RTF file is read through the markers
            # Exegete's import left where a note or comment stood, as the
            # import's own names list reads it: a comment on a first name
            # puts "[Comment 1]" inside the full name (0.14.3).
            if source["through_markers"]:
                found = engine.find_replacements_through(
                    compiled, text, doc_readers.NOTE_MARKER)
            else:
                found = engine.find_replacements(compiled, text)
            if not found:
                # A file with no match is not touched at all: no rewrite,
                # no row update, no row read beyond the fingerprint.
                continue
            replacements = found
            left_at: List[int] = []
            if occurrence_key is not None:
                ids = occurrences.full_ids(
                    occurrence_key, source["file_id"], sha,
                    [(item.start, item.end) for item in found])
                code = occurrences.numbering(ids)
            if given:
                left_at, unmatched, ambiguous = occurrences.match_each(
                    leave, ids)
                kept = set(left_at)
                # Numbers name places only against the numbering they
                # were read from: against another they name nothing
                changed = bool(numbers) and numbering != code
                past = []
                for number in ([] if changed else numbers):
                    if number <= len(found):
                        kept.add(number - 1)
                    else:
                        past.append(number)
                left_at = sorted(kept)
                replacements = [item for place, item in enumerate(found)
                                if place not in kept]
            if phrases:
                # Phrases to keep (v0.15.4): the occurrences as found that
                # lie inside one leave `replacements` as those a list
                # leaves do, and nothing else changes
                kept_at, each = self._pseudonymise_kept(
                    phrases, source, found, left_at)
                inside = {found[place].start for place in kept_at}
                replacements = [item for item in replacements
                                if item.start not in inside]
            mapper = engine.SpanMapper(replacements, len(text))
            rows = self._pseudonymise_mapped_rows(
                source["file_id"], mapper, replacements, overlap_policy,
                visibility)
            # Of the occurrences as found: a name of the mapping inside or
            # overlapping an occurrence left is named here still, with a
            # list as without one
            conflicts, truncated, capped = engine.overlap_conflicts(
                compiled, text, found)
            files.append({
                "file_id": source["file_id"],
                "name": source["name"],
                "old_text": text,
                "through_markers": source["through_markers"],
                "new_text": engine.apply_replacements(text, replacements),
                "old_fingerprint": (length, sha),
                "position_safe": position_safe(text),
                "found": found,
                "replacements": replacements,
                "rows": rows,
                "overlap_conflicts": conflicts,
                "overlap_conflicts_truncated": truncated,
                "overlap_conflicts_capped": capped,
                "collisions": self._pseudonymise_collisions(
                    source["file_id"], rows),
            })
            if occurrence_key is not None:
                files[-1]["occurrence_ids"] = ids
                files[-1]["numbering"] = code
            if given:
                # Where each left occurrence stands in the new text, for
                # the count of the names left (never shown or written)
                files[-1].update({
                    "left_at": left_at,
                    "left": len(left_at),
                    "unmatched": unmatched,
                    "ambiguous": ambiguous,
                    "left_new_spans": [
                        [mapper.map_start(found[place].start),
                         mapper.map_end(found[place].end)]
                        for place in left_at]})
                if numbers:
                    files[-1].update({"numbers_past": past,
                                      "numbering_changed": changed})
            if phrases:
                # The occurrences kept, and where each one kept or left by
                # a list stands in the new text, for the count of the
                # names left (never shown or written)
                left = set(left_at)
                files[-1].update({
                    "kept_at": kept_at,
                    "kept": sum(1 for place in kept_at if place not in left),
                    "phrases": each,
                    "left_new_spans": [
                        [mapper.map_start(found[place].start),
                         mapper.map_end(found[place].end)]
                        for place in sorted(left.union(kept_at))]})
        plan = {"eligible": digest_files, "skipped": skipped, "files": files,
                "overlap_policy": overlap_policy,
                "case_mode": compiled.case_mode,
                "compiled": compiled,
                "leave": leave,
                "leave_numbers": numbers,
                "numbering": numbering}
        if phrases:
            # For the note plan, which keeps the same phrases in notes
            plan["keep_phrases"] = phrases
        return plan

    @staticmethod
    def _pseudonymise_kept(phrases: Sequence[Any], source: Dict[str, Any],
                           found: Sequence[Any], left_at: Sequence[int]
                           ) -> Tuple[List[int], List[Dict[str, int]]]:
        """The places in `found` that lie wholly inside an occurrence of a
        phrase to keep (v0.15.4), found in the file's text as stored and,
        in a Word, OpenDocument or RTF file, through the import's markers
        too, as its names are; and each phrase's counts, by its number."""
        from . import pseudonymise as engine

        spans = engine.phrase_spans(
            phrases, source["text"],
            doc_readers.NOTE_MARKER if source["through_markers"] else None)
        kept_at, each = engine.places_kept(found, spans, left_at)
        return kept_at, [{"number": phrase.number, **counts}
                         for phrase, counts in zip(phrases, each)]

    def _pseudonymise_mapped_rows(self, file_id: int, mapper,
                                  replacements: Sequence[Any],
                                  overlap_policy: str,
                                  visibility: Optional[Dict[str, int]]
                                  ) -> Dict[str, List[Dict]]:
        """A file's rows, each with whether its coder is hidden and its map
        under the run's replacements.

        A file left with no replacement, by a list, by phrases to keep or
        by both (v0.15.4), has its rows neither read nor mapped, as a file
        with no match has none: so a row stored past the end of its text
        is not clamped, nor counted or asked about with
        allow_hidden_coder, for a run that leaves the file as it is. The
        three tables are present and empty, since every reader indexes
        them.
        """
        if not replacements:
            return {"code_text": [], "annotation": [], "case_text": []}
        rows = self._pseudonymise_rows(file_id)
        for table, items in rows.items():
            hideable = table in self.PSEUDONYMISE_HIDEABLE
            for row in items:
                row["hidden"] = bool(
                    hideable and coder_is_hidden(visibility, row["owner"]))
                row["map"] = mapper.map_row(row["pos0"], row["pos1"],
                                            overlap_policy)
        return rows

    def pseudonymise_memo_plan(self, compiled,
                               file_plan: Optional[Dict[str, Any]] = None,
                               file_id: Optional[int] = None
                               ) -> Dict[str, Any]:
        """What `rewrite_memos` would do to the notes, without writing.

        Without `file_id`, project-wide: the twelve fields of
        `PSEUDONYMISE_MEMO_FIELDS`, which are exactly the fields the
        residue counts, so the preview never counts a field the run then
        refuses to act on. Built like the file plan, on the read
        connection for the preview and again on the write connection
        inside the transaction, and never cached across the two.

        With `file_id` (memo_scope "file", v0.15.5) the plan is that
        file's notes alone: the five fields of
        `PSEUDONYMISE_MEMO_FILE_CONDITIONS`, each read with its condition
        naming the file, by one SQL text in both phases, and the other
        seven not read at all; the plan carries `scope: "file"`. Every
        row read goes through the same loop, phrases to keep included.

        Each note is split at its first private-part marker and the
        rewriter (`compiled.pattern`, the run's whole-word rule) runs over
        the PUBLIC part only (`rewrite_public_memo`); the private part is
        carried across unread. A note with no match is not in the plan.
        A note the rewrite would plant a marker in is left out of `rows`
        and listed under `not_rewritten_marker_risk` (its key and its
        private-part flag, nothing else). `_reject_if_too_long` is not
        applied: the text written back is the researcher's own, with
        names substituted, and a note QualCoder already stores may be
        longer than this server lets the model write.

        A public part cannot become empty, so no rewrite reaches
        `update_annotation`'s clear-means-delete rule: every replacement
        is a pseudonym of at least `MIN_PSEUDONYM_CHARS` characters, never
        whitespace, and `replacement_for` only changes its case.

        `file_plan` is the same run's file plan: a coding, annotation or
        case link it deletes (no policy deletes one since 0.15.1; the
        handling stays) takes its note with it, so that note is not in
        this plan, and nothing counts or records it as rewritten (Brief 2
        fix round 1, QA-B2-5).

        The file plan's phrases to keep (`keep_phrases`, v0.15.4) are
        matched in each note's public part right after the matcher and
        before the rewrite: a match wholly inside an occurrence of a phrase
        is kept, counted in `totals["kept_by_phrases"]` first, so a note
        whose every match is kept leaves the plan as a note with no match
        does, neither written nor dated nor counted as rewritten. Without
        phrases the totals have no such key.
        """
        from . import pseudonymise as engine

        deleted: Dict[str, set] = {}
        for item in (file_plan or {}).get("files", ()):
            for table, rows in item["rows"].items():
                deleted.setdefault(table, set()).update(
                    row["id"] for row in rows
                    if row["map"] is not None and row["map"].pos0 is None)
        phrases = (file_plan or {}).get("keep_phrases") or ()

        fields: List[Dict[str, Any]] = []
        unreadable: List[str] = []
        totals = {"rows": 0, "replacements": 0,
                  "rewritten_with_private_part": 0,
                  "not_rewritten_marker_risk": 0,
                  "journal_entries_from_earlier_runs": 0,
                  "of_hidden_coders": 0}
        if phrases:
            totals["kept_by_phrases"] = 0
        by_entry: Dict[int, int] = {}
        visibility = self.coder_visibility_map()
        for table, column in self.PSEUDONYMISE_MEMO_FIELDS:
            key_column = self.PSEUDONYMISE_MEMO_KEYS[table]
            owned = table in self.PSEUDONYMISE_MEMO_OWNED
            owner_column = ", owner" if owned else ""
            # This file's notes alone (memo_scope "file", v0.15.5): a field
            # no file names is not read; the others by their condition
            condition, parameters = "", ()
            if file_id is not None:
                named_by = self.PSEUDONYMISE_MEMO_FILE_CONDITIONS.get(table)
                if named_by is None:
                    continue
                condition = f"AND ({named_by}) "
                parameters = (int(file_id),) * named_by.count("?")
            try:
                stored_rows = self.conn.execute(
                    f"SELECT {key_column}, {column}{owner_column} "
                    f"FROM {table} "
                    f"WHERE {column} IS NOT NULL AND {column} != '' "
                    f"{condition}"
                    f"ORDER BY {key_column}", parameters).fetchall()
            except sqlite3.Error:
                # A table or column this schema does not have: listed, as
                # the residue scan lists it, and neither counted nor
                # written.
                unreadable.append(f"{table}.{column}")
                continue
            field: Dict[str, Any] = {
                "table": table, "column": column, "key_column": key_column,
                "rows": [], "not_rewritten_marker_risk": [],
                "replacements": 0}
            gone = deleted.get(table, set())
            for stored_row in stored_rows:
                key, value = stored_row[0], stored_row[1]
                if not isinstance(value, str) or key in gone:
                    continue
                public, private = split_public_private_memo(value)
                # Phrases to keep (v0.15.4), in the public part alone: the
                # matches inside one are counted, then dropped before the
                # skip of a note with none
                replacements, kept = self.pseudonymise_note_matches(
                    compiled, public, phrases)
                if kept:
                    totals["kept_by_phrases"] += kept
                if not replacements:
                    continue
                has_private = private != ""
                new_stored = rewrite_public_memo(
                    value, lambda text: engine.apply_replacements(
                        text, replacements))
                if new_stored is None:
                    field["not_rewritten_marker_risk"].append(
                        {"key": key, "has_private": has_private})
                    totals["not_rewritten_marker_risk"] += 1
                    continue
                row: Dict[str, Any] = {
                    "key": key, "has_private": has_private,
                    "public_length": len(public),
                    "replacements": replacements, "new_stored": new_stored}
                if table == "journal":
                    row["earlier_run_entry"] = bool(
                        self.PSEUDONYMISE_EARLIER_RUN_RE.fullmatch(
                            public.split("\n", 1)[0]))
                    totals["journal_entries_from_earlier_runs"] += \
                        row["earlier_run_entry"]
                if owned and coder_is_hidden(visibility, stored_row[2]):
                    totals["of_hidden_coders"] += 1
                field["rows"].append(row)
                field["replacements"] += len(replacements)
                totals["rows"] += 1
                totals["replacements"] += len(replacements)
                totals["rewritten_with_private_part"] += has_private
                for replacement in replacements:
                    by_entry[replacement.entry] = by_entry.get(
                        replacement.entry, 0) + 1
            fields.append(field)
        plan = {"fields": fields, "unreadable": unreadable,
                "totals": totals, "by_entry": by_entry}
        if file_id is not None:
            plan["scope"] = "file"
        return plan

    @staticmethod
    def pseudonymise_note_matches(compiled, public: str,
                                  phrases: Sequence[Any] = ()
                                  ) -> Tuple[List[Any], int]:
        """The replacements the note rewrite makes in a note's public part,
        and how many of the rule's matches there it keeps inside a phrase
        to keep (v0.15.4): the run's whole-word rule (`compiled.pattern`),
        a match wholly inside an occurrence of a phrase dropped.

        One reading for the note plan and for the residue's count of the
        notes a run limited to one file leaves (v0.15.5), so that count
        never reads a note otherwise than the plan does.
        """
        from . import pseudonymise as engine

        replacements = engine.find_replacements(compiled, public)
        if not (phrases and replacements):
            return replacements, 0
        kept_at, _each = engine.places_kept(
            replacements, engine.phrase_spans(phrases, public))
        if not kept_at:
            return replacements, 0
        inside = {replacements[place].start for place in kept_at}
        return ([item for item in replacements if item.start not in inside],
                len(kept_at))

    @staticmethod
    def _pseudonymise_collisions(file_id: int,
                                 rows: Dict[str, List[Dict]]
                                 ) -> Dict[str, List[Dict[str, Any]]]:
        """Rows that would land on one another's unique key.

        `code_text` is unique on (cid, fid, pos0, pos1, owner) and
        `annotation` on (fid, pos0, pos1, owner) in QualCoder's schema
        (`__main__.py:1819-1821`, `:1800-1801`; identical at the 3.8.2
        tag). `case_text` has no unique constraint at either pin and is
        not checked.

        Every surviving row of the file takes part, not only the moving
        ones: a row that does not move is still sitting on a key another
        row could land on. A row with a NULL in any key column is left
        out, because SQLite treats NULLs as distinct and such rows
        cannot violate the constraint.

        The key the preview CARRIES is the key without its owner column.
        Grouping needs the owner, because the constraint has it; the
        report does not, because `row_ids` already say which rows, and
        the owner can be a coder the project hides. Two codings by one
        hidden coder cut by one name is an ordinary shape, and it put
        the coder's name into the one field of the preview that did not
        withhold it, on a preview whose `by_owner` and
        `hidden_coder_rows` both did (X1, D1 3.7: the count, never the
        name). A visible owner's name goes with it, which costs the
        researcher one look at the rows the ids name.
        """
        from . import pseudonymise as engine

        out: Dict[str, List[Dict[str, Any]]] = {}
        for table, key_of, shown in (
                ("code_text",
                 lambda r, p0, p1: (r["cid"], file_id, p0, p1, r["owner"]),
                 lambda key: key[:4]),          # (cid, fid, pos0, pos1)
                ("annotation",
                 lambda r, p0, p1: (file_id, p0, p1, r["owner"]),
                 lambda key: key[:3])):         # (fid, pos0, pos1)
            keys, ids = [], []
            for row in rows.get(table, ()):
                mapped = row["map"]
                if mapped is not None and mapped.pos0 is None:
                    continue                      # deleted by the run
                if mapped is None:
                    pos0, pos1 = row["pos0"], row["pos1"]
                else:
                    pos0, pos1 = mapped.pos0, mapped.pos1
                key = key_of(row, pos0, pos1)
                if any(part is None for part in key):
                    continue
                keys.append(key)
                ids.append(row["id"])
            out[table] = engine.unique_constraint_collisions(keys, ids,
                                                             shown=shown)
        return out

    @staticmethod
    def _pseudonymise_counts(items: Sequence[Dict[str, Any]],
                             whole_file_length: Optional[int] = None,
                             has_seltext: bool = False) -> Dict[str, Any]:
        """How a run would change one table's rows, by kind of change.

        `seltext_refreshed` appears for `code_text` alone, because it is
        the only one of the three tables with a stored quote. Master
        rewrites that quote for EVERY row of the file on each edit-mode
        exit (`code_text.py:6234-6235`); this run rewrites it only where
        the row moved or its text changed, so a row the run does not
        affect is not touched at all, and the count says how many were.

        `clamped` counts rows whose stored end lay past the end of the
        text, which is what it has always counted here. Since ruling 7.4
        of 2026-09-16 that is also a change class, and a clamped row
        whose class is `clamped` must not be counted under the key
        twice; a clamped row that was snapped or deleted keeps that
        class and is still counted here, so the key reports every
        clamped row whatever else happened to it.
        """
        from . import pseudonymise as engine

        counts = {"total": len(items), "shifted": 0, "substituted": 0,
                  "resized": 0, "snapped": 0, "deleted": 0, "unchanged": 0,
                  "clamped": 0, "not_mapped": 0}
        if has_seltext:
            counts["seltext_refreshed"] = 0
        if whole_file_length is not None:
            counts["whole_file"] = 0
        for row in items:
            mapped = row["map"]
            if mapped is None:
                counts["not_mapped"] += 1
                continue
            counts[mapped.change] += 1
            if mapped.clamped and mapped.change != engine.CLAMPED:
                counts["clamped"] += 1
            if has_seltext and (
                    mapped.touched
                    or (mapped.pos0, mapped.pos1) != (row["pos0"],
                                                      row["pos1"])):
                counts["seltext_refreshed"] += 1
            if whole_file_length is not None and row["pos0"] is not None \
                    and row["pos1"] is not None:
                try:
                    # Both upstream spellings of a whole-file case link:
                    # master writes len, 3.8.2's file manager wrote len-1
                    # (database.py link_file_to_case says the same).
                    if row["pos0"] <= 0 and row["pos1"] >= whole_file_length - 1:
                        counts["whole_file"] += 1
                except TypeError:
                    pass
        return counts

    def pseudonymise_effect(self, plan: Dict[str, Any],
                            memo_plan: Optional[Dict[str, Any]] = None
                            ) -> Dict[str, Any]:
        """The part of a preview an authorisation token signs (D1 3.8).

        Effect only: what the run would DO. The presentation-only parts
        of the preview are left out on purpose, because none of them
        changes the outcome and signing them would make a token depend on
        arguments that are not bound. So `include_context`,
        `max_spans_per_entry`, `scan_residue`, `residue_detail` and
        `case_variants_seen` are absent, and the replacement spans here
        are the FULL set rather than the truncated list the model reads.

        With a note plan (`rewrite_memos`, v0.13) the effect gains one
        key, `memo_rewrites`: per field the rows and replacements, the
        counts by CANONICAL entry position (for the reason the file
        replacements use it), and the three counts the preview warns
        about. Without one it is exactly what it was, so a run with the
        switch off signs what it signed before.
        """
        from . import pseudonymise as engine

        # Entries are signed by their CANONICAL position, never by the
        # caller's index: the token binds the canonical mapping, so the
        # effect it signs must not depend on the order the caller typed
        # the entries in (fix round 3, S3). The readable preview keeps
        # the caller's indices, which are what the model can relay.
        canon = engine.canonical_entry_positions(plan["compiled"].mapping)
        files = []
        for item in plan["files"]:
            per_entry: Dict[int, List[List[int]]] = {}
            for replacement in item["replacements"]:
                per_entry.setdefault(canon[replacement.entry], []).append(
                    [replacement.start, replacement.end])
            conflicts = sorted(
                ({**conflict,
                  "entry": canon[conflict["entry"]],
                  "loses_to_entry": canon[conflict["loses_to_entry"]]}
                 for conflict in item["overlap_conflicts"]),
                key=lambda c: (c["span"], c["entry"], c["chosen_span"],
                               c["loses_to_entry"], c["form"]))
            files.append({
                "file_id": item["file_id"],
                "replacements": [{"entry": index, "count": len(spans),
                                  "spans": spans}
                                 for index, spans in sorted(per_entry.items())],
                "codings": self._pseudonymise_counts(item["rows"]["code_text"],
                                                     has_seltext=True),
                "annotations": self._pseudonymise_counts(
                    item["rows"]["annotation"]),
                "case_links": self._pseudonymise_counts(
                    item["rows"]["case_text"], len(item["old_text"])),
                "overlap_conflicts": conflicts,
                "overlap_conflicts_truncated":
                    item["overlap_conflicts_truncated"],
                "overlap_conflicts_capped": item["overlap_conflicts_capped"],
                "unique_constraint_collisions": item["collisions"],
                "hidden_coder_rows": self.pseudonymise_hidden_rows(item),
                "null_position_rows": self._pseudonymise_null_rows(item),
            })
        effect = {"overlap_policy": plan["overlap_policy"],
                  "case_mode": plan["case_mode"],
                  "eligible_files": plan["eligible"],
                  # Ids and reasons, never NAMES. D1 3.8's digest list has
                  # no names in it, and signing them meant that renaming
                  # an unrelated PDF -- a file this run does not touch --
                  # invalidated a live token as `project_changed`, with an
                  # explanation that was false (QA F-13). The readable
                  # preview still carries the names.
                  "skipped_files": [[item["file_id"], item["reason"]]
                                    for item in plan["skipped"]],
                  "files": files}
        if memo_plan is not None:
            totals = memo_plan["totals"]
            per_entry: Dict[int, int] = {}
            for index, count in memo_plan["by_entry"].items():
                per_entry[canon[index]] = count
            effect["memo_rewrites"] = {
                "fields": [[field["table"], len(field["rows"]),
                            field["replacements"]]
                           for field in memo_plan["fields"]],
                "entries": [{"entry": index, "count": count}
                            for index, count in sorted(per_entry.items())],
                "rewritten_with_private_part":
                    totals["rewritten_with_private_part"],
                "not_rewritten_marker_risk":
                    totals["not_rewritten_marker_risk"],
                "journal_entries_from_earlier_runs":
                    totals["journal_entries_from_earlier_runs"],
                "of_hidden_coders": totals["of_hidden_coders"],
            }
        return effect

    @staticmethod
    def _pseudonymise_null_rows(item: Dict[str, Any]) -> Dict[str, List]:
        """Row ids the run leaves exactly as they are, by table."""
        return {table: sorted(row["id"] for row in rows
                              if row["map"] is None)
                for table, rows in item["rows"].items()}

    @staticmethod
    def pseudonymise_hidden_rows(item: Dict[str, Any]) -> Dict[str, Any]:
        """What the run would do to hidden coders' rows, as counts (X1).

        Never names, and never a total number of hidden coders: the
        cascade previews set that convention (`database.py` at
        `collateral_for_cids`) and a pseudonymisation preview keeps it.
        `override_required` is the owner's ruling X1, refined by ruling
        7.3(3) of 2026-09-15 and by ruling 7.4 of 2026-09-16, in one
        boolean. Exempt, because none of them changes what the coder
        decided about which words: a pure position shift; a pure
        substitution (the row covered the whole name and afterwards
        covers the whole pseudonym, whatever the two lengths); and a
        resize, which is a row that CONTAINED a whole name and changed
        length only because that name did. Not exempt: a snap (the row
        partially overlapped a name and its boundary had to move), a
        deletion (which no policy makes since 0.15.1), and a clamp
        (a damaged row whose stored end lay past the end of the text and
        was pulled back to it, whose extent changed for a reason the
        rewrite does not explain). The exempt classes are counted beside
        the others, so the preview says what the run does to every
        hidden row and not only to the ones that gate it.
        """
        from . import pseudonymise as engine

        counts = {"shifted": 0, "substituted": 0, "resized": 0,
                  "snapped": 0, "deleted": 0, "clamped": 0}
        for table in QualcoderDatabase.PSEUDONYMISE_HIDEABLE:
            for row in item["rows"].get(table, ()):
                mapped = row["map"]
                if not row.get("hidden") or mapped is None:
                    continue
                if mapped.change in counts:
                    counts[mapped.change] += 1
        counts["override_required"] = bool(
            counts["snapped"] or counts["deleted"] or counts["clamped"])
        return counts

    def pseudonymise_row_digests(self, plan: Dict[str, Any],
                                 memo_plan: Optional[Dict[str, Any]] = None
                                 ) -> Dict[str, Any]:
        """The rows a token covers: every span row of every touched file.

        Every row, not only the rows that move. They share the coordinate
        system the run rewrites, and a row added or removed since the
        preview changes the counts the researcher approved.

        With a note plan (`rewrite_memos`, v0.13), one list per field of
        the notes the run would rewrite, in key order: the row's key,
        whether it has a private part, and the length of its public part
        as read now. No digest of note text, keyed or plain (ruling 4).
        A note that gains or loses a match changes the list; a note
        edited to the same length that keeps its matches does not, which
        is the consequence of that ruling's choice and is documented.
        `attribute_type` is keyed by its name, which enters the digest as
        it stands: this payload is hashed and never serialised into a
        result.
        """
        digests: Dict[str, Any] = {"files": plan["eligible"]}
        for item in plan["files"]:
            fid = item["file_id"]
            digests[f"code_text:{fid}"] = [
                [r["id"], r["cid"], fid, r["pos0"], r["pos1"], r["owner"],
                 r["important"], r["has_memo"], r["has_private"]]
                for r in item["rows"]["code_text"]]
            digests[f"annotation:{fid}"] = [
                [r["id"], fid, r["pos0"], r["pos1"], r["owner"],
                 r["has_memo"], r["has_private"]]
                for r in item["rows"]["annotation"]]
            digests[f"case_text:{fid}"] = [
                [r["id"], r["caseid"], fid, r["pos0"], r["pos1"], r["owner"],
                 r["has_memo"], r["has_private"]]
                for r in item["rows"]["case_text"]]
        if memo_plan is not None:
            for field in memo_plan["fields"]:
                digests[f"memo:{field['table']}"] = [
                    [row["key"], row["has_private"], row["public_length"]]
                    for row in field["rows"]]
        return digests

    # The twelve memo fields a name can survive in, and the six label
    # columns beside them (D1 3.9, which listed ten and three; the
    # media-coding memos, the category, attribute-type and journal names
    # were added in fix round 3 after a project named after its
    # participant in fourteen fields reported four). Scanned and counted
    # always; since v0.13 (Brief 2, rulings 3 and 4) the public part of
    # each is also rewritten when the run is asked to with
    # `rewrite_memos`, and never otherwise. The labels beside them are
    # never rewritten. Every field here is pinned one at a time, because
    # seven of them could once be dropped from this tuple with the suite
    # green.
    PSEUDONYMISE_MEMO_FIELDS = (
        ("code_text", "memo"), ("annotation", "memo"), ("case_text", "memo"),
        ("source", "memo"), ("cases", "memo"), ("code_name", "memo"),
        ("code_cat", "memo"), ("project", "memo"),
        ("attribute_type", "memo"), ("journal", "jentry"),
        ("code_av", "memo"), ("code_image", "memo"),
    )
    PSEUDONYMISE_LABEL_FIELDS = (
        ("cases", "name", "case_names"),
        ("source", "name", "file_names"),
        ("code_name", "name", "code_names"),
        ("code_cat", "name", "category_names"),
        ("attribute_type", "name", "attribute_names"),
        ("journal", "name", "journal_names"),
    )
    # The residue keys that are label counts, in the order the block
    # carries them, plus the attribute values: what the warning sums.
    PSEUDONYMISE_RESIDUE_LABEL_KEYS = tuple(
        key for _, _, key in PSEUDONYMISE_LABEL_FIELDS) + ("attribute_values",)
    # Presence only, never parsed: `speakers.json` is not ours to read and
    # `pseudonyms.json` IS the mapping (view_av.py:149, speakers.py:719-731).
    PSEUDONYMISE_SIDECARS = ("pseudonyms.json", "speakers.json",
                             "speaker_regex.json")
    # The key the note rewrite updates each field by, the one QualCoder's
    # schema gives the table (the notes dossier verified each). `project`
    # is one row with no key column, so it is read and written by rowid,
    # where upstream's own statement has no WHERE at all
    # (`__main__.py:1953`): identical on a one-row table and safer on any
    # other. `attribute_type` is keyed by its own name, as upstream's
    # `update attribute_type set memo=? where name=?` is (`attributes.py:202`).
    PSEUDONYMISE_MEMO_KEYS = {
        "code_text": "ctid", "annotation": "anid", "case_text": "id",
        "source": "id", "cases": "caseid", "code_name": "cid",
        "code_cat": "catid", "project": "rowid", "attribute_type": "name",
        "journal": "jid", "code_av": "avid", "code_image": "imid",
    }
    # The values of pseudonymise_source's `memo_scope` (v0.15.5): "project",
    # the default, rewrites every note and journal entry; "file" this file's
    # notes alone.
    MEMO_SCOPES = ("file", "project")
    # This file's notes (memo_scope "file", v0.15.5): each field by the
    # column QualCoder's schema gives for its file (`__main__.py` 2222-2252
    # at 4.0; 3.8.2's 2351-2381), each `?` given the file's id. A case link
    # is a row of its own for each file it links, so its note goes with its
    # own file; a case's note (`cases.memo`) is no file's. A recording's
    # segment is this file's when a coding of this file links to it
    # (`code_text.avid`, the link QualCoder's coding window makes from a
    # transcript's coding to its recording's segment, whose note QualCoder
    # 4.0 fills with the coded passage) and its recording names this file
    # as its transcript (`source.av_text_id`): a link can outlive its
    # segment, and the segment's number pass to a segment of another
    # recording, since `code_av.avid` has no AUTOINCREMENT, and QualCoder's
    # REFI-QDA import writes a recording's file id where a segment's number
    # goes. The other seven fields are no file's here and are not read: a
    # media or PDF file's own codings (`code_av.id`, `code_image.id`) name
    # a file this tool refuses. One SQL text for the read and the write
    # phases, so both choose the same rows.
    PSEUDONYMISE_MEMO_FILE_CONDITIONS = {
        "code_text": "fid = ?",
        "annotation": "fid = ?",
        "case_text": "fid = ?",
        "source": "id = ?",
        "code_av": ("avid IN (SELECT avid FROM code_text WHERE fid = ?) "
                    "AND id IN (SELECT id FROM source WHERE av_text_id = ?)"),
    }
    # Ruling 9: the date is stamped where QualCoder's interface stamps it
    # on an edit of the note, for an annotation (`code_text.py:1017-1020`)
    # and a journal entry (`journals.py:636-639`), and on no other kind.
    # The interface also stamps it on a media coding's note
    # (`code_av.py:4874`, `:5555`); ruling 9 as recorded, and the lead's
    # night ruling 3, leave `code_av` untouched, a named departure.
    PSEUDONYMISE_MEMO_DATED = ("annotation", "journal")
    # The note kinds a coder owns and QualCoder can hide: the four tables
    # with an `owner` column and a `_visible` view (app.py:1518-1561 at
    # 9bddf17). A note rewrite needs no allow_hidden_coder (it changes no
    # coding decision, ruling 7.3(3)'s line), and the notes of hidden
    # coders it rewrites are counted, never named (Brief 2 fix round 1,
    # QA-B2-2).
    PSEUDONYMISE_MEMO_OWNED = ("code_text", "annotation", "code_av",
                               "code_image")
    # The first line `_pseudonymise_journal_body` writes. A journal entry
    # whose public part opens with it is taken to be this server's own
    # record of an earlier run: a HEURISTIC, by its first line, used to
    # count and warn, never to skip the entry.
    PSEUDONYMISE_EARLIER_RUN_RE = re.compile(
        r"Pseudonymisation run, \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.")

    @staticmethod
    def _pseudonymise_field_pair(compiled, values) -> Dict[str, int]:
        """Both readings of a set of labels or attribute values.

        None of these fields has a private part, so each is read as it
        stands. A value that is not a string (SQLite stores what it is
        given) carries no name under either reading.
        """
        pair = {"wide": 0, "whole_word": 0}
        for value in values:
            if not isinstance(value, str):
                continue
            if compiled.carries_a_name(value):
                pair["wide"] += 1
            if compiled.pattern.search(value):
                pair["whole_word"] += 1
        return pair

    # The file-text block's two fixed notes (v0.13, Brief 1, 3.3).
    PSEUDONYMISE_FILE_TEXT_NOTE = (
        "These are occurrences in the file text, not fields. The wide "
        "count is a heuristic that reads the text the way a person would, "
        "so it includes a name inside a longer word, in any letter case, "
        "spelled with an invisible character or a different Unicode "
        "normalisation, and a name of several words however its parts "
        "are joined. The whole-word count beside it is what this run's "
        "own rule matched, so on the file this run rewrote it is normally "
        "zero and the difference between the two numbers is the whole of "
        "what the rewrite deliberately does not touch. Occurrences chosen "
        "to be left as they were are in both counts, under left_by_choice, "
        "or under another kind where the wide count reads one differently "
        "(joined to the next word by an invisible character, say). "
        "by_reason says "
        "which kind each occurrence is; the split is a heuristic and the "
        "total is not, and so is the charging of an occurrence to one "
        "entry where two entries could claim it (the occurrence is "
        "counted either way); a spelling that only case-folding reaches "
        "is charged to normalisation_variants, which is part of that "
        "heuristic. On a file this run did not rewrite, nothing was put "
        "back by this run, so put_back_by_a_pseudonym is 0, the "
        "whole-word count stands as it is beside the reason the file was "
        "not rewritten, and those whole words are their own kind in "
        "by_reason, whole_word_in_a_file_not_rewritten, so the kinds "
        "still add up. A name inside a longer word is usually a "
        "different word (Thomasson) and is normally left as it is; a "
        "case label such as Thomas_P01 is the exception, renamed with "
        "rename_case, and a file named after the person with rename_file. "
        "This block reads every file that has stored text, including the "
        "ones this run does not touch, as they will be after the run, so "
        "a count in another file may be a different person with the same "
        "name, to be run with its own mapping. The counts are of the "
        "spellings you gave; a look-alike letter from another script is "
        "not caught.")
    PSEUDONYMISE_LONGER_WORDS_NOTE = (
        "The longer words this preview lists share one budget of {budget} "
        "characters, spent in the order of the files above; it ran out, so "
        "the rest are counted under inside_a_longer_word and not listed, "
        "and each list it cut says longer_words_truncated.")
    PSEUDONYMISE_DETAIL_NOTE = (
        "Full detail is given for the file this call names; every other "
        "file that still shows a name has one row, its id, its name and "
        "the two readings' counts, for up to {compact} files, and past "
        "that is listed by id only in more_files_showing_a_name. The "
        "totals and the warnings cover every file either way. Call again "
        "with residue_detail=\"project\" for the full detail of up to "
        "{full} files and one such row for up to {compact} more.")
    PSEUDONYMISE_IN_PART_NOTE = (
        "{count} file(s) were counted in part: each count stopped at this "
        "preview's budget (the number of matches, or the work of the "
        "questions a count asks about a name before a composing mark) after "
        "it had found a name, so a name certainly shows in each. Each is "
        "listed in files_counted_in_part, with shows_a_name true and "
        "occurrences_at_least, the occurrences found before it stopped, a "
        "lower bound ({at_least} in all). A count that stops is charged all "
        "it spent, like any other, so every file after it that is not too "
        "large for this mapping is past the budget.")
    PSEUDONYMISE_NOT_COUNTED_NOTE = (
        "{count} file(s) were not counted in full, because the files read "
        "before them had spent one of this preview's two budgets: the work "
        "(the characters the count reads times the length of the names, "
        "and a little more for every character, more again in text that is "
        "not plain ASCII) or the number of matches. Each is listed in files_not_counted and was "
        "still asked whether any name shows in it, and every one that does "
        "is in the totals and the warnings. Preview each on its own to count "
        "more of it: the file a call names is read first, with the first "
        "claim on the budgets, and none of these is too large for them, so "
        "each is counted there, in full or, if it holds more matches than "
        "the budget allows, in part.")
    PSEUDONYMISE_NOT_CHECKED_NOTE = (
        "{count} file(s) were not checked at all: the files read before "
        "them had spent this preview's budget for counting, and then its "
        "budget for asking whether a name shows (which costs as much as a "
        "count on a file where no name shows), or the question alone was "
        "larger than that budget. They are listed in files_not_checked and "
        "are not reported clean: preview them one at a time, or use fewer "
        "names, to check them. The file a call names is read first, and "
        "none of these is too large to be counted there, in full or in "
        "part.")
    PSEUDONYMISE_PDF_NOTE = (
        "{count} PDF source(s) were not counted in full, because the files "
        "read before them had spent this preview's budget. Each is listed "
        "in files_not_counted (asked whether any name shows) or in "
        "files_not_checked, and none is reported clean. A PDF source cannot "
        "be named for a preview (this tool rewrites text sources only), so "
        "it cannot be previewed on its own; only a preview with fewer "
        "names, which costs less for every file, can reach further.")
    PSEUDONYMISE_TOO_LARGE_NOTE = (
        "{count} file(s) are too large to count in full with this many "
        "names: each one's estimated cost, the characters the count reads "
        "times the length of the names (a unit for each ten characters of "
        "a name) and a little more for every character, is more than this "
        "preview's whole budget ({budget} units), so it is not counted, "
        "whatever the order of the files. This is decided before any file "
        "is read, and closes nothing for the files after it. Each is listed "
        "in files_too_large_for_this_mapping and none is reported clean: "
        "each is asked whether any name shows only when that question fits "
        "its own budget ({check} units), and is otherwise listed in "
        "files_not_checked. The rewrite applies to the file this call "
        "rewrites either way. {remedy}")
    # The too-large note's last sentence (fix round 6, the fourth
    # re-verification's R4-1): a PDF source cannot be named, and is read
    # after the file a call names and the files before it, so fewer names
    # is only hedged for it, as in the PDF sentence of the warning.
    PSEUDONYMISE_TOO_LARGE_REMEDY = (
        "Fewer names (the mapping split in two) would let them be counted.")
    PSEUDONYMISE_TOO_LARGE_REMEDY_PDF = (
        "A PDF source cannot be named for a preview, so only a preview with "
        "fewer names, which costs less for every file, could reach them.")
    PSEUDONYMISE_TOO_LARGE_REMEDY_MIXED = (
        "Fewer names (the mapping split in two) would let the {text} text "
        "file(s) among them be counted; the {pdf} PDF source(s) among them "
        "cannot be named for a preview, so only a preview with fewer names, "
        "which costs less for every file, could reach them.")
    PSEUDONYMISE_TOO_LARGE_FOR_ANY_NOTE = (
        "{count} file(s) are too large to count in a preview with any "
        "mapping: even with one short name, each one's estimated cost, the "
        "characters the count reads times that one name and a little more "
        "for every character, is more than this preview's whole budget "
        "({budget} units), so fewer names would not let it be counted. "
        "Each is listed in files_too_large_for_any_mapping and none is "
        "reported clean: "
        "each is asked whether any name shows only when that question fits "
        "its own budget ({check} units), and is otherwise listed in "
        "files_not_checked. The rewrite applies to the file this call "
        "rewrites either way.")

    @staticmethod
    def _pseudonymise_spend_words(entries: Sequence[Dict[str, Any]],
                                  left: int) -> Tuple[int, bool]:
        """List longer words until the preview's budget runs out.

        Every list a preview carries draws on one budget
        (`MAX_LONGER_WORDS_TOTAL_CHARS`, the lead's ruling on S-1), spent
        in the order the rows and entries are listed. The first word that
        does not fit ends the listing for the whole preview, so what is
        listed is a prefix of that order and the same on every call;
        every list it cut says `longer_words_truncated`.
        Returns (what is left, whether anything was cut).
        """
        cut = False
        for entry in entries:
            words = entry.get("longer_words")
            if not words:
                continue
            kept = []
            for item in words:
                if len(item["word"]) > left:
                    left = 0
                    break
                kept.append(item)
                left -= len(item["word"])
            if len(kept) < len(words):
                entry["longer_words"] = kept
                entry["longer_words_truncated"] = True
                cut = True
        return left, cut

    # The two values `residue_detail` takes (fix round 1, the owner's
    # "compact by default" ruling).
    RESIDUE_DETAIL = ("file", "project")

    @staticmethod
    def _pseudonymise_capped(items: List[Dict[str, Any]], key: str,
                             row: Dict[str, Any], flag: str) -> None:
        """At most `MAX_RESIDUE_ENTRY_ROWS` of one of a row's lists."""
        from . import pseudonymise as engine

        if len(items) > engine.MAX_RESIDUE_ENTRY_ROWS:
            row[key] = items[:engine.MAX_RESIDUE_ENTRY_ROWS]
            row[flag] = True
        else:
            row[key] = items

    def _pseudonymise_file_text(self, compiled, plan: Optional[Dict[str, Any]],
                                may_echo_names: bool,
                                detail: str = "file") -> Dict[str, Any]:
        """The file-text block: the names left in every file's text.

        Every source row with stored text is read, the one file this run
        rewrites, the files it does not, and the PDF sources it refuses,
        as the text will be AFTER the run: the rewritten file's text is
        the plan's `new_text`, already computed, and every other file's
        is its stored text, because the rewriter found nothing there or
        was never asked. Counted here, in the read phase, and never in
        `pseudonymise_plan`, which is built a second time inside the
        write transaction, nor in the signed effect.

        The file this call names is read first, from the same budgets as
        every other file, so it has the first claim on them (the lead's
        ruling 1 as amended, fix round 4); every other file then spends
        what it leaves, in `source.id` order: the work, the characters the
        count reads (its NFKC reading, fix round 6) times (the forms' units,
        by their length, plus a per-character term), and the matches. The
        lead's four rules (fix round 5): everything a count spends is
        charged, a count that stops part-way too, so the time is bounded
        by the budgets alone; a file whose estimate passes the EMPTY work
        budget is too large for this mapping, decided before counting,
        listed in `files_too_large_for_this_mapping` and closing nothing
        (in `files_too_large_for_any_mapping` when even one name's estimate
        passes it, so that fewer names is never offered in vain);
        a count that stops part-way certainly found a name and is listed
        in `files_counted_in_part` with a lower bound; a PDF source, which
        cannot be named, gets its own note and sentence. Past the work or
        the matches, a file gets the cheap question only, "does any name
        show here", charged to a budget of its own and decided the same
        way, and is listed in `files_not_counted`, and so does every file
        after it; past the question's budget, or too large for it, a file
        is listed in `files_not_checked`. No file is omitted for want of
        budget and none is reported clean when it is not.

        Compact by default (the owner's ruling of 2026-09-23): full detail
        for the file this call names; for every other file one row per
        file that still shows a name, its id, its name and the two
        readings' counts, nothing else. `detail="project"` gives every
        file its full row. The totals are always complete, whatever the
        detail and whatever the caps, and the warnings read the totals
        alone, so folding the detail can never silence one.

        On the `use_project_pseudonyms` path (`may_echo_names=False`)
        every `form` is taken out and no longer word is collected. The
        file's own NAME is returned on both paths (ruling 12), as
        `preview["files"][].name` always was. `scanned.characters` holds
        the rewritten file's new length, so the preview takes it out
        where it leaves that length out (v0.15.3).

        The occurrences a run leaves by a list (the plan's
        `left_new_spans`, v0.15.3) are passed to the count of the file it
        rewrites, mapped through the import's markers where its text is
        read without them, and counted under `left_by_choice` where the
        reader's reading reads them as the rewrite matched them, or does
        not see them at all (`names_left_in_text`). On the
        `use_project_pseudonyms` path the rows per entry keep those out
        and each full file row gives their number once, as
        `left_by_choice`: beside the entries' pseudonyms, a row per entry
        counting a left occurrence would tell which name it is.
        """
        from . import pseudonymise as engine

        rows = self.conn.execute(
            "SELECT id, name, fulltext, mediapath FROM source "
            "ORDER BY id").fetchall()
        rewritten = ({item["file_id"]: item["new_text"]
                      for item in plan["files"]} if plan else {})
        # Where each occurrence the run leaves stands in the new text
        left = ({item["file_id"]: item["left_new_spans"]
                 for item in plan["files"] if item.get("left_new_spans")}
                if plan else {})
        chosen = (plan["eligible"][0][0]
                  if plan and plan.get("eligible") else None)
        sources = []
        for row in rows:
            text = row["fulltext"]
            if not isinstance(text, str) or text == "":
                continue
            fid = int(row["id"])
            if doc_readers.leaves_markers(row["mediapath"]):
                # A reader sees a name whole where Exegete's import left a
                # note's marker inside it ("Maria[Comment 1] Brown"), so a
                # Word, OpenDocument or RTF file's names are counted with
                # the markers taken out (0.14.3).
                if fid in rewritten:
                    if fid in left:
                        # The places of the occurrences left move with the
                        # markers before them, read over the same new text
                        left[fid] = engine.spans_without_markers(
                            rewritten[fid], left[fid],
                            doc_readers.NOTE_MARKER)
                    rewritten[fid] = engine.without_markers(
                        rewritten[fid], doc_readers.NOTE_MARKER)
                text = engine.without_markers(text, doc_readers.NOTE_MARKER)
            if fid in rewritten:
                sources.append((fid, row["name"], rewritten[fid], None))
                continue
            if str(row["mediapath"] or "").lower().endswith(".pdf"):
                # A PDF that 3.8.2 stored as the file itself holds no text
                # to count names in, and its bytes are never read out,
                # not even as a longer word (fix round 1)
                if pdf_text_problem(text) == PDF_STORED_AS_TEXT:
                    continue
                reason = "pdf_source"
            elif fid == chosen:
                reason = "no_match"
            else:
                reason = "another_file"
            sources.append((fid, row["name"], text, reason))
        # The file this call names first, whatever its id, then the rest
        # in `source.id` order: the budget is spent where the researcher
        # is looking before anywhere else.
        sources.sort(key=lambda source: (source[0] != chosen, source[0]))

        work_done = 0
        check_done = 0
        matches_left = engine.MAX_RESIDUE_SCAN_MATCHES
        past_budget = False
        past_check = False
        wide_total = 0
        whole_word_total = 0
        by_reason = {reason: 0 for reason in engine.TEXT_RESIDUE_REASONS}
        by_reason["unattributed"] = 0
        showing = 0
        showing_not_counted = 0
        whole_word_above_wide = 0
        counted = 0
        characters = 0
        not_counted: List[int] = []
        not_checked: List[int] = []
        too_large_ids: List[int] = []
        beyond_ids: List[int] = []
        beyond_showing = 0
        beyond_not_checked = 0
        named_beyond = False
        in_part: List[int] = []
        at_least_total = 0
        pdf_past_showing = 0
        pdf_past_unchecked = 0
        pdf_large = 0
        pdf_large_showing = 0
        pdf_large_unchecked = 0
        too_large_showing = 0
        too_large_not_checked = 0
        named_too_large = False
        named_shows: Optional[bool] = None
        listed: List[Dict[str, Any]] = []
        full_rows = 0
        compact_rows = 0
        more: List[int] = []
        truncated = False
        words_left = engine.MAX_LONGER_WORDS_TOTAL_CHARS
        words_cut = False
        for fid, name, text, reason in sources:
            characters += len(text)
            full = detail == "project" or fid == chosen
            base: Dict[str, Any] = {"file_id": fid, "name": name}
            head = dict(base)
            if full:
                head["rewritten_by_this_run"] = reason is None
                if reason is not None:
                    head["file_not_rewritten_because"] = reason
            # Priced at the length of what the count reads (fix round 6,
            # B4-1), measured once for both estimates.
            length = engine.reading_length(
                text, stop_past_work=engine.MAX_RESIDUE_SCAN_WORK)
            work = engine.residue_work(compiled, text, length)
            named = fid == chosen
            pdf = reason == "pdf_source"
            found = None
            stop: Dict[str, Any] = {}
            # The lead's four rules (fix round 5). Too large for this
            # mapping is decided before counting, by the estimate against
            # an EMPTY budget (rule 2), so it depends on the file alone and
            # closes nothing for the files after it. Otherwise a file is
            # counted from what the files before it left (the file this
            # call names first, with the first claim, ruling 1 as
            # amended), or is past the budget once they have spent it;
            # passed, the budget stays passed, so which files are counted
            # depends on the order and the sizes alone.
            too_large = work > engine.MAX_RESIDUE_SCAN_WORK
            # Too large even for a mapping of one name: no mapping could
            # let it be counted, so fewer names is never its remedy.
            beyond = too_large and engine.residue_work_at_one_form(
                text, length) > engine.MAX_RESIDUE_SCAN_WORK
            large_here = too_large and not beyond
            if too_large:
                pass
            elif (past_budget or matches_left <= 0
                  or work_done + work > engine.MAX_RESIDUE_SCAN_WORK):
                past_budget = True
            else:
                found = engine.names_left_in_text(
                    compiled, text,
                    list_longer_words=may_echo_names and full,
                    rewritten_by_this_run=reason is None,
                    max_matches=matches_left,
                    max_extra_work=(engine.MAX_RESIDUE_SCAN_WORK
                                    - work_done - work),
                    stopped=stop,
                    left_spans=left.get(fid, ()) if reason is None else ())
                # Everything spent is charged (rule 1), a count that
                # stopped part-way as fully as one that finished.
                spent = found if found is not None else stop
                work_done += work + spent["extra_work"]
                matches_left -= spent["matches"]
            compact: Optional[Dict[str, Any]] = None
            if found is not None:
                counted += 1
                occurrences = found["occurrences"]
                wide_total += occurrences["wide"]
                whole_word_total += occurrences["whole_word"]
                by_reason["unattributed"] += found["unattributed"]
                for entry in found["entries"]:
                    for kind in engine.TEXT_RESIDUE_REASONS:
                        by_reason[kind] += entry[kind]
                shows = bool(occurrences["wide"] or occurrences["whole_word"])
                if not shows:
                    continue
                if occurrences["whole_word"] > occurrences["wide"]:
                    whole_word_above_wide += 1
                compact = {**base, "occurrences": occurrences}
                if full:
                    row_out = {**head, "counted": True,
                               "occurrences": occurrences,
                               "unattributed": found["unattributed"]}
                    if may_echo_names:
                        entries = found["entries"]
                        case_variants = found["case_variants_seen"]
                        spellings = found["normalisation_variants_seen"]
                    else:
                        entries, row_out["left_by_choice"] = \
                            self._pseudonymise_entries_without_left(
                                self._pseudonymise_without_forms(
                                    found["entries"]))
                        case_variants = self._pseudonymise_without_forms(
                            found["case_variants_seen"])
                        spellings = self._pseudonymise_without_forms(
                            found["normalisation_variants_seen"])
                    self._pseudonymise_capped(entries, "entries", row_out,
                                              "entries_truncated")
                    self._pseudonymise_capped(
                        case_variants, "case_variants_seen", row_out,
                        "case_variants_seen_truncated")
                    self._pseudonymise_capped(
                        spellings, "normalisation_variants_seen", row_out,
                        "normalisation_variants_seen_truncated")
            elif stop:
                # Stopped part-way at a budget (rule 3): every stop comes
                # on a match, so a name certainly shows, and the count is
                # a lower bound. No remedy is given: none is needed to
                # know that a name shows, and for a file dense enough to
                # pass the match budget alone none would work.
                in_part.append(fid)
                at_least_total += stop["at_least"]
                shows = True
                compact = {**base, "counted": False,
                           "occurrences_at_least": stop["at_least"]}
                row_out = {**head, "counted": False, "counted_in_part": True,
                           "occurrences_at_least": stop["at_least"]}
                if full:
                    row_out["shows_a_name"] = True
            else:
                # Not counted: too large for this mapping, or past the
                # budget. The file this call names is never past it (it
                # is read first), so here it is too large. The cheap
                # question, "does any name show here", has a budget of its
                # own (fix round 2, the lead's ruling on B-2), decided the
                # same way (rule 2): a question too large for that budget
                # alone is not asked and closes nothing; otherwise it is
                # asked from what the files before left, and once passed
                # the budget stays passed.
                if beyond:
                    beyond_ids.append(fid)
                elif too_large:
                    too_large_ids.append(fid)
                    pdf_large += pdf
                if named:
                    named_beyond = beyond
                if work > engine.MAX_RESIDUE_CHECK_WORK:
                    ask = False
                elif past_check or check_done + work > \
                        engine.MAX_RESIDUE_CHECK_WORK:
                    ask = False
                    past_check = True
                else:
                    ask = True
                    check_done += work
                if ask:
                    not_counted.append(fid)
                    shows = compiled.carries_a_name(text)
                    if named:
                        named_too_large = True
                        named_shows = shows
                    if shows:
                        showing_not_counted += 1
                        too_large_showing += large_here
                        pdf_large_showing += pdf and large_here
                        beyond_showing += beyond
                        pdf_past_showing += pdf and not too_large
                        compact = {**base, "counted": False}
                    elif not full:
                        continue
                    row_out = {**head, "counted": False}
                    if full:
                        row_out["shows_a_name"] = shows
                else:
                    # Not checked, never reported clean. Named by id in
                    # `files_not_checked` and in the warning; a full row
                    # says so where the detail asks for one.
                    not_checked.append(fid)
                    too_large_not_checked += large_here
                    pdf_large_unchecked += pdf and large_here
                    beyond_not_checked += beyond
                    pdf_past_unchecked += pdf and not too_large
                    if named:
                        named_too_large = True
                        named_shows = None       # not checked either
                    if not full:
                        continue
                    shows = False
                    row_out = {**head, "counted": False, "checked": False}
                if full and too_large:
                    row_out["too_large_for_any_mapping" if beyond
                            else "too_large_for_this_mapping"] = True
            if shows:
                showing += 1
            if full and full_rows < engine.MAX_RESIDUE_FILE_ROWS:
                if found is not None and may_echo_names:
                    words_left, cut = self._pseudonymise_spend_words(
                        row_out["entries"], words_left)
                    words_cut = words_cut or cut
                listed.append(row_out)
                full_rows += 1
                continue
            if compact is not None and \
                    compact_rows < engine.MAX_RESIDUE_COMPACT_ROWS:
                listed.append(compact)
                compact_rows += 1
                continue
            truncated = True
            if shows:
                more.append(fid)

        block: Dict[str, Any] = {
            "counts": "occurrences in the stored text, not fields",
            "detail": detail,
            "scanned": {"files": len(sources), "characters": characters,
                        "not_rewritten_by_this_run":
                            sum(1 for source in sources
                                if source[3] is not None)},
            "totals": {"occurrences": {"wide": wide_total,
                                       "whole_word": whole_word_total},
                       "files_showing_a_name": showing,
                       "files_showing_a_name_not_counted":
                           showing_not_counted,
                       "files_not_checked": len(not_checked),
                       "files_too_large_for_this_mapping":
                           len(too_large_ids),
                       "files_too_large_showing_a_name": too_large_showing,
                       "files_too_large_not_checked": too_large_not_checked,
                       "files_too_large_for_any_mapping": len(beyond_ids),
                       "files_too_large_for_any_mapping_showing_a_name":
                           beyond_showing,
                       "files_too_large_for_any_mapping_not_checked":
                           beyond_not_checked,
                       "files_counted_in_part": len(in_part),
                       "occurrences_at_least": at_least_total,
                       "pdf_sources_past_the_budget_showing_a_name":
                           pdf_past_showing,
                       "pdf_sources_past_the_budget_not_checked":
                           pdf_past_unchecked,
                       "pdf_sources_too_large_for_this_mapping": pdf_large,
                       "pdf_sources_too_large_showing_a_name":
                           pdf_large_showing,
                       "pdf_sources_too_large_not_checked":
                           pdf_large_unchecked,
                       "named_file_too_large": named_too_large,
                       "named_file_too_large_for_any_mapping": named_beyond,
                       "files_whole_word_above_wide": whole_word_above_wide,
                       "by_reason": by_reason},
            "files": listed,
            "files_counted": counted,
            "files_counted_in_part": in_part,
            "files_not_counted": not_counted,
            "files_not_checked": not_checked,
            "files_too_large_for_this_mapping": too_large_ids,
            "files_too_large_for_any_mapping": beyond_ids,
            "files_truncated": truncated,
            "more_files_showing_a_name": more,
            "reading_note": self.PSEUDONYMISE_FILE_TEXT_NOTE,
        }
        if detail == "file":
            block["detail_note"] = self.PSEUDONYMISE_DETAIL_NOTE.format(
                compact=f"{engine.MAX_RESIDUE_COMPACT_ROWS:,}",
                full=engine.MAX_RESIDUE_FILE_ROWS)
        if words_cut:
            block["longer_words_note"] = \
                self.PSEUDONYMISE_LONGER_WORDS_NOTE.format(
                    budget=f"{engine.MAX_LONGER_WORDS_TOTAL_CHARS:,}")
        if named_too_large:
            block["totals"]["named_file_shows_a_name"] = named_shows
        # Each note speaks of its own cause and its own remedy (fix round
        # 5, the lead's four rules): counted in part; past the budget
        # because the files before spent it; the same for a PDF source,
        # which cannot be previewed on its own; too large for this mapping.
        large = set(too_large_ids) | set(beyond_ids)
        pdfs = {source[0] for source in sources
                if source[3] == "pdf_source"} - large
        past_counted = sum(1 for fid in not_counted
                           if fid not in large and fid not in pdfs)
        past_checked = sum(1 for fid in not_checked
                           if fid not in large and fid not in pdfs)
        pdf_past = sum(1 for fid in not_counted + not_checked
                       if fid in pdfs)
        if in_part:
            block["files_counted_in_part_note"] = \
                self.PSEUDONYMISE_IN_PART_NOTE.format(
                    count=len(in_part), at_least=at_least_total)
        if past_counted:
            block["files_not_counted_note"] = \
                self.PSEUDONYMISE_NOT_COUNTED_NOTE.format(count=past_counted)
        if past_checked:
            block["files_not_checked_note"] = \
                self.PSEUDONYMISE_NOT_CHECKED_NOTE.format(count=past_checked)
        if pdf_past:
            block["pdf_sources_not_counted_note"] = \
                self.PSEUDONYMISE_PDF_NOTE.format(count=pdf_past)
        if too_large_ids:
            text_large = len(too_large_ids) - pdf_large
            remedy = (self.PSEUDONYMISE_TOO_LARGE_REMEDY if not pdf_large
                      else self.PSEUDONYMISE_TOO_LARGE_REMEDY_PDF
                      if not text_large
                      else self.PSEUDONYMISE_TOO_LARGE_REMEDY_MIXED.format(
                          text=text_large, pdf=pdf_large))
            block["files_too_large_note"] = \
                self.PSEUDONYMISE_TOO_LARGE_NOTE.format(
                    count=len(too_large_ids),
                    budget=f"{engine.MAX_RESIDUE_SCAN_WORK:,}",
                    check=f"{engine.MAX_RESIDUE_CHECK_WORK:,}",
                    remedy=remedy)
        if beyond_ids:
            block["files_too_large_for_any_mapping_note"] = \
                self.PSEUDONYMISE_TOO_LARGE_FOR_ANY_NOTE.format(
                    count=len(beyond_ids),
                    budget=f"{engine.MAX_RESIDUE_SCAN_WORK:,}",
                    check=f"{engine.MAX_RESIDUE_CHECK_WORK:,}")
        return block

    def pseudonymise_residue(self, compiled,
                             plan: Optional[Dict[str, Any]] = None,
                             may_echo_names: bool = True,
                             detail: str = "file",
                             memo_plan: Optional[Dict[str, Any]] = None
                             ) -> Dict[str, Any]:
        """Where the names would still be after the run (D1 3.9).

        Counts, never content, and PUBLIC memo parts only: a private
        zone is never read, so a name that only occurs there is not
        counted and not mentioned. How many memos carry such a zone IS
        reported, as a number, which is the trade S-P2(c) already makes
        elsewhere.

        The wide reading of every field is `compiled.carries_a_name`: the
        detector, or the rewriter's pattern, whichever finds a name (the
        union, the lead's ruling on QA-1), never the pattern alone. This
        block is the answer to "where do the names remain", so its
        reading has to be at least as wide as a human reader's:
        `Thomas_P01` is a case named after the participant, and the
        whole-word pattern called it clean, which is how this block came
        to report zero where five names survived (Security S2). The
        counts are therefore deliberately WIDER than the rewrite: a note
        reading "Thomas_Smith" is counted here and is not rewritten.

        Since v0.13 (ruling 5) every count is two readings in one
        object, `{"wide": N, "whole_word": M}`: `wide` is the reading
        above and `whole_word` is how many of the same fields this run's
        own rule matches (`compiled.pattern`, under the run's case mode).
        A note is read through `extract_ai_memo` for BOTH readings, so
        the whole-word half never reads a private part either.

        With a note plan (`rewrite_memos`, v0.13 Brief 2) each of the
        twelve note counts gains `wide_after_rewrite`: the wide reading
        over the public part as the run would leave it (the plan's own
        rewritten text for a note in it, the stored public part for every
        other note), and the block gains `after_rewrite_note`, which says
        why that number is not zero and, with phrases to keep (v0.15.4),
        that a name inside one stays. Labels and attribute values are
        never rewritten and gain nothing.

        With a note plan limited to one file (its `scope` "file", v0.15.5)
        each note count also gains `whole_word_after_rewrite`: the notes
        whose public part, as the run would leave it, the run's own rule
        still matches outside every phrase to keep, read by
        `pseudonymise_note_matches` as the plan reads a note. It counts
        the notes the run leaves (every note outside the file, and any of
        the file's left for a marker) with no second reading path, and
        `scope_note` and `after_rewrite_note` say that the file's notes
        alone are rewritten.
        """
        residue: Dict[str, Any] = {"counts": "fields, not occurrences",
                                   "memos": {}, "unreadable": []}
        private_zones = 0
        # A run limited to one file's notes (v0.15.5), with the phrases to
        # keep its plans read, for the count of the notes it leaves
        file_scope = (memo_plan or {}).get("scope") == "file"
        phrases = (plan or {}).get("keep_phrases") or ()
        # The public part each planned note would have after the run, by
        # field and key; every other note keeps the one it has.
        after_run: Dict[str, Dict[Any, str]] = {}
        if memo_plan is not None:
            for field in memo_plan["fields"]:
                after_run[field["table"]] = {
                    row["key"]: split_public_private_memo(
                        row["new_stored"])[0]
                    for row in field["rows"]}
        for table, column in self.PSEUDONYMISE_MEMO_FIELDS:
            key = table
            # The key is read only when the switch is on, so the scan a
            # run without it makes is the one it always made.
            selected = (column if memo_plan is None else
                        f"{self.PSEUDONYMISE_MEMO_KEYS[table]}, {column}")
            try:
                rows = self.conn.execute(
                    f"SELECT {selected} FROM {table} "
                    f"WHERE {column} IS NOT NULL AND {column} != ''"
                ).fetchall()
            except sqlite3.Error:
                # A table or column this schema does not have. Saying so
                # is better than a zero that reads as "no names here".
                residue["unreadable"].append(f"{table}.{column}")
                continue
            hits = {"wide": 0, "whole_word": 0}
            if memo_plan is not None:
                hits["wide_after_rewrite"] = 0
            if file_scope:
                hits["whole_word_after_rewrite"] = 0
            rewritten = after_run.get(table, {})
            for row in rows:
                value = row[-1]
                if not isinstance(value, str):
                    continue
                if memo_has_private_zone(value):
                    private_zones += 1
                public = extract_ai_memo(value)
                # The wide reading is the union of the two matchers, so a
                # field the run's own rule matches is always counted in it.
                if compiled.carries_a_name(public):
                    hits["wide"] += 1
                if compiled.pattern.search(public):
                    hits["whole_word"] += 1
                if memo_plan is None:
                    continue
                after = rewritten.get(row[0], public)
                if compiled.carries_a_name(after):
                    hits["wide_after_rewrite"] += 1
                # The run's own rule over the note as the run leaves it,
                # a match inside a phrase to keep left out, as the plan
                # leaves it out
                if file_scope and compiled.pattern.search(after) and \
                        self.pseudonymise_note_matches(compiled, after,
                                                       phrases)[0]:
                    hits["whole_word_after_rewrite"] += 1
            residue["memos"][key] = hits
        residue["memos_with_private_zones_not_scanned"] = private_zones

        for table, column, key in self.PSEUDONYMISE_LABEL_FIELDS:
            try:
                rows = self.conn.execute(
                    f"SELECT {column} FROM {table} "
                    f"WHERE {column} IS NOT NULL").fetchall()
            except sqlite3.Error:
                residue["unreadable"].append(f"{table}.{column}")
                continue
            residue[key] = self._pseudonymise_field_pair(
                compiled, (row[0] for row in rows))

        try:
            rows = self.conn.execute(
                "SELECT a.value FROM attribute a JOIN attribute_type t "
                "ON t.name = a.name WHERE t.valuetype != 'numeric' "
                "AND a.value IS NOT NULL AND a.value != ''").fetchall()
            residue["attribute_values"] = self._pseudonymise_field_pair(
                compiled, (row[0] for row in rows))
        except sqlite3.Error:
            residue["unreadable"].append("attribute.value")

        folder = Path(self.db_path).parent
        present = []
        for name in self.PSEUDONYMISE_SIDECARS:
            try:
                if (folder / name).is_file():
                    present.append(name)
            except OSError:
                continue
        residue["sidecars_present"] = present
        residue["reading_note"] = (
            "These counts are a heuristic that reads wider than the "
            "rewrite: any occurrence a person would see, including inside "
            "a longer word and in any case, and a name of several words "
            "however its parts are joined. That is deliberate, because a "
            "report that says where names remain should not under-report. "
            "It does mean a short name is generous: an entry for 'Ed' "
            "counts every note that says 'edited' or 'provided'. Read a "
            "high count as a list of fields to check, not as a count of "
            "names. The reading is of the spelling you gave, compared "
            "after Unicode normalisation with invisible characters "
            "removed; a look-alike letter from another script is not "
            "caught. Beside each wide count is the whole-word count, "
            "which is what this run's own rule matches in the same "
            "fields; the gap between the two is what the wide reading "
            "adds, and a wide count that has run far ahead of its "
            "whole-word count is the sign of a short name.")
        # One file per call (decision A), and the report is still the
        # whole project: said here once, and once in the description.
        # `search_memos` reads all twelve note fields since v0.14 (it
        # read three, the code, file and annotation notes, and the note
        # said so); `search_files` matches an escaped literal with no
        # normalisation and no separator flexibility, so a researcher
        # sent there gets a narrower answer than this block's and is
        # told so (cross-check, both corrections).
        # v0.15.0, not presuming QualCoder, piece 11: each clause about
        # QualCoder or a saved place only on its sign, a hidden coder
        # (hidden_coder_count) or a saved place that holds a row
        # (saved_places_in_use, read once per preview); the rest always.
        # Hiding a coder is a setting QualCoder makes (Exegete writes
        # every coder visible); get_coded_segments' `coder` reads that
        # coder's codings with their notes, while no read of Exegete's
        # gives a hidden coder's annotations (fix round 1)
        hidden_coders = (
            "; it leaves out the coding notes and annotations of a coder "
            "the project hides (a visibility setting made in QualCoder); "
            "get_coded_segments reads that coder's coding notes when the "
            "coder is named"
            if self.hidden_coder_count() > 0 else "")
        places = self.saved_places_in_use()
        unreached = [
            "the stored copy and stored path of an imported file (the copy "
            "in the project folder keeps the name it was imported under "
            "and, for a document, the original text)"]
        unreached += [words for key, words in (
            ("saved_graphs", "saved graph labels"),
            ("saved_displays_and_filters", "saved table displays and "
                                           "filters"),
            ("saved_queries", "QualCoder's saved SQL queries"))
            if places[key]]
        listed = (unreached[0] if len(unreached) == 1 else
                  ", ".join(unreached[:-1]) + ", or " + unreached[-1])
        # With memo_scope "file" (v0.15.5) the notes rewritten are this
        # file's alone, so the first sentences say so; the report is still
        # the whole project
        scope = (self.PSEUDONYMISE_SCOPE_FILE if file_scope else
                 "file_id chooses which file is rewritten. The notes and the "
                 "report always cover the whole project. ")
        residue["scope_note"] = (
            scope + "This block covers the "
            "notes, the "
            "labels and the attribute values as fields, and the file text "
            "of every file with stored text as occurrences, under "
            "file_text. Each count is two readings, wide and whole-word. "
            "To find the notes a count points at, search_memos searches "
            "the public part of all twelve fields and gives each result's "
            f"kind{hidden_coders}. "
            "search_files reads narrower than this block does (a plain "
            "substring, no normalisation), so a name it does not find may "
            "still be counted here. The labels include case and file "
            "names, which rename_case and rename_file change. A rename "
            "does not reach, and this block does not read, "
            f"{listed}.")
        # Only when the project holds the folder with something in it
        # (piece 11; v0.15.0: not the empty one Exegete makes), by the
        # history's own check; imported here, as that module imports
        # this one
        from . import qualcoder_history
        if qualcoder_history.ai_data_found(folder):
            # QualCoder's, not 4.0's alone: 3.8.2 makes the folder too
            # (fix round 1)
            residue["ai_data_note"] = (
                "QualCoder's ai_data folder (chat history and the search "
                "index) is never read or written by Exegete and is not "
                "scanned; it may still hold the previous text.")
        if memo_plan is not None:
            # With phrases to keep, one sentence more (v0.15.4); the note's
            # own words stay those of every other run. With memo_scope
            # "file" (v0.15.5), both in the form that names the third count
            residue["after_rewrite_note"] = (
                (self.PSEUDONYMISE_AFTER_REWRITE_FILE_NOTE if file_scope
                 else self.PSEUDONYMISE_AFTER_REWRITE_NOTE)
                + ((self.PSEUDONYMISE_AFTER_REWRITE_FILE_PHRASES
                    if file_scope else
                    self.PSEUDONYMISE_AFTER_REWRITE_PHRASES)
                   if phrases else ""))
        try:
            residue["file_text"] = self._pseudonymise_file_text(
                compiled, plan, may_echo_names, detail)
        except sqlite3.Error:
            residue["unreadable"].append("source.fulltext")
        if not residue["unreadable"]:
            residue.pop("unreadable")
        return residue

    # v0.13, Brief 2, 5.5, with the lead's fourth answer to the hand-off
    # note: the measured drop is eleven to six, not to zero, and the
    # preview says why before the researcher reads the number.
    PSEUDONYMISE_AFTER_REWRITE_NOTE = (
        "With rewrite_memos on, the note counts are read twice: wide as the "
        "project stands, and wide_after_rewrite as it would stand after the "
        "run. The second number is not zero and is not meant to be. The "
        "rewrite replaces whole words in the case mode you chose; the wide "
        "reading is wider, so a name inside a longer word, in a different "
        "letter case, or spelled with its parts joined is still counted and "
        "is still there. A pseudonym that contains a name from the mapping, "
        "or forms one with the words around it, writes that name into the "
        "notes it rewrites, where wide_after_rewrite counts it too. Read what "
        "remains as a list of fields to check by hand.")
    # The residue's first sentences, and its note on the counts after the
    # run, where memo_scope "file" keeps the rewrite to this file's notes
    # (v0.15.5): the rest are counted as they stand, and a third count
    # says how many the run's own rule still matches
    PSEUDONYMISE_SCOPE_FILE = (
        "file_id chooses which file is rewritten. With memo_scope \"file\", "
        "only this file's notes are rewritten and the rest are counted as "
        "they stand; the report always covers the whole project. ")
    PSEUDONYMISE_AFTER_REWRITE_FILE_NOTE = (
        "With rewrite_memos on and memo_scope \"file\", only this file's "
        "notes are rewritten, and the note counts are read three times: wide "
        "as the project stands, wide_after_rewrite as it would stand after "
        "the run, and whole_word_after_rewrite, the notes this run's own rule "
        "would still match after it, outside every phrase to keep. The third "
        "counts the notes the run leaves as they are (every note outside "
        "this file, and any of this file's left for a marker) and any note "
        "into which a pseudonym writes a name back. wide_after_rewrite is not "
        "zero and is not meant to be: the rewrite replaces whole words in the "
        "case mode you chose, and the wide reading is wider, so a name inside "
        "a longer word, in a different letter case, or spelled with its "
        "parts joined is still counted and is still there. Read what remains "
        "as a list of fields to check by hand.")
    PSEUDONYMISE_AFTER_REWRITE_FILE_PHRASES = (
        " A name inside a phrase to keep stays in the notes as it is: "
        "wide_after_rewrite counts it, and whole_word_after_rewrite does "
        "not.")

    def _pseudonymise_by_owner(self, item: Dict[str, Any],
                               ai_coder_names: Sequence[str]
                               ) -> Dict[str, Any]:
        """Whose codings this run would CHANGE, by owner.

        Changed rows, not every row of the file: the question a preview
        exists to answer is whose work is at stake, and a row the run
        leaves exactly where it is is not at stake. D1 3.5's worked
        example adds `ai_owned` and `by_owner` up to the file's total,
        which would report thirty codings as affected on a run that
        moves two; `changed` is stated beside them so the reading is not
        left to arithmetic.

        Names come from the visibility map: a hidden coder never appears
        here and is counted in `hidden_coder_rows` instead. Rows under
        this server's own AI coder names fold into `ai_owned` through the
        one helper that defines them (D7), never a literal; QualCoder
        4.0's own assistant string is another tool's work and stays in
        `by_owner` under a heuristic label.
        """
        ai_names = set(ai_coder_names)
        per_owner: Dict[str, int] = {}
        ai_owned = 0
        changed = 0
        for row in item["rows"]["code_text"]:
            mapped = row["map"]
            if mapped is None or mapped.change == "unchanged":
                continue
            changed += 1
            if row.get("hidden"):
                continue                      # counted, never named
            owner = row["owner"] or ""
            if owner in ai_names:
                ai_owned += 1
            else:
                per_owner[owner] = per_owner.get(owner, 0) + 1
        by_owner = [{"owner": owner, "codings": count}
                    for owner, count in sorted(per_owner.items(),
                                               key=lambda kv: (-kv[1], kv[0]))]
        for entry in by_owner:
            if entry["owner"] == KNOWN_AI_ASSISTANT_OWNER:
                entry["known_ai_assistant"] = True
        block: Dict[str, Any] = {
            "changed": changed,
            "ai_coder_names": list(ai_coder_names),
            "ai_owned": ai_owned,
            "by_owner": by_owner[:20],
        }
        if len(by_owner) > 20:
            block["more_owners"] = len(by_owner) - 20
        return block

    @staticmethod
    def _pseudonymise_without_forms(items: Sequence[Dict[str, Any]]
                                    ) -> List[Dict[str, Any]]:
        """The same diagnostics with the surface forms taken out.

        `form` is an ORIGINAL or a VARIANT: a real name. On the
        `use_project_pseudonyms` path the caller never supplied it, so
        reporting it would put the researcher's own reverse key into the
        conversation one name at a time, which is what D1 3.10 promises
        does not happen (Security S3). The entry index says which entry,
        which is what the model needs to relay the diagnostic; anyone who
        wants the name has the file.
        """
        return [{key: value for key, value in item.items() if key != "form"}
                for item in items]

    @staticmethod
    def _pseudonymise_entries_without_left(entries: Sequence[Dict[str, Any]]
                                           ) -> Tuple[List[Dict[str, Any]],
                                                      int]:
        """The residue's rows per entry on the `use_project_pseudonyms`
        path (v0.15.3), the occurrences counted under `left_by_choice`
        taken out, and their number, for the file's row.

        Each row's `left_by_choice` comes out of both its counts and the
        key goes; a row left with nothing is dropped, and the rest are
        put back in `names_left_in_text`'s order, most first. Beside the
        entries' pseudonyms and a text the assistant has read, a row per
        entry counting a left occurrence would tell which name that
        occurrence is, and with it the pseudonym (ruling 94); the file's
        row gives their number instead. The kinds that remain still add
        up to each row's wide count. An occurrence left that the count
        reads as another kind stays in its row under that kind.
        """
        kept = []
        total = 0
        for entry in entries:
            left = entry.get("left_by_choice", 0)
            total += left
            row = {key: value for key, value in entry.items()
                   if key != "left_by_choice"}
            if left:
                row["occurrences"] = {
                    **entry["occurrences"],
                    "wide": entry["occurrences"]["wide"] - left,
                    "whole_word": entry["occurrences"]["whole_word"] - left}
                if not (row["occurrences"]["wide"]
                        or row["occurrences"]["whole_word"]):
                    continue
            kept.append(row)
        kept.sort(key=lambda row: (-row["occurrences"]["wide"],
                                   -row["occurrences"]["whole_word"],
                                   row["entry"]))
        return kept, total

    @staticmethod
    def _pseudonymise_entries_only(conflicts: Sequence[Dict[str, Any]]
                                   ) -> List[Dict[str, Any]]:
        """The overlap diagnostic on the `use_project_pseudonyms` path
        (v0.15.3): each conflict's two entries, one row a conflict, so the
        count stands. Its form is a name, and its two spans, beside the
        entries' pseudonyms and a text the assistant has read, would pair
        names with their pseudonyms."""
        return [{"entry": conflict["entry"],
                 "loses_to_entry": conflict["loses_to_entry"]}
                for conflict in conflicts]

    @staticmethod
    def _pseudonymise_pre_existing(row: Dict[str, Any], pseudonym_of,
                                   withheld) -> Dict[str, Any]:
        """One row of `pre_existing_pseudonym_occurrences`, its pseudonym
        as the preview may quote it. A pseudonym withheld because it
        carries a name (the `use_project_pseudonyms` path) keeps its entry
        and count and loses its spans (v0.15.3): in a text the assistant
        has read, the text at each span is that pseudonym."""
        shown = {**row, "pseudonym": pseudonym_of(row["entry"])}
        if row["entry"] in withheld:
            shown.pop("spans", None)
            shown.pop("spans_truncated", None)
        return shown

    # The fixed sentences of the `occurrences` block (v0.15.3): what a
    # list of occurrences to leave does, and how to give one
    PSEUDONYMISE_OCCURRENCES_LEFT_NOTE = (
        "An occurrence left is left whole, with any name of the mapping "
        "inside or overlapping it. The counts per entry, and the names "
        "that overlap, are of the occurrences as found, before any is "
        "left; the run makes the replacements counted in "
        "totals.replacements.")
    # How the researcher's choice is given (v0.15.4): by ids or by the
    # rows' numbers, which hold only against the list they were read
    # from. Said in every next note, the block's own and the ones that
    # name the page (server._OCCURRENCES_NEXT_THEN), and naming no page
    PSEUDONYMISE_OCCURRENCES_NUMBERS = (
        "The researcher may name occurrences by id or by number. A row's "
        "number counts the occurrences from 1 in the text's order; it is "
        "never a line number, so ask if they may mean a line. Give ids in "
        "leave_occurrences, every id whatever its characters, and numbers "
        "as they are in leave_numbers, with this block's numbering in "
        "numbering. The list replaces any given before; say back which "
        "file it applies to. Numbers hold only for the list they were read "
        "from: after a run on this file, or a change to its text or "
        "mapping, ask for numbers from a new preview's list.")
    # The preview every next note sends the assistant to, the block's own
    # and the ones that name the page (server._OCCURRENCES_NEXT_THEN).
    # With phrases to keep (v0.15.4) it asks for them too: no answer
    # repeats them, and a preview made without them binds none, so its
    # run would replace every name they keep. Without phrases the words
    # are those of v0.15.3
    PSEUDONYMISE_OCCURRENCES_AGAIN = (
        " Then preview again with the same mapping and case_mode, "
        "choose_occurrences and the list: that preview marks the ones "
        "left, for the researcher to check, and its token is the one the "
        "run needs.")
    PSEUDONYMISE_OCCURRENCES_AGAIN_KEEPING = (
        " Then preview again with the same mapping, case_mode and "
        "keep_phrases, choose_occurrences and the list: that preview marks "
        "the ones left, for the researcher to check, and its token is the "
        "one the run needs.")
    PSEUDONYMISE_OCCURRENCES_NEXT = (
        "To leave some of these, ask the researcher which. "
        + PSEUDONYMISE_OCCURRENCES_NUMBERS
        + PSEUDONYMISE_OCCURRENCES_AGAIN)
    PSEUDONYMISE_OCCURRENCES_NEXT_KEEPING = (
        "To leave some of these, ask the researcher which. "
        + PSEUDONYMISE_OCCURRENCES_NUMBERS
        + PSEUDONYMISE_OCCURRENCES_AGAIN_KEEPING)
    # A row inside a phrase to keep (v0.15.4), said where the file has one
    PSEUDONYMISE_OCCURRENCES_KEPT_NOTE = (
        "A row marked kept lies wholly inside a phrase to keep: the run "
        "leaves it as it is whether or not a list names it, as long as the "
        "same keep_phrases are given.")

    @classmethod
    def _pseudonymise_occurrences(cls, item: Dict[str, Any],
                                  may_echo_names: bool = True,
                                  leave_given: bool = False
                                  ) -> Dict[str, Any]:
        """A file's `occurrences` block (`choose_occurrences`, v0.15.3).

        `count`, and in text order up to OCCURRENCES_LISTED rows of the
        short id, with its line number when the mapping was typed into
        the call; past them `listed_in_part` and how many `more`. On the
        `use_project_pseudonyms` path (`may_echo_names` false) a row is
        the id alone: beside the entries' pseudonyms and counts, lines in
        a text the assistant has read would tell which name each
        pseudonym replaces (ruling 94). No name, pseudonym, entry number,
        span or word of the text, on either path. The ids are shown at
        one length, the shortest at which all the file's ids are
        distinct, the ones not listed included.

        Drawn from the occurrences as found, with a list to leave too
        (`leave_given`): each left one's row gains `"left": true`, and
        the block `left` (their number, the ones not listed included)
        and `left_note`. Without a list, `next` says how to give one.

        Each row gives first its occurrence's `number`, from 1 in text
        order, and the block gives the list's `numbering`, which numbers
        given back come with (v0.15.4), on both paths: a number counts
        occurrences, as an id names one, and says no more of the text.

        With phrases to keep (the plan's `phrases`, v0.15.4) each row of
        an occurrence inside one (`kept_at`) gains `"kept": true`, beside
        its line, the block gains `kept_note` where the file has one, and
        `next` asks for the same keep_phrases. Kept occurrences keep their
        numbers and ids, which phrases never change.
        """
        from . import occurrences
        full = item.get("occurrence_ids")
        if full is None:
            raise ValueError("choose_occurrences needs a plan made with an "
                             "occurrence key")
        found = item.get("found", item["replacements"])
        shown = occurrences.shown_ids(full)[:occurrences.OCCURRENCES_LISTED]
        left = set(item.get("left_at", ()))
        rows: List[Dict[str, Any]] = [{"number": number, "id": one}
                                      for number, one in enumerate(shown, 1)]
        if may_echo_names:
            lines = occurrences.line_numbers(
                item["old_text"],
                [replacement.start for replacement in found[:len(shown)]])
            for row, line in zip(rows, lines):
                row["line"] = line
        for place in left:
            if place < len(rows):
                rows[place]["left"] = True
        for place in item.get("kept_at", ()):
            if place < len(rows):
                rows[place]["kept"] = True
        block: Dict[str, Any] = {
            "count": len(full),
            "numbering": item.get("numbering") or occurrences.numbering(full),
            "listed": rows}
        if len(full) > len(shown):
            block["listed_in_part"] = True
            block["more"] = len(full) - len(shown)
        if item.get("kept_at"):
            block["kept_note"] = cls.PSEUDONYMISE_OCCURRENCES_KEPT_NOTE
        if leave_given:
            block["left"] = item.get("left", 0)
            if block["left"]:
                block["left_note"] = cls.PSEUDONYMISE_OCCURRENCES_LEFT_NOTE
        else:
            block["next"] = (cls.PSEUDONYMISE_OCCURRENCES_NEXT_KEEPING
                             if "phrases" in item
                             else cls.PSEUDONYMISE_OCCURRENCES_NEXT)
        return block

    def pseudonymise_preview(self, plan: Dict[str, Any],
                             ai_coder_names: Sequence[str],
                             include_context: bool = False,
                             context_chars: int = 30,
                             scan_residue: bool = True,
                             max_spans_per_entry: int = 50,
                             may_echo_names: bool = True,
                             residue_detail: str = "file",
                             memo_plan: Optional[Dict[str, Any]] = None,
                             choose_occurrences: bool = False
                             ) -> Dict[str, Any]:
        """What the researcher is shown before approving a run (D1 3.5).

        With a note plan (`rewrite_memos`, v0.13 Brief 2) the preview
        gains a `memo_rewrites` block, present whether or not the residue
        is scanned, because it says what the run would DO; counts, the
        caller's entry indices and pseudonyms only, never note text and
        never a row key.

        With `choose_occurrences` (v0.15.3) each file gains an
        `occurrences` block (`_pseudonymise_occurrences`): short ids, each
        beside its line number when the mapping was typed into the call,
        from a plan built with an occurrence key. With a list of
        occurrences to leave (the plan's `leave`, or its `leave_numbers`
        from v0.15.4: occurrences.list_given) the block is given too,
        and marks the occurrences left, for the researcher to check. The
        entries' blocks and the overlap diagnostic are of the occurrences
        as found, the same with a list as without; `totals.replacements`
        counts the replacements the run makes. Without either the block is
        absent and the preview is as before.

        With phrases to keep (the plan's `keep_phrases`, v0.15.4) each
        file gains a `phrases` block: `kept`, the occurrences inside a
        phrase that no list also leaves, and `each`, by the phrase's
        number in the list given, its `occurs`, `keeps` and `cut`, with a
        fixed note; counts alone, never a phrase. The entries' blocks stay
        those of the occurrences as found, the `occurrences` block marks
        the rows kept, and `memo_rewrites.totals` gains `kept_by_phrases`.

        Read-only, and everything in it is a count, a span, a short id
        with its line, or a name the caller already supplied. The only
        file CONTENT it can return is the optional context around each
        match, which is off by default and capped when it is on, and
        refused while occurrences are chosen or left.

        `may_echo_names=False` when the mapping was read from the
        project's own `pseudonyms.json` rather than supplied by the
        caller: the two diagnostics that carry a surface form then carry
        the entry index alone, and `include_context` returns nothing.
        Nor does any match's span come back on that path (v0.15.3,
        ruling 94): the entries' blocks keep `entry`, `pseudonym` and
        `count`, and the overlap diagnostic its two entries. Beside a text
        the assistant has read, a match's span and its entry's pseudonym
        pair a name with its pseudonym, and the occurrence ids, listed in
        text order, would line up with the spans. For the same reason the
        `occurrences` block gives the ids alone on that path, with no
        line, and a pseudonym withheld because it carries a name keeps
        its entry and count where it already occurs, with no span: the
        text at that span is the pseudonym. With a list to leave, the new
        text's length is left out on that path too, as `new_text_length`
        and inside the residue's count of the characters it read: beside
        a preview without the list it tells the left occurrences' entries.
        A context window is a slice of the file text around a match, so
        by construction it contains the name that matched: on this path
        that is the researcher's reverse key going into the conversation
        one window at a time, opted into by the model rather than by the
        researcher (Security S3, re-verification R-2). The signed effect
        block is NOT narrowed with any of this, because it is never
        serialised and a token must bind the same value from either
        mapping source.

        What is still returned as it stands, on either path, is the
        project path and each file's own name, including every file the
        residue's file-text block names (ruling 12). The tool
        description says so rather than promising otherwise: a model
        that cannot name the file it is previewing cannot relay a
        preview.
        """
        from . import occurrences
        from . import pseudonymise as engine

        compiled = plan["compiled"]
        entries = compiled.mapping.entries
        # On the `use_project_pseudonyms` path a pseudonym that carries a
        # name from the mapping is withheld by every route that quotes
        # one (the owner's F-1 ruling, the lead's ruling on S-2): each is
        # null, the entry index stays, and one sentence says why.
        withheld = (set() if may_echo_names
                    else set(engine.pseudonyms_withheld(compiled)))

        def pseudonym_of(index: int) -> Optional[str]:
            return None if index in withheld else entries[index].pseudonym

        context_withheld = include_context and not may_echo_names
        include_context = include_context and may_echo_names
        leave_given = occurrences.list_given(plan.get("leave"),
                                             plan.get("leave_numbers"))
        files = []
        totals = {"replacements": 0, "files": 0, "codings_changed": 0,
                  "annotations_changed": 0, "case_links_changed": 0,
                  "rows_deleted": 0, "unique_constraint_collisions": 0}
        hidden_totals = {"shifted": 0, "substituted": 0, "resized": 0,
                         "snapped": 0, "deleted": 0, "clamped": 0,
                         "override_required": False}
        # One budget for the whole preview, spent across every file and
        # every entry (engine.MAX_CONTEXT_TOTAL_CHARS).
        context_budget = engine.MAX_CONTEXT_TOTAL_CHARS
        for item in plan["files"]:
            text = item["old_text"]
            # Of the occurrences as found, so that a preview given a list
            # to leave says per entry what one without it says, and ties
            # no left occurrence to its entry
            per_entry: Dict[int, List[Dict[str, Any]]] = {}
            for replacement in item.get("found", item["replacements"]):
                per_entry.setdefault(replacement.entry, []).append(replacement)
            replacements = []
            for index in sorted(per_entry):
                spans = per_entry[index]
                shown = spans[:max_spans_per_entry]
                block: Dict[str, Any] = {
                    "entry": index,
                    "pseudonym": pseudonym_of(index),
                    "count": len(spans),
                }
                if may_echo_names:
                    # The typed path only: the caller typed the pairs
                    block["spans"] = [[s.start, s.end] for s in shown]
                    if len(spans) > len(shown):
                        block["spans_truncated"] = True
                if include_context:
                    windows = []
                    for span in shown:
                        window = engine.context_for(
                            text, span.start, span.end, context_chars)
                        if len(window) > context_budget:
                            block["context_truncated"] = True
                            break
                        context_budget -= len(window)
                        windows.append(window)
                    block["context"] = windows
                replacements.append(block)
            # The replacements the run makes: with a list, fewer than the
            # entries' counts above by the occurrences left
            totals["replacements"] += len(item["replacements"])

            codings = self._pseudonymise_counts(item["rows"]["code_text"],
                                                has_seltext=True)
            codings.update(self._pseudonymise_by_owner(item, ai_coder_names))
            annotations = self._pseudonymise_counts(item["rows"]["annotation"])
            case_links = self._pseudonymise_counts(item["rows"]["case_text"],
                                                  len(text))
            hidden = self.pseudonymise_hidden_rows(item)
            for key in ("shifted", "substituted", "resized", "snapped",
                        "deleted", "clamped"):
                hidden_totals[key] += hidden[key]
            hidden_totals["override_required"] = (
                hidden_totals["override_required"] or
                hidden["override_required"])
            collisions = {table: rows for table, rows
                          in item["collisions"].items() if rows}
            variants = engine.case_variants_seen(
                compiled, engine.without_markers(text, doc_readers.NOTE_MARKER)
                if item.get("through_markers") else text)
            # The files the run rewrites: one left with no replacement, by
            # a list or by phrases to keep, is not among them (v0.15.4)
            if item["replacements"]:
                totals["files"] += 1
            totals["codings_changed"] += codings["changed"]
            totals["annotations_changed"] += (
                annotations["total"] - annotations["unchanged"]
                - annotations["not_mapped"])
            totals["case_links_changed"] += (
                case_links["total"] - case_links["unchanged"]
                - case_links["not_mapped"])
            totals["rows_deleted"] += (codings["deleted"]
                                       + annotations["deleted"]
                                       + case_links["deleted"])
            totals["unique_constraint_collisions"] += sum(
                len(rows) for rows in collisions.values())
            files.append({
                "file_id": item["file_id"],
                "name": item["name"],
                "text_length": len(text),
                "new_text_length": len(item["new_text"]),
                "position_safe": item["position_safe"],
                "replacements": replacements,
                "pre_existing_pseudonym_occurrences": [
                    self._pseudonymise_pre_existing(row, pseudonym_of,
                                                    withheld)
                    for row in engine.pre_existing_pseudonym_occurrences(
                        compiled, text, max_spans_per_entry)],
                "overlap_conflicts": (
                    item["overlap_conflicts"] if may_echo_names else
                    self._pseudonymise_entries_only(
                        item["overlap_conflicts"])),
                "overlap_conflicts_truncated":
                    item["overlap_conflicts_truncated"],
                "overlap_conflicts_capped": item["overlap_conflicts_capped"],
                "case_variants_seen": (
                    variants if may_echo_names else
                    self._pseudonymise_without_forms(variants)),
                "codings": codings,
                "annotations": annotations,
                "case_links": case_links,
                # File level, not inside `codings` as D1 3.5 draws it:
                # an annotation can belong to a hidden coder too
                # (QualCoder creates an annotation_visible view), so a
                # count nested under codings would be wrong.
                "hidden_coder_rows": hidden,
                "null_position_rows": self._pseudonymise_null_rows(item),
                "unique_constraint_collisions": collisions,
            })
            if not item["replacements"]:
                # Its rows were not read (v0.15.4), so the blocks above
                # count none of them, which is not a file without codings
                files[-1]["rows_read"] = False
                files[-1]["rows_read_note"] = \
                    self.PSEUDONYMISE_ROWS_NOT_READ_NOTE
            if "phrases" in item:
                # What the phrases to keep kept (v0.15.4): counts by each
                # phrase's number in the list given, never a phrase
                files[-1]["phrases"] = {
                    "kept": item["kept"],
                    "each": [dict(each) for each in item["phrases"]],
                    "note": self.PSEUDONYMISE_PHRASES_NOTE}
            if leave_given and not may_echo_names:
                # Beside a preview without the list, the new length tells
                # the left occurrences' entries: it differs by each left
                # occurrence's pseudonym's length less its name's
                del files[-1]["new_text_length"]
            if choose_occurrences or leave_given:
                files[-1]["occurrences"] = self._pseudonymise_occurrences(
                    item, may_echo_names, leave_given)

        preview: Dict[str, Any] = {
            "project": str(self.db_path),
            "mapping_entries": len(entries),
            "case_mode": plan["case_mode"],
            "overlap_policy": plan["overlap_policy"],
            # At the top as well as per file, because the warning that
            # names them has to read them whether or not any file has a
            # coding, and because "which names does this server treat as
            # its own" is one answer for the whole run (D7).
            "ai_coder_names": list(ai_coder_names),
            # One file per call (v0.13, decision A): a file this tool
            # cannot rewrite is refused before a preview is built, so the
            # old `skipped_files` list could only ever be empty here, and
            # it is gone rather than kept as a key a reader must learn to
            # ignore.
            "files": files,
            "totals": totals,
            "hidden_coder_rows": hidden_totals,
        }
        if context_withheld:
            preview["context_withheld"] = (
                "include_context was asked for and is not returned on this "
                "run: the mapping came from the project's own "
                "pseudonyms.json, so the text around each match would quote "
                "names you did not supply. The counts and every other part "
                "of this preview are unaffected.")
        if compiled.mapping.shared_pseudonyms:
            preview["shared_pseudonyms"] = [
                {**item, "pseudonym": (
                    None if withheld.intersection(item["entries"])
                    else item["pseudonym"])}
                for item in compiled.mapping.shared_pseudonyms]
        if withheld:
            preview["pseudonyms_withheld"] = len(withheld)
            preview["pseudonyms_withheld_note"] = \
                engine.PSEUDONYMS_WITHHELD_NOTE
        short = engine.short_forms(compiled.mapping)
        if short:
            # Presentation, not effect: the warning it drives says how to
            # read the residue counts, and changes nothing the run does.
            preview["short_forms"] = short
        containing = engine.pseudonyms_containing_a_name(compiled)
        if containing:
            # v0.13, ruling 8: warned about and counted, not refused.
            # Presentation, not effect, like the two above. On the
            # sidecar path the pseudonym is not quoted either: beside the
            # entry it contains, it would quote the contained name.
            preview["pseudonyms_containing_a_name"] = (
                containing if may_echo_names else
                [{"entry": item["entry"],
                  "contains_entry": item["contains_entry"]}
                 for item in containing])
        if memo_plan is not None:
            preview["memo_rewrites"] = self._pseudonymise_memo_block(
                memo_plan, pseudonym_of)
        if scan_residue:
            # The plan's own `new_text` for the file this run rewrites,
            # and no second read of it; `may_echo_names` withholds the
            # forms and the longer words on the sidecar path.
            preview["residue"] = self.pseudonymise_residue(
                compiled, plan, may_echo_names=may_echo_names,
                detail=residue_detail, memo_plan=memo_plan)
            if leave_given and not may_echo_names:
                # As `new_text_length` above: the count of the characters
                # read sums every file's text after the run, the
                # rewritten file's new length included
                preview["residue"].get("file_text", {}).get(
                    "scanned", {}).pop("characters", None)
        return preview

    # A file's entry where the run replaces nothing in its text, every
    # occurrence being left by a list or kept inside a phrase (v0.15.4).
    # Their positions, not the rows: with rewrite_memos the note plan
    # reads every coding's, annotation's and case link's note, this
    # file's included, and rewrites it
    PSEUDONYMISE_ROWS_NOT_READ_NOTE = (
        "This run replaces nothing in this file's text, so the positions "
        "of its codings, annotations and case links were not read: it "
        "moves none of them, and the counts in this entry include none.")
    # A file's `phrases` block (v0.15.4): what each phrase to keep kept,
    # by its number in keep_phrases, beside the entries' counts, which
    # stay those of the occurrences as found, as with a list to leave
    PSEUDONYMISE_PHRASES_NOTE = (
        "For each phrase, by its number in keep_phrases: occurs, how often "
        "it occurs in this file's text; keeps, the names of the mapping "
        "wholly inside it, which the run leaves as they are; and cut, the "
        "names that run past it, which the run replaces. kept is the "
        "number of names kept that no list also leaves. The counts per "
        "entry are of the occurrences as found, before any is kept; the "
        "run makes the replacements counted in totals.replacements.")
    # The note rewrite's residue note gains this where phrases are given
    # (v0.15.4): a name inside one is kept in the notes too
    PSEUDONYMISE_AFTER_REWRITE_PHRASES = (
        " A name inside a phrase to keep stays in the notes as it is, and "
        "wide_after_rewrite counts it.")

    # The fixed strings of the preview's `memo_rewrites` block (v0.13,
    # Brief 2, 5.2). Every count block carries a fixed units string, and
    # every key for a thing not done carries a note saying why.
    PSEUDONYMISE_MEMO_UNITS = (
        "rows, one row being one note or one journal entry, and "
        "replacements within them; never occurrences in file text")
    PSEUDONYMISE_MEMO_PRIVATE_NOTE = (
        "Of the rows above, this many carry a private part. Their public "
        "part is rewritten; the private part is carried across unchanged "
        "and unread.")
    PSEUDONYMISE_MEMO_MARKER_RISK_NOTE = (
        "Notes left exactly as they are because the rewrite would have "
        "formed a private-part marker in them, which would hide the rest of "
        "the note from every later AI read.")
    PSEUDONYMISE_MEMO_EARLIER_RUNS_NOTE = (
        "Of the journal rows above, this many are Exegete's own records "
        "of earlier pseudonymisation runs. Rewriting them changes the "
        "project's record of what those runs applied. This is a heuristic "
        "reading of each entry's first line.")

    PSEUDONYMISE_MEMO_HIDDEN_NOTE = (
        "Of the rows above, this many are notes on codings or annotations of "
        "a coder the project hides; their names are not shown. "
        "Rewriting a note changes no coding decision, so it needs no "
        "allow_hidden_coder.")
    # The block's note where memo_scope "file" keeps the rewrite to this
    # file's notes (v0.15.5), given whether or not the residue is scanned
    PSEUDONYMISE_MEMO_FILE_SCOPE_NOTE = (
        "With memo_scope \"file\", the rows above are this file's notes "
        "alone: those of its codings, annotations and case links, its own "
        "note, and those of its recording's segments that its codings are "
        "linked to. Every other note and journal entry is left as it is.")

    def _pseudonymise_memo_block(self, memo_plan: Dict[str, Any],
                                 pseudonym_of) -> Dict[str, Any]:
        """The readable `memo_rewrites` block, from the note plan.

        All twelve fields, in `PSEUDONYMISE_MEMO_FIELDS` order and zeros
        included, so the shape does not move with the data. `by_entry`
        carries the caller's indices, which are what the model can relay,
        and each pseudonym through `pseudonym_of`, so on the sidecar path
        a pseudonym that carries a name is withheld here as on every
        other route of the preview (the owner's F-1 ruling). With a plan
        limited to one file (v0.15.5), `memo_scope` "file" and its note;
        the fields it did not read have zeros, as any field with no row.
        """
        planned = {field["table"]: field for field in memo_plan["fields"]}
        fields = {}
        for table, _ in self.PSEUDONYMISE_MEMO_FIELDS:
            field = planned.get(table)
            fields[table] = {
                "rows": len(field["rows"]) if field else 0,
                "replacements": field["replacements"] if field else 0}
        totals = memo_plan["totals"]
        block: Dict[str, Any] = {
            "counts": self.PSEUDONYMISE_MEMO_UNITS,
            "fields": fields,
            "totals": {"rows": totals["rows"],
                       "replacements": totals["replacements"]},
            "by_entry": [{"entry": index, "pseudonym": pseudonym_of(index),
                          "count": count}
                         for index, count in sorted(
                             memo_plan["by_entry"].items())],
            "memos_rewritten_with_private_part":
                totals["rewritten_with_private_part"],
            "memos_rewritten_with_private_part_note":
                self.PSEUDONYMISE_MEMO_PRIVATE_NOTE,
            "memos_not_rewritten_marker_risk":
                totals["not_rewritten_marker_risk"],
            "memos_not_rewritten_marker_risk_note": (
                self.PSEUDONYMISE_MEMO_MARKER_RISK_NOTE
                + " They are not counted in the rows above."),
            "journal_entries_from_earlier_runs":
                totals["journal_entries_from_earlier_runs"],
            "journal_entries_from_earlier_runs_note":
                self.PSEUDONYMISE_MEMO_EARLIER_RUNS_NOTE,
            "memos_of_hidden_coders": totals["of_hidden_coders"],
        }
        # The note only when the count is above 0 (v0.15.0, not
        # presuming QualCoder, piece 11); the count itself always.
        if totals["of_hidden_coders"] > 0:
            block["memos_of_hidden_coders_note"] = \
                self.PSEUDONYMISE_MEMO_HIDDEN_NOTE
        if "kept_by_phrases" in totals:
            # The matches inside a phrase to keep, left as they are
            # (v0.15.4), as the run's answer counts them; with phrases alone
            block["totals"]["kept_by_phrases"] = totals["kept_by_phrases"]
        if memo_plan["unreadable"]:
            block["unreadable"] = list(memo_plan["unreadable"])
        if memo_plan.get("scope") == "file":
            block["memo_scope"] = "file"
            block["memo_scope_note"] = self.PSEUDONYMISE_MEMO_FILE_SCOPE_NOTE
        return block

    # ------------------------------------------------------------------
    # The write
    # ------------------------------------------------------------------

    @staticmethod
    def _pseudonymise_needs_parking(rows: Sequence[Dict[str, Any]],
                                    key_of) -> bool:
        """Whether moving these rows one at a time could break UNIQUE.

        SQLite checks a unique constraint per STATEMENT, not at commit,
        so a set of moves whose FINAL state is legal can still fail part
        way through: row X moving onto the key row Y is about to vacate
        raises IntegrityError if X is updated first. Upstream hits the
        same hazard and does not handle it; here the rows are parked out
        of the way first whenever the hazard exists, which is decided by
        the keys rather than by the schema, so it costs nothing on the
        ordinary run where no key is contested.
        """
        occupied: Dict[Any, Any] = {}
        for row in rows:
            key = key_of(row, row["pos0"], row["pos1"])
            if any(part is None for part in key):
                continue
            occupied.setdefault(key, set()).add(row["id"])
        for row in rows:
            mapped = row["map"]
            if mapped is None or mapped.pos0 is None:
                continue
            if (mapped.pos0, mapped.pos1) == (row["pos0"], row["pos1"]):
                continue
            key = key_of(row, mapped.pos0, mapped.pos1)
            if any(part is None for part in key):
                continue
            holders = occupied.get(key)
            if holders and holders != {row["id"]}:
                return True
        return False

    def _pseudonymise_park(self, table: str, id_column: str,
                           rows: Sequence[Dict[str, Any]],
                           all_rows: Sequence[Dict[str, Any]]) -> None:
        """Move rows to unique, out-of-range positions before the real move.

        The parked values sit below every stored position IN THE FILE, so
        they collide with nothing, and each row gets its own, so they
        collide with nothing parked either. The transaction makes them
        invisible: either the real positions land or the whole run rolls
        back.

        `all_rows` is every row of this table for this file, and the
        floor is taken over all of them rather than over the moving ones:
        a stationary damaged row already stored at (-4, -3) sits exactly
        where the parking was about to write, and the run failed on the
        UNIQUE constraint (safely, but for no reason). The docstring
        claimed the wider floor before the code took it (QA F-9,
        Security S7).
        """
        floor = 0
        for row in all_rows:
            for value in (row["pos0"], row["pos1"]):
                if isinstance(value, int) and not isinstance(value, bool):
                    floor = min(floor, value)
        base = floor - 1
        for offset, row in enumerate(rows):
            self.conn.execute(
                f"UPDATE {table} SET pos0 = ?, pos1 = ? WHERE {id_column} = ?",
                (base - 2 * offset - 1, base - 2 * offset, row["id"]))

    def pseudonymise_write(self, plan: Dict[str, Any],
                           preview_fingerprints: Dict[int, Any],
                           memo_plan: Optional[Dict[str, Any]] = None
                           ) -> Dict[str, Any]:
        """Rewrite every touched file and move every span, in one go.

        Order, which is D1 3.6's and master's: the C7 fingerprint of each
        touched file is re-verified while nothing has been written yet,
        then per file the queued deletions, then `source.fulltext`, then
        `code_text`, `annotation` and `case_text`. The caller has already
        taken SQLite's RESERVED lock and re-checked the signed state, so
        between that check and these statements no other writer can
        commit against the text.

        `preview_fingerprints` is `{file_id: (length, sha256)}` AS THE
        PREVIEW READ IT, and it is a required argument rather than a
        convenience because the alternative is what fix round 1 had to
        undo: verifying against `plan["old_fingerprint"]`, which the
        caller had built on this same connection moments earlier, made
        both sides of the comparison one read and the check could not
        fail (QA F-3). Held apart, C7 spans the window between the
        read-only gate and this transaction, which includes the backup
        copy, and it names WHICH file moved where the signed state can
        only say that something did.

        Never touched, at either pin:
        `important`, `owner`, `date` and `avid` on a coding, `owner` on an
        annotation, and `owner` and `date` on a case link. `memo` on every
        row, and `date` on an annotation and on a journal entry, are
        touched only by the note rewrite when `rewrite_memos` is on, and
        then the public part of the note only.

        With a note plan, after the per-file work and before the report
        is assembled, one `UPDATE ... SET <note> = ?` per planned note,
        keyed by the field's own key (`PSEUDONYMISE_MEMO_KEYS`), and the
        date stamped only where QualCoder's interface stamps it
        (`PSEUDONYMISE_MEMO_DATED`, ruling 9), in the form our own
        `update_annotation` writes. Never a DELETE: a public part cannot
        become empty (`pseudonymise_memo_plan`). The report gains `memos`.
        """
        self._require_write_access()
        # Nothing is written until every touched file still reads exactly
        # as it did when the preview was computed (C7).
        for item in plan["files"]:
            expected = preview_fingerprints.get(item["file_id"])
            if expected is None:
                raise ValueError(
                    f"File id {item['file_id']} would be rewritten but was "
                    f"not in the preview this run was authorised against. "
                    f"Nothing was written: preview again.")
            self.verify_fulltext_unchanged(item["file_id"], tuple(expected))

        report = []
        for item in plan["files"]:
            if not item["replacements"]:
                # Left with no replacement, by a list or by phrases to
                # keep (v0.15.4): neither written nor reported, so nothing
                # that reads the files written says it changed
                continue
            fid = item["file_id"]
            new_text = item["new_text"]
            deleted = {table: [row["id"] for row in item["rows"][table]
                               if row["map"] is not None
                               and row["map"].pos0 is None]
                       for table in ("code_text", "annotation", "case_text")}
            try:
                for table, id_column in (("code_text", "ctid"),
                                         ("annotation", "anid"),
                                         ("case_text", "id")):
                    for row_id in deleted[table]:
                        self.conn.execute(
                            f"DELETE FROM {table} WHERE {id_column} = ?",
                            (row_id,))
                self.conn.execute(
                    "UPDATE source SET fulltext = ? WHERE id = ?",
                    (new_text, fid))
                counts = self._pseudonymise_move_rows(item, new_text, fid)
            except sqlite3.Error as e:
                # The class and SQLite's error name only, as the note
                # statements log (fix round 2, B2P-N2: a trigger on a
                # file's text, or on a row the file rewrite moves or
                # deletes, can make the message a note).
                logger.error("Database error in pseudonymise_write: %s",
                             sqlite_error_label(e))
                raise RuntimeError(
                    "Could not rewrite this project's text; nothing was "
                    "written.") from None
            length, sha = self.fingerprint_of_text(new_text)
            # No digest of the text BEFORE the run (v0.14, the owner's
            # ruling of 2026-09-25): beside the rewritten text, which the
            # conversation can read, a plain digest of the old text
            # confirms a guessed name put back where its pseudonym sits.
            # The digest of the new text is of text the reader already
            # has, and confirms nothing.
            report.append({
                "file_id": fid,
                "name": item["name"],
                "replacements": len(item["replacements"]),
                "old_length": len(item["old_text"]),
                "new_length": length,
                "new_sha256": sha,
                "codings_updated": counts["code_text"],
                "annotations_updated": counts["annotation"],
                "case_links_updated": counts["case_text"],
                "codings_deleted": len(deleted["code_text"]),
                "annotations_deleted": len(deleted["annotation"]),
                "case_links_deleted": len(deleted["case_text"]),
                "position_safe": position_safe(new_text),
                # Whether the overlap check stopped early, as the preview
                # said (v0.15.3): never where, nor what it found
                "overlap_conflicts_capped": item["overlap_conflicts_capped"],
            })
        written: Dict[str, Any] = {"files": report}
        if memo_plan is not None:
            written["memos"] = self._pseudonymise_write_memos(memo_plan)
        return written

    def _pseudonymise_write_memos(self, memo_plan: Dict[str, Any]
                                  ) -> Dict[str, Any]:
        """The note statements of one run, and what the run record needs.

        Each row's `replacements` are re-expressed as `new_span`s in the
        rewritten public part, which by the prefix property are offsets
        in the stored note. No note text, old or new, goes into the
        report; the public length goes in as a pair, before and after.
        """
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fields: Dict[str, Dict[str, int]] = {}
        rows: List[Dict[str, Any]] = []
        totals = {"rows_updated": 0, "replacements": 0}
        try:
            for field in memo_plan["fields"]:
                table, column = field["table"], field["column"]
                key_column = field["key_column"]
                dated = table in self.PSEUDONYMISE_MEMO_DATED
                for row in field["rows"]:
                    if dated:
                        self.conn.execute(
                            f"UPDATE {table} SET {column} = ?, date = ? "
                            f"WHERE {key_column} = ?",
                            (row["new_stored"], stamp, row["key"]))
                    else:
                        self.conn.execute(
                            f"UPDATE {table} SET {column} = ? "
                            f"WHERE {key_column} = ?",
                            (row["new_stored"], row["key"]))
                    offset = 0
                    spans = []
                    for replacement in row["replacements"]:
                        start = replacement.start + offset
                        spans.append({"entry": replacement.entry,
                                      "new_span": [start, start + len(
                                          replacement.text)]})
                        offset += replacement.delta
                    rows.append({
                        "table": table, "column": column, "key": row["key"],
                        "has_private": row["has_private"],
                        "public_length": [row["public_length"],
                                          row["public_length"] + offset],
                        "replacements": spans})
                fields[table] = {"rows_updated": len(field["rows"]),
                                 "replacements": field["replacements"]}
                totals["rows_updated"] += len(field["rows"])
                totals["replacements"] += field["replacements"]
        except sqlite3.Error as e:
            # The class and SQLite's error name only: a trigger in the
            # project can make the message whatever it computes from the
            # row, the note's private part included (Brief 2 fix round 1,
            # Security S-6).
            logger.error("Database error in pseudonymise_write (notes): "
                         "%s", sqlite_error_label(e))
            raise RuntimeError(
                "Could not rewrite this project's notes; nothing was "
                "written.") from None
        # The plan's three counts of things said about the run, so the
        # journal entry and the run record read one report.
        for key in ("rewritten_with_private_part",
                    "not_rewritten_marker_risk",
                    "journal_entries_from_earlier_runs",
                    "of_hidden_coders"):
            totals[key] = memo_plan["totals"][key]
        # And the matches kept inside a phrase to keep (v0.15.4), only
        # where the plan was given phrases
        if "kept_by_phrases" in memo_plan["totals"]:
            totals["kept_by_phrases"] = memo_plan["totals"]["kept_by_phrases"]
        return {"fields": fields, "totals": totals, "rows": rows}

    def _pseudonymise_move_rows(self, item: Dict[str, Any], new_text: str,
                                fid: int) -> Dict[str, int]:
        """The position and quote updates for one file."""
        key_for = {
            "code_text": lambda r, p0, p1: (r["cid"], fid, p0, p1, r["owner"]),
            "annotation": lambda r, p0, p1: (fid, p0, p1, r["owner"]),
        }
        counts = {}
        for table, id_column in (("code_text", "ctid"),
                                 ("annotation", "anid"),
                                 ("case_text", "id")):
            moving = []
            for row in item["rows"][table]:
                mapped = row["map"]
                if mapped is None or mapped.pos0 is None:
                    continue
                positions_changed = (mapped.pos0, mapped.pos1) != (row["pos0"],
                                                                   row["pos1"])
                refresh = table == "code_text" and (positions_changed
                                                    or mapped.touched)
                if positions_changed or refresh:
                    moving.append((row, mapped, refresh))
            key_of = key_for.get(table)
            if key_of is not None and self._pseudonymise_needs_parking(
                    [row for row, _, _ in moving], key_of):
                self._pseudonymise_park(table, id_column,
                                        [row for row, _, _ in moving],
                                        item["rows"][table])
            for row, mapped, refresh in moving:
                if refresh:
                    self.conn.execute(
                        f"UPDATE {table} SET pos0 = ?, pos1 = ?, seltext = ? "
                        f"WHERE {id_column} = ?",
                        (mapped.pos0, mapped.pos1,
                         new_text[mapped.pos0:mapped.pos1], row["id"]))
                else:
                    self.conn.execute(
                        f"UPDATE {table} SET pos0 = ?, pos1 = ? "
                        f"WHERE {id_column} = ?",
                        (mapped.pos0, mapped.pos1, row["id"]))
            counts[table] = len(moving)
        return counts
