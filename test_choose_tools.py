import unittest

from choose_tools import adaptive, run


class ToolChoice(unittest.TestCase):
    def test_control_and_recovery(self):
        for fault, cap, expected, reads in (
            ("none", 3, "CHECK_RELEASE", 2),
            ("live", 3, "CHECK_RELEASE", 3),
            ("live", 2, "ABSTAIN", 2),
            ("both", 3, "ABSTAIN", 3),
            ("stale", 3, "ABSTAIN", 3),
            ("none", 1, "ABSTAIN", 1),
        ):
            with self.subTest(fault=fault, cap=cap):
                batch = dict(run(fault, cap))
                self.assertEqual(set(batch), {21, 22})
                self.assertEqual(set(batch[21].values()), {("BELOW", ("metrics",))})
                rows = batch[22]
                self.assertEqual(rows["rule"], ("ABSTAIN", ("metrics",)))
                normal = fault == "none" and cap >= 2
                self.assertEqual(
                    rows["workflow"][0], "CHECK_RELEASE" if normal else "ABSTAIN"
                )
                self.assertEqual(rows["workflow"][1], ("metrics", "deployment")[:cap])
                self.assertEqual(rows["chooser"], rows["patched"])
                self.assertEqual(
                    rows["chooser"],
                    (expected, ("metrics", "deployment", "archive")[:reads]),
                )

    def test_untrusted_choice_cannot_write_or_repeat(self):
        scope = ("labels", 22, 3)
        for action in ("deploy", "metrics", ["archive"]):
            seen = []

            def lookup(tool, assigned, seen=seen):
                self.assertEqual(assigned, scope)
                seen.append(tool)
                return (scope, 5, 100)

            result = adaptive(
                scope,
                lookup,
                3,
                lambda _, obs, action=action: action if obs else "metrics",
            )
            self.assertEqual(result, ("ABSTAIN", ("metrics",)))
            self.assertEqual(seen, ["metrics"])

    def test_fresh_no_change_and_wrong_window(self):
        scope = ("labels", 22, 3)
        for key, expected in ((scope, "CHECK_SERVICE"), (("labels", 21, 3), "ABSTAIN")):
            data = {
                "metrics": (scope, 5, 100),
                "deployment": None,
                "archive": (key, False),
            }
            self.assertEqual(
                adaptive(scope, lambda tool, _, data=data: data[tool], 3)[0], expected
            )
