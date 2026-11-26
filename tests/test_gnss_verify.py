import importlib.util
import pathlib
import struct
import unittest


MODULE_PATH = pathlib.Path(__file__).parents[1] / "tools" / "gnss_verify.py"
SPEC = importlib.util.spec_from_file_location("gnss_verify", MODULE_PATH)
VERIFY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)


class ProtocolTests(unittest.TestCase):
    def test_mon_ver_query_bytes(self):
        self.assertEqual(
            VERIFY.MON_VER_QUERY,
            bytes.fromhex("BA CE 04 00 06 01 0A 04 FF FF 0E 04 05 01"),
        )

    def test_mon_ver_response_parser(self):
        payload = b"V6.3.8.0\0".ljust(32, b"\0") + b"ATGM336H-6N-74\0".ljust(32, b"\0")
        frame = VERIFY.build_casic(0x0A, 0x04, payload)
        frames = list(VERIFY.extract_casic_frames(b"noise" + frame + b"tail"))
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0][2:5], (0x0A, 0x04, payload))
        self.assertTrue(frames[0][5])

    def test_checksum_rejects_corruption(self):
        payload = bytes(64)
        frame = bytearray(VERIFY.build_casic(0x0A, 0x04, payload))
        frame[10] ^= 1
        self.assertFalse(list(VERIFY.extract_casic_frames(bytes(frame)))[0][5])

    def test_nmea_checksum(self):
        self.assertTrue(VERIFY.nmea_checksum_ok(b"$GPGLL,4916.45,N,12311.12,W,225444,A,*1D\r\n"))
        self.assertFalse(VERIFY.nmea_checksum_ok(b"$GPGLL,4916.45,N,12311.12,W,225444,A,*00\r\n"))


if __name__ == "__main__":
    unittest.main()
