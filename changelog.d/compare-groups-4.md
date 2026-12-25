### Added

- **compare_coders lists the passages where the two sides differ, for
  when you want to read them.** With `passages=true`, compare_coders
  gives a page of those passages instead of the figures. For each
  passage, the page gives its code and file, its character positions,
  the stretches each side alone coded (`a_only` and `b_only`), and the
  file's text over the passage, cut at 1,000 characters. The answer says
  when a text was cut. A page gives at most 20 passages unless you set
  `limit` (1 to 200), and fewer where one answer's size stops it. The
  passages come in the order of the figures' rows, and a page's `cursor`
  asks for the next page. Where the project changed between two pages,
  the next page says so; a cursor whose code or file has gone, or that
  was given with other arguments, is refused. Where a file's text holds
  Windows line breaks, characters beyond U+FFFF such as emoji, or a
  byte-order mark at its start, the page warns that some editors count
  positions there differently, so a passage may show words its coder did
  not select. A hidden coder's passages are listed only with
  `allow_hidden_coder=true`, and the answer then says so. The passages
  and their text pass through the conversation; without `passages=true`,
  compare_coders gives no coded text or positions, as before. `per_file`
  is refused with `passages=true`. TOOLS.md and PRIVACY.md say so.
