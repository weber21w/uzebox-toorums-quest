/* Host fixture. Game functions and data are inserted from the actual sources;
 * only hardware services are mocked here. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PROGMEM
#define PSTR(s) (s)
#define RAM_TILES_COUNT 36
#define TILE_WIDTH 8
#define TILE_HEIGHT 8
#define VRAM_TILES_H 30
#define SCREEN_TILES_H 30
#define SCREEN_TILES_V 26
#define MAX_SPRITES 32
#define MAX_ENEMIES 4
#define BTN_LEFT 1
#define BTN_RIGHT 2
#define BTN_UP 4
#define BTN_DOWN 8
#define BTN_A 16
#define BTN_Y 32
#define BTN_SELECT 64
#define BTN_B 128
#define BTN_START 256
#define pgm_read_byte(p) (*(const uint8_t *)(p))
/* GAME_TYPES */

typedef int FRESULT;
typedef uint16_t WORD;
typedef uint8_t BYTE;
struct BgRestoreStruct { uint8_t *addr; uint8_t tileIndex; };
struct Sprite { uint8_t x,y,flags,tileIndex; } sprites[MAX_SPRITES];
struct BgRestoreStruct ram_tiles_restore[RAM_TILES_COUNT];
Player p;
uint8_t vram[VRAM_TILES_H*SCREEN_TILES_V], ram_tiles[RAM_TILES_COUNT*64];
uint8_t roomstate[MAX_ROOMS], room_adjacent[4], sd_episode=3;
uint8_t font_tile_offset, music_fade_frames, music_fade_step, frame;
uint16_t controllerState, prevControllerState;
uint32_t episode_base_time_limit=255;
bool demo_playing;
uint8_t demo_hold_pad, demo_pad_state;
uint16_t demo_pos;
const uint8_t demo_data[]={255,1};
const uint8_t font_tiles[]={0};
static uint8_t disk_image[184320], original_disk[184320];
static uint32_t disk_pos;
static uint8_t requested_tiles, active_tiles;
static unsigned draw_calls, writes, sprite_frames;
static int dialog_ticks;
static uint16_t dialog_button;
static bool mouse_present=true;
static uint8_t rendered_frame;

static void sprite_frame(void){
    active_tiles=requested_tiles;
    /* Mode 3 allocates from its latched user RAM tile boundary. A single
     * unaligned pointer can touch four tiles; pixel contents are arbitrary. */
    if(sprites[0].x<SCREEN_TILES_H*8){
        assert(active_tiles+4<=RAM_TILES_COUNT);
        memset(ram_tiles+active_tiles*64,0xa5,4*64);
        sprite_frames++;
    }
}
void SetUserRamTilesCount(uint8_t count){requested_tiles=count;}
void WaitVsync(int n){
    while(n--){
        sprite_frame();
        prevControllerState=controllerState;
        if(dialog_ticks>0 && --dialog_ticks==0) controllerState=dialog_button;
    }
}
void hideSprites(uint8_t first,uint8_t end){
    for(uint8_t i=first;i<end;i++)sprites[i].x=SCREEN_TILES_H*8;
}
void ClearVram(void){memset(vram,RAM_TILES_COUNT,sizeof(vram));}
void FadeOut(int speed,bool wait){} void FadeIn(int speed,bool wait){}
void SetTileTable(const void *p){} void DrawWindowFrame(int x,int y,int w,int h){}
void drawText(int x,int y,const char *s){} void SetTile(int x,int y,int tile){}
void SD_Crash(int step,int error){abort();}
FRESULT SD_Seek(uint32_t pos){disk_pos=pos;return 0;}
FRESULT pf_read(BYTE *out,WORD size,WORD *read){
    assert(disk_pos+size<=sizeof(disk_image));
    memcpy(out,disk_image+disk_pos,size/2);
    sprite_frame();
    memcpy(out+size/2,disk_image+disk_pos+size/2,size-size/2);
    disk_pos+=size;*read=size;return 0;
}
FRESULT pf_write(const BYTE *in,WORD size,WORD *written){
    if(!in)return 0;
    assert(disk_pos+size<=sizeof(disk_image));
    memcpy(disk_image+disk_pos,in,size/2);
    sprite_frame();
    memcpy(disk_image+disk_pos+size/2,in+size/2,size-size/2);
    disk_pos+=size;*written=size;writes++;return 0;
}
bool TQInput_IsMouse(uint8_t port){return mouse_present && port==1;}
int8_t TQInput_MouseDX(uint8_t port){return 0;} int8_t TQInput_MouseDY(uint8_t port){return 0;}
bool TQInput_MouseLeft(uint8_t port){return false;} bool TQInput_MouseRight(uint8_t port){return false;}
void WriteEeprom(uint16_t offset,uint8_t value){}
void updateMoving(void){} void updateClimbing(void){} void updateJumpAndFall(void){}
void updatePickup(void){} void updateCurrentRoom(void){} void updateHurt(void){} void updateTime(void){}
void updateSprite(uint8_t index,uint8_t frame,bool flip,int16_t x,int16_t y){rendered_frame=frame;}
uint8_t pauseMenu(void){return 0;}
/* GAME_FUNCTIONS */

static void empty_room(void){
    for(uint8_t y=0;y<9;y++)for(uint8_t x=0;x<13;x++)
        SetMapTile(WINDOW_X_OFF+2*x,WINDOW_Y_OFF+2+2*y,TILE_EMPTY);
}
static void tile(uint8_t x,uint8_t y,uint8_t t){
    SetMapTile(WINDOW_X_OFF+2*x,WINDOW_Y_OFF+2+2*y,t);
}
static uint8_t map_tile(uint8_t x,uint8_t y){
    return EditorReadMapTile((WINDOW_Y_OFF+2+2*y)*VRAM_TILES_H+WINDOW_X_OFF+2*x);
}
static void pointer_on(void){EditorMousePointer(1,119,119);}

static void test_sector_io(void){
    for(uint8_t room=0;room<4;room++){
        memcpy(disk_image,original_disk,sizeof(disk_image));
        empty_room();tile(1,1,TILE_KEY);tile(5,2,TILE_WYVERN_MOVE_UP);
        pointer_on();unsigned before=sprite_frames;
        const uint8_t links[]={4,5,6,7};
        assert(EditorSaveRoomData(room,links));
        assert(requested_tiles==0 && sprite_frames>before);
        uint32_t off=SD_FIRST_EPISODE_OFFSET+sd_episode*SD_EPISODE_SIZE+room*128;
        assert(!memcmp(disk_image,original_disk,off));
        assert(!memcmp(disk_image+off+128,original_disk+off+128,sizeof(disk_image)-off-128));
        for(unsigned i=0;i<117;i++){
            uint8_t expected=(i==14)?3:(i==31)?9:1;
            assert(disk_image[off+i]==expected);
        }
        assert(!memcmp(disk_image+off+117,links,4));
        assert(!memcmp(disk_image+off+121,original_disk+off+121,7));
    }
    for(sd_episode=0;sd_episode<8;sd_episode++){
        memcpy(disk_image,original_disk,sizeof(disk_image));pointer_on();
        EditorWriteTime(999);
        uint32_t off=sd_episode*32u+30u;
        assert(!memcmp(disk_image,original_disk,off));
        assert(disk_image[off]==3 && disk_image[off+1]==231);
        assert(!memcmp(disk_image+off+2,original_disk+off+2,sizeof(disk_image)-off-2));
        assert(requested_tiles==0 && episode_base_time_limit==999);
    }
    sd_episode=3;
    for(unsigned save=0;save<2;save++){
        memcpy(disk_image,original_disk,sizeof(disk_image));
        controllerState=prevControllerState=0;dialog_ticks=5;dialog_button=save?BTN_A:BTN_B;
        unsigned before=sprite_frames;writes=0;
        assert(EditorEditName()==(bool)save);
        assert(!memcmp(disk_image,original_disk,sizeof(disk_image)));
        assert(sprite_frames>before && requested_tiles==0 && writes==save);
    }
    puts("  editor sector buffers survive sprite interrupts in room/time/name saves and name cancel");
}

static void test_limits(void){
    empty_room();
    for(unsigned i=0;i<4;i++)tile(i,0,TILE_GHOST_MOVE_LEFT);
    assert(!EditorCanPlaceTile(4,0,TILE_EMPTY,TILE_WYVERN_MOVE_UP));
    assert(EditorCanPlaceTile(0,0,TILE_GHOST_MOVE_LEFT,TILE_WYVERN_MOVE_UP));
    assert(EditorCanPlaceTile(0,0,TILE_GHOST_MOVE_LEFT,TILE_EMPTY));
    assert(EditorRoomWithinLimits());
    /* A cursor preview must not be mistaken for a committed enemy. */
    tile(4,0,TILE_WYVERN_MOVE_DOWN);
    assert(!EditorCanPlaceTile(4,0,TILE_EMPTY,TILE_WYVERN_MOVE_UP));
    assert(!EditorRoomWithinLimits());
    writes=0;assert(!EditorSaveRoomData(0,room_adjacent) && writes==0);
    assert(EditorCanPlaceTile(4,0,TILE_WYVERN_MOVE_DOWN,TILE_EMPTY));
    empty_room();
    const uint8_t items[]={TILE_KEY,TILE_DOOR,TILE_GOLD,TILE_HEART,TILE_HEART_BIG};
    for(unsigned i=0;i<8;i++)tile(i,0,items[i%5]);
    assert(EditorRoomWithinLimits());
    assert(!EditorCanPlaceTile(8,0,TILE_EMPTY,TILE_GOLD));
    assert(EditorCanPlaceTile(0,0,TILE_KEY,TILE_HEART_BIG));
    assert(EditorCanPlaceTile(8,0,TILE_EMPTY,TILE_WYVERN_MOVE_DOWN));
    tile(8,0,TILE_GOLD);assert(!EditorRoomWithinLimits());
    /* Existing over-limit rooms retain every source marker during editing. */
    uint32_t off=SD_FIRST_EPISODE_OFFSET+sd_episode*SD_EPISODE_SIZE+128;
    memset(disk_image+off,1,117);
    const uint8_t enemies[]={8,9,11,12,13};
    memcpy(disk_image+off,enemies,5);memset(disk_image+off+117,255,4);
    roomstate[1]=255;EditorLoadRoom(1);
    assert(roomstate[1]==0);
    for(unsigned i=0;i<5;i++)assert(EditorEncodeTile(map_tile(i,0))==enemies[i]);
    assert(!EditorRoomWithinLimits());
    tile(4,0,TILE_EMPTY);assert(EditorRoomWithinLimits());
    puts("  fourth enemy/eighth item allowed; additions beyond limits blocked; old excess markers preserved for repair");
}

static void hud_digit(uint8_t x,uint8_t digit){
    assert(vram[WINDOW_Y_OFF*VRAM_TILES_H+WINDOW_X_OFF+x]==RAM_TILES_COUNT+FIRST_HUD_TILE+4*digit);
}
static void hud_blank(uint8_t offset,uint8_t width){
    for(unsigned y=0;y<2;y++)for(unsigned x=0;x<width;x++)
        assert(vram[(WINDOW_Y_OFF+y)*VRAM_TILES_H+WINDOW_X_OFF+offset+x]==RAM_TILES_COUNT);
}
static void test_hud_and_animation(void){
    ClearVram();initPlayer();p.time=100u<<8;p.score=12345;draw_calls=0;
    updateScoreBar();assert(draw_calls==11);
    for(unsigned i=0;i<5;i++)hud_digit(2*i,i+1);
    hud_digit(12,1);hud_digit(14,0);hud_digit(16,0);
    uint8_t previous[sizeof(vram)];memcpy(previous,vram,sizeof(vram));
    draw_calls=0;p.time-=4;updateScoreBar();assert(draw_calls==3); /* 100 -> 99 */
    draw_calls=0;p.time-=4;updateScoreBar();assert(draw_calls==0);
    memcpy(previous,vram,sizeof(vram));updateScoreBar();assert(!memcmp(previous,vram,sizeof(vram)));
    p.score=65535;draw_calls=0;updateScoreBar();assert(draw_calls==5);
    const uint8_t digits[]={6,5,5,3,5};for(unsigned i=0;i<5;i++)hud_digit(2*i,digits[i]);
    p.health=1;draw_calls=0;updateScoreBar();assert(draw_calls==1);hud_blank(20,4);
    p.health=0;updateScoreBar();hud_blank(20,6);
    p.time=(29u<<8)+65;draw_calls=0;updateScoreBar();assert(draw_calls==0);hud_blank(12,6);
    p.time=(29u<<8)+64;draw_calls=0;updateScoreBar();assert(draw_calls==3);
    hud_digit(12,0);hud_digit(14,2);hud_digit(16,9);
    p.time=(29u<<8)+65;updateScoreBar();hud_blank(12,6);
    p.gameover=2;draw_calls=0;updateScoreBar();assert(draw_calls==3);
    p.time=999u<<8;updateScoreBar();hud_digit(12,9);hud_digit(14,9);hud_digit(16,9);
    ClearVram();initPlayer();draw_calls=0;updateScoreBar();assert(draw_calls==11);
    controllerState=prevControllerState=0;p.airBorne=true;p.climbing=false;
    p.vely=-1;updatePlayer();assert(rendered_frame==4);
    p.vely=0;updatePlayer();assert(rendered_frame==3);
    p.vely=40;updatePlayer();assert(rendered_frame==3);
    p.climbing=true;updatePlayer();assert(rendered_frame==5);
    puts("  HUD skips unchanged frames, updates digits/hearts/blink/game-over/reset; jump and climb frames correct");
}
int main(int argc,char **argv){
    assert(argc==2);FILE *f=fopen(argv[1],"rb");assert(f);
    assert(fread(original_disk,1,sizeof(original_disk),f)==sizeof(original_disk));fclose(f);
    memcpy(disk_image,original_disk,sizeof(disk_image));hideSprites(0,MAX_SPRITES);
    puts("Runtime source regression checks:");
    test_sector_io();test_limits();test_hud_and_animation();
    return 0;
}
