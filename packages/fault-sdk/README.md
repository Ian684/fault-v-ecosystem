# fault-sdk

Target SDK and firmware tools are tracked under SDK01–SDK08.

`fault_v_isa.h` provides the twelve Fault-V 1.0 custom instructions for RV32 C. Packed vector and accumulating results are raw register words. DOT4ACC and MAC16 take the incoming destination value as their first argument and use modulo-32-bit accumulation. Use these wrappers only for a target with the matching pinned custom ISA.
