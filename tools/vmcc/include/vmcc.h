/* vmcc.h - intrinsics and runtime functions for the coprocessor VM.
 *
 * Under vmcc (__VMCC__ defined) the intrinsics are built in. Under a host
 * compiler this header supplies equivalent C, so the same game code can be
 * built and tested natively.
 */
#ifndef VMCC_H
#define VMCC_H

#ifdef __VMCC__

/* __yield()       stop this VM step; the next VM_STEP resumes after it
 * __halt()        stop the program
 * __mulq(a, b)    Q16.16 multiply: (a * b) >> 16 with a 64-bit product
 * __divq(a, b)    Q16.16 divide:   (a << 16) / b; b == 0 faults the VM
 * __fb_draw(p, n) run n bytes of COPROC_FB_OP_* records at p (SYS FB_DRAW);
 *                 returns 0 or a COPROC_ERR_* code
 */
void *memcpy(void *dst, const void *src, unsigned n);
void *memset(void *dst, int c, unsigned n);
int memcmp(const void *a, const void *b, unsigned n);
unsigned strlen(const char *s);
int strcmp(const char *a, const char *b);

#else /* host build */

#include <stdint.h>
#include <string.h>

static inline void __vmcc_host_yield(void) {}
static inline int __mulq(int a, int b) { return (int)(((int64_t)a * b) >> 16); }
static inline int __divq(int a, int b) { return (int)(((int64_t)a * 65536) / b); }
#define __yield() __vmcc_host_yield()
#define __halt() ((void)0)
/* The host program supplies this, for example by sending COPROC_CMD_FB_DRAW
 * to a coproc_ctx_t built from src/uzenet_coproc.c. */
int __vmcc_host_fb_draw(const void *p, unsigned n);
#define __fb_draw(p, n) __vmcc_host_fb_draw((p), (unsigned)(n))

#endif

typedef int fixed;   /* Q16.16 */
#define FIX(x)      ((fixed)((x) * 65536))
#define FIX_INT(f)  ((f) >> 16)
#define FIX_ONE     65536

#endif
