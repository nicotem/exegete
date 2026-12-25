### Changed

- **What the assistant is told about comparing codings.** Exegete's
  brief, the text that tells the assistant how to work with you, has a
  principle on the checks beyond the assistant's own reading. It now
  says that the assistant may be one of the two coders in an agreement
  figure, as a convergence check, and that, even where you partly
  oversee its codings, any comparison between your own coding and
  AI-assisted coding is bound to be useful. Its bullet on
  compare_coders, among the rules the tools give, now sets out the three
  groups compared: your hand codings, the suggestions you approved and
  the codings marked as dictated. It adds that compare_coders says which
  it compares unless you ask otherwise and what such a comparison shows,
  as well as why it is not between independent coders.

### For contributors

- A test in `tests/test_v0155_compare_groups.py` holds the three
  sentences added to the brief's principle 8, word for word, right after
  "shows less.", and the bullet on comparing codings as the last of the
  brief's section 9. Each fails if its words are dropped or moved.
