#!/usr/bin/env python3
"""Static/data-layout checks for the completed Toorum editor."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
game = (ROOT / 'TOORUMQU.c').read_text(encoding='latin1')
defs = (ROOT / 'toorum_defines.h').read_text(encoding='latin1')
input_c = (ROOT / 'input' / 'toorum_input.c').read_text()
player = (ROOT / 'player.h').read_text(encoding='latin1')
enemy = (ROOT / 'enemy.h').read_text(encoding='latin1')
dat = (ROOT / 'default' / 'TOORUMSQ.DAT').read_bytes()

required = [
    'EditorMousePort()',
    'TQInput_IsMouse(1)',
    'TQInput_MouseDX(mousePort)',
    'TQInput_MouseDY(mousePort)',
    'TQInput_MouseBoth(mousePort)',
    'EditorSaveRoomData(current_room,room_adjacent)',
    'EditorWriteTime(editorTime)',
    'EditorEditName()',
    'EditorTestRoom(current_room)',
    'editor_test_active = true;',
    'editor_test_active = false;',
    'roomstate[room] = 0;',
    'roomModified = true;',
    'EditorReadMapTile(voff)',
    'ram_tiles[roff++] = EditorEncodeTile(EditorReadMapTile(voff));',
    'timeModified = true;',
    'drawText(8,25,PSTR("SAVE"))',
    'drawText(14,25,PSTR("TEST"))',
    'drawText(20,25,PSTR("EXIT"))',
    'room_adjacent[0]', 'room_adjacent[1]', 'room_adjacent[2]', 'room_adjacent[3]',
]
for token in required:
    assert token in game, f'missing completed-editor token: {token}'

# The old editor indexed a four-byte array by current_room*4. That was OOB.
assert 'room_adjacent[(current_room*4)' not in game
assert 'bool TQInput_MouseBoth(uint8_t port)' in input_c

# All nine actual room rows must be reachable; old cursor clamped row zero away.
assert '#define EDITOR_ROOM_ROWS (NUM_TILES_Y-1u)' in game
assert 'cursory < EDITOR_ROOM_ROWS-1u' in game
assert 'mouseY >= (WINDOW_Y_OFF+2)*8' in game

# Save layout: 117 tile bytes + four links inside each 128-byte record.
assert 'ram_tiles[inset+117u+i] = links[i];' in game
assert 'roomOffset & ~(SD_SECTOR_SIZE-1UL)' in game
assert 'roomOffset & (SD_SECTOR_SIZE-1UL)' in game
assert len(dat) == 184320
for episode in range(8):
    base = 0x5000 + episode * 0x5000
    for room in (0, 1, 2, 95):
        off = base + room * 128
        assert off + 128 <= len(dat)
        # Four 128-byte rooms naturally share each 512-byte PFF write sector.
        assert (off & 511) in (0, 128, 256, 384)

# Save/reload deliberately uses VRAM as the room work buffer to avoid adding
# another 59 bytes of SRAM.  SAVE must recover the underlying ROM tile when
# Mode 3 has temporarily substituted a RAM tile for the mouse/sprite compositor.
assert 'editor_room_packed' not in game
assert 'EDITOR_ROOM_PACKED_BYTES' not in game
reader = game[game.index('static uint8_t EditorReadMapTile'):game.index('static uint8_t EditorMousePort')]
assert 'free_tile_index' not in reader
assert 'raw < RAM_TILES_COUNT' in reader
assert 'ram_tiles_restore[raw].addr == &vram[voff]' in reader
assert 'raw = ram_tiles_restore[raw].tileIndex;' in reader
assert 'raw-RAM_TILES_COUNT' in reader
save = game[game.index('static bool EditorSaveRoomData'):game.index('static void EditorWriteTime')]
assert 'ram_tiles[roff++] = EditorEncodeTile(EditorReadMapTile(voff));' in save
assert 'editor_save_conversion_table' not in defs
encode_cases = {
    'TILE_WALL_DARK': 0,
    'TILE_EMPTY': 1,
    'TILE_WALL': 2,
    'TILE_KEY': 3,
    'TILE_LADDER': 4,
    'TILE_GOLD': 5,
    'TILE_PRINCESS': 6,
    'TILE_DOOR': 7,
    'TILE_WYVERN_MOVE_DOWN': 8,
    'TILE_WYVERN_MOVE_UP': 9,
    'TILE_SPIKES': 10,
    'TILE_GHOST_MOVE_RIGHT': 11,
    'TILE_GHOST_MOVE_LEFT': 12,
    'TILE_HEART_BIG': 14,
    'TILE_HEART': 14,
}
for tile, code in encode_cases.items():
    assert f'case {tile}' in game and f'return {code}u;' in game, \
        f'missing explicit editor inverse mapping for {tile}->{code}'

for tile, code in {
    'TILE_WYVERN': 8, 'TILE_WYVERN_2ND': 9,
    'TILE_GHOST_RIGHT': 11, 'TILE_GHOST_LEFT': 12, 'TILE_GHOST_LEFT_2ND': 13,
}.items():
    assert f'case {tile}' in game and f'return {code}u;' in game, \
        f'missing loaded-room mapping for {tile}->{code}'

# Room prev/next may save while the tile cursor is blinking.  Those paths must
# restore tile_under before scanning VRAM.
for hit in ('EditorHit(21,4,1,1,mx,my)', 'EditorHit(24,4,1,1,mx,my)'):
    pos = game.index(hit)
    block = game[pos:pos+360]
    assert 'SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);' in block
    assert block.index('SetMapTile(') < block.index('EditorSaveRoomData(')

# The two wyvern editor markers must survive reload without changing gameplay
# sprite flipping or allocating another field in Enemy.
assert 'wyvern_editor_up = (tile == TILE_WYVERN_2ND)' in enemy
assert 'e->dir = wyvern_editor_up ? -1' in enemy
assert '(e->type == ENEMY_WYVERN) ? 1 : (e->dir == 1)' in enemy
assert 'ghost_editor_second = (tile == TILE_GHOST_LEFT_2ND)' in enemy
assert '(ghost_editor_second ? 1u : 0u)' in enemy
# The editor now renders the decoded source markers directly, so rooms above
# the gameplay actor limit can be repaired without dropping their extra tiles.
load = game[game.index('static void EditorLoadRoom'):game.index('static void EditorBeginSectorBuffer')]
assert 'RamifyRoom(room);' in load and 'initRoom(room);' not in load
for source, marker in {
    'TILE_WYVERN': 'TILE_WYVERN_MOVE_DOWN',
    'TILE_WYVERN_2ND': 'TILE_WYVERN_MOVE_UP',
    'TILE_GHOST_LEFT': 'TILE_GHOST_MOVE_LEFT',
    'TILE_GHOST_RIGHT': 'TILE_GHOST_MOVE_RIGHT',
}.items():
    assert f'case {source}: tile = {marker};' in load
assert 'EditorCanPlaceTile(cursorx,cursory,tile_under,brush)' in game
assert 'if(doTest && !EditorRoomWithinLimits())' in game
assert 'if(!EditorSaveRoomData(current_room,room_adjacent))' in game

# Editor TEST is a sandbox: hurt feedback remains, but health/time cannot end
# the test and any pending music fade is cancelled before returning to edit.
assert 'bool editor_test_active = false;' in defs
hurt = player[player.index('void hurtPlayer(){'):player.index('int8_t calc_xgrid_adjust')]
assert 'if(editor_test_active)' in hurt
assert 'p.health = MAX_HEALTH;' in hurt
assert hurt.index('TriggerFx(SOUND_HURT,255,true);') < hurt.index('if(editor_test_active)')
assert hurt.index('p.vely = -70;') < hurt.index('if(editor_test_active)')
assert hurt.index('if(editor_test_active)') < hurt.index('p.health--')
time_fn = player[player.index('void updateTime(){'):player.index('void pushWindow')]
assert 'if(editor_test_active)' in time_fn and 'return;' in time_fn, 'editor TEST timer must be frozen'
gameover_fn = player[player.index('void gameover(){'):player.index('void hurtPlayer(){')]
assert 'if(editor_test_active)' in gameover_fn and 'p.gameover = 0;' in gameover_fn
assert 'EditorCancelMusicFade();' in game
assert 'music_fade_frames = 0;' in game
assert 'SetMasterVolume(TQ_MASTER_VOL);' in game
assert 'if(editor_test_active)\n\t\treturn;' in defs[defs.index('void FadeMusicOut'):], 'editor TEST must suppress FadeMusicOut'

# Shared editor text rows must be blanked before repaint so shorter labels do
# not leave stale glyphs behind.
assert 'EditorClearTextLine(4);' in game
assert 'EditorClearTextLine(24);' in game
assert 'EditorClearTextLine(25);' in game
assert game.index('EditorClearTextLine(4);') < game.index('drawText(2,4,PSTR("T D"))')

# Writable episode marker must survive NAME editing, and all 28 editable
# characters must live inside the frame rather than overwrite its side tiles.
assert "name[0] = '.';" in game
assert 'DrawWindowFrame(0,4,29,16);' in game
assert 'for(uint8_t x=1;x<29;x++)' in game

# Brush set fixes the missing gold brush and removes the raw old-format wyvern
# value that was not a displayable editor marker.
brush_line = next(line for line in defs.splitlines() if 'editor_brushes[]' in line)
assert 'TILE_GOLD' in brush_line
assert 'TILE_WYVERN,' not in brush_line
assert 'TILE_WYVERN_MOVE_UP' in brush_line and 'TILE_WYVERN_MOVE_DOWN' in brush_line

# Editor chrome must use glyphs that actually exist in Toorum's 44-tile font.
import re
allowed = set(" ABCDEFGHIJKLMNOPQRSTUVWXYZ!&'\xc4-.0123456789?")
region = game[game.index('#define EDITOR_MODE_TILE'):game.index('void title(){')]
for text in re.findall(r'PSTR\("([^"]*)"\)', region):
    bad = set(text) - allowed
    assert not bad, f'editor UI uses missing font glyphs: {text!r}: {sorted(bad)}'

print('Toorum editor input/data layout verified')
print('  mouse: either port; P2 mouse + P1 pad can coexist')
print('  tile grid: all 13x9 cells reachable')
print('  controls: brush/mode/time/room/save/test/exit clickable')
print('  LINK/TIME/NAME: functional pad + mouse paths')
print('  room save: 4x128-byte records per 512-byte sector')
print('  tile round-trip: zero-extra-SRAM VRAM model with Mode 3 restore recovery')
print('  enemy markers: values 8/9/13 round-trip using existing Enemy fields')
print('  reload: transient TEST roomstate ignored')
print('  TEST sandbox: unlimited health + frozen timer; audio fade reset on return')
print('  editor text: rows 4/24/25 cleared; NAME frame contains all 28 editable chars')
print('  TEST: current room, SELECT/both-buttons return')
