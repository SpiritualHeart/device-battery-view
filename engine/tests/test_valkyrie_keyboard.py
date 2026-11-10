"""Synthetic VALKYRIE VK75 receiver fixtures; no physical HID I/O."""
from contextlib import contextmanager
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import _hidstub  # noqa: F401
import battery_hid as H
from providers import valkyrie_keyboard as V

PROVIDER = V.ValkyrieKeyboardProvider


def entry(**changes):
    info = dict(vendor_id=0x374A, product_id=0xA250,
                product_string="VK 75 Wireless Receiver",
                usage_page=0xFFFF, usage=0x0002,
                feature_report_length=65, feature_report_sizes={"0": 65},
                path=b"vk75-receiver", physical_id="receiver-a")
    info.update(changes)
    return info


def status_reply(level=96, online=True, kind=1, report_id=0, size=65):
    body = [0] * max(63, size - 1)
    body[0] = 1
    body[1] = level
    body[3] = 0 if online else 1
    body[5] = 1
    body[6] = kind
    return [report_id] + body[:size - 1]


@contextmanager
def fixture(frames=(), inventory=None, short_send=False):
    bus = SimpleNamespace(frames=list(frames), opened=[], sent=[], reads=[],
                          closed=[], inventory=[entry()] if inventory is None else inventory)

    class Handle:
        def open_path(self, path):
            self.path = path
            bus.opened.append(path)

        def send_feature_report(self, frame):
            bus.sent.append(bytes(frame))
            return len(frame) - short_send

        def get_feature_report(self, report_id, length):
            bus.reads.append((report_id, length))
            return bytes(bus.frames.pop(0)) if bus.frames else b""

        def close(self):
            bus.closed.append(self.path)

    bus.device = Handle
    with patch.object(H, "hid", bus), patch.object(
            H.hidlist, "enumerate",
            side_effect=lambda vid: [d for d in bus.inventory if d["vendor_id"] == vid]):
        yield bus


class ValkyrieKeyboardTests(unittest.TestCase):
    def test_status_query_and_96_percent_reply(self):
        self.assertEqual(V.status_request()[:8], [0xF7, 0, 0, 0, 0, 0, 0, 0x08])
        self.assertEqual(len(V.status_request()), 64)
        with fixture([status_reply()]) as bus:
            status, = PROVIDER().poll()
        self.assertEqual(status.name, "VALKYRIE VK75")
        self.assertEqual((status.level, status.kind, status.source, status.verification_level),
                         (96, "keyboard", "valkyrie_keyboard", "C"))
        self.assertFalse(status.charging)
        self.assertFalse(status.charging_known)
        self.assertTrue(status.connection_known)
        expected = bytes([0] + V.status_request())
        self.assertEqual(bus.sent, [expected])
        self.assertEqual(bus.reads, [(0, 65)])
        self.assertEqual(bus.opened, bus.closed)

    def test_second_vendor_id_and_usage_one_are_accepted(self):
        for vid, usage in ((0x3151, 0x0001), (0x3151, 0x0002), (0x374A, 0x0001)):
            with self.subTest(vid=vid, usage=usage), fixture(
                    [status_reply(level=41)],
                    [entry(vendor_id=vid, usage=usage)]):
                status, = PROVIDER().poll()
            self.assertEqual(status.level, 41)

    def test_parse_status_rejects_offline_mouse_only_and_out_of_range(self):
        for level in (0, 101, 255):
            self.assertIsNone(V.parse_status(bytes(status_reply(level=level))))
        self.assertIsNone(V.parse_status(bytes(status_reply(online=False))))
        self.assertIsNone(V.parse_status(bytes(status_reply(kind=2))))
        self.assertIsNone(V.parse_status(bytes(status_reply(kind=0))))
        self.assertIsNone(V.parse_status(bytes(status_reply(report_id=1))))
        self.assertIsNone(V.parse_status(bytes(status_reply(size=64))))
        self.assertIsNone(V.parse_status(bytes(status_reply(size=66))))

    def test_exact_identity_and_descriptor_are_required_before_any_send(self):
        cases = [
            entry(product_string="VK 75 PRO Wireless Receiver"),
            entry(usage_page=0xFF00),
            entry(feature_report_length=64, feature_report_sizes={"0": 64}),
            entry(feature_report_sizes={"0": 65, "1": 65}),
            entry(feature_report_sizes=None),
            entry(vendor_id=0x3554),
        ]
        for info in cases:
            with self.subTest(info=info), fixture([status_reply()], [info]) as bus:
                self.assertEqual(PROVIDER().poll(), [])
            self.assertEqual(bus.sent, [])
            self.assertEqual(bus.opened, [])

    def test_ambiguous_or_foreign_collections_send_nothing(self):
        with fixture([status_reply()], [entry(), entry(usage=0x0001, path=b"other")]) as bus:
            self.assertEqual(PROVIDER().poll(), [])
        self.assertEqual(bus.sent, [])
        with fixture([status_reply()], [entry(physical_id="collection:unresolved")]) as bus:
            self.assertEqual(PROVIDER().poll(), [])
        self.assertEqual(bus.sent, [])

    def test_silence_and_short_writes_do_not_retry_or_report(self):
        with fixture() as bus:
            self.assertEqual(PROVIDER().poll(), [])
        self.assertEqual(len(bus.sent), 1)
        self.assertEqual(bus.reads, [(0, 65)])
        self.assertEqual(bus.opened, bus.closed)
        with fixture([status_reply()], short_send=1) as bus:
            self.assertEqual(PROVIDER().poll(), [])
        self.assertEqual(bus.reads, [])


if __name__ == "__main__":
    unittest.main()
