# VISHNU independent offline qualification matrix — 2026-12-27

Starting revision: `cfe0303`. Current scope: V1–V6 review/corrections and
independently achievable V7–V8 synthetic work. Earlier blanket PASS is
superseded. PASS below refers only to the named synthetic behavior.

Follow-up resumed at `40426da`: canonical session-gap and resolved-job identity
correction. Current results below include all prior 353/123 cases plus 20 new
behavioral regressions. See `VISHNU_EXPERIMENT_IDENTITY_CORRECTION_REPORT.md`.

| # | Required behavior | Evidence | Verdict / limit |
|---|---|---|---|
| 1 | Missing/corrupt dataset evidence | dataset tests; independent payload/provenance/boundary tests | PASS integrity; real dataset unqualified |
| 2 | No overlapping split boundaries | chronology partition tests; validation fold boundary regression | PASS synthetic |
| 3 | Causal features/future inputs | exact FeatureStream parity, future-cutoff and warmup tests | PASS synthetic; bar-open timing gate remains |
| 4 | Chronological event order | duplicate/order and increasing-availability duplicate regressions | PASS synthetic |
| 5 | Dataset/strategy scope | timeframe rejection, V11 scope check, frozen mixed-source regressions | PASS supported fixtures |
| 6 | Reproducible execution | canonical gap identity, resolved economic/validation plan, changed-input audit, CLI rerun and checkpoint reopen | PASS synthetic; experiment schema v2 |
| 7 | Equivalent candidate dedup | direct screen fingerprint regression and test_v10_scalable checkpoint duplicate tests | PASS bounded paths |
| 8 | Training/validation/OOS separation | fold bounds, canonical source classification and decimal-reformat bypass tests | PASS corrected source identities; old stores require migration review |
| 9 | Walk-forward configuration | original screening tests and full research walk-forward regressions | PASS supported bounds; exact report retained |
| 10 | Cost sensitivity | original robustness stress tests and frozen economics regressions | PASS supplied assumptions; no real-cost calibration |
| 11 | Truthful drawdown arithmetic | Fraction conversion test, frozen economics/analytics tests | PASS descriptive arithmetic; daily/trailing formulas unresolved |
| 12 | Unsupported prop rules fail closed | malformed rule/resolver/partial evidence tests | PASS unknown/partial stays None |
| 13 | Account-specific outcomes | stricter account/rule limits; approval scope/rule bypass tests | PASS synthetic refusal/unknown; full account compatibility gated |
| 14 | Insufficient evidence cannot promote | insufficient warmup, descriptive robustness UNVERIFIED, approval state regression | PASS synthetic |
| 15 | Artifact digest integrity | hash, declared self-hash check, identity conflict, retained snapshot tests | PASS in-memory fixture; durable registry gated |
| 16 | Stale/forged approval evidence | public injection refusal, trusted reviewer separation and time validation | PASS in-process synthetic lifecycle; production identity/signing gated |
| 17 | Strategy modification invalidates identity | original artifact hash tests; changed payload/config checkpoint research tests | PASS fixture identity binding |
| 18 | Frozen V11 preservation | 19 Git-derived imported-source pins, drift refusal, all research regressions | PASS source preservation + synthetic behavior; no engine changes |
| 19 | Interrupted/reopened jobs | frozen checkpoint regressions, changed-gap refusal with original rows retained, canonical reordered-gap resume, separate-job isolation, V7 corruption checks | PASS fixture; physical durability not certified |
| 20 | Bounded resources | max rows/candidates/windows checks, lazy-grid frozen tests, fixed 60-bar local CLI | PASS bounded fixtures; config time fields are not hard process limits |
| 21 | Night Backtester interface | existing typed request/result tests and explicit unavailable port | PASS contract only; actual orchestration gated/separate |
| 22 | Dashboard/notification shapes | local summaries/events; offline report projection | PASS local shapes; no external wiring/delivery claim |
| 23 | No automatic execution authority | dispatch False, unavailable A24/activation, offline workflow tests, A24 registry regressions | PASS synthetic boundary; real activation not authorized |
| 24 | Preserve Trishul/ROLEX and unrelated modules | Git scope verification and unchanged baseline paths | PASS source evidence; no original repo access needed |
| 25 | No historical archive access | fixed synthetic generator; no archive paths in executed research flow | PASS authorized execution scope; no physical archive audit |

| Qualification layer | Actual result |
|---|---|
| Starting implementation | 68 original tests passed while 23 new counterexamples failed |
| Final source suite | 373 passed: all prior 353 plus 20 new; 143 VISHNU plus 230 research/A24 registry/import-boundary regressions |
| Installed-wheel suite | 143 passed: all prior 123 plus 20 new, from isolated sandbox; site-packages imports verified |
| Static | Ruff passed; strict mypy passed for 19 VISHNU files |
| Dependencies | Exact installed lock versions; offline hash-required install; pip check and frozen lock check passed |
| Packaging | Two byte-identical offline wheels; installed CLI and same-checkpoint resume passed |
| V7–V8 offline scope | Synthetic local evidence/projection/resume/corruption boundary checks completed |
| Full strategy acceptance / production / promotion | NOT QUALIFIED; owner and integration gates remain |

Raw commands and outcomes: `evidence/independent-review/qualification.json` and
adjacent logs. Findings and scope: `VISHNU_INDEPENDENT_REVIEW_REPORT.md`.
The review ZIP manifest verifies package integrity; it does not prove trading
safety, profitability, source authentication or external integration.
