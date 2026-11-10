"""VALKYRIE VK75 2.4G receiver: ROYUAN status query, keyboard battery only.

Protocol facts independently implemented from sharkfin's public protocol notes
(GPL-3.0-or-later); no vendor or sharkfin code was copied. The receiver answers
its own F7 status packet: payload byte 1 is the keyboard percentage and byte 3
is zero while the keyboard is online. No cable battery command is known.
Only the exact product string, vendor collection and descriptor-proven 64-byte
Feature report ID 0 open a handle; nothing else is sent to a shared identity.
"""
from __future__ import annotations

import time

import battery_hid as H
from providers.base import DeviceStatus, Provider

# VKMS/Valkyrie brand IDs seen on this hardware family; the receiver PID is not
# assumed. The exact product string and descriptor shape are the real identity.
SUPPORTED_VIDS = (0x374A, 0x3151)
PRODUCT = "VK 75 Wireless Receiver"
COLLECTIONS = ((0xFFFF, 0x0001), (0xFFFF, 0x0002))
FEATURE_LENGTH = 65  # report-ID slot plus 64 payload bytes
REPORT_ID = 0
STATUS_OPCODE = 0xF7
SETTLE_SECONDS = 0.01


def status_request():
    packet = [0] * (FEATURE_LENGTH - 1)
    packet[0] = STATUS_OPCODE
    packet[7] = 0xFF - STATUS_OPCODE
    return packet


def parse_status(raw):
    """Accept one complete receiver status; no reading when the keyboard is off."""
    if (not isinstance(raw, (bytes, bytearray)) or len(raw) != FEATURE_LENGTH
            or raw[0] != REPORT_ID):
        return None
    status = bytes(raw[1:])
    if (len(status) < 9 or status[6] not in (1, 3)  # keyboard or keyboard+mouse
            or status[3] != 0                          # keyboard online
            or not 1 <= status[1] <= 100):
        return None
    # The status packet documents no charging bit; keep charging unknown.
    return status[1], False, ""


class ValkyrieKeyboardProvider(Provider):
    name = "valkyrie_keyboard"

    def __init__(self):
        self._diag = []

    def poll(self):
        self._diag = []
        if H.hid is None:
            return []
        result = []
        for vid in SUPPORTED_VIDS:
            try:
                inventory = H.hidlist.enumerate(vid)
            except OSError:
                self._diag.append("enumeration failed: nothing sent")
                continue
            groups = {}
            for info in inventory:
                physical = info.get("physical_id", "")
                if physical.startswith("collection:"):
                    self._diag.append("physical parent unresolved; uniqueness unknown: nothing sent")
                    continue
                groups.setdefault(physical, []).append(info)
            for physical, infos in groups.items():
                info = self._pick(infos)
                if info is None:
                    continue
                dev = H.hid.device()
                try:
                    dev.open_path(info["path"])
                    reading = self._query(dev)
                    if reading is not None:
                        level, charging, approx = reading
                        result.append(DeviceStatus(
                            f"{self.name}:{physical or repr(info['path'])}",
                            "VALKYRIE VK75", level, charging, True, self.name,
                            approx=approx, kind="keyboard", physical_id=physical,
                            connection_known=True, charging_known=False,
                            verification_level="C", level_unavailable=level is None))
                except (OSError, ValueError):
                    self._diag.append("battery I/O failed; connection unknown")
                finally:
                    try:
                        dev.close()
                    except OSError:
                        self._diag.append("HID handle close failed")
        return result

    def _pick(self, infos):
        candidates = [info for info in infos
                      if info.get("vendor_id") in SUPPORTED_VIDS
                      and info.get("product_string") == PRODUCT
                      and (info.get("usage_page"), info.get("usage")) in COLLECTIONS]
        if len(candidates) != 1 or not candidates[0].get("path"):
            self._diag.append("missing or ambiguous eligible collection: nothing sent")
            return None
        info = candidates[0]
        maximum = info.get("feature_report_length")
        sizes = info.get("feature_report_sizes")
        if (type(maximum) is not int or maximum != FEATURE_LENGTH
                or not isinstance(sizes, dict) or sizes != {str(REPORT_ID): FEATURE_LENGTH}):
            self._diag.append("feature report ID/length unproven: nothing sent")
            return None
        return info

    def _query(self, dev):
        request = bytes([REPORT_ID] + status_request())
        if dev.send_feature_report(request) != len(request):
            self._diag.append("short/failed status query write; no retry")
            return None
        time.sleep(SETTLE_SECONDS)
        try:
            raw = dev.get_feature_report(REPORT_ID, FEATURE_LENGTH)
        except (OSError, ValueError):
            self._diag.append("battery I/O failed; connection unknown")
            return None
        parsed = parse_status(raw)
        if parsed is None:
            self._diag.append("no valid receiver status; no new reading")
        return parsed

    def diagnostics(self):
        return list(self._diag)
