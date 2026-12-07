# ADR 0019 — Checked strided FaultNN views

Add a typed INT8 tensor operation with an owned INT32 output workspace. This represents padded and transposed buffers directly. Repacking every input into the existing contiguous API would add copying and require another buffer. Existing kernels keep their existing signatures and workspace contracts.

The descriptor carries rows, columns, byte strides, accessible byte length, input zero point and a region label. Require a writable workspace and matching nonzero owner. Check the last addressed input byte with division before multiplying strides, reject overlapping buffers before writes, then accumulate centered products in INT64 and saturate once to INT32. Required output capacity is `rows * sizeof(int32_t)`. The region and owner labels are assigned by the caller and grant no hardware authority.

The host check compares 250 strided layouts with a Python integer oracle under UBSan. The seven new rejections cover ownership, capacity, a read-only output region, invalid spans, address wrap, inconsistent shape and aliasing. The v1 firmware example checks centered products with different byte strides and verifies that an owner mismatch leaves both results intact. Descriptors pass by reference so the RV32I caller does not copy padded structures onto its stack. [Host receipt](../../evidence/k2-nn-scalar-20261207T120546Z-44feeae2/receipt.json)
