/*
 * Petri sound-engine patch bank used by Toorum.
 *
 * Publicly this is the normal Uzebox PatchStruct model: InitMusicPlayer()
 * receives `patches`, while TriggerNote()/TriggerFx() select entries by index.
 * The pointed-to data is interpreted by the Petri sound engine rather than by the
 * stock patch-command engine.
 */

static const PetriInstrument toorum_instruments[] PROGMEM = {
	{ 0x00,0x7f,0x04,0x00,0x03,0x00,0x00,0x00,0x00 },
	{ 0x00,0x7f,0x7f,0x09,0x5f,0x56,0x09,0x29,0x6e },
	{ 0x03,0x5e,0x3a,0x0b,0x70,0x08,0x00,0x1b,0x7f },
	{ 0x01,0x61,0x0d,0x10,0x7f,0x41,0x1d,0x00,0x00 },
	{ 0x01,0x1e,0x38,0x52,0x7f,0x3c,0x00,0x04,0x40 },
	{ 0x00,0x7f,0x20,0x7f,0x7f,0x00,0x00,0x00,0x00 },
	{ 0x03,0x7f,0x01,0x00,0x00,0x40,0x00,0x4a,0x63 },
	{ 0x01,0x7f,0x7f,0x40,0x20,0x4d,0x08,0x04,0x19 },
};

#define PETRI_HZ_TO_FREQ_DATA(hz) ((uint16_t)((65536UL * (uint32_t)(hz)) / 15735UL))
#define PETRI_FX_KEEP_FREQ 0xffffu
#define PETRI_FX_KEEP_BYTE 0xffu

/* Segment semantics: each frame applies the signed deltas. At the end of each
 * repetition, optional end-state values are applied. This expresses the four
 * original Toorum effects without any hard-coded effect-number switch. */
static const PetriFxSegment fx_gold_segments[] PROGMEM = {
    { 6, 1,    0, -(32000/12), PETRI_HZ_TO_FREQ_DATA(2710), PETRI_FX_KEEP_BYTE, PETRI_FX_KEEP_BYTE },
    { 6, 1,    0, -(32000/12), PETRI_FX_KEEP_FREQ,          PETRI_FX_KEEP_BYTE, PETRI_FX_KEEP_BYTE },
};
static const PetriFxHeader fx_gold_header PROGMEM = {
    PETRI_WAVE_PULSE, 128, PETRI_HZ_TO_FREQ_DATA(2170), 2
};

static const PetriFxSegment fx_jump_segments[] PROGMEM = {
    { 17, 1,  20,          0, PETRI_FX_KEEP_FREQ, PETRI_FX_KEEP_BYTE, PETRI_FX_KEEP_BYTE },
    {  8, 1,  20, -(32000/8), PETRI_FX_KEEP_FREQ, PETRI_FX_KEEP_BYTE, PETRI_FX_KEEP_BYTE },
};
static const PetriFxHeader fx_jump_header PROGMEM = {
    PETRI_WAVE_PULSE, 128, PETRI_HZ_TO_FREQ_DATA(340), 2
};

static const PetriFxSegment fx_hurt_segments[] PROGMEM = {
    { 3, 1,  -5, -(32000/10), 150,             PETRI_WAVE_PULSE, PETRI_FX_KEEP_BYTE },
    { 7, 1,  -5, -(32000/10), PETRI_FX_KEEP_FREQ, PETRI_FX_KEEP_BYTE, PETRI_FX_KEEP_BYTE },
};
static const PetriFxHeader fx_hurt_header PROGMEM = {
    PETRI_WAVE_NOISE, 64, PETRI_HZ_TO_FREQ_DATA(1000), 2
};

static const PetriFxSegment fx_game_over_segments[] PROGMEM = {
    /* Reset to 1500 Hz after every 16 frames, exactly like (phase & 15)==0. */
    { 16, 9, -150, -(32000/150), PETRI_HZ_TO_FREQ_DATA(1500), PETRI_FX_KEEP_BYTE, PETRI_FX_KEEP_BYTE },
    {  6, 1, -150, -(32000/150), PETRI_FX_KEEP_FREQ,          PETRI_FX_KEEP_BYTE, PETRI_FX_KEEP_BYTE },
};
static const PetriFxHeader fx_game_over_header PROGMEM = {
    PETRI_WAVE_NOISE, 64, PETRI_HZ_TO_FREQ_DATA(1500), 2
};

const struct PatchStruct patches[] PROGMEM = {
    /* 0..7: original tracker instruments; track data contains these patch IDs. */
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[0], 0, 0 },
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[1], 0, 0 },
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[2], 0, 0 },
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[3], 0, 0 },
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[4], 0, 0 },
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[5], 0, 0 },
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[6], 0, 0 },
    { PETRI_PATCH_INSTRUMENT, NULL, (const char *)&toorum_instruments[7], 0, 0 },

    /* 8..11: original Toorum effects. pcmData = effect header, cmdStream = segments. */
    { PETRI_PATCH_FX, (const char *)&fx_gold_header,      (const char *)fx_gold_segments,      0, 0 },
    { PETRI_PATCH_FX, (const char *)&fx_jump_header,      (const char *)fx_jump_segments,      0, 0 },
    { PETRI_PATCH_FX, (const char *)&fx_hurt_header,      (const char *)fx_hurt_segments,      0, 0 },
    { PETRI_PATCH_FX, (const char *)&fx_game_over_header, (const char *)fx_game_over_segments, 0, 0 },
};
