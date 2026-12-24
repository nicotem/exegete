### Fixed

- **One Ctrl+C while Exegete is still starting now stops it as one
  later does.** Started by hand in a terminal, it prints one more line,
  ending in `Stopped by Ctrl+C`. Before, a Ctrl+C in its first moments,
  such as right after the note that says how to stop it, ended it with
  an error report from Python.
