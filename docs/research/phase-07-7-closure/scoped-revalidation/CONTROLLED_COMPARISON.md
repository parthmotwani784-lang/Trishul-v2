# Controlled Phase 7.7 comparison plan

Run after the owner explicitly confirms an isolated window. Use the host
and dependency verification in the existing runbook. Pin source, harness,
fixture, lockfile, Python 3.14.11 and SQLite identities. Retain the synthetic
fault replays alongside the measurements. [Isolated window procedure](ISOLATED_WINDOW.md)

| Arm | Work under comparison | Required reference and boundary |
| --- | --- | --- |
| Current baseline | Run the existing SQLite admission path from `a3de50f`. | Use the same original offers as every paired arm. Record both the uncontended and concurrent maintenance/protection workloads. |
| Scoped cache and context reuse | The `scoped` arm supplies an account/portfolio witness to the existing cached exposure builder. It supplies the validated context on the same scoped preflight revision. | Check the published interval and common cut before any cache lookup. Keep original proof, expiry and exact liability parity. Refresh or fall back to the canonical cold evaluation when a peer changes. Report context reuses and canonical fallbacks. |
| Guardian shadow | The `shadow` arm runs the same authoritative stream as baseline. It saves store cuts and fixture clocks outside measured offer windows, then runs the existing read-only comparison after the repetition. | Use original terminal results and original offer identities. Shadow results carry no authority and do not contribute to admission or commit metrics. Snapshot capture and replay times are separate fields. Repetition-level resource totals for this arm include snapshot capture. An uncertain original is withheld in the shadow and reconciled by the original key. |
| Bounded whole-cohort groups | The `grouped` arm partitions the submitted wave by durable portfolio, then submits one whole cohort per job through the existing priority writer and prepared batch. | Preserve original outcome ordering and check the full submitted membership mapping under each real write lock. Use a cap of two for independent cohorts. Record the shared-cohort control with matching width and the oversize refusal with cap two. Stop the suffix on uncertainty and preserve protective authority. |

The runner plans 44 cells across the five focused cohorts, with both
uncontended and maintenance/protection modes. Four additional cells retain
the oversized shared cap-two offers. The harness pins the treatment and
shadow scripts by hash in addition to its existing driver and fixture pins.
All active authorization stays inside the existing ledger. A standalone
singleton trace or a restricted group replay cannot substitute for this
matched workload.

From the clean PR worktree, use the locked interpreter as `$python`.
Omit the last two flags for a planning-only manifest. Add both flags only
after the owner confirms the isolation window and the host checks pass.

```powershell
rtk proxy $python -I -B scripts/run_p77_matrix.py --focused-comparison --baseline-root ../TRISHUL-V2/.foundation/p76-delivery --candidate-root . --candidate-revision (rtk proxy git rev-parse HEAD) --output (Join-Path $env:TEMP 'p77-focused-comparison') --execute --isolation-confirmed
```

The runner writes the plan and raw JSONL attempts under the chosen output
directory, preserves completed-cell hashes and writes `summary.json` for the
verified cells. Use `--resume` with the same checkout, output and isolation
confirmation to continue an interrupted run. The command checks the clean
fixture pin and the production source tree from `dd23844` before execution.
All four arms use the reviewed runtime lock. The older P7.6 checkout supplies
fixtures only, and its distinct lock is recorded as fixture provenance.

## Correctness evidence before timing

The scoped arm checks every represented exposure row's actual start and
expiry timestamps, readiness, currency and common event time before a
warm lookup. A backwards read within a valid interval forces a canonical
rebuild without prepared-context reuse. The canonical builder still constructs
the data and proof inputs. The prepared context is supplied only while the
current clock is within the validated state window and the whole revision
tuple agrees.
A peer change falls back to the original path. The regression fixture
reproduced a warm read before a verified exposure publication started.
The benchmark arm withheld that warm object. Paired stores matched the
prepared plan, proof, expiry, exact liability and original-request replay
through a fresh context and after a peer reservation.

The collective-path peer comparison reads the later account's portfolio for
both sides of the comparison. The deterministic probe observed the legacy
preflight rebasing step reach an unrelated portfolio after the first offer
committed. It conserved both accounts' exact totals in the test. The grouped
treatment submits only one represented portfolio per job and checks the
full wave's planned membership under each existing write lock, so the
defect is outside its cohort boundary. The reference path retains its
current collective behavior.

Existing priority writer tests in the bounded composition observe an actual
protective action between two real batch commits. Controlled probes cover
oversized cohorts, a stale roster, shared limits, expiry and lost commit
acknowledgement. Original offers retain their digest and intent identity.
Recovery inspects exact original requests after writer shutdown and store
reopen. The shadow replays both a strict refusal with a coherent successor
and an already committed original. Shadow output has no reservation or
dispatch authority.

Functional checks exercise the four arms on single synthetic cells. The
matrix test routes all 44 subprocess commands through a stub, including
manifest hashes, group-cap variants and resume. No controlled performance
measurements were run.

Use the existing five focused cohorts. Rotate arm order and use fresh copies
of the same stores. Keep the original control timing and coherent fixture
as named treatments where a fixture comparison is needed. Use identical
input order, repetitions and offer/arrival generation within each pair.
Preserve original offer eligibility, count every original deadline miss or
refusal, and retain terminal outcomes and complete-wave counts. When the
fault changes current evidence, record the original cut and actual outcome
before evaluating any successor. Separate scope hits, expired contexts,
policy/scope misses and canonical rebuilds in the counters.

Collect the existing monotonic timestamps for original signal, offer, queue,
successful durable commit, all-offer completion, writer acquisition and
commit, and protective queue and claim. Also record maximum uninterrupted
writer occupancy, SQL and serialization counts, exact account and portfolio
liability, lost-acknowledgement resolution and reopen outcomes. A savepoint is
not an intergroup scheduling boundary. The protection-duration measure uses
actual commits and claims within each contention fixture.

The acceptance targets remain at least 99% eligible admission, at most 20 ms
single-account p95 and at most 500 ms for a complete 100-account signal.
Focused measurements leave 100-account qualification open. Retain any
evidence of unbounded work or disagreement for review before increasing scope.
