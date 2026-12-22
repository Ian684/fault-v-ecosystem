import unittest
from unittest import mock

import audit_g9_signoff as audit


def path(kind, arrival, required, slack, edge=40):
    return f"""Startpoint: a
Endpoint: b
Path Type: {kind}
0.0 clock core_clk (rise edge)
{arrival} data arrival time
{edge} clock core_clk (rise edge)
{required} data required time
{slack} slack ({"MET" if slack >= 0 else "VIOLATED"})
"""


class SignoffTests(unittest.TestCase):
    def test_paths(self):
        setup = path("max", 42, 40, -2)
        result = audit.paths(setup * 2 + path("max", 35, 40, 5), "max", 40)
        self.assertEqual(result, dict(paths=3, ws_ns=-2, violating_endpoints=1))
        self.assertEqual(audit.paths(path("min", 2, 1, 1, 0), "min", 40)["ws_ns"], 1)
        for bad in ("", path("max", 35, 40, 4), path("max", 35, 40, 5, 41)):
            with self.assertRaises(ValueError):
                audit.paths(bad, "max", 40)

    def test_checks(self):
        report = """=== nom Corner ===
""" + path("max", 35, 40, 5) + """report_checks --slack_max -0.01
No paths found.
report_check_types -max_slew -max_cap -max_fanout -violators
report_parasitic_annotation
max slew violation count 0
max cap violation count 0
max fanout violation count 0
"""
        self.assertEqual(audit.checks(report, "nom", 40)[0], 5)
        for label in ("slew", "cap", "fanout"):
            with self.assertRaises(ValueError):
                audit.checks(report.replace(label + " violation count 0", label + " violation count 1"), "nom", 40)

    def test_clock(self):
        sdc = "create_clock -name core_clk -period 40.0 [get_ports clk]\n"
        self.assertEqual(audit.clock(sdc), 40)
        for bad in (sdc * 2, sdc.replace("40", "50"), "#" + sdc):
            with self.assertRaises(ValueError):
                audit.clock(bad)

    def test_lvs(self):
        data = {"design__lvs_" + k + "__count": v for k, v in
                dict(device_difference=1, net_difference=2, property_fail=0, unmatched_device=0,
                     unmatched_net=3, unmatched_pin=4, error=10).items()}
        self.assertEqual(audit.lvs(data, 10)["total"], 10)
        data["design__lvs_unmatched_net__count"] = 1
        with self.assertRaises(ValueError):
            audit.lvs(data, 10)

    def test_density(self):
        windows = [dict(x_um=x*70, y_um=y*70, density=.5) for x in range(29) for y in range(43)]
        layers = {k: dict(windows=windows, limits=[None, None] if k == "POLY" else [.4, .5],
                          failed_windows=0, window_min=.5, window_max=.5)
                  for k in "FOM LI POLY MET1 MET2 MET3 MET4 MET5".split()}
        data = dict(layers=layers, window_um=700, step_um=70, die_um=[2644, 3607], windows_per_layer=1247)
        self.assertIsNone(audit.density(data)["POLY"]["failed"])
        windows[0]["density"] = .6
        with self.assertRaisesRegex(ValueError, "density failures"):
            audit.density(data)
        windows[0] = windows[1]
        with self.assertRaisesRegex(ValueError, "coverage"):
            audit.density(data)


class NextRunTests(unittest.TestCase):
    """Parts that the H2C sign-off needs beyond G9 so2."""

    def test_ir_drop_accepts_either_net_as_the_worst(self):
        def metrics(vpwr, vgnd, tool):
            corner = "__corner:nom_tt_025C_1v80"
            return {"design_powergrid__drop__worst__net:VPWR" + corner: vpwr,
                    "design_powergrid__drop__worst__net:VGND" + corner: vgnd,
                    "design_powergrid__drop__worst": max(vpwr, vgnd), "ir__drop__worst": tool}
        audit.ir_drop(metrics(.000584615, .00048292, .000585))                       # G9 so2, VPWR worst
        h2c = metrics(.000575548, .000580942, .000576)                               # H2C so1, VGND worst
        with mock.patch.dict(audit.P, ir_mV=.581):
            self.assertEqual(audit.ir_drop(h2c)["VGND"], .000580942)
            with self.assertRaisesRegex(ValueError, "IR"):
                audit.ir_drop(h2c | {"ir__drop__worst": .000581})
        with mock.patch.dict(audit.P, ir_mV=.576), self.assertRaisesRegex(ValueError, "IR"):
            audit.ir_drop(h2c)                                                       # VPWR alone understates the claim

    def test_pvt(self):
        line = "PV pvt={} rc={} setup_ws={} setup_tns={} hold_ws=0.1000 hold_tns=0.0000 slew_vio=0 cap_vio=0\n"
        log = "".join(line.format(p, r, *(("-1.5", "-9.0") if p == "ss" else ("8.0", "0.0")))
                      for p in ("tt", "ss", "ff") for r in audit.CORNERS) + "PV_DONE\n"
        rows = audit.pvt(log)
        self.assertEqual({p for (p, _), row in rows.items() if not row["timing_met"]}, {"ss"})
        first = log.splitlines(True)[0]
        for bad in (log.replace(first, ""), log + first, first + log, log.replace("PV_DONE", ""),
                    log.replace("setup_ws=-1.5", "setup_ws=1.5"), log.replace("setup_tns=-9.0", "setup_tns=0.0")):
            with self.assertRaises(ValueError):
                audit.pvt(bad)

    def test_h2c_sources_must_match_the_h2t_target(self):
        names = "rtl/h2t/fv2_soc.sv\nasic/h2c/rtl/fault_v_h2c_top.sv\n"

        def show(commit, path, changed=None):
            if path.endswith("sources.txt"):
                return names.encode()
            return (path + (" changed" if commit == "chip" and changed and path.endswith(changed) else "")).encode()
        with mock.patch.object(audit, "show", show):
            self.assertEqual(len(audit.h2t_sources("chip")["sha256"]), 2)
        with mock.patch.object(audit, "show", lambda c, p: show(c, p, "fv2_soc.sv")), \
                self.assertRaisesRegex(ValueError, "fv2_soc.sv"):
            audit.h2t_sources("chip")


class ProfileTests(unittest.TestCase):
    def test_h2c_waits_for_the_freeze(self):
        with self.assertRaisesRegex(ValueError, "waits for the hardware freeze.*meta_sha.*setup_ns"):
            audit.use("h2c")
        self.assertIs(audit.P, audit.PROFILES["g9-so2"])

    def test_every_profile_has_every_field(self):
        fields = set(audit.PROFILES["g9-so2"])
        for name, profile in audit.PROFILES.items():
            self.assertEqual(set(profile), fields, name)
            self.assertEqual(set(profile["report_sha"]), {(c, k) for c in audit.CORNERS for k in ("max", "min")})

    def test_use_switches_the_profile(self):
        self.assertIs(audit.use("g9-so2"), audit.P)
        with self.assertRaises(KeyError):
            audit.use("unknown")

