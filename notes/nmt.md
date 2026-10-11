# Original Talkman firmware on an emulated NMT network

Goal: run the original Nokia NMT-450 firmware of the Mobira Talkman MD59
(and later the MD50) in moppe-emu against osmocom-analog's NMT base
station, as far as registering and making a call. Hardware facts of the
radios are in [md5x.md](md5x.md); the emulator side is
`emu/notes/md5x.md`. Narrative: [nmt-history.md](nmt-history.md).

## Start here

**Milestone (2026-10-11): the original MD59 firmware registers on
osmocom-analog's NMT base station.** In the emulator, linked in step
through two FIFOs (no sound card, no real time), it finds the combined
calling/traffic channel, sends a roaming seizure, answers the identity
request and gets "Roaming updating confirmation"; afterwards SERV is lit
and ROAM is not. Reproduce:

    emu/tools/osmocom-analog/build.sh ~/osmo          # once; prints the nmt binary
    cd /tmp && ~/src/moppe/emu/tools/osmocom-analog/run-nmt.sh \
        ~/osmo/osmocom-analog/src/nmt/nmt \
        ~/src/moppe/reference/oh5nxo/mods/Mx5x/orig/MD59SB.raw.orig 25 \
        --eeprom 8123,456F,1234,0,111A,26FF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,14DC

(the EEPROM image is the one programmed in LOCAL: number 8 123456, lock
code 1234). Pieces: `emu/python/nmtframe.py` (frames, Hagelbarger),
`ffsk.py` (FFSK modem), `nmtlink.py` (the link),
`tools/osmocom-analog/wave-fifo-lockstep.patch` (osmocom's wave reader
waits for data and reads FIFOs without a 1 s delay; GPL).

Next, in order:

1. **Calls**: dial from the handset (number, then off-hook) and call the
   phone from osmocom (its console takes the 7-digit number; through
   `script` it needs input on the pty). Expect the traffic channel to
   need **SAT**: find how the firmware sees it (AP1 has a SAT filter
   and a mute stage; maybe a status bit or the GPIN1 timing again) and
   loop it back in the link (osmocom detects it with a Goertzel filter
   at ~4 kHz and drops the call when it is missing).
2. **Speech audio** both ways once a call holds (compandor: osmocom
   switches its own; the phone's is analog hardware we don't model).
3. **Identity password**: K digits are zero ("aaa" in osmocom); the MD59
   takes no password in `72#`. Where else could it come from?
4. **Country key**: 55#/56# set the pair; the key is not found. Needed
   for `-Y FI,x` (country 8).
5. **Live sound** (after calls work): PipeWire is enough, no
   `snd-aloop`. osmocom runs in real time on `-a pipewire` (checked
   2026-10-11: 4.91 s of audio in 5 s, no underruns). Plan: two null
   sinks (`pactl load-module module-null-sink`), osmocom targeted with
   `PIPEWIRE_NODE` or `pw-link`, a real-time mode in nmtlink.py through
   `pw-cat`/`pw-record`; osmocom's headset audio (`--call-device`) on
   PipeWire too. Get the null-sink node id right, or the FFSK plays on
   the default output.
6. **MD50 original** (`na0`/`na1`): 74S287 ID PROM format, same path.

### Working notes for the next session

- Build osmocom once into a lasting directory (`build.sh ~/osmo`); the
  2026-10-11 builds were in a session scratchpad and are gone.
- To call the phone from osmocom, its console needs keystrokes: `script`
  passes its own stdin to the pty, so feed digits through a FIFO on
  run-nmt.sh's stdin (not done yet). For dialling from the phone,
  nmtlink.py needs a key script option (e.g. `--keys 18.0:0130,19.0:offhook`;
  `Radio.type()`, `set_hook()`).
- Kill osmocom with `pkill -x nmt`; `pkill -f` patterns can match your own
  shell command.
- RE method that worked: coverage diff of two scenarios
  (`Radio.coverage(clear=True)`), `iolog()` for port/flag access with PCs,
  breakpoints + `trace(4096)` collapsed into runs, then
  `emu/python/cdp1802dis.py ROM --cov F --scrt 4 --syms notes/nmt-md59.sym`.
  Add each understood routine to `nmt-md59.sym`.
- The ME59 service manual OCR
  (`reference/md5x/huolto-ohjeet/ME59NR_Huolto-ohje.ocr.txt`) has the NMT
  procedures (network chapter around lines 1000-1500, LOCAL commands
  around 2780-3660); the MD59 firmware follows it closely.
- Tests: `make -C emu test-md5x` (24, of which `test_md59orig.py` and
  `test_nmt_audio.py` use the original ROM). After a board change, check
  the six ham builds for identical behaviour (old vs new libmd5x.so,
  digests of RAM/CPU/events/LCD over a scripted session; see
  nmt-history.md).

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

## Link to osmocom-analog (how it works)

- osmocom runs with `-a null` (ALSA null device, no pacing) and
  `--write-tx-wave`/`--read-rx-wave` on two FIFOs; it needs a terminal
  for its console (`script -qec`, else it crashes in window-size code).
- It opens the TX recording first, then the RX playback (and reads its
  header at once); its TX stream starts with a 44-byte placeholder
  header of zeros. It reads RX in 50 ms chunks; 60 ms of prefill in the
  phone's audio is enough, and that is the extra delay the base station
  sees.
- Levels: osmocom's FFSK peaks at about 0.5 of full scale; the phone's
  FFSK goes out at 0.5 too. No pre-/de-emphasis on either side.
- The emulator board gives the bits; audio is only in the host (ffsk.py
  demodulator: energy at 1200 vs 1800 Hz per bit, timing nudged by a
  quarter sample per bit).

## Open questions

- What osmocom-analog needs on the traffic channel during a call (SAT
  loop-back, its timeouts) and how the MD59 handles SAT.
- MAS7205: does it really return to hunt by itself after a frame (and
  after how many bits)? The firmware's 19-byte handling says so; the
  model uses 19 bytes. Whether HM is set after reset is assumed.
- How the phone detects SAT and whether the firmware controls the SAT
  loop-back (AP1 has "SAT filter, gain, mute" stages).
- Word 3 and word 15 of the EEPROM; where the identity password comes
  from.
