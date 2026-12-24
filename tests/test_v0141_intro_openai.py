# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.14.1: the new introduction, the route for OpenAI's apps, and served
texts that no longer address the assistant as Claude.

The owner's rulings of 30 September 2026. Ruling 40: the README's
opening presents Exegete as a qualitative data analysis application in its
own right, compatible with QualCoder, and stays true today (what it
covers, what still needs QualCoder, the aim). Ruling 39: easy-to-follow
instructions for people who use OpenAI's apps, written from OpenAI's
documentation (read 30 September 2026) and not yet tried live. Pinned
here: the claims that matter, each set against the code it rests on;
the settings entry INSTALL.md gives, read as TOML and checked against
the command and settings this branch has; and Codex's approval rule, as
OpenAI documents it and Codex's source code implements it, applied to
every tool's marks.
"""

import asyncio
import json
import re
import shlex
import sys
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:          # Python 3.10
    import tomli as tomllib

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

import exegete.server as server                   # noqa: E402
from exegete import database, names               # noqa: E402



# The Codex setting, as the documents say it since the owner dropped its
# test on 20 October 2026 (ruling 85, item 4): what OpenAI documents, and
# that it is untested, with no test promised
CODEX_SETTING = ("OpenAI documents a setting, marked Beta, that can keep "
                 "Codex's own commands from reading outside the folder it "
                 "works in; it has not been tested with Exegete")


# v0.15.2: INSTALL.md is the desktop extension's; its Terminal routes,
# OpenAI's among them, and the routes table moved, whole, to the Terminal
# guide. What these tests read of "INSTALL" is the two together, the guide
# first, where a section that moved is found.
GUIDE = "docs/installing-from-the-terminal.md"
# A page read again carries the day of that reading, in the form the dates
# check reads (docs/WRITING.md): the tests hold the form, never the day
READ_ON = (r"(?:read|checked|quoted)(?: again)?,? (?:on )?\d{1,2} "
           r"(?:January|February|March|April|May|June|July|August|September"
           r"|October|November|December) 20\d\d")
CAPTURE = (r"Archive capture of \d{1,2} (?:January|February|March|April|May"
           r"|June|July|August|September|October|November|December) 20\d\d")


def _read(name):
    if name == "INSTALL.md":
        return ((REPO / GUIDE).read_text(encoding="utf-8") + "\n\n"
                + (REPO / name).read_text(encoding="utf-8"))
    return (REPO / name).read_text(encoding="utf-8")


def _flat(name):
    return " ".join(_read(name).replace("\n>", " ").split())


def _between(text, start, end):
    first = text.index(start)
    return text[first:text.index(end, first + len(start))]


def _opening():
    # v0.14.2, the README review: the opening ends where "How it works"
    # begins (the technical paragraph and "What it is not" moved there).
    # The README rewritten to persuade: it ends where "What you can do"
    # begins, and the lists that followed it are that section
    return _between(_flat("README.md"), "# Exegete", "## What you can do")


def _what_you_can_do():
    return _between(_flat("README.md"), "## What you can do",
                    "## How it works")


def _how_it_works():
    return _between(_flat("README.md"), "## How it works",
                    "## Where your data goes")


def _full_tools():
    # `full`, every tool, creating a project included since 0.15.0 (v0.14's
    # `lifecycle` set until then)
    server._apply_toolset("full")
    return {t.name: t for t in asyncio.run(server.mcp.list_tools())}


# ---------------------------------------------------------------------------
# The introduction (ruling 40)
# ---------------------------------------------------------------------------

class TestTheIntroduction:

    def test_an_application_in_its_own_right_compatible_with_qualcoder(self):
        opening = _opening()
        # v0.15.4, the owner's own edit of 12 November 2026, made on
        # GitHub: the tagline is his, with no QualCoder in it; the
        # compatibility is the lede's alone (below)
        assert ("**Agentic QDA: a qualitative data analysis application "
                "you use in conversation with an AI assistant**") in opening
        # v0.14.2, the README rewritten to persuade: the same facts, in
        # one paragraph that leads with them. The README's third round
        # (with the owner's decisions of 1 October 2026): the newcomer
        # check's shorter form, every decided fact kept; compatibility is
        # the tagline's and the lede's (since the owner's word of 23
        # October 2026, "Your project is kept in QualCoder's format, so it
        # can also be opened in QualCoder"), and one program at a time is
        # said where the reader acts on it ("A first session")
        # v0.14.2, how Exegete describes itself (the owner's ruling of 7
        # October 2026): what you do in it first, then that it is built to
        # stay interoperable with QualCoder; "not an add-on or a remote
        # control" moved into "Three commitments"
        # v0.15.2, the opening texts (ruling 102): where it runs and what
        # it lacks first, then the commitment to QualCoder's format; "in
        # its own right" went with the comparison it implied
        # v0.15.2, the readability reading: the same facts, one to a
        # sentence, with the tools named for what they are
        assert ("Exegete (formerly qualcoder-mcp) runs on your computer, with "
                "no window and no AI of its own. Your assistant, such as "
                "Claude Desktop, starts it and uses its tools, the actions "
                "Exegete offers it. You work in the conversation, from "
                "starting a project to exporting your codebook and coding. "
                "Exegete is built to stay interoperable with QualCoder. Your "
                "project is a folder on your computer, kept in QualCoder's "
                "format and conventions, so you can work on it in either "
                "program, one at a time. You do not need QualCoder, either "
                "to start or while you work, though a few things are not in "
                "Exegete yet (listed below).") in opening
        assert ("Your project is kept in QualCoder's format, so it can "
                "also be opened in [QualCoder](") in opening
        assert "**One program at a time.**" in _flat("README.md")
        # Not "at any time": one program at a time, as "A first session"
        # says further down. (v0.14.2: the technical paragraph now sits
        # in "How it works", which the same absences bind.)
        for text in (opening, _how_it_works()):
            assert "at any time" not in text
            # The technical paragraph no longer reads as QualCoder plus
            # extras
            assert "adds tools of its own" not in text
            # The old positioning is gone
            assert "a growing suite of tools" not in text
            assert "works directly on" not in text

    def test_what_stays_as_it_was(self):
        readme = _flat("README.md")
        opening = _opening()
        # The example requests, and the researcher's judgement (they wait
        # for the methods review). v0.14.2, the README rewritten to
        # persuade: the requests lead the list of what you can do, in
        # substance, and the judgement closes the coding item
        can_do = _what_you_can_do()
        # v0.15.2, the opening texts: documents, not transcripts alone,
        # each item led by what you do; one idea to a sentence
        # (the readability reading: the coding item a sentence of its own)
        for request in ("**Start a project**", "**Bring in documents**",
                        "**Code the documents you choose, with suggestions "
                        "you approve.**", "**Compare two coders**",
                        "**Replace participants' names**, even in coded "
                        "text", "**Export** the codebook"):
            assert request in can_do, request
        assert ("Whether a code fits, and what a coding means, stays your "
                "judgement.") in can_do
        assert ("You ask in your own words. The assistant reads, searches "
                "and suggests, and you decide.") in opening
        # Independence, and not a remote control. v0.14.2: "What it is
        # not" is split: the rest sits beside the compatibility
        # commitment, and the opening keeps "independently of QualCoder's
        # developers". The README's second round of checks: said once, in
        # the positioning paragraph, which already says Exegete has no
        # window of its own ("What it is not" was a second saying)
        # v0.14.2 (the owner's ruling of 7 October 2026): "not an add-on
        # or a remote control" is said where the commitments are
        assert ("You do not need QualCoder, either to start or while you "
                "work") in opening
        assert "not an add-on or a remote control" not in opening
        assert "**What it is not.**" not in _flat("README.md")
        # v0.15.2, the opening texts (ruling 102): independence is said in
        # the section on QualCoder, a separate program; who made QualCoder
        # is in the acknowledgements
        compatibility = _between(readme, "## Exegete and QualCoder",
                                 "## For advanced users")
        assert ("Exegete is a separate program that reads and writes "
                "projects in QualCoder's format. QualCoder's developers did "
                "not make it and have not endorsed it.") in compatibility
        assert ("[QualCoder](https://github.com/ccbogel/QualCoder) by Dr "
                "Colin Curtain and Dr Kai Dröge") in readme
        # (v0.15.5, the method release: the one researcher named, as the
        # citation file names him, tests/test_v0155_readme_method.py)
        assert "One researcher, Niccolò Tempini," in opening
        # The kappa headline: QualCoder's figure is not Cohen's kappa
        # (v0.15.2, the readability reading: Cohen's kappa beside it)
        assert ("**Compare two coders**, code by code, with Cohen's kappa "
                "beside the figure QualCoder labels Kappa.") in readme

    def test_what_it_covers_today_rests_on_the_tools(self):
        opening = _opening()
        # v0.14.2, the README rewritten to persuade: the list of what it
        # covers is "What you can do", one bold-led item per feature
        covers = _what_you_can_do()
        tools = _full_tools()
        # Each item the list names, and the tools that carry it
        # (v0.15.2, the opening texts: the same claims, each led by what
        # you do; documents, not transcripts alone)
        claims = {
            "**Start a project**, or work on a copy of one you have.": [
                "create_project", "copy_project_to_workspace"],
            "Sort them into cases with attributes such as age, role or "
            "site.": ["create_case", "create_attribute_type",
                      "set_attribute", "link_file_to_case"],
            # v0.14.3: as documents from the computer too (v0.15.2, the
            # readability reading: the kinds first, then where they are read)
            "Exegete reads them on your computer, without passing their "
            "text through the conversation.": ["import_documents"],
            "You can also paste text in.": ["import_text_file"],
            "**Code the documents you choose, with suggestions you "
            "approve.**": [
                "start_coding_session", "record_suggestions",
                "update_suggestion_status", "apply_codings"],
            # v0.14.2, the README's first round of checks: who proposes
            # the codes, and that they wait for approval
            "**Grow the codebook** with codes the assistant proposes, "
            "which Exegete creates once you approve them. Rename, recolour, "
            "move, merge and delete codes, with a preview before a merge or "
            "a deletion.": [
                "propose_codes", "create_proposed_codes", "create_code",
                "create_category", "rename_code", "rename_category",
                "recolor_code", "move_code_to_category", "move_category",
                "merge_codes", "merge_category", "delete_code",
                "delete_category"],
            "**Explore**: search documents, codings and memos, count "
            "codings, find codes that occur together, see a case-by-code "
            "matrix, list cases and files by attribute": [
                "search_files", "search_coded_text", "search_memos",
                "get_coding_frequencies", "find_cooccurring_codes",
                "get_case_code_matrix", "query_by_attribute"],
            # v0.14.2, the README's first round of checks: what the
            # assistant can already read; v0.14.3: and the researcher, on
            # a page in the browser
            # (v0.15.2, the opening texts' fix round: in the browser, its
            # text stays out of the conversation)
            "and read a transcript with its codings in the conversation": [
                "read_file_with_codings"],
            "keeping its text out of it, in your browser.": [
                "open_file_for_reading"],
            "**Write** memos, annotations and journal entries": [
                "set_memo", "add_annotation", "add_journal_entry"],
            "**Compare two coders**": ["compare_coders"],
            "**Replace participants' names**, even in coded text": [
                "pseudonymise_source"],
            "**Export** the codebook, a coding report, coding counts and the "
            "case-by-code matrix, as CSV, text or Markdown": [
                # the coding report is export_coded_segments_report's
                # file (v0.15.1 removed export_code_report, as announced)
                "export_codebook", "export_coded_segments_report",
                "export_frequencies_csv", "export_case_code_matrix_csv"],
            # v0.15.1: before every change; the backup's moment: Exegete
            # takes it itself, before each change to the project's
            # database
            "**Go back**: before every change to the project's database, "
            "Exegete takes a backup, a copy of the project kept beside it, "
            "and can restore one.": [
                "list_backups", "restore_backup"],
        }
        for words, needed in claims.items():
            assert words in covers, words
            for name in needed:
                assert name in tools, (words, name)
        # Creating a project is in `full`, the default set, not in core
        assert "create_project" in tools
        assert "create_project" not in server.CORE_TOOLSET

    def test_what_still_needs_qualcoder_is_named_and_true(self):
        # v0.14.2, the README rewritten to persuade: the list, by stage,
        # sits after what you can do, with the download and its date
        # v0.14.2 (the owner's ruling of 7 October 2026): the gap is
        # Exegete's, and QualCoder is for a study that needs it now
        needs = _between(_what_you_can_do(), "**Not in Exegete yet.**",
                         "**The aim**")
        # v0.14.3: documents come in through Exegete, and a
        # whole file opens for reading on the researcher's screen, so
        # neither is on the list any more
        # v0.15.2, the opening texts: the list made whole against the
        # tools (below), QualCoder offered as the choice for what Exegete
        # does not do yet (ruling 102)
        # v0.15.2, the readability reading: the same list, a sentence to
        # each kind of thing, and QualCoder offered once, after it
        assert ("**Not in Exegete yet.** It cannot bring in or code images, "
                "audio and video, or code an area of a PDF page or text you "
                "select yourself. It lacks graphs and most reports. It does "
                "not import a REFI-QDA file from another program, or nest an "
                "existing code under another code. It cannot delete a case, "
                "an attribute or a journal entry, rename an attribute, "
                "change a journal entry or set an attribute on one. Nor can "
                "it link part of a file to a case, or take a file out of "
                "one. QualCoder, if you use it, can do them. If your study "
                "needs any of these now, you may want QualCoder from the "
                "start.") in needs
        for gone in ("documents other than text", "Word, PDF",
                     "coding highlighted", "in development"):
            assert gone not in needs, gone
        assert "recommended from the start" not in needs
        assert "You do not need QualCoder, either to start" in _opening()
        assert "lists everything" not in needs
        # Text arrives as content in the call, never as a file path
        import inspect
        params = inspect.signature(server.import_text_file).parameters
        assert "content" in params and "path" not in params
        # No tool codes media or draws a graph
        tools = _full_tools()
        for name in tools:
            assert not re.search(r"image|audio|video|media|graph", name), name
        # nor brings a REFI-QDA file in, nests a code under a code,
        # deletes a case, an attribute or a journal entry, changes or sets
        # an attribute on a journal entry, renames an attribute, or takes
        # a file out of a case; a file is linked to a case whole
        for name in tools:
            assert not re.match(r"import_refi|nest_|delete_(case|attribute|"
                                r"journal)|(update|edit)_journal|"
                                r"rename_attribute|unlink", name), name
        assert set(inspect.signature(server.link_file_to_case).parameters) \
            <= {"file_id", "case_id", "case_name"}
        assert "not on a journal entry" in _flat("TOOLS.md")

    def test_the_whole_life_of_a_project_is_the_aim(self):
        opening = _what_you_can_do()
        # v0.15.2, the opening texts (ruling 102): the aim in Exegete's
        # own terms; that every project stays one QualCoder opens is the
        # commitment in the opening
        aim = ("**The aim** is that you can run a whole project in Exegete, "
               "from its creation to the finished analysis.")
        assert aim in opening
        # Stated as an aim, straight after the list of what Exegete does
        # not do yet, so that it reads as a direction, not yet a fact
        assert opening.index("**Not in Exegete yet.**") < opening.index(aim)
        assert ("Your project is a folder on your computer, kept in "
                "QualCoder's format and conventions, so you can work on it "
                "in either program, one at a time") in _opening()


# ---------------------------------------------------------------------------
# OpenAI's apps (ruling 39): the README's short route
# ---------------------------------------------------------------------------

def _readme_openai():
    return _between(_flat("README.md"),
                    "### ChatGPT's desktop app and Codex (OpenAI)",
                    "### A first session")


class TestTheReadmesRoute:

    def test_which_apps_work_and_which_do_not(self):
        section = _readme_openai()
        # v0.14.2, the README rewritten to persuade: the README says which
        # apps, in a clause; which plans and systems, the one settings file
        # and OpenAI's Remote are INSTALL.md's (pinned in
        # test_install_says_what_remote_needs_in_openais_words and
        # test_openais_words_for_choosing_codex)
        # v0.15.2, the opening texts: the route named, and what it takes
        # (the readability reading: the route said in words, then the
        # browser, a sentence each)
        assert ("These can start Exegete too, by the Terminal route: a few "
                "commands typed in a Terminal window, with Python 3.11 or "
                "newer. ChatGPT in a browser cannot.") in section
        # (v0.15.2, the merge onto the integration branch: the recipe is
        # the Terminal guide's, and the README links to it there)
        assert ("installing-from-the-terminal.md#chatgpts-desktop-app-and-"
                "codex-experimental") in section
        assert "cannot use such tools at all" not in section
        install = _install_openai_flat()
        # (v0.15.5, plans and readings: by the name OpenAI's page gives it,
        # read on 19 November 2026)
        assert "**ChatGPT on a phone**: it cannot start Exegete, but it can " \
            "use it through Codex on mobile" in install
        assert "read one file, `config.toml`" in install

    def test_the_tunnel_is_never_recommended(self):
        # v0.14.2, the README review: the tunnel left the README for
        # INSTALL.md, whose sentence is pinned in
        # test_install_keeps_the_researcher_asked; the README names no
        # tunnel at all
        section = _readme_openai()
        assert "tunnel" not in section.lower()
        for name in ("README.md", "INSTALL.md", "PRIVACY.md"):
            text = _flat(name)
            # No steps for a tunnel anywhere
            assert "tunnel-client" not in text, name
            assert "tunnel_id" not in text, name

    def test_the_steps_the_approvals_and_the_status(self):
        section = _readme_openai()
        # v0.14.2, the README rewritten to persuade: training first and
        # INSTALL.md's steps for the rest; the README's first round of
        # checks: three numbered steps, the folder the third
        # (the owner, 1 October 2026: the suggestion with its reason; the
        # same training advice for both makers, before participants' data)
        # (the judge, the same day: an alternative, not a purpose)
        # (ruling 85, item 4, 20 October 2026: the setting's test is
        # dropped, so it is named as untested, with no test promised)
        # v0.15.2, the opening texts: training, the risk then the two
        # switches, in the words the list before participants' data uses
        # for Anthropic; then INSTALL.md's steps, whose step 3 gives Codex
        # a folder of its own (TestCodexWorksInAFolderOfItsOwn, below)
        for words in ("Codex reads files by itself, so for participants' "
                      "data this project suggests an assistant with no file "
                      "access of its own, such as Claude Desktop's chat. "
                      + CODEX_SETTING,
                      "**Training.** While training is on, OpenAI may use "
                      "your conversations, with the participants' data in "
                      "them, to train its models.",
                      # (v0.15.2, the merge onto the integration branch:
                      # the steps are the Terminal guide's)
                      "Then follow [the Terminal guide's steps](https://"
                      "github.com/nicotem/exegete/blob/main/docs/installing-"
                      "from-the-terminal.md#chatgpts-desktop-app-and-codex-"
                      "experimental), which make the app ask before every "
                      "change Exegete makes."):
            assert words in section, words
        # (v0.15.3, the dated readings brought up to date: the route says
        # when its pages were read, in the form the dates check reads)
        assert re.search(r"This route is Experimental: we wrote it from "
                         r"OpenAI's documentation, " + READ_ON
                         + r", and have not tried it\.", section)
        # It sits in "Start here", after the one-click route
        start = _between(_flat("README.md"), "## Start here",
                         "## Exegete and QualCoder")
        # (the owner's reading of 30 October: the heading without its flourish)
        assert start.index("### One click in Claude Desktop") < \
            start.index("### ChatGPT's desktop app and Codex (OpenAI)")
        # training is turned off before anything is installed; the
        # settings lines' reason is INSTALL.md's, whose facts
        # test_without_it_the_adding_tools_run_unasked checks against the
        # tools' marks
        assert section.index("**Training.**") < section.index("Then follow")

    def test_where_your_data_goes_names_openai(self):
        data = _between(_flat("README.md"), "## Where your data goes",
                        "## Start here")
        # (v0.15.2, the readability reading: "In short" no longer lists
        # the providers, which the table under it gives for each
        # assistant; the fact is the table's row)
        assert ("| **ChatGPT's desktop app and Codex** (Experimental) |"
                in data)
        chatgpt_row = data[data.index("| **ChatGPT's desktop app and "
                                      "Codex**"):]
        chatgpt_row = chatgpt_row[:chatgpt_row.index(" | **LM Studio**")]
        assert "| OpenAI |" in chatgpt_row
        # v0.14.2, the README review: the providers' words moved to
        # PRIVACY.md, which quotes them with their addresses; the README
        # keeps why the settings matter, in plain words, before them
        # (v0.15.3: the page, read again, names the plans it means)
        quote = ("When you use our services for individuals (Free, Plus, "
                 "Pro), we may use your content to train our models.")
        assert quote not in data
        assert quote in _flat("PRIVACY.md")
        # v0.14.2, the README rewritten to persuade: each maker's training
        # switch is said where the reader acts on it: Anthropic's in the
        # list before participants' data, OpenAI's as the first step of
        # its route
        # (v0.15.2, the opening texts: the risk, then the switch, in the
        # same words for both)
        for maker, text in (("Anthropic", data), ("OpenAI", _readme_openai())):
            assert (f"While training is on, {maker} may use your "
                    "conversations, with the participants' data in them, to "
                    "train its models.") in text, maker


# ---------------------------------------------------------------------------
# INSTALL.md: the settings entry, as TOML, against this branch
# ---------------------------------------------------------------------------

def _install_openai():
    text = _read("INSTALL.md")
    return _between(text, "## ChatGPT's desktop app and Codex (Experimental)",
                    "\n## What hosts do with the tools' read and write marks")


def _blocks(section, language):
    return re.findall(rf"(?ms)^```{language}\n(.*?)^```", section)


def _entry():
    blocks = _blocks(_install_openai(), "toml")
    assert len(blocks) == 1
    config = tomllib.loads(blocks[0])
    assert list(config) == ["mcp_servers"]
    assert list(config["mcp_servers"]) == [names.DISTRIBUTION]
    return config["mcp_servers"][names.DISTRIBUTION]


def _new_setting_names():
    return {new for new, _old in names.SETTINGS.values()}


class TestTheSettingsEntry:

    def test_its_command_is_the_one_this_branch_installs(self):
        entry = _entry()
        assert Path(entry["command"]).name == names.COMMAND
        with open(REPO / "pyproject.toml", "rb") as handle:
            scripts = tomllib.load(handle)["project"]["scripts"]
        assert scripts[names.COMMAND] == "exegete.server:main"
        assert callable(server.main)
        assert "args" not in entry          # the command needs none

    def test_the_windows_form_of_the_command_reads_as_written(self):
        section = " ".join(_install_openai().split())
        line = re.search(r"`(command = '[^']+')`", section).group(1)
        value = tomllib.loads(line)["command"]
        assert "\\Scripts\\" in value
        assert Path(value.replace("\\", "/")).stem == names.COMMAND

    def test_its_settings_are_ones_the_server_reads(self, monkeypatch):
        env = _entry()["env"]
        assert set(env) <= _new_setting_names()
        assert env["EXEGETE_TOOLSET"] in server._VALID_TOOLSET_MODES
        assert env["EXEGETE_TOOLSET"] == "full"
        # The folder, as the extension's default, is one the server
        # starts with and uses (the sandbox's home stands in for yours)
        manifest = json.loads(_read("packaging/desktop-extension/"
                                    "manifest.in.json"))
        assert env["EXEGETE_WORKSPACE"] == \
            manifest["user_config"]["projects_folder"]["default"]
        monkeypatch.setenv("EXEGETE_WORKSPACE", env["EXEGETE_WORKSPACE"])
        assert server._workspace_start_problem() is None
        # v0.15.0: the extension's default, and so the recipe's, is
        # ~/Exegete projects (tests/test_v0150_renames_folder.py)
        assert database.default_workspace() == \
            Path.home() / "Exegete projects"

    def test_the_approval_lines(self):
        entry = _entry()
        assert entry["default_tools_approval_mode"] == "writes"
        # v0.15.0: no table for one tool; the one the recipe asked about
        # whatever the server's mode, read_pseudonym_list, was removed
        # (the files design, piece 5)
        assert "tools" not in entry
        assert "read_pseudonym_list" not in _full_tools()
        for key in ("startup_timeout_sec", "tool_timeout_sec"):
            assert isinstance(entry[key], int) and entry[key] > 0, key

    def test_the_one_command_form_matches_the_entry(self):
        commands = [c for c in _blocks(_install_openai(), "bash")
                    if c.startswith("codex mcp add")]
        assert len(commands) == 1
        words = shlex.split(commands[0])
        assert words[:4] == ["codex", "mcp", "add", names.DISTRIBUTION]
        dash = words.index("--")
        assert Path(words[dash + 1]).name == names.COMMAND
        settings = dict(words[i + 1].split("=", 1)
                        for i in range(4, dash) if words[i] == "--env")
        assert settings == _entry()["env"]


# ---------------------------------------------------------------------------
# Codex's approval rule, applied to every tool's marks
# ---------------------------------------------------------------------------

def codex_asks(marks, mode):
    """Whether Codex asks before a tool, per server approval mode.

    OpenAI's page (learn.chatgpt.com/docs/extend/mcp, read 30 September
    2026): "Supported values are `auto`, `prompt`, `writes`, and
    `approve`. The `writes` mode prompts for tools that aren't marked
    read-only." `auto`, the default, as Codex's source code implements it
    (codex-rs/core/src/mcp_tool_call.rs, `requires_mcp_tool_approval`, at
    commit bcd6d9a): destructive asks; read-only does not; otherwise a
    missing mark counts as destructive and open-world, and either asks.
    """
    read_only = bool(marks.readOnlyHint)
    if mode == "prompt":
        return True
    if mode == "approve":
        return False
    if mode == "writes":
        return not read_only
    assert mode == "auto"
    if marks.destructiveHint is True:
        return True
    if read_only:
        return False
    destructive = True if marks.destructiveHint is None \
        else marks.destructiveHint
    open_world = True if marks.openWorldHint is None else marks.openWorldHint
    return destructive or open_world


class TestCodexAsksBeforeEveryChange:

    def test_with_the_entry_every_tool_that_writes_is_asked_about(self):
        entry = _entry()
        mode = entry["default_tools_approval_mode"]
        per_tool = {name: settings["approval_mode"]
                    for name, settings in entry.get("tools", {}).items()}
        assert per_tool == {}
        for name, tool in _full_tools().items():
            asks = codex_asks(tool.annotations, per_tool.get(name, mode))
            assert asks == (not tool.annotations.readOnlyHint), name

    def test_without_it_the_adding_tools_run_unasked(self):
        """What INSTALL.md and README say Codex's default does."""
        tools = _full_tools()
        unasked = sorted(name for name, tool in tools.items()
                         if not tool.annotations.readOnlyHint
                         and not codex_asks(tool.annotations, "auto"))
        # v0.15.0: every tool Codex runs unasked by default adds; the one
        # that changed nothing yet was marked not read-only,
        # read_pseudonym_list, was removed (the files design, piece 5)
        assert "read_pseudonym_list" not in tools
        adding = unasked
        # 0.14.3: open_file_for_reading and import_documents add, so
        # Codex's default mode runs them unasked too, which INSTALL.md
        # says (allow the import once elsewhere); 0.15.0: and
        # prepare_names_list, which makes the names file once (the files
        # design, piece 3); 0.15.5: no longer analyze_for_coding, the
        # earlier name of start_coding_session, removed, and
        # add_to_setting_document added
        assert len(adding) == 18
        assert "add_to_setting_document" in adding
        assert "prepare_names_list" in adding
        assert "start_coding_session" in adding
        assert "analyze_for_coding" not in tools
        assert "import_documents" in adding
        for name in ("import_text_file", "apply_codings",
                     "create_proposed_codes", "create_code"):
            assert name in adding, name
        # The tools that decide stay asked about even under the default
        for name in ("update_suggestion_status", "update_proposal_status"):
            assert codex_asks(tools[name].annotations, "auto"), name
        marks = _between(_flat("INSTALL.md"), "**Codex** (the ChatGPT "
                         "desktop app", "So, for work on real data")
        assert (f"Here that is the {len(adding)} tools that only add "
                "(`import_text_file`, `apply_codings`, "
                "`create_proposed_codes`, `create_code` and the rest, "
                "`open_file_for_reading` and `import_documents` among them "
                "from 0.14.3, and `prepare_names_list` from 0.15.0). Codex "
                "does not read the `anthropic/requiresUserInteraction` mark "
                "that `import_documents` and `save_names_list` carry."
                ) in marks

    def test_the_rule_would_notice(self):
        from mcp.types import ToolAnnotations
        adds = ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                               openWorldHint=False)
        assert not codex_asks(adds, "auto") and codex_asks(adds, "writes")
        assert codex_asks(ToolAnnotations(), "auto")
        reads = ToolAnnotations(readOnlyHint=True)
        assert not codex_asks(reads, "writes")

    def test_install_keeps_the_researcher_asked(self):
        section = " ".join(_install_openai().replace("\n>", " ").split())
        for words in ("Keep it. Without it, Codex's default for a server, "
                      "`auto`, runs without asking the tools that only add",
                      "keep the permissions control below the message box "
                      "on **Ask for approval**",
                      "**Approve for me** (called Auto-review in settings) "
                      "sends each request that needs approval to an "
                      "automatic reviewer, an AI, instead of you",
                      "**Full access** runs every tool call without asking",
                      # v0.15.0: no exception for the removed tool
                      "for the tools that write, answer each time",
                      # (v0.15.3: said as a fact, with no promise)
                      "This project has not run Exegete in any OpenAI app",
                      "This project does not recommend it for a project "
                      "with participants' data, and gives no steps for it."):
            assert words in section, words


# ---------------------------------------------------------------------------
# PRIVACY.md: OpenAI's words, quoted and dated
# ---------------------------------------------------------------------------

class TestPrivacyQuotesOpenAI:

    def _section(self):
        return _between(_flat("PRIVACY.md"), "## OpenAI's apps: the ChatGPT "
                        "desktop app and Codex (Experimental)",
                        "## Practical mitigations")

    def test_each_quote_with_its_address_and_date(self):
        section = self._section()
        help_page = (r"<https://help\.openai\.com/en/articles/5722486-how-"
                     r"your-data-is-used-to-improve-model-performance> \("
                     + CAPTURE)
        assert re.search(help_page, section)
        for quote in (
                "To opt out, turn off Improve the model for everyone under "
                "Settings > Data controls in ChatGPT, or select Do not "
                "train on my content in our Privacy Portal.",
                # (v0.15.5, plans and readings 2: the article's capture of
                # 18 November 2026 says this where it named Codex's
                # "Include environments" setting)
                "When you use Codex with a personal ChatGPT account, your "
                "ChatGPT model-training preference applies to your Codex "
                "conversations.",
                "If you choose to provide feedback, the entire conversation "
                "associated with that feedback may be used to train our "
                "models.",
                "By default, we don’t use inputs or outputs from ChatGPT "
                "Business, ChatGPT Enterprise, ChatGPT Edu, or our API to "
                "improve our models.",
                "Your sign-in method also determines which admin controls "
                "and data-handling policies apply.",
                "if you don't want Codex to save session transcripts under "
                "`CODEX_HOME`.",
                "These Terms of Use apply if you reside in the European "
                "Economic Area (EEA), Switzerland, or UK."):
            assert f"{quote}" in section, quote
        for address in ("<https://openai.com/enterprise-privacy/>",
                        "<https://learn.chatgpt.com/docs/auth>",
                        "<https://openai.com/policies/eu-terms-of-use/>",
                        "<https://privacy.openai.com/>"):
            assert address in section, address
        # Where it was read from, and the rule
        # (v0.15.3, the readability reading: in the words of the rungs'
        # rule, and the suggestion with its reason)
        # (v0.15.5, the documents' points left this week: the rule
        # stated once, at the rungs, and here by "As above")
        assert ("As above, OpenAI's pages are quoted word for word, and the "
                "linked pages govern.") in section
        assert ("The live page may have changed since, so you could open it "
                "before you rely on the quote.") in section

    def test_the_flow_names_openai(self):
        # (v0.15.4, PRIVACY read whole: "What stays local" went into
        # "Files Exegete keeps on your computer"; the flow's opening ends
        # where the rules it protects begin)
        flow = _between(_flat("PRIVACY.md"), "## How your data flows",
                        "**What the rules here protect.**")
        # (v0.15.4, the readability reading: the provider for each host
        # in a sentence of its own)
        assert ("with OpenAI's apps (the ChatGPT desktop app and Codex) it "
                "is OpenAI") in flow


# ---------------------------------------------------------------------------
# Served texts: the assistant, whoever it is
# ---------------------------------------------------------------------------

# "Claude" alone addresses the model; "Claude Desktop" and "Claude Code"
# name Anthropic's apps, as examples in messages and comments.
ADDRESSES_CLAUDE = re.compile(r"\bClaude\b(?! (?:Desktop|Code)\b)")


def _source_addresses(text):
    flat = re.sub(r"\s*\n\s*#?\s*", " ", text)
    flat = re.sub(r"\"\s+\"", "", flat)          # joined string literals
    return [flat[max(0, m.start() - 40):m.end() + 40]
            for m in ADDRESSES_CLAUDE.finditer(flat)]


class TestServedTextsAreHostNeutral:

    def test_no_description_or_guidance_addresses_claude(self):
        texts = {"instructions": server.SERVER_INSTRUCTIONS,
                 "methods notes": server.METHODS_GUIDANCE}
        for name, tool in _full_tools().items():
            texts[f"tool {name}"] = tool.description or ""
        for prompt in asyncio.run(server.mcp.list_prompts()):
            texts[f"prompt {prompt.name}"] = prompt.description or ""
        for where, text in texts.items():
            assert "Claude" not in text, where

    def test_no_source_file_addresses_claude(self):
        for path in sorted((REPO / "src" / "exegete").glob("*.py")):
            assert _source_addresses(path.read_text(encoding="utf-8")) \
                == [], path.name

    def test_the_source_check_would_notice(self):
        assert _source_addresses('"Now YOU (Claude) need to:"')
        assert _source_addresses('x = ("Use Claude to "\n    "help")')
        assert not _source_addresses('"(in Claude Desktop, the extension)"')
        assert not _source_addresses("# under the Claude\n    # Desktop")

    def test_the_help_topics_say_the_assistant(self):
        overview = json.loads(server.explain_ai_coding_tools())
        assert overview["title"] == "AI-assisted coding in Exegete"
        assert overview["description"].startswith(
            "The assistant reads the researcher's documents and suggests "
            "codings")
        assert overview["workflow"]["step_2"].startswith(
            "The assistant reads the files")
        topics = json.loads(server.explain_ai_coding_tools(
            "no such topic"))["available_tools"]
        for topic in [None] + topics:
            text = server.explain_ai_coding_tools(topic)
            assert "Claude" not in text, topic
            assert "Qualcoder" not in text, topic

    def test_the_session_start_says_the_assistant(self, setup_server):
        out = asyncio.run(server.mcp.call_tool(
            "start_coding_session", {"file_ids": [1], "instruction": "test"}))
        blocks = out[0] if isinstance(out, tuple) else out
        text = json.loads("".join(getattr(b, "text", "")
                                  for b in blocks))["instructions"]
        assert "Claude" not in text
        assert "Now you, the assistant, need to:" in " ".join(text.split())
        assert ("Once you have recorded and presented the suggestions, the "
                "researcher can") in text


# ---------------------------------------------------------------------------
# A second pass: phones, the web's one enterprise case, the folder Codex
# works in, what Codex keeps, and the steps a newcomer can get wrong
# ---------------------------------------------------------------------------

SHIPPED_TEXTS = ("README.md", "INSTALL.md", "PRIVACY.md", "CHANGELOG.md")

# OpenAI's page on approvals (learn.chatgpt.com/docs/agent-approvals-security,
# read 30 September 2026), in its section on the retired `untrusted` policy:
# the sentence that settles where Codex's reading stops
ON_REQUEST_READS = ("\"With `on-request`, commands allowed by the sandbox "
                    "can run without approval, read accessible files, and "
                    "use network access if enabled.\"")


def _privacy_openai():
    return _between(_flat("PRIVACY.md"), "## OpenAI's apps: the ChatGPT "
                    "desktop app and Codex (Experimental)",
                    "## Practical mitigations")


def _install_openai_flat():
    return " ".join(_install_openai().replace("\n>", " ").split())


def _readme_data():
    return _between(_flat("README.md"), "## Where your data goes",
                    "## Start here")


class TestPhonesAndTheWeb:
    """OpenAI's Remote (learn.chatgpt.com/docs/remote and
    /docs/remote-connections, read 30 September 2026): a phone starts and
    approves work that a paired computer runs, with that computer's MCP
    servers."""

    def test_no_text_says_a_phone_cannot_use_exegete(self):
        for name in SHIPPED_TEXTS:
            text = _flat(name)
            assert "cannot use such tools at all" not in text, name
            assert "**ChatGPT on a phone**: no." not in text, name
            assert "Not ChatGPT in a web browser or on a phone" not in text
            assert "in a web browser or on a phone does not" not in text

    def test_install_says_what_remote_needs_in_openais_words(self):
        section = _install_openai_flat()
        # (v0.15.5, plans and readings: OpenAI's page is titled "Codex on
        # mobile"; plans and readings 2, ruling 85: the feature's name and
        # the app's labels are the fact, as the remote-connections page
        # gives them, read on 19 November 2026: "If you don't see **Codex**
        # on iOS or **Remote** in an app that still uses that label")
        phone = _between(section, "**ChatGPT on a phone**", "OpenAI's page "
                         "on it")
        # (the lead's batch of 19 November, the fact reader's point: the
        # name is the fact, not the sentence around it)
        assert "Codex on mobile" in phone
        assert "iOS" in phone and "**Codex**" in phone
        assert "**Remote**" in phone and "not yet updated" not in phone
        for words in (
                # (v0.15.3: the page moved, and says the cloud too)
                "<https://learn.chatgpt.com/docs/mobile>",
                "\"Follow progress, approve actions, and send instructions "
                "from your phone. Codex runs tasks in the cloud or on a "
                "connected computer.\"",
                "<https://learn.chatgpt.com/docs/remote-connections>",
                "\"MCP servers, skills, browser access, and Computer Use come "
                "from that host's configuration.\"",
                "\"The sandboxing settings, security controls, and action "
                "approvals still apply to the connected session.\"",
                "the computer must run the ChatGPT desktop app on macOS or "
                "Windows (\"you can't set it up from the Codex CLI or IDE "
                "extension\")",
                # (v0.15.5, plans and readings: the remote-connections page
                # asks for the same account and workspace on both)
                "you sign in to both with the same ChatGPT account and "
                "workspace",
                "\"Availability depends on rollout and your workspace "
                "settings.\"",
                "\"Only connect devices you own and trust.\""):
            assert words in section, words
        # (v0.15.5, plans and readings 2, the readability reading: the
        # fact is that the route is untried and the suggestion, whatever
        # the sentence names as untried)
        assert re.search(r"This project has not tried [^.]*, and suggests "
                         r"leaving remote access off on a computer where "
                         r"Exegete works on participants' data", section)
        assert "OpenAI's Remote" not in section
        for page in ("mobile", "remote-connections"):
            assert re.search(r"<https://learn\.chatgpt\.com/docs/" + page
                             + r">, " + READ_ON + r"\)", section), page
        # (v0.15.5, plans and readings 2: the pricing page, read on 19
        # November 2026, lists "Mobile remote control" as available on
        # Plus, Pro, Business and Enterprise / Education and unavailable
        # for an API key (learn.chatgpt.com/docs/pricing.md 1063-1072);
        # the first round's "no longer lists" was a misreading)
        assert re.search(r"\"Mobile remote control\"[^.]*except API Key",
                         section)
        assert "\"Codex in the CLI, SDK, or IDE extension\"" not in section
        # (and Codex's command line can switch remote access on: the
        # experimental `codex remote-control`, "[experimental] Manage the
        # app-server daemon with remote control enabled.", cli/src/main.rs
        # 180 at rust-v0.170.0; remote_control_cmd.rs 59-67)
        # (the lead's batch of 19 November, the privacy reader's point:
        # once on, remote access can stay on after Codex quits, so the
        # off switch is named: "Disable remote control for future starts
        # and a currently running managed daemon.", cli/src/main.rs
        # 694-695 at rust-v0.170.0)
        assert "`codex remote-control`" in section
        assert re.search(r"`codex app-server daemon disable-remote-control`"
                         r"[^.]*\(Codex's source at release 0\.170\.0, "
                         + READ_ON + r"\)", section)
        # (the readers of the lead's batch: the warning itself, and the
        # saved setting: after `codex remote-control start` remote access
        # comes back with the background server, even after `codex
        # remote-control stop`, which stops the server and leaves the
        # setting on; app-server-daemon/src/lib.rs 676-700, 771-791,
        # 853-854 and 1136 at rust-v0.170.0)
        # (v0.15.5, the documents' points left this week: the sense, not
        # the words, so that the facts reversed fail: remote access "can
        # stay on"; after `start` it is back even after `stop`, until the
        # off switch; and the command line starts the background server
        # when Codex opens, by default, so remote access is back when
        # Codex opens again (features/src/lib.rs 1140-1145,
        # daemon_auto_start; tui/src/startup_orchestration.rs 571-575,
        # 617-647; app-server-daemon/src/lib.rs 446-507 and 1136;
        # backend/pid.rs 395-402)
        assert re.search(r"\bcan stay on[^.]*after you quit Codex",
                         section)
        # (the readability reading: the start, and what follows from it,
        # two sentences; the sense held as before)
        assert re.search(r"`codex remote-control start`[^.]*remote access "
                         r"on\. So remote access is back as soon as you open "
                         r"Codex again, even after `codex remote-control "
                         r"stop`[^.]*until[^.]*`codex app-server daemon "
                         r"disable-remote-control`", section)
        assert re.search(r"By default, opening Codex's command line starts a "
                         r"background server, which keeps running after you "
                         r"quit \(\"Updating\", below\)", section)
        # The route table says the same in a line
        table = _between(_read("INSTALL.md"), "| **OpenAI's apps**", "\n")
        # (v0.15.5, the readability reading: whole sentences where the
        # row had fragments; plans and readings: the feature by OpenAI's
        # name for it, and the suggestion a sentence of its own; plans and
        # readings 2, the readability reading: the facts, a phone through
        # Codex on mobile alone and a paired computer running the work)
        # (the lead's batch of 19 November, from row 17's privacy reader:
        # OpenAI's page on connecting a computer to a dot, read on 19
        # November 2026, says a dot given the computer can create local
        # Codex tasks there, from a phone too; so no longer Codex on
        # mobile alone, and the facts, not the sentence)
        assert re.search(r"On a phone[^.]*Codex on mobile[^.]*computer "
                         r"paired with the phone", table)
        assert "only through Codex on mobile" not in table
        assert re.search(r"\bdot\b[^.]*Codex's work", table)
        # (the suggestion, whatever words name the computer)
        assert re.search(r"this project suggests leaving[^.]*remote "
                         r"access off", table)
        assert "Remote" not in table
        # (v0.15.5, plans and readings 2: who can reach a workspace's
        # conversations, in the words of "Enterprise privacy at OpenAI",
        # Archive capture of 16 November 2026, and no wider: the page
        # speaks of the workspace's admins and its end users'
        # conversations, not of Codex's command line)
        business = ("can view, access, export, and delete end user "
                    "conversations in the workspace")
        audit = "can access an audit log of conversations and GPTs"
        # (the readability reading: each quote in a sentence with the plan
        # it is about, on a workspace a university or employer runs)
        assert "your university or employer" in table
        assert re.search(r"ChatGPT Business[^.]*" + re.escape(business)
                         + r"|" + re.escape(business)
                         + r"[^.]*ChatGPT Business", table)
        assert re.search(r"Enterprise and Edu[^.]*" + re.escape(audit), table)
        for text in (table, _privacy_openai()):
            assert business in text and audit in text
            assert ("can reach your conversations, with what Exegete's "
                    "tools returned in them") not in text

    def test_privacy_and_the_changelog_say_the_same(self):
        section = _privacy_openai()
        assert "**Phones, through a connected computer.**" in section
        assert ("\"MCP servers, skills, browser access, and Computer Use "
                "come from that host's configuration.\"") in section
        # (v0.15.5, plans and readings: the computer's remote access, by
        # OpenAI's pages read on 19 November 2026; the page "on Codex on
        # mobile" read that day)
        assert ("suggests leaving the computer's remote access off where "
                "Exegete works on participants' data") in section
        assert "suggests leaving Remote off" not in section
        assert re.search(r"Codex on mobile, <https://learn\.chatgpt\.com/"
                         r"docs/mobile> \(" + READ_ON + r"\)", section)
        changelog = _flat("CHANGELOG.md")
        assert ("ChatGPT's phone app does not start Exegete, but by OpenAI's "
                "documentation its Remote feature lets a phone start and "
                "approve work that a paired Mac or Windows computer runs") \
            in changelog

    def test_the_web_has_one_enterprise_case_never_offered_as_a_route(self):
        # v0.14.2, the README review: the enterprise case left the README
        # for INSTALL.md (below), and the README offers no route for it
        readme = _readme_openai()
        assert "Enterprise" not in readme and "Work Cloud" not in readme
        section = _install_openai_flat()
        # (v0.15.5, plans and readings 2: the remote-connections page, read
        # on 19 November 2026, no longer carries the sentence on "Local
        # computer access with Work Cloud" that the guide quoted; what it
        # says now)
        assert ("\"Work Cloud can use approved local resources through a "
                "connected computer.\"") in section
        # (the lead's batch of 19 November, the privacy reader's point:
        # OpenAI's page on getting started with Work, read on 19 November
        # 2026, speaks of any workspace that gives you Work Cloud and
        # local computer access, not of enterprise workspaces alone)
        assert "Work Cloud and local computer access" in section
        privacy = _privacy_openai()
        for text in (section, privacy):
            assert "enterprise workspaces" not in text
        # (the readers of the lead's batch: the guide cites the page the
        # case comes from; PRIVACY.md's warning is as wide as the page on
        # local computer access, which covers Work Cloud and dots, and
        # gives what it says of retention and deletion; and PRIVACY.md
        # says that remote access switched on from the command line can
        # stay on)
        assert re.search(r"<https://learn\.chatgpt\.com/docs/get-started-"
                         r"with-work>, " + READ_ON, section)
        # (v0.15.5, the documents' points left this week: Work Cloud and
        # dots each named, a dot explained, tests/test_v0155_doc_points_2.py)
        assert re.search(r"Work Cloud, where your workspace gives you local "
                         r"computer access, can use a computer you connect, "
                         r"and so can a dot", privacy)
        for words in ("\"provides strict zero data retention\"",
                      "\"deleting a conversation does not remove every "
                      "related copy\""):
            assert words in privacy, words
        # (v0.15.5: "can stay on", so that the fact reversed fails)
        assert re.search(r"\bcan stay on[^.]*after you quit Codex", privacy)
        assert "\"on desktop, mobile, or web\"" in section
        assert "eligible ChatGPT Work conversations" not in section
        assert ("Whether such a conversation can use Exegete on the "
                "connected computer is not documented, and this project "
                "gives no steps for it.") in section
        quote = ("\"Conversations, tool results, and other task context do "
                 "not stay exclusively on the connected computer.\"")
        address = "<https://learn.chatgpt.com/docs/enterprise/cloud-local-access>"
        for text in (section, _privacy_openai()):
            assert quote in text and address in text


class TestCodexWorksInAFolderOfItsOwn:
    """Codex reads and changes files in its workspace by itself, outside
    Exegete (learn.chatgpt.com/docs/agent-approvals-security, /sandboxing,
    /app and /projects, read 30 September 2026)."""

    FOLDER_BASH = "mkdir -p ~/exegete-chats && cd ~/exegete-chats && codex"
    FOLDER_PS = ("mkdir -Force $HOME\\exegete-chats; cd $HOME\\exegete-chats; "
                 "codex")

    def test_readme_step_gives_it_a_folder_after_codex_is_chosen(self):
        # v0.14.2, the README review: the step is shorter, and fifth;
        # making the folder in Finder or File Explorer, and `exegete-chats`,
        # are in INSTALL.md's step 3 (the next test). The README rewritten
        # to persuade: a clause, with what the folder does not stop; the
        # order (Codex chosen first) is INSTALL.md's, pinned there
        section = _readme_openai()
        # v0.14.2, the README's first round of checks: the third of three
        # numbered steps
        # v0.15.2, the opening texts: the README sends the reader to
        # INSTALL.md's steps, whose third gives Codex its folder (the next
        # test), and says once, where practising is, what a folder of its
        # own does not do
        # (v0.15.2, the merge onto the integration branch: the Terminal
        # guide's steps)
        assert ("installing-from-the-terminal.md#chatgpts-desktop-app-and-"
                "codex-experimental") in section
        assert "Codex reads files by itself" in section
        first = _between(_flat("README.md"), "### A first session",
                         "**Two coder names.**")
        # (v0.15.2, the lead's reading of 29 October: the same fact in a
        # short sentence, the study in reach wherever the practice
        # projects are)
        assert ("A study kept on the same computer is within their reach, "
                "wherever your practice projects are") in first

    def test_install_step_three_has_the_folder_and_the_lines(self):
        section = _install_openai()
        assert self.FOLDER_BASH in [b.strip() for b in
                                    _blocks(section, "bash")]
        assert self.FOLDER_PS in [b.strip() for b in
                                  _blocks(section, "powershell")]
        flat = _install_openai_flat()
        for words in (
                "**Step 3. Give Codex a folder of its own, restart, and "
                "check.**",
                "\"Choose where to work. Start a chat, create a project, or "
                "open a folder. ChatGPT can use the files and context in the "
                "location you choose.\" (<https://learn.chatgpt.com/docs/app>",
                "\"Codex CLI treats the directory where you start it as the "
                "project for the chat.\" "
                "(<https://learn.chatgpt.com/docs/projects>",
                # (the owner, 1 October 2026: warn, don't prescribe)
                # v0.15.0, fix round 1: both folders, as PRIVACY names them
                # (v0.15.5, the readability reading: "If you give Codex",
                # where "Given" read twice)
                "If you give Codex your home folder, Documents, your "
                "projects folder (`~/Exegete projects`, or `~/QualCoder "
                "projects`, the earlier default) or a folder with "
                "transcripts or other study files instead, it would work "
                "among them: what it reads there goes to OpenAI without "
                "passing through Exegete",
                "start a new chat in your `exegete-chats` folder",
                "With the desktop app alone, make the folder in Finder or "
                "File Explorer instead (a new folder named `exegete-chats`, "
                "in your home folder; on Windows, File Explorer opens your "
                "home folder when you type `%USERPROFILE%` in its address "
                "bar): the lines above end by starting `codex`, the command "
                "line, which the desktop app does not need. You open the "
                "folder in the app once Codex is chosen, below.",
                "A folder of its own keeps your study's files out of the "
                "place Codex works in, so it does not change them without "
                "asking. It does not keep Codex from reading them, or from "
                "searching other folders for them."):
            assert words in flat, words
        # The folder is made before the chat that opens in it, and opened
        # only once Codex is chosen (no earlier "open that folder")
        assert flat.index("make the folder in Finder or File Explorer") < \
            flat.index("start a new chat in your `exegete-chats` folder")
        assert flat.index("Select Codex from the ChatGPT dropdown") < \
            flat.index("start a new chat in your `exegete-chats` folder")
        assert "Then open that folder in the app as the place to work" \
            not in flat
        # The folder is none of the ones it must never be
        assert "exegete-chats" != Path(_entry()["env"]["EXEGETE_WORKSPACE"]
                                        ).name

    def test_install_says_ask_for_approval_does_not_cover_reading(self):
        flat = _install_openai_flat()
        for words in (
                "\"Ask for approval\" does not ask before Codex changes a "
                "file in its own folder, nor before it reads one, wherever "
                "the file is.",
                "\"lets ChatGPT work within the current workspace and "
                "pauses before reaching beyond that boundary\": reaching "
                "beyond the boundary there means editing outside the folder "
                "and going online, not reading.",
                "row \"Auto (preset)\": \"Codex can read files, make edits, "
                "and run commands in the workspace. Codex requires approval "
                "to edit outside the workspace or to access network.\"",
                "\"Codex can read files and run commands within the "
                "read-only sandbox.\"",
                ON_REQUEST_READS,
                "`on-request` is the setting behind \"Ask for approval\" "
                "and the read-only mode",
                "That is why step 3 keeps study files out of Codex's "
                "folder, and why, for participants' data, this project "
                "suggests an assistant with no file access of its own (the "
                "box at the top of this section).",
                # (v0.15.5, the readability reading: Full access's reach
                # is said once in the step, before the suggestion)
                "**Full access** runs every tool call without asking",
                "if Codex started in its read-only mode, you may keep it "
                "there (Exegete's tools work the same). This project "
                "suggests leaving Full access aside."):
            assert words in flat, words
        marks = _between(_flat("INSTALL.md"), "**Codex** (the ChatGPT "
                         "desktop app", "So, for work on real data")
        assert ("None of these marks covers the commands Codex runs by "
                "itself, which change files in its own folder and read "
                "files well beyond it") in marks
        assert "in any mode" not in marks

    def test_where_your_data_goes_says_what_codex_reads_by_itself(self):
        # v0.14.2, the README rewritten to persuade: the assistants table
        # says it, with the paragraph before it (the redraft, after the
        # owner found the table obscure on 9 October 2026, says why it
        # matters first); the dates and OpenAI's words are PRIVACY.md's
        # (below)
        data = _readme_data()
        for words in (
                "Some assistants can open files on your computer by "
                "themselves, outside Exegete.",
                # v0.14.2, the README's second round of checks put the
                # verdict second; the redraft puts the reach second and
                # the suggestion last
                "| **ChatGPT's desktop app and Codex** (Experimental) | "
                "Codex: yes, well beyond its folder, without asking, even "
                "in \"Ask for approval\" and read-only mode ("
                + CODEX_SETTING + ") | OpenAI | Claude Desktop's chat "
                "instead |",
                # v0.14.2, the README's first round of checks: only codings
                # wait for approval ("How it works" says what does not);
                # the second round: one meaning for each "it"; the
                # redraft names the mark first, then "that mark"
                # v0.15.2, the opening texts: the protections named where
                # they are said not to apply
                "Exegete cannot see such a read or stop it, and its "
                "protections (the private part of a memo, your approval "
                "before codings are written, the backups) do not apply to "
                "it.",
                "Exegete's own answers also tell the assistant where your "
                "project is"):
            assert words in data, words
        section = _privacy_openai()
        assert "**Codex's own file access.**" in section
        for address in ("<https://learn.chatgpt.com/docs/sandboxing>",
                        "<https://learn.chatgpt.com/docs/"
                        "agent-approvals-security>",
                        "<https://learn.chatgpt.com/docs/permission-modes>",
                        "<https://learn.chatgpt.com/docs/permissions>"):
            assert address in section, address
        # Codex's source, at the release it was read in (v0.15.3: read
        # again at its newest release, so the test holds the form)
        assert re.search(r"<https://github\.com/openai/codex/tree/"
                         r"rust-v\d+\.\d+\.\d+/codex-rs>", section)
        # (the owner, 1 October 2026: warn, don't prescribe)
        # (v0.15.4, the readability reading: two sentences)
        assert ("Codex changes files in the folder it works in without "
                "asking. So a study's folder, the projects folder or the "
                "home folder given to it as that folder would be open to its "
                "changes as well as its reads") in section
        assert ON_REQUEST_READS in section
        # The hedge that read as if the reading scope were unknown is gone
        for name in SHIPPED_TEXTS:
            assert "do not say that its reading stops" not in _flat(name), \
                name


class TestWhatCodexKeepsAndTheOptOut:

    def test_codex_session_files_are_named_with_what_they_hold(self):
        # v0.14.2, the README review: a list of what stays on your
        # computer; the path, `~/.codex`, is pinned on PRIVACY.md (below)
        # v0.14.2, the README rewritten to persuade: after the private
        # notes; its first round of checks: a list again, PRIVACY.md first
        data = _readme_data()
        stays = data[data.index("**What stays on your computer**"):]
        assert "copies its folder (PRIVACY.md says where):" in stays
        # (v0.15.3, its fix round: the databases beside the session files)
        assert ("- Codex's session files and databases, with what Codex "
                "read by itself") in stays
        section = _privacy_openai()
        assert ("A session's transcript can hold what Exegete's tools "
                "returned in it, and what Codex's own commands read, "
                "participants' words included") in section
        # (v0.15.3, the readability reading: the source's account in
        # sentences of its own, and the advice a suggestion)
        for words in ("`history.persistence` governs only "
                      "`~/.codex/history.jsonl`",
                      "Every session is also written in full, tool results "
                      "included, under `~/.codex/sessions`, and later "
                      "`~/.codex/archived_sessions`"):
            assert words in section, words

    def test_codex_s_databases_are_named_and_deleting_files_leaves_them(self):
        # v0.15.3, its fix round: Codex's source at rust-v0.166.0 projects
        # each durable write of a conversation that is not ephemeral into
        # thread_history_1.sqlite ("SQLite is a rebuildable view",
        # thread-store/src/local/live_writer.rs 436-447; the Paginated
        # default, app-server/src/request_processors/thread_processor.rs
        # 1570-1573), an MCP result kept up to 64 KiB with its middle left
        # out (rollout/src/policy.rs 16; utils/output-truncation/src/lib.rs
        # 61, 71-113); state_5.sqlite keeps the title, the first message and
        # the preview (state/migrations 0001, 0007, 0032). Only Codex's own
        # deletion removes the rows (thread-store/src/local/delete_thread.rs
        # 1-7, 271; thread_history.rs 242-284): `/delete` and `codex delete`
        # (tui/src/app/event_dispatch.rs 3933-3961; tui/src/
        # session_archive_commands.rs 111-117)
        section = _privacy_openai()
        account = section[section.index("Every session is also written in "
                                        "full"):]
        account = account[:account.index("**The UK, the EEA and "
                                         "Switzerland.**")]
        for words in ("`~/.codex/thread_history_1.sqlite`",
                      "each tool's result there, up to 64 KiB of each "
                      "result",
                      "So participants' words that Exegete returned are kept "
                      "there too.",
                      "`~/.codex/state_5.sqlite`, keeps each conversation's "
                      "title, its first message",
                      "Deleting the session files by hand leaves both "
                      "databases as they were.",
                      "removes its session files and its rows in both "
                      "databases",
                      "`/delete`", "`codex delete`",
                      "<https://learn.chatgpt.com/docs/cli/slash-commands>"):
            assert words in account, words
        assert re.search(r"slash-commands> \(" + READ_ON + r"\)", account)
        # the suggestion is no longer to delete the session files alone
        assert "you could delete those session files" not in section
        # (v0.15.5, the readability reading: after what the deletion
        # leaves, the suggestion names Codex's own way of deleting, where
        # "that way" pointed back past those facts)
        assert ("you could delete its conversations with `/delete` or "
                "`codex delete`, and keep `~/.codex` out of folders that a "
                "sync or backup service copies.") in account
        # and every list of what stays names the databases too
        checklist = _between(_flat("PRIVACY.md"), "**What stays on the "
                             "computer, and for how long.**",
                             "## How your data flows")
        guide = _between(_flat("INSTALL.md"), "3. **Look at what the hosts "
                         "keep.**", "4. **Exegete's own folder")
        for text in (checklist, guide):
            for name in ("`~/.codex/sessions`",
                         "`~/.codex/thread_history_1.sqlite`",
                         "`~/.codex/state_5.sqlite`"):
                assert name in text, name

    def test_what_codex_s_deletion_leaves_is_named(self):
        # v0.15.3, its second fix round: Codex's source at rust-v0.166.0.
        # The command line traces each streamed piece of an answer with its
        # words (tui/src/markdown_stream.rs 78) into the log database
        # (tui/src/startup_orchestration.rs 974-979), whose filter keeps
        # that target at TRACE (state/src/log_db.rs 61-90), in ~/.codex
        # unless set otherwise (state/src/sqlite.rs 48; core/src/config/
        # mod.rs 4329-4344). No conversation's id goes with it (log_db.rs
        # 334-337, 425-443), and deletion removes log rows by that id
        # alone (state/src/runtime/threads.rs 1202-1205); old rows go only
        # while Codex runs (state/src/runtime/logs_maintenance.rs 10,
        # 14-24; runtime.rs 290). history.jsonl is kept by default
        # (config/src/types.rs 237-243; message-history/src/lib.rs 113-116)
        section = _privacy_openai()
        leaves = section[section.index("\"without deleting its "
                                       "transcript.\""):]
        leaves = leaves[:leaves.index("**The UK, the EEA and "
                                      "Switzerland.**")]
        for words in ("two files that this deletion leaves",
                      "`~/.codex/history.jsonl` keeps the text you typed",
                      "`~/.codex/logs_2.sqlite`, keeps pieces of the "
                      "assistant's latest answers",
                      "deleting a conversation leaves them",
                      "ten days old, but only while it runs"):
            assert words in leaves, words
        # v0.15.5, plans and readings: Codex's source at rust-v0.170.0
        # (29eb79e9). The app server logs every response a client gives,
        # at info, by its Debug form (app-server/src/outgoing_message.rs
        # 577); the answer to request_user_input derives Debug with the
        # answers' words (app-server-protocol/src/protocol/v2/item.rs
        # 1928-1942), and that tool is Plan mode's (core/src/tools/
        # handlers/request_user_input_spec_tests.rs 158-166). The command
        # line starts the shared background server by default
        # (features/src/lib.rs 1140-1145, daemon_auto_start;
        # tui/src/startup_orchestration.rs 571-575), detached from it
        # (app-server-daemon/src/backend/pid_start.rs 162-184), and the
        # server starts the same log writer (app-server/src/lib.rs
        # 763-774); `codex app-server daemon stop` stops it
        # (cli/src/main.rs 697-698)
        assert re.search(r"release 0\.170\.0, " + READ_ON + r", it also "
                         r"keeps the answers you give to Codex's own "
                         r"questions in Plan mode", leaves)
        for words in ("starts a background server by default",
                      "keeps running after you quit Codex, and writes to "
                      "the same log database.",
                      "`codex app-server daemon stop`",
                      "With Codex quit and its background server stopped"):
            assert words in leaves, words
        assert "With Codex quit, you could" not in leaves
        # and both lists of what stays name the two files
        checklist = _between(_flat("PRIVACY.md"), "**What stays on the "
                             "computer, and for how long.**",
                             "## How your data flows")
        guide = _between(_flat("INSTALL.md"), "3. **Look at what the hosts "
                         "keep.**", "4. **Exegete's own folder")
        for text in (checklist, guide):
            for name in ("`~/.codex/history.jsonl`",
                         "`~/.codex/logs_2.sqlite`"):
                assert name in text, name
        # (v0.15.5, plans and readings 2: the guide's uninstall step names
        # the answers in Plan mode and the background server, which writes
        # to that database after Codex quits, as PRIVACY.md says)
        assert "Plan mode" in guide and "background server" in guide

    def test_readme_gives_openai_users_the_opt_out_and_a_deadline(self):
        """v0.14.2, the README review: the switch is the first of OpenAI's
        own steps (the owner, 1 October 2026: before participants' data,
        in the same words as Claude's), and never inside
        the list about participants' data, which would read as if it made
        OpenAI's apps fit for such data. OpenAI's words, and the archive's
        date, are pinned on PRIVACY.md only."""
        # v0.14.2, the README rewritten to persuade: the step is said
        # once, where the reader acts on it; the second switch is
        # INSTALL.md's
        # (test_install_turns_training_off_first_in_the_readmes_words).
        # (v0.15.5, plans and readings 2: OpenAI's article no longer names
        # Codex's "Include environments"; the guide and PRIVACY.md say so,
        # and the README's sentence waits for the owner's sitting)
        data = _readme_data()
        steps = _readme_openai()
        # v0.15.2, the opening texts: the risk, then the switches, before
        # the steps
        first = _between(steps, "**Training.**", "Then follow")
        for words in ("with the participants' data in them",
                      "\"Improve the model for everyone\" in ChatGPT's "
                      "Settings, Data controls, and with Codex's separate "
                      "\"Include environments\"."):
            assert words in first, words
        # No OpenAI setting in the list before participants' data
        listed = _between(data, "Before you use participants' data with "
                          "Claude Desktop's chat", "**Private notes and "
                          "names.**")
        for word in ("OpenAI", "Improve the model", "Privacy Portal",
                     "Include environments", "Codex", "ChatGPT"):
            assert word not in listed, word
        # OpenAI's own words are PRIVACY.md's, with the archive's date
        opt_out = ("To opt out, turn off Improve the model for everyone "
                   "under Settings > Data controls in ChatGPT, or select Do "
                   "not train on my content in our Privacy Portal.")
        assert opt_out in _privacy_openai()
        assert "Either option is sufficient for ChatGPT conversations and " \
               "Codex tasks." in _privacy_openai()
        assert opt_out not in data
        assert "Read from the Internet Archive's copy" not in data

    def test_privacy_gives_the_archive_addresses_and_the_link(self):
        section = _privacy_openai()
        # (v0.15.3: each page read again in the Archive's newest capture,
        # so the test holds the form: the capture's day, as written, is the
        # day in its address)
        import datetime
        # (v0.15.5, plans and readings: the Europe privacy policy, which
        # openai.com refused to the reader on 19 November 2026, read in the
        # Archive's capture of 14 November)
        for page in ("help.openai.com/en/articles/5722486-how-your-data-is-"
                     "used-to-improve-model-performance",
                     "openai.com/enterprise-privacy/",
                     "openai.com/policies/eu-terms-of-use/",
                     "openai.com/policies/eu-privacy-policy/"):
            found = re.search(r"Archive capture of (\d{1,2} [A-Z][a-z]+ "
                              r"20\d\d), <https://web\.archive\.org/web/"
                              r"(\d{8})\d{6}/https://" + re.escape(page)
                              + ">", section)
            assert found, page
            day = datetime.datetime.strptime(found.group(1), "%d %B %Y")
            assert day.strftime("%Y%m%d") == found.group(2), page
        assert ("In the page, \"this article\" links to <https://openai.com/"
                "policies/how-your-data-is-used-to-improve-model-"
                "performance/>.") in section
        # (v0.15.5, plans and readings 2: "newest captures" holds for the
        # day the pages were read, which the section's opening gives)
        assert re.search(r"So those pages were read on \d{1,2} [A-Z][a-z]+ "
                         r"20\d\d in the Internet Archive's newest captures",
                         section)
        # (v0.15.5, plans and readings: what the policy says of training
        # and of what you delete, in its words; no longer "not able to
        # read")
        for words in ("for example to train the models that power ChatGPT",
                      "we will remove it from our systems within 30 days",
                      "does not apply to content that we process on behalf "
                      "of customers of our business offerings"):
            assert words in section, words
        assert "not been able to read" not in section


class TestTheStepsANewcomerCanGetWrong:

    def test_the_paste_sentence_says_how_to_write_the_path(self):
        section = _install_openai()
        before = section[:section.index("```toml")]
        flat = " ".join(before.split())
        # (the staleness audit of 20 October 2026, and its fix round: held
        # to the fact) The entry is written with a Mac's `/Users`, step 1
        # gives Linux's path under `/home`, so the sentence says to change
        # both there
        entry = section[section.index("```toml"):]
        entry = entry[:entry.index("```", 7)]
        assert 'command = "/Users/YOUR_USERNAME/' in entry
        assert "`/home/YOUR_USERNAME/exegete-venv/bin/exegete` on Linux" \
            in flat
        paste = flat[flat.index("On a Mac or Linux, change `YOUR_USERNAME`"):]
        paste = paste[:paste.index("On Windows")]
        assert "on Linux also `/Users` to `/home`" in paste
        assert "typing no quote marks" in paste
        assert ("On Windows, replace the whole value after `command =`, its "
                "double quotes included, with your path between single "
                "quotes") in flat
        # Why: a Windows path between double quotes does not read as TOML,
        # and the same path between single quotes does
        path = r"C:\Users\YOUR_USERNAME\exegete-venv\Scripts\exegete.exe"
        with pytest.raises(tomllib.TOMLDecodeError):
            tomllib.loads(f'command = "{path}"')
        assert tomllib.loads(f"command = '{path}'")["command"] == path
        # And a curly quote mark does not read either
        with pytest.raises(tomllib.TOMLDecodeError):
            tomllib.loads("command = \u201c/Users/x/exegete\u201d")
        trouble = _between(_install_openai_flat(), "**If Exegete does not "
                           "start, or its tools are missing:**", "---")
        assert "a curly quote mark (“ or ” instead of \")" in trouble
        assert "Edit, Substitutions, Smart Quotes" in trouble

    def test_the_full_path_can_be_printed(self):
        flat = _install_openai_flat()
        assert ("To print the full path: `echo ~/exegete-venv/bin/exegete` "
                "in the Terminal, or "
                "`echo \"$HOME\\exegete-venv\\Scripts\\exegete.exe\"` in "
                "PowerShell") in flat
        assert ("`YOUR_USERNAME` is your account's short name (the name of "
                "your home folder") in flat

    def test_local_work_may_be_switched_off_for_an_account(self):
        trouble = _between(_install_openai_flat(), "**If Exegete does not "
                           "start, or its tools are missing:**", "---")
        assert ("\"Local work is available in the desktop app when enabled "
                "for your account or workspace.\"") in trouble
        assert "<https://learn.chatgpt.com/docs/use-chatgpt>" in trouble

    def test_openais_words_for_choosing_codex(self):
        flat = _install_openai_flat()
        assert ("Select Codex from the ChatGPT dropdown (OpenAI's "
                "quickstart: \"select **Codex** from the ChatGPT "
                "dropdown\")") in flat
        assert "Choose Codex in the product selector" not in flat
        assert "(macOS, Windows, or Linux, where OpenAI says \"The ChatGPT " \
            "desktop app for Linux is available in preview.\"" in flat

    def test_updating_covers_the_terminal_route(self):
        readme = _flat("README.md")
        # v0.14.2, the README's first round of checks: shorter; OpenAI's
        # route says it is the Terminal route. The check for new versions
        # (pull request #11): the Terminal route's check is off unless
        # switched on, and INSTALL.md has its steps, uvx's included
        # (v0.15.2, the merge onto the integration branch: the Terminal
        # route's steps are the Terminal guide's "Updating")
        assert ("On the Terminal route the check is off unless you set "
                "`EXEGETE_UPDATE_CHECK=on` ([the Terminal guide has the "
                "steps](https://github.com/nicotem/exegete/blob/main/docs/"
                "installing-from-the-terminal.md#updating)") in readme
        assert ("Then follow [the Terminal guide's steps]" in readme
                and "by the Terminal route" in _readme_openai())
        # (v0.15.2: the Terminal guide's "Updating", which names the
        # optional part for PDF and EPUB)
        updating = _between(_read("INSTALL.md"), "## Updating\n",
                            "**A copy of the source**")
        assert ("`$HOME\\exegete-venv\\Scripts\\pip install --upgrade "
                "\"exegete[pdf-epub]\"`") in updating
        # (v0.15.5, plans and readings 2: by Codex's source at
        # rust-v0.170.0, the command line's conversation runs in the
        # background server, which ends a conversation idle with no client
        # after thread_unload_delay_secs, 60 by default, and with it its
        # MCP servers: so a wait, or the server stopped; the lead's batch
        # of 19 November, the fact reader's point: those servers stop
        # near the end of a shutdown that starts after the 60 seconds,
        # so a wait of a minute can fall short, and the wait given is
        # longer)
        flat = " ".join(updating.split())
        assert "`codex app-server daemon stop`" in flat
        assert "wait a minute" not in flat
        assert re.search(r"\b(two|2) minutes\b", flat)
        assert re.search(r"(over|more than) a minute", flat)
        assert re.search(r"release 0\.170\.0, " + READ_ON, flat)

    def test_a_first_session_speaks_to_any_assistant(self):
        first = _between(_flat("README.md"), "### A first session",
                         "### Other assistants, and updates")
        # v0.14.2, the README rewritten to persuade: no assistant named at
        # all; where the project is made, for each route, is TOOLS.md's.
        # The owner, 1 October 2026: the one exception is the warning
        # about practising, which names the two assistants it is about
        # (v0.15.2, the lead's reading of 29 October: the warning's facts
        # in short sentences, the first naming the two assistants)
        warning = ("Codex and Claude Code open files on your computer by "
                   "themselves")
        assert warning in first
        steps = first.replace(warning, "")
        assert re.findall(r"\bClaude\b(?! Desktop)", steps) == []
        # (the whole-branch review of v0.15.0, round 1: "If you also use
        # QualCoder, close the project there before the assistant changes
        # it")
        for words in ("Ask the assistant to",
                      "before the assistant changes it"):
            assert words in first, words


class TestTheOtherFirstImpressions:
    """The extension's description in Claude Desktop, PyPI's summary, the
    citation and QUICKSTART.md say what the README's opening says."""

    def test_each_says_application_and_compatible(self):
        with open(REPO / "pyproject.toml", "rb") as handle:
            summary = tomllib.load(handle)["project"]["description"]
        manifest = json.loads(_read("packaging/desktop-extension/"
                                    "manifest.in.json"))
        citation = re.search(r'(?m)^abstract: "(.*)"$',
                             _read("CITATION.cff")).group(1)
        import exegete
        texts = {
            "PyPI summary": summary,
            "package docstring": " ".join(exegete.__doc__.split()),
            "extension description": manifest["description"],
            "extension long description": manifest["long_description"],
            "citation abstract": citation,
            "QUICKSTART": _between(_flat("QUICKSTART.md"), "# Quick start",
                                   "## What you need"),
        }
        for where, text in texts.items():
            assert re.search(r"qualitative (data )?analysis application",
                             text), where
            assert "compatible with QualCoder" in text, where
        # v0.15.4, the owner's word of 15 November 2026: his README
        # tagline, with the compatibility beside it
        assert summary == ("Agentic QDA: a qualitative data analysis "
                           "application you use in conversation with an AI "
                           "assistant, compatible with QualCoder. Exegete, "
                           "formerly qualcoder-mcp, is an MCP server.")
        assert "Technically, a Model Context Protocol server." in citation
        # The old framing is gone
        for where, text in texts.items():
            for old in ("Work on QualCoder projects from Claude",
                        "lets Claude open the QualCoder projects",
                        "the MCP server for QualCoder projects",
                        "AI-assisted qualitative analysis of QualCoder "
                        "projects"):
                assert old not in text, (where, old)
        # v0.15.0: the default set creates a project on every route
        # (v0.15.2, the opening texts: the same fact, the project kept in
        # QualCoder's file format)
        # (the readability reading: the project, if the reader has one,
        # then what happens without one, a sentence each; the default set
        # is what lets the assistant create it on this route)
        # (v0.15.2, the merge onto the integration branch: QUICKSTART's
        # own step 3 says where a new project goes on this route)
        assert ("- A project, if you have one: a folder whose name ends in "
                "`.qda`, kept in QualCoder's file format. If you have none, "
                "the assistant can create one in the conversation (step 3 "
                "says where it goes).") in _flat("QUICKSTART.md")
        assert ("On this route, a new project goes to `~/Documents/Exegete "
                "projects` unless `EXEGETE_WORKSPACE` names another "
                "folder.") in _flat("QUICKSTART.md")

    def test_the_texts_the_first_pass_did_not_read(self):
        """v0.14.2 (the owner's ruling of 7 October 2026): the opening
        text, the brief's first paragraph, the command's help, NOTICE's
        first line and the old name's page say what Exegete is, and none
        of them, nor the first impressions above, says that it opens or
        exposes a QualCoder project."""
        notice = _read("NOTICE")
        old_page = _read("packaging/pypi-old-name/README.md")
        brief = server.BRIEF_FULL
        texts = {
            "opening text": " ".join(server.BRIEF_SHORT.split()),
            "brief's first paragraph": " ".join(
                brief[brief.index("\n\n") + 2:brief.index("## 1.")].split()),
            "the command's help": server._build_arg_parser().description,
            "NOTICE's first line": " ".join(
                notice[notice.index("=======") + 7:
                       notice.index("Copyright")].split()),
            "the old name's page": " ".join(
                old_page[:old_page.index("This package is kept")].split()),
        }
        for where, text in texts.items():
            assert re.search(r"qualitative (data )?analysis application",
                             text), where
        for where in ("the command's help", "NOTICE's first line",
                      "the old name's page"):
            assert "compatible with QualCoder" in texts[where], where
        # (v0.15.2, the opening texts: QualCoder said once what it is)
        assert ("in the format of QualCoder, a free qualitative analysis "
                "program") in texts["opening text"]
        assert ("in the format and conventions of QualCoder, a free "
                "qualitative analysis program") in \
            texts["brief's first paragraph"]
        import exegete
        with open(REPO / "pyproject.toml", "rb") as handle:
            summary = tomllib.load(handle)["project"]["description"]
        texts.update({"PyPI summary": summary,
                      "package docstring": " ".join(exegete.__doc__.split()),
                      "module docstring": " ".join(server.__doc__.split())})
        for where, text in texts.items():
            for old in ("exposes a QualCoder project",
                        "opens a QualCoder project",
                        "writes to QualCoder projects", "outside QualCoder",
                        "Create a new QualCoder project",
                        "MCP server for QualCoder",
                        "the MCP server for QualCoder projects",
                        "AI-assisted qualitative analysis of QualCoder "
                        "projects", "Qualcoder"):
                assert old not in text, (where, old)


# ---------------------------------------------------------------------------
# Assistants' own file access, said plainly (the owner's choice of 30
# September 2026: disclose it, host by host). Codex's commands read far
# beyond its folder without asking, in "Ask for approval" and in the
# read-only mode alike (OpenAI's page on approvals; Codex's source code at
# release 0.159.2), and Exegete's answers give it the project's path.
# ---------------------------------------------------------------------------

# OpenAI's own row for the "Auto (preset)". It is incomplete on reading,
# so it is quoted only where the approvals page's sentence on `on-request`
# follows it, and it is set aside before the scan below.
AUTO_PRESET = ("Codex can read files, make edits, and run commands in the "
               "workspace.")

# A read verb, not "read-only" and not "read 30 September" (a citation)
_READ = r"\bread(?:s|ing)?\b(?!-only)(?! \d)"
_SCOPE = (r"\b(?:in|within|inside|to)\s+(?:the|its|that|this|a|your|"
          r"Codex's)\s+(?:own\s+)?(?:folder|workspace)\b")
LIMITS_CODEXS_READING = (
    # Codex, then reading, then a scope of its folder, in one clause
    re.compile(r"\bCodex\b[^.;]*" + _READ + r"[^.;]*?" + _SCOPE),
    # the hedge that left the scope of reading open ("its reading stops
    # at that folder"); a coding's "reading" elsewhere is another word
    re.compile(r"\b(?:its|Codex's) reading (?:stops|is limited|is "
               r"confined|stays)\b"),
    re.compile(r"\bread(?:s|ing)?\b[^.;]*\blimited to (?:its|the|that) "
               r"(?:own )?(?:folder|workspace)\b"),
    re.compile(r"\b(?:reads only|only reads)\b[^.;]*\b(?:folder|workspace)\b"),
)


def _limits_codexs_reading(text):
    flat = " ".join(text.replace("\n>", " ").split()).replace(AUTO_PRESET,
                                                             "")
    return [m.group(0) for rule in LIMITS_CODEXS_READING
            for m in rule.finditer(flat)]


def _shipped_documents():
    """The Markdown documents at the top of the repository, by their
    paths in it (v0.15.3: the older ones kept in docs/history/ from
    v0.15.1 left the repository's files)."""
    return [p.relative_to(REPO).as_posix()
            for p in sorted(REPO.glob("*.md"))]


def _privacy_hosts():
    # (v0.15.4, PRIVACY read whole: the section alone, now that the next
    # one lists what Exegete keeps in bold items of its own)
    return _between(_flat("PRIVACY.md"),
                    "## Assistants that open files by themselves",
                    "## Files Exegete keeps on your computer")


class TestAssistantsOwnFileAccess:

    def test_no_shipped_text_says_codexs_reading_stays_in_its_folder(self):
        for name in _shipped_documents():
            assert _limits_codexs_reading(_read(name)) == [], name

    def test_the_check_would_notice(self):
        # The sentences this release replaced, word for word, and the
        # claim in its plainest form
        for old in (
                "Codex, OpenAI's route, also reads and changes files by "
                "itself, outside Exegete, in the folder you give it.",
                "Codex is an agent: besides calling Exegete's tools, it "
                "reads and changes files by itself in the folder it works "
                "in, outside Exegete.",
                "\"Ask for approval\" does not ask before Codex reads or "
                "changes files in its own folder.",
                "A folder of its own limits where Codex works and what it "
                "changes without asking; OpenAI's pages do not say that its "
                "reading stops at that folder, so never point it at study "
                "files either.",
                "None of these marks covers what Codex reads and changes by "
                "itself in its own folder (the recipe's step 3).",
                "an empty folder of Codex's own to work in, because Codex "
                "reads and changes the files in its folder by itself",
                "Codex's reading is limited to its folder.",
                "Codex only reads files in the workspace."):
            assert _limits_codexs_reading(old), old
        # What the documents say now is not caught
        for new in (
                "Codex can read files well beyond the folder it works in, by "
                "itself and without asking, in its \"Ask for approval\" mode "
                "and in its read-only mode alike",
                "it runs commands of its own, outside Exegete, that change "
                "files in the folder it works in and read files well beyond "
                "it",
                "\"Ask for approval\" does not ask before Codex changes a "
                "file in its own folder, nor before it reads one, wherever "
                "the file is.",
                "The folder keeps your study's files out of the place Codex "
                "works in; it does not stop Codex reading them, or searching "
                "other folders for them",
                "A folder of its own keeps your study's files out of the "
                "place Codex works in, so it does not change them without "
                "asking. It does not keep Codex from reading them, or from "
                "searching other folders for them.",
                AUTO_PRESET):
            assert not _limits_codexs_reading(new), new

    def test_openais_workspace_row_is_always_followed_by_the_read_rule(self):
        seen = 0
        for name in _shipped_documents():
            text = " ".join(_read(name).replace("\n>", " ").split())
            at = text.find(AUTO_PRESET)
            while at != -1:
                seen += 1
                assert ON_REQUEST_READS in text[at:], name
                at = text.find(AUTO_PRESET, at + 1)
        assert seen == 2          # INSTALL.md step 4 and PRIVACY.md

    def test_each_place_says_it_plainly(self):
        readme = _flat("README.md")
        steps = _readme_openai()
        own = _between(readme, "**A project you already have.**",
                       "**One program at a time.**")
        install = _install_openai_flat()
        table = _between(_read("INSTALL.md"), "| **OpenAI's apps**", "\n")
        changelog = _flat("CHANGELOG.md")
        entry_0141 = changelog[changelog.index("## [0.14.1-alpha]"):
                               changelog.index("## [0.14.0-alpha]")]
        # v0.14.2, the README rewritten to persuade: the table says how
        # far Codex reads; the route, what its folder does not stop
        places = {
            "README, where your data goes": (
                _readme_data(), "Codex: yes, well beyond its folder, without "
                "asking"),
            # (v0.15.2, the opening texts: the steps are INSTALL.md's; the
            # README's route says what Codex does)
            "README, the steps": (
                steps, "Codex reads files by itself"),
            "README, a project you already have": (
                own, "though an assistant that opens files by itself, such "
                "as Codex, can read it from the path you give"),
            "INSTALL, the table": (
                table, "Codex can also read your projects' files by itself, "
                "without asking"),
            "INSTALL, step 3": (
                install, "It does not keep Codex from reading them, or from "
                "searching other folders for them."),
            "INSTALL, step 4": (
                install, "reaching beyond the boundary there means editing "
                "outside the folder and going online, not reading."),
            "PRIVACY, the hosts": (
                _privacy_hosts(), "**yes, without asking**"),
            # (v0.15.3, the readability reading: what the folder does and
            # does not do a sentence each, as the guide's step 3 says it)
            "PRIVACY, OpenAI's apps": (
                _privacy_openai(), "That keeps a study's files out of the "
                "place Codex works in, so that it does not change them "
                "without asking. It does not keep Codex from reading them, "
                "or from searching other folders for them."),
            "CHANGELOG": (
                entry_0141, "can read files well beyond the folder it works "
                "in, without asking"),
        }
        for where, (text, words) in places.items():
            assert words in text, where

    def test_participants_data_goes_to_an_assistant_without_file_access(self):
        chat = "such as Claude Desktop's chat with the extension"
        # v0.14.2, the README rewritten to persuade: the README's table
        # row says it, with the list it is set up by
        # v0.14.2, the README's second round of checks: the chat's
        # commercial-terms route in its maker cell (the redraft, after the
        # owner found the table obscure on 9 October 2026, puts the reach
        # second and the suggestion last)
        assert ("| **Claude Desktop's chat**, with the extension | No, when "
                "set up as below (as far as Anthropic's pages say) | "
                "Anthropic; on a Team or Enterprise account, under "
                "commercial terms | **This one**, set up as below |") \
            in _readme_data()
        for where, text in {
                "INSTALL, step 3": _install_openai_flat(),
                "CHANGELOG": _flat("CHANGELOG.md")}.items():
            assert chat in text, where
        # (v0.15.4, the readability reading: PRIVACY's mitigations point to
        # the section that suggests the chat, which they repeated)
        assert ("\"Assistants that open files by themselves\", above, says "
                "which do, what narrows it, and which assistant this project "
                "suggests for participants' data.") in _between(
                    _flat("PRIVACY.md"), "## Practical mitigations",
                    "## Questions")
        # v0.14.2, the README review: the bold paragraph is split clause
        # by clause into a lead sentence and a list of what to check, with
        # PRIVACY.md's third condition (no other extension that reads
        # files) added; OpenAI's route for practice follows the list
        data = _readme_data()
        listed = _between(data, "Before you use participants' data with "
                          "Claude Desktop's chat", "**Private notes and "
                          "names.**")
        # (the judge, 6 October 2026, after the owner's "warn, don't
        # prescribe": the second check gives its reason, as the first and
        # third do, instead of two bare "Do not"s)
        # (v0.15.2, the opening texts: what each setting does first, then
        # what the researcher could do)
        # (v0.15.3: Anthropic's page, read again, puts the switch in
        # Settings, Capabilities, or Settings, System)
        for words in ("1. **Computer use** lets Claude see your screen and "
                      "use other apps. You can keep computer use off, in "
                      "Settings, Capabilities (or Settings, System, if it is "
                      "not there).",
                      # (the readability reading: the aside a sentence
                      # of its own, and each suggestion one)
                      "2. **Connected folders and extensions.** Claude reads "
                      "a connected folder by itself, and another extension "
                      "that reads files can reach your project too. You "
                      "could leave unconnected any folder that holds your "
                      "projects or transcripts, your home folder, Documents "
                      "or a whole drive included. Connected folders may be "
                      "listed under \"Trusted folders\". You could also add "
                      "no other extension that reads files."):
            assert words in listed, words
        assert "Do not" not in listed
        assert ("| Codex: yes, well beyond its folder, without asking, "
                "even in \"Ask for approval\" and read-only mode ("
                + CODEX_SETTING + ") | OpenAI | Claude Desktop's chat "
                "instead |") in data
        assert data.index("| **Claude Desktop's chat**") < \
            data.index("| **ChatGPT's desktop app and Codex**")
        # v0.14.2: with PRIVACY.md's third condition, as everywhere the
        # chat is suggested (test_v0142_docs.py)
        # (the owner, 1 October 2026: after the warning about practising,
        # under a lead of its own)
        # (ruling 108, 27 October 2026: a local model is a route to
        # consider for particular uses, never a blanket suggestion for
        # participants' data)
        assert ("**For participants' data**, this project suggests an "
                "assistant with no file access of its own: Claude Desktop's "
                "chat with the extension, with computer use off, no folder "
                "that holds your projects or transcripts connected to it, "
                "and no other extension that reads files, on whichever plan "
                "or terms you use. The others, in short: "
                # (v0.15.4, the readability reading: the others in a list)
                "- LM Studio's chat, with Exegete and no "
                "other server or plugin that reads files, opens no file by "
                "itself either, and a local model is a route to consider "
                "for particular uses") in _privacy_hosts()
        assert ("or LM Studio's chat with Exegete and no other server or "
                "plugin that reads files.") not in _privacy_hosts()
        # The older condition, which left out the folders that hold a study
        for name in ("README.md", "PRIVACY.md", "INSTALL.md"):
            assert "none of your study's folders connected" not in \
                _flat(name), name
        # Said without alarm: no capitals, no exclamation marks
        for text in (_readme_data(), _privacy_hosts()):
            assert "!" not in text
            assert not re.search(r"\b(?:WARNING|NEVER|DANGER)\b", text)

    def test_privacy_checks_each_assistant_with_its_source_and_date(self):
        section = _privacy_hosts()
        # (v0.15.3: the day is the one the pages were last read, in the
        # form the dates check reads)
        assert re.search(r"What follows was " + READ_ON + r" against each "
                         r"maker's documentation \(and, for Codex, its "
                         r"source code\), assistant by assistant\.", section)
        bullets = re.split(r" - (?=\*\*)", section)[1:]
        verdicts = {
            "**Codex**": "**yes, without asking**",
            "**Claude Code**": "**yes**",
            "**Claude's Cowork**": "**yes, in the folders you connect to "
                                   "it.**",
            "**Claude Desktop's chat, with the extension**":
                "**not by itself, as far as Anthropic's pages say.**",
            "**LM Studio**": "**not by itself.**",
        }
        assert len(bullets) == len(verdicts)
        makers = {"**Claude Code**": "<https://code.claude.com/docs/en/",
                  "**Claude's Cowork**": "<https://support.claude.com/",
                  "**Claude Desktop's chat, with the extension**":
                      "<https://support.claude.com/",
                  "**LM Studio**": "<https://lmstudio.ai/"}
        for bullet, (host, verdict) in zip(bullets, verdicts.items()):
            assert bullet.startswith(host), host
            assert verdict in bullet, host
            if host in makers:
                assert makers[host] in bullet, host
                assert (re.search(READ_ON, bullet)
                        or "the same day" in bullet), host
        # Codex's entry points to the part with OpenAI's words and the code
        # (v0.15.4, the readability reading: the part named as the subject)
        assert ("\"Codex's own file access\", in \"OpenAI's apps\" below, "
                "quotes OpenAI's pages and Codex's source code, with their "
                "dates.") in bullets[0]
        openai = _privacy_openai()
        # (v0.15.3: Codex's source read again at its newest release: the
        # release, its day and the day it was read, in the read form)
        assert re.search(r"\(release \d+\.\d+\.\d+, \d{1,2} [A-Z][a-z]+ "
                         r"20\d\d, " + READ_ON + ",", openai)
        for words in ("`protocol/src/permissions.rs`",
                      "`windows-sandbox-rs/src/setup.rs`", ON_REQUEST_READS):
            assert words in openai, words
        # The private part of memos, named for what is bypassed
        assert ("the private part of every memo after `#####` included "
                "(the database holds each memo in full)") in section

    def test_exegetes_answers_give_the_projects_path(self, setup_server,
                                                     qualcoder_db_path):
        # "Exegete's own answers tell the assistant where a project is"
        section = _privacy_hosts()
        # (the staleness audit of 20 October 2026, and its fix round: the
        # copy and the backups are named by their place too, each tool
        # that answers with one named; tests/test_v0151_stale_texts.py
        # holds the backups' fields)
        # (v0.15.4, the readability reading: the tools in a list)
        assert ("`list_available_projects`, `select_project`, "
                "`get_current_project` and `create_project` answer with its "
                "path") in section
        for words in ("`copy_project_to_workspace` with its copy's",
                      "`list_backups` answers with each backup's, a whole "
                      "copy of the project", "every change's answer with the "
                      "backup "
                      "taken before it", "`restore_backup` with the backup "
                      "restored"):
            assert words in section, words
        folder = Path(qualcoder_db_path).parent
        current = json.loads(server.get_current_project())
        assert str(folder) in current["current_project"]
        listed = json.loads(server.list_available_projects(
            [str(folder.parent)]))
        # compared as strings, not as JSON text (Windows' backslashes)
        assert any(str(folder) in str(value)
                   for project in listed["projects"]
                   for value in project.values())
        for name in ("list_available_projects", "select_project",
                     "get_current_project", "create_project"):
            assert name in _full_tools(), name

    def test_readme_links_to_the_hosts_section(self):
        link = ("[PRIVACY.md](https://github.com/nicotem/exegete/blob/main/"
                "PRIVACY.md#assistants-that-open-files-by-themselves)")
        assert link in _readme_data()
        assert "\n## Assistants that open files by themselves\n" in \
            _read("PRIVACY.md")

    def test_remote_another_computer_and_where_to_check(self):
        # v0.14.2, the README review: README's half is one sentence (a
        # phone or another computer; leave Remote off; INSTALL.md says
        # where to check), pinned in test_which_apps_work_and_which_do_not;
        # INSTALL.md and PRIVACY.md keep the detail, pinned here
        # v0.14.2, the README rewritten to persuade: the README names no
        # phone or Remote; INSTALL.md and PRIVACY.md say it
        steps = _readme_openai()
        assert "Remote" not in steps
        another = ("\"You can control a host from ChatGPT on iOS or Android, "
                   "or from another Mac or Windows device when Control other "
                   "devices is available.\"")
        # OpenAI's troubleshooting and set-up sections (read 30 September
        # 2026): a sign-out keeps the pairing, and the host's Settings,
        # Connections is where devices are managed
        signed_out = ("\"Signing out of ChatGPT turns off **Remote Control**, "
                      "but it doesn't remove your existing device "
                      "pairings.\"")
        # (v0.15.5, the readability reading: the step first, and OpenAI's
        # words after it, where they stood inside it)
        manage = ("(\"In the app on the host, use **Settings** > "
                  "**Connections** to manage connected devices.\", the same "
                  "page)")
        for text in (_install_openai_flat(), _privacy_openai()):
            assert another in text and signed_out in text
            assert manage in text
            assert ("look under Settings, Connections in the desktop app, "
                    "and remove any device paired there") in text
            assert "June 8, 2026" not in text
        assert "or on another computer paired with it" in _privacy_openai()
        # INSTALL quotes some of OpenAI's words and paraphrases others
        assert "in OpenAI's words" not in _flat("PRIVACY.md")
        # (v0.15.5, plans and readings: by the feature's name on OpenAI's
        # page, read on 19 November 2026; plans and readings 2: what it
        # needs is the guide's, a command of Codex's command line included)
        phones = _between(_privacy_openai(), "**Phones, through a connected "
                          "computer.**", "**Services for individuals.**")
        assert "Codex on mobile" in phones and "Terminal guide" in phones


# ---------------------------------------------------------------------------
# The disclosure's second round: Claude Code's routes say that it opens
# files by itself, the chat's conditions include computer use, and the
# private part of memos is described as Exegete's rule, not the AI's
# ---------------------------------------------------------------------------

# Anthropic's pages (code.claude.com/docs/en/permissions and
# /permission-modes, read 30 September 2026): Claude Code reads the folder
# it starts in without asking, and its read-only commands read outside it
CLAUDE_CODE_READS = "Claude Code opens files by itself"
HOSTS_SECTION = "Assistants that open files by themselves"
FILE_ACCESS = re.compile(r"\bopens? files (?:on your computer )?by "
                         r"(?:itself|themselves)\b")
PARTICIPANT_DATA = re.compile(r"\bparticipants?'? data\b", re.IGNORECASE)


def _route_units(text):
    """What a reader takes in as one piece: each row of a table, and the
    rest of each section between headings of level two or three."""
    units = []
    for section in re.split(r"\n(?=#{2,3} )", text):
        lines = section.splitlines()
        units.extend(line for line in lines if line.startswith("|"))
        units.append("\n".join(line for line in lines
                               if not line.startswith("|")))
    return [" ".join(unit.replace("\n>", " ").split()) for unit in units]


def _unwarned_claude_code_routes(text):
    """Pieces that name Claude Code and speak of participants' data but
    never say that it opens files by itself."""
    return [unit for unit in _route_units(text)
            if "Claude Code" in unit and PARTICIPANT_DATA.search(unit)
            and not FILE_ACCESS.search(unit)]


def _claude_code_section():
    return _between(_read("INSTALL.md"), "\n## Claude Code\n",
                    "## Claude Code with an Anthropic API key (Experimental)")


def _api_key_recipe():
    return _between(_read("INSTALL.md"),
                    "## Claude Code with an Anthropic API key (Experimental)",
                    "## LM Studio (fully local) (Experimental)")


def _claude_code_routes():
    install = _read("INSTALL.md")
    return {
        "INSTALL, the table, consumer plans": _between(
            install, "| **Claude consumer plans**", "\n"),
        "INSTALL, the table, commercial terms": _between(
            install, "| **Anthropic commercial-terms routes**", "\n"),
        "INSTALL, Claude Code": " ".join(_claude_code_section().split()),
        "INSTALL, the API-key recipe": " ".join(_api_key_recipe().split()),
        "README, other assistants": _between(
            _flat("README.md"), "**Other assistants.**", "**Updating.**"),
        "QUICKSTART, Claude Code": _between(
            _flat("QUICKSTART.md"),
            "### Claude Code instead of Claude Desktop",
            "## Installation steps"),
    }


class TestClaudeCodesRoutes:

    def test_every_claude_code_route_says_it_opens_files_by_itself(self):
        for where, text in _claude_code_routes().items():
            assert CLAUDE_CODE_READS in text, where
            assert HOSTS_SECTION in text or "Where your data goes" in text, \
                where
            # and what to use for participants' data instead
            assert "Claude Desktop's chat" in text, where

    def test_no_claude_code_route_is_labelled_for_participant_data_without_it(
            self):
        for name in ("README.md", "INSTALL.md", "QUICKSTART.md"):
            assert _unwarned_claude_code_routes(_read(name)) == [], name
        recipe = _claude_code_routes()["INSTALL, the API-key recipe"]
        assert "recommended for participant data" not in recipe
        assert "**4. Strict posture (optional).**" in recipe
        # (the judge, 6 October 2026: the facts, without a verdict on
        # the route; the recipe's opening gives the suggestion)
        assert ("These settings close side channels; they do not change "
                "what Claude Code reads by itself (step 2).") in recipe
        assert "make this route one for participants' data" not in recipe
        assert "The key changes the terms, not what Claude Code reads." \
            in recipe

    def test_the_route_check_would_notice(self):
        # The recipe as it stood, and a route labelled for participants'
        # data with no word on Claude Code's own reading
        old_recipe = (
            "## Claude Code with an Anthropic API key (Experimental)\n\n"
            "**4. Strict posture (optional, recommended for participant "
            "data).**\nClaude Code has side channels documented on its "
            "data-usage page.\n")
        assert _unwarned_claude_code_routes(old_recipe)
        row = ("| **Anthropic commercial-terms routes** (Claude Code with a "
               "Console API key) | Suited to participants' data. | "
               "PRIVACY.md |")
        assert _unwarned_claude_code_routes("## Routes\n\n" + row + "\n")
        # The rows as they stand now are not caught
        for where in ("INSTALL, the table, consumer plans",
                      "INSTALL, the table, commercial terms"):
            now = _claude_code_routes()[where]
            assert not _unwarned_claude_code_routes("## Routes\n\n" + now
                                                    + "\n"), where

    def test_the_steps_start_claude_code_in_a_folder_of_its_own(self):
        folder = "mkdir -p ~/claude-exegete && cd ~/claude-exegete"
        section = _claude_code_section()
        # (v0.15.2: one block makes the folder and adds Exegete there)
        assert folder in [b.strip().splitlines()[0]
                          for b in _blocks(section, "bash")]
        # made before Exegete is registered in it
        assert section.index(folder) < \
            section.index("claude mcp add exegete -- exegete")
        recipe = _api_key_recipe()
        # v0.14.2: the key, the server and Claude Code in one window, where
        # the key is set (test_v0142_docs.py pins the rest)
        assert _blocks(recipe, "bash")[0].strip().splitlines() == [
            folder, "read -rs ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY"]
        assert _blocks(recipe, "bash")[1].strip().splitlines() == [
            "claude mcp add exegete -- exegete", "claude"]
        routes = _claude_code_routes()
        for where in ("INSTALL, Claude Code", "INSTALL, the API-key recipe"):
            assert ("Claude Code offers a server added this way only in the "
                    "folder where it was added") in routes[where], where
        for words in (
                "It reads the folder it starts in without asking, and its "
                "read-only commands (such as `cat`, `grep` and `find`) read "
                "outside that folder without asking too, in every mode, "
                "unless a setting that blocks such reads is on.",
                # (the owner, 1 October 2026: the warning, with
                # suggestions, in place of "never start it"; v0.15.5, the
                # readability reading: the places a sentence of their own)
                "So a real study kept on the same computer is within its "
                "reach even while you practise, and Exegete's list of "
                "projects tells it where it is. Started in your home folder "
                "(where a new Terminal window opens), Documents, your "
                "projects folder or a study's folder, it reads that study "
                "without asking. If that matters for a study, you could "
                "keep practice projects in a folder of their own, or work on "
                "that study with an assistant without file access of its "
                "own, such as Claude Desktop's chat with the extension,",
                # v0.14.2: and its file tools in auto mode
                "it does not stop its read-only commands reading them, or "
                "its file tools in auto mode."):
            assert words in routes["INSTALL, Claude Code"], words
        # (v0.15.5, the readability reading: what step 2 already says of a
        # new window and the folder Claude Code reads cut, the places, the
        # reason and the empty folder's limit kept)
        for words in (
                "Started in your home folder, Documents, your projects "
                "folder or a folder that holds a study, Claude Code would "
                "read your studies from the start, which is why these steps "
                "go to the empty folder first.",
                "The empty folder does not stop its read-only commands "
                "reading your studies, or its file tools in auto mode.",
                "A new Terminal window opens in your home folder, which "
                "Claude Code would read without asking"):
            assert words in routes["INSTALL, the API-key recipe"], words
        for text in routes.values():
            assert "never start" not in text.lower()
        assert "Never start it in your home folder, your projects folder " \
               "or a study's folder;" not in routes["INSTALL, Claude Code"]

    def test_privacy_says_the_terms_do_not_change_what_it_reads(self):
        privacy = _flat("PRIVACY.md")
        # v0.15.2: told once, for every rung, at the top of the governance
        # options, and pointed to from the rungs that suggest the chat
        intro = _between(privacy, "## Your governance options",
                         "### Rung 1:")
        assert ("On every rung, Claude Code opens files by itself, outside "
                "Exegete, and the terms do not change what it reads "
                "(\"Assistants that open files by themselves\").") in intro
        rung_two = _between(privacy, "### Rung 2:", "### Rung 3:")
        # (v0.15.3, the readability reading: a sentence of its own)
        assert ("For participants' data under commercial terms, rung 3 says "
                "what this project suggests.") in rung_two
        rung_three = _between(privacy, "### Rung 3:", "### Rung 4:")
        assert ("Claude Desktop's chat with Exegete under that account"
                in rung_three)
        hosts = _privacy_hosts()
        assert "With Claude Code or Cowork, keep your projects out of " \
               "their folders, as above." not in hosts
        # (v0.15.4, PRIVACY read whole: said in Claude Code's own entry,
        # where "For participants' data" repeated it)
        assert ("empty folder of its own, as the Terminal guide's steps use, "
                "keeps your projects out of that folder, but does not stop "
                "its read-only commands reading them") in hosts


# Anthropic's article on computer use (read 30 September 2026)
COMPUTER_USE = ("<https://support.claude.com/en/articles/14128542-let-claude-"
                "use-your-computer-in-cowork>")
# "never shown to the AI" said of the private part of a memo, without
# saying that it is Exegete's rule
UNQUALIFIED_PRIVATE_PART = re.compile(
    r"\bnever (?:shown|sent|passed) to the AI\b(?! through Exegete)")


class TestTheSmallerPoints:

    def test_the_chats_conditions_name_computer_use(self):
        chat = [bullet for bullet in re.split(r" - (?=\*\*)", _privacy_hosts())
                if bullet.startswith("**Claude Desktop's chat")]
        assert len(chat) == 1
        for words in (
                # (v0.15.4, the readability reading: a list)
                "There are three exceptions:",
                # (v0.15.3: Anthropic's page, read again, moved the switch
                # and added the Ultra plan)
                "(the \"Enable computer use\" toggle, in Settings, "
                "Capabilities, or Settings, System, under This computer)",
                "\"It can work in your browser, open files, and run your dev "
                "tools automatically\"",
                "\"Claude asks for your permission before accessing each "
                "application.\"",
                COMPUTER_USE,
                "\"Computer use: In beta on Pro, Max, and Ultra plans, Claude "
                "can use apps on your computer directly by clicking, typing, "
                "and navigating your screen.\"",
                "With no other extension that reads files, computer use "
                "off, and no folder that holds your projects or transcripts "
                "connected (your home folder, Documents or a whole drive "
                "included), the assistant reaches your project only through "
                "Exegete."):
            assert words in chat[0], words
        # (v0.15.4, the readability reading: PRIVACY's mitigations point to
        # "Assistants that open files by themselves", whose summary gives the
        # conditions, rather than repeat them)
        for where, text in {"README": _readme_data(),
                            "INSTALL, step 3": _install_openai_flat(),
                            "PRIVACY, the summary of assistants": _between(
                                _flat("PRIVACY.md"),
                                "**For participants' data**, this project "
                                "suggests", "## Files Exegete keeps")
                            }.items():
            assert "computer use off" in text, where
        # v0.14.2, the README review: where the README gives the chat's
        # conditions in full, it gives PRIVACY.md's third one too, and
        # repeats the first two where the reader acts, at the one-click
        # check
        assert ("Claude reads a connected folder by itself, and another "
                "extension that reads files can reach your project too.") \
            in _readme_data()
        assert "You could also add no other extension that reads files." in \
            _readme_data()
        # (the owner's reading of 30 October: the heading without its flourish)
        one_click = _between(_flat("README.md"),
                             "### One click in Claude Desktop",
                             "### ChatGPT's desktop app and Codex (OpenAI)")
        # v0.14.2, the README rewritten to persuade: the checks after
        # installing joined the one list before participants' data, which
        # the one-click route points to; "Trusted folders" belongs to the
        # version of Claude in which chat and Cowork are one conversation
        # (Anthropic's page, read 1 October 2026)
        # v0.14.2, the README's first round of checks: a link to the five
        # checks, as the last of the checks after installing
        # v0.15.2, the opening texts: the check's paragraph ends with it
        # (the lead's reading of 29 October: the checks help, as the
        # assistants table's hedge says)
        assert ("Before you use participants' data, go through [the five "
                "checks](https://github.com/nicotem/exegete#where-your-data-"
                "goes), which help keep your files out of Claude's reach and "
                "switch training off.") in one_click
        assert ("Connected folders may be listed under \"Trusted "
                "folders\"") in _readme_data()
        assert "also check two things" not in one_click
        # "Trusted folders" is Anthropic's word, as PRIVACY.md quotes it
        assert "Folders you gave Cowork access to are listed under Trusted " \
               "folders." in _privacy_hosts()

    def test_the_private_part_is_described_as_exegetes_rule(self):
        for name in _shipped_documents():
            assert not UNQUALIFIED_PRIVATE_PART.search(_flat(name)), name
        for name in ("TOOLS.md", "AI_CODING_GUIDE.md"):
            text = _flat(name)
            # (v0.15.2: the private part "never reaches the assistant",
            # in each document's own grammar; then, in a sentence of its
            # own, what an assistant that opens the files itself reads)
            assert "never reaches the assistant through Exegete" in text, \
                name
            assert ("assistant that opens a project's files by itself"
                    in text), name
            assert "reads every memo whole" in text, name
            assert HOSTS_SECTION in text, name

    def test_the_private_part_check_would_notice(self):
        # The two sentences as they stood
        for old in ("`#####` private memo sections are never shown to the "
                    "AI, reads follow QualCoder's per-coder visibility",
                    "(QualCoder 4.0's private-note convention) is never "
                    "shown to the AI and survives AI memo writes"):
            assert UNQUALIFIED_PRIVATE_PART.search(old), old
        assert not UNQUALIFIED_PRIVATE_PART.search(
            "is never sent to the AI through Exegete (an assistant that "
            "opens a project's files by itself reads every memo whole")

    def test_openais_route_says_its_reads_first_and_windows_in_full(self):
        install = _install_openai_flat()
        # (the owner, 1 October 2026: the suggestion with its reason)
        # (the judge, 1 October 2026: an alternative, not a purpose)
        box = ("Codex reads files on your computer by itself, so for "
               "participants' data this project suggests an assistant with "
               "no file access of its own, such as Claude Desktop's chat. "
               + CODEX_SETTING + ". Step 3 says more.")
        assert box in install
        assert install.index(box) < \
            install.index("**Which OpenAI apps can use Exegete.**")
        windows = ("on Windows, at least everything in your home folder but "
                   "a few folders that hold keys")
        assert f"({windows})" in install
        changelog = _flat("CHANGELOG.md")
        entry_0141 = changelog[changelog.index("## [0.14.1-alpha]"):
                               changelog.index("## [0.14.0-alpha]")]
        assert ("on Windows at least everything in the home folder but a "
                "few folders that hold keys") in entry_0141
        for name in SHIPPED_TEXTS:
            text = _flat(name)
            for gone in ("at least the home folder)",
                         "at least your home folder)", "looking through",
                         "look through a study"):
                assert gone not in text, (name, gone)

    def test_privacy_opens_with_it_and_lm_studio_is_exact(self):
        # (v0.15.4: the list "What stays local, always" went into "Files
        # Exegete keeps on your computer")
        opening = _between(_flat("PRIVACY.md"), "## How your data flows",
                           "**Error answers and Exegete's log.**")
        assert ("An assistant that opens files by itself can send more, "
                "outside Exegete: \"Assistants that open files by "
                "themselves\", below, says which assistants do, and what to "
                "use for participants' data.") in opening
        hosts = _privacy_hosts()
        assert "that comes with LM Studio" not in hosts
        for words in ("LM Studio's JavaScript sandbox plugin, which LM Studio "
                      "publishes and which is switched on chat by chat,",
                      # (v0.15.4, the readability reading: two sentences,
                      # "them" named)
                      "LM Studio's pages do not say whether its commands "
                      "stop at that folder, so given a study's folder, or a "
                      "folder that holds one, it may read and change the "
                      "study. This project suggests keeping studies out of "
                      "the folder you give it."):
            assert words in hosts, words

    def test_no_text_assumes_participants_data_goes_to_openai(self):
        data = _readme_data()
        assert "Do one of the two before you use participant data" not in data
        assert "So delete those session files after work on participant " \
               "data" not in _privacy_openai()
