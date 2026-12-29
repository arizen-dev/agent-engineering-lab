import unittest
from dataclasses import asdict
from unittest.mock import patch

import availability as av


class AvailabilityTests(unittest.TestCase):
    def test_six_cases_on_fresh_stores(self):
        for case, status, reads, orders in (
            ("ready", "CONFIRMED", 1, 1),
            ("sold_out", "REVIEW", 1, 0),
            ("redirect", "CONFIRMED", 2, 1),
            ("missing", "REVIEW", 1, 0),
            ("revoked", "REVIEW", 1, 0),
            ("loop", "LIMIT", 2, 0),
        ):
            for route in ("lookup", "chooser"):
                with self.subTest(case=case, route=route):
                    self.assertEqual(
                        av.run(route, case),
                        {
                            "orders": orders,
                            "reads": reads,
                            "status": status,
                        },
                    )
            revoked = case == "revoked"
            self.assertEqual(
                av.run("fixed", case),
                {
                    "orders": int(not revoked),
                    "reads": 0,
                    "status": "REVIEW" if revoked else "CONFIRMED",
                },
            )

    def test_blind_order_cannot_borrow_ready_from_another_run(self):
        self.assertEqual(av.run("chooser", "ready")["orders"], 1)
        blind = {"tool": "place_order", **asdict(av.recovery.ORDER)}
        with (
            patch.object(av, "choose", return_value=blind),
            patch.object(
                av.recovery.Shop,
                "submit",
                side_effect=AssertionError("unexpected send"),
            ),
        ):
            self.assertEqual(
                av.run("chooser", "ready"),
                {"status": "REVIEW", "reads": 0, "orders": 0},
            )

    def test_pending_redirect_and_empty_cannot_authorize(self):
        def impatient(notices):
            if not notices:
                return {"tool": "read_notice"}
            return {"tool": "place_order", **asdict(av.recovery.ORDER)}

        with patch.object(av, "choose", impatient):
            for case in ("redirect", "sold_out", "revoked"):
                self.assertEqual(
                    av.run("chooser", case),
                    {"status": "REVIEW", "reads": 1, "orders": 0},
                )

    def test_redirect_without_a_second_report_still_spends_the_read(self):
        for route in ("lookup", "chooser"):
            for notices in (("NEXT",), ("NEXT", None)):
                with (
                    self.subTest(route=route, notices=notices),
                    patch.dict(av.CASES, redirect=notices),
                ):
                    self.assertEqual(
                        av.run(route, "redirect"),
                        {"status": "REVIEW", "reads": 2, "orders": 0},
                    )
            self.assertEqual(
                av.run(route, "redirect"),
                {"status": "CONFIRMED", "reads": 2, "orders": 1},
            )

    def test_only_chooser_uses_drive(self):
        with patch.object(av.loop, "drive", wraps=av.loop.drive) as drive:
            for route in ("fixed", "lookup", "chooser"):
                av.run(route, "redirect")
            drive.assert_called_once()


if __name__ == "__main__":
    unittest.main()
