#!/usr/bin/env python3
"""AT6668 read-only diagnostics for Linux/POSIX UARTs and Windows COM ports.

Passive reception is the default and writes no bytes to the receiver.  Active
queries are limited to the read operations documented in the local CASIC R6
V6.3.2 specification.  They require an explicit safety flag because the target
firmware is V6.3.8.0 and no matching V6.3.8.0 interface specification is
available in this repository.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any

from gnss_verify import (
    CFG_CLASS,
    CFG_MSG_ID,
    MON_VER_CLASS,
    MON_VER_ID,
    MON_VER_QUERY,
    PosixPort,
    WindowsPort,
    build_casic,
    extract_casic_frames,
    nmea_checksum_ok,
)


SPEC_VERSION = "CASIC BDS/GNSS interface V6.3.2 (2025-06-24)"

SIGNALS = {
    0: "GPS L1C/A",
    1: "GPS L2C",
    2: "GPS L5",
    3: "SBAS L1",
    4: "SBAS L5",
    5: "GLONASS L1",
    6: "GLONASS L2",
    7: "Galileo E1",
    8: "Galileo E5A",
    9: "Galileo E5B",
    10: "BDS-2 B1I GEO",
    11: "BDS-2 B1I MEO/IGSO",
    12: "BDS-2 B3I GEO",
    13: "BDS-2 B3I MEO/IGSO",
    14: "BDS-3 B1C MEO/IGSO",
    15: "BDS-3 B2A MEO/IGSO",
    16: "BDS-3 B2B",
    17: "BDS-2 B2I GEO",
    18: "BDS-2 B2I MEO/IGSO",
    19: "QZSS L1C/A",
    20: "QZSS L2C",
    21: "QZSS L5",
    22: "QZSS L1S (GnssToolKit3 label: Q1S)",
    23: "IRNSS L5",
}

NMEA_MESSAGE_IDS = {
    0x00: "GGA",
    0x01: "GLL",
    0x02: "GSA",
    0x03: "GSV",
    0x04: "RMC",
    0x05: "VTG",
    0x06: "ZDA",
    0x07: "TXT-ANT",
    0x08: "DHV",
    0x09: "TXT-LPS",
    0x0B: "TXT-INS",
    0x0C: "UTC",
    0x0D: "GST",
    0x0E: "TXT-RFE",
}

CLASS_NAMES = {
    0x05: "ACK",
    0x06: "CFG",
    0x08: "MSG",
    0x0A: "MON",
    0x0B: "AID",
    0x11: "NAV2",
    0x12: "TIM2",
    0x13: "RXM2",
    0x14: "INS2",
    0x15: "RTCM",
    0x4E: "NMEA",
}

READ_QUERIES = {
    "mon-ver": MON_VER_QUERY,
    "supported-signals": b"$PCAS06,4*1F\r\n",
    "nav-band": build_casic(0x06, 0x0F),
    "nmea-config": build_casic(0x06, 0x12),
    "message-rates": build_casic(0x06, 0x01),
    "sat-mask": build_casic(0x06, 0x21),
}


def mask_details(mask: int) -> dict[str, Any]:
    bits = [bit for bit in range(32) if mask & (1 << bit)]
    return {
        "hex": f"0x{mask:08X}",
        "set_bits": bits,
        "signals": [SIGNALS.get(bit, f"reserved bit {bit}") for bit in bits],
        "qzss_l1s_bit22": bool(mask & (1 << 22)),
    }


def decode_frame(message_class: int, message_id: int, payload: bytes) -> dict[str, Any]:
    decoded: dict[str, Any] = {
        "class": message_class,
        "class_name": CLASS_NAMES.get(message_class, "unknown"),
        "id": message_id,
        "payload_hex": payload.hex(" "),
    }
    if (message_class, message_id) == (0x0A, 0x04) and len(payload) >= 64:
        decoded.update(
            type="MON-VER",
            software=payload[:32].split(b"\0", 1)[0].decode("ascii", "replace").strip(),
            hardware=payload[32:64].split(b"\0", 1)[0].decode("ascii", "replace").strip(),
        )
    elif (message_class, message_id) == (0x06, 0x0F) and len(payload) == 12:
        auto, reserved1, reserved2, fixed_mask, supported_mask = struct.unpack("<BBHII", payload)
        decoded.update(
            type="CFG-NAVBAND",
            signal_band_auto=auto,
            reserved1=reserved1,
            reserved2=reserved2,
            signal_mask_fix=mask_details(fixed_mask),
            supported_signal_mask=mask_details(supported_mask),
        )
    elif (message_class, message_id) == (0x06, 0x12) and len(payload) == 8:
        nmea_ver, latlon, height, gsa_plus, valid_open, reserved1, reserved2 = struct.unpack("<BBBBBBH", payload)
        decoded.update(
            type="CFG-NMEA",
            nmea_version=nmea_ver,
            nmea_version_name={0: "2.2", 1: "4.0/backward compatible 2.3", 2: "4.10", 3: "4.11"}.get(
                nmea_ver, "unknown"
            ),
            lat_lon_resolution=latlon,
            height_resolution=height,
            gsa_plus=gsa_plus,
            valid_output_flags=f"0x{valid_open:02X}",
            reserved1=reserved1,
            reserved2=reserved2,
        )
    elif (message_class, message_id) == (0x06, 0x01) and len(payload) == 4:
        target_class, target_id, rate = struct.unpack("<BBH", payload)
        name = None
        if target_class == 0x4E:
            name = NMEA_MESSAGE_IDS.get(target_id, f"unknown NMEA id 0x{target_id:02X}")
        decoded.update(
            type="CFG-MSG",
            target_class=target_class,
            target_class_name=CLASS_NAMES.get(target_class, "unknown"),
            target_id=target_id,
            target_name=name,
            rate=rate,
        )
    elif (message_class, message_id) == (0x06, 0x21) and len(payload) == 56:
        # The V6.3.2 PDF calls each field R8 while describing it as a bit mask.
        # Preserve the complete 64-bit values; do not guess at the tool's
        # undocumented "Signal"/"Use" split.
        names = ("GPS", "BDS", "GLONASS", "Galileo", "QZSS", "SBAS", "IRNSS")
        values = struct.unpack("<7Q", payload)
        decoded.update(
            type="CFG-SATMASK",
            masks={
                name: {
                    "hex": f"0x{value:016X}",
                    "set_bits": [bit for bit in range(64) if value & (1 << bit)],
                }
                for name, value in zip(names, values)
            },
            semantic_warning="V6.3.2文書のR8表記とGUIのSignal/Use分割が一致しないため生値のみ",
        )
    elif message_class == 0x05 and message_id in (0x00, 0x01) and len(payload) >= 2:
        decoded.update(
            type="ACK-ACK" if message_id == 0x01 else "ACK-NACK",
            acknowledged_class=payload[0],
            acknowledged_id=payload[1],
        )
    else:
        decoded["type"] = "unparsed"
    return decoded


def parse_nmea(data: bytes) -> list[dict[str, Any]]:
    output = []
    for raw in data.replace(b"\r", b"").split(b"\n"):
        start = raw.find(b"$")
        if start < 0:
            continue
        line = raw[start:]
        text = line.decode("ascii", "replace")
        entry: dict[str, Any] = {"sentence": text, "checksum_ok": nmea_checksum_ok(line)}
        match = re.search(r"(?:^|,)SM=([0-9A-Fa-f]{8})(?:,|\*)", text)
        if match:
            entry["signal_mask"] = mask_details(int(match.group(1), 16))
            entry["type"] = "TXT-SM"
        elif text.startswith("$QZQSM"):
            entry["type"] = "QZQSM"
        else:
            entry["type"] = text[1:6] if len(text) >= 6 else "NMEA"
        output.append(entry)
    return output


def collect(port, seconds: float) -> bytes:
    deadline = time.monotonic() + seconds
    output = bytearray()
    while time.monotonic() < deadline:
        output.extend(port.read(min(0.2, max(0.0, deadline - time.monotonic()))))
    return bytes(output)


@dataclass
class QueryResult:
    query: str
    transmitted_hex: str
    received_bytes: int
    nmea: list[dict[str, Any]]
    casbin: list[dict[str, Any]]


def analyze_bytes(data: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    nmea = parse_nmea(data)
    casbin = []
    for start, end, cls, mid, payload, checksum_ok in extract_casic_frames(data):
        item = decode_frame(cls, mid, payload)
        item.update(offset=start, length=end - start, checksum_ok=checksum_ok)
        casbin.append(item)
    return nmea, casbin


def print_human(report: dict[str, Any]) -> None:
    print(f"仕様根拠: {SPEC_VERSION}; 対象FW V6.3.8.0との完全互換性は未確認")
    passive = report["passive"]
    print(
        f"受動受信: {passive['received_bytes']} bytes / NMEA {len(passive['nmea'])}文 / "
        f"QZQSM {sum(1 for x in passive['nmea'] if x.get('type') == 'QZQSM')}文"
    )
    counts = Counter(item.get("type", "unknown") for item in passive["nmea"])
    if counts:
        print("  NMEA種別: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    for result in report["queries"]:
        print(f"照会 {result['query']}: TX {result['transmitted_hex']}")
        if not result["nmea"] and not result["casbin"]:
            print(f"  応答を識別できませんでした（受信 {result['received_bytes']} bytes）")
        for item in result["nmea"]:
            if item.get("type") in ("TXT-SM", "QZQSM"):
                print("  " + item["sentence"])
                if "signal_mask" in item:
                    mask = item["signal_mask"]
                    print(
                        f"    mask={mask['hex']} bits={mask['set_bits']} "
                        f"QZSS-L1S(bit22)={'ON' if mask['qzss_l1s_bit22'] else 'OFF'}"
                    )
        for item in result["casbin"]:
            print(f"  {item['type']} checksum={'OK' if item['checksum_ok'] else 'NG'}")
            if item["type"] == "MON-VER":
                print(f"    software={item['software']}")
                print(f"    hardware={item['hardware']}")
            elif item["type"] == "CFG-NAVBAND":
                print(f"    signalBandAuto={item['signal_band_auto']}")
                print(f"    sigidMaskFix={item['signal_mask_fix']['hex']}")
                print(f"    sigidMask={item['supported_signal_mask']['hex']}")
                print(
                    "    QZSS-L1S(bit22)="
                    + ("ON" if item["supported_signal_mask"]["qzss_l1s_bit22"] else "OFF")
                )
            elif item["type"] == "CFG-NMEA":
                print(f"    NMEA={item['nmea_version_name']} GSA+={item['gsa_plus']}")
            elif item["type"] == "CFG-MSG":
                print(
                    f"    target={item['target_class_name']}/0x{item['target_id']:02X} "
                    f"{item.get('target_name') or ''} rate={item['rate']}"
                )
            elif item["type"] == "CFG-SATMASK":
                print(f"    masks={item['masks']}")
                print(f"    注意: {item['semantic_warning']}")
            elif item["type"] in ("ACK-ACK", "ACK-NACK"):
                print(
                    f"    target={item.get('acknowledged_class', 0):02X}/"
                    f"{item.get('acknowledged_id', 0):02X}"
                )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", help="例: /dev/ttyS0 または COM16")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--passive-seconds", type=float, default=5.0)
    parser.add_argument("--response-seconds", type=float, default=2.0)
    parser.add_argument(
        "--query",
        action="append",
        choices=tuple(READ_QUERIES) + ("all",),
        default=[],
        help="V6.3.2文書で確認した読み出し照会。複数指定可",
    )
    parser.add_argument(
        "--send-documented-read-queries",
        action="store_true",
        help="照会送信を明示許可する。設定、保存、初期化、更新は実装していない",
    )
    parser.add_argument("--json", dest="json_path", help="結果JSONの保存先。'-' は標準出力")
    args = parser.parse_args()

    queries = list(READ_QUERIES) if "all" in args.query else list(dict.fromkeys(args.query))
    if queries and not args.send_documented_read_queries:
        parser.error("--queryには --send-documented-read-queries が必要です")

    port = None
    try:
        port = WindowsPort(args.device, args.baud) if os.name == "nt" else PosixPort(args.device, args.baud)
        passive_data = collect(port, args.passive_seconds)
        passive_nmea, passive_casbin = analyze_bytes(passive_data)
        report: dict[str, Any] = {
            "tool": "at6668_diag.py",
            "spec_basis": SPEC_VERSION,
            "compatibility_warning": "V6.3.8.0インターフェース仕様未入手のためV6.3.2との完全互換性は未確認",
            "device": args.device,
            "baud": args.baud,
            "passive": {
                "received_bytes": len(passive_data),
                "nmea": passive_nmea,
                "casbin": passive_casbin,
            },
            "queries": [],
        }
        for name in queries:
            frame = READ_QUERIES[name]
            port.write(frame)
            response = collect(port, args.response_seconds if name != "message-rates" else max(3.0, args.response_seconds))
            nmea, casbin = analyze_bytes(response)
            report["queries"].append(
                asdict(
                    QueryResult(
                        query=name,
                        transmitted_hex=frame.hex(" "),
                        received_bytes=len(response),
                        nmea=nmea,
                        casbin=casbin,
                    )
                )
            )
        print_human(report)
        if args.json_path:
            encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            if args.json_path == "-":
                print(encoded, end="")
            else:
                with open(args.json_path, "x", encoding="utf-8") as handle:
                    handle.write(encoded)
        return 0
    except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    finally:
        if port is not None:
            port.close()


if __name__ == "__main__":
    raise SystemExit(main())
