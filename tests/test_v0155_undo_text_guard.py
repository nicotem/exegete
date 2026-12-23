# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5, an undo that would shorten a file's text.

undo_changes refuses to take back a change when that would set a file's
text back to a shorter one while codings, notes or case links made or
moved since reach beyond the end of the text it would leave
(text_depended_on): left there, they would point past the end of their
file. A row that the change's backup holds at the same place goes back
as it was. On a text whose places in QualCoder's window differ from
Exegete's ("\\r\\n", which the window counts as one character), the
smaller of the two counts is the end.

No tool writes a file's text today but a pseudonymisation run, so these
tests set a text through `_perform_write` with an operation of their
own, as a tool that adds to a file would. They follow the design's "How
it is checked" (DESIGN_0155_setting-document.md, Part 1), each named
after what it pins.
"""

import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

import exegete.server as server
from exegete import undo

from test_v014_server_wide import QUOTE, TEXT_1
from test_v0152_undo_record import (answer, make_project, receipt_of,
                                    server_state)  # noqa: F401
from test_v0152_undo_tool import (backup_of, code_id, database, execute,
                                  ids, reasons, refusal, rows, undo_preview,
                                  undo_run, unchanged_by)
from test_v0152_undo_other_writes import a_run


@pytest.fixture
def project(tmp_path, server_state):
    return make_project(tmp_path / "projects")


# Text a change adds to the end of file 1, and two passages in it
ADDED = " Later the rain came and we stopped for the day."
CODED = "the rain came"
NOTED = "we stopped"
# A text whose lines end in "\r\n": 40 characters, 38 in QualCoder's window
LINES = "We met on Tuesdays.\r\nWe planted beans.\r\n"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def folder():
    return Path(server.current_project_path)


def file_text(file_id=1):
    with database(folder()) as conn:
        return conn.execute("select fulltext from source where id = ?",
                            (file_id,)).fetchone()[0]


def place(table, key, value):
    """A row's file and place: (fid, pos0, pos1)."""
    with database(folder()) as conn:
        return conn.execute(f"select fid, pos0, pos1 from {table} "
                            f"where {key} = ?", (value,)).fetchone()


def owner(table, key, value):
    with database(folder()) as conn:
        return conn.execute(f"select owner from {table} where {key} = ?",
                            (value,)).fetchone()[0]


def set_text(text, file_id=1, case_link=None):
    """A change that sets a file's text, written as Exegete writes a
    change, with its record and receipt; with `case_link`, that case's
    link to the file then reaches to the text's new end, as a link to a
    whole file does. Its receipt."""
    def op(write_db):
        write_db.conn.execute("update source set fulltext = ? where id = ?",
                              (text, file_id))
        if case_link is not None:
            write_db.conn.execute(
                "update case_text set pos1 = ? where caseid = ? and fid = ?",
                (len(text), case_link, file_id))
        return {"success": True}
    done = server._perform_write(op)
    assert done.get("success") and done.get("undo_receipt"), done
    return done["undo_receipt"]


def coded(passage, code="Trust", coder="Researcher"):
    """A coding of the passage where it first stands in file 1, written
    as Exegete writes one: its id and its change's receipt."""
    start = file_text().index(passage)
    cid = code_id(folder(), code)
    made = {}

    def op(write_db):
        made["ctid"] = write_db.add_coding(
            1, cid, start, start + len(passage), passage, coder,
            auto_commit=False)
        return {"success": True}
    done = server._perform_write(op)
    assert done.get("success") and done.get("undo_receipt"), done
    return made["ctid"], done["undo_receipt"]


def noted(passage):
    """A note on the passage where it first stands in file 1, made by
    add_annotation: its id and its change's receipt."""
    start = file_text().index(passage)
    text = server.add_annotation(file_id=1, start_pos=start,
                                 end_pos=start + len(passage),
                                 memo="The rain stopped the work")
    made = answer(text)
    assert "error" not in made and receipt_of(text), made
    return made["annotation"]["annotation_id"], receipt_of(text)


def planted(pos0, pos1, seltext, coder="Researcher"):
    """A coding written in the project's database by another program, at
    the places given, as QualCoder's window would place it: its id."""
    execute(folder(), "insert into code_text (cid, fid, seltext, pos0, "
            "pos1, owner, date) values (1, 1, ?, ?, ?, ?, "
            "'2026-12-23 10:00:00')", (seltext, pos0, pos1, coder))
    return ids(folder(), "code_text", "ctid")[-1]


def coding_rows():
    with database(folder()) as conn:
        return set(conn.execute("select * from code_text"))


# ---------------------------------------------------------------------------
# Later work in the text the undo would take away
# ---------------------------------------------------------------------------

class TestLaterWorkInTheEndOfTheText:

    def test_a_coding_and_a_note_made_since_in_the_added_text_refuse(
            self, project):
        """A coding and a note made since in the text a change added:
        undoing the change alone is refused, counted by table and by
        coder, with the later changes' receipts, and the list says why;
        undone in the same call as those later changes, the project is
        as it was before the change."""
        before = rows(project)
        added = set_text(file_text() + ADDED)
        ctid, coding = coded(CODED)
        anid, note = noted(NOTED)
        refused = unchanged_by(project, lambda: undo_preview(added))
        assert reasons(refused) == {undo.TEXT_DEPENDED_ON}
        found = refusal(refused, undo.TEXT_DEPENDED_ON)
        assert found["undo_receipt"] == added
        assert found["rows"] == {"code_text": 1, "annotation": 1}
        assert found["by_coder"] == dict(Counter([
            owner("code_text", "ctid", ctid),
            owner("annotation", "anid", anid)]))
        assert found["hidden_coder_rows"] == 0
        assert sorted(found["later_changes"]) == sorted([coding, note])
        listed = answer(server.undo_changes())
        entry = next(c for c in listed["changes"]
                     if c["undo_receipt"] == added)
        assert entry["can_be_undone"] is False
        assert [w["reason"] for w in entry["why_not"]] == [
            undo.TEXT_DEPENDED_ON]
        done = undo_run(added, coding, note)
        assert done["success"] is True, done
        assert rows(project) == before

    def test_a_coding_made_since_in_a_text_filled_from_none_refuses(
            self, project):
        """A change that gave a file a text where it had none (NULL): a
        coding made since in that text refuses the undo, which would
        leave the file no text at all."""
        start = file_text()
        execute(project, "update source set fulltext = NULL where id = 1")
        filled = set_text(start)
        _, coding = coded(QUOTE)
        refused = unchanged_by(project, lambda: undo_preview(filled))
        assert reasons(refused) == {undo.TEXT_DEPENDED_ON}
        found = refusal(refused, undo.TEXT_DEPENDED_ON)
        assert found["rows"] == {"code_text": 1}
        assert found["later_changes"] == [coding]

    def test_a_coding_past_the_end_in_the_windows_count_alone_refuses(
            self, project):
        """On a text whose lines end in "\\r\\n", a coding made since in
        the added text, placed as QualCoder's window places it, ends
        within the kept text's count of characters but past its count in
        the window: it refuses the undo."""
        execute(project, "update source set fulltext = ? where id = 1",
                (LINES,))
        added = set_text(LINES + "Rain fell.")
        window_end = len(LINES) - LINES.count("\r\n")
        planted(window_end, window_end + 2, "Ra")
        assert window_end + 2 <= len(LINES)
        refused = unchanged_by(project, lambda: undo_preview(added))
        assert reasons(refused) == {undo.TEXT_DEPENDED_ON}
        assert refusal(refused, undo.TEXT_DEPENDED_ON)["rows"] == {
            "code_text": 1}

    def test_a_coding_deleted_since_and_put_back_in_the_same_call_refuses(
            self, project):
        """A coding made since in the added text, then deleted: each
        change can be undone alone, but undoing the deletion in the same
        call as the change would put the coding back past the end of the
        text the undo leaves, so the call is refused."""
        added = set_text(file_text() + ADDED)
        ctid, coding = coded(CODED)
        deleted = answer(server.delete_coding(coding_id=ctid))
        removal = deleted.get("undo_receipt")
        assert removal, deleted
        assert "preview_token" in undo_preview(added)
        assert "preview_token" in undo_preview(removal)
        refused = unchanged_by(project,
                               lambda: undo_preview(added, removal))
        assert reasons(refused) == {undo.TEXT_DEPENDED_ON}
        found = refusal(refused, undo.TEXT_DEPENDED_ON)
        assert found["undo_receipt"] == added
        assert found["rows"] == {"code_text": 1}
        assert found["later_changes"] == [coding]

    def test_a_backup_unreadable_where_the_check_reads_it_refuses(
            self, project):
        """The change's backup is read for the codings that reach past
        the kept text; one whose table of codings cannot be read refuses
        the undo as its backup unreadable, not as an error."""
        added = set_text(file_text() + ADDED)
        coded(CODED)
        data = backup_of(added) / "data.qda"
        with closing(sqlite3.connect(str(data))) as conn:
            size = conn.execute("pragma page_size").fetchone()[0]
            root = conn.execute("select rootpage from sqlite_master "
                                "where name = 'code_text'").fetchone()[0]
        raw = bytearray(data.read_bytes())
        raw[(root - 1) * size:root * size] = b"\xab" * size
        data.write_bytes(bytes(raw))
        refused = unchanged_by(project, lambda: undo_preview(added))
        assert reasons(refused) == {undo.BACKUP_UNREADABLE}


# ---------------------------------------------------------------------------
# Work the undo leaves in place
# ---------------------------------------------------------------------------

class TestWorkTheUndoLeavesInPlace:

    def test_codings_in_the_kept_text_made_before_or_since_stay(
            self, project):
        """Codings in the text the undo keeps, one made before the change
        and two since, one of these ending at the kept text's last
        character: the change is undone and they stay as they are."""
        start = file_text()
        assert start.endswith("plant beans.")
        coded(QUOTE)
        added = set_text(start + ADDED)
        coded("Maria Lopez")
        coded("plant beans.")
        codings = coding_rows()
        done = undo_run(added)
        assert done["success"] is True, done
        assert file_text() == start
        assert coding_rows() == codings

    def test_a_run_that_pulled_back_a_coding_past_the_end_is_undone(
            self, project):
        """A coding whose end lay past the end of its file's text, which a
        pseudonymisation run lengthening the text pulled back inside it:
        undoing the run sets the text back and the coding back where it
        was, as the run's backup holds it."""
        start = file_text()
        end = len(start)
        ctid = planted(end - 6, end + 10, "beans.")
        _, receipt = a_run(mapping=[{"original": "Maria",
                                     "pseudonym": "Mariangela"}])
        assert len(file_text()) > end
        assert place("code_text", "ctid", ctid)[2] <= len(file_text())
        undone = undo_run(receipt)
        assert undone["success"] is True, undone
        assert file_text() == start
        assert place("code_text", "ctid", ctid) == (1, end - 6, end + 10)

    def test_a_case_link_the_change_moved_to_the_new_end_goes_back(
            self, project):
        """A case's link to the whole file, which the change moved to the
        end of the text it added, as a tool that adds to a file would:
        the undo sets it back with the text, so it is no obstacle."""
        start = file_text()
        made = answer(server.create_case(name="P1"))
        assert "error" not in made, made
        caseid = ids(project, "cases", "caseid", "name = 'P1'")[0]
        linked = answer(server.link_file_to_case(file_id=1, case_id=caseid))
        assert "error" not in linked, linked
        link = ids(project, "case_text", "id", f"caseid = {caseid}")[0]
        assert place("case_text", "id", link) == (1, 0, len(start))
        added = set_text(start + ADDED, case_link=caseid)
        assert place("case_text", "id", link) == (1, 0, len(start + ADDED))
        done = undo_run(added)
        assert done["success"] is True, done
        assert file_text() == start
        assert place("case_text", "id", link) == (1, 0, len(start))
