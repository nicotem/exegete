### Added

- **The AI-assisted share in counts.** `get_coding_frequencies`,
  `get_case_code_matrix`, `get_codes_by_case` and `get_cases_by_code`
  now split each count in two: `ai_assisted`, the codings under this
  project's AI coder names that are not marked as dictated, and
  `dictated`, the codings marked as dictated, whose memo begins with
  the line "Dictated code": these count on your side, though they carry
  the AI coder name. `get_coding_frequencies` also gives the two totals
  and, when either is above 0, a note on how to read them. The answers
  of `get_coding_frequencies` and `get_case_code_matrix` list this
  project's AI coder names (`ai_coder_names`); without a `coder`
  argument, a coder the project hides is in neither the counts nor the
  split, and its name is left out. The mark records what the assistant
  reported when it recorded the coding; Exegete cannot tell who decided.
  Where the project's AI coder name file cannot be read in full, so that
  not every AI coder name the project has used is known, no split is
  given, and the answers of `get_coding_frequencies` and
  `get_case_code_matrix` say why. The counts themselves, the two CSV
  exports and `get_project_summary` are as before.
