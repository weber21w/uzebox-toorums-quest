/* Runs the existing Petri player on the UzeNet VM; generated prelude supplies
 * its unchanged source and the game's own patch/song data. No new score. */
unsigned char tq_mailbox[14];
unsigned char tq_waves[128];
static unsigned char cached_wave[4] = {255,255,255,255};
static unsigned char cached_width[4];
static unsigned char last_song, last_fx, last_note, initialized;
static unsigned int apu_ops[16];

void main(void) { __halt(); }

void vm_apu_tick(void)
{
    unsigned int *p = apu_ops;
    unsigned int i;
    if (!initialized) {
        InitMusicPlayer(patches);
        initialized = 1;
    }
    if (tq_mailbox[0] != last_song) {
        last_song = tq_mailbox[0];
        if (tq_mailbox[1] == 1) StartSong(song1);
        else if (tq_mailbox[1] == 2) ResumeSong();
        else if (tq_mailbox[1] == 3) {
            StartSong(song1);
            StopSong();
            last_fx = tq_mailbox[2];
            last_note = tq_mailbox[9];
        }
        else StopSong();
    }
    if (tq_mailbox[2] != last_fx) {
        last_fx = tq_mailbox[2];
        TriggerFx(tq_mailbox[3], tq_mailbox[4], tq_mailbox[5]);
    }
    SetMasterVolume(tq_mailbox[6]);
    if (tq_mailbox[9] != last_note) {
        last_note = tq_mailbox[9];
        TriggerNote(tq_mailbox[10], tq_mailbox[11], tq_mailbox[12], tq_mailbox[13]);
    }
    SetSongSpeed((signed char)tq_mailbox[7]);
    sound_enabled = tq_mailbox[8];
    if (sound_enabled) ProcessMusic();
    else petri_refresh_mix_volumes();
    for (i = 0; i < 4; ++i) {
        PetriOscillator *o = (PetriOscillator *)&petri_osc[i];
        unsigned int src = o->waveform == 3 ? 3 : 4;
        if (!petri_mix_volume[i]) {
            *p++ = 2u | (i << 8) | 0x00020000u; /* GATE_OFF */
            continue;
        }
        /* Short Gaussian-interpolated tables leave enough ESP8266 time for
         * BRR encoding and UART transfer in every video frame. Preserve the
         * native BRMI pulse comparison, including its phase-width behavior. */
        if (src == 4 && (cached_wave[i] != o->waveform ||
                        (o->waveform == 1 && cached_width[i] != o->pulseWidth))) {
            unsigned int j;
            unsigned char *w = tq_waves + i * 32;
            for (j = 0; j < 32; ++j) {
                if (o->waveform == 1)
                    w[j] = ((j * 8 - o->pulseWidth) & 128) ? 0 : 255;
                else w[j] = 8 + 16 * (j < 16 ? j : 31-j);
            }
            cached_wave[i] = o->waveform;
            cached_width[i] = o->pulseWidth;
        }
        /* TRIGGER with gate-on only: retain phase and the VM's own envelope.
         * 16-bit DDS at 15734 Hz -> 32-bit DDS at 31468 Hz. */
        *p++ = 1u | (i << 8) | (src << 16);
        *p++ = i | 0x00000200u | ((unsigned int)petri_mix_volume[i] << 16);
        *p++ = (unsigned int)o->frequency << 15;
        *p++ = 0x00000f01u;
    }
    __apu_write(apu_ops, (unsigned int)p - (unsigned int)apu_ops);
    __halt();
}
