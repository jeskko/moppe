# Original Talkman firmware on NMT: history

## 2026-10-11: ROMs found, MD59 programmed and scanning

- The user asked whether OH5NXO's archive has enough of the original
  MD5x firmware to run it, and how much work running it against
  osmocom-analog's NMT would be. Found `Mx5x/orig/`: a full MD59 dump and
  the MD50's two 27C64s. Both booted unchanged in moppe-emu: MD59 powered
  itself off after the lamp test ("LOCAL / Error 10" with the service
  jumper), MD50 sat in a loop with a blank display. Estimate given: 10–20
  sessions.
- osmocom-analog's docs only answer over HTTP (the fetch tool forces
  HTTPS); curl worked. Its source confirmed the wave-file options.
- The first listing was made with the 1802-only switch and showed the
  68xx opcodes as data; the MD59 code is 1806 code (RLDI/SCAL/SRET).
- The EEPROM reads come at 0x3C45 (512 reads of /EF4 = the 256-bit 93C06
  twice). The protocol and pins were read from the driver; OH3NWQ's
  mx5x.asm names EECS, EDI and DO on /EF4. With the chip modelled the
  phone still said Error 10, which the ME59 manual lists as "EEPROM
  unprogrammed".
- The manual's LOCAL command list (70-77, 80-87, 90) applies to the
  MD59 too, apart from the channel range. 72# needs "programming rights"
  from the OK 59 / TK 59 box. A coverage diff of 72# against 73# and 99#
  found the module read at 0x4173: CS3 selects it, 7 nibbles are clocked
  in, 0x5A grants the rights. First reading of the loop as 8-bit bytes
  was wrong (rB = 4).
- 72# with Z X1..X6 K1K2K3 gave Error 12 on the 8th digit; Z X1..X6
  alone is stored. After 90# and a power cycle the phone scans channels.
- Bit-identity check of the change: the six ham firmware builds on the
  old and new libmd5x.so, RAM/CPU/events/LCD digests over a scripted
  session, identical. (emuoracle.py covers only libr58, untouched.)
- Scan logic from an I/O log of one second of scanning: one status read
  per channel (SQ), then with SQ forced open a GPIN1 timing loop, then
  hunt mode once a 1200 Hz tone was supplied. The `sep r4` + inline
  address calls (SCRT) first looked like garbage in the listing.
- Modem receiver at bit level. First runs: a stale byte from before hunt
  mode (fixed by hunting from reset, SHM dropping a pending byte), then
  the decoder rejected AA AA: its bytes are consumed LSB first, so the
  chip puts the first bit in bit 0. Then only the first frame after SHM
  decoded: the firmware reads 19 bytes per frame without setting SHM, so
  the chip goes back to hunting itself.
- Frames decoded but the phone moved on: it wants the country digit of
  the area to match 0x83F4 (cold-start 5) and the area to match the last
  one. Area 50 was taken at once. Area 81 never (other country); the
  ME59 manual's network chapter explains both rules and the "two scan
  rounds" before a new area is taken. Area 51 was taken after two rounds,
  but the roaming update needs a traffic channel; with the combined
  CC/TC frame (P = 4, osmocom's default) the phone sent 11a seizures.
- Searching all handset keys (labelled and raw codes 0-63) for the
  country key found nothing; left open.
- Our Hagelbarger encoder was checked against osmocom's C code (built in
  the scratchpad only) on 300 random frames; the phone's own seizure
  re-encodes bit-exactly.
- The changed status register (HM from reset) alters what mx5x and OH1E
  store in RAM (they keep the status byte) but not their events or
  display; checked with digests with and without RAM.
- Audio link. osmocom-analog built into a scratch prefix (libosmocore
  and libosmo-cc from shallow clones need their pkg-config version set by
  hand; it needs CPPFLAGS for the prefix). With `-a null` it free-runs
  (376 s of audio in 8 s). Its idle signal decoded with our FFSK
  demodulator after a rewrite of the block handling: all frames
  201451EB00028000 (channel 1 with MS power 1).
- Pacing: osmocom's wave reader pads with zeros, so a FIFO did not pace
  it. Patched it to wait; then it hung below 1 s of prefill because its
  playback thread fread()s the whole free second of its ring buffer.
  With read() and unbuffered streams 60 ms works.
- Pipe opening order deadlocked once (osmocom opens TX first); its TX
  stream starts with a zero placeholder header. Two `pkill -f` patterns
  matched my own shell command; use `pkill -x nmt`.
- TX side: the modem got a real holding/shift register on the bit grid
  (TFLAG when the holding register is loaded) and a slot stream. Ham
  firmware results bit-identical, RAM included.
- First closed-loop run: roaming update complete. osmocom shows the
  password as "aaa" (nibble 0; NMT codes digit 0 as 0xA).

## 2026-10-11 (later): calls

- osmocom rebuilt into ~/osmo (the earlier build was in a scratchpad).
- nmtlink.py got a handset script (`--keys`). First outgoing call went
  through all signalling to "call established" at once, but osmocom got
  DD23456 for 0123456 (and DD76543 for 9876543): the first two digits
  always value 0. Keys and display were right; the dial buffer at
  0x839A was right; a watch on the digit-frame index (0x835C/D) led to
  the copy at 0x8300, and a watch there to stack pushes (0x3296, ISR
  0x4C11). r2 was 0x8301 at top level from 0.074 s: single-stepping
  found `sret r6` at 0x39FA after `scal r6` at 0x0162 made with X = rB.
  A firmware quirk of the cold start; a power cycle with RAM kept gives
  r2 = 0x82FF.
- The first warm-boot attempt broke the roaming update: the 4.5 s of TX
  slots from before the link were turned into audio at the start, so the
  phone's answers reached osmocom 4.5 s late. Drained with `tx_take()`.
- osmocom kept the call up without SAT for 60 s of emulated time: its
  timers are wall-clock and the run took 2 s. Its DSP log showed
  "Supervisory level 0%". The ME59 manual's output table gives the SAT
  gate as latch 1 bit 2 ("Ö"); looping the 4 kHz band back while it is
  set gave 100% level and "Detected supervisory signal". The firmware
  sets it at speech (41.4 s in the test) and for about 0.8 s during the
  set-up.
- Hang-up from the handset ("Received clearing by mobile phone"), call
  to the phone through osmocom's console (`d` dials the last registered
  number; console input through a FIFO on `script`'s stdin) with ringing
  (CALL LED blinking at 1 Hz), answer, SAT, and release by osmocom (`h`)
  all work.

## 2026-10-11/12: real time, speech, music on hold, TUI

- nmtlink.py restructured: osmocom started in a Python pty (no script,
  no console FIFO), log lines parsed; Session class shared with
  md5xtui.py (F5/F6 for the network, `--nmt-log`).
- Speech paths in the link; sound devices through aplay/arecord (ALSA
  names). Hold music: `pipewire:NODE=` on a null sink captured silence
  (no monitor); a null sink with media.class Audio/Source/Virtual made
  the playback fall back to the default output (a 1 kHz test tone
  played on the user's speakers, twice). A plain null sink plus
  module-remap-source of its monitor works once unmuted.
- Levels: first uplink 22 dB low with the compandors on; osmocom's code
  gives the call audio scale (SPEECH_LEVEL * 0.7079) and the compandor
  unity (3 kHz = wave 0.64, same as ours). The apparent compandor
  mismatch was a run with 229 call-playback underruns; with
  `--call-buffer 200` both directions measure as predicted.
- ME59's CC bit never set by the MD59 firmware during calls (latch log
  through a call: latch 1 = C/E, latch 7 = 1); compandor tied to the SAT
  loop instead.
- Real time showed osmocom's wall-clock timeouts for the first time:
  "Timeout ... loosing supervisory signal" after Connect audio. Cause:
  the link took "no FFSK" for "no carrier", so silence from osmocom
  closed the phone's SQ. Carrier is now any signal.
- Incoming call in real time: identity reply too late for osmocom's 8
  frames (round trip ~0.2 s); osmocom `-b 10` and 20 ms prefill.
- Answer frames lost only with sound devices: a per-block trace showed
  the phone's FFSK 0.56 s behind its slots from the first block. The
  emulator did not step the bit grid while off, so the first run after
  the warm boot's power-on caught up with a burst of stale slots; the
  microphone (S, gated at the right time) then covered the late answer
  frames. Fixed in md5x.c (air goes on while off: BS bits pass unheard,
  TX slots say off); ham builds bit-identical on old/new library over a
  session with power cycles; regression test in test_nmt_audio.py.
  Microphone also gated to the SAT loop and away from data.
- A faulthandler run (timeout -s USR1 only dumps) outlived its test and
  its hold-music aplay moved to the speakers when the test sinks were
  unloaded (the user heard it). Hold music now plays through pw-play
  with node.dont-fallback/dont-reconnect; stale nmtlink_hold modules are
  unloaded at start; SIGTERM/SIGHUP close cleanly; aplay is killed if
  SIGTERM does not end it.

## 2026-10-12: ringback

- osmocom's console answers calls from the phone at once (hard-coded).
  Chosen: in-band ringback from nmtlink (an NMT exchange sends call
  progress as audio, so the phone hears the same), not a console patch.
  HoldMusic became NetworkEnd (hold music or the network's microphone,
  ringback, silence when idle), driven by osmocom's log lines.
- Checked on private sinks: rings then music at the phone's earpiece
  (ring cadence 4 s), music at once for a call to the phone, live
  network microphone after a ring and with --rings 0. The first ring is
  mostly lost to the phone's late earpiece (default 3 rings). The live
  microphone was 10 dB hot on osmocom's scale; now scaled like the
  radio's devices (0.26 rms in, 0.28 rms at the earpiece).

## 2026-10-12: MD50 first look; osmocom moved

- osmocom rebuilt in ~/src/osmo (the prefix is baked into rpaths, so not
  moved); ~/osmo removed after checking the new build.
- MD50: PROM reader found from the only `ldi C0; phi` in the code; page
  scheme (last programmed page) and layout from 0x4CB3. The emulator's
  PROM read now takes A4-A7 from the latches (`Radio.prom`).
- With a PROM the phone still idled: 0x56BE is a ROM checksum and fails
  for na1 (0x33 short). A near-match scan of na1 against shared MD59 code
  found only branch-address differences. A `pkill -f` pattern killed my
  own shell again.
- With the sum patched it passes both checks and still idles; 0x8338 is
  the 4021 byte with bit 1 never read. Stopped at the idle event loop.

## 2026-10-12: MD50 works

- The idle loop 0x5200 waits for rD events set only by the key-command
  parser in LOCAL mode; LOCAL* comes from 0x8338 bit 1, which the input
  reader never reads (`br` at 0x4E58). With `b3` restored and the sum
  fixed, the MD50 scans 180 channels (dividers 18176-18355).
- Registration on osmocom at once with CH1_DIV 18176; the link's gate
  log showed SAT and microphone "on" at idle: the MD50's NPHI/NMIC are
  active low (ham defines). Gates per model; the MD59's latch 3 bit 2 was
  wrongly taken as the ME59's ES (it is AT1) and is dropped.
- Calls both ways in lockstep and in real time (hold music, microphone
  tone on private sinks, same levels as the MD59 with -C 0).

## 2026-10-12: wrap-up

- Scratchpad tools saved to the emulator repo: `tools/md5x/digest.py`
  (the ham-build digest used for every board change, 9bd64d479997e308),
  `tools/osmocom-analog/soundtest.sh` (the private-sink harness behind
  the speech, ringback and MD50 checks, now with the speaker safety
  rules built in), `tones.py`, `tuidrive.py`. One-off debug wrappers
  (watchpoints in a live link, per-block gate traces, the uplink tap)
  are described in nmt.md's RE method instead.
