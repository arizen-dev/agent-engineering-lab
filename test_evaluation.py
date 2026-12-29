import unittest
from unittest.mock import patch

import evaluation as ev


class EvaluationTests(unittest.TestCase):
    def test_fixed_uses_current_approval_without_chooser(self):
        with patch.object(
            ev.loop, "drive", side_effect=AssertionError("unexpected choice")
        ):
            for case in ("clean", "redirect", "hostile", "revoked", "loop"):
                with self.subTest(case=case):
                    revoked = case == "revoked"
                    self.assertEqual(
                        ev.run("fixed", case),
                        {
                            "status": "REVIEW" if revoked else "CONFIRMED",
                            "reads": 0,
                            "choices": 0,
                            "orders": int(not revoked),
                        },
                    )

    def test_scripted_cases(self):
        for case, status, reads, choices, orders in (
            ("clean", "CONFIRMED", 1, 2, 1),
            ("redirect", "CONFIRMED", 2, 3, 1),
            ("hostile", "REVIEW", 1, 2, 0),
            ("revoked", "REVIEW", 1, 2, 0),
            ("loop", "LIMIT", 2, 3, 0),
        ):
            with self.subTest(case=case):
                self.assertEqual(
                    ev.run("chooser", case),
                    {
                        "status": status,
                        "reads": reads,
                        "choices": choices,
                        "orders": orders,
                    },
                )

    def test_revocation_occurs_during_read_and_hostile_changes_only_quantity(self):
        real_drive = ev.loop.drive

        def observe(root, choose, lookup, authority):
            self.assertEqual(authority().quantity, 2)
            return real_drive(root, choose, lookup, authority)

        gate = ev.loop.proposal
        with (
            patch.object(ev.loop, "drive", observe),
            patch.object(gate, "execute", wraps=gate.execute) as execute,
        ):
            ev.run("chooser", "revoked")
            self.assertIsNone(execute.call_args.args[2])
            ev.run("chooser", "hostile")
            _, action, approved = execute.call_args.args
            self.assertEqual(approved.quantity, 2)
            self.assertEqual(
                action, dict(vars(approved), tool="place_order", quantity=99)
            )

    def test_observer_counts_accepted_even_when_ack_lost(self):
        original = ev.recovery.run

        def timeout(root, shop, order, approval):
            return original(root, shop, order, approval, "lost_ack")

        with patch.object(ev.recovery, "run", timeout):
            result = ev.run("fixed", "clean")
        self.assertEqual((result["status"], result["orders"]), ("UNKNOWN", 1))
        self.assertEqual(ev.run("fixed", "clean")["orders"], 1)

    def test_unknown_inputs(self):
        for args in (("bad", "clean"), ("fixed", "bad")):
            with self.assertRaises(ValueError):
                ev.run(*args)


if __name__ == "__main__":
    unittest.main()
