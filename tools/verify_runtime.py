#!/usr/bin/env python3
"""Execute game/editor C functions against mocked SD, video and input hardware."""
from pathlib import Path
import os
import re
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def function(source: str, name: str) -> str:
    match = re.search(rf"^(?:static\s+)?(?:inline\s+)?\w+\s+{name}\s*\([^;]*?\)\s*\{{", source, re.M)
    if not match:
        raise RuntimeError(f"missing function: {name}")
    depth = 1
    for token in re.finditer(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]',
                             source[match.end():], re.S):
        if token[0] == '{': depth += 1
        elif token[0] == '}': depth -= 1
        if not depth:
            return source[match.start():match.end()+token.end()]
    raise RuntimeError(f"unclosed function: {name}")


def main() -> None:
    game = (ROOT/'TOORUMQU.c').read_text(encoding='latin1')
    defs = (ROOT/'toorum_defines.h').read_text(encoding='latin1')
    player = (ROOT/'player.h').read_text(encoding='latin1')
    room = (ROOT/'room.h').read_text(encoding='latin1')
    macros = '\n'.join(line for line in (defs+'\n'+game+'\n'+player).splitlines()
                       if line.startswith('#define '))
    layout = re.search(r'typedef struct\{.*?\}Player;', defs, re.S)[0]
    assets = re.search(r'const uint8_t roomNibbleToByte\[\].*?\n};', defs, re.S)[0]
    assets += '\n'+re.search(r'^static const char editor_limit_message.*;', game, re.M)[0]
    charset = re.search(r'const char charset\[\].*?;', defs)[0]
    caches = '\n'.join(re.findall(r'^static uint(?:8|16)_t hud_.*;', player, re.M))
    fixture = (ROOT/'tools/tests/runtime.c').read_text()
    pieces = [function(defs, 'charToTile'), function(defs, 'SetMapTile'), function(room, 'RamifyRoom')]
    pieces[1] = pieces[1].replace('{', '{\n\tdraw_calls++;', 1)
    for name in ('EditorReadMapTile', 'EditorMousePort', 'EditorMousePointer', 'EditorHit',
                 'EditorCycleChar', 'EditorEncodeTile', 'EditorLoadRoom',
                 'EditorBeginSectorBuffer', 'EditorEndSectorBuffer', 'EditorTileGroup',
                 'EditorCanPlaceTile', 'EditorRoomWithinLimits', 'EditorSaveRoomData',
                 'EditorWriteTime', 'EditorEditName'):
        pieces.append(function(game, name))
    for name in ('initPlayer', 'updatePlayer', 'ClearScoreBarSection', 'updateScoreBar'):
        pieces.append(function(player, name))
    source = fixture.replace('/* GAME_TYPES */', macros+'\n'+layout+'\n'+assets+'\n'+charset+'\n'+caches)
    source = source.replace('/* GAME_FUNCTIONS */', '\n\n'.join(pieces))
    with tempfile.TemporaryDirectory(prefix='toorum-runtime-') as temp:
        c_file = Path(temp)/'runtime.c'
        binary = Path(temp)/'runtime'
        c_file.write_bytes(source.encode('latin1'))
        command = shlex.split(os.environ.get('HOST_CC', 'cc'))
        subprocess.run(command+['-std=c99', '-O1', '-Wall', '-Wextra', '-Werror',
                               '-Wno-unused-parameter', '-fsanitize=undefined',
                               '-fno-sanitize-recover=all', str(c_file), '-o', str(binary)], check=True)
        subprocess.run([str(binary), str(ROOT/'default/TOORUMSQ.DAT')], check=True)


if __name__ == '__main__':
    main()
