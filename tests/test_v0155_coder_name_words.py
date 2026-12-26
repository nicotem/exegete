# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5, the mark on codings recorded as dictated, part 4: the words on
the AI coder name.

The owner's answer of 17 December, "Correct the texts now": Exegete's
texts say what the AI coder name shows, what was written through the
assistant, whoever made the judgement, and that the memo of a coding
recorded as dictated begins with the line "Dictated code". Words alone:
no behaviour, argument, answer field or constant's meaning changes.

- set_project_ai_coder_name's description: its first line; the sentence
  on a coding recorded as dictated, inside the paragraph that
  tests/test_v0142_description_cut.py holds within the first 2,048
  characters (rule `ask_for_the_coder_name`); the parenthesis on the
  name of the codings Exegete wrote before each project had an AI coder
  name of its own; its entry for `name` and its example. search_memos'
  parenthesis.
- Answers no test held in their words: the refusal of QualCoder's
  speaker coder as the AI coder name, the hint of a project without an
  AI coder name, and create_project's question for the researcher's
  own name.
- None of the old phrases remains in what Exegete serves.
- The rows of AI_CODING_GUIDE.md and TOOLS.md, and the changelog's
  sentences, that the review of parts 2 and 3 found wider or narrower
  than the code, in the lead's words.
- PRIVACY.md's bullet on what one refusal of set_memo can show; test 14
  of tests/test_v0155_dictated_mark.py holds the behaviour it reports.
- What the name is on, from the documents' fix round: the codings, codes,
  cases, files and other rows Exegete adds carry the AI coder name, while
  a new memo, a rename or a merge keeps the coder name a row already has,
  which may be the researcher's; an attribute value Exegete sets is the
  exception. TOOLS.md and PRIVACY.md say so.
- Which answers give the name (the leftovers piece, fix round 1): some
  write results give the current AI coder name and others not, and
  PRIVACY.md never says that every write result gives it.

Corrected after part 4 (the lead, 25 December): the setter's first line,
which the desktop extension's details page shows a researcher whole; the
clause on the reading labels setting, said in the three refusals on the
AI coder name file only where the file they name is exegete.json; and
the words for the codings a researcher makes themselves, in two warnings
and one question.

The other changed sentences are held where their tests already were.
"""

import asyncio
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(Path(__file__).parent))

import exegete.project_settings as ps  # noqa: E402
import exegete.server as server  # noqa: E402
import track5_helpers as H  # noqa: E402
from test_v0150_qualcoder_texts_1 import _flat, answer_texts  # noqa: E402

sys.path.insert(0, str(REPO / "scripts"))
import build_desktop_extension as build  # noqa: E402

CUT = 2048
TOOL_SETS = ("full", "core")

# As corrected after part 4 (the lead, 25 December): the desktop
# extension's details page shows a researcher this line
FIRST_LINE = ("Set this project's AI coder name: it shows what was written "
              "through the assistant, not whose judgement it was.")
DICTATED = ("A coding recorded as dictated by the researcher carries the "
            "name too, and its memo begins with the line \"Dictated code\".")
EARLIER = ("(the name on codings Exegete wrote before each project had an "
           "AI coder name of its own)")
NAME_ENTRY = "name: The coder name for what you write in this project"
EXAMPLE = "\"Use the name Qwen 3.8 6bit for what you write in this project\""
SEARCH_MEMOS = ("(where apply_codings stores the reason for each coding it "
                "writes)")

# What the changed sentences said at c54d2af2, each calling the rows
# under the AI coder name the AI's work, or saying that the name
# attributes them
OLD = (
    "the AI's work in this project is stored under",
    "the name on AI codings made before",
    "The coder name to store AI rows under",
    "Store this project's AI codings under",
    "the reason for each AI coding",
    "is a name AI work is stored under",
    "AI rows could not be told apart",
    "AI codings stored under",
    "keeps the AI's codings apart",
    "own name for their codings, not the AI's",
    "own name, not the AI's",
    "AI codings and other AI writes should be stored under",
    "the AI's codings and other writes should be stored under",
    "so the AI's codings could not be told apart",
    "AI rows under it",
    "count as this project's AI work",
    "All codings are attributed to",
    "it will now be attributed to",
    "which name to store AI rows under",
)


def _listed(mode):
    """{tool: description} as a host is given them in `mode` (the registry
    is put back by conftest's fixture)."""
    server._apply_toolset(mode)
    return {t.name: t.description or ""
            for t in asyncio.run(server.mcp.list_tools())}


def _spans(words, text):
    pattern = r"\s+".join(map(re.escape, words.split()))
    return [(m.start(), m.end()) for m in re.finditer(pattern, text)]


class TestTheDescriptions:

    @pytest.mark.parametrize("mode", TOOL_SETS)
    def test_the_setter_says_what_the_name_shows(self, mode):
        said = _listed(mode)["set_project_ai_coder_name"]
        assert said.startswith(FIRST_LINE + "\n\n"), said[:200]
        # the extension's details page gives the line whole
        assert build.summary(said) == FIRST_LINE
        # once, in the paragraph on what the name covers and asking the
        # researcher for it, which ends within the first 2,048 characters
        start = said.index("Covers codings, annotations, journal entries")
        end = said.index("\n\n", start)
        assert end <= CUT
        spans = _spans(DICTATED, said)
        assert len(spans) == 1 and start < spans[0][0] and spans[0][1] <= end
        for words in (EARLIER, NAME_ENTRY, EXAMPLE):
            assert len(_spans(words, said)) == 1, words

    @pytest.mark.parametrize("mode", TOOL_SETS)
    def test_search_memos_says_where_the_reasons_are_stored(self, mode):
        assert len(_spans(SEARCH_MEMOS,
                          _listed(mode)["search_memos"])) == 1


class TestTheAnswers:

    def test_the_speaker_coder_is_refused_as_the_ai_coder_name(
            self, setup_server, qualcoder_db_path):
        speaker = server.SPEAKER_SYSTEM_CODER
        before = ps.read_sidecar(qualcoder_db_path).name
        out = json.loads(server.set_project_ai_coder_name(speaker))
        assert out["error"] == (
            f"\"{speaker}\" is QualCoder's speaker coder, under which "
            f"QualCoder stores its speaker codings; what you write under it "
            f"would be mixed with them. Choose a different name. Nothing "
            f"was changed.")
        assert ps.read_sidecar(qualcoder_db_path).name == before

    def test_a_project_without_an_ai_coder_name_says_what_is_asked(
            self, setup_server_unset):
        out = json.loads(server.get_current_project())
        assert out["ai_coder_name"]["hint"] == (
            "The first write will ask which name should be on what you "
            "write in this project; you can set it now with "
            "set_project_ai_coder_name.")

    def test_create_project_asks_for_the_researchers_own_name(self):
        answer = json.loads(server.create_project("Study"))
        assert answer["action_required"] == "ask_researcher_coder_name"
        # as corrected after part 4 (the lead, 25 December)
        assert answer["error"].startswith(
            "Ask the researcher what name the codings they make themselves "
            "should carry;")
        assert ("It is the researcher's own name, not the one you write "
                "under, and must never be guessed.") in answer["error"]


class TestTheSettingsFileRefusals:
    """The three refusals on the AI coder name file name the file in use:
    exegete.json, or the earlier qualcoder_mcp.json where that is the only
    one. The clause on the reading labels setting is said only of
    exegete.json, the one file Exegete writes that setting to; naming the
    earlier file, each refusal reads as before part 4 (corrected after
    part 4, the lead, 25 December)."""

    CLAUSE = ", which also holds its reading labels setting,"

    def refusal(self, folder, file, kind):
        """The refusal with `file` the AI coder name file in use, in the
        state `kind` names; the file is unchanged by it."""
        folder = Path(folder)
        for each in (ps.SIDECAR_NAME, ps.OLD_SIDECAR_NAME):
            if (folder / each).exists():
                (folder / each).unlink()
        path = folder / file
        if kind == "damaged":
            path.write_text("{damaged", encoding="utf-8")
        else:
            entry = {"name": "Earlier Name", "note": "",
                     "set_at": "2026-09-01T10:00:00+01:00",
                     "host_declaration": None}
            newest = (ps.OLD_SIDECAR_MOVED_VERSION
                      if file == ps.OLD_SIDECAR_NAME
                      else ps.SIDECAR_FORMAT_VERSION)
            data = {"format": ps.SIDECAR_FORMAT,
                    "format_version": newest + 1 if kind == "newer" else 1,
                    "ai_coder_name": entry, "ai_coder_name_history": [entry]}
            if kind == "too large":
                # readable, but no write of it fits Exegete's budget
                data["annotation"] = "x" * 61000
            path.write_text(json.dumps(data), encoding="utf-8")
            assert path.stat().st_size < ps.SIDECAR_READ_MAX_BYTES
        before = path.read_bytes()
        if kind == "too large":
            out = json.loads(server.set_project_ai_coder_name("Next Name"))
        else:
            out = json.loads(server.create_code("Refused Code"))
        assert path.read_bytes() == before
        assert not (folder / ps.SIDECAR_NAME).exists() or \
            file == ps.SIDECAR_NAME
        return out["error"]

    @pytest.mark.parametrize("kind, words", [
        ("damaged", "could not be read"),
        ("newer", "was written by a newer version of Exegete"),
        ("too large", "is too large to write")],
        ids=["damaged", "written-by-a-newer-version", "too-large"])
    def test_the_clause_only_where_the_file_named_is_exegete_json(
            self, setup_server, qualcoder_db_path, kind, words):
        said = self.refusal(qualcoder_db_path, ps.SIDECAR_NAME, kind)
        assert f"({ps.SIDECAR_NAME} in the project folder){self.CLAUSE} " \
            f"{words}" in said
        said = self.refusal(qualcoder_db_path, ps.OLD_SIDECAR_NAME, kind)
        assert f"({ps.OLD_SIDECAR_NAME} in the project folder) {words}" \
            in said
        assert self.CLAUSE not in said


@pytest.mark.parametrize("mode", TOOL_SETS)
def test_no_served_text_says_the_old_words(mode):
    """A guard: each old phrase is gone from the descriptions as served,
    both briefs, the opening text and every text in the code's answers."""
    served = [_flat(text) for text in _listed(mode).values()]
    served += [_flat(server.BRIEF_FULL), _flat(server.BRIEF_SHORT_SMALL_SET),
               _flat(server.SERVER_INSTRUCTIONS)]
    served += answer_texts()
    for old in OLD:
        assert not [text for text in served if old in text], old


def _row(path, start):
    (row,) = [line for line in (REPO / path).read_text(
        encoding="utf-8").splitlines() if line.startswith(start)]
    return row


def test_the_documents_rows_say_what_the_code_records():
    """The review's rows 8 to 10 of parts 2 and 3, corrected in the lead's
    words. A session for the codings the researcher dictates records the
    items the assistant records as dictated (Exegete cannot check who
    decided); such a line a memo already holds, first or further down,
    may stay, since set_memo lets it stay without keeping it (test 14 of
    tests/test_v0155_dictated_mark.py); a reason's line reads as the mark
    when what follows it, after any spaces, is neither a letter nor a
    digit (test 4 there)."""
    guide = "AI_CODING_GUIDE.md"
    assert ("the session records only items recorded as dictated |"
            in _row(guide, "| `start_coding_session("))
    assert ("in a session for the codings you dictate, an item not "
            "recorded as dictated is refused |"
            in _row(guide, "| `record_suggestions("))
    assert ("alone or followed, after any spaces, by a character that is "
            "neither a letter nor a digit"
            in _row("TOOLS.md", "- `record_suggestions("))
    assert ("while such a line the memo already holds may stay as it is."
            in _row("TOOLS.md", "- `set_memo("))
    # the fragment, or CHANGELOG.md once the release is assembled
    fragment = REPO / "changelog.d" / "dictated-mark-23.md"
    changelog = _flat((fragment if fragment.exists()
                       else REPO / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert ("A line like it that the memo already holds may stay as it "
            "is." in changelog)
    assert ("\"Dictated code\" in another letter case or spacing, or "
            "followed, after any spaces, by a full stop, a colon or another "
            "character that is neither a letter nor a digit" in changelog)


def test_privacy_says_what_one_refusal_of_set_memo_can_show():
    """A privacy claim; test 14 of tests/test_v0155_dictated_mark.py holds
    the behaviour: the line alone refused on a coding whose memo has a
    private note after a space, a tab or nothing, and written where the
    note follows a line break or there is none."""
    privacy = _flat((REPO / "PRIVACY.md").read_text(encoding="utf-8"))
    bullet = ("- **One refusal of `set_memo`** can show the same. On a "
              "coding marked as dictated, whose memo begins with the line "
              "\"Dictated code\", a new memo that is that line alone is "
              "refused in some cases where the memo has a private note, and "
              "is always written where it has none. So the AI can tell "
              "that a private note exists on that coding, never what it "
              "says.")
    assert privacy.count(bullet) == 1
    # after the bullet on whole-row deletes, the same kind of sign
    assert privacy.index("- **Whole-row deletes**") < privacy.index(bullet) \
        < privacy.index("- **Exports keep memos whole**")


def _owner(project, sql):
    """One row's owner, read from the project's database file."""
    con = sqlite3.connect(str(Path(project) / "data.qda"))
    try:
        return con.execute(sql).fetchone()[0]
    finally:
        con.close()


class TestWhatTheNameIsOn:
    """The fix round's major (report row 15): what Exegete adds is stored
    under the project's AI coder name, while a new memo, a rename or a
    merge keeps the coder name a row already has, which may be the
    researcher's: set_memo, rename_code, rename_category, rename_case and
    update_annotation change the text or the name alone, and merge_codes
    moves codings without changing their owner. An attribute value is the
    exception: set_attribute stamps an existing value with the AI coder
    name and the date (database.py, set_attribute_value). The fixture's
    rows are under the researcher's own name, TestCoder, as if made by
    hand."""

    RESEARCHER = "TestCoder"

    def test_a_change_keeps_the_coder_name_a_row_has(
            self, setup_server, qualcoder_db_path):
        project = qualcoder_db_path
        con = sqlite3.connect(str(Path(project) / "data.qda"))
        con.execute("INSERT INTO annotation (anid, fid, pos0, pos1, memo, "
                    "owner, date) VALUES (1, 1, 0, 4, 'by hand', "
                    "'TestCoder', '2024-01-15')")
        con.commit()
        con.close()
        server.switch_project(project)
        for target, key in (("code", "code_name WHERE cid=1"),
                            ("category", "code_cat WHERE catid=1"),
                            ("file", "source WHERE id=1"),
                            ("coding", "code_text WHERE ctid=1"),
                            ("case", "cases WHERE caseid=1")):
            out = json.loads(server.set_memo(target, 1, "Through the "
                                                        "assistant"))
            assert out.get("success") is True, out
            assert _owner(project, f"SELECT owner FROM {key}") == \
                self.RESEARCHER, target
        for out in (server.rename_code(1, "Stress at work"),
                    server.rename_category(1, "Category B"),
                    server.rename_case(1, "Case B"),
                    server.update_annotation(1, "Through the assistant")):
            assert "error" not in json.loads(out), out
        assert _owner(project, "SELECT owner FROM code_name WHERE "
                               "cid=1") == self.RESEARCHER
        assert _owner(project, "SELECT owner FROM code_cat WHERE "
                               "catid=1") == self.RESEARCHER
        assert _owner(project, "SELECT owner FROM cases WHERE "
                               "caseid=1") == self.RESEARCHER
        assert _owner(project, "SELECT owner FROM annotation WHERE "
                               "anid=1") == self.RESEARCHER
        out = json.loads(H.execute_destructive(server.merge_codes, 2, 1))
        assert out.get("success") is True, out
        assert _owner(project, "SELECT owner FROM code_text WHERE "
                               "ctid=2") == self.RESEARCHER
        assert _owner(project, "SELECT cid FROM code_text WHERE "
                               "ctid=2") == 1

    def test_what_is_added_carries_the_ai_coder_name(
            self, setup_server, qualcoder_db_path):
        project = qualcoder_db_path
        ai = ps.DEFAULT_AI_CODER_NAME
        assert ai != self.RESEARCHER
        cid = json.loads(server.create_code("Added"))["code"]["id"]
        assert _owner(project, f"SELECT owner FROM code_name WHERE "
                               f"cid={cid}") == ai
        anid = json.loads(server.add_annotation(
            1, 0, 4, "Through the assistant"))["annotation"]["annotation_id"]
        assert _owner(project, f"SELECT owner FROM annotation WHERE "
                               f"anid={anid}") == ai
        # the exception: a value already there takes the AI coder name
        assert _owner(project, "SELECT owner FROM attribute WHERE "
                               "attrid=1") == self.RESEARCHER
        out = json.loads(server.set_attribute("case", 1, "Age", "31"))
        assert "error" not in out, out
        assert _owner(project, "SELECT owner FROM attribute WHERE "
                               "attrid=1") == ai

    def test_some_write_results_give_the_name_and_others_not(
            self, setup_server, qualcoder_db_path):
        """(the privacy and fact readers' major, the leftovers' fix round
        1) Some write results give the current AI coder name, as the owner
        of the row added (create_case, add_journal_entry, add_annotation);
        others give none (create_code, create_category, rename_code,
        recolor_code). PRIVACY.md's bullet on exegete.json, which says
        what returns the name into the conversation, never says that every
        write result gives it."""
        ai = ps.DEFAULT_AI_CODER_NAME
        giving = [server.create_case("Added case"),
                  server.add_journal_entry("Added entry",
                                           "Through the assistant"),
                  server.add_annotation(1, 0, 4, "Through the assistant")]
        made = server.create_code("Added code")
        cid = json.loads(made)["code"]["id"]
        silent = [made, server.create_category("Added category"),
                  server.rename_code(cid, "Renamed code"),
                  server.recolor_code(cid, "#FF0000")]
        for out in giving + silent:
            assert "error" not in json.loads(out), out
        assert all(ai in out for out in giving)
        assert not [out for out in silent if ai in out]
        privacy = _flat((REPO / "PRIVACY.md").read_text(encoding="utf-8"))
        said = self._sentences(privacy, "write result", "current name")
        assert said
        for sentence in said:
            assert not re.search(r"\b(?:every|each|all)\b", sentence,
                                 re.IGNORECASE), sentence

    # The words the two documents give each kind of row, by the table it
    # goes to: every table database.py adds rows to with an owner
    KINDS = {
        "code_text": r"codings?",
        "annotation": r"annotations?",
        "journal": r"journal entr(?:y|ies)",
        "source": r"files?",
        "cases": r"cases?(?! links?)",
        "case_text": r"case links?",
        "code_name": r"codes?",
        "code_cat": r"categor(?:y|ies)",
        "attribute": r"attributes?",
        "attribute_type": r"attributes?",
    }

    @staticmethod
    def _sentences(text, *words):
        """The sentences of `text` that hold every one of `words`."""
        return [s for s in re.split(r"(?<=[.!?])\s+", text)
                if all(w in s for w in words)]

    def test_the_documents_say_so(self):
        """The facts the two tests above hold, as TOOLS.md and PRIVACY.md
        give them (v0.15.5, the leftovers: the facts, where the words were
        pinned, and the case links both lists left out). Each names every
        kind of row Exegete adds, each table database.py adds rows to with
        an owner, as stored under the project's AI coder name, PRIVACY.md
        a dictated coding included; a new memo, a rename or a merge keeps
        the coder name a row has, which PRIVACY.md says may be yours; an
        attribute value Exegete sets, on a file as on a case, takes the AI
        coder name and the date."""
        code = (REPO / "src" / "exegete" / "database.py").read_text(
            encoding="utf-8")
        owned = {m.group(1) for m in re.finditer(
            r"INSERT\s+(?:OR\s+\w+\s+)?INTO\s+(\w+)\s*\(([^)]*)\)", code)
            if re.search(r"\bowner\b", m.group(2))}
        assert owned == set(self.KINDS), owned

        def names_every_kind(sentence):
            return all(re.search(rf"\b(?:{words})\b", sentence)
                       for words in self.KINDS.values())

        tools = _flat((REPO / "TOOLS.md").read_text(encoding="utf-8"))
        privacy = _flat((REPO / "PRIVACY.md").read_text(encoding="utf-8"))
        for text, extra in ((tools, ()), (privacy, ("dictate",))):
            added = self._sentences(text, " adds ", "AI coder name", *extra)
            assert [s for s in added if names_every_kind(s)], added
            kept = self._sentences(text, "keeps", "coder name", "memo",
                                   "rename", "merge")
            assert kept
        assert self._sentences(privacy, "keeps", "coder name", "rename",
                               "merge", "memo", "yours")
        assert self._sentences(tools, "attribute value", "Exegete sets",
                               "file", "case", "AI coder name", "date")
        # what was said of every row Exegete writes is gone from the five:
        # an edit keeps a row's name, and the project's coder list, which
        # create_project and set_project_coder_name fill, holds yours
        for doc in ("README.md", "TOOLS.md", "PRIVACY.md",
                    "AI_CODING_GUIDE.md",
                    "docs/installing-from-the-terminal.md"):
            text = _flat((REPO / doc).read_text(encoding="utf-8"))
            for words in ("Every row Exegete",
                          "never used for rows Exegete writes",
                          "not on what Exegete writes"):
                assert words not in text, (doc, words)
