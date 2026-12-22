import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_h2c_signoff as audit


def setUpModule():
    unittest.enterModuleContext(mock.patch.object(audit.g9, "P", audit.PROFILE))


def has_receipts():
    call = ["git", "-C", audit.HARDWARE, "cat-file", "-e", f"{audit.PIN}:{audit.RUNS}{audit.SIGNOFF}/meta.json"]
    return Path(audit.HARDWARE).is_dir() and subprocess.run(call, capture_output=True).returncode == 0


class H2cSignoffAudit(unittest.TestCase):
    def test_ports_of_a_module_header(self):
        text = f"""module other(input logic x); endmodule
module {audit.TOP} #(parameter integer A=217, B=2)(
 input logic clk,reset_n, // comment, with a comma
 input logic [1:0] gpio_in,
 output logic uart_tx,running,
 output logic [31:0] pc, input logic wbs_cyc_i=0, wbs_stb_i=0,
 output logic last
);
 output_like_word u(.a(clk));
endmodule"""
        self.assertEqual(audit.ports(text), dict(input={"clk", "reset_n", "gpio_in", "wbs_cyc_i", "wbs_stb_i"},
                                                 output={"uart_tx", "running", "pc", "last"}))

    @unittest.skipUnless(has_receipts() and importlib.util.find_spec("numpy") and audit.STREAM.is_file(), "needs the hardware repository and its data")
    def test_every_changed_receipt_is_refused(self):
        # Without the files from WSL. The audit itself also runs the controls of those two checks.
        every, audit.CONTROLS = audit.CONTROLS, [c for c in audit.CONTROLS if c[0] not in ("netlist", "interlayer")]
        self.addCleanup(setattr, audit, "CONTROLS", every)
        refused = audit.controls(audit.receipts(), audit.pinned_rtl(), None)
        self.assertEqual(len(refused), len(every) - 4)

    @unittest.skipUnless(has_receipts(), "needs the hardware repository")
    def test_a_control_that_is_accepted_or_refused_for_another_reason_is_an_error(self):
        runs = audit.receipts()
        self.addCleanup(setattr, audit, "CONTROLS", audit.CONTROLS)
        audit.CONTROLS = [("layout", (audit.SIGNOFF,), "sdc/timing_extra.tcl", "source ", "#source ", "x")]
        with self.assertRaisesRegex(ValueError, "was accepted"):
            audit.controls(runs, None, None)
        audit.CONTROLS = [("manifest", (audit.SIGNOFF,), "sdc/timing_extra.tcl", "source ", "#source ", "LVS")]
        with self.assertRaisesRegex(ValueError, "another reason"):
            audit.controls(runs, None, None)

    @unittest.skipUnless(has_receipts(), "needs the hardware repository")
    def test_an_easier_deck_or_an_old_report_is_refused(self):
        files = audit.receipts()[audit.SIGNOFF]
        big = audit.large(files)
        old = '$thr = "2"\nwidth(li, 0.17)\nspace(li, 0.17)\n'
        new = '$thr ||= "2"\nwidth(li, 0.17)\n' + "\n".join(line[2:] for line in audit.DECK_CHANGE[2:]) + "\nspace(li, 0.17)\n"
        final, canonical, filled, report = (f"fill/{name}" for name in (
            "final_fill/fill_repaired.gds.gz", "final_fill/canonical_fill.gds.gz", "final_fill/filled.gds.gz", "reports/fill_beol.rdb"))

        def archive(deck=new, items="<item/>", canonical_sha="c" * 64, **times):
            return dict(decks=[old, deck], earlier_report=f"<report-database><items>{items}</items></report-database>",
                        composite=dict(base_sha256=big[f"gds/{audit.TOP}.gds"], fill_sha256="c" * 64, composite_sha256=big[filled]),
                        sha256={final: audit.json.loads(files["fill/density_repair.json"])["output_fill_sha256"], canonical: canonical_sha,
                                filled: big[filled], report: big[report]},
                        time=dict(deck=1, earlier_report=2) | {final: 3, canonical: 4, filled: 5, report: times.get("report", 6)})
        self.assertEqual(audit.interlayer(files, archive())["markers_before_the_repair"], 1)
        for changed, reason in (
                (dict(deck=new.replace("width(li, 0.17)", "width(li, 0.15)")), "the DRC deck differs"),
                (dict(deck=new.replace("space(li, 0.17)\n", "")), "the DRC deck differs"),
                (dict(report=4), "older than the filled layout"),
                (dict(items=""), "no earlier failure"),
                (dict(canonical_sha="d" * 64), "made of other parts")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                audit.interlayer(files, archive(**changed))


if __name__ == "__main__":
    unittest.main()
