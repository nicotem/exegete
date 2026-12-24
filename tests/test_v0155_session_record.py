# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5, a record of each coding session: what the assistant reports
at the start (part 1 of qc40-ai-study/v015/DESIGN_0155_session-record.md),
and, after names are replaced, the sessions whose instruction holds one
(part 3).

start_coding_session takes three optional arguments: the model and its
version (`model`), where the model runs (`model_runs`, "own_computer" or
"provider") and how the assistant said it would read the files
(`files_read`, "fresh" or "with_codings"). Exegete sees none of these
and cannot check them, so they are kept as reported: in the session's
file (`as_reported`, sealed with the rest of a file kept in the
project), said back on a line of the start answer, and given by
get_coding_session_info.

After the design's "How it is checked", its tests 1 to 3 and the values
of its test 4, with the data reading's points 1, 2, 3 and 5:

1. Values passed: in the file, in the session read back, on the start
   line and in get_coding_session_info; the session read back still
   sealed; the choices kept in their own spelling.
2. None passed, or each empty once stripped: null and "not reported". A
   sealed file from 0.15.4, without the field, reads as sealed and
   applies, and its next save adds the field and keeps the seal.
3. Each refusal answers its text and starts nothing; the instruction is
   checked first.
4. A value a file holds that no check accepts reads as null and is named
   as not read; it never takes the session out of use, never reaches an
   answer or a log line, and a save here writes it back unchanged.

Part 3 of the design, its test 10, with the data reading's points 1 to
4: after names are replaced, pseudonymise_source's answer lists under
`stale_sessions_with_names_in_instruction` the project's sessions whose
instruction holds a name from the run's mapping, whatever files they
cover, read as the residue reads (inside a longer word and in any letter
case), and a note counts them, says how many hold one as a whole word
and where they are kept. Ids and counts alone: no name, pseudonym or
part of an instruction reaches the field, the note or the log. A
session that cannot be read, or whose instruction is not text, is passed
over; the run's other answers are as before.

Part 2 of the design, its tests 4 to 9 and 11: each batch apply_codings
writes adds an entry to the project's journal, in the batch's own
transaction and under the AI coder name: the session, what the
assistant reported at its start, the batch's counts and, last, the
session's instruction as the assistant passed it. For a session that
came with the project the entry says once that these are as its file
holds them. A lone surrogate in a session's model or instruction is
replaced by U+FFFD, the replacement character, and a value no check
accepts reads as not known. The answer gives the entry's name, never its
body. An entry that cannot be written leaves the batch written, and says
so, unless the attempt ended the batch's transaction, which rolls the
batch back. undo_changes takes the entry back with the codings. After a
pseudonymisation run that rewrote the notes across the whole project,
the run's note leaves out its sentence on entries already written.

What the documents say of the entry is held to what Exegete does. An
instruction that quotes a passage puts it in the entry, so they say only
that Exegete itself adds no passage. A pseudonymisation run with
rewrite_memos across the whole project rewrites the names in an entry
and gives it the run's date, so every sentence saying that Exegete
cannot change or delete an entry names that run, and the date, beside
an undo and a restore.

The tests pin facts and refusals; the start line's words, the run's note
and the entry's lines are read from texts.py, not repeated here.
"""

import asyncio
import json
import logging
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).parent))

import exegete.server as server  # noqa: E402
from exegete import (preview_tokens, private_files,  # noqa: E402
                     sessions, state_folder, texts)
from exegete import pseudonymise as pseudo  # noqa: E402
from exegete.database import (JOURNAL_NAME_RE,  # noqa: E402
                              MAX_CODER_NOTE_LENGTH, QualcoderDatabase,
                              validate_coder_note)
from exegete.sessions import (KEPT_IN_PROJECT,  # noqa: E402
                              KEPT_ON_THIS_COMPUTER, AICodingSession,
                              SessionManager)

from test_v014_server_wide import QUOTE  # noqa: E402
from test_v0152_undo_record import (make_project, receipt_of,  # noqa: E402
                                    server_state)  # noqa: F401
from test_v0152_undo_tool import backups, two_step, undo_run  # noqa: E402
from tests.conftest import seal_session_file  # noqa: E402

FIELDS = sessions.AS_REPORTED_FIELDS
NOTHING = dict.fromkeys(FIELDS)


@pytest.fixture
def project(tmp_path, server_state):  # noqa: F811
    """A project made by create_project, selected: file 1 is TEXT_1, and
    its codes Trust, Doubt and Hope."""
    return make_project(tmp_path / "projects")


def call(tool, **args):
    """A tool call through FastMCP's own call path, as a host makes it
    (argument validation included)."""
    out = asyncio.run(server.mcp.call_tool(tool, args))
    blocks = out[0] if isinstance(out, tuple) else out
    return "".join(getattr(b, "text", "") for b in blocks)


def jcall(tool, **args):
    return json.loads(call(tool, **args))


def start(**args):
    args.setdefault("file_ids", [1])
    args.setdefault("instruction", "feelings; whole sentences; one code")
    return jcall("start_coding_session", **args)


def record(sid):
    return jcall("record_suggestions", coding_session_id=sid, suggestions=[
        {"file_id": 1, "code_name": "Trust", "segment_text": QUOTE,
         "reading": "explicit", "reasoning": "reason for Trust"}])


def file_of(project, sid) -> Path:
    return Path(project) / private_files.SESSIONS_FOLDER / f"session_{sid}.json"


def stored(project, sid) -> dict:
    return json.loads(file_of(project, sid).read_text(encoding="utf-8"))


def every_session_file(project):
    """Every session file in both places."""
    found = set(Path(server.session_manager.storage_dir).glob("*.json"))
    return found | set(
        (Path(project) / private_files.SESSIONS_FOLDER).glob("*.json"))


def reported_line(answer) -> str:
    """The start answer's line on what the assistant reported."""
    head = texts.AS_REPORTED_LINE.split("{", 1)[0]
    [line] = [text for text in answer["instructions"].splitlines()
              if text.startswith(head)]
    return line


def rewrite(project, sid, change, seal=True):
    """The session's file changed as a damaged file, one made by hand or
    one saved by another release would be: `change` takes the file's
    data; sealed again as this installation's unless `seal` is False."""
    path = file_of(project, sid)
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    if seal:
        seal_session_file(path)


# ---------------------------------------------------------------------------
# Test 1: the values passed are kept, read back and said back
# ---------------------------------------------------------------------------

class TestTheValuesPassedAreKept:

    @pytest.mark.parametrize("given, kept", [
        ((" Claude Opus 5.5 ", " Provider ", "WITH_CODINGS"),
         ("Claude Opus 5.5", "provider", "with_codings")),
        (("qwen3 8B in LM Studio", "own_computer", "Fresh"),
         ("qwen3 8B in LM Studio", "own_computer", "fresh")),
        (("m" * MAX_CODER_NOTE_LENGTH, None, None),
         ("m" * MAX_CODER_NOTE_LENGTH, None, None)),
    ], ids=["at a provider", "on the researcher's computer", "the longest"])
    def test_in_the_file_read_back_and_said_back(self, project, given, kept):
        out = start(**{f: v for f, v in zip(FIELDS, given) if v is not None})
        sid = out["coding_session_id"]
        expected = dict(zip(FIELDS, kept))
        assert stored(project, sid)["as_reported"] == expected
        session = server.session_manager.load_session(sid)
        assert session.as_reported == expected
        assert session.as_reported_not_read == ()
        # Sealed with the field: read back as this installation's (the
        # data reading's point 5)
        assert session.came_with_project is False
        line = reported_line(out)
        assert kept[0] in line
        for words, value in ((texts.MODEL_RUNS_WORDS, kept[1]),
                             (texts.FILES_READ_WORDS, kept[2])):
            if value is not None:
                assert words[value] in line
        assert line.count(texts.NOT_REPORTED) == kept.count(None)
        info = jcall("get_coding_session_info", coding_session_id=sid)
        assert info["as_reported"] == expected
        assert "as_reported_not_read" not in info
        assert "came_with_project" not in info
        # The record is the session's: the start answer has no field of
        # its own for it
        assert not ({"as_reported", *FIELDS} & set(out))

    def test_three_optional_arguments_named_in_the_description(self):
        tool = server.mcp._tool_manager._tools["start_coding_session"]
        for field in FIELDS:
            assert field in tool.parameters["properties"], field
            assert field not in tool.parameters.get("required", []), field
            assert f"\n    {field}: " in tool.description, field


# ---------------------------------------------------------------------------
# Test 2: nothing reported, and a session from 0.15.4
# ---------------------------------------------------------------------------

class TestNothingReported:

    @pytest.mark.parametrize("given", [
        {}, {"model": "", "model_runs": "  ", "files_read": "\t"},
        {"model": None, "model_runs": None, "files_read": None},
    ], ids=["left out", "empty once stripped", "null"])
    def test_null_and_not_reported(self, project, given):
        """Empty once stripped reads as left out (the data reading's
        point 3), so a client that sends "" for an argument left out has
        no start refused."""
        out = start(**given)
        assert "error" not in out, out
        sid = out["coding_session_id"]
        assert stored(project, sid)["as_reported"] == NOTHING
        assert server.session_manager.load_session(sid).as_reported == NOTHING
        assert reported_line(out).count(texts.NOT_REPORTED) == 3
        info = jcall("get_coding_session_info", coding_session_id=sid)
        assert info["as_reported"] == NOTHING

    def test_a_sealed_file_from_0154_reads_as_before_and_applies(self,
                                                                  project):
        """0.15.4's file has no field and its seal covers the rest: it
        still reads as this installation's, since the seal is checked over
        the file as read (the data reading's point 5); its approval counts
        and applies, and the save that records it adds the field."""
        sid = start()["coding_session_id"]
        guid = record(sid)["recorded"][0]["guid"]
        rewrite(project, sid, lambda data: data.pop("as_reported"))
        assert "as_reported" not in stored(project, sid)
        session = server.session_manager.load_session(sid)
        assert session.came_with_project is False
        assert session.as_reported == NOTHING
        assert session.as_reported_not_read == ()
        info = jcall("get_coding_session_info", coding_session_id=sid)
        assert info["as_reported"] == NOTHING
        call("update_suggestion_status", coding_session_id=sid,
             approve=[guid])
        assert stored(project, sid)["as_reported"] == NOTHING
        assert server.session_manager.load_session(
            sid).came_with_project is False
        assert "Successfully Applied: 1" in server.apply_codings(
            coding_session_id=sid)


# ---------------------------------------------------------------------------
# Test 3: the refusals
# ---------------------------------------------------------------------------

def model_check_message(value) -> str:
    """The check's own message for a model it refuses, without its last
    full stop."""
    with pytest.raises(ValueError) as refused:
        validate_coder_note(value, "model")
    return str(refused.value).rstrip(".")


class TestRefusals:
    """A value the start does not accept answers its refusal and starts
    nothing: no session file in either place."""

    @pytest.mark.parametrize("model", [
        "m" * (MAX_CODER_NOTE_LENGTH + 1), "Claude\nOpus 5.5",
        "Claude ##### Opus", "Claude\u200bOpus", "Opus\u202e5.5", 5,
    ], ids=["501 characters", "a line break", "the marker",
            "an invisible character", "a direction mark", "a number"])
    def test_a_model_the_check_refuses(self, project, model):
        before = every_session_file(project)
        # Called directly, so that a number reaches the check; a host's
        # call is refused by the argument's schema first
        out = json.loads(server.start_coding_session(
            file_ids=[1], instruction="feelings", model=model))
        assert set(out) == {"error"}
        assert out["error"].startswith(model_check_message(model))
        assert out["error"].endswith(" " + texts.REPORTED_NOT_STARTED)
        assert out["error"].startswith("model ")
        if isinstance(model, str) and len(model) > MAX_CODER_NOTE_LENGTH:
            assert model not in out["error"]
        assert every_session_file(project) == before

    @pytest.mark.parametrize("field, value, refusal", [
        ("model_runs", "cloud", texts.MODEL_RUNS_REFUSED),
        ("model_runs", "own computer", texts.MODEL_RUNS_REFUSED),
        ("model_runs", 5, texts.MODEL_RUNS_REFUSED),
        ("files_read", "later", texts.FILES_READ_REFUSED),
        ("files_read", "with codings", texts.FILES_READ_REFUSED),
        ("files_read", ["fresh"], texts.FILES_READ_REFUSED),
    ])
    def test_a_choice_that_is_not_one(self, project, field, value, refusal):
        before = every_session_file(project)
        out = json.loads(server.start_coding_session(
            file_ids=[1], instruction="feelings", **{field: value}))
        assert out == {"error": refusal}
        assert every_session_file(project) == before
        if isinstance(value, str):
            assert start(**{field: value}) == {"error": refusal}
            assert every_session_file(project) == before

    def test_the_instruction_is_checked_first(self, project):
        before = every_session_file(project)
        out = start(instruction="  ", model="Claude ##### Opus",
                    model_runs="cloud")
        assert out == {"error": server.INSTRUCTION_REQUIRED}
        assert every_session_file(project) == before

    @pytest.mark.parametrize("field", FIELDS)
    def test_a_host_call_with_a_number_starts_nothing(self, project, field):
        """The arguments are text: a host's call with a number is refused
        by the schema before Exegete reads it."""
        before = every_session_file(project)
        with pytest.raises(ToolError):
            start(**{field: 5})
        assert every_session_file(project) == before


# ---------------------------------------------------------------------------
# Test 4: values a file holds that no check accepts
# ---------------------------------------------------------------------------

LONG_MODEL = "planted" + "x" * 10_000


class TestValuesNoCheckAccepts:
    """The values of the design's test 4, with the data reading's points
    1 and 2. Each case: what the file holds, the fields read as not known
    rather than not reported, and a text of the planted value that must
    never be shown or logged."""

    CASES = [
        ({"model": LONG_MODEL, "model_runs": "x", "files_read": 5},
         FIELDS, LONG_MODEL),
        ({"model": "Opus ##### 5", "files_read": "fresh"}, ("model",),
         "#####"),
        ({"model": "Opus\u202e5", "model_runs": "provider"}, ("model",),
         "\u202e"),
        ({"model": 5}, ("model",), None),
        (["planted-list", "provider"], FIELDS, "planted-list"),
        ("planted-string", FIELDS, "planted-string"),
        (5, FIELDS, None),
        # A later release's value and field: read as not known, and kept
        ({"model": "M", "model_runs": "institution", "files_read": "fresh",
          "consent": "given"}, ("model_runs",), "institution"),
    ]
    IDS = ["test 4's values", "the marker", "a direction mark",
           "a model that is a number", "a list", "a string", "a number",
           "a later release's"]

    @pytest.mark.parametrize("value, not_read, never_shown", CASES, ids=IDS)
    def test_null_named_unshown_and_kept(self, project, caplog, value,
                                         not_read, never_shown):
        sid = start()["coding_session_id"]
        rewrite(project, sid,
                lambda data: data.__setitem__("as_reported", value))
        caplog.set_level(logging.DEBUG)
        session = server.session_manager.load_session(sid)
        assert session.as_reported_not_read == not_read
        for field in not_read:
            assert session.as_reported[field] is None
        if isinstance(value, dict):
            assert session.as_reported["files_read"] == (
                "fresh" if value.get("files_read") == "fresh" else None)
        raw = call("get_coding_session_info", coding_session_id=sid)
        info = json.loads(raw)
        assert info["as_reported"] == session.as_reported
        assert info["as_reported_not_read"] == list(not_read)
        # Still in use: listed and not counted as unreadable, and a
        # suggestion recorded into it (the data reading's point 1)
        listed = jcall("list_coding_sessions")
        assert sid in [s["coding_session_id"] for s in listed["sessions"]]
        assert "sessions_not_read" not in listed
        assert record(sid)["recorded"]
        if never_shown is not None:
            assert never_shown not in json.dumps(info, ensure_ascii=False)
            assert never_shown not in caplog.text
        # The save that recorded it wrote the file's value back unchanged
        # (the data reading's point 2)
        assert stored(project, sid)["as_reported"] == value

    def test_a_file_made_by_hand_reads_too(self, project):
        """Unsealed, as a file made by hand or changed outside Exegete
        is: the session came with the project, and its values are read
        as any others."""
        sid = start(model="Claude Opus 5.5")["coding_session_id"]
        rewrite(project, sid, lambda data: data["as_reported"].update(
            model=LONG_MODEL, model_runs="x"), seal=False)
        session = server.session_manager.load_session(sid)
        assert session.came_with_project is True
        assert session.as_reported == NOTHING
        assert session.as_reported_not_read == ("model", "model_runs")
        info = jcall("get_coding_session_info", coding_session_id=sid)
        assert info["came_with_project"] is True
        assert info["as_reported"] == NOTHING
        assert LONG_MODEL not in json.dumps(info)
        listed = jcall("list_coding_sessions")
        assert sid in [s["coding_session_id"] for s in listed["sessions"]]
        assert "sessions_not_read" not in listed


# ---------------------------------------------------------------------------
# Test 10 (part 3): after names are replaced, the sessions whose
# instruction holds one
# ---------------------------------------------------------------------------

# The run's mapping: an original, and a variant under four characters,
# which the residue's wide reading finds inside a longer word
NAMES = [{"original": "Thomas", "pseudonym": "Ruben", "variants": ["Tom"]}]
FILE_A = "Thomas spoke first. Thomas trusted the group."
EXCERPT_A = "Thomas trusted the group."
# The instructions planted in sessions on file 1
WHOLE_WORD = "what Thomas says of trust; whole sentences; one code"
INSIDE_A_WORD = "plans for tomorrow; whole sentences; one code"
NO_FORM = "feelings; whole sentences; one code"
NOT_LOADED = "how Thomas speaks of doubt; whole sentences; one code"
AS_A_LIST = ["Thomas", "plans for tomorrow"]
# What must reach neither the run's new field and note nor a log line:
# the names, the pseudonym, and phrases of the planted instructions
PLANTED = ("Thomas", "Ruben", "says of trust", "plans for tomorrow",
           "tomorrow", "speaks of doubt")
DAMAGED = "0000dead-0000-4000-8000-00000000dead"
FIELD = "stale_sessions_with_names_in_instruction"


def on_this_computer_with(project, instruction):
    """A session kept on this computer, as one made before 0.15.4 is, on
    file 1, with this instruction; its id."""
    session = AICodingSession(project_path=str(project / "data.qda"),
                              description="kept on this computer",
                              instruction=instruction)
    SessionManager(str(server.session_manager.storage_dir)).save_session(
        session)
    return session.session_id


def the_run(project, monkeypatch, caplog=None, before_execute=None,
            extra=None):
    """File A imported and every kind of session planted, then a run on
    file A with NAMES: the answer, its text and the sessions' ids. A
    session's loading raises for one id; `caplog`, when given, is
    cleared before the run and set to DEBUG; `before_execute` is called
    between the preview and the run; `extra`, the run's other
    arguments."""
    made = json.loads(server.import_text_file("interview2.txt", FILE_A))
    assert made.get("success") is True, made
    file_a = made["file_id"]
    ids = {
        "whole_word": start(instruction=WHOLE_WORD)["coding_session_id"],
        "inside_a_word": on_this_computer_with(project, INSIDE_A_WORD),
        "no_form": start(instruction=NO_FORM)["coding_session_id"],
        "as_a_list": start(instruction=NO_FORM)["coding_session_id"],
        "not_loaded": start(instruction=NOT_LOADED)["coding_session_id"],
        "on_a": start(file_ids=[file_a],
                      instruction=NO_FORM)["coding_session_id"],
    }
    rewrite(project, ids["as_a_list"],
            lambda data: data.__setitem__("instruction", AS_A_LIST))
    assert server.session_manager.load_session(
        ids["as_a_list"]).instruction == AS_A_LIST
    recorded = jcall("record_suggestions", coding_session_id=ids["on_a"],
                     suggestions=[{"file_id": file_a, "code_name": "Trust",
                                   "segment_text": EXCERPT_A,
                                   "reading": "explicit",
                                   "reasoning": "reason for Trust"}])
    assert recorded["recorded_count"] == 1, recorded
    file_of(project, DAMAGED).write_text("{ not a session",
                                         encoding="utf-8")
    load = server.session_manager.load_session

    def load_but_one(session_id, *args, **kwargs):
        if session_id == ids["not_loaded"]:
            raise OSError("this session file cannot be read")
        return load(session_id, *args, **kwargs)
    monkeypatch.setattr(server.session_manager, "load_session", load_but_one)
    if caplog is not None:
        caplog.set_level(logging.DEBUG)
        caplog.clear()
    arguments = {"mapping": NAMES, "file_id": file_a,
                 "researcher_keeps_mapping": True, **(extra or {})}
    preview = json.loads(server.pseudonymise_source(**arguments))
    assert "preview_token" in preview, preview
    run = dict(preview["execute_with"]["arguments"])
    for name, value in arguments.items():
        run.setdefault(name, value)
    if before_execute is not None:
        before_execute()
    text = server.pseudonymise_source(**run)
    return json.loads(text), text, ids


def names_note(done):
    """The run's note on the sessions whose instruction holds a name."""
    found = [note for note in done["notes"] if FIELD in note]
    assert len(found) == 1, done["notes"]
    return found[0]


class TestTheSessionsWhoseInstructionHoldsAName:

    def test_the_field_lists_them_read_as_the_residue_reads(
            self, project, monkeypatch):
        """The session naming the original as a whole word and the one
        holding the short form inside a longer word; not the one holding
        no form, the list, the damaged file or the session that cannot be
        loaded; whatever files they cover, the run's file not among
        them. After stale_sessions_with_work_to_apply in the answer, and
        named in the tool's description."""
        done, _text, ids = the_run(project, monkeypatch)
        assert done.get("success") is True, done
        assert done[FIELD] == sorted([ids["whole_word"],
                                      ids["inside_a_word"]])
        keys = list(done)
        assert keys.index(FIELD) == \
            keys.index("stale_sessions_with_work_to_apply") + 1
        assert FIELD in texts.PSEUDONYMISE_SOURCE_DESCRIPTION

    def test_the_note_counts_them_and_says_where_they_are_kept(
            self, project, monkeypatch):
        """Two, one of them as a whole word, one in each place in the
        words of the run's note on the sessions holding old text, with
        its closing sentence; right after that note; counts and places
        alone, never a session's id."""
        done, _text, ids = the_run(project, monkeypatch)
        listed = sorted([ids["whole_word"], ids["inside_a_word"]])
        places = {ids["whole_word"]: KEPT_IN_PROJECT,
                  ids["inside_a_word"]: KEPT_ON_THIS_COMPUTER}
        where = server._sessions_where(listed, places)
        assert where in server._sessions_note(listed, [], places)[0]
        note = names_note(done)
        assert note == texts.PSEUDONYMISE_INSTRUCTION_NAMES_NOTE.format(
            count=2, whole=1, where=where,
            entries=texts.PSEUDONYMISE_INSTRUCTION_NAMES_ENTRIES)
        assert private_files.SESSIONS_FOLDER in note
        assert f"{state_folder.shown()}/sessions/" in note
        assert note.endswith("Nothing deletes a session but "
                             "delete_coding_session, which is the "
                             "researcher's decision.")
        (sessions_note,) = server._sessions_note(
            [ids["on_a"]], [ids["on_a"]], {ids["on_a"]: KEPT_IN_PROJECT})
        assert done["notes"].index(note) == \
            done["notes"].index(sessions_note) + 1
        assert not any(sid in note for sid in [*ids.values(), DAMAGED])

    def test_the_rest_of_the_answer_and_the_undo_are_as_before(
            self, project, monkeypatch):
        """The run's success and backup; stale_sessions and
        stale_sessions_with_work_to_apply list the session holding an
        excerpt of the run's file alone, with their note; undo_changes
        on the run answers as before, with neither the new field nor
        the new note."""
        done, text, ids = the_run(project, monkeypatch)
        assert done.get("success") is True, done
        assert done["backup_path"] and Path(done["backup_path"]).exists()
        assert done["stale_sessions"] == [ids["on_a"]]
        assert done["stale_sessions_with_work_to_apply"] == [ids["on_a"]]
        (sessions_note,) = server._sessions_note(
            [ids["on_a"]], [ids["on_a"]], {ids["on_a"]: KEPT_IN_PROJECT})
        assert sessions_note in done["notes"]
        undone = undo_run(receipt_of(text))
        assert undone.get("success") is True, undone
        assert undone["stale_sessions"] == [ids["on_a"]]
        assert FIELD not in undone
        assert not any(FIELD in str(note)
                       for note in undone.get("notes", []))

    def test_no_name_pseudonym_or_instruction_reaches_the_field_the_note_or_a_log(
            self, project, monkeypatch, caplog):
        done, _text, _ids = the_run(project, monkeypatch, caplog=caplog)
        assert done.get("success") is True, done
        told = json.dumps(done[FIELD]) + names_note(done)
        logged = "\n".join(record.getMessage()
                           for record in caplog.records)
        assert caplog.records, "nothing was logged at DEBUG"
        for planted in PLANTED:
            assert planted not in told, planted
            assert planted not in logged, planted
        assert not re.search(r"\btom\b", told + logged, re.IGNORECASE)

    def test_with_the_sessions_listing_raising_the_run_answers_success(
            self, project, monkeypatch):
        """The listing follows the run's commit: the run answers its
        success and backup, the new field [] and no new note, rather than
        an error for a run already written."""
        def refuse(*args, **kwargs):
            raise OSError("the sessions cannot be listed")
        done, _text, _ids = the_run(
            project, monkeypatch, before_execute=lambda: monkeypatch.setattr(
                server.session_manager, "list_sessions", refuse))
        assert done.get("success") is True, done
        assert done["backup_path"]
        assert done[FIELD] == []
        assert done["stale_sessions"] == []
        assert not any(FIELD in note for note in done["notes"])


class TestTheListHelper:

    def test_the_undo_s_callers_get_two_and_three_values_as_before(
            self, project, monkeypatch):
        """Without the run's mapping the helper gives what it gave; with
        it, a fourth value, the early return included."""
        sid = start(instruction=WHOLE_WORD)["coding_session_id"]
        record(sid)
        compiled = pseudo.Compiled(pseudo.validate_mapping(NAMES))
        assert server._sessions_holding_old_text([1]) == ([sid], [sid])
        assert server._sessions_holding_old_text([1], with_places=True) == \
            ([sid], [sid], {sid: KEPT_IN_PROJECT})
        assert server._sessions_holding_old_text(
            [1], with_places=True, compiled=compiled) == \
            ([sid], [sid], {sid: KEPT_IN_PROJECT}, {sid: True})

        def refuse(*args, **kwargs):
            raise OSError("the sessions cannot be listed")
        monkeypatch.setattr(server.session_manager, "list_sessions", refuse)
        assert server._sessions_holding_old_text([1], with_places=True) == \
            ([], [], {})
        assert server._sessions_holding_old_text(
            [1], with_places=True, compiled=compiled) == ([], [], {}, {})


# ---------------------------------------------------------------------------
# Part 2, tests 4 to 9: the journal entry for each batch apply_codings
# writes
# ---------------------------------------------------------------------------

# A second passage of file 1, and an instruction that names a code, as
# start_coding_session asks for one (the researcher's own codes first)
LATER = "We met on Tuesdays to plant beans."
NAMING_A_CODE = "where Trust is spoken of; whole sentences; one code"
JOURNAL_DATE = "%Y-%m-%d %H:%M:%S"
FIXED = datetime(2026, 12, 24, 10, 15, 0)
LINES = texts.APPLY_JOURNAL_LINES
LONE_SURROGATE = re.compile("[\ud800-\udfff]")


def approved(sid, *pairs):
    """Suggestions recorded in the session, each (code, passage) on file
    1, and approved here; their guids."""
    recorded = jcall("record_suggestions", coding_session_id=sid,
                     suggestions=[{"file_id": 1, "code_name": code,
                                   "segment_text": text,
                                   "reading": "explicit",
                                   "reasoning": f"reason for {code}"}
                                  for code, text in pairs])
    guids = [r["guid"] for r in recorded["recorded"]]
    call("update_suggestion_status", coding_session_id=sid, approve=guids)
    return guids


def journal():
    """The project's journal, read back through get_journal_entries,
    oldest first."""
    return sorted(json.loads(server.get_journal_entries()),
                  key=lambda entry: entry["id"])


def lines_of(entry):
    return entry["content"].split("\n")


def count(project, table):
    with closing(sqlite3.connect(str(project / "data.qda"))) as conn:
        return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def not_given_here(project, sid, guid):
    """One approval's mark taken out of the session's file, and the seal
    and the record of approvals made again over the rest: the file still
    reads as this installation's, and that approval as not given here
    (seal_session_file would mark it again)."""
    path = file_of(project, sid)
    data = json.loads(path.read_text(encoding="utf-8"))
    [item] = [s for s in data["suggestions"] if s["guid"] == guid]
    del item[sessions.APPROVAL_MARK_FIELD]
    project_id = private_files.read_project_id(project)
    data[sessions.SEAL_FIELD] = sessions.seal_of(
        preview_tokens.load_secret(), project_id, data)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    sessions.write_record(project_id, sid, frozenset(
        s[sessions.APPROVAL_MARK_FIELD] for s in data["suggestions"]
        if sessions.APPROVAL_MARK_FIELD in s))


def kept_on_this_computer(project, **reported):
    """A session kept on this computer, as one made before 0.15.4 is,
    with NAMING_A_CODE and these reported values; its id."""
    session = AICodingSession(project_path=str(project / "data.qda"),
                              description="kept on this computer",
                              instruction=NAMING_A_CODE,
                              as_reported=reported)
    SessionManager(str(server.session_manager.storage_dir)).save_session(
        session)
    return session.session_id


class TestTheBatchJournalEntry:

    def test_one_entry_line_by_line_with_the_instruction_last(
            self, project, monkeypatch):
        """Test 5, with test 4 (a): one row under the AI coder name, named
        and dated as QualCoder names and dates a journal entry; for a
        session started here, its lines in order and no sentence on a
        session that came with the project; the instruction, which names
        a code, held whole on the last line; no passage, file name,
        other code name or reason; an approval not given here counted,
        and among those still to decide. The answer gives the entry's
        name, none of its lines."""
        monkeypatch.setattr(server, "_journal_now", lambda: FIXED)
        sid = start(instruction=NAMING_A_CODE, model="Claude Opus 5.5",
                    model_runs="provider",
                    files_read="fresh")["coding_session_id"]
        _first, second = approved(sid, ("Trust", QUOTE), ("Hope", LATER))
        not_given_here(project, sid, second)
        out = server.apply_codings(coding_session_id=sid)
        assert "Successfully Applied: 1" in out, out
        [entry] = journal()
        assert entry["owner"] == "AI-Test"
        assert entry["name"] == "Approved codings 2026-12-24 101500"
        assert JOURNAL_NAME_RE.match(entry["name"])
        assert datetime.strptime(entry["date"], JOURNAL_DATE)
        started = datetime.fromisoformat(server.session_manager.load_session(
            sid).created_at).strftime(JOURNAL_DATE)
        assert lines_of(entry) == [
            LINES["written"].format(time="2026-12-24 10:15:00"),
            LINES["session"].format(session=sid, started=started),
            LINES["model"].format(value="Claude Opus 5.5"),
            LINES["model_runs"].format(
                value=texts.MODEL_RUNS_WORDS["provider"]),
            LINES["files_read"].format(
                value=texts.FILES_READ_WORDS["fresh"]),
            LINES["batch"].format(codings=1, files=1, codes=1),
            LINES["not_here"].format(count=1),
            LINES["recorded"].format(
                total=2, rejected=0, pending=1,
                among=LINES["among"].format(count=1)),
            LINES["instruction"].format(instruction=NAMING_A_CODE)]
        for planted in (QUOTE, LATER, "int1", "Hope", "Doubt", "reason for"):
            assert planted not in entry["content"], planted
        assert texts.APPLY_JOURNAL_LINE.format(name=entry["name"]) in out
        assert not any(line in out for line in lines_of(entry))

    def test_a_file_changed_by_hand_is_said_so_and_its_text_made_harmless(
            self, project):
        """Test 4 (b): unsealed, so that the session came with the
        project, while the approval given here still counts; a lone
        surrogate in the model and one in the instruction, the marker in
        the instruction and a start that cannot be read. The batch is
        written; the entry says once that the session came with the
        project, holds U+FFFD for each surrogate, "not known" for the
        start, and the instruction whole and last; the row is text, and
        the session's file keeps what it holds."""
        sid = start(instruction=NAMING_A_CODE,
                    model="Claude Opus 5.5")["coding_session_id"]
        approved(sid, ("Trust", QUOTE))

        def by_hand(data):
            data["as_reported"]["model"] = "Claude\ud800Opus"
            data["instruction"] = "where Trust\udc00 is ##### kept whole"
            data["created_at"] = "yesterday"
        rewrite(project, sid, by_hand, seal=False)
        assert server.session_manager.load_session(
            sid).came_with_project is True
        out = server.apply_codings(coding_session_id=sid)
        assert "Successfully Applied: 1" in out, out
        [entry] = journal()
        lines = lines_of(entry)
        assert entry["content"].count(LINES["came_with_project"]) == 1
        assert lines[1:4] == [
            LINES["session"].format(session=sid, started=texts.NOT_KNOWN),
            LINES["came_with_project"],
            LINES["model"].format(value="Claude\ufffdOpus")]
        assert lines[-1].startswith(LINES["instruction"].format(
            instruction="where Trust\ufffd is "))
        assert lines[-1].endswith(" kept whole")
        assert "#####" not in entry["content"]
        assert not LONE_SURROGATE.search(entry["content"])
        with closing(sqlite3.connect(str(project / "data.qda"))) as conn:
            assert conn.execute("SELECT typeof(jentry) FROM journal"
                                ).fetchall() == [("text",)]
        held = stored(project, sid)
        assert held["as_reported"]["model"] == "Claude\ud800Opus"
        assert "\udc00" in held["instruction"]

    @pytest.mark.parametrize("instruction, said", [
        (["Trust", "a list"], texts.NOT_KNOWN),
        ("  ", texts.NO_INSTRUCTION)], ids=["a list", "empty"])
    def test_values_no_check_accepts_are_not_known(self, project,
                                                   instruction, said):
        """Test 4 (c): a model of 10,000 characters and a place the model
        runs that is not one of the choices read as "not known", as does
        an instruction that is not text; an empty one is "none
        recorded"; the batch is written."""
        sid = start(model="Claude Opus 5.5", model_runs="provider",
                    files_read="fresh")["coding_session_id"]
        approved(sid, ("Trust", QUOTE))

        def by_hand(data):
            data["as_reported"].update(model=LONG_MODEL, model_runs="x")
            data["instruction"] = instruction
        rewrite(project, sid, by_hand, seal=False)
        out = server.apply_codings(coding_session_id=sid)
        assert "Successfully Applied: 1" in out, out
        [entry] = journal()
        lines = lines_of(entry)
        assert lines[3:6] == [
            LINES["model"].format(value=texts.NOT_KNOWN),
            LINES["model_runs"].format(value=texts.NOT_KNOWN),
            LINES["files_read"].format(
                value=texts.FILES_READ_WORDS["fresh"])]
        assert lines[-1] == LINES["instruction"].format(instruction=said)
        assert "planted" not in entry["content"]

    def test_a_session_kept_on_this_computer_has_no_sentence(self, project):
        """Test 4 (d): a session kept on this computer has no seal and
        never came with the project, so its entry has no such sentence;
        a lone surrogate in its model is replaced all the same."""
        sid = kept_on_this_computer(project, model="Opus\ud800 5")
        approved(sid, ("Trust", QUOTE))
        session = server.session_manager.load_session(sid)
        assert session.kept_in == KEPT_ON_THIS_COMPUTER
        assert session.came_with_project is False
        assert session.as_reported["model"] == "Opus\ud800 5"
        out = server.apply_codings(coding_session_id=sid)
        assert "Successfully Applied: 1" in out, out
        [entry] = journal()
        assert LINES["model"].format(value="Opus\ufffd 5") in lines_of(entry)
        assert LINES["came_with_project"] not in entry["content"]
        assert not LONE_SURROGATE.search(entry["content"])

    def test_one_reading_of_the_clock_and_a_second_name_in_its_second(
            self, project, monkeypatch):
        """Test 6: with the clock fixed, a second batch in the same second
        takes the name with _2, and each entry's first line gives the
        time its name was stamped with; the second batch's coding already
        in the project is counted."""
        monkeypatch.setattr(server, "_journal_now", lambda: FIXED)
        first = start()["coding_session_id"]
        approved(first, ("Trust", QUOTE))
        assert "Successfully Applied: 1" in server.apply_codings(
            coding_session_id=first)
        second = start()["coding_session_id"]
        approved(second, ("Trust", QUOTE), ("Hope", LATER))
        assert "Successfully Applied: 1" in server.apply_codings(
            coding_session_id=second)
        entries = journal()
        assert [entry["name"] for entry in entries] == [
            "Approved codings 2026-12-24 101500",
            "Approved codings 2026-12-24 101500_2"]
        for entry in entries:
            assert lines_of(entry)[0] == LINES["written"].format(
                time=FIXED.strftime(JOURNAL_DATE))
        lines = lines_of(entries[1])
        assert lines[5:8] == [
            LINES["batch"].format(codings=1, files=1, codes=1),
            LINES["already"].format(count=1),
            LINES["recorded"].format(total=2, rejected=0, pending=0,
                                     among="")]

    def test_nothing_to_write_adds_no_entry_and_no_backup(self, project):
        """Test 7: every approved coding already in the project."""
        first = start()["coding_session_id"]
        approved(first, ("Trust", QUOTE))
        assert "Successfully Applied: 1" in server.apply_codings(
            coding_session_id=first)
        second = start()["coding_session_id"]
        approved(second, ("Trust", QUOTE))
        before = backups(project)
        out = server.apply_codings(coding_session_id=second)
        assert backups(project) == before
        assert len(journal()) == 1
        assert count(project, "code_text") == 1
        assert texts.APPLY_JOURNAL_LINE.split("{")[0] not in out
        assert texts.APPLY_JOURNAL_NOT_WRITTEN not in out

    @pytest.mark.parametrize("tool_set", ["full", "core"])
    def test_an_entry_that_cannot_be_written_leaves_the_batch_written(
            self, project, monkeypatch, caplog, tool_set):
        """Test 8: add_journal_entry raising, its message never shown or
        logged, the error's class alone logged: the coding is written
        with its receipt, and the answer says no entry was written; in
        the small tool set, without add_journal_entry, the line marks it
        as not available."""
        sid = start()["coding_session_id"]
        approved(sid, ("Trust", QUOTE))

        def refuse(self, *args, **kwargs):
            raise RuntimeError("planted secret of the failure")
        monkeypatch.setattr(QualcoderDatabase, "add_journal_entry", refuse)
        if tool_set == "core":
            server._apply_toolset("core")
            assert "add_journal_entry" not in server.mcp._tool_manager._tools
        caplog.set_level(logging.DEBUG)
        out = server.apply_codings(coding_session_id=sid)
        assert "Successfully Applied: 1" in out, out
        assert receipt_of(out)
        assert count(project, "code_text") == 1
        assert count(project, "journal") == 0
        line = texts.APPLY_JOURNAL_NOT_WRITTEN
        if tool_set == "core":
            line = line.replace("add_journal_entry", "add_journal_entry"
                                + server.NOT_IN_THIS_TOOL_SET)
        assert line in out
        assert "planted secret" not in out
        assert "planted secret" not in caplog.text
        assert "RuntimeError" in caplog.text

    def test_a_transaction_ended_by_the_attempt_rolls_the_batch_back(
            self, project, monkeypatch):
        """Test 8: an attempt that ends the batch's transaction: the batch
        is answered as rolled back, with the guard's text and the backup,
        and nothing is written; the suggestion stays approved."""
        sid = start()["coding_session_id"]
        [guid] = approved(sid, ("Trust", QUOTE))

        def end_the_transaction(self, *args, **kwargs):
            self.conn.rollback()
            raise sqlite3.OperationalError("planted")
        monkeypatch.setattr(QualcoderDatabase, "add_journal_entry",
                            end_the_transaction)
        failed = json.loads(server.apply_codings(coding_session_id=sid))
        assert failed["error"].endswith(texts.APPLY_JOURNAL_ROLLED_BACK)
        assert failed["applied_before_failure"] == 1
        assert Path(failed["backup_path"]).exists()
        assert count(project, "code_text") == 0
        assert count(project, "journal") == 0
        assert server.session_manager.load_session(
            sid).get_suggestion_by_guid(guid).status == "approved"

    def test_undo_takes_the_entry_back_with_the_codings(self, project):
        """Test 9: the batch's undo preview counts the entry beside its
        coding, and the undo removes both."""
        sid = start()["coding_session_id"]
        approved(sid, ("Trust", QUOTE))
        receipt = receipt_of(server.apply_codings(coding_session_id=sid))
        preview = json.loads(server.undo_changes(receipts=[receipt]))
        assert preview["preview"]["rows"] == {
            "removed": {"code_text": 1, "journal": 1}}
        done = undo_run(receipt)
        assert done.get("success") is True, done
        assert journal() == []
        assert count(project, "code_text") == 0


# ---------------------------------------------------------------------------
# Part 2, test 11: the run's note after the entries are rewritten
# ---------------------------------------------------------------------------

class TestTheRunsNoteOnEntriesAlreadyWritten:

    @pytest.mark.parametrize("extra, said", [
        ({"rewrite_memos": True}, False),
        ({"rewrite_memos": True, "memo_scope": "file"}, True),
        ({}, True),
    ], ids=["across the whole project", "this file's notes alone",
            "no notes rewritten"])
    def test_said_unless_the_run_rewrote_them(self, project, monkeypatch,
                                              extra, said):
        """The run's note says that entries already written keep the name
        until a run rewrites them, unless this run rewrote the notes
        across the whole project; nothing else in the note changes."""
        done, _text, ids = the_run(project, monkeypatch, extra=extra)
        assert done.get("success") is True, done
        listed = sorted([ids["whole_word"], ids["inside_a_word"]])
        places = {ids["whole_word"]: KEPT_IN_PROJECT,
                  ids["inside_a_word"]: KEPT_ON_THIS_COMPUTER}
        assert names_note(done) == \
            texts.PSEUDONYMISE_INSTRUCTION_NAMES_NOTE.format(
                count=2, whole=1,
                where=server._sessions_where(listed, places),
                entries=(texts.PSEUDONYMISE_INSTRUCTION_NAMES_ENTRIES
                         if said else ""))


# ---------------------------------------------------------------------------
# Part 2, after the review: what the documents say of the entry, held to
# what Exegete does
# ---------------------------------------------------------------------------

REPO = Path(__file__).resolve().parent.parent
# The documents that say what a batch's entry holds and what can change
# it, each of which must still say it; the changelog's fragments are read
# besides, while there are any, and must not say otherwise
ENTRY_DOCUMENTS = ("PRIVACY.md", "AI_CODING_GUIDE.md", "TOOLS.md")
# An instruction that quotes a passage of file 1, not the one coded
QUOTING = f"where Trust is spoken of, as in '{LATER}'; one code"
# A sentence that says a passage is not there (a passage not coded is
# another matter), and one that says Exegete itself adds none
NO_PASSAGE = re.compile(r"\bno passages?\b(?! (?:is )?coded)")
ADDS_NO_PASSAGE = re.compile(r"\bExegete(?: itself)? adds no passage")
# A sentence that says Exegete cannot change or delete an entry, and what
# each such sentence must name: an undo, a restore, the run, and the date
# the run gives the entry
UNCHANGED = re.compile(r"\b(?:cannot|does not(?: yet)?|never) "
                       r"(?:change|edit|delete)\b[^.;:]*\bentr(?:y|ies)\b")
WHAT_CHANGES_AN_ENTRY = (r"\bundo", r"\brestor", r"\brewrite_memos\b",
                         r"\bdate\b")


def on_the_journal(path):
    """The sentences of a document's paragraphs that name the journal:
    each paragraph's lines joined and its list marks taken off, then split
    after a full stop, a semicolon or a colon."""
    found = []
    for paragraph in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
        if "journal" in paragraph:
            joined = re.sub(r"\s*\n\s*(?:[-*] )?", " ", paragraph.strip())
            found += re.split(r"(?<=[.;:])\s+", joined)
    return found


def entry_documents():
    """Each document's name and its sentences on the journal:
    ENTRY_DOCUMENTS, then the changelog's fragments."""
    paths = ([REPO / name for name in ENTRY_DOCUMENTS]
             + sorted((REPO / "changelog.d").glob("*.md")))
    return {path.name: on_the_journal(path) for path in paths}


class TestWhatTheDocumentsSayOfTheEntry:

    def test_an_instruction_can_quote_a_passage_and_exegete_adds_none(
            self, project):
        """An instruction that quotes a passage puts it in the entry,
        while the passage coded is not there; so where the documents speak
        of the journal, a passage is said not to be there only in that
        Exegete itself adds none, as PRIVACY.md and the guide say."""
        sid = start(instruction=QUOTING)["coding_session_id"]
        approved(sid, ("Trust", QUOTE))
        assert "Successfully Applied: 1" in server.apply_codings(
            coding_session_id=sid)
        [entry] = journal()
        assert LATER in entry["content"]
        assert QUOTE not in entry["content"]
        said = entry_documents()
        for name in ("PRIVACY.md", "AI_CODING_GUIDE.md"):
            assert any(ADDS_NO_PASSAGE.search(sentence)
                       for sentence in said[name]), name
        for name, sentences in said.items():
            for sentence in sentences:
                if NO_PASSAGE.search(sentence):
                    assert ADDS_NO_PASSAGE.search(sentence), (name, sentence)

    def test_a_run_across_the_whole_project_rewrites_the_entry(
            self, project, monkeypatch):
        """A pseudonymisation run with rewrite_memos across the whole
        project rewrites the names in a batch's entry and gives it the
        run's date; so every sentence of the documents saying that
        Exegete cannot change or delete an entry names that run, and the
        date, beside an undo and a restore, and PRIVACY.md, the guide and
        TOOLS.md each say it."""
        sid = start(instruction=WHOLE_WORD)["coding_session_id"]
        approved(sid, ("Trust", QUOTE))
        assert "Successfully Applied: 1" in server.apply_codings(
            coding_session_id=sid)
        [entry] = journal()
        assert "Thomas" in entry["content"]
        # An earlier date, set by hand, so that the run's own shows
        with closing(sqlite3.connect(str(project / "data.qda"))) as conn:
            conn.execute("UPDATE journal SET date = ? WHERE jid = ?",
                         ("2000-01-01 00:00:00", entry["id"]))
            conn.commit()
        done, _text, _ids = the_run(project, monkeypatch,
                                    extra={"rewrite_memos": True})
        assert done.get("success") is True, done
        [after] = [found for found in journal() if found["id"] == entry["id"]]
        assert after["content"] == entry["content"].replace("Thomas", "Ruben")
        assert after["date"] > "2000-01-01 00:00:00"
        said = {name: [sentence for sentence in sentences
                       if UNCHANGED.search(sentence)]
                for name, sentences in entry_documents().items()}
        for name in ENTRY_DOCUMENTS:
            assert said[name], f"{name} no longer says what changes an entry"
        for name, sentences in said.items():
            for sentence in sentences:
                for way in WHAT_CHANGES_AN_ENTRY:
                    assert re.search(way, sentence), (name, way, sentence)
