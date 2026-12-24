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

The researcher can ask for 1 to 10 sentences either side of every
passage (context_sentences), and a long review comes in pages, each
within parts.BOUND but for a suggestion over it alone, walked with a
cursor bound to the session and the suggestions named; the heading says
when a side was cut where no sentence end was read, and a passage across
a paragraph break is shown in its paragraphs.

Calls go through FastMCP's own call path, on the conftest's fixture
project, with files of each test's own added to it; the refusals are
called directly, as tests/test_v012_novelty_cursors.py calls
search_files, so that the values reach the tool as given. On the call
path, Exegete refuses True before FastMCP reads it
(true_or_false_refusal), FastMCP takes "3" and 3.0 as 3, and its own
validation refuses 2.5 and "abc", as for every whole-number argument.
"""

import base64
import json
import re
from pathlib import Path

import pytest

import exegete.server as server
from exegete import parts
from exegete.cursors import CURSOR_PREFIX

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
    # the rule, the cap and the ranges the review's description and its
    # refusals state are the code's
    tools = server.mcp._tool_manager._tools
    review = " ".join(tools["review_suggestions"].description.split())
    assert f"longer than both {server._PARAGRAPH_CAP:,} characters" in review
    assert f"at most {server._CONTEXT_SIDE_CAP:,} characters" in review
    assert f"from 1 to {server.CONTEXT_SENTENCES_MOST} " in review
    assert f"1 to {server.MAX_LIMIT:,} " in review
    assert (f"from 1 to {server.CONTEXT_SENTENCES_MOST}, "
            in server.CONTEXT_SENTENCES_REFUSAL)
    assert f"from 1 to {server.MAX_LIMIT:,}, " in server.REVIEW_LIMIT_REFUSAL
    assert set(tools["review_suggestions"].parameters["properties"]) == {
        "coding_session_id", "suggestion_guids", "show_context",
        "context_sentences", "limit", "cursor"}

def test_the_brief_gives_the_reviews_range():
    # the brief asks the researcher for a number the review takes, and
    # says how to pass it or ask for the passages alone
    brief = " ".join(server.BRIEF_FULL.split())
    bullet = brief[brief.index("- Present each item as the review shows"):]
    bullet = bullet[:bullet.index(" - ")]
    assert "more or less of the text around a passage" in bullet
    assert f"from 1 to {server.CONTEXT_SENTENCES_MOST}, " in bullet
    assert "context_sentences" in bullet and "show_context false" in bullet


# Part 2: as many sentences as the researcher asks for, and pages

def numbered(count, words="of the long paragraph goes here"):
    """`count` sentences of the same length, each named by its number."""
    return [f"Sentence {i:02d} {words}." for i in range(1, count + 1)]


def places(page):
    """The places of the suggestions a page of the review shows."""
    return [int(n) for n in re.findall(r"^\*\*Suggestion (\d+)\*\* \(GUID",
                                       page, re.M)]


def next_cursor(page):
    """The cursor a page gives for the next one, or None on the last."""
    found = re.findall(rf"`({re.escape(CURSOR_PREFIX)}[^`]+)`", page)
    return found[-1] if found else None


def walk(sid, **args):
    """Every page of a review from the first, each asked for with `args`;
    each page starts after the one before."""
    pages, cursor, shown = [], None, 0
    while True:
        page = call("review_suggestions", coding_session_id=sid, **args,
                    **({"cursor": cursor} if cursor else {}))
        assert places(page) and places(page)[0] == shown + 1, page[-600:]
        pages.append(page)
        shown = places(page)[-1]
        cursor = next_cursor(page)
        if cursor is None:
            return pages


def many(db_path, count=1200, file_id=41):
    """A file of `count` short paragraphs, and a suggestion recorded on the
    first sentence of each."""
    said = [f"Sentence number {i} goes on about the week."
            for i in range(1, count + 1)]
    _sql(db_path, "INSERT INTO source (id, name, fulltext, owner, date) "
         "VALUES (?, ?, ?, 'T', '2024-01-01')",
         (file_id, f"f{file_id}.txt",
          "\n\n".join(f"{s} And then it stops for a while." for s in said)))
    sid = new_session(file_ids=[file_id])
    guids = [r["guid"] for r in record(
        sid, *[item(s, file_id=file_id) for s in said])["recorded"]]
    assert len(guids) == count
    return sid, guids


def complete(first, total):
    """The last line of the last page of a review in pages."""
    return server.REVIEW_PAGE_LAST.format(
        shown=server.REVIEW_PAGE_SHOWN.format(first=first, last=total,
                                              total=total))


class TestAsManySentencesAsAsked:

    def test_h_three_sentences_either_side_in_a_long_paragraph(
            self, setup_server, qualcoder_db_path):
        # (h) three sentences either side, from the passage's paragraph,
        # with what is left out of it counted
        said = numbered(40)
        para = " ".join(said[:20] + [PASSAGE] + said[20:])
        assert len(para) > server._PARAGRAPH_CAP
        text = f"A heading\n\n{para}"
        sid, _, review, [entry] = reviewed(qualcoder_db_path, text)
        assert f"{said[19]} ⟦{PASSAGE}⟧ {said[20]} " in review
        assert said[18] not in review and said[21] not in review
        three = call("review_suggestions", coding_session_id=sid,
                     context_sentences=3)
        before = " ".join(said[:17]) + " "
        after = " " + " ".join(said[23:])
        assert (f"```\n{mark(len(before), 'paragraph')} "
                f"{' '.join(said[17:20])} ⟦{PASSAGE}⟧ "
                f"{' '.join(said[20:23])} {mark(len(after), 'paragraph')}"
                f"\n```") in three
        (heading,) = [line for line in three.splitlines()
                      if line.startswith("**Passage")]
        assert "in part of its paragraph" in heading
        assert "3 sentences either side" in heading
        assert "A heading" not in three

    def test_i_a_short_paragraph_cut_or_whole(self, setup_server,
                                              qualcoder_db_path):
        # (i) seven sentences, the passage the fourth, well within the
        # rule: 2 either side cuts it, 3 or 10 reach its edges
        seven = ["One is first.", "Two comes next.", "Three is here.",
                 PASSAGE, "Five follows.", "Six is near the end.",
                 "Seven closes it."]
        text = (f"Before it, a heading\n\n{' '.join(seven)}\n\n"
                f"After it, another paragraph.")
        sid, _, review, _ = reviewed(qualcoder_db_path, text)
        assert f"⟦{PASSAGE}⟧" in review and "[…" not in review
        two = call("review_suggestions", coding_session_id=sid,
                   context_sentences=2)
        assert (f"{mark(len('One is first. '), 'paragraph')} Two comes "
                f"next. Three is here. ⟦{PASSAGE}⟧ Five follows. Six is "
                f"near the end. {mark(len(' Seven closes it.'), 'paragraph')}"
                ) in two
        assert "2 sentences either side" in two
        for count in (3, 10):
            whole = call("review_suggestions", coding_session_id=sid,
                         context_sentences=count)
            assert f"```\n{' '.join(seven[:3])} ⟦{PASSAGE}⟧ " \
                f"{' '.join(seven[4:])}\n```" in whole
            assert "**Passage, in its paragraph**" in whole
            assert "[…" not in whole and "heading" not in whole
            assert "another paragraph" not in whole

    @pytest.mark.parametrize("args, refusal", [
        ({"context_sentences": 0}, "CONTEXT_SENTENCES_REFUSAL"),
        ({"context_sentences": 11}, "CONTEXT_SENTENCES_REFUSAL"),
        ({"context_sentences": True}, "CONTEXT_SENTENCES_REFUSAL"),
        ({"context_sentences": 2.5}, "CONTEXT_SENTENCES_REFUSAL"),
        ({"context_sentences": "3"}, "CONTEXT_SENTENCES_REFUSAL"),
        ({"context_sentences": 3, "show_context": False},
         "CONTEXT_SENTENCES_WITHOUT_CONTEXT"),
        ({"limit": 0}, "REVIEW_LIMIT_REFUSAL"),
        ({"limit": 5001}, "REVIEW_LIMIT_REFUSAL"),
        ({"limit": True}, "REVIEW_LIMIT_REFUSAL"),
    ])
    def test_j_refused_before_the_session_is_read(self, setup_server,
                                                  args, refusal):
        # (j) called directly, the values as given (the module's docstring
        # says what the call path does with them first); a session that
        # does not exist is never reached
        out = json.loads(server.review_suggestions("no-such-session", **args))
        assert out == {"error": getattr(server, refusal)}

    def test_j_the_ends_of_each_range_are_taken(self, setup_server,
                                                qualcoder_db_path):
        sid, _, _, _ = reviewed(qualcoder_db_path, f"{PASSAGE} {LONG}")
        for args in ({"context_sentences": 1}, {"context_sentences": 10},
                     {"limit": 1}, {"limit": server.MAX_LIMIT}):
            assert places(server.review_suggestions(sid, **args)) == [1]

    def test_o_the_sessions_information_takes_no_number(
            self, setup_server, qualcoder_db_path):
        # (o) get_coding_session_info gives the review's text with
        # context_sentences left out, after a review that gave it too
        tools = server.mcp._tool_manager._tools
        assert set(tools["get_coding_session_info"].parameters[
            "properties"]) == {"coding_session_id"}
        said = numbered(40)
        text = " ".join(said[:20] + [PASSAGE] + said[20:])
        sid, _, _, [entry] = reviewed(qualcoder_db_path, text)
        call("review_suggestions", coding_session_id=sid,
             context_sentences=5)
        (after,) = jcall("get_coding_session_info",
                         coding_session_id=sid)["suggestions"]
        for info in (entry, after):
            assert info["context_before"] == f"{said[19]} "
            assert info["context_after"] == f" {said[20]}"
            assert info["context_unit"] == "one sentence either side"


class TestWhatTheHeadingSays:

    def test_characters_where_no_sentence_end_is_read(self, setup_server,
                                                      qualcoder_db_path):
        # (Part 1's review, point 5) a side cut where no sentence end was
        # read is not counted in sentences, whatever was asked
        half = "我们每天都在工作" * 1250
        unpunctuated = "and then we carried on with the work " * 200
        for file_id, text, passage in (
                (32, f"{half}压力很大{half}", "压力很大"),
                (33, f"{unpunctuated}{PASSAGE[:-1]} {unpunctuated}",
                 PASSAGE[:-1])):
            sid, _, review, _ = reviewed(qualcoder_db_path, text, passage,
                                         file_id=file_id)
            for page in (review, call("review_suggestions",
                                      coding_session_id=sid,
                                      context_sentences=4)):
                (heading,) = [line for line in page.splitlines()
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


class TestPages:

    def test_k_1200_suggestions_walked_with_the_cursor(
            self, setup_server, qualcoder_db_path):
        # (k) more suggestions than their GUIDs alone could name in one
        # answer, with the text around them and without
        sid, guids = many(qualcoder_db_path)
        assert parts.host_bytes(json.dumps(guids)) > parts.BOUND
        for show in (True, False):
            pages = walk(sid, show_context=show)
            assert len(pages) > 2
            shown = [place for page in pages for place in places(page)]
            assert shown == list(range(1, len(guids) + 1))
            for page in pages:
                assert parts.host_bytes(page) <= parts.BOUND
                assert f"**Review of {len(guids)} Suggestion(s)**" in page
                for place in places(page):
                    assert (f"**Suggestion {place}** (GUID: "
                            f"`{guids[place - 1]}`)") in page
            assert server.READING_NOTE in pages[0]
            assert not any(server.READING_NOTE in p for p in pages[1:])
            assert complete(places(pages[-1])[0], len(guids)) in pages[-1]
            # the cursor: a place, never the list or a participant's words
            cursors = [next_cursor(page) for page in pages[:-1]]
            lengths = [len(c) for c in cursors]
            assert max(lengths) < 200 and max(lengths) - min(lengths) <= 8
            for page, token in zip(pages, cursors):
                body = token[len(CURSOR_PREFIX):]
                data = json.loads(base64.urlsafe_b64decode(
                    body + "=" * (-len(body) % 4)))
                last = places(page)[-1]
                assert data["k"] == [guids[last - 1], last]
                assert data["n"] == last and data["d"] == []
                assert set(data) == {"t", "f", "k", "n", "d"}

    def test_l_the_cursor_is_bound_to_the_list_walked(
            self, setup_server, qualcoder_db_path):
        # (l) how much a page shows may change between pages; the list
        # walked may not
        sid, guids = many(qualcoder_db_path, count=30)
        assert [places(p) for p in walk(sid, limit=10)] == [
            list(range(1, 11)), list(range(11, 21)), list(range(21, 31))]
        first = call("review_suggestions", coding_session_id=sid, limit=10)
        cursor = next_cursor(first)
        for args, shown in (({"context_sentences": 2, "limit": 10}, 20),
                            ({"show_context": False, "limit": 10}, 20),
                            ({"limit": 5}, 15), ({}, 30)):
            page = call("review_suggestions", coding_session_id=sid,
                        cursor=cursor, **args)
            assert places(page) == list(range(11, shown + 1)), args
        # a decision moves nothing, and a suggestion recorded since comes
        # after the rest
        call("update_suggestion_status", coding_session_id=sid,
             approve=guids[:3])
        added = record(sid, item(f"Sentence number 7 goes on about the "
                                 f"week.", code="Coping", file_id=41))
        page = call("review_suggestions", coding_session_id=sid,
                    cursor=cursor)
        assert places(page) == list(range(11, 32))
        assert f"`{added['recorded'][0]['guid']}`" in page
        refused = {"error": server.cursor_invalid_message(
            "review_suggestions")}
        other = jcall("search_files", pattern="Sentence", search_content=True,
                      limit=1)["page"]["next_cursor"]
        assert other
        for args in ({"cursor": other},
                     {"cursor": cursor, "suggestion_guids": guids[:20]},
                     {"cursor": cursor, "suggestion_guids": guids}):
            assert jcall("review_suggestions", coding_session_id=sid,
                         **args) == refused, args
        another = new_session(file_ids=[41])
        record(another, item("Sentence number 9 goes on about the week.",
                             file_id=41))
        assert jcall("review_suggestions", coding_session_id=another,
                     cursor=cursor) == refused
        # pending suggestions discarded: the cursor's place holds another
        # suggestion, then none
        record(sid, *[item(f"Sentence number {i} goes on about the week.",
                           file_id=41) for i in range(11, 26)], replace=True)
        assert len(places(call("review_suggestions",
                               coding_session_id=sid))) == 18
        assert jcall("review_suggestions", coding_session_id=sid,
                     cursor=cursor) == refused
        record(sid, item("Sentence number 26 goes on about the week.",
                         file_id=41), replace=True)
        assert jcall("review_suggestions", coding_session_id=sid,
                     cursor=cursor) == refused

    def test_the_changelog_says_when_replace_refuses_a_cursor(
            self, setup_server, qualcoder_db_path):
        # (the review's major, fix round 1) replace=True discards pending
        # suggestions alone: when every suggestion already shown was
        # decided, the cursor's place still holds its GUID and the walk
        # goes on to the new ones; when one shown is discarded, the cursor
        # is refused. The changelog fragment claims the refusal for that
        # case alone
        sid, guids = many(qualcoder_db_path, count=30)
        cursor = next_cursor(call("review_suggestions", coding_session_id=sid,
                                  limit=10))
        call("update_suggestion_status", coding_session_id=sid,
             approve=guids[:10])
        new = [r["guid"] for r in record(
            sid, *[item(f"Sentence number {i} goes on about the week.",
                        file_id=41) for i in range(11, 16)],
            replace=True)["recorded"]]
        page = call("review_suggestions", coding_session_id=sid,
                    cursor=cursor)
        assert places(page) == list(range(11, 16))
        for place, guid in zip(range(11, 16), new):
            assert f"**Suggestion {place}** (GUID: `{guid}`)" in page
        assert complete(11, 15) in page
        call("update_suggestion_status", coding_session_id=sid,
             reopen=[guids[4]])
        record(sid, item("Sentence number 16 goes on about the week.",
                         file_id=41), replace=True)
        assert jcall("review_suggestions", coding_session_id=sid,
                     cursor=cursor) == {"error": server.cursor_invalid_message(
                         "review_suggestions")}
        path = (Path(__file__).resolve().parent.parent / "changelog.d"
                / "review-context-2.md")
        if not path.is_file():
            pytest.skip("assembled into CHANGELOG.md when the release is "
                        "prepared")
        fragment = " ".join(path.read_text(encoding="utf-8").split())
        (claim,) = [sentence for sentence in fragment.split(". ")
                    if "a cursor given before" in sentence]
        assert "already shown" in claim, claim

    def test_m_a_passage_over_the_bound_comes_alone(self, setup_server,
                                                    qualcoder_db_path):
        # (m) a passage has no length cap: one over the bound alone is a
        # page of its own, and the pages either side stay within it
        big = ("The deadlines pile up every week and nobody says a "
               "word. " * 900).strip()
        assert len(big) > 50000
        text = f"{PASSAGE}\n\n{big}\n\nThen I go running."
        sid, _, _, _ = reviewed(qualcoder_db_path, text, PASSAGE, big,
                                "Then I go running.")
        pages = walk(sid)
        assert [places(page) for page in pages] == [[1], [2], [3]]
        sizes = [parts.host_bytes(page) for page in pages]
        assert sizes[1] > parts.BOUND
        assert sizes[0] <= parts.BOUND and sizes[2] <= parts.BOUND

    def test_n_the_list_named_decides_the_offers_previews(
            self, setup_server, qualcoder_db_path):
        # (n) five named: each offer with its text; all 1,200 named, the
        # last page of five shows the offers without it, as the others do
        sid, guids = many(qualcoder_db_path)
        five = call("review_suggestions", coding_session_id=sid,
                    suggestion_guids=guids[:5])
        assert five.count("↔ longer (paragraph, ") == 5
        assert "↔ Span alternatives:" not in five
        pages, cursor, shown = [], None, 0
        while cursor is not None or not pages:
            rest = len(guids) - shown
            page = call("review_suggestions", coding_session_id=sid,
                        suggestion_guids=guids,
                        **({"limit": rest - 5} if rest > 5 else {}),
                        **({"cursor": cursor} if cursor else {}))
            assert places(page)[0] == shown + 1
            pages.append(page)
            shown, cursor = places(page)[-1], next_cursor(page)
        assert shown == len(guids) and len(places(pages[-1])) == 5
        assert all(parts.host_bytes(page) <= parts.BOUND for page in pages)
        assert pages[-1].count("↔ Span alternatives:") == 5
        assert "↔ longer" not in pages[-1]
        assert "the same arguments" in pages[0].splitlines()[-1]

    def test_a_page_asks_for_the_next_with_the_same_arguments(
            self, setup_server, qualcoder_db_path):
        # (the review's minor 4, fix round 1) a page's last line asks for
        # the next with every argument of its own call, as the JSON tools'
        # next_request gives them, so that an assistant that follows it
        # keeps the passages alone, or the number asked for
        sid, guids = many(qualcoder_db_path, count=30)
        shown = server.REVIEW_PAGE_SHOWN.format(first=1, last=10, total=30)
        for args in ({"show_context": False}, {"context_sentences": 2},
                     {"suggestion_guids": guids}):
            line = call("review_suggestions", coding_session_id=sid,
                        limit=10, **args).splitlines()[-1]
            assert line.startswith(f"{shown}. "), line
            assert "with the same arguments and with cursor set to" in line

    def test_the_bound_holds_where_no_sentence_end_is_read(
            self, setup_server, qualcoder_db_path):
        # (Part 1's review, point 4) ten passages in long paragraphs with no
        # sentence end the rule reads, each side up to 3,000 characters:
        # more than one answer holds, whatever context_sentences is
        unpunctuated = "and then we carried on with the work " * 95
        chinese = "我们每天都在工作" * 440
        for file_id, half, passage in (
                (36, unpunctuated, "we were told of deadline {i} again"),
                (37, chinese, "压力很大{i}")):
            passages = [passage.format(i=i) for i in range(10)]
            text = "\n\n".join(f"{half}{p} {half}" for p in passages)
            sid, _, _, _ = reviewed(qualcoder_db_path, text, *passages,
                                    file_id=file_id)
            for args in ({}, {"context_sentences": 1},
                         {"context_sentences": 10}):
                pages = walk(sid, **args)
                assert len(pages) > 1, args
                assert [n for p in pages for n in places(p)] == list(
                    range(1, 11))
                for page in pages:
                    assert parts.host_bytes(page) <= parts.BOUND, args
