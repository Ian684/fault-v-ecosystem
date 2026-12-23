"""Trains the bearing alarm of this folder and writes network.onnx and windows.npz.

The vibration is synthetic, so the files can be shared and the signal is known: a turning shaft, noise, and for a damaged
bearing one short ringing for each ball that passes the damage. It shows the way from training to hardware. It is no proof
that the network finds damage in a real machine; train with recordings of your own machine for that.

  python train.py            needs torch, numpy and onnx; about one minute
"""
from pathlib import Path

import numpy as np

RATE, WINDOW = 16000, 1024                                 # samples per second; 64 ms
CLASSES = ("normal", "outer_race", "inner_race")
PASSES = {"outer_race": 3.58, "inner_race": 5.42}          # balls that pass the damage in one turn (6205 bearing)


def vibration(kind, samples, rng):
    """One recording of a machine: acceleration in g."""
    time = np.arange(samples) / RATE
    turns = rng.uniform(24, 31)                            # turns per second
    signal = sum(rng.uniform(0.02, 0.1) * np.sin(2 * np.pi * (order * turns * time + rng.random())) for order in (1, 2, 3))
    noise = rng.normal(0, rng.uniform(0.03, 0.08), samples)
    signal = signal + noise + 0.5 * np.roll(noise, 1)
    if kind != "normal":
        ring = np.arange(160) / RATE
        ring = np.exp(-ring * rng.uniform(700, 1100)) * np.sin(2 * np.pi * rng.uniform(2700, 3500) * ring)
        hits = np.zeros(samples)
        at = rng.random() / (turns * PASSES[kind])
        while at < samples / RATE:
            size = rng.uniform(0.25, 0.6) * rng.uniform(0.8, 1.2)
            if kind == "inner_race":                       # the damage turns with the shaft, in and out of the load
                size *= 0.35 + 0.65 * (0.5 + 0.5 * np.cos(2 * np.pi * turns * at)) ** 2 * 1.4
            hits[int(at * RATE)] += size
            at += rng.normal(1, 0.01) / (turns * PASSES[kind])
        signal = signal + np.convolve(hits, ring)[:samples]
    return signal


def windows(count, rng):
    labels = rng.integers(0, len(CLASSES), count)
    return np.stack([vibration(CLASSES[label], WINDOW, rng) for label in labels]).astype(np.float32), labels


def main():
    import torch
    from torch import nn
    torch.manual_seed(1)
    rng = np.random.default_rng(1)
    net = nn.Sequential(
        nn.ConstantPad1d((8, 0), 0.0), nn.Conv1d(1, 8, 16, stride=8, bias=False), nn.BatchNorm1d(8), nn.ReLU(),
        nn.Conv1d(8, 16, 4, stride=4, bias=False), nn.BatchNorm1d(16), nn.ReLU(),
        nn.ConstantPad1d((2, 0), 0.0), nn.Conv1d(16, 16, 4, stride=2, bias=False), nn.BatchNorm1d(16), nn.ReLU(),
        nn.Flatten(), nn.Dropout(0.2), nn.Linear(16 * 16, 16), nn.ReLU(), nn.Linear(16, len(CLASSES)))
    x, y = windows(12000, rng)
    x, y = torch.from_numpy(x)[:, None], torch.from_numpy(y)
    rounds, size = 14, 128
    optimizer = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=0.02)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, 1e-2, total_steps=rounds * -(-len(x) // size))
    for turn in range(rounds):
        net.train()
        for part in torch.randperm(len(x)).split(size):
            loss = nn.functional.cross_entropy(net(x[part]), y[part])
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            schedule.step()
        print(f"round {turn + 1}: loss {loss.item():.3f}")
    net.eval()
    x, y = windows(3000, np.random.default_rng(2))
    with torch.no_grad():
        print(f"correct on new windows: {(net(torch.from_numpy(x)[:, None]).argmax(1).numpy() == y).mean():.1%}")
    here = Path(__file__).parent
    torch.onnx.export(net, (torch.zeros(1, 1, WINDOW),), str(here / "network.onnx"), dynamo=False,
                      input_names=["vibration"], output_names=["score"])
    x, y = windows(96, np.random.default_rng(3))
    np.savez_compressed(here / "windows.npz", x=x.astype(np.float16), y=y.astype(np.uint8))


if __name__ == "__main__":
    main()
