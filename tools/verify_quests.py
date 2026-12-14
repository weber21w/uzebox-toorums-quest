#!/usr/bin/env python3
"""Validate the eight-slot Toorum image: three fixed quests + five editor slots."""
from pathlib import Path
from collections import deque, Counter
import hashlib

ROOT=Path(__file__).resolve().parents[1]
DAT=ROOT/'default'/'TOORUMSQ.DAT'
ORIG=ROOT/'data'/'quests'/'original_quest.bin'

EPISODES=8; FIRST=0x5000; EPSIZE=0x5000; RSIZE=128; ROOMS=96; CELLS=117
NO=0xff
DARK=0; EMPTY=1; WALL=2; KEY=3; LADDER=4; GOLD=5; PRINCESS=6; DOOR=7
WYVD=8; WYVU=9; SPIKES=10; GHOSTR=11; GHOSTL=12; GHOSTA=13; HEART=14
STATEFUL={KEY,GOLD,DOOR,HEART}
ENEMIES={WYVD,WYVU,GHOSTR,GHOSTL,GHOSTA}


def need(ok,msg):
    if not ok: raise SystemExit('FAIL: '+msg)

def header(dat,i):
    h=dat[i*32:(i+1)*32]
    return h[:30].split(b'\0',1)[0].decode('ascii'),int.from_bytes(h[30:32],'big')

def rec(block,r): return block[r*RSIZE:(r+1)*RSIZE]
def cell(rr,x,y): return rr[y*13+x]

def main():
    dat=DAT.read_bytes(); orig=ORIG.read_bytes()
    need(len(dat)==0x2d000,f'DAT size {len(dat)} != 0x2d000')
    need(len(orig)==EPSIZE,'original quest source block has wrong size')
    names=[header(dat,i) for i in range(EPISODES)]
    expected=[('ORIGINAL QUEST',250),("MAHARADJA'S REVENGE",762),('TOORUMS RETRIBUTION',900)]+[(f'.EDITOR SLOT {i}',255) for i in range(5)]
    need(names==expected,f'episode headers differ: {names}')

    blocks=[dat[FIRST+i*EPSIZE:FIRST+(i+1)*EPSIZE] for i in range(EPISODES)]
    need(blocks[0]==orig,'slot 0 no longer matches canonical original quest source')
    need(blocks[1]!=blocks[0],'new quest duplicates ORIGINAL QUEST')
    need(blocks[2]!=blocks[0] and blocks[2]!=blocks[1],'third quest duplicates another fixed quest')
    need(len({hashlib.sha256(b).digest() for b in blocks[3:]})==1,'editor templates differ')
    need(all(blocks[3]!=blocks[i] for i in range(3)),'editor template duplicates a fixed quest')

    q=blocks[1]
    # Generated route must be a reversible 16-room serpent.
    route=[0,1,2,3,7,6,5,4,8,9,10,11,15,14,13,12]
    used=set(route)
    links={}
    princess=[]
    for r in range(ROOMS):
        rr=rec(q,r); cells=rr[:CELLS]; lk=tuple(rr[117:121]); links[r]=lk
        need(all(v<=14 for v in cells),f'room {r} has invalid logical tile value')
        need(sum(v in STATEFUL for v in cells)<=8,f'room {r} exceeds roomstate 8-bit limit')
        need(sum(v in ENEMIES for v in cells)<=4,f'room {r} exceeds MAX_ENEMIES')
        for idx,v in enumerate(cells):
            if v==PRINCESS: princess.append((r,idx%13,idx//13))
        if r not in used:
            need(lk==(NO,NO,NO,NO),f'unused room {r} has links {lk}')

    need(princess==[(12,3,6)],f'expected one reachable princess in room 12, got {princess}')
    # Link reciprocity and range.
    opposite=(1,0,3,2)
    for r in used:
        for d,t in enumerate(links[r]):
            if t==NO: continue
            need(t in used,f'room {r} links outside generated quest to {t}')
            need(links[t][opposite[d]]==r,f'room {r} dir {d} link {t} is not reciprocal')

    # Graph reachability from room zero.
    seen={0}; dq=deque([0])
    while dq:
        r=dq.popleft()
        for t in links[r]:
            if t!=NO and t not in seen: seen.add(t); dq.append(t)
    need(used<=seen,f'unreachable generated rooms: {sorted(used-seen)}')
    need(12 in seen,'princess room is unreachable in room graph')

    # Route order must be directly connected pair by pair.
    for a,b in zip(route,route[1:]):
        need(b in links[a],f'route break {a}->{b}')

    # Horizontal entrances use an open row-6 corridor; closed sides get walls.
    for r in used:
        rr=rec(q,r)
        left,right,up,down=links[r]
        need(cell(rr,0,6) not in (DARK,WALL,DOOR) if left!=NO else cell(rr,0,6) in (DARK,WALL,DOOR),
             f'room {r} left edge does not match link')
        need(cell(rr,12,6) not in (DARK,WALL,DOOR) if right!=NO else cell(rr,12,6) in (DARK,WALL,DOOR),
             f'room {r} right edge does not match link')

    # Vertical transitions are deliberately standardized and therefore do not
    # depend on jump reach: upper rooms descend on a ladder through row 8;
    # lower rooms receive the player on a ladder at row 0.
    for top,bottom in ((3,7),(4,8),(11,15)):
        a=rec(q,top); b=rec(q,bottom)
        need(links[top][3]==bottom and links[bottom][2]==top,f'vertical pair {top}/{bottom} links wrong')
        need(all(cell(a,6,y)==LADDER for y in range(2,9)),f'upper shaft room {top} ladder incomplete')
        need(all(cell(b,6,y)==LADDER for y in range(0,8)),f'lower shaft room {bottom} ladder incomplete')

    # Both progression doors have local keys; collecting either key removes all
    # doors in that room exactly as the runtime expects.
    for r in (2,10):
        c=Counter(rec(q,r)[:CELLS])
        need(c[KEY]==1 and c[DOOR]==2,f'room {r} key/door puzzle malformed: {c}')

    # TOORUMS RETRIBUTION: a longer 24-room four-row serpent.
    q3=blocks[2]
    route3=[0,1,2,3,4,5,11,10,9,8,7,6,12,13,14,15,16,17,23,22,21,20,19,18]
    used3=set(route3)
    links3={}
    princess3=[]
    for r in range(ROOMS):
        rr=rec(q3,r); cells=rr[:CELLS]; lk=tuple(rr[117:121]); links3[r]=lk
        need(all(v<=14 for v in cells),f'retribution room {r} has invalid logical tile value')
        need(sum(v in STATEFUL for v in cells)<=8,f'retribution room {r} exceeds roomstate 8-bit limit')
        need(sum(v in ENEMIES for v in cells)<=4,f'retribution room {r} exceeds MAX_ENEMIES')
        for idx,v in enumerate(cells):
            if v==PRINCESS: princess3.append((r,idx%13,idx//13))
        if r not in used3:
            need(lk==(NO,NO,NO,NO),f'unused retribution room {r} has links {lk}')
    need(princess3==[(18,3,6)],f'expected one princess in retribution room 18, got {princess3}')
    opposite=(1,0,3,2)
    for r in used3:
        for d,t in enumerate(links3[r]):
            if t==NO: continue
            need(t in used3,f'retribution room {r} links outside quest to {t}')
            need(links3[t][opposite[d]]==r,f'retribution room {r} dir {d} link {t} is not reciprocal')
    seen3={0}; dq=deque([0])
    while dq:
        r=dq.popleft()
        for t in links3[r]:
            if t!=NO and t not in seen3: seen3.add(t); dq.append(t)
    need(used3<=seen3,f'unreachable retribution rooms: {sorted(used3-seen3)}')
    for a,b in zip(route3,route3[1:]):
        need(b in links3[a],f'retribution route break {a}->{b}')
    for top,bottom in ((5,11),(6,12),(17,23)):
        a=rec(q3,top); b=rec(q3,bottom)
        need(links3[top][3]==bottom and links3[bottom][2]==top,f'retribution vertical pair {top}/{bottom} links wrong')
        need(all(cell(a,6,y)==LADDER for y in range(2,9)),f'retribution upper shaft room {top} incomplete')
        need(all(cell(b,6,y)==LADDER for y in range(0,8)),f'retribution lower shaft room {bottom} incomplete')
    for r in (4,8,16,20):
        c=Counter(rec(q3,r)[:CELLS])
        need(c[KEY]==1 and c[DOOR]==2,f'retribution room {r} key/door puzzle malformed: {c}')

    # Blank editor slots: every room is a safe floor workspace with no links or
    # stateful objects, so an untouched slot cannot contain accidental quest data.
    e=blocks[3]
    for r in range(ROOMS):
        rr=rec(e,r)
        need(tuple(rr[117:121])==(NO,NO,NO,NO),f'editor room {r} has a link')
        need(not any(v in STATEFUL|ENEMIES|{PRINCESS,SPIKES} for v in rr[:CELLS]),f'editor room {r} is not blank')
        need(all(cell(rr,x,7)==WALL for x in range(13)),f'editor room {r} floor missing')

    print('Toorum eight-slot quest image verified')
    print('  slots: 3 fixed quests + 5 writable editor slots')
    print('  ORIGINAL QUEST: canonical 0x5000-byte source preserved')
    print("  MAHARADJA'S REVENGE: 16-room reversible serpent quest")
    print('  TOORUMS RETRIBUTION: new 24-room four-row serpent quest')
    print('  route: 0-1-2-3-7-6-5-4-8-9-10-11-15-14-13-12')
    print('  progression: two local key/door puzzles; three ladder shafts; one reachable princess')
    print('  constraints: <=8 stateful objects and <=4 enemies in every room')
    print('  retribution progression: four local key/door puzzles; three ladder shafts; one reachable princess')
    print('  editor slots: 5 identical safe blank 96-room workspaces')

if __name__=='__main__': main()
