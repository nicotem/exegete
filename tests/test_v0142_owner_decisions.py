# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.14.2: the owner's decisions of 1 October 2026, on the README and the
documents beside it, and on the assistant's brief.

Pinned here:

- the training advice, the same for both makers and in the same words:
  switch training off before participants' data, with its reason, the
  settings by name (Claude's "Help improve our AI models", the name its
  Settings, Privacy shows, read by the owner on 9 November 2026;
  ChatGPT's "Improve the
  model for everyone", with Codex's separate "Include environments" in
  the README, and in the Terminal guide and PRIVACY.md, since OpenAI's
  article of 16 November 2026, that setting covering Codex on a personal
  account) and the exception for a rated reply (README, INSTALL.md,
  PRIVACY.md), and
  where Claude Desktop is set up (INSTALL.md's one-click section,
  QUICKSTART.md), with where what Claude reads goes, and a summary of
  the checks that promises no more than they do;
- the warning about practising, explained and not prescribed, where a
  reader meets Codex and Claude Code (README, INSTALL.md, PRIVACY.md,
  QUICKSTART.md), with what a folder of their own does not do and that
  what they open may be used for training, and with no "never start
  it", "Not suggested" or route "for practice" left without its reason
  (the owner: "warn, don't prescribe");
- Cowork's reach in PRIVACY.md, with all three conditions;
- Exegete as free, open-source software, with the licence the package
  declares;
- one neutral sentence placing QualCoder, with its link (since the
  owner's word of 23 October 2026, on its format, without the
  comparison with NVivo, ATLAS.ti and MAXQDA);
- what using it costs, dated, with the makers' pages linked, the
  weekly limits and the ways past a limit, no more than OpenAI's page
  says of its Free and Go plans, and no claim that a free plan is
  enough; and, where the README offers Claude Code, that it is not on
  Claude's Free plan;
- the brief: the "fresh reading" line held back until the reading tool
  can read a file without its codes (0.14.3, which serves it,
  provisionally), "Do not agree to please" kept, and the opening text
  under 2,000 characters (until v0.15.0, whose rule 9 takes it to 2,034,
  within the 2,048 that Claude Code keeps).
"""

import inspect
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:          # Python 3.10
    import tomli as tomllib

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

import exegete.server as server                   # noqa: E402


def _read(name):
    return (REPO / name).read_text(encoding="utf-8")


def _flat(name):
    return " ".join(_read(name).replace("\n>", " ").split())


def _between(text, start, end):
    first = text.index(start)
    return text[first:text.index(end, first + len(start))]


DOCUMENTS = ("README.md", "INSTALL.md", "PRIVACY.md", "QUICKSTART.md",
             "docs/installing-from-the-terminal.md")
# v0.15.2: INSTALL.md is the desktop extension's; the routes table and
# every Terminal recipe moved, whole, to the Terminal guide
GUIDE = "docs/installing-from-the-terminal.md"


# ---------------------------------------------------------------------------
# 1. The training advice: the same for both makers, in the same words
# ---------------------------------------------------------------------------

ADVICE = ("Switch training off before participants' data: while it is on, "
          "{maker} may use your conversations to train its models.")
RATED = ("Rating a reply (thumbs up or down) can still let {maker} train on "
         "that conversation")
# v0.15.2, the opening texts: the README says it as a warning with what to
# do, not an order (ruling 108: warn and suggest); INSTALL.md and
# PRIVACY.md keep ADVICE until their own piece
README_ADVICE = ("While training is on, {maker} may use your conversations, "
                 "with the participants' data in them, to train its models.")
README_RATED = ("Rating a reply, with a thumbs up or down, can still let "
                "{maker} train on that conversation")
# v0.15.4, PRIVACY read whole: PRIVACY.md's own piece, which says it as the
# README does, a warning with the setting as the suggestion (ruling 108)
WARNING = ("While training is on, {maker} may use your conversations, with "
           "the participants' data in them, to train its models.")


def _plain(text):
    return text.replace("**", "")


def test_the_readme_gives_both_makers_the_same_advice():
    readme = _flat("README.md")
    claude = _plain(_between(readme, "3. **Training.**",
                             "4. **Your account"))
    # (the paragraph's last sentence sends the reader on to INSTALL.md's
    # steps, which come after training; v0.15.2, the merge onto the
    # integration branch: the Terminal guide's steps, where they moved)
    openai = _plain(_between(readme, "**Training.** While training is on, "
                             "OpenAI", " Then follow [the Terminal guide's "
                             "steps]"))
    for maker, text in (("Anthropic", claude), ("OpenAI", openai)):
        assert README_ADVICE.format(maker=maker) in text, maker
        assert README_RATED.format(maker=maker) in text, maker
    # The same words: with the maker's name and the sentence that names
    # its setting taken out, what is left is one text
    def shape(text, maker):
        text = text.replace(maker, "MAKER")
        text = re.sub(r"^\d\. ", "", text)
        text = re.sub(r"On a personal plan \([^)]*\),? .*?\. (?=Rating)",
                      "", text)
        return text.replace(" (PRIVACY.md quotes the terms)", "").strip()
    assert shape(claude, "Anthropic") == shape(openai, "OpenAI")
    # each names its own settings, with Claude's address
    assert ("the setting \"Help improve our AI models\" at "
            "https://claude.ai/settings/data-privacy-controls switches "
            "training off.") in claude
    assert ("\"Improve the model for everyone\" in ChatGPT's Settings, Data "
            "controls, and with Codex's separate \"Include environments\".") \
        in openai
    # and neither is a mere "check" or tied to practice
    for gone in ("check the Model Improvement setting", "practice included",
                 "Turn off training first"):
        assert gone not in readme, gone


def test_the_summary_promises_no_more_than_the_checks_do():
    """The judge of 6 October 2026: the line after the one-click steps
    said the checks keep "your conversations out of training", which
    switching training off does not quite do. Anthropic's Consumer Terms
    still allow training on a rated reply and on a conversation flagged
    for safety review, as PRIVACY.md quotes them; the line now says what
    the checks do."""
    readme = _flat("README.md")
    # (v0.15.2, the opening texts: the same promise, without a semicolon)
    # (the owner's reading of 30 October: the heading without its flourish)
    one_click = _between(readme, "### One click in Claude Desktop",
                         "### ChatGPT's desktop app and Codex (OpenAI)")
    # (v0.15.2, the lead's reading of 29 October: the checks help keep
    # the files out of Claude's reach, as far as Anthropic's pages say,
    # the hedge the assistants table gives; the third switches training
    # off on a personal plan)
    assert one_click.rstrip().endswith(
        "go through [the five checks](https://github.com/nicotem/exegete"
        "#where-your-data-goes), which help keep your files out of "
        "Claude's reach and switch training off.")
    # (PRIVACY.md quotes OpenAI's "opted out of training", a quotation,
    # not a promise)
    for document in DOCUMENTS:
        text = _flat(document).lower()
        for promise in ("conversations out of training", "never used for "
                        "training", "never trains on"):
            assert promise not in text, (document, promise)
    # the exceptions are still there for a reader who looks
        assert README_RATED.format(maker="Anthropic") in _plain(readme)
    assert "flagged for safety review" in _flat("PRIVACY.md")


def test_install_and_privacy_give_the_same_advice():
    install = _flat(GUIDE)
    privacy = _flat("PRIVACY.md")
    rows = {maker: _between(_read(GUIDE), row, "\n")
            for maker, row in (("Anthropic", "| **Claude consumer plans**"),
                               ("OpenAI", "| **OpenAI's apps**"))}
    # (v0.15.5, the readability reading of the Terminal guide: its two rows
    # and its first step give the warning as PRIVACY.md does, with the
    # setting as the suggestion, where they gave the order; ruling 108)
    for maker, row in rows.items():
        assert WARNING.format(maker=maker) in row, maker
        assert ADVICE.format(maker=maker) not in row, maker
    # (v0.15.5, plans and readings 2: OpenAI's article, in its Archive
    # capture of 18 November 2026, no longer names Codex's "Include
    # environments", and says that with a personal ChatGPT account the
    # ChatGPT training preference applies to Codex conversations)
    assert "\"Improve the model for everyone\"" in rows["OpenAI"]
    assert "personal account" in rows["OpenAI"]
    # (the lead's batch of 19 November, the fact reader's point: the
    # row dates its two readings, the page on enterprise privacy and the
    # training article, as PRIVACY.md does)
    assert len(re.findall(r"Archive capture of \d{1,2} [A-Z][a-z]+ 20\d\d",
                          rows["OpenAI"])) >= 2
    first = _plain(_between(install, "**First, switch training off.**",
                            "**Step 1. Install Exegete.**"))
    assert WARNING.format(maker="OpenAI") in first
    assert "before participants' data" not in first
    assert RATED.format(maker="OpenAI") in first
    # (the readability reading of plans and readings 2: the fact, in
    # either order)
    assert re.search(r"on a personal account[^.]*covers Codex|"
                     r"covers Codex[^.]*on a personal account", first)
    assert re.search(r"Archive capture of \d{1,2} [A-Z][a-z]+ 20\d\d", first)
    for text in (rows["OpenAI"], first):
        assert "Include environments" not in text
    assert "practice included" not in install
    assert "practice included" not in _flat("INSTALL.md")
    # PRIVACY.md: each maker's section, and the checklist for both
    # (v0.15.4: as a warning, the README's way, where the guide keeps the
    # order until its own reading)
    rung_one = _between(privacy, "### Rung 1:", "### Rung 2:")
    assert WARNING.format(maker="Anthropic") in rung_one
    individuals = _between(privacy, "**Services for individuals.**",
                           "**ChatGPT Business, Enterprise and Edu")
    assert WARNING.format(maker="OpenAI") in individuals
    assert "Switch training off" not in privacy
    checklist = _between(privacy, "## Before you use real participant data",
                         "## How your data flows")
    # (v0.15.2, the lead's reading: "the AI provider", the one term, for
    # "the maker"; and rung 1 said to be one of the governance options
    # the document sets out, at its first mention)
    item = _between(checklist, "- **Training, with either AI provider.**",
                    "- **Controller")
    for words in (WARNING.format(maker="the AI provider"),
                  "\"Help improve our AI models\"",
                  "\"Improve the model for everyone\"",
                  "Rating a reply (thumbs up or down) can still let either "
                  "provider train on that conversation",
                  "(rung 1, the first of the governance options in \"Your "
                  "governance options\", below)",
                  # (the fix round: the terms' second exception)
                  "By its terms, Anthropic can also train on a conversation "
                  "flagged for a safety review (rung 1)."):
        assert words in item, words
    # (the lead's batch of 19 November, the fact reader's point, ruling
    # 85: the fact in either order, as for the guide's first step)
    assert re.search(r"on a personal account[^.]*covers Codex|"
                     r"covers Codex[^.]*on a personal account", item)
    assert "(2) your Materials are flagged for safety review" in rung_one
    assert "maker" not in checklist
    assert privacy.index("rung 1, the first of the governance options") \
        == privacy.lower().index("rung")
    assert "\n## Your governance options, from default to fully local" in \
        _read("PRIVACY.md")


def test_the_advice_is_where_claude_desktop_is_set_up():
    """INSTALL.md's one-click section and QUICKSTART.md set up Claude
    Desktop; both say where what Claude reads goes and give the training
    advice in the README's words (the judge, 6 October 2026: QUICKSTART
    pointed Claude at a real project without either)."""
    # v0.15.2, the opening texts: the README and QUICKSTART say it in the
    # writing checklist's voice and INSTALL.md, until its own piece, in
    # its words; the three hold the same facts
    readme = _plain(_between(_flat("README.md"),
                             "Before you use participants' data with "
                             "Claude Desktop's chat",
                             "**Private notes and names.**"))
    one_click = _plain(_between(
        _flat("INSTALL.md"), "## Installing the extension",
        "### Approving the AI's suggestions"))
    quickstart = _plain(_between(_flat("QUICKSTART.md"),
                                 "### 5. Try it",
                                 "If you have no project yet, ask Claude"))
    # (v0.15.4: Ultra among the personal plans, as Claude's pricing page
    # lists it under "Individual" and Anthropic's page "What is the Ultra
    # plan?" calls it a plan for individual consumers, read on 10
    # November 2026)
    for where, text in (("README, the checks", readme),
                        ("INSTALL, one-click", one_click),
                        ("QUICKSTART, step 5", quickstart)):
        for words in ("Anthropic may use your conversations",
                      "to train its models", "(Free, Pro, Max or Ultra)",
                      "\"Help improve our AI models\"",
                      "https://claude.ai/settings/data-privacy-controls",
                      "thumbs up or down",
                      "can still let Anthropic train on that conversation"):
            assert words in text, (where, words)
        assert "(Free, Pro or Max)" not in text, where
    for where, text in (("INSTALL, one-click", one_click),
                        ("QUICKSTART, step 5", quickstart)):
        # (v0.15.4, the readability reading: the pointer held to what it
        # points to, the README's checks and the assistants that open
        # files, in each document's own words)
        pointer = ("[Where your data goes](https://github.com/nicotem/exegete"
                   "#where-your-data-goes), in the README, says the rest: the "
                   "checks ")
        assert pointer in text, where
        assert re.search(r"participants' data, and which assistants open "
                         r"files by themselves\.",
                         text[text.index(pointer):]), where
        # (v0.15.4) the terms' second exception where Claude Desktop is
        # set up, as Anthropic's page "Is my data used for model
        # training?" gives it ("Your conversations are flagged for safety
        # review"), and PRIVACY.md's rung 1 quotes the terms; INSTALL.md
        # in PRIVACY's checklist's words
        assert re.search(r"can still let Anthropic train on that "
                         r"conversation(?:, and so can a flag for a safety "
                         r"review\.|\. Anthropic can also train on a "
                         r"conversation flagged for a safety review\.)",
                         text), where
    # INSTALL.md names that page and the day it was read
    assert re.search(r"\(Anthropic's pages, read on \d{1,2} [A-Z][a-z]+ "
                     r"20\d\d\)\. Anthropic's page \"Is my data used for "
                     r"model training\?\" says that rating a reply",
                     one_click)
    # (v0.15.2, the readability reading: Anthropic named as the AI
    # provider, the one term the documents use)
    assert ("What Claude reads through Exegete (passages, codes, memos, "
            "names) goes to Anthropic, the AI provider that runs Claude's AI "
            "model.") in quickstart
    # before the first prompt about the reader's own project
    flat = _flat("QUICKSTART.md")
    assert flat.index("goes to Anthropic") < \
        flat.index("Can you give me a summary of my project?")


def test_quickstart_dates_the_setting_as_privacy_does():
    """v0.15.2, the lead's reading of 29 October: QUICKSTART's sentence on
    the setting "Help improve our AI models", a claim about Anthropic's
    product,
    carries the date PRIVACY.md gives for the terms it quotes there."""
    governance = _between(_flat("PRIVACY.md"), "## Your governance options",
                          "### Rung 1:")
    # (v0.15.3, the dated readings brought up to date: the pages read
    # again, both dates in the form the dates check reads, still one day)
    date = re.search(r"The terms below were quoted (?:again )?on "
                     r"(\d{1,2} [A-Z][a-z]+ \d{4})", governance).group(1)
    step5 = _between(_flat("QUICKSTART.md"), "### 5. Try it",
                     "If you have no project yet, ask Claude")
    # (its readability reading: the pages cited after the claim, in
    # brackets, for "by Anthropic's pages")
    assert ("https://claude.ai/settings/data-privacy-controls switches "
            f"training off (Anthropic's pages, read on {date}).") in step5
    # (the fix round: the sentence on rating a reply is a claim about the
    # same terms, so it is dated by them, and it names their second
    # exception, which the terms PRIVACY quotes that day give)
    # (v0.15.4, the readability reading: the second exception named as
    # a flag, for "its being flagged")
    assert ("The same pages say that rating a reply, with a thumbs up or "
            "down, can still let Anthropic train on that conversation, and "
            "so can a flag for a safety review.") in step5
    rung_one = _between(_flat("PRIVACY.md"), "### Rung 1:", "### Rung 2:")
    exceptions = rung_one[rung_one.index("Exceptions that apply whatever "
                                         "the setting"):]
    assert f"(Consumer Terms, quoted {date}" in " ".join(exceptions.split())
    for words in ("(1) you provide Feedback", "flagged for safety review"):
        assert words in exceptions, words


# ---------------------------------------------------------------------------
# 2. The warning about practising: explained, never prescribed
# ---------------------------------------------------------------------------

REACH = re.compile(
    r"a real study kept on the same computer is within (?:their|its|"
    r"Codex's) reach even while you practise, and Exegete's list of "
    r"projects tells (?:them|it) where it is")
SUGGESTION = re.compile(
    r"If that matters for a study, you could keep practice projects in a "
    r"folder of their own, or work on that study with (?:Claude Desktop's "
    r"chat|an assistant (?:that has no|without) file access of its own, "
    r"such as Claude Desktop's chat)")
# The owner's words, as the README and PRIVACY.md give them
OWNERS_WORDS = (
    "Codex and Claude Code can open files on your computer by themselves, "
    "so a real study kept on the same computer is within their reach even "
    "while you practise, and Exegete's list of projects tells them where it "
    "is. If that matters for a study, you could keep practice projects in a "
    "folder of their own, or work on that study with Claude Desktop's chat.")
# What the owner's two suggestions leave open, said after them (the
# checks of 1 October 2026: Exegete's list of projects also looks in
# Documents, and the assistants read beyond their folder; and practice
# is not covered by "before participants' data")
APART = re.compile(
    r"A folder of their own keeps practice projects apart but does not put "
    r"the study out of (?:reach|Claude Code's reach|Codex's reach), and "
    r"what (?:they open goes to their (?:maker|AI provider)|it opens goes "
    r"to the AI provider|Codex opens goes to OpenAI), which may train on it "
    r"while training is on\b")
OWNERS_WORDS_AND_AFTER = OWNERS_WORDS + (
    " A folder of their own keeps practice projects apart but does not put "
    "the study out of reach, and what they open goes to their AI provider, "
    "which may train on it while training is on.")


def test_readme_gives_the_warning_in_short_sentences():
    """v0.15.2, the lead's reading of 29 October: the README's paragraph
    on practising gives the warning's facts in short sentences, in
    QUICKSTART's words where the facts are the same: Codex and Claude
    Code open files by themselves; a study on the same computer is in
    their reach wherever the practice projects are, and Exegete's list
    of projects says where each listed project is (the list reads its
    usual places and a workspace's top level, not the whole computer,
    as the readers of QUICKSTART's paragraph found); what they open
    goes to their AI provider, which may train on it; and Claude
    Desktop's chat as a suggestion. It comes after the advice to
    practise on text that is not a participant's, and before the
    steps."""
    first = _between(_flat("README.md"), "### A first session",
                     "### Other assistants, and updates")
    sentences = (
        "Codex and Claude Code open files on your computer by "
        "themselves, outside Exegete.",
        "A study kept on the same computer is within their reach, "
        "wherever your practice projects are, and Exegete's list of "
        "projects tells them where each listed project is.",
        "What they open goes to their AI provider.",
        "While training is on, the AI provider may train its models on "
        "it.",
        "If that matters for a study, you could work on that study in "
        "Claude Desktop's chat.")
    for sentence in sentences:
        assert sentence in first, sentence
    assert first.index("Practise on text that is not from a participant") \
        < first.index(sentences[0]) < first.index(sentences[-1]) \
        < first.index("Ask the assistant to")
    # the owner's long sentences, kept where they were (PRIVACY.md and
    # the Terminal guide), are not the README's now
    assert OWNERS_WORDS not in first


def _warning_places():
    install = _read(GUIDE)
    return {
        "the Terminal guide, Claude Code": " ".join(_between(
            install, "\n## Claude Code\n",
            "## Claude Code with an Anthropic API key").split()),
        "the Terminal guide, Codex's folder": " ".join(_between(
            install, "**Step 3. Give Codex a folder of its own",
            "**Step 4. Keep it asking.**").split()),
        "PRIVACY, assistants that open files": _between(
            _flat("PRIVACY.md"), "## Assistants that open files by "
            "themselves", "## Keeping notes private"),
    }


def test_the_warning_is_where_a_reader_meets_those_routes():
    for where, text in _warning_places().items():
        assert REACH.search(text), where
        assert SUGGESTION.search(text), where
        # what the suggestions leave open, straight after them
        found = APART.search(text)
        assert found, where
        assert SUGGESTION.search(text).end() < found.start(), where
    places = _warning_places()
    assert ("**While you practise.** " + OWNERS_WORDS_AND_AFTER) in \
        places["PRIVACY, assistants that open files"]


def test_quickstart_gives_the_warning_in_short_sentences():
    """v0.15.2, the lead's reading of 29 October: QUICKSTART's paragraph
    on Claude Code gives the warning's facts in short sentences: Claude
    Code opens files by itself; a study on the same computer is in its
    reach wherever the practice projects are, and Exegete's list of
    projects says where each project it lists is; what it opens goes to
    Anthropic, which may train on it; and the chat, with its three
    conditions, as a suggestion. The fix round: the reason for the empty
    folder, straight after it (PRIVACY.md, "Assistants that open files
    by themselves", says the same of Claude Code)."""
    section = _between(_flat("QUICKSTART.md"),
                       "### Claude Code instead of Claude Desktop",
                       "## Installation steps")
    # (v0.15.4, the readability reading: the condition said as one,
    # with its subject, for an opening participle)
    reason = ("If you start Claude Code in your home folder, or in one that "
              "holds a study, it reads that study without asking.")
    assert section.index("in an empty folder") < section.index(reason)
    assert ("Claude Code started in your home folder, your projects folder "
            "or a study's folder, or given one of them as a working folder, "
            "reads the studies there without asking") in _flat("PRIVACY.md")
    for sentence in (
            reason,
            "Claude Code opens files by itself, outside Exegete.",
            "A study kept on the same computer is within its reach, "
            "wherever your practice projects are, and Exegete's list of "
            "projects tells it where each listed project is.",
            "What Claude Code opens goes to Anthropic, the AI provider "
            "that runs its model.",
            "While training is on, Anthropic may train its models on it.",
            # (v0.15.4, the readability reading: the chat, then its three
            # conditions in a sentence of their own)
            "If that matters for a study, you could work on that study in "
            "Claude Desktop's chat.",
            "There, you could keep computer use off, connect no folder that "
            "holds your projects or transcripts, and add no other extension "
            "that reads files ([PRIVACY.md, \"Assistants that open files by "
            "themselves\"](PRIVACY.md#assistants-that-open-files-by-"
            "themselves))."):
        assert sentence in section, sentence


def test_the_list_of_projects_finds_a_study_beside_practice_projects(
        tmp_path, monkeypatch):
    """The fact behind "wherever your practice projects are": with the
    practice projects in a folder of their own, Exegete's list of
    projects still finds a study kept in Documents, and gives its path."""
    import json
    home = tmp_path / "home"
    practice = home / "Practice projects" / "Practice.qda"
    study = home / "Documents" / "Study.qda"
    for project in (practice, study):
        project.mkdir(parents=True)
        (project / "data.qda").write_bytes(b"")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("EXEGETE_WORKSPACE", str(practice.parent))
    found = json.loads(server.list_available_projects())
    paths = {Path(project["path"]) for project in found["projects"]}
    assert {practice, study} <= paths, found


def test_the_list_of_projects_holds_its_usual_places_alone(
        tmp_path, monkeypatch):
    """The fact behind "each listed project" (the fix round): Exegete's
    list of projects walks its usual places, Documents among them, three
    levels deep, and a workspace's top level, so a study kept in a folder
    of another name is not on it, and the list says where the projects on
    it are, not where every project is."""
    import json
    from exegete import names
    home = tmp_path / "home"
    listed = home / "Documents" / "Study.qda"
    elsewhere = home / "Research" / "Other study.qda"
    for project in (listed, elsewhere):
        project.mkdir(parents=True)
        (project / "data.qda").write_bytes(b"")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for spelling in names.SETTINGS["workspace"]:
        monkeypatch.delenv(spelling, raising=False)
    found = json.loads(server.list_available_projects())
    paths = {Path(project["path"]) for project in found["projects"]}
    assert listed in paths and elsewhere not in paths, found
    assert "tells it where each listed project is" in _flat("QUICKSTART.md")


# Words that dictate where a researcher may use Exegete, which the owner
# asked to become an explanation and a suggestion
PRESCRIBING = ("never start", "never give codex", "never use feedback",
               "never choose full access", "not suggested",
               "only open projects", "use this route for practice",
               "use claude desktop's chat instead",
               "openai's apps are for practice",
               "should never be codex's place",
               # OpenAI's route given a purpose instead of a warning and
               # an alternative (the judge, 1 October 2026)
               "practice and data that is not sensitive",
               "practice and for data that is not sensitive",
               "practice and non-sensitive data",
               # a folder ruled out, and a verdict on a route, without
               # the reason (the judge, 6 October 2026)
               "never your home folder",
               "make this route one for participants' data")


def test_no_document_prescribes_where_exegete_may_be_used():
    for name in DOCUMENTS:
        text = _flat(name).lower()
        for words in PRESCRIBING:
            assert words not in text, (name, words)
    # The README's verdicts for Cowork and Claude Code give their reason
    # with the suggestion (since the redraft, after the owner found the
    # table obscure on 9 October 2026, the reason is the row's first cell
    # and the suggestion its last)
    data = _between(_flat("README.md"), "## Where your data goes",
                    "## Start here")
    # (v0.15.2, the opening texts: a suggestion, "you could keep")
    assert ("| **Claude's Cowork** | Yes, in the folders you connect to it "
            "| Anthropic | Claude Desktop's chat instead. If you use Cowork, "
            "you could keep projects and transcripts out of the folders you "
            "connect, with computer use off and no other extension that "
            "reads files |") in data
    assert ("| **Claude Code** | Yes, without asking, in the folder it "
            "starts in and beyond | Anthropic; with an organisation's API "
            "key, under commercial terms | Claude Desktop's chat instead "
            "|") in data
    assert ("| **ChatGPT's desktop app and Codex** (Experimental) | Codex: "
            "yes, well beyond its folder, without asking, even in \"Ask for "
            "approval\" and read-only mode (" + CODEX_SETTING + ") | OpenAI "
            "| Claude Desktop's chat instead |") in data


def test_the_prescribing_check_would_notice():
    for old in ("Claude Code opens files by itself: never start it in your "
                "home folder",
                "| **Claude Code** | Not suggested |",
                "Never use feedback features (thumbs, /feedback, /bug)",
                "| Practice and data that is not sensitive, until a setting "
                "that stops those reads is tested |",
                "this project suggests this route for practice and for data "
                "that is not sensitive",
                "so this project suggests this route for practice and "
                "non-sensitive data until a safer setting is tested",
                "(`~/claude-exegete`, never your home folder: \"Alternative: "
                "Claude Code and other MCP clients\", above)",
                "they do not change what Claude Code reads by itself (step "
                "2), so they do not make this route one for participants' "
                "data."):
        assert any(words in old.lower() for words in PRESCRIBING), old


# The Codex setting, as the documents say it since the owner dropped its
# test on 20 October 2026 (ruling 85, item 4): what OpenAI documents,
# never stronger than its page, and that it is untested, with no test
# promised ("until", "not yet")
CODEX_SETTING = ("OpenAI documents a setting, marked Beta, that can keep "
                 "Codex's own commands from reading outside the folder it "
                 "works in; it has not been tested with Exegete")
CODEX_PROMISES = ("until a setting that stops Codex's reads",
                  "has not yet been tested", "has not yet tested",
                  "no steps for it until it has", "of its own for now")


def test_openais_route_is_warned_of_with_an_alternative():
    """Where a reader meets OpenAI's route, the documents say what Codex
    reads by itself and suggest, for participants' data, an assistant
    with no file access of its own, as they do for Claude Code. The
    setting OpenAI documents is named as untested, in one wording, and
    no test of it is promised (the owner dropped it, 20 October 2026)."""
    suggestion = ("for participants' data this project suggests an "
                  "assistant with no file access of its own, such as Claude "
                  "Desktop's chat")
    readme = _between(_flat("README.md"), "### ChatGPT's desktop app and "
                      "Codex (OpenAI)", "**Training.** While training is "
                      "on, OpenAI")
    assert ("Codex reads files by itself, so " + suggestion + ".") in readme
    install = _flat(GUIDE)
    row = _between(_read(GUIDE), "| **OpenAI's apps**", "\n")
    assert ("Codex can also read your projects' files by itself, without "
            "asking, so " + suggestion + ".") in row
    box = _between(install, "## ChatGPT's desktop app and Codex "
                   "(Experimental)", "**Which OpenAI apps can use Exegete.**")
    assert ("Codex reads files on your computer by itself, so " + suggestion
            + ".") in box
    step_four = _between(install, "**Step 4. Keep it asking.**",
                         "**If Exegete does not start")
    assert ("and why, for participants' data, this project suggests an "
            "assistant with no file access of its own (the box at the top "
            "of this section).") in step_four
    privacy = _flat("PRIVACY.md")
    hosts = _between(privacy, "**For participants' data**, this project "
                     "suggests", "## Keeping notes private")
    checklist = _between(privacy, "- **Which assistant, and whether it opens "
                         "files by itself.**", "- **What stays on")
    for where, text in (("README, the route", readme),
                        ("the Terminal guide, the row", row),
                        ("the Terminal guide, the box", box),
                        ("PRIVACY, summary", hosts),
                        ("PRIVACY, checklist", checklist)):
        assert CODEX_SETTING in " ".join(text.split()), where
    for where, text in (("PRIVACY, summary", hosts),
                        ("PRIVACY, checklist", checklist)):
        assert "Codex reads well beyond its folder without asking." in text, \
            where
    openai = _between(privacy, "## OpenAI's apps", "**Phones, through a "
                      "connected computer.**")
    assert ("OpenAI documents a setting, marked Beta, that can keep Codex's "
            "own commands from reading outside the folder it works in, a "
            "\"permission profile\"") in openai
    # (v0.15.3, the readability reading: the semicolons now full stops)
    assert ("It has not been tested with Exegete, and this project gives no "
            "steps for it") in openai
    assert ("For participants' data, this project suggests an assistant "
            "with no file access of its own, such as Claude Desktop's chat."
            ) in openai
    for name in ("README.md", "INSTALL.md", "PRIVACY.md", GUIDE):
        for words in CODEX_PROMISES:
            assert words not in _flat(name), (name, words)


def test_cowork_is_out_of_reach_only_with_all_three_conditions():
    """PRIVACY.md says what keeps a project out of Cowork's reach with the
    conditions the chat's entry gives: computer use, which Cowork has,
    and another extension that reads files reach it too."""
    privacy = _flat("PRIVACY.md")
    hosts = _between(privacy, "## Assistants that open files by themselves",
                     "## Keeping notes private")
    # (v0.15.3, the readability reading: a sentence of its own after the
    # reach, where a semicolon joined them)
    assert ("Kept out of every connected folder, with computer use off and "
            "no other extension that reads files (both below), they stay out "
            "of it.") in hosts
    assert ("Cowork reads every folder connected to it, so projects kept out "
            "of those folders, with computer use off and no other extension "
            "that reads files, stay out of its reach.") in hosts
    # the promise without its conditions is gone
    readme = _flat("README.md")
    for bare in ("kept out of every connected folder, they stay out of it",
                 "projects kept out of those folders stay out of its reach"):
        assert bare not in privacy, bare
        assert bare not in readme, bare
    # and the README's table, which suggests the chat instead, gives all
    # three where it says what keeps Cowork from a project
        assert ("If you use Cowork, you could keep projects and transcripts out "
            "of the folders you connect, with computer use off and no other "
            "extension that reads files |") in readme


def test_the_facts_behind_the_warning_stay():
    """The decided disclosure stays, as explanation: what the assistants
    read by themselves, and the conditions for participants' data."""
    install = " ".join(_read(GUIDE).split())
    for words in (
            "its read-only commands (such as `cat`, `grep` and `find`) read "
            "outside that folder without asking too, in every mode",
            "it does not stop its read-only commands reading them, or its "
            "file tools in auto mode.",
            "It does not keep Codex from reading them, or from searching "
            "other folders for them."):
        assert words in install, words
    privacy = _flat("PRIVACY.md")
    assert ("this project suggests giving no feedback") in privacy
    assert "\"Transcripts shared via `/feedback`, or via `/bug` and " \
           "`/share`, which report through the same path, are retained " \
           "for 5 years.\"" in privacy
    assert ("\"When you provide us feedback via our thumbs up/down button, "
            "we will store the entire related conversation, including any "
            "content, custom styles or conversation preferences, in our "
            "secured back-end for up to 5 years.") in privacy
    # and what the page leaves out, which the README's short form does
    # not say: a rated reply's quotes go, the tools' raw results do not
    assert ("So, by that page, what Exegete's tools return is left out, "
            "and what Claude's replies quote from it is not.") in privacy


# ---------------------------------------------------------------------------
# 3 and 4. Free, open-source software; QualCoder beside its peers
# ---------------------------------------------------------------------------

def _opening():
    return _between(_flat("README.md"), "# Exegete", "## What you can do")


def test_the_readme_says_free_open_source_and_names_the_licence():
    licence = tomllib.loads(_read("pyproject.toml"))["project"]["license"]
    assert licence == "LGPL-3.0-or-later"
    # (v0.15.2, the opening texts: the licence named in the opening, and
    # whose it is said in "Licence")
    assert ("Exegete is free, open-source software (" + licence + ") and "
            "costs nothing") in _opening()
    assert f"(`{licence}`), QualCoder's licence too" in _flat("README.md")


# The owner's word of 23 October 2026: the README's opening no longer
# makes QualCoder the frame. The sentence that placed QualCoder beside
# NVivo, ATLAS.ti and MAXQDA gave way to one on the project's format,
# which keeps the link; QUICKSTART.md and the extension's description
# keep a shorter gloss of the name, without the comparison.
QUALCODER = ("Your project is kept in QualCoder's format, so it can also "
             "be opened in [QualCoder](https://github.com/ccbogel/QualCoder).")


def test_one_neutral_sentence_places_qualcoder():
    opening = _opening()
    assert QUALCODER in opening
    # at QualCoder's first explanation, before the example
    assert opening.index(QUALCODER) < opening.index("**You:** Bring this")
    # neutral: no comparison of worth
    for word in ("better", "unlike", "cheaper", "instead of", "alternative"):
        assert word not in QUALCODER.lower(), word
    # the comparison is gone, from the README and the texts that repeated it
    for name in ("README.md", "QUICKSTART.md",
                 "packaging/desktop-extension/manifest.in.json"):
        assert "of the same kind as NVivo" not in _flat(name), name


# ---------------------------------------------------------------------------
# 5. What it costs
# ---------------------------------------------------------------------------

def test_the_readme_says_what_it_costs():
    # (the owner's reading of 30 October: the heading without its flourish)
    start = _between(_flat("README.md"), "## Start here",
                     "### One click in Claude Desktop")
    cost = start[start.index("**What it costs.**"):]
    # v0.15.2, the opening texts: Claude's page read again on 28 October
    # 2026 (ruling 108: the desktop extension works on Claude's Free plan,
    # with the date checked; the page's table marks "Desktop extensions"
    # Yes on Free and Claude Code No); OpenAI's plans and LM Studio's
    # needs are INSTALL.md's, read on 6 October 2026, the README pointing
    # there
    # (v0.15.3: the page read again on 4 November 2026, in the form the
    # dates check reads; it now lists Max at $100 and a new Ultra plan at
    # $200)
    assert re.search(r"\[Claude's pricing page\]\(https://claude\.com/"
                     r"pricing\), read on \d{1,2} [A-Z][a-z]+ 20\d\d, lists "
                     r"desktop extensions in its Free plan, so the extension "
                     r"works on Free, which allows the least use\.", cost)
    for words in (
            "Exegete costs nothing, but your assistant may.",
            # (the page: "Pro gives you at least 5x more usage per 5-hour
            # session than Free.")
            # (v0.15.2, the readability reading: Max and the seat plans a
            # sentence of their own)
            "Pro, at $20 a month ($17 billed yearly), gives at least five "
            "times as much. Max is $100 a month, Ultra $200, and Team and "
            "Enterprise go by the seat.",
            # claude.com/pricing, 28 October 2026: "Every plan has usage
            # limits that reset on a rolling five-hour session window, and
            # paid plans add weekly limits on top." and "on paid plans,
            # turn on usage credits"
            # (v0.15.3, its fix round: the page, read on 4 November 2026,
            # says "Most accounts have a limit that resets on a rolling
            # five-hour session window", and Ultra "no 5-hour limit for
            # verified accounts")
            "On most accounts, usage limits reset every five hours, and "
            "paid plans add weekly limits. Ultra has no five-hour limit for "
            "verified accounts.",
            "At a limit you wait, move up a plan or, on a paid plan, pay for "
            "extra use.",
            "coding many transcripts uses far more than practice",
            # (the fix round: the table of routes compares them, and
            # their recipes give OpenAI's plans and LM Studio's needs:
            # tests/test_v0152_opening_texts.py)
            # (the merge onto the integration branch: the table moved to
            # the Terminal guide, named by its title)
            "Other routes, such as OpenAI's apps and LM Studio, are "
            "compared in [Installing Exegete from the Terminal, \"Choosing "
            "your AI host\"]",
            "Their recipes there give OpenAI's plans and what LM Studio "
            "needs."):
        assert words in cost, words
    for gone in ("(Claude's reset every five hours)",
                 "you wait or move up a plan", "from Plus ($20 a month)."):
        assert gone not in cost, gone
    # claude.com/pricing: Claude Code is "No" on Free. Said where the
    # README offers Claude Code, which points to the table of assistants
    # that open files by themselves
    other = _between(_flat("README.md"), "**Other assistants.**",
                     "**Updating.**")
    assert other.startswith("**Other assistants.** Claude Code (not on "
                            "Claude's Free plan), LM Studio,"), other
    # (v0.15.2, the opening texts: Claude Code's own reading said there,
    # with the chat this project suggests and the table it points to)
    assert ("Claude Code opens files by itself, so for participants' data "
            "this project suggests Claude Desktop's chat (\"Where your data "
            "goes\", above).") in other
    # INSTALL.md reads OpenAI's page the same way, and its table no
    # longer reads as if a free plan included Claude Code
    install = _flat(GUIDE)
    # (v0.15.5, plans and readings 2: the page read again on 19 November
    # 2026; its own sentence now, after the plans that have the rest)
    assert ("Free and Go it mentions only the desktop app, \"subject to "
            "rollout\".") in install
    # (v0.15.5, plans and readings: the row's facts, not its words.
    # Claude's pricing page, read on 19 November 2026, lists Free, Pro,
    # Max and Ultra under "Individual", with Claude Code "No" on Free and
    # "Yes" on the other three)
    row = _between(_read(GUIDE), "| **Claude consumer plans**", "\n")
    desktop, code = row[:row.index(") |")].split(";")
    for plan in ("Free", "Pro", "Max", "Ultra"):
        assert plan in desktop, (plan, desktop)
    for plan in ("Pro", "Max", "Ultra"):
        assert plan in code, (plan, code)
    assert "Claude Code" in code and "Free" not in code, code
    assert "Free/Pro/Max login" not in install
    # It reports the makers' pages; it does not say a free plan is enough
    # (ruling 108 asks for the extension's working on Claude's Free plan,
    # dated, which says no more than the page)
    for claim in ("free plan is enough", "enough for exegete",
                  "works on the free", "free plan works"):
        assert claim not in cost.lower(), claim
    # OpenAI's words, as INSTALL.md quotes the same page
    assert ("\"Every MCP server adds more context to your messages and uses "
            "more of your limit.") in _flat(GUIDE)
    # the first screen points to it
    assert "costs nothing, though your assistant may (see \"Start here\")" \
        in _opening()


# ---------------------------------------------------------------------------
# 6 and 7. The brief
# ---------------------------------------------------------------------------

def test_the_fresh_reading_line_waits_for_its_option_and_honesty_kept():
    served = {"full": server.BRIEF_FULL, "short": server.BRIEF_SHORT,
              "short, small set": server.BRIEF_SHORT_SMALL_SET,
              "help topic": server.explain_ai_coding_tools("brief")}
    # Held back in 0.14.2 until the reading tool had a "without codes"
    # option, so that a fresh reading could be given. 0.14.3
    # (provisional) gives it, and the full brief serves the line, naming
    # the option (tests/test_v0143_reading_without_codes.py pins its
    # words); the short versions never carried it.
    assert "without_codes" in inspect.signature(
        server.read_file_with_codings).parameters
    # (v0.15.5, the session's words: the owner's paragraph on which
    # reading to use takes the line's place in section 10; the reading
    # tool's description names the option)
    for where, text in served.items():
        flat = " ".join(text.split())
        line = ("Reading each file with the researcher's existing codings "
                "in view, for consistency with how they use their codes, "
                "and reading it fresh, for an independent reading: both "
                "options have their merit.")
        if where in ("full", "help topic"):
            assert line in flat, where
            assert "When the researcher wants a fresh reading" not in flat
        else:
            assert "fresh reading" not in flat, where
            assert "reading it fresh" not in flat, where
    # (v0.15.5, the new brief: the owner's principle of honest agreement
    # and honest disagreement in place of the line "Do not agree to
    # please. ... Which reading to adopt is theirs.")
    for where in ("full", "help topic"):
        flat = " ".join(served[where].split())
        assert ("Do not agree, praise, soften or enlarge an idea to please"
                in flat), where
        assert "Never disagree to seem independent." in flat, where
        assert "The claim or coding is theirs." in flat, where
    # what section 10 keeps: its search bullet (v0.15.5, the session's
    # words: its first bullet, on the researcher's existing codes, gave
    # way to the owner's paragraph on which reading to use)
    assert ("When the task concerns the researcher's existing codes") \
        not in " ".join(server.BRIEF_FULL.split())
    assert "A search match is a lead, not a reading" in \
        " ".join(server.BRIEF_FULL.split())


def test_the_opening_text_stays_within_the_cut():
    # under 2,000 characters until v0.15.0, whose rule 9 (not presuming
    # QualCoder, piece 5) takes it to 2,034, within Claude Code's 2,048
    instructions = server.SERVER_INSTRUCTIONS
    assert instructions == server.BRIEF_SHORT
    assert len(instructions) <= 2048
    assert len(instructions.encode("utf-8")) <= 2048
