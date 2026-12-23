# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5, a record of each coding session: what the assistant reports
at the start (part 1 of qc40-ai-study/v015/DESIGN_0155_session-record.md).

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

The tests pin facts and refusals; the start line's words are read from
texts.py, not repeated here.
"""

import asyncio
import json
import logging
import sys
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).parent))

import exegete.server as server  # noqa: E402
from exegete import private_files, sessions, texts  # noqa: E402
from exegete.database import (MAX_CODER_NOTE_LENGTH,  # noqa: E402
                              validate_coder_note)

from test_v014_server_wide import QUOTE  # noqa: E402
from test_v0152_undo_record import (make_project,  # noqa: E402
                                    server_state)  # noqa: F401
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
