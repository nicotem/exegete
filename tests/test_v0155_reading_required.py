# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: a reason is required when a suggestion is recorded.

The reason becomes the applied coding's memo. record_suggestions refuses
a suggestion without a reason, after every refusal it made before, so
each keeps its own reason.

Calls go through FastMCP's own call path, on the conftest's fixture
project (file 1: "This is interview text. I feel stressed about
deadlines. I cope by exercising."; codes 1 Stress and 2 Coping).
"""

import exegete.server as server
from exegete.texts import READING_REQUIRED, REASON_REQUIRED

from test_v014_coding_loop import (COPE, STRESSED, item, jcall, new_session,
                                   record)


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
# 2. WHAT THE TEXTS SAY
# =============================================================================

def _flat(text):
    return " ".join(text.split())


def test_the_texts_say_a_reason_is_required(setup_server):
    tools = server.mcp._tool_manager._tools
    recording = _flat(tools["record_suggestions"].description)
    assert "reasoning (str, required)" in recording
    assert "a suggestion without one is refused" in recording
    started = jcall("start_coding_session", file_ids=[1],
                    instruction="test")["instructions"]
    assert "reasoning is required; there is no score" in _flat(started)
