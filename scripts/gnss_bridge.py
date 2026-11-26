#!/usr/bin/env python3
"""Binary-transparent Linux USB CDC ACM <-> GNSS UART bridge.

No protocol commands are generated. The bridge uses a fixed UART baud by default.
Host line-coding following is experimental and only works on gadget drivers that
expose SET_LINE_CODING through tty termios; Linux f_acm does not do so.
"""

from __future__ import annotations

import argparse
import array
import errno
import fcntl
import os
import select
import signal
import sys
import termios
import time
import tty


BAUDS = {
    4800: termios.B4800,
    9600: termios.B9600,
    19200: termios.B19200,
    38400: termios.B38400,
    57600: termios.B57600,
    115200: termios.B115200,
}
for _rate in (230400, 460800, 500000, 576000, 921600, 1000000):
    _constant = getattr(termios, f"B{_rate}", None)
    if _constant is not None:
        BAUDS[_rate] = _constant
SPEED_TO_BAUD = {value: key for key, value in BAUDS.items()}

STOP = False
MAX_PENDING = 1024 * 1024


def log(message: str) -> None:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print(f"{stamp} {message}", file=sys.stderr, flush=True)


def request_stop(signum: int, _frame: object) -> None:
    global STOP
    log(f"signal {signum}; stopping")
    STOP = True


def raw_attrs(fd: int, baud: int | None = None) -> list:
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] |= termios.CLOCAL | termios.CREAD
    attrs[2] &= ~(termios.PARENB | termios.CSTOPB | termios.CSIZE)
    attrs[2] |= termios.CS8
    if hasattr(termios, "CRTSCTS"):
        attrs[2] &= ~termios.CRTSCTS
    attrs[3] = 0
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    if baud is not None:
        speed = BAUDS.get(baud)
        if speed is None:
            raise ValueError(f"unsupported baud rate on this kernel/Python: {baud}")
        attrs[4] = speed
        attrs[5] = speed
    return attrs


def get_baud(fd: int) -> int | None:
    try:
        return SPEED_TO_BAUD.get(termios.tcgetattr(fd)[5])
    except termios.error:
        return None


def set_uart_baud(fd: int, baud: int) -> None:
    attrs = termios.tcgetattr(fd)
    speed = BAUDS.get(baud)
    if speed is None:
        raise ValueError(f"host requested unsupported baud rate {baud}")
    attrs[4] = speed
    attrs[5] = speed
    termios.tcsetattr(fd, termios.TCSANOW, attrs)


def modem_bits(fd: int) -> int | None:
    request = getattr(termios, "TIOCMGET", None)
    if request is None:
        return None
    value = array.array("i", [0])
    try:
        fcntl.ioctl(fd, request, value, True)
        return value[0]
    except OSError:
        return None


def copy_modem_outputs(source_fd: int, destination_fd: int) -> None:
    """Best-effort DTR/RTS mirroring; the Cap connector routes TX/RX only."""
    bits = modem_bits(source_fd)
    if bits is None:
        return
    mask = 0
    for name in ("TIOCM_DTR", "TIOCM_RTS"):
        mask |= getattr(termios, name, 0)
    if not mask:
        return
    wanted = array.array("i", [bits & mask])
    cleared = array.array("i", [(~bits) & mask])
    try:
        fcntl.ioctl(destination_fd, termios.TIOCMBIS, wanted, True)
        fcntl.ioctl(destination_fd, termios.TIOCMBIC, cleared, True)
    except (AttributeError, OSError):
        pass


def write_pending(fd: int, pending: bytearray) -> int:
    """Write queued bytes; return -1 when the peer has disconnected."""
    if not pending:
        return 0
    try:
        count = os.write(fd, pending)
    except OSError as exc:
        if exc.errno == errno.EIO:
            return -1
        if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
            return 0
        raise
    del pending[:count]
    return count


def open_port(path: str) -> int:
    return os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)


def run(args: argparse.Namespace) -> int:
    usb_fd = uart_fd = -1
    usb_original = uart_original = None
    to_uart = bytearray()
    to_usb = bytearray()
    usb_to_uart = uart_to_usb = 0
    current_baud = args.baud
    last_line_check = 0.0
    last_stats = time.monotonic()
    last_usb_reopen = 0.0
    gate_enabled = args.gate_file is None

    try:
        uart_fd = open_port(args.uart)
        fcntl.flock(uart_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if hasattr(termios, "TIOCEXCL"):
            fcntl.ioctl(uart_fd, termios.TIOCEXCL)
        uart_original = termios.tcgetattr(uart_fd)
        termios.tcsetattr(uart_fd, termios.TCSANOW, raw_attrs(uart_fd, args.baud))
        termios.tcflush(uart_fd, termios.TCIOFLUSH)

        usb_fd = open_port(args.usb)
        usb_original = termios.tcgetattr(usb_fd)
        termios.tcsetattr(usb_fd, termios.TCSANOW, raw_attrs(usb_fd, args.baud))

        log(
            f"bridge ready: {args.usb} <-> {args.uart} at {args.baud} 8N1; "
            f"follow_host_baud={args.follow_host_baud}"
        )

        while not STOP:
            now = time.monotonic()
            if not gate_enabled and args.gate_file and os.path.exists(args.gate_file):
                # f_acm can leave a ttyGS file descriptor opened before the
                # Windows COM handle permanently returning EIO.  The manual
                # gate is created only after the host has opened the COM port,
                # so acquire a fresh descriptor at that transition.
                if usb_original is not None:
                    try:
                        termios.tcsetattr(usb_fd, termios.TCSANOW, usb_original)
                    except termios.error:
                        pass
                os.close(usb_fd)
                usb_fd = open_port(args.usb)
                usb_original = termios.tcgetattr(usb_fd)
                termios.tcsetattr(
                    usb_fd, termios.TCSANOW, raw_attrs(usb_fd, args.baud)
                )
                termios.tcflush(uart_fd, termios.TCIFLUSH)
                gate_enabled = True
                log(
                    f"forwarding enabled by gate; reopened {args.usb}: "
                    f"{args.gate_file}"
                )
            if args.follow_host_baud and now - last_line_check >= 0.2:
                requested = get_baud(usb_fd)
                if requested and requested != current_baud:
                    try:
                        set_uart_baud(uart_fd, requested)
                        current_baud = requested
                        log(f"host line coding changed; UART baud now {requested}")
                    except ValueError as exc:
                        log(f"warning: {exc}; UART remains at {current_baud}")
                copy_modem_outputs(usb_fd, uart_fd)
                last_line_check = now

            readers = []
            if len(to_uart) < MAX_PENDING:
                readers.append(usb_fd)
            if gate_enabled and len(to_usb) < MAX_PENDING:
                readers.append(uart_fd)
            writers = []
            if to_uart:
                writers.append(uart_fd)
            if to_usb:
                writers.append(usb_fd)

            try:
                readable, writable, _ = select.select(readers, writers, [], 0.2)
            except InterruptedError:
                continue

            if usb_fd in readable:
                try:
                    chunk = os.read(usb_fd, 65536)
                    if chunk:
                        to_uart.extend(chunk)
                        usb_to_uart += len(chunk)
                except OSError as exc:
                    if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR, errno.EIO):
                        raise
            if uart_fd in readable:
                try:
                    chunk = os.read(uart_fd, 65536)
                    if chunk:
                        to_usb.extend(chunk)
                        uart_to_usb += len(chunk)
                except OSError as exc:
                    if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
                        raise
            if uart_fd in writable:
                write_pending(uart_fd, to_uart)
            usb_write_result = 0
            if usb_fd in writable:
                usb_write_result = write_pending(usb_fd, to_usb)

            # ttyGS can remain absent from select()'s writable set when this
            # fd was opened before the Windows COM handle. Nonblocking writes
            # safely report EAGAIN/EIO until the host is ready, then succeed.
            if to_uart and uart_fd not in writable:
                write_pending(uart_fd, to_uart)
            if to_usb and usb_fd not in writable:
                usb_write_result = write_pending(usb_fd, to_usb)

            if usb_write_result < 0:
                # A ttyGS descriptor can remain permanently EIO after the
                # Windows COM handle closes.  Do not replay stale NMEA when a
                # later application opens the COM port: drop the disconnected
                # backlog and periodically acquire a fresh descriptor until a
                # live host handle is present.
                dropped = len(to_usb)
                to_usb.clear()
                if now - last_usb_reopen >= 0.2:
                    os.close(usb_fd)
                    usb_fd = open_port(args.usb)
                    usb_original = termios.tcgetattr(usb_fd)
                    termios.tcsetattr(
                        usb_fd, termios.TCSANOW, raw_attrs(usb_fd, args.baud)
                    )
                    last_usb_reopen = now
                    log(
                        f"host disconnected; reopened {args.usb}, "
                        f"dropped {dropped} stale bytes"
                    )

            if now - last_stats >= args.stats_interval:
                log(
                    f"traffic: host->GNSS={usb_to_uart} bytes, GNSS->host={uart_to_usb} bytes, "
                    f"pending={len(to_uart)}/{len(to_usb)}, baud={current_baud}"
                )
                last_stats = now
    finally:
        if usb_fd >= 0:
            if usb_original is not None:
                try:
                    termios.tcsetattr(usb_fd, termios.TCSANOW, usb_original)
                except termios.error:
                    pass
            os.close(usb_fd)
        if uart_fd >= 0:
            if uart_original is not None:
                try:
                    termios.tcsetattr(uart_fd, termios.TCSANOW, uart_original)
                except termios.error:
                    pass
            try:
                fcntl.flock(uart_fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(uart_fd)
        log(f"bridge stopped; totals host->GNSS={usb_to_uart}, GNSS->host={uart_to_usb}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uart", default="/dev/ttyS0")
    parser.add_argument("--usb", default="/dev/ttyGS0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--stats-interval", type=float, default=10.0)
    parser.add_argument("--follow-host-baud", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--gate-file", help="UART reception starts only after this file exists")
    args = parser.parse_args()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, request_stop)
    try:
        return run(args)
    except BlockingIOError:
        log(f"error: {args.uart} is already in use")
        return 2
    except (OSError, ValueError, termios.error) as exc:
        log(f"error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
