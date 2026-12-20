#include "fault_os_seq_ctx.h"

/* h2t_arch v0.5.0 section 6.2: config words 0x80+r hi, 0x88+r slot_hi, 0x90+r rd_lo, 0x98 mask, 0xC0+i maxima;
   status words 0x10+r, 0x18+r, 0x20+r, 0x31 mask, 0xC0+i maxima. */

static void save(fv_os_seq_ctx *ctx)
{
    for (uint32_t r = 0; r < FV_SEQ_NR; ++r) {
        ctx->hi[r] = FV_SEQ_STAT(0x10u + r);
        ctx->slot_hi[r] = FV_SEQ_STAT(0x18u + r);
        ctx->rd_lo[r] = FV_SEQ_STAT(0x20u + r);
    }
    ctx->epoch_mask = FV_SEQ_STAT(0x31u);
    for (uint32_t i = 0; i < FV_SEQ_XS_WORDS; ++i)
        ctx->maxima[i] = FV_SEQ_STAT(0xC0u + i);
    ctx->saved = 1;
}

static void install(fv_os_seq_manager *seq, const fv_os_seq_ctx *ctx)
{
    for (uint32_t i = 0; i < ctx->count; ++i)
        FV_SEQ_CFG(ctx->addresses[i]) = ctx->values[i];
    for (uint32_t i = 0; i < 16; ++i)
        seq->kinds[i] = ctx->kinds[i];
}

static void restore(const fv_os_seq_ctx *ctx)
{
    for (uint32_t r = 0; r < FV_SEQ_NR; ++r) {
        FV_SEQ_CFG(0x80u + r) = ctx->hi[r];
        FV_SEQ_CFG(0x88u + r) = ctx->slot_hi[r];
        FV_SEQ_CFG(0x90u + r) = ctx->rd_lo[r];
    }
    FV_SEQ_CFG(0x98u) = ctx->epoch_mask;
    for (uint32_t i = 0; i < FV_SEQ_XS_WORDS; ++i)
        FV_SEQ_CFG(0xC0u + i) = ctx->maxima[i];
}

static int idle(const fv_os_seq_mux *mux)
{
    return mux->seq->state == FV_OS_SEQ_FREE && !(FV_SEQ_STAT(0) & FV_SEQ_BUSY);
}

fv_os_status fv_os_seq_mux_init(fv_os_seq_mux *mux, fv_os_seq_manager *seq, fv_os_seq_ctx *const *contexts,
                                uint32_t count)
{
    if (!mux || !seq || !contexts || !count)
        return FV_OS_INVALID;
    /* Validate every model before the first install. */
    for (uint32_t c = 0; c < count; ++c) {
        const fv_os_seq_ctx *ctx = contexts[c];
        if (!ctx || !ctx->mask || ctx->mask >= 1u << FV_SEQ_NR ||
            !fv_os_seq_valid_config(ctx->addresses, ctx->values, ctx->count))
            return FV_OS_INVALID;
    }
    mux->seq = seq;
    mux->loaded = 0;
    mux->switches = 0;
    for (uint32_t c = 0; c < count; ++c) {
        fv_os_seq_ctx *ctx = contexts[c];
        for (uint32_t i = 0; i < 16; ++i)
            ctx->kinds[i] = 0xFFu;
        for (uint32_t i = 0; i < ctx->count; ++i)
            if (ctx->addresses[i] >= 0x40u && (ctx->addresses[i] & 7u) == 0 && ctx->addresses[i] < 0xC0u)
                ctx->kinds[(ctx->addresses[i] - 0x40u) >> 3] = (uint8_t)(ctx->values[i] & 3u);
        if (!idle(mux))
            return FV_OS_BUSY;
        install(seq, ctx);
        FV_SEQ_CFG(0x98u) = ctx->mask;
        if (fv_os_seq_recover(seq) != FV_OS_OK)   /* EPOCH of this model's rings only */
            return FV_OS_INVALID;
        save(ctx);
        mux->loaded = ctx;
    }
    return FV_OS_OK;
}

fv_os_status fv_os_seq_bind(fv_os_seq_mux *mux, fv_os_seq_ctx *ctx)
{
    if (!mux || !mux->loaded || !ctx || !ctx->saved)
        return FV_OS_INVALID;
    if (mux->loaded == ctx)
        return FV_OS_OK;
    if (!fv_os_seq_valid_config(ctx->addresses, ctx->values, ctx->count))
        return FV_OS_INVALID;
    if (!idle(mux))
        return FV_OS_BUSY;
    if (mux->seq->faulted || (FV_SEQ_STAT(0) & FV_SEQ_ERROR))
        return FV_OS_INVALID;                     /* the failing model recovers before anyone switches */
    save(mux->loaded);
    install(mux->seq, ctx);
    restore(ctx);
    mux->loaded = ctx;
    mux->switches++;
    return FV_OS_OK;
}

fv_os_status fv_os_seq_submit_ctx(fv_os_seq_mux *mux, fv_os_seq_ctx *ctx, const fv_os *os, fv_os_id owner,
                                  uint32_t op, uint32_t id, uint32_t argument, uint32_t *ticket)
{
    fv_os_status status = fv_os_seq_bind(mux, ctx);
    if (status != FV_OS_OK)
        return status;
    return fv_os_seq_submit(mux->seq, os, owner, op, id, argument, ticket);
}
