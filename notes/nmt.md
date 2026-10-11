# Original Talkman firmware on an emulated NMT network

Goal: run the original Nokia NMT-450 firmware of the Mobira Talkman MD59
(and later the MD50) in moppe-emu against osmocom-analog's NMT base
station, as far as registering and making a call. Hardware facts of the
radios are in [md5x.md](md5x.md); the emulator side is
`emu/notes/md5x.md`. Narrative: [nmt-history.md](nmt-history.md).

## Start here

Done (2026-10-11): 93C06 EEPROM and programming module; the MD59 is
programmed through its own LOCAL commands; bit-level modem receiver with
an emulated base station signal (`Radio.air_channel/air_push`,
`emu/python/nmtframe.py`). The MD59 **camps on a calling channel** and,
on a combined calling/traffic channel of a new area, **sends a valid
roaming updating seizure** (frame 11a: `001E812345600000`), then lights
ROAM because nothing answers (`emu/tests/md5x/test_md59orig.py`).
Next, in order:

1. **FFSK audio both ways**: TX bytes → bits (LSB first) → FFSK audio
   (with the phone's TX timing: the modem's TFLAG pacing, TX_ON/OFF);
   RX audio → our own FFSK demodulator → `air_push`. Check against
   osmocom-analog offline first: its `--write-tx-wave` idle signal into
   the emulator, and the phone's seizure as a wave into
   `--read-rx-wave`.
2. **Live link**: ALSA loopback (`snd-aloop`) both ways, osmocom with
   `-k 1 -Y DK,1` (traffic area 51; the phone's country is 5 after a
   cold start, see below), emulator paced to the audio clock. Expect
   "Received roaming seizure", then an identity request.
3. **Identity password**: the seizure carries K = 000; `72#` takes no
   password. osmocom accepts any password, so this only matters for
   realism.
4. **SAT** (≈4 kHz) on the traffic channel: find how the firmware sees it
   and loop it back as AP1 does.
5. **Country selection**: 55#/56# in LOCAL set the country key pair
   (DK/N, FI/S); the key itself is not found yet (no single handset key
   changes 0x83F4). Needed for `-Y FI,x`.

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
- **Frame reception**: after the frame sync the RX interrupt (0x4C97)
  stores bytes at 0x8380 (pointer 0x833B): 0x80-0x90 whole, 0x91 only
  its high nibble (ORed with 0x50), the 19th byte is read and dropped and
  the pointer goes back to 0x80; the chip must return to hunt mode by
  itself. The bit-serial Hagelbarger decoder (0x0BF3-0x0CAC, counter r8)
  takes each byte **LSB first** (so the modem puts the first bit in
  bit 0), checks after 12 bits that the flush data bits are zero (else
  hunt again, 0x0CE1), and writes the 16 digits to 0x8360-0x836F.
- **Frame check** (0x0D08): channel digits against 0x83F0-F2 (the tuned
  channel), traffic area Y1 Y2 against **0x83F4 (country) / 0x83F5
  (area)**, digits 6-12 against 0x83F6-FC (own Z X1..X6, for paging);
  flags in rD.1 (0x08 channel, 0x80 country, 0x40 area, 0x10 own
  number), P to rB.1. The scan takes a channel only with channel and
  country matching (0x0439: rD & 0x88); then 0x0463. A different area is
  taken after two scan rounds (round counter rE.1 high nibble ≥ 2,
  0x065A), and the phone then looks for a free traffic channel for the
  roaming update; with a combined CC/TC (P = 4) it seizes at once.
- **Cold start** (0x0167-0x018E) sets country 5, area 0 at 0x83F4/F5
  (5 = Denmark on NMT-450). After a failed update ROAM lights and the
  phone stays on the channel with SERV.
- **Transmission**: the roaming seizure went out as two frames in about
  280 ms (TX_ON 13.57 s, TX_OFF 13.85 s in the test), LSB first per byte
  like reception; frame = 15 bit sync + frame sync + 140 coded bits.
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

- MAS7205: does it really return to hunt by itself after a frame (and
  after how many bits)? The firmware's 19-byte handling says so; the
  model uses 19 bytes. Whether HM is set after reset is assumed.
- How the phone detects SAT and whether the firmware controls the SAT
  loop-back (AP1 has "SAT filter, gain, mute" stages).
- Word 3 and word 15 of the EEPROM; where the identity password comes
  from.
