import asyncio
import tempfile
import unittest
from pathlib import Path

from database import Database


class XPTransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Database(str(Path(self.tmp.name) / "test.db"))
        asyncio.run(self.db.init())
        self.db.register(101, "giver", "Giver")
        self.db.register(202, "receiver", "Receiver")

    def tearDown(self):
        self.tmp.cleanup()

    def test_transfer_is_exactly_five_percent_and_lifetime_is_unchanged(self):
        self.assertTrue(self.db.adjust_xp(999, 101, 1000, "test seed"))
        giver_lifetime = self.db.profile(101)["lifetime_xp"]
        receiver_lifetime = self.db.profile(202)["lifetime_xp"]
        result = self.db.transfer_xp(101, 202)
        self.assertTrue(result["ok"])
        self.assertEqual(result["amount"], 50)
        self.assertEqual(self.db.profile(101)["current_xp"], 950)
        self.assertEqual(self.db.profile(202)["current_xp"], 50)
        self.assertEqual(self.db.profile(101)["lifetime_xp"], giver_lifetime)
        self.assertEqual(self.db.profile(202)["lifetime_xp"], receiver_lifetime)

    def test_transfer_cooldown_and_self_transfer(self):
        self.db.adjust_xp(999, 101, 1000, "test seed")
        self.assertTrue(self.db.transfer_xp(101, 202)["ok"])
        self.assertEqual(self.db.transfer_xp(101, 202)["error"], "cooldown")
        self.assertEqual(self.db.transfer_xp(101, 101)["error"], "self")

    def test_balance_below_twenty_is_rejected(self):
        self.db.adjust_xp(999, 101, 19, "test seed")
        self.assertEqual(self.db.transfer_xp(101, 202)["error"], "low_balance")


if __name__ == "__main__":
    unittest.main()
