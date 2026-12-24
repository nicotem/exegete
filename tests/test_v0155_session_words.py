# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5, the session's words: the changes of wording that followed
the new brief.

The owner's words, served word for word where the brief carries them:
every coding session reports the passages that fit no code, or stretch
one; which reading to use, fresh or with the researcher's codings in
view; the rest of the interview and the dataset; other codes that may
apply; and the two sentences on what a memo is, which set_memo's
description gives too. The two indications (a reading normally rests on
the person's own words, and what is typical of a group is weighed with
care; in interviews the respondent's words are normally what is coded,
unless the study treats the exchange as data) are weighed, not followed
as rules, in every text outside the brief. The documents say for which
sessions an approval carries a mark, and that Exegete writes each
suggestion as it stands when the approval is recorded. Texts that send
someone to the names file say that this is the researcher's step.
"""

from pathlib import Path

import pytest

import exegete.server as server
from exegete import database, texts, undo
from exegete.texts import UNDO_REFUSAL_TEXTS as UNDO_REFUSALS

from test_v014_coding_loop import jcall

REPO = Path(__file__).parent.parent


def _flat(text: str) -> str:
    return " ".join(text.split())


def _doc(name: str) -> str:
    return _flat((REPO / name).read_text(encoding="utf-8"))


def _description(tool: str) -> str:
    return _flat(server.mcp._tool_manager._tools[tool].description)


def _section(brief: str, number: int) -> str:
    start = brief.index(f"## {number}. ")
    return brief[start:brief.index(f"## {number + 1}. ", start)]


BRIEF = _flat(server.BRIEF_FULL)

# The owner's words (brief-draft-4.md, Part 4 (b), items 2 to 5), put to
# "you" as the draft gives them
PASSAGES_NO_CODE_FITS = (
    "Every coding session also reports passages that fit no code, or "
    "stretch one, as a second reading the researcher may set aside.")
WHICH_READING = (
    "Reading each file with the researcher's existing codings in view, for "
    "consistency with how they use their codes, and reading it fresh, for "
    "an independent reading: both options have their merit. Work out with "
    "the researcher what is best, and discuss these trade-offs. It is also "
    "very important to run a second analysis with fresh eyes, and so this "
    "should be an option too. It is conceivable that at earlier stages of "
    "the coding, the researcher might want to validate their own "
    "developing codebook by asking you to go in fresh and then checking if "
    "there is convergence between the two. It is also conceivable that in "
    "another project still, what comes first and what comes later might be "
    "altogether different. When the researcher, asked which reading to "
    "use, has no view or leaves it to you, you read fresh and say so, tell "
    "the researcher that you can also read the file with their codings in "
    "view, and do so if they want. Reading fresh has no single meaning: "
    "reading without the file's codings is the least it means, and whether "
    "the codebook and other interviews are also left out depends on what "
    "the researcher asked for; you ask when that is unclear. When the "
    "researcher has left the choice to you, reading fresh means the least: "
    "you read the file without the codings already made on it, still use "
    "the codebook and what you know of the other interviews, and say this "
    "is what you did.")
THE_REST = (
    "It is important that you remind the researcher and ask questions in "
    "this regard: what to do about the rest of the interview, what to do "
    "about the rest of the dataset, shall we give another pass, etc.")
OTHER_CODES = (
    "Also, when you make a coding suggestion, sometimes more than one code "
    "should apply, and it would be useful for the researcher to be "
    "reminded of what other codes in the codebook are also potentially "
    "relevant.")
MEMO = (
    "A memo is interpretation: draft it in your own words, abstracted from "
    "the coded passages, and quote only when the researcher asks. A memo "
    "reflects on the data and on the analysis; it does not merely "
    "summarise them.")


class TestTheBrief:

    def test_the_owner_s_words_in_their_places(self):
        assert PASSAGES_NO_CODE_FITS in _section(BRIEF, 2)
        assert WHICH_READING in _section(BRIEF, 10)
        section_6 = _section(BRIEF, 6)
        assert THE_REST in section_6 and OTHER_CODES in section_6
        # The two follow the bullet on the passages no one has judged
        judged = section_6.index("no one has judged the passages you did "
                                 "not suggest")
        assert judged < section_6.index(THE_REST) < \
            section_6.index(OTHER_CODES)
        assert ("and the reason Exegete writes on each applied coding are "
                "set out in other parts of this brief.") in \
            _section(BRIEF, 5)
        assert "follow their own lines in this brief" not in BRIEF

    def test_the_help_topic_serves_the_same_brief(self):
        topic = _flat(server.explain_ai_coding_tools("brief"))
        for words in (PASSAGES_NO_CODE_FITS, WHICH_READING, THE_REST,
                      OTHER_CODES):
            assert words in topic, words[:40]

    def test_the_held_back_sentences_on_the_labels_switch_are_absent(self):
        """Turning the reading labels off for a project is not built yet:
        its sentences are served with the switch (brief-draft-4.md, Part 4
        (b), item 12), in no text before it."""
        served = [server.BRIEF_FULL, server.BRIEF_SHORT,
                  server.BRIEF_SHORT_SMALL_SET, server.METHODS_GUIDANCE,
                  server.explain_ai_coding_tools()]
        served += [tool.description for tool in
                   server.mcp._tool_manager._tools.values()]
        for text in served:
            flat = _flat(text)
            for words in ("turn the reading labels off",
                          "turn the labels off", "turned the labels off",
                          "if labels are on"):
                assert words not in flat, words


class TestTheToolsTexts:

    def test_every_session_reports_what_no_code_fits(self):
        """The owner's decision: the report, where the assistant asked
        whether to make it."""
        started = _description("start_coding_session")
        refusal = _flat(server.INSTRUCTION_REQUIRED)
        for text in (started, refusal):
            assert ("Every session also reports passages that fit no code, "
                    "or stretch one.") in text
            assert "no code fits" not in text

    def test_the_start_s_next_steps(self, setup_server):
        """Step 2 reads each file fresh or with its codings, as agreed,
        and looks for what fits no code; step 4 presents those passages
        and other codes that may apply, then asks about the rest."""
        answer = jcall("start_coding_session", file_ids=[1],
                       instruction="feelings; whole sentences; one code")
        steps = _flat(answer["instructions"])
        assert ("fresh, with `without_codes=true`, or with its codings in "
                "view, as agreed with the researcher") in steps
        assert ("passages that fit no code, or stretch one, which every "
                "session reports") in steps
        assert ("any other code in the codebook that may also apply to a "
                "passage") in steps
        assert ("remind the researcher of the rest of the interview and of "
                "the dataset, and ask whether to give another pass") in steps
        described = _description("start_coding_session")
        assert ("read each file (read_file_with_codings, fresh or with its "
                "codings, as agreed)") in described

    def test_set_memo_gives_the_owner_s_two_sentences(self):
        assert MEMO in _description("set_memo")
        assert MEMO in _section(BRIEF, 5)

    def test_compare_coders_says_the_assistant_may_have_read_the_codings(
            self):
        assert ("may also have read each file with read_file_with_codings "
                "first") in _description("compare_coders")
        assert "told to read" not in _description("compare_coders")

    def test_the_methods_notes_name_no_rules_of_grounding(self):
        notes = server.METHODS_GUIDANCE
        assert "## Grounding\n" in notes
        assert "## Grounding rules" not in notes
        flat = _flat(notes)
        assert "make no assumptions" not in flat
        assert "make no claim about the data that it does not back" in flat
        overview = _flat(server.explain_ai_coding_tools())
        assert "base claims about the data on the text" in overview

    def test_a_reading_not_given_names_both_causes(self):
        """Recorded before v0.14, or lost in an edit before the fix of
        v0.15.5: the line is true of both, naming no release to come."""
        note = server.READING_NOT_GIVEN
        assert note.startswith("not given (recorded before v0.14, or lost "
                               "in an edit")
        assert "0.15" not in note

    def test_the_names_file_is_the_researcher_s_step(self, tmp_path):
        for text in (texts.SAVE_NAMES_LIST_NOTE,
                     texts.IMPORT_DOCUMENTS_ADVICE_NAMES,
                     texts.IMPORT_DOCUMENTS_ADVICE_UNREADABLE):
            assert "ask the researcher to" in text.lower(), text
        (tmp_path / "pseudonyms.json").write_bytes(
            '[{"original": "Andr\u00e9", "pseudonym": "Alex"}]'.encode(
                "cp1252"))
        try:
            database.read_project_pseudonyms_with_raw(tmp_path)
        except ValueError as e:
            message = str(e)
        else:  # a machine whose default encoding reads it
            pytest.skip("this machine's default encoding reads cp1252")
        assert message.endswith("ask the researcher to open it in a text "
                                "editor and save it as UTF-8.")

    def test_an_undo_refusal_says_what_to_do_when_a_later_undo_is_refused(
            self):
        """The later work can be undone first, or in the same call, except
        a pseudonymisation run, which is undone alone; work whose own undo
        is refused can be removed with the tool that removes it."""
        for reason, words in (
                (undo.DEPENDED_ON, "later work whose own undo is refused, "
                                   "can be removed first"),
                (undo.TEXT_DEPENDED_ON, "whether or not their own undo is "
                                        "refused, can also be removed "
                                        "first")):
            text = _flat(UNDO_REFUSALS[reason])
            assert words in text, reason
            assert ("except a pseudonymisation run, which is undone in a "
                    "call of its own") in text, reason
            assert "can be undone first, or in the same call" not in text
        assert _flat(UNDO_REFUSALS[undo.TEXT_DEPENDED_ON]).startswith(
            "Codings, notes or case links made or moved since this change")


class TestTheDocuments:

    def test_what_is_approved_is_written_as_it_stands(self):
        """Beside the limit on who approved, the limit on what: Exegete
        writes each suggestion as it stands when the approval is
        recorded."""
        # (the readability reading: the facts, each in a sentence of its
        # own, not the list writer's one sentence)
        for name in ("TOOLS.md", "AI_CODING_GUIDE.md"):
            doc = _doc(name)
            assert ("Exegete writes each suggestion as it stands when the "
                    "approval is recorded.") in doc, name
            assert ("A suggestion changed after you saw it, but before your "
                    "approval was recorded, is approved as changed.") in doc
            assert ("You can ask to see the approved suggestions again "
                    "before they are applied.") in doc, name
        readme = _doc("README.md")
        assert ("A suggestion changed after you saw it, before your approval "
                "is recorded, is approved as changed.") in readme
        assert "You can ask to see the approved ones again." in readme
        privacy = _doc("PRIVACY.md")
        limits = privacy[privacy.index("The check has limits."):][:700]
        assert limits.startswith(
            "The check has limits. The mark binds each item as it stands "
            "when the approval is recorded.")
        assert ("a pending suggestion or proposed code changed between the "
                "review and your approval is approved as it then "
                "stands.") in limits
        assert "show you the approved items again" in limits

    def test_which_sessions_carry_a_mark(self):
        """A session kept in its project carries the seal and the marks;
        one kept in Exegete's own folder carries neither, and every
        approval recorded in it counts."""
        for name, words in (
                ("INSTALL.md", "Sessions kept in `~/.exegete/sessions` "
                               "carry neither, and every approval recorded "
                               "in them counts."),
                ("TOOLS.md", "A session kept on this computer carries "
                             "neither, and every approval recorded in it "
                             "counts."),
                ("AI_CODING_GUIDE.md", "A session kept on this computer, in "
                                       "`~/.exegete/sessions/`, carries "
                                       "neither, and every approval "
                                       "recorded in it counts."),
                ("PRIVACY.md", "carry no seal and no mark, and every "
                               "approval recorded in them counts.")):
            assert words in _doc(name), name
        for name in ("INSTALL.md", "PRIVACY.md", "TOOLS.md",
                     "AI_CODING_GUIDE.md"):
            assert "each approval you give on this computer carries a " \
                "mark" not in _doc(name), name

    def test_the_approval_answer_opens_with_the_note(self):
        assert ("For a session that came with the project, the answer opens "
                "with a note that says so.") in _doc("TOOLS.md")
        assert ("For a session that came with the project, it opens with a "
                "note that says so") in _doc("AI_CODING_GUIDE.md")

    def test_privacy_says_what_a_web_search_sends(self):
        privacy = _doc("PRIVACY.md")
        searches = privacy[privacy.index("**Web searches.**"):]
        searches = searches[:searches.index("**", 20)]
        for words in ("A search sends what goes into it to a third party",
                      "ask you before a participant's words or details go "
                      "into a search",
                      "Exegete does not make the search, and cannot see or "
                      "stop it."):
            assert words in searches, words

    def test_the_session_record_s_arguments(self):
        for name in ("TOOLS.md", "AI_CODING_GUIDE.md"):
            assert ("start_coding_session(file_ids, code_names, instruction, "
                    "model, model_runs, files_read)") in _doc(name), name
        privacy = _doc("PRIVACY.md")
        assert ("It also holds the model, where the model runs and how the "
                "files were to be read, if the assistant reported "
                "them.") in privacy
        assert ("It also holds the model, where the model runs (on your own "
                "computer or at an AI provider) and how the assistant said "
                "it would read the files, if the assistant reported them "
                "when it started the session. Exegete keeps these as "
                "reported, since it cannot check them.") in privacy

    def test_the_guide_gives_the_two_indications(self):
        guide = _doc("AI_CODING_GUIDE.md")
        bullet = guide[guide.index("- weigh two indications"):][:400]
        for words in ("neither of them a rule",
                      "a reading normally rests on the person's own words, "
                      "and what is typical of a group is weighed with care",
                      "in interviews the respondent's words are normally "
                      "what is coded, unless the study treats the exchange "
                      "as data"):
            assert words in bullet, words
