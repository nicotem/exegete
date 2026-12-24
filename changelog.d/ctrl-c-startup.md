### Fixed

- **A Ctrl+C during Exegete's start now ends it as one later does, from
  the first line it prints.** Started by hand in a terminal, it prints
  one more line, ending in `Stopped by Ctrl+C`. Before, a Ctrl+C after
  that first line but before Exegete was waiting for an app, such as
  right after the note that says how to stop it, ended it with an error
  report from Python. A Ctrl+C while Python is still loading Exegete,
  before its first line, still ends it with that report.
