# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: a suggestion's passage and its reading changed in one call
keep the reading given.

edit_suggestion checks each position it is given in a loop whose
variable bore the name the reading given was kept under, so a call that
changed the passage and the reading together stored the name of the
last position argument, `end_pos`, as the reading. The answer said the
reading went to `end_pos` and the session's file held it; the review
then showed no reading, and apply_codings refused the suggestion for
want of one. By each route to a new passage (`start_pos` and `end_pos`,
`segment_text`, `use_alternative`), the reading given is now the reading
the answer names, the file keeps and the review shows, and the coding
written carries it first in its memo; a position that is not a whole
number is still refused by its own name.

Calls go through FastMCP's own call path, on the conftest's fixture
project (file 1: "This is interview text. I feel stressed about
deadlines. I cope by exercising."; codes 1 Stress and 2 Coping), except
where a test says why not.
"""

import json

import pytest

import exegete.server as server
from exegete.sessions import reading_in_words

from test_v014_coding_loop import (INTERPRETIVE, call, item, jcall,
                                   new_session, record, rows)

AI_CODER = "AI Coding Assistant"
# Each route to a new passage for the suggestion recorded on "I feel
# stressed about deadlines." (positions 24-56)
ROUTES = {
    "start_pos and end_pos": {"start_pos": 24, "end_pos": 39},
    "segment_text": {"segment_text": "stressed about deadlines"},
    "use_alternative": {"use_alternative": "longer"},
}


def kept_in_the_file(sid, guid) -> dict:
    path = server.session_manager.session_file(sid)
    data = json.loads(path.read_text(encoding="utf-8"))
    [kept] = [s for s in data["suggestions"] if s["guid"] == guid]
    return kept


@pytest.mark.parametrize("route", list(ROUTES))
def test_the_reading_given_with_a_new_passage_is_the_one_kept(
        setup_server, qualcoder_db_path, route):
    sid = new_session()
    guid = record(sid, item())["recorded"][0]["guid"]          # explicit
    out = jcall("edit_suggestion", coding_session_id=sid,
                suggestion_guid=guid, reading="interpretive",
                **ROUTES[route])
    assert out.get("success") is True, out
    assert "span" in out["changes"]
    # the answer
    assert out["reading"] == "interpretive"
    assert out["changes"]["reading"] == {"from": "explicit",
                                         "to": "interpretive"}
    # the session's file
    kept = kept_in_the_file(sid, guid)
    assert (kept["reading"], kept["reading_cleared"]) == ("interpretive",
                                                          False)
    # the review
    review = call("review_suggestions", coding_session_id=sid,
                  suggestion_guids=[guid])
    assert f"**Reading:** {reading_in_words('interpretive')}" in review
    # the apply: the coding written at the new passage, its reading first
    call("update_suggestion_status", coding_session_id=sid, approve=[guid])
    answer = call("apply_codings", coding_session_id=sid)
    assert "Successfully Applied: 1" in answer, answer
    [coding] = rows(qualcoder_db_path, "SELECT pos0, pos1, seltext, memo "
                    "FROM code_text WHERE owner = ?", (AI_CODER,))
    assert f"{coding['pos0']}-{coding['pos1']}" == out["changes"]["span"]["to"]
    assert coding["seltext"] == out["segment_text"]
    assert coding["memo"] == INTERPRETIVE + "\n\nreason for Stress"


@pytest.mark.parametrize("reading", [None, "interpretive"])
@pytest.mark.parametrize("positions, named, other", [
    ({"start_pos": True, "end_pos": 39}, "start_pos", "end_pos"),
    ({"start_pos": 24, "end_pos": 39.5}, "end_pos", "start_pos"),
], ids=["start_pos", "end_pos"])
def test_a_position_not_a_whole_number_is_refused_by_its_own_name(
        setup_server, positions, named, other, reading):
    """Called directly: FastMCP's own call path refuses 39.5 for a whole
    number, and gives True as 1, before Exegete is reached. The refusal
    names the argument, never the reading given beside it, and nothing
    is saved."""
    sid = new_session()
    guid = record(sid, item())["recorded"][0]["guid"]
    path = server.session_manager.session_file(sid)
    before = path.read_bytes()
    out = json.loads(server.edit_suggestion(
        coding_session_id=sid, suggestion_guid=guid, reading=reading,
        **positions))
    assert "must be an integer" in out["error"], out
    assert named in out["error"] and other not in out["error"]
    assert "interpretive" not in out["error"]
    assert path.read_bytes() == before
