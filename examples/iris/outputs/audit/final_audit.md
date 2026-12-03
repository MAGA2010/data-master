# Final audit -- Iris morphometrics

_Generated 2026-12-03 02:03 太平洋标准时间(墨西哥) by scripts/final_audit.py from the artifacts on disk. This audit reads the report; it does not trust it._

**Verdict: NOT SUBMISSION-READY**

Blocking issues:
- Gate 1 (n explicit and unit-defined): independent unit not declared: no --unit-key given; the row is assumed to be the independent unit, and every test below inherits that assumption; analysis question is exploratory; confirmatory declarations are missing: group, outcomes, independent_unit

| Gate | Name | Status |
|---|---|---|
| 1 | n explicit and unit-defined | **FAIL** |
| 2 | missing data mechanism declared | **WARN** |
| 3 | effect size accompanies p | **PASS** |
| 4 | uncertainty visible | **PASS** |
| 5 | multiple comparisons corrected | **PASS** |
| 6 | sensitivity tested | **PASS** |
| 7 | no association-to-mechanism upgrade | **PASS** |
| 8 | unknowns flagged | **PASS** |

## Gate 1 -- n explicit and unit-defined   [FAIL]

- **Evidence**: n=158 is recorded per outcome and per group, but the independent unit or question specification is incomplete.
- **Issues**:
  - independent unit not declared: no --unit-key given; the row is assumed to be the independent unit, and every test below inherits that assumption
  - analysis question is exploratory; confirmatory declarations are missing: group, outcomes, independent_unit
- **Fix**: re-run with --unit-key, --group, and --outcomes explicitly declared; the report already marks incomplete selections as exploratory.

## Gate 2 -- missing data mechanism declared   [WARN]

- **Evidence**: 2 variable(s) carry missing values and 2 have no declared mechanism.
- **Issues**:
  - AUTHOR_INPUT_NEEDED: missingness mechanism for: sepal_width_cm, petal_width_cm
- **Fix**: record collection context and a justified assumption; a small missing fraction or an association screen cannot establish it.

## Gate 3 -- effect size accompanies p   [PASS]

- **Evidence**: all 4 estimable tests carry an effect size with a 95% CI.

## Gate 4 -- uncertainty visible   [PASS]

- **Evidence**: every descriptive statistic carries an SE, every comparison figure states its interval, and every prose p value sits beside a CI.

## Gate 5 -- multiple comparisons corrected   [PASS]

- **Evidence**: BH correction over a family of 4; 4 adjusted p value(s), all finite. Raw and adjusted values are both reported.

## Gate 6 -- sensitivity tested   [PASS]

- **Evidence**: 64 perturbation(s) ran across 4 outcome(s) (leave-one-group-out, block jackknife, extreme-value fence, strict complete cases) and every one agreed with the primary verdict at alpha=0.05. Appendix A1 reports them.

## Gate 7 -- no association-to-mechanism upgrade   [PASS]

- **Evidence**: no forbidden construction appears outside a disclaimer (11 patterns checked across 479 lines).

## Gate 8 -- unknowns flagged   [PASS]

- **Evidence**: every unknown the pipeline detected is written AUTHOR_INPUT_NEEDED and repeated in Appendix B (unit undeclared).

## Structural checks

| Check | Status | Detail |
|---|---|---|
| required sections | **PASS** | all 10 required sections present |
| at least one caveat | **PASS** | 7 caveat(s) |
| figure title / caption / body | **PASS** | all 3 figure(s) carry title, caption and a three-part body |
| number provenance | **PASS** | 11 registered claim(s) in report_build.json |
| PDF delivered | **PASS** | backend reportlab, 483885 bytes |
| writer self-audit | **PASS** | 0 forbidden phrases in the writer's own scan |

## Journal routing

- **Journal family**: Nature Portfolio
- **Reporting standards**: Nature Portfolio reporting standards + the 8 data-master statistical gates
- **Checklist for this design**: Nature Portfolio reporting standards (design checklist AUTHOR_INPUT_NEEDED)
- **Design inferred**: `generic`
  - no design statement was found in the data or the report; pass --design to select the EQUATOR checklist that applies
  - checklist selected: Nature Portfolio reporting standards (design checklist AUTHOR_INPUT_NEEDED)

| Reporting item | Status | How it is evidenced |
|---|---|---|
| n_and_unit | CHECKED BY THE 8 GATES | inferential.unit_of_analysis.unit_key is set and every estimable test reports n |
| missing_data | CHECKED BY THE 8 GATES | every column above 5% missing carries a declared mechanism |
| effect_size_ci | CHECKED BY THE 8 GATES | every estimable test carries an effect size with a 95% CI |
| multiplicity | CHECKED BY THE 8 GATES | a multiplicity family is declared whenever more than one test is reported |
| data_availability | AUTHOR INPUT NEEDED | author-supplied |
| code_availability | AUTHOR INPUT NEEDED | author-supplied |
| funding | AUTHOR INPUT NEEDED | author-supplied |
| conflict_of_interest | AUTHOR INPUT NEEDED | author-supplied |
| author_contributions | AUTHOR INPUT NEEDED | author-supplied |

## What must change before this is submitted

1. **Gate 1 (n explicit and unit-defined)** -- re-run with --unit-key, --group, and --outcomes explicitly declared; the report already marks incomplete selections as exploratory.
