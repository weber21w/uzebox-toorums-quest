void SD_Crash(uint8_t step, uint8_t error){

	DDRC = 255;
	DrawMenuBG();
	drawText(9,10,PSTR("SD ERROR- ."));
	SetTile(9+9,10,step+33);
	SetTile(9+11,10,error+33);

	drawText(5,18,		PSTR("PRESS START TO RESET"));

	if(error == 0)
		drawText(3,12,	PSTR("CANNOT OPEN TOORUMQU.UZE"));
	else if(error == 1)
		drawText(1,12,	PSTR("FAILED TO READ EPISODES INDEX"));
	else if(error == 2)
		drawText(5,12,	PSTR("FAILED TO READ LEVEL"));
	else if(error == 3)
		drawText(5,12,	PSTR("LEVEL DATA IS CORRUPT"));
	else if(error == 4)
		drawText(3,12,	PSTR("NO EDITOR LEVEL AVAILABLE"));
	else
		drawText(5,12,	PSTR("FAILED TO WRITE LEVEL"));

	uint8_t count = 0;

	while(1){
		WaitVsync(1);
		if(controllerState & BTN_START && !(prevControllerState & BTN_START))
			SoftReset();
		if(++count > 15)
			SetLedOn();
		else
			SetLedOff();
		if(count > 30)
			count = 0;
	}
}


/* TOORUMQU.UZE is the only Petit FatFs file used at runtime. All logical
 * offsets address the packrom dependency, which begins after the 512-byte UZE
 * header and fixed 60 KiB program area. Keeping a single file also removes the
 * old one-byte active-file routing state. */
FRESULT SD_Seek(uint32_t offset){
	return pf_lseek(offset + SD_DATA_FILE_BASE);
}

uint8_t SD_OpenFile(char *file){
	FRESULT res;

	for(uint8_t i=0;i<SD_MAX_OPEN_ATTEMPTS;i++){
		pf_mount(NULL);
		res = pf_mount(&fs);
		res |= pf_open(file);

		if(!res)
			return 0;

		if(i == SD_MAX_OPEN_ATTEMPTS-1)
			return 1;
		WaitVsync(4);
	}
	return 1;
}

uint16_t SD_HighScoreTableOffset(void){
	/* Four 128-byte episode score slots fit in each 512-byte sector.  This
	 * avoids a table ever crossing a Petit FatFs write boundary. */
	return (uint16_t)((sd_episode & 3u) << 7);
}

uint8_t SD_ReadHighScoreTable(void){
	FRESULT res;
	WORD bt;
	uint32_t sectorOffset = SD_HIGH_SCORE_OFFSET +
		((uint32_t)(sd_episode >> 2) * SD_SECTOR_SIZE);

	/* Reopen the UZE explicitly because Petit FatFs has one active file and
	 * editor/game reads may have changed the current file position. */
	if(SD_OpenFile(SD_DATA_FILE_NAME))
		return 1;

	res = SD_Seek(sectorOffset);
	if(res)
		return 1;
	res = pf_read((BYTE *)ram_tiles,SD_SECTOR_SIZE,&bt);
	if(res || bt != SD_SECTOR_SIZE)
		return 1;

	/* Each preallocated score sector carries its own signature. */
	if(ram_tiles[510] != 'T' || ram_tiles[511] != 'Q')
		return 2;
	return 0;
}

uint8_t SD_WriteHighScoreTable(void){
	FRESULT res;
	WORD bt;
	uint32_t sectorOffset = SD_HIGH_SCORE_OFFSET +
		((uint32_t)(sd_episode >> 2) * SD_SECTOR_SIZE);

	if(SD_OpenFile(SD_DATA_FILE_NAME))
		return 1;

	res = SD_Seek(sectorOffset);
	if(res)
		return 1;
	res = pf_write((BYTE *)ram_tiles,SD_SECTOR_SIZE,&bt);
	if(res || bt != SD_SECTOR_SIZE)
		return 1;
	res = pf_write(0,0,0);
	if(res)
		return 1;
	return 0;
}

void SD_Startup(){
	if(SD_OpenFile(SD_DATA_FILE_NAME))
		SD_Crash(0,0);
}
void SD_ChooseEpisode(bool editor_only){//initializes SD card and loads episode. if more than 1 episode is available, then user is give a choice menu
//return;
	DDRC = 0;
	sd_episode = 0;
	hideSprites(0,MAX_SPRITES);//todo weird weird SD reading problem....
	DrawMenuBG();
//	SetRenderingParameters(FIRST_RENDER_LINE,2);

	uint8_t num_episodes_available = 0;
	FRESULT res;
	WORD	br;
	uint8_t cursorpos = 0;



	res =	SD_Seek((uint32_t)(SD_EPISODE_HEADER_OFFSET));
	res |=	pf_read((BYTE *)ram_tiles,SD_EPISODE_HEADER_SIZE,&br);



	drawText(5,4,PSTR("-SELECT EPISODE-"));


//	res =	SD_Seek(0);
//	res |=	pf_read((BYTE *)ram_tiles,SD_EPISODE_HEADER_SIZE,&br);//WHY IN THE FUCK DOES THIS WORK, THEN CHANGE UNRELATED CODE AND IT DOESN'T?!?!?!

	bool found_editor_slot = false;

	for(uint8_t i=0;i<SD_MAX_EPISODES;i++){//print all names for available episodes

		if(!ram_tiles[(i*32)])//no name, no episodes can then follow
			break;

		num_episodes_available++;
		if(ram_tiles[(i*32)] == '.')
			found_editor_slot = true;

		if(editor_only && ram_tiles[(i*32)] != '.'){
			drawText(5,7+(i<<1),PSTR("-SLOT NOT WRITABLE-"));
			if(cursorpos == i)
				cursorpos++;
		}else
			drawTextRam(5,7+(i<<1),ram_tiles+(i*32UL));
	}

	if(num_episodes_available == 0)//can only use episode from flash, SD disabled
		SD_Crash(2,3);//mounted it OK, no read error, but no data here??

	if(editor_only && !found_editor_slot)
		SD_Crash(5,4);

	DDRC = 255;
	while(true){
		WaitVsync(1);

		bool episodeMouse = TQInput_IsMouse(0);
		uint16_t episodeAccept = (uint16_t)(BTN_START | (episodeMouse ? (BTN_A|BTN_B) : 0u));
		if((controllerState & episodeAccept) && !(prevControllerState & episodeAccept)){
			if(editor_only && ram_tiles[(cursorpos*32)] != '.'){
				TriggerFx(SOUND_HURT,255,true);

			}else{
				sd_episode = cursorpos;

				episode_base_time_limit		= ram_tiles[(sd_episode*32)+30]<<8UL;
				episode_base_time_limit		|= ram_tiles[(sd_episode*32)+31];
				//episode_base_time_limit = (uint16_t)300UL;
				break;
			}

		}

		uint16_t episodePrev = (uint16_t)(BTN_UP | (episodeMouse ? BTN_LEFT : 0u));
		uint16_t episodeNext = (uint16_t)(BTN_DOWN | (episodeMouse ? BTN_RIGHT : 0u));
		if((controllerState & episodePrev) && !(prevControllerState & episodePrev)){
			if(--cursorpos >= num_episodes_available)//rollover
				cursorpos = num_episodes_available-1;
		}else if((controllerState & episodeNext) && !(prevControllerState & episodeNext)){
			if(++cursorpos >= num_episodes_available)
				cursorpos = 0;
		}

		for(uint8_t i=7-1;i<SCREEN_TILES_V-4;i++){
			SetTile(3,i,FIRST_MAP_TILE);
			SetTile(4,i,FIRST_MAP_TILE);
		}
		SetMapTile(3,7+(cursorpos<<1)-1,TILE_KEY);

	}

	FadeOut(1,true);
	ClearVram();
	FadeIn(3,false);
}
