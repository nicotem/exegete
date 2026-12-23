### For contributors

- **The weekly watch, `qualcoder-watch.yml`, compares again.** From its
  run of 15 December 2026 it stopped before comparing anything, with a
  NameError. The newest code it watches reads a text file with helpers
  and values kept beside the function, in `text_decoding.py`, and
  `scripts/qualcoder_parity.py` took the function alone. The script now
  takes from the same file every function, class and value that a
  function it runs uses, and the file's imports from Python's standard
  library, and runs them at the file's own lines, with the file's path
  as `__file__`.
- **The script stops, rather than compare, when it finds that the
  functions it takes could run otherwise than when their whole file is
  imported**, with a message that says what changed and where. It stops
  when a function it runs uses something it cannot take from the same
  file or give by hand, including an import inside the function that
  would fail here. It stops too on a statement of that file that it
  leaves out, when the statement binds or stores into a value those
  functions use; calls the file's own code, a method of one of its
  values or a builtin such as `globals` that reaches a module's names, a
  decorator counting as a call; hands that code to a call, as a
  function, a class, a lambda or an attribute of one of its names, such
  as the method `PAGES.append`, or hands one of the file's values to a
  call other than a builtin or a method of a literal, such as
  `", ".join`; or builds a class on a base, or with a metaclass, of the
  file's own. Any other statement stops it too, apart from docstrings,
  `pass`, imports, definitions, assignments to names, a `try` block of
  imports, and blocks that run only when the file is run as a program or
  by a type checker. What the script does not read can still make a
  function work otherwise than when its whole file is imported: the
  file's own code reached in other ways, such as an operator, an
  attribute or a builtin such as `len` used on an object of one of the
  file's classes, what a library's code does as the file is imported,
  and an assignment in the file to a name the script gives by hand.
- **`scripts/qualcoder_parity.py` exits 2 when it cannot compare**, with
  the reason in the step summary, and the watch then gives a warning
  that no comparison was made. An error used to end the script with
  exit 1, the code of a changed outcome, so the watch's notice reported
  a changed text when nothing had been compared.
