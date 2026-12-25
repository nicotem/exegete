### Changed

- **What the AI coder name shows.** The name shows what was written
  through the assistant, not whose judgement it was: a coding recorded
  as dictated by you carries it too, and its memo begins with the line
  "Dictated code". The tool that sets the name, the brief, the answers
  that ask for a name or refuse one, INSTALL.md and the settings of the
  desktop extension now say so, where they called the codings under it
  the AI's work. The answer of `apply_codings` says that the codings carry the
  coder name, where it said they were attributed to it. No name,
  setting or coding changes.
- The refusals for an `exegete.json` that cannot be read, that a newer
  version of Exegete wrote, or that is too large to write, now say that
  the file also holds the project's reading labels setting.

### Documents

- **PRIVACY.md** says what one refusal of `set_memo` can show. On a
  coding marked as dictated, a new memo that is the line "Dictated
  code" alone is refused in some cases where the memo has a private
  note, and is always written where it has none: from that difference
  the assistant can tell that a private note exists on that coding,
  never what it says.
