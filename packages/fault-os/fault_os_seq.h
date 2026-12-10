#ifndef FAULT_OS_SEQ_H
#define FAULT_OS_SEQ_H

/* FaultOS job HAL for the 2.0 state sequencer (fv2-abi-v1 section 3, sequencer MMIO at 0x2000_1000).

   One sequencer, one owner at a time: a task submits one command (INPUT, RUN or RELEASE) and gets a ticket; the
   scheduler's service call observes completion and wakes the owner, which takes the result exactly once.
   - Ownership: only the submitting task, with its current ticket, may cancel or take; anyone else is refused.
   - Errors: the sequencer's error is sticky until EPOCH. The HAL reports it once (FV_OS_SEQ_FAILED with the status
     word) and refuses further submits until fv_os_seq_recover() issues EPOCH.
   - Epoch / stale results: EPOCH (recover, or a reset) starts a new epoch. A completion observed in another epoch
     than its submit is dropped, never delivered, and every ticket issued before is refused afterwards.
   - Cancel: marks the job as cancelled and asks the hardware to abort it. The sequencer aborts only DENSE/CERT
     jobs (a CONV job always finishes, its ring slot would be half written), so a cancelled job either completes or
     is aborted (FV_OS_SEQ_ABORTED, no job counted). Either way it is drained before the sequencer is reused.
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
    FV_OS_SEQ_DONE, FV_OS_SEQ_FAILED, FV_OS_SEQ_ABORTED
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
    uint32_t epoch;
    uint32_t jobs_before;
    uint8_t faulted;
    uint8_t abort_requested;
    fv_os_seq_completion completion;
} fv_os_seq_manager;

/* Write the configuration list (fv2c fv2_model.h layout: 16-bit word addresses, 32-bit values) and start a new
   epoch. The sequencer must be idle. */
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
