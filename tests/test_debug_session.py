"""Debugger scripts on a program whose every step is known by hand.

    0x00  lui  x1, 0x10000
    0x04  addi x2, x0, 5
    0x08  sw   x2, 0(x1)        loop: four instructions, five turns
    0x0c  lbu  x3, 1(x1)
    0x10  addi x2, x2, -1
    0x14  bne  x2, x0, -12
    0x18  ebreak                after 2 + 5 * 4 = 22 retirements
"""
import sys
import unittest

from fv import ROOT, load_profile
from isa_cases import EBREAK, branch, imm, jump, store

sys.path[:0] = [str(ROOT / "packages" / name) for name in ("fault-debug", "fault-sim")]
from core import Machine  # noqa: E402
from session import Session, code_listing, code_symbols, execute  # noqa: E402
from soc import WordBus  # noqa: E402

PROFILE = load_profile("fv1-asic-core")[0]
RAM, LOOP, END = 0x10000000, 8, 0x18


def program(turns=5):
    return [RAM | 1 << 7 | 0x37, imm(0x13, 2, 0, 0, turns), store(2, 1, 2, 0), imm(0x03, 3, 4, 1, 1),
            imm(0x13, 2, 0, 2, -1), branch(1, 2, 0, -12), EBREAK]


def image(words):
    return b"".join(word.to_bytes(4, "little") for word in words)


def op(name, **fields):
    return {"op": name, **fields}


class SessionTests(unittest.TestCase):
    def script(self, *commands, words=None, base=0, symbols=None, listing=None):
        results = execute(image(words or program()), base, PROFILE, {"loop": LOOP} if symbols is None else symbols,
                          listing or {}, list(commands))
        self.assertEqual([result.pop("op") for result in results], [command["op"] for command in commands])
        return results

    def refuse(self, message, *commands, **options):
        with self.assertRaisesRegex(ValueError, message):
            self.script(*commands, **options)

    def test_run_and_step(self):
        end = {"pc": END, "halt": (9, END, 0), "retirements": 22, "reason": "halt"}
        self.assertEqual(self.script(op("run"), op("run"), op("step")), [end] * 3)
        self.assertEqual(self.script(op("step"), op("step", limit=3), op("run", limit=2), op("run", limit=100_000)), [
            {"pc": 4, "halt": None, "retirements": 1, "reason": "step"},
            {"pc": 0x10, "halt": None, "retirements": 4, "reason": "step"},
            {"pc": LOOP, "halt": None, "retirements": 6, "reason": "budget"}, end])
        self.assertEqual(self.script(op("step", limit=22))[0]["reason"], "step")            # the last commit
        self.assertEqual(self.script(op("step", limit=23)), [end])                          # and the halt
        for limit in (0, 100_001, True, 2.0, "5", None):
            self.refuse("expected integer in 1..100000", op("run", limit=limit))
            self.refuse("expected integer in 1..100000", op("step", limit=limit))

    def test_a_program_without_an_end_meets_cleared_memory(self):
        # The boot loader clears the rest of the instruction memory, and a zero word is an illegal instruction.
        got = self.script(op("run"), op("registers"), words=[imm(0x13, 2, 0, 0, 5)])
        self.assertEqual((got[0]["halt"], got[0]["retirements"], got[1]["registers"][:4]), ((1, 4, 0), 1, [0, 0, 5, 0]))

    def test_breakpoints(self):
        stop = {"pc": LOOP, "halt": None, "reason": "breakpoint"}
        for address in (LOOP, "0x8", "loop"):
            got = self.script(op("break", address=address), op("run"), op("run"), op("step"), op("run"),
                              op("step", limit=4), op("clear_break", address=address), op("run"))
            self.assertEqual(got[0], {"address": LOOP})
            self.assertEqual(got[1:3], [{**stop, "retirements": 2}] * 2)                    # run does not leave a breakpoint
            self.assertEqual(got[3]["pc"], 0x0C)
            self.assertEqual(got[4], {**stop, "retirements": 6})
            self.assertEqual(got[5], {"pc": LOOP, "halt": None, "retirements": 10, "reason": "step"})
            self.assertEqual((got[6], got[7]["reason"]), ({"address": LOOP}, "halt"))
        got = self.script(op("break", address=END), op("run"), op("step"), op("run"))
        self.assertEqual([row["reason"] for row in got[1:]], ["breakpoint", "halt", "halt"])
        for address in (LOOP + 2, END + 4, -4, 1 << 32, "nowhere", "8", [LOOP], None):
            self.refuse("debug command 0", op("break", address=address))
        self.assertEqual(self.script(op("break", address=0x100), op("run"), base=0x100)[1]["pc"], 0x100)
        self.refuse("outside the firmware", op("break", address=0xFC), base=0x100)

    def test_watchpoints(self):
        write = {"kind": "write", "address": RAM, "size": 4, "value": 5}
        for address, size in ((RAM, 4), (RAM + 3, 1), (RAM, 1), (RAM + 1, 200)):             # any common byte
            got = self.script(op("watch", address=address, size=size), op("run"), op("run"))
            self.assertEqual(got[0], {"kind": "write", "address": address, "size": size})
            self.assertEqual(got[1], {"pc": 0x0C, "halt": None, "retirements": 3, "reason": "watchpoint", "access": write})
            self.assertEqual(got[2]["access"], {**write, "value": 4})
        self.assertEqual(self.script(op("watch", address=RAM), op("step", limit=9))[1]["reason"], "watchpoint")
        read = self.script(op("watch", address=RAM + 1, kind="read"), op("run"))[1]
        self.assertEqual((read["pc"], read["access"]), (0x10, {"kind": "read", "address": RAM + 1, "size": 1, "value": 0}))
        for address, kind in ((RAM + 4, "write"), (RAM, "read"), (RAM + 2, "read")):         # no common byte
            self.assertEqual(self.script(op("watch", address=address, kind=kind), op("run"))[1]["reason"], "halt")
        watch = {"address": RAM, "size": 4}
        for other, reason in (({}, "halt"), ({"kind": "read"}, "watchpoint"), ({"size": 1}, "watchpoint")):
            got = self.script(op("watch", **watch), op("clear_watch", **{**watch, **other}), op("run"))
            self.assertEqual(got[2]["reason"], reason)
        for bad in ({"address": RAM, "kind": "exec"}, {"address": 0}, {"address": 0x20000200}, {"address": RAM + 0x3FFF, "size": 2}):
            self.refuse("SRAM range", op("watch", **bad))
        for size in (0, 257):
            self.refuse("expected integer in 1..256", op("watch", address=RAM, size=size))

    def test_memory_shows_unwritten_bytes_as_unknown(self):
        got = self.script(op("memory", address=RAM, size=1), op("run"), op("memory", address="0x10000000", size=6))
        self.assertEqual((got[0], got[2]), ({"address": RAM, "bytes": [None]}, {"address": RAM, "bytes": [1, 0, 0, 0, None, None]}))
        self.assertEqual(len(self.script(op("memory", address=RAM, size=256))[0]["bytes"]), 256)
        for address, size in ((0, 4), (0x20000000, 4), (RAM + 0x3FFF, 2), (RAM - 1, 2)):
            self.refuse("limited to SRAM", op("memory", address=address, size=size))
        for size in (0, 257):
            self.refuse("expected integer in 1..256", op("memory", address=RAM, size=size))

    def test_history_keeps_the_last_64(self):
        words = program(20)                                                                 # 2 + 20 * 4 = 82 retirements
        commits = self.script(op("run"), op("history"), words=words)[1]["commits"]
        self.assertEqual([commit["index"] for commit in commits], list(range(18, 82)))
        self.assertEqual(commits[-2:], [
            {"pc": 0x10, "instruction": words[4], "rd": 2, "value": 0, "write": True, "index": 80},
            {"pc": 0x14, "instruction": words[5], "rd": 0, "value": 0, "write": False, "index": 81}])

    def test_registers_and_regions(self):
        got = self.script(op("run", limit=3), op("registers"), op("regions"))
        self.assertEqual(got[1], {"pc": 0x0C, "halt": None, "retirements": 3, "registers": [0, RAM, 5] + [0] * 29})
        self.assertEqual(got[2], {"regions": PROFILE["memory_map"]})

    def test_disassemble(self):
        words, listing = program(), {LOOP: "sw x2,0(x1)"}
        got = self.script(op("disassemble"), op("step", limit=2), op("disassemble", count=2),
                          op("disassemble", address="loop"), op("disassemble", address=0, count=7), listing=listing)
        first = {"pc": 0, "word": words[0], "from_listing": None}
        self.assertEqual(got[0], {"instructions": [first]})
        self.assertEqual(got[2], {"instructions": [{"pc": LOOP, "word": words[2], "from_listing": "sw x2,0(x1)"},
                                                   {"pc": LOOP + 4, "word": words[3], "from_listing": None}]})
        self.assertEqual(got[3], {"instructions": got[2]["instructions"][:1]})
        self.assertEqual([row["word"] for row in got[4]["instructions"]], words)
        self.refuse("outside the firmware", op("disassemble", address=END, count=2))         # not the cleared memory behind it
        for count in (0, 65):
            self.refuse("expected integer in 1..64", op("disassemble", count=count), words=[imm(0x13, 0, 0, 0, 0)] * 80)
        got = self.script(op("disassemble", count=64), words=[imm(0x13, 0, 0, 0, 0)] * 80, base=0x100)[0]["instructions"]
        self.assertEqual((len(got), got[0]["pc"], got[-1]["pc"]), (64, 0x100, 0x100 + 4 * 63))

    def test_reset_keeps_the_breakpoints(self):
        got = self.script(op("break", address=LOOP), op("watch", address=RAM), op("run"), op("step"), op("reset"), op("history"),
                          op("memory", address=RAM, size=1), op("registers"), op("run"), op("step"))
        self.assertEqual(got[4], {"pc": 0, "halt": None, "retirements": 0})
        self.assertEqual((got[5], got[6]["bytes"], got[7]["registers"]), ({"commits": []}, [None], [0] * 32))
        self.assertEqual((got[8]["reason"], got[8]["retirements"], got[9]["reason"]), ("breakpoint", 2, "watchpoint"))

    def test_the_step_budget_covers_the_whole_session(self):
        session = Session(image([jump(0, 0)]), 0, PROFILE, {}, {})
        self.assertEqual(session.budget, 1_000_000)
        session.budget = 5
        self.assertEqual(session.command(op("run", limit=3))["reason"], "budget")
        session.command(op("reset"))
        self.assertEqual(session.command(op("run", limit=2))["retirements"], 2)
        with self.assertRaisesRegex(ValueError, "cumulative step budget"):
            session.command(op("step"))

    def test_another_machine(self):
        made = []

        def factory(words, base):
            made.append((list(words), base))
            return Machine(words, WordBus(PROFILE), base)
        words = program()
        plain = {"memory_map": []}                                                          # no boot loader: nothing is cleared
        got = execute(image(words), 0x40, plain, {}, {}, [op("run"), op("reset"), op("step"), op("regions")], factory)
        self.assertEqual(made, [(words, 0x40)] * 2)
        self.assertEqual((got[0]["halt"], got[2]["pc"], got[3]["regions"]), ((9, 0x40 + END, 0), 0x44, []))

    def test_script_errors_name_the_command(self):
        for commands in (None, {}, "run", [], [op("step")] * 257):
            with self.assertRaisesRegex(ValueError, "1..256 commands"):
                execute(image(program()), 0, PROFILE, {}, {}, commands)
        self.assertEqual(len(self.script(*[op("step")] * 256)), 256)
        for command in ("run", {}, {"op": 1}, ["op"]):
            with self.assertRaisesRegex(ValueError, "invalid debug command at index 1"):
                execute(image(program()), 0, PROFILE, {}, {}, [op("step"), command])
        self.refuse("debug command 1: unsupported debug operation: jump", op("step"), op("jump"))
        self.refuse("debug command 0: 'address'", op("break"))
        self.refuse("debug command 0: 'size'", op("memory", address=RAM))


class ListingTests(unittest.TestCase):
    def test_symbols(self):
        text = "00000000 T _start\n00000008 t loop\n10000000 D counter\n10000004 b total\n         U memset\n\n00000008 t loop\n"
        self.assertEqual(code_symbols(text), {"_start": 0, "loop": 8})
        with self.assertRaisesRegex(ValueError, "ambiguous code symbol: loop"):
            code_symbols("00000008 t loop\n0000000c t loop\n")
        with self.assertRaisesRegex(ValueError, "expected integer"):
            code_symbols("100000000 T far\n")

    def test_listing(self):
        words = program()
        rows = [f"{0x100 + 4 * i:8x}:\t{word:08x}          \tword {i}  " for i, word in enumerate(words)]
        text = "firmware.elf:     file format elf32-littleriscv\n\n00000100 <_start>:\n" + "\n".join(rows)
        self.assertEqual(code_listing(text, image(words), 0x100), {0x100 + 4 * i: f"word {i}" for i in range(7)})
        end = f"{0x11c:8x}:\t00000000\tzero"
        between = f"{0x102:8x}:\t{int.from_bytes(image(words)[2:6], 'little'):08x}\tbytes of two instructions"
        for bad in (rows[0].replace("100:", "0fc:"), end.replace("11c:", "0fc:"), rows[0].replace("100:", "104:"), end, between,
                    rows[0] + "\n" + rows[0]):
            with self.assertRaisesRegex(ValueError, "differs from the firmware"):
                code_listing(bad, image(words), 0x100)
        with self.assertRaisesRegex(ValueError, "no RV32 instruction rows"):
            code_listing("00000100 <_start>:\n", image(words), 0x100)


if __name__ == "__main__":
    unittest.main()
