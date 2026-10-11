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
