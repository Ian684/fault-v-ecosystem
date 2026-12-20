#ifndef FAULT_OS_SEQ_H
#define FAULT_OS_SEQ_H

/* FaultOS job HAL for the 2.0 state sequencer (fv2-abi-v1 section 3, sequencer MMIO at 0x2000_1000).

   One sequencer, one owner at a time: a task submits one command (INPUT, RUN or RELEASE) and gets a ticket; the
   scheduler's service call observes completion and wakes the owner, which takes the result exactly once.
   - Ownership: only the submitting task, with its current ticket, may cancel or take; anyone else is refused.
   - Errors: the sequencer's error is sticky until EPOCH. The HAL reports it once (FV_OS_SEQ_FAILED with the status
     word) and refuses further submits until fv_os_seq_recover() issues EPOCH.
   - Epoch / stale results: every job records the epoch it was submitted in. A completion observed in another epoch
     (an EPOCH or reset underneath it) is dropped, never delivered, and its ticket is refused afterwards. An EPOCH
     issued outside the HAL does not stall it: the next submit runs in, and is judged against, the new epoch.
   - Cancel: only a RUN of a dense entry (DENSE_RING, DENSE_BUF, CERT) can be cancelled, because the sequencer aborts
     only those (a CONV job always finishes, its ring slot would be half written; INPUT/RELEASE take effect at
     once); cancel of anything else is refused. A cancelled job is marked cancelled and drained before the
     sequencer is reused; its completion is still delivered once, with cancelled = 1.
     On fv2-pynq-k4_75 the CPU's DMEM/scratchpad accesses wait while the sequencer is busy (fv2-abi-v1), and a
     task's code always touches DMEM (stack, this manager), so a cancel from a task reaches the hardware only after
     the job has finished: it never aborts the engine on this target. The hardware abort path is reachable only
     by a cancel store issued right after the command store with no data access in between (the 2.0 test does
     this directly and checks it); the HAL does not report an abort outcome, and the status 0x03 cancelled bit,
     which stays set after an abort until a CERT job starts, is not used.
   - Drain: if the owner is cancelled or ends, the job is drained and freed without waking anyone.
   - Completion: jobs_delta is the sequencer's job counter difference over the command (CONV may run several). */

#include "fault_os.h"

#define FV_SEQ_CFG(a) (*(volatile uint32_t *)(uintptr_t)(0x20001000u + 4u * (a)))
#define FV_SEQ_CMD (*(volatile uint32_t *)(uintptr_t)0x20001400u)
#define FV_SEQ_CANCEL (*(volatile uint32_t *)(uintptr_t)0x20001404u)
#define FV_SEQ_STAT(a) (*(volatile uint32_t *)(uintptr_t)(0x20001800u + 4u * (a)))

enum { FV_SEQ_OP_EPOCH = 0, FV_SEQ_OP_INPUT = 1, FV_SEQ_OP_RUN = 2, FV_SEQ_OP_RELEASE = 3 };
enum { FV_SEQ_INITED = 1u, FV_SEQ_BUSY = 2u, FV_SEQ_ERROR = 4u };

typedef enum {
    FV_OS_SEQ_FREE, FV_OS_SEQ_ACTIVE, FV_OS_SEQ_DRAINING, FV_OS_SEQ_RESULT
} fv_os_seq_state;

typedef enum {
    FV_OS_SEQ_DONE, FV_OS_SEQ_FAILED
} fv_os_seq_outcome;

typedef struct {
    fv_os_seq_outcome outcome;
    uint32_t status;      /* status word 0x00 at completion (cause in [6:4], epoch in [31:16]) */
    uint32_t jobs_delta;  /* engine jobs the command ran */
    uint8_t cancelled;    /* the owner cancelled it */
} fv_os_seq_completion;

typedef struct {
    fv_os_seq_state state;
    fv_os_id owner;
    uint32_t generation;
    uint32_t epoch;       /* hardware epoch at init/recover/last submit */
    uint32_t job_epoch;   /* epoch of the outstanding job */
    uint32_t jobs_before;
    uint8_t job_cancellable;
    uint8_t kinds[16];    /* entry kind from the configuration (0 CONV, 1 DENSE_RING, 2 DENSE_BUF, 3 CERT, 0xFF none) */
    uint8_t faulted;
    fv_os_seq_completion completion;
} fv_os_seq_manager;

/* Shared preflight for single-model and multiplexed installs. No MMIO. */
int fv_os_seq_valid_config(const uint16_t *addresses, const unsigned int *values, uint32_t count);

/* Write the configuration list (fv2c fv2_model.h layout: 16-bit word addresses, 32-bit values) and start a new
   epoch. Supply stable, complete records (three ring words, eight layer words) and compile the HAL with
   FV_OS_SEQ_FW_BYTES matching fv2c --fw-bytes and link.ld (default 2048). Hold exclusive ownership of the
   idle sequencer throughout init. BUSY is sampled once, busy config stores fail on H2T (ignored on H2),
   and f0 sets valid immediately. Never issue RUN during loading or reuse stale entries omitted from the list.
   Check board PARAMS.SEQ_CERT for CERT support. Without it, 0x408/0x40C stores fail on H2T. */
fv_os_status fv_os_seq_init(fv_os_seq_manager *manager, const uint16_t *addresses, const unsigned int *values,
                            uint32_t count);
fv_os_status fv_os_seq_submit(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t op,
                              uint32_t id, uint32_t argument, uint32_t *ticket);
fv_os_status fv_os_seq_cancel(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket);
fv_os_status fv_os_seq_service(fv_os_seq_manager *manager, fv_os *os);
fv_os_status fv_os_seq_take(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket,
                            fv_os_seq_completion *completion);
/* EPOCH: clears a sticky error and restarts every ring; only while no job is outstanding. */
fv_os_status fv_os_seq_recover(fv_os_seq_manager *manager);

#endif
