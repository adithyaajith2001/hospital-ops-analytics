#!/usr/bin/env python3
"""Unit 3 (MapReduce): reducer. Input sorted by key (shuffle & sort). Output: line, count, mean LOS, long-stay rate."""
import sys

def emit(k, n, s, long_):
    print(f"{k}\t{n}\t{s / n:.2f}\t{long_ / n:.3f}")

key, n, total, long_ = None, 0, 0.0, 0
for rec in sys.stdin:
    k, v = rec.rstrip("\n").split("\t")
    v = float(v)
    if key is not None and k != key:
        emit(key, n, total, long_); n, total, long_ = 0, 0.0, 0
    key = k; n += 1; total += v; long_ += v >= 7
if key is not None:
    emit(key, n, total, long_)
