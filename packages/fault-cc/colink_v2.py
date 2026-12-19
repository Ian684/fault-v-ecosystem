"""Place several models in one 2.0 memory image with the bound fv2c, unchanged (INT04, ADR 0043).

fv2c.compile_model places one model's blobs first-fit into DMEM [0, limit) and the scratchpad [4096, 5120). This
module runs the bound compiler (loaded from its manifest-checked file) once per model, starting each model's
Layout where the previous models' placement ended, so the blobs are disjoint by construction. It then checks the
disjointness again from the blob lists, merges the images and renames each header's symbols (FV2_ -> FVA_, FVB_,
...; fv2_ -> fva_, ...) so the firmware can include all of them. Nothing in a model's compiled values changes:
the configuration lists and blobs are the compiler's own, only at other addresses.
"""
import importlib.util
from pathlib import Path


def load_compiler(path):
    spec = importlib.util.spec_from_file_location(f"fv2c_bound_{abs(hash(str(path)))}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compile_many(fv2c, models, fw_bytes):
    """models: [(name, model_json, hop)]. Returns ([(info, header_text)], dmem_words, scratch_words, placement)."""
    base_layout = fv2c.Layout
    free = None
    results, memory, placement = [], {}, []
    try:
        for index, (name, model, hop) in enumerate(models):
            start = None if free is None else [list(r) for r in free]

            class Placed(base_layout):
                last = None

                def __init__(self, dmem_limit):
                    super().__init__(dmem_limit)
                    if start is not None:
                        self.regions = [list(r) for r in start]

                def place(self):
                    super().place()
                    Placed.last = self

            fv2c.Layout = Placed
            info, mem = fv2c.compile_model(model, hop, fw_bytes=fw_bytes)
            free = [list(r) for r in Placed.last.regions]
            for blob in info["blobs"]:
                span = (blob["word"], blob["word"] + blob["words"])
                for other in placement:
                    if span[0] < other["end"] and other["start"] < span[1]:
                        raise ValueError(f"{name}.{blob['name']} overlaps {other['model']}.{other['blob']}")
                placement.append({"model": name, "blob": blob["name"], "start": span[0], "end": span[1],
                                  "region": blob["region"]})
            for address, word in mem.items():
                if address in memory:
                    raise ValueError(f"{name}: word {address} already holds another model's data")
                memory[address] = word
            letter = chr(ord("A") + index)
            text = fv2c.header(info, name).replace("FV2_", f"FV{letter}_").replace("fv2_", f"fv{letter.lower()}_")
            results.append((info, text))
    finally:
        fv2c.Layout = base_layout
    dmem = [memory.get(i, 0) for i in range(fv2c.DMEM_WORDS)]
    scratch = [memory.get(fv2c.DMEM_WORDS + i, 0) for i in range(fv2c.SCR_WORDS)]
    return results, dmem, scratch, placement


if __name__ == "__main__":
    raise SystemExit("library module")
