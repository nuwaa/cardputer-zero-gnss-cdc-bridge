import importlib.util
import io
import json
import pathlib
import struct
import sys
import tempfile
import unittest


MODULE_PATH = pathlib.Path(__file__).parents[1] / "tools" / "casic_raw_extract.py"
SPEC = importlib.util.spec_from_file_location("casic_raw_extract", MODULE_PATH)
EXTRACT = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules[SPEC.name] = EXTRACT
SPEC.loader.exec_module(EXTRACT)


def build_frame(message_class, message_id, payload=b""):
    checksum = EXTRACT.casic_checksum(message_class, message_id, payload)
    return b"\xBA\xCE" + struct.pack("<HBB", len(payload), message_class, message_id) + payload + struct.pack(
        "<I", checksum
    )


class CasicRawExtractTests(unittest.TestCase):
    def test_incremental_mixed_stream_and_offsets(self):
        first = build_frame(0x0A, 0x04, bytes(64))
        second = build_frame(0x06, 0x0F, bytes(12))
        raw = b"$GNGGA,noise\r\n" + first + b"junk" + second
        scanner = EXTRACT.CasicStreamScanner()
        frames = []
        for cut in (raw[:3], raw[3:19], raw[19:70], raw[70:]):
            frames.extend(scanner.feed(cut))
        frames.extend(scanner.feed(b"", final=True))
        self.assertEqual([(f.message_class, f.message_id) for f in frames], [(0x0A, 0x04), (0x06, 0x0F)])
        self.assertEqual(frames[0].offset, raw.index(first))
        self.assertEqual(frames[1].offset, raw.index(second))

    def test_bad_checksum_does_not_hide_following_frame(self):
        bad = bytearray(build_frame(0x0A, 0x04, bytes(64)))
        bad[-1] ^= 1
        good = build_frame(0x06, 0x12, bytes(8))
        scanner = EXTRACT.CasicStreamScanner()
        frames = scanner.feed(bytes(bad) + good, final=True)
        self.assertEqual([(f.message_class, f.message_id) for f in frames], [(0x06, 0x12)])
        self.assertEqual(scanner.invalid_checksums, 1)

    def test_rxm2_sfrbx_qzss_l1s(self):
        words = (0x12345678, 0x9ABCDEF0, 0x01020304, 0xA5A5A5A5, 0, 1, 2, 3)
        payload = bytes((4, 193, 22, 0, len(words), 7, 0, 1)) + struct.pack("<8I", *words)
        raw = build_frame(0x13, 0x06, payload)
        frame = EXTRACT.CasicStreamScanner().feed(raw, final=True)[0]
        decoded = EXTRACT.parse_rxm2_sfrbx(frame)
        self.assertIsNotNone(decoded)
        self.assertTrue(decoded.is_qzss_l1s)
        self.assertEqual(decoded.words, words)

    def test_rxm2_sfrbx_rejects_word_count_mismatch(self):
        payload = bytes((4, 193, 22, 0, 2, 7, 0, 1)) + struct.pack("<I", 0x12345678)
        frame = EXTRACT.CasicFrame(0, 0x13, 0x06, payload, b"")
        self.assertIsNone(EXTRACT.parse_rxm2_sfrbx(frame))

    def test_offline_capture_summary_and_outputs(self):
        words = tuple(range(8))
        payload = bytes((4, 193, 22, 0, 8, 0, 0, 0)) + struct.pack("<8I", *words)
        frame = build_frame(0x13, 0x06, payload)
        raw = b"$QZQSM,56," + b"0" * 63 + b"*00\r\n" + frame
        with tempfile.TemporaryDirectory() as directory:
            input_path = pathlib.Path(directory) / "uart.raw"
            input_path.write_bytes(raw)
            binary = io.BytesIO()
            jsonl = io.StringIO()
            summary = EXTRACT.scan_capture(input_path, frames_bin=binary, sfrbx_jsonl=jsonl, chunk_size=7)
        self.assertEqual(summary["valid_casic_frames"], 1)
        self.assertEqual(summary["qzss_l1s_sfrbx_frames"], 1)
        self.assertEqual(summary["qzqsm_markers"], 1)
        self.assertEqual(binary.getvalue(), frame)
        self.assertTrue(json.loads(jsonl.getvalue())["is_qzss_l1s"])


if __name__ == "__main__":
    unittest.main()
