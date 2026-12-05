import importlib.util
import json
import os
import pathlib
import pty
import subprocess
import sys
import tempfile
import time
import unittest


MODULE_PATH = pathlib.Path(__file__).parents[1] / "tools" / "qzss_l1s_capture.py"
SPEC = importlib.util.spec_from_file_location("qzss_l1s_capture", MODULE_PATH)
CAPTURE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = CAPTURE
SPEC.loader.exec_module(CAPTURE)


class QzssCaptureTests(unittest.TestCase):
    def test_scanner_handles_split_lines_and_binary_prefix(self):
        scanner = CAPTURE.NmeaScanner()
        self.assertEqual(scanner.feed(b"\x00\xba\xce$QZQ"), [])
        self.assertEqual(scanner.feed(b"SM,43,ABC*00\r\n$GNGGA"), [b"$QZQSM,43,ABC*00"])
        self.assertEqual(scanner.feed(b",rest*00\n"), [b"$GNGGA,rest*00"])

    def test_nmea_checksum(self):
        self.assertTrue(CAPTURE.nmea_checksum_ok(b"$GPGLL,4916.45,N,12311.12,W,225444,A,*1D"))
        self.assertFalse(CAPTURE.nmea_checksum_ok(b"$QZQSM,43,ABC*00"))

    @unittest.skipIf(os.name == "nt", "PTY integration test requires POSIX")
    def test_receive_only_capture_end_to_end(self):
        master, slave = pty.openpty()
        slave_path = os.ttyname(slave)
        os.close(slave)
        body = b"QZQSM,43,ABC"
        checksum = 0
        for byte in body:
            checksum ^= byte
        sentence = b"$" + body + f"*{checksum:02X}\r\n".encode()
        try:
            with tempfile.TemporaryDirectory() as temp:
                output = pathlib.Path(temp) / "capture"
                process = subprocess.Popen(
                    [
                        sys.executable,
                        str(MODULE_PATH),
                        slave_path,
                        "--output-dir",
                        str(output),
                        "--duration",
                        "1.0",
                        "--sync-seconds",
                        "0.1",
                        "--status-seconds",
                        "10",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                time.sleep(0.25)
                os.write(master, sentence)
                stdout, stderr = process.communicate(timeout=5)
                self.assertEqual(process.returncode, 0, (stdout + stderr).decode("utf-8", "replace"))
                self.assertEqual((output / "uart.raw").read_bytes(), sentence)
                extracted = [json.loads(line) for line in (output / "qzqsm.jsonl").read_text().splitlines()]
                self.assertEqual(len(extracted), 1)
                self.assertTrue(extracted[0]["checksum_ok"])
                self.assertEqual(extracted[0]["sentence"], sentence.decode().strip())
                summary = json.loads((output / "summary.json").read_text())
                self.assertEqual(summary["qzqsm_sentences"], 1)
                self.assertEqual(summary["raw_bytes"], len(sentence))
        finally:
            os.close(master)


if __name__ == "__main__":
    unittest.main()
