### Added

- **A coding you dictate is marked as dictated.** When you name a
  passage and its code yourself, with no suggestion first, the
  assistant records it with `dictated` set to true, a new key of
  `record_suggestions`, and your reason in your words. You approve it as
  you would a suggestion. Once applied, its memo begins with the line
  "Dictated code", then gives what a memo gives now: the reading and
  the reason, or the reason alone while the reading labels are off. The
  coding keeps the AI coder name. Exegete cannot check who decided: the
  line records what the assistant reported.
- The review says when an item is recorded as dictated. The apply's
  answer and the batch's journal entry count the codings recorded as
  dictated that the batch wrote, and a session's REFI-QDA export gives
  the line after the suggestion's status.
- A suggestion you change at review, however much, stays a suggestion:
  to have it marked as dictated, reject it and dictate the coding
  afresh. A wrong flag cannot be changed: the item is rejected, or its
  applied coding deleted, on your word, then recorded again in a new
  coding session.
- The brief asks the assistant to record what you dictate and, when it
  sees a real problem with a coding, to say so in a sentence, unasked,
  then follow your decision.
- An earlier version of Exegete (0.15.4 or before) does not know the
  flag: it can apply such an item without the line, and its save of a
  session drops the flag, after which this version applies the item
  without the line too. You may prefer to apply the codings you dictate
  before an earlier version opens the session. Where you edit memos
  yourself, the line can be changed or removed, and merging two codes or
  a pseudonymisation run can take it away (AI_CODING_GUIDE.md, "During
  a session").

### Changed

- `record_suggestions` with `replace` keeps pending items recorded as
  dictated.
- An item recorded as dictated is refused beside a suggestion of the
  session with the same file, code and span, a rejected one included,
  and the answer names that suggestion and says how to go on. The same
  item sent again is counted as a duplicate, as before.
- A reason that holds the line "Dictated code" alone on one of its lines
  is refused, when it is recorded and when it would be applied: Exegete
  writes that line itself.
