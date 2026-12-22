"""Local dashboard report transport preserves adapter Teach context."""
import asyncio
from contextvars import ContextVar
import unittest
from unittest.mock import Mock, patch

from dashboard.local_runtime import LocalReportChannel


class TeachLocalOutcomeTest(unittest.IsolatedAsyncioTestCase):
    async def test_report_hook_runs_once_with_the_original_adapter_context(self):
        current = ContextVar("test_adapter_context", default="unscoped")
        seen = []
        observer = Mock(side_effect=lambda text: seen.append((text, current.get())))
        dashboard = Mock()
        dashboard.identify_claim_outcome.return_value = ("reelzappy", "claimed")
        countdown = Mock(return_value=None)
        channel = LocalReportChannel(dashboard, countdown)
        attachment = Mock()
        main_loop = asyncio.get_running_loop()

        def run_worker():
            current.set("same-adapter-run")
            future = asyncio.run_coroutine_threadsafe(
                channel.send("  Reel Zappy daily bonus claimed.  ", file=attachment), main_loop,
            )
            return future.result(timeout=4)

        with patch("teach_hooks.remember_legacy_outcome", observer, create=True):
            await asyncio.to_thread(run_worker)
        observer.assert_called_once_with("  Reel Zappy daily bonus claimed.  ")
        self.assertEqual(seen, [("  Reel Zappy daily bonus claimed.  ", "same-adapter-run")])
        dashboard.identify_claim_outcome.assert_called_once_with("Reel Zappy daily bonus claimed.")
        dashboard.record_claim_outcome.assert_called_once()
        self.assertEqual(dashboard.record_claim_outcome.call_args.args[:2], ("reelzappy", "claimed"))
        attachment.close.assert_called_once_with()

    async def test_observer_failure_never_changes_original_reporting(self):
        dashboard = Mock()
        dashboard.identify_claim_outcome.return_value = None
        countdown = Mock(return_value=None)
        channel = LocalReportChannel(dashboard, countdown)
        attachment = Mock()
        observer = Mock(side_effect=RuntimeError("test"))
        with patch("teach_hooks.remember_legacy_outcome", observer, create=True):
            await channel.send("normal legacy text", file=attachment)
            await channel.send(file=attachment)
        observer.assert_called_once_with("normal legacy text")
        dashboard.identify_claim_outcome.assert_called_once_with("normal legacy text")
        countdown.assert_called_once_with("normal legacy text")
        self.assertEqual(attachment.close.call_count, 2)


if __name__ == "__main__":
    unittest.main()
