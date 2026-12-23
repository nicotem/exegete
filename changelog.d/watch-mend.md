### For contributors

- **The weekly watch, `qualcoder-watch.yml`, compares again.** From its
  run of 15 December 2026 it stopped before comparing anything, with a
  NameError. The newest code it watches reads a text file with helpers
  and values kept beside the function, in `text_decoding.py`, and
  `scripts/qualcoder_parity.py` took the function alone. The script now
  takes from the same file every function, class and value that a
  function it runs uses, and the file's imports from Python's standard
  library, and runs them at the file's own lines.
- **The script stops, rather than compare, when it cannot run the
  functions it takes as an import of their whole file would**, with a
  message that says what changed and where. It stops when a function it
  runs uses something it cannot take from the same file or give by
  hand, including an import inside the function that would fail here.
  It stops too on a statement of that file that it leaves out, when the
  statement could change what those functions use as the whole file is
  imported. Docstrings, imports, definitions, assignments to names, a
  `try` block of imports, and blocks that run only when the file is run
  as a program or by a type checker pass, unless the code they run as
  the file is imported could change such a value.
- **`scripts/qualcoder_parity.py` exits 2 when it cannot compare**, with
  the reason in the step summary, and the watch then gives a warning
  that no comparison was made. An error used to end the script with
  exit 1, the code of a changed outcome, so the watch's notice reported
  a changed text when nothing had been compared.
