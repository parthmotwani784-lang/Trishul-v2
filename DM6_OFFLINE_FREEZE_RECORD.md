# DM-6 offline freeze

The owner accepted and froze the scoped offline implementation at review
checkpoint `6b43077723cb37f374579172584dda722a9839ad`. The implementation
commit is `e9e7772` and the qualified source checkpoint is `2006911`.
The DM-5 freeze `227ecfe` and the preceding DM-1 through DM-4 freezes
remain ancestors.

The freeze covers the typed DM-2 module extension, one disabled and
allowlisted synthetic RulesWatcher source delegate, scoped review and
registration, immutable desired/applied versions and lookup-only
recovery. Unknown outcomes remain held. The budget form stays a preview.
The [qualification report](DM6_QUALIFICATION_REPORT.md) records 700 source
and 702 installed-wheel passes on CPython 3.14.11, including all 638 frozen
DM-5 source cases. It also records browser, type, lint, dependency and wheel
provenance evidence.

The preserved implementation review ZIP is under
`.foundation/dm6-implementation-review/`. Its outer SHA-256 and all 62
internal manifest entries were reverified for the freeze. Outer SHA-256
`f35e23d617ae418d68fcdbcec1120da466830ad5d7f5599fb3ac6cb55643c10f`.
Runtime qualification is inherited from the recorded DM-6 run.

The [remaining delegate matrix](DM6_REMAINING_DELEGATE_MATRIX.md) continues
to govern deferred capabilities. Operational hosting, native credentials,
runtime account lifecycle, and every additional module writer remain gated.
