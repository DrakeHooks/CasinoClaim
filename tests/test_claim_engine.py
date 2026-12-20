import unittest

from claim_engine import evaluate, propose_alias, replay, validate_profile


URL = "https://cash.example/rewards"


def el(id_, role, label, scope="", *, visible=True, enabled=True, **flags):
    return {"id": id_, "role": role, "label": label, "scope": scope,
            "visible": visible, "enabled": enabled, **flags}


def sample(*row, url=URL, blocked=False):
    return {"url": url, "elements": list(row), "blocked": blocked}


REWARD = el("card", "region", "Daily Bonus")
COLLECT = el("collect", "button", "Collect", "Daily Bonus", scope_id="card")
LOCKED = el("lock", "status", "Come back tomorrow", "Daily Bonus")
RECEIPT = el("receipt", "status", "Daily bonus received", "Reward receipt")
WALLET = el("wallet", "status", "SC Balance", "Wallet")
CLOSE = el("close", "button", "Close", "Holiday event")


def profile():
    return {
        "url": URL,
        "rules": {
            "reward": [{"role": "region", "label": "Daily Bonus"}],
            "claim": [{"role": "button", "label": "Collect", "scope": "Daily Bonus"}],
            "success": [{"role": "status", "label": "Daily bonus received", "scope": "Reward receipt"}],
            "locked": [{"role": "status", "label": "Come back tomorrow", "scope": "Daily Bonus"}],
            "dismiss": [{"role": "button", "label": "Close", "scope": "Holiday event"}],
            "wallet": [{"role": "status", "label": "SC Balance", "scope": "Wallet"}],
        }
    }


class ClaimEngineTests(unittest.TestCase):
    def test_unique_claim_under_exact_reward_identity(self):
        known = sample(REWARD, COLLECT, el("promo", "button", "Collect", "Promotions"),
                       url=URL + "?theme=blue")
        result = evaluate(profile(), known)
        self.assertEqual(result["state"], "ready")
        self.assertEqual(result["claim_id"], "collect")
        self.assertEqual(evaluate(profile(), sample(REWARD, {
            **COLLECT, "scope_id": "different-parent"}))["state"], "unknown")

    def test_unicode_and_role_matching_are_normalized(self):
        observed = sample(REWARD, {**COLLECT, "label": "Ｃｏｌｌｅｃｔ  "})
        self.assertEqual(evaluate(profile(), observed)["state"], "ready")
        self.assertEqual(evaluate(profile(), sample(REWARD, {
            **COLLECT, "role": "menuitem"}))["state"], "unknown")

    def test_ambiguity_and_invisible_unsafe_elements(self):
        self.assertEqual(evaluate(profile(), sample(REWARD, COLLECT, {
            **COLLECT, "id": "second"}))["state"], "unknown")
        self.assertEqual(evaluate(profile(), sample(REWARD, {
            **REWARD, "id": "second"}, COLLECT))["state"], "unknown")
        for update in ({"visible": False}, {"enabled": False}, {"unsafe": True}):
            self.assertEqual(evaluate(profile(), sample(REWARD, {
                **COLLECT, **update}))["state"], "unknown")

    def test_site_and_block_evidence(self):
        for url in ("https://m.cash.example/rewards", "https://cash.example/store",
                    "https://cash.example/rewards/"):
            self.assertEqual(evaluate(profile(), sample(REWARD, COLLECT, url=url))["state"],
                             "wrong_page")
        self.assertEqual(evaluate(profile(), sample(REWARD, COLLECT, blocked=True,
                                                   url="data:text"))["state"], "blocked")
        self.assertEqual(evaluate(profile(), sample(REWARD, COLLECT,
                         el("v", "dialog", "Verify that you are human")))["state"], "blocked")

    def test_action_cannot_be_trained_for_sensitive_operation(self):
        for label in ("Buy SC", "Confirm checkout", "Pay-now", "Verify identity",
                      "Redeem reward", "Wager", "2FA", "Security check"):
            candidate = profile()
            candidate["rules"]["claim"][0]["label"] = label
            with self.assertRaises(ValueError, msg=label):
                validate_profile(candidate)
        candidate = profile()
        candidate["rules"]["dismiss"][0]["scope"] = "Confirm payment"
        with self.assertRaises(ValueError):
            validate_profile(candidate)

    def test_invalid_schema_and_routes_fail_closed(self):
        for url in ("http://cash.example/rewards", "https://user@cash.example/rewards",
                    "https://cash.example:8000/rewards", "https://cash.example/../rewards",
                    "https://cash.example/%2frewards", "https://cash.example//rewards",
                    "https://cash.example\\other.example/rewards",
                    "https://cash.example/rew ards"):
            with self.assertRaises(ValueError, msg=url):
                validate_profile({**profile(), "url": url})
        with self.assertRaises(ValueError):
            p = profile()
            p["rules"]["claim"][0]["script"] = "do not execute arbitrary source"
            validate_profile(p)
        for malformed in (None, [], {"elements": [COLLECT]},
                          sample(REWARD, COLLECT, COLLECT),
                          sample(REWARD, {**COLLECT, "visible": "true"})):
            self.assertEqual(evaluate(profile(), malformed)["state"], "unknown")

    def test_wallet_is_independent_and_conflicting_signals_are_unknown(self):
        result = evaluate(profile(), sample(REWARD, LOCKED, WALLET))
        self.assertEqual(result["state"], "unavailable")
        self.assertEqual(result["wallet_ids"], ["wallet"])
        self.assertEqual(evaluate(profile(), sample(REWARD, LOCKED, COLLECT))["state"],
                         "unknown")

    def test_no_inferred_success_from_click_wallet_or_stale_receipt(self):
        previous = sample(REWARD, COLLECT)
        self.assertEqual(evaluate(profile(), sample(REWARD, LOCKED, WALLET), previous)["state"],
                         "unavailable")
        self.assertEqual(evaluate(profile(), sample(REWARD, RECEIPT))["state"], "unknown")
        self.assertEqual(evaluate(profile(), sample(REWARD, RECEIPT),
                                  sample(REWARD, COLLECT, RECEIPT))["state"], "unknown")
        self.assertEqual(evaluate(profile(), sample(REWARD, RECEIPT), previous)["state"],
                         "claimed")
        self.assertEqual(evaluate(profile(), sample(REWARD, RECEIPT),
                                  sample(REWARD, COLLECT, url=URL + "/"))["state"], "unknown")

    def test_keep_and_dismiss_are_disambiguated(self):
        result = evaluate(profile(), sample(REWARD, COLLECT, CLOSE))
        self.assertEqual(result["state"], "needs_dismissal")
        self.assertEqual(result["dismiss_ids"], ["close"])
        p = profile()
        p["rules"]["keep"] = [{"role": "dialog", "label": "Holiday event"}]
        result = evaluate(p, sample(REWARD, COLLECT, CLOSE,
                                    el("dialog", "dialog", "Holiday event")))
        self.assertEqual(result["state"], "unknown")
        self.assertEqual(result["dismiss_ids"], [])
        self.assertEqual(evaluate(profile(), sample(REWARD, COLLECT, CLOSE, {
            **CLOSE, "id": "second"}))["state"], "unknown")

    def test_repair_compares_same_page_positive_and_negative_with_exact_target(self):
        p = profile()
        get_bonus = {**COLLECT, "label": "Get daily bonus"}
        source = sample(REWARD, get_bonus)
        annotation = {"kind": "claim", "observation": source, "element_id": "collect"}
        positive = {"observation": source,
                    "expected": {"state": "ready", "claim_id": "collect"}}
        negative = {"observation": sample(REWARD, {**get_bonus, "scope": "Checkout"}),
                    "expected": {"state": "unknown"}}
        regression = {"observation": sample(REWARD, COLLECT),
                      "expected": {"state": "ready", "claim_id": "collect"}}
        repaired = propose_alias(p, annotation, [positive, negative, regression])
        self.assertTrue(repaired["accepted"])
        self.assertEqual(len(repaired["profile"]["rules"]["claim"]), 2)
        self.assertEqual(len(p["rules"]["claim"]), 1)
        self.assertTrue(replay(repaired["profile"], [positive, negative, regression])["passed"])
        incorrect = {"observation": sample(REWARD, COLLECT, {**get_bonus, "id": "g"}),
                     "expected": {"state": "ready", "claim_id": "collect"}}
        self.assertFalse(propose_alias(p, annotation, [positive, negative, incorrect])["accepted"])
        with self.assertRaises(ValueError):
            propose_alias(p, annotation, [positive, regression])
        with self.assertRaises(ValueError):
            replay(p, [{"observation": source, "expected": {"state": "ready"}}])


if __name__ == "__main__":
    unittest.main()
