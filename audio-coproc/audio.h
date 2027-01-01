#ifndef TOORUM_COPROC_AUDIO_H
#define TOORUM_COPROC_AUDIO_H
#include <stdint.h>
#define TQ_BRR_BLOCKS 26
#define TQ_BRR_BYTES (TQ_BRR_BLOCKS * 9)
extern volatile uint8_t tq_mix_mode, tq_rate_2x, tq_mid_sample;
extern volatile uint8_t tq_mailbox[14];
extern volatile uint8_t tq_mailbox_dirty;
extern volatile uint8_t tq_coproc_ready;
/* Call once after opening the single UZE file, before rendering the intro. */
void PetriCoprocInit(void);
uint8_t PetriCoprocVsync(void);
void PetriCoprocFrame(void);
void PetriCoprocFallback(void);
uint8_t PetriSetEnhanced(uint8_t enhanced);
uint8_t PetriCoprocActivate(void);
void PetriCoprocDeactivate(void);
void PetriCoprocSong(uint8_t command);
void PetriCoprocFx(uint8_t patch, uint8_t volume, uint8_t retrigger);
void PetriCoprocNote(uint8_t voice, uint8_t patch, uint8_t note, uint8_t volume);
#endif
