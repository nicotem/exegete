### For contributors

- **The weekly watch, `qualcoder-watch.yml`, compares again.** From its
  run of 15 December 2026 it stopped before comparing anything, with a
  NameError. The newest code it watches reads a text file with helpers
  and values kept beside the function, in `text_decoding.py`, and
  `scripts/qualcoder_parity.py` took the function alone. The script now
  takes from the same file every function, class and value that a
  function it runs uses, and the file's imports from Python's standard
  library, and runs them at the file's own lines. Where QualCoder's
  layout changes again, the script stops before running any of that
  code, with a message that says what moved and where.
- **`scripts/qualcoder_parity.py` exits 2 when it cannot compare**, with
  the reason in the step summary, and the watch then gives a warning
  that no comparison was made. An error used to end the script with
  exit 1, the code of a changed outcome, so the watch's notice reported
  a changed text when nothing had been compared.
