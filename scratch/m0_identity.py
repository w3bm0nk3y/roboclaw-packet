#!/usr/bin/env python3
"""M0 scratch probe (SPEC.md section 4 and milestone M0).

Reads identity and supply voltages from a RoboClaw over packet serial.

Sends only these three read commands. None of them can move a motor or change a setting,
and none has a read side effect (unlike command 90, which clears flags):

    21  Read firmware version   (manual p72)
    24  Read main battery       (manual p72)
    25  Read logic battery      (manual p73)

Stdlib only, so it runs on a stock Raspberry Pi OS Python 3 with nothing installed.

Usage:
    python3 scratch/m0_identity.py --port /dev/serial/by-id/usb-...-if00
    python3 scratch/m0_identity.py --port /dev/ttyACM0 --address 0x80
    python3 scratch/m0_identity.py --port /dev/serial0 --baud 38400      (TTL UART)

Every response is printed as raw hex next to the decoded value, so the output can be
pasted into docs/hardware-notes.md as evidence.

This is throwaway M0 code. It is not part of the crate and not a pattern for it.
"""

import argparse
import os
import select
import sys
import termios
import time

# Manual p64: after any error, wait at least 10 ms so the RoboClaw drops a partial packet.
RESYNC_GAP_S = 0.012

# Manual p64: valid packet serial addresses.
ADDRESS_MIN = 0x80
ADDRESS_MAX = 0x87

# Cap on firmware string bytes read while looking for the NUL terminator. The manual says
# "up to 48 bytes" (p72). The cap is set higher on purpose: this probe records what the unit
# actually sends (ambiguity A7). It does not enforce the 48-byte assumption.
FIRMWARE_READ_CAP = 64

# How long to keep listening after a complete response, to catch unexpected extra bytes.
TRAILING_LISTEN_S = 0.05

BAUD_CONSTANTS = {
    2400: "B2400",
    9600: "B9600",
    19200: "B19200",
    38400: "B38400",
    57600: "B57600",
    115200: "B115200",
    230400: "B230400",
    460800: "B460800",
}


def crc16(data):
    """CRC16 as given in the manual (p65): poly 0x1021, init 0, MSB first, no final XOR."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def hex_bytes(data):
    return " ".join(f"{b:02X}" for b in data) if data else "(none)"


def open_port(path, baud):
    """Open a serial device in raw 8N1 mode with no flow control and no byte translation."""
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        iflag, oflag, cflag, lflag, ispeed, ospeed, cc = termios.tcgetattr(fd)
        # Input: no break handling, no parity marking, no stripping, no CR/LF translation,
        # no XON/XOFF. Any of these would corrupt binary packets.
        iflag &= ~(
            termios.IGNBRK
            | termios.BRKINT
            | termios.PARMRK
            | termios.ISTRIP
            | termios.INLCR
            | termios.IGNCR
            | termios.ICRNL
            | termios.IXON
            | termios.IXOFF
            | termios.IXANY
        )
        # Output: no post-processing (no LF -> CRLF).
        oflag &= ~termios.OPOST
        # Line: no echo, no canonical line buffering, no signal characters.
        lflag &= ~(termios.ECHO | termios.ECHONL | termios.ICANON | termios.ISIG | termios.IEXTEN)
        # Control: 8 data bits, no parity, 1 stop bit, no RTS/CTS, ignore modem lines.
        cflag &= ~(termios.CSIZE | termios.PARENB | termios.CSTOPB | termios.CRTSCTS)
        cflag |= termios.CS8 | termios.CLOCAL | termios.CREAD
        cc[termios.VMIN] = 0
        cc[termios.VTIME] = 0
        if baud is not None:
            # USB CDC ignores baud (manual p15). Only set it for a TTL UART.
            ispeed = ospeed = getattr(termios, BAUD_CONSTANTS[baud])
        termios.tcsetattr(fd, termios.TCSANOW, [iflag, oflag, cflag, lflag, ispeed, ospeed, cc])
        termios.tcflush(fd, termios.TCIOFLUSH)
    except BaseException:
        os.close(fd)
        raise
    return fd


def write_all(fd, data):
    view = memoryview(data)
    while view:
        try:
            n = os.write(fd, view)
        except BlockingIOError:
            select.select([], [fd], [], 0.1)
            continue
        view = view[n:]


def read_up_to(fd, count, deadline):
    """Read until `count` bytes arrive or the monotonic deadline passes. May return fewer."""
    out = bytearray()
    while len(out) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        readable, _, _ = select.select([fd], [], [], remaining)
        if not readable:
            break
        try:
            chunk = os.read(fd, count - len(out))
        except BlockingIOError:
            continue
        if not chunk:
            # A tty read of zero bytes after select said readable means the device went away.
            raise OSError("serial device returned EOF (unplugged?)")
        out += chunk
    return bytes(out)


def read_until_nul(fd, cap, deadline):
    """Read one byte at a time until a NUL byte, `cap` bytes, or the deadline."""
    out = bytearray()
    while len(out) < cap:
        b = read_up_to(fd, 1, deadline)
        if not b:
            break
        out += b
        if b == b"\x00":
            break
    return bytes(out)


def transact(fd, address, command, data_len, timeout_s):
    """Send a read command and collect its response.

    data_len is the fixed number of data bytes before the CRC, or None for the
    NUL-terminated firmware string.
    """
    # Read commands send no CRC: see the "Send:" lines for cmds 21, 24 (manual p72) and 25 (p73).
    request = bytes([address, command])
    termios.tcflush(fd, termios.TCIFLUSH)
    write_all(fd, request)
    start = time.monotonic()
    deadline = start + timeout_s

    if data_len is None:
        data = read_until_nul(fd, FIRMWARE_READ_CAP, deadline)
        terminated = data.endswith(b"\x00")
    else:
        data = read_up_to(fd, data_len, deadline)
        terminated = len(data) == data_len

    crc_raw = read_up_to(fd, 2, deadline) if terminated else b""
    elapsed_ms = (time.monotonic() - start) * 1000.0
    trailing = read_up_to(fd, 256, time.monotonic() + TRAILING_LISTEN_S)

    result = {
        "request": request,
        "data": data,
        "crc_raw": crc_raw,
        "trailing": trailing,
        "elapsed_ms": elapsed_ms,
        "terminated": terminated,
        "cap_reached": data_len is None and not terminated and len(data) >= FIRMWARE_READ_CAP,
        "crc_ok": False,
        "crc_expected": None,
        "crc_received": None,
    }
    if terminated and len(crc_raw) == 2:
        # Response CRC covers address, command, and data bytes (manual p65).
        result["crc_expected"] = crc16(request + data)
        result["crc_received"] = (crc_raw[0] << 8) | crc_raw[1]
        result["crc_ok"] = result["crc_expected"] == result["crc_received"]
    return result


def report(name, command, result, decoded):
    r = result
    print(f"cmd {command} {name}")
    print(f"  sent      {hex_bytes(r['request'])}")
    print(f"  received  {hex_bytes(r['data'] + r['crc_raw'])}  ({len(r['data']) + len(r['crc_raw'])} bytes, {r['elapsed_ms']:.1f} ms)")
    if not r["data"]:
        print("  result    NO RESPONSE (timeout)")
    elif not r["terminated"] and r["cap_reached"]:
        print(f"  result    NO NUL WITHIN {FIRMWARE_READ_CAP} BYTES (read cap reached, not a timeout)")
    elif not r["terminated"]:
        print("  result    INCOMPLETE (timeout before the expected end of data)")
    elif len(r["crc_raw"]) != 2:
        print("  result    INCOMPLETE (timeout before both CRC bytes)")
    elif not r["crc_ok"]:
        print(f"  result    CRC MISMATCH expected {r['crc_expected']:04X} received {r['crc_received']:04X}")
    else:
        print(f"  crc       ok ({r['crc_received']:04X})")
        for line in decoded(r["data"]):
            print(f"  {line}")
    if r["trailing"]:
        print(f"  EXTRA BYTES after response: {hex_bytes(r['trailing'])}")
    print()


def decode_firmware(data):
    body = data[:-1]  # drop NUL
    text = body.decode("ascii", errors="replace").rstrip("\n")
    # Computed outside the f-string: a backslash inside an f-string expression is a syntax
    # error before Python 3.12, and Raspberry Pi OS Bookworm ships Python 3.11.
    ends_lf_nul = data.endswith(b"\n\x00")
    yield f"string    {text!r}"
    yield f"length    {len(data)} bytes including terminator; ends with LF NUL: {ends_lf_nul}"


def decode_voltage(data):
    raw = (data[0] << 8) | data[1]
    yield f"value     raw {raw} (0x{raw:04X}) = {raw / 10:.1f} V"


def parse_address(text):
    value = int(text, 0)
    if not ADDRESS_MIN <= value <= ADDRESS_MAX:
        raise argparse.ArgumentTypeError(f"address must be 0x80..0x87, got {text}")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", required=True, help="serial device path, e.g. /dev/ttyACM0")
    parser.add_argument("--address", type=parse_address, default=ADDRESS_MIN, help="packet address, default 0x80")
    parser.add_argument("--baud", type=int, choices=sorted(BAUD_CONSTANTS), default=None, help="TTL UART only; omit for USB")
    parser.add_argument("--timeout", type=float, default=0.5, help="seconds to wait for each response, default 0.5")
    args = parser.parse_args()

    print(f"port      {args.port}")
    print(f"address   0x{args.address:02X}")
    print(f"baud      {args.baud if args.baud is not None else 'not set (left as-is; correct for USB CDC only)'}")
    print(f"python    {sys.version.split()[0]}")
    print(f"time      {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print()

    fd = open_port(args.port, args.baud)
    all_ok = True
    try:
        probes = [
            ("read firmware version", 21, None, decode_firmware),
            ("read main battery", 24, 2, decode_voltage),
            ("read logic battery", 25, 2, decode_voltage),
        ]
        for name, command, data_len, decoder in probes:
            result = transact(fd, args.address, command, data_len, args.timeout)
            report(name, command, result, decoder)
            all_ok = all_ok and result["crc_ok"] and not result["trailing"]
            time.sleep(RESYNC_GAP_S)
    finally:
        os.close(fd)

    print("overall   " + ("ALL OK" if all_ok else "PROBLEMS, see above"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
