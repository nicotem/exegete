### Added

- **A document of its own for what you tell the assistant in passing
  about the setting of your study.** When you mention something about
  the setting, the assistant offers to keep it in the project's document
  on the setting, "The setting, as told to the assistant.txt", and adds
  an entry, with the new tool `add_to_setting_document`, only when you
  agree to the entry as it will be stored. The document is a text file
  of the project, read, searched and coded like any other, and kept
  apart from interviews and from notes collected in the field. Each
  entry goes at its end, under a heading with the date and time and
  whether it holds your own words or the assistant's summary that you
  agreed. The first entry creates the document under the project's AI
  coder name. Codings and notes already in it keep their places, and a
  case's link to the whole document grows with it. An entry can be
  undone with `undo_changes`, as any change can; an earlier coding in
  the document can then be undone together with the entries after it,
  or once they are undone. The tool is in the full tool set only. In
  the small set, the assistant is not asked to offer to keep such a
  remark, which stays in the conversation.
- An entry is stored as given. Where the project has a names list and
  an entry names a person, the assistant says so first: you can have
  the entry worded without the name, or store it and pseudonymise the
  document afterwards with `pseudonymise_source`. An entry holding a
  character beyond U+FFFF, such as an emoji, is refused: if the project
  is opened in QualCoder, codings after it would show shifted there. So
  is an entry that repeats the document's last entry under the same
  kind of heading, which a call whose answer did not come back may
  already have added.
- If you use QualCoder 4.0 on the same project, its text editor (when
  OK is pressed, with or without a change) and its coding window's edit
  mode (when it ends after a change) write back the text they loaded on
  opening. An entry added in the meantime is then written over, the
  case links it grew are set back or deleted, and codings made in it
  are left past the text's end. Closing those windows before an entry
  is added avoids this. Codex, under its default, runs the tool without
  asking, as it runs the other tools that only add (INSTALL.md says how
  to have it ask).
