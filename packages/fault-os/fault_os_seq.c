#include "fault_os_seq.h"

static int owns(const fv_os_seq_manager *manager, fv_os_id owner, uint32_t ticket)
{
    return manager && manager->state != FV_OS_SEQ_FREE && ticket == manager->generation
        && owner.slot == manager->owner.slot && owner.generation == manager->owner.generation;
}

static int runnable(const fv_os *os, fv_os_id owner)
{
    fv_os_state state;
    return fv_os_get_state(os, owner, &state) == FV_OS_OK
        && (state == FV_OS_READY || state == FV_OS_RUNNING || state == FV_OS_WAITING);
}

static uint32_t settle(void)
{
    uint32_t status;
    do
        status = FV_SEQ_STAT(0);
    while (status & FV_SEQ_BUSY);
    return status;
}

static fv_os_status epoch(fv_os_seq_manager *manager)
{
    FV_SEQ_CMD = (uint32_t)FV_SEQ_OP_EPOCH << 20;
    uint32_t status = settle();
    if ((status & (FV_SEQ_ERROR | FV_SEQ_INITED)) != FV_SEQ_INITED)
        return FV_OS_INVALID;
    manager->epoch = status >> 16;
    manager->faulted = 0;
    return FV_OS_OK;
}

/* packages/fault-cc/v2_bound/fv2c.py Layout/compile_model and f7272017 v2/spec/abi_v1.md sections 1-3.
   v2/rtl/soc/fv2_soc.sv uses AW=13 (ABI 14), P=1, NR=5, NL=8. Check BEFORE narrowing:
   words 5120+ have no bank and 0x2000 aliases zero. No blob may cross a region boundary. */
#ifndef FV_OS_SEQ_FW_BYTES
#define FV_OS_SEQ_FW_BYTES 2048
#endif
_Static_assert(FV_OS_SEQ_FW_BYTES >= 0 && FV_OS_SEQ_FW_BYTES <= 16384 && FV_OS_SEQ_FW_BYTES % 4 == 0,
               "invalid firmware reservation");

static int fits(uint32_t base, uint32_t words)
{
    uint32_t end = base < 4096 ? 4096 - FV_OS_SEQ_FW_BYTES / 4 : 5120;
    return base < end && words <= end - base;
}

int fv_os_seq_valid_config(const uint16_t *addresses, const unsigned int *values, uint32_t count)
{
    if (count && (!addresses || !values))
        return 0;
    uint32_t ring[5][3], layer[8][8], rings = 0;
    uint8_t seen[8] = {0};
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t a = addresses[i], v = values[i];
        if (a < 20 && (a & 3) != 3) {
            if ((a & 3) == 0 && !fits(v, 1))
                return 0;
            ring[a >> 2][a & 3] = v;
            rings |= 1u << a;
        } else if (a >= 0x40 && a < 0x80) {
            uint32_t e = (a - 0x40) >> 3;
            unsigned field = a & 7;
            if (((field == 3 || field == 5) && !fits(v, 1)) ||
                (field == 7 && (!fits(v & 0xffff, 1) || !fits(v >> 16, 1))))
                return 0;
            layer[e][a & 7] = v;
            seen[e] |= 1u << (a & 7);
        } else {
            return 0;
        }
    }

    /* fv2_seq.sv S_FILL clears every configured ring on EPOCH, even unused ones.
       Require complete records since EPOCH does not reset the configuration tables. */
    uint32_t words[5];
    for (unsigned r = 0; r < 5; ++r) {
        unsigned mask = (rings >> (4 * r)) & 7;
        words[r] = 0;
        if (!mask)
            continue;
        if (mask != 7 || ring[r][1] >= (1u << 14) || ring[r][2] > 255)
            return 0;
        uint32_t bytes = ring[r][1] * ring[r][2];
        words[r] = bytes >> 2;
        if (!bytes || (bytes & 3) || !fits(ring[r][0], words[r]))
            return 0;
    }
    for (unsigned e = 0; e < 8; ++e) {
        if (!seen[e])
            continue;
        if (seen[e] != 0xff)
            return 0;
        const uint32_t *f = layer[e];
        unsigned kind = f[0] & 3, in = (f[0] >> 2) & 7, out = (f[0] >> 5) & 7;
        uint32_t n = f[2] & 0xffff, g = f[2] >> 16, stride = f[4];
        uint32_t dst = f[7] & 0xffff, src = f[7] >> 16;
        /* v2/rtl/feed/fv2_dot_engine2.sv: P=1 a_end, t_end, b_end and d_end.
           Bound operands before multiplication. CONV always packs its output. */
        if (!n || n > 1024 || !g || g > 1024 || stride >= 8192 ||
            !fits(f[3], (n - 1) * stride + g) || !fits(f[5], n) ||
            (kind == 2 && !fits(src, g)) || (kind && !fits(dst, (f[0] & 0x200) ? (n + 3) / 4 : n)))
            return 0;
        if (kind != 2 && (in >= 5 || words[in] < g))
            return 0;
        if (kind == 0 && (out >= 5 || !words[out] || ring[out][2] < ((n + 3) & ~3u)))
            return 0;
        /* CERT fallback enters S_DENSE without checking l_valid again. */
        unsigned next = (f[0] >> 11) & 15;
        if (kind == 3 && (next >= 8 || seen[next] != 0xff || (layer[next][0] & 3) != 2))
            return 0;
    }
    return 1;
}

fv_os_status fv_os_seq_init(fv_os_seq_manager *manager, const uint16_t *addresses, const unsigned int *values,
                            uint32_t count)
{
    if (!manager || !fv_os_seq_valid_config(addresses, values, count))
        return FV_OS_INVALID;
    if (FV_SEQ_STAT(0) & FV_SEQ_BUSY)
        return FV_OS_BUSY;
    for (uint32_t i = 0; i < 16; ++i)
        manager->kinds[i] = 0xFFu;
    for (uint32_t i = 0; i < count; ++i) {
        FV_SEQ_CFG(addresses[i]) = values[i];
        if (addresses[i] >= 0x40u && (addresses[i] & 7u) == 0 && addresses[i] < 0x40u + 8u * 16u)   /* entry kind */
            manager->kinds[(addresses[i] - 0x40u) >> 3] = (uint8_t)(values[i] & 3u);
    }
    manager->state = FV_OS_SEQ_FREE;
    manager->generation = 0;
    return epoch(manager);
}

fv_os_status fv_os_seq_submit(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t op,
                              uint32_t id, uint32_t argument, uint32_t *ticket)
{
    if (!manager || !ticket || !runnable(os, owner) || op == FV_SEQ_OP_EPOCH || op > FV_SEQ_OP_RELEASE
            || id > 15 || argument > 0xFFFFu || (op == FV_SEQ_OP_RUN && manager->kinds[id] == 0xFFu))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_FREE)
        return FV_OS_BUSY;
    if (manager->faulted || (FV_SEQ_STAT(0) & FV_SEQ_ERROR))
        return FV_OS_INVALID;                     /* sticky error: recover (EPOCH) first */
    if (manager->generation == UINT32_MAX)
        return FV_OS_FULL;
    manager->epoch = manager->job_epoch = FV_SEQ_STAT(0) >> 16;
    manager->job_cancellable = op == FV_SEQ_OP_RUN && manager->kinds[id] != 0xFFu && manager->kinds[id] != 0;
    manager->jobs_before = FV_SEQ_STAT(1);
    manager->owner = owner;
    manager->state = FV_OS_SEQ_ACTIVE;
    *ticket = ++manager->generation;
    FV_SEQ_CMD = op << 20 | id << 16 | argument;  /* the store completes when the idle sequencer accepts it */
    return FV_OS_OK;
}

fv_os_status fv_os_seq_cancel(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket)
{
    if (!owns(manager, owner, ticket) || !runnable(os, owner))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_ACTIVE)
        return FV_OS_BUSY;
    if (!manager->job_cancellable)
        return FV_OS_INVALID;                     /* INPUT/RELEASE/CONV: the hardware cannot abort them */
    FV_SEQ_CANCEL = 1;                            /* a no-op unless the job still runs (see the header) */
    manager->state = FV_OS_SEQ_DRAINING;
    return FV_OS_OK;
}

fv_os_status fv_os_seq_service(fv_os_seq_manager *manager, fv_os *os)
{
    if (!manager || !os)
        return FV_OS_INVALID;
    if (manager->state == FV_OS_SEQ_FREE)
        return FV_OS_EMPTY;
    int has_owner = runnable(os, manager->owner);
    if (manager->state == FV_OS_SEQ_RESULT) {
        if (!has_owner)
            manager->state = FV_OS_SEQ_FREE;
        return FV_OS_OK;
    }
    uint32_t status = FV_SEQ_STAT(0);
    if (status & FV_SEQ_BUSY)
        return FV_OS_BUSY;
    if (status >> 16 != manager->job_epoch) {         /* reset or EPOCH underneath: the result belongs to no one */
        manager->state = FV_OS_SEQ_FREE;
        return FV_OS_OK;
    }
    uint32_t jobs = FV_SEQ_STAT(1) - manager->jobs_before;
    if (status & FV_SEQ_ERROR)
        manager->faulted = 1;
    if (!has_owner) {
        manager->state = FV_OS_SEQ_FREE;
        return FV_OS_OK;
    }
    manager->completion.status = status;
    manager->completion.jobs_delta = jobs;
    manager->completion.cancelled = manager->state == FV_OS_SEQ_DRAINING;
    manager->completion.outcome = (status & FV_SEQ_ERROR) ? FV_OS_SEQ_FAILED : FV_OS_SEQ_DONE;
    manager->state = FV_OS_SEQ_RESULT;
    fv_os_wake(os, manager->owner);
    return FV_OS_OK;
}

fv_os_status fv_os_seq_take(fv_os_seq_manager *manager, const fv_os *os, fv_os_id owner, uint32_t ticket,
                            fv_os_seq_completion *completion)
{
    if (!completion || !owns(manager, owner, ticket) || !runnable(os, owner))
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_RESULT)
        return FV_OS_EMPTY;
    *completion = manager->completion;
    manager->state = FV_OS_SEQ_FREE;
    return FV_OS_OK;
}

fv_os_status fv_os_seq_recover(fv_os_seq_manager *manager)
{
    if (!manager)
        return FV_OS_INVALID;
    if (manager->state != FV_OS_SEQ_FREE)
        return FV_OS_BUSY;
    return epoch(manager);
}
