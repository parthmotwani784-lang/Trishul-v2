"""Deterministic tests of the disposable supervisor's failure behavior."""

import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from rolling_supervisor_prototype import OfflineSupervisor, Snapshot


class SupervisorTest(unittest.TestCase):
    def test_every_occupied_account_is_monitored_including_after_a_failure(self):
        seen = []
        snapshot = lambda: Snapshot(("one", "two", "three"), (), True)

        def monitor(account):
            seen.append(account)
            if account == "two":
                raise OSError("unavailable")
            return True

        result = OfflineSupervisor(snapshot, monitor, lambda _: "absent", lambda _: True).cycle()
        self.assertEqual(seen, ["one", "two", "three"])
        self.assertEqual(result.failed_monitoring, ("two",))
        self.assertFalse(result.admission_ready)

    def test_active_or_uncertain_claim_is_not_released(self):
        called = []
        snapshot = lambda: Snapshot(("one",), ("claim",), True)
        supervisor = OfflineSupervisor(snapshot, lambda _: True, called.append, lambda _: False)
        result = supervisor.cycle()
        self.assertEqual(called, [])
        self.assertEqual(result.unresolved, ("claim",))
        self.assertFalse(result.admission_ready)

    def test_authorized_recovery_still_requires_fresh_snapshot(self):
        snapshots = iter([Snapshot(("one",), ("claim",), True), Snapshot(("one",), (), True)])
        supervisor = OfflineSupervisor(lambda: next(snapshots), lambda _: True,
                                       lambda _: "absent", lambda _: True)
        result = supervisor.cycle()
        self.assertTrue(result.admission_ready)
        self.assertEqual(result.recovered, ("claim",))

    def test_reconciliation_uncertainty_blocks(self):
        snapshot = lambda: Snapshot(("one",), ("claim",), True)
        supervisor = OfflineSupervisor(snapshot, lambda _: True,
                                       lambda _: "unknown", lambda _: True)
        self.assertFalse(supervisor.cycle().admission_ready)

    def test_full_capacity_keeps_monitoring_all_accounts(self):
        occupied = tuple(str(index) for index in range(10))
        seen = []

        def monitor(account):
            seen.append(account)
            return True

        supervisor = OfflineSupervisor(lambda: Snapshot(occupied, (), True), monitor,
                                       lambda _: "absent", lambda _: True)
        result = supervisor.cycle()
        self.assertEqual(seen, list(occupied))
        self.assertFalse(result.admission_ready)
        self.assertEqual(result.reason, "capacity_full")

    def test_newly_occupied_account_cannot_be_silently_skipped(self):
        snapshots = iter([Snapshot(("one",), (), True), Snapshot(("one", "two"), (), True)])
        supervisor = OfflineSupervisor(lambda: next(snapshots), lambda _: True,
                                       lambda _: "absent", lambda _: True)
        self.assertFalse(supervisor.cycle().admission_ready)

    def test_snapshot_failure_and_duplicate_identity_block(self):
        for value in (Snapshot(("one", "one"), (), True), Snapshot((), (), False)):
            with self.subTest(value=value):
                supervisor = OfflineSupervisor(lambda: value, lambda _: True,
                                               lambda _: "absent", lambda _: True)
                self.assertFalse(supervisor.cycle().admission_ready)

        def fail():
            raise OSError("storage")

        self.assertEqual(OfflineSupervisor(fail, lambda _: True, lambda _: "absent",
                                           lambda _: True).cycle().reason, "snapshot_unavailable")

    def test_overlapping_cycle_is_denied(self):
        entered = threading.Event()
        release = threading.Event()

        def monitor(_):
            entered.set()
            self.assertTrue(release.wait(2))
            return True

        supervisor = OfflineSupervisor(lambda: Snapshot(("one",), (), True), monitor,
                                       lambda _: "absent", lambda _: True)
        thread = threading.Thread(target=supervisor.cycle)
        thread.start()
        self.assertTrue(entered.wait(2))
        self.assertEqual(supervisor.cycle().reason, "cycle_in_progress")
        release.set()
        thread.join(2)
        self.assertFalse(thread.is_alive())


if __name__ == "__main__":
    unittest.main()
