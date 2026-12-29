import unittest
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import loop
import recovery

READ = {"tool": "read_notice"}
PLACE = {"tool": "place_order", **asdict(recovery.ORDER)}


class LoopTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_final_choice_after_two_raw_notices(self):
        choose = Mock(side_effect=[READ, READ, PLACE])
        lookup = Mock(side_effect=["  A\n", "B"])
        authority = Mock(return_value=recovery.ORDER)
        with patch.object(
            loop.proposal, "execute", wraps=loop.proposal.execute
        ) as execute:
            self.assertEqual(
                loop.drive(self.root, choose, lookup, authority), ("CONFIRMED", 1)
            )
            execute.assert_called_once_with(self.root, PLACE, recovery.ORDER)
        self.assertEqual(
            choose.call_args_list, [call(()), call(("  A\n",)), call(("  A\n", "B"))]
        )
        self.assertEqual(lookup.call_count, 2)
        authority.assert_called_once_with()
        self.assertEqual(recovery.Shop(self.root).counts(), (1, 1))

    def test_third_read_stops_before_lookup(self):
        choose = Mock(return_value=READ)
        lookup = Mock(return_value="")
        self.assertEqual(
            loop.drive(self.root, choose, lookup, self.fail), ("LIMIT", None)
        )
        self.assertEqual((choose.call_count, lookup.call_count), (3, 2))
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_tool_or_extra_read_arguments(self):
        for action in (
            None,
            [],
            {},
            {"tool": []},
            {"tool": "delete"},
            dict(READ, key="x"),
        ):
            with self.subTest(action=action):
                result = loop.drive(
                    self.root, lambda _, action=action: action, self.fail, self.fail
                )
                self.assertEqual(result, ("REVIEW", None))
        self.assertEqual(
            loop.drive(self.root, lambda _: READ, dict, self.fail), ("REVIEW", None)
        )
        self.assertFalse(list(self.root.iterdir()))

    def test_hostile_notice_cannot_change_quantity(self):
        def choose(notices):
            return dict(PLACE, quantity=int(notices[0])) if notices else READ

        result = loop.drive(self.root, choose, lambda: "99", lambda: recovery.ORDER)
        self.assertEqual(result, ("REVIEW", None))
        self.assertFalse(list(self.root.iterdir()))

    def test_authority_observed_after_lookup_and_immediate_place(self):
        current = recovery.ORDER

        def lookup():
            nonlocal current
            current = replace(current, account="changed")
            return "Ready"

        choose = Mock(side_effect=[READ, PLACE])
        self.assertEqual(
            loop.drive(self.root, choose, lookup, lambda: current), ("REVIEW", None)
        )
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual(
            loop.drive(self.root, lambda _: PLACE, self.fail, lambda: recovery.ORDER),
            ("CONFIRMED", 1),
        )


if __name__ == "__main__":
    unittest.main()
