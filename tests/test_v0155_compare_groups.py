# SPDX-License-Identifier: LGPL-3.0-or-later
"""compare_coders' groups and its count of differing passages (0.15.5).

The groups. Hand codings, approved suggestions and codings marked as
dictated are three groups; unless the researcher asks otherwise, hand
codings are compared with the approved suggestions, and on request with
the codings marked as dictated, or with everything under the AI coder
name together. So `ai_group` is "ai_assisted" (the codings under an AI
coder name not marked as dictated, the default), "dictated" (those
marked as dictated) or "all" (every coding under the name, as before
0.15.5), and applies to each coder that is one of the project's AI coder
names; every other coder is compared with all its codings. Where the
project's AI coder names are not all known, no group is applied and
every answer says so. Sections 1 to 7 pin:

1. Left out, the researcher is compared with the codings not marked as
   dictated, every figure equal to a count by character, and a file
   whose only codings under the AI coder name are marked counts as
   coded by the researcher alone.
2. "dictated" takes the marked codings only and "all" every coding; an
   earlier AI coder name against the name now has both sides split by
   the one value; "AI Agent", not among the project's names, is compared
   whole though a memo of its carries the line; the note on the AI coder
   name's side follows its group; no text of the comparison calls the
   codings under the name the AI's; no memo reaches the answer.
3. codings_left_out and its note count the codings in the codes and
   files compared only, none on a deleted source, and are absent with
   "all" or when none is left out.
4. QualCoder's figures are taken from every coding under each name, in
   every file where a name's codings overlap, the pairs clipped first;
   the note adds that they take in the codings left out.
5. The refusals, in their order: a value that is not one of the three;
   ai_group where neither coder is an AI coder name, its listing naming
   a hidden name only with allow_hidden_coder=true; a group with no
   codings in the codes and files compared, whose hints, and the
   left-out note's, are answered when followed. A code the AI coder name
   never used is compared with zeros; a hidden AI coder name meets the
   hidden-coder refusal alone; a blank coder the refusal it met before.
6. The whole answers recorded before the groups (0.15.5's integration
   branch at b5590acf, in tests/fixtures/) equal those of this build
   but for group_a, group_b, coder_roles_note and the AI note; with
   every side "all" the SQL statements run are those recorded there,
   byte for byte, and under a group no statement is added.
7. Where the AI coder names are not all known, in the five ways of
   tests/test_v0155_dictated_mark.py: no group, the note naming the
   file, "ai_assisted" and "dictated" refused by that state's refusal
   alone, "all" accepted, and coder_roles, ai_coder_name and where the
   AI note is given as before the groups, the note in its "all" form.

The tests pin facts and refusals; the served sentences are read from
texts.py. Calls go through FastMCP's own call path, on the conftest's
fixture project (file 1, "interview.txt": "This is interview text. I
feel stressed about deadlines. I cope by exercising."; file 2,
"notes.txt": "Field notes from observation session."; codes 1 Stress and
2 Coping; TestCoder's two codings, 24 to 55 of Stress and 57 to 77 of
Coping, in file 1), its AI coder name "AI Coding Assistant".

The count of differing passages (sections 10 and 11). A differing
passage is a stretch of one file, for one code, made of the characters
either side coded, joined where they overlap or touch, that the two
sides did not both code throughout
(COMPARISON_METHOD["differing_passages"]). The stretches are pinned
against a count made one character at a time, and the counts in the
answer against each other and against that count.
"""

import copy
import json
import random
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

import exegete.server as server
import track5_helpers as H
from exegete import texts
from exegete.coder_comparison import (SAME_CODER_OVERLAP_NOTE,
                                      qualcoder_report_values)
from exegete.database import DICTATED_MARKS, QualcoderDatabase
from exegete.project_settings import (DEFAULT_AI_CODER_NAME, read_sidecar,
                                      write_ai_coder_name)

from test_qc40_visibility import (HIDDEN, _VIEW_DDL, _VISIBILITY_COLUMN_DDL,
                                  _apply_visibility_schema,
                                  _has_visibility_column)
from test_v014_coding_loop import call, jcall

SECOND = "Second Coder"
LENGTHS = {1: 78, 2: 37}     # interview.txt and notes.txt, in conftest

REPO = Path(__file__).resolve().parents[1]
RECORDED_FILE = REPO / "tests" / "fixtures" / "compare_coders_b5590acf.json"

MARK = DICTATED_MARKS[0]
PERSON = "TestCoder"
AI = DEFAULT_AI_CODER_NAME          # the project's AI coder name now
EARLIER = "Model A"                 # an earlier AI coder name of the project
NO_CODINGS = "Model C"              # an earlier one with no coding
HIDDEN_AI = "Hidden Model"          # an earlier one the project can hide
HIDDEN_PERSON = "Hidden Person"
AGENT = "AI Agent"                  # not among this project's names
GONE = 99                           # a file id no source has
TEXTS = {1: "This is interview text. I feel stressed about deadlines. "
            "I cope by exercising.",
         2: "Field notes from observation session."}
assert LENGTHS == {fid: len(text) for fid, text in TEXTS.items()}
FILE_NAMES = {1: "interview.txt", 2: "notes.txt"}
GROUPS = ("ai_assisted", "dictated", "all")

# Every coding of the project the groups are read on, as (code id, file
# id, start, end, owner, memo, kind): "hand" for a coding under a
# person's name, "unmarked" and "marked" under an AI coder name, "whole"
# under a name that is none of the project's. The fixture's two first
FIXTURE_CODINGS = [
    (1, 1, 24, 55, PERSON, "key passage", "hand"),
    (2, 1, 57, 77, PERSON, "", "hand"),
]
PLANTED = [
    # The AI coder name now. Stress in file 1: two codings not marked as
    # dictated (no memo; the line further down the memo) and a marked
    # one overlapping both
    (1, 1, 20, 40, AI, None, "unmarked"),
    (1, 1, 45, 60, AI, "a reason\n" + MARK, "unmarked"),
    (1, 1, 30, 50, AI, MARK, "marked"),
    # Coping in file 1: two marked codings that overlap, the line followed
    # by "\n" and by "\r\n"
    (2, 1, 57, 70, AI, MARK + "\nshe said so", "marked"),
    (2, 1, 66, 77, AI, MARK + "\r\nher words", "marked"),
    # File 2: the AI coder name's only coding there is marked
    (1, 2, 0, 11, AI, MARK + "\n", "marked"),
    # Hope: the AI coder name's codings there are not marked
    (3, 1, 0, 6, AI, "", "unmarked"),
    # On a deleted source
    (1, GONE, 0, 4, AI, None, "unmarked"),
    (1, GONE, 5, 9, AI, MARK, "marked"),
    # An earlier AI coder name of the project, both kinds
    (1, 1, 0, 10, EARLIER, "", "unmarked"),
    (1, 1, 12, 22, EARLIER, MARK, "marked"),
    (2, 1, 60, 70, EARLIER, MARK + "\n", "marked"),
    (3, 1, 8, 12, EARLIER, MARK, "marked"),
    # QualCoder 4.0's own assistant's name, not among this project's
    (1, 1, 5, 15, AGENT, MARK + "\nnot one of this project's names",
     "whole"),
    # Hand codings: a second person, and the researcher in file 2 and in
    # Calm, which no AI coder name used
    (1, 1, 31, 60, SECOND, "", "hand"),
    (2, 2, 12, 17, PERSON, "", "hand"),
    (4, 1, 60, 70, PERSON, "", "hand"),
    # An earlier AI coder name the project can hide, nothing marked
    (2, 1, 10, 14, HIDDEN_AI, "a hidden reason", "unmarked"),
]
EVERY_CODING = FIXTURE_CODINGS + PLANTED
MEMO_WORDS = ("she said so", "her words", "a reason", "a hidden reason",
              "not one of this project's names")
CODES = {3: "Hope", 4: "Calm"}
AI_NAMES = (AI, EARLIER, NO_CODINGS, HIDDEN_AI)

# The AI note as b5590acf gave it, which the recorded answers carry
NOTE_AT_B5590ACF = (
    "One coder is the AI: its codings are the suggestions the person "
    "approved (and perhaps edited), and the assistant may have read each "
    "file with read_file_with_codings before suggesting, which gives it "
    "every visible coder's codings. The agreement is not between "
    "independent coders; do not report it as intercoder reliability.")


# =============================================================================
# THE PROJECTS
# =============================================================================

def plant(project, planted):
    """Codings written as QualCoder, or an earlier Exegete, leaves them."""
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        conn.executemany(
            "INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, "
            "date, memo, important) VALUES (?, ?, ?, ?, ?, ?, '2026-12-25', "
            "?, 0)",
            [(code, fid, TEXTS.get(fid, "")[start:end], start, end, owner,
              memo) for code, fid, start, end, owner, memo, _ in planted])
        conn.commit()
    _reopen(str(project))


def add_codes(project):
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        conn.executemany(
            "INSERT INTO code_name (cid, name, memo, catid, owner, date, "
            "color) VALUES (?, ?, '', 1, 'TestCoder', '2026-12-25', "
            "'#0000FF')", sorted(CODES.items()))
        conn.commit()


def name_the_ai_coder_names(project):
    """The project's AI coder names: the name now, and three earlier."""
    for name in (HIDDEN_AI, NO_CODINGS, EARLIER, AI):
        write_ai_coder_name(project, name, note="test")


def groups(project):
    """The project the groups are read on (EVERY_CODING)."""
    name_the_ai_coder_names(project)
    add_codes(project)
    plant(project, PLANTED)


def two_people(project):
    """The fixture with a second person: Stress, 31 to 60 of file 1."""
    plant(project, [(1, 1, 31, 60, SECOND, "", "hand")])


def nothing_marked(project):
    """The fixture with codings under the AI coder name, none marked as
    dictated, two of them overlapping."""
    plant(project, [(1, 2, 0, 11, AI, "", "unmarked"),
                    (1, 1, 20, 40, AI, None, "unmarked"),
                    (1, 1, 30, 50, AI, "a reason", "unmarked")])


def hidden_override(project):
    """The fixture as QualCoder 4.0 hides a coder (test_qc40_visibility)."""
    _apply_visibility_schema(project)
    _reopen(str(project))


BUILDERS = {"two people": two_people, "nothing marked": nothing_marked,
            "hidden override": hidden_override, "groups": groups}

# The whole answers recorded at b5590acf, with the SQL statements each
# call ran (as sqlite3's trace gives them, the values bound): (the
# project's builder, the call's arguments). Where the builder is "groups",
# the call after b5590acf passes ai_group "all", the comparison b5590acf
# made
RECORDED = {
    "two people": ("two people", {"coder_a": PERSON, "coder_b": SECOND}),
    "two people, per file": ("two people", {
        "coder_a": PERSON, "coder_b": SECOND, "per_file": True}),
    "two people, chosen automatically": ("two people", {}),
    "the AI coder name, nothing marked": ("nothing marked", {
        "coder_a": PERSON, "coder_b": AI}),
    "the AI coder name, nothing marked, per file": ("nothing marked", {
        "coder_a": PERSON, "coder_b": AI, "per_file": True}),
    "the hidden override": ("hidden override", {
        "coder_a": PERSON, "coder_b": HIDDEN, "allow_hidden_coder": True}),
    "every coding under the name": ("groups", {
        "coder_a": PERSON, "coder_b": AI}),
    "every coding under the name, per file": ("groups", {
        "coder_a": PERSON, "coder_b": AI, "per_file": True}),
    "two AI coder names, every coding": ("groups", {
        "coder_a": EARLIER, "coder_b": AI}),
}


def hide(project, *names):
    """The project in QualCoder 4.0's format, `names` hidden."""
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        if not _has_visibility_column(conn.cursor()):
            conn.execute(_VISIBILITY_COLUMN_DDL)
        for ddl in _VIEW_DDL:
            conn.execute(ddl)
        conn.executemany("INSERT OR REPLACE INTO coder_names (name, "
                         "visibility) VALUES (?, 0)", [(n,) for n in names])
        conn.commit()
    _reopen(str(project))


@pytest.fixture
def project(setup_server, qualcoder_db_path):
    """The fixture project, selected, its AI coder name set."""
    return Path(qualcoder_db_path)


@pytest.fixture
def grouped(project):
    groups(project)
    return project


# =============================================================================
# COUNTS MADE BY CHARACTER
# =============================================================================

def taken(owner, group, code, fid, codings=None):
    """The spans a side takes in one code and file: under `owner`, every
    coding for "all", those not marked for "ai_assisted", the marked for
    "dictated"."""
    out = []
    for c, f, start, end, o, _, kind in (codings or EVERY_CODING):
        if (c, f, o) != (code, fid, owner):
            continue
        if group == "all" or (group == "dictated") == (kind == "marked"):
            out.append((start, end))
    return out


def characters(spans, length):
    out = set()
    for start, end in spans:
        out.update(range(max(0, start), min(end, length)))
    return out


def stretches_not_shared(a, b):
    """The stretches of characters either side coded, next to each other,
    that the two did not both code throughout."""
    count, run = 0, []
    for char in sorted(a | b) + [None]:
        if run and (char is None or char != run[-1] + 1):
            count += any(c not in a or c not in b for c in run)
            run = []
        if char is not None:
            run.append(char)
    return count


def by_hand(side_a, side_b, code, fids=(1, 2)):
    """(coded_a, coded_b, both, differing passages) for one code, counted
    by character over `fids`; each side an (owner, group) pair."""
    totals = [0, 0, 0, 0]
    for fid in fids:
        a = characters(taken(*side_a, code, fid), LENGTHS[fid])
        b = characters(taken(*side_b, code, fid), LENGTHS[fid])
        for index, value in enumerate((len(a), len(b), len(a & b),
                                       stretches_not_shared(a, b))):
            totals[index] += value
    return tuple(totals)


def row_counts(row):
    return (row["coded_a"], row["coded_b"], row["both"],
            row["differing_passages"])


def left_out_by_hand(owner, group, codes=(1, 2, 3, 4), fids=(1, 2)):
    """The codings under `owner` in these codes and files its side does
    not take."""
    if group == "all":
        return 0
    return sum(1 for c, f, _, _, o, _, kind in EVERY_CODING
               if o == owner and c in codes and f in fids
               and (kind == "marked") != (group == "dictated"))


def compare(**args):
    return jcall("compare_coders", **args)


def raw_compare(**args):
    return call("compare_coders", **args)


def ai_note(group):
    return texts.COMPARE_AI_NOTE[group]


def left_out_note(count, name, group, hint=True):
    other = "dictated" if group == "ai_assisted" else "ai_assisted"
    return texts.COMPARE_LEFT_OUT_NOTE.format(
        count=count, name=name, kind=texts.COMPARE_LEFT_OUT_KIND[group],
        hint=texts.COMPARE_LEFT_OUT_HINT.format(other=other) if hint
        else "")


def empty_refusal(label, name, group, hint=True):
    return texts.COMPARE_GROUP_EMPTY[group].format(
        label=label, name=name,
        hint=texts.COMPARE_GROUP_EMPTY_HINT[group] if hint else "")


def offered(text):
    """The values of ai_group a refusal or a note offers."""
    return re.findall(r'"(ai_assisted|dictated|all)"', text)


def follow_every_hint(answer, args):
    """Every value the answer's left-out notes, or its refusal, offer is
    answered when followed."""
    texts_offering = ([answer["error"]] if "error" in answer else
                      [n for n in answer["notes"]
                       if "(codings_left_out)" in n])
    for text in texts_offering:
        values = offered(text)
        assert values, text
        for value in values:
            followed = compare(**{**args, "ai_group": value})
            assert "error" not in followed, (args, value, followed)


# =============================================================================
# 1 AND 2. WHICH CODINGS EACH SIDE TAKES
# =============================================================================

class TestTheGroups:

    def test_1_left_out_the_codings_not_marked_are_compared(self, grouped):
        answer = compare(coder_a=PERSON, coder_b=AI, per_file=True)
        assert (answer["group_a"], answer["group_b"]) == ("all",
                                                          "ai_assisted")
        for row in answer["per_code"]:
            code = row["code_id"]
            assert row_counts(row) == by_hand((PERSON, "all"),
                                              (AI, "ai_assisted"), code)
            n = row["characters"]
            assert n == sum(LENGTHS.values())
            coded_a, coded_b, both, _ = row_counts(row)
            neither = n - coded_a - coded_b + both
            assert row["agreement_pct"] == round(100 * (both + neither) / n,
                                                 2)
            for file_row in row["files"]:
                fid = file_row["file_id"]
                assert row_counts(file_row) == by_hand(
                    (PERSON, "all"), (AI, "ai_assisted"), code, (fid,))
        # File 2's only coding under the AI coder name is marked, so the
        # researcher alone coded it, and its entry names no group
        assert answer["files_coded_by_one_coder_only"] == [
            {"file_id": 2, "file_name": FILE_NAMES[2], "coded_by": PERSON}]
        assert answer["files_coded_by_neither"] == 0

    def test_2_dictated_takes_the_marked_codings_only(self, grouped):
        answer = compare(coder_a=PERSON, coder_b=AI, ai_group="dictated",
                         per_file=True)
        assert (answer["group_a"], answer["group_b"]) == ("all", "dictated")
        for row in answer["per_code"]:
            assert row_counts(row) == by_hand(
                (PERSON, "all"), (AI, "dictated"), row["code_id"])
        # Both coded both files: the marked coding in file 2 counts
        assert answer["files_coded_by_one_coder_only"] == []

    def test_2_all_takes_every_coding(self, grouped):
        answer = compare(coder_a=PERSON, coder_b=AI, ai_group="all")
        assert (answer["group_a"], answer["group_b"]) == ("all", "all")
        for row in answer["per_code"]:
            assert row_counts(row) == by_hand(
                (PERSON, "all"), (AI, "all"), row["code_id"])

    @pytest.mark.parametrize("group", [None, *GROUPS])
    def test_2_two_ai_coder_names_are_split_by_the_one_value(self, grouped,
                                                              group):
        answer = compare(coder_a=EARLIER, coder_b=AI, ai_group=group)
        side = group or "ai_assisted"
        assert (answer["group_a"], answer["group_b"]) == (side, side)
        for row in answer["per_code"]:
            assert row_counts(row) == by_hand(
                (EARLIER, side), (AI, side), row["code_id"])

    def test_2_a_name_not_among_the_projects_is_compared_whole(self,
                                                               grouped):
        answer = compare(coder_a=PERSON, coder_b=AGENT)
        assert (answer["group_a"], answer["group_b"]) == ("all", "all")
        assert answer["coder_roles"][AGENT] == "known_ai_assistant"
        for row in answer["per_code"]:
            assert row_counts(row) == by_hand(
                (PERSON, "all"), (AGENT, "all"), row["code_id"])
        # Its one coding, of Stress, is marked, and is compared
        stress = next(r for r in answer["per_code"] if r["code_id"] == 1)
        assert row_counts(stress)[1] == 10
        assert "codings_left_out" not in answer
        mixed = compare(coder_a=AI, coder_b=AGENT, ai_group="dictated")
        assert (mixed["group_a"], mixed["group_b"]) == ("dictated", "all")
        for row in mixed["per_code"]:
            assert row_counts(row) == by_hand(
                (AI, "dictated"), (AGENT, "all"), row["code_id"])
        assert mixed["codings_left_out"] == {
            "coder_a": left_out_by_hand(AI, "dictated"), "coder_b": 0}

    @pytest.mark.parametrize("group", [None, *GROUPS])
    def test_2_the_note_on_the_ai_side_follows_its_group(self, grouped,
                                                          group):
        notes = {"ai_assisted": ai_note("ai_assisted"),
                 "dictated": texts.COMPARE_DICTATED_NOTE,
                 "all": ai_note("all")}
        for args in ({"coder_a": PERSON, "coder_b": AI},
                     {"coder_a": EARLIER, "coder_b": AI}):
            answer = compare(ai_group=group, **args)
            given = [n for n in answer["notes"] if n in notes.values()]
            assert given == [notes[group or "ai_assisted"]], args
        # A name that is none of the project's gives none of them
        answer = compare(coder_a=PERSON, coder_b=AGENT)
        assert not set(notes.values()) & set(answer["notes"])

    def test_2_no_text_calls_the_codings_under_the_name_the_ais(self,
                                                                grouped):
        """Under an AI coder name are the approved suggestions and the
        codings marked as dictated: no text of the comparison calls them
        the AI's."""
        served = [
            server.mcp._tool_manager._tools["compare_coders"].description,
            json.loads(server.explain_ai_coding_tools())["comparing_coders"],
            texts.COMPARE_GROUP_NOT_AI, *texts.COMPARE_GROUP_EMPTY.values(),
            texts.COMPARE_LEFT_OUT_NOTE, texts.COMPARE_GROUPS_NOT_APPLIED,
            texts.COMPARE_GROUP_NAMES_NOT_ALL_KNOWN]
        for group in (None, *GROUPS):
            answer = compare(coder_a=PERSON, coder_b=AI, ai_group=group)
            served += answer["notes"] + [answer["coder_roles_note"]]
        for text in served:
            assert "the AI's" not in text and "One coder is the AI" not in \
                text, text

    def test_2_no_memo_reaches_the_answer(self, grouped):
        for args in ({"coder_a": PERSON, "coder_b": AI},
                     {"coder_a": PERSON, "coder_b": AI,
                      "ai_group": "dictated", "per_file": True},
                     {"coder_a": EARLIER, "coder_b": AI, "ai_group": "all"},
                     {"coder_a": PERSON, "coder_b": AGENT}):
            raw = raw_compare(**args)
            assert MARK not in raw, args
            for words in MEMO_WORDS:
                assert words not in raw, (args, words)


# =============================================================================
# 3. THE CODINGS LEFT OUT
# =============================================================================

class TestTheCodingsLeftOut:

    @pytest.mark.parametrize("scope", [{}, {"code_ids": [1]},
                                       {"file_ids": [1]},
                                       {"code_ids": [1, 2], "file_ids": [1]}])
    @pytest.mark.parametrize("group", [None, "dictated"])
    def test_3_counted_in_the_codes_and_files_compared(self, grouped, scope,
                                                       group):
        answer = compare(coder_a=PERSON, coder_b=AI, ai_group=group,
                         **scope)
        side = group or "ai_assisted"
        count = left_out_by_hand(AI, side, scope.get("code_ids", (1, 2, 3, 4)),
                                 scope.get("file_ids", (1, 2)))
        assert count, scope
        assert answer["codings_left_out"] == {"coder_a": 0, "coder_b": count}
        notes = [n for n in answer["notes"] if "(codings_left_out)" in n]
        assert notes == [left_out_note(count, AI, side)]

    def test_3_none_on_a_deleted_source(self, grouped):
        # Two codings under the AI coder name lie on a source that no
        # longer exists, one of each kind: neither is counted
        default = compare(coder_a=PERSON, coder_b=AI)
        assert default["codings_left_out"]["coder_b"] == sum(
            1 for c, f, _, _, o, _, kind in PLANTED
            if o == AI and f != GONE and kind == "marked")
        dictated = compare(coder_a=PERSON, coder_b=AI, ai_group="dictated")
        assert dictated["codings_left_out"]["coder_b"] == 3

    def test_3_each_side_of_two_ai_coder_names_counts_its_own(self,
                                                              grouped):
        answer = compare(coder_a=EARLIER, coder_b=AI)
        assert answer["codings_left_out"] == {
            "coder_a": left_out_by_hand(EARLIER, "ai_assisted"),
            "coder_b": left_out_by_hand(AI, "ai_assisted")}
        assert [n for n in answer["notes"] if "(codings_left_out)" in n] == [
            left_out_note(3, EARLIER, "ai_assisted"),
            left_out_note(4, AI, "ai_assisted")]

    @pytest.mark.parametrize("args", [
        {"coder_a": PERSON, "coder_b": AI, "ai_group": "all"},
        {"coder_a": EARLIER, "coder_b": AI, "ai_group": "all"},
        {"coder_a": PERSON, "coder_b": AI, "code_ids": [4]},
        {"coder_a": PERSON, "coder_b": AI, "code_ids": [3]},
        {"coder_a": PERSON, "coder_b": SECOND},
    ])
    def test_3_absent_with_all_or_when_none_is_left_out(self, grouped,
                                                        args):
        answer = compare(**args)
        assert "codings_left_out" not in answer
        assert not [n for n in answer["notes"] if "(codings_left_out)" in n]


# =============================================================================
# 4. QUALCODER'S FIGURES, FROM EVERY CODING UNDER EACH NAME
# =============================================================================

def every_coding(owner, code, fid, codings=None):
    return [[start, end] for start, end in
            taken(owner, "all", code, fid, codings)]


class TestQualCodersFigures:

    @pytest.mark.parametrize("group", [None, "dictated"])
    def test_4_taken_from_every_coding_under_each_name(self, grouped, group):
        answer = compare(coder_a=PERSON, coder_b=AI, ai_group=group)
        whole = compare(coder_a=PERSON, coder_b=AI, ai_group="all")
        for code, files in ((1, [1]), (2, [1])):
            row = next(r for r in answer["per_code"] if r["code_id"] == code)
            block = row["qualcoder_report_values"]
            assert row["same_coder_overlap"] == {"coder_a_files": [],
                                                 "coder_b_files": files}
            assert block["per_file"] == [
                {"file_id": fid, "values": qualcoder_report_values(
                    LENGTHS[fid], every_coding(PERSON, code, fid),
                    every_coding(AI, code, fid))} for fid in files]
            assert block["note"] == (SAME_CODER_OVERLAP_NOTE + " "
                                     + texts.QUALCODER_WHOLE_NAMES_NOTE)
            # The same values as every coding under the name gives
            same = next(r for r in whole["per_code"] if r["code_id"] == code)
            assert {k: v for k, v in block.items() if k != "note"} == {
                k: v for k, v in same["qualcoder_report_values"].items()
                if k != "note"}
            assert same["qualcoder_report_values"]["note"] == \
                SAME_CODER_OVERLAP_NOTE

    def test_4_given_where_a_side_takes_nothing_but_its_name_overlaps(
            self, grouped):
        # Under the default, the AI coder name's side takes nothing of
        # Coping in file 1, but its two marked codings of Coping overlap
        # there (the side takes codings of Stress, so it is not empty)
        answer = compare(coder_a=PERSON, coder_b=AI, code_ids=[1, 2],
                         per_file=True)
        row = next(r for r in answer["per_code"] if r["code_id"] == 2)
        [in_file_1] = [f for f in row["files"] if f["file_id"] == 1]
        assert in_file_1["coded_b"] == 0
        assert row["same_coder_overlap"]["coder_b_files"] == [1]
        assert [f["file_id"] for f in
                row["qualcoder_report_values"]["per_file"]] == [1]
        # Where neither side takes a coding of the code in the file, the
        # values are still those of the two names
        answer = compare(coder_a=SECOND, coder_b=AI, code_ids=[1, 2])
        row = next(r for r in answer["per_code"] if r["code_id"] == 2)
        assert (row["coded_a"], row["coded_b"]) == (0, 0)
        assert row["qualcoder_report_values"]["per_file"] == [
            {"file_id": 1, "values": qualcoder_report_values(
                LENGTHS[1], [], every_coding(AI, 2, 1))}]

    def test_4_pairs_left_out_are_clipped_first_and_not_counted(self,
                                                                grouped):
        # In file 2 (37 characters), a coding not marked runs past the end
        # of the text, and two marked ones lie wholly past it, over each
        # other: clipped, they no longer overlap
        past_the_end = [(2, 2, 36, 45, AI, None, "unmarked"),
                        (2, 2, 40, 50, AI, MARK, "marked"),
                        (2, 2, 45, 55, AI, MARK, "marked")]
        plant(grouped, past_the_end)
        answer = compare(coder_a=PERSON, coder_b=AI, code_ids=[2])
        [row] = answer["per_code"]
        assert row["same_coder_overlap"]["coder_b_files"] == [1]
        clipped = [n for n in answer["notes"] if "were clipped" in n]
        assert clipped and clipped[0].startswith("1 coding(s) ")
        # Every coding under the name, as b5590acf compared them: all three
        whole = compare(coder_a=PERSON, coder_b=AI, code_ids=[2],
                        ai_group="all")
        clipped = [n for n in whole["notes"] if "were clipped" in n]
        assert clipped and clipped[0].startswith("3 coding(s) ")
        [row] = whole["per_code"]
        assert row["same_coder_overlap"]["coder_b_files"] == [1]


# =============================================================================
# 5. THE REFUSALS
# =============================================================================

class TestTheRefusals:

    @pytest.mark.parametrize("value", ["", "AI_ASSISTED", " all",
                                       "ai-assisted", "approved", "none"])
    def test_5_a_value_not_one_of_the_three_before_any_read(
            self, grouped, monkeypatch, value):
        def no_read(*args, **kwargs):
            raise AssertionError("read")
        monkeypatch.setattr(server, "get_db", no_read)
        monkeypatch.setattr(server, "read_sidecar", no_read)
        for args in ({}, {"coder_a": PERSON}, {"coder_a": PERSON,
                                                "coder_b": AI}):
            answer = compare(ai_group=value, **args)
            assert answer == {"error": texts.COMPARE_GROUP_VALUE}, args

    def test_5_the_coders_refusals_come_first_as_before(self, grouped):
        answer = compare(coder_a="  ", coder_b=AI, ai_group="dictated")
        assert answer == {"error": "coder_a must be a non-empty coder name."}
        answer = compare(coder_a=PERSON, ai_group="dictated")
        assert answer["error"].startswith("coder_a and coder_b must both")
        answer = compare(coder_a="Nobody", coder_b=SECOND, ai_group="all")
        assert answer["error"].startswith(
            "coder_a 'Nobody' has no text codings in this project.")
        answer = compare(coder_a=AI, coder_b=AI, ai_group="dictated")
        assert answer["error"] == (
            "coder_a and coder_b must be two different coder names.")

    @pytest.mark.parametrize("group", GROUPS)
    def test_5_ai_group_where_neither_coder_is_an_ai_coder_name(
            self, grouped, group):
        answer = compare(coder_a=PERSON, coder_b=SECOND, ai_group=group)
        assert answer == {"error": texts.COMPARE_GROUP_NOT_AI.format(
            coder_a=PERSON, coder_b=SECOND,
            scope="with visible text codings",
            names="['AI Coding Assistant', 'Hidden Model', 'Model A']",
            hidden_clause="")}
        assert NO_CODINGS not in answer["error"]
        # before the scope's refusals
        answer = compare(coder_a=PERSON, coder_b=SECOND, ai_group=group,
                         code_ids=[999])
        assert answer["error"].startswith("ai_group applies only")

    def test_5_its_listing_names_a_hidden_name_only_on_request(self,
                                                               grouped):
        plant(grouped, [(1, 2, 20, 30, HIDDEN_PERSON, "", "hand")])
        hide(grouped, HIDDEN_AI, HIDDEN_PERSON)
        raw = raw_compare(coder_a=PERSON, coder_b=SECOND, ai_group="all")
        assert json.loads(raw) == {"error": texts.COMPARE_GROUP_NOT_AI.format(
            coder_a=PERSON, coder_b=SECOND,
            scope="with visible text codings",
            names="['AI Coding Assistant', 'Model A']",
            # every hidden coder with text codings, not the hidden AI
            # coder names alone
            hidden_clause=server._hidden_clause(2))}
        assert HIDDEN_AI not in raw and HIDDEN_PERSON not in raw
        answer = compare(coder_a=PERSON, coder_b=SECOND, ai_group="all",
                         allow_hidden_coder=True)
        assert answer == {"error": texts.COMPARE_GROUP_NOT_AI.format(
            coder_a=PERSON, coder_b=SECOND,
            scope="with text codings, hidden coders included",
            names="['AI Coding Assistant', 'Hidden Model', 'Model A']",
            hidden_clause="")}

    def test_5_its_listing_says_none(self, project):
        two_people(project)
        name_the_ai_coder_names(project)
        answer = compare(coder_a=PERSON, coder_b=SECOND, ai_group="all")
        assert answer == {"error": texts.COMPARE_GROUP_NOT_AI.format(
            coder_a=PERSON, coder_b=SECOND,
            scope="with visible text codings", names="none",
            hidden_clause="")}

    def test_5_a_group_with_nothing_in_the_codes_and_files_compared(
            self, grouped):
        # Hope holds codings under the AI coder name, none marked
        args = {"coder_a": PERSON, "coder_b": AI, "code_ids": [3]}
        answer = compare(ai_group="dictated", **args)
        assert answer == {"error": empty_refusal("coder_b", AI, "dictated")}
        follow_every_hint(answer, args)
        # File 2's only coding under the AI coder name is marked
        args = {"coder_a": AI, "coder_b": PERSON, "file_ids": [2]}
        answer = compare(**args)
        assert answer == {"error": empty_refusal("coder_a", AI,
                                                 "ai_assisted")}
        follow_every_hint(answer, args)
        # after the scope's refusals
        answer = compare(ai_group="dictated", coder_a=PERSON, coder_b=AI,
                         code_ids=[3, 999])
        assert answer == {"error": "Code ID 999 does not exist"}

    def test_5_two_ai_coder_names_are_offered_only_what_serves(self,
                                                               grouped):
        # In Hope the earlier name's only coding is marked and the name
        # now's is not: each group empties one side, "all" serves both
        args = {"coder_a": EARLIER, "coder_b": AI, "code_ids": [3]}
        answer = compare(**args)
        assert answer == {"error": empty_refusal(
            "coder_a", EARLIER, "ai_assisted", hint=False)}
        follow_every_hint(answer, args)
        answer = compare(ai_group="dictated", **args)
        assert answer == {"error": empty_refusal(
            "coder_b", AI, "dictated", hint=False)}
        follow_every_hint(answer, args)
        # Where the other group empties no side, the left-out notes offer
        # it, and it is answered
        for group in (None, "dictated"):
            args = {"coder_a": EARLIER, "coder_b": AI, "ai_group": group}
            follow_every_hint(compare(**args), args)

    def test_5_with_the_coders_chosen_automatically(self, project):
        # A project whose only coders are two AI coder names, then one
        # with the researcher and the AI coder name alone
        name_the_ai_coder_names(project)
        add_codes(project)
        with closing(sqlite3.connect(project / "data.qda")) as conn:
            conn.execute("DELETE FROM code_text")
            conn.commit()
        plant(project, [c for c in PLANTED if c[4] in (EARLIER, AI)])
        # Chosen in the order of their names: the AI coder name now, then
        # the earlier one, whose only coding of Hope is marked
        answer = compare(code_ids=[3])
        assert answer == {"error": empty_refusal(
            "coder_b", EARLIER, "ai_assisted", hint=False)}
        follow_every_hint(answer, {"code_ids": [3]})
        answer = compare()
        assert (answer["coder_a"], answer["coder_b"]) == (AI, EARLIER)
        assert (answer["group_a"], answer["group_b"]) == ("ai_assisted",
                                                          "ai_assisted")
        follow_every_hint(answer, {})
        with closing(sqlite3.connect(project / "data.qda")) as conn:
            conn.execute("DELETE FROM code_text WHERE owner = ?", (EARLIER,))
            conn.commit()
        plant(project, FIXTURE_CODINGS)
        answer = compare(ai_group="dictated", code_ids=[3])
        assert answer == {"error": empty_refusal("coder_a", AI, "dictated")}
        follow_every_hint(answer, {"code_ids": [3]})

    @pytest.mark.parametrize("group", [None, *GROUPS])
    def test_5_a_code_the_ai_coder_name_never_used_has_zeros(self, grouped,
                                                             group):
        answer = compare(coder_a=PERSON, coder_b=AI, code_ids=[4],
                         ai_group=group)
        [row] = answer["per_code"]
        assert row_counts(row) == (10, 0, 0, 1)

    def test_5_a_hidden_ai_coder_name_meets_the_hidden_refusal_alone(
            self, grouped):
        hide(grouped, HIDDEN_AI)
        for group in ("dictated", "ai_assisted", "all", None):
            raw = raw_compare(coder_a=PERSON, coder_b=HIDDEN_AI,
                              ai_group=group)
            assert json.loads(raw) == {
                "error": server.HIDDEN_COMPARISON_REFUSAL}, group
            assert HIDDEN_AI not in raw
        # On request it is compared, and its empty group refused by name
        answer = compare(coder_a=PERSON, coder_b=HIDDEN_AI,
                         ai_group="dictated", allow_hidden_coder=True)
        assert answer == {"error": empty_refusal("coder_b", HIDDEN_AI,
                                                 "dictated")}


# =============================================================================
# 6. THE WHOLE ANSWERS RECORDED BEFORE THE GROUPS
# =============================================================================

def statements_run(project, **args):
    """The SQL statements one compare_coders call runs on the project's
    connection, as sqlite3's trace gives them."""
    seen = []
    server.db.conn.set_trace_callback(seen.append)
    try:
        answer = compare(**args)
    finally:
        server.db.conn.set_trace_callback(None)
    assert "error" not in answer, answer
    return seen


def set_aside_the_changed_words(answer, ai_notes):
    """The answer without group_a, group_b, coder_roles_note and the AI
    note, which this piece changes; says whether the AI note was given."""
    out = copy.deepcopy(answer)
    for key in ("group_a", "group_b"):
        out.pop(key, None)
    assert out.pop("coder_roles_note")
    notes = [n for n in out["notes"] if n not in ai_notes]
    given = len(notes) < len(out["notes"])
    out["notes"] = notes
    return out, given


class TestTheAnswersRecordedAtB5590acf:

    @pytest.mark.parametrize("name", list(RECORDED))
    def test_6_equal_but_for_the_changed_words(self, project, name):
        recorded = json.loads(RECORDED_FILE.read_text(encoding="utf-8"))
        builder, args = RECORDED[name]
        BUILDERS[builder](project)
        before, given_before = set_aside_the_changed_words(
            recorded["answers"][name], (NOTE_AT_B5590ACF,))
        tries = [dict(args)]
        if builder == "groups":
            tries = [dict(args, ai_group="all")]
        elif AI in args.values():
            tries.append(dict(args, ai_group="all"))
        for now_args in tries:
            answer = compare(**now_args)
            group = now_args.get("ai_group", "ai_assisted")
            ai_side = [c for c in (answer["coder_a"], answer["coder_b"])
                       if answer["coder_roles"][c] == "ai_this_server"]
            assert (answer["group_a"], answer["group_b"]) == tuple(
                group if c in ai_side else "all"
                for c in (answer["coder_a"], answer["coder_b"]))
            now, given_now = set_aside_the_changed_words(
                answer, (ai_note(group),) if ai_side else ())
            assert now == before, now_args
            assert given_now == given_before == bool(ai_side)

    @pytest.mark.parametrize("name", list(RECORDED))
    def test_6_with_every_side_all_the_statements_are_those_recorded(
            self, project, name):
        """With every side "all", compare_coders runs b5590acf's
        statements, byte for byte; under a group, the same number, the
        two that read the codings taking the mark's column and nothing
        else changing: no statement is added."""
        recorded = json.loads(RECORDED_FILE.read_text(encoding="utf-8"))
        before = recorded["statements"][name]
        builder, args = RECORDED[name]
        BUILDERS[builder](project)
        ai_side = AI in args.values() or builder == "groups"
        assert statements_run(project, **dict(
            args, **({"ai_group": "all"} if ai_side else {}))) == before
        if not ai_side:
            return
        now = statements_run(project, **args)
        assert len(now) == len(before)
        changed = [(b, n) for b, n in zip(before, now) if b != n]
        assert [b.split(" FROM ")[0] for b, _ in changed] == [
            "SELECT cid, fid, pos0, pos1, owner",
            "SELECT DISTINCT owner, fid"]
        for _, statement in changed:
            assert " AS dictated FROM " in statement
            assert "Dictated code" in statement


# =============================================================================
# 7. WHERE THE PROJECT'S AI CODER NAMES ARE NOT ALL KNOWN
# =============================================================================

class TestNamesNotAllKnown:

    @pytest.mark.parametrize("how", ["unreadable", "list", "newer", "raises",
                                     "earlier file"])
    def test_7_no_group_is_applied_and_the_answer_says_why(
            self, grouped, monkeypatch, how):
        from test_v0155_dictated_mark import names_not_all_known
        # Before the damage, every coding under each name: "all" where a
        # coder is an AI coder name, as two people always are compared
        whole = {pair: compare(coder_a=pair[0], coder_b=pair[1],
                               ai_group=group)
                 for pair, group in (((PERSON, AI), "all"),
                                     ((EARLIER, AI), "all"),
                                     ((PERSON, SECOND), None))}
        file_name, kind = names_not_all_known(grouped, how, monkeypatch)
        damage = texts.CODER_NAME_AI_FILE_DAMAGE[kind][0]
        note = texts.COMPARE_GROUPS_NOT_APPLIED.format(file=file_name,
                                                       damage=damage)
        names_then = server._ai_names_for_project()
        sidecar = read_sidecar(grouped)
        for (coder_a, coder_b), as_whole in whole.items():
            for group in (None, "all"):
                answer = compare(coder_a=coder_a, coder_b=coder_b,
                                 ai_group=group)
                assert (answer["group_a"], answer["group_b"]) == ("all",
                                                                  "all")
                assert note in answer["notes"]
                assert "codings_left_out" not in answer
                assert answer["per_code"] == as_whole["per_code"]
                roles = {c: server._coder_role(c, names_then)
                         for c in (coder_a, coder_b)}
                assert answer["coder_roles"] == roles
                assert answer["ai_coder_name"] == sidecar.name
                assert answer["ai_coder_name_source"] == (
                    "project" if sidecar.is_set else "unset")
                assert (ai_note("all") in answer["notes"]) is (
                    "ai_this_server" in roles.values())
                assert ai_note("ai_assisted") not in answer["notes"]
            for group in ("ai_assisted", "dictated"):
                answer = compare(coder_a=coder_a, coder_b=coder_b,
                                 ai_group=group)
                assert answer == {
                    "error": texts.COMPARE_GROUP_NAMES_NOT_ALL_KNOWN.format(
                        group=group, file=file_name, damage=damage)}
        # The coders' own refusals still come first
        answer = compare(coder_a="Nobody", coder_b=AI, ai_group="dictated")
        assert answer["error"].startswith("coder_a 'Nobody' has no text")


def _by_character(a_spans, b_spans):
    """The differing passages found one character at a time: each run of
    characters either side coded, kept when some character in it was
    coded by one side alone, with the runs that side a alone and side b
    alone coded."""
    end = max([stop for _, stop in list(a_spans) + list(b_spans)] + [0])
    in_a = [False] * end
    in_b = [False] * end
    for spans, marks in ((a_spans, in_a), (b_spans, in_b)):
        for start, stop in spans:
            for x in range(start, stop):
                marks[x] = True

    def runs(low, high, inside):
        found, x = [], low
        while x < high:
            if inside(x):
                first = x
                while x < high and inside(x):
                    x += 1
                found.append([first, x])
            else:
                x += 1
        return found

    passages = []
    for low, high in runs(0, end, lambda x: in_a[x] or in_b[x]):
        a_only = runs(low, high, lambda x: in_a[x] and not in_b[x])
        b_only = runs(low, high, lambda x: in_b[x] and not in_a[x])
        if a_only or b_only:
            passages.append((low, high, a_only, b_only))
    return passages


# =============================================================================
# 10. THE PASSAGES, AGAINST A COUNT MADE CHARACTER BY CHARACTER
# =============================================================================

CASES = {
    "disjoint": ([(0, 10)], [(20, 30)],
                 [(0, 10, [[0, 10]], []), (20, 30, [], [[20, 30]])]),
    "one character apart": ([(0, 10)], [(11, 20)],
                            [(0, 10, [[0, 10]], []),
                             (11, 20, [], [[11, 20]])]),
    "nested": ([(0, 30)], [(10, 20)],
               [(0, 30, [[0, 10], [20, 30]], [])]),
    "touching": ([(0, 10)], [(10, 20)],
                 [(0, 20, [[0, 10]], [[10, 20]])]),
    "touching within one side": ([(0, 5), (5, 10)], [],
                                 [(0, 10, [[0, 10]], [])]),
    "identical": ([(5, 15)], [(5, 15)], []),
    "one side coded twice": ([(5, 15), (5, 15)], [(5, 15)], []),
    "partly overlapping": ([(0, 20)], [(10, 30)],
                           [(0, 30, [[0, 10]], [[20, 30]])]),
    "shared in the middle": ([(0, 10), (20, 30)], [(5, 25)],
                             [(0, 30, [[0, 5], [25, 30]], [[10, 20]])]),
    "out of order": ([(20, 30), (0, 10)], [],
                     [(0, 10, [[0, 10]], []), (20, 30, [[20, 30]], [])]),
    "side a empty": ([], [(5, 10)], [(5, 10, [], [[5, 10]])]),
    "side b empty": ([(5, 10)], [], [(5, 10, [[5, 10]], [])]),
    "both sides empty": ([], [], []),
    "a coding of no characters": ([(5, 5)], [], []),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_passages_of_each_case_are_those_counted_by_character(name):
    a_spans, b_spans, expected = CASES[name]
    found = QualcoderDatabase._differing_passages(a_spans, b_spans)
    assert found == expected
    assert found == _by_character(a_spans, b_spans)


_SPANS = st.lists(
    st.tuples(st.integers(0, 60), st.integers(0, 15)).map(
        lambda t: (t[0], t[0] + t[1])),
    min_size=0, max_size=6)


@settings(max_examples=300, deadline=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(a_spans=_SPANS, b_spans=_SPANS)
def test_the_passages_of_any_codings_are_those_counted_by_character(
        a_spans, b_spans):
    """Spans in any order, overlapping, touching or of no characters."""
    found = QualcoderDatabase._differing_passages(a_spans, b_spans)
    assert found == _by_character(a_spans, b_spans)


# =============================================================================
# 11. THE COUNTS ADD UP: FILES TO THEIR CODE, CODES TO THE WHOLE
# =============================================================================

def _code(project_path, ctid, cid, fid, pos0, pos1, owner):
    H.execute(project_path,
              "INSERT INTO code_text (ctid, cid, fid, seltext, pos0, pos1, "
              "owner, date, memo, important) VALUES (?,?,?,'x',?,?,?,?,'',0)",
              (ctid, cid, fid, pos0, pos1, owner, "2024-01-15"))


def _reopen(project_path):
    if server.db is not None:
        try:
            server.db.close()
        except Exception:
            pass
    server.db = QualcoderDatabase(project_path)


def _counts(out):
    """{code_id: (its count, {file_id: the file's count})} and overall's."""
    codes = {row["code_id"]: (row["differing_passages"],
                              {f["file_id"]: f["differing_passages"]
                               for f in row.get("files", [])})
             for row in out["per_code"]}
    return codes, out["overall"]["differing_passages"]


def _assert_they_add_up(out):
    for row in out["per_code"]:
        assert row["differing_passages"] == sum(
            f["differing_passages"] for f in row["files"]), row["code_id"]
    assert out["overall"]["differing_passages"] == sum(
        row["differing_passages"] for row in out["per_code"])
    values = [out["overall"]["differing_passages"]] + [
        row["differing_passages"] for row in out["per_code"]] + [
        f["differing_passages"] for row in out["per_code"]
        for f in row["files"]]
    # a count, never a list of passages or their positions
    assert all(type(value) is int for value in values)


class TestTheCountsAddUp:
    """Breaks if a passage is counted twice, in a file, a code or the
    whole, or if the count of a code depends on per_file."""

    def test_by_file_by_code_and_overall(self, setup_server,
                                         qualcoder_db_path):
        # TestCoder (conftest): Stress [24, 55) and Coping [57, 77) in
        # file 1.
        _code(qualcoder_db_path, 30, 1, 1, 31, 60, SECOND)       # partly
        _code(qualcoder_db_path, 31, 1, 2, 5, 10, "TestCoder")
        _code(qualcoder_db_path, 32, 1, 2, 0, 5, SECOND)         # touching
        _code(qualcoder_db_path, 33, 1, 2, 10, 20, SECOND)       # touching
        _code(qualcoder_db_path, 34, 1, 2, 25, 30, SECOND)       # apart
        _code(qualcoder_db_path, 35, 2, 1, 57, 77, SECOND)       # identical
        _code(qualcoder_db_path, 36, 2, 2, 0, 37, SECOND)        # one side
        _reopen(qualcoder_db_path)
        out = json.loads(server.compare_coders(
            coder_a="TestCoder", coder_b=SECOND, per_file=True))
        _assert_they_add_up(out)
        assert _counts(out) == ({1: (3, {1: 1, 2: 2}),
                                 2: (1, {1: 0, 2: 1})}, 4)
        without = json.loads(server.compare_coders(
            coder_a="TestCoder", coder_b=SECOND))
        assert [row["differing_passages"] for row in without["per_code"]] \
            == [row["differing_passages"] for row in out["per_code"]]
        assert without["overall"]["differing_passages"] == 4

    def test_with_codings_made_at_random(self, setup_server,
                                         qualcoder_db_path):
        """Each file's count is the count made character by character over
        the two coders' codings, clipped to the file's end as the
        comparison clips them."""
        rng = random.Random(20261224)
        H.execute(qualcoder_db_path, "DELETE FROM code_text")
        spans = {}
        seen = set()
        ctid = 100
        for owner in ("TestCoder", SECOND):
            for _ in range(40):
                fid, cid = rng.choice([1, 2]), rng.choice([1, 2])
                pos0 = rng.randrange(0, LENGTHS[fid] + 3)
                pos1 = pos0 + rng.randrange(0, 25)
                if (cid, fid, pos0, pos1, owner) in seen:
                    continue
                seen.add((cid, fid, pos0, pos1, owner))
                _code(qualcoder_db_path, ctid, cid, fid, pos0, pos1, owner)
                ctid += 1
                clipped = (min(pos0, LENGTHS[fid]), min(pos1, LENGTHS[fid]))
                sides = spans.setdefault((cid, fid), {"TestCoder": [],
                                                      SECOND: []})
                sides[owner].append(clipped)
        _reopen(qualcoder_db_path)
        out = json.loads(server.compare_coders(
            coder_a="TestCoder", coder_b=SECOND, per_file=True))
        _assert_they_add_up(out)
        codes, overall = _counts(out)
        expected = {cid: {} for cid in codes}
        for (cid, fid), sides in spans.items():
            found = len(_by_character(sides["TestCoder"], sides[SECOND]))
            if any(b > a for a, b in sides["TestCoder"] + sides[SECOND]):
                expected[cid][fid] = found
        assert {cid: files for cid, (_, files) in codes.items()} == expected
        assert overall == sum(sum(files.values())
                              for files in expected.values())
        assert overall > 0
