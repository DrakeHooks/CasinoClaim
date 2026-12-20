"""Offline switch and popup sequencing tests. Run python tests/reelzappy_wallet.py."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reelzappy_dom import REELZAPPY_DOM
from sportzino_wallet import REELZAPPY_WALLET_DOM, read_reelzappy_wallet


class WalletTests(unittest.TestCase):
    def scan(self, samples, allow=True):
        self.actions = []
        samples = iter(samples)
        def button(label):
            return Mock(click=lambda: self.actions.append(label))

        def execute(script, *args):
            if script == REELZAPPY_DOM and args == ("dismiss",):
                return button("close")
            if script != REELZAPPY_WALLET_DOM:
                self.actions.append("unexpected")
                return {}
            item = next(samples, "missing")
            if item == "overlay":
                return dict(state="fallback", overlay=True)
            if item == "gc":
                return dict(state="ready", active="gc", switchable=button("to sc"))
            if isinstance(item, str):
                return dict(state=item)
            return dict(state="ready", active="sc", amount=item, switchable=button("to gc"))

        return read_reelzappy_wallet(Mock(execute_script=execute),
                                    allow_display_switch=allow, pause=lambda _: None)

    def test_stacked_and_late_promotions(self):
        for before, during, after in [(2, 0, 1), (0, 2, 0), (1, 1, 2), (0, 0, 0)]:
            with self.subTest(before=before, during=during, after=after):
                sequence = ["overlay"] * before + ["gc"] + ["overlay"] * during
                sequence += [250000] * 3 + [50.71] * 5 + ["overlay"] * after + [50.71]
                self.assertEqual(self.scan(sequence), (50.71, "ready"))
                self.assertEqual(self.actions, ["close"] * before + ["to sc"] +
                                 ["close"] * (during + after) + ["to gc"])

    def test_passive_read_and_guards(self):
        self.assertEqual(self.scan([0, 0]), (0, "ready"))
        self.assertEqual(self.actions, [])
        self.assertEqual(self.scan(["overlay", "gc"], allow=False), (None, "fallback"))
        self.assertEqual(self.actions, [])
        for state in ("protected", "conflict"):
            self.assertEqual(self.scan([state]), (None, state))
            self.assertEqual(self.actions, [])

    def test_slow_or_failed_switch_is_never_repeated(self):
        self.assertEqual(self.scan(["gc"] * 30), (None, "fallback"))
        self.assertEqual(self.actions, ["to sc"])
        self.assertEqual(self.scan(["gc"] + [None] * 30), (None, "fallback"))
        self.assertEqual(self.actions, ["to sc", "to gc"])


if __name__ == "__main__":
    unittest.main()
