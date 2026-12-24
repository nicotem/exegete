# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: the text shown around a suggested passage comes from the
passage's own paragraph or speaker turn.

The review shows the paragraph or turn that holds a passage. One longer
than both 1,500 characters and four times the passage gave way to one
sentence either side, taken from the whole file's sentences, which run
across a paragraph break: a passage opening a paragraph came with the
last sentence of the paragraph before, and one closing a turn with the
next speaker's words. The side had no limit, and a script whose
sentence end the rule does not read (Chinese, Japanese) came with
nothing around it. The sentences now come from the passage's own
paragraph or turn alone, each side at most 3,000 characters, cut at a
sentence's edge, else at a space, else at the 3,000th character; the
review says how much of the paragraph or turn it leaves out, and shows
a cut turn's speaker label. get_coding_session_info gives the file's own
text alone, as before. The "longer" span offered for a passage in a long
paragraph keeps to that paragraph too, in the review's preview and when
applied.

The heading says when a side was cut where no sentence end was read,
and a passage across a paragraph break is shown in its paragraphs.

Calls go through FastMCP's own call path, on the conftest's fixture
project, with files of each test's own added to it.
"""

from pathlib import Path

import pytest

import exegete.server as server
from exegete import parts

from test_v014_coding_loop import (_sql, call, item, jcall, new_session,
                                   record)

PASSAGE = "I feel stressed about deadlines every week."
# One paragraph's worth of sentences: 40 of 45 characters, 1,800 in all
FILLER = "Another sentence of the same long paragraph. " * 40
LONG = FILLER.rstrip()
# A transcript with no blank line: each line is a turn, "P1" and
# "Interviewer" open more than one, so both are speakers
OPENING = ("Interviewer: How is work?\nP1: Fine, mostly.\n"
           "Interviewer: And the deadlines?\n")
CLOSING = "\nInterviewer: And at home?\nP1: Calm.\n"


def mark(count, of):
    """The review's mark where part of a paragraph or turn is not shown."""
    return f"[… {count:,} characters of this {of} not shown …]"


def reviewed(db_path, text, *passages, file_id=31, guids=False):
    """`text` added as a file of its own, a suggestion recorded on each
    passage, and the review and get_coding_session_info's entries."""
    _sql(db_path, "INSERT INTO source (id, name, fulltext, owner, date) "
         "VALUES (?, ?, ?, 'T', '2024-01-01')",
         (file_id, f"f{file_id}.txt", text))
    sid = new_session(file_ids=[file_id])
    recorded = record(sid, *[item(p or PASSAGE, file_id=file_id)
                             for p in (passages or (PASSAGE,))])
    names = [r["guid"] for r in recorded["recorded"]]
    assert len(names) == len(passages or (PASSAGE,)), recorded
    review = call("review_suggestions", coding_session_id=sid,
                  **({"suggestion_guids": names} if guids else {}))
    info = jcall("get_coding_session_info", coding_session_id=sid)
    by_guid = {e["guid"]: e for e in info["suggestions"]}
    return sid, names, review, [by_guid[g] for g in names]


def passage_block(review, guid):
    """The lines the review gives one suggestion."""
    block = review.split(f"(GUID: `{guid}`)", 1)[1]
    return block.split("=" * 70, 1)[0]


class TestFromItsOwnParagraphOrTurn:

    def test_a_passage_opening_a_long_paragraph(self, setup_server,
                                                 qualcoder_db_path):
        # (a) the paragraph before ends "They said so.": none of it shown
        text = f"We met at the office. They said so.\n\n{PASSAGE} {LONG}"
        _, _, review, [entry] = reviewed(qualcoder_db_path, text)
        assert "They said so" not in review
        assert "office" not in review
        assert entry["context_before"] == ""
        assert entry["context_after"] == (
            " Another sentence of the same long paragraph.")
        assert entry["context_unit"] == "one sentence either side"
        assert "**Passage, in part of its paragraph**" in review
        rest = len(text) - text.index(PASSAGE) - len(PASSAGE) - 45
        assert (f"⟦{PASSAGE}⟧ Another sentence of the same long paragraph. "
                f"{mark(rest, 'paragraph')}") in review

    def test_a_passage_closing_a_long_turn(self, setup_server,
                                           qualcoder_db_path):
        # (b) the next line is the interviewer's: none of it shown
        text = f"{OPENING}P1: {FILLER}{PASSAGE}{CLOSING}"
        _, _, review, [entry] = reviewed(qualcoder_db_path, text)
        assert "And at home?" not in review
        assert entry["context_after"] == ""
        assert entry["context_before"] == (
            "Another sentence of the same long paragraph. ")
        assert "**Passage, in part of its speaker turn**" in review
        hidden = len(" " + FILLER) - 45
        assert (f"P1: {mark(hidden, 'speaker turn')} Another sentence of "
                f"the same long paragraph. ⟦{PASSAGE}⟧\n```") in review

    def test_a_passage_inside_a_long_turn(self, setup_server,
                                          qualcoder_db_path):
        # (c) the speaker's label first, then what is not shown, counted
        turn = f"P1: {FILLER}They pile up. {PASSAGE} Then I go running. {LONG}"
        text = f"{OPENING}{turn}{CLOSING}"
        _, _, review, [entry] = reviewed(qualcoder_db_path, text)
        before = len(turn[len("P1:"):turn.index("They pile up.")])
        after = len(turn) - turn.index(" Then I go running.") - len(
            " Then I go running.")
        assert (before, after) == (1801, 1800)
        assert "**Passage, in part of its speaker turn** (the coded words " \
            "between ⟦ and ⟧, with up to one sentence either side):" in review
        assert (f"P1: {mark(before, 'speaker turn')} They pile up. "
                f"⟦{PASSAGE}⟧ Then I go running. "
                f"{mark(after, 'speaker turn')}") in review
        # the earlier turn is shown as before
        assert "Interviewer: And the deadlines?" in review
        # get_coding_session_info: the file's own text, no label, no mark
        assert entry["context_before"] == "They pile up. "
        assert entry["context_after"] == " Then I go running."
        assert entry["context_unit"] == "one sentence either side"
        assert entry["turn_before"] == "Interviewer: And the deadlines?"
        for key in ("context_before", "context_after"):
            assert "P1:" not in entry[key] and "[…" not in entry[key]

    def test_nothing_left_out_is_the_whole_unit(self, setup_server,
                                                qualcoder_db_path):
        # a paragraph over the rule whose sentence either side reaches its
        # edges is shown whole, under the whole unit's heading
        first = "A first sentence that runs on " + "and on " * 100 + "here."
        last = "A last sentence that runs on " + "and on " * 100 + "there."
        text = f"Heading\n\n{first} {PASSAGE} {last}"
        assert len(text) - len("Heading\n\n") > 1500
        _, _, review, [entry] = reviewed(qualcoder_db_path, text)
        assert "**Passage, in its paragraph**" in review
        assert "[…" not in review
        assert entry["context_unit"] == "paragraph"
        assert entry["context_before"] == f"{first} "
        assert entry["context_after"] == f" {last}"


class TestEachSideAtMost3000Characters:

    def test_a_300000_character_sentence_either_side(self, setup_server,
                                                     qualcoder_db_path):
        # (d) v0.14's case: cut at a space, the answer within the bound
        big = " ".join(["word"] * 60000)
        text = f"{big}. {PASSAGE} {big}."
        _, _, review, [entry] = reviewed(qualcoder_db_path, text)
        assert server._CONTEXT_SIDE_CAP == 3000
        before, after = entry["context_before"], entry["context_after"]
        assert 2900 < len(before) <= 3000 and 2900 < len(after) <= 3000
        start = text.index(PASSAGE) - len(before)
        end = text.index(PASSAGE) + len(PASSAGE) + len(after)
        assert text[start:end] == f"{before}{PASSAGE}{after}"
        # at a space: whole words either side
        assert text[start - 1] == " " and before.startswith("word")
        assert text[end] == " " and after.endswith("word")
        assert mark(start, "paragraph") in review
        assert mark(len(text) - end, "paragraph") in review
        assert parts.host_bytes(review) <= parts.BOUND

    def test_a_script_with_no_spaces(self, setup_server, qualcoder_db_path):
        # (e) no sentence end read and no space: the 3,000 characters
        # nearest the passage either side, where nothing was shown
        half = "我们每天都在工作" * 1250
        passage = "压力很大"
        text = f"{half}{passage}{half}"
        _, _, review, [entry] = reviewed(qualcoder_db_path, text, passage)
        assert entry["context_before"] == half[-3000:]
        assert entry["context_after"] == half[:3000]
        assert entry["context_unit"] == "one sentence either side"
        assert (f"{mark(7000, 'paragraph')} {half[-3000:]}⟦{passage}⟧"
                f"{half[:3000]} {mark(7000, 'paragraph')}") in review

    def test_the_file_is_never_split_into_sentences_whole(
            self, setup_server, qualcoder_db_path, monkeypatch):
        # (f) a paragraph over the rule: the review and the session's
        # information read sentence ends near the passage alone
        text = f"{FILLER}They pile up. {PASSAGE} Then I go running. {LONG}"
        sid, _, _, _ = reviewed(qualcoder_db_path, text)
        whole = []
        real = server._sentence_spans_global
        monkeypatch.setattr(server, "_sentence_spans_global",
                            lambda fulltext: whole.append(1) or real(fulltext))
        review = call("review_suggestions", coding_session_id=sid)
        info = jcall("get_coding_session_info", coding_session_id=sid)
        assert whole == []
        assert "**Passage, in part of its paragraph**" in review
        assert info["suggestions"][0]["context_before"] == "They pile up. "

    def test_the_changelog_claims_it_for_the_text_around_alone(
            self, setup_server, qualcoder_db_path, monkeypatch):
        # (the review's major, fix round 1) a review naming five
        # suggestions or fewer still works out its span offers from the
        # whole file's sentences: only the text around a passage no longer
        # needs them, and the changelog fragment claims no more than that.
        # With the offers left out, a review naming them splits no file
        # whole either, whatever the offers cost
        others = [f"Sentence number {i} goes on about the week."
                  for i in (1, 2)]
        text = f"{FILLER}{PASSAGE} {' '.join(others)} {LONG}"
        sid, guids, _, _ = reviewed(qualcoder_db_path, text, PASSAGE,
                                    *others)
        whole = []
        real = server._sentence_spans_global
        monkeypatch.setattr(server, "_sentence_spans_global",
                            lambda fulltext: whole.append(1) or real(fulltext))
        call("review_suggestions", coding_session_id=sid)
        assert whole == []
        monkeypatch.setattr(server, "_compute_span_alternatives",
                            lambda *args, **kwargs: [])
        named = call("review_suggestions", coding_session_id=sid,
                     suggestion_guids=guids)
        assert whole == []
        assert named.count("**Passage, in part of its paragraph**") == 3
        path = (Path(__file__).resolve().parent.parent / "changelog.d"
                / "review-context-1.md")
        if not path.is_file():
            pytest.skip("assembled into CHANGELOG.md when the release is "
                        "prepared")
        fragment = " ".join(path.read_text(encoding="utf-8").split())
        (claim,) = [sentence for sentence in fragment.split(". ")
                    if "no longer splits the whole file" in sentence]
        assert "the text around" in claim, claim


class TestTheLongerOffer:

    def test_it_stays_inside_a_long_paragraph(self, setup_server,
                                              qualcoder_db_path):
        # (g) a file with no speaker labels; five GUIDs named, so the
        # review shows each offer's text
        others = [f"Sentence number {i} goes on about the week."
                  for i in range(1, 5)]
        text = (f"We met at the office. They said so.\n\n{PASSAGE} "
                f"{' '.join(others)} {LONG}")
        sid, guids, review, _ = reviewed(qualcoder_db_path, text, PASSAGE,
                                         *others, guids=True)
        offer = [line for line in passage_block(review, guids[0]).splitlines()
                 if line.startswith("↔ longer")]
        assert offer and "They said so" not in offer[0], review
        assert f"“{PASSAGE} {others[0]}”" in offer[0]
        stored = server.session_manager.load_session(sid) \
            .get_suggestion_by_guid(guids[0]).span_alternatives
        longer = next(a for a in stored if a["label"] == "longer")
        assert longer["start_pos"] == text.index(PASSAGE)
        out = jcall("edit_suggestion", coding_session_id=sid,
                    suggestion_guid=guids[0], use_alternative="longer")
        assert out.get("success") is True, out
        assert out["segment_text"] == f"{PASSAGE} {others[0]}"

    def test_it_takes_whole_sentences_within_its_window(self):
        # one whole sentence either side within 2,000 characters, as
        # before: never the rest of the passage's own sentence alone
        far = "A sentence that goes on " + "and on " * 500 + "and stops."
        near, after = "A short one before it.", "A short one after it."
        own = "Then she said that the deadlines were hard to meet every week."
        for text, longer in ((f"{far} {own} {far}", None),
                             (f"{far} {near} {own} {after} {far}",
                              f"{near} {own} {after}")):
            start = text.index("the deadlines")
            end = text.index(" every week.")
            offers = {a["label"]: text[a["start_pos"]:a["end_pos"]]
                      for a in server._compute_span_alternatives(
                          text, start, end)}
            assert offers.get("longer") == longer


def test_the_description_gives_the_codes_figures():
    # the rule and the cap the review's description states are the code's
    tools = server.mcp._tool_manager._tools
    review = " ".join(tools["review_suggestions"].description.split())
    assert f"longer than both {server._PARAGRAPH_CAP:,} characters" in review
    assert f"{server._CONTEXT_SIDE_CAP:,} characters a side" in review


class TestWhatTheHeadingSays:

    def test_characters_where_no_sentence_end_is_read(self, setup_server,
                                                      qualcoder_db_path):
        # (Part 1's review, point 5) a side cut where no sentence end was
        # read is not counted in sentences
        half = "我们每天都在工作" * 1250
        unpunctuated = "and then we carried on with the work " * 200
        for file_id, text, passage in (
                (32, f"{half}压力很大{half}", "压力很大"),
                (33, f"{unpunctuated}{PASSAGE[:-1]} {unpunctuated}",
                 PASSAGE[:-1])):
            sid, _, review, _ = reviewed(qualcoder_db_path, text, passage,
                                         file_id=file_id)
            (heading,) = [line for line in review.splitlines()
                          if line.startswith("**Passage")]
            assert "in part of its paragraph" in heading
            assert (f"{server._CONTEXT_SIDE_CAP:,} characters either "
                    f"side") in heading
            assert "sentence" not in heading

    def test_a_passage_across_a_paragraph_break(self, setup_server,
                                                qualcoder_db_path):
        # (Part 1's review, point 8) its unit is the paragraphs it spans
        passage = "The last words of one.\n\nThe first words of the next."
        for file_id, text in ((34, f"We met. {passage} We left."),
                              (35, f"{LONG} {passage} {LONG}")):
            _, _, review, _ = reviewed(qualcoder_db_path, text, passage,
                                       file_id=file_id)
            (heading,) = [line for line in review.splitlines()
                          if line.startswith("**Passage")]
            assert "paragraphs**" in heading, heading
            if file_id == 35:
                shown = (len(text) - len(passage)) // 2 - 45
                assert "in part of its paragraphs" in heading
                assert review.count(mark(shown, "paragraph").replace(
                    "this paragraph", "these paragraphs")) == 2
                assert "this paragraph" not in review
            else:
                assert "[…" not in review and "in its paragraphs" in heading

