"""Use temporary in-memory copies. Semantic controls bypass only the manifest check."""
import json
import re


def controls(audit, files):
    rejected = {}
    P = audit.P
    report = "metrics/sta_max_checks.rpt"
    sdc = "sdc/constraints_reviewed.sdc"
    bad = f"metrics/{P['tag']}_lvs_bad.json"
    fill = "fill/sliding_density.json"
    for name, path, check, reason in (
        ("slack", report, lambda f: audit.checks(f[report].decode(), "max_tt_025C_1v80", P["period_ns"]),
         "slack arithmetic"),
        ("LVS", bad, audit.physical, "LVS total"),
        ("density", fill, audit.physical, "density failures"),
        ("hash", report, audit.verify_files, "hash " + report),
        ("clock", sdc, lambda f: audit.clock(f[sdc].decode()), "clock period"),
    ):
        check(files)
        copy = files.copy()
        if name == "hash":
            copy[path] += b" "
        elif name == "slack":
            copy[path] = re.sub(rb"([-\d.]+)( +slack)", lambda m: b"%.6f" % (float(m[1]) + .4) + m[2], copy[path], count=1)
        elif name == "clock":
            period = f"{P['period_ns']:.1f}".encode()
            copy[path] = copy[path].replace(period, f"{P['period_ns'] + 1:.1f}".encode(), 1)
        else:
            data = json.loads(copy[path])
            if name == "density":
                data["layers"]["FOM"]["windows"][0]["density"] = .1
            else:
                data["design__lvs_net_difference__count"] -= 1
            copy[path] = json.dumps(data).encode()
        try:
            check(copy)
        except ValueError as error:
            if str(error) != reason:
                raise
            rejected[name] = reason
        else:
            raise AssertionError("survived: " + name)
    return rejected


if __name__ == "__main__":
    import audit_g9_signoff as audit
    print(json.dumps(controls(audit, audit.inputs())))
