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
  file or give by hand, and when the function imports, inside its body,
  a module of the watched code, or a name from one, that the script does
  not supply, or a library whose package is not installed here; it does
  not check that an installed library, or Python's own, holds the
  module or the name imported. It stops too on a statement of that file
  that it leaves out, when the statement binds or stores into a value
  those functions use; calls code defined at the file's top, a function
  or class bound directly there and not inside a block, a method of a
  value bound there or a builtin such as `globals` that reaches a
  module's names, a decorator counting as a call; hands such a function
  or class to a call, or a lambda or an attribute of a name bound there,
  such as the method `PAGES.append`, or hands a value bound there to a
  call other than a builtin or a method of a literal, such as
  `", ".join`; or builds a class on a base, or with a metaclass, bound
  directly at the file's top. Any other statement stops it too, apart
  from docstrings, `pass`, imports, definitions, assignments to names, a
  `try` block of imports, and blocks that run only when the file is run
  as a program or by a type checker. A name the script gives by hand,
  such as `logger` or `from_bytes`, does not count in any of this as
  bound at the file's top. What the script does not read can
  still make a function work otherwise than when its whole file is
  imported: what a `try` block of imports defines, a function or class
  that it defines and calls or uses there or a name the script gives by
  hand; the file's code reached in other ways (through a module such as
  `sys.modules` or `builtins`, a method obtained with `getattr`, a
  lambda or a method handed inside another expression such as a starred
  list, or an operator, an attribute or a builtin such as `len` used on
  an object of one of the file's classes); a builtin that changes a
  value handed to it, as `frozenset` uses up an iterator; what a
  library's code does as the file is imported; and an assignment in the
  file to a name the script gives by hand.
- **`scripts/qualcoder_parity.py` exits 2 when it cannot compare**, with
  the reason in the step summary, and the watch then gives a warning
  that no comparison was made. An error used to end the script with
  exit 1, the code of a changed outcome, so the watch's notice reported
  a changed text when nothing had been compared.
