# Original Talkman firmware on an emulated NMT network

Goal: run the original Nokia NMT-450 firmware of the Mobira Talkman MD59
(and later the MD50) in moppe-emu against osmocom-analog's NMT base
station, as far as registering and making a call. Hardware facts of the
radios are in [md5x.md](md5x.md); the emulator side is
`emu/notes/md5x.md`. Narrative: [nmt-history.md](nmt-history.md).

## Start here

Done (2026-10-11): 93C06 EEPROM and the programming module are modelled,
the MD59 is programmed through its own LOCAL commands and scans calling
channels in NMT mode (`emu/tests/md5x/test_md59orig.py`). Next, in order:

1. **Modem at bit level** (MAS7205): today the board model passes whole
   bytes. The scan is understood (below): it stops on a channel with SQ
   and FFSK-band audio and sets hunt mode (control 0x15). Next: the RX
   interrupt path (handler around 0x4C22-0x4D2A; status at 0x4C22,
   control at 0x4D0F) and how many bytes make a frame (140 coded bits).
   Feed a coded idle frame (calling channel indication, P = 12) at byte
   level first; this needs an NMT frame encoder (Hagelbarger code) of our
   own. Then model FFSK audio in and out (1200 Hz = 1, 1800 Hz = 0,
   1200 bit/s), bit sync and frame sync (11100010010).
   Use the coverage/I/O log (`Radio.coverage()`, `iolog()`) and
   `emu/python/cdp1802dis.py` with `nmt-md59.sym`.
2. **What makes it stop on a channel**: SQ (GPIN2), FFSK detect, RSSI?
   Squelch and RX audio have to depend on the tuned channel
   (div = 19375 + channel).
3. **Audio link to osmocom-analog**: record its idle signal offline with
   `--write-tx-wave` and feed it to the emulator first; live later over an
   ALSA loopback device (`snd-aloop`) with the emulator paced to the
   audio clock.
4. **SAT** (≈4 kHz supervisory tone): find how the firmware sees it, and
   loop it back as the audio board AP1 does.
5. **Identity password**: the MD59's `72#` takes no password (the 8th
   digit is "Error 12"), but the network asks for K1K2K3. Find what the
   firmware sends.

Estimate from the start (2026-10-11): 10–20 sessions in all; the modem
internals (no datasheet) and the raw 1806 code are the main risks.

## ROM images

In `reference/oh5nxo/mods/Mx5x/orig/` (OH5NXO's archive; `make -C emu
refs` streams them too). Nokia's; never commit or publish them.

| File | What |
|---|---|
| `MD59SB.raw.orig` | MD59, 32 KB (code to about 0x5000), **CDP1806 code** (RLDI, SCAL/SRET, XIE/XID) |
| `na0`, `na1` | MD50, two 8 KB 27C64s: `na0` at 0000, `na1` at 4000, each mirrored in its 16 KB window (`cat na0 na0 na1 na1` makes a 32 KB image). `na0` starts like the MD59 ROM |
| `foo`, `foo0`, `foo1`, `md0` | OH5NXO's linear disassemblies, no symbols, no 68xx opcodes |

No original ME59 (NMT-900) image is known.

## MD59 (original firmware)

Symbols found so far: [nmt-md59.sym](nmt-md59.sym) (for
`cdp1802dis.py --syms`).

- **Calls**: SCAL r6 / SRET r6 (1806), inline argument bytes after the
  call (read with `lda r6`); also SEP r4 calls with inline data.
- **Shadow RAM for the output latches** at 0x83C0-0x83CF: 0x83C0 + 2n
  (and +1) is latch n (OUT 4 increments R(X), so a pair of OUTs writes
  two values of the same latch, e.g. CLK low then high).
- **93C06**: driver 0x3C26 reads all 16 words twice into 0x8000-0x801F
  (big-endian words). Commands are sent by 0x3D50 (CS high, a dummy
  clock, start bit, 8 bits from rB). Write and erase paths 0x3C7D, 0x3CEC.
- **EEPROM layout** (from programming in LOCAL): word 0-1 = Z X1..X6 as
  BCD digits, padded with F (8123456 → 8123 456F); word 2 = lock code
  (1234); words 3-5 written by `71#` (date 111026 → 0x111A 0x26FF in
  words 4-5, word 3 = 0); word 15 = a checksum (changes on every
  write). Dealer ID from the programming module (81# shows it).
- **Programming module** read 0x4173 (7 nibbles shifted into 0x8024;
  0x5A = programming rights, else "Error 11").
- **LOCAL mode** (service jumper): commands are two digits and `#`, as in
  the ME59 manual. Working on the MD59: 13# (TX on), 40# (input bits),
  70# (clear, needs rights), 71# date, 72# number, 73# lock code, 81#-83#
  read back, 90# to NMT mode. 74#/84# (channel range) are "Error 13"
  (unknown command) on the MD59. Error codes as in the manual: 10 EEPROM
  unprogrammed, 11 no programming rights, 12 bad digit sequence, 13
  unknown command, 16 no number.
- **Unprogrammed**: lamp test, then OFF1 power-off at 1.77 s.
- **NMT mode, programmed**: about 5 s after power-on it scans channels at
  about 75 synth loads per second, across div 19377-19548 so far
  (channels 2-173).
- **Calling-channel scan** (0x0355-0x03C5, next channel at 0x06D9 /
  0x325A): per channel it writes modem control 0x04 (CINTE), loads the
  synth, sets latch 7 bit 2 (AT2?) and latch 3 for the dwell, calls the
  delay 0x2FB7 (arg 0x0C), reads the status once: **GPIN2 (0x80, SQ
  carrier detect) clear → next channel**. With SQ it calls 0x31C5:
  interrupts off, 13 times it times the gap between GPIN1 edges (clipped
  RX audio) in a loop of about 39 µs per pass and counts the gaps of 5-12
  passes (about 1.06-2.56 kHz, the FFSK band); **fewer than 9 of 13 →
  next channel**. Otherwise control 0x15 (SHM hunt mode, RINTE, CINTE)
  and it waits about 300 ms for a frame before going on. Measured in the
  emulator: SQ alone slows the scan to about 46 channels/s; SQ plus a
  1200 Hz GPIN1 tone holds each channel about 300 ms.
- **Calls**: besides SCAL r6, the RCA SCRT convention: `sep r4` followed
  by the 2-byte address (`cdp1802dis.py --scrt 4`), `sep r5` returns;
  arguments may follow inline (0x2FB7 takes one byte).
- **Synth**: div = N·80 + A with a 25 kHz reference; RX LO = channel
  frequency + 21.4 MHz, so channel n (463.000 + (n-1)·0.025 MHz) is div
  19375 + n. TX = VCO − 31.4 MHz (the original 31.401 MHz offset crystal,
  OH5BR's 1998 note in `Mx5x/9k6md59.2nd`).

## MD50 (original firmware)

Boots without a watchdog reset: lamp test, one synth load at 2.4 s
(N=228 A=25, div 18265), then a loop around 0x5A0D with a blank display
for 30 s. The 74S287 ID PROM reads 0xFF (not programmed); its format and
the PROM's A4-A7 (from the latches) are not worked out yet. Left until
the MD59 works.

## osmocom-analog NMT

Docs at http://osmocom-analog.eversberg.eu/docs/nmt.html (HTTP only;
HTTPS is refused). Source: gitea.osmocom.org/cellular-infrastructure/osmocom-analog
(checked at 0c72677, 2025-12-06; GPL, so we don't copy code from it).
- Base station plus MTX only, with no mobile side. NMT-450 is the default
  and NMT-900 is also supported. `-Y FI,1` selects Finland, traffic areas
  81..89. Channel 1 is 463.000 MHz down and 453.000 MHz up.
- Audio goes through ALSA (`-a hw:X,Y`, `-s` sample rate) or an SDR
  (SoapySDR/UHD). `--read-rx-wave`, `--write-tx-wave` and the other wave
  options allow offline runs, and `-l 1` gives an internal loopback.
- What it expects from the phone: a roaming seizure, then an identity
  with a 3-digit password (K1K2K3). SIS authentication is optional. The
  phone must loop the SAT tone back (Goertzel detection around 4 kHz),
  and the compandor is switched in for speech.
- FFSK: 1200 Hz = 1, 1800 Hz = 0, 1200 bit/s. A frame is 15 bit-sync
  bits, 11 frame-sync bits and 140 coded bits (64 data bits, 16 hex
  digits: N1N2N3 P ...). Coding (Hagelbarger) is done by the phone's
  firmware, not the modem (ME59 manual, signalling chapter).

## Open questions

- MAS7205 behaviour at bit level: hunt mode, frame sync detection, what
  RFLAG means during a frame (every 8 bits, per the PE2A text).
- How the phone detects SAT and whether the firmware controls the SAT
  loop-back (AP1 has "SAT filter, gain, mute" stages).
- Word 3 and word 15 of the EEPROM; where the identity password comes
  from.
