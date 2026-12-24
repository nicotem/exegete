### Added

- **compare_coders counts the passages where the two coders differ.**
  Each code's row gives `differing_passages`: how many stretches of a
  file one coder coded with the code and the other did not, in whole or
  in part. Codings that overlap or touch make one stretch, so a passage
  one coder coded a little longer than the other counts once, and a
  passage both coded alike counts as none. With `per_file=true`, each
  file's row gives its own count; the overall block gives the total. It
  is a count only, with no coded text or positions, and every other
  figure is as before. TOOLS.md says so.
