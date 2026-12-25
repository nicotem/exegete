# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: the researcher can turn the reading labels off for a project.

The owner's choice of 17 December 2026: a researcher can turn the labels
off for a project; the assistant then records its suggestions without a
label, nothing about a label is written in the codings' memos, and
Exegete refuses no suggestion for lacking one; with labels on, which
stays the default, a suggestion that has lost its label is refused until
it is labelled again. What this file pins:

- the writer, `store_reading_labels`: the key written as a JSON boolean,
  every other key kept, the list of earlier AI coder names never rebuilt,
  trimmed or dropped, names joining it only where they must before the
  earlier file is marked, and refused where they would join a list that
  could not be read;
- the reader: off only for JSON false, and on for a newer format;
- set_project_reading_labels: its refusals, each in words of its own,
  nothing written; the first call on a configured project; the same
  value twice; the lock file; a mark that fails, named without a path;
- the coding loop while the labels are off;
- an approval given while they are off, refused once they are on until
  the researcher decides again;
- what else shows the label: while the labels are off,
  get_coding_session_info and a session's REFI-QDA export give no
  reading, a project's export its memos as they are; the setting in
  select_project's and get_current_project's answers; the note of a
  restore that changes it; the name setter's warning when it puts an
  unreadable exegete.json aside; the help.
"""

import json
import logging
import os
import stat
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

import exegete.server as server
from exegete import database, preview_tokens, private_files
from exegete import project_settings as ps
from exegete import sessions, texts
from exegete.database import DICTATED_MARKS, QUALCODER_LOCK_FILENAME
from exegete.refi_export import NAMESPACE
from exegete.sessions import (KEPT_IN_PROJECT, KEPT_ON_THIS_COMPUTER,
                              SessionManager, reading_in_words)

from test_v014_coding_loop import (COPE, EXPLICIT, STRESSED, call, item,
                                   jcall, new_session, on_this_computer,
                                   record, rows, session_file)
from test_v0152_undo_record import receipt_of
from test_v0154_session_marks import elsewhere
from test_v0154_sessions_with_project import undo_run
from test_v0155_reading_required import (AI_CODER, apply, as_json, backups,
                                         codings, decide, refused_for,
                                         review_line)
from tests.conftest import sandboxed_session_manager

NEW = ps.SIDECAR_NAME
OLD = ps.OLD_SIDECAR_NAME
POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32",
                                reason="POSIX permissions and links")
# An entry the read refuses ("#####" is the pseudonymiser's marker), so
# that the whole list of earlier names is dropped by the read
DAMAGED_ENTRY = {"name": "Ann #####"}


def old_file(folder, name="Earlier Name", history=None, version=1,
             **extra):
    """The earlier file as qualcoder-mcp 0.12 to 0.14 wrote it, or, with
    version 2 and `moved_to`, as Exegete marks it."""
    entry = {"name": name, "set_at": "2026-09-01T10:00:00+01:00",
             "note": "", "host_declaration": None}
    data = {"format": "qualcoder-mcp-project", "format_version": version,
            "written_by": "qualcoder-mcp 0.14.0a0",
            "updated": entry["set_at"], "ai_coder_name": entry,
            "ai_coder_name_history": [entry] if history is None else history}
    data.update(extra)
    path = Path(folder) / OLD
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def as_0140_reads(path):
    """What qualcoder-mcp 0.12 to 0.14 conclude from the earlier file:
    they refuse a format version above 1."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return "newer_format" if data["format_version"] > 1 else "writable"


def stored(folder, name=NEW):
    """A settings file's JSON, as the file holds it."""
    return json.loads((Path(folder) / name).read_text(encoding="utf-8"))


def rewrite(folder, data, name=NEW):
    (Path(folder) / name).write_text(json.dumps(data, indent=2),
                                     encoding="utf-8")


def files(folder):
    """Every file in the folder, with its bytes."""
    return {p.name: p.read_bytes() for p in Path(folder).iterdir()
            if p.is_file() and not p.is_symlink()}


def damage_the_list(folder, value):
    """exegete.json's list of earlier names made one the read drops."""
    data = stored(folder)
    data["ai_coder_name_history"] = value
    rewrite(folder, data)
    assert ps.read_sidecar(folder).history_dropped is True
    return value


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "Study.qda"
    f.mkdir()
    (f / "data.qda").write_bytes(b"")
    return f


def labels(use):
    return json.loads(server.set_project_reading_labels(use))


# ---------------------------------------------------------------------------
# The writer
# ---------------------------------------------------------------------------

class TestTheWriter:

    def test_no_file_writes_both_files(self, folder):
        # exegete.json with the labels off and no name, and the earlier
        # file already marked, holding no name, as after a first name
        earlier = ps.store_reading_labels(folder, False)
        assert earlier.status == ps.EARLIER_CREATED
        assert sorted(p.name for p in folder.iterdir()) == \
            sorted(["data.qda", NEW, OLD])
        data = stored(folder)
        assert data["reading_labels"] is False
        assert "ai_coder_name" not in data
        state = ps.read_sidecar(folder)
        assert (state.status, state.name, state.history,
                state.reading_labels) == (ps.SIDECAR_UNSET, None, [], False)
        marker = stored(folder, OLD)
        assert marker == {"format": "qualcoder-mcp-project",
                          "format_version": 2, "moved_to": NEW,
                          "written_by": marker["written_by"]}
        assert as_0140_reads(folder / OLD) == "newer_format"
        ps.store_reading_labels(folder, True)
        assert stored(folder)["reading_labels"] is True
        assert ps.read_sidecar(folder).reading_labels is True

    def test_a_name_set_and_every_other_key_are_kept(self, folder):
        ps.store_ai_coder_name(folder, "Model One")
        ps.store_ai_coder_name(folder, "Model Two", note="the second")
        data = stored(folder)
        # a key inside an entry the read drops: a list rebuilt from what
        # the read gives would lose it
        data["ai_coder_name_history"][0]["kept"] = "as written"
        data["a_researchers_own_key"] = {"kept": ["as", "it", "is"]}
        rewrite(folder, data)
        before = ps.read_sidecar(folder)
        for on in (False, True, False):
            ps.store_reading_labels(folder, on)
            after = stored(folder)
            assert after["reading_labels"] is on
            for key in ("ai_coder_name", "ai_coder_name_history", "updated",
                        "a_researchers_own_key"):
                assert after[key] == data[key], key
            state = ps.read_sidecar(folder)
            assert (state.status, state.name, state.entry, state.history) \
                == (before.status, before.name, before.entry, before.history)
            assert state.reading_labels is on

    def test_an_unmarked_earlier_file_alone_is_moved_and_marked(self,
                                                                 folder):
        path = old_file(folder, name="Before")
        entry = stored(folder, OLD)["ai_coder_name"]
        earlier = ps.store_reading_labels(folder, False)
        assert earlier.status == ps.EARLIER_MARKED
        assert earlier.names_added == ()
        state = ps.read_sidecar(folder)
        assert state.path == folder / NEW
        assert (state.status, state.name, state.reading_labels) == \
            (ps.SIDECAR_SET, "Before", False)
        # its name still current, and nothing joined the list
        assert stored(folder)["ai_coder_name"] == entry
        assert stored(folder)["ai_coder_name_history"] == [entry]
        assert as_0140_reads(path) == "newer_format"

    def test_the_moved_name_joins_a_list_that_lacks_it(self, folder):
        # a hand-edited earlier file alone whose list lacks its current
        # name (the review, round 1, row 8): the name stays current and
        # joins the list, as at the name writer's move, so that the next
        # name change keeps it among the project's AI coder names
        older = {"name": "Older", "set_at": "2026-08-01T10:00:00+01:00",
                 "note": "", "host_declaration": None}
        old_file(folder, name="Before", history=[older])
        entry = stored(folder, OLD)["ai_coder_name"]
        earlier = ps.store_reading_labels(folder, False)
        assert earlier.status == ps.EARLIER_MARKED
        data = stored(folder)
        assert data["ai_coder_name"] == entry
        assert data["ai_coder_name_history"] == [older, entry]
        ps.store_ai_coder_name(folder, "After")
        assert [e["name"] for e in ps.read_sidecar(folder).history] == \
            ["Older", "Before", "After"]
        assert ps.ai_coder_names_for_project(folder, environ={})[:3] == \
            ("After", "Older", "Before")

    @pytest.mark.parametrize("listed", [True, False])
    def test_a_marked_earlier_file_alone_gives_its_name_to_the_list(
            self, folder, listed):
        # exegete.json lost after the move: the name the marked file holds
        # joins the list, never to come back as the current name
        entry = {"name": "Held", "set_at": "2026-09-01T10:00:00+01:00",
                 "note": "", "host_declaration": None}
        path = old_file(folder, name="Held",
                        history=[entry] if listed else [], version=2,
                        moved_to=NEW)
        marked = path.read_bytes()
        ps.store_reading_labels(folder, False)
        data = stored(folder)
        assert "ai_coder_name" not in data and "moved_to" not in data
        assert [e["name"] for e in data["ai_coder_name_history"]] == ["Held"]
        state = ps.read_sidecar(folder)
        assert (state.status, state.name, state.reading_labels) == \
            (ps.SIDECAR_UNSET, None, False)
        assert [e["name"] for e in state.history] == ["Held"]
        assert path.read_bytes() == marked

    def test_names_an_older_copy_wrote_beside_join_the_list(self, folder):
        ps.store_ai_coder_name(folder, "Exegete Name")
        data = stored(folder)
        data["ai_coder_name_history"][0]["kept"] = "as written"
        rewrite(folder, data)
        old_file(folder, name="Written By 0.14")
        earlier = ps.store_reading_labels(folder, False)
        assert earlier.status == ps.EARLIER_MARKED
        assert earlier.names_added == ("Written By 0.14",)
        after = stored(folder)
        assert after["ai_coder_name"] == data["ai_coder_name"]
        # each entry already there kept as written, the new one after it
        assert after["ai_coder_name_history"][:-1] == \
            data["ai_coder_name_history"]
        assert after["ai_coder_name_history"][-1]["name"] == \
            "Written By 0.14"
        assert [e["name"] for e in ps.read_sidecar(folder).history] == \
            ["Exegete Name", "Written By 0.14"]
        assert as_0140_reads(folder / OLD) == "newer_format"

    @pytest.mark.parametrize("damaged", [[DAMAGED_ENTRY], "Model One"],
                             ids=["an entry", "not a list"])
    def test_a_list_that_could_not_be_read_alone_is_kept(self, folder,
                                                         damaged):
        ps.store_ai_coder_name(folder, "Model One")
        damage_the_list(folder, damaged)
        for on in (False, True):
            ps.store_reading_labels(folder, on)
            assert stored(folder)["ai_coder_name_history"] == damaged
            state = ps.read_sidecar(folder)
            assert state.history_dropped is True
            assert state.reading_labels is on

    @pytest.mark.parametrize("damaged", [[DAMAGED_ENTRY], "Model One"],
                             ids=["an entry", "not a list"])
    def test_names_beside_a_list_that_could_not_be_read_are_refused(
            self, folder, damaged):
        ps.store_ai_coder_name(folder, "Exegete Name")
        damage_the_list(folder, damaged)
        old_file(folder, name="Written By 0.14")
        before = files(folder)
        with pytest.raises(ps.SidecarWriteError) as refused:
            ps.store_reading_labels(folder, False)
        assert str(refused.value) == ps.labels_message(
            ps.LABELS_HISTORY_UNREADABLE, folder / NEW)
        assert files(folder) == before

    def test_a_held_name_and_a_list_that_could_not_be_read_are_refused(
            self, folder):
        path = old_file(folder, name="Held", history=[DAMAGED_ENTRY],
                        version=2, moved_to=NEW)
        assert ps.read_sidecar(folder).history_dropped is True
        before = files(folder)
        with pytest.raises(ps.SidecarWriteError) as refused:
            ps.store_reading_labels(folder, False)
        assert str(refused.value) == ps.labels_message(
            ps.LABELS_HISTORY_UNREADABLE, path)
        assert files(folder) == before

    @pytest.mark.parametrize("damaged", [[DAMAGED_ENTRY], "Model One"],
                             ids=["an entry", "not a list"])
    def test_a_moved_name_and_a_list_that_could_not_be_read_are_refused(
            self, folder, damaged):
        # an unmarked earlier file alone (the review, round 1, row 8): its
        # name would have to join the list for the next name change to
        # keep it, and a damaged list cannot take it
        path = old_file(folder, name="Before", history=damaged)
        assert ps.read_sidecar(folder).history_dropped is True
        before = files(folder)
        with pytest.raises(ps.SidecarWriteError) as refused:
            ps.store_reading_labels(folder, False)
        assert str(refused.value) == ps.labels_message(
            ps.LABELS_HISTORY_UNREADABLE, path)
        assert files(folder) == before

    def test_a_file_at_the_name_writers_limit_loses_nothing(self, folder):
        for i in range(110):
            ps.store_ai_coder_name(folder, f"Model {i}", note="n" * 500)
        path = folder / NEW
        # the name writer trimmed the list to its limit
        assert len(path.read_bytes()) <= ps.SIDECAR_WRITE_MAX_BYTES
        assert len(ps.read_sidecar(folder).history) < 110
        # and a key of the researcher's, which it keeps, fills the file to
        # the byte, so that the setting takes it past that limit
        data = stored(folder)
        data["padding"] = ""

        def encoded(d):
            return json.dumps(d, ensure_ascii=False,
                              indent=2).encode("utf-8")

        while len(encoded(data)) > ps.SIDECAR_WRITE_MAX_BYTES:
            data["ai_coder_name_history"] = data["ai_coder_name_history"][1:]
        data["padding"] = "x" * (ps.SIDECAR_WRITE_MAX_BYTES
                                 - len(encoded(data)))
        path.write_bytes(encoded(data))
        size = len(path.read_bytes())
        assert size == ps.SIDECAR_WRITE_MAX_BYTES
        before = ps.read_sidecar(folder)
        ps.store_reading_labels(folder, False)
        assert len(path.read_bytes()) > ps.SIDECAR_WRITE_MAX_BYTES
        assert stored(folder)["padding"] == data["padding"]
        assert stored(folder)["ai_coder_name_history"] == \
            data["ai_coder_name_history"]
        after = ps.read_sidecar(folder)
        assert (after.status, after.name, after.history,
                after.reading_labels) == (before.status, before.name,
                                          before.history, False)

    def test_a_file_twenty_bytes_under_the_read_limit_is_refused(self,
                                                                 folder):
        ps.store_ai_coder_name(folder, "Model One")
        data = stored(folder)
        data["padding"] = ""

        def encoded(d):
            return json.dumps(d, ensure_ascii=False,
                              indent=2).encode("utf-8")

        data["padding"] = "x" * (ps.SIDECAR_READ_MAX_BYTES - 20
                                 - len(encoded(data)))
        path = folder / NEW
        path.write_bytes(encoded(data))
        assert len(path.read_bytes()) == ps.SIDECAR_READ_MAX_BYTES - 20
        assert ps.read_sidecar(folder).status == ps.SIDECAR_SET
        before = files(folder)
        with pytest.raises(ps.SidecarWriteError) as refused:
            ps.store_reading_labels(folder, False)
        assert str(refused.value) == ps.labels_message(ps.LABELS_OVERSIZED,
                                                       path)
        assert files(folder) == before


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------

MISSING = object()


@pytest.mark.parametrize("value, on", [
    (MISSING, True), ("false", True), (0, True), (None, True),
    (True, True), (False, False)])
def test_the_labels_are_off_only_for_json_false(folder, value, on):
    ps.store_ai_coder_name(folder, "Model One")
    data = stored(folder)
    if value is not MISSING:
        data["reading_labels"] = value
    rewrite(folder, data)
    state = ps.read_sidecar(folder)
    assert state.status == ps.SIDECAR_SET
    assert state.reading_labels is on


def test_the_labels_are_on_with_no_file_an_unreadable_or_a_newer_one(
        folder):
    assert ps.read_sidecar(folder).reading_labels is True
    (folder / NEW).write_text("{not json", encoding="utf-8")
    assert ps.read_sidecar(folder).status == ps.SIDECAR_UNREADABLE
    assert ps.read_sidecar(folder).reading_labels is True
    (folder / NEW).unlink()
    ps.store_ai_coder_name(folder, "Model One")
    data = stored(folder)
    data["format_version"] = 99
    data["reading_labels"] = False
    rewrite(folder, data)
    state = ps.read_sidecar(folder)
    assert state.status == ps.SIDECAR_NEWER_FORMAT
    assert state.reading_labels is True


# ---------------------------------------------------------------------------
# The tool's refusals: nothing written
# ---------------------------------------------------------------------------

@pytest.fixture
def project(setup_server, qualcoder_db_path):
    """The fixture project, selected, its AI coder name set."""
    return Path(qualcoder_db_path)


def _name_messages():
    """The openings of every message written for the AI coder name."""
    found = [v for k, v in vars(ps).items()
             if isinstance(v, str) and len(v) > 60
             and k.lstrip("_").isupper() and not k.startswith("LABELS_")]
    found.append("The AI coder name could not be stored with the project")
    return [text.split("{")[0][:50] for text in found]


class TestTheToolsRefusals:

    def test_no_project(self, setup_server, monkeypatch):
        for name in ("EXEGETE_PROJECT_PATH", "QUALCODER_PROJECT_PATH"):
            monkeypatch.delenv(name, raising=False)
        server.db.close()
        server.db = None
        server.current_project_path = None
        assert labels(False) == {"error": server._no_project_message()}

    @POSIX_ONLY
    def test_a_folder_that_is_not_writable(self, project):
        before = files(project)
        original = stat.S_IMODE(os.stat(project).st_mode)
        os.chmod(project, 0o500)
        try:
            answer = labels(False)
            # the value it already has is answered, not refused
            unchanged = labels(True)
        finally:
            os.chmod(project, original)
        assert answer == {"error": ps.LABELS_READ_ONLY_FOLDER}
        assert unchanged["success"] is True and unchanged["changed"] is False
        assert files(project) == before

    def test_an_unreadable_file(self, project):
        (project / NEW).write_text("{not json", encoding="utf-8")
        before = files(project)
        assert labels(False) == {"error": ps.labels_message(
            ps.LABELS_UNREADABLE, project / NEW)}
        assert files(project) == before

    @POSIX_ONLY
    def test_a_linked_file(self, project, tmp_path):
        outside = tmp_path / "elsewhere.json"
        outside.write_bytes((project / NEW).read_bytes())
        (project / NEW).unlink()
        (project / NEW).symlink_to(outside)
        linked = outside.read_bytes()
        before, listing = files(project), sorted(os.listdir(project))
        assert labels(False) == {"error": ps.labels_message(
            ps.LABELS_UNREADABLE, project / NEW)}
        assert (project / NEW).is_symlink()
        assert outside.read_bytes() == linked
        assert files(project) == before
        assert sorted(os.listdir(project)) == listing

    def test_a_newer_file(self, project):
        data = stored(project)
        data["format_version"] = 99
        rewrite(project, data)
        before = files(project)
        assert labels(False) == {"error": ps.labels_message(
            ps.LABELS_NEWER_FORMAT, project / NEW)}
        assert files(project) == before

    def test_a_failed_replace(self, project, monkeypatch):
        real = ps.os.replace

        def replace(src, dst, *args, **kwargs):
            if Path(dst).name == NEW:
                raise PermissionError(13, "Operation not permitted", str(dst))
            return real(src, dst, *args, **kwargs)

        monkeypatch.setattr(ps.os, "replace", replace)
        before = files(project)
        assert labels(False) == {"error": ps.LABELS_WRITE_FAILED.format(
            error="PermissionError", file=NEW)}
        assert files(project) == before

    def test_none_is_a_message_written_for_the_ai_coder_name(self):
        ours = [ps.LABELS_READ_ONLY_FOLDER, ps.LABELS_UNREADABLE,
                ps.LABELS_NEWER_FORMAT, ps.LABELS_OVERSIZED,
                ps.LABELS_WRITE_FAILED, ps.LABELS_HISTORY_UNREADABLE]
        openings = _name_messages()
        assert len(openings) > 10
        for message in ours:
            assert "reading labels" in message
            for opening in openings:
                assert opening not in message, (opening, message)


# ---------------------------------------------------------------------------
# The tool
# ---------------------------------------------------------------------------

class TestTheTool:

    def test_a_configured_project_at_the_first_call(
            self, setup_server, qualcoder_db_path, monkeypatch):
        monkeypatch.setenv("EXEGETE_PROJECT_PATH", str(qualcoder_db_path))
        server.db.close()
        server.db = None
        server.current_project_path = None
        answer = labels(False)
        assert answer["success"] is True, answer
        assert answer["reading_labels"] == "off"
        assert stored(qualcoder_db_path)["reading_labels"] is False

    def test_the_answer_and_the_same_value_twice(self, project):
        answer = labels(False)
        assert answer == {"success": True, "reading_labels": "off",
                          "previous": "on", "changed": True,
                          "stored_in": NEW, "warnings": [],
                          "next": texts.READING_LABELS_NEXT["off"]}
        path = project / NEW
        raw, when = path.read_bytes(), os.stat(path).st_mtime_ns
        time.sleep(0.05)
        again = labels(False)
        assert again == {"success": True, "reading_labels": "off",
                         "previous": "off", "changed": False,
                         "stored_in": NEW, "warnings": [],
                         "next": "Nothing was written: the labels were "
                                 "already off."}
        assert path.read_bytes() == raw
        assert os.stat(path).st_mtime_ns == when
        back = labels(True)
        assert (back["reading_labels"], back["previous"], back["changed"],
                back["next"]) == ("on", "off", True,
                                  texts.READING_LABELS_NEXT["on"])
        assert labels(True)["next"] == \
            "Nothing was written: the labels were already on."

    def test_it_works_while_another_program_has_the_project_open(
            self, project):
        (project / QUALCODER_LOCK_FILENAME).write_text(
            f"alice\n{time.time()}", encoding="utf-8")
        # a database write is refused while the lock is held
        assert "error" in json.loads(server.create_code("Lock Test"))
        answer = labels(False)
        assert answer["success"] is True, answer
        assert ps.read_sidecar(project).reading_labels is False

    def test_a_mark_that_fails_is_named_without_a_path(
            self, setup_server_unset, qualcoder_db_path, monkeypatch,
            caplog):
        project = Path(qualcoder_db_path)
        old_file(project, name="Before")
        real = ps.os.replace

        def replace(src, dst, *args, **kwargs):
            if Path(dst).name == OLD:
                raise PermissionError(13, "Operation not permitted", str(dst))
            return real(src, dst, *args, **kwargs)

        monkeypatch.setattr(ps.os, "replace", replace)
        with caplog.at_level(logging.DEBUG):
            text = server.set_project_reading_labels(False)
        answer = json.loads(text)
        assert answer["success"] is True, answer
        assert stored(project)["reading_labels"] is False
        assert answer["earlier_file_not_marked"] == OLD
        assert answer["moved_from"] == OLD
        for part in (project.name, project.stem, project.parent.name):
            assert part not in text
        logged = [r.getMessage() for r in caplog.records]
        assert "Project reading labels set" in logged
        for line in logged:
            assert project.stem not in line and \
                project.parent.name not in line, line

    def test_a_name_change_after_the_move_keeps_every_name(
            self, setup_server_unset, qualcoder_db_path):
        # the review's probe 12: the earlier file alone, its list lacking
        # its current name; the labels turned off, then the name changed,
        # as with no switch first: three names, none dropped
        project = Path(qualcoder_db_path)
        older = {"name": "Older", "set_at": "2026-08-01T10:00:00+01:00",
                 "note": "", "host_declaration": None}
        old_file(project, name="Before", history=[older])
        assert labels(False)["success"] is True
        renamed = json.loads(server.set_project_ai_coder_name("After"))
        assert renamed["success"] is True, renamed
        assert renamed["names_used_count"] == 3
        assert [e["name"] for e in stored(project)[
            "ai_coder_name_history"]] == ["Older", "Before", "After"]

    @pytest.mark.parametrize("damaged", [[DAMAGED_ENTRY], "Model One"],
                             ids=["an entry", "not a list"])
    def test_a_damaged_list_still_stops_the_coder_names_check(
            self, project, damaged):
        damage_the_list(project, damaged)
        for use in (False, True):
            assert labels(use)["success"] is True
            assert stored(project)["ai_coder_name_history"] == damaged
            assert ps.read_sidecar(project).history_dropped is True
            refusal = json.loads(server.set_project_coder_name(
                "Someone New"))["error"]
            assert "holds a list of earlier AI coder names that could not " \
                   "be read" in refusal


# ---------------------------------------------------------------------------
# The coding loop while the labels are off (test 11)
# ---------------------------------------------------------------------------

FIELD = sessions.APPROVED_WHILE_LABELS_OFF_FIELD
# The fixture file's first sentence, and parts of its second
OPENING = "This is interview text."


def step_three(instructions):
    """start_coding_session's step 3, as its answer gives it."""
    first = instructions.index("3. **Record your suggestions**")
    return instructions[first:instructions.index("4. **Present", first)]


def written_memos(project):
    """Each coding written under the AI coder name: its memo, by its code
    and its span."""
    return {(r["cid"], r["pos0"], r["pos1"]): r["memo"] for r in rows(
        project, "SELECT cid, pos0, pos1, memo FROM code_text WHERE "
        "owner = ?", (AI_CODER,))}


def in_its_file(sid, guid):
    """One suggestion as its session's file holds it."""
    data = json.loads(Path(session_file(sid)).read_text(encoding="utf-8"))
    [entry] = [s for s in data["suggestions"] if s["guid"] == guid]
    return entry


class TestTheLoopWhileTheLabelsAreOff:

    def test_nothing_of_a_label_is_asked_shown_or_written(self, project):
        on = jcall("start_coding_session", file_ids=[1], instruction="test")
        assert on["reading_labels"] == "on"
        assert '"reading"' in step_three(on["instructions"])
        sid = on["coding_session_id"]
        # recorded while the labels are on, each with its label
        kept, moved, cut = [r["guid"] for r in record(
            sid, item(COPE, "Coping"), item(STRESSED, "Coping"),
            item("I feel stressed", "Stress"))["recorded"]]
        assert labels(False)["reading_labels"] == "off"

        off = jcall("start_coding_session", file_ids=[1], instruction="test")
        assert off["reading_labels"] == "off"
        step = step_three(off["instructions"])
        assert '"reading"' not in step and "interpretive" not in step
        assert "reasoning is required; there is no score" in " ".join(
            step.split())

        # none required; one given, valid or not, set aside and counted
        out = record(sid, item(OPENING, reading=None),
                     item(OPENING, "Coping", reading="interpretive"),
                     item("about deadlines", reading="maybe"))
        assert (out["recorded_count"], out["rejected_count"]) == (3, 0), out
        assert out["reading_ignored"] == 2 and "labels_off_note" in out
        assert all("reading" not in entry for entry in out["recorded"])
        quiet = record(sid, item("deadlines", reading=None, confidence=0.9))
        assert "reading_ignored" not in quiet
        assert "labels_off_note" not in quiet
        # a number is never kept, said without the labels
        assert "keeps no score" in quiet["confidence_note"]
        assert "explicit" not in quiet["confidence_note"]
        session = server.session_manager.load_session(sid)
        assert [s.reading for s in session.suggestions] == [
            "explicit", "explicit", "explicit", None, None, None, None]

        # the review: no Reading line, and no note on readings although
        # nothing has been decided
        review = call("review_suggestions", coding_session_id=sid)
        assert "**Review of 7 Suggestion(s)**" in review
        assert "**Reading:**" not in review
        assert texts.READING_NOTE not in review

        # the edits: a reading alone refused; with a span, set aside
        alone = jcall("edit_suggestion", coding_session_id=sid,
                      suggestion_guid=kept, reading="interpretive")
        assert "error" in alone, alone
        spanned = jcall("edit_suggestion", coding_session_id=sid,
                        suggestion_guid=cut,
                        segment_text="stressed about deadlines",
                        reading="interpretive")
        assert "error" not in spanned, spanned
        assert "labels_off_note" in spanned
        for answer in (spanned, jcall("edit_suggestion",
                                      coding_session_id=sid,
                                      suggestion_guid=moved,
                                      code_name="Stress")):
            for key in ("reading", "reading_cleared", "reading_note"):
                assert key not in answer, (key, answer)
            assert "reading" not in answer.get("changes", {})
        session = server.session_manager.load_session(sid)
        assert session.get_suggestion_by_guid(kept).reading == "explicit"
        assert session.get_suggestion_by_guid(cut).reading == "explicit"
        assert session.get_suggestion_by_guid(moved).reading is None

        # the apply: nothing refused, each memo its reason alone
        guids = [s.guid for s in session.suggestions]
        decide(sid, approve=guids)
        answer = apply(sid)
        assert as_json(answer) is None, answer
        assert "Successfully Applied: 7" in answer, answer
        assert "Each memo gives the reading first" not in answer
        session = server.session_manager.load_session(sid)
        written = written_memos(project)
        assert written == {(s.code_id, s.start_pos, s.end_pos): s.reasoning
                           for s in session.suggestions}
        # the labels recorded while on stay in the session's file
        assert session.get_suggestion_by_guid(kept).reading == "explicit"


# ---------------------------------------------------------------------------
# An approval given while the labels are off (test 12)
# ---------------------------------------------------------------------------

def approved_while_off():
    """A suggestion recorded with its label while the labels are on,
    reviewed with no Reading line and approved while they are off, then
    the labels turned on again: its session's id and its guid."""
    sid = new_session()
    guid = record(sid, item())["recorded"][0]["guid"]
    labels(False)
    assert "**Reading:**" not in call("review_suggestions",
                                      coding_session_id=sid)
    decide(sid, approve=[guid])
    assert in_its_file(sid, guid)[FIELD] is True
    labels(True)
    return sid, guid


class TestAnApprovalGivenWhileTheLabelsAreOff:

    def test_in_a_session_kept_in_the_project(self, project):
        sid, guid = approved_while_off()
        assert server.session_manager.load_session(
            sid).kept_in == KEPT_IN_PROJECT
        line = review_line(sid, guid, "**Reading:**")
        assert line == ("**Reading:** " + reading_in_words("explicit")
                        + texts.APPROVED_WITHOUT_SEEING_ITS_LABEL), line
        before, kept = codings(project), backups(project)
        assert refused_for(apply(sid), guid) == [
            texts.APPROVED_WHILE_LABELS_OFF]
        assert codings(project) == before and backups(project) == kept
        decide(sid, reopen=[guid])
        assert FIELD not in in_its_file(sid, guid)
        decide(sid, approve=[guid])
        assert FIELD not in in_its_file(sid, guid)
        assert "Codings applied" in apply(sid)
        assert list(written_memos(project).values()) == [
            EXPLICIT + "\n\nreason for Stress"]

    def test_read_back_elsewhere_and_changed_by_hand(self, project,
                                                     monkeypatch):
        sid, guid = approved_while_off()
        before, kept = codings(project), backups(project)
        # another conversation, as a new session manager reads the file
        monkeypatch.setattr(server, "session_manager",
                            sandboxed_session_manager(Path(
                                server.session_manager.storage_dir)))
        assert refused_for(apply(sid), guid) == [
            texts.APPROVED_WHILE_LABELS_OFF]
        # another computer, with a key of its own: its approval does not
        # count there
        with elsewhere(monkeypatch):
            there = as_json(apply(sid))
        assert [r["guid"] for r in there["not_approved_here"]] == [guid]
        # the field taken out by hand and the file sealed again with this
        # installation's key: the approval's mark no longer verifies
        path = Path(session_file(sid))
        data = json.loads(path.read_text(encoding="utf-8"))
        [entry] = [s for s in data["suggestions"] if s["guid"] == guid]
        del entry[FIELD]
        data[sessions.SEAL_FIELD] = sessions.seal_of(
            preview_tokens.load_secret(),
            private_files.read_project_id(project), data)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        session = server.session_manager.load_session(sid)
        assert session.came_with_project is False
        assert session.shown_status(
            session.get_suggestion_by_guid(guid)) == "pending"
        here = as_json(apply(sid))
        assert [r["guid"] for r in here["not_approved_here"]] == [guid]
        assert codings(project) == before and backups(project) == kept

    def test_in_a_session_kept_on_this_computer(self, project, monkeypatch):
        on_this_computer(monkeypatch)
        sid, guid = approved_while_off()
        assert server.session_manager.load_session(
            sid).kept_in == KEPT_ON_THIS_COMPUTER
        before, kept = codings(project), backups(project)
        assert refused_for(apply(sid), guid) == [
            texts.APPROVED_WHILE_LABELS_OFF]
        monkeypatch.setattr(server, "session_manager", SessionManager(
            str(server.session_manager.storage_dir)))
        assert refused_for(apply(sid), guid) == [
            texts.APPROVED_WHILE_LABELS_OFF]
        assert codings(project) == before and backups(project) == kept

    def test_an_earlier_versions_save_as_the_fragment_says(self, project,
                                                          monkeypatch):
        # The design's Risk 1 (the review, round 1, row 7): 0.15.4's save
        # of a session drops the field, a key it does not name. In a
        # session kept in the project the approval's mark then no longer
        # verifies (test_read_back_elsewhere_and_changed_by_hand); in one
        # kept on this computer, which carries no marks, the approval
        # counts as one given with the labels on and its label is written
        on_this_computer(monkeypatch)
        sid, guid = approved_while_off()
        path = Path(session_file(sid))
        data = json.loads(path.read_text(encoding="utf-8"))
        [entry] = [s for s in data["suggestions"] if s["guid"] == guid]
        del entry[FIELD]
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        assert "Codings applied" in apply(sid)
        assert list(written_memos(project).values()) == [
            EXPLICIT + "\n\nreason for Stress"]
        fragment = (Path(__file__).resolve().parent.parent / "changelog.d"
                    / "labels-switch-2.md")
        if not fragment.is_file():
            pytest.skip("assembled into CHANGELOG.md when the release is "
                        "prepared")
        text = " ".join(fragment.read_text(encoding="utf-8").split())
        note = text[text.index("An earlier version of Exegete"):]
        sentences = note[:note.index(" - ")].split(". ")
        [voided] = [s for s in sentences if "no longer counts" in s]
        assert "kept in the project" in voided, voided
        [counted] = [s for s in sentences if "kept on this computer" in s]
        assert "writes a label you did not see" in counted, counted

    def test_approved_while_on_is_applied_with_its_label(self, project):
        sid = new_session()
        guid = record(sid, item())["recorded"][0]["guid"]
        decide(sid, approve=[guid])
        labels(False)
        labels(True)
        assert FIELD not in in_its_file(sid, guid)
        assert "Codings applied" in apply(sid)
        assert list(written_memos(project).values()) == [
            EXPLICIT + "\n\nreason for Stress"]

    def test_an_undone_apply_comes_back_with_the_field(self, project):
        sid = new_session()
        guid = record(sid, item())["recorded"][0]["guid"]
        labels(False)
        decide(sid, approve=[guid])
        applied = apply(sid)
        assert "Codings applied" in applied, applied
        assert list(written_memos(project).values()) == ["reason for Stress"]
        done = undo_run(receipt_of(applied))
        assert done["success"] is True, done
        assert written_memos(project) == {}
        labels(True)
        session = server.session_manager.load_session(sid)
        sugg = session.get_suggestion_by_guid(guid)
        assert session.shown_status(sugg) == "approved"
        assert sugg.approved_while_labels_off is True
        assert refused_for(apply(sid), guid) == [
            texts.APPROVED_WHILE_LABELS_OFF]
        assert written_memos(project) == {}

    def test_recorded_and_approved_while_off(self, project):
        labels(False)
        sid = new_session()
        guid = record(sid, item(reading=None))["recorded"][0]["guid"]
        decide(sid, approve=[guid])
        turned = labels(True)
        assert refused_for(apply(sid), guid) == [texts.READING_MISSING]
        # the next step on turning the labels on names both cases, and
        # asks for the pending ones to be shown again, since a review
        # while the labels were off showed no label (the review, round 1,
        # row 9)
        assert "recorded while the labels were off" in turned["next"]
        assert "approved while they were off" in turned["next"]
        assert "Show pending suggestions again" in turned["next"]


# ---------------------------------------------------------------------------
# The documents (the review, round 1, rows 11 and 12)
# ---------------------------------------------------------------------------

REPO = Path(__file__).resolve().parent.parent


def _flat(name):
    return " ".join((REPO / name).read_text(encoding="utf-8").split())


def test_the_documents_give_the_way_back_and_what_the_tool_returns():
    # an approval given while the labels were off needs a reopen and a new
    # decision once they are on, a label too only where it has none
    tools = _flat("TOOLS.md")
    entry = tools[tools.index("- `set_project_reading_labels(use_labels)`"):]
    entry = entry[:entry.index(" - `")]
    assert "until it is reopened" in entry, entry
    guide = _flat("AI_CODING_GUIDE.md")
    step = guide[guide.index("Once the labels are on again"):]
    assert "until it is reopened" in step[:step.index("3. **Counts**")]
    # its answer can give the AI coder names exegete.json holds, so it is
    # among the tools PRIVACY.md names for them
    privacy = _flat("PRIVACY.md")
    named = privacy[privacy.index("It is returned into the conversation"):]
    assert "set_project_reading_labels" in named[:named.index(
        "So the note reaches")]


# ---------------------------------------------------------------------------
# What else shows the label (tests 13 to 18)
# ---------------------------------------------------------------------------

DICTATED_LINE = DICTATED_MARKS[0]
# The keys of a suggestion's entry that carry its label
LABEL_KEYS = ("reading", "reading_cleared")


def session_info(sid):
    return jcall("get_coding_session_info", coding_session_id=sid)


def descriptions_in(qdpx):
    """Each text selection's Description in a REFI-QDA file."""
    with zipfile.ZipFile(qdpx) as z:
        root = ET.fromstring(z.read("project.qde"))
    found = []
    for selection in root.iter(f"{{{NAMESPACE}}}PlainTextSelection"):
        description = selection.find(f"{{{NAMESPACE}}}Description")
        if description is not None:
            found.append(description.text)
    return found


def exported(target, **args):
    answer = jcall("export_refi_qda", output_path=str(target), **args)
    assert answer.get("success") is True, answer
    return descriptions_in(target)


def restored(backup):
    """restore_backup's answer, the token of its preview given."""
    preview = json.loads(server.restore_backup(str(backup)))
    assert "preview_token" in preview, preview
    answer = json.loads(server.restore_backup(
        str(backup), preview_token=preview["preview_token"]))
    assert answer.get("success") is True, answer
    return answer


def restore_note(now, before):
    """The note a restore gives when it changed the setting, with the
    next step the switch itself gives for the value now."""
    return (texts.RESTORE_READING_LABELS_NOTE.format(now=now, before=before)
            + " " + texts.READING_LABELS_NEXT[now])


class TestWhatElseShowsTheLabel:

    def test_13_the_session_info_gives_no_reading_while_off(self, project):
        sid = new_session()
        labelled, dictated, moved = [r["guid"] for r in record(
            sid, item(), item(COPE, "Coping", dictated=True),
            item(OPENING, "Coping"))["recorded"]]
        # a reading cleared by a change of code while the labels are on
        edited = jcall("edit_suggestion", coding_session_id=sid,
                       suggestion_guid=moved, code_name="Stress")
        assert "reading_cleared" in edited, edited
        labels(False)
        # recorded as dictated and approved while the labels are off
        decide(sid, approve=[dictated])
        off = session_info(sid)["suggestions"]
        labels(True)
        on = session_info(sid)["suggestions"]
        assert [e["guid"] for e in on] == [labelled, dictated, moved]
        assert [(e["reading"], e["reading_cleared"]) for e in on] == [
            ("explicit", False), ("explicit", False), (None, True)]
        # each entry while off is the same entry less its label, and
        # nothing else
        assert off == [{key: value for key, value in entry.items()
                        if key not in LABEL_KEYS} for entry in on]
        [kept] = [e for e in off if e["guid"] == dictated]
        assert kept["dictated"] is True and kept[FIELD] is True
        assert kept["status"] == "approved"
        # the session's file keeps each label
        assert in_its_file(sid, labelled)["reading"] == "explicit"
        assert in_its_file(sid, moved)["reading_cleared"] is True

    def test_14_a_sessions_export_gives_no_reading_while_off(self, project,
                                                             tmp_path):
        # a coding applied while the labels are on: its memo gives its
        # reading
        first = new_session()
        applied = record(first, item())["recorded"][0]["guid"]
        decide(first, approve=[applied])
        assert "Codings applied" in apply(first)
        sid = new_session()
        _, dictated = [r["guid"] for r in record(
            sid, item(COPE, "Coping"),
            item(OPENING, "Stress", dictated=True))["recorded"]]
        labels(False)
        # recorded as dictated and approved while the labels are off
        decide(sid, approve=[dictated])
        off = exported(tmp_path / "off.qdpx", coding_session_id=sid)
        with zipfile.ZipFile(tmp_path / "off.qdpx") as z:
            assert b"Reading:" not in z.read("project.qde")
        [plain] = [d for d in off if d.endswith("reason for Coping")]
        status, reason = plain.split("\n\n")
        assert status.startswith("Status: ")
        [line] = [d for d in off if d.endswith("reason for Stress")]
        status, mark, reason = line.split("\n\n")
        assert status.startswith("Status: approved")
        assert (mark, reason) == (DICTATED_LINE, "reason for Stress")
        # the project's export carries each memo as it is, a label
        # included
        whole = exported(tmp_path / "project.qdpx")
        assert EXPLICIT + "\n\nreason for Stress" in whole
        # with the labels on, as before: the reading after the status,
        # and after the line; nothing else differs
        labels(True)
        on = exported(tmp_path / "on.qdpx", coding_session_id=sid)
        assert all(EXPLICIT in d for d in on), on
        assert sorted(d.replace(EXPLICIT + "\n\n", "") for d in on) == \
            sorted(off)

    def test_15_the_project_reads_give_the_setting(self, project):
        def setting(answer):
            return json.loads(answer)["reading_labels"]

        assert setting(server.get_current_project()) == "on"
        assert setting(server.select_project(str(project))) == "on"
        labels(False)
        assert setting(server.get_current_project()) == "off"
        assert setting(server.select_project(str(project))) == "off"
        # read as every read takes it: a file that cannot be read is on
        (project / NEW).write_text("{not json", encoding="utf-8")
        assert setting(server.get_current_project()) == "on"
        assert setting(server.select_project(str(project))) == "on"

    def test_16_a_restore_that_changes_the_setting_says_so(self, project):
        with_on = Path(database.backup_project(project))
        labels(False)
        with_off = Path(database.backup_project(project))
        # a backup that holds no exegete.json, as one taken before the
        # project had a setting: the labels are on in it
        bare = Path(database.backup_project(project))
        (bare / NEW).unlink()
        (bare / OLD).unlink(missing_ok=True)
        answer = restored(with_on)
        assert answer["reading_labels_note"] == restore_note("on", "off")
        assert ps.read_sidecar(project).reading_labels is True
        answer = restored(with_off)
        assert answer["reading_labels_note"] == restore_note("off", "on")
        assert ps.read_sidecar(project).reading_labels is False
        # none when the two agree
        assert "reading_labels_note" not in restored(with_off)
        answer = restored(bare)
        assert answer["reading_labels_note"] == restore_note("on", "off")
        assert "ai_coder_name_note" in answer
        # the answer names no path in it
        assert str(project.parent) not in answer["reading_labels_note"]

    def test_17_the_name_setter_says_the_labels_are_on_again(self, project):
        labels(False)
        (project / NEW).write_text("{not json", encoding="utf-8")
        answer = json.loads(server.set_project_ai_coder_name("Model Two"))
        assert answer["success"] is True, answer
        aside = Path(answer["replaced_unreadable_file"]).name
        [warning] = [w for w in answer["warnings"] if aside in w]
        assert warning.endswith(" " + texts.READING_LABELS_ON_AGAIN)
        assert ps.read_sidecar(project).reading_labels is True
        assert json.loads(server.get_current_project())[
            "reading_labels"] == "on"

    def test_17_an_earlier_file_put_aside_alone_says_nothing_of_them(
            self, project):
        # the setting is kept in exegete.json alone: with none, the
        # labels were on
        (project / NEW).unlink()
        (project / OLD).write_text("{not json", encoding="utf-8")
        answer = json.loads(server.set_project_ai_coder_name("Model Two"))
        assert answer["success"] is True, answer
        aside = Path(answer["replaced_unreadable_file"]).name
        [warning] = [w for w in answer["warnings"] if aside in w]
        assert OLD in warning
        assert texts.READING_LABELS_ON_AGAIN not in warning

    def test_18_the_help_says_the_labels_can_be_turned_off(self):
        overview = json.loads(server.explain_ai_coding_tools())
        [feature] = [f for f in overview["key_features"]
                     if "there is no score" in f]
        assert "turn off for the project" in feature, feature
        why = json.loads(server.explain_ai_coding_tools(
            "grounding_rules"))["why"]
        assert "unless the labels are off" in why, why
