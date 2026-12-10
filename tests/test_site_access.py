import unittest

from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, classify_site_access


class SiteAccessTextTests(unittest.TestCase):
    def test_lonestar_denial(self):
        self.assertEqual(
            classify_site_access(
                "Attention Required! | Cloudflare",
                "Sorry, you have been blocked. You are unable to access LoneStarCasino.com.",
            ),
            ACCESS_DENIED,
        )

    def test_funrize_human_check(self):
        self.assertEqual(
            classify_site_access(
                "Funrize.com", "Funrize.com performing security verification. Please verify you are human."
            ),
            HUMAN_VERIFICATION,
        )

    def test_denial_wins_over_challenge(self):
        self.assertEqual(
            classify_site_access("Access denied", "Sorry, you have been blocked.", True),
            ACCESS_DENIED,
        )

    def test_normal_account_verification_is_not_a_site_challenge(self):
        self.assertIsNone(classify_site_access("Funrize", "Verify your email to secure your account."))

    def test_a_generic_title_does_not_prove_a_challenge(self):
        self.assertIsNone(classify_site_access("Just a moment", "Loading rewards."))
