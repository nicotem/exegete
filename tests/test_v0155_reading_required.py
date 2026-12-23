# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: a reason is required when a suggestion is recorded, and its
reason and its reading label when it is applied.

Every coding Exegete writes carries its reading (explicit or
interpretive) and its reason in its memo. record_suggestions refuses a
suggestion without a reason, after every refusal it made before, so each
keeps its own reason. apply_codings refuses an approved suggestion
without a reason (recorded by an earlier version, when none was
required) or without a reading (recorded before v0.14, or cleared by a
change of code): one such suggestion stops the whole apply, with nothing
written and no backup, as every other check does. A suggestion whose
identical coding is already in the project, as an apply cut short after
its commit leaves it, is spared and marked applied.

Calls go through FastMCP's own call path, on the conftest's fixture
project (file 1: "This is interview text. I feel stressed about
deadlines. I cope by exercising."; codes 1 Stress and 2 Coping).
"""

import json
import sqlite3
from pathlib import Path

import pytest

import exegete.server as server
from exegete.database import is_this_servers_backup_name
from exegete.texts import (READING_MISSING, READING_REQUIRED,
                           REASON_MISSING, REASON_REQUIRED)

from test_v014_coding_loop import (COPE, EXPLICIT, STRESSED, call, item,
                                   jcall, new_session, record, rows)

AI_CODER = "AI Coding Assistant"


def decide(sid, **lists):
    return call("update_suggestion_status", coding_session_id=sid, **lists)


def apply(sid):
    return call("apply_codings", coding_session_id=sid)


def as_json(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


def codings(project):
    return rows(project, "SELECT * FROM code_text ORDER BY ctid")


def backups(project):
    """Exegete's backups beside the project."""
    folder = Path(project)
    prefix = f"{folder.stem}_backup_"
    return {entry.name for entry in folder.parent.iterdir()
            if is_this_servers_backup_name(entry.name, prefix)}


def refused_for(answer, guid):
    """The reasons an apply refused one suggestion for."""
    body = as_json(answer)
    assert body is not None and "error" in body, answer
    assert "nothing was written and no backup was created" in body["error"]
    return [f["reason"] for f in body["failures"] if f["guid"] == guid]


def changed_in_the_session(sid, guid, **fields):
    """A suggestion as an earlier version could leave it, changed
    through the session's own save, so that an approval given after it
    covers it as it is."""
    session = server.session_manager.load_session(sid)
    sugg = session.get_suggestion_by_guid(guid)
    for name, value in fields.items():
        setattr(sugg, name, value)
    server.session_manager.save_session(session)


def without_its_reading(sid):
    """A labelled suggestion approved, then moved to another code without
    a new reading, and approved again: its reading is cleared."""
    guid = record(sid, item())["recorded"][0]["guid"]          # explicit
    decide(sid, approve=[guid])
    decide(sid, reopen=[guid])
    moved = jcall("edit_suggestion", coding_session_id=sid,
                  suggestion_guid=guid, code_name="Coping")
    assert moved["reading"] is None and "reading_cleared" in moved
    decide(sid, approve=[guid])
    return guid


# =============================================================================
# 1. THE RECORD: A REASON IS REQUIRED, CHECKED LAST
# =============================================================================

def test_a_suggestion_without_a_reason_is_refused_after_every_other_check(
        setup_server):
    sid = new_session()
    no_key = item()
    del no_key["reasoning"]
    out = record(
        sid,
        no_key,                                              # 0
        item(reasoning=None),                                # 1
        item(reasoning=""),                                  # 2
        item(reasoning=" \r\n\t "),                          # 3
        {"file_id": 1, "code_name": "Stress",                # 4: neither
         "segment_text": STRESSED},
        {"file_id": 1, "code_name": "Stress", "reading": "explicit",
         "segment_text": "words that are not in the file"},  # 5
        item(COPE, "Coping"),                                # 6: whole
    )
    reasons = {r["index"]: r["reason"] for r in out["rejected"]}
    for index in (0, 1, 2, 3):
        assert reasons[index] == REASON_REQUIRED, index
    # a refusal made before this version keeps its own reason
    assert reasons[4] == READING_REQUIRED
    assert reasons[5] != REASON_REQUIRED
    assert "was not found in the file" in reasons[5]
    assert out["recorded_count"] == 1
    assert out["recorded"][0]["code_name"] == "Coping"
    stored = server.session_manager.load_session(sid).suggestions
    assert [s.reasoning for s in stored] == ["reason for Coping"]
    # a duplicate is still skipped, not refused, without its reason
    again = item(COPE, "Coping")
    del again["reasoning"]
    out = record(sid, again)
    assert out["skipped_duplicates"] == 1 and out["rejected_count"] == 0


# =============================================================================
# 2. THE APPLY: A SUGGESTION WITHOUT ITS READING
# =============================================================================

def test_an_approved_suggestion_without_a_reading_stops_the_apply(
        setup_server, qualcoder_db_path):
    sid = new_session()
    guid = without_its_reading(sid)
    before, kept = codings(qualcoder_db_path), backups(qualcoder_db_path)
    answer = apply(sid)
    assert refused_for(answer, guid) == [READING_MISSING]
    assert codings(qualcoder_db_path) == before
    assert backups(qualcoder_db_path) == kept
    stats = server.session_manager.load_session(sid).get_statistics()
    assert stats["approved"] == 1 and stats.get("applied", 0) == 0


def test_once_labelled_again_it_is_applied_with_its_reading_first(
        setup_server, qualcoder_db_path):
    sid = new_session()
    guid = without_its_reading(sid)
    assert refused_for(apply(sid), guid) == [READING_MISSING]
    decide(sid, reopen=[guid])
    jcall("edit_suggestion", coding_session_id=sid, suggestion_guid=guid,
          reading="explicit")
    decide(sid, approve=[guid])
    assert "Codings applied" in apply(sid)
    memo = rows(qualcoder_db_path, "SELECT memo FROM code_text WHERE "
                "owner = ?", (AI_CODER,))
    assert [m["memo"] for m in memo] == [EXPLICIT + "\n\nreason for Stress"]


def test_a_session_as_v013_wrote_it_is_refused_until_labelled(
        setup_server, qualcoder_db_path):
    """A pre-v0.14 suggestion carries a confidence number and no label."""
    guid = "0f0f0f0f-0000-4000-8000-0000000000aa"
    data = {
        "session_id": "0f0f0f0f-0000-4000-8000-000000000013",
        "created_at": "2026-09-01T10:00:00",
        "last_modified": "2026-09-01T10:00:00",
        "project_path": str(Path(qualcoder_db_path) / "data.qda"),
        "file_ids": [1], "code_names": ["Stress"],
        "instruction": "", "min_confidence": 0.7,
        "suggestions": [{
            "file_id": 1, "file_name": "interview.txt", "code_id": 1,
            "code_name": "Stress", "start_pos": 24, "end_pos": 56,
            "segment_text": STRESSED, "reasoning": "old reason",
            "confidence": 0.85, "status": "approved", "guid": guid}],
    }
    folder = Path(server.session_manager.storage_dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"session_{data['session_id']}.json").write_text(
        json.dumps(data))
    before, kept = codings(qualcoder_db_path), backups(qualcoder_db_path)
    assert refused_for(apply(data["session_id"]), guid) == [READING_MISSING]
    assert codings(qualcoder_db_path) == before
    assert backups(qualcoder_db_path) == kept


# =============================================================================
# 3. THE APPLY: A SUGGESTION WITHOUT ITS REASON
# =============================================================================

@pytest.mark.parametrize("reason", ["", "   ", " \r\n "],
                         ids=["empty", "spaces", "line-break"])
def test_an_approved_suggestion_without_a_reason_stops_the_apply(
        setup_server, qualcoder_db_path, reason):
    """As recorded before this version: a reading and an empty reason,
    or one of white space alone, which a memo would drop after the
    label."""
    sid = new_session()
    guid = record(sid, item())["recorded"][0]["guid"]
    changed_in_the_session(sid, guid, reasoning=reason)
    decide(sid, approve=[guid])
    before, kept = codings(qualcoder_db_path), backups(qualcoder_db_path)
    assert refused_for(apply(sid), guid) == [REASON_MISSING]
    assert codings(qualcoder_db_path) == before
    assert backups(qualcoder_db_path) == kept


def test_one_refused_suggestion_stops_the_others_too(setup_server,
                                                     qualcoder_db_path):
    sid = new_session()
    whole, bare = [r["guid"] for r in record(
        sid, item(), item(COPE, "Coping"))["recorded"]]
    changed_in_the_session(sid, bare, reasoning="")
    decide(sid, approve=[whole, bare])
    before = codings(qualcoder_db_path)
    answer = apply(sid)
    assert refused_for(answer, bare) == [REASON_MISSING]
    assert refused_for(answer, whole) == []
    assert codings(qualcoder_db_path) == before


# =============================================================================
# 4. A CODING ALREADY IN THE PROJECT IS SPARED
# =============================================================================

def test_one_already_written_is_spared_and_marked_applied(
        setup_server, qualcoder_db_path):
    """An apply cut short after its commit leaves the codings written and
    the suggestions approved: one without a reading and one without a
    reason are then found, not refused."""
    sid = new_session()
    unlabelled, unreasoned = [r["guid"] for r in record(
        sid, item(), item(COPE, "Coping"))["recorded"]]
    changed_in_the_session(sid, unlabelled, reading=None)
    changed_in_the_session(sid, unreasoned, reasoning="")
    decide(sid, approve=[unlabelled, unreasoned])
    session = server.session_manager.load_session(sid)
    conn = sqlite3.connect(str(Path(qualcoder_db_path) / "data.qda"))
    for sugg in session.suggestions:
        conn.execute(
            "INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, "
            "date, memo) VALUES (?, ?, ?, ?, ?, ?, '2026-12-23', 'as "
            "written')", (sugg.code_id, sugg.file_id, sugg.segment_text,
                          sugg.start_pos, sugg.end_pos, AI_CODER))
    conn.commit()
    conn.close()
    before, kept = codings(qualcoder_db_path), backups(qualcoder_db_path)
    answer = apply(sid)
    assert as_json(answer) is None, answer             # nothing refused
    assert "Nothing to write" in answer
    assert codings(qualcoder_db_path) == before
    assert backups(qualcoder_db_path) == kept
    stats = server.session_manager.load_session(sid).get_statistics()
    assert stats["applied"] == 2 and stats["approved"] == 0


# =============================================================================
# 5. A CODE RENAMED SINCE: THE WAY BACK PASSES A READING
# =============================================================================

def test_the_renamed_codes_way_back_passes_a_reading(setup_server,
                                                     qualcoder_db_path):
    sid = new_session()
    guid = record(sid, item())["recorded"][0]["guid"]
    decide(sid, approve=[guid])
    conn = sqlite3.connect(str(Path(qualcoder_db_path) / "data.qda"))
    conn.execute("UPDATE code_name SET name = 'Strain' WHERE cid = 1")
    conn.commit()
    conn.close()
    [renamed] = refused_for(apply(sid), guid)
    flat = " ".join(renamed.split())
    assert "pass a reading (explicit or interpretive) in the same call" \
        in flat
    # naming the code alone clears the reading, and the apply refuses it
    decide(sid, reopen=[guid])
    jcall("edit_suggestion", coding_session_id=sid, suggestion_guid=guid,
          code_name="Strain")
    decide(sid, approve=[guid])
    assert refused_for(apply(sid), guid) == [READING_MISSING]
    # as the refusal says: the code and a reading in the same call
    decide(sid, reopen=[guid])
    jcall("edit_suggestion", coding_session_id=sid, suggestion_guid=guid,
          code_name="Strain", reading="explicit")
    decide(sid, approve=[guid])
    assert "Codings applied" in apply(sid)


# =============================================================================
# 6. WHAT THE TEXTS SAY
# =============================================================================

def _flat(text):
    return " ".join(text.split())


def test_the_texts_say_a_reason_is_required_and_a_label_before_the_apply(
        setup_server):
    tools = server.mcp._tool_manager._tools
    recording = _flat(tools["record_suggestions"].description)
    assert "reasoning (str, required)" in recording
    assert "a suggestion without one is refused" in recording
    applying = _flat(tools["apply_codings"].description)
    assert "the suggestion must have a reason and a reading" in applying
    assert "even for one suggestion, nothing is written" in applying
    editing = _flat(tools["edit_suggestion"].description)
    assert "Exegete refuses to apply it until it is labelled again" \
        in editing
    assert "its memo would carry the reason only" not in editing
    started = jcall("start_coding_session", file_ids=[1],
                    instruction="test")["instructions"]
    assert "reasoning is required; there is no score" in _flat(started)
    for line in (server.READING_NOT_GIVEN, server.READING_CLEARED):
        assert line.endswith("or it is refused when applied"), line


def test_the_answers_say_so_too(setup_server):
    sid = new_session()
    guid = record(sid, item())["recorded"][0]["guid"]
    moved = jcall("edit_suggestion", coding_session_id=sid,
                  suggestion_guid=guid, code_name="Coping")
    assert "Exegete refuses to apply it until it is labelled again" \
        in moved["reading_cleared"]
    review = _flat(call("review_suggestions", coding_session_id=sid))
    assert "give one with edit_suggestion's reading, or it is refused " \
        "when applied" in review
    other = new_session()
    g = record(other, item(COPE, "Coping"))["recorded"][0]["guid"]
    decide(other, approve=[g])
    applied = _flat(apply(other))
    assert "Each memo gives the reading first (explicit or interpretive), " \
        "then the reason." in applied
    assert "had no reading" not in applied
