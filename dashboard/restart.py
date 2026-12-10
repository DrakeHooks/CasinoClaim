"""One guarded Discord/Dashboard restart path; delegates to the existing supervisor."""

import asyncio
import threading


class BotRestart:
    def __init__(self, *, busy, close, exit_process, record):
        self._busy = busy
        self._close = close
        self._exit = exit_process
        self._record = record
        self.pending = False

    def reserve(self, source):
        """Reserve on the Discord event loop; return a post-response callback."""
        if self.pending:
            raise ValueError("A bot restart is already queued.")
        # Preserve !restart as an emergency stop for a genuinely stuck worker.
        if source == "dashboard" and self._busy():
            raise ValueError("A browser job is still running. Wait for it to finish before restarting.")
        loop = asyncio.get_running_loop()
        self.pending = True
        self._record("restart_dashboard" if source == "dashboard" else "restart_discord")
        submitted = False
        commit_lock = threading.Lock()

        def complete():
            nonlocal submitted
            with commit_lock:
                if not submitted:
                    submitted = True
                    loop.call_soon_threadsafe(lambda: asyncio.create_task(self._restart()))

        return complete

    async def _restart(self):
        try:
            # Let the HTTP acknowledgment make its way through the local proxy.
            await asyncio.sleep(0.25)
            await asyncio.wait_for(self._close(), timeout=8)
        except Exception:
            # A failed Discord shutdown must not leave the accepted action
            # pending forever. Docker will finish process cleanup.
            pass
        finally:
            # Under Docker's restart policy, this restarts just the bot service.
            # Do not use exec in place here: container restart also closes Chrome.
            self._exit(0)
