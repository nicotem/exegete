### Fixed

- **Changing a suggestion's passage and its reading in one step now
  keeps the reading you gave.** Before, `edit_suggestion` lost the
  reading: the review showed the suggestion with none, and its coding
  was written with its reason alone in its memo. A suggestion that lost
  its reading this way still has none, and `apply_codings` refuses it
  until it is given one again.
- **When a coding session came with the project, Exegete now says so at
  the approval step (`update_suggestion_status`) as well**, not only at
  the review and when the codings are written: for example, a session
  saved by Exegete on another computer, or changed outside Exegete.
