"""In-memory dashboard events, never a mirror of stdout or casino messages."""

import datetime as dt
import threading
import uuid
from collections import deque


MAX_EVENTS = 160

# Only reviewed fixed messages may cross the dashboard boundary. In particular,
# do not format exceptions, URLs, Discord messages, cookies, or browser output.
EVENTS = {
    "dashboard_started": ("INFO", "Dashboard", "Private dashboard is accepting connections."),
    "gateway_connected": ("INFO", "Discord", "Bot connected to the Discord gateway."),
    "gateway_disconnected": ("WARNING", "Discord", "Bot disconnected from the Discord gateway."),
    "scheduler_started": ("INFO", "Scheduler", "Schedule started."),
    "scheduler_paused": ("INFO", "Scheduler", "Schedule paused."),
    "scheduler_resumed": ("INFO", "Scheduler", "Schedule resumed."),
    "scheduler_stopped": ("INFO", "Scheduler", "Schedule stopped."),
    "scheduled_start": ("INFO", "Scheduler", "Scheduled check started."),
    "scheduled_done": ("INFO", "Scheduler", "Scheduled check finished."),
    "scheduled_timeout": ("WARNING", "Scheduler", "Scheduled check exceeded its time limit."),
    "scheduled_error": ("ERROR", "Scheduler", "Scheduled check ended with an error. See the host log for details."),
    "cash_daily_clicked": ("INFO", "Cashoomo", "Tried the verified Daily Reward button; waiting for confirmation."),
    "sport_rewards_lobby": ("DEBUG", "Sportzino", "Lobby confirmed; looking for the Coin Store."),
    "sport_rewards_promo": ("DEBUG", "Sportzino", "Recognized a popup; looking for its close control."),
    "sport_rewards_overlay": ("DEBUG", "Sportzino", "An overlay still covers the rewards flow; no unsafe dismissal was attempted."),
    "sport_rewards_dismissed": ("INFO", "Sportzino", "Closed a recognized popup and resumed the rewards flow."),
    "sport_rewards_store": ("DEBUG", "Sportzino", "Coin Store confirmed; checking the Daily Bonus card."),
    "sport_rewards_blocked": ("WARNING", "Sportzino", "Rewards check stopped at a protected or unexpected page."),
    "sport_rewards_clicked": ("INFO", "Sportzino", "Clicked the verified Daily Bonus; waiting for confirmation."),
    "sport_rewards_claimed": ("INFO", "Sportzino", "Daily Bonus claim confirmed."),
    "sport_rewards_unavailable": ("INFO", "Sportzino", "Coin Store confirms the Daily Bonus is unavailable."),
    "fun_reward_receipt": ("INFO", "Funrize", "Confirmed the daily reward from a fresh receipt or today’s tile."),
    "fun_reward_transition": ("INFO", "Funrize", "Confirmed the daily reward card switched to a stable next unlock."),
    "fun_reward_control_missing": ("WARNING", "Funrize", "No reachable daily reward control or final confirmation was found."),
    "fun_reward_unconfirmed": ("WARNING", "Funrize", "Collect was attempted, but the daily reward could not be confirmed."),
    "claim_outcome_claimed": ("INFO", "Claims", "Daily bonus claimed."),
    "claim_outcome_unavailable": ("INFO", "Claims", "Daily bonus unavailable."),
    "claim_outcome_unverified": ("WARNING", "Claims", "Daily bonus outcome could not be verified."),
    "reward_expiry_recorded": ("DEBUG", "Dashboard", "Current reward expiry updated."),
    "countdown_recorded": ("DEBUG", "Dashboard", "Unlock countdown updated."),
    "wallet_passive": ("INFO", "Balance gatherer", "Saved the wallet from account data already on the page."),
    "wallet_passive_preloaded": ("INFO", "Balance gatherer", "Saved the wallet from the loaded coin switch without clicking it."),
    "wallet_tao_header": ("INFO", "Balance gatherer", "Saved Tao Fortune’s prize-entry balance without opening the menu."),
    "wallet_yay_header": ("INFO", "Balance gatherer", "Saved Yay Casino’s SC header balance without opening the wallet."),
    "wallet_lobby_header": ("INFO", "Balance gatherer", "Found the wallet header after returning to the lobby."),
    "wallet_session_missing": ("INFO", "Balance gatherer", "No signed-in wallet view could be confirmed."),
    "wallet_protected": ("DEBUG", "Balance gatherer", "Skipped wallet scan: the browser is on a protected or different site page."),
    "wallet_check": ("DEBUG", "Balance gatherer", "Wallet scan started."),
    "wallet_sportzino_header_missing": ("DEBUG", "Sportzino", "No stable SC reading before Coin Store; will check again after the run."),
    "wallet_sportzino_social_overlay": ("WARNING", "Sportzino", "Wallet scan stopped: the Facebook offer stayed open."),
    "wallet_sportzino_precheck": ("DEBUG", "Sportzino", "Checking the signed-in SC header before opening Coin Store."),
    "wallet_sportzino_before": ("INFO", "Sportzino", "Saved the signed-in SC balance before checking the Daily Bonus."),
    "wallet_sportzino_after": ("INFO", "Sportzino", "Saved the SC balance after checking the Daily Bonus."),
    "wallet_sportzino_unchanged": ("DEBUG", "Sportzino", "Verified the SC balance is unchanged after checking the Daily Bonus."),
    "wallet_reelzappy_before": ("INFO", "Reel Zappy", "Saved the signed-in SC balance before checking the Daily Bonus."),
    "wallet_reelzappy_after": ("INFO", "Reel Zappy", "Saved the SC balance after checking the Daily Bonus."),
    "wallet_reelzappy_unchanged": ("DEBUG", "Reel Zappy", "The SC balance was unchanged after checking the Daily Bonus."),
    "wallet_reelzappy_header_missing": ("DEBUG", "Reel Zappy", "No stable SC reading in the signed-in header."),
    "wallet_account": ("INFO", "Balance gatherer", "Saved account SC; no verified redeemable SC was found."),
    "wallet_redeemable": ("INFO", "Balance gatherer", "Saved redeemable SC; no verified account SC was found."),
    "wallet_both": ("INFO", "Balance gatherer", "Saved account and redeemable SC."),
    "wallet_funrize_header": ("INFO", "Balance gatherer", "Recorded the SC balance from Funrize’s Entries header."),
    "wallet_funrize_overlay": ("DEBUG", "Balance gatherer", "Funrize’s wallet header was obscured; no balance was changed."),
    "wallet_no_read": ("INFO", "Balance gatherer", "Skipped wallet update: no verified SC balance was found."),
    "wallet_conflicting": ("INFO", "Balance gatherer", "Skipped wallet update: readings disagreed or did not settle."),
    "wallet_promo_retry": ("DEBUG", "Balance gatherer", "Dismissed a recognized offer or rewards notice and rechecked the wallet."),
    "wallet_currency_retry": ("DEBUG", "Balance gatherer", "Checked the display-only sweepstakes currency view."),
    "wallet_disclosure_retry": ("DEBUG", "Balance gatherer", "Opened a read-only wallet balance panel."),
    "wallet_balance_page_retry": ("DEBUG", "Balance gatherer", "Checked the site's dedicated balance page."),
    "wallet_lobby_retry": ("DEBUG", "Balance gatherer", "Wallet hidden; retried in the signed-in lobby."),
    "wallet_post_claim_lobby": ("INFO", "Balance gatherer", "Claim finished; returned to the lobby for a fresh wallet scan."),
    "wallet_post_claim_lobby_timeout": ("DEBUG", "Balance gatherer", "The lobby did not become ready for a wallet scan."),
    "wallet_native_fc_missing": ("INFO", "Balance gatherer", "Skipped wallet update: no verified FC balance was found."),
    "wallet_native_fc": ("INFO", "Balance gatherer", "Saved the verified Fortune Wheelz wallet in dashboard balance totals."),
    "wallet_not_tracked": ("DEBUG", "Balance gatherer", "Skipped wallet update: site is not tracked on the dashboard."),
    "wallet_read_error": ("WARNING", "Balance gatherer", "Wallet check failed; no reading was saved."),
    "wallet_manual": ("INFO", "Dashboard", "Manual balance change saved."),
    "manual_start": ("INFO", "Discord", "Manual command started."),
    "manual_done": ("INFO", "Discord", "Manual command finished."),
    "manual_error": ("ERROR", "Discord", "Manual command ended with an error. See the host log for details."),
    "browser_recover": ("WARNING", "Browser", "Browser session became unhealthy; reconnecting."),
    "browser_restored": ("INFO", "Browser", "Browser session restored."),
    "browser_recover_error": ("ERROR", "Browser", "Browser session could not be restored; the next check can retry."),
    "restart_dashboard": ("WARNING", "Dashboard", "Bot restart requested from the dashboard."),
    "restart_discord": ("WARNING", "Discord", "Bot restart requested from Discord."),
    "fatal": ("CRITICAL", "Bot", "Bot process ended unexpectedly. See the host log for details."),
}


class LiveLog:
    """A process-local ring buffer; monotonically increasing IDs within a stream."""

    def __init__(self, catalog):
        self._labels = dict(catalog)
        self._stream = uuid.uuid4().hex
        self._entries = deque(maxlen=MAX_EVENTS)
        self._lock = threading.Lock()
        self._cursor = 0

    def record(self, event, site=None):
        if not isinstance(event, str) or event not in EVENTS:
            return
        level, source, message = EVENTS[event]
        if isinstance(site, str):
            source = self._labels.get(site, source)
        with self._lock:
            self._cursor += 1
            self._entries.append({
                "id": self._cursor,
                "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "level": level,
                "source": source,
                "message": message,
            })

    def snapshot(self, after=0, stream=None):
        with self._lock:
            if (stream is not None and stream != self._stream) or after > self._cursor:
                after = 0
            return {
                "entries": [entry.copy() for entry in self._entries if entry["id"] > after],
                "cursor": self._cursor,
                "stream": self._stream,
            }
