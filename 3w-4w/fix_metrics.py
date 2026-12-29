#!/usr/bin/env python3
"""What a bug fix changed directly (SRTT for an RTT fix, timer state for a timer fix, ...), before and after.

  python3 fix_metrics.py <issue> <folder before> <folder after> [-o cause.png]

Prints a Markdown section and draws cause.png: left one run over time, right every run of both folders.
fix_steps.py does the same for all steps of a series. METRICS: one entry per issue. Fixes whose effect does not
show in the runs have a text instead (unit test, calculated value), so that no unrelated curve is shown.
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from plot_style import SCENARIO_KO, use_korean_font  # noqa: E402

SEG = 1400
GRAY, GREEN = "0.6", "#2e8b57"


def load_run(folder):
    """{path: rows of timeseries.csv until the transfer ended}; attrs of the frames: folder"""
    d = pd.read_csv(folder / "timeseries.csv")
    s = pd.read_csv(folder / "summary.csv").iloc[0]
    if s["completed"] == 1:
        d = d[d["time_s"] <= s["fct_s"] + 0.05]
    return {k: v.reset_index(drop=True) for k, v in d.groupby("path_id")}


# ---- values of one run: f(paths, folder) -> number
def srtt_zero(q, _):
    d = pd.concat(q.values())
    d = d[d["rtt_last_ms"] > 0]
    return 100 * (d["srtt_ms"].fillna(0) < 1).mean()


def alarm_off(q, _):
    return max(0.1 * ((v["inflight_bytes"] > 0) & (v["alarm_running"] == 0)).sum() for v in q.values())


def app_gap(q, _):
    v = next(iter(q.values()))
    t = v["time_s"][v["app_rx_bytes_total"].diff() > 0]
    return np.diff(np.concatenate([[0], t, [v["time_s"].iloc[-1]]])).max()


def retx_size(q, _):
    """largest mean size of the retransmitted packets of one 0.1 s interval [B]"""
    r = [(v["retrans_bytes_total"].diff() / v["retrans_pkts_total"].diff().replace(0, np.nan)).max() for v in q.values()]
    return np.nanmax(r) if np.isfinite(r).any() else np.nan


def packet_size(q, _):
    return sum(v["tx_bytes_total"].iloc[-1] for v in q.values()) / sum(v["tx_pkts_total"].iloc[-1] for v in q.values())


def cwnd(path):
    return lambda q, _: (q[path]["cwnd_bytes"][q[path]["subflow_state"] == 1] / 1e3).median()


def server_mp_acks(folder):
    """(app time, MP_ACK frames per second that arrived at the server)"""
    j = json.loads((folder / "netsim.json").read_text(encoding="utf-8"))
    ids = {s["id"] for s in j["series"] if s.get("name", "").startswith("서버 도착 MP_ACK")}
    e = pd.DataFrame([(round(x["x"] - 1, 1), x["y"]) for x in j["events"] if x.get("series-id") in ids and x["type"] == "xy-series-append"],
                     columns=["t", "n"])
    e = e.groupby("t")["n"].sum()
    return e.index.to_numpy(), e.to_numpy()


def mp_acks_per_1000(q, folder):
    t, n = server_mp_acks(folder)
    end = max(v["time_s"].iloc[-1] for v in q.values())
    return 1000 * 0.1 * n[t <= end + 0.05].sum() / sum(v["tx_pkts_total"].iloc[-1] for v in q.values())


def p0_ack_drops(q, _):
    return q[0]["drop_ack_pkts_total"].iloc[-1]


def retx_at_close(q, _):
    """retransmitted data from just before the close of path 0 (5 s) until 0.5 s later [KB]"""
    at = lambda v, t: v["retrans_bytes_total"][v["time_s"] <= t].iloc[-1]  # noqa: E731
    return sum(at(v, 5.5) - at(v, 4.95) for v in q.values()) / 1e3


def other_path_idle(q, _):
    """share of the samples in which path 0 cannot send a packet although path 1 has room for one [%]"""
    room = {k: (v.set_index("time_s")["cwnd_bytes"] - v.set_index("time_s")["inflight_bytes"]) for k, v in q.items()}
    d = pd.concat([room[0], room[1]], axis=1).dropna()
    return 100 * ((d.iloc[:, 0] < SEG) & (d.iloc[:, 1] >= SEG)).mean()


def early_timers(q, _):
    """timeouts of path 1 (TLP + RTO) before its first RTT sample"""
    v = q[1][q[1]["rtt_last_ms"].fillna(0) == 0]
    return v["tlp_count"].max() + v["rto_count"].max() if len(v) else 0


# ---- one run over time: f(paths, folder) -> (t, y)
def col(path, name, scale=1.0):
    return lambda q, _: (q[path]["time_s"], q[path][name] * scale)


def total(name, scale=1.0):
    return lambda q, _: (next(iter(q.values()))["time_s"], sum(v.set_index("time_s")[name] for v in q.values()).to_numpy() * scale)


def srtt_line(q, _):
    """SRTT of path 0; the column is empty while the SRTT is 0"""
    v = q[0][q[0]["rtt_last_ms"] > 0]
    return v["time_s"], v["srtt_ms"].fillna(0)


def packet_size_line(q, _):
    s = sum(v.set_index("time_s")[["tx_bytes_total", "tx_pkts_total"]] for v in q.values()).dropna()
    return s.index, s["tx_bytes_total"] / s["tx_pkts_total"]


M = lambda title, unit, value, line, label, run, events=None, **k: dict(  # noqa: E731
    title=title, unit=unit, value=value, line=line, label=label, run=run, events=events, **k)
MAIN = ("none", "ho_fade", "ho_blackout")
METRICS = {
    41: dict(text="""같은 빌드를 두 번 돌렸을 때 서로 다른 결과가 나온 실행이다(완료 여부, 완료 시간, 수신량).

| | 다른 실행 |
|---|---|
| `00-before` | 5 / 56 |
| `01-51-path-id` (앞 단계) | 3 / 56 |
| `02-41-olia-init` (이 단계) | **0 / 56** |""", short="두 번 돌렸을 때 다른 실행 3/56 → 0/56"),
    42: M("미확인 데이터가 있는데 타이머가 꺼져 있던 시간", "초", alarm_off, col(0, "alarm_running"), "P0 손실 타이머 (1 = 동작)",
          "drone_ho_blackout__RR__s1"),
    43: M("앱이 데이터를 받지 못한 가장 긴 시간", "초", app_gap, col(0, "app_rx_bytes_total", 1e-6), "앱이 받은 데이터 (MB)",
          "drone_ho_blackout__MinRTT__s1", MAIN),
    44: dict(text="""이 실행들에서는 값의 변화가 드러나지 않는다. 옛 ACK가 붙은 채 여러 번 재전송되는 일이 #41 이후 생기지 않았고, 큰 재전송 패킷은 다른 버그(#57) 때문이다. 단위 시험의 값은 다음과 같다(1,000 B를 5번 재전송, 매번 ACK 50 B를 붙임).

| | 앞 단계 | 이 단계 |
|---|---|---|
| 다섯 번째 재전송의 크기 | 1,254 B | **1,004 B** |""", short="5번째 재전송의 크기 1,254 → 1,004 B (단위 시험)"),
    45: dict(text="""앱에 넘어가지 않고 사라진 데이터다. 결과 파일에는 이 값이 없어 이슈를 고칠 때 따로 잰 값을 옮겼다(H3 흉내, seed 1, 20초).

| 조건 | 앞 단계 | 이 단계 |
|---|---|---|
| wifi5g RR | 90,985 B | **0** |
| wifi5g EAT | 101,091 B | **0** |
| wifi5g MinRTT-multi | 111,185 B | **0** |
| drone RR | 43,320 B | **0** |""", short="사라진 데이터 43~111 KB → 0 (H3 흉내, 따로 잰 값)"),
    46: M("RTT를 쟀는데도 SRTT가 0인 표본의 비율", "%", srtt_zero, srtt_line, "P0 SRTT (ms)", "wifi5g_none__RR__s1",
          ref=("RTT 표본 (이 단계)", col(0, "rtt_last_ms"))),
    47: dict(text="""이 단계에서는 RTO가 거의 울리지 않아(#42에서 고침) 실행 결과로는 보이지 않는다. 코드의 식으로 계산한 대기 시간이다(SRTT 100 ms, RTTVAR 50 ms, ACK 지연 제외).

| 타이머 | 앞 단계 | 이 단계 |
|---|---|---|
| TLP | 100 ms | **150 ms** |
| RTO, 이미 울린 횟수 0 | 600 ms | **300 ms** |
| RTO, 1 | 900 ms | **600 ms** |
| RTO, 2 | **0 ms (바로 울림)** | **1,200 ms** |
| RTO, 3 | 300 ms | **2,400 ms** |""", short="RTO 간격 600, 900, 0, 300 → 300, 600, 1,200, 2,400 ms (계산)"),
    48: M("단절이 있는 시나리오에서 P1 cwnd의 중앙값", "KB", cwnd(1), col(1, "cwnd_bytes", 1e-3), "P1 cwnd (KB)",
          "drone_ho_blackout__MinRTT__s1", ("ho_blackout",)),
    49: M("패킷 하나의 평균 크기 (IP 포함)", "B", packet_size, packet_size_line, "평균 패킷 크기 (B)", "wifi5g_none__RR__s1",
          hline=(1500, "MTU 1,500 B: 넘으면 IP 조각")),
    50: M("데이터 방향 패킷 1,000개에 실린 MP_ACK 수", "개", mp_acks_per_1000, lambda q, f: server_mp_acks(f), "서버에 도착한 MP_ACK (개/초)",
          "wifi5g_none__RR__s1"),
    51: dict(text="이 실행들에서는 바뀌는 값이 없다. 경로 번호가 어긋나려면 앞 번호의 경로가 없어야 하는데 그런 시나리오가 없다. 단위 시험 `mp-quic-path-id`"
                  "(경로 0이 비활성일 때의 경로 선택)는 수정 전에 중단되고 수정 후에 통과한다.", short="바뀌는 값 없음 (단위 시험으로 확인)"),
    57: M("재전송 패킷의 최대 크기 (0.1초 평균 중 최댓값)", "B", retx_size, None, None, None, stat="max"),
    61: M("정상 시나리오에서 P0 cwnd의 중앙값", "KB", cwnd(0), col(0, "cwnd_bytes", 1e-3), "P0 cwnd (KB)", "wifi5g_none__BLEST__s1", ("none",)),
    67: M("앱이 데이터를 받지 못한 가장 긴 시간", "초", app_gap, col(0, "app_rx_bytes_total", 1e-6), "앱이 받은 데이터 (MB)",
          "wifi5g_ho_mbb_emul__RR__s1", ("ho_mbb_emul",)),
    75: dict(text="""경로의 상태가 실제로 바뀐다(wifi5g, EAT, seed 1).

| 시각 | 앞 단계 (`ho_mbb_emul`) | 이 단계 (`ho_mbb`) |
|---|---|---|
| 0~2초 | P0, P1 모두 Active | P0만 Active, P1 없음 |
| 2초 | 변화 없음 | **P1 추가: Validating → Active** |
| 5초 | P0 링크만 끊김, P0는 끝까지 Active | **P0 Closing → Closed** |""", short="P0가 끝까지 Active → 5초에 Closing, Closed"),
    80: M("끊긴 P0로 보내 잃어버린 서버 쪽 패킷 수", "개", p0_ack_drops, col(0, "drop_ack_pkts_total"), "P0에서 잃은 서버 쪽 패킷 (누적)",
          "drone_ho_mbb_emul__MinRTT__s1", ("ho_mbb_emul",), stat="max"),
    81: M("P0를 닫을 때(5초부터 0.5초) 다시 보낸 데이터", "KB", retx_at_close, total("retrans_bytes_total", 1e-3), "재전송 (KB, 누적)",
          "wifi5g_ho_mbb__RR__s1", ("ho_mbb",), xlim=(4, 7)),
    90: M("P0는 1패킷도 못 보내는데 P1의 창이 놀고 있던 표본", "%", other_path_idle, col(1, "inflight_bytes", 1e-3), "P1 전송 중 (KB)",
          "wifi5g_none__MinRTT__s1", ("none",)),
    92: M("P1의 첫 RTT 표본 전에 울린 타이머 (TLP + RTO)", "회", early_timers, col(1, "cwnd_bytes", 1e-3), "P1 cwnd (KB)",
          "wifi5g_ho_mbb_emul__EAT__s1"),
}


def event(run):
    return run.split("__")[0].split("_", 1)[1]


def values(m, before, after):
    """run, a, b for the runs that both folders have, in the scenarios of the metric"""
    rows = []
    for d in sorted((Path(after) / "raw").iterdir()):
        a = Path(before) / "raw" / d.name
        if (m["events"] and event(d.name) not in m["events"]) or not all((x / "summary.csv").exists() for x in (a, d)):
            continue
        rows.append((d.name, float(m["value"](load_run(a), a)), float(m["value"](load_run(d), d))))
    return pd.DataFrame(rows, columns=["run", "a", "b"])


def num(v):
    return "-" if pd.isna(v) else "{:,.0f}".format(v) if abs(v) >= 100 or v == round(v) else "%.1f" % v if abs(v) >= 10 else "%.2f" % v


def table(m, v):
    out = ["| 프로파일 | 실행 | 앞 단계 | 이 단계 | 줄어듦 / 같음 / 늘어남 |", "|---|---|---|---|---|"]
    for p in ("wifi5g", "drone"):
        x = v[v["run"].str.startswith(p)]
        if len(x):
            d = x["b"] - x["a"]
            eps = 1e-6 + 0.001 * x["a"].abs()
            cell = lambda s: "%s (%s ~ %s)" % (num(s.median()), num(s.min()), num(s.max()))  # noqa: E731
            out.append("| %s | %d | %s | **%s** | %d / %d / %d |" % (
                p, len(x), cell(x["a"]), cell(x["b"]), (d < -eps).sum(), (d.abs() <= eps).sum(), (d > eps).sum()))
    return out


def draw(m, v, before, after, labels, path):
    fig, ax = plt.subplots(1, 2 if m["line"] else 1, figsize=(12.5 if m["line"] else 5.5, 4.2), squeeze=False,
                           gridspec_kw=dict(width_ratios=[2, 1]) if m["line"] else None)
    if m["line"]:
        x = ax[0][0]
        for folder, c, lab in ((before, GRAY, labels[0]), (after, GREEN, labels[1])):
            d = Path(folder) / "raw" / m["run"]
            x.plot(*m["line"](load_run(d), d), color=c, lw=1.8, label=lab)
        if m.get("ref"):
            d = Path(after) / "raw" / m["run"]
            x.plot(*m["ref"][1](load_run(d), d), color="k", lw=0.8, ls=":", label=m["ref"][0])
        if m.get("hline"):
            x.axhline(m["hline"][0], color="#c0392b", lw=1, ls="--", label=m["hline"][1])
        if m.get("xlim"):
            x.set_xlim(*m["xlim"])
        sc, sch, seed = m["run"].split("__")
        x.set_title("%s, %s, seed %s" % (SCENARIO_KO.get(sc, sc), sch, seed[1:]), fontsize=13)
        x.set_xlabel("시간 (초)", fontsize=12)
        x.set_ylabel(m["label"], fontsize=12)
        x.grid(alpha=0.3)
        x.legend(fontsize=10)
    x = ax[0][-1]
    ticks = []
    for i, p in enumerate(("wifi5g", "drone")):
        for r in v[v["run"].str.startswith(p)].itertuples():
            x.plot([3 * i, 3 * i + 1], [r.a, r.b], color="0.85", lw=0.8, zorder=1)
            x.scatter([3 * i, 3 * i + 1], [r.a, r.b], c=[GRAY, GREEN], s=22, zorder=2)
        ticks += [(3 * i, "앞 단계"), (3 * i + 0.5, "\n" + ("Wi-Fi/5G" if p == "wifi5g" else "드론")), (3 * i + 1, "이 단계")]
    x.set_xticks([t for t, _ in ticks])
    x.set_xticklabels([s for _, s in ticks], fontsize=10)
    x.tick_params(axis="x", length=0)
    x.set_xlim(-0.6, 4.6)
    x.set_title("모든 실행 (점 1개 = 실행 1회)", fontsize=13)
    x.set_ylabel("%s" % m["unit"], fontsize=12)
    x.grid(axis="y", alpha=0.3)
    fig.suptitle(m["title"], fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(path, dpi=130)
    plt.close(fig)


def report(issue, before, after, labels, png):
    """(lines of the Markdown section, one-line summary); draws png if the fix has a measured value"""
    m = METRICS.get(issue)
    if m is None:
        return [], "-"
    if "text" in m:
        return m["text"].split("\n"), m["short"]
    v = values(m, before, after)
    if v.empty:
        return [], "-"
    draw(m, v, before, after, labels, png)
    ko = ", ".join(SCENARIO_KO["wifi5g_" + e].split(" ", 1)[1] for e in m["events"]) if m["events"] else "모두"
    out = ["**%s** (%s)" % (m["title"], m["unit"]), ""] + table(m, v)
    out += ["", "- 칸은 중앙값(최소 ~ 최대)이다. 시나리오: %s" % ko, "- 그림: `%s`" % Path(png).name]
    stat = m.get("stat", "median")
    parts = ["%s %s → %s" % (p, num(getattr(x["a"], stat)()), num(getattr(x["b"], stat)())) for p in ("wifi5g", "drone")
             for x in [v[v["run"].str.startswith(p)]] if len(x)]
    return out, "%s%s: %s (%s)" % (m["title"], ", 실행 중 최댓값" if stat == "max" else "", ", ".join(parts), m["unit"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("issue", type=int, choices=sorted(METRICS))
    ap.add_argument("before")
    ap.add_argument("after")
    ap.add_argument("-o", "--out", default="cause.png")
    a = ap.parse_args()
    use_korean_font()
    print("\n".join(report(a.issue, a.before, a.after, ("수정 전", "수정 후 (#%d)" % a.issue), a.out)[0]))


if __name__ == "__main__":
    main()
