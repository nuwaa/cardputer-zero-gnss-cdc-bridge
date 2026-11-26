import os
import pathlib
import pty
import select
import subprocess
import sys
import time
import unittest


BRIDGE = pathlib.Path(__file__).parents[1] / "scripts" / "gnss_bridge.py"


@unittest.skipIf(os.name == "nt", "PTY integration test requires POSIX")
class BridgeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.uart_master, uart_slave = pty.openpty()
        self.usb_master, usb_slave = pty.openpty()
        uart_path = os.ttyname(uart_slave)
        usb_path = os.ttyname(usb_slave)
        os.close(uart_slave)
        os.close(usb_slave)
        self.process = subprocess.Popen(
            [sys.executable, str(BRIDGE), "--uart", uart_path, "--usb", usb_path, "--baud", "115200"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self.fail(self.process.stderr.read().decode("utf-8", "replace"))
            readable, _, _ = select.select([self.process.stderr], [], [], 0.1)
            if readable and b"bridge ready" in self.process.stderr.readline():
                break
        else:
            self.fail("bridge did not become ready")

    def tearDown(self):
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=3)
        self.process.stderr.close()
        os.close(self.uart_master)
        os.close(self.usb_master)

    @staticmethod
    def read_exact(fd, size, timeout=2.0):
        output = bytearray()
        deadline = time.monotonic() + timeout
        while len(output) < size and time.monotonic() < deadline:
            readable, _, _ = select.select([fd], [], [], deadline - time.monotonic())
            if readable:
                output.extend(os.read(fd, size - len(output)))
        return bytes(output)

    def test_bidirectional_binary_transparency(self):
        host_payload = bytes(range(256)) + b"\x00\xff\r\n"
        os.write(self.usb_master, host_payload)
        self.assertEqual(self.read_exact(self.uart_master, len(host_payload)), host_payload)

        gnss_payload = b"$GNGGA,raw*00\r\n" + bytes(reversed(range(256)))
        os.write(self.uart_master, gnss_payload)
        self.assertEqual(self.read_exact(self.usb_master, len(gnss_payload)), gnss_payload)


if __name__ == "__main__":
    unittest.main()
