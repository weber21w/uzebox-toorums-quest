#!/usr/bin/env python3
"""Static checks for Toorum's single-file packrom data/save layout."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAME_DATA_SIZE = 184320
SCORE_SIZE = 1024
PAYLOAD_SIZE = GAME_DATA_SIZE + SCORE_SIZE
UZE_DATA_BASE = 61952
EPISODES = 8


def text(name): return (ROOT / name).read_text(encoding="latin1")
def require(ok, message):
    if not ok: raise SystemExit("ERROR: " + message)


def main():
    defines=text('toorum_defines.h'); sd=text('sdstuff.h'); game=text('TOORUMQU.c'); room=text('room.h')
    info=text('gameinfo.properties'); mk=text('default/Makefile')
    dat=ROOT/'default/TOORUMSQ.DAT'; payload=ROOT/'default/TOORUMPK.DAT'

    require('#define SD_DATA_FILE_NAME            "TOORUMQU.UZE"' in defines,'runtime file is not packed UZE')
    require('SD_DATA_FILE_BASE            (uint32_t)(61952UL)' in defines,'embedded payload base is not 61952')
    require('SD_MAX_EPISODES\t\t\t\t(uint32_t)(8UL)' in defines,'episode count is not eight')
    require('SD_PACKED_GAME_DATA_SIZE     (uint32_t)(184320UL)' in defines,'game-data size is not 180 KiB')
    require('SD_HIGH_SCORE_STORAGE_SIZE   (uint32_t)(SD_SECTOR_SIZE*2UL)' in defines,'score storage is not two sectors')
    require('SD_HIGH_SCORE_OFFSET         (uint32_t)(SD_PACKED_GAME_DATA_SIZE)' in defines,'score storage is not after game data')
    require('SD_SAVE_FILE_NAME' not in defines and '_HISCORE.DAT' not in defines+sd+game,'obsolete external score file remains')
    require('dependency=TOORUMPK.DAT' in info,'packrom dependency missing')
    require('mouse=support' in info,'mouse support metadata missing')
    require('sd_data_file_active' not in sd,'obsolete active-file routing byte remains')
    require('return pf_lseek(offset + SD_DATA_FILE_BASE);' in sd,'logical seeks are not rebased')
    require('UZE_PAYLOAD = TOORUMPK.DAT' in mk,'Makefile does not define combined payload')
    require('$(PYTHON) $(QUEST_TOOL) TOORUMSQ.DAT' in mk,'quest image is not rebuilt before payload')
    require('$(PYTHON) $(UZE_DEP_VERIFY) $@ $(UZE_PAYLOAD)' in mk,'packed dependency is not verified')

    for name,src in (('TOORUMQU.c',game),('room.h',room),('sdstuff.h',sd)):
        for line in src.splitlines():
            if 'pf_lseek(' in line and 'return pf_lseek(offset + SD_DATA_FILE_BASE);' not in line:
                require(False,f'unrebased pf_lseek remains in {name}: {line.strip()}')

    require(dat.stat().st_size==GAME_DATA_SIZE,f'TOORUMSQ.DAT must be {GAME_DATA_SIZE} bytes')
    vm = (ROOT/'audio-coproc/player.code.bin').read_bytes() + (ROOT/'audio-coproc/player.data.bin').read_bytes()
    vm += bytes(-len(vm) % 512)
    require(payload.stat().st_size==PAYLOAD_SIZE+len(vm),'coprocessor payload size mismatch')
    raw_dat=dat.read_bytes(); raw_payload=payload.read_bytes()
    require(raw_payload[:GAME_DATA_SIZE]==raw_dat,'combined payload does not begin with exact game DAT')
    require(raw_payload[PAYLOAD_SIZE:]==vm,'coprocessor player is not embedded after the score sectors')
    score=raw_payload[GAME_DATA_SIZE:]
    require(score[510:512]==b'TQ' and score[1022:1024]==b'TQ','score sector signatures missing')
    episode_end=0x5000 + EPISODES*0x5000
    require(GAME_DATA_SIZE==episode_end,'game DAT is not exactly the eight episode allocation')
    require((UZE_DATA_BASE%512)==0 and (GAME_DATA_SIZE%512)==0,'payload/save sectors lost alignment')

    print('Embedded Toorum data + save routing verified')
    print(f'  game DAT: {GAME_DATA_SIZE} bytes, exactly 8 episode slots')
    print(f'  preallocated score storage: {SCORE_SIZE} bytes (2 sectors) at logical 0x{GAME_DATA_SIZE:X}')
    print(f'  packrom payload: {PAYLOAD_SIZE} bytes')
    print(f'  UZE payload base: {UZE_DATA_BASE} (512-byte aligned)')
    print('  runtime file: TOORUMQU.UZE only; no separately deployed DAT/high-score file')
    return 0

if __name__=='__main__': raise SystemExit(main())
