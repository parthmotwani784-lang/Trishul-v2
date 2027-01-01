
## 2026-12-27 BRAHMA independent review — source correction checkpoint

Phase/task: authorized BRAHMA B1–B6 independent implementation review and
independently achievable B7–B8 offline qualification. Requested anchor 97fa2da;
existing clean successor a052423 retained on feature/brahma-market-data-readiness
in TRISHUL-V2-brahma. No other worktree was modified.

Changed source files: src/trishul/brahma/{clock,config,dedup,feed,freshness,
ingest,integration,notifications,ports,queue,readiness,sequence,state}.py.
Changed tests: BRAHMA feed/ingest/integration/ports/readiness/sequence fixtures
and assertions; new test_independent_review.py and test_offline_integration.py.
Also changed scripts/check_boundaries.py to register BRAHMA's approved inward
imports and HANDOFF.md. Existing authority modules, original Trishul/ROLEX,
Data Factory/history, dependency locks and governing architecture are unchanged.

Behavioral before evidence: 22 failures reproduced against the unchanged
baseline installed wheel (before.xml/log). Corrections cover complete scope
identity/configured mappings, actual epochs/current handles, worker/callback
ownership after timeouts, bounded resource/configuration enforcement, sequence
semantics/recovery evidence, all overflow policies, clock rollback/read-time
expiry and notification acceptance/termination/identity. New offline composition
reuses existing Tick, ModuleView and notification intake/outbox only.

Tests actually run at this checkpoint: 210 BRAHMA cases passed (162 original
plus 48 new), verified from the ongoing noneditable installed-wheel log.
The 515 original affected regressions remain in progress here; no complete
suite acceptance is claimed by this checkpoint. Ruff and format passed;
mypy --strict passed all 18 source files; full import-boundary graph passed;
pip check, offline lock check and installed-version comparison passed. Two
offline wheels were byte-identical and installed source/wheel bytes matched.
Existing dedicated CPython 3.14.11 BRAHMA venv and locked dependencies reused.

Limitations/open risks: fixture evidence is not authenticated provider,
operational isolation, Linux, durable recovery or launcher activation proof.
Python callbacks/threads cannot forcibly terminate arbitrary blocking code;
ownership remains blocked. Real clock/skew/freshness and calendar policy,
provider replay authenticity and consumer/supervisor integration remain gates.
No real credentials, provider/broker connection, archive access, heavy benchmark,
external delivery, push, merge or activation occurred.

Commit: this focused local source-correction commit; its exact ID will be pinned
in the final qualification entry. Next gate: finish the existing regression run,
verify the review package, then stop for final independent offline review.
