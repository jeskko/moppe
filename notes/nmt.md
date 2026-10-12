# Original Talkman firmware on an emulated NMT network

Goal: run the original Nokia NMT-450 firmware of the Mobira Talkman MD59
and MD50 in moppe-emu against osmocom-analog's NMT base station, as far as
registering and making calls (both reached, with speech). Hardware facts of the
radios are in [md5x.md](md5x.md); the emulator side is
`emu/notes/md5x.md`. Narrative: [nmt-history.md](nmt-history.md).

## Start here

**Milestone (2026-10-12): calls with speech, in real time and in the
TUI.** The original MD59 firmware, linked to osmocom-analog's NMT base
station, registers, dials out and is called, loops SAT back and clears
from either end (2026-10-11, lockstep). Now also in real time with
sound devices on both ends: the phone's earpiece/loudspeaker and
microphone, the network's speaker/microphone (osmocom's call audio) or
music on hold from a file, and in `md5xtui.py`. Checked on private
PipeWire null sinks (tones each way at the calibrated levels; osmocom's
own wall-clock timeouts now run and did catch two bugs). The MD50
original works the same way (see "MD50" below for its options).

    emu/tools/osmocom-analog/build.sh ~/src/osmo          # once; prints the nmt binary
    # lockstep, scripted (fast, no sound):
    cd /tmp && ~/src/moppe/emu/tools/osmocom-analog/run-nmt.sh \
        ~/src/osmo/osmocom-analog/src/nmt/nmt \
        ~/src/moppe/reference/oh5nxo/mods/Mx5x/orig/MD59SB.raw.orig 60 \
        --eeprom 8123,456F,1234,0,111A,26FF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,FFFF,14DC \
        --keys 26:0123456,30:offhook,50:onhook
    # interactive, real time, with sound:
    python3 emu/python/md5xtui.py --rom reference/oh5nxo/mods/Mx5x/orig/MD59SB.raw.orig \
        --model MD59 --cu CU59 --eeprom 8123,...,14DC --ram /tmp/md59.ram \
        --nmt ~/src/osmo/osmocom-analog/src/nmt/nmt \
        --radio-out pipewire --radio-in pipewire --hold-music music.flac

(the EEPROM image is the one programmed in LOCAL: number 8 123456, lock
code 1234). In the TUI: digits, `h` off-hook (dials), `h` again hangs
up; F5 the network calls the phone, F6 the network hangs up;
`--nmt-log FILE` keeps the link's and osmocom's log. In run-nmt.sh: `--bs-keys
26:d --keys 35:offhook,50:onhook` for a call to the phone, `--realtime`
plus the sound options for speech. Sound devices are ALSA names;
`pipewire:NODE=<node name>` picks one PipeWire node (needs a sink or
source; for a virtual source it falls back to the default output).
`--net-audio` is the network's end of a call (osmocom's `-c`; or `-e`
among osmocom's options to echo the phone's speech back);
`--hold-music FILE` plays FILE (anything ffmpeg reads) instead of the
network's microphone. Both go through a NetworkEnd: a private null sink
plus a remapped source loaded with `pactl`, fed by nmtlink with pw-play
(never falls back to the speakers). osmocom's console answers a call
from the phone at once, so the NetworkEnd plays `--rings N` (default
3) of Nordic ringback (425 Hz, 1 s on / 4 s off) first, as an NMT
exchange does in-band; calls to the phone connect at once.

Pieces: `emu/python/nmtframe.py` (frames, Hagelbarger), `ffsk.py`
(FFSK modem), `nmtlink.py` (osmocom in a pty, the link, handset and
console scripts, SAT loop, audio paths, compandor, sound devices, hold
music, MD50 image), `md5xtui.py` (`Net` class),
`emu/tools/osmocom-analog/`: `build.sh`, `run-nmt.sh` (lockstep
wrapper), `soundtest.sh` (real time with sound on private PipeWire
sinks: 700 Hz into the phone's microphone, records ear.raw and net.raw),
`tones.py` (tone levels per second in those), `tuidrive.py` (drives
md5xtui in a pty with a key timeline), `wave-fifo-lockstep.patch` (GPL).

Next, in order:

1. **Listen to it**: a real call with real speakers and microphone
   (the levels are calibrated from osmocom's code, not by ear); the
   alert tone frequency (2 kHz here) is a guess.
2. **Compandor control** of the MD59: the ME59's CC (latch 7 bit 3)
   is never set; the link compands while the SAT loop is closed. Find
   the real control (AP1 schematic) or confirm it is always on.
3. **Identity password**: K digits are zero ("aaa" in osmocom); the MD59
   takes no password in `72#`. Where else could it come from?
4. **Country key**: 55#/56# set the pair; the key is not found. Needed
   for `-Y FI,x` (country 8).
5. **Separate calling and traffic channels** (`-k 1 -k 2` with `CC` and
   `TC` types) and channel change during a call: the phone's traffic
   channel search and the 0x839A/0x8300 number copy are untested there.
6. **MD50**: the other changes in the na1 dump (checksum still 0x2D
   off after the one correction); its 4-digit PROM code and option
   flags (lock code?) untested.

### Working notes for the next session

- osmocom is built in `~/src/osmo` (`build.sh ~/src/osmo`).
- Test sound with `emu/tools/osmocom-analog/soundtest.sh` (it does all
  of the following and cleans up); by hand, private sinks only, never
  the default output: `pactl
  load-module module-null-sink sink_name=X channel_map=mono`, plus
  `module-remap-source master=X.monitor source_name=X_src` and `pactl
  set-source-mute X_src 0` (it comes up muted) to record it. Players into
  those sinks: `pw-play --target X -P '{ node.dont-fallback = true
  node.dont-reconnect = true }'`; an ALSA stream (aplay) whose sink is
  unloaded moves to the speakers. Kill test processes before unloading
  their sinks (a hung run once played the hold tone on the speakers).
- Levels: osmocom's wave = deviation / 4700 Hz; nominal speech (3 kHz,
  its compandor's unity) = 0.64 in the wave and 0.112 of full scale in
  its call audio (SPEECH_LEVEL 0.1585 * 0.7079). Ear gain 0.8 and mic
  gain 1.3 put nominal at 0.5 of full scale on our sound devices.
- osmocom's identity timeout counts frames (8 requests), not time: the
  link's round trip must stay short (osmocom `-b 10`, 20 ms prefill;
  was 50/60 ms).
- Kill osmocom with `pkill -x nmt`; `pkill -f` patterns can match your own
  shell command.
- RE method that worked: coverage diff of two scenarios
  (`Radio.coverage(clear=True)`), `iolog()` for port/flag access with PCs,
  breakpoints + `trace(4096)` collapsed into runs, then
  `emu/python/cdp1802dis.py ROM --cov F --scrt 4 --syms notes/nmt-md59.sym`
  (`--1802` for the MD50). Add each understood routine to the .sym file.
  During a live link: wrap `Radio.run` so it loops over watchpoint stops
  (log PC and RAM), or patch `Link.phone_audio` to print per-block gate
  and level traces. MD50 vs MD59: find shared routines by 8-10 byte
  patterns of one ROM in the other (branch bytes differ, the rest not).
- The ME59 service manual OCR
  (`reference/md5x/huolto-ohjeet/ME59NR_Huolto-ohje.ocr.txt`) has the NMT
  procedures (network chapter around lines 1000-1500, LOCAL commands
  around 2780-3660); the MD59 firmware follows it closely.
- Tests: `make -C emu test-md5x` (31; `test_md59orig.py` and parts of
  `test_nmt_audio.py` use the original ROMs and skip without them).
  After a board change, `emu/tools/md5x/digest.py` on the old and the new
  libmd5x.so (six ham builds, RAM/CPU/events/LCD/latches; ALL
  9bd64d479997e308 on 2026-10-12).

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
- **Cold start bug** (0x012B-0x0162): the RAM clear runs with X = rB and
  then `scal r6,39AC` pushes r6 through rB, but 0x39AC returns with `sex
  r2; sret r6`, which pops two bytes through r2: the stack (0x82FF down)
  then sits at 0x8301. Harmless until dialling: 0x3154 copies the number
  from 0x839A (count at 0x8393) to 0x8300 for the digit frames, and the
  stack overwrites its first two digits (osmocom gets "DD..."). Only
  after a cold start (RAM lost); a warm boot (0x011F: rE = 0 skips the
  clear) keeps r2 at 0x82FF. A real phone has battery-backed RAM and
  boots warm almost always; nmtlink.py does a cold boot, a power-off and
  a warm boot before linking (`--cold` skips it).
- **Digit frames** (0x0EB2): count at 0x835C, index at 0x835D into the
  copy at 0x8300; even index sends 00, odd FF, then the digit three
  times (ME59 manual's "00 999 / FF 888"). Two frames per digit.
- **SAT**: analog only. AP1's FX316J separates the 4 kHz band from the
  receiver audio and a gate switched by **latch 1 bit 2** (the manual's
  "Ö", the ham sources' PHI) adds it to the modulator. The firmware
  closes it when a call enters speech and briefly during the call
  set-up; it does not detect SAT itself as far as seen. Latch 1 is
  S (bit 3), Ö (bit 2), H (bit 1), TXB (bit 0), from the ME59 manual's
  output table (rows = output number, columns bit 3..0).
- **Calls**: besides SCAL r6, the RCA SCRT convention: `sep r4` followed
  by the 2-byte address (`cdp1802dis.py --scrt 4`), `sep r5` returns;
  arguments may follow inline (0x2FB7 takes one byte).
- **Synth**: div = N·80 + A with a 25 kHz reference; RX LO = channel
  frequency + 21.4 MHz, so channel n (463.000 + (n-1)·0.025 MHz) is div
  19375 + n. TX = VCO − 31.4 MHz (the original 31.401 MHz offset crystal,
  OH5BR's 1998 note in `Mx5x/9k6md59.2nd`).

## MD50 (original firmware)

**Works (2026-10-12)**: registers, calls both ways (lockstep and real time
with sound), SAT, release from either end, like the MD59:

    run-nmt.sh NMT .../orig/na0+.../orig/na1 60 --model MD50 \
        --prom '8123456 1234 00000' --keys 26:0123456,30:offhook,50:onhook
    md5xtui.py --rom .../orig/na0+.../orig/na1 --model MD50 --cu CU53 \
        --prom '8123456 1234 00000' --nmt ... (as the MD59)

Symbols: [nmt-md50.sym](nmt-md50.sym). CDP1802 code (no 1806 opcodes),
much of it shared with the MD59 (routines found by byte pattern: the
frame decoder, FFSK check, scan control, ISR).

- **The dump is patched; corrected on load.** `nmtlink.rom_image` builds
  the image (na0 at 0000, na1 at 4000, each mirrored) in a temporary
  file, never touching the dumps:
  - 0x4E58 `br` (0x30) back to `b3` (0x36): the 4021 read of LOCAL*
    (0x8338 bit 1). With `br` the bit is always 0 = LOCAL mode, so the
    phone never scans and its key parser accepts service codes (rD
    event bits from `ddd#` / `*..` codes at 0x1591/0x15CB/0x1805).
    Probably OH5NXO's, for service-mode use.
  - The ROM test (0x56BE) sums 0000-1FFF and 4000-5EFF against
    5FF0-F2 / 5FF3-F5 (error 4 / 5, error 5 skips the scan). na0 passes;
    na1 was 0x33 short, still 0x2D with the `b3`: there are more changes
    than this one (not found; OH5NXO's 2012 disassembly `foo1` has the
    same bytes). The stored sum is set to the actual one.
- **ID PROM** (74S287, 256 x 4, one-time programmable): 16 pages of 16
  nibbles; A0-A3 from the bus, A4-A6 from latch 7 bits 1-3 and A7 from
  latch 6 bit 1 (latch 6 bit 2 powers it). `prom_read` (0x4CB3) takes the
  last page whose first nibble is not 0 (each re-programming burns the
  next page): nibbles 0-6 = Z X1..X6 to 0x83F6-FC (as the MD59), nibbles
  7-15 and 0 again (A0-A3 wrap) to 0x83D0-D9, 0 stored as 0xA. 0x83D0-D3
  is a 4-digit code compared with and copied to the dial buffer (the
  lock code, probably), D4/D5 bit 0 option flags. rE = digits that
  differ from RAM. `Radio.prom(nibbles)`, `--prom` (blank = 0); without
  it the socket reads 0xFF (OH1E's DAC socket, ham builds).
- **Synth**: channel n at divider 18175 + n (18176-18355 in its scan;
  the MD59 is 19375 + n); `nmtlink.CH1_DIV` per model.
- **Audio gates** (ham sources' MD50 defines, AP1 text): earpiece H latch
  1 bit 1, SAT NPHI latch 1 bit 2 and microphone NMIC latch 1 bit 3
  **active low**, HF latch 3 bit 3, ALO/KV latch 5 bits 2/1. No compandor
  on AP1: nmtlink adds osmocom `-C 0` and keeps the link linear.
- The phone skips the combined CC/TC for its first scan rounds when
  calling out (12 s from off-hook to seizure with one channel).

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
- SAT 1-4 at 3955/3965/3975/3985 Hz (`-S`, default 1), detected with a
  Goertzel filter, 30 Hz bandwidth; 3 s to detect after connect, 20 s
  lost before release; its console auto-answers calls from the phone.
- FFSK: 1200 Hz = 1, 1800 Hz = 0, 1200 bit/s. A frame is 15 bit-sync
  bits, 11 frame-sync bits and 140 coded bits (64 data bits, 16 hex
  digits: N1N2N3 P ...). Coding (Hagelbarger) is done by the phone's
  firmware, not the modem (ME59 manual, signalling chapter).

## Link to osmocom-analog (how it works)

- osmocom runs with `-a null` (ALSA null device, no pacing) and
  `--write-tx-wave`/`--read-rx-wave` on two FIFOs in a temporary
  directory; nmtlink.py starts it in a pseudo-terminal (its console
  needs one; it crashes in window-size code without), drains and parses
  its output and writes console keys to it.
- It opens the TX recording first, then the RX playback (and reads its
  header at once); nmtlink opens both FIFOs non-blocking and waits for
  osmocom (or reports its log if it exits). Its TX stream starts with a
  44-byte placeholder header of zeros. It reads RX in chunks of its
  buffer (`-b`, set to 10 ms); 20 ms of prefill is enough.
- Real time (`--realtime`): nmtlink sleeps to keep emulated time on the
  wall clock; osmocom follows through the FIFOs. With a call device it
  needs `--call-buffer 200` (added), else its call playback underruns.
- Carrier: the base station transmits continuously, so SQ follows any
  signal on the link (RMS > 0.005), not FFSK; noise bits go to the modem
  when there is no FFSK. (With FFSK as the carrier test, the phone lost
  the channel as soon as osmocom connected silent speech, and osmocom
  dropped the call after 3 s without SAT.)
- Network end (NetworkEnd): its state follows osmocom's log lines
  ("Incoming call from" = a call from the phone, "Connect audio",
  "Call disconnected"/"Call hangup"/"Entering IDLE state"); it writes
  20 ms blocks at most 100 ms ahead of the wall clock, so ringback starts
  on time. The phone opens its earpiece about 1.2 s after osmocom
  connects audio, so the first ring is mostly unheard. The network's
  microphone is scaled 0.5 of full scale -> nominal like the radio side;
  the network's speaker is osmocom's own scale (nominal at 0.112).
- Phone audio paths in the host: earpiece = speech band (300-3400 Hz)
  through H or HF, expanded; microphone through S only while the SAT
  loop is closed and no data goes out (S also pulses at idle; with it
  alone the microphone covered the answer frames), compressed; the alert
  generator ALO as a 2 kHz tone (level from KV).
- Levels: osmocom's FFSK peaks at about 0.5 of full scale; the phone's
  FFSK goes out at 0.5 too. No pre-/de-emphasis on either side.
- SAT: the link band-passes osmocom's audio (3850-4100 Hz) and adds it to
  the phone's TX audio while the SAT gate is on (`nmtlink.GATES`, per
  model) and the phone transmits; osmocom reads it at 100% level and
  quality.
- The emulator board gives the bits; audio is only in the host (ffsk.py
  demodulator: energy at 1200 vs 1800 Hz per bit, timing nudged by a
  quarter sample per bit).

## Open questions

- How the MD59 switches its compandor (see Next).
- MAS7205: does it really return to hunt by itself after a frame (and
  after how many bits)? The firmware's 19-byte handling says so; the
  model uses 19 bytes. Whether HM is set after reset is assumed.
- Word 3 and word 15 of the EEPROM; where the identity password comes
  from.
- What else differs in the MD50's na1 dump (0x2D of its checksum).
