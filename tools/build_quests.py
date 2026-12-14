#!/usr/bin/env python3
"""Build Toorum's eight episode slots into the logical game-data image.

Layout:
  slot 0  ORIGINAL QUEST          fixed, recovered canonical Petri quest
  slot 1  MAHARADJA'S REVENGE    fixed, generated quest
  slot 2  TOORUMS RETRIBUTION    fixed, generated 24-room quest
  slot 3-7 .EDITOR SLOT 0..4     writable blank editor slots

The graphics/title region below 0x5000 is preserved byte-for-byte.  Episode
blocks are 0x5000 bytes each and contain 96 128-byte room records at the front.
"""
from pathlib import Path
import sys

HEADER_SIZE = 32
EPISODES = 8
FIRST_EPISODE = 0x5000
EPISODE_SIZE = 0x5000
ROOM_SIZE = 128
ROOM_CELLS = 117
ROOMS = 96
GAME_DATA_SIZE = FIRST_EPISODE + EPISODES * EPISODE_SIZE  # 0x2d000
ORIGINAL_SOURCE = Path(__file__).resolve().parents[1] / "data" / "quests" / "original_quest.bin"

# Logical room values stored in TOORUMSQ.DAT.
DARK=0; EMPTY=1; WALL=2; KEY=3; LADDER=4; GOLD=5; PRINCESS=6; DOOR=7
WYVERN_DOWN=8; WYVERN_UP=9; SPIKES=10; GHOST_RIGHT=11; GHOST_LEFT=12; GHOST_ALT=13; HEART=14
NO_ROOM=0xff


def room(cells=None, links=(NO_ROOM,NO_ROOM,NO_ROOM,NO_ROOM)) -> bytearray:
    if cells is None:
        cells=[DARK]*ROOM_CELLS
    if len(cells)!=ROOM_CELLS:
        raise ValueError("room cells must be 13x9")
    r=bytearray(ROOM_SIZE)
    r[:ROOM_CELLS]=bytes(cells)
    r[117:121]=bytes(links)
    return r


def blank_cells():
    c=[EMPTY]*ROOM_CELLS
    # A simple safe floor.  Side walls are added from the room links.
    for x in range(13):
        c[7*13+x]=WALL
        c[8*13+x]=DARK
    return c


def setc(c,x,y,v):
    if not (0 <= x < 13 and 0 <= y < 9):
        raise ValueError((x,y,v))
    c[y*13+x]=v


def hline(c,y,x0,x1,v=WALL):
    for x in range(x0,x1+1): setc(c,x,y,v)


def vline(c,x,y0,y1,v=WALL):
    for y in range(y0,y1+1): setc(c,x,y,v)


def decorate_boundaries(c, links):
    left,right,up,down=links
    if left==NO_ROOM:
        vline(c,0,0,6,DARK)
    if right==NO_ROOM:
        vline(c,12,0,6,DARK)
    # Normal rooms are closed at the bottom by the row-7 floor.  Down shafts
    # replace one floor column with a ladder below.
    if up==NO_ROOM:
        # A small ceiling cap only where a ladder could otherwise leave the map.
        pass


def add_down_shaft(c, x=6):
    # The upper room does not need a ladder to the top edge.  Capping it at row
    # 1 prevents climbing out through an absent UP link while rows 2..8 provide
    # a clear descent through the floor and across the bottom boundary.
    setc(c,x,1,WALL)
    for y in range(2,9): setc(c,x,y,LADDER)


def add_up_shaft(c, x=6):
    # The lower room receives the player at the top boundary.  Ladder rows 0..7
    # lead down to the normal floor; row 8 remains solid.
    for y in range(0,8): setc(c,x,y,LADDER)


def platform(c,y,x0,x1):
    hline(c,y,x0,x1,WALL)


def make_maharadja() -> bytes:
    """A new 16-room serpentine quest with two key/door puzzles.

    Route (all links are reversible):
      0-1-2-3
            |
      4-5-6-7
      |
      8-9-10-11
               |
      12-13-14-15

    The actual progression snakes 0->1->2->3->7->6->5->4->8->9->10->11
    ->15->14->13->12.  The princess is in room 12.
    """
    links={
        0:(NO_ROOM,1,NO_ROOM,NO_ROOM),
        1:(0,2,NO_ROOM,NO_ROOM),
        2:(1,3,NO_ROOM,NO_ROOM),
        3:(2,NO_ROOM,NO_ROOM,7),
        7:(6,NO_ROOM,3,NO_ROOM),
        6:(5,7,NO_ROOM,NO_ROOM),
        5:(4,6,NO_ROOM,NO_ROOM),
        4:(NO_ROOM,5,NO_ROOM,8),
        8:(NO_ROOM,9,4,NO_ROOM),
        9:(8,10,NO_ROOM,NO_ROOM),
        10:(9,11,NO_ROOM,NO_ROOM),
        11:(10,NO_ROOM,NO_ROOM,15),
        15:(14,NO_ROOM,11,NO_ROOM),
        14:(13,15,NO_ROOM,NO_ROOM),
        13:(12,14,NO_ROOM,NO_ROOM),
        12:(NO_ROOM,13,NO_ROOM,NO_ROOM),
    }
    rooms=[room() for _ in range(ROOMS)]
    for n in range(16):
        c=blank_cells()
        decorate_boundaries(c,links[n])

        # Gentle variation and optional rewards, while retaining an obvious
        # traversable floor from every horizontal entrance to the next.
        if n==0:
            platform(c,3,2,5); vline(c,5,3,6,LADDER)
            setc(c,9,6,GOLD)
        elif n==1:
            platform(c,4,3,9); vline(c,4,4,6,LADDER)
            setc(c,7,3,GOLD); setc(c,10,6,GHOST_LEFT)
        elif n==2:
            # Key on the raised platform opens both stacked doors at the right.
            platform(c,4,2,6); vline(c,4,4,6,LADDER)
            setc(c,3,3,KEY); setc(c,10,5,DOOR); setc(c,10,6,DOOR)
        elif n==3:
            add_down_shaft(c,6); setc(c,3,6,GOLD); setc(c,9,4,WYVERN_DOWN)
        elif n==7:
            add_up_shaft(c,6); setc(c,9,6,GHOST_LEFT); setc(c,3,6,GOLD)
        elif n==6:
            setc(c,4,6,GHOST_RIGHT); setc(c,9,6,GHOST_LEFT); setc(c,6,6,HEART)
        elif n==5:
            platform(c,4,5,10); vline(c,9,4,6,LADDER)
            setc(c,7,3,GOLD); setc(c,3,4,WYVERN_UP)
        elif n==4:
            add_down_shaft(c,6); setc(c,2,6,GHOST_RIGHT); setc(c,10,6,GOLD)
        elif n==8:
            add_up_shaft(c,6); setc(c,9,6,GHOST_LEFT)
        elif n==9:
            # Two-cell spike trench backed by solid row 8; it can be jumped.
            setc(c,6,7,SPIKES); setc(c,10,6,HEART)
        elif n==10:
            # Second local key/door puzzle: the key is reachable before the
            # door stack that protects the right-hand exit.
            platform(c,4,2,6); vline(c,5,4,6,LADDER)
            setc(c,3,3,KEY); setc(c,10,5,DOOR); setc(c,10,6,DOOR)
        elif n==11:
            add_down_shaft(c,6); setc(c,2,6,GHOST_RIGHT); setc(c,10,4,WYVERN_DOWN)
        elif n==15:
            add_up_shaft(c,6); setc(c,3,6,GOLD); setc(c,10,6,GHOST_LEFT)
        elif n==14:
            platform(c,4,2,6); vline(c,5,4,6,LADDER)
            setc(c,4,3,HEART); setc(c,9,6,GHOST_LEFT)
        elif n==13:
            setc(c,6,7,SPIKES)
            setc(c,9,4,WYVERN_UP); setc(c,3,6,GOLD)
        elif n==12:
            # Final chamber.  The goal is on the main floor and cannot be
            # mistaken for a decorative unreachable princess.
            platform(c,4,7,10); setc(c,3,6,PRINCESS); setc(c,9,3,GOLD)

        rooms[n]=room(c,links[n])

    out=bytearray(EPISODE_SIZE)
    for i,r in enumerate(rooms): out[i*ROOM_SIZE:(i+1)*ROOM_SIZE]=r
    return bytes(out)



def make_retribution() -> bytes:
    """A longer 24-room four-row serpent built for hardware playtesting.

    Route:
      0-1-2-3-4-5
                |
      6-7-8-9-10-11
      |
      12-13-14-15-16-17
                     |
      18-19-20-21-22-23

    Progression snakes 0->1->2->3->4->5->11->10->9->8->7->6
    ->12->13->14->15->16->17->23->22->21->20->19->18.
    The princess is in room 18.  Door puzzles remain local to their room so
    no persistent inventory assumption is required.
    """
    links={
        0:(NO_ROOM,1,NO_ROOM,NO_ROOM),
        1:(0,2,NO_ROOM,NO_ROOM),
        2:(1,3,NO_ROOM,NO_ROOM),
        3:(2,4,NO_ROOM,NO_ROOM),
        4:(3,5,NO_ROOM,NO_ROOM),
        5:(4,NO_ROOM,NO_ROOM,11),
        11:(10,NO_ROOM,5,NO_ROOM),
        10:(9,11,NO_ROOM,NO_ROOM),
        9:(8,10,NO_ROOM,NO_ROOM),
        8:(7,9,NO_ROOM,NO_ROOM),
        7:(6,8,NO_ROOM,NO_ROOM),
        6:(NO_ROOM,7,NO_ROOM,12),
        12:(NO_ROOM,13,6,NO_ROOM),
        13:(12,14,NO_ROOM,NO_ROOM),
        14:(13,15,NO_ROOM,NO_ROOM),
        15:(14,16,NO_ROOM,NO_ROOM),
        16:(15,17,NO_ROOM,NO_ROOM),
        17:(16,NO_ROOM,NO_ROOM,23),
        23:(22,NO_ROOM,17,NO_ROOM),
        22:(21,23,NO_ROOM,NO_ROOM),
        21:(20,22,NO_ROOM,NO_ROOM),
        20:(19,21,NO_ROOM,NO_ROOM),
        19:(18,20,NO_ROOM,NO_ROOM),
        18:(NO_ROOM,19,NO_ROOM,NO_ROOM),
    }
    rooms=[room() for _ in range(ROOMS)]
    for n in range(24):
        c=blank_cells()
        decorate_boundaries(c,links[n])

        if n==0:
            platform(c,4,2,5); vline(c,5,4,6,LADDER)
            setc(c,8,6,GOLD); setc(c,10,6,GOLD)
        elif n==1:
            setc(c,4,6,GHOST_RIGHT); setc(c,9,6,GOLD)
        elif n==2:
            setc(c,5,7,SPIKES); setc(c,6,7,SPIKES); setc(c,10,6,HEART)
        elif n==3:
            platform(c,4,3,9); vline(c,4,4,6,LADDER)
            setc(c,7,3,GOLD); setc(c,10,6,GHOST_LEFT)
        elif n==4:
            platform(c,4,2,6); vline(c,4,4,6,LADDER)
            setc(c,3,3,KEY); setc(c,10,5,DOOR); setc(c,10,6,DOOR)
        elif n==5:
            add_down_shaft(c,6); setc(c,2,6,GOLD); setc(c,10,4,WYVERN_DOWN)
        elif n==11:
            add_up_shaft(c,6); setc(c,3,6,GHOST_RIGHT); setc(c,10,6,GOLD)
        elif n==10:
            platform(c,4,5,10); vline(c,9,4,6,LADDER)
            setc(c,7,3,HEART); setc(c,3,4,WYVERN_UP)
        elif n==9:
            setc(c,3,6,GHOST_RIGHT); setc(c,9,6,GHOST_LEFT); setc(c,6,6,GOLD)
        elif n==8:
            platform(c,4,6,10); vline(c,9,4,6,LADDER)
            setc(c,10,3,KEY); setc(c,2,5,DOOR); setc(c,2,6,DOOR)
        elif n==7:
            setc(c,6,7,SPIKES); setc(c,10,6,GOLD); setc(c,3,6,GHOST_RIGHT)
        elif n==6:
            add_down_shaft(c,6); setc(c,10,6,HEART); setc(c,3,4,WYVERN_DOWN)
        elif n==12:
            add_up_shaft(c,6); setc(c,3,6,GOLD); setc(c,10,6,GHOST_LEFT)
        elif n==13:
            platform(c,3,2,5); platform(c,5,8,10)
            vline(c,4,3,6,LADDER); setc(c,9,4,GOLD)
        elif n==14:
            setc(c,4,6,GHOST_RIGHT); setc(c,8,4,WYVERN_UP); setc(c,10,6,HEART)
        elif n==15:
            setc(c,5,7,SPIKES); setc(c,6,7,SPIKES); setc(c,9,6,GOLD)
        elif n==16:
            platform(c,4,2,6); vline(c,5,4,6,LADDER)
            setc(c,3,3,KEY); setc(c,10,5,DOOR); setc(c,10,6,DOOR); setc(c,7,3,GOLD)
        elif n==17:
            add_down_shaft(c,6); setc(c,2,6,GHOST_RIGHT); setc(c,10,4,WYVERN_DOWN)
        elif n==23:
            add_up_shaft(c,6); setc(c,3,6,HEART); setc(c,10,6,GHOST_LEFT)
        elif n==22:
            platform(c,4,3,8); vline(c,7,4,6,LADDER)
            setc(c,5,3,GOLD); setc(c,10,6,GHOST_LEFT)
        elif n==21:
            setc(c,3,6,GHOST_RIGHT); setc(c,9,4,WYVERN_UP); setc(c,6,6,GOLD)
        elif n==20:
            platform(c,4,6,10); vline(c,9,4,6,LADDER)
            setc(c,10,3,KEY); setc(c,2,5,DOOR); setc(c,2,6,DOOR)
        elif n==19:
            setc(c,5,7,SPIKES); setc(c,6,7,SPIKES); setc(c,10,6,HEART)
            setc(c,3,6,GHOST_RIGHT)
        elif n==18:
            platform(c,4,7,10); setc(c,3,6,PRINCESS); setc(c,9,3,GOLD)

        rooms[n]=room(c,links[n])

    out=bytearray(EPISODE_SIZE)
    for i,r in enumerate(rooms): out[i*ROOM_SIZE:(i+1)*ROOM_SIZE]=r
    return bytes(out)

def make_editor_template() -> bytes:
    out=bytearray(EPISODE_SIZE)
    # Make every numbered room a safe blank workspace.  Links are intentionally
    # absent until the author creates them in LINK mode.
    c=blank_cells(); decorate_boundaries(c,(NO_ROOM,NO_ROOM,NO_ROOM,NO_ROOM))
    r=room(c)
    for i in range(ROOMS): out[i*ROOM_SIZE:(i+1)*ROOM_SIZE]=r
    return bytes(out)


def put_header(dat,slot,name,time_limit):
    raw=name.encode('ascii')
    if len(raw)>29: raise ValueError(name)
    off=slot*HEADER_SIZE
    dat[off:off+HEADER_SIZE]=b'\0'*HEADER_SIZE
    dat[off:off+len(raw)]=raw
    dat[off+30:off+32]=int(time_limit).to_bytes(2,'big')


def main():
    if len(sys.argv)!=2:
        raise SystemExit('usage: build_quests.py TOORUMSQ.DAT')
    path=Path(sys.argv[1])
    dat=bytearray(path.read_bytes())
    if len(dat)<FIRST_EPISODE:
        raise SystemExit('ERROR: game DAT is too small for graphics/header region')
    # Grow by exactly one 0x5000 episode relative to the historical 160 KiB
    # image.  No AVR RAM/flash is consumed by this growth.
    dat=dat[:FIRST_EPISODE] + bytearray(GAME_DATA_SIZE-FIRST_EPISODE)

    original=ORIGINAL_SOURCE.read_bytes()
    if len(original)!=EPISODE_SIZE:
        raise SystemExit(f'ERROR: {ORIGINAL_SOURCE} must be {EPISODE_SIZE} bytes')
    maharadja=make_maharadja()
    retribution=make_retribution()
    editor=make_editor_template()

    put_header(dat,0,'ORIGINAL QUEST',250)
    put_header(dat,1,"MAHARADJA'S REVENGE",762)
    put_header(dat,2,'TOORUMS RETRIBUTION',900)
    for i in range(5): put_header(dat,3+i,f'.EDITOR SLOT {i}',255)

    blocks=[original,maharadja,retribution]+[editor]*5
    for i,b in enumerate(blocks):
        off=FIRST_EPISODE+i*EPISODE_SIZE
        dat[off:off+EPISODE_SIZE]=b

    path.write_bytes(dat)
    print(f'Built 8 Toorum episode slots in {path}: {len(dat)} bytes (0x{len(dat):X})')
    print('  0 ORIGINAL QUEST (fixed)')
    print("  1 MAHARADJA'S REVENGE (new 16-room quest)")
    print('  2 TOORUMS RETRIBUTION (new 24-room quest)')
    print('  3..7 five writable editor slots')

if __name__=='__main__':
    main()
