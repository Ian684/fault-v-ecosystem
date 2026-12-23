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
  "runtime_tasks": 1024,
  "runtime_dots": 692,
  "model_integration_receipt": "k8-scenario-b-audit-20261207T033622Z-0be05637",
  "workload_integration_receipt": "k8-scenario-c-audit-20261204T125335Z-43cc6499",
  "full_models": 2,
  "model_boots": 4,
  "joint_inputs": 256,
  "non_ai_dispatches": 1024,
  "runtime_cycles": 8297196,
  "compiler": {
    "receipts": {
      "engine": "v1-timed-rtl-20261222T222454Z-73c72555",
      "proof": "prove-v2-20261223T100411Z-535533c4"
    },
    "bearing_cycles": 1102539,
    "speech_cycles": 8118907,
    "speech_before": 130766632,
    "speech_faster": "16.1",
    "speech_seconds": "0.325",
    "proof_records": 12,
    "proof_flips": 160,
    "proof_differs": 124,
    "proof_undecided": 20,
    "proof_unaffected": 16
  },
  "v2": {
    "receipts": {
      "v2_board": "k7-v2-board-20261223T105430Z-f9d0459b",
      "g8": "k8-g8-board-audit-20261207T035848Z-d94c4f0d",
      "g10": "k8-g10-board-audit-20261212T145559Z-e9875c7f",
      "g10b": "k8-g10b-board-audit-20261221T130748Z-0c4e47f1",
      "g10b_accuracy": "k5-g10b-accuracy-20261221T123512Z-29503649"
    },
    "v2_cases": "17\uff0f17",
    "g8_windows": 12000,
    "g8_minutes": 30,
    "g8_mismatches": 0,
    "g10_hops": 39936,
    "g10_ratio": "1.096",
    "g10_r03": "\u4e0d\u6210\u7acb",
    "ecg_windows": 274750,
    "ecg_records": 2198,
    "ecg_mismatches": 0,
    "ecg_accuracy": "67.7%",
    "ecg_reuse": "18.7",
    "ecg_r": "\u6210\u7acb",
    "ecg_joint": "0.841",
    "ecg_j": "\u4e0d\u6210\u7acb",
    "ecg_hyp": "0\uff0f392"
  }
};
