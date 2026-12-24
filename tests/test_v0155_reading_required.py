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
import re
import sqlite3
from pathlib import Path

import pytest

import exegete.server as server
from exegete.database import is_this_servers_backup_name
from exegete.texts import (READING_MISSING, READING_NOT_GIVEN,
                           READING_REQUIRED, REASON_MISSING,
                           REASON_NOT_GIVEN, REASON_REQUIRED)

from test_v014_coding_loop import (COPE, EXPLICIT, STRESSED, call, item,
                                   jcall, new_session, record, rows)
from test_v0152_undo_record import receipt_of

AI_CODER = "AI Coding Assistant"
# The fixture file's first sentence
OPENING = "This is interview text."
# A reason no character of which shows on screen: a zero-width space
# alone, and a byte order mark alone
UNSEEN = ["\u200b", "\ufeff"]
LONE_SURROGATE = re.compile("[\ud800-\udfff]")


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


def review_line(sid, guid, head):
    """The line beginning with `head` in the review of one suggestion,
    its spaces made single."""
    review = call("review_suggestions", coding_session_id=sid,
                  suggestion_guids=[guid])
    [line] = [text for text in review.splitlines() if text.startswith(head)]
    return " ".join(line.split())


def three_decided(sid, **fields):
    """Three suggestions changed as an earlier version could leave them,
    then one left pending, one approved and one rejected; their guids in
    that order."""
    guids = [r["guid"] for r in record(
        sid, item(), item(COPE, "Coping"), item(OPENING))["recorded"]]
    for guid in guids:
        changed_in_the_session(sid, guid, **fields)
    decide(sid, approve=[guids[1]], reject=[guids[2]])
    return guids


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
        item(reasoning=UNSEEN[0]),                           # 7
        item(reasoning=UNSEEN[1]),                           # 8
    )
    reasons = {r["index"]: r["reason"] for r in out["rejected"]}
    for index in (0, 1, 2, 3, 7, 8):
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


def test_the_reviews_reading_line_advises_only_where_it_helps(setup_server):
    """The review's line for a suggestion without its reading (v0.15.5):
    shown as pending, the way to label it; shown as approved, reopening
    it first; rejected, the line alone, since nothing will apply it."""
    sid = new_session()
    pending, approved, rejected = three_decided(sid, reading=None)
    lines = {guid: review_line(sid, guid, "**Reading:**")
             for guid in (pending, approved, rejected)}
    for guid in lines:
        assert lines[guid].startswith(f"**Reading:** {READING_NOT_GIVEN}")
    assert "edit_suggestion's reading" in lines[pending]
    assert "refused when applied" in lines[pending]
    assert "reopen" not in lines[pending]
    advice = lines[approved]
    assert "refused when applied" in advice
    assert advice.index("reopen=[this guid]") < advice.index(
        "edit_suggestion's reading")
    assert lines[rejected] == f"**Reading:** {READING_NOT_GIVEN}"


def test_the_reviews_reason_line_says_the_apply_refuses_it(setup_server):
    """The review's line for a suggestion without a reason (v0.15.5),
    or with one no character of which shows: refused when applied, said
    only of one that could still be applied."""
    sid = new_session()
    pending, approved, rejected = three_decided(sid, reasoning=UNSEEN[0])
    lines = {guid: review_line(sid, guid, "**Reason:**")
             for guid in (pending, approved, rejected)}
    for guid in (pending, approved):
        assert lines[guid] == (f"**Reason:** {REASON_NOT_GIVEN}; it is "
                               f"refused when applied"), lines[guid]
    assert lines[rejected] == f"**Reason:** {REASON_NOT_GIVEN}"
    # a reason that shows, with an invisible character in it, is the reason
    visible = record(sid, item(COPE, "Stress", reasoning="\u200bcopes"))
    shown = review_line(sid, visible["recorded"][0]["guid"], "**Reason:**")
    assert shown == "**Reason:** \u200bcopes"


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

@pytest.mark.parametrize("reason", ["", "   ", " \r\n "] + UNSEEN,
                         ids=["empty", "spaces", "line-break",
                              "zero-width-space", "byte-order-mark"])
def test_an_approved_suggestion_without_a_reason_stops_the_apply(
        setup_server, qualcoder_db_path, reason):
    """As recorded before this version: a reading and an empty reason,
    or one of white space alone, which a memo would drop after the
    label, or one no character of which shows. The review says, before
    the apply, that it is refused when applied."""
    sid = new_session()
    guid = record(sid, item())["recorded"][0]["guid"]
    changed_in_the_session(sid, guid, reasoning=reason)
    decide(sid, approve=[guid])
    line = review_line(sid, guid, "**Reason:**")
    assert line.startswith(f"**Reason:** {REASON_NOT_GIVEN}"), line
    assert "refused when applied" in line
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
    # The reading is required while the project's labels are on, the
    # default (v0.15.5: the researcher can turn them off)
    assert "required unless the researcher has turned the project's " \
        "reading labels off" in recording
    applying = _flat(tools["apply_codings"].description)
    assert "the suggestion must have a reason and, unless the researcher " \
        "has turned the project's reading labels off, a reading" in applying
    assert "even for one suggestion, nothing is written" in applying
    editing = _flat(tools["edit_suggestion"].description)
    assert "Exegete refuses to apply it until it is labelled again" \
        in editing
    assert "its memo would carry the reason only" not in editing
    started = jcall("start_coding_session", file_ids=[1],
                    instruction="test")["instructions"]
    assert "reasoning is required; there is no score" in _flat(started)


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


# =============================================================================
# 7. NO TEXT A SESSION'S FILE HOLDS STOPS AN ANSWER
# =============================================================================

def by_hand(sid, change):
    """The session's file changed as one changed by hand or damaged is,
    and left unsealed, so that the session came with the project; each
    approval given here still counts, its mark covering none of the texts
    changed."""
    path = Path(server.session_manager.session_file(sid))
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    assert server.session_manager.load_session(sid).came_with_project


def planted(data):
    """A lone surrogate in the instruction, the model, each suggestion's
    file name and the AI coder name the session recorded."""
    data["instruction"] = "test\ud800 instruction"
    data["as_reported"]["model"] = "Claude\udc00Opus"
    data["ai_coder_name_at_record"] = "Earlier\udfff Name"
    for entry in data["suggestions"]:
        entry["file_name"] = "interview\ud83d.txt"


def test_no_text_a_session_file_holds_stops_an_answer(setup_server,
                                                       qualcoder_db_path):
    """A lone surrogate, possible only in a session file changed by hand
    or damaged, in a session that came with the project: each answer that
    opens with the lines saying so is encoded whole, the surrogates
    replaced by U+FFFD, the apply's undo receipt included; the session's
    file keeps what it holds (v0.15.5)."""
    first = jcall("start_coding_session", file_ids=[1], instruction="test",
                  model="Claude Opus 5.5")["coding_session_id"]
    written, later = [r["guid"] for r in record(
        first, item(), item(COPE, "Coping"))["recorded"]]
    decide(first, approve=[written])
    proposed = jcall("propose_codes", coding_session_id=first, proposals=[{
        "name": "Deadlines", "memo": "Time pressure", "rationale": "stated",
        "example_segments": [{"file_id": 1, "segment_text": STRESSED}]}])
    assert proposed["recorded"], proposed
    by_hand(first, planted)
    answers = {
        "review_suggestions": call("review_suggestions",
                                   coding_session_id=first),
        "review_proposals": call("review_proposals",
                                 coding_session_id=first),
        "update_suggestion_status": decide(first, approve=[later]),
        "apply_codings, after a write": apply(first)}
    # the same passage again, in a second session: already in the project
    second = jcall("start_coding_session", file_ids=[1], instruction="test",
                   model="Claude Opus 5.5")["coding_session_id"]
    decide(second, approve=[record(second, item())["recorded"][0]["guid"]])
    by_hand(second, planted)
    answers["apply_codings, nothing to write"] = apply(second)
    for tool, answer in answers.items():
        assert answer.startswith("**This session came with the project**"), \
            (tool, answer[:200])
        answer.encode("utf-8")
        assert not LONE_SURROGATE.search(answer), tool
        assert "test\ufffd instruction" in answer, tool
    assert "**File:** interview\ufffd.txt" in answers["review_suggestions"]
    assert "Deadlines" in answers["review_proposals"]
    written_answer = answers["apply_codings, after a write"]
    assert "Successfully Applied: 2" in written_answer, written_answer
    assert receipt_of(written_answer)
    assert "Earlier\ufffd Name" in written_answer
    assert "interview\ufffd.txt" in written_answer
    assert "Nothing to write" in answers["apply_codings, nothing to write"]
    kept = json.loads(Path(server.session_manager.session_file(
        first)).read_text(encoding="utf-8"))
    assert kept["instruction"] == "test\ud800 instruction"
