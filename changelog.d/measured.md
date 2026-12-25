### Measured

What a host is sent with every request, beside 0.15.4's published
figures, in characters (the tool sets' names, descriptions and input
schemas together; the brief as `read_brief` returns it), measured on
Python 3.13 with the libraries in `uv.lock`:

| | 0.15.5, Python 3.13 | 0.15.4, Python 3.13 |
|---|---|---|
| `full` (80 tools) | 223,442 | 214,132 |
| `core` (27 tools) | 84,504 | 78,208 |
| The opening text | 2,045 | 2,047 |
| The full brief | 38,918 | 14,630 |
| The brief in `core` | 5,275 | 1,928 |

- The new brief adds 1,249 characters to each set, all of them in
  start_coding_session's definition. Its description carries, word for
  word, the brief's passage on grounding, which says what a claim about
  the data may rest on, and its four answers to a request. The
  description grows by 1,237 characters, and the other 12 are the
  definition's escaping of the description's line breaks and quotation
  marks. With the three lines on start_coding_session's new optional
  arguments, the description goes from 6,111 characters to 7,542 in
  `full`, and from 6,144 to 7,575 in `core`. The passage on grounding
  grows from 1,436 characters to 2,949. The four answers no longer give
  examples, and shrink from 1,191 characters to 915. They still end
  within the first 2,048 characters of the description, at character
  1,618. The opening text is 3 characters shorter. The full brief, which
  now carries the principles the assistant works by, is 18,802
  characters longer. In `core`, `read_brief` now returns the short
  version followed by a paragraph. The paragraph sums up who the
  assistant is to be, its principles and what stays in force even when
  you insist otherwise. With it, the answer is 3,020 characters longer
  in all.
- The earlier names of the two renamed tools, removed, take 1,231
  characters from each set: their two definitions, of 671 and 556
  characters, and the two separators between entries.
- The note rewrite limited to one file adds 84 characters to `full`:
  88 for the schema of pseudonymise_source's new argument,
  `memo_scope`, while its description is 4 characters shorter. The
  description gains the argument's entry and its name among the
  arguments to repeat on the execute, and its routine for two people
  who share a name now starts with two people each in a file of their
  own. It loses the sentence on the wide counts after a note rewrite,
  which the preview's note gives beside those counts. The sizes of
  `core`, which has no pseudonymisation tool, do not change.
- `create_backup`, removed, takes 250 characters from the definition of
  each of the 22 tools that took it, its two lines in the description
  and its entry in the input schema: 5,500 from `full`, and 1,000 from
  `core`, where four of them are.
- The claims audit's wording adds 2,548 characters to `full` and 499 to
  `core`, across 31 tools, where a description now says what its tool
  does. The most are in import_text_file (311: the byte-order mark and
  line endings, how it applies a names list and when it refuses one, in
  arguments now indented less deeply), search_coded_text (254),
  list_attribute_types (162) and review_proposals (129). In `core`, five
  tools change: search_coded_text, search_files, create_code,
  set_project_ai_coder_name and list_backups.
- What the assistant reports at a coding session's start adds 510
  characters to each set, all in start_coding_session: 194 for the
  three lines of its description that give the new optional
  arguments, `model`, `model_runs` and `files_read`, and 316 for
  their entries in its input schema.
- The reason now required, and the reading before an apply, add 195
  characters to each set, in three tools that are in both:
  record_suggestions 97 (its grounding says that a suggestion without a
  reason is refused, and its entry for `reasoning` says what the reason
  is), apply_codings 80 (its checks name the reason and the reading,
  and say that one suggestion that fails stops the apply) and
  edit_suggestion 18 (a suggestion whose reading is cleared is refused
  at the apply until it is labelled again, where it said that its memo
  would carry the reason only).
- The list of the coding sessions whose instruction holds a name adds
  308 characters to `full`, all in pseudonymise_source's description:
  one sentence, giving the list's field and how it reads an
  instruction, of 303 characters in the description and 308 in its
  definition, where each of its five line breaks takes two. The sizes
  of `core`, which has no pseudonymisation tool, do not change.
- The text around a passage in a long paragraph or turn adds 242
  characters to each set, all in review_suggestions. Its description
  gains a sentence: a paragraph or turn longer than both 1,500
  characters and four times the passage is cut to one sentence either
  side, from that paragraph or turn, with at most 3,000 characters a
  side, and the review says how much is not shown. The description
  grows from 1,337 characters to 1,575, and the other 4 are the
  definition's escaping of its line breaks. get_coding_session_info's
  description, in `full` alone, gains 70 characters, 71 in its
  definition: the text around each passage it gives carries neither the
  review's marks nor the speaker label the review adds. The full brief
  is 52 characters longer, in the first sentence of its bullet on the
  review, which now names the part of a paragraph or turn that the
  review shows. The brief in `core` and the opening text do not change.
- The changes of wording that followed the new brief add 800
  characters to `full` and 803 to `core`, in five tools.
  read_file_with_codings grows by 404: the note on grounding in its
  description now says what an interpretive reading may draw on, that
  a web search sends what goes into it to a third party, and that
  two indications are weighed, not followed as rules. set_memo grows
  by 266, with two sentences on what a memo is. record_suggestions
  grows by 83: a reason now also gives any outside source it draws on,
  or what the researcher reports having witnessed. start_coding_session
  grows by 50, and its description by 51, to 7,593 characters in `full`
  and 7,626 in `core`: the assistant is told to report, in every
  session, the passages that fit no code, or stretch one, and to read
  the files fresh or with their codings, as agreed. compare_coders, in
  `full` alone, is 3 characters shorter. The
  full brief grows by 1,737 characters: on reading each file with the
  researcher's codings in view, on the passages that fit no code, and
  on reminding the researcher of the rest of the interview and the
  dataset, and of other codes that may apply.
- The batch's journal entry adds 412 characters to `full` and 77 to
  `core`, and 372 to the full brief. In both sets apply_codings grows
  by 63, its description by 62 (the sentence that it also adds an entry
  for the batch to the project's journal) and one more in its
  definition, where the sentence's line break takes two; search_memos
  grows by 14 ("a dated entry to the project's journal", where it said
  "a research journal entry"). In `full`, add_journal_entry, now
  described as the assistant's dated record, grows by 335, 331 in its
  description and four more line breaks. The full brief gains one
  bullet in its section on the project, on what a coding session
  records and the journal entry each batch adds; the brief in `core`
  does not change.
- The number of sentences shown around a passage, which the researcher
  can now choose, and the review in pages add 1,010 characters to each
  set, all in review_suggestions. Its description grows from 1,575
  characters to 2,261. Its sentence on the text around a passage now
  says that `context_sentences`, when given, sets the most sentences
  either side of every passage, a sentence says that a long review
  comes in pages, and three lines give the new optional arguments,
  `context_sentences`, `limit` and `cursor`. Their entries in the input
  schema take 313 characters, and the other 11 are the definition's
  escaping of the description's new line breaks.
  get_coding_session_info's description, in `full` alone, gains 32
  characters, 33 in its definition: the text around each passage it
  gives is the review's with `context_sentences` left out. The full
  brief is 307 characters longer, in its bullet on the review: the
  sentence that the researcher can ask to see more or less of the text
  around a passage, and two that say how to ask and what to pass. The
  brief in `core` and the opening text do not change.
- The count of differing passages adds 147 characters to `full`, all
  in compare_coders, which is in `full` alone. Its description grows
  from 3,036 characters to 3,181: what it returns now says that each
  code's row counts its differing passages, the stretches of a file
  that one side coded with the code and the other did not, in whole
  or in part. The other 2 are the definition's escaping of the
  description's two new line breaks. `core`, the opening text and
  both briefs do not change.
- The document on the setting adds 2,599 characters to `full`, 814 to
  the full brief, and nothing to `core`, which leaves the new tool out.
  add_to_setting_document's definition is 2,459 characters, its
  description 2,107, and the separator before it in the list takes 2.
  import_text_file grows by 138, its description by 136, with the
  sentence that sends what the researcher tells in passing about the
  setting to the new tool, and 2 more for its line breaks. The full
  brief grows by 146 in its second principle, where the assistant is to
  offer to store such remarks in a document of their own, and by 668
  with a bullet in its section on the project. The brief in `core` and
  the opening text do not change.
- The reading labels, which the researcher can now turn off, add 2,333
  characters to each set. The new tool, set_project_reading_labels, in
  both, takes 1,682: its definition of 1,680, with a description of
  1,371 characters, and the two that separate it from the next. Five
  tools in both say what happens while the labels are off, 651 in all:
  record_suggestions 220 (its entry for `reading`, required unless the
  labels are off and set aside while they are, and its grounding, which
  says to give no reading then), edit_suggestion 184 (a reading passed
  while they are off is set aside), start_coding_session 119 (its
  workflow, and its passage on grounding, the brief's section 7: the
  label the passage warrants, unless the labels are off), apply_codings
  71 (a reading is needed unless they are off) and review_suggestions
  57 (no reading shown while they are off). The full brief is 820
  characters longer, the brief in `core` 327 and the opening text 1:
  rule 6 now gives each suggestion its reason and, if labels are on, its
  label, and the brief's passages on the labels say what holds while
  they are off.
- The mark of a coding recorded as dictated adds 825 characters to
  each set, all in record_suggestions, which is in both. Its
  description grows by 810: 805 for the entry of its new argument,
  `dictated`, which is true only for a coding the researcher dictated,
  never for a suggestion, and says what happens to a suggestion
  changed at review and to a wrong flag, and 5 in the entry for
  `replace`, which now keeps pending suggestions recorded as dictated.
  The other 15 are the definition's escaping of the entry's 13 line
  breaks and two quotation marks. The full brief is 738 characters
  longer: a bullet of 477 in its section on how changes happen, on
  recording a coding the researcher dictates; a sentence of 224 at the
  end of its seventh principle, on saying in a sentence, unasked, when
  a dictated coding has a real problem; and 37 in its section on
  approval, where no one has judged the passages the assistant did not
  suggest "and the researcher did not dictate". The brief in `core`
  and the opening text do not change.
- Python 3.11 and 3.12 now send the descriptions as 3.13 does, without
  the indentation they kept from Exegete's source code, so the 0.15.5
  figures above are what every Python is sent. On Python 3.11, 0.15.4
  sent 225,172 characters for `full` and 82,252 for `core` (measured
  on 3.11.13 with the libraries of its `uv.lock`), and
  pseudonymise_source's description was 19,897 characters there; it is
  now 19,087 on every Python, within the 20,000 the Terminal guide
  gives. On 3.13 this change alters nothing.
- The session for the codings the researcher dictates, and set_memo's
  guard on the line that marks a coding as dictated, add 383
  characters to each set, in three tools that are in both.
  start_coding_session's description grows by 222, a sentence after
  its three questions that offers the instruction "Codings the
  researcher dictates" for a session that records only items recorded
  as dictated, and its definition by 227 with the escaping of three
  line breaks and two quotation marks. set_memo's description grows by
  210, a paragraph before its arguments: a coding marked as dictated
  keeps the line at the head of its new memo, and set_memo never adds
  the line to another coding; its definition grows by 214.
  record_suggestions' description is 57 characters shorter, and its
  definition 58: the last sentences of its entry for `dictated` are
  shorter, every rule kept, so that the entry ends at character 4,066
  rather than 4,123, within the 4,096 characters Claude Code keeps of
  a description. The briefs and the opening text do not change.
- The words on the AI coder name add 232 characters to `full` and 201
  to `core`. In both sets, set_project_ai_coder_name grows by 194, its
  description by 190: its first line says that the name shows what was
  written through the assistant, not whose judgement it was (50); a
  sentence says that a coding recorded as dictated carries the name
  too, and that its memo begins with the line "Dictated code" (121);
  the parenthesis on the name of the codings Exegete wrote before each
  project had an AI coder name of its own takes 6, and the entry for
  `name` and the example 13. The other 4 are the definition's escaping
  of two quotation marks and two line breaks. search_memos grows by 7
  in both, where it says that apply_codings stores the reason for each
  coding it writes. In `full` alone, set_project_coder_name grows by
  15 and create_project by 16, 15 in its description and one more line
  break: each says that the researcher's own name is not the one the
  assistant writes under. The full brief is 179 characters longer, in
  its bullet on the AI coder name, which now says what the name shows
  and that the memo of a coding recorded as dictated begins with the
  line "Dictated code". The brief in `core` and the opening text do not
  change.
- The AI-assisted share in counts adds 492 characters to `full` and
  200 to `core`. In both sets, get_coding_frequencies grows by 210, its
  description by 207: three lines of what it returns give `ai_assisted`
  and `dictated` in each code, `total_ai_assisted`, `total_dictated` and
  `ai_coder_names`, with the codings marked as dictated on the
  researcher's side, and say that `ai_share_note` says how to read
  them. The other 3 are the definition's escaping of the three line
  breaks. In `full` alone, get_case_code_matrix grows by 120, 118 in its
  description (`ai_assisted` and `dictated`, keyed as its matrix, and
  `ai_coder_names`), and get_codes_by_case and get_cases_by_code by 86
  each, 85 in each description (`ai_assisted` and `dictated` in each
  entry). set_project_ai_coder_name is 10 characters shorter in both
  sets: its first line now reads "Set this project's AI coder name: it
  shows what was written through the assistant, not whose judgement it
  was." The briefs and the opening text do not change.
- The groups under the AI coder name add 892 characters to `full`, all
  in compare_coders, which is in `full` alone. Its description grows
  from 3,181 characters to 3,952. Its paragraph on comparing a person
  with the AI grows by 464: the codings under the AI coder name are of
  two kinds, compared apart unless `ai_group` is "all"; those not marked
  as dictated are, as Exegete writes them, suggestions the person
  approved; those marked as dictated are passages and codes the
  assistant reported the person named, in a conversation it shaped; and
  a comparison shows where two ways of coding the same text meet and
  part, not which of them is right. The entry of the new argument,
  `ai_group`, takes 311, and the example is 4 characters shorter. The
  input schema's entry for `ai_group` takes 101, and the other 20 are
  the definition's escaping of 12 line breaks and 8 quotation marks.
  `core`, the opening text and both briefs do not change.
- One AI coder name compared with itself adds 93 characters to `full`,
  all in compare_coders, which is in `full` alone. Its description
  grows from 3,952 characters to 4,044, still within the 4,096
  characters Claude Code keeps of a description: the entry of
  `ai_group` gains a sentence saying that one AI coder name given as
  both coders compares its two kinds with each other. The other
  character is the definition's escaping of the sentence's line break.
  `core`, the opening text and both briefs do not change.
- The list of the passages where the two sides differ adds 583
  characters to `full`, all in compare_coders, which is in `full`
  alone. Its description grows from 4,044 characters to 4,357 and now
  passes the 4,096 characters Claude Code keeps of a description
  outside its tool search: the entries of its three new arguments,
  `passages`, `limit` and `cursor`, take 313, and the entry of
  `passages` ends at character 3,885, within those 4,096. What falls
  past 4,096 is the end of its Returns and its Example. The input
  schema's entries for the three arguments take 265, and the other 5
  are the definition's escaping of the entries' line breaks. `core`,
  the opening text and both briefs do not change.
- The words on comparing codings add 467 characters to the full brief,
  and nothing to the tool sets. Its principle on the checks beyond the
  assistant gains 296, three sentences: the assistant may be one of the
  two coders in an agreement figure, as a convergence check, and any
  comparison between the researcher's own coding and AI-assisted coding
  is bound to be useful. Its bullet on compare_coders grows by 171: it
  lists the three groups, the researcher's hand codings, the suggestions
  they approved and the codings marked as dictated, and adds that the
  tool says which it compares unless the researcher asks otherwise and
  what such a comparison shows. The brief in `core` and the opening text
  do not change.
