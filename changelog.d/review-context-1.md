### Fixed

- **The review shows a passage in a long paragraph or speaker turn with
  text from that paragraph or turn alone.** When the paragraph or turn
  that holds a passage is longer than both 1,500 characters and four
  times the passage, `review_suggestions` shows one sentence either side
  of the passage. Those sentences were taken across paragraph breaks: a
  passage opening a paragraph came with the last sentence of the
  paragraph before, and with any heading between, and a passage closing
  a speaker's turn came with the next speaker's words. They now come
  from the passage's own paragraph or turn.
- **Each side of a passage cut to sentences is at most 3,000
  characters.** Before, a passage between two very long sentences came
  with the whole of both. A side longer than 3,000 characters is cut to
  the 3,000 nearest the passage, at the edge of a sentence, else at a
  space. In Chinese or Japanese, whose sentence ends Exegete does not
  read, a passage in a long paragraph was shown with no text around it,
  and now comes with up to 3,000 characters either side of it.
- **The review says how much of a long paragraph or turn it leaves
  out.** Its heading then reads "Passage, in part of its paragraph" (or
  "speaker turn"), a mark before or after the text shown gives the
  number of characters not shown, as in "[… 2,345 characters of this
  paragraph not shown …]", and in a speaker turn the speaker's label
  comes first. `get_coding_session_info` gives the same text around
  each passage, without these marks or the label.
- **The longer span the review offers for a passage in a long paragraph
  stays inside that paragraph.** In a file without speaker labels, the
  offer for a passage opening a paragraph took in the last sentence of
  the paragraph before, in the review's preview of the offer and in the
  suggestion's passage when the offer was taken with `edit_suggestion`.
  A passage that is a whole paragraph is no longer offered a longer
  span that reaches into the paragraphs either side.
- A review of a long file takes less time: to find the text around a
  passage in a long paragraph or turn, Exegete no longer splits the
  whole file into sentences.
