/* Fault-V 2.0 G7 firmware (ABI v1, spec/abi_v1.md): streaming inference on fv2_seq, driven by tools/fv2c.py output.
   Per hop: hop samples from the sensor FIFO into the input ring, INPUT, RUN every conv layer, head, results out.
   Output words (stream IO +0x8): 0xF2000000 | hop, K logits, class. On a sequencer error: 0xEE000000 | status, EBREAK.
   -DFAST_GAP (GAP heads, G7 DSE): rolling frame sum (subtract the frames the last conv layer is about to overwrite,
   add the new ones) and FC1 with 32-bit accumulation + the 1.0 RQNT8 instruction, instead of re-summing T frames
   and 64-bit arithmetic every hop. Same results (checked against the oracle like the default build).
   G10 (ADR-0024/0025), both off by default so the G7/G8 binaries are unchanged:
   -DSTAMP      boundary stamps: 0xF3000000 | hop right before the hop's first sequencer command (L2 start), and after
                the class word 0xF4000000 | hop, busy cycles (status 0x02), jobs (status 0x01) (both cumulative).
   -DB6_DENSE   B6 full-window dense recompute: every hop EPOCH, then B6_NCH chunks of S samples (the window plus the
                receptive-field margin, fewer at stream start) are read from the FIFO (the host resends the window:
                the SRAM cannot keep 8 K samples of history) and pushed through the same rings and engine.
   -DEPOCH_AT=n G10 exactness gate: at hop n the stream restarts (EPOCH, time 0); the outputs after it must equal the
                oracle on the stream that starts at hop n (B6 feeds only samples since hop n).
   -DCERT_HEAD  B8/B9 (ADR-0026): needs fv2c --cert and a CERT_EN=1 SoC. The tables go through the cert port at boot; the
                flat FC1 is a CERT entry in class-only mode (the sequencer runs FC2 itself when nothing certifies). A
                certified hop outputs K words 0x80000000 instead of logits and the certified class; after the class
                word the status 0x03 output contract is written. */
#include "fv2_model.h"
typedef unsigned int u32;
#define REG(a) (*(volatile u32 *)(a))
#define SEQ_CFG(a) REG(0x20001000u + 4u * (a))
#define SEQ_CMD REG(0x20001400u)
#define SEQ_STAT(a) REG(0x20001800u + 4u * (a))
#define SIO_IN REG(0x20002000u)
#define SIO_OUT REG(0x20002008u)
enum { OP_EPOCH = 0, OP_INPUT = 1, OP_RUN = 2, OP_RELEASE = 3 };

static void fail(u32 st) { SIO_OUT = 0xEE000000u | (st & 0xFFFFFFu); __asm__ volatile("ebreak"); for (;;) ; }

#ifdef BUSY_TOUCH
/* G7 E34 test variant: touch DMEM while the sequencer owns it. The memory region must stall the access until the
   sequencer is idle (fv2_mem_region: legacy port not ready while eng_owns), so the probe always reads back. */
static volatile u32 probe[8];
static u32 probe_n;
static volatile const u32 *wt[2];                               /* weights of entry 0 and of the entry before FC2 (FC1 if flat) */
static u32 wsnap[2][16];
static volatile const u32 *eng_word(u32 w) {
    return (volatile const u32 *)(w < 4096u ? 0x10000000u + 4u * w : 0x10010000u + 4u * (w - 4096u));
}
static void probe_init(void) {                                  /* snapshot while the sequencer is idle */
    for (u32 i = 0; i < FV2_NCFG; i++) {
        if (fv2_cfg_addr[i] == 0x40u + 3u) wt[0] = eng_word(fv2_cfg_data[i]);
        if (fv2_cfg_addr[i] == 0x40u + 8u * FV2_E_FC2 - 8u + 3u) wt[1] = eng_word(fv2_cfg_data[i]);
    }
    for (u32 k = 0; k < 2; k++) for (u32 i = 0; i < 16; i++) wsnap[k][i] = wt[k][i];
}
#endif

static void cmd(u32 op, u32 id, u32 arg) {
    SEQ_CMD = (op << 20) | (id << 16) | (arg & 0xFFFFu);       /* the store completes when the sequencer accepts it */
    u32 st;
#ifdef BUSY_TOUCH
    do {
        st = SEQ_STAT(0);
        u32 i = probe_n & 7u, v = 0x5A000000u ^ (probe_n * 0x9E3779B1u);
        probe[i] = v;
        if (probe[i] != v) fail(0xBADDA7u);
        u32 k = probe_n & 1u, q = (probe_n >> 1) & 15u;
        if (wt[k][q] != wsnap[k][q]) fail(0xBADDA8u);
        probe_n++;
    } while (st & 2u);
#else
    do st = SEQ_STAT(0); while (st & 2u);                       /* busy */
#endif
    if (st & 4u) fail(st);                                      /* sticky error */
}

#if FV2_GAP && defined(FAST_GAP)
#if FV2_RINGL_C != FV2_T
#error "FAST_GAP needs the head ring capacity == T (fv2c plans it so)"
#endif
static int fsum[FV2_C];
static void frame_acc(int idx, int sign) {                     /* fsum += sign * frame idx (0 if idx < 0) */
    int slot = idx % FV2_RINGL_C;
    if (slot < 0) slot += FV2_RINGL_C;
    volatile const signed char *fr = (volatile const signed char *)(FV2_RINGL_BASE + (u32)slot * FV2_C);
    for (u32 c = 0; c < FV2_C; c++) fsum[c] += sign * fr[c];
}
static inline int rqnt8_hw(int acc, int cfg) {                 /* 1.0 RQNT8: clamp(round(acc*M >> sh) + zp) */
    int r;
    __asm__ volatile(".insn r 0x0b, 4, 1, %0, %1, %2" : "=r"(r) : "r"(acc), "r"(cfg));
    return r;
}
#endif
#if FV2_GAP && !defined(FAST_GAP)
static int rq(long long acc, int M, int sh) {                  /* relu(rqnt8(acc, M, sh)): contract §2 */
    long long p = acc * (long long)M;
    long long mag = p < 0 ? -p : p;
    if (sh > 0) mag = (mag + (1LL << (sh - 1))) >> sh;
    long long v = p < 0 ? -mag : mag;
    if (v > 127) v = 127;
    if (v < 0) v = 0;                                           /* ReLU (also covers the -128 clamp) */
    return (int)v;
}
#endif

#if defined(CERT_HEAD) && (FV2_GAP || !defined(FV2_CERT))
#error "CERT_HEAD needs a flat head compiled with fv2c --cert"
#endif
#ifdef CERT_HEAD
/* cert-port tables (ADR-0021, as verify/state/gen_cert.py), derived from the model image: address
   sel<<14 | row<<7 | j; sel 0 coef, 1 base, 2 Pos, 3 B1. Scheme 1 (class intervals): coef = W2[k][j], base = B2[k];
   Pos[j][f] = sum_c max(0, W1[j][f*C + c]). */
static void certw(u32 sel, u32 row, u32 j, int d) { REG(0x20001408u) = sel << 14 | row << 7 | j; REG(0x2000140Cu) = (u32)d; }
static void cert_tables(void) {
    volatile const signed char *w1 = (volatile const signed char *)FV2_CW1, *w2 = (volatile const signed char *)FV2_CW2;
    volatile const int *b1 = (volatile const int *)FV2_CB1, *b2 = (volatile const int *)FV2_CB2;
#if FV2_CERT == 0
    u32 p = 0;
    for (u32 k = 0; k < FV2_K; k++)
        for (u32 m = 0; m < FV2_K; m++) {
            if (m == k) continue;
            certw(1, p, 0, b2[k] - b2[m]);
            for (u32 j = 0; j < FV2_H; j++) certw(0, p, j, w2[k * FV2_H + j] - w2[m * FV2_H + j]);
            p++;
        }
#else
    for (u32 k = 0; k < FV2_K; k++) {
        certw(1, k, 0, b2[k]);
        for (u32 j = 0; j < FV2_H; j++) certw(0, k, j, w2[k * FV2_H + j]);
    }
    /* the unit has CK = 10 class rows (fv2_seq default). Rows of classes the model does not have get base -2^22 and
       coef 0: their interval [-2^22, -2^22] lies below every real logit (|logit| <= 2.62M, E08), so they can never be
       certified and never stop a real class from being certified unless its own bound already reaches -2^22. */
    for (u32 k = FV2_K; k < 10u; k++) {
        certw(1, k, 0, -(1 << 22));
        for (u32 j = 0; j < FV2_H; j++) certw(0, k, j, 0);
    }
#endif
    for (u32 j = 0; j < FV2_H; j++) {
        certw(3, j, 0, b1[j]);
        for (u32 f = 0; f < FV2_T; f++) {
            int s = 0;
            for (u32 c = 0; c < FV2_C; c++) { int w = w1[(j * FV2_T + f) * FV2_C + c]; if (w > 0) s += w; }
            certw(2, j, f, s);
        }
    }
}
#endif
#if defined(B6_DENSE) && (defined(FAST_GAP) || !defined(B6_NCH))
#error "B6_DENSE needs B6_NCH and the plain GAP head"
#endif

int main(void) {
    for (u32 i = 0; i < FV2_NCFG; i++) SEQ_CFG(fv2_cfg_addr[i]) = fv2_cfg_data[i];
#ifdef CERT_HEAD
    cert_tables();
#endif
#ifdef BUSY_TOUCH
    probe_init();
#endif
    cmd(OP_EPOCH, 0, 0);
    volatile u32 *ring0 = (volatile u32 *)FV2_RING0_BASE;
    volatile int *logits = (volatile int *)FV2_LBUF;
    u32 t = 0, s0 = 0, hop = 0;
    int fo __attribute__((unused)) = 0;                         /* frames taken out of t, modulo 65536 * FV2_T; see below */
    for (;;) {
#if defined(EPOCH_AT) && !defined(B6_DENSE)
        if (hop == EPOCH_AT) {                                  /* G10 gate: the stream restarts here (new epoch) */
            cmd(OP_EPOCH, 0, 0);
            t = 0; s0 = 0; fo = 0;
#if FV2_GAP && defined(FAST_GAP)
            for (u32 c = 0; c < FV2_C; c++) fsum[c] = 0;
#endif
        }
#endif
#ifdef B6_DENSE
        {
#ifdef EPOCH_AT
            u32 hb = hop >= EPOCH_AT ? hop - EPOCH_AT : hop;  /* G10 gate: samples since the stream restart */
#else
            u32 hb = hop;
#endif
            u32 N = (hb + 1u) * (FV2_HOP / FV2_S), nch = N < B6_NCH ? N : B6_NCH, tl = 0;
#ifdef STAMP
            SIO_OUT = 0xF3000000u | (hop & 0xFFFFFFu);
#endif
            cmd(OP_EPOCH, 0, 0);
            s0 = 0;
            for (u32 c = 0; c < nch; c++) {
                for (u32 i = 0; i < FV2_S / 4; i++) {
                    ring0[s0 >> 2] = SIO_IN;
                    s0 += 4;
                    if (s0 >= FV2_RING0_C) s0 -= FV2_RING0_C;
                }
                cmd(OP_INPUT, 0, FV2_S);
                tl += FV2_S;
                for (u32 e = 0; e < FV2_NCONV; e++) cmd(OP_RUN, e, tl / fv2_cums[e]);
                u32 n1 = tl / FV2_S;                            /* head-ring frames 0..n1-1 exist; keep room for one more */
                if (c + 1 < nch && n1 + 1 > FV2_T) cmd(OP_RELEASE, FV2_RINGL, n1 + 1 - FV2_T);
            }
            t = tl;
            (void)t;                                            /* read only by the GAP head */
        }
#else
        for (u32 i = 0; i < FV2_HOP / 4; i++) {                /* the ring slot of sample t+4i is (t+4i) mod C0 */
            ring0[s0 >> 2] = SIO_IN;
            s0 += 4;
            if (s0 >= FV2_RING0_C) s0 -= FV2_RING0_C;
        }
#ifdef STAMP
        SIO_OUT = 0xF3000000u | (hop & 0xFFFFFFu);
#endif
        cmd(OP_INPUT, 0, FV2_HOP);
        t += FV2_HOP;
        /* The sequencer takes counts modulo 2^16 and the head ring has FV2_T slots. With powers of two both survive t
           passing 2^32. Otherwise take 65536 frames out of t in time and keep them in fo for the slots (ADR-0038). */
#if (FV2_S & (FV2_S - 1)) || (FV2_T & (FV2_T - 1))
        if (t >= 2u * 65536u * FV2_S) { t -= 65536u * FV2_S; fo = fo + 65536 < 65536 * FV2_T ? fo + 65536 : 0; }
#endif
#endif
#if FV2_GAP && defined(FAST_GAP)
        for (u32 e = 0; e + 1 < FV2_NCONV; e++) cmd(OP_RUN, e, t / fv2_cums[e]);
        {
            int n1 = (int)(t / FV2_S) + fo, n0 = n1 - FV2_ADV;  /* not from t - FV2_HOP: right also where t passes 2^32 */
            for (int idx = n0; idx < n1; idx++) frame_acc(idx - FV2_T, -1);   /* still resident: overwritten next */
            cmd(OP_RUN, FV2_NCONV - 1, t / fv2_cums[FV2_NCONV - 1]);
            for (int idx = n0; idx < n1; idx++) frame_acc(idx, +1);
            volatile const signed char *w1 = (volatile const signed char *)FV2_W1;
            volatile const int *b1 = (volatile const int *)FV2_B1;
            volatile u32 *hb = (volatile u32 *)FV2_HBUF;
            const int cfg = (FV2_S1 << 16) | (FV2_M1 & 0xFFFF);
            u32 word = 0;
            for (u32 j = 0; j < FV2_H; j++) {
                int acc = b1[j];                                /* |acc| < 2^31: scripts/g6_widths.py bounds */
                for (u32 c = 0; c < FV2_C; c++) acc += w1[j * FV2_C + c] * fsum[c];
                int v = rqnt8_hw(acc, cfg);
                word |= (u32)(v > 0 ? v : 0) << (8 * (j & 3));
                if ((j & 3) == 3) { hb[j >> 2] = word; word = 0; }
            }
            cmd(OP_RUN, FV2_E_FC2, 0);
            cmd(OP_RELEASE, FV2_RINGL, (u32)n1 - FV2_T + FV2_ADV);
        }
#elif !defined(B6_DENSE)
        for (u32 e = 0; e < FV2_NCONV; e++) cmd(OP_RUN, e, t / fv2_cums[e]);
#endif
#if FV2_GAP && !defined(FAST_GAP)
        {
            u32 N = t / FV2_S;                                  /* frames 0..N-1 exist; the head uses N-T..N-1 */
            int feat[FV2_C];
            for (u32 c = 0; c < FV2_C; c++) feat[c] = 0;
            for (u32 f = 0; f < FV2_T; f++) {
                int idx = (int)N - FV2_T + (int)f;
                int slot = idx % FV2_RINGL_C;
                if (slot < 0) slot += FV2_RINGL_C;
                volatile const signed char *fr = (volatile const signed char *)(FV2_RINGL_BASE + (u32)slot * FV2_C);
                for (u32 c = 0; c < FV2_C; c++) feat[c] += fr[c];
            }
            volatile const signed char *w1 = (volatile const signed char *)FV2_W1;
            volatile const int *b1 = (volatile const int *)FV2_B1;
            volatile u32 *hb = (volatile u32 *)FV2_HBUF;
            u32 word = 0;
            for (u32 j = 0; j < FV2_H; j++) {
                long long acc = b1[j];
                for (u32 c = 0; c < FV2_C; c++) acc += (long long)(w1[j * FV2_C + c] * feat[c]);
                word |= (u32)rq(acc, FV2_M1, FV2_S1) << (8 * (j & 3));
                if ((j & 3) == 3) { hb[j >> 2] = word; word = 0; }
            }
            cmd(OP_RUN, FV2_E_FC2, 0);
            cmd(OP_RELEASE, FV2_RINGL, N - FV2_T + FV2_ADV);
        }
#elif !FV2_GAP
        cmd(OP_RUN, FV2_E_FC1, 0);
#ifndef CERT_HEAD
        cmd(OP_RUN, FV2_E_FC2, 0);
#endif
#endif
        u32 best = 0;
#ifdef CERT_HEAD
        u32 st3 = SEQ_STAT(3);                                  /* [0] valid [2] certified [6] logits [11:8] class */
        if (!(st3 & 1u) || (st3 & 0x30u)) fail(0xCE0000u | (st3 & 0xFFFFu));
        SIO_OUT = 0xF2000000u | (hop & 0xFFFFFFu);
        if (st3 & 0x40u) {
            for (u32 k = 0; k < FV2_K; k++) {
                int z = logits[k];
                SIO_OUT = (u32)z;
                if (z > logits[best]) best = k;
            }
        } else {
            for (u32 k = 0; k < FV2_K; k++) SIO_OUT = 0x80000000u;
            best = (st3 >> 8) & 15u;
        }
        SIO_OUT = best;
        SIO_OUT = st3;
#else
        SIO_OUT = 0xF2000000u | (hop & 0xFFFFFFu);
        for (u32 k = 0; k < FV2_K; k++) {
            int z = logits[k];
            SIO_OUT = (u32)z;
            if (z > logits[best]) best = k;
        }
        SIO_OUT = best;
#endif
#ifdef STAMP
        SIO_OUT = 0xF4000000u | (hop & 0xFFFFFFu);
        SIO_OUT = SEQ_STAT(2);
        SIO_OUT = SEQ_STAT(1);
#endif
        hop++;
    }
    return 0;
}
