### Fixed

- **An earlier AI coder name file that cannot be read in full now
  counts as names not all known.** `qualcoder_mcp.json`, Exegete's own
  earlier AI coder name file, may hold names an older copy of Exegete
  (0.12 to 0.14) wrote. Where `exegete.json` reads whole but the earlier
  file beside it cannot be read in full for those names, Exegete now
  treats the project's AI coder names as not all known, as it does when
  `exegete.json` itself is damaged. The earlier file may not be valid
  JSON, for example, or its list of names may be damaged. With the names
  not all known, counts give no AI-assisted share, compare_coders
  applies no group to two different coders, and set_project_coder_name
  refuses a new name. get_coding_frequencies, get_case_code_matrix and
  compare_coders say why, and set_project_coder_name says how the check
  can be made. Each names the two files. Before, the names that could
  not be read were left out and nothing was said. Repairing the earlier
  file lets the checks be made. If no older copy of Exegete uses the
  project, moving it out of the project folder also lets them be made,
  at a cost: any AI coder names only that file holds are then unknown to
  Exegete, and work recorded under them counts as a person's. Keep the
  file you move.
- **An earlier file beside `exegete.json` whose list of names or
  current name is damaged is no longer marked as moved**, so that
  repairing it still brings its names back: before, a write marked it,
  and it was never read for them again. Its names that can be read are
  still added to the project's
  history, and select_project, get_current_project,
  set_project_ai_coder_name and set_project_reading_labels say that it
  is left unmarked and why. Once it is repaired, all its names are
  known at once, and the next write that needs the AI coder name, or
  set_project_ai_coder_name or set_project_reading_labels, adds them to
  the project's history and marks it. Where `exegete.json` can be read,
  select_project, get_current_project, set_project_ai_coder_name and
  set_project_reading_labels no longer suggest removing an earlier file
  that is not marked, or both files. They now suggest moving the file,
  or both files, out of the project folder and keeping them, and give
  the cost where there is one.
- **A coder that is empty or only spaces now means no coder in two
  reading tools.** get_coded_segments gives the count of codings
  by hidden coders (`codings_suppressed`) for such a coder, as it does
  with no coder. export_coded_segments_report reads every coder's
  codings for a coder of spaces, as for an empty one, and reads a name
  with spaces around it as the name within, as its check of the name
  already did; the report's "Coding by:" line and the answer's
  `filters.coder` show the coder as read.
