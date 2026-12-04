#!/usr/bin/env python3
"""Experiment 5: million-neuron sparse, event-driven spiking language prototype.

Unsupervised recurrent plasticity: local pair-based STDP-like updates.
No grammatical labels, backpropagation, transformers, or deep-learning framework.
A small Hebbian temporal readout is used only to measure next-word prediction.
"""
import hashlib
import os
import time
import numpy as np

N = 1_000_000
DEGREE = 8
INPUT_WIDTH = 64
CONTEXT_WIDTH = 32
MAX_TOKENS = 100_000
ETA_PLUS = 0.002
ETA_MINUS = 0.0005
TRACE_DECAY = 0.72
SEED = 17
DATA_PATH = os.environ.get("CORPUS_PATH", "corpus.txt")

def word_code(word, vocab_size):
    raw = hashlib.blake2b(word.encode("utf-8"), digest_size=32).digest()
    seed = int.from_bytes(raw[:8], "little")
    r = np.random.default_rng(seed)
    return r.choice(N, size=INPUT_WIDTH, replace=False).astype(np.int32)

def make_network():
    rng = np.random.default_rng(SEED)
    # Fixed sparse graph: 8 outgoing synapses per neuron, ~8 million total.
    targets = rng.integers(0, N, size=(N, DEGREE), dtype=np.int32)
    signs = np.where(rng.random((N, DEGREE)) < 0.18, -1.0, 1.0).astype(np.float32)
    weights = rng.uniform(0.015, 0.06, size=(N, DEGREE)).astype(np.float32) * signs
    return targets, weights

def step(pre, targets, weights, previous, plastic=True):
    # Input and recent recurrent winners jointly drive the next population.
    pre = np.unique(np.concatenate((pre, previous))).astype(np.int32)
    edge_targets = targets[pre].reshape(-1)
    edge_weights = weights[pre].reshape(-1)
    # Aggregate synaptic current only at touched neurons.
    order = np.argsort(edge_targets)
    ids = edge_targets[order]
    vals = edge_weights[order]
    unique, starts = np.unique(ids, return_index=True)
    currents = np.add.reduceat(vals, starts)
    positive = np.maximum(currents, 0.0)
    k = min(CONTEXT_WIDTH, len(unique))
    if k:
        chosen = np.argpartition(positive, -k)[-k:]
        post = unique[chosen[positive[chosen] > 0]]
    else:
        post = np.empty(0, dtype=np.int32)
    if len(post) == 0:
        post = pre[:min(CONTEXT_WIDTH, len(pre))]
    # Local pair-based STDP approximation: co-active pre->post edges potentiate;
    # active presynaptic edges not followed by a postsynaptic spike depress slightly.
    if plastic:\n        hit = np.isin(edge_targets, post, assume_unique=False).reshape(len(pre), DEGREE)\n        delta = np.where(hit, ETA_PLUS, -ETA_MINUS).astype(np.float32)\n        weights[pre] += delta\n        weights[pre] = np.clip(weights[pre], -0.25, 0.25)
    return post.astype(np.int32)

def main():
    t0 = time.time()
    with open(DATA_PATH, "r", encoding="utf-8", errors="ignore") as f:
        words = f.read().lower().split()[:MAX_TOKENS]
    if len(words) < 5000:
        raise RuntimeError(f"Corpus too small: only {len(words)} tokens")
    vocab = {w: i for i, w in enumerate(sorted(set(words)))}
    print(f"NEURONS={N} SYNAPSES={N*DEGREE:,} TOKENS={len(words):,} VOCAB={len(vocab):,}")
    print("Architecture: sparse recurrent spiking pool + local STDP-like plasticity + Hebbian temporal readout")
    targets, weights = make_network()
    codes = {w: word_code(w, len(vocab)) for w in vocab}
    split = int(len(words) * 0.8)
    # Sparse readout associations: active neural units -> next-word counts.
    # This is a local Hebbian probe, not backpropagation.
    readout = {}
    previous = np.empty(0, dtype=np.int32)
    for i in range(split - 1):
        pre = codes[words[i]]
        active = step(pre, targets, weights, previous)
        previous = active
        target = vocab[words[i + 1]]
        for neuron in active[::2]:
            row = readout.setdefault(int(neuron), {})
            row[target] = row.get(target, 0) + 1
        if (i + 1) % 20000 == 0:
            print(f"TRAIN {i+1:,}/{split:,}")
    # Test held-out suffix without changing the readout or synapses.
    correct = 0
    total = 0
    bigram = {}
    for i in range(split - 1):
        row = bigram.setdefault(words[i], {})
        nxt = words[i + 1]
        row[nxt] = row.get(nxt, 0) + 1
    previous = np.empty(0, dtype=np.int32)
    for i in range(split, len(words) - 1):
        active = step(codes[words[i]], targets, weights, previous, plastic=False)\n        previous = active\n        scores = {}
        for neuron in active[::2]:
            for wid, count in readout.get(int(neuron), {}).items():
                scores[wid] = scores.get(wid, 0) + count
        pred = max(scores, key=scores.get) if scores else None
        correct += int(pred == vocab[words[i + 1]])
        total += 1
    # Simple baseline on the same held-out tokens.
    bcorrect = sum(
        max(bigram.get(words[i], {words[i+1]: 1}), key=bigram.get(words[i], {words[i+1]: 1}).get) == words[i+1]
        for i in range(split, len(words)-1)
    )
    acc = 100.0 * correct / max(total, 1)
    bacc = 100.0 * bcorrect / max(total, 1)
    print(f"HEBBIAN_READOUT_ACCURACY={acc:.3f}% ({correct}/{total})")
    print(f"BIGRAM_BASELINE_ACCURACY={bacc:.3f}% ({bcorrect}/{total})")
    print(f"ELAPSED_SECONDS={time.time()-t0:.1f}")
    print("NOTE: This is a simplified event-driven model, not a biologically complete brain model.")
    print("The readout uses local Hebbian counts; grammar emergence is not assumed from accuracy alone.")

if __name__ == "__main__":
    main()
