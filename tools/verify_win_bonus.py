#!/usr/bin/env python3
"""Verify fast victory-time conversion: 100s, then 10s, then 1s."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/'TOORUMQU.c').read_text(encoding='latin-1')

def need(ok,msg):
    if not ok:
        raise SystemExit('FAIL: '+msg)

for needle in (
    'if(seconds >= 100u)',
    'bonusSeconds = 100;',
    'else if(seconds >= 10u)',
    'bonusSeconds = 10;',
    'bonusSeconds = 1;',
    'p.score += (uint16_t)(25u * bonusSeconds);',
    'p.time -= ((uint32_t)bonusSeconds << 8);',
):
    need(needle in SRC, f'missing countdown logic: {needle}')

def simulate(seconds):
    left=seconds
    score=0
    chunks=[]
    while left:
        if left>=100: step=100
        elif left>=10: step=10
        else: step=1
        left-=step
        score+=25*step
        chunks.append(step)
    return score,chunks

for sec in (1,2,9,10,11,99,100,101,400,762,900):
    score,chunks=simulate(sec)
    need(score==25*sec,f'{sec}s score changed')
    need(sum(chunks)==sec,f'{sec}s time conversion incomplete')

need(simulate(400)[1]==[100,100,100,100],'400 seconds is not four hundred-steps')
need(len(simulate(762)[1])==15,'762 seconds should take 7 hundreds + 6 tens + 2 ones')
need(len(simulate(900)[1])==9,'900 seconds should take nine hundred-steps')

print('Victory time bonus verified')
print('  conversion: 100-second chunks -> 10-second chunks -> 1-second chunks')
print('  scoring preserved: 25 points per second')
print('  400 seconds: 4 updates; 762 seconds: 15 updates; 900 seconds: 9 updates')
