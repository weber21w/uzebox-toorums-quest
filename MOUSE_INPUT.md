# UzeVBP-timed mouse input

This build does **not** enable the Uzebox kernel `SNES_MOUSE` path. It disables
automatic controller polling with `CONTROLLERS_VSYNC_READ=0` and polls both
ports once per VSync using the timing sequence already verified on hardware in
UzeVBP / Hyperkin mouse testing.

## Timing

- latch high: 9 `Wait200ns` units
- 16 normal controller clocks
- after every rising clock: 34 `Wait200ns` units
- if bit 15 (`0x8000`) identifies a mouse: 9 more delay units, then 16 motion clocks
- `Wait200ns` is UzeVBP's two-`lpm` delay primitive

Ordinary SNES pads stop after the first 16 clocks and are returned unchanged.

## Gameplay

- X magnitude below `MOUSE_DEADZONE` is ignored (`2` by default)
- X negative -> LEFT
- X positive -> RIGHT
- Y motion -> ignored
- LMB alone -> jump
- RMB alone -> jump
- LMB+RMB -> START / pause

At a ladder entrance or while climbing, LMB is UP and RMB is DOWN. Away from
ladders the same buttons are jump.

The deadzone can be changed without source edits:

    make MOUSE_DEADZONE=3

## Menus

The title and episode selector accept mouse movement/buttons so a joypad is not
required to start the game. The two-button chord supplies START. The pause menu
uses LMB/RMB to move its selection and the chord to accept.

## Editor

The editor now has a full-screen relative mouse pointer and keeps all existing
joypad controls. A mouse in P2 may be used at the same time as a joypad in P1.

Tile mode:

- raw X/Y selects all 13x9 room cells
- LMB paints continuously while dragged
- RMB erases continuously while dragged
- clickable `B PnnN` previous/next controls select the brush
- the brush list contains wall, dark wall, ladder, door, spikes, key, gold,
  heart, window, princess, both ghost directions and both wyvern markers

Global clickable controls:

- `T DnnnU`: decrement/increment the episode time limit
- `M P....N`: previous/next TILE, LINK, TIME or NAME mode
- `R PnnN`: previous/next room number
- `SAVE`: write changed room/time data
- `TEST`: save and run the current room; SELECT or both mouse buttons returns
- `EXIT`: save and return to the title
- LMB+RMB in the editor retains the quick-save behavior

LINK mode uses the room numbers displayed on the west/east/north/south border.
LMB increments a clicked link and RMB decrements it; `--` means no connection.
With a pad, the d-pad selects W/E/N/S and A/Y/R increments while B/L decrements.

TIME mode keeps the top clickable decrement/increment controls. With a pad, left/right changes
by 1, L/R changes by 10 and up/down changes by 60.

NAME is a modal episode-name editor so no permanent 30-byte name buffer is
reserved in SRAM. Mouse selects a character and clicks `<`/`>` to change it;
pad left/right selects and up/down changes it. The leading `.` writable-slot
marker is protected.

Pad START keeps the original save/test role. START+d-pad follows the room's
links, START+L/R changes the room number by one, and START+SELECT saves/exits.

Room edits remain backed by the existing Mode 3 VRAM so the editor adds no
duplicate room buffer. SAVE reads each 2x2 metatile's canonical top-left tile;
if the mouse/sprite compositor has temporarily substituted a RAM tile there,
it recovers the underlying ROM tile through ram_tiles_restore before encoding
the DAT value.

Room painting is limited to four enemies and eight keys/doors/gold/hearts in
each room, matching gameplay storage. A rejected addition shows
`LIMIT 4 ENEMIES 8 ITEMS`. Replacing an object within the same category and
erasing are allowed, so older over-limit rooms can be repaired. All stored
enemy markers stay visible; saving/testing waits until the room fits.

The room/time save helpers and the complete NAME dialog reserve eight existing
RAM tiles for their SD-sector buffer. Pointer rendering uses the remaining
tiles, so it cannot overwrite room data or episode headers during VSync.
