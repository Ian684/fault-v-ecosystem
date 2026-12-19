#ifndef FAULT_OS_SEQ_CTX_H
#define FAULT_OS_SEQ_CTX_H

/* Several models on one 2.0 sequencer (INT04, ADR 0043): per-model context save/restore on top of the FaultOS
   sequencer HAL (fault_os_seq.h). Needs the H2T-4 context registers (h2t_arch v0.5.0 section 6.2), present on
   fv2-pynq-h2t-k4_62; on H2 (fv2-pynq-k4_75) the restore stores are acknowledged no-ops, so this layer must not
   be used there.

   Each model keeps its configuration list (fv2c layout, its blobs and rings placed disjoint from every other
   model's) and a saved image: hi, slot_hi, rd_lo of every ring, the EPOCH ring mask and the CERT maxima.
   A switch happens only when the HAL is free, error-free and the sequencer idle (a completed job), as section 6.2
   requires: save the loaded model's image, install the next model's configuration, then restore its image.
   Hardware does not check Invariant I after restore; this layer restores exactly what it saved under the same
   configuration and never moves frames (they stay resident, disjoint).

   Recovery: fv_os_seq_recover() under a bound model issues EPOCH with that model's ring mask, so it restarts only
   that model's rings; the other models' frames are not configured and not touched. */

#include "fault_os_seq.h"

enum { FV_SEQ_NR = 5, FV_SEQ_XS_WORDS = 16 };

typedef struct {
    const uint16_t *addresses;
    const unsigned int *values;
    uint32_t count;
    uint32_t mask;                           /* EPOCH mask: the model's rings */
    uint32_t hi[FV_SEQ_NR], slot_hi[FV_SEQ_NR], rd_lo[FV_SEQ_NR], epoch_mask, maxima[FV_SEQ_XS_WORDS];
    uint8_t kinds[16];
    uint8_t saved;
} fv_os_seq_ctx;

typedef struct {
    fv_os_seq_manager *seq;
    fv_os_seq_ctx *loaded;
    uint32_t switches;
} fv_os_seq_mux;

/* Start every model at its own epoch: for each, install its configuration and mask, EPOCH, save its image.
   Call after fv_os_seq_init() on the same manager; ends with contexts[count-1] loaded. */
fv_os_status fv_os_seq_mux_init(fv_os_seq_mux *mux, fv_os_seq_manager *seq, fv_os_seq_ctx *const *contexts,
                                uint32_t count);
/* Make `ctx` the loaded model (no-op if it already is). FV_OS_BUSY while a job is outstanding or the sequencer
   is busy, FV_OS_INVALID after an unrecovered error. */
fv_os_status fv_os_seq_bind(fv_os_seq_mux *mux, fv_os_seq_ctx *ctx);
/* Bind, then fv_os_seq_submit(). */
fv_os_status fv_os_seq_submit_ctx(fv_os_seq_mux *mux, fv_os_seq_ctx *ctx, const fv_os *os, fv_os_id owner,
                                  uint32_t op, uint32_t id, uint32_t argument, uint32_t *ticket);

#endif
