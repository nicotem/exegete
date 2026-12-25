### Added

- **A coding session for the codings you dictate.** When you dictate
  codings, naming each passage and its code, the assistant can start a
  session whose instruction is "Codings the researcher dictates". Your
  dictation answers the three questions asked before a session of
  suggestions, and such a session records only items recorded as
  dictated: any other item is refused, so the phrase is never a way
  round those questions. An earlier version of Exegete (0.15.4 or
  before) records any item in such a session, so where computers with
  different versions open one project, a session started for the
  codings you dictate can come to hold the assistant's suggestions.

### Changed

- **`set_memo` keeps the line "Dictated code".** On a coding marked as
  dictated, a new memo that does not begin with that line is refused.
  On any other coding, a memo that would begin with it, or that adds a
  line that reads like it, is refused, so the assistant cannot mark a
  coding as dictated by writing its memo. A line like it that the memo
  already holds may stay as it is. A refusal writes nothing and makes
  no backup. Where you edit memos yourself, the line can
  still be changed or removed; you may want to keep it as the memo's
  first line.
- A reason is now refused also when one of its lines reads as the line
  "Dictated code" in another letter case or spacing, or followed, after
  any spaces, by a full stop, a colon or another character that is
  neither a letter nor a digit, such as "Dictated code." or "Dictated
  code: she said so". "Dictated codes" and "a dictated code, as she
  said" are recorded as before.
- When an approved suggestion is refused at apply because its reason
  holds '#####' or is not text, the refusal now says to record it again
  in a new coding session, as the refusal of a reason that holds the
  line "Dictated code" does.
