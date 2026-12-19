/* INT04 on 2.0 (ADR 0043): two AI models and one non-AI task under FaultOS on one sequencer, fv2-pynq-h2t-k4_62.

   Model A and model B are compiled by the bound fv2c into disjoint memory (packages/fault-cc/colink_v2.py) and
   included as model_a.h / model_b.h (fv2c headers with the prefixes FVA_ / FVB_). Each AI task runs its model's
   hops as sequencer jobs through the HAL; every submit binds the task's model context (fault_os_seq_ctx.h), so the
   sequencer switches models between jobs whenever the other task got the HAL first. A third task computes a
   checksum. Input samples are taken from the stream IO in a fixed turn order (turn_owner()), so the input stream
   is the same whatever the job interleaving.
   Model B injects a STALE error at hop B_EPOCH_AT and recovers with an EPOCH of its own rings; its stream
   restarts there. Model A must not notice.

   Build flags: -DSOLO runs model A to completion, then model B (the non-AI task runs throughout).

   Output words (stream IO +0x8):
     F5010000|n                    contexts initialised (n = 2)
     F2000000|m<<20|hop, K logits, class    one hop record of model m (0 = A, 1 = B), each model's in hop order
     F5030000|cause<<8|checks      model B's injected error: cause 1 (STALE), checks 0 = reported once, other model
                                   could not switch in while it was unrecovered, recover ran with B's mask only
     F5C00000|switches             context switches done (information)
     F5A00000|sum16                non-AI task result
     F5FF0000|failures             end; main returns failures != 0 */
#include "fault_os.h"
#include "fault_os_seq.h"
#include "fault_os_seq_ctx.h"
#include "model_a.h"
#include "model_b.h"

#define SIO_IN (*(volatile uint32_t *)(uintptr_t)0x20002000u)
#define SIO_OUT (*(volatile uint32_t *)(uintptr_t)0x20002008u)
#ifndef A_HOPS
#define A_HOPS 6
#endif
#ifndef B_HOPS
#define B_HOPS 12
#endif
#ifndef B_EPOCH_AT
#define B_EPOCH_AT 5
#endif
#define B_PER_A 2
#define COUNTER_N 4096u

typedef struct {
    const unsigned *cums;
    uint32_t nconv, hop, S, T, C, H, K, gap, ringl, ring0_base, ring0_c, ringl_base, ringl_c, hbuf, lbuf;
    int32_t e_fc1, e_fc2;
    uint32_t adv, w1, b1;
    int32_t m1, s1;
    uint32_t hops, tag, epoch_at;
} model_t;

#if FVA_GAP
#define A_HEAD FVA_W1, FVA_B1, FVA_M1, FVA_S1
#else
#define A_HEAD 0, 0, 0, 0
#endif
#if FVB_GAP
#define B_HEAD FVB_W1, FVB_B1, FVB_M1, FVB_S1
#else
#define B_HEAD 0, 0, 0, 0
#endif

static const model_t models[2] = {
    {fva_cums, FVA_NCONV, FVA_HOP, FVA_S, FVA_T, FVA_C, FVA_H, FVA_K, FVA_GAP, FVA_RINGL, FVA_RING0_BASE,
     FVA_RING0_C, FVA_RINGL_BASE, FVA_RINGL_C, FVA_HBUF, FVA_LBUF, FVA_E_FC1, FVA_E_FC2, FVA_ADV, A_HEAD, A_HOPS, 0,
     0xFFFFFFFFu},
    {fvb_cums, FVB_NCONV, FVB_HOP, FVB_S, FVB_T, FVB_C, FVB_H, FVB_K, FVB_GAP, FVB_RINGL, FVB_RING0_BASE,
     FVB_RING0_C, FVB_RINGL_BASE, FVB_RINGL_C, FVB_HBUF, FVB_LBUF, FVB_E_FC1, FVB_E_FC2, FVB_ADV, B_HEAD, B_HOPS, 1,
     B_EPOCH_AT},
};

static fv_os os;
static fv_os_seq_manager seq;
static fv_os_seq_mux mux;
static fv_os_seq_ctx ctx[2];
static uint32_t failures, turn, error_report = 0xFFFFFFFFu;

typedef struct {
    uint32_t m, hop, t, s0, step, ticket, waiting, phase;
} ai_state;

/* Which model copies the next hop of input: A, then B_PER_A hops of B, repeated (SOLO: all A, then all B). */
static uint32_t turn_owner(uint32_t k)
{
#ifdef SOLO
    return k < A_HOPS ? 0u : 1u;
#else
    uint32_t round = k / (1u + B_PER_A), pos = k % (1u + B_PER_A);
    if (round >= A_HOPS)
        return 1u;
    return pos == 0 ? 0u : 1u;
#endif
}

static void fail_if(uint32_t *checks, int bad, uint32_t bit)
{
    if (bad)
        *checks |= bit;
}

static int rq(long long acc, int multiplier, int shift)   /* relu(rqnt8(acc, M, sh)), as the bound fw2 GAP head */
{
    long long p = acc * (long long)multiplier;
    long long mag = p < 0 ? -p : p;
    if (shift > 0)
        mag = (mag + (1LL << (shift - 1))) >> shift;
    long long v = p < 0 ? -mag : mag;
    if (v > 127)
        v = 127;
    if (v < 0)
        v = 0;
    return (int)v;
}

static void gap_head(const model_t *md, uint32_t t)
{
    uint32_t n = t / md->S;
    int feat[64];
    for (uint32_t c = 0; c < md->C; c++)
        feat[c] = 0;
    for (uint32_t f = 0; f < md->T; f++) {
        int idx = (int)n - (int)md->T + (int)f;
        int slot = idx % (int)md->ringl_c;
        if (slot < 0)
            slot += (int)md->ringl_c;
        volatile const signed char *fr = (volatile const signed char *)(md->ringl_base + (uint32_t)slot * md->C);
        for (uint32_t c = 0; c < md->C; c++)
            feat[c] += fr[c];
    }
    volatile const signed char *w1 = (volatile const signed char *)md->w1;
    volatile const int *b1 = (volatile const int *)md->b1;
    volatile uint32_t *hb = (volatile uint32_t *)md->hbuf;
    uint32_t word = 0;
    for (uint32_t j = 0; j < md->H; j++) {
        long long acc = b1[j];
        for (uint32_t c = 0; c < md->C; c++)
            acc += (long long)(w1[j * md->C + c] * feat[c]);
        word |= (uint32_t)rq(acc, md->m1, md->s1) << (8 * (j & 3));
        if ((j & 3) == 3) {
            hb[j >> 2] = word;
            word = 0;
        }
    }
}

/* Command `step` of the current hop. Returns 0 after the last. */
static int hop_command(const model_t *md, const ai_state *s, uint32_t *op, uint32_t *id, uint32_t *arg)
{
    uint32_t k = s->step;
    if (k == 0) {
        *op = FV_SEQ_OP_INPUT; *id = 0; *arg = md->hop;
    } else if (k <= md->nconv) {
        *op = FV_SEQ_OP_RUN; *id = k - 1; *arg = s->t / md->cums[k - 1];
    } else if (k == md->nconv + 1) {
        *op = FV_SEQ_OP_RUN; *id = md->gap ? (uint32_t)md->e_fc2 : (uint32_t)md->e_fc1; *arg = 0;
    } else if (k == md->nconv + 2) {
        if (md->gap) {
            *op = FV_SEQ_OP_RELEASE; *id = md->ringl;
            *arg = (s->t / md->S - md->T + md->adv) & 0xFFFFu;   /* 16-bit index, as the bound fw2 */
        } else {
            *op = FV_SEQ_OP_RUN; *id = (uint32_t)md->e_fc2; *arg = 0;
        }
    } else {
        return 0;
    }
    return 1;
}

static void emit_hop(const model_t *md, uint32_t hop)
{
    volatile const int *logits = (volatile const int *)md->lbuf;
    uint32_t best = 0;
    SIO_OUT = 0xF2000000u | md->tag << 20 | (hop & 0xFFFFFu);
    for (uint32_t k = 0; k < md->K; k++) {
        SIO_OUT = (uint32_t)logits[k];
        if (logits[k] > logits[best])
            best = k;
    }
    SIO_OUT = best;
}

static fv_os_action ai_task(fv_os *o, fv_os_id self, unsigned char *workspace)
{
    ai_state *s = (ai_state *)workspace;
    const model_t *md = &models[s->m];
    fv_os_seq_ctx *mine = &ctx[s->m];
    if (s->waiting) {
        fv_os_seq_completion done;
        if (fv_os_seq_take(&seq, o, self, s->ticket, &done) != FV_OS_OK)
            return FV_OS_FAIL;
        s->waiting = 0;
        if (s->phase == 1) {                       /* the injected error, still unrecovered */
            uint32_t bad = 0, cause = (done.status >> 4) & 7u, before = seq.epoch;
            fail_if(&bad, done.outcome != FV_OS_SEQ_FAILED || cause != 1u, 1);
            fail_if(&bad, fv_os_seq_bind(&mux, &ctx[1 - s->m]) != FV_OS_INVALID, 2);
            fail_if(&bad, mux.loaded != mine, 4);
            fail_if(&bad, fv_os_seq_recover(&seq) != FV_OS_OK || seq.epoch != before + 1, 8);
            fail_if(&bad, (FV_SEQ_STAT(0x31u) & 31u) != mine->mask, 16);   /* EPOCH used this model's rings only */
            error_report = 0xF5030000u | cause << 8 | bad;
            failures += bad != 0;
            s->t = 0; s->s0 = 0; s->phase = 2;
            return FV_OS_YIELD;
        }
        if (done.outcome != FV_OS_SEQ_DONE || done.cancelled)
            return FV_OS_FAIL;
        s->step++;
    }
    if (s->step == 0 && s->hop == md->epoch_at && s->phase == 0) {
        /* STALE: ask conv entry 0 for frames whose input has not arrived. */
        fv_os_status st = fv_os_seq_submit_ctx(&mux, mine, o, self, FV_SEQ_OP_RUN, 0, s->t / md->cums[0] + 64u,
                                               &s->ticket);
        if (st == FV_OS_BUSY)
            return FV_OS_YIELD;
        if (st != FV_OS_OK)
            return FV_OS_FAIL;
        s->phase = 1; s->waiting = 1;
        return FV_OS_WAIT;
    }
    if (s->step == 0 && !(s->s0 & 0x80000000u)) {
        if (turn_owner(turn) != s->m)
            return FV_OS_YIELD;                    /* not this model's turn to take input */
        volatile uint32_t *ring0 = (volatile uint32_t *)md->ring0_base;
        for (uint32_t i = 0; i < md->hop / 4; i++) {
            ring0[s->s0 >> 2] = SIO_IN;
            s->s0 += 4;
            if (s->s0 >= md->ring0_c)
                s->s0 -= md->ring0_c;
        }
        s->t += md->hop;
        turn++;
        s->s0 |= 0x80000000u;                      /* copied: until the INPUT job is submitted */
    }
    uint32_t op, id, arg;
    if (!hop_command(md, s, &op, &id, &arg)) {
        emit_hop(md, s->hop);
        s->hop++; s->step = 0;
        return s->hop == md->hops ? FV_OS_FINISH : FV_OS_YIELD;
    }
    if (md->gap && s->step == md->nconv + 1 && !(s->phase & 4u)) {
        gap_head(md, s->t);                        /* CPU head over this model's last T frames */
        s->phase |= 4u;
    }
    fv_os_status st = fv_os_seq_submit_ctx(&mux, mine, o, self, op, id, arg, &s->ticket);
    if (st == FV_OS_BUSY)
        return FV_OS_YIELD;                        /* the other model's job is out: try again later */
    if (st != FV_OS_OK)
        return FV_OS_FAIL;
    if (s->step == 0)
        s->s0 &= 0x7FFFFFFFu;
    if (s->step == md->nconv + 1)
        s->phase &= ~4u;
    s->waiting = 1;
    return FV_OS_WAIT;
}

static uint32_t counter_sum;
static fv_os_action counter_task(fv_os *o, fv_os_id self, unsigned char *workspace)
{
    (void)o; (void)self;
    uint32_t *w = (uint32_t *)workspace;           /* w[0] = i, w[1] = sum */
    for (uint32_t n = 0; n < 8 && w[0] < COUNTER_N; n++, w[0]++)
        w[1] = w[1] * 31u + (w[0] ^ 0x5Au);
    if (w[0] < COUNTER_N)
        return FV_OS_YIELD;
    counter_sum = w[1];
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

static int finished(fv_os_id id)
{
    fv_os_state state;
    return fv_os_get_state(&os, id, &state) == FV_OS_OK && state == FV_OS_DONE;
}

int main(void)
{
    ctx[0].addresses = fva_cfg_addr; ctx[0].values = fva_cfg_data; ctx[0].count = FVA_NCFG;
    ctx[0].mask = (2u << FVA_RINGL) - 1u;
    ctx[1].addresses = fvb_cfg_addr; ctx[1].values = fvb_cfg_data; ctx[1].count = FVB_NCFG;
    ctx[1].mask = (2u << FVB_RINGL) - 1u;
    fv_os_seq_ctx *const all[2] = {&ctx[0], &ctx[1]};
    if (fv_os_init(&os, FV_OS_ROUND_ROBIN) != FV_OS_OK
            || fv_os_seq_init(&seq, fva_cfg_addr, fva_cfg_data, FVA_NCFG) != FV_OS_OK
            || fv_os_seq_mux_init(&mux, &seq, all, 2) != FV_OS_OK)
        return 2;
    SIO_OUT = 0xF5010000u | 2u;

    static ai_state start[2];                      /* .bss: zero */
    start[0].m = 0; start[1].m = 1;
    uint32_t zero[2] = {0, 0};
    fv_os_id a, b, counter;
    if (fv_os_start(&os, ai_task, 1, 1000000, &start[0], sizeof start[0], &a) != FV_OS_OK
            || fv_os_start(&os, counter_task, 1, 1000000, zero, sizeof zero, &counter) != FV_OS_OK)
        return 2;
#ifdef SOLO
    run_until_idle(2000000);
    if (!finished(a))
        failures++;
    if (fv_os_start(&os, ai_task, 1, 1000000, &start[1], sizeof start[1], &b) != FV_OS_OK)
        return 2;
#else
    if (fv_os_start(&os, ai_task, 1, 1000000, &start[1], sizeof start[1], &b) != FV_OS_OK)
        return 2;
#endif
    run_until_idle(2000000);
    if (!finished(a) || !finished(b) || !finished(counter))
        failures++;
    SIO_OUT = error_report;
    SIO_OUT = 0xF5C00000u | (mux.switches & 0xFFFFu);
    SIO_OUT = 0xF5A00000u | (counter_sum & 0xFFFFu);
    SIO_OUT = 0xF5FF0000u | (failures & 0xFFFFu);
    return failures != 0;
}
