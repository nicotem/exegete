# SPDX-License-Identifier: LGPL-3.0-or-later
"""v0.15.5: two repairs before the assessment
(qc40-ai-study/v015/DESIGN_0155_repairs-names.md).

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

The tests pin facts, on the conftest's fixture project made a QualCoder
4.0 project that hides a coder (test_qc40_visibility.py).
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import exegete.server as server

from test_qc40_visibility import HIDDEN, _apply_visibility_schema, _reopen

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
