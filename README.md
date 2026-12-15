# Academic Efficiency Skills

Three text-only Agent Skills built for academic research workflows, each with
runnable Python scripts (standard library only), worked examples, and unit tests.

## Skills

- **experimental-parameter-optimization** — Turns an experimental goal and
  constraints into an executable parameter plan: DOE selection (full/fractional
  factorial, Latin hypercube, CCD, Box-Behnken), constraint filtering,
  quadratic response-surface fitting, and GP + expected-improvement next-round
  suggestions.
- **literature-screening-ranking** — Screens and ranks literature for a research
  question from CSV/JSON/BibTeX candidate pools: deduplication, five-dimension
  weighted scoring, A/B/C grading, evidence sentences, and a PRISMA-style audit
  trail.
- **formula-interpretation** — Parses and explains equations from papers:
  LaTeX symbol extraction, dimensional analysis, term-by-term meaning, limits,
  numeric substitution checks, and common misreadings.

Each skill directory contains `SKILL.md` (trigger, workflow, output contract),
`SUBMISSION.md`, scripts, examples, and tests. Run tests inside a skill
directory with `python3 -m unittest discover -s tests`.
