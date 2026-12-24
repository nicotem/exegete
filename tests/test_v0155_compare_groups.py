# SPDX-License-Identifier: LGPL-3.0-or-later
"""compare_coders' count of differing passages (0.15.5).

A differing passage is a stretch of one file, for one code, made of the
characters either side coded, joined where they overlap or touch, that
the two sides did not both code throughout
(COMPARISON_METHOD["differing_passages"]). The stretches are pinned
against a count made one character at a time.
"""

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from exegete.database import QualcoderDatabase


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
