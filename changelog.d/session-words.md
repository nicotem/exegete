### Changed

- **The assistant is now told to report, in every coding session, the
  passages that fit no code, or stretch one.** Before, it was told to
  ask whether to point them out. Now the brief, the start of a coding
  session and its next steps tell it to report them, as a second
  reading you may set aside.
- **Which reading to use is worked out with you.** The assistant can
  read each file with your existing codings in view, or read it fresh.
  The brief now says that both have their merit, and tells the
  assistant to work out with you which suits the study. Where you leave
  it to the assistant, it is told to read fresh, say so, and still use
  the codebook. The next steps of a coding session say to read each
  file fresh or with its codings, as agreed, and TOOLS.md, on reading
  without codes, says the same.
- **The assistant is told to remind you of the rest of the material,
  and of other codes that may apply.** After presenting its
  suggestions, it is told to ask what to do about the rest of the
  interview and of the dataset, and whether to give another pass. It is
  also told to point out other codes in the codebook that may apply to
  a passage.
- **What a memo is.** `set_memo`'s description now gives the brief's
  two sentences on memos: "A memo is interpretation: draft it in your
  own words, abstracted from the coded passages, and quote only when the
  researcher asks. A memo reflects on the data and on the analysis; it
  does not merely summarise them."
- **Two indications, not rules.** The help's topic on grounding, the
  methods notes and the description of `read_file_with_codings`, the
  tool that reads a file for coding, now say what the brief says. A
  reading normally rests on the person's own words, and what is typical
  of a group is weighed with care. In interviews, the respondent's words
  are normally what is coded, unless the study treats the exchange as
  data. Neither is a rule: each is an indication the assistant weighs. A
  reason may also draw on an outside source, which it names, or on what
  you report having witnessed, which it names as yours.
- **Web searches.** The description of `read_file_with_codings` and the
  help's topic on grounding now say that a web search sends what goes
  into it to a third party. The assistant is told to ask you before a
  participant's words or details go into a search. PRIVACY.md says who
  receives a search, and names searches in its summary and in its
  checklist. It also says that in the small tool set the request to
  ask first comes in the description of `read_file_with_codings`,
  since the short brief there says nothing of searches.
- **Editing the names list is your step.** The answers that send
  someone to open, fix or edit `pseudonyms.json` or the names file now
  tell the assistant to ask you to do it: in `import_documents`,
  `pseudonymise_source`, `save_names_list` and the undo of a save of the
  names list, and where a names list cannot be read.
- **Undoing a change that later work depends on.** The refusal now says
  that a pseudonymisation run is undone in a call of its own. It also
  says that later work whose own undo is refused can be removed first,
  where a tool removes it, such as `delete_coding`.
- **The prompt for a project summary** (`summarize_project`) still says
  "Counts describe coding work done so far". It no longer says that
  counts are not results of the study: in a content analysis designed
  for counting, they can be findings.

### Documents

- **What an approval binds.** TOOLS.md, AI_CODING_GUIDE.md and
  PRIVACY.md now say that Exegete writes each suggestion as it
  stands when the approval is recorded. A suggestion changed after you
  saw it, but before your approval was recorded, is approved as changed.
  You can ask to see the approved suggestions again before they are
  applied.
- **Which sessions carry a mark.** INSTALL.md, PRIVACY.md, TOOLS.md and
  AI_CODING_GUIDE.md now say that only a session kept in its project
  carries the seal and the marks of approval. A session kept in
  Exegete's own folder on this computer carries neither, and every
  approval recorded in it counts.
- **The approval step's answer** opens with a note when the session came
  with the project, as TOOLS.md and AI_CODING_GUIDE.md now say.
- **The session record's arguments.** TOOLS.md, AI_CODING_GUIDE.md and
  PRIVACY.md now give `start_coding_session`'s three optional arguments:
  `model`, `model_runs` and `files_read`. The session keeps them as the
  assistant reported them.
- **The memo of a coding applied by an earlier version** may give the
  reasoning alone or the reading alone, or be empty, as
  AI_CODING_GUIDE.md now says. One applied before 0.14 gives the
  reasoning, then a line such as "[AI Confidence: 0.85]". TOOLS.md says
  that the applied coding's memo gives the reading in words, then the
  reasoning.
- **NOTICE** now says where Exegete departs from QualCoder's own brief,
  and why. QualCoder's prompt gives examples of broad or premature
  requests. The four answers to a request, in the brief, the methods
  notes and the description of `start_coding_session`, give none, so
  that no example becomes the rule in a tool meant for every kind of
  qualitative research. The help's topic on the four answers gives
  worked examples. NOTICE also says how the brief's section on finding
  your way in the data departs from QualCoder's by design, and why. That
  section now opens with the choice between reading each file fresh, for
  an independent reading, and reading it with your codings in view, for
  consistency with how you use your codes. Both have their merit, so
  which to use is worked out with you. QualCoder's opens by exploring
  the codes already made.
- **The sizes** of the `core` tool set, of the full brief, and of the
  descriptions of `start_coding_session` and `record_suggestions` are
  brought to the measurement. The Terminal guide's advice on a context
  of 32k now also counts the short brief that the assistant reads at the
  start. For the full tool set it now says that the schema and the full
  brief together take about as much as a 64k context holds, and that a
  context of 96k or more leaves room.
