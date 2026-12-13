/* FaultOS on the 2.0 sequencer (OS03): a model's hops run as HAL jobs owned by one FaultOS task, next to a non-AI
   task, under the cooperative scheduler. Needs fv2_model.h (fv2c, flat head) and the fault_os + fault_os_seq HAL.

   Output words (stream IO +0x8), in this order:
     F5010000|epoch            after init (epoch 1 on every boot: reset starts a new state)
     hop records 0..1          F2000000|hop, K logits, class (same format as the bound fw2 firmware)
     F5020000|checks           ownership and single completion (bit set = check failed; 0 = all passed)
     F5030000|cause<<8|epoch   injected STALE error reported once, submits refused until EPOCH, old ticket refused
     hop records 2..HOPS-1     after the EPOCH the stream restarts at time 0
     F5040000|checks           drain: a cancelled owner's job is drained, nobody is woken, the HAL is reusable
     F5070000|checks           stale epoch: a result across a foreign EPOCH is dropped, not delivered; the next job
                               runs in the new epoch without recover
     F5050000|checks           cancel through the HAL: FC1 cancel accepted, completes (no abort possible from a task,
                               see fault_os_seq.h), marked cancelled, delivered once (low byte); cancel of an
                               INPUT refused, job completes, not cancelled (second byte)
     F5E0000x                  hardware abort observed on a direct register cancel of FC2 (1) or not (0)
     F5060000|checks           after the direct cancel the sequencer is idle, error-free and usable
     F5A00000|sum16            non-AI task result
     F5FF0000|failures         end; main returns 1 */
#include "fault_os.h"
#include "fault_os_seq.h"
#include "fv2_model.h"

#ifndef HOPS
#define HOPS 5
#endif
#define EPOCH_HOP 2
#define SIO_IN (*(volatile uint32_t *)(uintptr_t)0x20002000u)
#define SIO_OUT (*(volatile uint32_t *)(uintptr_t)0x20002008u)

static fv_os os;
static fv_os_seq_manager seq;
static uint32_t failures;
static fv_os_id ai_id;
static uint32_t intruder_checks = 0xFFu;   /* written by the intruder task */

typedef struct {
    uint32_t hop, t, s0, step, ticket, checks, phase, waiting;
} ai_state;

static void fail_if(uint32_t *checks, int bad, uint32_t bit)
{
    if (bad)
        *checks |= bit;
}

/* Command `step` of the current hop: INPUT, RUN each conv entry, RUN FC1, RUN FC2. Returns 0 after the last. */
static int hop_command(const ai_state *s, uint32_t *op, uint32_t *id, uint32_t *arg)
{
    uint32_t k = s->step;
    if (k == 0) {
        *op = FV_SEQ_OP_INPUT; *id = 0; *arg = FV2_HOP;
    } else if (k <= FV2_NCONV) {
        *op = FV_SEQ_OP_RUN; *id = k - 1; *arg = s->t / fv2_cums[k - 1];
    } else if (k == FV2_NCONV + 1) {
        *op = FV_SEQ_OP_RUN; *id = FV2_E_FC1; *arg = 0;
    } else if (k == FV2_NCONV + 2) {
        *op = FV_SEQ_OP_RUN; *id = FV2_E_FC2; *arg = 0;
    } else {
        return 0;
    }
    return 1;
}

static void emit_hop(uint32_t hop)
{
    volatile const int *logits = (volatile const int *)FV2_LBUF;
    uint32_t best = 0;
    SIO_OUT = 0xF2000000u | (hop & 0xFFFFFFu);
    for (uint32_t k = 0; k < FV2_K; k++) {
        SIO_OUT = (uint32_t)logits[k];
        if (logits[k] > logits[best])
            best = k;
    }
    SIO_OUT = best;
}

static fv_os_action ai_task(fv_os *o, fv_os_id self, unsigned char *workspace)
{
    ai_state *s = (ai_state *)workspace;
    if (s->waiting) {
        fv_os_seq_completion done;
        if (fv_os_seq_take(&seq, o, self, s->ticket, &done) != FV_OS_OK)
            return FV_OS_FAIL;
        s->waiting = 0;
        if (s->phase == 1) {                       /* the injected error */
            uint32_t old = s->ticket, ignored;
            uint32_t cause = (done.status >> 4) & 7u, before = seq.epoch;
            uint32_t bad = 0;
            fail_if(&bad, done.outcome != FV_OS_SEQ_FAILED || cause != 1u, 1);
            fail_if(&bad, fv_os_seq_take(&seq, o, self, old, &done) != FV_OS_INVALID, 2);
            fail_if(&bad, fv_os_seq_submit(&seq, o, self, FV_SEQ_OP_INPUT, 0, FV2_HOP, &ignored) != FV_OS_INVALID, 4);
            fail_if(&bad, fv_os_seq_recover(&seq) != FV_OS_OK || seq.epoch != before + 1, 8);
            fail_if(&bad, fv_os_seq_cancel(&seq, o, self, old) != FV_OS_INVALID, 16);
            failures += bad != 0;
            SIO_OUT = 0xF5030000u | cause << 8 | (bad ? 0xFFu : seq.epoch & 0xFFu);
            s->t = 0; s->s0 = 0; s->phase = 2;
            return FV_OS_YIELD;
        }
        if (done.outcome != FV_OS_SEQ_DONE || done.cancelled)
            return FV_OS_FAIL;
        if (s->hop == 0 && s->step == 0) {         /* first completion: exactly once, INPUT runs no engine job */
            fail_if(&s->checks, fv_os_seq_take(&seq, o, self, s->ticket, &done) != FV_OS_INVALID, 1);
            fail_if(&s->checks, done.jobs_delta != 0, 2);
        }
        if (s->step > FV2_NCONV)                    /* FC1 and FC2 are one engine job each */
            fail_if(&s->checks, done.jobs_delta != 1, 4);
        s->step++;
    }
    if (s->step == 0 && s->hop == EPOCH_HOP && s->phase == 0) {
        /* Ownership was checked by the intruder during hop 0; report it before the error test. */
        uint32_t checks = s->checks | (intruder_checks << 8);
        failures += checks != 0;
        SIO_OUT = 0xF5020000u | (checks & 0xFFFFu);
        /* STALE: ask conv entry 0 for frames whose input has not arrived. */
        if (fv_os_seq_submit(&seq, o, self, FV_SEQ_OP_RUN, 0, s->t / fv2_cums[0] + 64u, &s->ticket) != FV_OS_OK)
            return FV_OS_FAIL;
        s->phase = 1; s->waiting = 1;
        return FV_OS_WAIT;
    }
    if (s->step == 0) {                            /* the CPU copies this hop's samples into ring 0 */
        volatile uint32_t *ring0 = (volatile uint32_t *)FV2_RING0_BASE;
        for (uint32_t i = 0; i < FV2_HOP / 4; i++) {
            ring0[s->s0 >> 2] = SIO_IN;
            s->s0 += 4;
            if (s->s0 >= FV2_RING0_C)
                s->s0 -= FV2_RING0_C;
        }
        s->t += FV2_HOP;
    }
    uint32_t op, id, arg;
    if (!hop_command(s, &op, &id, &arg)) {
        emit_hop(s->hop);
        s->hop++; s->step = 0;
        return s->hop == HOPS ? FV_OS_FINISH : FV_OS_YIELD;
    }
    if (fv_os_seq_submit(&seq, o, self, op, id, arg, &s->ticket) != FV_OS_OK)
        return FV_OS_FAIL;
    if (s->hop == 0 && s->step == 1) {             /* the owner's previous ticket, while its newer job is out */
        fv_os_seq_completion old;
        fail_if(&s->checks, fv_os_seq_take(&seq, o, self, s->ticket - 1, &old) != FV_OS_INVALID, 8);
        fail_if(&s->checks, fv_os_seq_cancel(&seq, o, self, s->ticket - 1) != FV_OS_INVALID, 16);
    }
    s->waiting = 1;
    return FV_OS_WAIT;
}

/* Runs while the AI task owns the sequencer in hop 0: it must not be able to submit, cancel or take. */
static fv_os_action intruder_task(fv_os *o, fv_os_id self, unsigned char *workspace)
{
    (void)workspace;
    if (seq.state == FV_OS_SEQ_FREE)
        return FV_OS_YIELD;                        /* wait until the AI task has a job outstanding */
    uint32_t checks = 0, ticket;
    fv_os_seq_completion done;
    fail_if(&checks, fv_os_seq_submit(&seq, o, self, FV_SEQ_OP_INPUT, 0, FV2_HOP, &ticket) != FV_OS_BUSY, 1);
    fail_if(&checks, fv_os_seq_cancel(&seq, o, self, seq.generation) != FV_OS_INVALID, 2);
    fail_if(&checks, fv_os_seq_take(&seq, o, self, seq.generation, &done) != FV_OS_INVALID, 4);
    fail_if(&checks, fv_os_seq_take(&seq, o, ai_id, seq.generation + 1, &done) != FV_OS_INVALID, 8);
    intruder_checks = checks;
    return FV_OS_FINISH;
}

static fv_os_action counter_task(fv_os *o, fv_os_id self, unsigned char *workspace)
{
    (void)o; (void)self;
    uint32_t *w = (uint32_t *)workspace;           /* w[0] = i, w[1] = sum */
    for (uint32_t n = 0; n < 16 && w[0] < 1024; n++, w[0]++)
        w[1] = w[1] * 31u + (w[0] ^ 0x5Au);
    return w[0] == 1024 ? FV_OS_FINISH : FV_OS_YIELD;
}

static uint32_t counter_sum;
static fv_os_action counter_report(fv_os *o, fv_os_id self, unsigned char *workspace)
{
    fv_os_action a = counter_task(o, self, workspace);
    if (a == FV_OS_FINISH)
        counter_sum = ((uint32_t *)workspace)[1];
    return a;
}

/* One HAL job; w[0] ticket, w[1] submitted, w[2] mode, w[3] failed checks.
   mode 0: FC2 (DENSE_BUF: head buffer -> logit buffer, touches no ring), must complete (one engine job).
   mode 1: FC1 (DENSE_RING over the last frames, the longest dense job) cancelled through the HAL right after
           submit: the cancel is accepted, but the CPU's data accesses wait while the sequencer is busy, so it
           arrives after FC1 finished: completed (one engine job), marked cancelled, delivered exactly once.
   mode 2: INPUT 0,0 (no hardware abort exists for it): the cancel is refused, the job completes, not cancelled. */
static fv_os_action spare_job(fv_os *o, fv_os_id self, unsigned char *workspace)
{
    uint32_t *w = (uint32_t *)workspace;
    if (!w[1]) {
        uint32_t op = w[2] == 2 ? FV_SEQ_OP_INPUT : FV_SEQ_OP_RUN;
        uint32_t id = w[2] == 1 ? FV2_E_FC1 : w[2] == 2 ? 0 : FV2_E_FC2;
        if (fv_os_seq_submit(&seq, o, self, op, id, 0, &w[0]) != FV_OS_OK)
            return FV_OS_FAIL;
        w[1] = 1;
        fv_os_status c = w[2] ? fv_os_seq_cancel(&seq, o, self, w[0]) : FV_OS_OK;
        fail_if(&w[3], c != (w[2] == 2 ? FV_OS_INVALID : FV_OS_OK), 32);
        return FV_OS_WAIT;
    }
    fv_os_seq_completion done;
    uint32_t checks = w[3];
    fail_if(&checks, fv_os_seq_take(&seq, o, self, w[0], &done) != FV_OS_OK, 1);
    fail_if(&checks, done.cancelled != (w[2] == 1), 2);
    fail_if(&checks, done.outcome != FV_OS_SEQ_DONE, 4);
    fail_if(&checks, done.jobs_delta != (w[2] == 2 ? 0u : 1u), 8);
    fail_if(&checks, fv_os_seq_take(&seq, o, self, w[0], &done) != FV_OS_INVALID, 16);
    w[3] = checks;
    return FV_OS_FINISH;
}

static void run_until_idle(uint32_t limit)
{
    for (uint32_t i = 0; i < limit; i++) {
        fv_os_status d = fv_os_dispatch(&os, 0);
        fv_os_status v = fv_os_seq_service(&seq, &os);
        if (d == FV_OS_EMPTY && v == FV_OS_EMPTY)
            return;
    }
    failures++;
}

int main(void)
{
    /* A truncated final layer, missing bank, AW alias and straddling ring must all fail before EPOCH. */
    static const uint16_t addr[] = {0, 1, 2};
    unsigned int data[] = {5120, 2, 4};
    if (fv_os_seq_init(&seq, fv2_cfg_addr, fv2_cfg_data, FV2_NCFG - 1) != FV_OS_INVALID ||
        fv_os_seq_init(&seq, addr, data, 3) != FV_OS_INVALID)
        return 2;
    data[0] = 0x2000;
    if (fv_os_seq_init(&seq, addr, data, 3) != FV_OS_INVALID)
        return 2;
    data[0] = 5119;
    if (fv_os_seq_init(&seq, addr, data, 3) != FV_OS_INVALID)
        return 2;
    if (fv_os_init(&os, FV_OS_ROUND_ROBIN) != FV_OS_OK
            || fv_os_seq_init(&seq, fv2_cfg_addr, fv2_cfg_data, FV2_NCFG) != FV_OS_OK)
        return 2;
    SIO_OUT = 0xF5010000u | (seq.epoch & 0xFFFFu);

    static ai_state start;                        /* zeroed by crt0 (.bss): no memset in a freestanding build */
    fv_os_id intruder, counter, spare;
    uint32_t zero[4] = {0, 0, 0, 0};
    if (fv_os_start(&os, ai_task, 1, 100000, &start, sizeof start, &ai_id) != FV_OS_OK
            || fv_os_start(&os, intruder_task, 1, 100000, 0, 0, &intruder) != FV_OS_OK
            || fv_os_start(&os, counter_report, 1, 100000, zero, sizeof zero, &counter) != FV_OS_OK)
        return 2;
    run_until_idle(200000);
    fv_os_state state;
    if (fv_os_get_state(&os, ai_id, &state) != FV_OS_OK || state != FV_OS_DONE
            || fv_os_get_state(&os, counter, &state) != FV_OS_OK || state != FV_OS_DONE)
        failures++;
    fv_os_release(&os, ai_id); fv_os_release(&os, intruder); fv_os_release(&os, counter);

    /* Drain: the owner is cancelled while its job is outstanding. */
    uint32_t checks = 0;
    if (fv_os_start(&os, spare_job, 1, 100, zero, sizeof zero, &spare) != FV_OS_OK
            || fv_os_dispatch(&os, 0) != FV_OS_OK)
        return 2;
    fail_if(&checks, fv_os_cancel(&os, spare) != FV_OS_OK, 1);
    fv_os_status serviced;
    do
        serviced = fv_os_seq_service(&seq, &os);
    while (serviced == FV_OS_BUSY);
    fail_if(&checks, serviced != FV_OS_OK || seq.state != FV_OS_SEQ_FREE, 2);
    fail_if(&checks, fv_os_get_state(&os, spare, &state) != FV_OS_OK || state != FV_OS_CANCELLED, 4);
    fail_if(&checks, fv_os_seq_service(&seq, &os) != FV_OS_EMPTY, 8);
    fv_os_release(&os, spare);
    if (fv_os_start(&os, spare_job, 1, 100, zero, sizeof zero, &spare) != FV_OS_OK)
        return 2;
    run_until_idle(1000);
    fail_if(&checks, fv_os_get_state(&os, spare, &state) != FV_OS_OK || state != FV_OS_DONE, 16);
    failures += checks != 0;
    SIO_OUT = 0xF5040000u | checks;
    fv_os_release(&os, spare);

    /* Stale epoch: an EPOCH underneath an outstanding job (as after a reset of the sequencer state). The result
       must be dropped: the owner is not woken and nothing is delivered. Without any recover call, the next job
       runs in the new epoch and is delivered normally. */
    checks = 0;
    if (fv_os_start(&os, spare_job, 1, 100, zero, sizeof zero, &spare) != FV_OS_OK
            || fv_os_dispatch(&os, 0) != FV_OS_OK)
        return 2;
    while (FV_SEQ_STAT(0) & FV_SEQ_BUSY)
        ;
    FV_SEQ_CMD = (uint32_t)FV_SEQ_OP_EPOCH << 20;
    while (FV_SEQ_STAT(0) & FV_SEQ_BUSY)
        ;
    fail_if(&checks, fv_os_seq_service(&seq, &os) != FV_OS_OK || seq.state != FV_OS_SEQ_FREE, 1);
    fail_if(&checks, fv_os_get_state(&os, spare, &state) != FV_OS_OK || state != FV_OS_WAITING, 2);
    {
        fv_os_seq_completion stale;
        fail_if(&checks, fv_os_seq_take(&seq, &os, spare, ((uint32_t *)os.workspace[spare.slot].bytes)[0], &stale)
                    != FV_OS_INVALID, 4);
    }
    fail_if(&checks, fv_os_cancel(&os, spare) != FV_OS_OK || fv_os_release(&os, spare) != FV_OS_OK, 8);
    if (fv_os_start(&os, spare_job, 1, 100, zero, sizeof zero, &spare) != FV_OS_OK)
        return 2;
    run_until_idle(1000);
    fail_if(&checks, fv_os_get_state(&os, spare, &state) != FV_OS_OK || state != FV_OS_DONE
                || ((uint32_t *)os.workspace[spare.slot].bytes)[3] != 0, 16);
    fail_if(&checks, seq.epoch != (FV_SEQ_STAT(0) >> 16), 32);
    fv_os_release(&os, spare);
    failures += checks != 0;
    SIO_OUT = 0xF5070000u | checks;

    /* Cancel through the HAL: accepted for a dense job, refused for an INPUT. */
    {
        uint32_t c = 0;
        for (uint32_t mode = 1; mode <= 2; mode++) {
            uint32_t init[4] = {0, 0, mode, 0};
            if (fv_os_start(&os, spare_job, 1, 100, init, sizeof init, &spare) != FV_OS_OK)
                return 2;
            run_until_idle(1000);
            fv_os_get_state(&os, spare, &state);
            c |= (state == FV_OS_DONE ? ((uint32_t *)os.workspace[spare.slot].bytes)[3] : 0x80u) << (8 * (mode - 1));
            fv_os_release(&os, spare);
        }
        failures += c != 0;
        SIO_OUT = 0xF5050000u | c;
    }

    /* Direct register cancel right after a DENSE command: the hardware abort path. */
    {
        uint32_t jobs = FV_SEQ_STAT(1);
        FV_SEQ_CMD = (uint32_t)FV_SEQ_OP_RUN << 20 | (uint32_t)FV2_E_FC2 << 16;
        FV_SEQ_CANCEL = 1;
        uint32_t st;
        do
            st = FV_SEQ_STAT(0);
        while (st & FV_SEQ_BUSY);
        uint32_t aborted = (FV_SEQ_STAT(3) & 0x10u) && FV_SEQ_STAT(1) == jobs;
        SIO_OUT = 0xF5E00000u | aborted;
        uint32_t c = 0;
        fail_if(&c, (st & FV_SEQ_ERROR) != 0, 1);
        fail_if(&c, !aborted && FV_SEQ_STAT(1) != jobs + 1, 2);
        if (fv_os_start(&os, spare_job, 1, 100, zero, sizeof zero, &spare) != FV_OS_OK)
            return 2;
        run_until_idle(1000);
        fail_if(&c, fv_os_get_state(&os, spare, &state) != FV_OS_OK || state != FV_OS_DONE
                    || ((uint32_t *)os.workspace[spare.slot].bytes)[3] != 0, 4);
        failures += c != 0;
        SIO_OUT = 0xF5060000u | c;
    }
    SIO_OUT = 0xF5A00000u | (counter_sum & 0xFFFFu);
    SIO_OUT = 0xF5FF0000u | (failures & 0xFFFFu);
    return 1;
}
