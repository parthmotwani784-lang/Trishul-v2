# Development and failed-attempt accounting

These intermediate attempts are distinct from final acceptance evidence. The
original `nd-v-gate/` evidence and unchanged historical counterexample source are
preserved. Full raw initial development output also exists in the tool transcript;
it is not reconstructed as a purported raw log here.

- Initial process-boundary harness: **4 failed**. The Windows venv launcher
  attempted a second process inside a one-process Job Object. Launching the
  same base interpreter with explicit dedicated package paths corrected startup.
  The boundary failed before permission; no real notification was sent.
- Initial raw protocol migration: **18 failed, 91 passed**. The old fixtures
  contained incomplete Telegram success evidence/invalid synthetic targets,
  assumed a documentation IP was public, and expected a credential reference
  to appear in an error. Protocol fixture corrections and safe fixed diagnostics
  were required; security expectations were strengthened, not disabled.
- Intermediate complete existing suite: **5 failed, 227 passed**. Remaining
  fixtures used an email default as a Telegram destination and expected an
  unsanitized username character inside the durable identity. Correct synthetic
  targets and the existing identity sanitation were asserted.
- Intermediate external-provider suite: **1 failed, 108 passed**, the final
  same-attempt identity expectation needing the same sanitation correction.
- Initial corrected matrix harness: **48 failed, 108 passed**. Forty-four
  category fixtures tried to mutate a frozen payload (fixed with immutable
  copies). Four DNS cases exposed unsafe-answer configuration errors being
  reclassified as temporary connect errors; their classification was corrected.
- Actual native webhook cleanup test initially failed: the stdlib can close
  the connection after reading headers before returning `getresponse()`. A
  response-header acceptance callback now precedes that cleanup. The complete
  process/manager test then passed, including blocked cleanup termination.
- `mypy-intermediate-merge-annotation-failure.txt`: one typing error in the
  new monotonic-acceptance merge dictionary. Explicit heterogeneous dictionary
  typing corrected it; strict complete-package mypy subsequently passed.
- `pytest-intermediate-native-smtp-fixture-timeout.txt`: **1 failed, 509 passed**.
  Native SMTP's default local-hostname lookup was not yet synthetic and the
  positive fixture used a 1.5-second total budget. The final fixture explicitly
  mocks local FQDN resolution and positive operations use a five-second budget.
  Fault-injection deadline tests retain 1.5 seconds; no safety assertion was
  weakened. The timed-out operation remained unknown, not a fabricated success
  or automatic retry. No external SMTP socket or notification delivery occurred;
  whether the initial OS hostname lookup used cache/local hosts or network was
  not packet-captured. Final native SMTP resolution/transport is synthetic.

Final source evidence reports **513 passed**, zero failures/skips/xfails; nine
separate application regressions pass. Strict mypy, Ruff/format, pip check, exact
24/24 lock inventory and installed-wheel checks pass. The exact original source
snapshot still produces **17 failed, 2 passed** in its historical run; those are
expected failing-before evidence, not unresolved failures of the corrected suite.

Final raw evidence files are not relabeled development summaries. Optional
OpenSSL fixture-generation absence and non-Windows Job Object injection have
explicit skip reasons in source; neither produced a skip on this Windows run.
Linux runtime remains unexecuted/open rather than counted as a pass.

Final additions after the earlier 510-pass run explicitly verify pre-drain
cancellation, cancellation during a partial native request, and blocked-health
loop responsiveness. Persistent quarantine is also projected as blocked by a
restarted manager. The final complete run includes these assertions.

`git diff --check` reports pytest's trailing `E` indentation and terminal blank
line in the preserved raw historical/intermediate failure logs. Those raw bytes
are intentionally retained. The source/test/script/document selection excluding
raw `.txt` logs passes the whitespace check; no source whitespace error is hidden.
