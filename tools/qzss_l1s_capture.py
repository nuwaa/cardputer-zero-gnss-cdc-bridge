#!/usr/bin/env python3
"""Passively record AT6668 UART and extract timestamped $QZQSM sentences.

This program opens the UART receive-only and never writes to it.  It does not
touch GNSS power, persistent settings, firmware, or the SX1262.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import select
import signal
import sys
import termios
import time
from pathlib import Path


def nmea_checksum_ok(line: bytes) -> bool:
    line = line.strip()
    if not line.startswith(b"$") or b"*" not in line:
        return False
    body, supplied = line[1:].rsplit(b"*", 1)
    value = 0
    for byte in body:
        value ^= byte
    try:
        return len(supplied) >= 2 and value == int(supplied[:2], 16)
    except ValueError:
        return False


class NmeaScanner:
    def __init__(self, maximum: int = 4096):
        self.buffer = bytearray()
        self.maximum = maximum

    def feed(self, data: bytes) -> list[bytes]:
        self.buffer.extend(data)
        output = []
        while True:
            start = self.buffer.find(b"$")
            if start < 0:
                if len(self.buffer) > self.maximum:
                    del self.buffer[:-16]
                return output
            if start:
                del self.buffer[:start]
            end = self.buffer.find(b"\n")
            if end < 0:
                if len(self.buffer) > self.maximum:
                    del self.buffer[0]
                return output
            line = bytes(self.buffer[: end + 1]).rstrip(b"\r\n")
            del self.buffer[: end + 1]
            output.append(line)


class ReceiveOnlyPort:
    def __init__(self, path: str, baud: int):
        self.fd = os.open(path, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.original = termios.tcgetattr(self.fd)
        speed = getattr(termios, f"B{baud}", None)
        if speed is None:
            raise ValueError(f"この環境では {baud} baudを設定できません")
        attrs = termios.tcgetattr(self.fd)
        attrs[0] = attrs[1] = attrs[3] = 0
        attrs[2] |= termios.CLOCAL | termios.CREAD
        attrs[2] &= ~(termios.PARENB | termios.CSTOPB | termios.CSIZE)
        attrs[2] |= termios.CS8
        if hasattr(termios, "CRTSCTS"):
            attrs[2] &= ~termios.CRTSCTS
        attrs[4] = attrs[5] = speed
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)

    def read(self, timeout: float) -> bytes:
        ready, _, _ = select.select([self.fd], [], [], timeout)
        return os.read(self.fd, 65536) if ready else b""

    def close(self) -> None:
        termios.tcsetattr(self.fd, termios.TCSANOW, self.original)
        os.close(self.fd)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", help="例: /dev/ttyS0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--duration", type=float, default=0, help="秒。0はCtrl+Cまで継続")
    parser.add_argument("--sync-seconds", type=float, default=5.0)
    parser.add_argument("--status-seconds", type=float, default=60.0)
    args = parser.parse_args()

    if os.name == "nt":
        parser.error("この受信専用ロガーはCardputer Zero上のPOSIX TTY用です")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    metadata = {
        "tool": "qzss_l1s_capture.py",
        "started_utc": utc_now(),
        "device": args.device,
        "baud": args.baud,
        "mode": "receive-only; no UART writes",
    }
    (args.output_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    stop = False

    def request_stop(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    port = None
    raw = nmea_log = qzqsm_log = None
    started_mono = time.monotonic()
    last_sync = last_status = started_mono
    raw_bytes = nmea_count = checksum_ok_count = qzqsm_count = 0
    scanner = NmeaScanner()
    try:
        port = ReceiveOnlyPort(args.device, args.baud)
        raw = open(args.output_dir / "uart.raw", "xb", buffering=0)
        nmea_log = open(args.output_dir / "nmea.jsonl", "x", encoding="utf-8", buffering=1)
        qzqsm_log = open(args.output_dir / "qzqsm.jsonl", "x", encoding="utf-8", buffering=1)
        print(f"受信専用記録を開始: {args.device} @ {args.baud} 8N1 -> {args.output_dir}", flush=True)
        while not stop and (args.duration <= 0 or time.monotonic() - started_mono < args.duration):
            data = port.read(0.5)
            now_mono = time.monotonic()
            if data:
                raw.write(data)
                raw_bytes += len(data)
                for line in scanner.feed(data):
                    received_utc = utc_now()
                    checksum_ok = nmea_checksum_ok(line)
                    text = line.decode("ascii", "replace")
                    item = {
                        "received_utc": received_utc,
                        "elapsed_seconds": round(now_mono - started_mono, 6),
                        "checksum_ok": checksum_ok,
                        "sentence": text,
                    }
                    nmea_log.write(json.dumps(item, ensure_ascii=False) + "\n")
                    nmea_count += 1
                    checksum_ok_count += int(checksum_ok)
                    if text.startswith("$QZQSM"):
                        item["fields"] = text.split("*")[0].split(",")[1:]
                        qzqsm_log.write(json.dumps(item, ensure_ascii=False) + "\n")
                        qzqsm_count += 1
                        print(f"QZQSM受信 {received_utc}: {text}", flush=True)
            if now_mono - last_sync >= args.sync_seconds:
                for handle in (raw, nmea_log, qzqsm_log):
                    handle.flush()
                    os.fsync(handle.fileno())
                last_sync = now_mono
            if now_mono - last_status >= args.status_seconds:
                print(
                    f"経過 {now_mono-started_mono:.0f}s / {raw_bytes} bytes / "
                    f"NMEA {nmea_count} / QZQSM {qzqsm_count}",
                    flush=True,
                )
                last_status = now_mono
        return 0
    except (OSError, ValueError) as exc:
        print(f"エラー: {exc}", file=sys.stderr)
        return 2
    finally:
        ended = time.monotonic()
        for handle in (raw, nmea_log, qzqsm_log):
            if handle is not None:
                handle.flush()
                os.fsync(handle.fileno())
                handle.close()
        if port is not None:
            port.close()
        summary = {
            **metadata,
            "ended_utc": utc_now(),
            "elapsed_seconds": round(ended - started_mono, 3),
            "raw_bytes": raw_bytes,
            "nmea_sentences": nmea_count,
            "nmea_checksum_ok": checksum_ok_count,
            "qzqsm_sentences": qzqsm_count,
        }
        (args.output_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            f"記録終了: {raw_bytes} bytes / NMEA {nmea_count} / "
            f"checksum OK {checksum_ok_count} / QZQSM {qzqsm_count}",
            flush=True,
        )


if __name__ == "__main__":
    raise SystemExit(main())
