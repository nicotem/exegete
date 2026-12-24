### Changed

- **Every coding session now reports the passages that fit no code, or
  stretch one.** Before, the assistant asked whether to point them out.
  The brief, the start of a coding session and its next steps now say
  that it reports them, as a second reading you may set aside.
- **Which reading to use is worked out with you.** The brief now says
  that reading each file with your existing codings in view, and reading
  it fresh, both have their merit, and that the assistant works out with
  you which suits the study. Where you leave it to the assistant, it
  reads fresh, says so, and still uses the codebook. The next steps of a
  coding session say to read each file fresh or with its codings, as
  agreed.
- **The assistant reminds you of the rest of the material, and of other
  codes that may apply.** After presenting its suggestions, it asks what
  to do about the rest of the interview and of the dataset, and whether
  to give another pass. It also points out other codes in the codebook
  that may apply to a passage.
- **What a memo is.** `set_memo`'s description now gives the brief's
  two sentences on memos: a memo is interpretation, drafted in the
  assistant's own words, which quotes only when you ask, and it reflects
  on the data and on the analysis rather than summarising them.
- **Two indications, not rules, in every text.** The description of
  `read_file_with_codings`, the tool that reads a file for coding, the
  help's topic on grounding and the methods notes now say what the brief
  says: a reading normally rests on the person's own words, and what is
  typical of a group is weighed with care; in interviews, the
  respondent's words are normally what is coded, unless the study treats
  the exchange as data. Neither is a rule. A reason may also name an
  outside source, or what you report having witnessed, as yours.
- **Web searches.** The description of `read_file_with_codings`, the
  help's topic on grounding and PRIVACY.md now say that a web search
  sends what goes into it to a third party, and that the assistant is
  told to ask you before a participant's words or details go into one.
- **Editing the names file is your step.** The texts that send someone
  to `pseudonyms.json` or the names file now tell the assistant to ask
  you to edit it.
- **Undoing a change that later work depends on.** The refusal now says
  that a pseudonymisation run is undone in a call of its own, and that
  later work whose own undo is refused can be removed first where a tool
  removes it, such as `delete_coding`.
- **The prompt for a project summary** (`summarize_project`) keeps
  "Counts describe coding work done so far" and no longer says that they
  are not results of the study: in a content analysis designed for
  counting, they can be findings.

### Documents

- **What an approval binds.** README.md, TOOLS.md, AI_CODING_GUIDE.md
  and PRIVACY.md now say that Exegete writes each suggestion as it
  stands when the approval is recorded: one changed after you saw it,
  before your approval was recorded, is approved as changed. You can ask
  to see the approved suggestions again before they are applied.
- **Which sessions carry a mark.** INSTALL.md, PRIVACY.md, TOOLS.md and
  AI_CODING_GUIDE.md now say that only a session kept in its project
  carries the seal and the marks of approval; a session kept in
  Exegete's own folder on this computer carries neither, and every
  approval recorded in it counts.
- **The approval step's answer** opens with a note when the session came
  with the project, as TOOLS.md and AI_CODING_GUIDE.md now say.
- **The session record's arguments.** TOOLS.md, AI_CODING_GUIDE.md and
  PRIVACY.md now give `start_coding_session`'s three optional arguments,
  `model`, `model_runs` and `files_read`, and say that the session keeps
  them as the assistant reported them.
- **A coding applied by an earlier version** may have the reasoning
  alone in its memo, the reading alone, or an empty memo, as
  AI_CODING_GUIDE.md now says; TOOLS.md says that the applied coding's
  memo gives the reading in words, then the reasoning.
- **NOTICE** names where Exegete's four answers to a request depart from
  QualCoder's own brief, which gives examples: they give none, so that no
  example becomes the rule in a tool meant for every kind of qualitative
  research.
- **The sizes** of the `core` tool set, of the full brief and of the two
  longest descriptions in `full` are brought to the measurement, and
  the Terminal guide's context of 32k now takes off the short brief that
  the assistant reads at the start.
