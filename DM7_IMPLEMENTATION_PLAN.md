# DM-7 implementation and qualification plan

This plan proposes work after the owner design gate. It authorizes no
implementation, product activation or expansion of the existing Launcher
workstream.

## Scope decisions before editing

| Decision | Required agreement | Blocks |
|---|---|---|
| D7-1 Source and host composition | Pin the exact Launcher, viewer and Dashboard backend files. Confirm asset rights, source lineage and which components remain independently deployed. Select a disposable loopback-only profile. | Combining existing Dashboard rendering, management tabs and hosting |
| D7-2 Loopback shell security | Approve same-origin asset allowlist, TLS trust, scopes, cache/read limits and viewer identity projection. Review the compatibility path for legacy monitoring. | Integrated shell and authenticated status reads |
| D7-3 Launcher control boundary | Explicitly authorize any Launcher changes beyond the original supervision design. Approve canonical profile/root binding, persistent lock, instance generation, owner proof and a durable lookup-only outcome port. | Start, shutdown and recovery controls |
| D7-4 Protection and resource evidence | Select the runtime lineage and prove new-risk fence, protective continuity, quiescence, safe resource containment and partial-start recovery on the allowed fixture. Operational lifecycle needs separate Phase 7.7, Guardian and SHIVA approval. | Enabling any control that can affect protecting processes |
| D7-5 Operational qualification | Review local packaging, restore and trust procedures. Decide authorized platform support, operational resource limits and independent integration qualification. | Operational serving, automatic restarts, platform supervision or DM-8 promotion |

## Ordered implementation after approval

1. **Read-only integration first.** Audit pinned files per migration
   policy. Compose the existing monitoring renderer and scoped account,
   credential and module views. Add a redacted readiness projection using
   existing status types, preserving monitor compatibility and bounded
   reads. Show readiness provenance and defer unavailable actions.
2. **Qualified fixture host.** Extend the existing DM-3 browser composition
   through a fixed asset registry with explicit session and projection
   scope checks. Verify real-browser login/reload/logout, privilege
   changes, read-only monitoring and safe handling of missing sources.
   Include no browser process-control dispatcher in the first qualification
   slice unless separately authorized.
3. **Ownership and durable effect evidence.** In the owning Launcher,
   qualify persistent OS locking, stale/foreign identity refusal and
   original outcome lookup. Integrate one scoped synthetic start/stop
   adapter only when authorized. Record a bounded launch profile and
   confirm owner-side recovery before exposing enabled controls.
4. **Protection and teardown.** Verify entry fencing, protective continuity,
   authoritative shutdown/drain and crash handling through the real
   entrypoint. Preserve the existing CLI meanings. Unproven controls stay
   unavailable; retain read-only operation and the existing standalone
   viewer as the rollback path.
5. **Offline package and independent review.** Run CPython 3.14.11 source
   and installed-wheel qualification with the pinned dependencies. Use
   bounded synthetic fault injection only. Archive authority pins, report,
   exact test outcomes, browser screenshots, wheel metadata and hashes.
   Stop at independent implementation review. Any wider integration or
   DM-8 work needs approval.

## Compatibility, rollback and resources

Include source and actual wheel regressions against all 700 DM-6 source
and 702 DM-6 wheel checks, plus Launcher and backend suites at exact
baseline. Verify repeatable wheel builds, strict mypy, Ruff, formatting,
lockfile integrity, read-only monitoring and no import side effects. Add
focused POSIX and Windows ownership tests, with hardlink/reparse and stable
lock checks wherever supported. Any unsupported platform/storage behavior
remains unavailable rather than extrapolating a result.

Accept read-only rollback of the shell independently. For a command
rollback, first fence command admission and verify every original intent,
owner and protection obligation. Hold unknown operations across version
changes. Preserve evidence and prevent old writers from bypassing a new
lock namespace or scope contract. Historical schemas and runtime
deployment rollback across unresolved effects need a dedicated rehearsal.

Expected tests and release gates are in the
[acceptance matrix](DM7_ACCEPTANCE_MATRIX.md). No runtime tests or
benchmarks are part of this design delivery.
