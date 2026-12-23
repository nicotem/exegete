### Documents

- **How Exegete works.** The README's section "How it works" says that
  Exegete also guides how the assistant should do its part in the
  analysis and work with the researcher. Exegete sets this out in its
  brief, which it asks the assistant to read at the start of every
  conversation about a project. The tools' descriptions add more, such
  as what to ask the researcher before a coding session. The section
  says that an assistant may follow this guidance imperfectly. It also
  says that what Exegete enforces in its tools, such as the
  word-for-word check of each suggested coding and the backups, does
  not depend on that guidance. The section's drawing gains an arrow
  from Exegete back to the assistant app.
- **How Exegete was built.** The README, the citation file's abstract
  and the Zenodo record say that one researcher, Niccolò Tempini,
  designed Exegete, built it with an AI assistant and is answerable
  for it. The abstract and the record also split a long sentence in
  two.
- **The review list.** The README says that suggested codings and
  proposed codes wait in a review list kept in the project's
  `Exegete coding sessions` folder, as they have since 0.15.4. Before,
  it said that the list was kept outside the project. The README's
  paragraph on replacing names now also says that the project's folder
  still holds its coding sessions after a replacement.

### For contributors

- `tests/test_v0155_readme_method.py` holds the facts that the README's
  new words rest on. It reads the sessions folder's name from the code,
  and the one author from the citation file. It checks that the
  instructions Exegete sends when an app starts it ask for the brief,
  and that both tool sets offer `read_brief`. It also checks that
  Exegete refuses to start a coding session without an instruction.
  It checks that Exegete refuses a suggested coding whose quote is not
  the file's own words, and writes a memo that quotes the same words as
  given. Last, it checks that the sessions folder is in the project's
  folder, and that a backup does not leave it out.
