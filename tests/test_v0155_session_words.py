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

import ast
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

    def test_a_reading_not_given_names_every_cause(self):
        """Recorded before v0.14, while the project's reading labels were
        off, or lost in an edit before the fix of v0.15.5: the line is
        true of each, naming no release to come."""
        note = server.READING_NOT_GIVEN
        assert note.startswith("not given (recorded before v0.14, while "
                               "the project's reading labels were off, or "
                               "lost in an edit")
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

    def test_pseudonymisation_sends_the_researcher_to_the_names_list(self):
        """Fix round 1: pseudonymise_source's refusal, preview warnings and
        run notes, and the undo of a save of the names list, give each
        step on pseudonyms.json or the names file to the researcher; no
        string in the package gives the assistant the old steps."""
        refusal = server._pseudonyms_json_refusal(server._SaveRefused(
            "pseudonyms_json_unreadable",
            "pseudonyms.json could not be read (OSError)"))
        assert "Ask the researcher to fix the file, then preview again" \
            in refusal["error"]
        preview = {"totals": {"replacements": 1}, "files": [],
                   "mapping_retention": {
                       "chosen": "save_requested",
                       "if_saved": {"error": "The file could not be read.",
                                    "pre_empted_by_existing": [1]}}}
        warnings = " ".join(server._pseudonymise_warnings(preview))
        assert "Ask the researcher to fix the file, then preview again" \
            in warnings
        assert ("For QualCoder's imports, ask the researcher to edit "
                "pseudonyms.json after the save") in warnings
        merge = {"would_write": 2, "variants_as_separate_entries": 1,
                 "duplicate_pseudonyms": []}
        not_made = server._pseudonymise_mapping_notes(
            {"files": [1], "mapping_saved": False,
             "mapping_not_saved_because": "PermissionError"}, merge, True)
        assert ("or ask the researcher to write it into pseudonyms.json in "
                "the project folder with a text editor") in not_made[0]
        assert "if they use QualCoder, to enter it in its Pseudonyms " \
            "dialog" in not_made[0]
        saved = " ".join(server._pseudonymise_mapping_notes(
            {"files": [1], "mapping_saved": True}, merge, True))
        assert ("To change those entries later, ask the researcher to edit "
                "the file") in saved
        assert "ask the researcher to correct the names file first" in \
            _flat(texts.UNDO_NAMES_FILE_NOTE)
        package = Path(server.__file__).parent
        strings = [_flat(node.value)
                   for path in sorted(package.rglob("*.py"))
                   for node in ast.walk(ast.parse(
                       path.read_text(encoding="utf-8")))
                   if isinstance(node, ast.Constant)
                   and isinstance(node.value, str)]
        for old in ("Fix the file and preview again",
                    "For QualCoder's imports, edit pseudonyms.json",
                    "or write it into pseudonyms.json",
                    "To change those entries later, edit the file",
                    "To keep the earlier list, correct the names file"):
            assert not any(old in text for text in strings), old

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
        recorded. TOOLS.md, AI_CODING_GUIDE.md and PRIVACY.md say so; the
        README keeps its paragraph on the limit of an approval as it was,
        within the length the owner set for it (fix round 2)."""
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
        """Fix round 1: who receives a search, and where the request to ask
        first reaches the assistant in each tool set: the brief in `full`;
        read_file_with_codings' description in both, since the brief the
        small set's read_brief returns says nothing of searches."""
        privacy = _doc("PRIVACY.md")
        searches = privacy[privacy.index("**Web searches.** The brief"):]
        searches = searches[:searches.index("**", 20)]
        for words in ("A search sends what goes into it to the search service "
                      "that the assistant's app or its AI provider uses.",
                      "Opening a web page sends the page's address to the "
                      "site that holds it.",
                      "ask you before a participant's words or details go "
                      "into a search",
                      "The description of `read_file_with_codings`, the tool "
                      "that reads a file for coding, asks the same in every "
                      "tool set.",
                      "In the small tool set, meant for local models, the "
                      "brief the assistant reads is a short one that says "
                      "nothing of searches.",
                      "Exegete does not make the search, and cannot see or "
                      "stop it."):
            assert words in searches, words
        assert "web search" in _description("read_file_with_codings")
        assert "read_file_with_codings" in server.CORE_TOOLSET
        assert ("A search sends what you put in it to a third party"
                in BRIEF)
        assert "web" not in server.BRIEF_SHORT_SMALL_SET.lower()
        # The summary and the checklist name searches (fix round 1); the
        # checklist in its item on the assistant, so that its ten questions
        # keep their order (test_v0142_docs). Both hold with a fully local
        # model, where there is no AI provider and a search still leaves the
        # computer (fix round 2)
        summary = privacy[privacy.index("## Where your data goes, in short"):
                          privacy.index("## What this means for research")]
        checklist = privacy[privacy.index("## Before you use real participant"):
                            privacy.index("## How your data flows")]
        item = checklist[checklist.index("- **Which assistant, and whether "
                                         "it opens files by itself.**"):]
        item = item[:item.index("- **", 4)]
        for text, local in ((summary, "fully local model"),
                            (item, "local model")):
            assert "A web search the assistant makes** sends" in text \
                or "A web search the assistant makes sends" in text
            assert "sends what goes into it to a search service, as well as " \
                "to any AI provider you use." in text
            assert f"Even with a {local}, the search leaves your computer." \
                in text
            assert "as well as to your AI provider" not in text
            assert "beyond your AI provider" not in text
        assert "Exegete cannot see or stop a search" in item

    def test_tools_md_says_what_the_brief_asks_of_reading_without_codes(
            self):
        """Fix round 1: TOOLS.md says what the brief serves. The reading is
        worked out with the researcher; left to the assistant, it reads
        without the file's codings, still using the codebook, and says so.
        No served text asks it to say whether it has seen any codes."""
        tools = _doc("TOOLS.md")
        paragraph = tools[tools.index("**Reading without codes.**"):]
        paragraph = paragraph[:paragraph.index("Linked originals")]
        assert "whether it has seen any of your codes" not in paragraph
        for words in ("The full brief asks the assistant to work out with you "
                      "which reading suits the study.",
                      "When you leave the choice to it, the brief asks it to "
                      "read the file without its codings, still using your "
                      "codebook, and to tell you so.",
                      "It also asks it to tell you that it can read the file "
                      "with your codings in view, and to do so if you want.",
                      "An answer without codes also asks it to tell you that "
                      "it read the file this way."):
            assert words in paragraph, words
        section_10 = _section(BRIEF, 10)
        assert "Work out with the researcher what is best" in section_10
        assert ("you read the file without the codings already made on it, "
                "still use the codebook") in section_10
        assert ("tell the researcher that you can also read the file with "
                "their codings in view, and do so if they want") in section_10
        assert ("Tell the researcher that you read it this way."
                in _flat(server.WITHOUT_CODES_NOTE))
        for text in (BRIEF, _flat(server.WITHOUT_CODES_NOTE),
                     _description("read_file_with_codings")):
            assert "whether you have seen any" not in text

    def test_privacy_says_how_far_back_list_coding_sessions_reaches(self):
        """Fix round 1: the sessions a pseudonymisation run cannot find are
        checked with list_coding_sessions, which lists by default only
        those changed in its days_old window; the older sessions are those
        most likely to keep a real name from before the run."""
        days = server.mcp._tool_manager._tools["list_coding_sessions"] \
            .parameters["properties"]["days_old"]["default"]
        privacy = _doc("PRIVACY.md")
        assert "`list_coding_sessions` lists every session of the project" \
            not in privacy
        assert (f"By default it lists only those changed in the last {days} "
                f"days; a `days_old` that reaches back to the oldest session "
                f"lists them all") in privacy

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
