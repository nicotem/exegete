# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: a coding the researcher dictates is recorded as dictated, and
the memo of its coding begins with the line "Dictated code" (parts 1, 2,
3 and 5 of qc40-ai-study/v015/DESIGN_0155_dictated-mark.md).

The owner's choices of 24 December 2026: the mark is the first line of
the coding's memo, exactly the two words "Dictated code"; a suggestion
changed at review stays a suggestion; a coding recorded as dictated
keeps the AI coder name. record_suggestions takes `dictated`, true or
false, absent meaning false; it refuses a reason with a line read as the
line (in any letter case or spacing, alone or followed by a character
that is neither a letter nor a digit), and an item recorded as dictated
beside a twin that is not one, or is rejected. The approval's mark
covers the flag; apply_codings writes the line first; the review, the
apply's answer, the batch's journal entry and a session's REFI-QDA
export say so. A session whose instruction is "Codings the researcher
dictates" records only items recorded as dictated (part 2), and set_memo
keeps the line at the head of a marked coding's memo and adds it to no
other coding (part 3). The counts give the AI-assisted share (part 5):
get_coding_frequencies and the three case tools split each count, over
the rows it counts, into the codings under this project's AI coder names
not marked as dictated and those marked as dictated, which count on the
researcher's side (the owner's answer of 15 December).

What this file pins, after the design's tests 1 to 17:

1. The memo of an item recorded as dictated: the line, a blank line,
   then the memo as merged, with the labels on and off.
2. An item not recorded as dictated: its memo, its session file and its
   approval's mark as the merged code made them.
3. `dictated` as anything but true or false refused, the call's other
   items recorded.
4. A reason with a line read as the line refused at the record, and at
   the apply when planted in a session file; the apply's refusals of a
   reason holding '#####' or not text end as that one does.
5. Twins: refused beside one not recorded as dictated, or rejected, the
   refusal naming it; counted when resent; `replace` keeps a pending
   item recorded as dictated.
6. The flag changed in a session file: the approval no longer counts.
7. A file without the key; the flag read from true alone; edits and
   decisions keep the flag.
8. `is_dictated` and `dictated_sql` agree; `has_dictated_mark` is true
   of every text `is_dictated` reads as marked, and of a line read as the
   line, which never marks.
9. The review's line, for an item recorded as dictated only: what its
   apply will write while it is pending or approved, and how it was
   recorded alone once it is applied, rejected or removed.
10. An identical coding already in the project: left as it is, and said
    to be marked as dictated only when it is.
11. The apply's lines, its closing sentences and the journal entry, with
    the labels on and off, with and without codings recorded as
    dictated: without them, as merged, byte for byte.
12. A project export's Description begins with the line; a session
    export puts it after the status.
13. A session whose instruction is the phrase, however written within
    its reading: only items recorded as dictated are recorded; any other
    instruction, or one that is not text, takes both.
14. set_memo on a coding marked as dictated keeps the line, and on any
    other adds none and moves none first; a refusal writes nothing and
    begins no backup, and a memo marked meanwhile is refused under the
    lock, the backup's folder removed.
15. get_coding_frequencies' share over codings under the project's AI
    coder names now and before, other names, the memos at the line's
    edges, a deleted source, a hidden AI coder name and a coder filter;
    ai_coder_names without a name hiding shaped the count (a blank coder
    argument read as none), and none where who is hidden cannot be
    determined; no share, and the note naming the file, when the names
    are not all known.
16. The three case tools, as arrays and as objects, with codings inside
    two overlapping spans of one case: each part counts a coding once,
    classed as get_coding_frequencies classes it.
17. The two CSV exports and get_project_summary, byte for byte as
    without the share; and the changelog names the answers that list
    ai_coder_names.

The tests pin facts and refusals; the served sentences are read from
texts.py, except the apply's sentences for a batch without codings
recorded as dictated, which are pinned as merged. Calls go through
FastMCP's own call path, on the conftest's fixture project (file 1:
"This is interview text. I feel stressed about deadlines. I cope by
exercising."; codes 1 Stress and 2 Coping), with the labels on unless a
test says otherwise; test 8 reads its SQL on a project in QualCoder
4.0's format, and tests 15 to 17 hide a coder as QualCoder 4.0 does.
"""

import asyncio
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

import exegete.database as database
import exegete.server as server
from exegete import new_project, preview_tokens, private_files, sessions
from exegete.database import (DICTATED_MARKS, DICTATED_MEMO_ADD,
                              DICTATED_MEMO_KEEP, QualcoderDatabase,
                              dictated_mark_lines, dictated_sql,
                              has_dictated_mark, is_dictated)
from exegete.project_settings import (OLD_SIDECAR_NAME, SIDECAR_NAME,
                                      write_ai_coder_name)
from exegete.refi_export import NAMESPACE
from exegete.texts import (AI_SHARE_NOT_GIVEN, AI_SHARE_NOTE,
                           APPLY_JOURNAL_LINES, CODER_NAME_AI_FILE_DAMAGE,
                           DICTATED_DUPLICATE,
                           DICTATED_FOUND_MARKED, DICTATED_FOUND_UNMARKED,
                           DICTATED_MARK_AT_APPLY, DICTATED_MARK_IN_REASON,
                           DICTATED_MEMOS_BEGIN, DICTATED_MEMOS_LABELS_OFF,
                           DICTATED_MEMOS_LABELS_ON, DICTATED_NOT_BOOLEAN,
                           DICTATED_REVIEW_LINE, DICTATED_REVIEW_RECORDED,
                           DICTATED_WRITTEN_LINE, DICTATION_INSTRUCTION,
                           DICTATION_SESSION_ONLY,
                           SET_MEMO_DICTATED_PARAGRAPH)

from test_qc40_visibility import (_VIEW_DDL, _VISIBILITY_COLUMN_DDL,
                                  _has_visibility_column, _reopen)
from test_v014_coding_loop import (COPE, EXPLICIT, STRESSED,
                                   approve_and_apply, call, item, jcall,
                                   new_session, record, rows, session_file)
from test_v0155_labels_switch import in_its_file, labels, written_memos
from test_v0155_reading_required import (AI_CODER, OPENING, apply, as_json,
                                         backups, codings, decide,
                                         refused_for)
from tests.conftest import seal_session_file

MARK = DICTATED_MARKS[0]
FIELD = sessions.DICTATED_FIELD
MARK_IN_REASON = DICTATED_MARK_IN_REASON.format(mark=MARK)
LINES = APPLY_JOURNAL_LINES
# The apply's closing sentence for a batch without codings recorded as
# dictated, as merged at 01840569, with the labels on and off; since the
# words on the AI coder name (v0.15.5), the codings carry the coder name,
# where they were "attributed to" it
MERGED_CLOSING = {
    True: "All codings carry the coder name '{owner}'. Each memo gives the "
          "reading first (explicit or interpretive), then the reason.",
    False: "All codings carry the coder name '{owner}'. The project's "
           "reading labels are off, so each memo holds the reason alone."}


@pytest.fixture
def project(setup_server, qualcoder_db_path):
    """The fixture project, selected, its AI coder name set."""
    return Path(qualcoder_db_path)


def dictated(text=STRESSED, code="Stress", **extra):
    """An item recorded as dictated, unless `dictated` is given."""
    extra.setdefault("dictated", True)
    return item(text, code, **extra)


def guids_of(answer):
    return [r["guid"] for r in answer["recorded"]]


def refusals(answer):
    """Each refusal's reason by the item's index."""
    return {r["index"]: r["reason"] for r in answer["rejected"]}


def loaded(sid):
    return server.session_manager.load_session(sid)


def merged_mark(sid, project, entry):
    """An approval's mark as the merged code made it (01840569), from the
    item as its session file holds it."""
    marked = {
        "project_id": private_files.read_project_id(project),
        "session_id": sid, "guid": entry["guid"],
        "file_id": entry["file_id"], "code_id": entry["code_id"],
        "code_name": entry["code_name"],
        "start_pos": entry["start_pos"], "end_pos": entry["end_pos"],
        "segment_text": entry["segment_text"],
        "reasoning": entry["reasoning"], "reading": entry["reading"],
        "decision": "approved"}
    if entry.get(sessions.APPROVED_WHILE_LABELS_OFF_FIELD):
        marked[sessions.APPROVED_WHILE_LABELS_OFF_FIELD] = True
    return sessions._keyed_digest(preview_tokens.load_secret(),
                                  sessions._SUGGESTION_MARK_LABEL, marked)


def changed_in_its_file(sid, guid, change, *, approvals_marked_again):
    """One item changed in the session's file and the file sealed again
    with this installation's key, as only a hand with that key could:
    with each approval marked again, so that it counts as given here, or
    with the seal alone, so that each mark stays as it was."""
    path = Path(session_file(sid))
    data = json.loads(path.read_text(encoding="utf-8"))
    [entry] = [s for s in data["suggestions"] if s["guid"] == guid]
    change(entry)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    if approvals_marked_again:
        seal_session_file(path)
    else:
        data[sessions.SEAL_FIELD] = sessions.seal_of(
            preview_tokens.load_secret(),
            private_files.read_project_id(path.parent.parent), data)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    assert loaded(sid).came_with_project is False


def failing(session):
    raise sessions.SessionFileError(
        "unwritable", "Exegete could not write in the project's Exegete "
                      "coding sessions folder (Injected failure).")


def applied_ctids(sid):
    """The coding each applied item wrote, by its guid."""
    return {s.guid: s.applied_ctid for s in loaded(sid).suggestions
            if s.status == "applied"}


def memos_by_ctid(project):
    return {r["ctid"]: r["memo"] for r in rows(
        project, "SELECT ctid, memo FROM code_text WHERE owner = ?",
        (AI_CODER,))}


def batch_entries():
    """The journal entries apply_codings added, oldest first."""
    return sorted((e for e in json.loads(server.get_journal_entries())
                   if e["name"].startswith("Approved codings ")),
                  key=lambda entry: entry["id"])


def descriptions_of(qdpx):
    """Each text selection's Description in a REFI-QDA export."""
    with zipfile.ZipFile(qdpx) as z:
        root = ET.fromstring(z.read("project.qde"))
    found = []
    for selection in root.iter(f"{{{NAMESPACE}}}PlainTextSelection"):
        description = selection.find(f"{{{NAMESPACE}}}Description")
        if description is not None:
            found.append(description.text)
    return found


# =============================================================================
# 1 and 2. THE MEMO
# =============================================================================

class TestTheMemo:

    def test_1_an_item_recorded_as_dictated_has_the_line_first(
            self, project):
        sid = new_session()
        [guid] = guids_of(record(sid, dictated()))
        assert "Codings applied" in approve_and_apply(sid, [guid])
        assert list(written_memos(project).values()) == [
            MARK + "\n\n" + EXPLICIT + "\n\nreason for Stress"]

    def test_1_with_the_labels_off_the_line_then_the_reason_as_given(
            self, project):
        assert labels(False)["reading_labels"] == "off"
        sid = new_session()
        [guid] = guids_of(record(sid, dictated(reading=None,
                                               reasoning=" she said so ")))
        assert "Codings applied" in approve_and_apply(sid, [guid])
        assert list(written_memos(project).values()) == [
            MARK + "\n\n she said so "]

    @pytest.mark.parametrize("use", [True, False],
                             ids=["labels-on", "labels-off"])
    def test_2_an_item_not_recorded_as_dictated_is_as_merged(self, project,
                                                             use):
        if not use:
            assert labels(False)["reading_labels"] == "off"
        sid = new_session()
        [guid] = guids_of(record(sid, item(reading="explicit" if use
                                           else None)))
        decide(sid, approve=[guid])
        entry = in_its_file(sid, guid)
        assert FIELD not in entry
        assert entry[sessions.APPROVAL_MARK_FIELD] == merged_mark(
            sid, project, entry)
        assert "Codings applied" in apply(sid)
        assert FIELD not in in_its_file(sid, guid)
        assert list(written_memos(project).values()) == [
            EXPLICIT + "\n\nreason for Stress" if use
            else "reason for Stress"]


# =============================================================================
# 3 to 5. THE RECORD
# =============================================================================

class TestTheRecord:

    def test_3_dictated_is_true_or_false_and_nothing_else(self,
                                                          setup_server):
        sid = new_session()
        out = record(sid,
                     item(dictated="true"),                   # 0
                     item(dictated=1),                        # 1
                     item(dictated=None),                     # 2
                     item(dictated=[]),                       # 3
                     item(dictated=0),                        # 4
                     item(),                                  # 5
                     item(COPE, "Coping", dictated=False),    # 6
                     dictated(OPENING, "Stress"))             # 7
        assert refusals(out) == {i: DICTATED_NOT_BOOLEAN for i in range(5)}
        assert [r.get("dictated") for r in out["recorded"]] == [
            None, None, True]
        kept = {s.guid: s.dictated for s in loaded(sid).suggestions}
        assert [kept[g] for g in guids_of(out)] == [False, False, True]
        assert [in_its_file(sid, g).get(FIELD) for g in guids_of(out)] == [
            None, None, True]

    def test_4_a_reason_holding_a_line_read_as_the_line_is_refused(
            self, setup_server):
        """The line alone on one of the reason's lines, and, from decision
        1 of the design's "After Part 1", a line a person reads as it:
        followed by a character that is neither a letter nor a digit, its
        words apart by more white space or a no-break space, or beside a
        character that shows nothing."""
        sid = new_session()
        held = [MARK,
                MARK + "\nshe said so",
                "she said so\n\n" + MARK,
                "she said so\ndictated CODE\nand more",
                "  " + MARK + " \t\nshe said so",
                "she said so\r\n" + MARK,
                MARK + "\rshe said so",
                "she said\r" + MARK,
                # decision 1
                MARK + ".",
                "Dictated code: she said so",
                "she said so\nDictated code (her words)",
                "Dictated  code",
                "Dictated\u00a0code",
                "\u00a0dictated \u2003 CODE\u00a0!",
                "\ufeff" + MARK + "\nshe said so",
                "Dictated\u200b code\u2060",
                "Dictated code\u200d.",
                MARK + " - she said so"]
        out = record(sid, *[item(reasoning=r) for r in held],
                     dictated(reasoning=MARK + "\nshe said so"),
                     dictated(COPE, "Coping", reasoning=MARK + "."))
        assert refusals(out) == {i: MARK_IN_REASON
                                 for i in range(len(held) + 2)}
        assert out["recorded_count"] == 0
        passed = record(sid, item(reasoning="a dictated code, as she said"),
                        item(COPE, "Coping", reasoning="Dictated codes"),
                        dictated(OPENING, "Stress",
                                 reasoning="Dictated code names differ"),
                        dictated(COPE, "Stress",
                                 reasoning="Dictated\u200bcode, she said"))
        assert passed["rejected"] == [] and passed["recorded_count"] == 4

    @pytest.mark.parametrize("planted", [
        MARK + "\nreason for Stress", "reason for Stress\nDictated code."],
        ids=["the-line", "a-line-read-as-it"])
    @pytest.mark.parametrize("flag", [False, True],
                             ids=["not-recorded-as-dictated",
                                  "recorded-as-dictated"])
    def test_4_planted_in_a_session_file_it_is_refused_at_apply(
            self, project, flag, planted):
        sid = new_session()
        [guid] = guids_of(record(sid, item(dictated=flag)))
        decide(sid, approve=[guid])

        def plant(entry):
            entry["reasoning"] = planted
        changed_in_its_file(sid, guid, plant, approvals_marked_again=True)
        session = loaded(sid)
        assert session.shown_status(
            session.get_suggestion_by_guid(guid)) == "approved"
        before, kept = codings(project), backups(project)
        [reason] = refused_for(apply(sid), guid)
        assert reason == MARK_IN_REASON + DICTATED_MARK_AT_APPLY
        assert reason.endswith("record it again in a new coding session.")
        assert codings(project) == before and backups(project) == kept

    @pytest.mark.parametrize("planted", ["reason #####her note", 7],
                             ids=["the-private-note-marker", "not-text"])
    def test_4_the_older_refusals_at_apply_give_the_same_way_on(
            self, project, planted):
        """A reason holding the private-note marker, or one that is not
        text, planted in a session file: refused at apply, ending as the
        refusal of a reason that holds the line does, with a new coding
        session."""
        sid = new_session()
        [guid] = guids_of(record(sid, item()))
        decide(sid, approve=[guid])

        def plant(entry):
            entry["reasoning"] = planted
        changed_in_its_file(sid, guid, plant, approvals_marked_again=True)
        before, kept = codings(project), backups(project)
        [reason] = refused_for(apply(sid), guid)
        assert reason.endswith(DICTATED_MARK_AT_APPLY)
        assert "her note" not in reason
        assert codings(project) == before and backups(project) == kept

    def test_5_beside_a_twin_not_recorded_as_dictated_or_rejected_it_is_refused(
            self, project):
        sid = new_session()
        [applied] = guids_of(record(sid, item(STRESSED, "Coping")))
        approve_and_apply(sid, [applied])
        pending, approved, rejected, rejected_dictated = guids_of(record(
            sid, item(), item(COPE, "Coping"), item(OPENING, "Stress"),
            dictated(COPE, "Stress")))
        decide(sid, approve=[approved], reject=[rejected, rejected_dictated])
        statuses = {s.guid: s.status for s in loaded(sid).suggestions}
        out = record(sid, dictated(), dictated(COPE, "Coping"),
                     dictated(OPENING, "Stress"),
                     dictated(STRESSED, "Coping"), dictated(COPE, "Stress"))
        assert refusals(out) == {i: DICTATED_DUPLICATE for i in range(5)}
        # each refusal names its twin, for the researcher to be shown it
        assert {r["index"]: r["suggestion_guids"] for r in out["rejected"]} == {
            0: [pending], 1: [approved], 2: [rejected], 3: [applied],
            4: [rejected_dictated]}
        assert out["recorded_count"] == 0 and out["skipped_duplicates"] == 0
        assert {s.guid: s.status for s in loaded(sid).suggestions} == statuses

    def test_5_a_resent_item_is_counted_not_refused(self, project):
        sid = new_session()
        [guid] = guids_of(record(sid, dictated()))
        for step in ("pending", "approved", "applied"):
            if step == "approved":
                decide(sid, approve=[guid])
            elif step == "applied":
                assert "Codings applied" in apply(sid)
            again = record(sid, dictated())
            assert again["rejected"] == [], step
            assert again["skipped_duplicates"] == 1, step
        twice = record(sid, dictated(COPE, "Coping"),
                       dictated(COPE, "Coping"))
        assert twice["rejected"] == []
        assert twice["recorded_count"] == 1
        assert twice["skipped_duplicates"] == 1
        # the whole call sent again after a partial refusal
        whole = [dictated(OPENING, "Stress"), dictated(OPENING, "Coping"),
                 dictated(COPE, "Stress", dictated="true")]
        first = record(sid, *whole)
        assert first["recorded_count"] == 2
        assert refusals(first) == {2: DICTATED_NOT_BOOLEAN}
        resent = record(sid, *whole)
        assert resent["recorded_count"] == 0
        assert resent["skipped_duplicates"] == 2
        assert refusals(resent) == {2: DICTATED_NOT_BOOLEAN}
        assert len(loaded(sid).suggestions) == 4

    def test_5_after_its_twins_coding_is_deleted_it_is_recorded(self,
                                                                project):
        sid = new_session()
        [guid] = guids_of(record(sid, item()))
        approve_and_apply(sid, [guid])
        assert refusals(record(sid, dictated())) == {0: DICTATED_DUPLICATE}
        deleted = json.loads(server.delete_coding(
            coding_id=applied_ctids(sid)[guid]))
        assert "error" not in deleted, deleted
        assert loaded(sid).get_suggestion_by_guid(guid).status == "removed"
        out = record(sid, dictated())
        assert out["recorded_count"] == 1
        assert out["recorded"][0]["dictated"] is True

    def test_5_an_item_not_recorded_as_dictated_is_counted_whatever_its_twin(
            self, project):
        sid = new_session()
        [applied] = guids_of(record(sid, item(STRESSED, "Coping")))
        approve_and_apply(sid, [applied])
        (pending, approved, rejected, pending_dictated,
         rejected_dictated) = guids_of(record(
             sid, item(), item(COPE, "Coping"), item(OPENING, "Stress"),
             dictated(COPE, "Stress"), dictated(OPENING, "Coping")))
        decide(sid, approve=[approved], reject=[rejected, rejected_dictated])
        out = record(sid, item(), item(COPE, "Coping"),
                     item(OPENING, "Stress", dictated=False),
                     item(STRESSED, "Coping"), item(COPE, "Stress"),
                     item(OPENING, "Coping"))
        assert out["rejected"] == [] and out["recorded_count"] == 0
        assert out["skipped_duplicates"] == 6

    def test_5_replace_keeps_a_pending_item_recorded_as_dictated(self,
                                                                 project):
        sid = new_session()
        kept, discarded = guids_of(record(sid, dictated(),
                                          item(COPE, "Coping")))
        out = record(sid, item(OPENING, "Stress"), replace=True)
        assert out["replaced_pending"] == 1
        statuses = {s.guid: s.status for s in loaded(sid).suggestions}
        assert statuses[kept] == "pending" and discarded not in statuses
        again = record(sid, dictated(), replace=True)
        assert again["rejected"] == [] and again["recorded_count"] == 0
        assert again["skipped_duplicates"] == 1
        assert [s.guid for s in loaded(sid).suggestions
                if s.dictated] == [kept]


# =============================================================================
# 6 and 7. THE APPROVAL'S MARK, AND THE FLAG KEPT
# =============================================================================

class TestTheFlagInTheSessionFile:

    @pytest.mark.parametrize("flag", [True, False],
                             ids=["flag-removed", "flag-added"])
    def test_6_the_flag_changed_in_the_file_the_approval_no_longer_counts(
            self, project, flag):
        sid = new_session()
        [guid] = guids_of(record(sid, item(dictated=flag)))
        decide(sid, approve=[guid])

        def change(entry):
            if flag:
                del entry[FIELD]
            else:
                entry[FIELD] = True
        changed_in_its_file(sid, guid, change, approvals_marked_again=False)
        session = loaded(sid)
        assert session.get_suggestion_by_guid(guid).dictated is (not flag)
        assert session.shown_status(
            session.get_suggestion_by_guid(guid)) == "pending"
        before, kept = codings(project), backups(project)
        here = as_json(apply(sid))
        assert [r["guid"] for r in here["not_approved_here"]] == [guid]
        assert codings(project) == before and backups(project) == kept

    def test_7_a_file_without_the_key_loads_reviews_and_applies(self,
                                                                project):
        sid = new_session()
        [guid] = guids_of(record(sid, item()))
        assert FIELD not in in_its_file(sid, guid)
        assert loaded(sid).get_suggestion_by_guid(guid).dictated is False
        assert f"(GUID: `{guid}`)" in call("review_suggestions",
                                           coding_session_id=sid)
        assert "Codings applied" in approve_and_apply(sid, [guid])

    def test_7_the_flag_is_read_from_true_alone(self, setup_server):
        sid = new_session()
        [guid] = guids_of(record(sid, dictated()))
        entry = in_its_file(sid, guid)
        assert sessions.CodingSuggestion.from_dict(entry).dictated is True
        for value in (1, 1.0, "true", "yes", [1], {"dictated": True}):
            changed = {**entry, FIELD: value}
            assert sessions.CodingSuggestion.from_dict(
                changed).dictated is False, value

    def test_7_edits_and_decisions_keep_the_flag(self, project):
        sid = new_session()
        [guid] = guids_of(record(sid, dictated()))
        edited = jcall("edit_suggestion", coding_session_id=sid,
                       suggestion_guid=guid, segment_text="I feel stressed")
        assert "error" not in edited, edited
        assert in_its_file(sid, guid)[FIELD] is True
        for decision in ({"approve": [guid]}, {"reopen": [guid]},
                         {"reject": [guid]}, {"reopen": [guid]}):
            decide(sid, **decision)
            assert in_its_file(sid, guid)[FIELD] is True, decision
        moved = jcall("edit_suggestion", coding_session_id=sid,
                      suggestion_guid=guid, code_name="Coping",
                      reading="interpretive")
        assert "error" not in moved, moved
        assert in_its_file(sid, guid)[FIELD] is True
        assert "Codings applied" in approve_and_apply(sid, [guid])
        [memo] = written_memos(project).values()
        assert is_dictated(memo)
        assert in_its_file(sid, guid)[FIELD] is True


# =============================================================================
# 8. THE READINGS AGREE
# =============================================================================

def readings_values():
    """Memos to read: none, empty, the wording alone and followed by each
    line end, in other letter case, with spaces, after the private
    marker, beyond the first line, and values that are not text."""
    values = [None, "", "x", "\n" + MARK, "x\n" + MARK, "#####" + MARK,
              MARK + "#####private", MARK + ".", MARK + "s",
              MARK + "\u2028x", MARK + "\x85x", MARK + "\tx",
              MARK + ": she said so", "\ufeff" + MARK, MARK + "\u200b",
              "Dictated\u00a0code", "Dictated  code\nx",
              b"", b"x", 42, 4.5]
    for wording in DICTATED_MARKS:
        values += [wording, wording.lower(), wording.upper(),
                   " " + wording, wording + " ", wording + " \nx",
                   wording.encode("utf-8"),
                   (wording + "\nx").encode("utf-8")]
        for end in ("\n", "\r\n", "\r"):
            values += [wording + end, wording + end + "reason",
                       wording + end + end + "Reading: explicit",
                       wording.lower() + end + "x"]
    return values


class TestTheReadingsAgree:

    def test_8_is_dictated_and_dictated_sql_agree_on_a_value(self):
        sql, params = dictated_sql("ct")
        with closing(sqlite3.connect(":memory:")) as conn:
            for value in readings_values():
                # the expression's parameters come first in the statement
                [(found,)] = conn.execute(
                    f"SELECT {sql} FROM (SELECT ? AS memo) AS ct",
                    [*params, value]).fetchall()
                assert bool(found) is is_dictated(value), repr(value)

    def test_8_and_on_a_project_in_qualcoder_4_0s_format(self, tmp_path):
        folder = tmp_path / "Study.qda"
        new_project.write_project(folder, new_project.creation_statements(
            "carol", new_project.about_line("0.15.5"),
            new_project.creation_date()))
        values = readings_values()
        sql, params = dictated_sql("ct")
        with closing(sqlite3.connect(str(folder / "data.qda"))) as conn:
            conn.executemany(
                "INSERT INTO code_text (cid, fid, pos0, pos1, owner, memo) "
                "VALUES (1, 1, ?, ?, 'carol', ?)",
                [(n, n + 1, value) for n, value in enumerate(values)])
            conn.commit()
            stored = dict(conn.execute("SELECT ctid, memo FROM code_text"))
            marked = {ctid for (ctid,) in conn.execute(
                f"SELECT ctid FROM code_text ct WHERE {sql}", params)}
        assert len(stored) == len(values)
        assert marked == {ctid for ctid, memo in stored.items()
                          if is_dictated(memo)}
        assert marked, "no value read as marked"

    def test_8_has_dictated_mark_is_true_of_every_marked_text(self):
        marked = [v for v in readings_values() if is_dictated(v)]
        assert marked
        for value in marked:
            assert has_dictated_mark(value), repr(value)
        for value in ("a dictated code, as she said", MARK + "s",
                      "Dictated code names differ", "Dictated\u200bcode",
                      "#####" + MARK, None, 42, b"Dictated code"):
            assert not is_dictated(value) and not has_dictated_mark(
                value), repr(value)

    def test_8_a_line_read_as_the_mark_is_found_and_never_marks(self):
        """Decision 1 of the design's "After Part 1": has_dictated_mark
        finds a line a person reads as the mark, which is_dictated and
        dictated_sql, exact, do not read as marked; dictated_mark_lines
        gives each such line as written, with its index."""
        read_as_it = [MARK + ".", MARK + ": she said so", "Dictated  code",
                      "Dictated\u00a0code", "\ufeff" + MARK,
                      " dictated CODE !", MARK + "\u200b.",
                      "x\nDictated code (her words)"]
        sql, params = dictated_sql("ct")
        with closing(sqlite3.connect(":memory:")) as conn:
            for value in read_as_it:
                assert has_dictated_mark(value), repr(value)
                assert not is_dictated(value), repr(value)
                [(found,)] = conn.execute(
                    f"SELECT {sql} FROM (SELECT ? AS memo) AS ct",
                    [*params, value]).fetchall()
                assert not found, repr(value)
        assert dictated_mark_lines(
            "a\r\nDictated code.\rb\nDictated codes\n" + MARK) == [
                (1, "Dictated code."), (4, MARK)]
        assert dictated_mark_lines(None) == [] and dictated_mark_lines(
            "a dictated code, as she said") == []


# =============================================================================
# 9. THE REVIEW
# =============================================================================

class TestTheReview:

    def test_9_the_line_shows_for_an_item_recorded_as_dictated_only(
            self, setup_server):
        sid = new_session()
        mine, other = guids_of(record(sid, dictated(),
                                      item(COPE, "Coping")))
        line = DICTATED_REVIEW_LINE.format(mark=MARK)
        review = call("review_suggestions", coding_session_id=sid)
        assert review.count(line) == 1
        assert line_after_status(review, mine) == line
        [theirs] = [b for b in review.split("=" * 70) if other in b]
        assert line not in theirs
        alone = call("review_suggestions", coding_session_id=sid,
                     suggestion_guids=[other])
        assert line not in alone

    def test_9_decided_otherwise_it_says_only_how_it_was_recorded(
            self, project):
        """What the apply will write is said only while the item waits:
        an applied item's coding may be one already in the project, which
        keeps its own memo, and a rejected or removed one has none."""
        first = new_session()
        approve_and_apply(first, guids_of(record(first, item())))
        sid = new_session()
        found, written, removed, rejected = guids_of(record(
            sid, dictated(), dictated(COPE, "Coping"),
            dictated(OPENING, "Stress"), dictated(OPENING, "Coping")))
        decide(sid, reject=[rejected])
        out = approve_and_apply(sid, [found, written, removed])
        assert the_line_of(out, found).endswith(DICTATED_FOUND_UNMARKED)
        ctids = applied_ctids(sid)
        memos = memos_by_ctid(project)
        assert not is_dictated(memos[ctids[found]])
        assert is_dictated(memos[ctids[written]])
        deleted = json.loads(server.delete_coding(coding_id=ctids[removed]))
        assert "error" not in deleted, deleted
        approved, pending = guids_of(record(sid, dictated(COPE, "Stress"),
                                            dictated(STRESSED, "Coping")))
        decide(sid, approve=[approved])
        assert {s.guid: s.status for s in loaded(sid).suggestions} == {
            found: "applied", written: "applied", removed: "removed",
            rejected: "rejected", approved: "approved", pending: "pending"}
        review = call("review_suggestions", coding_session_id=sid)
        will = DICTATED_REVIEW_LINE.format(mark=MARK)
        assert {guid: line_after_status(review, guid) for guid in (
            pending, approved, found, written, removed, rejected)} == {
            pending: will, approved: will, found: DICTATED_REVIEW_RECORDED,
            written: DICTATED_REVIEW_RECORDED,
            removed: DICTATED_REVIEW_RECORDED,
            rejected: DICTATED_REVIEW_RECORDED}


def line_after_status(review, guid):
    """The line after the Status line of a suggestion in a review."""
    [block] = [b for b in review.split("=" * 70) if guid in b]
    lines = block.splitlines()
    status = next(n for n, text in enumerate(lines)
                  if text.startswith("Status: "))
    return lines[status + 1]


# =============================================================================
# 10 and 11. THE APPLY'S ANSWER AND THE JOURNAL ENTRY
# =============================================================================

def the_line_of(answer, guid):
    [line] = [text for text in answer.splitlines()
              if f"guid={guid})" in text]
    return line


class TestAlreadyInTheProject:

    def test_10_a_coding_not_marked_keeps_its_memo_and_is_said_so(
            self, project):
        first = new_session()
        approve_and_apply(first, guids_of(record(first, item())))
        memos, before, kept = (written_memos(project), codings(project),
                               backups(project))
        second = new_session()
        [guid] = guids_of(record(second, dictated()))
        out = approve_and_apply(second, [guid])
        assert "Nothing to write" in out, out
        assert the_line_of(out, guid).endswith(DICTATED_FOUND_UNMARKED)
        assert DICTATED_FOUND_MARKED not in out
        assert codings(project) == before and backups(project) == kept
        assert written_memos(project) == memos
        assert loaded(second).get_suggestion_by_guid(
            guid).status == "applied"

    def test_10_a_coding_its_own_apply_wrote_is_said_to_be_marked(
            self, project, monkeypatch):
        sid = new_session()
        [guid] = guids_of(record(sid, dictated()))
        decide(sid, approve=[guid])
        with monkeypatch.context() as patch:
            patch.setattr(server.session_manager, "save_session", failing)
            out = apply(sid)
        assert server.APPLIED_SESSION_NOT_SAVED.split("{reason}")[0] in out
        memos = written_memos(project)
        assert list(memos.values()) == [
            MARK + "\n\n" + EXPLICIT + "\n\nreason for Stress"]
        assert in_its_file(sid, guid)["status"] == "approved"
        before, kept = codings(project), backups(project)
        again = apply(sid)
        assert "Nothing to write" in again, again
        assert the_line_of(again, guid).endswith(DICTATED_FOUND_MARKED)
        assert DICTATED_FOUND_UNMARKED not in again
        assert codings(project) == before and backups(project) == kept
        assert written_memos(project) == memos

    def test_10_beside_a_coding_written_in_the_same_batch(self, project):
        first = new_session()
        approve_and_apply(first, guids_of(record(first, item())))
        second = new_session()
        found, written = guids_of(record(second, dictated(),
                                         dictated(COPE, "Coping")))
        out = approve_and_apply(second, [found, written])
        assert "Successfully Applied: 1 codings" in out, out
        assert the_line_of(out, found).endswith(DICTATED_FOUND_UNMARKED)
        # the closing sentence counts the codings this batch wrote
        assert DICTATED_MEMOS_BEGIN.format(n=1, mark=MARK) in out


class TestTheApplysAnswerAndTheJournal:

    @pytest.mark.parametrize("use", [True, False],
                             ids=["labels-on", "labels-off"])
    def test_11_a_batch_without_codings_recorded_as_dictated_as_merged(
            self, project, use):
        if not use:
            assert labels(False)["reading_labels"] == "off"
        sid = new_session()
        reading = "explicit" if use else None
        guids = guids_of(record(sid, item(reading=reading),
                                item(COPE, "Coping", reading=reading)))
        out = approve_and_apply(sid, guids)
        ctids = applied_ctids(sid)
        lines = out.splitlines()
        for guid, code in zip(guids, ("Stress", "Coping")):
            assert f"  - {code} (ctid={ctids[guid]})" in lines, out
        assert MERGED_CLOSING[use].format(owner=AI_CODER) in lines, out
        for words in (DICTATED_WRITTEN_LINE, DICTATED_MEMOS_LABELS_ON,
                      DICTATED_MEMOS_LABELS_OFF,
                      DICTATED_MEMOS_BEGIN.split("{n}")[0]):
            assert words not in out, words
        [entry] = batch_entries()
        entry_lines = entry["content"].split("\n")
        batch = entry_lines.index(LINES["batch"].format(codings=2, files=1,
                                                        codes=2))
        assert not any(text.startswith(LINES["dictated"].split("{")[0])
                       for text in entry_lines)
        assert batch + 1 < len(entry_lines)

    @pytest.mark.parametrize("use", [True, False],
                             ids=["labels-on", "labels-off"])
    def test_11_a_batch_with_codings_recorded_as_dictated_says_so(
            self, project, use):
        if not use:
            assert labels(False)["reading_labels"] == "off"
        sid = new_session()
        reading = "explicit" if use else None
        mine, other = guids_of(record(sid, dictated(reading=reading),
                                      item(COPE, "Coping",
                                           reading=reading)))
        out = approve_and_apply(sid, [mine, other])
        ctids = applied_ctids(sid)
        lines = out.splitlines()
        assert (f"  - Stress (ctid={ctids[mine]})"
                + DICTATED_WRITTEN_LINE) in lines, out
        assert f"  - Coping (ctid={ctids[other]})" in lines, out
        closing_sentence = (
            f"All codings carry the coder name '{AI_CODER}'. "
            + (DICTATED_MEMOS_LABELS_ON if use else DICTATED_MEMOS_LABELS_OFF)
            + DICTATED_MEMOS_BEGIN.format(n=1, mark=MARK))
        assert closing_sentence in lines, out
        # what the sentences say is true of the batch
        memos = memos_by_ctid(project)
        assert is_dictated(memos[ctids[mine]])
        assert not is_dictated(memos[ctids[other]])
        after_the_line = memos[ctids[mine]].split("\n\n", 1)[1]
        for memo in (after_the_line, memos[ctids[other]]):
            assert memo.startswith("Reading: ") is use, memo
        [entry] = batch_entries()
        entry_lines = entry["content"].split("\n")
        batch = entry_lines.index(LINES["batch"].format(codings=2, files=1,
                                                        codes=2))
        assert entry_lines[batch + 1] == LINES["dictated"].format(count=1)


# =============================================================================
# 12. THE REFI-QDA EXPORTS
# =============================================================================

class TestTheExports:

    def test_12_a_project_export_begins_with_the_line(self, project,
                                                       tmp_path):
        sid = new_session()
        [guid] = guids_of(record(sid, dictated(
            reasoning="she said <yes> & left")))
        approve_and_apply(sid, [guid])
        target = tmp_path / "p.qdpx"
        assert jcall("export_refi_qda", output_path=str(target))[
            "success"] is True
        assert (MARK + "\n\n" + EXPLICIT + "\n\nshe said <yes> & left"
                in descriptions_of(target))
        with zipfile.ZipFile(target) as z:
            assert b"she said &lt;yes&gt; &amp; left" in z.read(
                "project.qde")

    def test_12_a_session_export_puts_it_after_the_status(self,
                                                          setup_server,
                                                          tmp_path):
        sid = new_session()
        record(sid, dictated(), item(COPE, "Coping"))
        target = tmp_path / "s.qdpx"
        assert jcall("export_refi_qda", output_path=str(target),
                     coding_session_id=sid)["success"] is True
        descriptions = descriptions_of(target)
        [mine] = [d for d in descriptions if "reason for Stress" in d]
        status, line, reading, reason = mine.split("\n\n")
        assert status.startswith("Status: ")
        assert (line, reading, reason) == (MARK, EXPLICIT,
                                           "reason for Stress")
        [theirs] = [d for d in descriptions if "reason for Coping" in d]
        assert not any(is_dictated(part) for part in theirs.split("\n\n"))


# =============================================================================
# 13. THE SESSION FOR DICTATION (part 2)
# =============================================================================

PHRASE = DICTATION_INSTRUCTION
# The phrase as a session's instruction may give it: as given, in other
# letter case, with a final full stop, with white space around it, and in
# straight and curly quotation marks with the full stop inside or outside
AS_THE_PHRASE = [
    PHRASE, PHRASE.upper(), PHRASE.lower(), PHRASE + ".",
    "  " + PHRASE + " \n", "\t" + PHRASE + ".\r\n",
    '"' + PHRASE + '"', '"' + PHRASE + '."', '"' + PHRASE + '".',
    "'" + PHRASE + "'", "' " + PHRASE + ". '",
    "\u201c" + PHRASE + "\u201d", "\u201c" + PHRASE + ".\u201d",
    "\u201c" + PHRASE + "\u201d.", "\u2018" + PHRASE + "\u2019."]
# Instructions that are not the phrase: words added, and others
NOT_THE_PHRASE = [
    PHRASE + ", and your own suggestions too",
    "Codings the researcher dictates and the ones you suggest",
    "Stress and coping; whole sentences; one code each",
    "test"]


def instruction_in_its_file(sid, value):
    """The session's instruction written by hand in its file, the file
    sealed again with this installation's key, as only a hand with that
    key could."""
    path = Path(session_file(sid))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["instruction"] = value
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    seal_session_file(path)


class TestTheSessionForDictation:

    @pytest.mark.parametrize("instruction", AS_THE_PHRASE)
    def test_13_only_items_recorded_as_dictated_are_recorded(
            self, setup_server, instruction):
        sid = new_session(instruction=instruction)
        out = record(sid, item(),                               # 0 absent
                     item(COPE, "Coping", dictated=False),      # 1 false
                     dictated(OPENING, "Stress"))               # 2 true
        assert refusals(out) == {0: DICTATION_SESSION_ONLY,
                                 1: DICTATION_SESSION_ONLY}
        [kept] = loaded(sid).suggestions
        assert kept.dictated is True and kept.segment_text == OPENING
        assert guids_of(out) == [kept.guid]
        # a call whose every item is refused leaves the file as it was
        sid = new_session(instruction=instruction)
        before = Path(session_file(sid)).read_bytes()
        refused = record(sid, item())
        assert refusals(refused) == {0: DICTATION_SESSION_ONLY}
        assert Path(session_file(sid)).read_bytes() == before

    @pytest.mark.parametrize("instruction", NOT_THE_PHRASE)
    def test_13_any_other_instruction_takes_both(self, setup_server,
                                                 instruction):
        sid = new_session(instruction=instruction)
        out = record(sid, item(), dictated(OPENING, "Stress"))
        assert out["rejected"] == [] and out["recorded_count"] == 2

    @pytest.mark.parametrize("value", [None, 7, ["x"]],
                             ids=["null", "a-number", "a-list"])
    def test_13_an_instruction_that_is_not_text_takes_both(
            self, setup_server, value):
        sid = new_session(instruction=PHRASE)
        instruction_in_its_file(sid, value)
        assert loaded(sid).instruction == value
        out = record(sid, item(), dictated(OPENING, "Stress"))
        assert out["rejected"] == [] and out["recorded_count"] == 2
        assert loaded(sid).instruction == value

    def test_13_the_phrase_as_the_description_offers_it(self, setup_server):
        """start_coding_session's description gives the phrase in
        quotation marks, and alone among the served descriptions; passed
        as it shows it, it starts a session for dictation."""
        quoted = f'"{PHRASE}"'
        served = {t.name: t.description or "" for t in asyncio.run(
            server.mcp.list_tools())}
        assert quoted in " ".join(served["start_coding_session"].split())
        assert [name for name, text in served.items()
                if PHRASE.casefold() in " ".join(text.split()).casefold()
                ] == ["start_coding_session"]
        sid = new_session(instruction=quoted)
        out = record(sid, item(), dictated(OPENING, "Stress"))
        assert refusals(out) == {0: DICTATION_SESSION_ONLY}
        assert out["recorded_count"] == 1


# =============================================================================
# 14. SET_MEMO'S GUARD (part 3)
# =============================================================================

KEEP = DICTATED_MEMO_KEEP.format(mark=MARK)
ADD = DICTATED_MEMO_ADD.format(mark=MARK)
# A coding's memo as apply_codings writes it for an item recorded as
# dictated, with the labels on
MARKED = MARK + "\n\n" + EXPLICIT + "\n\nreason for Stress"


@pytest.fixture
def backups_started(monkeypatch):
    """Each start of a backup, counted: a refusal made before the copy of
    the project's folder starts none."""
    started = []
    real = QualcoderDatabase.start_backup_before_write

    def counted(self, *args, **kwargs):
        started.append(1)
        return real(self, *args, **kwargs)
    monkeypatch.setattr(QualcoderDatabase, "start_backup_before_write",
                        counted)
    return started


def beside(project):
    """Everything beside the project with its name in theirs: its
    backups, finished or begun under a hidden name."""
    return sorted(p.name for p in project.parent.iterdir()
                  if project.stem in p.name and p.name != project.name)


def memo_of(project, ctid):
    [row] = rows(project, "SELECT memo FROM code_text WHERE ctid = ?",
                 (ctid,))
    return row["memo"]


def memo_written_by_hand(project, ctid, memo):
    """A coding's memo written into the database as QualCoder writes it,
    private part and all."""
    with closing(sqlite3.connect(str(project / "data.qda"))) as conn:
        conn.execute("UPDATE code_text SET memo = ? WHERE ctid = ?",
                     (memo, ctid))
        conn.commit()


def memo_set(ctid, memo):
    return jcall("set_memo", target_type="coding", target_id=ctid,
                 memo=memo)


class TestSetMemosGuard:

    @pytest.mark.parametrize("stored, refused", [
        (MARKED, ["", "x", MARK[:-1] + "\nreason", "dictated code\nreason",
                  MARK + "s\nreason", " " + MARK + "\nreason",
                  "\ufeff" + MARK + "\nreason", MARK + ".\nreason",
                  "reason\n" + MARK]),
        # a private part after a space, a tab or nothing: the line alone
        # would be stored joined to it, no longer the memo's first line
        (MARKED + " #####her note", [MARK, MARK + " ", ""]),
        (MARKED + "\t#####her note", [MARK]),
        (MARKED + "#####her note", [MARK, "x"])],
        ids=["no-private-part", "private-after-a-space",
             "private-after-a-tab", "private-after-nothing"])
    def test_14_a_coding_marked_as_dictated_keeps_the_line(
            self, project, backups_started, stored, refused):
        memo_written_by_hand(project, 1, stored)
        kept = beside(project)
        for memo in refused:
            assert memo_set(1, memo) == {"error": KEEP}, repr(memo)
            assert memo_of(project, 1) == stored
        assert backups_started == [] and beside(project) == kept

    @pytest.mark.parametrize("stored, memo, written", [
        (MARKED, MARK + "\nnew reason", MARK + "\nnew reason"),
        (MARKED, MARK, MARK),
        (MARKED, MARK + "\r\nnew reason", MARK + "\r\nnew reason"),
        (MARKED + " #####her note", MARK + "\n", MARK + "\n #####her note"),
        (MARKED + " #####her note", MARK + "\nnew reason",
         MARK + "\nnew reason #####her note"),
        (MARKED + "#####her note", MARK + "\n", MARK + "\n#####her note"),
        (MARKED + "\n#####her note", MARK, MARK + "\n#####her note")],
        ids=["the-line-first", "the-line-alone", "a-windows-line-end",
             "private-after-a-space", "private-after-a-space-reason",
             "private-after-nothing", "private-after-a-line-break"])
    def test_14_a_memo_beginning_with_the_line_is_written(
            self, project, stored, memo, written):
        memo_written_by_hand(project, 1, stored)
        out = memo_set(1, memo)
        assert out["success"] is True, out
        assert "#####" not in json.dumps(out)
        assert memo_of(project, 1) == written and is_dictated(written)

    @pytest.mark.parametrize("stored, refused", [
        ("her note", [MARK, MARK + "\nher note", "her note\n" + MARK,
                      "Dictated code.\nher note", "her note\nDictated code.",
                      "Dictated code: she said so",
                      "her note\n\nDictated code: she said so",
                      "her note\nDictated\u00a0code"]),
        # a line of hers that reads like the mark, further down: moved to
        # the first line, or the line itself first
        ("her note\n" + MARK + "\nmore", [MARK + "\nher note\nmore",
                                          MARK]),
        ("her note\nDictated code: she said so",
         ["Dictated code: she said so\nher note",
          "Dictated code: she said so",
          "her note\nDictated code: she said so\nDictated code."]),
        (None, [MARK, "x\nDictated code (hers)"]),
        ("her note #####" + MARK, [MARK + "\nher note"])],
        ids=["a-note", "the-line-further-down", "a-line-like-it",
             "null", "the-line-in-the-private-part"])
    def test_14_set_memo_never_adds_the_line_or_moves_it_first(
            self, project, backups_started, stored, refused):
        memo_written_by_hand(project, 2, stored)
        kept = beside(project)
        for memo in refused:
            assert memo_set(2, memo) == {"error": ADD}, repr(memo)
            assert memo_of(project, 2) == stored
        assert backups_started == [] and beside(project) == kept

    @pytest.mark.parametrize("stored, memo, written", [
        ("her note\n" + MARK + "\nmore", "changed\n" + MARK + "\nmore too",
         "changed\n" + MARK + "\nmore too"),
        ("her note\nDictated code: she said so",
         "changed\n\nDictated code: she said so",
         "changed\n\nDictated code: she said so"),
        ("Dictated code: she said so\nher note",
         "Dictated code: she said so\nchanged",
         "Dictated code: she said so\nchanged"),
        ("her note", "a dictated code, as she said\nDictated codes",
         "a dictated code, as she said\nDictated codes"),
        ("her note #####" + MARK, "changed", "changed #####" + MARK)],
        ids=["the-line-further-down", "a-line-like-it-further-down",
             "a-line-like-it-first", "words-that-are-not-the-line",
             "the-line-in-the-private-part"])
    def test_14_a_line_of_hers_that_reads_like_it_is_kept_as_it_is(
            self, project, stored, memo, written):
        memo_written_by_hand(project, 2, stored)
        out = memo_set(2, memo)
        assert out["success"] is True, out
        assert memo_of(project, 2) == written and not is_dictated(written)

    def test_14_the_description_says_so(self, setup_server):
        """The readers' sentence, served whole in set_memo's description,
        after the sentence on the private-note marker."""
        served = {t.name: t.description or "" for t in asyncio.run(
            server.mcp.list_tools())}["set_memo"]
        assert SET_MEMO_DICTATED_PARAGRAPH in served
        assert f'the line "{MARK}"' in SET_MEMO_DICTATED_PARAGRAPH
        assert served.index("private-note marker") < served.index(
            SET_MEMO_DICTATED_PARAGRAPH) < served.index("Args:")

    def test_14_other_targets_are_as_merged(self, project):
        """The guard is for a coding's memo: a code's memo may begin with
        the line, as before."""
        out = jcall("set_memo", target_type="code", target_id=1, memo=MARK)
        assert out["success"] is True, out

    def test_14_a_memo_marked_meanwhile_is_refused_under_the_lock(
            self, project, monkeypatch):
        """A memo marked from a second connection as the backup's first
        step starts, after the checks on the read-only connection passed:
        refused by the check under SQLite's lock, the backup's folder
        removed, nothing written."""
        memo_written_by_hand(project, 2, "her note")
        kept = beside(project)
        real = QualcoderDatabase.start_backup_before_write
        begun = []

        def racing_start(self, *args, **kwargs):
            started = real(self, *args, **kwargs)
            begun.append(started.partial)
            assert started.partial.exists()
            memo_written_by_hand(project, 2, MARKED)
            return started
        monkeypatch.setattr(QualcoderDatabase, "start_backup_before_write",
                            racing_start)
        assert memo_set(2, "her note, changed") == {"error": KEEP}
        assert len(begun) == 1 and not begun[0].exists()
        assert beside(project) == kept
        assert memo_of(project, 2) == MARKED


# =============================================================================
# Part 5: the AI-assisted share in counts (tests 15, 16 and 17)
# =============================================================================

# The project's AI coder names over its history: the fixture's built-in
# default, AI_CODER, then these, set in this order, so that AI_NOW is the
# name now and the others are earlier names
EARLIER_AI_NAMES = ("Hidden Model", "Model A")
AI_NOW = "Model B"
HIDDEN_AI = "Hidden Model"
# As the project's names are read: the name now, then its history, oldest
# first
ALL_AI_NAMES = [AI_NOW, AI_CODER, *EARLIER_AI_NAMES]
GONE = 99                    # a file id no source has: a deleted source
TEXT = "This is interview text. I feel stressed about deadlines. I cope by " \
       "exercising."

# Each coding planted as QualCoder, or an earlier Exegete, would leave it:
# (code id, file id, start, end, owner, memo, how the share counts it),
# "ai" for AI-assisted, "dictated" for marked as dictated, None for
# neither part. All lie inside case 1's first span (0 to 100)
PLANTED = [
    (1, 1, 0, 4, "Model A", "an earlier reason", "ai"),
    (1, 1, 5, 9, "Model A", "#####her note", "ai"),
    (1, 1, 10, 14, "Model A", MARK + "#####her note", "ai"),
    (1, 1, 15, 19, "Model A", MARK + "\r\nshe said so", "dictated"),
    (1, 1, 0, 4, "AI Agent", MARK + "\nnot one of this project's names",
     None),
    (2, 1, 0, 4, AI_CODER, None, "ai"),
    (2, 1, 5, 9, AI_CODER, "", "ai"),
    (2, 1, 0, 4, "TestCoder", MARK + "\nher own", None),
    (2, 1, 10, 14, HIDDEN_AI, "a hidden reason", "ai"),
    (2, 1, 15, 19, HIDDEN_AI, MARK, "dictated"),
    (1, GONE, 0, 4, AI_NOW, "on a deleted source", "ai"),
    (1, GONE, 5, 9, AI_NOW, MARK + "\non a deleted source", "dictated"),
]
# Every coding of the planted project: (code id, file id, owner, part).
# The fixture's two hand codings, then the coding loop's two under the
# name now, both inside case 1's two spans, then the planted ones
EVERY_CODING = [(1, 1, "TestCoder", None), (2, 1, "TestCoder", None),
                (2, 1, AI_NOW, "ai"), (1, 1, AI_NOW, "dictated"),
                *[(c, f, owner, part)
                  for c, f, _, _, owner, _, part in PLANTED]]
# The note when the names are not all known, by how the file is damaged
DAMAGED = {
    "unreadable": "{not json",
    "list": {"ai_coder_name_history": [{"name": "Ann #####"}]},
    "newer": {"format_version": 2,
              "ai_coder_name_history": [{"name": "Ann #####"}]},
}


def expected(coder=None, hidden=(HIDDEN_AI,)):
    """{code id: (count, ai_assisted, dictated)} over the codings a count
    counts: none on a deleted source; without a coder filter, none of a
    coder the project hides; with one, only that coder's."""
    out = {1: [0, 0, 0], 2: [0, 0, 0]}
    for code, fid, owner, part in EVERY_CODING:
        if fid == GONE or (coder is None and owner in hidden) or (
                coder is not None and owner != coder):
            continue
        out[code][0] += 1
        out[code][1] += part == "ai"
        out[code][2] += part == "dictated"
    return {code: tuple(counts) for code, counts in out.items()}


def frequencies(**args):
    return jcall("get_coding_frequencies", **args)


# No coder argument, and the blank ones read as none (QA round 1, F10)
NO_CODER = [None, "", "   "]
NO_CODER_IDS = ["absent", "empty", "spaces"]


def coder_args(coder):
    """The tools' arguments for `coder`: none when it is None."""
    return {} if coder is None else {"coder": coder}


def counted_as(coder):
    """The coder filter `coder` sets: a blank one sets none."""
    return (coder or "").strip() or None


def split_of(answer):
    """{code id: (count, ai_assisted, dictated)} as an answer gives them."""
    return {c["code_id"]: (c["frequency"], c["ai_assisted"], c["dictated"])
            for c in answer["codes"]}


def hide(project, visibility=0):
    """The project in QualCoder 4.0's format, HIDDEN_AI in its coder list
    with `visibility` (0 hides)."""
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        if not _has_visibility_column(conn.cursor()):
            conn.execute(_VISIBILITY_COLUMN_DDL)
        for ddl in _VIEW_DDL:
            conn.execute(ddl)
        conn.execute("INSERT OR REPLACE INTO coder_names (name, visibility) "
                     "VALUES (?, ?)", (HIDDEN_AI, visibility))
        conn.commit()
    _reopen(str(project))


def visibility_not_a_number(project):
    """HIDDEN_AI's visibility in the coder list made text, as a damaged
    or hand-edited project can hold it: who is hidden cannot be read."""
    hide(project)
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        conn.execute("PRAGMA writable_schema = ON")
        conn.execute("UPDATE sqlite_master SET sql = replace(sql, "
                     "'CHECK (visibility IN (0, 1))', '') "
                     "WHERE name = 'coder_names'")
        conn.execute("PRAGMA writable_schema = OFF")
        conn.commit()
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        conn.execute("UPDATE coder_names SET visibility = 'yes' "
                     "WHERE name = ?", (HIDDEN_AI,))
        conn.commit()
    _reopen(str(project))


def names_not_all_known(project, how, monkeypatch):
    """The project's AI coder names made not all known, as `how` says;
    returns the name of the file the note names and the damage's kind."""
    path = project / SIDECAR_NAME
    if how == "raises":
        def raising(*args, **kwargs):
            raise OSError("Injected failure")
        monkeypatch.setattr(server, "ai_coder_names_for_project", raising)
        return SIDECAR_NAME, "unreadable"
    if how == "earlier file":
        path.unlink()
        (project / OLD_SIDECAR_NAME).write_text("{not json", encoding="utf-8")
        return OLD_SIDECAR_NAME, "unreadable"
    damage = DAMAGED[how]
    if isinstance(damage, str):
        path.write_text(damage, encoding="utf-8")
    else:
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(damage)
        path.write_text(json.dumps(data), encoding="utf-8")
    return SIDECAR_NAME, how


@pytest.fixture
def shared(project):
    """The fixture project with codings under this project's AI coder names
    now and before, under other names, at the line's edges, on a deleted
    source and under an AI coder name the coder list can hide (not yet
    hidden), and a second span of case 1 (20 to 80) overlapping its first,
    so the loop's two codings each lie inside both."""
    for name in (*EARLIER_AI_NAMES, AI_NOW):
        write_ai_coder_name(project, name, note="test")
    sid = new_session()
    answer = record(sid, item(COPE, "Coping"), dictated())
    assert "Codings applied" in approve_and_apply(sid, guids_of(answer))
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        conn.executemany(
            "INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, "
            "date, memo, important) VALUES (?, ?, ?, ?, ?, ?, '2026-12-25', "
            "?, 0)",
            [(code, fid, TEXT[start:end], start, end, owner, memo)
             for code, fid, start, end, owner, memo, _ in PLANTED])
        conn.execute("INSERT INTO case_text (caseid, fid, pos0, pos1, memo, "
                     "owner, date) VALUES (1, 1, 20, 80, '', 'TestCoder', "
                     "'2026-12-25')")
        conn.commit()
    assert rows(project, "SELECT owner, memo FROM code_text WHERE owner = ? "
                "ORDER BY ctid", (AI_NOW,))[1]["memo"].startswith(MARK + "\n")
    return project


class TestTheShareInFrequencies:

    def test_15_the_split_and_its_totals(self, shared):
        answer = frequencies()
        assert split_of(answer) == expected(hidden=())
        assert (answer["total_coded_segments"], answer["total_ai_assisted"],
                answer["total_dictated"]) == tuple(
            sum(part) for part in zip(*expected(hidden=()).values()))
        # the counts as without the share
        plain = server.db.get_coding_frequencies()
        assert {c["code_id"]: c["frequency"] for c in answer["codes"]} == {
            c["code_id"]: c["frequency"] for c in plain["codes"]}
        assert answer["total_coded_segments"] == plain[
            "total_coded_segments"]
        for code in answer["codes"]:
            assert code["ai_assisted"] + code["dictated"] <= code["frequency"]
        assert answer["ai_coder_names"] == ALL_AI_NAMES
        assert answer["ai_share_note"] == AI_SHARE_NOTE

    @pytest.mark.parametrize("coder", NO_CODER, ids=NO_CODER_IDS)
    def test_15_a_hidden_ai_coder_name_is_out_of_count_split_and_list(
            self, shared, coder):
        # a blank coder argument is read as none (QA round 1, F10): the
        # visible coders counted, so the hidden name is left out too
        hide(shared)
        raw = call("get_coding_frequencies", **coder_args(coder))
        answer = json.loads(raw)
        assert split_of(answer) == expected()
        assert answer["ai_coder_names"] == [
            name for name in ALL_AI_NAMES if name != HIDDEN_AI]
        assert HIDDEN_AI not in raw
        assert answer["coder_visibility"]["hidden_coders"] == 1
        assert answer["coder_visibility"]["hidden_coder_filter"] == "applied"

    @pytest.mark.parametrize("coder", [HIDDEN_AI, "Model A", "TestCoder"])
    def test_15_a_coder_filter_narrows_count_and_split_alike(self, shared,
                                                             coder):
        hide(shared)
        answer = frequencies(coder=coder)
        assert split_of(answer) == expected(coder=coder)
        assert answer["ai_coder_names"] == ALL_AI_NAMES
        totals = (answer["total_ai_assisted"], answer["total_dictated"])
        assert totals == tuple(sum(part) for part in zip(
            *expected(coder=coder).values()))[1:]
        assert ("ai_share_note" in answer) is any(totals)

    def test_15_no_name_listed_where_who_is_hidden_cannot_be_read(
            self, shared):
        visibility_not_a_number(shared)
        for args in ({}, {"coder": HIDDEN_AI}):
            answer = frequencies(**args)
            assert answer["ai_coder_names"] == [], args
            assert "ai_assisted" in answer["codes"][0]

    @pytest.mark.parametrize("how", ["unreadable", "list", "newer", "raises",
                                     "earlier file"])
    def test_15_no_share_when_the_names_are_not_all_known(
            self, shared, monkeypatch, how):
        file_name, kind = names_not_all_known(shared, how, monkeypatch)
        answer = frequencies()
        assert not {"total_ai_assisted", "total_dictated",
                    "ai_coder_names"} & set(answer)
        assert not any({"ai_assisted", "dictated"} & set(code)
                       for code in answer["codes"])
        assert answer["ai_share_note"] == AI_SHARE_NOT_GIVEN.format(
            file=file_name, damage=CODER_NAME_AI_FILE_DAMAGE[kind][0])
        assert {c["code_id"]: c["frequency"] for c in answer["codes"]} == {
            code: counts[0] for code, counts in expected(hidden=()).items()}


def case_tools(coder=None):
    """The three case tools' answers on case 1 and on each code, each
    entry's count with its two parts."""
    args = coder_args(coder)
    matrix = jcall("get_case_code_matrix", **args)
    by_case = jcall("get_codes_by_case", case_id=1, **args)
    by_code = {code: jcall("get_cases_by_code", code_id=code, **args)
               for code in (1, 2)}
    return matrix, by_case, by_code


def entries(answer, key):
    """A list tool's entries, from its array, or from its object where a
    coder-visibility note applies."""
    if isinstance(answer, dict):
        assert set(answer) == {key, "coder_visibility"}, answer
        return answer[key]
    return answer


def cells(matrix):
    """{code id: (count, ai_assisted, dictated)} of case 1 in a matrix."""
    case = matrix["matrix"].get("1", {})
    return {int(code): (count, matrix["ai_assisted"].get("1", {}).get(code, 0),
                        matrix["dictated"].get("1", {}).get(code, 0))
            for code, count in case.items()}


class TestTheShareInTheCaseTools:

    def check(self, coder, hidden, as_objects):
        matrix, by_case, by_code = case_tools(coder)
        # Every coding counted lies in case 1, so each code's count and
        # parts there are those get_coding_frequencies gives it
        want = {code: counts for code, counts in expected(
            coder=counted_as(coder), hidden=hidden).items() if counts[0]}
        assert cells(matrix) == want
        for part in ("ai_assisted", "dictated"):
            for case, codes in matrix[part].items():
                for code, value in codes.items():
                    assert 0 < value <= matrix["matrix"][case][code]
        assert {e["code_id"]: (e["occurrence_count"], e["ai_assisted"],
                               e["dictated"])
                for e in entries(by_case, "codes")} == want
        for code, answer in by_code.items():
            listed = entries(answer, "cases")
            assert [(e["case_id"], e["occurrence_count"], e["ai_assisted"],
                     e["dictated"]) for e in listed] == (
                [(1, *want[code])] if code in want else [])
        frequency_split = split_of(frequencies(**coder_args(coder)))
        assert {code: counts for code, counts in frequency_split.items()
                if counts[0]} == want
        for answer in (by_case, *by_code.values()):
            assert isinstance(answer, dict) is as_objects
        assert "ai_share_note" not in matrix
        return matrix

    def test_16_as_arrays(self, shared):
        # the premise: each of the loop's two codings, one marked as
        # dictated and one not, joins both spans of case 1, so a count
        # that is not DISTINCT would take it twice
        joined = rows(shared, "SELECT ct.ctid FROM case_text cs JOIN "
                      "code_text ct ON cs.fid = ct.fid AND ct.pos0 >= "
                      "cs.pos0 AND ct.pos1 <= cs.pos1 WHERE ct.owner = ?",
                      (AI_NOW,))
        assert len(joined) == 4 and len({r["ctid"] for r in joined}) == 2
        matrix = self.check(None, (), as_objects=False)
        assert matrix["ai_coder_names"] == ALL_AI_NAMES

    @pytest.mark.parametrize("coder", NO_CODER, ids=NO_CODER_IDS)
    def test_16_as_objects_with_a_hidden_ai_coder_name(self, shared, coder):
        # a blank coder argument is read as none, the hidden name left out
        hide(shared)
        matrix = self.check(coder, (HIDDEN_AI,), as_objects=True)
        assert matrix["ai_coder_names"] == [
            name for name in ALL_AI_NAMES if name != HIDDEN_AI]
        assert HIDDEN_AI not in json.dumps(matrix)
        assert matrix["coder_visibility"]["hidden_coder_filter"] == "applied"
        filtered = self.check(HIDDEN_AI, (), as_objects=True)
        assert filtered["ai_coder_names"] == ALL_AI_NAMES

    @pytest.mark.parametrize("how", ["unreadable", "list", "newer", "raises",
                                     "earlier file"])
    def test_16_no_share_when_the_names_are_not_all_known(
            self, shared, monkeypatch, how):
        # each answer as the query gives it without names, as JSON
        plain = [json.loads(json.dumps(answer)) for answer in (
            server.db.get_case_code_matrix(), server.db.get_codes_by_case(1),
            server.db.get_cases_by_code(1), server.db.get_cases_by_code(2))]
        file_name, kind = names_not_all_known(shared, how, monkeypatch)
        matrix, by_case, by_code = case_tools()
        note = matrix.pop("ai_share_note")
        assert note == AI_SHARE_NOT_GIVEN.format(
            file=file_name, damage=CODER_NAME_AI_FILE_DAMAGE[kind][0])
        assert [matrix, by_case, by_code[1], by_code[2]] == plain
        assert {int(code): count for code, count in matrix["matrix"][
            "1"].items()} == {code: counts[0] for code, counts in expected(
                hidden=()).items()}


class TestTheShareStaysOutOfTheExports:

    def test_17_the_exports_and_the_summary_as_without_the_share(
            self, shared, tmp_path, monkeypatch):
        hide(shared)

        def outputs(folder):
            folder = tmp_path / folder
            folder.mkdir()
            for tool in ("export_frequencies_csv",
                         "export_case_code_matrix_csv"):
                answer = jcall(tool, output_path=str(folder))
                assert answer.get("success") is True, answer
            return ({path.name: path.read_bytes()
                     for path in sorted(folder.iterdir())},
                    call("get_project_summary"))

        now = outputs("now")
        assert len(now[0]) == 2
        # the share taken out of every query: the same bytes
        monkeypatch.setattr(database, "ai_split_sql",
                            lambda *args, **kwargs: ("", []))
        assert outputs("without") == now
        for text in (*[data.decode("utf-8") for data in now[0].values()],
                     now[1]):
            assert "ai_assisted" not in text and "ai_coder_names" not in text


# Part 5's changelog fragment, or CHANGELOG.md once the release is
# assembled and the fragments deleted
FRAGMENT = (Path(__file__).resolve().parent.parent / "changelog.d"
            / "dictated-mark-5.md")
# The four count tools, each with the arguments it needs
COUNT_TOOLS = {"get_coding_frequencies": {}, "get_case_code_matrix": {},
               "get_codes_by_case": {"case_id": 1},
               "get_cases_by_code": {"code_id": 1}}


def said_of_the_names(path):
    """Each sentence of `path` that names `ai_coder_names`, with the count
    tools its list item names: each item's lines joined, then split after
    a full stop or a semicolon."""
    found = []
    for paragraph in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
        for part in re.split(r"\n(?=- )", paragraph):
            joined = re.sub(r"\s*\n\s*", " ", part.strip())
            tools = {tool for tool in COUNT_TOOLS if f"`{tool}`" in joined}
            found += [(sentence, tools)
                      for sentence in re.split(r"(?<=[.;])\s+", joined)
                      if "`ai_coder_names`" in sentence]
    return found


class TestWhatTheChangelogSaysOfTheNames:

    def test_it_names_the_answers_that_list_the_names(self, shared):
        """Each sentence of the changelog on the count tools' ai_coder_names
        names only answers that carry it, a sentence that names no tool
        speaking of every tool its item names; and none calls them the
        names counted, since with a coder argument the list is whole."""
        hide(shared)
        carrying = {tool for tool, args in COUNT_TOOLS.items()
                    if '"ai_coder_names"' in call(tool, **args)}
        assert carrying == {"get_coding_frequencies", "get_case_code_matrix"}
        # a coder argument: none of the names' codings counted, all listed
        answer = frequencies(coder="TestCoder")
        assert answer["total_ai_assisted"] == answer["total_dictated"] == 0
        assert answer["ai_coder_names"] == ALL_AI_NAMES
        said = [(sentence, {tool for tool in COUNT_TOOLS
                            if f"`{tool}`" in sentence} or tools)
                for sentence, tools in said_of_the_names(
                    FRAGMENT if FRAGMENT.exists()
                    else FRAGMENT.parent.parent / "CHANGELOG.md")]
        # a sentence whose item names none of the four is on another tool
        said = [(sentence, named) for sentence, named in said if named]
        assert said
        for sentence, named in said:
            assert named <= carrying, sentence
            assert not re.search(r"\bcounted\b", sentence), sentence
