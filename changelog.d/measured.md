### Measured

What a host is sent with every request, beside 0.15.4's published
figures, in characters (the tool sets' names, descriptions and input
schemas together; the brief as `read_brief` returns it), measured on
Python 3.13 with the libraries in `uv.lock`:

| | 0.15.5, Python 3.13 | 0.15.4, Python 3.13 |
|---|---|---|
| `full` (78 tools) | 211,046 | 214,132 |
| `core` (26 tools) | 77,181 | 78,208 |
| The opening text | 2,047 | 2,047 |
| The full brief | 14,630 | 14,630 |
| The brief in `core` | 1,928 | 1,928 |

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
- Python 3.11 and 3.12 now send the descriptions as 3.13 does, without
  the indentation they kept from Exegete's source code, so the 0.15.5
  figures above are what every Python is sent. On Python 3.11, 0.15.4
  sent 225,172 characters for `full` and 82,252 for `core` (measured
  on 3.11.13 with the libraries of its `uv.lock`), and
  pseudonymise_source's description was 19,897 characters there; it is
  now 19,087 on every Python, within the 20,000 the Terminal guide
  gives. On 3.13 this change alters nothing.
