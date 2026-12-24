# SPDX-License-Identifier: LGPL-3.0-or-later
"""compare_coders' count of differing passages (0.15.5).

A differing passage is a stretch of one file, for one code, made of the
characters either side coded, joined where they overlap or touch, that
the two sides did not both code throughout
(COMPARISON_METHOD["differing_passages"]). The stretches are pinned
against a count made one character at a time, and the counts in the
answer against each other and against that count.
"""

import json
import random

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

import exegete.server as server
import track5_helpers as H
from exegete.database import QualcoderDatabase

SECOND = "Second Coder"
LENGTHS = {1: 78, 2: 37}     # interview.txt and notes.txt, in conftest


def _by_character(a_spans, b_spans):
    """The differing passages found one character at a time: each run of
    characters either side coded, kept when some character in it was
    coded by one side alone, with the runs that side a alone and side b
    alone coded."""
    end = max([stop for _, stop in list(a_spans) + list(b_spans)] + [0])
    in_a = [False] * end
    in_b = [False] * end
    for spans, marks in ((a_spans, in_a), (b_spans, in_b)):
        for start, stop in spans:
            for x in range(start, stop):
                marks[x] = True

    def runs(low, high, inside):
        found, x = [], low
        while x < high:
            if inside(x):
                first = x
                while x < high and inside(x):
                    x += 1
                found.append([first, x])
            else:
                x += 1
        return found

    passages = []
    for low, high in runs(0, end, lambda x: in_a[x] or in_b[x]):
        a_only = runs(low, high, lambda x: in_a[x] and not in_b[x])
        b_only = runs(low, high, lambda x: in_b[x] and not in_a[x])
        if a_only or b_only:
            passages.append((low, high, a_only, b_only))
    return passages


# =============================================================================
# 10. THE PASSAGES, AGAINST A COUNT MADE CHARACTER BY CHARACTER
# =============================================================================

CASES = {
    "disjoint": ([(0, 10)], [(20, 30)],
                 [(0, 10, [[0, 10]], []), (20, 30, [], [[20, 30]])]),
    "one character apart": ([(0, 10)], [(11, 20)],
                            [(0, 10, [[0, 10]], []),
                             (11, 20, [], [[11, 20]])]),
    "nested": ([(0, 30)], [(10, 20)],
               [(0, 30, [[0, 10], [20, 30]], [])]),
    "touching": ([(0, 10)], [(10, 20)],
                 [(0, 20, [[0, 10]], [[10, 20]])]),
    "touching within one side": ([(0, 5), (5, 10)], [],
                                 [(0, 10, [[0, 10]], [])]),
    "identical": ([(5, 15)], [(5, 15)], []),
    "one side coded twice": ([(5, 15), (5, 15)], [(5, 15)], []),
    "partly overlapping": ([(0, 20)], [(10, 30)],
                           [(0, 30, [[0, 10]], [[20, 30]])]),
    "shared in the middle": ([(0, 10), (20, 30)], [(5, 25)],
                             [(0, 30, [[0, 5], [25, 30]], [[10, 20]])]),
    "out of order": ([(20, 30), (0, 10)], [],
                     [(0, 10, [[0, 10]], []), (20, 30, [[20, 30]], [])]),
    "side a empty": ([], [(5, 10)], [(5, 10, [], [[5, 10]])]),
    "side b empty": ([(5, 10)], [], [(5, 10, [[5, 10]], [])]),
    "both sides empty": ([], [], []),
    "a coding of no characters": ([(5, 5)], [], []),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_passages_of_each_case_are_those_counted_by_character(name):
    a_spans, b_spans, expected = CASES[name]
    found = QualcoderDatabase._differing_passages(a_spans, b_spans)
    assert found == expected
    assert found == _by_character(a_spans, b_spans)


_SPANS = st.lists(
    st.tuples(st.integers(0, 60), st.integers(0, 15)).map(
        lambda t: (t[0], t[0] + t[1])),
    min_size=0, max_size=6)


@settings(max_examples=300, deadline=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(a_spans=_SPANS, b_spans=_SPANS)
def test_the_passages_of_any_codings_are_those_counted_by_character(
        a_spans, b_spans):
    """Spans in any order, overlapping, touching or of no characters."""
    found = QualcoderDatabase._differing_passages(a_spans, b_spans)
    assert found == _by_character(a_spans, b_spans)


# =============================================================================
# 11. THE COUNTS ADD UP: FILES TO THEIR CODE, CODES TO THE WHOLE
# =============================================================================

def _code(project_path, ctid, cid, fid, pos0, pos1, owner):
    H.execute(project_path,
              "INSERT INTO code_text (ctid, cid, fid, seltext, pos0, pos1, "
              "owner, date, memo, important) VALUES (?,?,?,'x',?,?,?,?,'',0)",
              (ctid, cid, fid, pos0, pos1, owner, "2024-01-15"))


def _reopen(project_path):
    if server.db is not None:
        try:
            server.db.close()
        except Exception:
            pass
    server.db = QualcoderDatabase(project_path)


def _counts(out):
    """{code_id: (its count, {file_id: the file's count})} and overall's."""
    codes = {row["code_id"]: (row["differing_passages"],
                              {f["file_id"]: f["differing_passages"]
                               for f in row.get("files", [])})
             for row in out["per_code"]}
    return codes, out["overall"]["differing_passages"]


def _assert_they_add_up(out):
    for row in out["per_code"]:
        assert row["differing_passages"] == sum(
            f["differing_passages"] for f in row["files"]), row["code_id"]
    assert out["overall"]["differing_passages"] == sum(
        row["differing_passages"] for row in out["per_code"])
    values = [out["overall"]["differing_passages"]] + [
        row["differing_passages"] for row in out["per_code"]] + [
        f["differing_passages"] for row in out["per_code"]
        for f in row["files"]]
    # a count, never a list of passages or their positions
    assert all(type(value) is int for value in values)


class TestTheCountsAddUp:
    """Breaks if a passage is counted twice, in a file, a code or the
    whole, or if the count of a code depends on per_file."""

    def test_by_file_by_code_and_overall(self, setup_server,
                                         qualcoder_db_path):
        # TestCoder (conftest): Stress [24, 55) and Coping [57, 77) in
        # file 1.
        _code(qualcoder_db_path, 30, 1, 1, 31, 60, SECOND)       # partly
        _code(qualcoder_db_path, 31, 1, 2, 5, 10, "TestCoder")
        _code(qualcoder_db_path, 32, 1, 2, 0, 5, SECOND)         # touching
        _code(qualcoder_db_path, 33, 1, 2, 10, 20, SECOND)       # touching
        _code(qualcoder_db_path, 34, 1, 2, 25, 30, SECOND)       # apart
        _code(qualcoder_db_path, 35, 2, 1, 57, 77, SECOND)       # identical
        _code(qualcoder_db_path, 36, 2, 2, 0, 37, SECOND)        # one side
        _reopen(qualcoder_db_path)
        out = json.loads(server.compare_coders(
            coder_a="TestCoder", coder_b=SECOND, per_file=True))
        _assert_they_add_up(out)
        assert _counts(out) == ({1: (3, {1: 1, 2: 2}),
                                 2: (1, {1: 0, 2: 1})}, 4)
        without = json.loads(server.compare_coders(
            coder_a="TestCoder", coder_b=SECOND))
        assert [row["differing_passages"] for row in without["per_code"]] \
            == [row["differing_passages"] for row in out["per_code"]]
        assert without["overall"]["differing_passages"] == 4

    def test_with_codings_made_at_random(self, setup_server,
                                         qualcoder_db_path):
        """Each file's count is the count made character by character over
        the two coders' codings, clipped to the file's end as the
        comparison clips them."""
        rng = random.Random(20261224)
        H.execute(qualcoder_db_path, "DELETE FROM code_text")
        spans = {}
        seen = set()
        ctid = 100
        for owner in ("TestCoder", SECOND):
            for _ in range(40):
                fid, cid = rng.choice([1, 2]), rng.choice([1, 2])
                pos0 = rng.randrange(0, LENGTHS[fid] + 3)
                pos1 = pos0 + rng.randrange(0, 25)
                if (cid, fid, pos0, pos1, owner) in seen:
                    continue
                seen.add((cid, fid, pos0, pos1, owner))
                _code(qualcoder_db_path, ctid, cid, fid, pos0, pos1, owner)
                ctid += 1
                clipped = (min(pos0, LENGTHS[fid]), min(pos1, LENGTHS[fid]))
                sides = spans.setdefault((cid, fid), {"TestCoder": [],
                                                      SECOND: []})
                sides[owner].append(clipped)
        _reopen(qualcoder_db_path)
        out = json.loads(server.compare_coders(
            coder_a="TestCoder", coder_b=SECOND, per_file=True))
        _assert_they_add_up(out)
        codes, overall = _counts(out)
        expected = {cid: {} for cid in codes}
        for (cid, fid), sides in spans.items():
            found = len(_by_character(sides["TestCoder"], sides[SECOND]))
            if any(b > a for a, b in sides["TestCoder"] + sides[SECOND]):
                expected[cid][fid] = found
        assert {cid: files for cid, (_, files) in codes.items()} == expected
        assert overall == sum(sum(files.values())
                              for files in expected.values())
        assert overall > 0
