# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.0, not presuming QualCoder, piece 2: what pseudonymisation is
for, said plainly (the owner's decision of 12 October 2026).

The owner: the pseudonymisation tools are useful for managing what a
researcher discloses to other people, but for what reaches the AI
assistant they are not to be trusted blindly, because an assistant that
meets a problem may reach the files by a route outside Exegete; and if
one wants to be sure, a safer way is to prepare the files elsewhere,
before they come to the computer doing the work. So:

- PRIVACY.md has a section of its own, "What pseudonymisation is for",
  after "Assistants that open files by themselves" (which its example
  leans on), with an imagined example and the safer way as a
  suggestion, and "Practical mitigations" points to it;
- the README's "Where your data goes" says so briefly, with a link;
- pseudonymise_source's description says so for the assistant, in a
  paragraph placed after every rule pinned within the first 2,048
  characters (the owner's decision of the same day: no ceiling on the
  tool texts; the size is reported in the CHANGELOG).

The review's first round found that the texts said more than the code
does: they made what Exegete returns sound free of names, naming a route
outside Exegete as the only gap, and offered the tools for sharing the
project without saying what its folder still holds. The fix round says
both, points to where PRIVACY.md lists what stays, and asks the
assistant not to open originals itself to work round a problem.

Its second round found the words could still mislead: the list of what
is not replaced read as complete, and its condition ("unless you ask
for them to be rewritten") as covering every item; one sentence ran to
about eighty words; an export was offered as a use without saying what
it still carries; and "removing the file from Downloads" pointed at the
one file. The second fix round says so in PRIVACY.md and the CHANGELOG.

The guard keeps an earlier draft's words from coming back.
"""

import asyncio
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(Path(__file__).parent))

import exegete.server as server  # noqa: E402
from exegete import occurrences  # noqa: E402

TOOL = "pseudonymise_source"
CUT = 2048
LONG_DASH = "\u2014"

# An earlier draft's words, which must not come back
OLD_PHRASES = (
    "not a way to control what reaches the AI assistant",
    "it does not control what the assistant reads",
    "Exegete's names list",
)
FIRST_LINE = "Replace names with pseudonyms in a project's stored text."

# Fix round 1 of the review: the passage named one gap, a route outside
# Exegete, and made what Exegete returns sound free of names; and it
# offered the tools for sharing the project without saying what its
# folder still holds. Each sentence that says so is its own constant,
# so that a test names what it guards.
# The names file's fix round 1 (v0.15.0, the files design, piece 3): the
# names file, a second plain-text file of real names, joins what the
# folder still holds (tests/test_v0150_names_file.py)
# (v0.15.4, the readability reading: what the folder still holds in a
# list, and the reverse key explained)
SHARING_THE_FOLDER = (
    "Sharing the project's folder itself, though, shares what it still "
    "holds, real names included: - the imported documents' originals, "
    "copied unchanged into its folder of originals; - `pseudonyms.json`, if "
    "you keep one, the reverse key at its root, from which anyone can put "
    "the real names back; - the names file, `Names to replace.txt` in the "
    "project's `Exegete` folder, if you made one, which holds real names "
    "and their pseudonyms in plain text as `pseudonyms.json` does; "
    # (v0.15.4: the coding sessions kept with the project, each passage
    # recorded word for word, sessions.CodingSuggestion's segment_text)
    "- its coding sessions, in its `Exegete coding sessions` folder, whose "
    "passages were recorded word for word, real names included if they "
    "were recorded before the names were replaced. "
    "\"Pseudonymising a project does not empty it of names\", below, says "
    "what stays, the backups beside the project included.")
# Fix round 2: what an export still carries, said after the folder
EXPORTS = (
    "An export from Exegete carries the replaced text, but file and case "
    "names as they are, and notes in full, private parts included. An "
    "export made in QualCoder carries the unchanged originals.")
# The files design, piece 5 (read_pseudonym_list removed): the list can
# be filled in on the researcher's own computer, a paragraph after the
# first (tests/test_v0150_pseudonym_list_removed.py)
FILLED_IN = (
    "The list can be filled in on your own computer, in the names file "
    "Exegete prepares, so that the names do not pass through the "
    "conversation. An assistant that opens files by itself could still read "
    "that file (\"Files Exegete keeps on your computer\").")
# v0.15.1, privacy by audience (the owner, 21 October 2026): the rule
# says which of the three things PRIVACY.md's opening names it protects
FILLED_IN_PROTECTS = (
    "Filling it in there protects the key (\"How your data flows\").")
# Fix round 2: the list is a selection, a name in another form is
# named, the condition is on the last item alone, and the long sentence
# is three
# (v0.15.4, the readability reading: the selection in a list, its
# condition still on the last item alone)
AMONG_WHAT_REACHES = (
    "Not everything is replaced, though. Among what still reaches the "
    "assistant through Exegete: - a PDF's text; - file and case names, and "
    "attribute values; - any name, or form of a name, that the list or the "
    # (v0.15.3, the occurrences choice: the occurrences a run leaves by
    # choice are real names, still in the text)
    "mapping does not match; - occurrences left by choice; - notes and "
    "journal entries, unless you ask for them to be rewritten.")
TYPED_NAMES = (
    "Names you type into the conversation for a mapping reach the "
    "assistant as you type them.")
POINTERS = (
    "\"What is not pseudonymised\", in \"Bringing documents in\", and "
    "\"Pseudonymising a project does not empty it of names\", in "
    "\"Practical mitigations\", say what stays.")
NOT_EVERYTHING = (
    "Once the names are replaced, what Exegete's tools return of the "
    "replaced text carries the pseudonyms. " + AMONG_WHAT_REACHES + " "
    + TYPED_NAMES + " " + POINTERS)
# The longest sentence the second paragraph may hold, in words: its
# list is 55 (51 before the occurrences left by choice); the first
# round's sentence was 80
LONGEST_SENTENCE = 55
ANOTHER_COPY = (
    "Deleting the originals from Downloads after the import would not "
    "have closed that route: "
    "the nine that came in have unchanged copies, real names included, in "
    "the project's folder of originals, which such an assistant can read "
    "as easily.")
# The description's sentence: the pseudonyms only where names were
# replaced, and not to open originals to work round a problem
ONLY_WHERE_REPLACED = (
    "Exegete's answers then carry the pseudonyms where names were replaced "
    "(not in what is listed above), but a read outside Exegete reaches the "
    "original, so do not open originals yourself to work round a problem; "
    "ask the researcher.")
# The places the section points to, each a bold item in its section
POINTED_TO = (
    ("Bringing documents in", "**What is not pseudonymised**"),
    ("Practical mitigations",
     "**Pseudonymising a project does not empty it of names.**"),
)
# The paragraph of the description that "listed above" refers to
LISTED_ABOVE = "What this does not rewrite, so the names remain there:"
# v0.15.3, the occurrences choice (its sixth design): what the
# conversation carries when occurrences are chosen, and where the words
# around them are (server.py: _occurrences_page; database.py:
# _pseudonymise_occurrences), a paragraph of its own after the one on
# what reaches the assistant (its readability reading: the line numbers
# in a sentence of their own, so that "and counts" no longer trails them;
# its fix round: the ids of the first OCCURRENCES_LISTED alone, the
# rest on the page, the figure held to the constant)
CHOOSING_OCCURRENCES = (
    "A run can also leave chosen occurrences of a name as they are, such as "
    "those of a second person with the same name. For that choice, the "
    # (v0.15.4, the way of choosing: each occurrence has a number beside
    # its id, the list its numbering, and the page shows the numbers in
    # bold and gives a line to paste; PRIVACY read whole, the choosing
    # page's review, finding 7)
    "preview gives the conversation a number and a short id for each of "
    f"the first {occurrences.OCCURRENCES_LISTED} occurrences, the list's "
    "numbering, and counts. When the mapping was typed into the "
    "conversation, each occurrence also comes with its line number. It "
    "gives none of the words around an occurrence: those are on a page "
    "that Exegete opens in your browser, where you choose. The assistant is "
    "told never to open or read that page. You give it the numbers to "
    "leave, shown in bold on the page, or paste the line the page gives "
    "you. \"Reading a whole file\", below, says where the page is kept and "
    "when it goes.").replace(
        # (v0.15.4, the readability reading: the numbering explained, and
        # the preview named where "It" stood)
        "the list's numbering, and counts. ",
        "the list's numbering, and counts. The numbering is a short code "
        "that names that list. ").replace(
        "line number. It gives none", "line number. The preview gives none")
# v0.15.4, phrases to keep: typed into the call, bound into the token and
# kept in no file of Exegete's, counted by the preview, the answer, the
# run record and the journal entry (server.py: _kept_by_phrases; texts.py:
# _KEEP_PHRASES_TO_REPEAT), refused with the names list before it is read
# (_PHRASES_NEED_A_TYPED_MAPPING); held to the code in
# tests/test_v0154_privacy_additions.py (its readability reading: the
# warning that a name inside a kept phrase stays said second, the names
# list and the records of changes joined to the sentence that keeps no
# phrase, and why the run needs the phrases again)
PHRASES_TO_KEEP = (
    "With a mapping you type, a run can also keep whole phrases as they are "
    "(`keep_phrases`), such as a public figure's name or a saying. A name "
    "inside a kept phrase is a real name: it stays in the file's text after "
    "the run, and in the notes the run rewrites. Like a typed mapping, the "
    "phrases are typed into the conversation, so they are in it and in the "
    "host's records. Exegete itself keeps no phrase: no file, record, log "
    "line or answer of its own holds one, `pseudonyms.json` and the records "
    "of changes kept for undo included. So the run needs the phrases again, "
    "and the preview says how many to give. The preview, the run's answer, "
    "the run record and the journal entry count the occurrences the phrases "
    "kept. The page for choosing occurrences marks those occurrences in the "
    "text it already shows, and lists no phrase. With the names list, "
    "phrases are refused before the list is read, since an answer about a "
    "phrase could tell whether a name in it is on the list.")
# The new texts, word for word, white space collapsed (fix round 1:
# what the project's folder still holds, what is not replaced, where
# else an unchanged copy sits, and three phrases)
SECTION = (
    "## What pseudonymisation is for "
    "The project's names list (`pseudonyms.json`) replaces participants' "
    "names as documents are imported, and `pseudonymise_source` replaces "
    "them in a file already in the project. They are useful for managing "
    "what you disclose to other people: a colleague or second coder you "
    "share the project with, a supervisor, or whoever receives an export. "
    + SHARING_THE_FOLDER + " " + EXPORTS + " " + FILLED_IN + " "
    + FILLED_IN_PROTECTS + " "
    # the files design, piece 5, fix round 1: the subject named, after
    # the paragraph on the names file
    # (v0.15.4, the readability reading: what the tools miss said as a
    # fact, where "should not be trusted blindly" stood; the route outside
    # Exegete and what it reads, two sentences)
    "For what reaches the AI assistant, the list and `pseudonymise_source` "
    "help, but they do not catch every name. "
    + NOT_EVERYTHING + " "
    "And depending on how your assistant is set up, an assistant that "
    "meets a problem may work round it by a route outside Exegete. What it "
    "reads that way goes to its AI provider in full (\"Assistants "
    "that open files by themselves\", above). "
    + CHOOSING_OCCURRENCES + " "
    + PHRASES_TO_KEEP + " "
    "An imagined example. You bring ten interview transcripts into a "
    "project, meaning to replace the names before any coding starts. One "
    "file is refused. The assistant, which in your set-up can open files on "
    "the computer by itself, sets out to find out why: it opens the "
    "original in your Downloads folder and reads its first page, real names "
    "included. Nothing in Exegete saw that read, and nothing in Exegete "
    "could have stopped it. "
    + ANOTHER_COPY + " "
    "If an assistant has broad and deep access to the computer, there is "
    "little Exegete can do about what it reads. So, if you want to be sure "
    "that participants' real names never reach the assistant, a safer way "
    "is to replace them before the documents come to the computer where the "
    "assistant works: prepare pseudonymised copies elsewhere, on another "
    "computer or before the files are copied to this one, and bring only "
    "those copies here. Exegete's tools remain useful for a name that was "
    "missed, and for what you share with others. This is a suggestion to "
    "weigh with your ethics committee and your data protection officer, not "
    "a requirement.")
# The phrases the design names, each looked for on its own as well
SECTION_PHRASES = (
    "replaces participants' names as documents are imported",
    "help, but they do not catch every name",
    "Nothing in Exegete saw that read",
    "a safer way is to replace them before the documents come to the "
    "computer where the assistant works",
    "not a requirement",
)
# Words the first round had and its review replaced: a transcriber
# works from the recordings, which nothing here rewrites; one weighs a
# suggestion with people, not with an approval; and an assistant may
# read without offering first
FIRST_ROUND_WORDS = (
    "a supervisor, a transcriber,",
    "weigh with your ethics approval",
    "offers to find out why",
)
# Words the first fix round had and the second replaced: a list that
# read as complete, a condition that read as covering it all, a name
# "held" rather than matched, and the one file in Downloads
SECOND_ROUND_WORDS = (
    "Not everything is replaced, though: a PDF's text",
    "unless you ask for them to be rewritten, and any name",
    "the list or the mapping does not hold",
    "for a mapping reach it as you type them (",
    "Removing the file from Downloads",
)
MITIGATION = (
    "The section \"What pseudonymisation is for\", above, says what it is "
    "for and suggests a safer way to keep names from the assistant.")
README_SENTENCES = (
    # (v0.15.2, the opening texts: one sentence, in the words of the
    # writing checklist's table)
    "Replacing names reduces the risk, and makes no one anonymous. "
    # (v0.15.2, the readability reading: when Exegete replaces them, in
    # words, the tool's name left to the section for advanced users)
    "Exegete can replace them as documents come in, with the project's "
    "names list, or afterwards. "
    # the files design, piece 5
    "You can fill in the list on your own computer, in a file Exegete "
    "prepares, so the names do not pass through the conversation. "
    # and its fix round 1: the subject named, and the names file among
    # what an assistant can reach (the readability reading: the documents'
    # originals, and the warning said as a fact before its reasons)
    # (v0.15.5, the method release: the coding sessions too, which the
    # project's folder keeps from 0.15.4 and a replacement never rewrites,
    # tests/test_v0155_readme_method.py)
    "Replacing names helps you "
    "manage what you share with other people, though the project's folder "
    "still holds the documents' originals, any names list and coding "
    "sessions. "
    # (the opening texts' fix round: the backups beside the project, which
    # copy all of it but its audio and video, the database from before the
    # replacement included)
    "Its backups, beside it, hold the same, with the text from before the "
    "replacement. The "
    "replacement alone does not keep names from the assistant. Exegete's "
    "tools return the pseudonyms where names were replaced (PRIVACY.md says "
    "what is not replaced), but an assistant that opens files by itself can "
    "reach the originals, and the names file, outside Exegete. To keep "
    "real names from the "
    "assistant altogether, a safer way is to replace them before the "
    "documents reach the computer where the assistant works ([PRIVACY.md, "
    "\"What pseudonymisation is for\"](https://github.com/nicotem/exegete/"
    "blob/main/PRIVACY.md#what-pseudonymisation-is-for)).")
PARAGRAPH = (
    "What it is for: it helps manage what the researcher shares with other "
    "people (a colleague, a second coder, an export). For what an assistant "
    "reads, it is not to be trusted blindly: " + ONLY_WHERE_REPLACED + " "
    "To keep real names from the assistant altogether, suggest "
    "replacing them before the documents reach this computer (PRIVACY.md, "
    "\"What pseudonymisation is for\").")
# (removed in v0.15.1 since the whole-branch review, round 1; and gone
# since v0.15.1 removed the option, as announced:
# tests/test_v0151_one_overlap_policy.py)
DEPRECATION = "Deprecated, removed in v0.15.1: overlap_policy"
# The CHANGELOG entry's heading
ENTRY = "### The names list, filled in on your computer, and what pseudonymisation is for"


def _flat(text):
    return " ".join(text.split())


def _doc(name):
    return (REPO / name).read_text(encoding="utf-8")


def served(mode):
    """The tools as a host is given them in a tool set: name to
    description."""
    server._apply_toolset(mode)       # the registry fixture restores it
    return {t.name: t.description or ""
            for t in asyncio.run(server.mcp.list_tools())}


def sets_serving_the_tool():
    sets = {}
    for mode in ("full", "core"):
        tools = served(mode)
        if TOOL in tools:
            sets[mode] = tools[TOOL]
    return sets


def _section(privacy, heading):
    """A section of PRIVACY.md, from its heading to the next one."""
    start = privacy.index(f"\n## {heading}")
    end = privacy.index("\n## ", start + 1)
    return privacy[start:end]


# ---------------------------------------------------------------------------
# The guard (not counted among the tests of this piece's changes)
# ---------------------------------------------------------------------------

class TestTheGuard:

    def test_guard_the_earlier_drafts_words_are_in_no_document(self):
        for name in ("PRIVACY.md", "README.md"):
            text = _flat(_doc(name))
            for phrase in OLD_PHRASES:
                assert phrase not in text, (name, phrase)

    def test_guard_the_earlier_drafts_words_are_in_no_description(self):
        found = [(mode, name, phrase)
                 for mode in ("full", "core")
                 for name, text in served(mode).items()
                 for phrase in OLD_PHRASES if phrase in _flat(text)]
        assert not found, found

    def test_guard_the_first_line_stays(self):
        sets = sets_serving_the_tool()
        assert set(sets) == {"full"}         # `core` does not serve it
        for mode, description in sets.items():
            assert description.splitlines()[0] == FIRST_LINE, mode


# ---------------------------------------------------------------------------
# The new texts
# ---------------------------------------------------------------------------

class TestPrivacy:

    def test_the_section_is_there_word_for_word_and_in_its_place(self):
        privacy = _doc("PRIVACY.md")
        headings = re.findall(r"(?m)^## (.+?)\s*$", privacy)
        here = headings.index("What pseudonymisation is for")
        # v0.15.0, the files design (piece 1): "Files Exegete keeps on
        # your computer" comes between the two, as its design says
        # (tests/test_v0150_private_files.py)
        assert headings[here - 2:here] == [
            "Assistants that open files by themselves",
            "Files Exegete keeps on your computer"]
        assert headings[here + 1].startswith("Keeping notes private from "
                                             "the AI")
        section = _flat(_section(privacy, "What pseudonymisation is for"))
        assert section == SECTION
        for phrase in SECTION_PHRASES:
            assert phrase in section, phrase

    def test_the_section_says_what_the_projects_folder_still_holds(self):
        # sharing the folder shares the originals and the reverse key:
        # said where the tools are offered for sharing, and in the
        # example, where an unchanged copy sits besides Downloads
        section = _flat(_section(_doc("PRIVACY.md"),
                                 "What pseudonymisation is for"))
        assert SHARING_THE_FOLDER in section
        assert section.index("whoever receives an export. "
                             + SHARING_THE_FOLDER) > 0
        assert ("could have stopped it. " + ANOTHER_COPY) in section

    def test_the_section_says_not_everything_is_replaced_and_where(self):
        privacy = _doc("PRIVACY.md")
        section = _flat(_section(privacy, "What pseudonymisation is for"))
        assert ("they do not catch every name. " + NOT_EVERYTHING
                + " And depending on how your assistant") in section
        # the first round's wider claim is gone
        assert "what Exegete's tools return carries the pseudonyms" \
            not in section
        # each place it points to says so under that name
        for heading, item in POINTED_TO:
            assert item in _section(privacy, heading), (heading, item)
            assert '"%s"' % item.strip("*").rstrip(".") in section, item

    def test_the_first_rounds_words_are_gone(self):
        section = _flat(_section(_doc("PRIVACY.md"),
                                 "What pseudonymisation is for"))
        for words in FIRST_ROUND_WORDS:
            assert words not in section, words
        assert ("weigh with your ethics committee and your data protection "
                "officer") in section
        assert "sets out to find out why" in section

    def test_the_section_says_what_an_export_still_carries(self):
        # after what sharing the folder shares, in the first paragraph,
        # where an export is offered as a use
        section = _flat(_section(_doc("PRIVACY.md"),
                                 "What pseudonymisation is for"))
        # (the files design, piece 5: then the paragraph on a list filled
        # in on the researcher's own computer)
        assert (SHARING_THE_FOLDER + " " + EXPORTS + " " + FILLED_IN
                + " " + FILLED_IN_PROTECTS
                + " For what reaches the AI assistant") in section

    def test_the_list_is_a_selection_with_its_condition_last(self):
        section = _flat(_section(_doc("PRIVACY.md"),
                                 "What pseudonymisation is for"))
        assert AMONG_WHAT_REACHES in section
        # a selection, not the whole account
        assert ("Not everything is replaced, though. Among what still "
                "reaches the assistant through Exegete:") in section
        # a name in another form is named, and "match" rather than "hold"
        assert ("any name, or form of a name, that the list or the mapping "
                "does not match") in section
        # the condition is on notes and journal entries alone: the last
        # item, and the sentence ends with it
        listed = AMONG_WHAT_REACHES[AMONG_WHAT_REACHES.index(":") + 1:]
        assert listed.endswith("- notes and journal entries, unless you "
                               "ask for them to be rewritten.")
        assert listed.count("unless") == 1
        assert ("unless you ask for them to be rewritten. " + TYPED_NAMES
                + " " + POINTERS) in section

    def test_no_sentence_of_the_second_paragraph_is_very_long(self):
        section = _section(_doc("PRIVACY.md"), "What pseudonymisation is for")
        paragraphs = [_flat(p) for p in section.split("\n\n")]
        second = next(p for p in paragraphs
                      if p.startswith("For what reaches the AI assistant"))
        sentences = re.split(r'(?<=\.) (?=["A-Z])', second)
        longest = max(sentences, key=lambda s: len(s.split()))
        assert len(longest.split()) <= LONGEST_SENTENCE, longest
        # what the first round said in one sentence is now three; and
        # (v0.15.4, the readability reading) the list that ends the
        # paragraph stands apart from it
        assert len(sentences) == 4, sentences

    def test_the_second_rounds_words_are_gone(self):
        section = _flat(_section(_doc("PRIVACY.md"),
                                 "What pseudonymisation is for"))
        for words in SECOND_ROUND_WORDS:
            assert words not in section, words
        assert ("could have stopped it. Deleting the originals from "
                "Downloads after the import would not have closed that "
                "route") in section

    def test_practical_mitigations_points_to_it(self):
        privacy = _doc("PRIVACY.md")
        mitigations = _section(privacy, "Practical mitigations")
        # (v0.15.4, PRIVACY read whole: "Prefer synthetic" and "the safe
        # path", a prescription and a reassurance, became a warning and a
        # suggestion, the pointer kept)
        first = mitigations[mitigations.index(
            "- **Pseudonymised data is still personal data.**"):]
        first = _flat(first[:first.index("\n- ")])
        assert "Pseudonymisation reduces risk only." in first
        assert first.endswith("you could use made-up data, or data that is "
                              "genuinely anonymised. " + MITIGATION)
        assert "safe path" not in mitigations

    def test_no_long_dash_in_the_new_texts(self):
        privacy = _doc("PRIVACY.md")
        # each text read where it stands, so that the check fails with it
        section = _section(privacy, "What pseudonymisation is for")
        mitigations = _flat(_section(privacy, "Practical mitigations"))
        mitigation = mitigations[mitigations.index(MITIGATION):][
            :len(MITIGATION)]
        readme = _flat(_doc("README.md"))
        paragraph = readme[readme.index("**Private notes and names.**"):]
        paragraph = paragraph[:paragraph.index("**What stays on your")]
        assert "does not keep names from the assistant" in paragraph
        changelog = _flat(_doc("CHANGELOG.md"))
        entry = changelog[changelog.index(ENTRY):]
        entry = entry[:entry.index("### ", len(ENTRY))]
        description = served("full")[TOOL]
        served_paragraph = description[
            description.index("What it is for:"):
            description.index("for\").") + len("for\").")]
        for label, text in (("PRIVACY section", section),
                            ("Practical mitigations", mitigation),
                            ("README", paragraph), ("CHANGELOG", entry),
                            ("description", served_paragraph)):
            assert LONG_DASH not in text, label


class TestReadme:

    def test_where_your_data_goes_says_so_with_a_link(self):
        readme = _flat(_doc("README.md"))
        paragraph = readme[readme.index("**Private notes and names.**"):]
        paragraph = paragraph[:paragraph.index("**What stays on your")]
        assert paragraph.rstrip().endswith(README_SENTENCES)

    def test_it_names_the_replacement_and_says_what_stays(self):
        readme = _flat(_doc("README.md"))
        paragraph = readme[readme.index("**Private notes and names.**"):]
        paragraph = paragraph[:paragraph.index("**What stays on your")]
        for phrase in (
                "Exegete can replace them as documents come in, with the "
                "project's names list, or afterwards.",
                # (v0.15.5: the coding sessions too)
                "though the project's folder still holds the documents' "
                "originals, any names list and coding sessions",
                "The replacement alone does not keep names from the "
                "assistant.",
                "Exegete's tools return the pseudonyms where names were "
                "replaced (PRIVACY.md says what is not replaced)",
                "before the documents reach the computer where the "
                "assistant works"):
            assert phrase in paragraph, phrase
        assert "Exegete's tools return the pseudonyms, but" not in paragraph
        assert "the computer where it works" not in paragraph

    def test_the_links_anchor_is_a_privacy_heading(self):
        # tests/test_v0141_readme_review.py checks every README link to a
        # PRIVACY.md anchor by GitHub's slug rule; this is that rule on
        # the new heading
        from test_v0141_readme_review import _anchors
        assert "what-pseudonymisation-is-for" in _anchors("PRIVACY.md")
        assert ("PRIVACY.md#what-pseudonymisation-is-for)"
                in _doc("README.md"))


class TestTheDescription:

    def test_every_set_serving_the_tool_says_what_it_is_for(self):
        sets = sets_serving_the_tool()
        assert sets
        for mode, description in sets.items():
            flat = _flat(description)
            assert PARAGRAPH in flat, mode
            # past the first 2,048 characters, which do not move
            assert description.index("What it is for:") > CUT, mode
            # the last paragraph before "Args:" (the deprecation sentence
            # the deprecated option added there went with it in v0.15.1)
            after = flat[flat.index(PARAGRAPH) + len(PARAGRAPH):]
            assert after.startswith(" Args:"), mode
            assert DEPRECATION not in flat, mode
            served_paragraph = description[
                description.index("What it is for:"):
                description.index("for\").") + len("for\").")]
            assert LONG_DASH not in served_paragraph, mode

    def test_it_says_where_the_pseudonyms_are_and_not_to_open_originals(
            self):
        sets = sets_serving_the_tool()
        assert sets
        for mode, description in sets.items():
            flat = _flat(description)
            assert ONLY_WHERE_REPLACED in flat, mode
            # "listed above" is the list of what it does not rewrite
            assert flat.index(LISTED_ABOVE) < flat.index(
                ONLY_WHERE_REPLACED), mode
            assert ("Exegete's answers then carry the pseudonyms, but"
                    not in flat), mode


def test_the_changelog_says_so():
    changelog = _flat(_doc("CHANGELOG.md"))
    unreleased = changelog[changelog.index("## [0.15.0-alpha]"):
                           changelog.index("## [0.14.3-alpha]")]
    entry = unreleased[unreleased.index(ENTRY):]
    entry = entry[:entry.index("### ", len(ENTRY))]
    assert ("**PRIVACY.md says what pseudonymisation is for**, in a section "
            "of its own, \"What pseudonymisation is for\"") in entry
    assert ("For what reaches the AI assistant they help, but they should "
            "not be trusted blindly") in entry
    assert "as an imagined example shows" in entry
    assert ("it suggests replacing them before the documents come to the "
            "computer where the assistant works") in entry
    assert ("**The README** (\"Where your data goes\") **and "
            "`pseudonymise_source`'s description** say so briefly") in entry
    assert "what pseudonymisation does has not changed" in entry
    # fix round 1: what the folder still holds, the pseudonyms only where
    # names were replaced, and the description's request to the assistant
    assert ("whoever receives an export), though the project's folder "
            "still holds the originals and any names list") in entry
    assert ("what Exegete's tools return carries the pseudonyms only where "
            "names were replaced (the section says what is not)") in entry
    assert ("the description also asks the assistant not to open originals "
            "itself to work round a problem, and to ask the researcher") \
        in entry
    assert "transcriber" not in entry
    # fix round 2: an export can still carry real names
    assert ("though the project's folder still holds the originals and any "
            "names list, and an export can still carry real names (the "
            "section says where)") in entry
    measured = unreleased[unreleased.index("### Measured"):]
    assert ("`pseudonymise_source`'s description gained a paragraph on what "
            "pseudonymisation is for: its entry grew by 583 characters, 619 "
            "on 3.11, in `full` only") in measured
