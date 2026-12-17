"""
The R40 ham firmware (r40/, notes/r40-firmware.md) on moppe-emu's R40
emulator.  The module builds r40/build/r40.bin with `make -C r40` when
the H8/500 toolchain is built (tools/h8500/lcc/build.sh); without the
toolchain it uses an existing image, or skips.
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(ROOT, "emu", "python"))

from r40emu import Radio  # noqa: E402

ROM = os.path.join(ROOT, "r40", "build", "r40.bin")
MAP = os.path.join(ROOT, "r40", "build", "r40.map")
RCC = os.path.join(ROOT, "reference", "toolchain", "lcc", "build", "rcc")


def setUpModule():
    if os.path.exists(RCC):
        p = subprocess.run(["make", "-s", "-C", os.path.join(ROOT, "r40")],
                           capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError("make -C r40 failed:\n" + p.stdout + p.stderr)
    elif not os.path.exists(ROM):
        raise unittest.SkipTest("no H8/500 toolchain and no r40/build/r40.bin")


def faults(r):
    return [e for e in r.events if e[1] in ("ILLEGAL", "EXC")]


def symbol(name):
    """a C function's address from the map (COFF drops the underscore)"""
    with open(MAP) as f:
        m = re.search(r"^\s+0x([0-9a-f]+)\s+%s$" % name, f.read(), re.M)
    return int(m.group(1), 16)


def booted():
    r = Radio(ROM)
    r.run(1.0)
    return r


class Boot(unittest.TestCase):
    def test_hello(self):
        # the top row's gaps (cells 2, 9, ...) are skipped: the frequency
        # reads back whole only if the firmware maps them as display() does
        r = Radio(ROM)
        r.run(1.5)
        self.assertEqual(r.display()[:2], ["433.50000", "Vol 3         12.50k"])
        self.assertEqual(faults(r), [])

    def test_watchdog_kept(self):
        # a watchdog NMI would restart the firmware (and reload the PLLs)
        r = Radio(ROM)
        r.run(10.5)
        self.assertEqual(r.pll(0)[4], 2)                 # reference + N/A, once
        self.assertEqual(r.peek(0xFFEC) & 0x60, 0x60)    # WDT: watchdog mode, on
        self.assertEqual(faults(r), [])

    def test_watchdog_bites_without_kicks(self):
        # the main loop's jsr @_wdog_kick removed: the WDT (130 ms) restarts
        # the firmware through NMI, again and again
        with open(ROM, "rb") as f:
            rom = bytearray(f.read())
        kick = symbol("wdog_kick").to_bytes(2, "big")
        i = rom.find(b"\x18" + kick, symbol("main"))
        rom[i:i + 3] = bytes(3)
        with tempfile.NamedTemporaryFile(suffix=".bin") as f:
            f.write(rom)
            f.flush()
            r = Radio(f.name)
        r.run(0.01)
        r.breakpoint(symbol("reset"))
        starts = []
        for _ in range(3):
            self.assertEqual(r.run(2.0), "break")
            starts.append(r.time())
            r.step()
        self.assertLess(starts[-1], 2.0)

    def test_latches_and_lcd_set_up(self):
        r = Radio(ROM)
        r.run(0.5)
        self.assertEqual(r.out(0), 0x05)
        self.assertEqual(r.out(1) & 1, 0)                 # TX off
        first = r.i2c_log()[0][1]
        self.assertEqual(first, bytes([0x78, 0xD7, 0x7C]))


# key codes (r40/keypad.h)
CODES = {"OK": 0x80, "CLR": 0x81, "FNC": 0x82, "RCL": 0x83, "UP": 0x84, "DOWN": 0x85}
CODES.update({c: ord(c) for c in "0123456789*#"})



class Headless(unittest.TestCase):
    def test_runs_without_head(self):
        # control head unplugged (its devices NACK; /INT up or stuck low):
        # no power-off, the squelch still follows AN1 and PTT transmits
        for mode in (1, 2):
            r = booted()
            r.head_unplugged(mode)
            r.run(2)
            self.assertEqual(r.sreg(0) & 0x02, 0x02)      # noise: muted
            r.set_adc(1, 0)
            r.run(1)
            self.assertEqual(r.sreg(0) & 0x06, 0)         # open, not off
            r.ptt(True)
            r.run(1)
            self.assertEqual((r.out(1) & 1, r.pll(1)[-1]), (1, 433.5e6))
            r.ptt(False)
            r.run(10)
            self.assertNotIn("POWEROFF", [e[1] for e in r.events])
            self.assertEqual(faults(r), [])

class Keypad(unittest.TestCase):
    def test_every_known_key_while_held(self):
        r = booted()
        at = symbol("key_down")
        for k, code in CODES.items():
            r.key(k, True)
            r.run(0.15)
            self.assertEqual(r.peek(at), code, k)
            r.key(k, False)
            r.run(0.15)
            self.assertEqual(r.peek(at), 0, k)
        self.assertEqual(faults(r), [])

    def test_digits_long_and_quick_presses(self):
        r = booted()
        r.press("4", hold=1.0)
        for k in "3950625":
            r.press(k, hold=0.05, gap=0.05)
        r.run(0.3)
        self.assertEqual(r.display()[0], "439.50625")
        r.press("CLR")
        self.assertEqual(r.display()[0], "439.5062_")


class Vfo(unittest.TestCase):
    def test_boot_frequency_and_synthesizers(self):
        # the Nokia firmware's words for 433.500 MHz simplex: RX 598/16
        # (478.5 MHz, 45 MHz IF), TX parked 541/122 (+62.5 kHz)
        r = booted()
        self.assertEqual(r.pll(0)[:4], (1024, 0, 598, 16))
        self.assertEqual(r.pll(1)[:4], (1024, 0, 541, 122))

    def test_entry(self):
        r = booted()
        r.type("4381")
        self.assertEqual(r.display()[0], "438.1____")
        r.press("OK")
        self.assertEqual(r.display()[0], "438.10000")
        self.assertEqual((r.pll(0)[-1], r.pll(1)[-1]), (483.1e6, 438.1625e6))
        r.type("43350627")                      # down to the 6.25 kHz raster
        r.press("OK")
        self.assertEqual(r.display()[0], "433.50625")
        r.type("999")                           # out of range: ignored
        r.press("OK")
        self.assertEqual(r.display()[0], "433.50625")

    def test_steps(self):
        r = booted()
        r.press("UP")
        r.press("UP")
        self.assertEqual(r.display()[0], "433.52500")
        r.press("DOWN")
        self.assertEqual(r.display()[0], "433.51250")
        self.assertEqual(r.pll(0)[-1], 478.5125e6)
        self.assertEqual(r.display()[1][14:], "12.50k")

    def test_squelch(self):
        # noise (AN1) below the level opens: RX audio on, amplifier on
        r = booted()
        self.assertEqual((r.sreg(0), r.sreg(1) & 0x08), (0x0B, 0))
        r.set_adc(1, 100)
        r.set_adc(0, 800)
        r.run(0.2)
        self.assertEqual((r.sreg(0), r.sreg(1) & 0x08), (0x09, 0x08))
        self.assertEqual(r.display()[2], "BUSY                 200")
        r.set_adc(1, 490)                       # inside the hysteresis
        r.run(0.2)
        self.assertEqual(r.sreg(0), 0x09)
        r.set_adc(1, 900)
        r.run(0.2)
        self.assertEqual((r.sreg(0), r.sreg(1) & 0x08), (0x0B, 0))
        self.assertEqual(r.display()[2].strip(), "200")

    def test_volume_is_fnc_up_down(self):
        r = booted()
        self.assertEqual(r.sreg(1), 0x30)
        r.press("FNC")
        self.assertEqual(r.display()[0][-1], "F")
        r.press("UP")
        r.press("FNC")
        r.press("UP")
        self.assertEqual((r.display()[1][:5], r.sreg(1)), ("Vol 5", 0x50))
        r.press("FNC")
        r.press("DOWN")
        self.assertEqual((r.display()[1][:5], r.sreg(1)), ("Vol 4", 0x40))
        self.assertEqual(r.display()[0], "433.50000")


class Tx(unittest.TestCase):
    def test_ptt_sequence(self):
        # the Nokia firmware's order: deviation bits, DAC, TX synthesizer
        # to f, TX ON, microphone on; release: mic off, TX OFF, parked
        r = booted()
        r.take_events()
        r.ptt(True)
        r.run(0.3)
        ev = [(k, a) for _, k, a in r.take_events() if k in ("SR", "DAC", "SYNTH", "TX_ON")]
        order = [k for k, _ in ev]
        self.assertLess(order.index("DAC"), order.index("SYNTH"))
        self.assertLess(order.index("SYNTH"), order.index("TX_ON"))
        self.assertEqual(ev[0], ("SR", 2 << 8 | 0x07))               # IC41: deviation 7 (no NV: Nokia's cold start)
        self.assertEqual(ev[-1], ("SR", 0 << 8 | 0x0A))              # IC39: mic on
        self.assertEqual((r.pll(1)[-1], r.out(1) & 1), (433.5e6, 1))
        self.assertEqual(r.display()[2][:4], "TX  ")
        r.ptt(False)
        r.run(0.3)
        self.assertEqual((r.pll(1)[-1], r.out(1) & 1), (433.5625e6, 0))
        self.assertEqual([r.sreg(i) for i in range(3)], [0x0B, 0x30, 0x07])
        self.assertEqual(r.display()[2][:4], "    ")
        self.assertEqual(faults(r), [])

    def test_tuning_during_tx(self):
        r = booted()
        r.ptt(True)
        r.run(0.2)
        r.press("UP")
        self.assertEqual((r.pll(0)[-1], r.pll(1)[-1]), (478.5e6, 433.5e6))
        r.ptt(False)
        r.run(0.2)
        self.assertEqual((r.pll(0)[-1], r.pll(1)[-1]), (478.5125e6, 433.575e6))

    def test_squelch_closed_after_tx(self):
        r = booted()
        r.set_adc(1, 100)
        r.run(0.2)
        r.ptt(True)
        r.run(0.2)
        self.assertEqual(r.sreg(0) & 0x02, 0x02)       # RX audio muted in TX
        r.ptt(False)
        r.run(0.2)
        self.assertEqual(r.sreg(0), 0x09)              # open again (signal)


def fnc(r, key):
    r.press("FNC")
    r.press(key)


class Duplex(unittest.TestCase):
    def test_minus_plus_simplex(self):
        r = booted()
        r.type("4387")
        r.press("OK")
        fnc(r, "#")
        self.assertEqual(r.display()[0], "438.70000 -")
        self.assertEqual((r.pll(0)[-1], r.pll(1)[-1]), (483.7e6, 431.1625e6))
        r.ptt(True)
        r.run(0.2)
        self.assertEqual(r.display()[0], "431.10000 -")       # TX frequency
        self.assertEqual(r.pll(1)[-1], 431.1e6)
        r.ptt(False)
        r.run(0.2)
        self.assertEqual(r.display()[0], "438.70000 -")
        fnc(r, "#")
        self.assertEqual(r.display()[0], "438.70000 +")
        self.assertEqual(r.pll(1)[-1], 446.3625e6)
        fnc(r, "#")
        self.assertEqual(r.display()[0], "438.70000")
        self.assertEqual(r.pll(1)[-1], 438.7625e6)

    def test_reverse_and_shift_entry(self):
        r = booted()
        r.type("4387")
        r.press("OK")
        fnc(r, "#")
        fnc(r, "*")
        r.type("5000")
        self.assertEqual(r.display()[0], "Shift 5000_ kHz")
        r.press("OK")
        fnc(r, "0")                             # listen on the input
        self.assertEqual(r.display()[0], "433.70000 -R")
        self.assertEqual((r.pll(0)[-1], r.pll(1)[-1]), (478.7e6, 438.7625e6))
        r2 = Radio(ROM, nv=r.nv())              # all of it kept
        r2.run(1.0)
        self.assertEqual(r2.display()[0], "433.70000 -R")

    def test_tx_locked_outside_the_band(self):
        r = booted()
        r.type("4450")
        r.press("OK")
        r.take_events()
        r.ptt(True)
        r.run(0.3)
        self.assertEqual(r.display()[2][:4], "LOCK")
        self.assertEqual((r.out(1) & 1, r.take_events("TX_ON")), (0, []))
        r.ptt(False)
        r.run(0.3)
        self.assertEqual(r.display()[2][:4], "    ")


class Memories(unittest.TestCase):
    def store(self, r, n):
        r.press("FNC")
        r.press("RCL")
        self.assertEqual(r.display()[0], "Store _")
        r.type(n)

    def test_store_recall_step(self):
        r = booted()
        r.press("RCL")                          # no memories: stays on VFO
        self.assertEqual(r.display()[0], "433.50000")
        for n, f in (("05", "4331"), ("12", "4387"), ("40", "4395")):
            r.type(f)
            r.press("OK")
            if n == "12":
                fnc(r, "#")
            self.store(r, n)
            self.assertEqual(r.display()[0][:9], f[:3] + "." + f[3:] + "0000")
        self.assertEqual(r.display()[0], "439.50000 -")       # still the VFO
        r.press("RCL")                          # the first stored one
        self.assertEqual(r.display()[0], "433.10000     M05")
        r.press("UP")
        self.assertEqual(r.display()[0], "438.70000 -   M12")
        self.assertEqual(r.pll(1)[-1], 431.1625e6)
        r.press("UP")
        self.assertEqual(r.display()[0], "439.50000 -   M40")
        r.press("UP")                           # wraps
        self.assertEqual(r.display()[0], "433.10000     M05")
        r.press("DOWN")
        self.assertEqual(r.display()[0], "439.50000 -   M40")
        r.type("1")
        self.assertEqual(r.display()[0], "M1_")
        r.type("2")
        self.assertEqual(r.display()[0], "438.70000 -   M12")
        r.type("33")                            # empty: no change
        self.assertEqual(r.display()[0], "438.70000 -   M12")
        r.press("RCL")                          # back to the VFO as it was
        self.assertEqual(r.display()[0], "439.50000 -")
        r.press("RCL")                          # and to the last memory
        self.assertEqual(r.display()[0], "438.70000 -   M12")

    def test_memory_changes_do_not_touch_the_vfo(self):
        r = booted()
        r.type("4387")
        r.press("OK")
        self.store(r, "07")
        r.press("RCL")
        fnc(r, "#")                             # duplex on the channel only
        self.assertEqual(r.display()[0], "438.70000 -   M07")
        r.press("RCL")
        self.assertEqual(r.display()[0], "438.70000")
        r.press("RCL")                          # recalled as stored
        self.assertEqual(r.display()[0], "438.70000     M07")
        fnc(r, "#")
        self.store(r, "08")                     # store in memory mode: to 08
        self.assertEqual(r.display()[0], "438.70000 -   M08")

    def test_memories_survive_power_off(self):
        r = booted()
        r.type("4387")
        r.press("OK")
        fnc(r, "#")
        fnc(r, "0")
        self.store(r, "99")
        r.press("RCL")
        r2 = Radio(ROM, nv=r.nv())
        r2.run(1.0)
        self.assertEqual(r2.display()[0], "431.10000 -R  M99")
        self.assertEqual((r2.pll(0)[-1], r2.pll(1)[-1]), (476.1e6, 438.7625e6))
        self.assertEqual(faults(r2), [])


def run_with_signals(r, seconds, busy_mhz):
    """run in 5 ms slices with the noise input low (a signal) while the
    receiver is on one of busy_mhz"""
    busy = {round((f + 45) * 1e6) for f in busy_mhz}
    t = 0.0
    while t < seconds:
        on = round(r.pll(0)[-1]) in busy
        r.set_adc(1, 100 if on else 900)
        r.run(0.005)
        t += 0.005


class Scan(unittest.TestCase):
    def test_vfo_scan_stops_and_resumes(self):
        r = booted()
        fnc(r, "9")
        run_with_signals(r, 1.5, [433.600])
        self.assertEqual(r.display()[0], "433.60000")
        self.assertEqual(r.display()[2][:4], "BUSY")
        run_with_signals(r, 1.5, [])            # gone: held 2 s, then on
        self.assertEqual(r.display()[0], "433.60000")
        self.assertEqual(r.display()[2][:4], "SCAN")
        run_with_signals(r, 1.0, [])
        self.assertNotEqual(r.display()[0], "433.60000")
        r.press("OK")                           # any key ends it
        f = r.display()[0]
        run_with_signals(r, 0.5, [])
        self.assertEqual((r.display()[0], r.display()[2][:4]), (f, "    "))

    def test_vfo_scan_wraps_in_the_band(self):
        r = booted()
        r.type("43995")
        r.press("OK")
        fnc(r, "9")
        run_with_signals(r, 1.0, [430.025])
        self.assertEqual(r.display()[0], "430.02500")

    def test_memory_scan_and_ptt(self):
        r = booted()
        for n, f in (("01", "4331"), ("02", "4387"), ("03", "4395")):
            r.type(f)
            r.press("OK")
            r.press("FNC")
            r.press("RCL")
            r.type(n)
        r.press("RCL")
        fnc(r, "9")
        run_with_signals(r, 1.0, [439.5])
        self.assertEqual(r.display()[0], "439.50000     M03")
        r.ptt(True)                             # PTT ends the scan
        r.run(0.2)
        r.ptt(False)
        run_with_signals(r, 3.0, [])
        self.assertEqual((r.display()[0], r.display()[2][:4]), ("439.50000     M03", "    "))


def menu(r, item, ups=0, downs=0):
    """FNC OK, OK to item (0 squelch, 1 tone, 2 time-out, 3 beep, 4 TX
    power, 5 RX tune, 6 RX self-cal, 7 band), UP / DOWN, CLR"""
    fnc(r, "OK")
    for _ in range(item):
        r.press("OK")
    for _ in range(ups):
        r.press("UP")
    for _ in range(downs):
        r.press("DOWN")
    shown = r.display()[:2]
    r.press("CLR")
    return shown


class Settings(unittest.TestCase):
    def test_squelch_levels(self):
        # "cal": Nokia's levels, here (no NV) its defaults 133 / 136 x 4:
        # opens below 532, closes above 547
        r = booted()
        self.assertEqual(menu(r, 0), ["Squelch", "cal"])
        for an1, audio in ((535, 0x0B), (528, 0x09), (547, 0x09), (548, 0x0B)):
            r.set_adc(1, an1)
            r.run(0.2)
            self.assertEqual(r.sreg(0), audio, an1)
        r.set_adc(1, 530)                       # level 3 opens below 540
        self.assertEqual(menu(r, 0, downs=7), ["Squelch", "3"])
        r.run(0.2)
        self.assertEqual(r.sreg(0), 0x09)
        menu(r, 0, downs=3)                     # 0: always open
        r.set_adc(1, 1023)
        r.run(0.2)
        self.assertEqual(r.sreg(0), 0x09)

    def test_time_out(self):
        r = booted()
        self.assertEqual(menu(r, 2, ups=1), ["Time-out", "30 s"])
        r.ptt(True)
        r.run(29.0)
        self.assertEqual(r.out(1) & 1, 1)
        r.run(1.5)
        self.assertEqual((r.out(1) & 1, r.display()[2][:4]), (0, "TOT "))
        self.assertEqual(r.pll(1)[-1], 433.5625e6)
        r.run(2.0)                              # still held: stays off
        self.assertEqual(r.out(1) & 1, 0)
        r.ptt(False)
        r.run(0.2)
        r.ptt(True)
        r.run(0.2)
        self.assertEqual(r.out(1) & 1, 1)

    def test_beep_off(self):
        r = booted()
        self.assertEqual(menu(r, 3, ups=1), ["Beep", "off"])
        r.run(0.3)
        r.key("5", True)
        on = False
        for _ in range(100):
            r.run(0.001)
            on |= r.peek(0xFFD0) != 0
        r.key("5", False)
        self.assertFalse(on)

    def test_power_trim_and_persistence(self):
        # no NV: Nokia's D-band defaults; 433.5 MHz is RFC band 33 (0x1E),
        # TX power band 4 (mid 0x1D, high 0x29); DAC order RFC, TPC
        r = booted()
        self.assertEqual(r.dac(), [30, 29, 30, 29])
        self.assertEqual(menu(r, 4), ["TX power", "mid"])
        self.assertEqual(menu(r, 4, ups=1), ["TX power", "high"])
        self.assertEqual(menu(r, 5, downs=2), ["RX tune", "-2 (28)"])
        self.assertEqual(r.dac(), [28, 41, 28, 41])
        r.ptt(True)
        r.run(0.2)
        self.assertEqual(r.dac(), [28, 41, 28, 41])
        r.ptt(False)
        r.run(0.2)
        r.type("441")                           # RFC band 41 (0x22), TX band 5
        r.press("OK")
        self.assertEqual(r.dac(), [32, 42, 32, 42])
        menu(r, 0, downs=2)
        r2 = Radio(ROM, nv=r.nv())
        r2.run(1.0)
        self.assertEqual(r2.dac(), [32, 42, 32, 42])
        self.assertEqual(menu(r2, 0), ["Squelch", "8"])


def tone_hz(r, seconds):
    n0, t0 = r.tmo_rises(), r.time()
    r.run(seconds)
    return (r.tmo_rises() - n0) / (r.time() - t0)


def nokia_nv(copies=(0x0000, 0x2000), sq=(0x80, 0x7C), band=0x80, ch0=64000):
    """Nokia's calibration block (cal.c) in the P9.2 = 1 half, which
    nv() shows first: RFC = MHz above the 0-channel (400 MHz; ch0 in
    6.25 kHz units), TPC = 16 x level + band, deviation = MHz mod 16;
    band 0x80 = D (70 cm), 0x40 = C (2 m: ch0 22080 = 138 MHz)"""
    blk = bytearray(0x12C)
    blk[0x63] = band
    blk[0x64:0x68] = ch0.to_bytes(4, "big")
    blk[0x6C], blk[0x6D] = sq
    blk[0x74:0x92] = bytes(16 * lv + k for lv in range(3) for k in range(10))
    blk[0x92:0xD9] = bytes(i % 16 for i in range(71))
    blk[0xD9:0x120] = bytes(range(71))
    blk[0x12B] = ~sum(blk[:0x12B]) & 0xFF
    nv = bytearray(0x8000)
    for c in copies:
        nv[c:c + 0x12C] = blk
    return nv


class Calibration(unittest.TestCase):
    def test_tables_follow_the_frequencies(self):
        r = Radio(ROM, nv=nokia_nv())
        r.run(1.0)
        self.assertEqual(r.dac(), [33, 0x14, 33, 0x14])     # RFC 433, mid band 4
        for keys, rfc, tpc in (("4349875", 34, 0x14), ("435", 35, 0x15)):
            r.type(keys)
            r.press("OK")
            self.assertEqual(r.dac(), [rfc, tpc, rfc, tpc], keys)
        r.type("4387")                          # RX 438.7, TX 431.1 MHz
        r.press("OK")
        fnc(r, "#")
        self.assertEqual(r.dac(), [38, 0x14, 38, 0x14])     # TX band 4
        r.ptt(True)
        r.run(0.2)
        self.assertEqual(r.sreg(2) & 0x0F, 31 % 16)          # deviation, TX MHz
        r.ptt(False)
        r.run(0.2)
        self.assertEqual(r.sreg(2), 0x07)
        self.assertEqual(menu(r, 4, downs=1), ["TX power", "low"])
        self.assertEqual(r.dac(), [38, 0x04, 38, 0x04])
        self.assertEqual(r.nv()[:0x4000], bytes(nokia_nv()[:0x4000]))  # read only

    def test_second_copy_then_defaults(self):
        nv = nokia_nv()
        nv[0x10] ^= 1                           # first copy's checksum fails
        r = Radio(ROM, nv=nv)
        r.run(1.0)
        self.assertEqual(r.dac(), [33, 0x14, 33, 0x14])
        nv[0x2010] ^= 1                         # both: D-band defaults
        r = Radio(ROM, nv=nv)
        r.run(1.0)
        self.assertEqual(r.dac(), [30, 29, 30, 29])

    def test_squelch_levels(self):
        # open below the lower level, close above the higher, whichever
        # of 0x6C / 0x6D holds it
        for sq in ((0x80, 0x7C), (0x7C, 0x80)):
            r = Radio(ROM, nv=nokia_nv(sq=sq))
            r.run(1.0)
            for an1, audio in ((500, 0x0B), (495, 0x09), (515, 0x09), (516, 0x0B)):
                r.set_adc(1, an1)
                r.run(0.2)
                self.assertEqual(r.sreg(0), audio, (sq, an1))

    def test_nokia_service_mode_image(self):
        # the NV RAM Nokia's own service mode writes (emu/python/r40nv.py:
        # 190002 defaults committed, squelch 121 / 118)
        sys.path.insert(0, os.path.join(ROOT, "emu", "tests", "r40"))
        import roms
        import r40nv
        try:
            nv = r40nv.default_nv(roms.rom())
        except roms.Unavailable as e:
            self.skipTest(str(e))
        r = Radio(ROM, nv=nv)
        r.run(1.0)
        self.assertEqual(r.dac(), [30, 29, 30, 29])
        for an1, audio in ((475, 0x0B), (471, 0x09), (487, 0x09), (488, 0x0B)):
            r.set_adc(1, an1)
            r.run(0.2)
            self.assertEqual(r.sreg(0), audio, an1)


class SelfCal(unittest.TestCase):
    # the emulator's front end: RSSI peaks where RFC = MHz above 400 - 5,
    # not where Nokia's table (nokia_nv: MHz above 400) puts it
    OPT = [max(0, i - 5) for i in range(71)]

    def radio(self, nv=None):
        r = Radio(ROM, nv=nokia_nv() if nv is None else nv)
        r.set_rf_opt(self.OPT)
        r.run(1.0)
        return r

    def start(self, r):
        fnc(r, "OK")
        for _ in range(6):
            r.press("OK")
        self.assertEqual(r.display()[:2], ["RX self-cal", "Nokia"])
        r.press("UP")

    def test_sweep_interpolation_and_persistence(self):
        r = self.radio()
        self.assertEqual(r.dac()[2], 33)                    # Nokia's, 433.5
        self.start(r)
        r.run(1.0)
        self.assertEqual(r.display()[0], "RX self-cal")
        r.run(14.0)
        self.assertEqual(r.display()[:2], ["RX self-cal", "own"])
        r.press("CLR")
        self.assertEqual((r.display()[0], r.dac()[2]), ("433.50000", 28))
        for keys, rfc in (("4372", 32), ("4309875", 25), ("440", 35), ("441", 41)):
            r.type(keys)
            r.press("OK")
            self.assertEqual(r.dac()[2], rfc, keys)       # 441: Nokia's again
        r2 = self.radio(r.nv())
        self.assertEqual(r2.dac()[2], 41)
        r2.type("4335")
        r2.press("OK")
        self.assertEqual(r2.dac()[2], 28)
        self.assertEqual(menu(r2, 6, downs=1), ["RX self-cal", "Nokia"])
        self.assertEqual(r2.dac()[2], 33)
        self.assertEqual(faults(r2), [])

    def test_2m_two_points(self):
        # 2 m: 144.5 and 146.5 MHz swept (indexes 6 and 8 above 138 MHz),
        # 145 interpolated; Nokia's table (index 7 -> 7) is not used there
        r = Radio(ROM, nv=nv_2m())
        r.set_rf_opt(self.OPT, base_mhz=138)
        r.run(1.0)
        self.start(r)
        r.run(4.0)
        self.assertEqual(r.display()[:2], ["RX self-cal", "own"])
        r.press("CLR")
        for keys, rfc in (("1445", 1), ("145", 2), ("146", 3), ("150", 12)):
            r.type(keys)
            r.press("OK")
            self.assertEqual(r.dac()[2], rfc, keys)

    def test_key_stops_it(self):
        r = self.radio()
        self.start(r)
        r.run(3.0)
        r.press("CLR")
        r.run(0.5)
        self.assertEqual(r.display()[:2], ["RX self-cal", "Nokia"])
        self.assertEqual((r.pll(0)[-1], r.dac()[2]), (478.5e6, 33))


def nv_2m():
    return nokia_nv(band=0x40, ch0=22080)


class Band2m(unittest.TestCase):
    """An RC40 (Nokia's C band): 2 m, the PLL as Nokia loads it"""

    def test_boot_and_synthesizers(self):
        # Nokia at 145.000 MHz (emulator, Cr 13.04, test 154): SW = 1
        # (64/65), RX 475/0 (190 MHz), TX parked 362/42, on PTT 362/32
        r = Radio(ROM, nv=nv_2m())
        r.run(1.0)
        self.assertEqual(r.display()[:2], ["145.50000", "Vol 3         12.50k"])
        r.type("145")
        r.press("OK")
        self.assertEqual(r.pll(0)[:4], (1024, 1, 475, 0))
        self.assertEqual(r.pll(1)[:4], (1024, 1, 362, 42))
        r.ptt(True)
        r.run(0.2)
        self.assertEqual((r.pll(1)[:4], r.out(1) & 1), ((1024, 1, 362, 32), 1))
        r.ptt(False)
        r.run(0.2)
        self.assertEqual(faults(r), [])

    def test_ranges_and_shift(self):
        r = Radio(ROM, nv=nv_2m())
        r.run(1.0)
        r.type("433")                           # outside 138-174: ignored
        r.press("OK")
        self.assertEqual(r.display()[0], "145.50000")
        fnc(r, "#")                             # duplex -: 600 kHz below
        r.ptt(True)
        r.run(0.2)
        self.assertEqual((r.display()[0], r.pll(1)[-1]), ("144.90000 -", 144.9e6))
        r.ptt(False)
        fnc(r, "#")
        fnc(r, "#")                             # simplex again
        r.type("147")                           # receives, does not transmit
        r.press("OK")
        r.ptt(True)
        r.run(0.2)
        self.assertEqual((r.display()[2][:4], r.out(1) & 1), ("LOCK", 0))
        r.ptt(False)

    def test_calibration_from_the_0_channel(self):
        # 145.5 MHz: RFC index 7 (MHz above 138), TX power band 1 (7 MHz)
        r = Radio(ROM, nv=nv_2m())
        r.run(1.0)
        self.assertEqual(r.dac(), [7, 0x11, 7, 0x11])

    def test_band_from_the_menu_without_nokia_nv(self):
        # no Nokia data: 70 cm until the menu says 2 m (kept in our NV);
        # leaving the menu restarts on the new band
        r = booted()
        self.assertEqual(menu(r, 7), ["Band", "auto (70 cm)"])
        menu(r, 7, ups=1)
        r.run(1.5)
        self.assertEqual(r.display()[0], "145.50000")
        self.assertEqual(r.pll(0)[1], 1)                 # SW = 1
        r2 = Radio(ROM, nv=r.nv())
        r2.run(1.0)
        self.assertEqual(menu(r2, 7), ["Band", "2 m"])
        self.assertEqual(faults(r2), [])

    def test_memories_of_the_other_band_hidden(self):
        r = booted()
        fnc(r, "RCL")
        r.type("01")                            # 433.500 into M01
        menu(r, 7, ups=1)                       # 2 m
        r.run(1.5)
        r.press("RCL")                          # memory mode: nothing stored
        self.assertEqual(r.display()[0][:9], "145.50000")
        menu(r, 7, ups=1)                       # 70 cm again: M01 is back
        r.run(1.5)
        r.press("RCL")
        self.assertEqual(r.display()[0], "433.50000     M01")


class Ctcss(unittest.TestCase):
    def test_tone_on_tx(self):
        # 88.5 Hz (tone 9) on TMO through the Fii switch, only in TX
        r = booted()
        self.assertEqual(menu(r, 1, ups=9), ["Tone (CTCSS)", "88.5 Hz"])
        self.assertEqual(r.display()[0], "433.50000   T")
        r.ptt(True)
        r.run(0.2)
        self.assertEqual(r.sreg(2), 0x27)                 # Fii on, deviation 7
        self.assertAlmostEqual(tone_hz(r, 5.0), 88.5, delta=0.3)
        r.ptt(False)
        r.run(0.2)
        self.assertEqual((r.sreg(2), r.peek(0xFFD0)), (0x07, 0))
        self.assertEqual(tone_hz(r, 0.5), 0)
        self.assertEqual(faults(r), [])

    def test_no_tone_by_default_and_highest_tone(self):
        r = booted()
        r.ptt(True)
        r.run(0.2)
        self.assertEqual((r.sreg(2), tone_hz(r, 0.5)), (0x07, 0))
        r.ptt(False)
        r.run(0.2)
        self.assertEqual(menu(r, 1, ups=60), ["Tone (CTCSS)", "254.1 Hz"])
        r.ptt(True)
        r.run(0.2)
        self.assertAlmostEqual(tone_hz(r, 2.0), 254.1, delta=1.0)

    def test_memory_keeps_its_tone(self):
        r = booted()
        menu(r, 1, ups=13)                      # 100.0 Hz on the VFO
        fnc(r, "RCL")
        r.type("10")
        menu(r, 1, downs=13)                    # VFO back to none
        r.press("RCL")
        self.assertEqual(r.display()[0], "433.50000   T M10")
        r.ptt(True)
        r.run(0.2)
        self.assertAlmostEqual(tone_hz(r, 3.0), 100.0, delta=0.5)


# the settings block: NV 0x83000 with P9.2 = 0, the emulator's image
# offset 0x4000 + 0x3000 (r40/nv.h)
NV_CFG = 0x7000


class Nv(unittest.TestCase):
    def test_empty_nv_gets_defaults(self):
        r = booted()
        nv = r.nv()
        self.assertEqual(nv[NV_CFG:NV_CFG + 2], b"R4")
        size = nv[NV_CFG + 3]
        words = sum(nv[NV_CFG:NV_CFG + size - 2]) + int.from_bytes(nv[NV_CFG + size - 2:NV_CFG + size], "big")
        self.assertEqual(words & 0xFFFF, 0)
        self.assertEqual(r.nv()[:0x4000], bytes(0x4000))  # Nokia's copies untouched

    def test_settings_survive_power_off(self):
        r = booted()
        r.type("4381")
        r.press("OK")
        r.press("FNC")
        r.press("UP")
        r.press("FNC")
        r.press("1")                            # step 25 kHz
        r.press("UP")
        self.assertEqual(r.display()[:2], ["438.12500", "Vol 4         25.00k"])
        r2 = Radio(ROM, nv=r.nv())
        r2.run(1.0)
        self.assertEqual(r2.display()[:2], ["438.12500", "Vol 4         25.00k"])
        self.assertEqual((r2.sreg(1), r2.pll(0)[-1]), (0x40, 483.125e6))

    def test_bad_checksum_gives_defaults(self):
        r = booted()
        r.type("4381")
        r.press("OK")
        nv = bytearray(r.nv())
        nv[NV_CFG + 6] ^= 1                     # a bit of the frequency
        r2 = Radio(ROM, nv=bytes(nv))
        r2.run(1.0)
        self.assertEqual(r2.display()[0], "433.50000")


def pwr(r, hold=0.3, gap=0.5):
    r.power_key(True)
    r.run(hold)
    r.power_key(False)
    r.run(gap)


class Power(unittest.TestCase):
    def test_key_beep(self):
        # Nokia's key beep: 8-bit timer phi/64 cleared on compare A = 89,
        # then 51; IC41 SIGN LSP and IC40 PWRAMP while it sounds
        r = booted()
        r.key("5", True)
        seen = []
        for _ in range(150):
            r.run(0.001)
            v = (r.peek(0xFFD0), r.peek(0xFFD2), r.sreg(2) >> 7, (r.sreg(1) >> 3) & 1)
            if not seen or seen[-1] != v:
                seen.append(v)
        r.key("5", False)
        tones = [(a, b) for a, b, sign, amp in seen if a and sign and amp]
        self.assertEqual(sorted(set(tones)), [(0x0A, 51), (0x0A, 89)])
        # TMO: 126 kHz / 90 = 1400 Hz, / 52 = 2423 Hz (no divider after TMO:
        # Nokia's CCIR tones come out right that way)
        self.assertEqual(seen[-1][0], 0)                    # timer stopped
        self.assertEqual((r.sreg(2), r.sreg(1)), (0x07, 0x30))

    def test_lcd_sends_only_changes(self):
        r = booted()
        n = r.i2c_count()
        r.set_adc(0, 500)                       # RSSI 75 -> 125
        r.run(0.2)
        lcd = [b for _, b in r.i2c_log(n) if b[0] == 0x78]
        self.assertEqual([len(b) for b in lcd], [4 + 15])
        self.assertEqual(r.display()[2].strip(), "125")

    def test_audio_switches_at_boot(self):
        # the Nokia firmware's receive state with the squelch closed: mic
        # and receiver audio muted, spacing gain; volume 3, amplifier off;
        # deviation bits 0111
        r = booted()
        self.assertEqual([r.sreg(i) for i in range(3)], [0x0B, 0x30, 0x07])

    def test_pwr_held_at_power_on_is_not_a_press(self):
        r = Radio(ROM, power=False)
        r.power_key(True)
        r.power(True)
        r.run(1.0)
        r.power_key(False)
        r.run(0.5)
        self.assertEqual(r.display()[0], "433.50000")
        self.assertEqual(r.take_events("POWEROFF"), [])

    def test_pwr_switches_off_and_on(self):
        # IC39 bit 2 cuts the supply; if it stays on (ignition), PWR
        # starts the firmware again
        r = booted()
        pwr(r)
        self.assertEqual(len(r.take_events("POWEROFF")), 1)
        self.assertEqual(r.sreg(0) & 0x07, 0x07)     # off, mic and audio muted
        self.assertEqual(r.display(), ["", "", ""])
        r.press("5")
        self.assertEqual(r.display(), ["", "", ""])
        pwr(r, gap=1.5)
        self.assertEqual(r.display()[0], "433.50000")
        self.assertEqual(r.sreg(0), 0x0B)
        self.assertEqual(faults(r), [])

if __name__ == "__main__":
    unittest.main()
