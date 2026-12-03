# fault-sdk

Target SDK and firmware tools are tracked under SDK01–SDK08.

`fault_v_isa.h` provides the twelve Fault-V 1.0 custom instructions for RV32 C. Packed vector and accumulating results are raw register words. DOT4ACC and MAC16 take the incoming destination value as their first argument and use modulo-32-bit accumulation. Use these wrappers only for a target with the matching pinned custom ISA.

`fault_v_job.h` provides submit, bounded wait and clear for the v1 ASIC DMA and DOT4 engines. The SDK build generates `mmio.h` from the checked target profile. Use zero for the unused second DMA source. The caller owns the engine and buffers through completion. A wait budget counts register polls and a timeout leaves the job active. Retain buffer ownership until completion or an authorized reset.

The UART-loaded job example checks idle, zero poll budget, invalid count, a hardware overlap error, completion status, progress, copied words and the DOT4 result. [FaultSim and pinned ASIC RTL receipt](../../evidence/k2-job-hal-20261203T131121Z-21919347/receipt.json)

Run `tests/run_job_hal.py --busy` with the usual hardware and Vivado options to check a one-poll timeout with live work on each engine. While busy, submit and clear return `FV_JOB_BUSY`. Further polls recover completion on the original job. [Pinned ASIC RTL receipt](../../evidence/k2-job-hal-20261203T131813Z-74a3c135/receipt.json)
