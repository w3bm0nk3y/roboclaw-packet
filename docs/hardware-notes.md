# Hardware notes

Findings from the physical RoboClaw. This file is the record required by `SPEC.md` sections 3, 9, and 13.2.

Rules for this file:

- Only results from a real run on hardware go here. No expected or assumed values.
- Every entry has a date and says how it was observed (command output, Motion Studio screen, scope, meter).
- Cite manual page numbers. Do not copy manual prose.
- Where the hardware differs from the manual, say so explicitly in the entry.

## Unit under test

Mirror of the `SPEC.md` section 4 table. Fill in during M0.

| Item | Value | How observed | Date |
|---|---|---|---|
| RoboClaw model | 2x15A (command 21 string, USB descriptor, Motion Studio; board label not read) | Probe output, dmesg/ls, Motion Studio | 2026-12-29 |
| Firmware version string | `USB Roboclaw 2x15a v4.2.8` | Probe output (command 21) | 2026-12-29 |
| Host | Raspberry Pi 5 Model B Rev 1.0, Ubuntu 24.04.5 LTS, kernel 6.8.0-1068-raspi, Python 3.12.3 | Owner terminal output | 2026-12-29 |
| Device path | `/dev/serial/by-id/usb-Basicmicro_Inc._USB_Roboclaw_2x15A-if00` -> `/dev/ttyACM0` (cdc_acm, USB 2-2:1.0) | Owner terminal output (dmesg, ls) | 2026-12-29 |
| Control mode | Packet Serial | Legacy Motion Studio, General Settings | 2026-12-28 |
| Packet address | 128 (0x80) | Legacy Motion Studio, General Settings | 2026-12-28 |
| Motor supply voltage | ToolkitRC AC adapter (switching supply), rated 19.5 V 9.23 A output. Motion Studio reads 19.9 V. Multimeter reading not yet recorded. No battery, no voltage clamp. | Owner statement; legacy Motion Studio | 2026-12-28 |
| Encoder counts, QPPS per channel | TBD | | |

## Manual ambiguities (SPEC.md section 9)

State is one of: open, confirmed (working assumption holds), differs (hardware disagrees with the working assumption).

| ID | Commands | State | Result on hardware | Date |
|---|---|---|---|---|
| A1 | 90 | open | | |
| A2 | 18, 19, 30, 31 | open | | |
| A3 | 49 | open | | |
| A4 | 73 | open | | |
| A5 | 98, 99 | open | | |
| A6 | 97, 161 | open (out of v0.1 scope, note only) | | |
| A7 | 21 | partly confirmed | String 'USB Roboclaw 2x15a v4.2.8' + LF + NUL = 27 bytes, well under 48; then 2 CRC bytes, CRC over address, command and all 27 bytes matched (B162). No extra bytes after. Behavior at the 48-byte cap not observable on this unit | 2026-12-29 |
| A8 | 24, 25, 82, 83, 100, 101 | partly confirmed (24, 25) | Cmd 24 raw 0x00C8 = 20.0 V, cmd 25 raw 0x0015 = 2.1 V: 2 bytes, big-endian, tenths of a volt, consistent with Motion Studio (19.9 V, 2.0 to 2.3 V). Signedness not distinguishable at these values. 82, 83, 100, 101 not probed | 2026-12-29 |
| A9 | all write commands | open | | |
| A10 | all in-scope commands | open; applies: unit runs 4.2.8, older than the manual's 4.3.0 | | |

## Golden vector confirmation

The byte vectors in `SPEC.md` section 13.1 were computed, not captured. M2 confirms them against the unit.

| Vector | State | Date |
|---|---|---|
| Request frames accepted by the unit (0xFF ack) | open | |
| Response CRC computed over address, command, data | confirmed for reads 21, 24, 25: requests sent as `[addr, cmd]` with no CRC, responses ended in CRC16 over addr + cmd + data (B162, 6FBE, 425E) | 2026-12-29 |

## Timing measurements

Read timeout tuning (SPEC.md section 10). Record link type, command, and measured round-trip times.

| Date | Link | Command | Samples | Min | Median | Max | Notes |
|---|---|---|---|---|---|---|---|

## Supported command set on this firmware

Filled in by the A10 probe. One row per in-scope command that does not behave as documented. Commands not listed here behaved as the manual describes.

| Cmd | Observed behavior | Date |
|---|---|---|

## HIL run log

Newest entry first. One short entry per bench run: date, model, firmware string, tiers run, what passed, what differed from the manual.

### 2026-12-29, M0 probe on the Pi (owner terminal output)

- `ls -lL` on the by-id path: `crw-rw---- root dialout 166, 0`. User is in `dialout`.
- `python3 scratch/m0_identity.py --port /dev/serial/by-id/usb-Basicmicro_Inc._USB_Roboclaw_2x15A-if00`, address 0x80, USB CDC. Overall ALL OK.
- Cmd 21: sent `80 15`. Received `55 53 42 20 52 6F 62 6F 63 6C 61 77 20 32 78 31 35 61 20 76 34 2E 32 2E 38 0A 00 B1 62` (29 bytes, 1.1 ms). String `USB Roboclaw 2x15a v4.2.8`, 27 bytes including LF NUL. CRC B162 ok.
- Cmd 24: sent `80 18`. Received `00 C8 6F BE` (0.6 ms). 200 = 20.0 V. CRC ok.
- Cmd 25: sent `80 19`. Received `00 15 42 5E` (0.8 ms). 21 = 2.1 V. CRC ok.
- No extra bytes after any response.
- Round trips 0.6 to 1.1 ms over USB, single samples. Not yet a timing measurement for SPEC 10.
- CRCs recomputed offline from the pasted bytes: all three match.
- Firmware string differs from the manual's example format (p70 shows `RoboClaw 10.2A v4.1.11`): this unit prefixes `USB `. Parsers must not assume the string starts with `RoboClaw`.

### 2026-12-29, Pi USB enumeration (owner terminal output)

- `dmesg`: `cdc_acm 2-2:1.0: ttyACM0: USB ACM device` (seen at 146.5 s and again at 362.6 s, consistent with a replug).
- `/dev/serial/by-id/usb-Basicmicro_Inc._USB_Roboclaw_2x15A-if00 -> ../../ttyACM0`. The USB descriptor names the model as Roboclaw 2x15A, matching Motion Studio.
- User `marcos-admin` is in `dialout`. Device node permissions not yet listed (the `ls -lL` was run on a wrong path).
- ModemManager was stopped with `sudo systemctl stop ModemManager` before the check, then reported `inactive`. Whether it was running before is not recorded. A stop does not survive a reboot.
- Host: Raspberry Pi 5 Model B Rev 1.0, Ubuntu 24.04.5 LTS, kernel 6.8.0-1068-raspi, Python 3.12.3.

### 2026-12-28, 4S battery available (owner statement)

- Owner has a small 4S LiPo battery normally used with this setup. Capacity and C rating not recorded.
- A battery absorbs regenerative energy, which addresses the power-supply concern in the entry below (Rev 5.6 p10; R6 p11).
- Rev 5.6 p37: the 4 Cell battery cutoff preset cuts off at 12 V. Auto detect samples the voltage at power up or reset and needs a properly charged battery (p38). The unit is currently set to Use User Settings with Min Main Battery 6.0, which does not protect a 4S pack.
- Not yet recorded: whether the battery replaces the adapter or runs in parallel with it, and the battery's voltage under Motion Studio and a meter.

### 2026-12-28, main supply (owner statement)

- Main power is a ToolkitRC AC adapter, rated output 19.5 V 9.23 A. Not a battery.
- Rev 5.6 on power supplies: most switching supplies cannot absorb regenerative energy and may drop out, leaving the controller in an unsafe state (p10). Voltage limits only protect the supply; a voltage clamp circuit is required when a power supply is the main source (p38, p46, p47). R6 p11 and p34 say the same, and name a battery in parallel as the other option.
- Current settings do not follow that guidance: Min Main Battery 6.0, Max Main Battery 24.1 (auto), no clamp configured (S4, S5, CTRL1, CTRL2 all disabled). Rev 5.6 p38 suggests limits about 2 V below and above the supply voltage.
- Adapter current 9.23 A is below the configured Max Current of 30.0 A per motor.
- No separate logic supply (logic reads 2.0 to 2.3 V). Rev 5.6 p9 warns of brownouts under heavy load without a logic battery.
- Read-only work (M0 to M3) is unaffected. Motion (M4, M5) needs the owner's decision on regen handling first.

### 2026-12-28, legacy Motion Studio, all settings screens (owner screenshots)

Baseline of the unit's stored settings before any crate code touched it. Settings tests restore to these values (SPEC 11.6).

- Device Status: Model 2x15a, Version 4.2.8, Firmware Available 4.2.8. Main Battery 19.9 V, Logic Battery 2.3 V. Temperature1 26.5 to 26.6, Temperature2 26.5 to 26.6. Amps, encoders, speeds 0. All indicators green.
- Setup: Control Mode Packet Serial. Swap Mode/Lipo buttons, Swap Encoder Channels, Multi-Unit Mode, USB to TTL Relay Mode all off. USB Serial Number empty.
- Serial: Packet Serial Address 128. Baudrate 38400. Timeout 0.0 s (serial timeout disabled).
- Battery: Autodetect Max Main Battery Plus on, 2.0 V. Battery Cutoff: Use User Settings. Max Main Battery 24.1 (greyed, auto). Min Main Battery 6.0. Main Battery Offset 0.0. Max Logic Battery 34.0. Min Logic Battery 5.5. Logic Battery Offset 0.0.
- RC/Analog options: all greyed (not applicable in Packet Serial). Fwd/Rev deadband 2.4 %, Fwd/Rev max 100.0 % on S1 and S2.
- Motors (M1 / M2 identical): Reverse off. PWM Mode Inductive Load. Max Current 30.0 A. Max Regen -30.0. Idle Delay 1.0. Idle Mode Free Wheeling. Default Speed 100.0 %. Default Accel 2000.0. Default Decel 2000.0.
- I/O: Encoder 1 and 2 Mode Quadrature, not inverted. S3 Mode Default. S4 and S5 Disabled (duty 20.0 %, timeout 10.0). CTRL1 and CTRL2 Mode Disabled, value 0.0.
- Velocity Settings (M1 / M2): P, I, D all 0.00000. QPPS 0. Error Limit 0.
- Position Settings (M1 / M2): velocity P, I, D 0, QPPS 0. Position P, I, D 0. Max I 0, Deadzone 0, Min Pos 0, Max Pos 0, Error Limit 0.
- Observations:
  - This unit has CTRL1/CTRL2 output settings. That supports Rev 5.6's reading of cmds 100 and 103 as CTRL writes on this hardware (A13). Not yet probed.
  - Motion Studio 4.2.8-era exposes a serial Timeout setting, so the firmware has a serial timeout feature. Whether it is reachable through cmds 14/15 is still unprobed (A11).
  - Velocity PID and QPPS are all zero, unlike the defaults Rev 5.6 p89 lists (QPPS 44000, P 0x00010000). Closed-loop speed commands (35 to 40) are not meaningful until QPPS is measured and PID tuned (M5).
  - Serial timeout is currently disabled. Motors would not stop on host loss until a timeout is set (SPEC 11.2).

### 2026-12-28, legacy Motion Studio, connected (owner screenshot)

- Legacy Motion Studio connected (button reads Disconnect Selected Unit). Link shows 239.85 Kbps.
- Model 2x15a. Version 4.2.8. Firmware Version 4.2.8, Firmware Available 4.2.8: legacy Motion Studio offers nothing newer for this unit.
- Main Battery 19.9 V. Logic Battery 2.0 V (Logic Battery Low indicator green). Whether a separate logic supply is wired is not recorded; guess: none.
- Temperature1 24.3, Temperature2 24.4. The unit reports a second temperature (relevant to command 83, "supported units only").
- Motors idle: M1/M2 Amps 0, Encoders 0, Speeds 0. All status indicators green.
- Consequence: the firmware line available for this hardware stops at 4.2.8, below the manual's 4.3.0. Ambiguity A10 covers every in-scope command.
- Control mode and packet address: not yet read (General Settings).

### 2026-12-28, Motion Studio, firmware update attempt (owner screenshot)

- Clicked Update with Firmware Available 4.4.9. Motion Studio refused with a "Device Compatibility" dialog: the device `RC15AV5D32KULDR` is not compatible with this version of Motion Studio. The dialog points to a legacy version of Motion Studio on basicmicro.com.
- Firmware Version still shows 4.2.8 and the Progress bar is empty, so the update appears not to have started. Confirm with command 21 on the Pi.
- The unit still was not connected (General Settings greyed out). Whether this Motion Studio version can connect to it at all is not yet known.
- Consequence: the current Motion Studio cannot move this unit into the manual's documented range (4.3.0 and newer). Whether any firmware at or above 4.3.0 exists for this hardware is unknown.

### 2026-12-27, Motion Studio, first look (owner screenshot)

- Windows PC, Motion Studio. Device list entry: `Roboclaw 2x15a (COM5) (128)`.
- Unit listed but not yet connected (Connect Selected Unit not yet clicked): monitored fields blank, General Settings greyed out. The green status indicators therefore say nothing yet.
- Firmware Version 4.2.8. Firmware Available 4.4.9. Not updated.
- 4.2.8 is older than the manual's stated range ("Firmware 4.3.0 and Newer", p1). SPEC section 4 and ambiguity A10 apply.
- The `(128)` in the device list matches the packet address shown the same way in the manual's screenshots (p19). Inferred from the screenshot format only; packet address stays TBD until read in General Settings.
