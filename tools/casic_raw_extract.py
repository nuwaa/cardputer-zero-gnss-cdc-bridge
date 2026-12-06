#!/usr/bin/env python3
"""Extract and inspect CASIC frames from an existing UART capture.

This tool is deliberately offline-only: it accepts a regular file and has no
serial-port or device-control code.  It therefore cannot change a receiver.

The stream framing/checksum implementation is adapted from casictool's
``casic.py`` at commit 1377c6492b8d1a24a483ae52ae965713df09a834.
Copyright (c) 2026 James Clark, used under the MIT License.  See
``LICENSES/casictool-MIT.txt``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import BinaryIO, Iterable, TextIO


SYNC = b"\xBA\xCE"
MAX_PAYLOAD = 2048
RXM2_CLASS = 0x13
RXM2_SFRBX_ID = 0x06
QZSS_GNSSID = 4
QZSS_L1S_SIGNAL_ID = 22


def casic_checksum(message_class: int, message_id: int, payload: bytes) -> int:
    """Return the CASIC 32-bit additive checksum for a strict CASBIN payload."""
    if len(payload) % 4:
        raise ValueError("CASBIN payload length must be a multiple of four")
    value = (message_id << 24) + (message_class << 16) + len(payload)
    for offset in range(0, len(payload), 4):
        value = (value + struct.unpack_from("<I", payload, offset)[0]) & 0xFFFFFFFF
    return value


@dataclass(frozen=True)
class CasicFrame:
    offset: int
    message_class: int
    message_id: int
    payload: bytes
    raw: bytes


@dataclass(frozen=True)
class SfrbxMessage:
    offset: int
    gnssid: int
    svid: int
    sigid: int
    freqid: int
    num_words: int
    channel: int
    reserved: int
    subframe_id: int
    words: tuple[int, ...]
    is_qzss_l1s: bool


def parse_rxm2_sfrbx(frame: CasicFrame) -> SfrbxMessage | None:
    """Decode the documented RXM2-SFRBX envelope, without interpreting nav bits."""
    if (frame.message_class, frame.message_id) != (RXM2_CLASS, RXM2_SFRBX_ID):
        return None
    payload = frame.payload
    if len(payload) < 8:
        return None
    gnssid, svid, sigid, freqid, num_words, channel, reserved, subframe_id = payload[:8]
    if len(payload) != 8 + 4 * num_words:
        return None
    words = struct.unpack_from(f"<{num_words}I", payload, 8) if num_words else ()
    return SfrbxMessage(
        offset=frame.offset,
        gnssid=gnssid,
        svid=svid,
        sigid=sigid,
        freqid=freqid,
        num_words=num_words,
        channel=channel,
        reserved=reserved,
        subframe_id=subframe_id,
        words=tuple(words),
        is_qzss_l1s=(gnssid == QZSS_GNSSID and sigid == QZSS_L1S_SIGNAL_ID),
    )


class CasicStreamScanner:
    """Incrementally find checksum-valid CASIC frames in a mixed byte stream."""

    def __init__(self, max_payload: int = MAX_PAYLOAD) -> None:
        self.max_payload = max_payload
        self._buffer = bytearray()
        self._base_offset = 0
        self.total_input_bytes = 0
        self.discarded_bytes = 0
        self.invalid_headers = 0
        self.invalid_checksums = 0

    def _discard(self, count: int, *, noise: bool) -> None:
        if count <= 0:
            return
        del self._buffer[:count]
        self._base_offset += count
        if noise:
            self.discarded_bytes += count

    def feed(self, data: bytes, *, final: bool = False) -> list[CasicFrame]:
        self._buffer.extend(data)
        self.total_input_bytes += len(data)
        frames: list[CasicFrame] = []

        while True:
            start = self._buffer.find(SYNC)
            if start < 0:
                keep = 0 if final else (1 if self._buffer.endswith(SYNC[:1]) else 0)
                self._discard(len(self._buffer) - keep, noise=True)
                break
            if start:
                self._discard(start, noise=True)
            if len(self._buffer) < 6:
                if final:
                    self._discard(len(self._buffer), noise=True)
                break

            length, message_class, message_id = struct.unpack_from("<HBB", self._buffer, 2)
            if length > self.max_payload or length % 4:
                self.invalid_headers += 1
                self._discard(1, noise=True)
                continue

            frame_length = 10 + length
            if len(self._buffer) < frame_length:
                if final:
                    self._discard(len(self._buffer), noise=True)
                break

            raw = bytes(self._buffer[:frame_length])
            payload = raw[6 : 6 + length]
            received = struct.unpack_from("<I", raw, 6 + length)[0]
            if received != casic_checksum(message_class, message_id, payload):
                self.invalid_checksums += 1
                self._discard(1, noise=True)
                continue

            frames.append(
                CasicFrame(
                    offset=self._base_offset,
                    message_class=message_class,
                    message_id=message_id,
                    payload=payload,
                    raw=raw,
                )
            )
            self._discard(frame_length, noise=False)

        return frames


def _frame_record(frame: CasicFrame) -> dict[str, object]:
    record: dict[str, object] = {
        "offset": frame.offset,
        "class": frame.message_class,
        "class_hex": f"0x{frame.message_class:02X}",
        "id": frame.message_id,
        "id_hex": f"0x{frame.message_id:02X}",
        "payload_length": len(frame.payload),
    }
    sfrbx = parse_rxm2_sfrbx(frame)
    if sfrbx is not None:
        decoded = asdict(sfrbx)
        decoded["words"] = [f"{word:08X}" for word in sfrbx.words]
        record["rxm2_sfrbx"] = decoded
    return record


def _open_new(path: Path, mode: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    if "b" in mode:
        return path.open(mode)
    return path.open(mode, encoding="utf-8", newline="\n")


def scan_capture(
    input_path: Path,
    *,
    frames_bin: BinaryIO | None = None,
    frames_jsonl: TextIO | None = None,
    sfrbx_jsonl: TextIO | None = None,
    chunk_size: int = 65536,
) -> dict[str, object]:
    scanner = CasicStreamScanner()
    digest = hashlib.sha256()
    message_counts: Counter[str] = Counter()
    valid_frames = 0
    valid_frame_bytes = 0
    malformed_sfrbx = 0
    sfrbx_count = 0
    qzss_l1s_count = 0
    qzqsm_count = 0
    qzqsm_tail = b""
    qzqsm_marker = b"$QZQSM"

    def consume(frames: Iterable[CasicFrame]) -> None:
        nonlocal valid_frames, valid_frame_bytes, malformed_sfrbx, sfrbx_count, qzss_l1s_count
        for frame in frames:
            valid_frames += 1
            valid_frame_bytes += len(frame.raw)
            key = f"{frame.message_class:02X}/{frame.message_id:02X}"
            message_counts[key] += 1
            if frames_bin is not None:
                frames_bin.write(frame.raw)
            record = _frame_record(frame)
            if frames_jsonl is not None:
                frames_jsonl.write(json.dumps(record, ensure_ascii=False) + "\n")
            if (frame.message_class, frame.message_id) == (RXM2_CLASS, RXM2_SFRBX_ID):
                sfrbx = parse_rxm2_sfrbx(frame)
                if sfrbx is None:
                    malformed_sfrbx += 1
                    continue
                sfrbx_count += 1
                qzss_l1s_count += int(sfrbx.is_qzss_l1s)
                if sfrbx_jsonl is not None:
                    sfrbx_jsonl.write(json.dumps(record["rxm2_sfrbx"], ensure_ascii=False) + "\n")

    with input_path.open("rb") as source:
        while True:
            chunk = source.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
            combined = qzqsm_tail + chunk
            qzqsm_count += combined.count(qzqsm_marker)
            qzqsm_tail = combined[-(len(qzqsm_marker) - 1) :]
            consume(scanner.feed(chunk))
    consume(scanner.feed(b"", final=True))

    return {
        "input": str(input_path.resolve()),
        "size_bytes": scanner.total_input_bytes,
        "sha256": digest.hexdigest(),
        "valid_casic_frames": valid_frames,
        "valid_casic_frame_bytes": valid_frame_bytes,
        "casic_message_counts": dict(sorted(message_counts.items())),
        "invalid_casic_headers": scanner.invalid_headers,
        "invalid_casic_checksums": scanner.invalid_checksums,
        "non_casic_or_unparsed_bytes": scanner.discarded_bytes,
        "rxm2_sfrbx_frames": sfrbx_count,
        "malformed_rxm2_sfrbx_frames": malformed_sfrbx,
        "qzss_l1s_sfrbx_frames": qzss_l1s_count,
        "qzqsm_markers": qzqsm_count,
        "interpretation_limit": (
            "RXM2-SFRBX words are preserved exactly; L1S bit ordering and DC Report decoding are not inferred."
        ),
    }


def _different_from_input(input_path: Path, outputs: Iterable[Path | None]) -> None:
    source = input_path.resolve()
    for output in outputs:
        if output is not None and output.resolve() == source:
            raise ValueError("入力ファイルと出力ファイルを同じパスにはできません")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="既存uart.rawからCASICフレームを読み取り専用・オフラインで抽出します。"
    )
    parser.add_argument("input", type=Path, help="既存のUARTキャプチャファイル")
    parser.add_argument("--frames-bin", type=Path, help="有効なCASICフレームを連結した新規バイナリ出力")
    parser.add_argument("--frames-jsonl", type=Path, help="全CASICフレームの新規JSON Lines出力")
    parser.add_argument("--sfrbx-jsonl", type=Path, help="RXM2-SFRBXだけの新規JSON Lines出力")
    parser.add_argument("--summary-json", type=Path, help="集計結果の新規JSON出力（省略時は標準出力）")
    args = parser.parse_args(argv)

    if not args.input.is_file():
        parser.error(f"入力ファイルがありません: {args.input}")
    try:
        _different_from_input(
            args.input,
            (args.frames_bin, args.frames_jsonl, args.sfrbx_jsonl, args.summary_json),
        )
    except ValueError as exc:
        parser.error(str(exc))

    for output in (args.frames_bin, args.frames_jsonl, args.sfrbx_jsonl, args.summary_json):
        if output is not None and output.exists():
            parser.error(f"出力先が既に存在します（上書きしません）: {output}")

    handles = []
    try:
        frames_bin = _open_new(args.frames_bin, "xb") if args.frames_bin else None
        frames_jsonl = _open_new(args.frames_jsonl, "x") if args.frames_jsonl else None
        sfrbx_jsonl = _open_new(args.sfrbx_jsonl, "x") if args.sfrbx_jsonl else None
        handles.extend(handle for handle in (frames_bin, frames_jsonl, sfrbx_jsonl) if handle is not None)
        summary = scan_capture(
            args.input,
            frames_bin=frames_bin,
            frames_jsonl=frames_jsonl,
            sfrbx_jsonl=sfrbx_jsonl,
        )
        rendered = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
        if args.summary_json:
            with _open_new(args.summary_json, "x") as output:
                output.write(rendered)
        else:
            sys.stdout.write(rendered)
    except FileExistsError as exc:
        parser.error(f"出力先が既に存在します（上書きしません）: {exc.filename}")
    finally:
        for handle in handles:
            handle.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
