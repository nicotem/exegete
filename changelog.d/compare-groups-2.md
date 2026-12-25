### Added

- **compare_coders compares an AI coder name's two kinds of coding with
  each other.** Give one of this project's AI coder names as both
  coder_a and coder_b, and compare_coders compares its codings not
  marked as dictated (`group_a` is `"ai_assisted"`), which, as Exegete
  writes them, are the suggestions you approved, perhaps edited, and
  any you dictated before Exegete marked such codings, with its codings
  marked as dictated, whose memo begins with the line "Dictated code"
  (`group_b` is `"dictated"`). Every coding under the name in the codes
  and files compared is on exactly one of the two sides, so none is
  left out, and `ai_group` is refused. Where one of the two kinds has
  codings in the codes and files compared and the other has none, the
  call is refused, and the refusal says which kind has none; where
  neither has any there, the answer gives zeros. Each entry of
  `files_coded_by_one_coder_only` gives the kind its file holds
  (`group`). The answer leaves out the values QualCoder's own report
  would give for the two names (`same_coder_overlap` and
  `qualcoder_report_values`), since QualCoder's report compares two
  names; each code's row is as for two names, `kappa_qualcoder`
  included. Any other name given as both coder_a and coder_b is refused
  as before. Where the project's AI coder name file cannot be read in
  full, a name given twice that is not among the AI coder names still
  known is refused, and the refusal says why. TOOLS.md says so.

### Changed

- **compare_coders' notes say more exactly what was compared.** Where
  everything under an AI coder name is compared, its note now names both
  kinds: the codings marked as dictated and those not marked. Where a
  side compares only some of the codings under its name, the note on
  the files coded on one side only adds that the other side may have
  codings there that its group leaves out.
