"""VALKYRIE registration, catalog and engine snapshot integration."""
from pathlib import Path
import sys
import unittest

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))
from test_valkyrie_keyboard import PROVIDER, entry, fixture, status_reply
from catalog import verification_for
from device_pack import BRAND_PROVIDERS
from known_ids import build_index
import server


class ValkyrieKeyboardBridgeTests(unittest.TestCase):
    def test_registration_catalog_and_known_id_index(self):
        self.assertIn(("valkyrie_keyboard", "ValkyrieKeyboardProvider"), server.PROVIDERS)
        self.assertEqual(server.PROVIDER_VIDS["valkyrie_keyboard"], (0x374A, 0x3151))
        self.assertIn("valkyrie_keyboard", BRAND_PROVIDERS)
        self.assertIn("valkyrie_keyboard", server.NO_CHARGING_EVIDENCE)
        self.assertEqual(verification_for("valkyrie_keyboard")[0], "C")
        index = build_index()
        self.assertNotIn("valkyrie_keyboard", index["unparsed"])
        self.assertIn(0x374A, index["vendors"]["valkyrie_keyboard"])
        self.assertIn(0x3151, index["vendors"]["valkyrie_keyboard"])

    def test_engine_snapshot_shows_keyboard_card(self):
        engine = server.BatteryEngine([PROVIDER()], include_native=True)
        self.addCleanup(engine.close)
        with fixture([status_reply(level=77)]):
            snapshot = engine.poll()
        card, = snapshot["devices"]
        self.assertEqual((card["percent"], card["kind"], card["verificationLevel"]),
                         (77, "keyboard", "C"))
        self.assertEqual(card["name"], "VALKYRIE VK75")
        self.assertIsNone(card["charging"])
        self.assertTrue(card["fresh"])
        self.assertEqual(snapshot["errors"], [])

    def test_offline_or_silent_receiver_creates_no_card_or_error(self):
        engine = server.BatteryEngine([PROVIDER()], include_native=True)
        self.addCleanup(engine.close)
        for frames in ([status_reply(online=False)], [], [status_reply(level=0)]):
            with self.subTest(frames=frames), fixture(frames):
                snapshot = engine.poll()
            self.assertEqual(snapshot["devices"], [])
            self.assertEqual(snapshot["errors"], [])


if __name__ == "__main__":
    unittest.main()
