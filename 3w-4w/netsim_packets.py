#!/usr/bin/env python3
"""Add flying packet tokens to a mpquic-sched-lab NetSimulyzer JSON (post-processing).

NetSimulyzer has no packet animation. mpquic-sched-lab --netsim writes sampled router
transmissions to netsim-tx.csv (one per router device per --netsimInterval, every one while
the path is cut):
  router A of path k (node 2+2k): data leaving on the bottleneck (path color)
  router B of path k (node 3+2k): ACK direction leaving on the bottleneck (light path color)
(Older JSON files drew them as "node-transmit" bubbles; those are used if no --tx is given.)
This script turns each of them into a small sphere that flies
  data: router A -> router B -> server        ACK: router B -> router A -> client
and writes a new JSON. The simulation is not touched, so results stay exactly the same
(moving extra nodes inside the simulation changed results, see 3w-4w/CHANGES.md).

Timing is stylized: bottleneck hop = (propagation delay + 1500 B serialization) x --scale,
access hop = --access s. Relative path delays are kept; arrival times are not the real
ones. While the path is cut the packets are lost: black = data direction, light black = ACK
direction. When a path is closed (PATH_ABANDON) its tokens hurry up, so that each has arrived at
the time the packet really arrived, or at the close if that was earlier: nothing seems to be sent on
a closed path.

Usage:
  python3 netsim_packets.py ho_fade.json --events events.csv --summary summary.csv \
      [--tx netsim-tx.csv] -o ho_fade_pkts.json [--scale 20] [--access 0.05] [--step 0.02]
  (--tx defaults to netsim-tx.csv next to the JSON if that file exists)
"""
import argparse
import csv
import json
import os

BLACK = {"red": 0, "green": 0, "blue": 0}             # lost on the cut path, data direction
LIGHT_BLACK = {"red": 85, "green": 85, "blue": 85}    # lost on the cut path, ACK direction
GRAY = {"red": 128, "green": 128, "blue": 128}
PARK = {"x": 50.0, "y": 35.0, "z": -20.0}   # below the ground plane
POOL = 64          # tokens at least; more are added if more packets are in the air at the same time
TOKEN_Z = 3.0
PKT_BYTES = 1500
# NetSimulyzer BLUE, RED, GREEN, ORANGE, PURPLE (color-palette.h): path colors of --netsim
PATH_COLORS = [{"red": 37, "green": 137, "blue": 189}, {"red": 245, "green": 61, "blue": 0},
               {"red": 9, "green": 232, "blue": 94}, {"red": 255, "green": 167, "blue": 51},
               {"red": 120, "green": 41, "blue": 163}]


def light(c, f=0.5):
    """Path color blended toward white (ACK tokens): red -> light red, blue -> light blue."""
    return {ch: int(round(c[ch] + (255 - c[ch]) * f)) for ch in ("red", "green", "blue")}


def load_tx(path):
    """netsim-tx.csv -> transmit events in the shape of NetSimulyzer node-transmit events."""
    out = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            k = int(r["path"])
            out.append({"type": "node-transmit", "id": int(r["node"]), "nanoseconds": int(r["t_sim_ns"]),
                        "color": PATH_COLORS[k % len(PATH_COLORS)]})
    return out


def load_link_states(events_csv):
    """Per path: list of (t_app, rate_mbps, delay_ms, cut) in time order."""
    states = {}
    with open(events_csv, newline="") as f:
        for r in csv.DictReader(f):
            k = int(r["path"])
            states.setdefault(k, []).append(
                (float(r["t_app_s"]), float(r["rate_mbps"]), float(r["delay_ms"]), r["cut"] == "1"))
    for k in states:
        states[k].sort(key=lambda s: s[0])
    return states


def load_close_times(events_csv):
    """{path: app time of its PATH_ABANDON}, empty for scenarios that close no path."""
    with open(events_csv, newline="") as f:
        return {int(r["path"]): float(r["t_app_s"]) for r in csv.DictReader(f) if r["label"].endswith("_abandon")}


def state_at(states, k, t_app):
    cur = states[k][0]
    for s in states[k]:
        if s[0] <= t_app + 1e-12:
            cur = s
        else:
            break
    return cur


def comm_start(summary_csv):
    with open(summary_csv, newline="") as f:
        return float(next(csv.DictReader(f))["comm_start_s"])


def flight(points, t0, durations, step):
    """(t, x, y, z) samples along consecutive segments, ending exactly at the last point."""
    out = []
    t = t0
    for (a, b), dur in zip(zip(points, points[1:]), durations):
        n = max(1, int(round(dur / step)))
        for i in range(n):
            f = i / n
            out.append((t + f * dur, a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), TOKEN_Z))
        t += dur
    last = points[-1]
    out.append((t, last[0], last[1], TOKEN_Z))
    return out


def add_tokens(doc, states, t_comm, scale=20.0, access=0.05, step=0.02, tx=None, closed=None):
    nodes = {n["id"]: n for n in doc["nodes"]}
    pos = {i: (n["position"]["x"], n["position"]["y"]) for i, n in nodes.items()}
    n_paths = len(states)
    first_id = max(nodes) + 1

    new_events = []
    busy_until = [0.0] * POOL
    nxt = 0
    launched = 0
    for e in (tx if tx is not None else doc["events"]):
        if e.get("type") != "node-transmit":
            continue
        nid = e["id"]
        if nid < 2 or nid >= 2 + 2 * n_paths:
            continue
        k = (nid - 2) // 2
        data = (nid % 2 == 0)
        t = e["nanoseconds"] / 1e9
        st = state_at(states, k, t - t_comm)
        rate = st[1] if data else states[k][0][1]   # ACK direction keeps the initial rate
        real = st[2] / 1000.0 + PKT_BYTES * 8 / (rate * 1e6)
        d1 = max(access, real * scale)
        a, b = 2 + 2 * k, 3 + 2 * k
        pts = [pos[a], pos[b], pos[1]] if data else [pos[b], pos[a], pos[0]]
        durations = [d1, access]
        if closed and k in closed:
            left = max(closed[k] + t_comm, t + real) - t       # until the packet has arrived and the path is closed
            durations = [d * min(1.0, left / sum(durations)) for d in durations]
        samples = flight(pts, t, durations, step)
        # pick a free token (round robin). If all are flying add one: a token taken over in flight would
        # keep moving on its old path in the color of the new one.
        for _ in range(len(busy_until)):
            if busy_until[nxt] < t:
                break
            nxt = (nxt + 1) % len(busy_until)
        else:
            nxt = len(busy_until)
            busy_until.append(0.0)
        tok = first_id + nxt
        busy_until[nxt] = samples[-1][0] + 1e-8     # parked 1 ns after the last point
        nxt = (nxt + 1) % len(busy_until)
        path_color = PATH_COLORS[k % len(PATH_COLORS)]
        if st[3]:
            color = BLACK if data else LIGHT_BLACK
        else:
            color = e.get("color", path_color) if data else light(path_color)
        ns = int(round(t * 1e9))
        new_events.append({"color": color, "color-type": "base", "id": tok, "nanoseconds": ns,
                           "type": "node-color"})
        for (ts, x, y, z) in samples:
            new_events.append({"id": tok, "nanoseconds": int(round(ts * 1e9)), "type": "node-position",
                               "x": x, "y": y, "z": z})
        new_events.append({"id": tok, "nanoseconds": int(round(samples[-1][0] * 1e9)) + 1,
                           "type": "node-position", **PARK})
        launched += 1

    for i in range(len(busy_until)):
        doc["nodes"].append({
            "base-color": GRAY, "id": first_id + i, "label-enabled": False,
            "model": "models/simple/sphere.obj", "name": "pkt%d" % i,
            "offset": {"x": 0.0, "y": 0.0, "z": 0.0}, "orientation": {"x": 0.0, "y": 0.0, "z": 0.0},
            "position": dict(PARK), "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
            "target-scale": {"height": 2.0, "keep-ratio": True},
            "trail-color": GRAY, "trail-enabled": False, "type": "node", "visible": True})

    # merge, keeping the original order for equal times (stable sort)
    allev = doc["events"] + new_events
    allev.sort(key=lambda ev: ev.get("nanoseconds", 0))
    doc["events"] = allev
    max_t = max(ev.get("nanoseconds", 0) for ev in allev)
    if doc.get("configuration", {}).get("max-time", 0) < max_t:
        doc["configuration"]["max-time"] = max_t
    return launched


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("json")
    ap.add_argument("--events", required=True, help="events.csv of the same run")
    ap.add_argument("--summary", required=True, help="summary.csv of the same run (comm_start_s)")
    ap.add_argument("--tx", help="netsim-tx.csv of the same run (default: next to the JSON)")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--scale", type=float, default=20.0)
    ap.add_argument("--access", type=float, default=0.05)
    ap.add_argument("--step", type=float, default=0.02)
    a = ap.parse_args()
    with open(a.json) as f:
        doc = json.load(f)
    tx_path = a.tx or os.path.join(os.path.dirname(os.path.abspath(a.json)), "netsim-tx.csv")
    tx = load_tx(tx_path) if os.path.exists(tx_path) else None
    n = add_tokens(doc, load_link_states(a.events), comm_start(a.summary), a.scale, a.access, a.step, tx,
                   load_close_times(a.events))
    with open(a.out, "w") as f:
        json.dump(doc, f)
    print("tokens launched: %d -> %s" % (n, a.out))


if __name__ == "__main__":
    main()
