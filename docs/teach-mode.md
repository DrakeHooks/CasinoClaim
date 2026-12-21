# Teach & Learn

Teach Mode compares a new, reusable reward recognizer with the existing adapters. Reward training is **read-only** unless you separately enable an explicit one-use missed-Collect fallback on a supported adapter. Teach & Learn can also act on an expressly approved exact Close for a verified promotional overlay. It cannot navigate, start a run, log in, press Spin, spend anything, or update an adapter. The existing site adapter owns normal live claims. Use the bot only where the site permits it.

## Open the widget and collect examples

1. Open the private dashboard. On **Home**, choose **Edit Layout → Widgets**, add **Teach & Learn**, and save the layout. An existing layout is unchanged until you add the widget.
2. Start in **Review queue** and select **Enable captures**. Capture is off by default. **Settings** holds the capture switch, screenshots, adapter policy and **Site coverage**.
3. Let the site's usual scheduled check run or use its existing manual command. Teach Mode does not start checks or add retries. Open **Review evidence** on a flag, or use **Captures** to choose a site and run. Click **Refresh** for new captures. Check the timestamp and route. Depending on what the adapter saw, captures show the lobby/popup, the card before a claim, the result afterward, a locked reward, or an unverified surface. The widget shows the legacy outcome when available.
4. Start with a capture showing the actual **daily reward**, not the lobby or a purchase page. Open **Training tools → Train this capture**, then select **Train this page**. The engine learns the exact HTTPS host and page path, not a whole domain. Query strings and fragments are not stored. Training another route requires a confirmed reset, which clears the old rules and replay cases but keeps recent captures.

## See a capture, flag anything visible, and check what the bot learned

1. In **Teach & Learn → Settings**, enable **captures**. New setups include screenshots. If an existing setup shows screenshots are off, select **Enable screenshots** and confirm. Let the existing site check run. In **Review**, open a flagged capture, or use the capture dropdown for any recent sample, popup, or adapter finish. Past text-only captures do not gain screenshots.
2. Select a numbered marker or use **Element to flag**. The first ten visible targets are marked to reduce overlap. Use the dropdown to reveal other detected elements. Green markers show saved or recognized elements. Choose **Whole capture** to describe a page instead.
3. Select **Action or context** and choose **Save flag**. Context includes a timer, currency switch, opening rewards, waiting, ignoring a control, leaving it manual, checking later, and requesting review. These describe what you saw and how it should be handled. They do not run commands or schedule retries. An element flag matches one unique, safe element with the same page, role, label, panel and enabled state, even when unrelated controls move. Ambiguous elements remain notes. To teach a recognition rule, choose a recognition label and **Review training label**, confirm the page, then save the preselected label. Existing replay checks still apply.
4. To add detail, type a note and choose **Save flag**. Open **Label or pin (optional)** to add a category such as **Popup noise**, **Claim control** or **Wrong page**, or write your own. Add context such as “Santa’s Gift Trail is an upsell, not my daily reward.” Optionally place a pin on the screenshot. You can flag any part of a capture, even where the bot couldn't extract a clickable element. A text-only or protected capture can still have a note.
5. For a clearly named promo, open **Popup action**, choose **Find and close this popup next run**, and confirm it. The bot checks during its usual eligible run. It will wait for that same site, page and named popup, then close only if it can independently verify exactly one harmless Close button. If the popup appears without a verified Close, the search returns to Review without retrying a press. If the popup never appears, the request expires after seven days. Existing popup decisions take priority; recharge, checkout, gameplay, login and verification screens are never eligible.
6. Go to **Learn** for the saved flags. A mark stays with its original sample; the bot checks later runs for the same exact safe page and sanitized elements. Match counts are per run, and you can open the last available match. Changed or unclear screens may not match. Thin, paid or protected observations remain notes only. Screenshots, pins and free-form notes never become selectors, script, or approval to click. For a popup the bot has already verified, you can still set the existing exact-match Close once, Always close, or Keep decision. Claim training remains shadow-only unless you separately enable the one-use fallback below.

Every eligible observation attempts a screenshot when visual capture is on, including the adapter finish. Disabling screenshots persists across pauses. JPEGs are served only from the authenticated, same-origin dashboard; they aren't sent to Discord or included in the Teach API state. Visual capture is best-effort and avoids known sign-in, protected, checkout, active-play and visible iframe/input surfaces. Eligible lobby screenshots can still contain visible account details, balances or offers, so enable them only on a dashboard you control and avoid sharing the images. The bot keeps up to 48 images for at most 48 hours and also removes images when their captures leave recent history. Turning screenshots off removes the retained images; flags and notes stay. A paused capture stops new images but doesn't erase images already saved. Exclude the local screenshot directory from backups and never commit or share it.

## Teach elements

Open **Training tools** on a capture, or go to **Settings → Advanced training & popup decisions** for labels, replay, and repair tools.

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

Save each label. If a control has no reliable name, is obscured, or has an uncertain scope, leave it untrained. The engine reports **Unclear** rather than choosing between two controls. Access, security, and payment screens are not training opportunities. Structured observations do not store screenshots, raw HTML, form values, wallet amounts, or private URLs. Optional screenshots are governed by the separate setting below. Third-party labels are rendered as plain text.

## Replay, repair and roll back

- Open **Test recognition**. Choose **Check this capture now** to try the current rules against a saved capture without waiting for another run. Save one example that you know is **Ready** and select its exact Collect button. Save a negative example on the **same route**: an already-claimed reward, unrelated promotion, or layout with no safe action. Add popup and confirmation examples when available. A **Claimed** example needs its corresponding **Before claim** observation. The widget can compare **Claimed** to a fresh receipt even when the legacy adapter uses a broader signal.
- Select **Run replay**. Review the expected and actual answer for each case. A saved expectation is your annotation, not proof that the site did something. Use **Refresh** to see new shadow comparisons.
- When a label changes, save the new observed layout as a replay example first. Then label the changed element. On an established profile, Teach Mode only proposes the new exact label when it recognizes the expected element in that example and still passes the older cases, including a same-page negative. If a repair does not pass, the current profile stays unchanged.
- Open **Review repairs**, inspect the proposal and test count, then **Approve shadow alias**. Approval updates the shadow profile only. **Roll back last repair** restores its prior rules. A completely different reward route needs **Review route reset** from the new capture rather than weakening an exact-page rule.
- In **Settings**, click **Pause captures** to stop collecting and pause taught popup closes. Training and replay of existing examples remain available.

## Let a taught Collect button fill in once

**Settings → Adapter policy** sets the global master switch and each site's override. **Adapter only** runs the original adapter without Teach & Learn clicking Collect or Close, but keeps captures, rehearsal and review. The global switch vetoes every site's live Teach action. **Adapter + Teach** only makes separate approvals possible; it never grants one. New installs start Adapter only; older installs with saved live approvals keep their prior behavior. Disabling suspends unused approvals without deleting their history. A click already in flight may still settle.

Reel Zappy, Sportzino, Zula, American Luck, Funrize, Cashoomo, RealPrize and Lone Star have an opt-in backup for an exact taught **free daily** Collect control at the adapter's guarded checkpoint. Other adapters remain preview-only or unavailable depending on their catalog entry. **Site coverage** explains which ones are supported. Missing a control after any possible earlier claim is deliberately not a fallback path.

1. Teach the exact daily reward card and its Collect or Claim button. A scoped success receipt is optional for preview. Live verification uses the adapter’s own explicit daily success receipt, not generic congratulations or a balance increase. Use the card’s ready capture and a same-page non-ready capture to save **Ready** and negative replay examples. Run **Test recognition → Run replay**.
2. Under **Live Collect fallback**, choose **Enable missed Collect fallback** and confirm. This authorizes one use within seven days; it does not start a run.
3. The normal adapter gets first choice. The fallback only runs at the adapter’s verified no-click checkpoint, and only if the current signed-in page still has the exact unique safe Collect button in the taught card. It writes a durable reservation before pressing anything and needs a new explicit daily success receipt to report success.
4. **Used** means its single approval has been spent. **Held** means the press may have happened and no exact receipt could verify it. Check the site manually; an uncertain fallback is never automatically retried or rearmed. A changed profile needs replay and fresh approval. Pausing captures pauses the fallback. This does not override login, location, eligibility, payment, or game controls.

## Reliability and rollout

Read-only evaluations run in a time-limited local subprocess. A failed worker backs off that **site's shadow checks**, and the app does not wait for it on the browser thread. The observation queue and history are bounded. If Teach Mode crashes or its storage is unreadable, the legacy adapter still owns the run. Legacy Chrome processes have **not** been moved behind this watchdog.

The separate general-purpose live coordinator remains unused. The targeted fallback uses its own durable one-use authorization and attempt ledger. Future recurring or wider rollout requires each adapter to prove both no earlier dispatch and an authoritative reward window. Waiting until tomorrow is not proof. No profile is promoted automatically.

For future adapters, the reusable pieces are the typed observation format in [`teach_capture.py`](../teach_capture.py), the profile evaluator and replay gate in [`claim_engine.py`](../claim_engine.py), the bounded subprocess/attempt ledger in [`claim_worker.py`](../claim_worker.py), and the dormant [single-attempt coordinator](../claim_attempt.py). A typical site should only need a permission-checked observation hook and a taught profile, not a copy of the existing popup and claim-candidate logic.

When backing up the private mounted config directory, include `teach-mode.json`, `teach-worker.sqlite3` and `teach-live-claim.sqlite3` when present with the bot stopped or using a consistent filesystem snapshot. Do not commit or share them. Existing dashboard and credential backups are otherwise unchanged.

## Review first, across the catalog

The default widget tab is **Review**. Once you enable capture, CasinoClaim's existing shared-browser and dedicated-browser adapters feed the same recognizer. No new site script is needed just to teach an eligible first-party reward surface. Use the **Site coverage** menu to see which entries are passive, manual only, or unavailable. A site with no eligible browser capture appears as a review flag rather than as a successful integration. Automatic observation remains unavailable for Stake.us (automation prohibited), tracker-only Gleaming, and legacy entries without a verified current lobby.

The engine uses your labels on each trained route to identify its next safe candidate, a useful popup to keep, a harmless close button, a locked reward, a receipt, or an unknown page. **Review flags are on by default when capture is enabled.** A new candidate, untrained/changed page, ambiguous state, difference from the old adapter, or finished repair can be flagged. Repeated identical findings update one row rather than creating a new one every run. Use **Review evidence** to inspect a flag or **Review proposed repair** to inspect a tested alias. **Mark reviewed** (or **Acknowledge** on a flag with no capture) clears it; it never approves a site action.

**Dara wheels:** A wheel that costs money or coins is a paid action, not a claim. Spin/game controls remain manual even when the pictured spin is free. If the observer sees a paid wheel or play screen, it flags it without offering the Spin button as a label or a claim. If there is a separate free daily reward card, teach that exact card and button on its own safe capture. If the site changes what the same button does, leave that surface manual or untrained.

Passive capture is bounded and best-effort, not a guarantee that each legacy UI will expose each intermediate modal. A legacy browser that is already hung can still stall its own run; only the shadow evaluation subprocess has a hard timeout. The testing release does not start new browsers, automate purchases, move the live claim path, or use flags as approval to click.


## Turn a review flag into a popup decision

In **Review**, a flag with a named **verified popup Close** shows the exact site, page, popup title, and close button the observer found. Choose one of these judgments:

- **Close once on the next matching run** waits for a later normal run and consumes the instruction only after the original panel is confirmed gone.
- **Always close exact match** allows one Close per normal run, only when that same panel and close button are identified again.
- **Keep** says Teach Mode must not close that exact popup. **Leave for review** keeps it non-automatic and flags it again on a later matching run. **Acknowledge** is not a judgment or authorization.
- **Learn → Manage popup decisions** shows active instructions and the result of the latest attempt. Revoke rules you no longer want. An in-flight close cannot be recalled; a stale or uncertain close is held for a fresh review rather than retried.

For a priced **wheel advertisement**, approve its verified **Close** only. A Spin button, live game, actual checkout, permission/verification screen, or ambiguous overlay cannot be made actionable by judgment. If Teach Mode can't prove a safe Close, the flag remains informational. Close rules match the exact HTTPS page, panel name and close semantics and require fresh identity checks at dispatch. Captures must be enabled. No custom selectors, code, amounts, credentials or permission tokens are entered or shown in the dashboard.

This applies when an eligible adapter presents the popup at a known checkpoint; short-lived, unnamed or unsupported overlays may not be captured. It does not rewrite old adapter actions. The popup dispatcher itself has no path to Spin or Collect, and reward profiles still run in shadow mode unless explicitly enrolled in the one-use fallback.

### Teach how the adapter finished

Select an **Adapter finish** capture. This is the last observable page before wallet cleanup or the browser closes, so it can differ from what the adapter reported. Teach Mode records a recognized same-site final report separately when it can; it does not guess one from page copy. A conflicting or missing report stays unknown.

In **Label elements**, mark the finish as **Claimed**, **Unavailable**, **Unverified**, **Blocked**, or **Wrong page**, and, if visible, pick the exact evidence element. The adapter's report, your finish annotation, and the current engine prediction are separate. To train recognition, label the card and its exact **Collect** or **Claim** button on a ready capture, and label the exact receipt or locked marker on the finish capture. Save verified positive and negative replay cases. The engine only promotes an improved shadow rule after replay and your approval. Marking a finish alone never creates a rule, confirms a real claim, or authorizes a click.
