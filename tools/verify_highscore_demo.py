#!/usr/bin/env python3
from pathlib import Path
root=Path(__file__).resolve().parents[1]
c=(root/'TOORUMQU.c').read_text(encoding='latin1')
sd=(root/'sdstuff.h').read_text(encoding='latin1')
pl=(root/'player.h').read_text(encoding='latin1')
defines=(root/'toorum_defines.h').read_text(encoding='latin1')
payload=(root/'default/TOORUMPK.DAT').read_bytes()

def need(cond,msg):
    if not cond: raise SystemExit('FAIL: '+msg)

need('uint8_t SD_ReadHighScoreTable(void)' in sd,'score read helper missing')
need('uint8_t SD_WriteHighScoreTable(void)' in sd,'score write helper missing')
need('uint16_t SD_HighScoreTableOffset(void)' in sd,'128-byte score slot helper missing')
for fn in ('SD_ReadHighScoreTable','SD_WriteHighScoreTable'):
    body=sd.split('uint8_t '+fn,1)[1].split('\n}',1)[0]
    need('SD_OpenFile(SD_DATA_FILE_NAME)' in body,fn+' does not reopen TOORUMQU.UZE')
    need('(sd_episode >> 2)' in body,fn+' does not select one of two score sectors')
need('_HISCORE.DAT' not in sd+c+defines,'external high-score file reference remains')
need('if(++idleticks > 60*30)' in c,'title attract timeout is not 30 seconds')
need('uint16_t off = SD_HighScoreTableOffset();' in c,'display does not use sector-local score slot')
need('const uint16_t highScoreBase = SD_HighScoreTableOffset();' in c,'entry does not use sector-local score slot')
need('for(int8_t i=(int8_t)SD_MAX_HIGH_SCORE_ENTRIES-1; i>(int8_t)place; i--)' in c,'direct insertion missing')
need('default_high_score_data' not in c+defines+sd,'default score table still consumes flash')

GAME=184320; SECTOR=512; SCORE_STORAGE=1024; ENTRIES=7; ES=10; EPS=8; STRIDE=128
need(len(payload)==GAME+SCORE_STORAGE,f'combined payload size is {len(payload)}')
scores=payload[GAME:]
expected=[2800,2700,2600,2500,2400,2300,2200]
for sec in range(2): need(scores[sec*SECTOR+510:sec*SECTOR+512]==b'TQ',f'score sector {sec} signature missing')
for ep in range(EPS):
    sec=ep>>2; base=sec*SECTOR+(ep&3)*STRIDE
    vals=[(scores[base+i*ES+8]<<8)|scores[base+i*ES+9] for i in range(ENTRIES)]
    need(vals==expected,f'default score table mismatch episode {ep}: {vals}')

# Simulate every insertion position and ensure only the selected 128-byte slot changes.
for ep in range(EPS):
    sec=ep>>2; local=(ep&3)*STRIDE; secbase=sec*SECTOR
    for place in range(ENTRIES):
        buf=bytearray(scores[secbase:secbase+SECTOR]); original=bytes(buf)
        new_score=2850-place*100
        for i in range(ENTRIES-1,place,-1):
            dst=local+i*ES; src=dst-ES; buf[dst:dst+ES]=buf[src:src+ES]
        ins=local+place*ES; buf[ins:ins+8]=b'NEWHISCR'; buf[ins+8:ins+10]=new_score.to_bytes(2,'big')
        vals=[int.from_bytes(buf[local+i*ES+8:local+i*ES+10],'big') for i in range(ENTRIES)]
        need(vals==sorted(vals,reverse=True),f'score order failed ep{ep} place{place}')
        for other in range(4):
            if other==(ep&3): continue
            ob=other*STRIDE
            need(buf[ob:ob+STRIDE]==original[ob:ob+STRIDE],f'ep{ep} insert touched neighboring slot {other}')

for n,line in enumerate(pl.splitlines(),1):
    if 'TriggerFx(' in line and '//' != line.lstrip()[:2]: need('!demo_playing' in line,f'player.h:{n} gameplay SFX not demo guarded')
need('if(!demo_playing) TriggerFx(SOUND_GOLD,255,true);' in c,'win/time bonus SFX not demo guarded')

print('Toorum packed high-score + attract regression verified')
print('  title/demo idle timeout: 30 seconds')
print('  scores: 8 independent 7-entry tables in two preallocated UZE sectors')
print('  score slots: 128 bytes each, four per 512-byte Petit FatFs sector')
print('  runtime save file: TOORUMQU.UZE; no extension and no external _HISCORE.DAT')
print('  demo/attract: gameplay SFX suppressed; music/title UI SFX unchanged')
