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
every answer says so. One AI coder name given as both coders is compared
with itself, its two kinds on the two sides. Sections 1 to 7 and 9 pin:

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
   but for group_a, group_b, coder_roles_note and the AI note, and,
   where a side's group is not "all", the note on files coded on one
   side only; with every side "all" the SQL statements run are those
   recorded there, byte for byte, and under a group no statement is
   added.
7. Where the AI coder names are not all known, in the five ways of
   tests/test_v0155_dictated_mark.py: no group, the note naming the
   file, "ai_assisted" and "dictated" refused by that state's refusal
   alone, "all" accepted, and coder_roles, ai_coder_name and where the
   AI note is given as before the groups, the note in its "all" form.
9. One AI coder name as both coders: its codings not marked as dictated
   on side a and those marked on side b, each put on its side by the
   mark's column of the one statement that reads them, every coding
   under the name on exactly one side and none left out; the figures
   against a count by character; none of QualCoder's figures, which
   compare two names; one coder_roles entry, a group in each entry of
   files_coded_by_one_coder_only, and the note for one name alone. The
   refusals: ai_group; a side with no codings in the codes and files
   compared, in words of its own; any other name given twice, as
   before, a hidden person's and the speaker coder's included; a hidden
   AI coder name, the hidden-coder refusal alone. Where the AI coder
   names are not all known, a name among those still known is compared
   in its two kinds, and any other refused, naming the file and no
   coder. For two different names, the answers and statements recorded
   at 6d823e76 (in tests/fixtures/) are those of this build but for two
   notes: the note on files coded on one side only, where a side's
   group is not "all", and the note where everything under an AI coder
   name is compared.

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

The brief (section 19). Principle 8 gives the owner's three sentences
on the assistant as one of the two coders in an agreement figure right
after "shows less.", word for word, and the last bullet of section 9 is
the readers' on comparing the three groups. Each test fails if its
words are dropped or moved.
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
from exegete import parts, texts
from exegete.coder_comparison import (SAME_CODER_OVERLAP_NOTE,
                                      qualcoder_report_values)
from exegete.database import (DICTATED_MARKS, PDF_STORED_AS_TEXT,
                               QualcoderDatabase)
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
        # One AI coder name on both sides takes no group (section 9)
        answer = compare(coder_a=AI, coder_b=AI, ai_group="dictated")
        assert answer == {"error": texts.COMPARE_GROUP_SAME_NAME}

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


# The words that open the note on files coded on one side only, in each
# of its forms
ONE_SIDE_FILES = "(files_coded_by_one_coder_only"


def set_aside_the_changed_words(answer, ai_notes, one_side_files=False):
    """The answer without group_a, group_b, coder_roles_note and the AI
    note, which the groups change, and, with one_side_files, without the
    note on files coded on one side only, which a side's group that is
    not "all" changes; says whether the AI note was given."""
    out = copy.deepcopy(answer)
    for key in ("group_a", "group_b"):
        out.pop(key, None)
    assert out.pop("coder_roles_note")
    notes = [n for n in out["notes"] if n not in ai_notes]
    given = len(notes) < len(out["notes"])
    out["notes"] = [n for n in notes
                    if not (one_side_files and ONE_SIDE_FILES in n)]
    return out, given


class TestTheAnswersRecordedAtB5590acf:

    @pytest.mark.parametrize("name", list(RECORDED))
    def test_6_equal_but_for_the_changed_words(self, project, name):
        recorded = json.loads(RECORDED_FILE.read_text(encoding="utf-8"))
        builder, args = RECORDED[name]
        BUILDERS[builder](project)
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
            # The note on files coded on one side only is set aside where
            # a side's group is not "all", and nowhere else
            split = group != "all" and bool(ai_side)
            before, given_before = set_aside_the_changed_words(
                recorded["answers"][name], (NOTE_AT_B5590ACF,), split)
            now, given_now = set_aside_the_changed_words(
                answer, (ai_note(group),) if ai_side else (), split)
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


# =============================================================================
# 9. ONE AI CODER NAME ON BOTH SIDES
# =============================================================================

# The refusal for one name given twice, in the words it had before 0.15.5
SAME_TWICE = "coder_a and coder_b must be two different coder names."
BOTH_KINDS = ("ai_assisted", "dictated")
EVERY_CODE, EVERY_FILE = [1, 2, 3, 4], [1, 2]


def pairs(spans, side):
    return sorted((cid, fid, start, end) for (cid, fid), entry in spans.items()
                  for start, end in entry[side])


def codings_of(owner, kinds, codes=EVERY_CODE, fids=EVERY_FILE):
    return sorted((c, f, start, end)
                  for c, f, start, end, o, _, kind in EVERY_CODING
                  if o == owner and kind in kinds and c in codes
                  and f in fids)


def one_name_texts():
    """Every text the comparison gives only for one name on both sides."""
    return [texts.COMPARE_GROUP_SAME_NAME,
            texts.COMPARE_SAME_NAME_NOT_ALL_KNOWN,
            *texts.COMPARE_SAME_NAME_EMPTY.values(),
            texts.COMPARE_SAME_NAME_NOTE,
            texts.COMPARE_ONE_SIDE_FILES_SAME_NAME,
            texts.UNIT_OF_ANALYSIS_SAME_NAME]


class TestOneNameOnBothSides:

    def test_9_each_coding_under_the_name_is_on_exactly_one_side(
            self, grouped):
        """From the one statement's column of the mark: those not marked
        on side a, the marked on side b, each in its own side's whole
        list alone, none left out and none on a deleted source."""
        spans, left_out = server.db.comparison_spans(
            AI, AI, EVERY_CODE, EVERY_FILE, groups=BOTH_KINDS)
        assert left_out == {"a": 0, "b": 0}
        for side, kind in (("a", "unmarked"), ("b", "marked")):
            assert pairs(spans, side) == codings_of(AI, (kind,))
            assert pairs(spans, "whole_" + side) == codings_of(AI, (kind,))
        assert sorted(pairs(spans, "a") + pairs(spans, "b")) == codings_of(
            AI, ("unmarked", "marked"))

    def test_9_the_name_twice_compares_its_two_kinds(self, grouped):
        answer = compare(coder_a=AI, coder_b=AI, per_file=True)
        assert (answer["coder_a"], answer["coder_b"]) == (AI, AI)
        assert (answer["group_a"], answer["group_b"]) == BOTH_KINDS
        for row in answer["per_code"]:
            code = row["code_id"]
            assert row_counts(row) == by_hand((AI, "ai_assisted"),
                                              (AI, "dictated"), code)
            for file_row in row["files"]:
                assert row_counts(file_row) == by_hand(
                    (AI, "ai_assisted"), (AI, "dictated"), code,
                    (file_row["file_id"],))
            # Together the two sides cover every character the name coded
            coded_a, coded_b, both, _ = row_counts(row)
            assert coded_a + coded_b - both == sum(
                len(characters(taken(AI, "all", code, fid), LENGTHS[fid]))
                for fid in EVERY_FILE)
            # QualCoder's report compares two names: none of its figures
            assert "same_coder_overlap" not in row
            assert "qualcoder_report_values" not in row
            assert "kappa_qualcoder" in row and "kappa_cohen" in row
        stress = next(r for r in answer["per_code"] if r["code_id"] == 1)
        [in_file_1] = [f for f in stress["files"] if f["file_id"] == 1]
        # 20 to 40 and 45 to 60 not marked, 30 to 50 marked: 30 to 40 and
        # 45 to 50 count on both sides
        assert in_file_1["both"] == 15
        # Two marked codings of Coping, 57 to 70 and 66 to 77, count a
        # character once
        coping = next(r for r in answer["per_code"] if r["code_id"] == 2)
        assert (coping["coded_a"], coping["coded_b"]) == (0, 20)
        assert "codings_left_out" not in answer
        assert answer["coder_roles"] == {AI: "ai_this_server"}
        # File 2's only coding under the name is marked
        assert answer["files_coded_by_one_coder_only"] == [
            {"file_id": 2, "file_name": FILE_NAMES[2], "coded_by": AI,
             "group": "dictated"}]
        assert answer["unit_of_analysis"] == texts.UNIT_OF_ANALYSIS_SAME_NAME
        # The note on the AI coder name is the one for one name, alone,
        # and no note on codings left out
        assert answer["notes"] == [
            texts.COMPARE_ONE_SIDE_FILES_SAME_NAME.format(count=1),
            texts.COMPARE_SAME_NAME_NOTE]

    def test_9_a_coding_past_the_end_is_clipped_and_counted_once(self,
                                                                 grouped):
        # In file 2 (37 characters), a marked coding runs past the end
        plant(grouped, [(2, 2, 30, 45, AI, MARK, "marked")])
        answer = compare(coder_a=AI, coder_b=AI)
        clipped = [n for n in answer["notes"] if "were clipped" in n]
        assert len(clipped) == 1 and clipped[0].startswith("1 coding(s) ")
        coping = next(r for r in answer["per_code"] if r["code_id"] == 2)
        assert coping["coded_b"] == 20 + 7

    def test_9_as_many_statements_as_two_names_and_the_same_two_change(
            self, grouped):
        """The statements the person against the AI coder name runs by
        default, the person's name bound as the AI coder name: the two
        that read the codings carry the mark's column, and no statement
        is added."""
        one = statements_run(grouped, coder_a=AI, coder_b=AI)
        two = statements_run(grouped, coder_a=PERSON, coder_b=AI)
        assert one == [s.replace(f"'{PERSON}'", f"'{AI}'") for s in two]
        reading = [s for s in one if " AS dictated FROM " in s]
        assert [s.split(",")[0] for s in reading] == [
            "SELECT ct.cid", "SELECT DISTINCT ct.owner"]
        for statement in reading:
            assert "Dictated code" in statement

    def test_9_no_memo_reaches_the_answer_or_the_log(self, grouped, caplog):
        caplog.set_level("INFO")
        for args in ({"coder_a": AI, "coder_b": AI, "per_file": True},
                     {"coder_a": EARLIER, "coder_b": EARLIER},
                     {"coder_a": AI, "coder_b": AI, "code_ids": [3]}):
            raw = raw_compare(**args)
            assert MARK not in raw, args
            for words in MEMO_WORDS:
                assert words not in raw, (args, words)
        logged = "\n".join(r.getMessage() for r in caplog.records
                           if "compare_coders" in r.getMessage())
        assert logged
        for words in (AI, EARLIER, MARK, *MEMO_WORDS):
            assert words not in logged

    def test_9_an_earlier_name_and_a_padded_name_are_compared(self,
                                                              grouped):
        answer = compare(coder_a=EARLIER, coder_b=EARLIER)
        assert (answer["group_a"], answer["group_b"]) == BOTH_KINDS
        assert answer["coder_roles"] == {EARLIER: "ai_this_server"}
        for row in answer["per_code"]:
            assert row_counts(row) == by_hand(
                (EARLIER, "ai_assisted"), (EARLIER, "dictated"),
                row["code_id"])
        assert compare(coder_a=" " + AI, coder_b=AI + "  ") == compare(
            coder_a=AI, coder_b=AI)

    @pytest.mark.parametrize("group", GROUPS)
    def test_9_ai_group_is_refused_for_one_name(self, grouped, group):
        for scope in ({}, {"code_ids": [999]}, {"code_ids": [3]}):
            answer = compare(coder_a=AI, coder_b=AI, ai_group=group, **scope)
            assert answer == {"error": texts.COMPARE_GROUP_SAME_NAME}, scope

    def test_9_an_empty_side_is_refused_in_words_of_its_own(self, grouped):
        # Hope: the name's codings there are not marked
        nothing_marked = compare(coder_a=AI, coder_b=AI, code_ids=[3])
        assert nothing_marked == {
            "error": texts.COMPARE_SAME_NAME_EMPTY["dictated"].format(name=AI)}
        # File 2: the name's only coding there is marked
        all_marked = compare(coder_a=AI, coder_b=AI, file_ids=[2])
        assert all_marked == {"error": texts.COMPARE_SAME_NAME_EMPTY[
            "ai_assisted"].format(name=AI)}
        for answer in (nothing_marked, all_marked):
            assert offered(answer["error"]) == []
            assert "ai_group" not in answer["error"]
        # after the scope's refusals
        answer = compare(coder_a=AI, coder_b=AI, code_ids=[3, 999])
        assert answer == {"error": "Code ID 999 does not exist"}

    def test_9_a_code_the_name_never_used_has_zeros(self, grouped):
        answer = compare(coder_a=AI, coder_b=AI, code_ids=[4])
        [row] = answer["per_code"]
        assert row_counts(row) == (0, 0, 0, 0)

    def test_9_any_other_name_twice_meets_the_refusal_as_before(self,
                                                                grouped):
        plant(grouped, [(1, 2, 20, 30, HIDDEN_PERSON, "", "hand")])
        hide(grouped, HIDDEN_PERSON)
        for name in (PERSON, SECOND, HIDDEN_PERSON, AGENT, AI.lower(),
                     AI.upper(), AI.replace(" ", "  ", 1),
                     server.SPEAKER_SYSTEM_CODER):
            for group in (None, "dictated"):
                raw = raw_compare(coder_a=name, coder_b=name, ai_group=group)
                assert json.loads(raw) == {"error": SAME_TWICE}, name

    def test_9_the_refusal_as_before_where_the_coder_list_does_not_answer(
            self, grouped):
        hide(grouped, HIDDEN_PERSON)
        H.execute(str(grouped), "DROP TABLE coder_names")
        assert compare(coder_a=PERSON, coder_b=PERSON) == {
            "error": SAME_TWICE}
        # An AI coder name goes on to the coder list's refusal
        assert compare(coder_a=AI, coder_b=AI) == {
            "error": server.COMPARISON_VISIBILITY_UNREADABLE}

    def test_9_an_ai_coder_name_without_text_codings(self, grouped):
        answer = compare(coder_a=NO_CODINGS, coder_b=NO_CODINGS)
        assert answer["error"].startswith(
            f"coder_a '{NO_CODINGS}' has no text codings in this project.")

    def test_9_a_hidden_ai_coder_name_twice(self, grouped):
        hide(grouped, HIDDEN_AI)
        for group in (None, *GROUPS):
            raw = raw_compare(coder_a=HIDDEN_AI, coder_b=HIDDEN_AI,
                              ai_group=group)
            assert json.loads(raw) == {
                "error": server.HIDDEN_COMPARISON_REFUSAL}, group
            assert HIDDEN_AI not in raw
        # On request: its only coding is not marked, so the marked side
        # is empty, refused by name
        answer = compare(coder_a=HIDDEN_AI, coder_b=HIDDEN_AI,
                         allow_hidden_coder=True)
        assert answer == {"error": texts.COMPARE_SAME_NAME_EMPTY[
            "dictated"].format(name=HIDDEN_AI)}
        # and compared once one of its codings is marked
        plant(grouped, [(2, 1, 12, 20, HIDDEN_AI, MARK, "marked")])
        answer = compare(coder_a=HIDDEN_AI, coder_b=HIDDEN_AI,
                         allow_hidden_coder=True)
        coping = next(r for r in answer["per_code"] if r["code_id"] == 2)
        assert row_counts(coping) == (4, 8, 2, 1)
        assert answer["coder_visibility"]["hidden_coder_filter"] == \
            "bypassed"

    @pytest.mark.parametrize("how", ["unreadable", "list", "newer", "raises",
                                     "earlier file"])
    def test_9_where_the_ai_coder_names_are_not_all_known(
            self, grouped, monkeypatch, how):
        from test_v0155_dictated_mark import names_not_all_known
        before = compare(coder_a=AI, coder_b=AI)
        file_name, kind = names_not_all_known(grouped, how, monkeypatch)
        known = server._ai_names_for_comparison()[0]
        assert AI in known and EARLIER not in known
        # The built-in default, among the names still known, is compared
        # in its two kinds, with no note that no group was applied
        answer = compare(coder_a=AI, coder_b=AI)
        assert (answer["group_a"], answer["group_b"]) == BOTH_KINDS
        for key in ("per_code", "overall", "notes", "coder_roles",
                    "files_coded_by_one_coder_only", "unit_of_analysis"):
            assert answer[key] == before[key], key
        assert compare(coder_a=AI, coder_b=AI, ai_group="dictated") == {
            "error": texts.COMPARE_GROUP_SAME_NAME}
        # A person's name, and an earlier AI coder name the file no
        # longer shows: refused, naming the file and no coder
        refusal = texts.COMPARE_SAME_NAME_NOT_ALL_KNOWN.format(
            file=file_name, damage=texts.CODER_NAME_AI_FILE_DAMAGE[kind][0])
        for name in (PERSON, EARLIER):
            raw = raw_compare(coder_a=name, coder_b=name)
            assert json.loads(raw) == {"error": refusal}, name
            assert name not in raw

    def test_9_its_texts_speak_of_two_kinds_and_never_of_the_ais(self):
        for text in one_name_texts():
            assert "two coders" not in text, text
            assert "the AI's" not in text, text
            assert not re.search(r"\bdictated (coding|one|side|kind)", text)

    def test_9_the_description_and_the_help_offer_it(self):
        description = server.mcp._tool_manager._tools[
            "compare_coders"].description
        entry = description[description.index("    ai_group:"):
                            description.index("    code_ids:")]
        assert "one AI coder name as both coders" in " ".join(entry.split())
        # The entry ends within the 4,096 characters Claude Code keeps of
        # a description, which the whole passes since passages was added
        assert description.index(entry) + len(entry.rstrip()) <= 4096
        help_text = json.loads(server.explain_ai_coding_tools())[
            "comparing_coders"]
        assert "one AI coder name as both coders" in help_text


# The calls recorded at 6d823e76 for two different names, on the project
# the groups are read on (tests/fixtures/compare_coders_6d823e76.json):
# (how the project's AI coder names are made not all known, or None; the
# call's arguments). The default's call stands for "ai_assisted" given,
# which 6d823e76 answered alike
RECORDED_AT_6D823E76 = REPO / "tests" / "fixtures" / \
    "compare_coders_6d823e76.json"
PERSON_AI = {"coder_a": PERSON, "coder_b": AI}
TWO_AI = {"coder_a": EARLIER, "coder_b": AI}
RECORDED_TWO_NAMES = {
    "a person and the AI coder name": (None, PERSON_AI),
    "a person and the AI coder name, dictated": (
        None, dict(PERSON_AI, ai_group="dictated")),
    "a person and the AI coder name, all": (
        None, dict(PERSON_AI, ai_group="all")),
    "two AI coder names": (None, TWO_AI),
    "two AI coder names, dictated": (None, dict(TWO_AI, ai_group="dictated")),
    "two AI coder names, all": (None, dict(TWO_AI, ai_group="all")),
    "a person and the AI coder name, the file unreadable": (
        "unreadable", PERSON_AI),
    "two AI coder names, the file unreadable": ("unreadable", TWO_AI),
    "a person and the AI coder name, dictated, the file unreadable": (
        "unreadable", dict(PERSON_AI, ai_group="dictated")),
    "a person and the AI coder name, the list unreadable": (
        "list", PERSON_AI),
    "two AI coder names, the list unreadable": ("list", TWO_AI),
    "two AI coder names, dictated, the list unreadable": (
        "list", dict(TWO_AI, ai_group="dictated")),
}
# The two notes as 6d823e76 gave them, which change for two names: the
# note on files coded on one side only, where a side's group is not
# "all", and the note where an AI coder name's side is "all"
ONE_SIDE_FILES_AT_6D823E76 = (
    " file(s) in scope hold text codings by only one of the two coders "
    "(files_coded_by_one_coder_only). Every character there counts as 'not "
    "coded' for the other, who may never have coded the file: that is not "
    "a decision. Narrow file_ids to the files both coders worked on.")
AI_ALL_NOTE_AT_6D823E76 = (
    "Everything under an AI coder name is compared: the suggestions the "
    "person approved (and perhaps edited) and any codings marked as "
    "dictated. The assistant may have read each file with "
    "read_file_with_codings before suggesting, which gives it every visible "
    "coder's codings. The agreement is not between independent coders; do "
    "not report it as intercoder reliability.")


def with_the_two_notes_now(recorded):
    """A recorded answer with the two notes in their words now."""
    out = copy.deepcopy(recorded)
    if "notes" not in out:
        return out
    split = (out["group_a"], out["group_b"]) != ("all", "all")
    notes = []
    for note in out["notes"]:
        found = re.fullmatch(r"(\d+)" + re.escape(ONE_SIDE_FILES_AT_6D823E76),
                             note)
        if found and split:
            note = texts.COMPARE_ONE_SIDE_FILES_GROUPS.format(
                count=int(found.group(1)))
        elif note == AI_ALL_NOTE_AT_6D823E76:
            note = texts.COMPARE_AI_NOTE["all"]
        notes.append(note)
    out["notes"] = notes
    return out


class TestTwoNamesAsRecordedAt6d823e76:

    @pytest.mark.parametrize("name", list(RECORDED_TWO_NAMES))
    def test_9_equal_but_for_the_two_notes(self, grouped, monkeypatch, name):
        """Answers and statements for two different names are those of
        6d823e76, byte for byte, but for the two notes, by default and
        under each group, where the AI coder names are all known and
        where they are not."""
        from test_v0155_dictated_mark import names_not_all_known
        recorded = json.loads(RECORDED_AT_6D823E76.read_text(
            encoding="utf-8"))
        how, args = RECORDED_TWO_NAMES[name]
        if how is not None:
            names_not_all_known(grouped, how, monkeypatch)
        tries = [args]
        if how is None and "ai_group" not in args:
            tries.append(dict(args, ai_group="ai_assisted"))
        expected = with_the_two_notes_now(recorded["answers"][name])
        for now_args in tries:
            seen = []
            server.db.conn.set_trace_callback(seen.append)
            try:
                answer = compare(**now_args)
            finally:
                server.db.conn.set_trace_callback(None)
            assert answer == expected, now_args
            assert seen == recorded["statements"][name], now_args

    def test_9_the_note_on_everything_under_a_name_names_both_kinds(self):
        note = texts.COMPARE_AI_NOTE["all"]
        assert "marked as dictated" in note and "not marked" in note
        assert note.endswith(texts._COMPARE_NOT_INDEPENDENT)

    def test_9_the_two_notes_changed_where_recorded(self):
        """The record holds each of the two notes, so the test above
        compares them."""
        recorded = json.loads(RECORDED_AT_6D823E76.read_text(
            encoding="utf-8"))["answers"]
        changed = {name for name, answer in recorded.items()
                   if with_the_two_notes_now(answer) != answer}
        assert changed >= {"a person and the AI coder name",
                           "two AI coder names, dictated",
                           "a person and the AI coder name, all"}
        assert "two AI coder names, the list unreadable" in changed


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


# =============================================================================
# 12 TO 18. THE PASSAGES WHERE THE TWO SIDES DIFFER, A PAGE AT A TIME
# =============================================================================

# Codes whose names Python's lower-casing and SQLite's lower order
# differently ("éa" before "Ébène" in Python, after it in SQLite), and a
# code with no name, with codings of each, as in EVERY_CODING
NAMED_APART = {5: "Ébène", 6: "éa", 7: None}
APART_CODINGS = [
    (5, 1, 0, 10, PERSON, "", "hand"),
    (5, 1, 5, 20, AI, None, "unmarked"),
    (5, 1, 30, 40, AI, MARK, "marked"),
    (6, 1, 2, 8, PERSON, "", "hand"),
    (6, 2, 0, 5, AI, "", "unmarked"),
    (6, 2, 3, 9, AI, MARK, "marked"),
    (7, 1, 40, 50, PERSON, "", "hand"),
    (7, 1, 45, 55, AI, None, "unmarked"),
    (7, 2, 1, 4, AI, MARK, "marked"),
    (7, 1, 60, 65, EARLIER, "", "unmarked"),
]
GREEK = "αβγδεζηθικλμνξοπρστυφχψω"
# A page's own keys, and a passage's, which the figures never carry (the
# figures' a_only and b_only are counts of characters, a passage's runs)
PAGE_KEYS = {"passages", "position_start", "position_end", "text",
             "text_truncated", "text_full_length", "runs_truncated",
             "runs_full_count", "unusable_pdf", "position_safety_warning",
             "page", "request", "next_request"}


def named_apart(project):
    """The project the groups are read on, with NAMED_APART's codes."""
    groups(project)
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        conn.executemany(
            "INSERT INTO code_name (cid, name, memo, catid, owner, date, "
            "color) VALUES (?, ?, '', 1, 'TestCoder', '2026-12-25', "
            "'#00FF00')", sorted(NAMED_APART.items()))
        conn.commit()
    plant(project, APART_CODINGS)


def write(project, statements):
    """(statement, values) pairs run on data.qda, as another program
    writes it, the project then opened again."""
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        for statement, values in statements:
            conn.execute(statement, values)
        conn.commit()
    _reopen(str(project))


def source(fid, name, text, mediapath=None):
    return ("INSERT INTO source (id, name, fulltext, mediapath, memo, owner, "
            "date) VALUES (?, ?, ?, ?, 'a file memo', 'TestCoder', "
            "'2026-12-25')", (fid, name, text, mediapath))


def code(cid, name):
    return ("INSERT INTO code_name (cid, name, memo, catid, owner, date, "
            "color) VALUES (?, ?, 'a code memo', 1, 'TestCoder', "
            "'2026-12-25', '#00FF00')", (cid, name))


def coding(cid, fid, start, end, owner, text, memo=""):
    """A coding whose stored passage is the text over its positions."""
    return ("INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, "
            "date, memo, important) VALUES (?, ?, ?, ?, ?, ?, '2026-12-25', "
            "?, 0)", (cid, fid, text[max(0, start):end], start, end, owner,
                      memo))


def greek_name(number):
    """A name of 300 Greek letters, its first two telling it apart."""
    return (GREEK[number % 24] + GREEK[number // 24 % 24]) + "α" * 298


def walk(**args):
    """Every page of a walk, each asked for by the previous page's
    next_request, as an assistant asks for it; the raw answers too."""
    raws = [raw_compare(passages=True, **args)]
    pages = [json.loads(raws[0])]
    while "next_request" in pages[-1]:
        assert len(pages) < 1000
        request = pages[-1]["next_request"]
        assert request["tool"] == "compare_coders"
        raws.append(raw_compare(**request["arguments"]))
        pages.append(json.loads(raws[-1]))
    for page in pages:
        assert "error" not in page, page
    return pages, raws


def passages_of(pages):
    return [passage for page in pages for passage in page["passages"]]


def keys_in(value):
    """Every key of every mapping in a JSON value."""
    if isinstance(value, dict):
        return set(value).union(*(keys_in(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(keys_in(v) for v in value))
    return set()


def counted_by_character(side_a, side_b, figures, codings):
    """The passages a walk should give, in the per_code rows' order, each
    found one character at a time from the codings each side takes,
    clipped to the file's text."""
    expected = []
    for row in figures["per_code"]:
        for file_row in row["files"]:
            fid = file_row["file_id"]

            def clip(spans):
                return [(min(start, LENGTHS[fid]), min(end, LENGTHS[fid]))
                        for start, end in spans]
            found = _by_character(
                clip(taken(*side_a, row["code_id"], fid, codings)),
                clip(taken(*side_b, row["code_id"], fid, codings)))
            assert len(found) == file_row["differing_passages"]
            for start, end, a_only, b_only in found:
                expected.append({
                    "code_id": row["code_id"], "code_name": row["code_name"],
                    "file_id": fid, "file_name": file_row["file_name"],
                    "position_start": start, "position_end": end,
                    "a_only": a_only, "b_only": b_only,
                    "text": TEXTS[fid][start:end]})
    assert len(expected) == figures["overall"]["differing_passages"]
    return expected


# Each form Parts 1 and 2 built: (the call's arguments, side a and side b
# as (coder, group))
FORMS = {
    "a person and the AI coder name": (
        {"coder_a": PERSON, "coder_b": AI}, (PERSON, "all"),
        (AI, "ai_assisted")),
    "a person and the AI coder name, ai_assisted": (
        {"coder_a": PERSON, "coder_b": AI, "ai_group": "ai_assisted"},
        (PERSON, "all"), (AI, "ai_assisted")),
    "a person and the AI coder name, dictated": (
        {"coder_a": PERSON, "coder_b": AI, "ai_group": "dictated"},
        (PERSON, "all"), (AI, "dictated")),
    "a person and the AI coder name, all": (
        {"coder_a": PERSON, "coder_b": AI, "ai_group": "all"},
        (PERSON, "all"), (AI, "all")),
    "two AI coder names": (
        {"coder_a": EARLIER, "coder_b": AI}, (EARLIER, "ai_assisted"),
        (AI, "ai_assisted")),
    "one AI coder name as both coders": (
        {"coder_a": AI, "coder_b": AI}, (AI, "ai_assisted"),
        (AI, "dictated")),
}
# Where the AI coder names are not all known: no group, and one name on
# both sides still in its two kinds
NOT_ALL_KNOWN_FORMS = {
    "a person and the AI coder name": (
        {"coder_a": PERSON, "coder_b": AI}, (PERSON, "all"), (AI, "all")),
    "one AI coder name as both coders": (
        {"coder_a": AI, "coder_b": AI}, (AI, "ai_assisted"),
        (AI, "dictated")),
}


def assert_a_whole_walk(args, side_a, side_b):
    figures = compare(per_file=True, **args)
    expected = counted_by_character(side_a, side_b, figures,
                                    EVERY_CODING + APART_CODINGS)
    assert expected, args
    pages, raws = walk(limit=1, **args)
    assert passages_of(pages) == expected, args
    for page, raw in zip(pages, raws):
        assert len(page["passages"]) == 1
        assert page["differing_passages"] == len(expected)
        for key in ("group_a", "group_b", "notes", "coder_roles",
                    "files_coded_by_one_coder_only",
                    "files_coded_by_neither"):
            assert page[key] == figures[key], (args, key)
        assert page.get("codings_left_out") == figures.get(
            "codings_left_out"), args
        for words in (MARK, *MEMO_WORDS):
            assert words not in raw, (args, words)
    assert pages[-1]["page"]["has_more"] is False
    assert pages[-1]["page"]["returned_so_far"] == len(expected)


class TestThePassages:

    @pytest.mark.parametrize("form", list(FORMS))
    def test_12_a_walk_gives_every_passage_once_in_the_rows_order(
            self, project, form):
        named_apart(project)
        args, side_a, side_b = FORMS[form]
        order = [row["code_id"] for row in compare(**args)["per_code"]]
        # SQLite's order of the names, which Python's lower-casing does not
        # give, and the code with no name first
        assert order.index(5) < order.index(6) and order[0] == 7
        assert "éa" < "ébène"
        assert_a_whole_walk(args, side_a, side_b)

    @pytest.mark.parametrize("form", list(NOT_ALL_KNOWN_FORMS))
    def test_12_where_the_ai_coder_names_are_not_all_known(
            self, project, monkeypatch, form):
        from test_v0155_dictated_mark import names_not_all_known
        named_apart(project)
        names_not_all_known(project, "unreadable", monkeypatch)
        args, side_a, side_b = NOT_ALL_KNOWN_FORMS[form]
        assert_a_whole_walk(args, side_a, side_b)

    def test_13_no_name_enters_the_cursor(self, project):
        text = "Some words to code here, and some there, and more."
        write(project, [
            code(8, "α" * 300), source(3, "β" * 300, text),
            coding(8, 3, 0, 4, PERSON, text),
            coding(8, 3, 10, 14, PERSON, text),
            coding(8, 3, 20, 24, PERSON, text),
            coding(8, 3, 2, 12, SECOND, text)])
        pages, _ = walk(limit=1, coder_a=PERSON, coder_b=SECOND)
        cursors = [page["page"]["next_cursor"] for page in pages[:-1]]
        assert cursors and all(len(cursor) < 200 for cursor in cursors)
        assert pages[-1]["page"]["next_cursor"] is None
        found = passages_of(pages)
        assert len(found) == pages[0]["differing_passages"] == len(pages)
        assert {p["code_name"] for p in found} >= {"α" * 300}
        assert {p["file_name"] for p in found} >= {"β" * 300}


def cursor_after(pages_wanted, **args):
    """The cursor after the first `pages_wanted` pages of a walk with
    limit=1, and the passages they gave."""
    seen, cursor = [], None
    for _ in range(pages_wanted):
        page = compare(passages=True, limit=1, cursor=cursor, **args)
        seen += page["passages"]
        cursor = page["page"]["next_cursor"]
    return cursor, seen


def held_stamp(monkeypatch, stamp):
    """data.qda's stamp held at `stamp`, whatever is written."""
    monkeypatch.setattr(server, "_cursor_stamp", lambda: list(stamp))


class TestTheWalksCursor:

    INVALID = {"error": server.cursor_invalid_message("compare_coders")}

    @pytest.mark.parametrize("change", [
        {"ai_group": "dictated"}, {"ai_group": "all"}, {"code_ids": [1, 2]},
        {"file_ids": [1]}, {"case_ids": [1]}, {"include_subcodes": True},
        {"allow_hidden_coder": True}, {"limit": 2},
        {"coder_a": SECOND, "coder_b": AI}])
    def test_14_refused_with_another_argument(self, grouped, change):
        args = {"coder_a": PERSON, "coder_b": AI}
        cursor, _ = cursor_after(1, **args)
        answer = compare(passages=True, cursor=cursor,
                         **{"limit": 1, **args, **change})
        assert answer == self.INVALID, change

    def test_14_refused_when_the_names_become_not_all_known(self, grouped,
                                                             monkeypatch):
        from test_v0155_dictated_mark import names_not_all_known
        args = {"coder_a": PERSON, "coder_b": AI}
        cursor, _ = cursor_after(1, **args)
        names_not_all_known(grouped, "unreadable", monkeypatch)
        assert compare(passages=True, limit=1, cursor=cursor,
                       **args) == self.INVALID

    def test_14_refused_when_a_name_becomes_an_ai_coder_name(self,
                                                              grouped):
        args = {"coder_a": PERSON, "coder_b": AGENT}
        cursor, _ = cursor_after(1, **args)
        write_ai_coder_name(grouped, AGENT, note="test")
        assert compare(passages=True, limit=1, cursor=cursor,
                       **args) == self.INVALID

    def test_14_refused_from_another_tool_damaged_or_too_long(self, grouped):
        args = {"coder_a": PERSON, "coder_b": AI}
        other = jcall("get_coded_segments", code_id=1,
                      limit=1)["page"]["next_cursor"]
        assert other
        cursor, _ = cursor_after(1, **args)
        for given in (other, cursor[:-6] + "AAAAAA", "c1:not a cursor",
                      cursor + "x"):
            assert compare(passages=True, limit=1, cursor=given,
                           **args) == self.INVALID, given
        assert compare(passages=True, limit=1, cursor="c" * 2000,
                       **args) == {"error": server.CURSOR_TOO_LONG}

    @pytest.mark.parametrize("gone", ["code", "file"])
    def test_14_refused_when_its_code_or_file_is_deleted(self, grouped,
                                                          gone):
        # Every coding under the name, so that both sides keep codings
        # in the file left
        args = {"coder_a": PERSON, "coder_b": AI, "ai_group": "all"}
        cursor, seen = cursor_after(1, **args)
        last = seen[-1]
        write(grouped, [("DELETE FROM code_name WHERE cid = ?",
                         (last["code_id"],))] if gone == "code" else
              [("DELETE FROM source WHERE id = ?", (last["file_id"],))])
        assert compare(passages=True, limit=1, cursor=cursor,
                       **args) == self.INVALID

    def test_14_ai_group_given_as_the_default_it_had_is_one_walk(
            self, grouped, monkeypatch):
        held_stamp(monkeypatch, [1, 1])
        args = {"coder_a": PERSON, "coder_b": AI}
        pages, _ = walk(limit=1, **args)
        cursor = pages[0]["page"]["next_cursor"]
        page = compare(passages=True, limit=1, cursor=cursor,
                       ai_group="ai_assisted", **args)
        assert page["passages"] == pages[1]["passages"]
        assert "database_changed_since_cursor" not in page

    def walk_to_coping(self, monkeypatch):
        """The cursor after the first passage of Coping in interview.txt,
        the stamp held: Calm's one passage comes first, then Coping's in
        each file."""
        held_stamp(monkeypatch, [1, 1])
        args = {"coder_a": PERSON, "coder_b": AI}
        cursor, seen = cursor_after(2, **args)
        assert [(p["code_id"], p["file_id"]) for p in seen] == [(4, 1),
                                                               (2, 1)]
        return args, cursor

    def assert_noted(self, page):
        assert page["database_changed_since_cursor"] is True
        assert page["database_changed_note"] == server.DATABASE_CHANGED_NOTE

    def test_14_nothing_changed_no_note(self, grouped, monkeypatch):
        args, cursor = self.walk_to_coping(monkeypatch)
        page = compare(passages=True, limit=1, cursor=cursor, **args)
        assert (page["passages"][0]["code_id"],
                page["passages"][0]["file_id"]) == (2, 2)
        assert "database_changed_since_cursor" not in page

    def test_14_a_code_renamed_before_the_key_is_said(self, grouped,
                                                       monkeypatch):
        args, cursor = self.walk_to_coping(monkeypatch)
        write(grouped, [("UPDATE code_name SET name = 'A stress' "
                         "WHERE cid = 1", ())])
        self.assert_noted(compare(passages=True, limit=1, cursor=cursor,
                                  **args))

    def test_14_a_file_renamed_before_the_key_is_said(self, grouped,
                                                       monkeypatch):
        args, cursor = self.walk_to_coping(monkeypatch)
        write(grouped, [("UPDATE source SET name = 'a notes.txt' "
                         "WHERE id = 2", ())])
        self.assert_noted(compare(passages=True, limit=1, cursor=cursor,
                                  **args))

    def test_14_a_coding_added_before_the_key_is_said(self, grouped,
                                                       monkeypatch):
        args, cursor = self.walk_to_coping(monkeypatch)
        write(grouped, [coding(4, 2, 0, 5, PERSON, TEXTS[2])])
        self.assert_noted(compare(passages=True, limit=1, cursor=cursor,
                                  **args))

    def test_14_a_change_is_said_once(self, grouped, monkeypatch):
        """The page after one that said the project changed, nothing
        changed since, does not say it again, and its count follows the
        list as it now stands."""
        args, cursor = self.walk_to_coping(monkeypatch)
        write(grouped, [coding(4, 2, 0, 5, PERSON, TEXTS[2])])
        noted = compare(passages=True, limit=1, cursor=cursor, **args)
        self.assert_noted(noted)
        assert noted["page"]["has_more"] is True
        after = compare(passages=True, limit=1,
                        cursor=noted["page"]["next_cursor"], **args)
        assert "database_changed_since_cursor" not in after
        assert after["page"]["returned_so_far"] == 5

    def test_14_a_stamp_that_moved_is_said(self, grouped, monkeypatch):
        args, cursor = self.walk_to_coping(monkeypatch)
        held_stamp(monkeypatch, [2, 2])
        self.assert_noted(compare(passages=True, limit=1, cursor=cursor,
                                  **args))


class TestAPassagesText:

    def test_15_a_long_passage_is_cut_and_its_runs_locate_the_difference(
            self, project):
        five = "abcdefghij" * 600
        ten = "klmnopqrst" * 1200
        sixty = "uvwxyz" * 400
        far = "a short text"
        write(project, [
            source(3, "five.txt", five), source(4, "ten.txt", ten),
            source(5, "sixty.txt", sixty), source(6, "far.txt", far),
            coding(1, 3, 100, 5100, PERSON, five),
            coding(2, 4, 0, 10000, PERSON, ten),
            coding(2, 4, 0, 9990, AI, ten),
            coding(1, 5, 0, 1200, PERSON, sixty),
            *[coding(1, 5, 20 * k + 10, 20 * k + 20, AI, sixty)
              for k in range(60)],
            coding(1, 6, 5, 1_000_000_000, PERSON, far)])
        page = compare(coder_a=PERSON, coder_b=AI, passages=True,
                       file_ids=[3, 4, 5, 6])
        by_file = {p["file_id"]: p for p in page["passages"]}
        assert sorted(by_file) == [3, 4, 5, 6]
        cut = by_file[3]
        assert (cut["position_start"], cut["position_end"]) == (100, 5100)
        assert cut["text"] == five[100:1100]
        assert cut["text_truncated"] is True
        assert cut["text_full_length"] == 5000
        # The difference lies past the cut: the runs locate it
        past = by_file[4]
        assert past["a_only"] == [[9990, 10000]] and past["b_only"] == []
        assert past["text"] == ten[:1000]
        assert past["text_full_length"] == 10000
        runs = by_file[5]
        assert runs["a_only"] == [[20 * k, 20 * k + 10] for k in range(50)]
        assert runs["runs_truncated"] is True
        assert runs["runs_full_count"] == {"a_only": 60, "b_only": 0}
        assert runs["text"] == sixty[:1000]
        assert runs["text_full_length"] == 1200
        ends = by_file[6]
        assert (ends["position_start"], ends["position_end"]) == (5, len(far))
        assert ends["text"] == far[5:]
        assert "runs_truncated" not in ends

    def test_15_the_text_is_counted_as_positions_are(self, project):
        mixed = ("Καλημέρα 😀 cafe\u0301 ναι 👍🏽 τέλος, «λόγια» 🇬🇷 και "
                 "e\u0301\u0302 end")
        spans = [(0, 8), (mixed.index("😀"), mixed.index("ναι")),
                 (mixed.index("👍"), mixed.index(",")),
                 (mixed.index("🇬"), len(mixed))]
        write(project, [source(3, "mixed.txt", mixed),
                        *[coding(1, 3, start, end, PERSON, mixed)
                          for start, end in spans],
                        coding(1, 1, 0, 4, AI, TEXTS[1])])
        page = compare(coder_a=PERSON, coder_b=AI, passages=True,
                       file_ids=[3])
        segments = jcall("get_coded_segments", code_id=1, coder=PERSON,
                         file_ids=[3])["segments"]
        assert len(page["passages"]) == len(spans) == len(segments)
        for passage, segment, (start, end) in zip(page["passages"],
                                                  segments, spans):
            assert (passage["position_start"], passage["position_end"]) == (
                segment["position_start"], segment["position_end"]) == (
                start, end)
            assert passage["text"] == segment["text"] == mixed[start:end]

    def test_15_a_file_an_editor_counts_otherwise_is_warned_of(self,
                                                                project):
        words = "these words"
        files = {3: ("emoji.txt", "Hi 😀 there, we chose these words.", 1),
                 4: ("crlf.txt", "Line one\r\nLine two\r\nwe chose these "
                                 "words.", -2),
                 5: ("bom.txt", "\ufeffA mark first, we chose these words.",
                     -1)}
        statements = []
        for fid, (name, text, shift) in files.items():
            at = text.index(words)
            statements += [
                source(fid, name, text),
                # The hand coding where an editor that counts otherwise
                # stores it, and the approved suggestion over the same words
                coding(1, fid, at + shift, at + shift + len(words), PERSON,
                       text),
                coding(1, fid, at, at + len(words), AI, text)]
        write(project, statements)
        page = compare(coder_a=PERSON, coder_b=AI, passages=True,
                       file_ids=[3, 4])
        assert {p["file_id"] for p in page["passages"]} == {3, 4}
        assert page["position_safety_warning"] == \
            texts.COMPARE_POSITIONS_WARNING.format(
                files="'crlf.txt' and 'emoji.txt'")
        page = compare(coder_a=PERSON, coder_b=AI, passages=True,
                       file_ids=[3, 4, 5])
        assert page["position_safety_warning"] == \
            texts.COMPARE_POSITIONS_WARNING.format(
                files="'bom.txt', 'crlf.txt' and 'emoji.txt'")
        # One page of the walk names only the files its passages are in
        pages, _ = walk(limit=1, coder_a=PERSON, coder_b=AI,
                        file_ids=[1, 5])
        for page in pages:
            names = {p["file_name"] for p in page["passages"]}
            if names == {"bom.txt"}:
                assert page["position_safety_warning"] == \
                    texts.COMPARE_POSITIONS_WARNING.format(files="'bom.txt'")
            else:
                assert names == {"interview.txt"}
                assert "position_safety_warning" not in page
        figures = compare(coder_a=PERSON, coder_b=AI, file_ids=[3, 4, 5])
        assert not keys_in(figures) & PAGE_KEYS

    def test_15_a_pdfs_own_bytes_never_reach_a_page(self, project):
        stored = "%PDF-1.4\n%binary\n1 0 obj << /Type /Catalog >> endobj\n"
        write(project, [source(3, "paper.pdf", stored, "/docs/paper.pdf"),
                        coding(1, 3, 0, 8, PERSON, stored),
                        coding(1, 1, 0, 4, AI, TEXTS[1])])
        raw = raw_compare(coder_a=PERSON, coder_b=AI, passages=True,
                          file_ids=[3])
        page = json.loads(raw)
        [passage] = page["passages"]
        assert "text" not in passage
        assert passage["unusable_pdf"] == server.unusable_pdf_block(
            PDF_STORED_AS_TEXT)
        assert "%PDF" not in raw and "Catalog" not in raw

    def test_15_one_statement_reads_the_pages_texts_and_no_memo(
            self, grouped):
        seen = []
        server.db.conn.set_trace_callback(seen.append)
        try:
            raw = raw_compare(coder_a=PERSON, coder_b=AI, passages=True,
                              limit=1)
        finally:
            server.db.conn.set_trace_callback(None)
        page = json.loads(raw)
        reads = [s for s in seen if re.search(r"SELECT [^;]*\bfulltext\b",
                                              s)
                 and "LENGTH(fulltext)" not in s]
        assert len(reads) == 1, reads
        assert "memo" not in reads[0] and "owner" not in reads[0]
        listed = re.search(r"IN \(([\d, ]+)\)", reads[0]).group(1)
        assert {int(i) for i in listed.split(",")} == {
            p["file_id"] for p in page["passages"]}
        for words in ("Test memo", "key passage", *MEMO_WORDS):
            assert words not in raw

    def test_15_neither_the_figures_nor_a_page_gives_a_memo_or_a_path(
            self, project, monkeypatch):
        """PRIVACY.md, "Comparing coders": neither the figures nor a page
        gives a memo or a file path. Memos are planted on the project, a
        category, the codes, the files, a case and the codings (the mark
        among them), with a document whose stored path holds a
        participant's name, coded on both sides. The figures, with and
        without per_file and within the case, and every page of a walk
        are read in each form, and where the AI coder names are not all
        known; each page's cursor is read decoded, since its base64 would
        hide a path."""
        import base64
        from exegete.cursors import CURSOR_PREFIX
        from test_v0155_dictated_mark import names_not_all_known
        named_apart(project)
        text = "The deadlines frightened her, and she coped by running."
        stored_path = "/Users/researcher/Fieldwork 2026/Jane Doe 07.docx"
        write(project, [
            ("UPDATE code_cat SET memo = 'a category memo' WHERE catid = 1",
             ()),
            source(3, "P07.txt", text, stored_path), code(8, "Fear"),
            coding(8, 3, 0, 20, PERSON, text, "the researcher's own memo"),
            coding(8, 3, 10, 40, AI, text, "an approved suggestion's memo"),
            coding(8, 3, 30, 50, AI, text, MARK + "\nwhat she dictated")])
        folder = str(project.parent)
        withheld = ("Test project", "a category memo", "Stress code",
                    "Coping code", "a code memo", "Test memo", "a file memo",
                    "First case", "key passage", "the researcher's own memo",
                    "an approved suggestion's memo", "what she dictated",
                    MARK, *MEMO_WORDS, stored_path, "Jane Doe",
                    "Fieldwork 2026", folder, json.dumps(folder)[1:-1])

        def answers(forms):
            raws = []
            for args, _, _ in forms.values():
                raws += [raw_compare(**args),
                         raw_compare(per_file=True, **args),
                         raw_compare(per_file=True, case_ids=[1], **args)]
                raws += walk(limit=3, **args)[1]
            return raws

        def decoded(raw):
            token = (json.loads(raw).get("page") or {}).get("next_cursor")
            if not token:
                return ""
            body = token[len(CURSOR_PREFIX):]
            return base64.urlsafe_b64decode(
                body + "=" * (-len(body) % 4)).decode("utf-8")

        raws = answers(FORMS)
        names_not_all_known(project, "unreadable", monkeypatch)
        raws += answers(NOT_ALL_KNOWN_FORMS)
        # The pages gave the new document's passages, and its name
        assert any(text[:20] in raw for raw in raws)
        assert any("P07.txt" in raw for raw in raws)
        assert any(decoded(raw) for raw in raws)
        for raw in raws:
            assert "error" not in json.loads(raw), raw
            for words in withheld:
                assert words not in raw + decoded(raw), words

    def test_15_each_page_stays_within_the_bound(self, project):
        """With every id list at its cap, 50 files coded on one side only
        and passages of 1,000 emoji with 50 runs a side."""
        emoji = "😀" * 1000
        statements = [code(cid, f"Code {cid:03d}") for cid in range(3, 201)]
        statements += [source(fid, f"file {fid:03d}.txt",
                              emoji if fid <= 6 else "Some words.")
                       for fid in range(3, 501)]
        statements += [("INSERT INTO cases (caseid, name, memo, owner, date) "
                        "VALUES (?, ?, '', 'TestCoder', '2026-12-25')",
                        (caseid, f"Case {caseid:03d}"))
                       for caseid in range(2, 201)]
        statements += [("INSERT INTO case_text (caseid, fid, pos0, pos1, "
                        "memo, owner, date) VALUES (1, ?, 0, 1, '', "
                        "'TestCoder', '2026-12-25')", (fid,))
                       for fid in range(2, 501)]
        for fid in range(3, 7):
            for k in range(50):
                statements += [
                    coding(1, fid, 20 * k, 20 * k + 10, PERSON, emoji),
                    coding(1, fid, 20 * k + 10, 20 * k + 20, SECOND, emoji)]
        statements += [coding(2, fid, 0, 4, PERSON, "Some words.")
                       for fid in range(7, 57)]
        write(project, statements)
        args = {"coder_a": PERSON, "coder_b": SECOND,
                "code_ids": list(range(1, 201)),
                "file_ids": list(range(1, 501)),
                "case_ids": list(range(1, 201))}
        figures = compare(**args)
        assert figures["files_coded_by_one_coder_only_count"] > 50
        pages, raws = walk(limit=200, **args)
        assert len(pages) > 1
        for raw in raws:
            assert parts.host_bytes(raw) <= parts.BOUND
        found = passages_of(pages)
        assert len(found) == figures["overall"]["differing_passages"]
        emoji_passages = [p for p in found if 3 <= p["file_id"] <= 6]
        assert len(emoji_passages) == 4
        for passage in emoji_passages:
            assert passage["text"] == emoji
            assert len(passage["a_only"]) == len(passage["b_only"]) == 50

    def test_15_with_names_past_the_bound_each_page_gives_one(self,
                                                              project):
        statements = [source(fid, greek_name(fid), "Some words.")
                      for fid in range(3, 53)]
        statements += [coding(1, fid, 0, 4, PERSON, "Some words.")
                       for fid in range(3, 53)]
        statements.append(coding(1, 1, 0, 4, SECOND, TEXTS[1]))
        write(project, statements)
        pages, raws = walk(limit=200, coder_a=PERSON, coder_b=SECOND)
        assert len(pages[0]["files_coded_by_one_coder_only"]) == 50
        assert parts.host_bytes(raws[0]) > parts.BOUND
        assert all(len(page["passages"]) == 1 for page in pages)
        assert len(pages) == pages[0]["differing_passages"]
        assert pages[-1]["page"]["has_more"] is False


class TestAHiddenCodersPassages:

    def test_16_given_only_on_request_and_said(self, project):
        hidden_override(project)
        plant(project, [(1, 2, 0, 10, HIDDEN, "", "hand"),
                        (2, 2, 20, 30, HIDDEN, "", "hand")])
        args = {"coder_a": PERSON, "coder_b": HIDDEN}
        figures = compare(allow_hidden_coder=True, **args)
        assert figures["coder_visibility"]["hidden_coder_filter"] == \
            "bypassed"
        pages, raws = walk(limit=1, allow_hidden_coder=True, **args)
        assert len(pages) == figures["overall"]["differing_passages"] > 1
        for page, raw in zip(pages, raws):
            assert page["coder_visibility"] == figures["coder_visibility"]
            assert "hidden memo" not in raw
        # Without it, the hidden coder's refusal comes before any page
        cursor = pages[0]["page"]["next_cursor"]
        for given in ({}, {"limit": 1, "cursor": cursor}):
            raw = raw_compare(passages=True, **args, **given)
            assert json.loads(raw) == {
                "error": server.HIDDEN_COMPARISON_REFUSAL}, given
            assert TEXTS[2][:10] not in raw


class TestAPagesOwnRefusals:

    @pytest.mark.parametrize("given, refusal", [
        ({"passages": True, "limit": 0}, texts.COMPARE_LIMIT),
        ({"passages": True, "limit": 201}, texts.COMPARE_LIMIT),
        ({"passages": True, "limit": -5}, texts.COMPARE_LIMIT),
        ({"passages": True, "limit": True}, texts.COMPARE_LIMIT),
        ({"passages": True, "limit": "5"}, texts.COMPARE_LIMIT),
        ({"passages": True, "limit": 5.0}, texts.COMPARE_LIMIT),
        ({"cursor": "c1:abc"}, texts.COMPARE_PAGE_ONLY),
        ({"limit": 5}, texts.COMPARE_PAGE_ONLY),
        ({"passages": False, "limit": 5, "cursor": "c1:abc"},
         texts.COMPARE_PAGE_ONLY),
        ({"passages": True, "per_file": True}, texts.COMPARE_PER_FILE_PAGE),
        ({"passages": True, "per_file": True, "limit": 0},
         texts.COMPARE_PER_FILE_PAGE),
    ])
    def test_17_refused_before_any_statement(self, grouped, monkeypatch,
                                             given, refusal):
        def no_read(*args, **kwargs):
            raise AssertionError("read")
        monkeypatch.setattr(server, "get_db", no_read)
        monkeypatch.setattr(server, "read_sidecar", no_read)
        monkeypatch.setattr(server, "_cursor_stamp", no_read)
        for coders in ({}, {"coder_a": PERSON, "coder_b": AI}):
            answer = json.loads(server.compare_coders(**coders, **given))
            assert answer == {"error": refusal}, (coders, given)

    @pytest.mark.parametrize("limit", [0, 201])
    def test_17_through_the_call_path_too(self, grouped, limit):
        assert compare(coder_a=PERSON, coder_b=AI, passages=True,
                       limit=limit) == {"error": texts.COMPARE_LIMIT}
        # true where a number goes meets the call path's own refusal
        answer = compare(coder_a=PERSON, coder_b=AI, passages=True,
                         limit=True)
        assert answer["given_true_or_false"] == ["limit"]


class TestTheFiguresAsBefore:

    @pytest.mark.parametrize("name", list(RECORDED))
    def test_18_without_passages_the_figures_as_recorded(self, project,
                                                          caplog, name):
        recorded = json.loads(RECORDED_FILE.read_text(encoding="utf-8"))
        builder, args = RECORDED[name]
        BUILDERS[builder](project)
        if AI in args.values() or builder == "groups":
            args = dict(args, ai_group="all")
        caplog.set_level("INFO")
        assert statements_run(project, passages=False,
                              **args) == recorded["statements"][name]
        left_out = compare(**args)
        assert compare(passages=False, **args) == left_out
        assert not keys_in(left_out) & PAGE_KEYS
        logged = [r.getMessage() for r in caplog.records
                  if r.getMessage().startswith("compare_coders")]
        assert set(logged) == {
            f"compare_coders over {left_out['scope']['codes']} code(s) and "
            f"{left_out['scope']['files']} file(s)"}

    @pytest.mark.parametrize("name", list(RECORDED_TWO_NAMES))
    def test_18_without_passages_as_recorded_at_6d823e76(
            self, grouped, monkeypatch, name):
        from test_v0155_dictated_mark import names_not_all_known
        recorded = json.loads(RECORDED_AT_6D823E76.read_text(
            encoding="utf-8"))
        how, args = RECORDED_TWO_NAMES[name]
        if how is not None:
            names_not_all_known(grouped, how, monkeypatch)
        seen = []
        server.db.conn.set_trace_callback(seen.append)
        try:
            answer = compare(passages=False, **args)
        finally:
            server.db.conn.set_trace_callback(None)
        assert answer == with_the_two_notes_now(recorded["answers"][name])
        assert seen == recorded["statements"][name]
        assert not keys_in(answer) & PAGE_KEYS

    def test_18_a_page_logs_its_count_and_no_name(self, grouped, caplog):
        caplog.set_level("INFO")
        pages, _ = walk(limit=3, coder_a=PERSON, coder_b=AI)
        logged = [r.getMessage() for r in caplog.records
                  if r.getMessage().startswith("compare_coders")]
        assert logged == [
            f"compare_coders over 4 code(s) and 2 file(s), "
            f"{len(page['passages'])} passage(s) on the page"
            for page in pages]
        for words in (PERSON, AI, *FILE_NAMES.values(), *CODES.values(),
                      "Stress", "Coping", TEXTS[1][:12], *MEMO_WORDS):
            assert not any(words in line for line in logged)


# =============================================================================
# 19. THE BRIEF ON COMPARING CODINGS
# =============================================================================

# Principle 8's three sentences, the owner's words, word for word
# (brief-draft-4.md), and section 9's bullet on compare_coders, the
# readers' words of 24 December
OWNERS_SENTENCES = (
    "You may be one of the two coders in an agreement figure, as a "
    "convergence check. This convergence check is going to be very "
    "important anyway. Even if the researcher is partly overseeing your "
    "codings any comparison between the researcher's own coding and "
    "AI-assisted coding is bound to be useful.")
COMPARING_BULLET = (
    "- Comparing the researcher's hand codings, the suggestions they "
    "approved and the codings marked as dictated: compare_coders says "
    "which are compared unless the researcher asks otherwise, what such a "
    "comparison shows, and why it is not between independent coders.")


def brief_between(start, end):
    """The full brief from `start` to `end`, each found once."""
    brief = server.BRIEF_FULL
    assert brief.count(start) == 1 and brief.count(end) == 1, (start, end)
    return brief[brief.index(start):brief.index(end)]


class TestTheBriefOnComparingCodings:

    def test_19_principle_8_gives_the_owners_sentences_after_shows_less(
            self):
        principle = " ".join(brief_between(
            "**8. Checks beyond you.**", "**9. ").split())
        assert ("your agreement after seeing theirs shows less. "
                + OWNERS_SENTENCES + " Once a meaning is settled between "
                "you") in principle
        assert " ".join(server.BRIEF_FULL.split()).count(
            OWNERS_SENTENCES) == 1

    def test_19_section_9_ends_with_the_bullet_on_comparing_codings(self):
        section = brief_between(
            "## 9. Rules the tools give where they apply", "## 10. ")
        bullets = []
        for line in section.strip().splitlines():
            if line.startswith("- "):
                bullets.append(line)
            elif bullets and line.startswith("  "):
                bullets[-1] += " " + line.strip()
        assert bullets[-1] == COMPARING_BULLET
        assert " ".join(server.BRIEF_FULL.split()).count(
            COMPARING_BULLET) == 1
        assert "A person's coding against the AI's" not in \
            server.BRIEF_FULL
