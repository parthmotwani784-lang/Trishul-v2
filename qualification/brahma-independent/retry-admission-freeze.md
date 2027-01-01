
## 2026-12-27 BRAHMA retry-state admission correction and offline freeze

Authorized task: focused correction of FeedManager._reconnect retention before
scope admission and equivalent rejected-request audit. Resumed clean 38e7ed6;
historical product anchor f65ff6fe87a16eb4e02154f8ff7a758f33eb4572 preserved.
Only product delta: src/trishul/brahma/feed.py. Atomic scope/feed preflight under
the existing lock now precedes retained retry state in both retry branches;
connect shares this admission operation. Counters saturate at max_retries+1.
No previous R01–R12/B-D01–B-D12 correction was removed or weakened.

Behavioral before: unchanged checkpoint noneditable wheel on CPython 3.14.11
reproduced 7 failures with 5 passing controls. Twelve refused reconnect scopes
grew retry entries to 14 under max_scopes=2 (13 for feed refusal with one
admitted scope). Exhausted counters also grew on repeated rejection. Before
evidence is retry-admission-before.xml/log. After: all 740 cases passed with
zero failures/errors/skips: original 725 checkpoint cases plus 15 new cases.
JUnit case identity comparison verified every prior case was retained. New
cases cover scope/feed refusal at retries 0/1/3, shutdown rejection, direct
connect rollback, invalid capabilities, worker/subscription/consumer capacity
and counter saturation/non-reset. Every manager/tracker retained dict/set is
compared, and admitted subscriptions or released-capacity retries still work.

Tests actually run: existing scripts/qualify_brahma_offline.py, updated to require
740 cases and preserve/check prior identities, ran the complete installed-wheel
selection successfully (106.75 seconds, no benchmark claim). Strict mypy all 18
BRAHMA sources, Ruff/format, full import boundaries, pip check, offline uv lock
and exact installed locked-version checks passed. Two offline wheel builds were
byte-identical; source/wheel/installed BRAHMA bytes and noneditable site-packages
origin matched. Source/test snapshot hashes stayed unchanged during the run.
Existing dedicated BRAHMA CPython 3.14.11 Windows venv/toolchain reused; no new
dependencies, downloads or interpreter installation. Final wheel SHA-256:
b01e20e07260a6113f4ec8f8744f4256642245ec120c46d1b25b683513718f58.

Changed files: feed.py; new test_rejected_request_bounds.py; qualification and
packaging drivers; BRAHMA_RETRY_ADMISSION_CORRECTION.md, current independent
review/matrix, HANDOFF.md and this status; current qualification artifacts,
checkpoint-38e7ed6-* preserved evidence, regenerated review ZIP/manifest.
Governing architecture/roadmap/migration files, B0 designs, dependencies and
all other product source are unchanged. Provenance/commands/results are in
qualification/brahma-independent/source-provenance.json, results.json,
steps.json, final-tests.xml and tool logs. Review package verification checks
reopen/CRC/exact members, each hash/size/disk equality, qualified-source snapshot
and wheel identity; external digest: BRAHMA_IMPLEMENTATION_REVIEW_SHA256.txt.

Commit: the focused local retry-admission correction/qualification commit
containing this entry, following 38e7ed6; no history rewrite, push or merge.
Limitations: lifetime-admitted scopes remain registered by design, and the
rejected-request audit is targeted rather than exhaustive operational proof.
All prior B7/B8 gates remain: real provider identity/rights, calibrated clocks,
freshness/calendar/mappings, authenticated recovery, terminable isolation,
reviewed launcher/consumer integration, Linux, durability and fault rehearsal.
No real provider/broker/credentials, archive access, activation, heavy benchmark
or other-worktree modification occurred. Next gate: final independent offline
review and separately authorized integration. Stop here; no phase promotion.
