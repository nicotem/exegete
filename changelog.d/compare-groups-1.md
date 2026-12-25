### Changed

- **compare_coders compares the codings under the AI coder name in
  groups.** Your hand codings are the codings you make by hand under
  your own name, in any software. Under the AI coder name there are two
  kinds of coding: the approved suggestions, which, as Exegete writes
  them, are suggestions you approved, perhaps edited; and the codings
  marked as dictated, whose memo begins with the line "Dictated code".
  Unless you ask otherwise, compare_coders now compares your hand
  codings with the approved suggestions only. Its new argument,
  `ai_group`, compares them instead with the codings marked as dictated
  (`"dictated"`), or with everything under the AI coder name together
  (`"all"`, the comparison it made before). It applies to each coder
  that is one of this project's AI coder names; every other coder is
  compared with all its codings. The answer says which codings each
  side holds (`group_a`, `group_b`), counts the codings left out
  (`codings_left_out`), and says how to compare them. QualCoder's own
  figures, where the answer gives them, still take in every coding
  under each name, as QualCoder's report reads a name, and the answer
  says so. Where the project's AI coder name file cannot be read in
  full, so that not every AI coder name the project has used is known,
  no group is applied: every coding under each name is compared, the
  answer says why, and `ai_group` other than `"all"` is refused. In a
  project with no coding marked as dictated, every figure is as before.
  TOOLS.md and PRIVACY.md say so.
