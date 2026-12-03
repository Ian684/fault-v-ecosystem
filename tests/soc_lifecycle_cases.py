"""Independent expected effects for v1 job ownership and in-flight reset."""
from isa_cases import EBREAK, jump


def job_lifecycle_cases(profile, program):
    mmio = profile["mmio"]
    regions = {region["name"]: region["base"] for region in profile["memory_map"]}
    a, b, dst = regions["DMEM"], regions["DMEM"] + 0x400, regions["scratch"]
    count, source_a, source_b, sentinel = 64, 0x01020304, 0xff01fe02, 0x6d727431

    def configured(name, index, port):
        p = program(name, mmio, index)
        bank = mmio["dma_base" if port == 1 else "accelerator_base"]
        regs = {name: bank + offset for name, offset in mmio["job_offsets"].items()}
        p.fill_words(a, count, source_a)
        if port == 2:
            p.fill_words(b, count, source_b)
        p.fill_words(dst, count, sentinel)
        p.write(regs["src_a"], a)
        if port == 2:
            p.write(regs["src_b"], b)
        p.write(regs["dst"], dst)
        p.write(regs["count"], count)
        p.write(regs["control"], 1)
        expected = []
        for i in range(count):
            expected.append((0, a + i * 4, 0))
            if port == 1:
                expected.append((1, dst + i * 4, source_a))
            else:
                expected.append((0, b + i * 4, 0))
        if port == 2:
            # Each signed lane dot is 4*2 + 3*(-2) + 2*1 + 1*(-1) = 3.
            expected.append((1, dst, count * 3))
        p.lifecycle_jobs = {f"JOB{port}": expected}
        p.job_port = port
        return p, regs

    for port, name in ((1, "dma"), (2, "dot4")):
        for index, (operation, address) in enumerate((
                ("write-count", "count"), ("clear", "control"),
                ("read-owned-source", a if port == 1 else b), ("write-owned-destination", dst))):
            p, regs = configured(f"{name}-{operation}", index + 1, port)
            if operation == "clear":
                p.cause, p.fault_addr = 7, regs[address]
                p.write(regs[address], 2)
            elif operation == "write-count":
                p.fault(regs[address], 7)
            else:
                p.fault(address, 6 if operation == "read-owned-source" else 7)
            p.words.append(EBREAK)
            yield p

        p, regs = configured(f"{name}-reset-in-flight", 5, port)
        p.abort = port
        p.words.append(jump(0, 0))
        yield p

        recovery = program(f"{name}-after-reset", mmio, 6)
        recovery.read(regs["status"], 0)
        recovery.read(regs["count"], 0)
        recovery.read(regs["progress"], 0)
        recovery.read(regs["fault_addr"], 0)
        # The reset disables outstanding writes; already committed SRAM is retained.
        recovery.read(dst + 4 * (count - 1) if port == 1 else dst, sentinel)
        recovery.words.append(EBREAK)
        yield recovery
