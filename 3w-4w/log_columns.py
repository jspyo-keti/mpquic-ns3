"""Column names of the two log layers (task brief 4.2) and the reader of timeseries.csv.

LAYER_A: first columns of timeseries.csv, written by mpquic-sched-lab for every scenario and scheduler; one row
         per path and 100 ms bin (t - 0.1 s, t]. Byte and packet columns count that bin only. Further columns
         follow for diagnosis; "_total" = cumulative since the start of the run.
LAYER_B: KPI columns of baseline-handover.csv (kpi.py), one row per run.
"""
from pathlib import Path

import numpy as np
import pandas as pd

LAYER_A = ["time_s", "path_id", "tx_bytes", "rx_bytes", "inst_thr_mbps", "srtt_ms", "cwnd_bytes", "inflight_bytes",
           "loss_pkts", "retrans_pkts", "subflow_state", "target_ratio", "actual_ratio", "trigger_event"]
LAYER_B = ["fct_s", "avg_thr_mbps", "completed", "stall_dur_s", "min_thr_mbps", "switch_time_s", "reentry_time_s",
           "bad_path_tx_ratio", "retrans_ratio", "p95_pkt_delay_ms", "p99_pkt_delay_ms"]

# timeseries.csv written before 2026-12-22 (PR #25): old name -> new name
OLD = {"t_app_s": "time_s", "path": "path_id", "rx_rate_mbps": "inst_thr_mbps", "srtt_ewma_ms": "srtt_ms",
       "rttvar_ewma_ms": "rttvar_ms", "cwnd_B": "cwnd_bytes", "ssthresh_B": "ssthresh_bytes",
       "inflight_B": "inflight_bytes", "tx_bytes": "tx_bytes_total", "rx_bytes": "rx_bytes_total",
       "app_rx_bytes": "app_rx_bytes_total", "tx_pkts": "tx_pkts_total", "retx_pkts": "retrans_pkts_total",
       "retx_frames": "retrans_frames_total", "retx_bytes": "retrans_bytes_total",
       "drop_data_pkts": "drop_data_pkts_total", "drop_ack_pkts": "drop_ack_pkts_total",
       "qdrop_data_pkts": "qdrop_data_pkts_total", "qdrop_ack_pkts": "qdrop_ack_pkts_total",
       "sched_pkts": "sched_pkts_total"}


def interval(ts):
    """Bin length (s)."""
    return round(float(np.median(np.diff(np.sort(ts["time_s"].unique())))), 6)


def from_old(ts, events=None):
    """Table with the old names -> new names and per-bin columns."""
    ts = ts.rename(columns=OLD).sort_values(["time_s", "path_id"]).reset_index(drop=True)
    dt = interval(ts)
    bins = (ts["time_s"] / dt).round().astype(int)

    def step(*cols):
        if not set(cols) <= set(ts.columns):
            return np.nan
        s = ts[list(cols)].sum(axis=1)
        return s.groupby(ts["path_id"]).diff().fillna(s)

    ts["tx_bytes"], ts["rx_bytes"] = step("tx_bytes_total"), step("rx_bytes_total")
    ts["loss_pkts"] = step("drop_data_pkts_total", "qdrop_data_pkts_total")
    ts["retrans_pkts"] = step("retrans_pkts_total")
    total = ts["tx_bytes"].groupby(bins).transform("sum")
    ts["actual_ratio"] = ts["tx_bytes"] / total.where(total > 0)
    ts["srtt_ms"] = ts["srtt_ms"].where(ts["srtt_ms"] > 0)
    ts["target_ratio"] = ts["target_ratio"].where(ts["target_ratio"] >= 0) if "target_ratio" in ts else np.nan
    names = {}
    for r in events.itertuples() if events is not None else ():
        names.setdefault((int(np.floor(r.t_app_s / dt + 1e-6)) + 1, r.path), []).append(r.label)
    ts["trigger_event"] = [";".join(names.get(k, [])) for k in zip(bins, ts["path_id"])]
    return ts[LAYER_A + [c for c in ts.columns if c not in LAYER_A and c != "sched_spill_pkts"]]


def read_timeseries(path):
    """timeseries.csv of one run with the current column names, also for files with the old names."""
    path = Path(path)
    ts = pd.read_csv(path)
    if "time_s" not in ts:
        ev = path.with_name("events.csv")
        return from_old(ts, pd.read_csv(ev) if ev.exists() else None)
    ts["trigger_event"] = ts["trigger_event"].fillna("")
    return ts


def timer_off(ts):
    """Rows with data in flight and no loss timer on a path in use. A path that is being closed (state 2) needs none."""
    off = ts["inflight_bytes"].gt(0) & ts["alarm_running"].eq(0)
    return off & ts["subflow_state"].lt(2) if "subflow_state" in ts else off


def read_events(path):
    """events.csv of one run. ho_mbb opens and closes QUIC paths on links that stay up: cut = 1 where there is no path."""
    ev = pd.read_csv(path)
    if "label" in ev:
        for r in ev[ev["label"].isin(["mbb_p1_open", "mbb_p0_abandon"])].itertuples():
            same = ev["path"].eq(r.path)
            ev.loc[same & (ev["t_app_s"] < r.t_app_s if r.label == "mbb_p1_open" else ev["t_app_s"] >= r.t_app_s), "cut"] = 1
    return ev
