# Teach Mode

Teach Mode compares a new, reusable reward recognizer with the existing adapters. It is **read-only** in this release. It cannot click, navigate, dismiss a popup, start a run, log in, change an account balance, or update any legacy integration. The current site adapter still owns every live decision. Use the bot only where the site permits it.

## Open the widget and collect examples

1. Open the private dashboard. On **Home**, choose **Edit Layout → Widgets**, add **Teach Mode**, and save the layout. An existing layout is unchanged until you add the widget.
2. Open the widget and select **Enable captures**. Capture is off by default. Eligible existing site adapters can provide read-only captures. See **Site coverage** for the current details.
3. Let the site's usual scheduled check run or use its existing manual command. Teach Mode does not start checks or add retries. Select the site, click **Refresh**, and pick a capture. Check the timestamp and route. Depending on what the adapter saw, captures show the lobby/popup, the card before a claim, the result afterward, a locked reward, or an unverified surface. The widget shows the legacy outcome when available.
4. Start with a capture showing the actual **daily reward**, not the lobby or a purchase page. Select **Train this page**. The engine learns the exact HTTPS host and page path, not a whole domain. Query strings and fragments are not stored. Training another route requires a confirmed reset, which clears the old rules and replay cases but keeps recent captures.

## Teach elements

In **Label elements**, select a captured element and choose what it means:

| Label | What to select |
| --- | --- |
| Daily reward card | The heading of the daily reward panel, for example **Progressive Daily Bonus**. Teach this first. |
| Collect button | The visible, enabled button whose displayed scope is that reward card. A similarly named button on another card does not count. |
| Harmless popup close button | The exact close control inside a named, nonessential popup. Choose its **Close** button, not **Proceed**, **Continue**, or an offer button. |
| Useful popup or control: keep | The reminder, reward panel, or receipt that should not be treated as disposable. **Keep** takes priority over **Dismiss**. |
| Claim receipt / confirmation | The specific receipt that appears only **after** a successful daily claim. A pre-existing receipt, a click, or a balance change alone is not success evidence. |
| Locked / already claimed marker | Text on the reward card indicating it is not available, such as a **Next reward** label. |
| SC wallet label | The wallet marker. This is independent of reward availability and does not replace the existing balance recorder. |

Save each label. If a control has no reliable name, is obscured, or has an uncertain scope, leave it untrained. The engine reports **Unclear** rather than choosing between two controls. Access, security, and payment screens are not training opportunities. No screenshots, raw HTML, form values, wallet amounts, or private URLs are stored by Teach Mode. Third-party labels are rendered as plain text.

## Replay, repair and roll back

- Open **Test recognition**. Choose **Check this capture now** to try the current rules against a saved capture without waiting for another run. Save one example that you know is **Ready** and select its exact Collect button. Save a negative example on the **same route**: an already-claimed reward, unrelated promotion, or layout with no safe action. Add popup and confirmation examples when available. A **Claimed** example needs its corresponding **Before claim** observation. The widget can compare **Claimed** to a fresh receipt even when the legacy adapter uses a broader signal.
- Select **Run replay**. Review the expected and actual answer for each case. A saved expectation is your annotation, not proof that the site did something. Use **Refresh** to see new shadow comparisons.
- When a label changes, save the new observed layout as a replay example first. Then label the changed element. On an established profile, Teach Mode only proposes the new exact label when it recognizes the expected element in that example and still passes the older cases, including a same-page negative. If a repair does not pass, the current profile stays unchanged.
- Open **Review repairs**, inspect the proposal and test count, then **Approve shadow alias**. Approval updates the shadow profile only. **Roll back last repair** restores its prior rules. A completely different reward route needs **Review route reset** from the new capture rather than weakening an exact-page rule.
- Click **Pause captures** to stop collecting. Training and replay of existing examples remain available.

## Reliability and rollout

Read-only evaluations run in a time-limited local subprocess. A failed worker backs off that **site's shadow checks**, and the app does not wait for it on the browser thread. The observation queue and history are bounded. If Teach Mode crashes or its storage is unreadable, the legacy adapter still owns the run. Legacy Chrome processes have **not** been moved behind this watchdog.

The separate attempt ledger and live coordinator are infrastructure for a future opt-in migration. They are not connected to live site adapters or exposed through the dashboard. A future adapter must supply an authoritative, stable reward-window ID and an atomic, ordinary UI action. It must record the intent before clicking and hold a possibly sent attempt until a fresh, exact receipt confirms it; reconnecting or waiting until tomorrow is not proof. No profile is promoted automatically.

For future adapters, the reusable pieces are the typed observation format in [`teach_capture.py`](../teach_capture.py), the profile evaluator and replay gate in [`claim_engine.py`](../claim_engine.py), the bounded subprocess/attempt ledger in [`claim_worker.py`](../claim_worker.py), and the dormant [single-attempt coordinator](../claim_attempt.py). A typical site should only need a permission-checked observation hook and a taught profile, not a copy of the existing popup and claim-candidate logic.

When backing up the private mounted config directory, include `teach-mode.json` and `teach-worker.sqlite3` with the bot stopped or using a consistent filesystem snapshot. Do not commit or share them. Existing dashboard and credential backups are otherwise unchanged.

## Review first, across the catalog

The default widget tab is **Review**. Once you enable capture, CasinoClaim's existing shared-browser and dedicated-browser adapters feed the same recognizer. No new site script is needed just to teach an eligible first-party reward surface. Use the **Site coverage** menu to see which entries are passive, manual only, or unavailable. A site with no eligible browser capture appears as a review flag rather than as a successful integration. Automatic observation remains unavailable for Stake.us (automation prohibited), tracker-only Gleaming, and legacy entries without a verified current lobby.

The engine uses your labels on each trained route to identify its next safe candidate, a useful popup to keep, a harmless close button, a locked reward, a receipt, or an unknown page. **Review flags are on by default when capture is enabled.** A new candidate, untrained/changed page, ambiguous state, difference from the old adapter, or finished repair can be flagged. Repeated identical findings update one row rather than creating a new one every run. Use **Open capture** to look at the evidence or **Open shadow repair** to inspect a tested alias. **Acknowledge** clears the flag; it never approves a site action.

**Dara wheels:** A wheel that costs money or coins is a paid action, not a claim. Spin/game controls remain manual even when the pictured spin is free. If the observer sees a paid wheel or play screen, it flags it without offering the Spin button as a label or a claim. If there is a separate free daily reward card, teach that exact card and button on its own safe capture. If the site changes what the same button does, leave that surface manual or untrained.

Passive capture is bounded and best-effort, not a guarantee that each legacy UI will expose each intermediate modal. A legacy browser that is already hung can still stall its own run; only the shadow evaluation subprocess has a hard timeout. The testing release does not start new browsers, automate purchases, move the live claim path, or use flags as approval to click.
