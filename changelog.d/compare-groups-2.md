### Added

- **compare_coders compares an AI coder name's two kinds of coding with
  each other.** Give one of this project's AI coder names as both
  coder_a and coder_b, and compare_coders compares the approved
  suggestions under it, which, as Exegete writes them, are suggestions
  you approved, perhaps edited (`group_a` is `"ai_assisted"`), with the
  codings under it marked as dictated, whose memo begins with the line
  "Dictated code" (`group_b` is `"dictated"`). Every coding under the
  name in the codes and files compared is on exactly one of the two
  sides, so none is left out, and `ai_group` is refused. Where one of
  the two kinds has no coding in the codes and files compared, the call
  is refused, saying which. Each file coded with one kind only gives its
  kind (`group`). The answer gives none of QualCoder's figures, since
  QualCoder's report compares two names. Any other name given as both
  coder_a and coder_b is refused as before. Where the project's AI coder
  name file cannot be read in full, a name given twice that is not
  among the AI coder names still known is refused, and the refusal says
  why. TOOLS.md says so.

### Changed

- **compare_coders' notes say more exactly what was compared.** Where
  everything under an AI coder name is compared, its note now names both
  kinds: the codings marked as dictated and those not marked. Where a
  side compares only some of the codings under its name, the note on
  the files coded on one side only adds that the other side may have
  codings there that its group leaves out.
