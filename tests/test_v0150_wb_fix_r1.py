# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.0, the whole-branch review, round 1: what its fixes pin that no
other test file holds.

1. The removals announced in 0.14 for v0.15 come in v0.15.1 (ruling 70):
   every deprecation sentence Exegete serves says so, and so do the
   documents; the README's "What comes next" lists v0.15.1 and v0.15.2.
2. The names list's deprecation leads with the file itself, which every
   researcher can read without sending it anywhere, before QualCoder's
   dialog.
3. Claude Code's limits as they are since its version 2.1.296, in the
   README, INSTALL.md, the CHANGELOG and the repository's CLAUDE.md, with
   INSTALL's figures as measured on Python 3.13.
4. The CHANGELOG's entry for v0.15.0 is one account: an opening, an
   "Upgrading from 0.14.3" part, one count of tools, one size of the
   brief, the maintainer's decisions, the removals' new release.
5. The documents' other points: the lock file's refusal is not
   QualCoder's alone, the kept preview texts are among what stays on the
   computer, where the settings are, the departure on hidden coder names
   named, and no text presumes QualCoder where the review found one.

The fixes in code carry their tests beside the pieces they touch:
tests/test_v0150_read_once.py (the kept texts' folder in the log, Time
Machine asked again), tests/test_v0150_older_projects.py (the way on
without QualCoder, a value from v14), tests/test_v0150_renames_tools.py
(help under the new names) and tests/test_v0150_coder_name_settings.py
(the AI names refused at creation).
"""

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

import exegete.server as server  # noqa: E402
from tool_counts import FULL_TOOLS  # noqa: E402
# the documents round a size to two significant figures (v0.15.2)
from test_v0151_facts import SIZE_TOLERANCE  # noqa: E402

# Every deprecation sentence Exegete serves
DEPRECATIONS = sorted(name for name in dir(server)
                      if name.startswith("DEPRECATED_")
                      and isinstance(getattr(server, name), str))
DOCUMENTS = ("README.md", "TOOLS.md", "PRIVACY.md", "INSTALL.md",
             "AI_CODING_GUIDE.md", "QUICKSTART.md")
# A release number of the v0.15 series without its third part
BARE_V015 = re.compile(r"v?0\.15(?![.\d])")


def _read(name):
    return (REPO / name).read_text(encoding="utf-8")


def _flat(text):
    return " ".join(text.split())


def _unreleased():
    text = _read("CHANGELOG.md")
    return text[text.index("## [0.15.0-alpha]"):text.index("## [0.14.3-alpha]")]


def _served(mode):
    server._apply_toolset(mode)
    try:
        return {t.name: t.description or ""
                for t in asyncio.run(server.mcp.list_tools())}
    finally:
        server._apply_toolset("full")


# ===========================================================================
# 1. The removals in v0.15.1
# ===========================================================================

class TestTheRemovalsInV0151:

    def test_no_deprecation_sentence_is_left(self):
        # 12 since read_pseudonym_list, and its sentence, were removed in
        # v0.15.0 (the files design, piece 5); 11 since v0.15.1 accepts
        # and ignores create_backup, import_text_file's false included
        # (removed in v0.15.5: tests/test_v0155_retired_names.py); 7
        # since v0.15.1 removed
        # three tools and four help topics, as announced, with their
        # sentences (tests/test_v0151_removed_tools.py); 6 since the
        # REFI-QDA export, kept, names its known faults under a name of
        # its own, REFI_EXPORT_KNOWN_FAULTS, no longer a deprecation
        # (tests/test_v0151_refi_known_faults.py); 3 since v0.15.1 removed
        # cascade, owner and search_memo, as announced, with their
        # sentences (tests/test_v0151_removed_arguments.py); 1 since it
        # removed attributes on journal entries and the rename back
        # recognised from backups
        # (tests/test_v0151_journal_and_rename_back.py); none since it
        # removed the overlap policy qualcoder_edit_parity
        # (tests/test_v0151_one_overlap_policy.py), the last of them
        assert DEPRECATIONS == [], DEPRECATIONS
        assert "DEPRECATED_IMPORT_SKIP_BACKUP" not in DEPRECATIONS
        assert "DEPRECATED_REFI_EXPORT" not in DEPRECATIONS
        assert "DEPRECATED_PSEUDONYM_LIST" not in DEPRECATIONS
        for gone in ("DEPRECATED_CODE_REPORT", "DEPRECATED_CLEANUP",
                     "DEPRECATED_MERGE_PROPOSALS", "DEPRECATED_HELP_TOPICS",
                     "DEPRECATED_CASCADE", "DEPRECATED_OWNER",
                     "DEPRECATED_MEMO_SEARCH",
                     "DEPRECATED_JOURNAL_ATTRIBUTES",
                     "DEPRECATED_RENAME_BACK", "DEPRECATED_EDIT_PARITY"):
            assert not hasattr(server, gone), gone

    def test_the_refi_export_is_kept_and_its_faults_fixed(self):
        """The owner's decision of 20 October 2026 (ruling 85, item 2): the
        REFI-QDA export stays, to be fixed. Its sentence named its known
        faults, under a name of its own from v0.15.1,
        REFI_EXPORT_KNOWN_FAULTS, until the piece that fixed it, v0.15.3's
        (tests/test_v0153_refi_fixed.py): the sentence is gone, and the
        description announces no removal."""
        assert not hasattr(server, "REFI_EXPORT_KNOWN_FAULTS")
        description = server.mcp._tool_manager._tools[
            "export_refi_qda"].description
        assert "Deprecated" not in description
        assert "Known faults" not in description
        assert not BARE_V015.search(description)

    @pytest.mark.parametrize("mode", ["full", "core"])
    def test_no_served_description_names_v015_alone(self, mode):
        for tool, description in _served(mode).items():
            assert not BARE_V015.search(description), tool
            if "Deprecated" in description:
                assert "removed in v0.15.1" in description, tool

    @pytest.mark.parametrize("name", DOCUMENTS)
    def test_no_document_names_v015_alone(self, name):
        found = [m.group(0) for m in BARE_V015.finditer(_read(name))]
        assert found == [], name

    def test_what_comes_next_lists_v0152_to_v0154(self):
        """The owner's decisions of 20 October 2026 (ruling 85): the
        safety net in two releases, undo in the second (the sprint moved
        it whole to v0.15.2), method with the earlier tool names and the
        ignored backup option; the REFI-QDA export kept. His form of 27
        October (ruling 105): coding sessions kept with their project in
        a v0.15.3 of their own, method in v0.15.4. The plan of 3 November
        (ruling 115): coding sessions in v0.15.4, method in v0.15.5 (the
        releases themselves are held to scripts/release_plan.py by the
        facts check)."""
        readme = _flat(_read("README.md"))
        nxt = readme[readme.index("## What comes next"):]
        nxt = nxt[:nxt.index("## ", 5)]
        items = {item.split(",")[0].split(":")[0]: item
                 for item in nxt.split(" - ")[1:]}
        # v0.15.1's release preparation: its own item goes once it is
        # released; what it brought is in the CHANGELOG's entry. So does
        # v0.15.2's, whose preparation moved the occurrences choice, the
        # REFI-QDA fix and Apple silicon to v0.15.3, the week having no
        # room for them; v0.15.3's, which brought those three with the
        # stricter checks on names; and v0.15.4's, which brought coding
        # sessions kept with their project
        assert list(items)[:3] == ["v0.15.5", "v0.16", "v0.17"]
        assert "v0.15.4" not in items
        assert "method" in items["v0.15.5"]
        assert "the earlier names of the two renamed tools" \
            in items["v0.15.5"]
        assert "backup option" in items["v0.15.5"]
        # the REFI-QDA export is kept (ruling 85, item 2): no removal
        # announced for it anywhere in the README
        assert "removed in 0.15" not in readme
        assert "being withdrawn" not in readme


# ===========================================================================
# 2. The names list's deprecation
# ===========================================================================

NAMES_LIST = (
    "Deprecated, removed in v0.15.1: the list stays in pseudonyms.json in "
    "the project folder, where the researcher can read it without sending "
    "it anywhere; QualCoder's Pseudonyms dialog (Manage Files) also shows "
    "it.")


# The sentence before this round
OLD_NAMES_LIST = (
    "Deprecated, removed in v0.15: QualCoder's Pseudonyms dialog (the "
    "button in Manage Files) shows this list without sending it anywhere.")


class TestTheNamesListsDeprecation:
    """This round led the names list's deprecation with pseudonyms.json;
    v0.15.0 then removed the tool rather than deprecate it (the files
    design, piece 5), so the sentence, in either form, is in no
    description, answer constant or document."""

    def test_the_sentence(self):
        assert not hasattr(server, "DEPRECATED_PSEUDONYM_LIST")
        assert "read_pseudonym_list" not in server.mcp.original_descriptions
        for name, description in _served("full").items():
            for sentence in (NAMES_LIST, OLD_NAMES_LIST):
                assert _flat(sentence) not in _flat(description), name

    def test_install_and_tools(self):
        install = _flat(_read("INSTALL.md"))
        tools = _flat(_read("TOOLS.md"))
        for text in (install, tools):
            assert "v0.15.1 removes it: the list stays in" not in text
            assert "The list stays in `pseudonyms.json`" not in text
            assert "shows the list without sending it anywhere" not in text
            assert "shows the same list without sending" not in text


# ===========================================================================
# 3. Claude Code's limits
# ===========================================================================

class TestClaudeCodesLimits:

    def test_install_says_them(self):
        # (v0.15.2: the Terminal guide's)
        install = _flat(_read("docs/installing-from-the-terminal.md"))
        assert ("Claude Code shows it (and keeps the first 4,096 characters "
                "of a server's opening text, 2,048 before its version "
                f"2.1.296; this one is {len(server.BRIEF_SHORT):,})"
                ) in install
        assert "keeps only the first 2,048 characters" not in install
        long = install[install.index(
            "**Long tool descriptions in Claude Code.**"):]
        long = long[:long.index("**", 45)]
        # (v0.15.3, the readability reading: the earlier limit a sentence
        # of its own, out of the page's brackets)
        for words in ("Claude Code keeps the first 4,096 characters of a "
                      "tool's description, or 16,384 for a tool it finds "
                      "through its tool search, which it uses by default",
                      "Before Claude Code 2.1.296, it kept 2,048.",
                      "`CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH` (version "
                      "2.1.280 or later) replaces both limits",
                      "not with `-e` on `claude mcp add`, which passes "
                      "settings to Exegete"):
            assert words in long, words

    def test_installs_figures_are_measured(self):
        """On every Python, which serves the same descriptions since
        0.15.5 (the owner's ruling of 17 November 2026; until then the
        figures were Python 3.13's, and this test ran there alone)."""
        served = _served("full")
        over = sorted(((len(d), name) for name, d in served.items()
                       if len(d) > 4096), reverse=True)
        assert len(served) == FULL_TOOLS
        install = _flat(_read("docs/installing-from-the-terminal.md"))
        # the count as a figure or a word, "Four" opening the sentence
        word = ("no", "one", "two", "three", "four", "five", "six", "seven",
                "eight", "nine")[len(over)]
        found = re.search(rf"\b(?:{len(over)}|(?i:{word})) of `full`'s "
                          rf"{len(served)} descriptions are longer than "
                          rf"4,096 characters \(([^)]*)\)", install)
        assert found, install
        # v0.15.2: each rounded, within five per cent of its length; the
        # exact lengths are in docs/snapshot/sizes.json
        said = {name: int(figure.replace(",", "")) for name, figure
                in re.findall(r"`(\w+)`, about ([\d,]+)", found.group(1))}
        lengths = {name: length for length, name in over}
        assert set(said) == set(lengths)
        for name, stated in said.items():
            assert abs(stated - lengths[name]) <= SIZE_TOLERANCE * lengths[
                name], (name, stated, lengths[name])
        longest, name = over[0]
        assert [n for length, n in over if length > 16384] == [name]
        assert (f"`{name}` is longer than 16,384, so its last part, its "
                f"sentence on the lock file included, is cut even through "
                f"tool search") in install

    def test_claude_md_and_the_cut_s_comment(self):
        claude = _flat(_read("CLAUDE.md"))
        assert ("Rules a model must not miss sit within a description's "
                "first 2,048 characters: Claude Code cut there before its "
                "version 2.1.296; it now keeps 4,096 (16,384 through tool "
                "search), and 2,048 is kept as a margin.") in claude
        assert "because Claude Code cuts there" not in claude
        cut = _read("tests/test_v0142_description_cut.py")
        assert "and 2,048 is kept\n# as a margin" in cut

    def test_the_changelog_says_them(self):
        entry = _flat(_unreleased())
        assert ("Exegete's opening text is now 2,034 characters, within the "
                "4,096 that Claude Code keeps from its version 2.1.296 "
                "(2,048 before).") in entry
        assert "within the 2,048 that Claude Code keeps" not in entry
        measured = entry[entry.index("### Measured"):]
        assert ("Claude Code now keeps 4,096 characters of a tool's "
                "description, and 16,384 through its tool search (2,048 "
                "before its version 2.1.296)") in measured


# ===========================================================================
# 4. The CHANGELOG's entry, one account
# ===========================================================================

class TestTheEntryIsOneAccount:

    def test_an_opening_before_the_first_section(self):
        entry = _unreleased()
        opening = entry[entry.index("\n\n"):entry.index("\n### ")]
        assert _flat(opening).startswith(
            "v0.15.0, the first of three v0.15 releases:")
        assert "The maintainer decided" in _flat(opening)

    def test_an_upgrading_part_first(self):
        entry = _unreleased()
        headings = re.findall(r"(?m)^### .*$", entry)
        assert headings[0] == "### Upgrading from 0.14.3"
        upgrading = _flat(entry[entry.index("### Upgrading from 0.14.3"):])
        upgrading = upgrading[:upgrading.index("### ", 5)]
        for words in ("**One tool set, `full`.**", "**Two tools renamed.**",
                      "**Exegete's backups.**",
                      "**The extension's folder for projects.**",
                      "**New settings, all optional**", "**Imports.**",
                      "**A write now refused.**",
                      # v0.15.0: all but read_pseudonym_list, removed
                      # now (the files design, piece 5)
                      "**Not in this release.** The removals announced in "
                      "0.14 for v0.15 (TOOLS.md names each), except "
                      "`read_pseudonym_list`, removed now (above), come in "
                      "v0.15.1"):
            assert words in upgrading, words
        # the earlier tool names in the renames' bullet, so it can be
        # used alone (whole-branch review, round 2; it kept them out)
        renames = upgrading[upgrading.index("**Two tools renamed.**"):]
        renames = renames[:renames.index("- **", 5)]
        # (the earlier names were removed in 0.15.5; the entry, a record,
        # keeps them)
        for old, new in (("analyze_for_coding", "start_coding_session"),
                         ("analyze_file_with_coding",
                          "read_file_with_codings")):
            assert f"`{old}` is now `{new}`" in renames, old

    def test_the_parts_follow_what_a_researcher_meets(self):
        # At the release preparation the entry became one account: the
        # pieces' sections merged by what a researcher meets, in the order
        # the lead asked for, with no "Changed:" or "Added:" pile
        entry = _unreleased()
        headings = re.findall(r"(?m)^### .*$", entry)
        assert headings == [
            "### Upgrading from 0.14.3",
            "### One tool set, two tools renamed, and the extension's "
            "folder for projects",
            "### Your coder name and the AI coder name",
            "### Not presuming that you use QualCoder",
            "### The names list, filled in on your computer, and what "
            "pseudonymisation is for",
            "### An import reads each document once, within a time for "
            "each call",
            "### The files Exegete keeps on your computer",
            "### Creating a project is no longer Experimental",
            "### Deprecated: the removals move to v0.15.1",
            "### The libraries the extension installs, brought up to date",
            "### For contributors",
            "### Measured"]
        texts = entry[entry.index("### Not presuming that you use QualCoder"):]
        texts = texts[:texts.index("\n### ")]
        assert len(re.findall(r"(?m)^#### ", texts)) == 11
        # no heading of the entry reads as a piece's own entry any more
        assert not re.findall(r"(?m)^#{3,4} (?:Changed|Added): ", entry)

    def test_one_count_and_one_size(self):
        entry = _flat(_unreleased())
        assert "78 tools (80" not in entry and "80 with" not in entry
        # 81 (83) since save_names_list (the files design, piece 4), 80
        # (82) since read_pseudonym_list was removed (piece 5)
        assert "80 tools (82 with the earlier names" in entry
        sizes = re.findall(r"about (1[23],\d00) characters", entry)
        # (0.15.0's figure, history: v0.15.2's opening texts, then the
        # brief's lines on undoing a change, took the brief further; TOOLS.md
        # gives the current figure)
        assert sizes == ["13,200"]
        assert "12,500" not in entry and "12,900" not in entry

    def test_the_maintainer_s_decisions(self):
        entry = _flat(_unreleased())
        assert "owner" not in entry
        assert entry.count("the maintainer's decision") >= 7

    def test_the_extension_s_change_first_in_measured(self):
        measured = _flat(_unreleased()[_unreleased().index("### Measured"):])
        assert "opt-in lifecycle" not in measured
        assert ("the `lifecycle` set's, the extension's default, 204,244 "
                "over 78") in measured
        # 1,242 since the second round (tests/test_v0150_wb_fix_r2.py),
        # 1,393 since get_current_project lists the files Exegete keeps
        # (the files design, piece 1), 1,544 since restore_backup says a
        # restore keeps the project's Exegete folder (piece 2), 1,501
        # since the descriptions that gave the lock file as QualCoder's
        # alone name both of its causes (tests/test_v0150_lock_wording.py),
        # 1,497 since its fix round 1 (the renames' "may miss a 4.0 window"),
        # 2,369 since prepare_names_list (the files design, piece 3),
        # 3,668 since save_names_list (piece 4), 3,690 since its fix
        # round 1 (the description names import_documents), 2,380 since
        # read_pseudonym_list was removed (piece 5)
        assert ("for most researchers, on the extension, the change is from "
                "`lifecycle` to `full`: 2,380 characters more") in measured
        # and the figure is the difference of the two the paragraph gives,
        # so a piece that moves `full` moves it too
        full = re.search(r"full = ([\d,]+) characters", measured)
        lifecycle = re.search(r"the extension's default, ([\d,]+) over 78",
                              measured)
        change = re.search(r"the change is from `lifecycle` to `full`: "
                           r"([\d,]+) characters more", measured)
        assert full and lifecycle and change
        figure = [int(m.group(1).replace(",", ""))
                  for m in (full, lifecycle, change)]
        assert figure[0] - figure[1] == figure[2]


# ===========================================================================
# 5. The documents' other points
# ===========================================================================

class TestTheDocumentsOtherPoints:

    def test_the_lock_file_is_not_qualcoder_s_alone(self):
        readme = _flat(_read("README.md"))
        assert ("**One program at a time.** If you also use QualCoder, close "
                "the project there before the assistant changes it.") in readme
        # (v0.15.2, the opening texts: the same two holders, reworded)
        assert ("refuses while the project's lock file is active, as it is "
                "while QualCoder 3.8.2 has the project open or another "
                "conversation using Exegete is writing to it") in readme
        tools = _flat(_read("TOOLS.md"))
        assert ("**writes are refused while the project's lock file is "
                "active** (QualCoder 3.8.2 has the project open, or another "
                "conversation using Exegete is writing to it)") in tools
        assert "writes are refused while QualCoder 3.x" not in tools
        brief = _flat(server.BRIEF_FULL)
        assert ("Exegete refuses to write while the project's lock file is "
                "active (QualCoder 3.8.2 has the project open, or another "
                "conversation is writing to it)") in brief

    def test_the_brief_s_two_steps_and_its_literature(self):
        brief = _flat(server.BRIEF_FULL)
        # v0.15.0, the files design, piece 4: and saving the names list;
        # v0.15.2: and undoing a change
        assert ("restoring or pruning backups, undoing a change, "
                "pseudonymising a file, importing documents, saving the "
                "names list and correcting the researcher's coder name take "
                "two steps") in brief
        assert ("gives methods notes and three ways to prompt, two of them "
                "published") in brief
        assert "some published approaches" not in brief

    def test_what_stays_on_your_computer(self):
        readme = _flat(_read("README.md"))
        stays = readme[readme.index("**What stays on your computer**"):]
        stays = stays[:stays.index("## Start here")]
        # (v0.15.2, the opening texts: the list's items end without a
        # semicolon)
        # (the readability reading: how long, said in words: until the
        # import, or a while if none follows, PRIVACY.md giving the time)
        # (the fix round: the whole texts, names not yet replaced, and how
        # long, since "a while" can be days: the first start or import
        # after their hour, kept_texts.ENTRY_LIFETIME, in
        # tests/test_v0152_opening_texts.py)
        # (the second fix round: the time given exactly, 65 minutes, as
        # the reader acts on it; that test holds it to the constant)
        assert ("- the whole texts an import's preview read, before names "
                "are replaced, kept in Exegete's own folder until the "
                "import, or else until Exegete starts or imports again "
                "after 65 minutes, which can be days") in stays

    def test_where_the_settings_are(self):
        # v0.15.1, the small corrections: the restart a change there needs
        # sits between the two places (tests/test_v0151_small_corrections.py)
        readme = _flat(_read("README.md"))
        # (v0.15.2, the opening texts: the switch by its title, and the
        # restart said between the two places)
        # (the readability reading: the restart and the other routes a
        # sentence each)
        assert ("In Claude Desktop, both names and the switch \"I use "
                "QualCoder on this computer\" are in Settings, Extensions, "
                "Exegete. After changing one, quit Claude Desktop and open it "
                "again. Elsewhere, see [the Terminal guide](https://github."
                "com/nicotem/exegete/blob/main/docs/installing-from-the-"
                "terminal.md#environment-variables-exegete-reads)") in readme
        # (v0.15.2, the merge onto the integration branch: the variables
        # that set the two names elsewhere are the Terminal guide's)

    def test_the_hidden_name_s_departure_is_named(self):
        tools = _flat(_read("TOOLS.md"))
        assert ("keeping whether it is hidden. This departs from QualCoder, "
                "whose Rename, and whose opening of a project, make its "
                "current coder visible: Exegete changes no coder's "
                "visibility anywhere, so a hidden name stays hidden, with "
                "the researcher's codings under it, until QualCoder opens "
                "the project; the preview says when the name is hidden."
                ) in tools
        entry = _flat(_unreleased())
        assert ("This departs from QualCoder, whose Rename, and whose "
                "opening of a project, make its current coder visible"
                ) in entry

    def test_no_text_the_review_named_sends_the_reader_to_qualcoder(self):
        readme = _flat(_read("README.md"))
        tools = _flat(_read("TOOLS.md"))
        for gone, text in (
                ("get QualCoder from the start", readme),
                ("a document imported in QualCoder or brought in", readme),
                ("nesting an existing code under another is done in "
                 "QualCoder", readme),
                ("Nesting an existing code under another code is done in "
                 "QualCoder", tools),
                ("which is done in QualCoder", tools),
                ("If you want a file under your own name in QualCoder", tools),
                # (v0.15.3's release preparation: "What comes next" gives
                # no plan for nesting a code)
                ("gives the plans", tools), ("gives the plans", readme)):
            assert gone not in text, gone
        # (v0.15.3: said as what Exegete does not do, with the plans'
        # place, and no promise, as docs/WRITING.md asks)
        # (its release preparation: "What comes next" gives no plan for
        # it, so the pointer says that it is not listed there)
        assert ("Exegete does not nest an existing code under another code, "
                "and the README's [\"What comes next\"]"
                "(https://github.com/nicotem/exegete#what-comes-next) does "
                "not list it. QualCoder, if you use it, can.") in tools
        # (v0.15.5: an undo, a restore and a pseudonymisation run with
        # rewrite_memos across the whole project can change an entry, so
        # the line names them; tests/test_v0155_session_record.py)
        assert ("Exegete cannot change or delete an existing entry, except "
                "by an undo, by restoring a backup, or in a pseudonymisation "
                "run with `rewrite_memos` across the whole project, which "
                "rewrites the names in it and gives it the run's date: "
                "QualCoder, if you use it, can") in tools

    def test_quickstart_shows_the_coder_name_line(self):
        quick = _read("QUICKSTART.md")
        assert '"EXEGETE_CODER_NAME": "Your name"' in quick
