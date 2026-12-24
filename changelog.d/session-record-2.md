### Added

- **Each batch of approved codings adds an entry to the project's
  journal.** When `apply_codings` writes a batch, it adds a dated entry
  to the project's journal in the same step, under the project's AI
  coder name, named "Approved codings" with the date and time ("_2" and
  on when that name is taken). The entry is a factual record of what
  happened in the project, for the researcher to use as they wish. It
  gives the time; the coding session and when it started; the model,
  where it runs and how the assistant said it would read the files,
  each as the assistant reported it at the session's start, which
  Exegete cannot check; the batch's counts (codings, files and codes,
  those already in the project, and the session's suggestions rejected
  and still to decide); and, last, the session's instruction as the
  assistant passed it, which can name codes, files and people or quote
  a passage. Exegete adds no passage, file name, code name or reason of
  its own. For a session that came with the project, a line says so,
  and that its start, the values reported and its instruction are as
  the session's file holds them. The answer to `apply_codings` gives
  the entry's name, never its body.
- **The entry is undone with its batch.** `undo_changes` takes it back
  with the codings. An entry that cannot be written leaves the batch
  written, and the answer says so. The journal is in the project's
  backups, copies and REFI-QDA exports, and Exegete cannot change or
  delete an entry, except by an undo, by restoring a backup, or in a
  pseudonymisation run with `rewrite_memos` across the whole project,
  which rewrites the names in it and gives it the run's date.

### Changed

- `add_journal_entry` is described as the assistant's dated record,
  stored under the project's AI coder name; a reflexive note is the
  researcher's own, and the assistant is told to say that an entry it
  writes carries the AI coder name, not theirs.
- The brief tells the assistant that a coding session records the model
  and the reading as reported, which Exegete cannot check, that a new
  session is started when either changes, and that each batch adds an
  entry to the journal with the session's instruction.
- After a pseudonymisation run with `rewrite_memos` across the whole
  project, the run's note no longer says that journal entries already
  written keep the name: the run has rewritten them.

### For contributors

- `tests/test_v0155_session_record.py` holds the entry: its lines in
  order with the instruction last, one reading of the clock for the
  name and the first line, a second name in the same second, a session
  that came with the project (a lone surrogate and a private-note
  marker made harmless), values no check accepts, nothing written when
  there is nothing to write, an entry that cannot be written (in the
  full and the core tool sets), a transaction ended by the attempt, and
  undo taking the entry back; and the run's note on entries already
  written, said unless the run rewrote them.
- The core tool set's walker in `tests/test_v014_server_wide.py` skips
  the second argument of `_raise_query_error`, the place a database
  error is logged under, which goes to the log alone.
