#include <assert.h>
#include "fault_os_seq.h"
#include "fv2_model.h"

/* Capture the exact sequence of register lvalues and assigned data. */
static unsigned offsets[256], writes[256], used, status_word = FV_SEQ_INITED;
static unsigned *record(unsigned a)
{
    assert(used < 256);
    offsets[used] = a;
    return &writes[used++];
}
#undef FV_SEQ_CFG
#undef FV_SEQ_STAT
#undef FV_SEQ_CMD
#define FV_SEQ_CFG(a) (*record(a))
#define FV_SEQ_CMD (*record(256))
#define FV_SEQ_STAT(a) status_word
#include "fault_os_seq.c"
#include "fault_os_seq_ctx.c"

static fv_os_seq_manager manager;
static void check(const uint16_t *a, const unsigned *v, unsigned count, fv_os_status expected)
{
    used = 0;
    assert(fv_os_seq_init(&manager, a, v, count) == expected);
    if (expected != FV_OS_OK) {
        assert(!used);
        return;
    }
    assert(used == count + 1 && offsets[count] == 256 && writes[count] == 0);
    for (unsigned i = 0; i < count; ++i)
        assert(offsets[i] == a[i] && writes[i] == v[i]);
}

int main(void)
{
    check(fv2_cfg_addr, fv2_cfg_data, FV2_NCFG, FV_OS_OK);
    check(fv2_cfg_addr, fv2_cfg_data, FV2_NCFG - 1, FV_OS_INVALID);
    status_word = FV_SEQ_BUSY;
    check(fv2_cfg_addr, fv2_cfg_data, FV2_NCFG, FV_OS_BUSY);
    status_word = FV_SEQ_INITED;
    uint16_t a[] = {0, 1, 2, 0x47, 0x41, 0x42, 0x43, 0x44, 0x45, 0x46, 0x40};
    unsigned v[] = {5118, 2, 4, (5118u << 16) | 5115, 0, (2u << 16) | 3, 5108, 4, 5112, 0, 2};
    check(a, v, 11, FV_OS_OK);
    /* Independent P=1 fixture. Last input word is 5119. */
    fv_os_seq_ctx first = {.addresses=a, .values=v, .count=11, .mask=1};
    unsigned second_values[11];
    for (unsigned i = 0; i < 11; ++i)
        second_values[i] = v[i];
    fv_os_seq_ctx second = {.addresses=a, .values=second_values, .count=11, .mask=1};
    fv_os_seq_ctx *contexts[] = {&first, &second};
    fv_os_seq_mux mux;
    used = 0;
    second_values[3] += 1u << 16; /* B ends at 5120 */
    assert(fv_os_seq_mux_init(&mux, &manager, contexts, 2) == FV_OS_INVALID && !used);
    second_values[3] = v[3];
    for (unsigned i = 3; i < 11; ++i) {
        uint16_t saved = a[i];
        a[i] = i == 10 ? 0x41 : 0x40; /* keep count, omit one packed word */
        assert(fv_os_seq_mux_init(&mux, &manager, contexts, 2) == FV_OS_INVALID && !used);
        check(a, v, 11, FV_OS_INVALID);
        a[i] = saved;
    }
    assert(fv_os_seq_mux_init(&mux, &manager, contexts, 2) == FV_OS_OK && used == 26);
    used = 0;
    v[8] = 5118;
    assert(fv_os_seq_bind(&mux, &first) == FV_OS_INVALID && !used);
    v[8] = 5112;
    assert(fv_os_seq_bind(&mux, &first) == FV_OS_OK && used);
    fv_os os = {0};
    os.tasks[0].state = FV_OS_READY;
    fv_os_id owner = {0};
    uint32_t ticket;
    used = 0;
    assert(fv_os_seq_submit(&manager, &os, owner, FV_SEQ_OP_RUN, 1, 0, &ticket) == FV_OS_INVALID && !used);
    assert(fv_os_seq_submit(&manager, &os, owner, FV_SEQ_OP_RUN, 0, 0, &ticket) == FV_OS_OK && used == 1);
    const unsigned bad[][2] = {
        {0, 5119}, {0, 5120}, {0, 8192}, {0, 4095 - FV_OS_SEQ_FW_BYTES / 4}, {0, 4095},
        {1, 0xffffffff}, {2, 256},
        {3, 5118}, {3, 5119u << 16}, {3, 8192}, {3, 8192u << 16}, {5, 0},
        {6, 5111}, {6, 0x2000}, {7, 6}, {7, 0xffffffff}, {8, 5118}, {8, 5120},
        {10, 3}, {10, 1 | (5 << 2)}, {10, 1 << 5}
    };
    for (unsigned i = 0; i < sizeof bad / sizeof bad[0]; ++i) {
        unsigned j = bad[i][0], saved = v[j];
        v[j] = bad[i][1];
        check(a, v, 11, FV_OS_INVALID);
        v[j] = saved;
    }
    v[10] = 0; /* CONV uses the ring's last frame as a possible destination. */
    v[5] = (2u << 16) | 8;
    v[6] = v[8] = 0;
    check(a, v, 11, FV_OS_INVALID);
    v[10] = 2 | 0x200;
    v[5] = (2u << 16) | 3;
    v[3] = 5119;
    check(a, v, 11, FV_OS_OK);
    v[5] = (2u << 16) | 5;
    check(a, v, 11, FV_OS_INVALID);
    check(a + 10, v + 10, 1, FV_OS_INVALID);
    check(a, v, 2, FV_OS_INVALID);
    a[10] = 256;
    check(a, v, 11, FV_OS_INVALID);
    return 0;
}
