### Changed

- **What the assistant is told about comparing codings.** Exegete's
  brief is the text that tells the assistant how to work with you. One
  of its principles is about the checks beyond the assistant's own
  reading. It now says that the assistant may be one of the two coders
  in an agreement figure, as a convergence check. It also says that any
  comparison between your own coding and AI-assisted coding is bound to
  be useful, even where you partly oversee the assistant's codings. The
  brief also lists rules that each tool states in full where it applies.
  Its entry on compare_coders, the tool that compares two coders'
  codings, now covers three groups: the codings you made by hand, the
  suggestions you approved and the codings marked as dictated. The entry
  says that the tool states which two groups it compares unless you ask
  otherwise, what such a comparison shows, and why it is not between
  independent coders.

### Documents

- **The AI coding guide** says how to compare codings. Unless you ask
  otherwise, the assistant compares the codings you made by hand with
  the suggestions you approved. If you ask, it compares the codings you
  made by hand with the codings you dictated, or with everything under
  the AI coder name together. If you code only through Exegete, it can
  compare the approved suggestions with the dictated codings. The guide
  also says what a comparison gives, and that the text of the passages
  where the two sides differ passes through the conversation when you
  ask to read them. It says why none of these comparisons is between
  independent coders.
- **PRIVACY.md** says what compare_coders gives when you ask to read
  the passages where the two sides differ. It says that compare_coders
  never gives a memo or a file path. With `passages=true`,
  compare_coders gives those passages a page at a time. For each
  passage, a page gives the names of its code and its file, its
  character positions and its text, cut at 1,000 characters. A file's
  name can hold a participant's name. PRIVACY.md's section on comparing
  coders points again to the paragraph on this, "File names travel
  everywhere", in "Bringing documents in".

### For contributors

- A test in `tests/test_v0155_compare_groups.py` holds the three
  sentences added to the brief's principle 8, word for word, right after
  the sentence that ends "shows less". It also holds the bullet on
  comparing codings as the last of the brief's section 9. Each check
  fails if its words are dropped or moved.
- The docstring of `page_block` in `src/exegete/cursors.py` says that
  compare_coders' pages are the exception after the project changed
  between two pages: their `returned_so_far` follows the list of
  passages as it now stands.
