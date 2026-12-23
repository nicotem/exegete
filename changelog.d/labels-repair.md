### Changed

- **Every coding the assistant writes carries its reason and its reading
  (explicit or interpretive) in its memo.** `record_suggestions` refuses
  a suggestion without a reason, as it refuses one without a reading:
  a `reasoning` that is missing, empty or white space alone is refused
  with "reasoning is required", and the other suggestions in the call
  are recorded. Before, such a suggestion was recorded, and its coding
  was written with the label alone in its memo, or with nothing.
- **`apply_codings` refuses an approved suggestion that has lost its
  reading**, until it is given one again. A change of code in
  `edit_suggestion` without a new reading clears the reading, since it
  was given for the old code. So does naming the code again when it was
  renamed after the suggestion was recorded, which the apply asks for:
  its answer now says to give the reading in the same call. A
  suggestion recorded before 0.14 has none. The way on is the same for
  each: reopen the suggestion, give it a reading with `edit_suggestion`,
  and ask the researcher to decide again. Before, the coding was written
  with the reason alone in its memo, and the answer counted it.
- **`apply_codings` refuses an approved suggestion that was recorded,
  by an earlier version, without a reason.** The way on is to reject it
  and record the passage again, with its reason, in a new coding
  session, since the same session passes over a passage it already
  holds.
- One refused suggestion stops the whole apply, as every other check
  does: nothing is written and no backup is made, and the answer lists
  the suggestion with the way to put it right. A suggestion whose
  identical coding is already in the project, as an apply that was cut
  short can leave it, is not refused: it is marked applied, as before.
- Codings already in a project keep their memos as written.
