### Added

- **You can choose how much text the review shows around each
  passage.** Ask the assistant for 1 to 10 sentences either side, more
  or fewer than the review shows by default; it passes the number to
  `review_suggestions` as `context_sentences`, at each review until you
  change it. Every passage then comes with that many sentences either
  side, taken from its own paragraph or speaker turn, each side still at
  most 3,000 characters, and the heading says how many. For the passages
  alone, the assistant asks for the review without the text around
  them, as before. A number outside 1 to 10 is refused, and so is a
  number given with the passages alone.
- **A long review comes in pages.** A page holds as many suggestions
  as fit in 40,000 bytes, as a part of a long file does, and always at
  least one, so a suggestion longer than that has a page of its own. A
  review of more than one page ends each page by saying which
  suggestions it shows of how many, as in "Suggestions 1 to 37 of 412
  are shown here", and gives the assistant the cursor for the next page,
  until the last says that the review is complete. `limit`, from 1 to
  5,000, sets the most suggestions on a page. Between pages you can ask
  for more or less text around the passages. The cursor holds no text
  of your project, only the place reached, the GUID of the suggestion
  there and a check that it belongs to the same review. If the
  assistant records its suggestions again with `replace=True`, which
  discards the pending ones, a cursor given before is refused when a
  suggestion already shown was among them, and the review starts again
  from its first page; when none was, the review goes on, with the new
  suggestions last.

### Fixed

- **The heading of a passage whose text around it was cut where no
  sentence end was read says so.** In Chinese, Japanese or text without
  full stops, a long paragraph is cut at 3,000 characters either side of
  the passage, which can hold many sentences, and the heading said "with
  up to one sentence either side". It now says "with up to 3,000
  characters either side".
- **A passage that crosses a paragraph break is shown in its
  paragraphs.** Its heading said "in its paragraph" or "in part of its
  paragraph", and the marks "of this paragraph", for text that holds
  two or more. They now say "in its paragraphs", "in part of its
  paragraphs" and "of these paragraphs".
- **A review of many suggestions no longer comes as one answer of any
  length.** It gave every suggestion of a session at once, so a long
  session's review could be longer than an assistant's app passes
  whole, and with the text around passages cut at 3,000 characters a
  side, a few suggestions in Chinese or Japanese were enough. It now
  comes in pages.

### For contributors

- `tests/test_v0155_review_context.py` holds the number of sentences
  asked for, from 1 to 10, in long and short paragraphs, with each
  refusal; the heading where no sentence end is read and over a
  paragraph break; and the pages: 1,200 suggestions walked with the
  cursor, with the text around passages and without, every page within
  the bound; the cursor refused after `replace=True` discarded a
  suggestion already shown, with other suggestion_guids or another
  session's, and taken with more or less text asked or after
  `replace=True` discarded none shown; a suggestion over the bound alone
  on its page; the offers' previews decided by the suggestions named,
  never by the page; and ten long paragraphs of unpunctuated English or
  of Chinese, which no page takes past the bound. Its test that the
  text around a passage is found without splitting the whole file into
  sentences no longer counts the splits the span offers make.
