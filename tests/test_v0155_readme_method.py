# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5, the method release: the README's account of how Exegete
works, a line on how Exegete was built, and where the review list is kept
(the owner's ruling 139 of 17 December 2026).

1. "How it works" says that Exegete guides the assistant as well as
   offering it tools. Exegete asks the assistant to read its brief at
   the start of every conversation about a project: the opening
   instructions ask for read_brief, which both tool sets offer, and the
   description of start_coding_session says what to ask the researcher
   first. The account says that an assistant may follow this guidance
   imperfectly and keeps it apart from what Exegete enforces. It says
   neither "training" nor "self aware", the owner's condition. Its
   drawing has an arrow each way (tests/test_v0142_readme_persuasive.py).
2. The opening says, in one sentence, that one researcher, named as the
   citation file names its one author, designed Exegete and built it
   with an AI assistant. The citation file's abstract and the
   Zenodo record carry the same sentence.
3. The review list is where the code keeps it from 0.15.4: the README
   gives the project's sessions folder by the code's own name, and no
   sentence says the list is kept outside the project.

The fix round, after the readers of 23 December 2026:

4. The one sentence that says what Exegete enforces, rather than asks,
   names a check the code makes and no more: the word-for-word check of
   each suggested coding, which refuses a quote that is not the file's
   own words, where a quote in a memo is written as given.
5. After names are replaced, the project's folder still holds its coding
   sessions, as the README now says: their folder is in the project's,
   and a backup, made beside it, holds them too.
"""

import asyncio
import json
import re
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

import exegete.server as server                   # noqa: E402
from exegete import database, private_files, texts  # noqa: E402


def _read(name):
    return (REPO / name).read_text(encoding="utf-8")


def _flat(text):
    return " ".join(text.replace("\n>", " ").split())


def _section(heading, following):
    text = _read("README.md")
    first = text.index(f"\n## {heading}\n")
    return text[first:text.index(f"\n## {following}\n", first + 1)]


def _tools():
    return {tool.name: tool for tool in asyncio.run(server.mcp.list_tools())}


def test_how_it_works_says_what_guides_the_assistant():
    section = _section("How it works", "Where your data goes")
    account = _flat(section[:section.index("```text")])
    # the brief, asked for at the start of every conversation about a
    # project by the opening instructions, and offered in both tool sets
    # (the readability reading: Exegete the one that asks, and the brief
    # said to be a text, so that a researcher does not take the asking
    # for a step of their own)
    assert ("its brief, a text it asks the assistant to read at the start "
            "of every conversation about a project") in account
    assert "read_brief" in texts.SERVER_INSTRUCTIONS
    assert "read_brief" in server.CORE_TOOLSET
    tools = _tools()
    assert "read_brief" in tools
    # what to ask before a coding session: the tool's description says
    # it, and the code refuses a session without the answers
    assert "what to ask you before a coding session" in account
    description = tools["start_coding_session"].description
    assert re.search(r"\bask\b", description, re.IGNORECASE)
    assert "researcher" in description
    out = json.loads(server.start_coding_session([1]))
    assert out == {"error": server.INSTRUCTION_REQUIRED}
    # guidance is asked, never promised as enforced; what Exegete
    # enforces is said apart from it
    assert "An assistant may follow this guidance imperfectly." in account
    assert "What Exegete enforces" in account
    # the owner's condition of 17 December 2026: neither word
    lowered = _flat(section).lower()
    for word in ("train", "self aware", "self-aware"):
        assert word not in lowered, word


def test_how_exegete_was_built_is_one_sentence_kept_in_step():
    citation = _read("CITATION.cff")
    family = re.findall(r'(?m)^\s*(?:-\s+)?family-names:\s*"([^"]*)"',
                        citation)
    given = re.findall(r'(?m)^\s*(?:-\s+)?given-names:\s*"([^"]*)"',
                       citation)
    # one author: the one researcher
    assert len(family) == len(given) == 1
    name = f"{given[0]} {family[0]}"
    record = json.loads(_read(".zenodo.json"))
    assert [c["name"] for c in record["creators"]] == [
        f"{family[0]}, {given[0]}"]
    readme = _flat(_read("README.md"))
    opening = readme[:readme.index("## What you can do")]
    found = re.findall(rf"[^.]*{re.escape(name)}[^.]*\.", opening)
    assert len(found) == 1, found
    line = found[0].strip()
    assert line.startswith("One researcher, ")
    assert "designed Exegete" in line
    assert "AI assistant" in line
    abstract = re.search(r'(?m)^abstract: "(.*)"$', citation).group(1)
    assert line in abstract
    assert line in record["description"]
    # said once in the README, and nowhere as the earlier words
    assert readme.count(name) == 1
    assert "built by one researcher" not in readme


def test_the_review_list_is_kept_where_the_code_keeps_it():
    section = _flat(_section("How it works", "Where your data goes"))
    assert f"`{private_files.SESSIONS_FOLDER}`" in section
    readme = _flat(_read("README.md"))
    for sentence in re.findall(r"[^.]*[Rr]eview list[^.]*\.", readme):
        assert "outside the project" not in sentence, sentence
        assert "outside your project" not in sentence, sentence
    drawn = section[section.index("Review list"):]
    assert "outside" not in drawn[:drawn.index("You decide")]


def test_what_the_account_says_is_enforced_is_what_exegete_checks(
        setup_server):
    """Exegete checks the excerpts the assistant records: each suggested
    coding's quote when it is recorded or edited, and a proposed code's
    example passages (server.py, _resolve_segment_positions, called by
    record_suggestions, edit_suggestion and _validate_proposal_evidence),
    and the codings again before apply_codings writes them
    (_check_approved_codings). A quote in a memo, an annotation or a
    journal entry is written as given, and the brief tells the assistant
    so. The account names the check of suggested codings, and does not
    say it of every quote."""
    section = _section("How it works", "Where your data goes")
    account = _flat(section[:section.index("```text")])
    enforced = re.findall(r"What Exegete enforces[^.]*\.", account)
    assert len(enforced) == 1, enforced
    sentence = enforced[0]
    assert "word-for-word check of each suggested coding" in sentence
    for overclaim in ("each quote", "every quote", "all quotes"):
        assert overclaim not in sentence, overclaim
    # the check it names: a suggested coding whose quote is not the
    # file's own words is refused, and nothing is recorded
    started = server.start_coding_session([1], instruction="test")
    session_id = started.split("Session ID: `")[1].split("`")[0]
    words = "Words that no file of this project holds"
    out = json.loads(server.record_suggestions(session_id, [{
        "reading": "explicit", "file_id": 1, "code_id": 1,
        "segment_text": words}]))
    assert (out["recorded_count"], out["rejected_count"]) == (0, 1)
    # the same words quoted in a memo are written as given
    out = json.loads(server.set_memo("project", None, f'"{words}"'))
    assert out["success"] is True
    assert out["memo"] == f'"{words}"'


def test_the_project_folder_still_holds_its_coding_sessions(
        qualcoder_db_path):
    """After names are replaced, the project's folder still holds its
    coding sessions, whose passages keep the text they recorded: a
    replacement lists them (stale_sessions) and never rewrites one. Their
    folder is in the project's, and its backups hold them too, as the
    README's next sentence says (a session's whole round trip through a
    backup is in tests/test_v0154_sessions_with_project.py)."""
    readme = _flat(_read("README.md"))
    notes = readme[readme.index("**Private notes and names.**"):
                   readme.index("**What stays on your computer**")]
    assert ("still holds the documents' originals, any names list and "
            "coding sessions. Its backups, beside it, hold the same") in notes
    project = Path(qualcoder_db_path)
    folder = private_files.sessions_folder(project)
    assert folder.parent == project
    session_file = f"session_{uuid.UUID(int=1)}.json"
    assert private_files.is_session_name(session_file)
    folder.mkdir()
    (folder / session_file).write_text('{"passage": "Anna said so"}',
                                       encoding="utf-8")
    backup = database.backup_project(project)
    assert backup.parent == project.parent
    assert (backup / private_files.SESSIONS_FOLDER / session_file
            ).read_bytes() == (folder / session_file).read_bytes()
