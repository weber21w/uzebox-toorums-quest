#!/usr/bin/env python3
"""Optional CUzeboxEX test: native/ESP audio, SELECT bypass, stack and lost link."""
import argparse
import json
import os
import shutil
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--emulator', type=Path, required=True)
    p.add_argument('--frames', type=int, default=1500, help='sustained enhanced music frames')
    p.add_argument('--output', type=Path, default=Path('/tmp/toorum-audio-test'))
    p.add_argument('--cases', nargs='+', help='run only these named cases')
    a = p.parse_args()
    sys.path.insert(0, str(a.emulator.resolve().parent/'tools'))
    from cuzebox_api import CUzeBoxApi
    symbols = {x[2]: int(x[0], 16) & 65535 for line in
               subprocess.check_output(['avr-nm', '-n', str(ROOT/'default/TOORUMQU.elf')], text=True).splitlines()
               if len(x := line.split()) == 3}
    a.output.mkdir(parents=True, exist_ok=True)
    results = []
    # Explicitly select ESP hardware. The UZE advertises support, not a forced
    # emulator route; disconnected and SELECT-bypass cases remain native.
    for name, route, model, bypass in [('native',0,1,False), ('esp8266',1,1,False),
                                       ('esp32',1,2,False), ('select',1,1,True),
                                       ('editor_native',0,1,False), ('editor_esp',1,1,False),
                                       ('pause_esp',1,1,False), ('pause_native',0,1,False),
                                       ('pause_select',1,1,True), ('esp115200',1,1,False),
                                       ('pause_esp115200',1,1,False)]:
        if a.cases and name not in a.cases: continue
        with tempfile.TemporaryDirectory(prefix='tq-emu-') as temp:
            folder = Path(temp)
            cfg = folder/'config.cfg'
            baud = 115200 if '115200' in name else 9600
            cfg.write_text(f'ResidentBootloader=0\nSerialRoute="{route}"\nEspEmulationModel="{model}"\nBaud="{baud}"\n')
            rom = folder/'TOORUMQU.UZE'
            shutil.copy2(ROOT/'default/TOORUMQU.uze', rom)
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
            with (a.output/(name+'.log')).open('w') as log:
                proc = subprocess.Popen([str(a.emulator.resolve()), '--headless', '--unthrottled', '--paused',
                    '--config', str(cfg), '--api-port', str(port), str(rom)],
                    cwd=folder, stdout=log, stderr=log,
                    env=dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy'))
                api = CUzeBoxApi(port=port, timeout=30)
                def cmd(s):
                    result = api.command(s)
                    assert result.get('ok'), (s, result)
                    return result
                def run(n):
                    cmd(f'RUN_FRAMES {n}'); api.wait_run_complete(60)
                    assert not cmd('STACK_PROBE STATUS')['floor_hits'], 'AVR stack collided with globals'
                def mem(key, n=1): return cmd(f'READ_MEM SRAM {symbols[key]} {n}')['values']
                def press(mask):
                    cmd(f'PACKET_INPUT 0 {mask} 16'); run(4)
                    cmd('PACKET_INPUT 0 0 16'); run(8)
                try:
                    api.wait_ready(30)
                    cmd(f'PACKET_INPUT 0 {4 if bypass else 0} 16') # SELECT
                    cmd('PACKET_INPUT 1 0 16')
                    cmd('STACK_PROBE ON')
                    cmd(f'STACK_PROBE FLOOR {symbols["__bss_end"]} BREAK')
                    run(150)
                    enhanced = bool(route and not bypass)
                    assert mem('tq_mix_mode')[0] == enhanced, (name, mem('tq_mix_mode'))
                    cmd('PACKET_INPUT 0 0 16')
                    # Reach the title and enter a real game through pad packets.
                    run(1300)
                    if name.startswith('editor_'):
                        press(32); press(8); run(80)  # CREATE
                        press(8); run(120)           # first writable episode
                        assert mem('sd_episode')[0] >= 3
                        press(256)                  # paint a tile
                        for _ in range(3): press(4) # NAME modal
                        run(30); press(1); run(60)   # cancel name change
                        press(12); run(120)          # START+SELECT saves and exits
                        assert mem('tq_mix_mode')[0] == enhanced
                        result = dict(case=name, stack=cmd('STACK_PROBE STATUS'))
                        results.append(result)
                        print('PASS', name, 'save/name/exit; minimum SP', result['stack']['minimum_sp'], flush=True)
                        continue
                    press(8); run(80)  # PLAY
                    press(8); run(80)  # episode
                    for _ in range(10):
                        if mem('petri_play_song')[0]: break
                        press(8); run(30)  # finish/advance both story pages
                    assert mem('petri_play_song')[0], (name, 'game did not start')
                    if name.startswith('pause_'):
                        press(8)  # pause
                        assert mem('petri_play_song') == [0]
                        backup = mem('ram_tiles', 209)
                        player = mem('p', 25)
                        disk = mem('fs', 42)
                        press(32); press(32)  # AUDIO
                        footer = cmd(f'READ_MEM SRAM {symbols["vram"] + 17*30 + 9} 13')['values']
                        assert len(set(footer)) == 1, (name, 'pause footer was not removed', footer)
                        def label(word):
                            tiles = cmd(f'READ_MEM SRAM {symbols["vram"] + 14*30 + 15} 8')['values']
                            assert tiles == [36 + ord(c) - 64 for c in word], (name, word, tiles)
                        for _ in range(3):
                            press(64)  # Original
                            assert mem('tq_mix_mode') == [0]
                            label('ORIGINAL')
                            press(128)  # Enhanced, if available
                            assert mem('tq_mix_mode') == [int(bool(route))]
                            label('ENHANCED' if route else 'ORIGINAL')
                            assert mem('ram_tiles', 209) == backup, 'pause background was overwritten'
                            assert mem('p', 25) == player and mem('fs', 42) == disk
                        capture = cmd('SCREENSHOT_CAPTURE')
                        picture = bytearray()
                        while len(picture) < capture['size']:
                            picture.extend(cmd(f'SCREENSHOT_READ {len(picture)} 4096')['values'])
                        (a.output/(name+'.png')).write_bytes(picture)
                        cmd('SCREENSHOT_CLEAR')
                        press(16); press(64)  # MUSIC off
                        assert mem('trackNo') == [0]
                        press(32); press(64); press(128)  # switch while off
                        assert mem('trackNo') == [0] and mem('petri_play_song') == [0]
                        press(8); run(90)  # resume with music off
                        assert mem('petri_play_song') == [0]
                        press(8); press(32); press(128)  # pause and MUSIC on
                        press(32); press(64)  # AUDIO Original
                        cmd('AUDIO_SCOPE ENABLE'); cmd('AUDIO_SCOPE CLEAR')
                        paused_time = int.from_bytes(bytes(mem('p', 25)[11:15]), 'little')
                        press(128 | 8); run(120)  # enable Enhanced and resume together
                        enhanced = bool(route)
                        assert mem('tq_mix_mode') == [int(enhanced)]
                        assert mem('trackNo') == [1] and mem('petri_play_song') == [1]
                        assert int.from_bytes(bytes(mem('p', 25)[11:15]), 'little') < paused_time, 'START did not resume gameplay'
                        run(30)
                        audio = cmd('AUDIO_SCOPE SOURCE 4096')
                        assert audio['rate'] == (31468 if enhanced else 15734)
                        output = cmd('AUDIO_SCOPE STATUS')
                        assert output['peak_left'] > 500, (audio, output, mem('tq_mailbox', 14))
                        press(8); press(16); press(8)  # UP wraps to QUIT
                        assert mem('p', 25)[24] == 1, 'QUIT selected the wrong row'
                        results.append(dict(case=name, rate=audio['rate'], stack=cmd('STACK_PROBE STATUS')))
                        print('PASS', name, 'repeated switches, music off/on, resume and quit', flush=True)
                        continue
                    cmd('AUDIO_SCOPE ENABLE'); cmd('AUDIO_SCOPE CLEAR')
                    remaining = a.frames if name == 'esp8266' else 120
                    while remaining:
                        chunk = min(remaining, 500); run(chunk); remaining -= chunk
                        assert mem('tq_mix_mode')[0] == enhanced, (name, 'unexpected fallback')
                    audio = cmd('AUDIO_SCOPE SOURCE 4096')
                    assert audio['rate'] == (31468 if enhanced else 15734), audio
                    assert audio['max'] - audio['min'] > 8, (name, 'silent output')
                    result = dict(case=name, rate=audio['rate'], minimum=audio['min'], maximum=audio['max'],
                                  stack=cmd('STACK_PROBE STATUS'))
                    if name == 'esp8266':
                        # Exercise sustained service delay, then verify native recovery.
                        episode = mem('sd_episode')
                        cmd('SERIAL_SET COPROC_APU_EXTRA_US 50000'); run(90)
                        assert mem('tq_mix_mode') == [0] and mem('sd_episode') == episode
                        assert cmd('AUDIO_SCOPE STATUS')['source_rate'] == 15734
                        assert mem('petri_play_song') == [1]
                        result['lost_link_fallback'] = True
                    results.append(result)
                    print('PASS', name, result['rate'], 'Hz; minimum SP', result['stack']['minimum_sp'], flush=True)
                finally:
                    api.close(); proc.terminate()
                    try: proc.wait(5)
                    except subprocess.TimeoutExpired: proc.kill(); proc.wait()
    (a.output/'results.json').write_text(json.dumps(results, indent=2)+'\n')

if __name__ == '__main__': main()
