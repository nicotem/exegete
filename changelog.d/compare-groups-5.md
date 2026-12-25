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

### Documents

- **Comparing codings, in the guide.** AI_CODING_GUIDE.md now says that
  you can ask the assistant to compare your own coding with the
  suggestions you approved, which is what it compares unless you ask
  otherwise, or with the codings you dictated, or with everything under
  the AI coder name together; if you code only through Exegete, it can
  compare the approved suggestions with the dictated codings. It says
  what a comparison gives, that the text of the passages where the two
  sides differ passes through the conversation when you ask to read
  them, and why none of these comparisons is between independent coders.
- **What a page of compare_coders' passages gives.** PRIVACY.md now says
  that compare_coders never gives a memo or a file path. A page of the
  passages where the two sides differ gives each passage's code and file
  names, character positions and text, cut at 1,000 characters. On file
  names, PRIVACY.md's section on comparing coders points again to the
  paragraph "File names travel everywhere", in "Bringing documents in".

### For contributors

- A test in `tests/test_v0155_compare_groups.py` holds the three
  sentences added to the brief's principle 8, word for word, right after
  "shows less.", and the bullet on comparing codings as the last of the
  brief's section 9. Each fails if its words are dropped or moved.
- The docstring of `page_block` in `src/exegete/cursors.py` says that
  compare_coders' pages are the exception after the project changed
  between two pages: their `returned_so_far` follows the list of
  passages as it now stands.
