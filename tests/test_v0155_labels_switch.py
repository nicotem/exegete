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
  the researcher decides again.
"""

import json
import logging
import os
import stat
import sys
import time
from pathlib import Path

import pytest

import exegete.server as server
from exegete import project_settings as ps
from exegete import texts
from exegete.database import QUALCODER_LOCK_FILENAME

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
