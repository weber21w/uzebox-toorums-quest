# Toorum episode / quest format

The runtime uses one logical game-data image embedded in `TOORUMQU.UZE` by
`packrom`.  There is **no separately deployed quest DAT**.  `default/TOORUMSQ.DAT`
is only a build-time intermediate used by the asset/quest generators; the build
combines it with the preallocated high-score storage into `TOORUMPK.DAT`, which
packrom appends after the fixed 60 KiB program area.

## Episode directory

Offset `0x0000` contains eight 32-byte episode descriptors.  Each descriptor is:

- bytes 0..29: zero-terminated episode name (a leading `.` marks a writable
  editor slot)
- bytes 30..31: 16-bit big-endian starting time limit

Current slots:

```
0  ORIGINAL QUEST          fixed
1  MAHARADJA'S REVENGE    fixed, generated quest
2  TOORUMS RETRIBUTION    fixed, generated 24-room quest
3  .EDITOR SLOT 0         writable
4  .EDITOR SLOT 1         writable
5  .EDITOR SLOT 2         writable
6  .EDITOR SLOT 3         writable
7  .EDITOR SLOT 4         writable
```

## Episode storage

Episode room blocks begin at `0x5000`.  Each of the eight slots reserves
`0x5000` bytes:

```
episode_base = 0x5000 + episode_number * 0x5000
```

The eight-slot image therefore ends exactly at `0x2D000` (184,320 bytes).

The runtime supports up to 96 rooms.  Each room is exactly 128 bytes:

- bytes 0..116: 13 x 9 logical map cells, row-major, one logical value per byte
- byte 117: room to the left
- byte 118: room to the right
- byte 119: room above
- byte 120: room below
- bytes 121..127: reserved/padding

`0xFF` is the explicit no-link value.  The player starts in room 0 at x=64,
y=64.  Touching the princess tile completes the quest.

## Logical tile values

```
 0 dark wall
 1 empty / floor background
 2 wall
 3 key
 4 ladder
 5 gold
 6 princess / goal
 7 door
 8 wyvern variant A
 9 wyvern variant B
10 spikes
11 ghost right
12 ghost left
13 alternate ghost marker
14 heart
```

The room renderer expands each logical map cell into its 2x2 8x8-tile graphic.
Enemy values create sprites instead of a static metatile.

## Generation constraints

A generated quest should satisfy at least these invariants:

- Room 0 must provide a safe player start.
- Every room link must target a valid room and have a reciprocal/physically
  usable entrance when the design intends backtracking.
- Exactly one reachable princess is recommended.
- Avoid more than eight stateful keys/hearts/gold/doors in one room because
  `roomstate[]` has one byte per room.
- Never place more than four enemies in one room (`MAX_ENEMIES=4`).
- A key removes every door in its current room, so key/door progression should
  be designed locally unless the engine is intentionally changed.
- Vertical transitions should use ladders reaching the relevant room edge;
  graph connectivity alone is not enough.
- Unused rooms should have no links and benign contents.

## Generated MAHARADJA'S REVENGE

`tools/build_quests.py` builds the second fixed quest as a 16-room serpentine
route:

```
0 - 1 - 2 - 3
            |
4 - 5 - 6 - 7
|
8 - 9 - 10 - 11
              |
12 - 13 - 14 - 15
```

Progression order is:

```
0 -> 1 -> 2 -> 3 -> 7 -> 6 -> 5 -> 4 -> 8 -> 9 -> 10 -> 11
   -> 15 -> 14 -> 13 -> 12
```

It contains two local key/door puzzles, three ladder shafts, enemies, spikes,
hearts/gold, and one princess in room 12.  `tools/verify_quests.py` checks the
room graph, reciprocal links, shaft geometry, object limits, fixed/editor slot
separation, and the canonical ORIGINAL QUEST block.

## Generated TOORUMS RETRIBUTION

The third fixed quest is a 24-room four-row serpent. Its progression uses rooms
`0-1-2-3-4-5-11-10-9-8-7-6-12-13-14-15-16-17-23-22-21-20-19-18`,
with continuous ladder shafts at `5/11`, `6/12`, and `17/23`. Four local
key/door rooms (`4`, `8`, `16`, and `20`) alternate with platform, enemy,
spike, heart, and treasure rooms. The princess is in room 18. See
`RETRIBUTION.md`.
