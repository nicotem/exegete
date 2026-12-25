### Added

- **While the reading labels are off, no label recorded before is
  shown.** `get_coding_session_info` gives no suggestion's reading, and
  a coding session's REFI-QDA export gives each suggestion's status,
  then the line "Dictated code" for an item recorded as dictated, then
  its reason, with no "Reading:" line. The session keeps each label. A
  whole project's export carries the codings' memos as they are, a
  label written while the labels were on included. Exegete counts the
  labels as on when it cannot read `exegete.json`, or when a newer
  version wrote it, and a session's export then gives them: before you
  export a session or share its file, you may want to ask the assistant
  whether the labels are on.
- `select_project` and `get_current_project` say whether the project's
  reading labels are on or off (`reading_labels`).
- **A restore says when it changed the setting.** Restoring a backup
  sets the reading labels back to the backup's, as before; the answer
  now says so when that turns them on or off (`reading_labels_note`),
  with what the assistant does next.
- When `set_project_ai_coder_name` replaces an `exegete.json` it cannot
  read, the labels are on again. Its warning now says so, and the
  assistant asks you whether to turn them off again.
