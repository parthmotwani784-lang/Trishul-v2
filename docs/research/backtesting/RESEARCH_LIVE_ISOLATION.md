# Research and live isolation contract

The offline `StrategyRuntime` holds preloaded strategy and feature state. Its `on_bar` call has no reference to Vishnu, the research registry, Parquet reader, simulator or validation database. The same evaluator runs historical replay and synthetic live events. This proves API-level separation only; both can still contend for CPU or storage when put in one operating-system process. No latency or scheduling measurement was performed.

Before operational use, isolate process budgets and queues. Do not let live signal evaluation synchronously wait on discovery, training, validation, reports, approval or historical ingestion. Market events must carry venue/instrument identity, source sequence, event/availability times and provenance. On missing sequence, stale data, unsupported conversion or overload, block new risk and preserve separately authorized protective action. Bounded queues need explicit backpressure and recovery; silent event loss is unacceptable. Research feedback may use rejected screening and validation evidence but must exclude locked holdout details from ordinary Vishnu optimization.

Future deployments need independent Guardian and durable ledger availability. The research prototype does not prove crash recovery, OS isolation, authentication, queue fairness, replay from durable offsets or broker behavior.
