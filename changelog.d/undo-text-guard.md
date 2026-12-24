### Changed

- **`undo_changes` refuses to cut a file's text short under later
  work**: an undo that would set a file's text back to a shorter one is
  refused while codings, notes or case links made or moved since lie in
  the text it would remove. Today you meet this only as a second reason
  on an undo that is refused already because the file's text has
  changed since (as when names were replaced in it, or it was edited in
  another program), so no undo that went through before is refused.
