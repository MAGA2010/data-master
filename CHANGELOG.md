# Changelog

All notable changes are recorded here. The project follows semantic versioning.

## [0.4.0] - 2026-12-18

### Added

- Single-table SQLite inputs (`.sqlite`, `.sqlite3`, `.db`) now follow the
  audited tabular pipeline. Multi-table databases fail clearly instead of
  silently selecting a table; coverage is pinned by `tests/test_sqlite_input.py`.

### Changed

- CI uses `actions/checkout@v7` and `actions/setup-python@v7`, and the
  Windows/Linux matrix runs Python 3.11 through 3.15 instead of stopping at
  3.13. 3.13 stays the anchor that runs every suite; the newest release also
  runs the end-to-end suites (HTML export, date-number ambiguity, survey,
  time-series holds, scope and run provenance), so each new Python is tested
  from its first release. The supported versions stated in the README and the
  evaluation dashboard, and the `pyproject.toml` classifiers, are the ones
  this matrix proves.

### Fixed

- The analysis-scope check in Gate 1 could be bypassed by removing the run
  ledger. With `state.json` present, an edited `inferential.json` that claimed
  a confirmatory question was caught; with the ledger absent the audit accepted
  the same claim uncross-checked, so two edited fields and one line of report
  text turned an exploratory run SUBMISSION-READY. The scope is now
  unverifiable without the ledger whatever the artifacts say, with a reason
  that names `state.json` instead of the "declarations are missing" wording
  that describes a different situation. A genuine run shared without its
  ledger gets the same answer, because nothing in the directory can tell the
  two apart; see "Auditing a run outside the pipeline" in `docs/VALIDATION.md`.
- The exploratory report told readers to declare the unit, group and outcomes
  "in `answers.template.json`", but a dataset whose cleaning raised no hold
  never received that file. The run now writes it whenever it has a question
  to ask.
- The answers template could not be used as its own instructions described.
  Its run block has the `{value, why, required}` shape and says to fill
  `value`; the reader accepted only a bare value and crashed on the template
  shape with `TypeError: unhashable type: 'dict'`, marking the run failed.
  This also happened when an unfilled template was resubmitted. Both shapes
  are accepted, a blank entry stays "not answered", and a list is accepted
  for `outcomes` / `covariates`. Filling the three required values and
  resuming now reaches a confirmatory scope
  (`tests/test_scope_provenance.py`).
- `tests/test_timeseries_holds.py` existed but was not run by CI; it and the
  scope-provenance suite are now part of the jobs for Python 3.13 and the
  newest release.
- All-missing text columns no longer crash profiling on pandas 3.1. Unicode
  normalization preserves the nullable string dtype in both the planning
  preview and cleaning execution. CI covers Python and Arrow string storage,
  null preservation, and standalone cleaning replay.
- A timestamp column that parses completely but holds one repeated instant (a
  stuck instrument clock) used to fall between two contracts: the router
  called the file time-series, the profiler refused it as "no time column",
  and the run died on a generic error. The refusal now names the column and
  says no interval exists, and the one-command runner passes that reason
  through (`tests/test_timeseries_holds.py`).
- A time-series file whose numeric column is real but shorter than the 20-row
  estimability floor was rejected with the false claim "no numeric value
  column found"; the message now states the actual sample-size fact, and the
  no-column case keeps its own distinct message.
- Binary outcomes crashed every analysis: `odds_ratio` applied `np.sum` to
  boolean masks backed by pandas nullable extension dtypes, which raises
  through pyarrow. Counts are now computed on materialised numpy masks
  (`tests/test_reliability.py` pins nullable-dtype inputs).
- Multi-group runs became minutes-long under the pairwise bootstrap load:
  `cliffs_delta` recomputed tie ranks with a per-row `np.unique` loop that
  resampling-with-replacement guarantees will fire on every row (now one
  vectorised pass, 40x faster per pair and bit-identical intervals);
  `variance_effects` computed SS per resample in Python (now vectorised,
  same draw order, bit-identical); and sensitivity refits recomputed the
  full pairwise post-hoc they never read (now omnibus-only, verdict-
  identical). A 30-group analysis that previously exceeded five minutes now
  completes in about seventy seconds. The bootstrap `ci_method` label now
  names the resample count actually requested instead of always claiming
  10,000.
- Every report's discussion section claimed that "species, batch, site,
  instrument and operator" travel with the group label -- iris-specific
  wording shipped for all datasets. The confounder list is now derived from
  the profile's own categorical columns (excluding the unit key, the tested
  outcomes and near-unique identifiers), or a generic phrase when the file
  has none.
- The HTML export passed `javascript:` (and any other non-http/https/mailto)
  link targets through as clickable hrefs. Schemes outside the allowlist are
  now rendered as plain text with the URL visible; relative artifact paths,
  http(s) and mailto links are unaffected.
- Reading a SQLite input rewrote it. The database was opened read-write, and
  closing that connection checkpoints a write-ahead log into the database
  file and deletes the log, so a database handed over together with its
  `-wal` file came back with different bytes and one file fewer, and nothing
  reported it. A rollback journal left by a crashed writer was rolled back
  into the file the same way. Inputs are now opened without write access: a
  database with no journal beside it is read as immutable, one with a
  write-ahead log is read through the log and never checkpointed, and a
  crashed writer's journal is refused with a message that says why. A path
  that does not exist is reported as such instead of as a database containing
  no tables, and UNC and extended-length paths still resolve
  (`tests/test_sqlite_input.py`).
- Report and audit timestamps named the time zone in the generating machine's
  language (`2026-12-18 20:47 太平洋标准时间(墨西哥)` on a Chinese-language
  Windows), so the same run read differently from one computer to the next.
  They now carry a numeric UTC offset.
- Every report and lockfile of a run whose output directory sits inside the
  repository called the pipeline code dirty. `git status` counted the run's
  own freshly written outputs, so the report told readers "the commit alone
  does not reproduce it" about a clean checkout and the lockfile header said
  "(dirty working tree)". The dirty check now leaves the output directory out
  wherever it is taken -- ledger, report and lockfile -- and a real
  uncommitted change to the code is still reported. The report also names the
  lockfile a run exports; that file is written after the report, so a first
  run in an empty directory never mentioned it
  (`tests/test_run_provenance.py`).

## [0.3.0] - 2026-10-20

### Added

- `report.html`: a self-contained shareable export of `report.md` on both the
  full-analysis and profile-only report paths. Figures are embedded as data
  URIs, the source markdown hash is stamped into the file, artifact
  verification owns and hashes it, and an altered or missing export fails
  verification (`tests/test_html_export.py`).
- Date-versus-number ambiguity benchmark: `examples/date_number_ambiguity`
  holds a `coerce_numeric_or_date` column with evidence, preserves it under
  automatic cleaning, and resolves through an answers file
  (`tests/test_date_number_ambiguity.py`); documented in the identifier-traps
  case study.
- Synthetic survey case study: labelled categories, a `-999` missing code and
  zero-padded identifiers each surface as an evidenced never-automatic decision
  (`examples/survey`, `tests/test_survey_case.py`,
  `docs/case-studies/survey-data.md`).
- macOS Python 3.13 distribution job in CI; platform coverage recorded in
  `docs/VALIDATION.md`.
- Agent Skills client validation record for ZCode 3.14.4 on Windows
  (installation, discovery and one full analysis; `docs/VALIDATION.md`).

### Corrected

- Report prose no longer claims a group separation the data does not show: the
  executive summary and discussion word null results as null results, the
  discussion's association sentence is derived from the actual correlation
  matrix instead of hardcoded counts, and a `%`-formatting precedence bug that
  garbled one paragraph of every delivered report is fixed.
- Rank-based omnibus results now carry a bootstrap 95% CI for epsilon squared,
  so rank-path reports can satisfy the effect-size and uncertainty-visible
  gates exactly like parametric ones.
- A group with fewer than two observations no longer pushes a NaN p-value
  through the omnibus test into the multiplicity correction (which crashed);
  the comparison is reported as not estimable with the reason.
- Impossible negative values in text columns that will auto-coerce (for
  example a `-999` "not answered" code) are now profiled and raised as a
  `drop_impossible` hold instead of reaching the analysis silently.
- The untouched-column audit no longer crashes on pandas `NA` in text columns
  with blanks.

## [0.2.0] - 2026-10-19

### Added

- Installable Python package and GitHub npm launcher.
- One-command Codex skill installation for npm and Python users.
- Unit-aware analyses for clustered, paired and repeated-measures data.
- Covariate-adjusted comparisons with assumption checks.
- Time-series descriptive analysis, sensitivity artifacts and report audit gates.
- Hash-verified resume, read-only artifact verification and exact dependency lock export.
- Cross-platform distribution, launcher and end-to-end tests.
- Deterministic `.skill` packaging and tagged GitHub release automation.

### Corrected

- Mixed-model comparisons now use maximum likelihood and require valid convergence evidence.
- Invalid repeated-measures and ANCOVA fallbacks are withheld instead of overstated.
- Missingness mechanisms remain undetermined without collection context.

[0.2.0]: https://github.com/MAGA2010/data-master/releases/tag/v0.2.0
[0.3.0]: https://github.com/MAGA2010/data-master/releases/tag/v0.3.0
[0.4.0]: https://github.com/MAGA2010/data-master/releases/tag/v0.4.0
