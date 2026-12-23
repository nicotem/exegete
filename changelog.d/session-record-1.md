### Added

- **A coding session keeps what the assistant reports at its start.**
  `start_coding_session` takes three optional arguments: `model`, the
  model and its version as the assistant knows them; `model_runs`,
  `"own_computer"` (the researcher's own computer) or `"provider"` (an
  AI provider); and `files_read`, how the assistant says it will read
  the files, `"fresh"` (without the codings already made on them) or
  `"with_codings"` (with those codings in view). Exegete sees none of
  these and cannot check them, so it keeps them as the assistant
  reported them, and the start answer gives them back on one line that
  says so. A value left out, or left empty, is not reported. A model is
  checked as the note kept beside an AI coder name is: one line, at most
  500 characters, no invisible characters and no '#####'. The two
  choices are matched whatever their letter case. A value that is
  refused starts no session, and the refusal says which argument to
  change or leave out.
- **The session's file holds them, under `as_reported`.** A session kept
  in the project goes wherever the project goes, into its backups and
  copies too, so anyone who can read the project's sessions can see
  which model was reported for each and whether it was reported to run
  at an AI provider. `get_coding_session_info` gives the values. A value
  in a file that no check accepts, such as one changed by hand, is given
  as null and listed under `as_reported_not_read`, and the file keeps it
  as it is. A session started before this release has no values: each
  is null. An earlier release of Exegete reads a session that has them,
  and leaves them out if it saves the session.

### For contributors

- `tests/test_v0155_session_record.py` holds the three arguments: the
  values kept, read back and given back, a session sealed in the
  project included; a session started without them, and one from
  0.15.4, which keeps its seal and applies; each refusal, which starts
  nothing; and values in a file that no check accepts, which never take
  the session out of use, never reach an answer or the log, and are
  written back unchanged.
