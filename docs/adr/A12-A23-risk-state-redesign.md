# A12–A23 — P7.7 risk architecture directions
Status: owner approved for offline engineering, 2026-12-14. Not production approval. A11 remains proposed. Alternatives: retain P7.5 path, full batch, database migration, native rewrite, distributed cache; retain reference path and evaluate incremental redesign first based on P7.6 measured latency and five advisory consultations.

| ID | Approved direction | Evidence / constraint |
|---|---|---|
| A12 | Single logical owner of risk mutations | deterministic ordering, durable atomic shared budget |
| A13 | Continuous incremental RAM state | rebuildable from committed evidence, no dropped significant observations |
| A14 | Lightweight internal objects, Pydantic boundaries | differential validation and immutable evidence parity |
| A15 | SQLite WAL FULL evaluation | compare DELETE EXTRA, crash/recovery and durability; no production selection |
| A16 | Short atomic transactions and explicit partial-wave semantics | per-account outcomes, no hidden partial commits |
| A17 | Independent account execution default | shared portfolio conservation, deterministic allocation; collective legacy path retained |
| A18 | Guardian priority and durable protection | bounded nonpreemptive groups, sustained starvation tests |
| A19 | Retain Decimal/Fraction | exact sizing and conversion; no lossy approximation |
| A20 | Isolated profiling and representative benchmarks | all outcomes, sustainable feed, memory and I/O |
| A21 | No additional paid infrastructure | existing host, locked tools; no new dependency without approval |
| A22 | Safety parity and recovery before promotion | persistent holds, unknown ACK, fences, oracle tests |
| A23 | Focused time-boxed redesign before separate offline Shiva decision | stop for review; existing pre-P8 gate remains until explicit owner revision |

Consequences: independent account commits may yield partial waves; shared risk remains atomically enforced in one durability domain. No RAM-only authorization, unsafe retries, separate protective database adoption, dropped financial evidence or automatic resume. P7.7 milestones are one delivery; report blockers rather than extending indefinitely. No production or broker authorization.
