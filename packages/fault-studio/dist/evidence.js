window.FAULT_V_DEMO = {
  "wave": "k1-soc-20261204T101942Z-91c33122",
  "target": "fv1-asic-core",
  "hardware": "78ac5dafed39086dcfbdd36641ed08dff7d4b1d8",
  "wave_hash": "8bb7a122f59ea4f27f09a37ec5e9cb1ee229b5a78862bfafd39fb30eadc06b41",
  "boots": 2,
  "snapshot": {
    "time_unit": "fs",
    "tick_fs": 1000,
    "last_time_fs": 150192820000000,
    "signal_widths": {
      "tb_soc_dma.running": 1,
      "tb_soc_dma.boot_error": 1,
      "tb_soc_dma.gpio_out": 4,
      "tb_soc_dma.debug_status": 32
    },
    "changes": [
      {
        "time_fs": 0,
        "signal": "tb_soc_dma.gpio_out",
        "value": "xxxx"
      },
      {
        "time_fs": 0,
        "signal": "tb_soc_dma.debug_status",
        "value": "0000000000000000000xxxx000000xxx"
      },
      {
        "time_fs": 0,
        "signal": "tb_soc_dma.running",
        "value": "x"
      },
      {
        "time_fs": 0,
        "signal": "tb_soc_dma.boot_error",
        "value": "x"
      },
      {
        "time_fs": 20000000,
        "signal": "tb_soc_dma.gpio_out",
        "value": "0000"
      },
      {
        "time_fs": 20000000,
        "signal": "tb_soc_dma.debug_status",
        "value": "00000000000000000000000000000000"
      },
      {
        "time_fs": 20000000,
        "signal": "tb_soc_dma.running",
        "value": "0"
      },
      {
        "time_fs": 20000000,
        "signal": "tb_soc_dma.boot_error",
        "value": "0"
      },
      {
        "time_fs": 49819660000000,
        "signal": "tb_soc_dma.boot_error",
        "value": "1"
      },
      {
        "time_fs": 50070380000000,
        "signal": "tb_soc_dma.boot_error",
        "value": "0"
      },
      {
        "time_fs": 99964980000000,
        "signal": "tb_soc_dma.running",
        "value": "1"
      },
      {
        "time_fs": 99999460000000,
        "signal": "tb_soc_dma.gpio_out",
        "value": "0101"
      },
      {
        "time_fs": 100001540000000,
        "signal": "tb_soc_dma.debug_status",
        "value": "00000000000000000000000000000001"
      },
      {
        "time_fs": 100001780000000,
        "signal": "tb_soc_dma.debug_status",
        "value": "00000000000000000001001000000101"
      },
      {
        "time_fs": 100178220000000,
        "signal": "tb_soc_dma.gpio_out",
        "value": "0000"
      },
      {
        "time_fs": 100178220000000,
        "signal": "tb_soc_dma.debug_status",
        "value": "00000000000000000000000000000000"
      },
      {
        "time_fs": 100178220000000,
        "signal": "tb_soc_dma.running",
        "value": "0"
      },
      {
        "time_fs": 150156020000000,
        "signal": "tb_soc_dma.running",
        "value": "1"
      },
      {
        "time_fs": 150190500000000,
        "signal": "tb_soc_dma.gpio_out",
        "value": "0101"
      },
      {
        "time_fs": 150192580000000,
        "signal": "tb_soc_dma.debug_status",
        "value": "00000000000000000000000000000001"
      },
      {
        "time_fs": 150192820000000,
        "signal": "tb_soc_dma.debug_status",
        "value": "00000000000000000001001000000101"
      }
    ],
    "omitted_changes": 0,
    "dump_controls": []
  },
  "runtime_receipt": "k4-os-v1-20261204T100346Z-5c0809f7",
  "compile_receipt": "k3-cc-native-v1-20261204T094743Z-c9345544",
  "runtime_tasks": 1024,
  "runtime_dots": 692,
  "model_integration_receipt": "k8-scenario-b-audit-20261207T033622Z-0be05637",
  "workload_integration_receipt": "k8-scenario-c-audit-20261204T125335Z-43cc6499",
  "full_models": 2,
  "model_boots": 4,
  "joint_inputs": 256,
  "non_ai_dispatches": 1024,
  "runtime_cycles": 8297196,
  "compile_cycles": 9733378
};
