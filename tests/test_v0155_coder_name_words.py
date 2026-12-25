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
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(Path(__file__).parent))

import exegete.project_settings as ps  # noqa: E402
import exegete.server as server  # noqa: E402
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
              "is always written where it has none. From that difference "
              "the AI can tell that a private note exists on that coding, "
              "never what it says.")
    assert privacy.count(bullet) == 1
    # after the bullet on whole-row deletes, the same kind of sign
    assert privacy.index("- **Whole-row deletes**") < privacy.index(bullet) \
        < privacy.index("- **Exports keep memos whole**")
