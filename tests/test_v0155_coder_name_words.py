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

CUT = 2048
TOOL_SETS = ("full", "core")

FIRST_LINE = ("Set the coder name on what you write in this project: it "
              "shows what was written through you, not whose judgement it "
              "was.")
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
        assert ("It is the researcher's own name for the codings they make "
                "themselves, not the one you write under, and must never be "
                "guessed.") in answer["error"]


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
