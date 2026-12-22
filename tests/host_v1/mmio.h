#ifndef HOST_MMIO_H
#define HOST_MMIO_H

#include <stdint.h>

/* The DOT4 engine on the host, for tests only: see engine.c. Register offsets and bits are those of the contract. */
#define ACC_BASE 0x20000400u
#define JOB_CONTROL 0x0u
#define JOB_STATUS 0x4u
#define JOB_SRC_A 0x8u
#define JOB_SRC_B 0xcu
#define JOB_DST 0x10u
#define JOB_COUNT 0x14u
#define JOB_START 0x1u
#define JOB_BUSY 0x1u
#define JOB_DONE 0x2u
#define JOB_ERROR 0x4u

volatile unsigned *host_engine(unsigned address);
#define REG32(address) (*host_engine(address))

extern unsigned host_jobs;      /* jobs started */
extern unsigned host_polls;     /* status reads that still show a busy job */
extern unsigned host_refuse;    /* the engine refuses the job with this number; 0: none */
void host_occupy(int busy);     /* somebody else's job */
int host_idle(void);            /* no job is running or about to start */

#endif
