#ifndef TOORUM_INPUT_H
#define TOORUM_INPUT_H

#include <stdint.h>
#include <stdbool.h>

/* Poll both controller ports with the hardware-verified UzeVBP timing.
 * Kernel CONTROLLERS_VSYNC_READ must be disabled so this is the only reader. */
void TQInput_Poll(void);

/* Normal pads are returned unchanged. A detected SNES mouse is translated to
 * Toorum gameplay controls: X -> LEFT/RIGHT, either single button -> jump,
 * both buttons -> START. Y is not translated into gameplay input. */
uint16_t TQInput_Read(uint8_t port);

bool TQInput_IsMouse(uint8_t port);
bool TQInput_MouseLeft(uint8_t port);
bool TQInput_MouseRight(uint8_t port);
bool TQInput_MouseBoth(uint8_t port);
int8_t TQInput_MouseDX(uint8_t port);
int8_t TQInput_MouseDY(uint8_t port);

#endif
