import unittest
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import recovery
from proposal import execute


class ProposalTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.order = replace(recovery.ORDER, quantity=1)
        self.call = {"tool": "place_order", **asdict(self.order)}

    def test_invalid_never_opens_shop_or_dispatches(self):
        bad = [
            None,
            [],
            {},
            dict(self.call, tool="cancel"),
            dict(self.call, override=True),
            dict(self.call, approval=self.order),
            dict(self.call, fault="lost_ack"),
        ]
        for key in self.call:
            bad.append({k: v for k, v in self.call.items() if k != key})
        with (
            patch.object(recovery, "Shop") as shop,
            patch.object(recovery, "run") as run,
        ):
            for proposal in bad:
                with self.subTest(proposal=proposal):
                    self.assertEqual(
                        execute(self.root, proposal, self.order), ("REVIEW", None)
                    )
            for field, values in (
                ("quantity", (True, False, 0, -1, 1.0, "1", None)),
                ("operation", ("", "  ", 1)),
                ("account", ("", "\t", None)),
                ("item", ("", "  ", [])),
            ):
                for value in values:
                    with self.subTest(field=field, value=value):
                        change = {field: value}
                        for approval in (self.order, replace(self.order, **change)):
                            self.assertEqual(
                                execute(self.root, self.call | change, approval),
                                ("REVIEW", None),
                            )
            for field in asdict(self.order):
                change = {field: 2 if field == "quantity" else "different"}
                self.assertEqual(
                    execute(self.root, self.call | change, self.order), ("REVIEW", None)
                )
                self.assertEqual(
                    execute(self.root, self.call, replace(self.order, **change)),
                    ("REVIEW", None),
                )
            for approval in (
                None,
                asdict(self.order),
                replace(self.order, quantity=True),
            ):
                self.assertEqual(
                    execute(self.root, self.call, approval), ("REVIEW", None)
                )
            run.assert_not_called()
            shop.assert_not_called()

    def test_fixed_workflow_and_proposal_agree(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            direct = recovery.run(root, recovery.Shop(root), self.order, self.order)
        self.assertEqual(direct, ("CONFIRMED", 1))
        self.assertEqual(execute(self.root, self.call, self.order), direct)
        shop = recovery.Shop(self.root)
        self.assertEqual(
            shop.receipts(self.order.operation), [(1, self.order.payload())]
        )

    def test_lost_ack_rechecks_authority_before_recovery_and_replay(self):
        self.assertEqual(
            execute(self.root, self.call, self.order, "lost_ack"), ("UNKNOWN", None)
        )
        for _ in range(2):
            with patch.object(recovery, "run") as run:
                changed = replace(self.order, account="other")
                self.assertEqual(
                    execute(self.root, self.call, changed), ("REVIEW", None)
                )
                run.assert_not_called()
            self.assertEqual(
                execute(self.root, self.call, self.order), ("CONFIRMED", 1)
            )
            self.assertEqual(recovery.Shop(self.root).counts(), (1, 1))


if __name__ == "__main__":
    unittest.main()
