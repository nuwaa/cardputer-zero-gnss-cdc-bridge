import importlib.util
import pathlib
import sys
import unittest


TOOLS = pathlib.Path(__file__).parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
SPEC = importlib.util.spec_from_file_location("at6668_diag", TOOLS / "at6668_diag.py")
DIAG = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = DIAG
SPEC.loader.exec_module(DIAG)


class At6668DiagnosticTests(unittest.TestCase):
    def test_documented_query_bytes(self):
        self.assertEqual(DIAG.READ_QUERIES["mon-ver"].hex(), "bace040006010a04ffff0e040501")
        self.assertEqual(DIAG.READ_QUERIES["supported-signals"], b"$PCAS06,4*1F\r\n")
        self.assertEqual(DIAG.READ_QUERIES["nav-band"].hex(), "bace0000060f0000060f")
        self.assertEqual(DIAG.READ_QUERIES["nmea-config"].hex(), "bace0000061200000612")
        self.assertEqual(DIAG.READ_QUERIES["message-rates"].hex(), "bace0000060100000601")
        self.assertEqual(DIAG.READ_QUERIES["sat-mask"].hex(), "bace0000062100000621")

    def test_known_signal_mask(self):
        decoded = DIAG.mask_details(0x00080CA9)
        self.assertEqual(decoded["set_bits"], [0, 3, 5, 7, 10, 11, 19])
        self.assertFalse(decoded["qzss_l1s_bit22"])

    def test_navband_decode(self):
        payload = bytes.fromhex("00 00 00 00 00 00 40 00 A9 0C 48 00")
        decoded = DIAG.decode_frame(0x06, 0x0F, payload)
        self.assertEqual(decoded["type"], "CFG-NAVBAND")
        self.assertEqual(decoded["signal_mask_fix"]["hex"], "0x00400000")
        self.assertTrue(decoded["signal_mask_fix"]["qzss_l1s_bit22"])
        self.assertTrue(decoded["supported_signal_mask"]["qzss_l1s_bit22"])

    def test_cfg_msg_unknown_nmea_id_is_not_guessed(self):
        decoded = DIAG.decode_frame(0x06, 0x01, bytes.fromhex("4e 7f 01 00"))
        self.assertEqual(decoded["target_name"], "unknown NMEA id 0x7F")
        self.assertEqual(decoded["rate"], 1)

    def test_sat_mask_preserves_64_bit_values(self):
        values = [0xFFFFFFFF, 0x3FFFFFFFFFFF, 0x3FF9, 0xFFFFFFFFF, 0x4F, 0x187FFCE, 0x7F]
        payload = b"".join(value.to_bytes(8, "little") for value in values)
        decoded = DIAG.decode_frame(0x06, 0x21, payload)
        self.assertEqual(decoded["masks"]["QZSS"]["hex"], "0x000000000000004F")
        self.assertEqual(decoded["masks"]["QZSS"]["set_bits"], [0, 1, 2, 3, 6])

    def test_txt_sm_parse(self):
        items = DIAG.parse_nmea(b"$GPTXT,01,01,02,SM=00080CA9,GPS,QZS*00\r\n")
        self.assertEqual(items[0]["type"], "TXT-SM")
        self.assertFalse(items[0]["signal_mask"]["qzss_l1s_bit22"])


if __name__ == "__main__":
    unittest.main()
