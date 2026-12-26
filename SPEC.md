# SPEC: `roboclaw-packet` — a Rust driver for Basicmicro RoboClaw (packet serial)

Status: draft v1, 2026-12-26
Audience: Claude Code, working in an empty repo with the owner (Marcos) at the bench.

---

## 1. Purpose

Build an open-source Rust crate that talks to a Basicmicro RoboClaw motor controller over packet serial.

The first user is a small tracked (differential drive) rover:

- RoboClaw drives two brushed DC motors with quadrature hall encoders.
- A Raspberry Pi is the host, connected to the RoboClaw by USB.
- The robot runtime on the Pi will be Copper (copper-rs). Copper integration is a later, separate crate. This crate must not block that path (see section 6.1).

Version 0.1 covers what a velocity-controlled diff-drive robot needs. It does not cover the whole RoboClaw command set.

## 2. Why a new crate (checked 2026-12-26)

- `roboclaw` 0.1.0 on crates.io: single release 2018-12-29. About 25 commands. Six stub functions that panic. Address hard-coded to 0x80. No retries, no tests. Built on the old `serial` crate.
- `basicmicro-rs` 0.1.0 on crates.io: published 2026-06-20. It is an empty `cargo new` template (one `add` function). No protocol code.
- No other RoboClaw crate turned up in a crates.io search for "roboclaw" or "basicmicro".

The names `roboclaw-packet`, `roboclaw-serial`, `roboclaw-driver`, and `basicmicro` were unregistered on crates.io on 2026-12-26. `roboclaw-packet` is the working name. Re-check before publishing.

## 3. Sources of truth

1. **RoboClaw Series User Manual, Revision 6.0, "Firmware 4.3.0 and Newer"** (Basicmicro, PDF, 103 pages). The owner has it. Page numbers in this spec refer to it.
2. **The physical RoboClaw on the bench.** Where the manual is ambiguous or wrong, the hardware decides. Record every such finding in `docs/hardware-notes.md`.
3. The old `roboclaw` 0.1.0 crate (MIT) may be read for reference. Do not copy its structure.

Rules:

- Do not commit the manual PDF. It is copyrighted. Keep it at `docs/vendor/roboclaw_user_manual.pdf` and add `docs/vendor/` to `.gitignore`.
- Do not copy prose from the manual into the repo. Cite page numbers.
- Do not copy code from Basicmicro's official libraries unless their license is read first and is compatible.
- Do not guess protocol behavior. If the manual does not settle it, write a probe, run it on hardware with the owner, and record the result.

## 4. Hardware under test

Fill this in during milestone M0. Until then these are unknown and must not be assumed.

| Item | Value |
|---|---|
| RoboClaw model | TBD (read from board label and command 21) |
| Firmware version string | TBD (command 21) |
| Host | Raspberry Pi, Linux, USB |
| Device path | TBD (expected a CDC ACM device, confirm with `dmesg`) |
| Control mode set in Motion Studio | must be Packet Serial for motion over USB (p15, p33) |
| Packet address | TBD (default 128 / 0x80, p64) |
| Motor supply voltage | TBD |
| Encoder counts, QPPS per channel | TBD (measured, p57) |

The manual covers firmware 4.3.0 and newer. If the unit reports older firmware, some commands in section 7 may be missing or differ. Probe each one. Do not update firmware without the owner's decision.

## 5. Goals and non-goals

### Goals for v0.1

- Correct, tested packet framing: address, command, big-endian payload, CRC16.
- Typed API for the 51 commands in section 7.
- Works on Linux over USB CDC and over TTL UART.
- `no_std` core with no heap allocation, so it can later run on a microcontroller or inside Copper.
- No panics in library code. Every failure is a returned error.
- Unit tests with golden byte vectors. Hardware-in-the-loop (HIL) tests the owner runs at the bench.
- Docs good enough that a Rust beginner can spin a motor from the README example.

### Non-goals for v0.1

- Position control and buffered distance commands (list in section 12).
- RC, analog, and simple serial modes.
- 7-bit compatibility drive commands 0 through 13.
- Async API.
- The Copper bridge itself.
- MCP-series controllers.
- Firmware update.

## 6. Architecture

One crate, three layers. Keep the layers separate in code.

```
src/
  lib.rs
  crc.rs          CRC16 (poly 0x1021, init 0)
  wire.rs         request encoder, response parser (sans-IO)
  types.rs        units, newtypes, bitflags
  commands/       one module per group: status, settings, drive_open, drive_closed, nvm
  transport.rs    Transport trait
  client.rs       blocking RoboClaw<T: Transport> client
  serialport.rs   Transport impl, behind feature "serialport"
tests/
  golden.rs       byte-exact vectors
  mock.rs         scripted transport tests
  hil/            hardware tests, all #[ignore]
examples/
  read_version.rs
  telemetry.rs
  spin.rs
docs/
  hardware-notes.md
  vendor/         (gitignored)
```

### 6.1 Layer 1: sans-IO wire codec (`wire.rs`, `no_std`)

This layer does no I/O. It turns a typed command into bytes, and turns received bytes into a typed response.

- `encode(address, &Command, &mut [u8]) -> Result<usize, Error>` writes the full request.
- A response parser that is **fed bytes incrementally** and reports `NeedMore`, `Done(response)`, or `Err`.
- Fixed-size buffers only. Largest response in scope is command 73 at 58 bytes including CRC. Use a 64-byte buffer.

Reason for sans-IO: Copper's serial resource (`cu_serial::SerialIo`) is non-blocking. It offers `try_read` and `try_write` that make one bounded attempt and may return zero. A Copper bridge will poll once per cycle and cannot sit in a blocking read. The incremental parser is what makes that possible without rewriting the protocol.

### 6.2 Layer 2: transport trait (`transport.rs`, `no_std`)

A minimal blocking trait owned by this crate:

```rust
pub trait Transport {
    type Error;
    /// Write the whole buffer.
    fn write_all(&mut self, bytes: &[u8]) -> Result<(), Self::Error>;
    /// Read up to buf.len() bytes, waiting at most `timeout`. Returns bytes read; 0 means timeout.
    fn read(&mut self, buf: &mut [u8], timeout: core::time::Duration) -> Result<usize, Self::Error>;
    /// Discard any pending input.
    fn clear_input(&mut self) -> Result<(), Self::Error>;
    /// Sleep. Needed for the 10 ms resync gap.
    fn delay(&mut self, d: core::time::Duration);
}
```

Adjust the exact shape if implementation shows a better one. Keep it small.

### 6.3 Layer 3: blocking client (`client.rs`)

`RoboClaw<T: Transport>` holds the transport, the address, and a retry policy. One method per command. This is what examples and HIL tests use.

### 6.4 Features and dependencies

- Default features: `std`, `serialport`.
- `--no-default-features` must build for a `no_std` target. Add that to CI.
- Keep dependencies minimal. Hand-write the CRC (it is ten lines and the manual gives the reference algorithm, p65).
- Versions current on crates.io on 2026-12-26: `serialport` 4.10.1, `bitflags` 2.13.2. Before adding or using any dependency, look up its current docs (Context7 or docs.rs). Confirm `no_std` support of anything used by the core.
- Implement `core::fmt::Display` and `core::error::Error` for the error type by hand. No error-derive dependency in the core.
- Rust edition 2024. Set `rust-version` to the toolchain actually used.

## 7. Protocol facts (from the manual)

### 7.1 Framing

- Packet = address byte, command byte, data bytes, CRC16 (p64).
- Multi-byte values are big-endian, most significant byte first (p66).
- CRC16: polynomial 0x1021, initial value 0, no reflection, no final XOR (reference code p65).
- **Write commands**: host sends `[addr, cmd, data..., crc_hi, crc_lo]`. The RoboClaw replies with one byte `0xFF` on success. On a bad packet it replies with nothing (p64).
- **Read commands**: host sends `[addr, cmd]` with no CRC. The RoboClaw replies `[data..., crc_hi, crc_lo]`. The response CRC is computed over address, command, and data bytes (p65).
- Inter-byte timeout: 10 ms. A gap longer than that makes the RoboClaw discard the partial packet. To resync after any error, wait at least 10 ms before sending again (p64).
- Incoming command buffer is 256 bytes (p33).
- At 38400 baud and below, read responses are delayed by at least 1 ms (p67).

### 7.2 Addressing and links

- Valid addresses: 0x80 through 0x87. Default 0x80 (p64).
- Over USB the address byte may be any value in that range (p64).
- USB is a CDC virtual COM port. No baud setting applies. Linux needs no driver (p15).
- TTL serial default baud is 2400. Options run 2400 to 460800 (p64, p86).
- Motion commands over USB only work when the unit is in packet serial mode. In other modes USB can read status and change settings only (p15, p33).
- Serial timeout (settable, command 14): if no serial byte arrives within the period, motors stop. Units of 100 ms, range 0 to 255, 0 disables (p64, p79).

### 7.3 Units and encodings

| Quantity | Encoding | Page |
|---|---|---|
| Battery voltage | u16, tenths of a volt | 72, 77 |
| Motor current | 2 bytes, 10 mA units | 74 |
| Temperature | 2 bytes, tenths of a degree C | 75, 77 |
| PWM / duty | signed 16-bit, ±32767 = ±100% | 73, 93 |
| Encoder count | 4 bytes, readable as u32 or i32 | 71 |
| Speed | 4 bytes, encoder counts per second | 71, 95 |
| Velocity PID P, I, D | u32 fixed point, value × 65536 | 79 |
| QPPS | u32, counts per second at 100% duty | 79 |
| Max current limit | 4 bytes, 10 mA units | 88 |

Expose raw integers plus typed helpers (`Volts`, `Amps`, `Celsius`, `Duty`, `Qpps`). Use `f32` helpers only in conversion functions, never in the wire layer.

### 7.4 Status word (command 90, p76)

32-bit flags. Implement with `bitflags`. Unknown bits must be preserved, never cause an error.

| Mask | Meaning | Kind | Clears on |
|---|---|---|---|
| 0x00000001 | Emergency stop | Error | read |
| 0x00000002 | Temperature | Error | reset |
| 0x00000004 | Temperature 2 | Error | reset |
| 0x00000010 | Logic battery high | Error | reset |
| 0x00000020 | Logic battery low | Error | reset |
| 0x00000040 | Motor 1 fault | Error | reset |
| 0x00000080 | Motor 2 fault | Error | reset |
| 0x00000100 | Motor 1 speed | Error | reset |
| 0x00000200 | Motor 2 speed | Error | reset |
| 0x00000400 | Motor 1 position | Error | reset |
| 0x00000800 | Motor 2 position | Error | reset |
| 0x00001000 | Motor current 1 | Error | reset |
| 0x00002000 | Motor current 2 | Error | reset |
| 0x00010000 | Over current 1 | Warning | read |
| 0x00020000 | Over current 2 | Warning | read |
| 0x00040000 | Main battery high | Warning | read |
| 0x00080000 | Main battery low | Warning | read |
| 0x00100000 | Temperature | Warning | read |
| 0x00200000 | Temperature 2 | Warning | read |
| 0x00400000 | S4 limit switch | Warning | read |
| 0x00800000 | S5 limit switch | Warning | read |
| 0x01000000 | Idle motor 1 | Warning | read |
| 0x02000000 | Idle motor 2 | Warning | read |
| 0x20000000 | Reset | Warning | read |
| 0x40000000 | Over regen motor 1 | Warning | read |
| 0x80000000 | Over regen motor 2 | Warning | read |

Reading status has a side effect: warnings and e-stop clear on read. Document that on the method.

Encoder status byte (commands 16, 17, 103; p71, p77): bit 0 underflow (clears on read), bit 1 direction (0 forward, 1 backward), bit 2 overflow (clears on read).

Encoder mode byte (commands 91 to 93; p85): bit 7 RC/analog encoder support, bit 6 encoder direction reversed, bit 5 motor direction reversed, bit 0 type (0 quadrature, 1 absolute).

## 8. Command scope for v0.1 (51 of the manual's 124)

"W" = write (expects 0xFF ack). "R" = read (response ends in CRC16).

### 8.1 Identity and telemetry

| Cmd | Name | Dir | Payload / response | Page |
|---|---|---|---|---|
| 21 | Read firmware version | R | ASCII string, up to 48 bytes, ends with LF (10) then NUL (0), then CRC | 72 |
| 16 | Read encoder M1 | R | count(4), status(1) | 71 |
| 17 | Read encoder M2 | R | count(4), status(1) | 71 |
| 18 | Read speed M1 | R | speed(4), status(1) | 71 |
| 19 | Read speed M2 | R | speed(4), status(1) | 72 |
| 20 | Reset encoders | W | none | 72 |
| 22 | Set encoder M1 | W | value(4) | 72 |
| 23 | Set encoder M2 | W | value(4) | 72 |
| 24 | Read main battery | R | value(2) | 72 |
| 25 | Read logic battery | R | value(2) | 73 |
| 30 | Read raw speed M1 | R | speed(4), status(1) | 73 |
| 31 | Read raw speed M2 | R | speed(4), status(1) | 73 |
| 48 | Read PWMs | R | m1(2), m2(2) | 73 |
| 49 | Read currents | R | m1(2), m2(2) | 74 |
| 73 | Read all status | R | see 8.5 | 74 |
| 78 | Read encoders | R | enc1(4), enc2(4) | 75 |
| 79 | Read instantaneous speeds | R | s1(4), s2(4) | 75 |
| 82 | Read temperature | R | temp(2) | 75 |
| 83 | Read temperature 2 | R | temp(2), supported units only | 75 |
| 90 | Read status | R | status(4) | 76 |
| 100 | Get volts | R | main(2), logic(2) | 77 |
| 101 | Get temperatures | R | t1(2), t2(2) | 77 |
| 103 | Get encoder status bits | R | m1(1), m2(1) | 77 |
| 108 | Read average speeds | R | s1(4), s2(4) | 77 |
| 111 | Read speed errors | R | e1(4), e2(4) | 77 |

### 8.2 Open-loop drive

| Cmd | Name | Dir | Payload | Page |
|---|---|---|---|---|
| 32 | Duty M1 | W | duty(2, signed) | 93 |
| 33 | Duty M2 | W | duty(2, signed) | 93 |
| 34 | Duty M1 and M2 | W | duty1(2), duty2(2) | 93 |

### 8.3 Closed-loop velocity drive

| Cmd | Name | Dir | Payload | Page |
|---|---|---|---|---|
| 35 | Speed M1 | W | speed(4, signed) | 95 |
| 36 | Speed M2 | W | speed(4, signed) | 96 |
| 37 | Speed M1 and M2 | W | speed1(4), speed2(4) | 96 |
| 38 | Speed + accel M1 | W | accel(4, unsigned), speed(4, signed) | 96 |
| 39 | Speed + accel M2 | W | accel(4, unsigned), speed(4, signed) | 96 |
| 40 | Speed + accel M1 and M2 | W | accel(4), speed1(4), speed2(4) | 97 |

### 8.4 Settings

| Cmd | Name | Dir | Payload / response | Page |
|---|---|---|---|---|
| 14 | Set serial timeout | W | value(1), 100 ms units | 79 |
| 15 | Read serial timeout | R | value(1) | 79 |
| 28 | Set velocity PID M1 | W | D(4), P(4), I(4), QPPS(4) | 79 |
| 29 | Set velocity PID M2 | W | D(4), P(4), I(4), QPPS(4) | 80 |
| 55 | Read velocity PID M1 | R | P(4), I(4), D(4), QPPS(4) | 80 |
| 56 | Read velocity PID M2 | R | P(4), I(4), D(4), QPPS(4) | 80 |
| 59 | Read main battery limits | R | min(2), max(2), auto offset(1) | 81 |
| 91 | Read encoder modes | R | enc1(1), enc2(1) | 85 |
| 92 | Set encoder mode M1 | W | mode(1) | 85 |
| 93 | Set encoder mode M2 | W | mode(1) | 85 |
| 99 | Read config | R | config(2) | 87 |
| 133 | Set max current M1 | W | max(4) | 88 |
| 134 | Set max current M2 | W | max(4) | 88 |
| 135 | Read max current M1 | R | max(4), min(4) | 89 |
| 136 | Read max current M2 | R | max(4), min(4) | 89 |
| 94 | Write settings to NVM | W | key 0xE22EAB7A (4). Unit resets afterward | 90 |
| 95 | Read settings from NVM | W | none | 90 |

Note the order difference: set-PID sends D, P, I, QPPS. Read-PID returns P, I, D, QPPS. The public API takes and returns one struct with named fields so callers never see the wire order.

Command 99 config is exposed as a raw `u16` in v0.1 (see ambiguity A5).

### 8.5 Command 73 response layout (p74)

In order: timer tick(4), status flags(4), temp1(2), temp2(2), main battery(2), logic battery(2), M1 duty(2), M2 duty(2), M1 current(2), M2 current(2), M1 encoder(4), M2 encoder(4), M1 speed(4), M2 speed(4), M1 instantaneous speed(4), M2 instantaneous speed(4), M1 speed error(2), M2 speed error(2), M1 position error(2), M2 position error(2), CRC16(2). Total 58 bytes. The tick counter runs at 20 kHz from power-up.

This is the preferred telemetry call for a robot loop: one round trip for everything. Probe whether the unit's firmware supports it. If it does not, the client offers a fallback that issues the individual reads.

## 9. Manual ambiguities to resolve on hardware

Each gets a probe in M2 and an entry in `docs/hardware-notes.md`. Implement the "working assumption", then confirm.

| ID | Issue in the manual | Working assumption |
|---|---|---|
| A1 | Cmd 90 response is written as "Status, CRC16(4 bytes)" (p76). Flag masks are 32-bit. | Status is 4 bytes, CRC is 2. |
| A2 | Cmds 18, 19, 30, 31 return speed(4) plus a direction status byte. Unclear whether the 4-byte value is already signed. | Parse as i32, keep the status byte, compare both on hardware. |
| A3 | Cmd 49 current width is 2 bytes. Signedness is not stated. | Parse as i16. Verify under regen or reverse. |
| A4 | Cmd 73 lists speed errors and position errors as 2 bytes each. Cmds 111 and 114 return 4 bytes each. | Follow the cmd 73 layout as printed. Verify total length is 58. |
| A5 | Cmd 98/99 config bit masks overlap in the table (p86): Mixing 0x0020 vs baud 9600 0x0020; FlipSwitch 0x0100 vs address 0x81 0x0100; MCU 0x0080 vs baud 57600 0x0080. | Do not decode fields in v0.1. Return raw u16. |
| A6 | Cmds 97 and 161 are reads but show a CRC in the send packet (p85, p90). Other reads send no CRC. | Out of v0.1 scope. Note only. |
| A7 | Cmd 21 gives "up to 48 bytes" and a LF + NUL terminator. | Read until NUL, cap at 48 data bytes, then read 2 CRC bytes. Fail with a typed error if no NUL by byte 48. |
| A8 | Temperature and voltage widths are 2 bytes. Signedness is not stated. | Voltage u16. Temperature i16. |
| A9 | Write commands that fail produce no reply at all. | Treat read timeout after a write as `Error::NoAck`. |
| A10 | Behavior of in-scope commands on firmware older than 4.3.0 is undocumented here. | Probe each command once. Record supported set. |

## 10. Error handling

One public error enum, `Error<E>` where `E` is the transport error:

- `Transport(E)`
- `Timeout` — read did not complete
- `NoAck` — write got no 0xFF
- `BadAck(u8)` — write got a byte other than 0xFF
- `Crc { expected: u16, received: u16 }`
- `InvalidAddress(u8)` — outside 0x80..=0x87
- `InvalidArgument(&'static str)` — value out of the documented range
- `Malformed(&'static str)` — for example firmware string without terminator
- `BufferTooSmall`

Rules:

- No `unwrap`, `expect`, `panic!`, `unimplemented!`, or indexing that can panic in library code. Enforce with clippy lints (`unwrap_used`, `expect_used`, `panic`, `indexing_slicing`) on the library, not on tests.
- Unknown flag bits are kept, never an error.
- Retry policy, configurable, default 2 retries:
  - On `Timeout`, `NoAck`, `BadAck`, or `Crc`: wait at least 10 ms (use 12 ms), clear input, resend.
  - Retries apply only to idempotent commands. Every command in v0.1 scope is idempotent except 94 (NVM write, causes a reset). Never auto-retry 94.
- Default read timeout per response: start at 50 ms over USB. Tune from measurements in M2 and record the numbers.

## 11. Safety rules (hard requirements)

These apply to code, tests, examples, and to how Claude Code behaves during the session.

1. **Never run anything that can move a motor without the owner confirming in that moment** that the tracks are off the ground and power can be cut.
2. Every program that sends a motion command must first set a serial timeout (command 14) of 1 second or less, so the motors stop if the program dies.
3. Every motion example and test must stop both motors on every exit path, including errors. Stop means duty 0 on both channels (command 34 with 0, 0). Use a guard type whose `Drop` sends the stop.
4. HIL motion tests cap duty at 30% and speed at 30% of measured QPPS unless the owner raises the cap.
5. Never send command 94 (write NVM) or command 80 (restore defaults) from automated tests. Command 94 is available in the API but must be called explicitly, and its HIL test runs only with `ROBOCLAW_ALLOW_NVM=1`. Command 80 is out of scope.
6. Settings tests must read the original value first and restore it afterward.
7. Bench power rules to print in the README (manual p8, p10, p15): connect main power before USB; when powering down disconnect the positive lead first; never disconnect battery negative while USB is attached; do not unplug motors while running.
8. The crate is unofficial. Say so in the README. It is not affiliated with Basicmicro.

## 12. Deferred backlog (not in v0.1)

- Compatibility drive: 0, 1, 4 to 13
- Duty with accel: 52, 53, 54 (also ambiguous: accel shown as 2 bytes in 52/53, 4 bytes in 54, p94)
- Buffered distance: 41 to 46, 50, 51, and buffer length 47
- Position: 61 to 67, 70 to 72, 112 to 114, 119 to 127
- Voltage limit setters: 57, 58, 60
- Default duty accel: 68, 69, 81
- Pins and homing: 74, 75, 102, 104 to 107
- RC/analog: 76, 77
- Speed error limits: 109, 110
- Config write: 98
- USB serial number: 96, 97
- PWM modes and idle: 148, 149, 160, 161
- Restore defaults: 80
- User EEPROM: 252, 253 (the manual swaps the two numbers between the heading and the packet, p90)

Design the command modules so these can be added without touching the wire layer.

## 13. Testing

### 13.1 Unit tests (run in CI, no hardware)

CRC vectors (computed from the manual's reference algorithm):

| Input bytes | CRC16 |
|---|---|
| `80 00` | `0x1B98` |
| ASCII `"123456789"` | `0x31C3` |

Golden request frames, address 0x80:

| Command | Arguments | Bytes on the wire |
|---|---|---|
| 20 Reset encoders | none | `80 14 49 2D` |
| 14 Set serial timeout | 5 | `80 0E 05 48 F0` |
| 34 Duty M1 and M2 | 0, 0 | `80 22 00 00 00 00 98 17` |
| 37 Speed M1 and M2 | +1000, -1000 | `80 25 00 00 03 E8 FF FF FC 18 82 90` |
| 40 Speed + accel | accel 2000, +1000, +1000 | `80 28 00 00 07 D0 00 00 03 E8 00 00 03 E8 00 97` |
| 21 Read firmware | none | `80 15` (no CRC on reads) |

Golden response: command 24 returning 120 (12.0 V) arrives as `00 78 C8 65`. The CRC is over `80 18 00 78`.

These vectors were computed, not captured from a device. M2 confirms them against the real unit.

Also required:

- A golden vector for every command in section 8.
- Parser tests fed one byte at a time, and fed in random chunk sizes.
- Corrupted CRC, truncated response, wrong ack byte, firmware string with no terminator.
- Mock transport tests for the retry path: first attempt times out, second succeeds; verify the 10 ms gap and the input clear were requested.
- Property test: `parse(encode(x)) == x` for response-shaped types where it applies.

### 13.2 HIL tests (owner runs, at the bench)

- All HIL tests are `#[ignore]` and also check `ROBOCLAW_HIL=1`. Device path comes from `ROBOCLAW_PORT`.
- Three tiers, separate test files:
  1. **read-only**: every R command in scope. Compare values against Motion Studio on Windows where practical (voltage, temperature, firmware string, PID values).
  2. **settings**: write, read back, restore. Commands 14, 22, 23, 28, 29, 92, 93, 133, 134.
  3. **motion**: needs `ROBOCLAW_ALLOW_MOTION=1`. Duty and speed commands. Check encoder counts change in the commanded direction and that speed readback is within a stated tolerance of the setpoint.
- Fault tests: unplug USB mid-run (expect a transport error, no hang); kill the process mid-motion (expect the serial timeout to stop the motors).
- Each HIL run appends a short dated entry to `docs/hardware-notes.md`: model, firmware string, what passed, what differed from the manual.

## 14. Milestones and acceptance criteria

**M0. Bench facts.** No code beyond a scratch script.
- Owner confirms in Motion Studio: packet serial mode, address, firmware version. Section 4 table filled in.
- Done when section 4 has no TBD except QPPS.

**M1. Core codec.**
- `crc.rs`, `wire.rs`, `types.rs`, error type.
- Done when all section 13.1 tests pass, `cargo build --no-default-features` passes for a `no_std` target, and clippy is clean with the lints in section 10.

**M2. Transport, client, first contact.**
- `Transport` trait, `serialport` adapter, `RoboClaw` client, `examples/read_version.rs`.
- Run read-only HIL tier. Resolve ambiguities A1 to A4, A7 to A10.
- Done when the firmware string prints from the real unit and `docs/hardware-notes.md` records each ambiguity result.

**M3. Telemetry.**
- All section 8.1 commands. `examples/telemetry.rs` prints voltage, temperature, currents, encoders, speeds at a fixed rate.
- Done when the read-only HIL tier passes and command 73 support is known.

**M4. Open-loop motion.**
- Commands 14, 15, 32, 33, 34, the stop guard, `examples/spin.rs`.
- Done when both tracks spin both directions under the caps in section 11, the stop guard is shown to work on error and on Ctrl-C, and the kill test shows the serial timeout stopping the motors.

**M5. Closed-loop velocity.**
- Commands 28, 29, 55, 56, 35 to 40, 91 to 93. Owner measures QPPS per channel (p57) and tunes PID in Motion Studio or through the crate.
- Done when speed readback tracks setpoints within the tolerance the owner sets, in both directions, on both channels.

**M6. Remaining settings and release prep.**
- Commands 59, 99, 133 to 136, 94, 95.
- README, rustdoc on every public item, CHANGELOG, license files, CI.
- Done when `cargo publish --dry-run` passes and the owner approves the README.

Stop after each milestone and report. Do not start the next one without the owner's go-ahead.

## 15. Repository, CI, release

- License: dual `MIT OR Apache-2.0`. Include both license files.
- CI (GitHub Actions): `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test`, `cargo build --no-default-features` on a `no_std` target, `cargo doc` with warnings denied.
- No HIL in CI.
- Semantic versioning. First publish is 0.1.0 after M6. Publishing to crates.io and pushing to GitHub happen only when the owner asks.
- README sections: what it is, unofficial notice, supported hardware and firmware actually tested, safety rules, quick start, command coverage table, how to run HIL tests, how to report a mismatch with another model or firmware.
- Coverage table in the README lists every one of the 124 manual commands as supported, planned, or not planned.

## 16. Working rules for Claude Code

- Read the manual pages cited before implementing a command. If the PDF is not at `docs/vendor/`, ask for it.
- Look up current docs for every dependency before using its API.
- The owner's main language is Python. He is learning Rust. Prefer plain, readable Rust over clever generics or macros. Explain non-obvious Rust choices in short code comments.
- Do not add features, commands, or dependencies beyond this spec without asking.
- Do not delete or rewrite the owner's files or comments.
- When hardware disagrees with the manual, stop, record it, and ask before changing the design.
- Never report a milestone done with failing tests or unverified hardware claims.

## 17. Later work (out of this repo's v0.1)

- A Copper bridge crate that drives the sans-IO codec over `cu_serial::SerialIo`, with Tx channels for speed setpoints and Rx channels for telemetry.
- An embedded transport adapter for microcontroller UARTs.
- Position and buffered-move commands from section 12.
