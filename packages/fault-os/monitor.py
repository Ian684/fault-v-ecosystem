"""Read a completed FaultOS verification receipt and its captured RTL observables."""


def inspect(receipt, view):
    if (receipt.get("exit") != 0 or not receipt.get("run_id", "").startswith("k4-os-v1-")
            or not receipt.get("rtl_observations")):
        raise ValueError("FaultOS monitor requires a completed v1 run receipt")
    boots = receipt["rtl_observations"]
    info = {"run_id": receipt["run_id"], "hardware_commit": receipt["hardware_commit"],
            "contract_sha256": receipt["contract_sha256"], "policy": receipt["policy"],
            "source": "recorded_v1_rtl"}
    if view == "status":
        return {**info, "state": "completed", "scope": receipt["scope"],
                "retirements_by_boot": [boot["retirements"] for boot in boots],
                "kernel_cycles": receipt.get("kernel_cycles"), "uart_by_boot": [boot["uart"] for boot in boots]}
    if view == "memory":
        sizes = receipt["elf_sections"]
        return {**info, "code_bytes": sizes[".text"], "initialized_data_bytes": sizes.get(".data", 0),
                "zeroed_data_bytes": sizes.get(".bss", 0),
                "faultsim_stack_write_depth_bytes": receipt["stack_write_depth"]}
    traffic = [{"dma_transactions": len(boot["dma"]), "dot4_transactions": len(boot["accelerator"])} for boot in boots]
    result = {**info, "traffic_by_boot": traffic}
    if "standalone_inputs" in receipt:
        joint = receipt["joint_inputs_per_model"]
        result["classifier_tasks"] = [{"task": name, "standalone_inputs": single, "joint_inputs": count}
                                      for name, single, count in zip(("speech", "bearing"),
                                                                     receipt["standalone_inputs"],
                                                                     [joint, joint] if isinstance(joint, int) else joint,
                                                                     strict=True)]
        result["non_ai_dispatches_per_boot"] = receipt["checked_non_ai_dispatches"]
    elif "checked_dispatches_per_boot" in receipt:
        result["checked_dispatches_per_boot"] = receipt["checked_dispatches_per_boot"]
    return result
