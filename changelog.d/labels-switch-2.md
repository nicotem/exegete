### Added

- **You can turn the reading labels, explicit and interpretive, off for
  a project.** Ask the assistant: it turns them off or on with the new
  tool `set_project_reading_labels`, in both tool sets, and is told to
  call it only when you ask. While they are off, the assistant records
  its suggestions without a label, the review shows none, an applied
  coding's memo holds the reason alone, and Exegete refuses no
  suggestion for lacking a label. A label given anyway is set aside, not
  stored, and the answer says so. The reason is still required, and
  Exegete still keeps no score. The labels are on unless you turn them
  off. Labels recorded before are kept in the session, neither shown nor
  written while the labels are off, and codings already written keep
  their memos.
- The choice is stored in the project folder, in `exegete.json`, beside
  the AI coder name, so it travels with the project, its backups and its
  copies, and restoring a backup sets it back to the backup's. Turning
  the labels off or on takes no backup: turning them back undoes it. In
  a project folder that holds neither `exegete.json` nor the earlier
  `qualcoder_mcp.json`, turning the labels off writes both, the second
  marked as moved, as setting a first AI coder name does, after which
  qualcoder-mcp 0.12 to 0.14 refuse to write the project.
- **Once the labels are on again, a suggestion recorded or approved
  while they were off is refused at the apply** until you decide on it
  again with its label: an approval given while they were off was given
  without seeing one. The review says so on the suggestion's Reading
  line, and the way on is to reopen it, give it a reading with
  `edit_suggestion` if it has none, show it again and ask you to decide.
- An earlier version of Exegete (0.15.4 or before) ignores a choice to
  turn the labels off: it asks for labels and writes them into memos,
  and its save of a session drops the record that an approval was given
  while the labels were off. In a session kept in the project, this
  version then no longer counts that approval until it is given again.
  In a session kept on this computer, it counts the approval as one
  given with the labels on, so once the labels are on again, applying
  it writes a label you did not see when you decided. Reopening those
  suggestions and showing them again before they are applied avoids
  that.
- The brief follows the choice: rule 6 of the opening text now reads
  "Give each suggestion its reason and, if labels are on, its label.
  Never give a score.", and the brief's passages on the labels say what
  holds while they are off.

### Changed

- **A reason with no character that shows on screen**, such as a
  zero-width space alone, is refused when the suggestion is recorded
  and when it would be applied, as an empty one is.
- The review's Reading line for a suggestion without a label gives its
  advice only for a pending or approved suggestion, and tells the
  assistant to reopen an approved one first. Its Reason line says that
  a suggestion without a reason is refused when applied.

### Fixed

- **An answer that opens on a session that came with the project is
  always sent.** A lone surrogate, a broken character possible only in
  a session file changed by hand or damaged, in the session's model or
  instruction made the whole answer of `review_suggestions`,
  `update_suggestion_status`, `review_proposals` or `apply_codings`
  fail. For `apply_codings`, the codings and the batch's journal entry
  were written, but the answer, with its undo receipt, was lost. Such a
  character is now sent as the replacement character (U+FFFD), as the
  journal entry already writes it. The session file keeps what it
  holds.
