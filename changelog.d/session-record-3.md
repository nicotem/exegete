### Added

- **After names are replaced, the sessions whose instruction holds
  one.** A coding session's file keeps the instruction it was started
  with, as it was given, so it can hold a participant's name.
  `pseudonymise_source` now lists, under
  `stale_sessions_with_names_in_instruction`, every coding session of
  the project whose instruction holds a name from the run's mapping,
  whatever files the session covers. It reads the instruction as the
  preview's `residue` block reads a note: a name inside a longer word
  and in any letter case counts, so a short name, such as "Tom" inside
  "tomorrow", can list a session whose instruction mentions no one. The
  run's note gives how many sessions it lists, how many of their
  instructions hold a name as a whole word, as the run's own rule
  matches it, and where those sessions are kept: in the project's
  sessions folder, which its backups and copies hold too, or in
  Exegete's sessions folder on this computer. The list and the note
  give session ids and counts only, never a name or any part of an
  instruction, and the list adds no line to the log. A session file
  that cannot be read, or whose instruction is not text, is passed
  over, as the run's other lists of sessions pass it over. Nothing
  deletes a session but `delete_coding_session`, which is the
  researcher's decision.

### For contributors

- `tests/test_v0155_session_record.py` gains the run's list: a run on
  one file with a mapping that holds a short variant, and sessions on
  another file: one kept in the project whose instruction holds the
  original as a whole word, one kept on this computer whose instruction
  holds the short form only inside a longer word, one whose instruction
  holds no form, one whose instruction is a list, a damaged session
  file and one whose loading raises. It checks the list, the note's
  counts and places, the rest of the run's answer and its undo as
  before, that no name, pseudonym or phrase of an instruction reaches
  the list, the note or the log, and that a run whose sessions cannot
  be listed still answers its success and its backup.
