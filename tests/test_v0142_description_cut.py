# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.14.2: the rules a model must not miss, within Claude Code's cut.

Claude Code keeps only the first 2,048 characters of each tool
description, and of the server's opening text, and tells the model
nothing about the rest. In v0.14.1, 30 of the 73 descriptions were
longer, and some of the rules a model must not miss sat past the cut
(measured on 3.13.5; 3.10 to 3.12 had more past it): start_coding_session's
judgement of requests (from character 3,489), the preview-then-confirm
paragraphs of merge_codes and prune_backups, the refusal while QualCoder
has the project open in five write tools, the private-note refusal in
create_code and record_suggestions, delete_coding's two guards.

v0.14.2 moves those rules into the first 2,048 characters WORD FOR
WORD: paragraphs (and, in two places, a sentence or a list item) change
places, nothing is reworded and nothing is shortened; the shortening is
v0.15's. What this file pins:

- every rule listed below sits wholly within the first 2,048 characters
  of every description that carries it, in every tool set (full and
  core; lifecycle too until 0.15.0), on the interpreter running the
  suite (until 0.15.5, 3.10 to 3.12 kept a docstring's indentation, so
  the same rule sat further in there; since then every Python serves
  the same descriptions);
- the rules that do not fit are listed, each with its reason, and are
  checked to be past the cut, so the list cannot rot;
- which tools carry each rule, so a rule dropped from a tool is seen;
- the opening text fits;
- record_suggestions' entry for `dictated` ends within the first 4,096
  characters, which Claude Code keeps today (v0.15.5), and so does
  compare_coders' entry for `passages`;
- the fourteen descriptions this release reordered, each with a rule
  now before the text it was moved past, as the CHANGELOG says. (Until
  v0.15.2 every description was also held to the words it served, by a
  fingerprint of each; the snapshot replaced them: docs/snapshot/ holds
  every description as Exegete serves it, and
  tests/test_served_texts.py fails when the code differs from it.)

A rule is named by its first words and, where it ends before its
paragraph does, its last words ("." for the end of its sentence); the
words are matched across line breaks and indentation.
"""

import asyncio
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import exegete.server as server  # noqa: E402

# Rules a model must not miss sit within a description's first 2,048
# characters: Claude Code cut there from its version 2.1.84 until 2.1.296;
# it now keeps 4,096 (16,384 through its tool search), and 2,048 is kept
# as a margin (whole-branch review of v0.15.0, round 1)
CUT = 2048

# Claude Code keeps the first 4,096 characters of a tool description
# today. record_suggestions' entry for `dictated`, which a model reads
# whole before it sets the flag, ends within them in every tool set
# (v0.15.5); a host that keeps 2,048 gets none of it until the
# descriptions are shortened. The entry's first and last words
KEPT = 4096
DICTATED_ENTRY = ("dictated (bool, default false):",
                  "then record it again in a new coding session.")
# compare_coders' entry for `passages`, which a model reads whole before it
# sets the flag, ends within them too (v0.15.5), though the description
# passes them; compare_coders is served in `full` alone
PASSAGES_ENTRY = ("passages: List the passages where the two sides differ",
                  "for when the researcher wants to read them (default false)")

# name: (kind, first words, last words, or None for the end of the
# paragraph, or "." for the end of the sentence)
RULES = {
    # Shared by many tools
    # v0.15.0 (not presuming QualCoder, piece 5): one sentence, which
    # names both causes of the lock file and the signs of a 4.0 window
    "qualcoder_open_refusal": (
        "safety", "Refused while the project's lock file is active",
        "ask the researcher before writing."),
    "private_note_marker": (
        "refusal", "Text containing '#####', QualCoder's private-note "
        "marker, is refused", None),
    "preview_then_confirm": ("approval", "Two-step by design.", None),
    "override_guards": (
        "safety", "Two guards, each with an explicit override the "
        "researcher must ask for:", "both refusals come back in one response."),
    "hidden_coder_override": (
        "safety", "Coder visibility (in a project that hides some coders' "
        "work)", None),
    "close_qualcoder_40_before_renaming": (
        "safety", "QualCoder 4.0 writes no lock file, so Exegete "
        "may miss a 4.0 window", None),
    "relay_position_safety_warning": (
        "safety", "contains `position_safety_warning`", "."),
    # Grounding and the judgement of requests
    "grounding_read": (
        "grounding", "Grounding: when you report from or code this text",
        None),
    "grounding_record": (
        "grounding", "Grounding: reasoning states, in a sentence or two",
        None),
    # (the served texts' second batch moved the first words of eight
    # rules out of capitals, or into the researcher's name; the rules and
    # their carriers are the same)
    "grounding_propose": ("grounding", "Grounding (inductive coding):",
                          None),
    # ("Grounding rules (every analysis tool expects these):" until
    # v0.15.5's new brief)
    "grounding_rules": (
        "grounding", "Grounding (every analysis tool expects this):",
        "whatever it says."),
    "methodological_judgement": (
        "judgement", "Methodological judgement: before acting on a request",
        "the researcher asks to see."),
    "not_intercoder_reliability": (
        "grounding", "Comparing a person with the AI:", None),
    "report_both_kappas": ("grounding", "Two kappas, both always present",
                           None),
    "not_qualcoder_cooccurrence": (
        "grounding", "Its counts differ from QualCoder's Code co-occurrence "
        "report", None),
    "reading_and_code": ("grounding", "Reading and code:", None),
    "reread_after_run": (
        "grounding", "After the run, re-read the file before any further "
        "coding", None),
    # The coding loop's approvals
    "three_questions": (
        "approval", "Before calling, ask the researcher three things", None),
    "coding_workflow_approval": (
        "approval", "Workflow: read each file and record suggestions", None),
    "session_pairings": ("approval", "Span style: as the instruction says",
                         None),
    "suggestion_pairings": (
        "approval", "Span style: as the session's instruction says", None),
    "approved_only": (
        "approval", "It writes to the database: this is the step that "
        "changes the researcher's project",
        None),
    "decide_again": ("approval", "Only pending suggestions are editable.",
                     None),
    "approve_on_the_users_word": (
        "approval", "Use this to record the researcher's decisions", None),
    "proposal_workflow_approval": (
        "approval", "Workflow: start_coding_session creates a session", None),
    "ask_for_the_coder_name": (
        "approval", "Covers codings, annotations, journal entries", None),
    "researchers_coder_name": ("approval", "The researcher's coder name:",
                               None),
    # v0.15.5: turning the reading labels off or on is the researcher's
    # choice
    "labels_on_the_researchers_word": (
        "approval", "Call it only when the researcher asks", "."),
    # Writes, destructive tools and QualCoder being open
    "qualcoder_open_stop": ("safety", "In use: if `qualcoder_open` is true",
                            None),
    # apply_codings' own wording of the refusal ("Writes are refused
    # while QualCoder has the project open ... then retry.") became, in
    # v0.15.0 (not presuming QualCoder, piece 5), the write tools'
    # sentence: qualcoder_open_refusal, whose carriers now include it
    "apply_other_project_refused": (
        "refusal", "The session must belong to the project open now",
        "is refused."),
    "relay_open_warning": (
        "safety", "The result may include a `warning`; relay it.", None),
    "where_the_next_write_lands": (
        "safety", "QualCoder 4.0 detection is best-effort", None),
    "open_signals": (
        "safety", "Also reports whether another program may have this "
        "project open", None),
    "work_on_a_copy": (
        "safety", "Importing into a project in the workspace", None),
    "no_path_back_from_numeric": (
        "safety", "There is no path back from numeric data",
        "so choose carefully."),
    "sub_code_branch_approval": (
        "approval", "Sub-codes (projects with schema v16 or newer): "
        "deleting a code", "Review the preview before confirming."),
    "category_merge_destructive": (
        "approval", "It deletes the source category: preview first, then "
        "confirm.", None),
    "prune_destructive": ("approval", "It removes recovery points: preview "
                          "first, then execute", None),
    "prune_safety_rules": ("safety", "Safety rules:", None),
    "restore_replaces_state": (
        "safety", "This replaces the project as it is now", None),
    # Pseudonymisation
    "rewrites_source_text": ("safety", "It rewrites the file's stored text",
                             None),
    "relay_preview_residue": (
        "approval", "Preview first, relay the counts, the collisions and "
        "the residue", None),
    "only_mapped_names": (
        "safety", "Deterministic and rule-based. Only the names in the "
        "mapping", None),
    "still_personal_data": (
        "safety", "Pseudonymised data is still personal data", None),
    "names_left_unrewritten": (
        "safety", "What this does not rewrite, so the names remain there",
        None),
    "backup_keeps_real_names": (
        "safety", "The backup keeps the real names", None),
    "shared_name": ("safety", "Two people who share a name", None),
}

# Which tools carry each rule, in the full set (every tool)
CARRIERS = {
    "qualcoder_open_refusal": {
        "add_annotation", "add_journal_entry", "add_to_setting_document",
        "apply_codings",
        "create_attribute_type",
        "create_case", "create_category", "create_code",
        "create_proposed_codes", "delete_annotation", "delete_category",
        "delete_code", "delete_coding", "import_text_file",
        "link_file_to_case", "merge_category", "merge_codes",
        "move_category", "move_code_to_category", "pseudonymise_source",
        "recolor_code", "rename_case", "rename_category", "rename_code",
        "rename_file", "set_attribute", "set_memo", "undo_changes",
        "update_annotation"},
    "private_note_marker": {
        "add_annotation", "add_journal_entry", "apply_codings",
        "create_attribute_type", "create_case", "create_category",
        "create_code", "create_proposed_codes", "import_text_file",
        "propose_codes", "record_suggestions", "set_memo",
        "update_annotation", "update_proposal"},
    "preview_then_confirm": {
        "delete_category", "delete_code", "merge_category", "merge_codes",
        "prune_backups", "pseudonymise_source", "restore_backup"},
    "override_guards": {"delete_annotation", "delete_coding"},
    "hidden_coder_override": {"set_memo", "update_annotation"},
    "close_qualcoder_40_before_renaming": {"rename_case", "rename_file"},
    "relay_position_safety_warning": {
        "add_annotation", "read_file_with_codings", "apply_codings",
        "edit_suggestion", "propose_codes", "record_suggestions"},
    "grounding_read": {"read_file_with_codings"},
    "grounding_record": {"record_suggestions"},
    "grounding_propose": {"propose_codes"},
    "grounding_rules": {"start_coding_session"},
    "methodological_judgement": {"start_coding_session"},
    "not_intercoder_reliability": {"compare_coders"},
    "report_both_kappas": {"compare_coders"},
    "not_qualcoder_cooccurrence": {"find_cooccurring_codes"},
    "reading_and_code": {"edit_suggestion"},
    "reread_after_run": {"pseudonymise_source"},
    "three_questions": {"start_coding_session"},
    "coding_workflow_approval": {"start_coding_session"},
    "session_pairings": {"start_coding_session"},
    "suggestion_pairings": {"record_suggestions"},
    "approved_only": {"apply_codings"},
    "decide_again": {"edit_suggestion"},
    "approve_on_the_users_word": {"update_suggestion_status"},
    "proposal_workflow_approval": {"propose_codes"},
    "ask_for_the_coder_name": {"set_project_ai_coder_name"},
    "researchers_coder_name": {"create_project"},
    "labels_on_the_researchers_word": {"set_project_reading_labels"},
    "qualcoder_open_stop": {"start_coding_session"},
    "apply_other_project_refused": {"apply_codings"},
    "relay_open_warning": {"select_project"},
    "where_the_next_write_lands": {"select_project"},
    "open_signals": {"get_current_project"},
    "work_on_a_copy": {"import_text_file"},
    "no_path_back_from_numeric": {"create_attribute_type"},
    "sub_code_branch_approval": {"delete_code"},
    "category_merge_destructive": {"merge_category"},
    "prune_destructive": {"prune_backups"},
    "prune_safety_rules": {"prune_backups"},
    "restore_replaces_state": {"restore_backup"},
    "rewrites_source_text": {"pseudonymise_source"},
    "relay_preview_residue": {"pseudonymise_source"},
    "only_mapped_names": {"pseudonymise_source"},
    "still_personal_data": {"pseudonymise_source"},
    "names_left_unrewritten": {"pseudonymise_source"},
    "backup_keeps_real_names": {"pseudonymise_source"},
    "shared_name": {"pseudonymise_source"},
}

# What does not fit, and why. Moving words and nothing else, the first
# 2,048 characters of these two descriptions cannot hold every rule
# they carry: start_coding_session's grounding rules (1,394 characters)
# and judgement of requests (1,245) were 2,641 together, and since
# v0.15.5's new brief are 3,864 (2,949 and 915), and ten of
# pseudonymise_source's paragraphs are rules. The ones placed first are
# the ones no other text gives the model. The rest reach the model
# another way, named in each reason, and v0.15's shorter descriptions
# are where they return.
LEFT_PAST_THE_CUT = {
    ("start_coding_session", "grounding_rules"):
        "does not fit beside the judgement of requests; the short "
        "grounding rules sit within the cut of the three tools that read, "
        "record and propose (read_file_with_codings, record_suggestions, "
        "propose_codes), and the opening text names them; one sentence, "
        "where the participant is unsure or contradicts themselves, is in "
        "none of those and reaches Claude Code only through read_brief, "
        "whose answer carries the grounding rules whole",
    ("start_coding_session", "coding_workflow_approval"):
        "update_suggestion_status says within its cut to approve only "
        "what the user confirmed; the opening text and this tool's answer "
        "say the same",
    ("start_coding_session", "qualcoder_open_stop"):
        "the answer carries qualcoder_open and, when it is true, "
        "action_required, which names both causes of the lock file and "
        "asks the researcher to close the project in QualCoder or to wait "
        "a moment",
    ("start_coding_session", "session_pairings"):
        "record_suggestions, where a pairing is recorded, carries its "
        "own rule on pairings within its cut",
    ("pseudonymise_source", "qualcoder_open_refusal"):
        "the lock gate refuses the write while the lock file is active; "
        "the rule "
        "for 4.0 is in select_project and get_current_project, whose "
        "answers report the open state; a backup is always taken first",
    ("pseudonymise_source", "names_left_unrewritten"):
        "the preview's residue block counts where the names remain, and "
        "the paragraph within the cut says to relay the residue",
    ("pseudonymise_source", "backup_keeps_real_names"):
        "the run's answer says the backup holds the real names and to "
        "secure or prune it",
    ("pseudonymise_source", "reread_after_run"):
        "the run's answer says to re-read the file and lists the stale "
        "sessions",
    ("pseudonymise_source", "shared_name"):
        "a special case, after the rules that apply to every run; the "
        "preview's answer warns of it, in the paragraph's own words, "
        "whenever rewrite_memos would rewrite a note, and the paragraph "
        "within the cut says to relay every warning "
        "(test_v0142_shared_name_in_notes.py)",
    ("record_suggestions", "relay_position_safety_warning"):
        "inside the Returns section, which is not split; the warning in "
        "the answer says to relay it",
    ("propose_codes", "relay_position_safety_warning"):
        "inside the Returns section; the warning in the answer says "
        "to relay it",
    ("edit_suggestion", "relay_position_safety_warning"):
        "inside the Returns section; the warning in the answer says "
        "to relay it",
}

TOOL_SETS = ("full", "core")     # v0.15.0: `lifecycle` is read as `full`


def _words(text):
    return r"\s+".join(re.escape(word) for word in text.split())


def _spans(rule, description):
    """(start, end) of every place the description states the rule."""
    _, first, last = RULES[rule]
    found = []
    for match in re.finditer(_words(first), description):
        if last is None:
            end = description.find("\n\n", match.start())
            end = len(description) if end < 0 else end
        elif last == ".":
            stop = re.compile(r"\.(?=\s|$)").search(description, match.end())
            end = stop.end() if stop else len(description)
        else:
            stop = re.compile(_words(last)).search(description, match.end())
            assert stop is not None, f"{rule}: its last words are missing"
            end = stop.end()
        found.append((match.start(), end))
    return found


def _served(mode):
    """What the host receives in a tool set: {tool: description} and the
    opening text. The registry is put back by conftest's fixture."""
    removed = server._apply_toolset(mode)
    try:
        tools = asyncio.run(server.mcp.list_tools())
        return ({t.name: t.description or "" for t in tools},
                server.mcp._mcp_server.instructions or "")
    finally:
        for name, tool in removed.items():
            server.mcp._tool_manager._tools[name] = tool


@pytest.fixture(scope="module")
def served():
    """Every tool set, measured once for the module. A module fixture is
    set up before conftest's per-test snapshot of the registry, so it
    puts the registry and the opening text back itself: `core` removes
    tools and marks texts, which must not stay so for later tests."""
    tools = server.mcp._tool_manager._tools
    before = dict(tools)
    instructions = server.mcp._mcp_server.instructions
    try:
        return {mode: _served(mode) for mode in TOOL_SETS}
    finally:
        tools.clear()
        tools.update(before)
        server.mcp._mcp_server.instructions = instructions


class TestTheRulesSitWithinTheCut:

    def test_every_listed_rule_is_within_the_first_2048_characters(
            self, served):
        late = []
        for mode, (tools, _) in served.items():
            for name, description in tools.items():
                for rule in RULES:
                    if (name, rule) in LEFT_PAST_THE_CUT:
                        continue
                    for start, end in _spans(rule, description):
                        if end > CUT:
                            late.append(f"{name} ({mode}): {rule}, "
                                        f"characters {start} to {end}")
        assert not late, (
            "These rules end past the first 2,048 characters, where "
            "Claude Code cuts a tool description without telling the "
            "model. Move them up, word for word, or, if they cannot fit, "
            "list them in LEFT_PAST_THE_CUT with the reason:\n"
            + "\n".join(late))

    def test_what_is_left_past_the_cut_is_listed_truthfully(self, served):
        """Each rule left past the cut is still carried, and still past
        it in every tool set that has the tool: a rule moved in, or
        dropped, comes off the list."""
        for (name, rule), reason in LEFT_PAST_THE_CUT.items():
            assert reason
            for mode, (tools, _) in served.items():
                if name not in tools:
                    continue
                spans = _spans(rule, tools[name])
                assert spans, f"{name} ({mode}) no longer carries {rule}"
                assert all(end > CUT for _, end in spans), (
                    f"{name} ({mode}): {rule} now fits within the cut; "
                    f"take it off LEFT_PAST_THE_CUT")

    def test_each_rule_is_carried_by_the_tools_listed(self, served):
        tools, _ = served["full"]
        for rule in RULES:
            carriers = {name for name, description in tools.items()
                        if _spans(rule, description)}
            assert carriers == CARRIERS[rule], rule
        assert set(CARRIERS) == set(RULES)
        assert {rule for _, rule in LEFT_PAST_THE_CUT} <= set(RULES)

    def test_the_rules_the_brief_names_are_within_the_cut(self, served):
        """The two the mandate names, spelled out: start_coding_session's
        judgement of requests and its three questions, in every set."""
        for mode, (tools, _) in served.items():
            d = tools["start_coding_session"]
            assert server.METHODOLOGY_VOCABULARY in d
            assert (d.index(server.METHODOLOGY_VOCABULARY)
                    + len(server.METHODOLOGY_VOCABULARY)) <= CUT, mode
            assert _spans("three_questions", d)[0][1] <= CUT, mode

    def test_the_opening_text_is_within_the_cut(self, served):
        for mode, (_, instructions) in served.items():
            assert instructions
            assert len(instructions) <= CUT, mode

    def test_the_entry_for_dictated_ends_within_4096_characters(
            self, served):
        first, last = DICTATED_ENTRY
        for mode, (tools, _) in served.items():
            d = tools["record_suggestions"]
            starts = [m.start() for m in re.finditer(_words(first), d)]
            assert len(starts) == 1, mode
            stop = re.compile(_words(last)).search(d, starts[0])
            assert stop is not None, mode
            assert stop.end() <= KEPT, (
                f"record_suggestions ({mode}): the entry for dictated ends "
                f"at character {stop.end()}, past the 4,096 Claude Code "
                f"keeps")

    def test_the_entry_for_passages_ends_within_4096_characters(
            self, served):
        first, last = PASSAGES_ENTRY
        assert "compare_coders" in served["full"][0]
        for mode, (tools, _) in served.items():
            if "compare_coders" not in tools:
                continue
            d = tools["compare_coders"]
            starts = [m.start() for m in re.finditer(_words(first), d)]
            assert len(starts) == 1, mode
            stop = re.compile(_words(last)).search(d, starts[0])
            assert stop is not None, mode
            assert stop.end() <= KEPT, (
                f"compare_coders ({mode}): the entry for passages ends at "
                f"character {stop.end()}, past the 4,096 Claude Code keeps")


# The descriptions this release reworded on how Exegete describes itself
# (the owner's ruling of 7 October 2026: "the project" for "the QualCoder
# project", "Exegete" for "this server", the private-note sentence and
# the like; no rule's first words changed, except the rename paragraph's
# in RULES above), as 0.14.2 served them: (length on Python 3.13,
# characters that are not white space, the first 16 hexadecimal digits
# of the SHA-256 of its words sorted and joined by single spaces). Kept
# as the record the CHANGELOG's count of 40 is read from
# (tests/test_v0142_selfrep.py); from v0.15.2 no description is compared
# with it, and docs/snapshot/ holds each as Exegete serves it.
REWORDED_0142 = {
    "add_annotation": (1697, 1405, "7e67b8e3fa3560e5"),
    "add_journal_entry": (1137, 942, "4c7856247accfc00"),
    "read_file_with_codings": (1971, 1616, "a2610f4cbbf9c988"),
    "start_coding_session": (6098, 4956, "552625d8365c92bd"),
    "apply_codings": (2627, 2151, "17b1da5dbe428f09"),
    "compare_coders": (3006, 2460, "765d945ba6b6883d"),
    "copy_project_to_workspace": (1819, 1496, "aff3f80aba8508d9"),
    "create_attribute_type": (2121, 1712, "a265e08d0ed69fe5"),
    "create_case": (1709, 1440, "13ebff3652c511d0"),
    "create_category": (1901, 1534, "d21f46e51f9abbb5"),
    "create_code": (2945, 2412, "93f3251309649f99"),
    "create_project": (1967, 1508, "100f2bac352cd02e"),
    "create_proposed_codes": (1929, 1605, "e4764211a04b2b38"),
    "edit_suggestion": (3385, 2717, "b13c5dd2091df330"),
    "find_cooccurring_codes": (2538, 1886, "d04a68bdb49f2400"),
    "get_case_code_matrix": (1549, 1226, "95a17de97290134c"),
    "get_cases_by_code": (1113, 881, "ebc6ab322c84354c"),
    "get_coded_segments": (2621, 2105, "4ecc429cb7de3525"),
    "get_codes_by_case": (1143, 906, "b857d0c54c342410"),
    "get_coding_frequencies": (982, 784, "04d24f3d2983b1b7"),
    "import_text_file": (3731, 2762, "37460d7adbb802ac"),
    "list_available_projects": (762, 596, "96919cfcbf876697"),
    "propose_codes": (2692, 2141, "8ad7a5689cff30b5"),
    "prune_backups": (2990, 2427, "4ee76d2c6af4ce09"),
    "pseudonymise_source": (17353, 12719, "285a3cafd81577fe"),
    "record_suggestions": (4447, 3566, "0f2d93c94c263b3d"),
    "rename_case": (2197, 1822, "6de3b8bd6d406a77"),
    "rename_file": (3504, 2916, "b5af58742c3ce775"),
    "restore_backup": (2796, 2305, "fad230102dd0181b"),
    "search_coded_text": (2844, 2180, "2490265a2ca11ddf"),
    "search_memos": (1959, 1597, "400fc22033c6a629"),
    "select_project": (2415, 1997, "ca46b2c6b9ae085c"),
    "set_attribute": (1767, 1454, "1251a82d86fd66bf"),
    "set_memo": (2672, 2158, "3a6d89ba0a5a8e15"),
    "set_project_ai_coder_name": (2094, 1706, "de44c1c4b5361389"),
    "update_annotation": (2054, 1711, "152afc076a1be138"),
    "update_proposal": (1819, 1468, "9aecd2f53a28dfb9"),
    "update_proposal_status": (814, 676, "3c56f80ad808e2ce"),
    "update_suggestion_status": (1535, 1261, "650e200880ca4dcd"),
}

class TestWhatThisReleaseMoved:

    def test_what_moved_is_what_the_release_says(self):
        """The fourteen descriptions this release reorders: in each, a
        rule now comes before the text it was moved past."""
        server._apply_toolset("full")
        registered = server.mcp.original_descriptions
        moved = {
            "start_coding_session": ("Methodological judgement",
                                   "It reads no file"),
            "apply_codings": ("Text containing '#####'",
                              "Safety guarantees:"),
            "compare_coders": ("Two kappas", "Unit of analysis"),
            "create_code": ("Text containing '#####'", "Colours are stored"),
            "delete_code": ("Two-step by design.", "Sub-codes"),
            # v0.15.1: "Exegete takes a backup first", in the same place
            "delete_coding": ("Two guards", "Exegete takes a backup first"),
            "edit_suggestion": ("Reading and code", "Edits are not"),
            # v0.15.0: the refusal's paragraph is one sentence now (not
            # presuming QualCoder, piece 5), in the same place
            "merge_category": ("Refused while the project's lock file",
                               "Source category memo"),
            "merge_codes": ("Two-step by design.",
                            "The codebook changes too"),
            "prune_backups": ("Two-step by design.", "A reason to prune"),
            "pseudonymise_source": ("Pseudonymised data is still",
                                    "One file per call"),
            "record_suggestions": ("Text containing '#####'",
                                   "Every suggestion is validated"),
            "rename_file": ("Refused while the project's lock file",
                            "Refused, each with its reason"),
            # v0.15.3, the readability reading: the sentence the rule was
            # moved past now points to list_available_projects in fewer words
            "select_project": ("QualCoder 4.0 detection",
                               "list_available_projects finds the projects"),
        }
        for name, (earlier, later) in moved.items():
            d = " ".join(registered[name].split())
            assert d.index(earlier) < d.index(later), name
        # and the CHANGELOG says so, naming each of them, rather than
        # that every description is as 0.14.1 served it
        changelog = " ".join((Path(__file__).parent.parent / "CHANGELOG.md")
                             .read_text(encoding="utf-8").split())
        entry_0142 = changelog[changelog.index("## [0.14.2-alpha]"):
                               changelog.index("## [0.14.1-alpha]")]
        entry = entry_0142[entry_0142.index(
            "### Changed: the rules a model must not miss come first"):]
        entry = entry[:entry.index("### ", 4)]
        assert "In fourteen descriptions" in entry
        # 0.14.2's entry names start_coding_session by its earlier name
        # (renamed in 0.15.0; the earlier name removed in 0.15.5)
        earlier = {"start_coding_session": "analyze_for_coding"}
        for name in moved:
            assert f"`{earlier.get(name, name)}`" in entry, name
        assert "is as 0.14.1 served it" not in entry_0142
        assert ("each keeps the words 0.14.1 served (fourteen changed "
                "order; see above), and none is longer" in entry_0142)


# ---------------------------------------------------------------------------
# The other ways in that the reasons name
# ---------------------------------------------------------------------------

def _call(tool, **args):
    """A tool's answer through FastMCP's own call path, as a host makes
    it."""
    out = asyncio.run(server.mcp.call_tool(tool, args))
    blocks = out[0] if isinstance(out, tuple) else out
    return "".join(getattr(b, "text", "") for b in blocks)


class TestTheOtherWaysInAreReal:
    """Where a reason in LEFT_PAST_THE_CUT says the model meets a rule
    another way, that way exists."""

    def test_record_suggestions_warning_says_to_relay_it(
            self, setup_server, qualcoder_db_path):
        """The relay rule is past the cut in all three tools that give the
        warning; their answers say to relay it, record_suggestions' too
        from v0.14.2, and the reasons say so."""
        text = "Intro \U0001F600 emoji. I feel very stressed today."
        con = sqlite3.connect(str(Path(qualcoder_db_path) / "data.qda"))
        try:
            con.execute("INSERT INTO source (id, name, fulltext) "
                        "VALUES (70, 'emoji.txt', ?)", (text,))
            con.commit()
        finally:
            con.close()
        session = json.loads(_call("start_coding_session", file_ids=[70],
                                   instruction="test"))
        answer = json.loads(_call(
            "record_suggestions",
            coding_session_id=session["coding_session_id"],
            suggestions=[{"reading": "explicit", "file_id": 70,
                          "code_name": "Stress",
                          "segment_text": "I feel very stressed",
                          "reasoning": "The participant says so."}]))
        assert answer["recorded_count"] == 1, answer
        warning = answer["position_safety_warning"]
        assert "emoji.txt" in warning
        assert warning.endswith(
            "Relay this to the researcher before proceeding to approval.")
        for (name, rule), reason in LEFT_PAST_THE_CUT.items():
            if rule == "relay_position_safety_warning":
                assert "the warning in the answer says to relay it" \
                    in reason, name

    def test_the_grounding_sentence_only_read_brief_carries(self, served):
        """One sentence of the grounding rules is in no shorter grounding
        text and not in the opening text: in Claude Code it arrives only
        with read_brief's answer, and the reason says so."""
        sentence = ("Where the person speaking or writing is unsure or "
                    "contradicts themselves, say so rather than settle it.")
        assert sentence in " ".join(server.GROUNDING_RULES.split())
        assert sentence in " ".join(server.BRIEF_FULL.split())
        for mode, (tools, opening) in served.items():
            assert sentence not in " ".join(opening.split()), mode
            for name, description in tools.items():
                found = re.search(_words(sentence), description)
                assert not found or found.end() > CUT, (mode, name)
        reason = LEFT_PAST_THE_CUT[("start_coding_session", "grounding_rules")]
        assert "unsure or contradicts themselves" in reason
        assert "only through read_brief" in reason
