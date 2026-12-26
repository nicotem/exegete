# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: two repairs before the assessment
(qc40-ai-study/v015/DESIGN_0155_repairs-names.md).

The earlier file beside exegete.json. qualcoder_mcp.json, Exegete's own
earlier AI coder name file, may hold names an older copy of Exegete
wrote. Where exegete.json reads whole but that file cannot be read in
full for those names, the names are not all known, a fourth kind of
damage, "earlier", said after exegete.json's own three: no AI-assisted
share in counts, no group in compare_coders, and set_project_coder_name
refuses, each naming the two files and no coder. A file whose list or
current entry fails validation is left unmarked by every write beside
exegete.json, so that a repair still brings its names back; the move
from the earlier file alone marks it as before.

What this file pins, after the design's tests, with exegete.json set and
two codings under the AI coder name (one marked as dictated):

1. The earlier file not JSON: the kind is "earlier"; get_coding_frequencies
   and get_case_code_matrix give no share, the note naming both files.
2. compare_coders applies no group and says why, refuses a group given,
   refuses a name not among those known given as both coders, naming the
   file and no coder, and compares a known one with itself.
3. set_project_coder_name refuses with the new way out, and reads each
   file once per call.
4. A file whose list (a bad entry, a string, an object, a number, false)
   or current entry fails validation: "earlier", its entries that
   validate still among the names.
5. No earlier file, a marked one (its list damaged too), an unmarked one
   read whole, one at version 1.0 and one at version 1 holding moved_to:
   all known, the answers as before.
6. A link at the earlier name (not followed), a folder, JSON that is not
   an object, version 3, and an lstat refused (for that call alone):
   "earlier".
7. Both files unreadable: "unreadable", as before.
8. The earlier file alone: as before.
11. A file whose names cannot all be read, beside exegete.json, after a
    write that carries an owner (create_code), set_project_ai_coder_name
    and set_project_reading_labels: byte-identical, unmarked, "earlier",
    its valid entries in the history, the setters' answers and the
    project read saying so; repaired, the next write marks it.
12. The earlier file alone, its list damaged: moved and marked, as before.
13. exegete.json unreadable, put aside by set_project_ai_coder_name: the
    earlier file beside it stays unmarked, and the kind is "earlier".
14. The changelog claims the mark left undone, and what the project read
    and the setters say of it, for a file beside exegete.json whose list
    or current entry fails validation alone: one that is not JSON was
    never marked, and they say nothing of it (fix round 1).
15. Repaired, the file is marked by a write that needs the AI coder name,
    never by one that needs none (rename_code); the served words and the
    changelog promise the mark for the first kind alone (fix round 1).
16. The words for a file left unmarked keep the warning that removing
    exegete.json alone brings back the name it holds, without the advice
    to move both files out of the project folder (fix round 1; the advice
    was to remove both until the leftovers piece).
17. Where exegete.json can be read, the project reads and the two setters
    suggest moving an earlier file a mark failed on, or both files, out
    of the project folder and keeping them, never removing either; where
    it cannot be read, the hint still says to remove both, and the
    changelog's claim says where it holds (the leftovers piece, fix round
    1).

The blank coder. A coder argument that is empty or only spaces means no
coder (database.py, normalize_coder). get_coded_segments now gives
`codings_suppressed`, the count of a code's codings by hidden coders, for
such a coder as for none; export_coded_segments_report reads it as no
coder in its rows, its txt header and its answer, and a name with spaces
around it as the name within, as its check of the name reads it; and
get_coding_report_rows reads it so for any caller.

What this file pins, after the design's tests:

9. get_coded_segments with a coder "" or "   " on a project that hides a
   coder: `codings_suppressed` as with no coder, and no hidden coder's
   name in the answer.
10. export_coded_segments_report with a coder "   ": every coder's rows,
    "Coding by: All coders" and `filters.coder` as with no coder; with
    " Sam ": Sam's rows, "Coding by: Sam" and `filters.coder` "Sam";
    get_coding_report_rows with "   " every coder's rows, with " Sam "
    Sam's.

The tests pin facts and refusals, the served sentences read from
texts.py and from the builders in server.py, on the conftest's fixture
project (for the blank coder, made a QualCoder 4.0 project that hides a
coder, test_qc40_visibility.py).
"""

import json
import logging
import os
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

import exegete.server as server
from exegete import project_settings as ps
from exegete import texts
from exegete.database import DICTATED_MARKS
from exegete.project_settings import (DEFAULT_AI_CODER_NAME, OLD_SIDECAR_NAME,
                                      SIDECAR_NAME, read_sidecar)

from test_qc40_visibility import HIDDEN, _apply_visibility_schema, _reopen
from test_v014_coding_loop import call, jcall

POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32",
    reason="symlink creation on Windows needs a privilege")

# =============================================================================
# THE EARLIER FILE BESIDE EXEGETE.JSON
# =============================================================================

OLD = OLD_SIDECAR_NAME
AI = DEFAULT_AI_CODER_NAME          # the fixture project's AI coder name
PERSON = "TestCoder"                # the fixture's researcher
EARLIER = "Model Earlier"           # the name the earlier file holds now
OLDER = "Model Older"               # a name only its list holds
NEW_NAME = "Model New"
SET_AT = "2026-09-01T10:00:00+01:00"
TEXT = ("This is interview text. I feel stressed about deadlines. I cope by "
        "exercising.")                  # file 1, in conftest
BAD = {"name": "Ann #####"}          # an entry no read validates


def earlier_words():
    """The new kind's damage and its way out, from texts.py."""
    return texts.CODER_NAME_AI_FILE_DAMAGE["earlier"]


def entry(name):
    return {"name": name, "set_at": SET_AT, "note": "",
            "host_declaration": None}


def write_earlier(project, version=1, **keys):
    """qualcoder_mcp.json as 0.12 to 0.14 wrote it, `keys` over its own:
    EARLIER now, OLDER and EARLIER in its list. Returns its bytes."""
    data = {"format": ps.SIDECAR_FORMAT, "format_version": version,
            "written_by": "qualcoder-mcp 0.14.0", "updated": SET_AT,
            "ai_coder_name": entry(EARLIER),
            "ai_coder_name_history": [entry(OLDER), entry(EARLIER)]}
    data.update(keys)
    raw = json.dumps(data, indent=2).encode("utf-8")
    (project / OLD).write_bytes(raw)
    return raw


# The files whose names cannot all be read: the keys over write_earlier's,
# and the names that still validate (the current entry, or the list)
DAMAGED = {
    "a bad entry in the list": (
        {"ai_coder_name_history": [entry(OLDER), BAD]}, [EARLIER]),
    "a string": ({"ai_coder_name_history": OLDER}, [EARLIER]),
    "an object": ({"ai_coder_name_history": entry(OLDER)}, [EARLIER]),
    "a number": ({"ai_coder_name_history": 3}, [EARLIER]),
    "false": ({"ai_coder_name_history": False}, [EARLIER]),
    "a damaged current entry": ({"ai_coder_name": BAD}, [OLDER, EARLIER]),
}


@pytest.fixture
def named(setup_server, qualcoder_db_path):
    """The fixture project, its AI coder name set in exegete.json, with
    two codings under that name, the second marked as dictated."""
    project = Path(qualcoder_db_path)
    with closing(sqlite3.connect(project / "data.qda")) as conn:
        conn.executemany(
            "INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, "
            "date, memo, important) VALUES (?, 1, ?, ?, ?, ?, '2026-12-26', "
            "?, 0)",
            [(1, TEXT[24:55], 24, 55, AI, ""),
             (2, TEXT[57:77], 57, 77, AI, DICTATED_MARKS[0])])
        conn.commit()
    _reopen(str(project))
    return project


def kind():
    """The damage one call reads (None: every name known), and the names."""
    names, unknown, _ = server._ai_names_for_comparison()
    return unknown


def names():
    return server._ai_names_for_comparison()[0]


def share_not_given(kind_, file=SIDECAR_NAME):
    return texts.AI_SHARE_NOT_GIVEN.format(
        file=file, damage=texts.CODER_NAME_AI_FILE_DAMAGE[kind_][0])


# This piece's changelog fragment, or CHANGELOG.md once the release is
# assembled and the fragments deleted
FRAGMENT = (Path(__file__).resolve().parent.parent / "changelog.d"
            / "repairs-names.md")


def said_left_unmarked():
    """Each list item of the changelog that says the earlier file is left
    unmarked, naming set_project_reading_labels among the tools that say
    so, its lines joined."""
    path = (FRAGMENT if FRAGMENT.is_file()
            else FRAGMENT.parent.parent / "CHANGELOG.md")
    items = re.split(r"\n(?=- )", path.read_text(encoding="utf-8"))
    return [joined for joined in (" ".join(item.split()) for item in items)
            if "left unmarked" in joined
            and "set_project_reading_labels" in joined]


def counting_reads(monkeypatch):
    """{file name: reads}, every read of either file counted."""
    reads = {}
    real = ps._read_raw

    def counted(path):
        reads[Path(path).name] = reads.get(Path(path).name, 0) + 1
        return real(path)
    monkeypatch.setattr(ps, "_read_raw", counted)
    return reads


class TestTheNamesNotAllKnown:

    def test_1_the_counts_give_no_share(self, named):
        (named / OLD).write_text("{not json", encoding="utf-8")
        assert kind() == "earlier"
        note = share_not_given("earlier")
        raw = call("get_coding_frequencies")
        answer = json.loads(raw)
        assert answer["ai_share_note"] == note
        assert not {"total_ai_assisted", "total_dictated",
                    "ai_coder_names"} & set(answer)
        assert not any({"ai_assisted", "dictated"} & set(code)
                       for code in answer["codes"])
        plain = json.loads(json.dumps(server.db.get_case_code_matrix()))
        matrix = jcall("get_case_code_matrix")
        assert matrix.pop("ai_share_note") == note
        assert matrix == plain
        # the two files by name, no coder and no path
        assert SIDECAR_NAME in note and OLD in note
        assert AI not in note and str(named) not in raw

    def test_2_compare_coders_applies_no_group(self, named):
        (named / OLD).write_text("{not json", encoding="utf-8")
        damage = earlier_words()[0]
        answer = jcall("compare_coders", coder_a=PERSON, coder_b=AI)
        assert (answer["group_a"], answer["group_b"]) == ("all", "all")
        assert texts.COMPARE_GROUPS_NOT_APPLIED.format(
            file=SIDECAR_NAME, damage=damage) in answer["notes"]
        for group in ("ai_assisted", "dictated"):
            assert jcall("compare_coders", coder_a=PERSON, coder_b=AI,
                         ai_group=group) == {
                "error": texts.COMPARE_GROUP_NAMES_NOT_ALL_KNOWN.format(
                    group=group, file=SIDECAR_NAME, damage=damage)}
        # One name as both coders: one not among those known is refused,
        # naming the file and no coder; one among them is compared with
        # itself, in its two kinds
        raw = call("compare_coders", coder_a=PERSON, coder_b=PERSON)
        assert json.loads(raw) == {
            "error": texts.COMPARE_SAME_NAME_NOT_ALL_KNOWN.format(
                file=SIDECAR_NAME, damage=damage)}
        assert PERSON not in raw
        answer = jcall("compare_coders", coder_a=AI, coder_b=AI)
        assert (answer["group_a"], answer["group_b"]) == ("ai_assisted",
                                                          "dictated")

    def test_3_set_project_coder_name_refuses_and_reads_each_file_once(
            self, named, monkeypatch):
        (named / OLD).write_text("{not json", encoding="utf-8")
        name = "New Person"
        damage, way_out = earlier_words()
        reads = counting_reads(monkeypatch)
        assert jcall("set_project_coder_name", name=name) == {
            "error": texts.CODER_NAME_AI_UNCHECKED_REFUSAL.format(
                file=SIDECAR_NAME, damage=damage, name=name,
                way_out=way_out.format(name=name))}
        assert reads == {SIDECAR_NAME: 1, OLD: 1}
        # exegete.json's own list damaged, refused before this version
        # too: still one read of each file
        data = json.loads((named / SIDECAR_NAME).read_text(encoding="utf-8"))
        data["ai_coder_name_history"] = [BAD]
        (named / SIDECAR_NAME).write_text(json.dumps(data), encoding="utf-8")
        reads.clear()
        damage, way_out = texts.CODER_NAME_AI_FILE_DAMAGE["list"]
        assert jcall("set_project_coder_name", name=name) == {
            "error": texts.CODER_NAME_AI_UNCHECKED_REFUSAL.format(
                file=SIDECAR_NAME, damage=damage, name=name,
                way_out=way_out.format(name=name))}
        assert reads == {SIDECAR_NAME: 1, OLD: 1}

    @pytest.mark.parametrize("form", list(DAMAGED))
    def test_4_a_file_whose_names_cannot_all_be_read(self, named, form):
        keys, valid = DAMAGED[form]
        raw = write_earlier(named, **keys)
        assert kind() == "earlier"
        # its entries that validate are still among the names
        assert names() == [AI, *valid]
        assert jcall("get_coding_frequencies")["ai_share_note"] == \
            share_not_given("earlier")
        assert (named / OLD).read_bytes() == raw

    @pytest.mark.parametrize("keys, known", [
        pytest.param(None, [AI], id="none"),
        pytest.param({"version": 2, "moved_to": SIDECAR_NAME}, [AI],
                     id="marked"),
        pytest.param({"version": 2, "moved_to": SIDECAR_NAME,
                      "ai_coder_name_history": [BAD]}, [AI],
                     id="marked, its list damaged"),
        pytest.param({}, [AI, OLDER, EARLIER], id="unmarked, read whole"),
        pytest.param({"version": 1.0}, [AI, OLDER, EARLIER],
                     id="version 1.0"),
        pytest.param({"moved_to": SIDECAR_NAME}, [AI, OLDER, EARLIER],
                     id="version 1 holding moved_to"),
    ])
    def test_5_every_name_known_as_before(self, named, keys, known):
        if keys is None:
            (named / OLD).unlink()
        else:
            write_earlier(named, **keys)
        before = (named / OLD).read_bytes() if keys is not None else None
        assert kind() is None
        assert names() == known
        answer = jcall("get_coding_frequencies")
        assert answer["ai_coder_names"] == known
        assert answer["ai_share_note"] == texts.AI_SHARE_NOTE
        compared = jcall("compare_coders", coder_a=PERSON, coder_b=AI)
        assert (compared["group_a"], compared["group_b"]) == ("all",
                                                              "ai_assisted")
        # set_project_coder_name passes the check of the names, to the
        # next check: the fixture's work under the researcher's name
        current = server.get_db().get_project_info()["coder_name"]
        assert jcall("set_project_coder_name", name="New Person") == {
            "error": server._coder_name_change_refusal(server.get_db(),
                                                       current)}
        if keys is not None:
            assert (named / OLD).read_bytes() == before

    @POSIX_ONLY
    def test_6_a_link_at_the_earlier_name_is_not_followed(self, named,
                                                          tmp_path):
        outside = tmp_path / "outside" / OLD
        outside.parent.mkdir()
        raw = write_earlier(named, ai_coder_name=entry("Outside Name"))
        (named / OLD).rename(outside)
        (named / OLD).symlink_to(outside)
        assert kind() == "earlier"
        assert "Outside Name" not in names()
        assert outside.read_bytes() == raw

    @pytest.mark.parametrize("form", ["a folder", "not an object",
                                      "version 3"])
    def test_6_anything_else_at_the_name(self, named, form):
        old = named / OLD
        old.unlink()
        if form == "a folder":
            old.mkdir()
        elif form == "not an object":
            old.write_text(json.dumps([entry(EARLIER)]), encoding="utf-8")
        else:
            write_earlier(named, version=3)
        assert kind() == "earlier"
        assert names() == [AI]

    def test_6_an_lstat_refused_counts_for_that_call_alone(
            self, named, monkeypatch):
        write_earlier(named)
        real = os.lstat

        def refused(path, *args, **kwargs):
            if Path(path).name == OLD:
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, *args, **kwargs)
        monkeypatch.setattr(os, "lstat", refused)
        assert kind() == "earlier"
        monkeypatch.undo()
        assert kind() is None
        assert names() == [AI, OLDER, EARLIER]

    def test_7_both_files_unreadable_as_before(self, named):
        (named / SIDECAR_NAME).write_text("{not json", encoding="utf-8")
        (named / OLD).write_text("{not json", encoding="utf-8")
        assert kind() == "unreadable"
        assert jcall("get_coding_frequencies")["ai_share_note"] == \
            share_not_given("unreadable")
        damage, way_out = texts.CODER_NAME_AI_FILE_DAMAGE["unreadable"]
        assert jcall("set_project_coder_name", name="New Person") == {
            "error": texts.CODER_NAME_AI_UNCHECKED_REFUSAL.format(
                file=SIDECAR_NAME, damage=damage, name="New Person",
                way_out=way_out.format(name="New Person"))}

    @pytest.mark.parametrize("keys, want, known", [
        pytest.param(None, "unreadable", [AI], id="not JSON"),
        pytest.param({"ai_coder_name_history": [entry(OLDER), BAD]}, "list",
                     [EARLIER, AI], id="its list damaged"),
        pytest.param({}, None, [EARLIER, OLDER, AI], id="read whole"),
    ])
    def test_8_the_earlier_file_alone_as_before(self, named, keys, want,
                                                known):
        (named / SIDECAR_NAME).unlink()
        if keys is None:
            (named / OLD).write_text("{not json", encoding="utf-8")
        else:
            write_earlier(named, **keys)
        assert kind() == want
        assert names() == known
        note = jcall("get_coding_frequencies")["ai_share_note"]
        assert note == (texts.AI_SHARE_NOTE if want is None
                        else share_not_given(want, file=OLD))


class TestTheMarks:

    @pytest.mark.parametrize("form", list(DAMAGED))
    def test_11_a_file_whose_names_cannot_all_be_read_is_left_unmarked(
            self, named, form, caplog):
        keys, valid = DAMAGED[form]
        raw = write_earlier(named, **keys)
        old = named / OLD
        held = None if form == "a damaged current entry" else EARLIER
        left = ps.EarlierFile(ps.EARLIER_LEFT_UNMARKED, old, held)
        # Its own words, not those of a mark that failed, which promise a
        # mark: the file by name, no path, and the name it holds, if any,
        # with what removing exegete.json alone would do, as before
        failed = left._replace(status=ps.EARLIER_NOT_MARKED)
        hint = server._earlier_file_hint(left)
        warning = server._earlier_file_not_marked_warning(left)
        assert hint != server._earlier_file_hint(failed)
        assert warning != server._earlier_file_not_marked_warning(failed)
        for text in (hint, warning):
            assert OLD in text and str(named) not in text
            assert held is None or (f'"{held}"' in text
                                    and SIDECAR_NAME in text)

        def still_unmarked():
            assert old.read_bytes() == raw
            assert kind() == "earlier"
            history = [e["name"] for e in read_sidecar(named).history]
            assert set(valid) <= set(history)
            assert server._ai_coder_name_report()[
                "earlier_file_not_marked"] == {
                    "file": OLD, "name_it_holds": held, "hint": hint}

        caplog.set_level(logging.WARNING, logger=ps.logger.name)
        created = json.loads(server.create_code("AfterTheEarlierFile"))
        assert created.get("success") is True, created
        still_unmarked()
        # one log line, naming the file alone
        logged = [r.getMessage() for r in caplog.records
                  if r.name == ps.logger.name and OLD in r.getMessage()]
        assert logged and all(str(named) not in line and EARLIER not in line
                              for line in logged)
        answer = jcall("set_project_ai_coder_name", name=NEW_NAME)
        assert answer["success"] is True
        assert answer["earlier_file_not_marked"] == str(old)
        assert warning in answer["warnings"]
        still_unmarked()
        answer = jcall("set_project_reading_labels", use_labels=False)
        assert answer["changed"] is True
        assert answer["earlier_file_not_marked"] == OLD
        assert warning in answer["warnings"]
        still_unmarked()
        # Repaired, the next write adds its names and marks it
        write_earlier(named)
        created = json.loads(server.create_code("AfterTheRepair"))
        assert created.get("success") is True, created
        data = json.loads(old.read_text(encoding="utf-8"))
        assert (data["format_version"], data["moved_to"]) == (2, SIDECAR_NAME)
        assert kind() is None
        assert {OLDER, EARLIER} <= set(names())
        assert "earlier_file_not_marked" not in server._ai_coder_name_report()

    def test_12_the_earlier_file_alone_is_moved_and_marked_as_before(
            self, named):
        (named / SIDECAR_NAME).unlink()
        write_earlier(named, ai_coder_name_history=[entry(OLDER), BAD])
        answer = jcall("set_project_ai_coder_name", name=NEW_NAME)
        assert answer["success"] is True
        assert answer["moved_from"] == OLD
        assert "earlier_file_not_marked" not in answer
        data = json.loads((named / OLD).read_text(encoding="utf-8"))
        assert (data["format_version"], data["moved_to"]) == (2, SIDECAR_NAME)
        assert kind() is None

    def test_13_exegete_json_put_aside_leaves_the_file_beside_it_unmarked(
            self, named):
        (named / SIDECAR_NAME).write_text("{not json", encoding="utf-8")
        raw = write_earlier(named,
                            ai_coder_name_history=[entry(OLDER), BAD])
        answer = jcall("set_project_ai_coder_name", name=NEW_NAME)
        assert answer["success"] is True
        assert "replaced_unreadable_file" in answer
        assert answer["earlier_file_not_marked"] == str(named / OLD)
        assert (named / OLD).read_bytes() == raw
        assert kind() == "earlier"
        assert names() == [NEW_NAME, EARLIER, AI]

    def test_14_the_changelog_says_it_of_a_damaged_list_or_current_name(
            self, named):
        # (the review's major, fix round 1) The project read and the two
        # setters say that the earlier file is left unmarked only where
        # it is one to mark and its list or current entry fails
        # validation. One that cannot be read at all, not JSON here, was
        # never marked, before v0.15.5 or since, and they say nothing of
        # it, though the counts and the checks name it: the changelog
        # claims what they say for the first kind alone, and beside
        # exegete.json alone, since an earlier file with none beside it
        # is moved and marked as before (test 12)
        old = named / OLD
        write_earlier(named, ai_coder_name_history=[entry(OLDER), BAD])
        assert "earlier_file_not_marked" in jcall("get_current_project")
        old.write_text("{not json", encoding="utf-8")
        raw = old.read_bytes()
        assert kind() == "earlier"
        answers = [jcall("get_current_project"),
                   jcall("set_project_ai_coder_name", name=NEW_NAME),
                   jcall("set_project_reading_labels", use_labels=False)]
        assert answers[1]["success"] is True and answers[2]["changed"]
        for answer in answers:
            assert "earlier_file_not_marked" not in answer
            assert not [w for w in answer.get("warnings", []) if OLD in w]
        assert old.read_bytes() == raw
        claims = said_left_unmarked()
        assert claims
        for item in claims:
            assert "list" in item and "current" in item, item
            assert "beside" in item and "exegete.json" in item, item

    def test_15_a_write_that_needs_no_ai_coder_name_leaves_it_unmarked(
            self, named):
        # (the review's finding 13, fix round 1) Repaired, the file is read
        # whole at once; a write that needs the AI coder name marks it,
        # and one that needs none (rename_code) leaves it as it is. The
        # served words and the changelog promise the mark for the first
        # kind of write alone
        write_earlier(named, ai_coder_name_history=[entry(OLDER), BAD])
        made = json.loads(server.create_code("BeforeTheRepair"))
        assert made.get("success") is True, made
        raw = write_earlier(named)
        assert kind() is None and {OLDER, EARLIER} <= set(names())
        renamed = jcall("rename_code", code_id=made["code"]["id"],
                        new_name="RenamedAfterTheRepair")
        assert renamed.get("success") is True, renamed
        assert (named / OLD).read_bytes() == raw
        made = json.loads(server.create_code("AfterTheRepair"))
        assert made.get("success") is True, made
        data = json.loads((named / OLD).read_text(encoding="utf-8"))
        assert (data["format_version"], data["moved_to"]) == (2, SIDECAR_NAME)
        ways_out = texts.EARLIER_FILE_LEFT_UNMARKED_WAYS_OUT
        promised = [ways_out[:ways_out.index("marks it")]]
        for item in said_left_unmarked():
            promised += [s for s in item.split(". ") if "marks" in s]
        assert len(promised) > 1
        for promise in promised:
            assert "needs the AI coder name" in promise, promise

    def test_16_the_words_for_a_file_left_unmarked_never_say_remove_it(
            self, named):
        # (the review's finding 15, fix round 1) A file whose AI coder
        # names cannot all be read is to be kept, and moving it costs the
        # names only it holds. Its hint and the setters' warning keep the
        # warning that removing exegete.json alone brings back the name it
        # holds, without the advice to move both files out of the project
        # folder (to remove both, until the leftovers piece), which still
        # ends the words for a file a mark failed on
        left = ps.EarlierFile(ps.EARLIER_LEFT_UNMARKED, named / OLD, EARLIER)
        failed = left._replace(status=ps.EARLIER_NOT_MARKED)
        today = ps.removing_alone_warning(EARLIER)
        kept = ps.removing_alone_warning(EARLIER, remove_both=False)
        # the same warning, its advice left out
        assert kept != today and today.startswith(kept[:-1])
        for build in (server._earlier_file_hint,
                      server._earlier_file_not_marked_warning):
            assert build(failed).endswith(" " + today)
            assert build(left).endswith(" " + kept)
            assert today not in build(left)

    def test_17_where_exegete_json_can_be_read_no_answer_says_remove(
            self, named, monkeypatch):
        # (the fact reader's major, the leftovers piece's fix round 1)
        # Where exegete.json can be read, the project reads and the two
        # setters suggest moving an earlier file that is not marked (here
        # a mark that fails), or both files, out of the project folder
        # and keeping them, and never removing either. Where it cannot be
        # read, the hint beside an unmarked earlier file that holds a
        # name still says to remove both (project_settings.py,
        # _UNREADABLE_BESIDE_EARLIER), so the changelog's claim carries
        # that condition while it does
        real = ps.os.replace

        def replace(src, dst, *args, **kwargs):
            if Path(dst).name == OLD:
                raise PermissionError(13, "Operation not permitted", str(dst))
            return real(src, dst, *args, **kwargs)

        monkeypatch.setattr(ps.os, "replace", replace)
        write_earlier(named)
        said = [jcall("get_current_project"),
                jcall("select_project", project_path=str(named))]
        said = [answer["earlier_file_not_marked"]["hint"] for answer in said]
        warned = []
        for answer in (jcall("set_project_ai_coder_name", name=NEW_NAME),
                       jcall("set_project_reading_labels", use_labels=False)):
            warned += [w for w in answer.get("warnings", []) if OLD in w]
        removing = re.compile(r"\bremove\b", re.IGNORECASE)
        assert not [text for text in said + warned if removing.search(text)]
        # the setters' warnings on the mark (the first setter also says
        # which names it carried over)
        said += [w for w in warned if "could not be marked" in w]
        assert len(said) == 4, said
        for text in said:
            assert "out of the project folder" in text and "keep" in text, text
        (named / SIDECAR_NAME).write_text("{not json", encoding="utf-8")
        hint = jcall("get_current_project")["ai_coder_name"]["hint"]
        assert hint == ps.unreadable_message(named / SIDECAR_NAME)
        if removing.search(hint):
            claims = [s for item in said_left_unmarked()
                      for s in item.split(". ")
                      if "no longer suggest removing" in s]
            assert claims
            for claim in claims:
                assert claim.startswith("Where `exegete.json` can be read"), \
                    claim


# =============================================================================
# THE BLANK CODER
# =============================================================================

SAM = "Sam"
# Every text coding of the project with Sam's: the fixture's two by
# TestCoder, the hidden coder's three and Sam's one
EVERY_ROW = 6


@pytest.fixture
def hiding(setup_server, qualcoder_db_path):
    """The fixture project made a QualCoder 4.0 project that hides a
    coder, with three text codings under that coder."""
    _apply_visibility_schema(qualcoder_db_path)
    _reopen(qualcoder_db_path)
    return Path(qualcoder_db_path)


@pytest.fixture
def with_sam(hiding):
    """The project that hides a coder, with one coding under "Sam"."""
    with closing(sqlite3.connect(hiding / "data.qda")) as conn:
        conn.execute(
            "INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, "
            "date, memo, important) VALUES (1, 1, 'This', 0, 4, ?, "
            "'2026-12-26', '', 0)", (SAM,))
        conn.commit()
    _reopen(str(hiding))
    return hiding


def exported(tmp_path, fmt, **args):
    """export_coded_segments_report's answer and the file it wrote."""
    out = tmp_path / f"report-{len(list(tmp_path.iterdir()))}.{fmt}"
    answer = json.loads(server.export_coded_segments_report(
        str(out), format=fmt, **args))
    assert answer.get("success") is True, answer
    return answer, out.read_text(encoding="utf-8-sig")


class TestTheBlankCoder:

    @pytest.mark.parametrize("coder", ["", "   "], ids=["empty", "spaces"])
    def test_9_get_coded_segments_counts_the_hidden_codings(
            self, hiding, coder):
        plain = json.loads(server.get_coded_segments(1))
        raw = server.get_coded_segments(1, coder=coder)
        answer = json.loads(raw)
        assert plain["coder_visibility"]["codings_suppressed"] == 1
        assert answer["coder_visibility"] == plain["coder_visibility"]
        assert answer["segments"] == plain["segments"]
        # counted, never named
        assert HIDDEN not in raw

    @pytest.mark.parametrize("fmt", ["csv", "txt"])
    def test_10_a_coder_of_spaces_is_every_coder(self, with_sam, tmp_path,
                                                 fmt):
        plain, plain_file = exported(tmp_path, fmt)
        blank, blank_file = exported(tmp_path, fmt, coder="   ")
        assert plain["rows"] == blank["rows"] == EVERY_ROW
        assert blank_file == plain_file
        assert blank["filters"] == plain["filters"]
        assert blank["filters"]["coder"] == \
            "all coders (exact-match filter available)"
        if fmt == "txt":
            assert "Coding by: All coders\n" in blank_file

    @pytest.mark.parametrize("fmt", ["csv", "txt"])
    def test_10_a_name_with_spaces_around_it_is_the_name_within(
            self, with_sam, tmp_path, fmt):
        named, named_file = exported(tmp_path, fmt, coder=SAM)
        spaced, spaced_file = exported(tmp_path, fmt, coder=f" {SAM} ")
        assert named["rows"] == spaced["rows"] == 1
        assert spaced_file == named_file
        assert spaced["filters"]["coder"] == SAM
        if fmt == "txt":
            assert f"Coding by: {SAM}\n" in spaced_file

    def test_10_the_report_rows_read_a_blank_coder_as_none(self, with_sam):
        db_ = server.get_db()
        every = db_.get_coding_report_rows()
        assert len(every) == EVERY_ROW
        assert db_.get_coding_report_rows(coder="   ") == every
        sams = db_.get_coding_report_rows(coder=f" {SAM} ")
        assert [row["owner"] for row in sams] == [SAM]
        assert sams == db_.get_coding_report_rows(coder=SAM)
