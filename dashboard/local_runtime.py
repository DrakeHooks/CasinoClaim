"""Local scheduler transport: don't connect to Discord or retain raw messages."""

import asyncio
import datetime as dt
import logging
import time
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class RuntimeMode:
    discord_enabled: bool
    token: Optional[str]
    channel_id: Optional[int]


def runtime_mode(env):
    override = env.get("CASINOCLAIM_DASHBOARD_ONLY", "").strip().lower()
    token, channel = env.get("DISCORD_TOKEN"), env.get("DISCORD_CHANNEL")
    if override in {"1", "true", "yes", "on"}:
        discord = False
    elif override in {"0", "false", "no", "off"}:
        discord = True
    elif not override:
        # Preserve legacy configurations, including diagnostics for partial setups.
        discord = bool(token or channel)
    else:
        raise ValueError("CASINOCLAIM_DASHBOARD_ONLY must be 1 or 0 when set.")
    if not discord:
        if not env.get("DASHBOARD_PASSWORD"):
            raise ValueError("Set up the private dashboard first: run python3 ops/setup-dashboard.py or set DASHBOARD_PASSWORD.")
        return RuntimeMode(False, None, None)
    if not token:
        raise ValueError("Missing DISCORD_TOKEN in .env")
    if not channel:
        raise ValueError("Missing DISCORD_CHANNEL in .env")
    return RuntimeMode(True, token, int(channel))


async def capture_bot_output(dashboard, countdown_event, content, message_id, timestamp, *, countdowns=True):
    """Accept only trusted adapter output; persist normalized events, never captions."""
    outcome = dashboard.identify_claim_outcome(content)
    if outcome:
        try:
            await asyncio.to_thread(dashboard.record_claim_outcome, *outcome, message_id, timestamp)
        except (OSError, ValueError):
            logging.warning("[Dashboard] Unable to store a claim outcome.")
    if countdowns:
        timer = countdown_event(content)
        if timer:
            try:
                await asyncio.to_thread(dashboard.record_countdown, *timer)
            except (OSError, ValueError):
                logging.warning("[Dashboard] Unable to store a countdown.")


class LocalReportChannel:
    """Accept the existing adapter send interface, including captioned screenshots."""

    id = 0

    def __init__(self, dashboard, countdown_event):
        self._dashboard = dashboard
        self._countdown_event = countdown_event
        self._last_message_id = 0

    def get_channel(self, channel_id):
        # The standalone Fortune Wins adapter looks up its output channel by ID.
        return self if channel_id == self.id else None

    async def send(self, content=None, *, file=None, files=None, **kwargs):
        try:
            if isinstance(content, str):
                # Take the read-only Teach sample before entering persistence.
                # The scheduler or run_coroutine_threadsafe proxy carries the
                # current adapter context here; bot event callbacks do not.
                try:
                    from teach_hooks import remember_legacy_outcome
                    remember_legacy_outcome(content)
                except Exception:
                    # Optional Teach metadata must not change transport behavior.
                    pass
                # Reserve a separate numeric range above Discord's unsigned-64-bit IDs.
                self._last_message_id = max(20 * 10**18 + time.time_ns(),
                                            self._last_message_id + 1)
                await capture_bot_output(self._dashboard, self._countdown_event,
                                         content.strip(), self._last_message_id,
                                         dt.datetime.now(dt.timezone.utc))
        finally:
            for attachment in ([file] if file is not None else []) + list(files or ()):
                if callable(getattr(attachment, "close", None)):
                    attachment.close()
