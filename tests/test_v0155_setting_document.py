# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: the document on the setting and the tool that adds to it.

add_to_setting_document keeps what the researcher tells the assistant in
passing about the setting of the study in a text file of its own, "The
setting, as told to the assistant.txt": the first entry creates it as
import_text_file creates a file, each entry goes at its end under a
heading with the date and time and whose words it holds, and a case's
link to the whole document grows with it. The tests follow the design's
"How it is checked" (DESIGN_0155_setting-document.md), its tests 4 to
18, each named after what it pins.
"""

import json
import logging
import re
import sqlite3
import time
from pathlib import Path

import pytest

import exegete.server as server
from exegete import database, undo
from exegete.database import (SETTING_DOCUMENT_MEMO, SETTING_DOCUMENT_NAME,
                              documents_clash_message)

from test_v014_server_wide import host_session, served_texts, text_of
from test_v0152_undo_record import (answer, make_project, record_files,
                                    receipt_of, server_state)  # noqa: F401
from test_v0152_undo_tool import (backups, database as project_database,
                                  execute, reasons, refusal, rows,
                                  undo_preview, undo_run)

NAME = SETTING_DOCUMENT_NAME
HEADING = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d, (in the researcher's "
                     r"own words:|the assistant's summary, agreed by the "
                     r"researcher:)")
FIRST = "The allotment society meets in the church hall on Thursdays."
SECOND = "Most plot holders have kept their plots for more than ten years."
NOTHING_ADDED = "Nothing was added."


@pytest.fixture
def project(tmp_path, server_state):
    return make_project(tmp_path / "projects")


def add(entry, words="researcher"):
    return answer(server.add_to_setting_document(entry=entry, words=words))


def added(entry, words="researcher"):
    """An entry added; its answer and its receipt."""
    text = server.add_to_setting_document(entry=entry, words=words)
    body = answer(text)
    assert body.get("success") is True, body
    return body, receipt_of(text)


def document(folder):
    """The document's row, as a dict, or None."""
    with project_database(folder) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("select * from source where name = ?",
                           (NAME,)).fetchone()
    return None if row is None else dict(row)


def text_of_file(folder, file_id):
    with project_database(folder) as conn:
        return conn.execute("select fulltext from source where id = ?",
                            (file_id,)).fetchone()[0]


def refused_and_unchanged(folder, call):
    """The call refused with "Nothing was added.", the project's rows and
    its backups unchanged; the refusal's words."""
    before, made = rows(folder), backups(folder)
    body = call()
    assert "error" in body and "success" not in body, body
    assert rows(folder) == before
    assert backups(folder) == made
    return body["error"]


def coded(file_id, passage, code="Trust"):
    """A passage of the file coded through a coding session; the
    coding's receipt."""
    sid = answer(server.start_coding_session(
        file_ids=[file_id], instruction="test"))["coding_session_id"]
    recorded = answer(server.record_suggestions(
        coding_session_id=sid, suggestions=[{
            "file_id": file_id, "code_name": code, "segment_text": passage,
            "reasoning": "stated", "reading": "explicit"}]))
    guids = [r["guid"] for r in recorded["recorded"]]
    server.update_suggestion_status(coding_session_id=sid, approve=guids)
    text = server.apply_codings(coding_session_id=sid)
    assert receipt_of(text), text
    return receipt_of(text)


def codings(folder, file_id):
    with project_database(folder) as conn:
        return conn.execute(
            "select ctid, pos0, pos1, seltext from code_text where fid = ? "
            "order by ctid", (file_id,)).fetchall()


def links(folder, file_id):
    with project_database(folder) as conn:
        return dict(conn.execute(
            "select id, pos1 from case_text where fid = ?", (file_id,)))


# ---------------------------------------------------------------------------
# The first entry, the next, and the links (tests 4 to 6)
# ---------------------------------------------------------------------------

class TestTheEntries:

    def test_4_the_first_entry_makes_the_row_an_import_makes(self, project):
        assert "error" not in answer(server.create_attribute_type(
            name="Site", applies_to="file"))
        made = backups(project)
        body, receipt = added(FIRST)
        assert body["created"] is True
        assert body["message"] == f"Started '{NAME}' with this entry."
        assert body["file_name"] == NAME
        assert HEADING.fullmatch(body["heading"])
        assert "researcher's own words" in body["heading"]
        assert body["entry_length"] == len(FIRST)
        assert body["case_links_extended"] == 0
        assert receipt and Path(body["backup_path"]).name in backups(
            project) - made
        # the answer gives no text of the entry
        assert "allotment" not in json.dumps(body)
        row = document(project)
        assert row["id"] == body["file_id"]
        assert row["fulltext"] == f"{body['heading']}\n{FIRST}\n"
        assert body["document_length"] == len(row["fulltext"])
        assert row["mediapath"] is None
        assert row["memo"] == SETTING_DOCUMENT_MEMO
        assert row["owner"] == "AI-Test"
        assert body["heading"].startswith(row["date"])
        # as import_text_file makes a row: the same columns left empty,
        # and a placeholder for the file attribute, under the same owner
        imported = answer(server.import_text_file(filename="int9.txt",
                                                  content="Notes."))
        with project_database(project) as conn:
            columns = [c[1] for c in conn.execute("pragma table_info(source)")]
            empty = {}
            for file_id in (row["id"], imported["file_id"]):
                values = conn.execute("select * from source where id = ?",
                                      (file_id,)).fetchone()
                empty[file_id] = {c for c, v in zip(columns, values)
                                  if v is None}
            placeholders = conn.execute(
                "select id, name, attr_type, value, owner from attribute "
                "where attr_type = 'file' and id in (?, ?) order by id",
                (row["id"], imported["file_id"])).fetchall()
        assert empty[row["id"]] == empty[imported["file_id"]]
        assert placeholders == [
            (row["id"], "Site", "file", "", "AI-Test"),
            (imported["file_id"], "Site", "file", "", "AI-Test")]

    def test_5_the_next_entry_goes_at_the_end(self, project):
        first, _ = added(FIRST)
        file_id = first["file_id"]
        earlier = text_of_file(project, file_id)
        # a coding and a note in the earlier text, one ending at its end,
        # as QualCoder's window would make them
        execute(project, "insert into code_text (cid, fid, seltext, pos0, "
                "pos1, owner, date, memo, important) values (1, ?, ?, ?, ?, "
                "'Researcher', '2026-12-24 10:00:00', '', 0)",
                (file_id, earlier[-9:], len(earlier) - 9, len(earlier)))
        start = earlier.index("church")
        execute(project, "insert into annotation (fid, pos0, pos1, memo, "
                "owner, date) values (?, ?, ?, 'The hall', 'Researcher', "
                "'2026-12-24 10:00:00')", (file_id, start, start + 6))
        coded_before = codings(project, file_id)
        with project_database(project) as conn:
            notes_before = conn.execute(
                "select anid, pos0, pos1 from annotation where fid = ?",
                (file_id,)).fetchall()
        second, _ = added(SECOND, "summary")
        assert second["created"] is False
        assert second["file_id"] == file_id
        assert second["message"] == f"Added an entry to '{NAME}'."
        assert "the assistant's summary" in second["heading"]
        text = text_of_file(project, file_id)
        assert text == f"{earlier}\n{second['heading']}\n{SECOND}\n"
        assert second["document_length"] == len(text)
        assert codings(project, file_id) == coded_before
        with project_database(project) as conn:
            assert conn.execute(
                "select anid, pos0, pos1 from annotation where fid = ?",
                (file_id,)).fetchall() == notes_before
            row = conn.execute("select memo, owner, date from source "
                               "where id = ?", (file_id,)).fetchone()
        assert row == (SETTING_DOCUMENT_MEMO, "AI-Test",
                       first["heading"][:19])

    def test_5_a_text_not_ending_its_line_takes_a_blank_line(self, project):
        first, _ = added(FIRST)
        file_id = first["file_id"]
        execute(project, "update source set fulltext = ? where id = ?",
                (f"{first['heading']}\n{FIRST} Edited.", file_id))
        second, _ = added(SECOND)
        assert text_of_file(project, file_id) == (
            f"{first['heading']}\n{FIRST} Edited.\n\n"
            f"{second['heading']}\n{SECOND}\n")

    def test_5_the_entry_is_stored_as_given_its_ends_evened(self, project):
        body, _ = added("\ufeff  Line one,\r\nline two.\rLine three.\n\n ")
        assert text_of_file(project, body["file_id"]) == (
            f"{body['heading']}\nLine one,\nline two.\nLine three.\n")
        assert body["entry_length"] == len("Line one,\nline two.\n"
                                           "Line three.")

    def test_6_links_to_the_whole_document_grow_with_it(self, project):
        first, _ = added(FIRST)
        file_id = first["file_id"]
        old = len(text_of_file(project, file_id))
        cases = {}
        for name in ("P1", "P2", "P3", "P4", "P5"):
            cases[name] = answer(server.create_case(name=name))["case"]["id"]
        spans = {"P1": (0, old), "P2": (0, old - 1), "P3": (0, old + 40),
                 "P4": (0, 10), "P5": (5, old)}
        made = {}
        for name, (pos0, pos1) in spans.items():
            execute(project, "insert into case_text (caseid, fid, pos0, "
                    "pos1, owner, date, memo) values (?, ?, ?, ?, "
                    "'Researcher', '2026-12-24 10:00:00', '')",
                    (cases[name], file_id, pos0, pos1))
            with project_database(project) as conn:
                made[name] = conn.execute(
                    "select max(id) from case_text").fetchone()[0]
        second, _ = added(SECOND)
        new = second["document_length"]
        grown = links(project, file_id)
        # both conventions of a whole-file link, and a span past the end,
        # which Exegete reads as whole too; the partial links stay
        assert grown[made["P1"]] == new
        assert grown[made["P2"]] == new - 1
        assert grown[made["P3"]] == new
        assert grown[made["P4"]] == 10
        assert grown[made["P5"]] == old
        assert second["case_links_extended"] == 3
        # a link grown is the link link_file_to_case finds as made
        again = answer(server.link_file_to_case(file_id=file_id,
                                                case_name="P1"))
        assert "already linked" in again["error"]


# ---------------------------------------------------------------------------
# The refusals (tests 7 and 8)
# ---------------------------------------------------------------------------

class TestTheRefusals:

    def test_7_words_missing_empty_or_another_word_is_refused(
            self, project):
        before, made = rows(project), backups(project)
        result = host_session(lambda client: client.call_tool(
            "add_to_setting_document", {"entry": FIRST}))
        assert result.isError and "words" in text_of(result)
        assert rows(project) == before and backups(project) == made
        for words in ("", "mine", None, 1):
            error = refused_and_unchanged(project, lambda: answer(
                server.add_to_setting_document(entry=FIRST, words=words)))
            assert error == database.SETTING_WORDS_REFUSAL
            assert error.endswith(NOTHING_ADDED)
        # the word in either case, with spaces round it, is read
        body, _ = added(FIRST, " Summary ")
        assert "the assistant's summary" in body["heading"]

    @pytest.mark.parametrize("entry, words", [
        pytest.param(" \n\t\r\n ", database.SETTING_EMPTY_REFUSAL,
                     id="empty"),
        pytest.param("\ufeff", database.SETTING_EMPTY_REFUSAL,
                     id="a byte-order mark alone"),
        pytest.param("x" * (database.MAX_TEXT_CONTENT_LENGTH + 1),
                     database.SETTING_ENTRY_TOO_LONG_REFUSAL,
                     id="past 1,000,000 characters"),
        pytest.param("Half a pair \ud83c here.",
                     database.SETTING_SURROGATE_REFUSAL,
                     id="an unpaired surrogate"),
        pytest.param("The gate is green \U0001F331 again.",
                     database.SETTING_WIDE_CHARACTER_REFUSAL,
                     id="a character past U+FFFF")])
    def test_8_an_entry_that_cannot_be_stored_is_refused(
            self, project, entry, words):
        assert refused_and_unchanged(project, lambda: add(entry)) == words
        assert words.endswith(NOTHING_ADDED)
        assert document(project) is None

    def test_8_a_document_that_would_pass_the_limit_is_refused(
            self, project):
        filler = "x" * (database.MAX_TEXT_CONTENT_LENGTH - 60)
        execute(project, "insert into source (name, fulltext, mediapath, "
                "memo, owner, date) values (?, ?, null, '', 'Researcher', "
                "'2026-12-24 10:00:00')", (NAME, filler))
        error = refused_and_unchanged(project, lambda: add(FIRST))
        assert error == database.SETTING_DOCUMENT_FULL_REFUSAL
        assert "rename_file" in error and error.endswith(NOTHING_ADDED)

    @pytest.mark.parametrize("mediapath", [
        f"/docs/{NAME}", f"docs:/elsewhere/{NAME}", "/audio/visit.m4a"])
    def test_8_a_file_of_that_name_with_a_stored_path_is_refused(
            self, project, mediapath):
        execute(project, "insert into source (name, fulltext, mediapath, "
                "memo, owner, date) values (?, 'Text', ?, '', 'Researcher', "
                "'2026-12-24 10:00:00')", (NAME, mediapath))
        error = refused_and_unchanged(project, lambda: add(FIRST))
        assert error == database.SETTING_NOT_ADDED_TO_REFUSAL
        assert "an imported document whose original is kept" in error
        assert error.endswith(NOTHING_ADDED)

    def test_8_a_clash_in_the_documents_folder_is_refused(self, project):
        documents = Path(project) / "documents"
        documents.mkdir(exist_ok=True)
        held = "the setting, as told to the assistant.TXT"
        (documents / held).write_text("Another file.", encoding="utf-8")
        error = refused_and_unchanged(project, lambda: add(FIRST))
        assert error == (documents_clash_message(NAME, held) + " "
                         + NOTHING_ADDED)
        assert document(project) is None

    def test_8_a_row_with_neither_text_nor_path_is_taken_as_empty(
            self, project):
        execute(project, "insert into source (name, fulltext, mediapath, "
                "memo, owner, date) values (?, null, null, 'Mine', "
                "'Researcher', '2026-12-24 10:00:00')", (NAME,))
        body, _ = added(FIRST)
        assert body["created"] is False
        row = document(project)
        assert row["fulltext"] == f"{body['heading']}\n{FIRST}\n"
        assert (row["memo"], row["owner"], row["date"]) == (
            "Mine", "Researcher", "2026-12-24 10:00:00")

    def test_8_the_same_entry_again_under_the_same_heading_is_refused(
            self, project):
        """A call whose answer never came back, made again, stores the
        entry once."""
        added(FIRST)
        error = refused_and_unchanged(project, lambda: add(FIRST))
        assert error == database.SETTING_REPEATED_REFUSAL
        assert error.endswith(NOTHING_ADDED)
        # the same words as a summary, or after another entry, go in
        body, _ = added(FIRST, "summary")
        assert body["created"] is False
        added(SECOND)
        added(FIRST)


# ---------------------------------------------------------------------------
# A renamed document, and the undo (tests 9, 10, 15 and 16)
# ---------------------------------------------------------------------------

class TestRenamedAndUndone:

    def test_9_after_a_rename_the_next_entry_starts_a_new_document(
            self, project):
        first, _ = added(FIRST)
        renamed = answer(server.rename_file(
            file_id=first["file_id"], new_name="The setting, part one.txt"))
        assert "error" not in renamed, renamed
        kept = text_of_file(project, first["file_id"])
        second, _ = added(SECOND)
        assert second["created"] is True
        assert second["file_id"] != first["file_id"]
        assert text_of_file(project, first["file_id"]) == kept
        assert document(project)["fulltext"] == (
            f"{second['heading']}\n{SECOND}\n")

    def test_10_undoing_the_creation_under_a_coding_is_refused(
            self, project):
        first, created = added(FIRST)
        coded(first["file_id"], "in the church hall on Thursdays")
        refused = undo_preview(created)
        assert reasons(refused) == {undo.DEPENDED_ON}
        assert document(project) is not None

    def test_15_an_entry_is_undone_with_its_grown_links(self, project):
        first, _ = added(FIRST)
        file_id = first["file_id"]
        earlier = text_of_file(project, file_id)
        assert "error" not in answer(server.create_case(name="P1"))
        assert "error" not in answer(server.link_file_to_case(
            file_id=file_id, case_name="P1"))
        coded(file_id, "in the church hall on Thursdays")
        coded_before = codings(project, file_id)
        linked_before = links(project, file_id)
        second, receipt = added(SECOND)
        assert second["case_links_extended"] == 1
        # the link grew with the entry, so the undo has a growth to take
        # back (review, round 1: without this, the test held when an
        # entry grew no link)
        assert linked_before == {link: len(earlier) for link in linked_before}
        assert links(project, file_id) == {
            link: second["document_length"] for link in linked_before}
        done = undo_run(receipt)
        assert done.get("success") is True, done
        assert text_of_file(project, file_id) == earlier
        assert links(project, file_id) == linked_before
        assert codings(project, file_id) == coded_before

    def test_16_an_earlier_coding_is_undone_with_the_entry_after_it(
            self, project):
        first, _ = added(FIRST)
        file_id = first["file_id"]
        earlier = text_of_file(project, file_id)
        coding = coded(file_id, "in the church hall on Thursdays")
        _, entry = added(SECOND)
        refused = undo_preview(coding)
        assert reasons(refused) == {undo.TEXT_CHANGED}
        assert "the document on the setting" in refusal(
            refused, undo.TEXT_CHANGED)["message"]
        done = undo_run(coding, entry)
        assert done.get("success") is True, done
        assert text_of_file(project, file_id) == earlier
        assert codings(project, file_id) == []


# ---------------------------------------------------------------------------
# A recorded suggestion, privacy, the lock, the text read under the lock
# (tests 11 to 14)
# ---------------------------------------------------------------------------

class TestAroundTheWrite:

    def test_11_a_suggestion_recorded_before_an_entry_still_applies(
            self, project):
        first, _ = added(FIRST)
        file_id = first["file_id"]
        passage = "in the church hall on Thursdays"
        sid = answer(server.start_coding_session(
            file_ids=[file_id], instruction="test"))["coding_session_id"]
        recorded = answer(server.record_suggestions(
            coding_session_id=sid, suggestions=[{
                "file_id": file_id, "code_name": "Trust",
                "segment_text": passage, "reasoning": "stated",
                "reading": "explicit"}]))
        server.update_suggestion_status(
            coding_session_id=sid,
            approve=[r["guid"] for r in recorded["recorded"]])
        added(SECOND)
        applied = server.apply_codings(coding_session_id=sid)
        assert receipt_of(applied), applied
        text = text_of_file(project, file_id)
        [(_, pos0, pos1, seltext)] = codings(project, file_id)
        assert seltext == passage == text[pos0:pos1]

    def test_12_a_name_in_an_entry_reaches_no_log_line_or_record(
            self, project, caplog):
        planted = "Zebedee Quillfeather"
        caplog.set_level(logging.DEBUG)
        before = set(record_files())
        body, receipt = added(f"{planted} keeps the keys to the gate.")
        assert planted not in json.dumps(body)
        for record in caplog.records:
            line = record.getMessage()
            for word in (planted, *planted.split()):
                assert word.lower() not in line.lower(), line
        [new] = set(record_files()) - before
        assert new == receipt
        kept = record_files()[receipt].read_text(encoding="ascii")
        for word in (planted, *planted.split()):
            assert word.lower() not in kept.lower()

    def test_12_a_database_error_gives_its_kind_and_no_text(self, project,
                                                           caplog):
        # SQLite's message can hold a value, as a trigger's message does
        # here: the answer and the log give the kind of error only
        planted = "Zebedee Quillfeather"
        execute(project, "create trigger leak before insert on source begin "
                f"select raise(abort, '{planted} keeps the keys'); end")
        caplog.set_level(logging.DEBUG)
        body = add(f"{planted} keeps the keys to the gate.")
        assert "error" in body and "success" not in body, body
        logged = caplog.text + "\n".join(r.getMessage()
                                         for r in caplog.records)
        for word in planted.split():
            assert word not in json.dumps(body), body
            assert word not in logged, logged
        assert document(project) is None

    def test_13_refused_while_the_project_lock_file_is_active(self, project):
        lock = Path(project) / "project_in_use.lock"
        lock.write_text(f"someone\n{time.time()}\n", encoding="utf-8")
        try:
            before, made = rows(project), backups(project)
            body = add(FIRST)
            assert "error" in body and "QualCoder" in body["error"], body
            assert rows(project) == before and backups(project) == made
        finally:
            lock.unlink()
        assert document(project) is None

    def test_14_a_change_made_before_the_lock_is_kept(self, project,
                                                       monkeypatch):
        first, _ = added(FIRST)
        file_id = first["file_id"]
        gate = server._write_gate_error

        def qualcoder_saves_first():
            # another program adds to the text after Exegete's first
            # checks and before its write lock
            execute(project, "update source set fulltext = fulltext || ? "
                    "where id = ?", ("Added in QualCoder.\n", file_id))
            return gate()

        monkeypatch.setattr(server, "_write_gate_error",
                            qualcoder_saves_first)
        second, _ = added(SECOND)
        assert text_of_file(project, file_id) == (
            f"{first['heading']}\n{FIRST}\nAdded in QualCoder.\n\n"
            f"{second['heading']}\n{SECOND}\n")

    def test_a_reading_copy_of_the_earlier_text_is_forgotten(self, project):
        """Review, round 1: the copy a reading wrote before an entry holds
        the earlier text, so the entry removes it after its commit, as
        rename_file and pseudonymise_source remove a file's copies."""
        from exegete import reading_folder
        first, _ = added(FIRST)
        file_id = first["file_id"]
        server.open_file_for_reading(file_id=file_id)
        folder = reading_folder.file_folder(project, file_id)
        assert folder.is_dir() and any(folder.iterdir())
        added(SECOND)
        assert not folder.exists()


# ---------------------------------------------------------------------------
# The tool sets, the documents and the served texts (tests 17 and 18)
# ---------------------------------------------------------------------------

REPO = Path(__file__).resolve().parent.parent

TOOLS_ENTRY = (
    "- `add_to_setting_document(entry, words)` - **Writes to the database** "
    "- Add a dated entry to \"The setting, as told to the assistant.txt\", "
    "the project's document on the setting: a text file of its own for "
    "what the researcher tells the assistant about the setting, kept apart "
    "from interviews and field notes, read, searched and coded like any "
    "other file. The first entry creates it; each entry says whether it "
    "holds the researcher's own words or the assistant's summary that they "
    "agreed; codings and notes in it keep their places.")


def _listed(mode):
    """The tools a host lists in this set (the registry is put back
    after each test by conftest's fixture)."""
    server._apply_toolset(mode)
    return {t.name for t in host_session(
        lambda client: client.list_tools()).tools}


def test_17_in_the_full_set_only_with_its_entry_and_counts():
    full, core = _listed("full"), _listed("core")
    assert "add_to_setting_document" in full
    assert "add_to_setting_document" not in core
    assert "add_to_setting_document" not in server.CORE_TOOLSET
    tools_md = (REPO / "TOOLS.md").read_text(encoding="utf-8")
    assert TOOLS_ENTRY in tools_md
    assert f"registers {len(full)} tools" in " ".join(tools_md.split())


STORING = ("You should offer to store any spontaneous offering of "
           "circumstantial knowledge in a document of its own that becomes "
           "part of the corpus. These notes should not be confused or mixed "
           "up with notes that were collected in the field.")
BULLET = ("- When the researcher tells you something about the setting of "
          "the study in passing, offer to keep it in the project's document "
          "on the setting with add_to_setting_document, and add it only "
          "when they agree to the entry as it will be stored.")


def _flat(text):
    return " ".join(text.split())


def test_18_the_served_texts_hold_the_new_words():
    server._apply_toolset("full")
    brief = _flat(server.read_brief())
    assert STORING in brief
    assert "It should not be confused" not in brief
    assert BULLET in brief
    assert ("set aside what comes from it in searches and counts."
            in brief)
    import_text = _flat(server.mcp._tool_manager._tools[
        "import_text_file"].description)
    assert ("For what the researcher tells you in passing about the "
            "setting, use add_to_setting_document, which keeps it in one "
            "document of its own.") in import_text
    changed = server.UNDO_REFUSAL_TEXTS[undo.TEXT_CHANGED]
    assert ("or an entry was added to the document on the setting, so this "
            "change cannot be undone on its own.") in changed
    assert ("undoing them first lets this one be undone, and an entry can "
            "also be undone in the same call") in changed
    assert "the places the change recorded no longer hold" not in changed


def test_18_the_small_set_marks_the_tool_it_leaves_out():
    """In the small set the full brief, served as a resource, names the
    tool as one that set leaves out; read_brief's short form is as it
    was."""
    server._apply_toolset("core")
    marked = server._brief()
    assert "add_to_setting_document" + server.NOT_IN_THIS_TOOL_SET in marked
    assert "add_to_setting_document" not in server.read_brief()


def _what_the_changelog_says_of_the_small_set():
    """The sentences on the small tool set in the changelog's bullets
    that name the tool: in this piece's fragment, or in the CHANGELOG
    once a release has gathered the fragment."""
    fragment = REPO / "changelog.d" / "setting-document.md"
    text = (fragment if fragment.exists()
            else REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    bullets = [_flat(bullet) for bullet in re.split(r"\n- ", text)
               if "`add_to_setting_document`" in bullet]
    return [sentence for bullet in bullets
            for sentence in re.split(r"(?<=\.)\s+", bullet)
            if "small set" in sentence or "small tool set" in sentence]


def test_18_the_changelog_says_what_the_small_set_does_with_a_remark():
    """Review, round 1 (its major): the changelog said that in the small
    set the assistant tells the researcher that such a remark cannot be
    kept from there. Nothing that set serves asks for it: the opening
    text, read_brief's short form and the set's descriptions say nothing
    of the tool or the document, and the brief's bullet that does is
    served there only in the full brief, as a resource that no text
    there names. The changelog says what holds: the assistant is not
    asked to offer, and such a remark stays in the conversation."""
    texts, registered = served_texts("core")
    assert "add_to_setting_document" not in registered
    server._apply_toolset("core")
    texts["read_brief's answer"] = server.read_brief()
    full_brief = "resource exegete://guidance/brief"
    naming = {where for where, text in texts.items()
              if "add_to_setting_document" in text
              or "document on the setting" in _flat(text)}
    assert naming == {full_brief}
    assert [where for where, text in texts.items()
            if "guidance/brief" in text] == []
    said = _what_the_changelog_says_of_the_small_set()
    assert said
    for sentence in said:
        assert "stays in the conversation" in sentence, sentence
        assert not re.search(r"\bassistant (tells|says)\b", sentence), \
            sentence
