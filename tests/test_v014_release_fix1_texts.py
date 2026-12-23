# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.14 release, fix round 1 (texts only): each text the round changed,
pinned where it is served or published. (v0.14.1: the
prerequisites test follows the README review's text by stage.)

The release gates at ea3c618 found no major; the round fixes what is
cheap and true now. One served text: the span hint after a first manual
span edit no longer says every suggestion has a shorter or longer span
(not every one has). The documents: README's QualCoder prerequisite (the
owner's ruling of 2026-09-29, checked against the code it describes);
PRIVACY's export guard, which compares the state folder as it is
spelled; the CHANGELOG's entry (the three questions as what the
assistant is told, what an interpretive reading may rest on, the memo
line as served, no book named, CI on every merge, Cowork's Auto); and
the two AI coding guides (every suggestion read and decided, the
worked examples quoting their words, the session kept by the server).
"""

import inspect
import json
from pathlib import Path

import exegete.server as server

REPO = Path(__file__).resolve().parents[1]


def _flat(text):
    return " ".join(text.split())


def _doc(name):
    return _flat((REPO / name).read_text(encoding="utf-8"))


def _changelog_entry():
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    start = text.index("## [0.14.0-alpha]")
    return _flat(text[start:text.index("\n## [", start + 1)])


def test_the_span_hint_offers_the_shortcut_only_where_one_was_computed(
        setup_server):
    out = server.start_coding_session(
        [f["id"] for f in server.get_db().list_files()], instruction="test")
    sid = out.split("Session ID: `")[1].split("`")[0]
    recorded = json.loads(server.record_suggestions(sid, [{
        "file_id": 1, "code_name": "Stress",
        "segment_text": "stressed about deadlines",
        "reasoning": "explicit stress talk", "reading": "explicit"}]))
    guid = recorded["recorded"][0]["guid"]
    edited = json.loads(server.edit_suggestion(sid, guid, start_pos=24))
    hint = _flat(edited["span_shortcut_hint"])
    assert ("when presenting a suggestion that has a precomputed "
            "shorter/longer span (not every one has), add one line "
            "offering the shortcut") in hint
    assert "every suggestion has precomputed" not in hint


def test_the_prerequisites_line_says_when_qualcoder_is_needed():
    """v0.14.1, the README review (ruling 29): QualCoder as a prerequisite
    by stage, in README's "What you need, at each stage" and INSTALL's
    "What You'll Need", each fact read from the code it rests on. The
    v0.14 line this test first pinned is gone with the section it sat
    in."""
    readme = _doc("README.md")
    install = _doc("INSTALL.md")
    assert "**Qualcoder** with at least one project created" not in readme
    assert "otherwise at least one project made in QualCoder is needed" \
        not in readme
    # v0.14.2, the README rewritten to persuade: by stage, in three
    # places: not needed to start (the opening), recommended from the start
    # and needed for what "Still needs QualCoder" lists (after what you can
    # do), and the tool set where the extension is installed
    flat = " ".join(readme.split())
    # Since the owner's ruling of 7 October 2026: what is not in Exegete
    # yet, and QualCoder from the start only for a study that needs it
    assert "You do not need QualCoder, either to start" in flat
    # v0.14.3: documents come in through import_documents,
    # so the list starts with images, audio and video
    # (v0.15.2, the readability reading: the list in sentences)
    assert ("**Not in Exegete yet.** It cannot bring in or code images, "
            "audio and video,") in flat
    assert ("If your study needs any of these now, you may want "
            "QualCoder from the start.") in flat
    # v0.14.3: neither document says any longer that only
    # handed text comes in, nor that QualCoder is needed for Word or PDF
    # files
    for document in (readme, install):
        assert "imports only text" not in " ".join(document.split())
        assert "documents (Word, PDF, images, audio, video)" not in \
            " ".join(document.split())
    # (v0.15.2, the opening texts: the comparison table gave way to the
    # list of what Exegete brings in, and of what is not in it yet)
    # (the readability reading: the kinds of document, then where Exegete
    # reads them)
    assert ("**Bring in documents**: Word, OpenDocument, RTF, text, "
            "Markdown, web pages and subtitles, and PDF and EPUB") in flat
    # (the owner's word of 29 October 2026: the comparison table back, its
    # import row saying what each program brings in)
    assert "| Bring in files | Text, documents, PDFs, images, audio, " \
        "video | Documents from your computer" in flat
    assert "Or you can import a document in QualCoder" not in flat
    # (the owner's reading of 30 October: the heading without its flourish)
    one_click_readme = flat[flat.index("### One click in Claude Desktop"):
                            flat.index("### ChatGPT's desktop app")]
    # v0.15.0: one set, `full`, every tool, the default on every route;
    # the one other set is named for what it cannot do. v0.15.1: the
    # extension's switch, by its title read from the manifest, left off
    switch = json.loads(
        (REPO / "packaging" / "desktop-extension" / "manifest.in.json")
        .read_text(encoding="utf-8"))["user_config"]["small_toolset"]["title"]
    assert f"Leave its switch \"{switch}\" off" in one_click_readme
    assert "`core`, cannot create a project" in one_click_readme
    assert "whose standard tool set cannot create a project unless switched " \
        "on" not in flat
    # (v0.15.2, the merge onto the integration branch: the Terminal route
    # is the Terminal guide's, which the sentence links to)
    assert ("whose default tool set, `full`, can create a project too "
            "([the Terminal guide]") in flat
    assert "`lifecycle`" not in one_click_readme
    # (v0.15.2: INSTALL.md's own section on the extension's settings)
    one_click = install[install.index("## The settings page"):
                        install.index("## The first start")]
    # after 0.15.1 the switch alone chooses the set in the extension
    assert (("With it off, Exegete offers every tool, the set called `full`, "
             "creating a new project included. With it on, Exegete offers "
             "the smaller set called `core`, meant for local models, the AI "
             "models that run on your own computer. The `core` set cannot "
             "create a project.")) in \
        " ".join(one_click.split())
    assert "`lifecycle`" not in one_click
    install = _doc("INSTALL.md")
    assert "**Qualcoder installed** with at least one project created" \
        not in install
    # (v0.15.2: what you need, in INSTALL.md for the extension and in
    # the Terminal guide for the other routes)
    guide = (REPO / "docs/installing-from-the-terminal.md").read_text(
        encoding="utf-8")
    needs = (install[install.index("## What you need"):
                     install.index("## Installing the extension")]
             + guide[guide.index("## What you need"):
                     guide.index("## Installing from PyPI")])
    flat_needs = " ".join(needs.split())
    assert ("The default tool set, `full`, includes creating a project: "
            "the assistant") in flat_needs
    assert "EXEGETE_TOOLSET=lifecycle" not in needs
    # Since the owner's ruling of 7 October 2026: optional, with what it
    # does that Exegete does not do yet; v0.14.3: documents
    # come in through Exegete, so the list starts with images, audio and
    # video
    flat_needs = " ".join(needs.split())
    assert (("**QualCoder, optional.** QualCoder is free software for "
             "qualitative analysis. Today it does what Exegete does not do "
             "yet: bringing in images, audio and video")) in flat_needs
    assert (("Documents need no other program: since 0.14.3, Exegete brings "
             "in documents itself with `import_documents`")) in flat_needs
    # The facts it rests on: the extension's tool set defaults to full
    # (after 0.15.1 its switch, off by default, and no tool set passed),
    # which has create_project since 0.15.0 on every route (not core), and
    # a file is imported from text passed in the call
    manifest = json.loads((REPO / "packaging" / "desktop-extension" /
                           "manifest.in.json").read_text(encoding="utf-8"))
    assert manifest["user_config"]["small_toolset"]["default"] is False
    assert "EXEGETE_TOOLSET" not in manifest["server"]["mcp_config"]["env"]
    assert "create_project" not in server.CORE_TOOLSET
    assert "create_project" in server.mcp._tool_manager._tools
    params = inspect.signature(server.import_text_file).parameters
    assert "content" in params and "path" not in params


def test_privacy_says_the_export_guard_decides_by_the_folder():
    privacy = _doc("PRIVACY.md")
    assert "No export can be written into this folder" not in privacy
    assert "on macOS and Windows, whose file systems ignore" not in privacy
    # 0.14.2: the guard decides by which folder a path really is, so the
    # gap macOS had (another letter case got through) is closed; the
    # behaviour is tested on real folders in test_v0143_path_identity.py.
    assert "not yet caught (the guard is fixed in v0.15)" not in privacy
    assert ("export tools refuse paths inside this folder, and inside the "
            "project folder, by which folder a path really is, not by how "
            "it is spelled") in _flat(privacy)
    # (v0.15.4, the readability reading: the history a sentence of its
    # own)
    assert "Before 0.14.2, a Mac let such a spelling through." in \
        _flat(privacy)


def test_the_changelog_says_what_the_assistant_is_told():
    entry = _changelog_entry()
    assert ("Before starting a session the assistant is told to ask three "
            "things") in entry
    assert ("The server cannot tell whether an instruction holds the "
            "researcher's answers: check the instruction the session "
            "records (`get_coding_session_info` shows it).") in entry
    assert "the assistant is told to offer a short pilot" in entry
    assert "Before starting a session the assistant asks" not in entry
    # What an interpretive reading may rest on, as GROUNDING_RULES says
    assert "**What an interpretive reading may rest on.**" in entry
    assert ("never on outside facts or assumptions about the participant, "
            "their group or what is typical") in entry
    # (0.15.3: the rule read "the person" where 0.14's entry, above,
    # says "the participant", so that it held for any document; v0.15.5,
    # the new brief: that a reading rests on the person's own words, with
    # what is typical of a group weighed with care, is an indication, not
    # a rule, as the owner's statement on method says)
    grounding = _flat(server.GROUNDING_RULES)
    assert "never on outside facts" not in grounding
    assert ("That a reading normally rests on the person's own words, and "
            "that what is typical of a group is something to weigh with "
            "care, is an indication you weigh, not a rule.") in grounding
    assert ("The review does not yet show a passage a reason draws on from "
            "elsewhere (planned for v0.15): open the file the reason "
            "names.") in entry


def test_the_changelog_names_no_book_and_quotes_the_memo_line():
    entry = _changelog_entry()
    assert ('The methods notes no longer list "code everything" among the '
            'requests to reframe.') in entry
    assert "Saldaña" not in entry
    assert "to read through it" not in entry
    assert "the assistant to use it to focus its reading" in entry
    # the served line it reports
    source = _flat(inspect.getsource(server.start_coding_session))
    assert 'use it to focus your " "reading' in source


def test_the_changelog_on_ci_and_cowork():
    entry = _changelog_entry()
    assert ("CI green on every merge (six jobs until the extension merged, "
            "ten since, with the extension built on all three platforms "
            "and the builds compared)") in entry
    assert "then CI on ten jobs" not in entry
    assert ("In Claude Code's auto mode a read-only tool is approved and a "
            "classifier decides on the rest (Cowork's Auto approves a "
            "read-only tool only when it is set to always allow)") in entry
    assert "Claude Code's and Cowork's auto modes" not in entry


def test_the_guide_reads_every_suggestion():
    guide = _doc("AI_CODING_GUIDE.md")
    assert "**Read every suggestion, whatever its reading**" in guide
    assert ("check that the code is right for the study. A passage can "
            "state what a code names and still not be what your study "
            "means by it") in guide
    assert ("**For an interpretive one, read the words its reason "
            "points to**") in guide
    # (v0.15.2: what the review shows, with no "not yet")
    assert ("The review shows the passage in its own paragraph or speaker "
            "turn, so to read a passage drawn on from elsewhere, open the "
            "file the reason gives.") in guide
    assert "not yet show" not in guide
    # (v0.15.3, the readability reading: the lens in the reader's words,
    # what was asked, the fact unchanged)
    assert ("How many readings are interpretive depends on what you asked "
            "the assistant to look for, not on the quality of the "
            "coding.") in guide
    for gone in ("Spot check the explicit ones", "Read the interpretive "
                 "ones closely", "in so many words"):
        assert gone not in guide, gone
    # the three questions as what Claude is told, the default named
    # (v0.15.3, the readability reading: a sentence each)
    assert ("There is no default instruction: Exegete refuses to start a "
            "session without one.") in guide
    assert ("It cannot tell whether the instruction holds your answers, "
            "though, so check what the session records.") in guide
    assert ("The instruction is where you say what counts as stated for "
            "your study") in guide


def test_the_guide_decides_each_item():
    # (v0.15.3: the workflow guide's steps and examples are in the one
    # coding guide, which says each thing once: the researcher decides
    # on each suggestion, in its opening, rather than in three places)
    guide = _doc("AI_CODING_GUIDE.md")
    assert "you decide on each one in the conversation" in guide
    assert "full control" not in guide
    for gone in ("at least a few suggestions", "at least some suggestions",
                 "The first 4 look good", "Claude remembers"):
        assert gone not in guide, gone
    assert ("All five look good. Show me the Career Satisfaction and "
            "Professional Development suggestions.") in guide
    assert "Show me 1, 3, 4 and 5 too" in guide
    # (v0.15.3, the readability reading: the conversation, the guide's
    # one word for it; the fix round: the file is on the computer, and
    # its passages went through the conversation too; v0.15.4: the file
    # is inside the project, in its sessions folder)
    assert ("Exegete keeps the session in a file of its own inside the "
            "project") in guide
    assert "The passages are in the conversation as well." in guide
    # (the fix round's reader: the ban is the Sessions section's fact)
    sessions = guide[guide.index("### Sessions "):]
    sessions = sessions[:sessions.index(" ### ", 1)]
    assert "not in the conversation" not in sessions


def test_the_guide_s_examples_quote_their_words():
    # (v0.15.3: the workflow guide's examples, in the one coding guide)
    workflow = _doc("AI_CODING_GUIDE.md")
    # the explicit example names what the code names; the interpretive
    # one quotes the words it rests on (as record_suggestions' example)
    assert ('Text: "The workload is the main source of stress in my '
            'job..." Reading: explicit') in workflow
    assert "Direct expression of feeling overwhelmed" not in workflow
    assert ('Reason: The participant does not name stress; "constant '
            'interruptions", "impossible to focus" and "exhausted" are '
            'read as workplace stress.') in workflow
    assert "inability to focus" not in workflow
    # reading, not ranking
    assert ("**If your study wants only what participants state, ask for "
            "explicit passages only:**") in workflow
    assert "where the codes blur" not in workflow
    assert "# Review every suggestion: do you share each interpretive " \
        "reading?" in workflow
    # (v0.15.2: told once, in the coding guide, and pointed to; v0.15.3:
    # one guide, which tells it once, under "Reviewing suggestions")
    assert workflow.count("may draw on") == 1
    reviewing = workflow[workflow.index("### Reviewing suggestions"):]
    assert "may draw on" in reviewing[:reviewing.index("### ", 4)]
    assert "not yet show" not in workflow
