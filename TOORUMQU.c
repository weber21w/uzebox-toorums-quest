/*
 Toorum's Quest II
 Copyright (c) 2013 Petri Hakkinen

 Permission is hereby granted, free of charge, to any person obtaining a copy
 of this software and associated documentation files (the "Software"), to deal
 in the Software without restriction, including without limitation the rights
 to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 copies of the Software, and to permit persons to whom the Software is
 furnished to do so, subject to the following conditions:

 The above copyright notice and this permission notice shall be included in
 all copies or substantial portions of the Software.

 THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
 THE SOFTWARE.
*/




#include <stdbool.h>
#include <avr/io.h>
#include <stdlib.h>
#include <avr/pgmspace.h>
#include <uzebox.h>
#include <petitfatfs/pff.h>

#include <petriSoundEngine.h>
#include "data/patches.inc"
#include "data/toorum_song.inc"
#include "data/graphics.inc"
#include "input/toorum_input.h"
//#include "data/roomdat_compressed.inc"

#include "toorum_defines.h"
#include "player.h"
#include "sdstuff.h"
#include "room.h"
#include "enemy.h"


void RamifyScreen(uint8_t y, uint32_t offset, uint32_t len){//offset to first map byte, length of vram data to copy

	FRESULT res;
	WORD	br;

	res =	SD_Seek((uint32_t)(offset));
	res |=	pf_read((BYTE *)vram+(y*VRAM_TILES_H),len,&br);

	res |=	SD_Seek((uint32_t)(offset+len));
	res |=	pf_read((BYTE *)ram_tiles,(64UL*RAM_TILES_COUNT),&br);

	if(res)
		SD_Crash(0,4);


}


void drawText(uint8_t x, uint8_t y, const char* text){
	while(1){
		char ch = pgm_read_byte(text++);
		if(!ch)
			break;
		else{
			uint8_t tile = charToTile(ch);
			if(tile != 0)
				SetTile(x,y, tile);
			x++;

		}
	}

}

void drawByte(uint8_t x, uint8_t y, uint8_t val, bool zeropad){

	for(uint8_t i=0;i<3;i++){
		unsigned char c=val%10;
		if(val>0 || i==0){
			SetTile(x--,y,c+33);
		}else{
			if(zeropad){
				SetTile(x--,y,33);
			}else{
				SetTile(x--,y,0);
			}
		}
		val=val/10;
	}

}


void drawInt(int x,int y, unsigned int val,bool zeropad){

	for(uint8_t i=0;i<5;i++){
		unsigned char c=val%10;
		if(val>0 || i==0){
			SetTile(x--,y,c+33);
		}else{
			if(zeropad){
				SetTile(x--,y,33);
			}else{
				SetTile(x--,y,0);
			}
		}
		val=val/10;
	}

}

void drawTextRam(uint8_t x, uint8_t y, uint8_t* text){
	while(1){
		char ch = *text++;
		if(!ch)
			break;
		else{
			uint8_t tile = charToTile(ch);
			if(tile != 0)
				SetTile(x,y, tile);
			x++;

		}
	}

}


void textWriter(uint8_t ox, uint8_t oy, const char* text) {
	ClearVram();
	SetTileTable(font_tiles);
	font_tile_offset = 0;
	uint8_t x = ox;
	uint8_t y = oy;
	char ch = 0xff;
	bool slow = true;
	WaitVsync(1);

	while(true) {
		while(true) {
			ch = pgm_read_byte(text);
			if(ch != 0) {
				if(ch == '\n') {
					x = ox;
					y++;
				} else {
				//	ch -= '!';
					uint8_t tile = charToTile(ch);
					//SetTile(y * 14 + x, tile);
					SetTile(x,y, tile);
					x++;
				}
				text++;
			}
			if(slow || ch == 0)
				break;
		}

		if(y > 0 && (controllerState & (BTN_A|BTN_START)) && prevControllerState == 0) {
			if(ch == 0)
				break;
			else
				slow = false;
		}

	//	if(!instant)
			WaitVsync(1);
	 }
}

//dump uncompressed level data for manual SD file creation...

/*
if(true){
uint16_t eoff = 0;
uint16_t roff = 0;
decompressRoom(0);

for(uint8_t j=0;j<15;j++){
	for(uint16_t i=0;i<ROOM_SIZE;i++){

		WriteEeprom(eoff++,decompressByte());
	}

	WriteEeprom(eoff++,pgm_read_byte(&roomadj[roff++]));//output adjacent rooms
	WriteEeprom(eoff++,pgm_read_byte(&roomadj[roff++]));
	WriteEeprom(eoff++,pgm_read_byte(&roomadj[roff++]));
	WriteEeprom(eoff++,pgm_read_byte(&roomadj[roff++]));
	WriteEeprom(eoff++,0xFF);
	WriteEeprom(eoff++,0xFF);
	WriteEeprom(eoff++,0xFF);
	WriteEeprom(eoff++,0xFF);
	WriteEeprom(eoff++,0xFF);
	WriteEeprom(eoff++,0xFF);
	WriteEeprom(eoff++,0xFF);//pad to 128 bytes
}
}
*/
const uint16_t sd_anim_gfx_offsets[] PROGMEM = {0x200,0xBA0,0x1400,0x1C90,0x2470,0x2CA0,0x3670,0x40B0};

void UzeboxIntro(){
	ClearVram();


//return;


	RamifyScreen(10,pgm_read_word(&sd_anim_gfx_offsets[6]),(6*30UL));//draw Quantumly Intrigued Monkey
	FadeIn(5,false);
	WaitVsync(160);
	for(uint16_t j=0;j<VRAM_SIZE;j++){//flash screen white
		vram[j] = 0;
		ram_tiles[j] = 0xFF;
	}
	WaitVsync(5);//leave screen white for a bit
	ClearVram();
	DDRC = 0;
	RamifyScreen(10,pgm_read_word(&sd_anim_gfx_offsets[5]),(6*30UL));//draw tesseract/4d hypercube logo
	DDRC = 255;
	WaitVsync(130);
	FadeOut(2,false);
	for(uint8_t i=10;i<SCREEN_TILES_V-6;i++){
		ClearVram();
		RamifyScreen(i,pgm_read_word(&sd_anim_gfx_offsets[5]),(6*30UL));
		WaitVsync(2);
	}

	while(DDRC);
	ClearVram();
	FadeIn(3,false);

	for(uint8_t i=0;i<77*8;i++){
		RamifyScreen(10,pgm_read_word(&sd_anim_gfx_offsets[i%5]),(3*30UL));
		WaitVsync(5);
		if(i == 5*8)
			FadeOut(7,false);
		if(i && !DDRC)//wait until the screen is black
			break;
	}

	SetTileTable(font_tiles);
	ClearVram();
	FadeIn(6,false);
	drawText(2,1,PSTR("ORIGINAL CODE"));
	drawText(5,3,PSTR("PETRI HAKKINEN"));
	drawText(2,6,PSTR("TILE GRAPHICS"));
	drawText(5,8,PSTR("ANTTI TIIHONEN"));
	drawText(2,11,PSTR("TITLE GRAPHICS"));
	drawText(5,13,PSTR("JUHO SALILA"));
	drawText(2,16,PSTR("UZEBOX CONVERSION"));
	drawText(5,18,PSTR("LEE WEBER"));
	drawText(2,21,PSTR("EMULATOR FEATURES"));
	drawText(5,23,PSTR("JUBATIAN"));
	WaitVsync(180);
	FadeOut(6,true);
}





#define EDITOR_MODE_TILE 0u
#define EDITOR_MODE_LINK 1u
#define EDITOR_MODE_TIME 2u
#define EDITOR_MODE_NAME 3u
#define EDITOR_MODE_COUNT 4u
#define EDITOR_MOUSE_NONE 0xffu
#define EDITOR_ROOM_ROWS (NUM_TILES_Y-1u)
#define EDITOR_NAME_LAST 28u
static const char editor_limit_message[] PROGMEM = "LIMIT 4 ENEMIES 8 ITEMS";
/* The editor deliberately uses VRAM itself as the 13x9 room work buffer.
 * SRAM is too tight for a duplicate logical room array.  In Mode 3, a VRAM
 * value below RAM_TILES_COUNT is also the index of its ram_tiles_restore[]
 * record, so SAVE can recover the underlying flash tile in O(1) with no RAM. */
static uint8_t EditorReadMapTile(uint16_t voff){
	uint8_t raw = vram[voff];

	if(raw < RAM_TILES_COUNT && ram_tiles_restore[raw].addr == &vram[voff])
		raw = ram_tiles_restore[raw].tileIndex;

	/* Normal ROM tiles are stored in VRAM biased by RAM_TILES_COUNT.  A
	 * still-unresolved RAM tile is safest treated as empty. */
	return (raw >= RAM_TILES_COUNT) ? (uint8_t)(raw-RAM_TILES_COUNT) : TILE_EMPTY;
}

static uint8_t EditorMousePort(void){
	if(TQInput_IsMouse(0))
		return 0;
	if(TQInput_IsMouse(1))
		return 1;
	return EDITOR_MOUSE_NONE;
}

static void EditorMousePointer(uint8_t port, int16_t x, int16_t y){
	if(port == EDITOR_MOUSE_NONE){
		sprites[0].x = SCREEN_TILES_H*TILE_WIDTH;
		return;
	}
	/* A single existing sprite tile makes a cheap visible pointer without
	 * consuming another graphics asset or RAM tile. */
	sprites[0].x = (uint8_t)x;
	sprites[0].y = (uint8_t)y;
	sprites[0].flags = 0;
	sprites[0].tileIndex = (SPRITE_GHOST<<2);
}

static bool EditorHit(uint8_t x, uint8_t y, uint8_t w, uint8_t h,
		uint8_t mx, uint8_t my){
	return mx >= x && mx < (uint8_t)(x+w) && my >= y && my < (uint8_t)(y+h);
}

static void EditorDraw2(uint8_t x, uint8_t y, uint8_t value){
	SetTile(x,y,FIRST_NUMERIC_TILE+(value/10));
	SetTile(x+1,y,FIRST_NUMERIC_TILE+(value%10));
}

static void EditorDraw3(uint8_t x, uint8_t y, uint16_t value){
	SetTile(x,y,FIRST_NUMERIC_TILE+(uint8_t)((value/100)%10));
	SetTile(x+1,y,FIRST_NUMERIC_TILE+(uint8_t)((value/10)%10));
	SetTile(x+2,y,FIRST_NUMERIC_TILE+(uint8_t)(value%10));
}

static void EditorClearTextLine(uint8_t y){
	/* Editor labels share the same rows.  drawText() intentionally does not
	 * erase trailing glyphs, so clear the complete text span before redrawing
	 * it.  This prevents stale mode/value text from accumulating. */
	for(uint8_t x=2;x<28;x++)
		SetTile(x,y,0);
}

static void EditorCancelMusicFade(void){
	/* TEST must never leak a game-over/demo fade back into the editor. */
	music_fade_delay = 0;
	music_fade_frames = 0;
	music_fade_step = 0;
	SetMasterVolume(TQ_MASTER_VOL);
	if(trackNo == 1 && !IsSongPlaying())
		StartSong(song1);
}

static void EditorDrawLinkValue(uint8_t x, uint8_t y, uint8_t value, bool vertical){
	uint8_t dash = charToTile('-');
	if(value == 0xffu){
		SetTile(x,y,dash);
		SetTile(vertical ? x : x+1, vertical ? y+1 : y,dash);
	}else if(vertical){
		SetTile(x,y,FIRST_NUMERIC_TILE+(value/10));
		SetTile(x,y+1,FIRST_NUMERIC_TILE+(value%10));
	}else{
		EditorDraw2(x,y,value);
	}
}

static uint8_t EditorEncodeTile(uint8_t tile){
	/* Exact inverse of roomNibbleToByte[] for every tile the editor can
	 * display.  The old lookup table assumed four consecutive tile IDs per
	 * object; that is not true (TILE_EMPTY is one tile and the map bases are
	 * 44,45,49,53,...), so save/reload changed most tile types. */
	switch(tile){
		case TILE_WALL_DARK:       return 0u;
		case TILE_EMPTY:           return 1u;
		case TILE_WALL:            return 2u;
		case TILE_KEY:             return 3u;
		case TILE_LADDER:          return 4u;
		case TILE_GOLD:            return 5u;
		case TILE_PRINCESS:        return 6u;
		case TILE_DOOR:            return 7u;
		case TILE_WYVERN:
		case TILE_WYVERN_MOVE_DOWN:return 8u;
		case TILE_WYVERN_2ND:
		case TILE_WYVERN_MOVE_UP:  return 9u;
		case TILE_SPIKES:          return 10u;
		case TILE_GHOST_RIGHT:
		case TILE_GHOST_MOVE_RIGHT:return 11u;
		case TILE_GHOST_LEFT:
		case TILE_GHOST_MOVE_LEFT: return 12u;
		case TILE_GHOST_LEFT_2ND:  return 13u;
		case TILE_HEART_BIG:
		case TILE_HEART:           return 14u;
		/* The old UNUSED_WINDOW brush has no room-format value; retain its
		 * historical dark-wall encoding rather than inventing a new format. */
		case TILE_UNUSED_WINDOW:   return 0u;
		default:                   return 1u; /* safest fallback: empty */
	}
}

/* Keep all stored markers visible, including excess enemies in older rooms.
 * Gameplay's four-actor limit must not discard tiles while editing. */
static void EditorLoadRoom(uint8_t room){
	roomstate[room] = 0;
	RamifyRoom(room);
	for(uint8_t i=0;i<4;i++)
		room_adjacent[i] = ram_tiles[117u+i];
	uint8_t roff = 0;
	for(uint8_t y=0;y<EDITOR_ROOM_ROWS;y++){
		for(uint8_t x=0;x<NUM_TILES_X;x++){
			uint8_t tile = ram_tiles[roff++];
			switch(tile){
				case TILE_WYVERN: tile = TILE_WYVERN_MOVE_DOWN; break;
				case TILE_WYVERN_2ND: tile = TILE_WYVERN_MOVE_UP; break;
				case TILE_GHOST_LEFT: tile = TILE_GHOST_MOVE_LEFT; break;
				case TILE_GHOST_RIGHT: tile = TILE_GHOST_MOVE_RIGHT; break;
			}
			SetMapTile(WINDOW_X_OFF+(x*2),WINDOW_Y_OFF+2+(y*2),tile);
		}
	}
}

/* Mode 3 may redraw the mouse pointer during any SD transfer or name-dialog
 * frame. Reserve the first sector's eight RAM tiles before using that buffer.
 * Wait for the renderer to latch the new allocation boundary. */
static void EditorBeginSectorBuffer(void){
	SetUserRamTilesCount(SD_SECTOR_SIZE/(TILE_WIDTH*TILE_HEIGHT));
	WaitVsync(1);
}

static void EditorEndSectorBuffer(void){
	SetUserRamTilesCount(0);
}

static uint8_t EditorTileGroup(uint8_t tile){
	switch(EditorEncodeTile(tile)){
		case 3: case 5: case 7: case 14: return 1; /* roomstate items */
		case 8: case 9: case 11: case 12: case 13: return 2; /* enemies */
		default: return 0;
	}
}

static bool EditorCanPlaceTile(uint8_t cx, uint8_t cy, uint8_t oldTile, uint8_t tile){
	uint8_t group = EditorTileGroup(tile);
	/* Erasing and replacing within a group remain possible even in an older
	 * over-limit room, so the user can repair it without losing markers. */
	if(!group || group == EditorTileGroup(oldTile))
		return true;
	uint8_t limit = (group == 2) ? MAX_ENEMIES : 8u;
	uint8_t count = 0;
	uint16_t voff = ((WINDOW_Y_OFF+2)*VRAM_TILES_H)+WINDOW_X_OFF;
	for(uint8_t y=0;y<EDITOR_ROOM_ROWS;y++){
		for(uint8_t x=0;x<NUM_TILES_X;x++){
			if((x != cx || y != cy) && EditorTileGroup(EditorReadMapTile(voff)) == group){
				if(++count >= limit)
					return false;
			}
			voff += 2;
		}
		voff += (VRAM_TILES_H*2)-(NUM_TILES_X*2);
	}
	return true;
}

static bool EditorRoomWithinLimits(void){
	uint8_t enemies = 0;
	uint8_t items = 0;
	uint16_t voff = ((WINDOW_Y_OFF+2)*VRAM_TILES_H)+WINDOW_X_OFF;
	for(uint8_t y=0;y<EDITOR_ROOM_ROWS;y++){
		for(uint8_t x=0;x<NUM_TILES_X;x++){
			uint8_t group = EditorTileGroup(EditorReadMapTile(voff));
			if((group == 2 && ++enemies > MAX_ENEMIES) || (group == 1 && ++items > 8u))
				return false;
			voff += 2;
		}
		voff += (VRAM_TILES_H*2)-(NUM_TILES_X*2);
	}
	return true;
}

static bool EditorSaveRoomData(uint8_t room, const uint8_t links[4]){
	if(!EditorRoomWithinLimits()){
		drawText(2,24,editor_limit_message);
		return false;
	}
	FRESULT res;
	WORD br;
	uint32_t roomOffset = SD_FIRST_EPISODE_OFFSET +
		((uint32_t)sd_episode*SD_EPISODE_SIZE) + ((uint32_t)room*SD_ROOM_SIZE);
	uint32_t sectorOffset = roomOffset & ~(SD_SECTOR_SIZE-1UL);
	uint16_t inset = (uint16_t)(roomOffset & (SD_SECTOR_SIZE-1UL));

	EditorBeginSectorBuffer();
	res = SD_Seek(sectorOffset);
	res |= pf_read((BYTE *)ram_tiles,SD_SECTOR_SIZE,&br);
	if(res || br != SD_SECTOR_SIZE)
		SD_Crash(7,5);

	uint16_t roff = inset;
	uint16_t voff = ((WINDOW_Y_OFF+2)*VRAM_TILES_H)+WINDOW_X_OFF;
	for(uint8_t y=0;y<EDITOR_ROOM_ROWS;y++){
		for(uint8_t x=0;x<NUM_TILES_X;x++){
			ram_tiles[roff++] = EditorEncodeTile(EditorReadMapTile(voff));
			voff += 2;
		}
		voff += (VRAM_TILES_H*2)-(NUM_TILES_X*2);
	}

	for(uint8_t i=0;i<4;i++)
		ram_tiles[inset+117u+i] = links[i];

	res = SD_Seek(sectorOffset);
	res |= pf_write((BYTE *)ram_tiles,SD_SECTOR_SIZE,&br);
	res |= pf_write(0,0,0);
	if(res || br != SD_SECTOR_SIZE)
		SD_Crash(8,5);
	EditorEndSectorBuffer();
	return true;
}

static void EditorWriteTime(uint16_t time){
	FRESULT res;
	WORD br;
	uint16_t off = (uint16_t)(sd_episode*32u)+30u;

	EditorBeginSectorBuffer();
	res = SD_Seek(SD_EPISODE_HEADER_OFFSET);
	res |= pf_read((BYTE *)ram_tiles,SD_SECTOR_SIZE,&br);
	if(res || br != SD_SECTOR_SIZE)
		SD_Crash(7,5);
	ram_tiles[off] = (uint8_t)(time>>8);
	ram_tiles[off+1] = (uint8_t)time;
	res = SD_Seek(SD_EPISODE_HEADER_OFFSET);
	res |= pf_write((BYTE *)ram_tiles,SD_SECTOR_SIZE,&br);
	res |= pf_write(0,0,0);
	if(res || br != SD_SECTOR_SIZE)
		SD_Crash(8,5);
	episode_base_time_limit = time;
	EditorEndSectorBuffer();
}

static uint8_t EditorCycleChar(uint8_t ch, bool forward){
	uint8_t pos = 0;
	uint8_t count = (uint8_t)(sizeof(charset)-1u);
	for(uint8_t i=0;i<count;i++){
		if((uint8_t)pgm_read_byte(&charset[i]) == ch){
			pos = i;
			break;
		}
	}
	if(forward){
		if(++pos >= count)
			pos = 0;
	}else{
		if(pos)
			pos--;
		else
			pos = count-1u;
	}
	return (uint8_t)pgm_read_byte(&charset[pos]);
}

static bool EditorEditName(void){
	FRESULT res;
	WORD br;
	uint8_t pos = 1;
	bool save = false;
	bool mouseLeftPrev = false;
	bool mouseRightPrev = false;
	int16_t mouseX = 120;
	int16_t mouseY = 120;

	FadeOut(1,true);
	hideSprites(0,MAX_SPRITES);
	ClearVram();
	SetTileTable(font_tiles);
	font_tile_offset = 0;

	EditorBeginSectorBuffer();
	res = SD_Seek(SD_EPISODE_HEADER_OFFSET);
	res |= pf_read((BYTE *)ram_tiles,SD_SECTOR_SIZE,&br);
	if(res || br != SD_SECTOR_SIZE)
		SD_Crash(7,5);
	uint8_t *name = ram_tiles+(sd_episode*32u);
	name[0] = '.'; /* writable-slot marker must remain intact */
	name[29] = 0;

	DrawWindowFrame(0,4,29,16);
	drawText(5,6,PSTR("EDIT EPISODE NAME"));
	drawText(7,14,PSTR("CHAR P   N"));
	drawText(7,18,PSTR("SAVE   CANCEL"));
	FadeIn(1,false);

	while(1){
		for(uint8_t x=1;x<29;x++){
			uint8_t ch = name[x];
			if(!ch)
				ch = ' ';
			SetTile(x,10,charToTile(ch));
			SetTile(x,11,charToTile(x == pos ? '-' : ' '));
		}
		SetTile(12,14,charToTile(name[pos] ? name[pos] : ' '));

		uint8_t mousePort = EditorMousePort();
		bool mouseLeft = false;
		bool mouseRight = false;
		if(mousePort != EDITOR_MOUSE_NONE){
			mouseX += TQInput_MouseDX(mousePort);
			mouseY += TQInput_MouseDY(mousePort);
			if(mouseX < 0) mouseX = 0;
			if(mouseX > (SCREEN_TILES_H*8)-1) mouseX = (SCREEN_TILES_H*8)-1;
			if(mouseY < 0) mouseY = 0;
			if(mouseY > (SCREEN_TILES_V*8)-1) mouseY = (SCREEN_TILES_V*8)-1;
			mouseLeft = TQInput_MouseLeft(mousePort);
			mouseRight = TQInput_MouseRight(mousePort);
		}
		EditorMousePointer(mousePort,mouseX,mouseY);
		uint8_t mx = (uint8_t)mouseX>>3;
		uint8_t my = (uint8_t)mouseY>>3;
		bool leftClick = mouseLeft && !mouseLeftPrev;
		bool rightClick = mouseRight && !mouseRightPrev;

		bool pad = !TQInput_IsMouse(0);
		if(pad && (controllerState & BTN_LEFT) && !(prevControllerState & BTN_LEFT)){
			if(pos > 1) pos--; else pos = EDITOR_NAME_LAST;
		}else if(pad && (controllerState & BTN_RIGHT) && !(prevControllerState & BTN_RIGHT)){
			if(pos < EDITOR_NAME_LAST) pos++; else pos = 1;
		}
		if(pad && (controllerState & BTN_UP) && !(prevControllerState & BTN_UP))
			name[pos] = EditorCycleChar(name[pos] ? name[pos] : ' ',true);
		if(pad && (controllerState & BTN_DOWN) && !(prevControllerState & BTN_DOWN))
			name[pos] = EditorCycleChar(name[pos] ? name[pos] : ' ',false);

		if((leftClick || rightClick) && EditorHit(1,10,28,1,mx,my))
			pos = (uint8_t)(mx < 1 ? 1 : (mx > EDITOR_NAME_LAST ? EDITOR_NAME_LAST : mx));
		if(leftClick && EditorHit(12,14,1,1,mx,my))
			name[pos] = EditorCycleChar(name[pos] ? name[pos] : ' ',false);
		if(leftClick && EditorHit(16,14,1,1,mx,my))
			name[pos] = EditorCycleChar(name[pos] ? name[pos] : ' ',true);
		if(rightClick && EditorHit(1,10,28,1,mx,my))
			name[pos] = EditorCycleChar(name[pos] ? name[pos] : ' ',false);

		if((pad && ((controllerState & (BTN_A|BTN_Y|BTN_SELECT)) && !(prevControllerState & (BTN_A|BTN_Y|BTN_SELECT)))) ||
		   (leftClick && EditorHit(7,18,4,1,mx,my))){
			save = true;
			break;
		}
		if((pad && (controllerState & BTN_B) && !(prevControllerState & BTN_B)) ||
		   (leftClick && EditorHit(14,18,6,1,mx,my)))
			break;

		mouseLeftPrev = mouseLeft;
		mouseRightPrev = mouseRight;
		WaitVsync(1);
	}

	if(save){
		/* Trim trailing spaces, retaining the leading writable-slot marker. */
		int8_t i = EDITOR_NAME_LAST;
		while(i > 1 && (name[(uint8_t)i] == ' ' || name[(uint8_t)i] == 0))
			name[(uint8_t)i--] = 0;
		res = SD_Seek(SD_EPISODE_HEADER_OFFSET);
		res |= pf_write((BYTE *)ram_tiles,SD_SECTOR_SIZE,&br);
		res |= pf_write(0,0,0);
		if(res || br != SD_SECTOR_SIZE)
			SD_Crash(8,5);
	}

	FadeOut(1,true);
	hideSprites(0,MAX_SPRITES);
	EditorEndSectorBuffer();
	return save;
}

void updateTiles();

static void EditorTestRoom(uint8_t room){
	editor_test_active = true;
	EditorCancelMusicFade();
	FadeOut(1,true);
	hideSprites(0,MAX_SPRITES);
	ClearVram();
	SetTileTable(font_tiles);
	font_tile_offset = 0;
	initPlayer();
	p.room = room;
	initRoom(room);
	DrawWindowFrame(WINDOW_X_OFF-1,WINDOW_Y_OFF-1,(NUM_TILES_X*2)+1,(NUM_TILES_Y*2)+1);
	drawText(17,24,PSTR("SELECT BACK"));
	FadeIn(1,false);

	/* Do not let the START press that invoked test immediately open pause. */
	while(controllerState & BTN_START)
		WaitVsync(1);

	while(1){
		uint8_t mp = EditorMousePort();
		if((controllerState & BTN_SELECT) && !(prevControllerState & BTN_SELECT))
			break;
		if(mp != EDITOR_MOUSE_NONE && TQInput_MouseBoth(mp))
			break;
		updateTiles();
		updatePlayer();
		/* Editor TEST is consequence-free: health is unlimited and the level
		 * timer is frozen so a long editing test cannot trigger game-over. */
		p.health = MAX_HEALTH;
		hideSprites(4,MAX_SPRITES);
		updateEnemies();
		if(p.gameover)
			break;
		WaitVsync(1);
	}
	FadeOut(1,true);
	hideSprites(0,MAX_SPRITES);
	editor_test_active = false;
	p.gameover = 0;
	p.health = MAX_HEALTH;
	EditorCancelMusicFade();
}

static uint8_t EditorAdjustLink(uint8_t value, bool up){
	if(up){
		if(value == 0xffu) return 0;
		if(value >= MAX_ROOMS-1u) return 0xffu;
		return value+1u;
	}
	if(value == 0xffu) return MAX_ROOMS-1u;
	if(value == 0) return 0xffu;
	return value-1u;
}

static uint16_t EditorAdjustTime(uint16_t value, int16_t delta){
	int16_t v = (int16_t)value + delta;
	if(v < 0) v = 999;
	if(v > 999) v = 0;
	return (uint16_t)v;
}

void Editor(){
	FadeOut(1,true);
	SD_ChooseEpisode(1);

	ClearVram();
	SetTileTable(font_tiles);
	font_tile_offset = 0;
	newgame();

	uint8_t current_room = 1;
	uint8_t cursorx = 2;
	uint8_t cursory = 2;
	uint8_t mode = EDITOR_MODE_TILE;
	uint8_t linkSel = 0;
	uint8_t brushpos = 0;
	uint8_t brush = pgm_read_byte(&editor_brushes[0]);
	uint8_t tile_under;
	uint8_t flash = 0;
	bool roomModified = false;
	bool timeModified = false;
	uint16_t editorTime = (uint16_t)episode_base_time_limit;
	if(editorTime > 999u) editorTime = 999u;

	int16_t mouseX = (WINDOW_X_OFF*8)+(cursorx*16)+8;
	int16_t mouseY = ((WINDOW_Y_OFF+2)*8)+(cursory*16)+8;
	bool mouseLeftPrev = false;
	bool mouseRightPrev = false;
	bool mouseBothPrev = false;

	EditorLoadRoom(current_room);
	DrawWindowFrame(WINDOW_X_OFF-1,WINDOW_Y_OFF-1,(NUM_TILES_X*2)+1,(NUM_TILES_Y*2)+1);
	tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));
	FadeIn(1,false);

	while(1){
		WaitVsync(1);
		if(++flash > 15) flash = 0;
		brush = pgm_read_byte(&editor_brushes[brushpos]);

		/* Stable, clickable editor chrome.  Clear shared text rows first because
		 * drawText() leaves any old glyphs beyond the new string intact. */
		EditorClearTextLine(4);
		EditorClearTextLine(24);
		EditorClearTextLine(25);
		drawText(2,4,PSTR("T D"));
		EditorDraw3(5,4,editorTime);
		SetTile(8,4,charToTile('U'));
		drawText(10,4,PSTR("M P"));
		if(mode == EDITOR_MODE_TILE) drawText(13,4,PSTR("TILE"));
		else if(mode == EDITOR_MODE_LINK) drawText(13,4,PSTR("LINK"));
		else if(mode == EDITOR_MODE_TIME) drawText(13,4,PSTR("TIME"));
		else drawText(13,4,PSTR("NAME"));
		SetTile(17,4,charToTile('N'));
		drawText(19,4,PSTR("R P"));
		EditorDraw2(22,4,current_room);
		SetTile(24,4,charToTile('U'));

		EditorDrawLinkValue(WINDOW_X_OFF-1,WINDOW_Y_OFF+NUM_TILES_Y,room_adjacent[0],true);
		EditorDrawLinkValue(WINDOW_X_OFF+(NUM_TILES_X*2),WINDOW_Y_OFF+NUM_TILES_Y,room_adjacent[1],true);
		EditorDrawLinkValue(WINDOW_X_OFF-1+NUM_TILES_X,WINDOW_Y_OFF-1,room_adjacent[2],false);
		EditorDrawLinkValue(WINDOW_X_OFF-1+NUM_TILES_X,WINDOW_Y_OFF+(NUM_TILES_Y*2),room_adjacent[3],false);

		if(mode == EDITOR_MODE_TILE){
			drawText(2,24,PSTR("B P"));
			EditorDraw2(5,24,brushpos);
			SetTile(7,24,charToTile('N'));
		}else if(mode == EDITOR_MODE_LINK){
			drawText(2,24,PSTR("LINK   A UP B DOWN"));
			SetTile(7,24,charToTile(linkSel == 0 ? 'W' : (linkSel == 1 ? 'E' : (linkSel == 2 ? 'N' : 'S'))));
		}else if(mode == EDITOR_MODE_TIME){
			drawText(2,24,PSTR("TIME DPAD 1 L R 10"));
		}else{
			drawText(2,24,PSTR("NAME SELECT OR CLICK"));
		}
		drawText(8,25,PSTR("SAVE"));
		drawText(14,25,PSTR("TEST"));
		drawText(20,25,PSTR("EXIT"));

		uint8_t mousePort = EditorMousePort();
		bool mouseLeft = false;
		bool mouseRight = false;
		bool mouseBoth = false;
		if(mousePort != EDITOR_MOUSE_NONE){
			mouseX += TQInput_MouseDX(mousePort);
			mouseY += TQInput_MouseDY(mousePort);
			if(mouseX < 0) mouseX = 0;
			if(mouseX > (SCREEN_TILES_H*8)-1) mouseX = (SCREEN_TILES_H*8)-1;
			if(mouseY < 0) mouseY = 0;
			if(mouseY > (SCREEN_TILES_V*8)-1) mouseY = (SCREEN_TILES_V*8)-1;
			mouseLeft = TQInput_MouseLeft(mousePort);
			mouseRight = TQInput_MouseRight(mousePort);
			mouseBoth = TQInput_MouseBoth(mousePort);
		}
		EditorMousePointer(mousePort,mouseX,mouseY);
		uint8_t mx = (uint8_t)mouseX>>3;
		uint8_t my = (uint8_t)mouseY>>3;
		bool leftClick = mouseLeft && !mouseLeftPrev;
		bool rightClick = mouseRight && !mouseRightPrev;
		bool bothClick = mouseBoth && !mouseBothPrev;
		bool pad = !TQInput_IsMouse(0);

		bool overMap = mousePort != EDITOR_MOUSE_NONE &&
			mouseX >= WINDOW_X_OFF*8 && mouseX < (WINDOW_X_OFF+(NUM_TILES_X*2))*8 &&
			mouseY >= (WINDOW_Y_OFF+2)*8 && mouseY < (WINDOW_Y_OFF+2+(EDITOR_ROOM_ROWS*2))*8;

		bool cursorMoved = false;
		if(overMap){
			uint8_t nx = (uint8_t)((mouseX-(WINDOW_X_OFF*8))>>4);
			uint8_t ny = (uint8_t)((mouseY-((WINDOW_Y_OFF+2)*8))>>4);
			if(nx != cursorx || ny != cursory){
				SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
				cursorx = nx;
				cursory = ny;
				cursorMoved = true;
			}
		}

		/* Pad retains its existing tile-editor behavior even when a mouse is in P2. */
		if(pad && mode == EDITOR_MODE_TILE && !(controllerState & BTN_START)){
			if(cursorx && (controllerState & BTN_LEFT) && !(prevControllerState & BTN_LEFT)){
				SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
				cursorx--; cursorMoved = true;
			}
			if(cursorx < NUM_TILES_X-1u && (controllerState & BTN_RIGHT) && !(prevControllerState & BTN_RIGHT)){
				SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
				cursorx++; cursorMoved = true;
			}
			if(cursory && (controllerState & BTN_UP) && !(prevControllerState & BTN_UP)){
				SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
				cursory--; cursorMoved = true;
			}
			if(cursory < EDITOR_ROOM_ROWS-1u && (controllerState & BTN_DOWN) && !(prevControllerState & BTN_DOWN)){
				SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
				cursory++; cursorMoved = true;
			}
			if((controllerState & BTN_SL) && !(prevControllerState & BTN_SL)){
				if(brushpos) brushpos--; else brushpos = sizeof(editor_brushes)-1u;
			}
			if((controllerState & BTN_SR) && !(prevControllerState & BTN_SR)){
				if(++brushpos >= sizeof(editor_brushes)) brushpos = 0;
			}
		}
		if(cursorMoved)
			tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));

		if(mode == EDITOR_MODE_TILE){
			SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),
				(flash < 7) ? brush : FIRST_MAP_TILE);
			if((overMap && mouseLeft) || (pad && (controllerState & (BTN_A|BTN_Y)))){
				if(EditorCanPlaceTile(cursorx,cursory,tile_under,brush)){
					SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),brush);
					tile_under = brush;
					roomModified = true;
				}else{
					SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
					drawText(2,24,editor_limit_message);
					if(leftClick || (pad && !(prevControllerState & (BTN_A|BTN_Y))))
						TriggerFx(SOUND_HURT,255,true);
				}
			}
			if((overMap && mouseRight) || (pad && (controllerState & BTN_B))){
				SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),FIRST_MAP_TILE);
				tile_under = FIRST_MAP_TILE;
				roomModified = true;
			}
		}

		/* Mouse controls: arrows and labels are intentionally one-click actions. */
		if(leftClick && EditorHit(4,4,1,1,mx,my)){
			editorTime = EditorAdjustTime(editorTime,-1); timeModified = true;
		}else if(leftClick && EditorHit(8,4,1,1,mx,my)){
			editorTime = EditorAdjustTime(editorTime,1); timeModified = true;
		}else if(leftClick && EditorHit(12,4,1,1,mx,my)){
			mode = mode ? mode-1u : EDITOR_MODE_COUNT-1u;
		}else if(leftClick && EditorHit(17,4,1,1,mx,my)){
			if(++mode >= EDITOR_MODE_COUNT) mode = 0;
		}else if(leftClick && EditorHit(21,4,1,1,mx,my)){
			SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
			if(roomModified){
				if(!EditorSaveRoomData(current_room,room_adjacent))
					continue;
				roomModified = false;
			}
			current_room = current_room ? current_room-1u : MAX_ROOMS-1u;
			EditorLoadRoom(current_room);
			tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));
		}else if(leftClick && EditorHit(24,4,1,1,mx,my)){
			SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
			if(roomModified){
				if(!EditorSaveRoomData(current_room,room_adjacent))
					continue;
				roomModified = false;
			}
			if(++current_room >= MAX_ROOMS) current_room = 0;
			EditorLoadRoom(current_room);
			tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));
		}

		if(mode == EDITOR_MODE_TILE){
			if(leftClick && EditorHit(4,24,1,1,mx,my)){
				if(brushpos) brushpos--; else brushpos = sizeof(editor_brushes)-1u;
			}else if(leftClick && EditorHit(7,24,1,1,mx,my)){
				if(++brushpos >= sizeof(editor_brushes)) brushpos = 0;
			}
		}else if(mode == EDITOR_MODE_LINK){
			if(EditorHit(WINDOW_X_OFF-1,WINDOW_Y_OFF+NUM_TILES_Y,1,2,mx,my)) linkSel = 0;
			else if(EditorHit(WINDOW_X_OFF+(NUM_TILES_X*2),WINDOW_Y_OFF+NUM_TILES_Y,1,2,mx,my)) linkSel = 1;
			else if(EditorHit(WINDOW_X_OFF-1+NUM_TILES_X,WINDOW_Y_OFF-1,2,1,mx,my)) linkSel = 2;
			else if(EditorHit(WINDOW_X_OFF-1+NUM_TILES_X,WINDOW_Y_OFF+(NUM_TILES_Y*2),2,1,mx,my)) linkSel = 3;
			if(leftClick && (EditorHit(1,13,1,2,mx,my) || EditorHit(28,13,1,2,mx,my) ||
				EditorHit(14,2,2,1,mx,my) || EditorHit(14,23,2,1,mx,my))){
				room_adjacent[linkSel] = EditorAdjustLink(room_adjacent[linkSel],true);
				roomModified = true;
			}
			if(rightClick && (EditorHit(1,13,1,2,mx,my) || EditorHit(28,13,1,2,mx,my) ||
				EditorHit(14,2,2,1,mx,my) || EditorHit(14,23,2,1,mx,my))){
				room_adjacent[linkSel] = EditorAdjustLink(room_adjacent[linkSel],false);
				roomModified = true;
			}
			if(pad && !(controllerState & BTN_START)){
				if((controllerState & BTN_LEFT) && !(prevControllerState & BTN_LEFT)) linkSel = 0;
				if((controllerState & BTN_RIGHT) && !(prevControllerState & BTN_RIGHT)) linkSel = 1;
				if((controllerState & BTN_UP) && !(prevControllerState & BTN_UP)) linkSel = 2;
				if((controllerState & BTN_DOWN) && !(prevControllerState & BTN_DOWN)) linkSel = 3;
				if(((controllerState & (BTN_SR|BTN_A|BTN_Y)) && !(prevControllerState & (BTN_SR|BTN_A|BTN_Y)))){
					room_adjacent[linkSel] = EditorAdjustLink(room_adjacent[linkSel],true); roomModified = true;
				}
				if(((controllerState & (BTN_SL|BTN_B)) && !(prevControllerState & (BTN_SL|BTN_B)))){
					room_adjacent[linkSel] = EditorAdjustLink(room_adjacent[linkSel],false); roomModified = true;
				}
			}
		}else if(mode == EDITOR_MODE_TIME && pad && !(controllerState & BTN_START)){
			if((controllerState & BTN_LEFT) && !(prevControllerState & BTN_LEFT)){ editorTime = EditorAdjustTime(editorTime,-1); timeModified = true; }
			if((controllerState & BTN_RIGHT) && !(prevControllerState & BTN_RIGHT)){ editorTime = EditorAdjustTime(editorTime,1); timeModified = true; }
			if((controllerState & BTN_SL) && !(prevControllerState & BTN_SL)){ editorTime = EditorAdjustTime(editorTime,-10); timeModified = true; }
			if((controllerState & BTN_SR) && !(prevControllerState & BTN_SR)){ editorTime = EditorAdjustTime(editorTime,10); timeModified = true; }
			if((controllerState & BTN_DOWN) && !(prevControllerState & BTN_DOWN)){ editorTime = EditorAdjustTime(editorTime,-60); timeModified = true; }
			if((controllerState & BTN_UP) && !(prevControllerState & BTN_UP)){ editorTime = EditorAdjustTime(editorTime,60); timeModified = true; }
		}

		/* SELECT still cycles editor modes. NAME is a modal editor so it does not
		 * need a second persistent 30-byte buffer. */
		if(pad && (controllerState & (BTN_SELECT|BTN_X)) && !(prevControllerState & (BTN_SELECT|BTN_X)) && !(controllerState & BTN_START)){
			if(++mode >= EDITOR_MODE_COUNT) mode = 0;
		}
		if(mode == EDITOR_MODE_NAME){
			SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
			if(roomModified){
				if(!EditorSaveRoomData(current_room,room_adjacent))
					continue;
				roomModified = false;
			}
			if(timeModified){ EditorWriteTime(editorTime); timeModified = false; }
			EditorEditName();
			ClearVram();
			EditorLoadRoom(current_room);
			DrawWindowFrame(WINDOW_X_OFF-1,WINDOW_Y_OFF-1,(NUM_TILES_X*2)+1,(NUM_TILES_Y*2)+1);
			tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));
			mode = EDITOR_MODE_TILE;
			FadeIn(1,false);
			continue;
		}

		bool doSave = bothClick || (leftClick && EditorHit(8,25,4,1,mx,my));
		bool doTest = leftClick && EditorHit(14,25,4,1,mx,my);
		bool doExit = leftClick && EditorHit(20,25,4,1,mx,my);

		/* START keeps its original save/test role. START+dpad follows links;
		 * START+L/R keeps the original previous/next room-number shortcut. */
		if(pad && (controllerState & BTN_START)){
			bool nav = false;
			uint8_t nextRoom = current_room;
			if((controllerState & BTN_UP) && !(prevControllerState & BTN_UP) && room_adjacent[2] != 0xffu){ nextRoom = room_adjacent[2]; nav = true; }
			else if((controllerState & BTN_DOWN) && !(prevControllerState & BTN_DOWN) && room_adjacent[3] != 0xffu){ nextRoom = room_adjacent[3]; nav = true; }
			else if((controllerState & BTN_LEFT) && !(prevControllerState & BTN_LEFT) && room_adjacent[0] != 0xffu){ nextRoom = room_adjacent[0]; nav = true; }
			else if((controllerState & BTN_RIGHT) && !(prevControllerState & BTN_RIGHT) && room_adjacent[1] != 0xffu){ nextRoom = room_adjacent[1]; nav = true; }
			else if((controllerState & BTN_SL) && !(prevControllerState & BTN_SL)){
				nextRoom = current_room ? current_room-1u : MAX_ROOMS-1u; nav = true;
			}else if((controllerState & BTN_SR) && !(prevControllerState & BTN_SR)){
				nextRoom = current_room+1u; if(nextRoom >= MAX_ROOMS) nextRoom = 0; nav = true;
			}
			if(nav){
				SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
				if(roomModified){
					if(!EditorSaveRoomData(current_room,room_adjacent))
						continue;
					roomModified = false;
				}
				current_room = nextRoom;
				EditorLoadRoom(current_room);
				tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));
			}else if((controllerState & BTN_SELECT) && !(prevControllerState & BTN_SELECT)){
				doExit = true;
			}else if((controllerState & BTN_START) && !(prevControllerState & BTN_START)){
				doTest = true;
			}
		}

		if(doSave || doTest || doExit){
			SetMapTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2),tile_under);
			if(doTest && !EditorRoomWithinLimits()){
				drawText(2,24,editor_limit_message);
				continue;
			}
			if(roomModified){
				if(!EditorSaveRoomData(current_room,room_adjacent))
					continue;
				roomModified = false;
			}
			if(timeModified){ EditorWriteTime(editorTime); timeModified = false; }
			if(doExit)
				break;
			if(doTest){
				EditorTestRoom(current_room);
				ClearVram();
				EditorLoadRoom(current_room);
				DrawWindowFrame(WINDOW_X_OFF-1,WINDOW_Y_OFF-1,(NUM_TILES_X*2)+1,(NUM_TILES_Y*2)+1);
				tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));
				FadeIn(1,false);
			}else if(doSave){
				EditorLoadRoom(current_room);
				DrawWindowFrame(WINDOW_X_OFF-1,WINDOW_Y_OFF-1,(NUM_TILES_X*2)+1,(NUM_TILES_Y*2)+1);
				tile_under = GetTile(WINDOW_X_OFF+(cursorx*2),WINDOW_Y_OFF+2+(cursory*2));
			}
		}

		mouseLeftPrev = mouseLeft;
		mouseRightPrev = mouseRight;
		mouseBothPrev = mouseBoth;
	}

	FadeOut(1,true);
	hideSprites(0,MAX_SPRITES);
	FadeIn(2,false);
}



void title(){
	hideSprites(0,MAX_SPRITES);

	uint16_t idleticks;
TITLE_TOP:
	idleticks = 0;
	SetTileTable(title_tiles);//read below for the explanation of a trick
	font_tile_offset = 197;
//	DrawMap2(0,0,title_map);
	ClearVram();//needed??
	RamifyScreen(0,pgm_read_word(&sd_anim_gfx_offsets[7]),(26*30UL));//title screen, there is a trick that is a bit cryptic however
	//to save space the map and first RAM_TILES_COUNT tiles are stored in SD, all other tiles are stored in flash. This requires manually
	//grabbing the first RAM_TILES_COUNT tiles from the converted image and putting them on SD(immediately after the map), then cutting them out
	//of the flash data so that all indices with the unmodified map still line up. In the end, it saves VRAM_SIZE+(RAM_TILES_COUNT*64)=3114 bytes,
	//which is enough for a full song maybe more. I only do stuff like that towards the end when I am absolutely sure RAM_TILES_COUNT will not change

//	for(uint16_t i=0;i<RAM_TILES_COUNT*64;i++)
//		ram_tiles[i] = 0x49;
//	uint8_t j=0;
//	for(uint16_t i=(VRAM_TILES_H*11);i<(VRAM_TILES_H*11)+30;i++)//setup episode sub title option(ram tiles can be loaded from SD)
//		vram[i] = j++;

	SetMasterVolume(TQ_MASTER_VOL);
	FadeIn(4,false);
	uint8_t cursorpos = 0;
//	uint8_t blink = 0;
	while(true) {
////////////////////////////////////////////////////////////////
//
//controllerState = BTN_START;
//
////////////////
////
		bool titleMouse = TQInput_IsMouse(0);
		uint16_t titleAccept = (uint16_t)(BTN_START | (titleMouse ? (BTN_A|BTN_B) : 0u));
		uint16_t titleMove = (uint16_t)(BTN_UP|BTN_DOWN | (titleMouse ? (BTN_LEFT|BTN_RIGHT) : 0u));
		if((controllerState & titleAccept) && !(prevControllerState & titleAccept)){
			TriggerFx(SOUND_GOLD,255,true);
			if(cursorpos == 0){//play
				SD_ChooseEpisode(0);
				break;
			}else{//editor
				Editor();
				goto TITLE_TOP;
			}
		}else if((controllerState & titleMove) && !(prevControllerState & titleMove)){
			cursorpos = !cursorpos;
			idleticks = 0;
			uint8_t t = vram[(VRAM_TILES_H*19)+13];
			vram[(VRAM_TILES_H*19)+13] = vram[(VRAM_TILES_H*19)+13+VRAM_TILES_H];//swap cursor tile around
			vram[(VRAM_TILES_H*19)+13+VRAM_TILES_H] = t;
			TriggerFx(SOUND_HURT,255,true);
		}


		if(++idleticks > 60*30){//start demo playback after 30 seconds
			sd_episode = 0;
			episode_base_time_limit = 250;
			demo_hold_pad = 0;
			demo_pad_state = 0;
			demo_pos = 0;
			demo_playing = 1;
			if(trackNo == 1)
				StartSong(song1);
			break;
		}


		WaitVsync(1);
	 }


	FadeOut(2,true);
	FadeIn(2,false);

///////

	if(!demo_playing){
		textWriter(2,4,intro1Str);
		textWriter(3,4,intro2Str);
		FadeOut(2,true);
		if(trackNo == 1)
			StartSong(song1);
	}
	font_tile_offset = 0;//redundant, done in textWriter above...

	SetTileTable(font_tiles);//font tiles are immediately followed by map tiles, because we need font in the title and map and don't want to include twice
	FadeIn(1,false);
	ClearVram();

}


void newgame(){

	for(uint8_t i=0;i<MAX_ROOMS;i++)
		roomstate[i] = 0;

	initRoom(0);
	DrawWindowFrame(WINDOW_X_OFF-1,WINDOW_Y_OFF-1,(NUM_TILES_X*2)+1,(NUM_TILES_Y*2)+1);
	initPlayer();

}


void VsyncRoutine();

void setup(){

	trackNo = 1;
	InitMusicPlayer(patches);
	SetTileTable(font_tiles);
	SetSpritesTileTable(sprite_tiles);
	SetUserPostVsyncCallback(&VsyncRoutine);
	DDRC = 0;
	font_tile_offset = 0;
	ClearVram();
	SD_Startup();//open and if needed, initialize high score file, then load game data file
#if PETRI_COPROC
	PetriCoprocInit();
	if (controllerState & BTN_SELECT) PetriSetEnhanced(0);
	if (!tq_mix_mode) InitMusicPlayer(patches);
#endif
	UzeboxIntro();//do SD animation stuff and display credits
}

void updateTiles(){
//screen is confirmed 14 tiles wide
// Original Toorum tracker/audio now runs from the custom inline backend.

	//frame++;
	if(++frame&1)//fix for 60hz timing
		return;

	// update single row per frame
	//uint8_t base = (frame & 7) + 1;
	//base *= NUM_TILES_X;
	uint8_t y_pos = ((frame>>1)%NUM_TILES_Y)+1;//?+1 why..
	uint16_t voff = (((y_pos*2)+WINDOW_Y_OFF)*VRAM_TILES_H)+WINDOW_X_OFF;//((frame & 7) + 1)*VRAM_TILES_H;
	for(uint8_t i = 0; i < NUM_TILES_X*2; i+=2) {
		uint8_t t = vram[voff];
		switch(t) {
		case TILE_GOLD+RAM_TILES_COUNT:
		case TILE_HEART_BIG+RAM_TILES_COUNT:
		case TILE_PRINCESS+RAM_TILES_COUNT:
			vram[voff]+=4;
			vram[voff+1]+=4;
			vram[voff+VRAM_TILES_H]+=4;
			vram[voff+VRAM_TILES_H+1]+=4;
		break;

		case TILE_GOLD+4+RAM_TILES_COUNT:
		case TILE_HEART+RAM_TILES_COUNT:
		case TILE_PRINCESS+4+RAM_TILES_COUNT:
			vram[voff]-=4;
			vram[voff+1]-=4;
			vram[voff+VRAM_TILES_H]-=4;
			vram[voff+VRAM_TILES_H+1]-=4;
		break;

		}
		voff+=2;
	}
}


void hideSprites(uint8_t start, uint8_t end){
	for(uint8_t i=start;i<end;i++)
		sprites[i].x = SCREEN_TILES_H*TILE_WIDTH;

}




void DrawMenuBG(){

	for(uint8_t i=0;i<64;i++){
		ram_tiles[(21*64)+i] = 0x09;
		ram_tiles[(22*64)+i] = 0x49;
	}
	ClearVram();

	for(uint8_t i=0;i<SCREEN_TILES_H;i++){
		vram[(VRAM_TILES_H*3)+i] = 21;//make horizontal lines on top and bottom(same colors as title)
		vram[(VRAM_TILES_H*22)+i] = 21;
	}

	for(uint16_t i=0;i<VRAM_SIZE;i++){//fill in between the 2 lines wi
		if(vram[i] == 21)
			break;
		vram[i] = 22;
	}

	for(uint16_t i=VRAM_TILES_H*23;i<VRAM_SIZE;i++)
		vram[i] = 22;

	SetTileTable(font_tiles);
	font_tile_offset = 0;

}


void ShowHighScores(){

	DrawMenuBG();

	//copy the high score data into ram tiles
	if(SD_ReadHighScoreTable())
		return;

/*
	uint16_t checksum = 0;
	for(uint16_t i=0;i<510;i++)
		checksum += ram_tiles[i];
	if(checksum != ((ram_tiles[510]<<8)+(ram_tiles[511]))){//data is corrupted, do something about it?

	}
*/
	drawText(8,5,PSTR("-HALL OF FAME-"));
	uint16_t off = SD_HighScoreTableOffset();
	for(uint8_t i=0;i<SD_MAX_HIGH_SCORE_ENTRIES;i++){

		uint8_t x = 8;
		uint8_t y = 8+(i*2);
		for(uint8_t j=0;j<SD_HIGH_SCORE_ENTRY_SIZE-2;j++){
			uint8_t ch = ram_tiles[off++];
			uint8_t tile = ch;
			SetTile(x++,y, tile);
		}
		x += 2;

		uint16_t score = ram_tiles[off++]<<8;
		score |= ram_tiles[off++];

		uint16_t s = 10000;
		for(uint8_t j=0;j<5;j++) {
			uint8_t n = score / s;
			score -= n * s;
			s /= 10;
			SetTile(x++, y, 33+n);//charToTile('0'+n));
		}
	}

	FadeIn(2,false);

	uint16_t idlecount = 0;

	while(1){
		WaitVsync(1);
		if((!prevControllerState && controllerState) || ++idlecount > 10*60)
			break;
	}
//SHOW_HIGH_SCORE_BOTTOM:
	FadeOut(4,true);

}



void EnterHighScore(){

//enters with screen faded out
	hideSprites(0,MAX_SPRITES);
	DrawMenuBG();

	//copy the high score sector appended inside TOORUMQU.UZE into ram tiles
	if(SD_ReadHighScoreTable()){
		drawText(3,10,PSTR("- HIGH SCORE DATA ERROR -"));
		drawText(4,11,PSTR("REBUILD TOORUMQU.UZE"));
		FadeIn(1,false);
		while(1){
			WaitVsync(1);
			if(controllerState & BTN_START && !(prevControllerState & BTN_START))
				goto ENTER_HIGH_SCORE_BOTTOM;
		}
	}
	const uint16_t highScoreBase = SD_HighScoreTableOffset();

	uint8_t place = 255;
	for(uint8_t i=0;i<SD_MAX_HIGH_SCORE_ENTRIES;i++){//find insertion point in this episode's table
		const uint16_t off = (uint16_t)(highScoreBase + (i*SD_HIGH_SCORE_ENTRY_SIZE));
		uint16_t total = (uint16_t)ram_tiles[off+(SD_HIGH_SCORE_ENTRY_SIZE-2)]<<8;
		total |= ram_tiles[off+(SD_HIGH_SCORE_ENTRY_SIZE-1)];
		if(total < p.score){
			place = i;
			break;
		}
	}
	if(place == 255)//did the player get on the board?
		return;

	FadeIn(2,false);
	uint8_t pos = 0;
	uint8_t flash = 0;

	drawText(3,5,PSTR("CONGRATULATIONS YOU MADE"));
	drawText(6,7,PSTR("THE LEADER BOARD!"));
	drawText(7,9,PSTR("ENTER YOUR NAME"));

	for(uint16_t i=512;i<512+64;i++)//make a white tile for cursor flash, avoid the score sector image
		ram_tiles[i] = 0xFF;

	uint16_t voff = (VRAM_TILES_H*11)+7;

	while(1){
		WaitVsync(1);
		if(++flash > 14)
			flash = 0;

		for(uint8_t i=0;i<(SD_HIGH_SCORE_ENTRY_SIZE-2);i++)
			vram[voff+i] = charbuf[i]+RAM_TILES_COUNT;

		if(flash < 7)
			vram[voff+pos] = 8;

		if(pos < (SD_HIGH_SCORE_ENTRY_SIZE-3) && (controllerState & BTN_RIGHT) && !(prevControllerState & BTN_RIGHT))
			pos++;
		else if(pos > 0 && (controllerState & BTN_LEFT) && !(prevControllerState & BTN_LEFT))
			pos--;
		else if((controllerState & BTN_UP) && !(prevControllerState & BTN_UP)){
			if(++charbuf[pos] > 43)
				charbuf[pos] = 0;
		}else if((controllerState & BTN_DOWN) && !(prevControllerState & BTN_DOWN)){
			if(charbuf[pos])
				charbuf[pos]--;
			else
				charbuf[pos] = 43;
		}else if((controllerState & BTN_START) && !(prevControllerState & BTN_START)){
			for(uint8_t i=0;i<SD_HIGH_SCORE_ENTRY_SIZE-2;i++){
				if(charbuf[i])
					goto ENTER_HIGH_SCORE_BREAKOUT;
			}
		}
	}
ENTER_HIGH_SCORE_BREAKOUT:

	/* Insert directly into the seven-entry list. The original code appended an
	 * eighth temporary entry but never sorted that final entry into the visible
	 * table, so newly entered scores could be written to SD yet immediately
	 * disappear. */
	for(int8_t i=(int8_t)SD_MAX_HIGH_SCORE_ENTRIES-1; i>(int8_t)place; i--){
		const uint16_t dst = (uint16_t)(highScoreBase + ((uint8_t)i*SD_HIGH_SCORE_ENTRY_SIZE));
		const uint16_t src = (uint16_t)(dst-SD_HIGH_SCORE_ENTRY_SIZE);
		for(uint8_t j=0;j<SD_HIGH_SCORE_ENTRY_SIZE;j++)
			ram_tiles[dst+j] = ram_tiles[src+j];
	}

	const uint16_t insertOff = (uint16_t)(highScoreBase + (place*SD_HIGH_SCORE_ENTRY_SIZE));
	for(uint8_t i=0;i<SD_HIGH_SCORE_ENTRY_SIZE-2;i++)
		ram_tiles[insertOff+i] = charbuf[i];
	ram_tiles[insertOff+(SD_HIGH_SCORE_ENTRY_SIZE-2)] = p.score>>8;
	ram_tiles[insertOff+(SD_HIGH_SCORE_ENTRY_SIZE-1)] = p.score&0xFF;

	if(SD_WriteHighScoreTable())
		drawText(4,20,PSTR("HIGH SCORE SAVE ERROR"));

ENTER_HIGH_SCORE_BOTTOM:
	FadeOut(4,true);
	return;
}






void tiletest(){
return;
ClearVram();
for(uint16_t i=0;i<VRAM_SIZE;i++){
	vram[i] = i;
}
/*
uint16_t start = 0*64;
uint16_t end = 30*64;
for(uint16_t i=start;i<end;i++){
	ram_tiles[i-(start)] = pgm_read_byte(&titlescreen[i]);

	uint8_t p;
	p = 0;
	if(ram_tiles[i-(start)]&0b00000001)//D0 blue 0
		p |= 0b01000000;
	if(ram_tiles[i-(start)]&0b00000010)//D1 blue 1
		p |= 0b10000000;
	if(ram_tiles[i-(start)]&0b00000100)//D2 green 0
		p |= 0b00001000;
	if(ram_tiles[i-(start)]&0b00001000)//D3 green 1
		p |= 0b00010000;
	if(ram_tiles[i-(start)]&0b00010000)//D4 green 2
		p |= 0b00100000;
	if(ram_tiles[i-(start)]&0b00100000)//D5 red 0
		p |= 0b00000001;
	if(ram_tiles[i-(start)]&0b01000000)//D6 red 1
		p |= 0b00000010;
	if(ram_tiles[i-(start)]&0b10000000)//D7 red 2
		p |= 0b00000100;
	ram_tiles[i-(start)] = p;

}
*/
while(1);}


void VsyncRoutine(){

	updateController();

	if(demo_playing){
		if(controllerState & BTN_START){
			p.gameover = 3;
			demo_playing = false;
			music_fade_frames = 1;
			music_fade_step = 6;
		}//rest is done in UpdatePlayer(), since depending on SD load times per card, the tick numbers could be off!! Keep logic timing separate from video!!
	}

	if(music_fade_frames){
		if(!music_fade_delay){
			if(GetMasterVolume() < music_fade_step){
				SetMasterVolume(0);
				music_fade_frames = 0;
				StopSong();
			}else
				SetMasterVolume(GetMasterVolume()-music_fade_step);
			music_fade_delay = music_fade_frames;
		}else
			music_fade_delay--;
	}
//	music_fade_frames = frames;

/*
	for(uint8_t roff=0;roff<RAM_TILES_COUNT;roff++){

		uint8_t t = ram_tiles_restore[roff].tileIndex;
		if(t >= FIRST_BORDER_TILE){//player moved over the window, blit it over them to avoid looking weird
			for(uint8_t rtoff=0;rtoff<64;rtoff++){
				uint8_t t2 = pgm_read_byte(&tiles[(t*64)+rtoff]);//reblit
				ram_tiles[(roff*64)+rtoff] = t2;
			}
		}
	}
*/

}


void main(){

	setup();
MAIN_TOP:
	SD_OpenFile(SD_DATA_FILE_NAME);

	title();
	newgame();

	while(1) {

		//updateController();//done in vsyncRoutine now

		if(!p.gameover) {

			updateTiles();
			updatePlayer();//ORDER HAS CHANGED
			hideSprites(4,MAX_SPRITES);
			updateEnemies();
		}else{
			// game over

			if(p.gameover == 3){//user bypassed the attract mode demo or it ended
				FadeOut(2,true);
				demo_playing = false;
				controllerState = 0;//needed??
				hideSprites(0,MAX_SPRITES);
				ShowHighScores();
				goto MAIN_TOP;
			}

			if(p.gameover == 1)//player dead
				hideSprites(0,MAX_SPRITES);


			// Score bonus from remaining time.  Consume large totals in decimal
			// chunks so an accidentally generous editor time limit does not make
			// the victory screen count hundreds of individual seconds.  The score
			// is identical to the old +25-per-second path.
			if(p.gameover == 2) {//won game
				while(p.time) {

					if(p.time < 256UL)
						p.time = 0;
					else{
						uint16_t seconds = (uint16_t)(p.time >> 8);
						uint8_t bonusSeconds;
						uint8_t wait;

						if(seconds >= 100u){
							bonusSeconds = 100;
							wait = 10;
						}else if(seconds >= 10u){
							bonusSeconds = 10;
							wait = 5;
						}else{
							bonusSeconds = 1;
							if(seconds > 6u)
								wait = 10;
							else if(seconds > 2u)
								wait = 14;
							else
								wait = 30;
						}

						WaitVsync(wait);
						if(!demo_playing) TriggerFx(SOUND_GOLD,255,true);
						p.score += (uint16_t)(25u * bonusSeconds);
						p.time -= ((uint32_t)bonusSeconds << 8);
						updateScoreBar();
					}
				}

			}

			if((p.gameover == 1 || (p.gameover == 2 && !p.time)) && controllerState & BTN_START) {
				FadeOut(6,true);
				while(GetMasterVolume()){
					music_fade_frames = 1;
					music_fade_step = 6;
					WaitVsync(1);
				}
				StopSong();
				WaitVsync(25);
				EnterHighScore();
				ShowHighScores();
				goto MAIN_TOP;
			}

		}

		updateScoreBar();

		WaitVsync(1);
	}
}
