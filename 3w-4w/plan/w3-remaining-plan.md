# 3주차 남은 작업: 분석과 실행 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

- 상태(2026-12-22): Task 1~5와 9-1 완료, Task 7·8 진행 중. Task 6(5-seed 재실행)과 9-2·9-3은 그래프를 다시 뽑을 때 함께 실행한다.
- 근거: 과업지시서 `261217_mpquic_핸드오버_과업지시서.pdf` 4절(ID 7, 로깅, KPI), 5절(3주차 통과 기준), 6절(결과 보관), 7절(중간 세미나)
- 앞 문서: `handover-scenario-design.md`(STEP 2 설계), `handover-scenario-tasks.md`(Task 1~7 완료)
- 표기: "지시서"는 원문에 있는 것, **[제안]**은 이 문서가 정한 것으로 검토 때 바꿀 수 있다.

**Goal:** 3주차 통과 기준 5개를 모두 채우고, 중간 세미나에서 바로 쓸 자료를 만든다.

**Architecture:** 시뮬레이션 프로그램은 원자료(100 ms 시계열)만 더 기록하고, KPI는 Python 후처리로 계산한다. ID 7은 지시서대로 `mp-quic-scheduler.h/.cc`에 추가하되 기존 0~6번 코드는 건드리지 않는다.

**Tech Stack:** ns-3.33(waf, C++17), Python 3(pandas, matplotlib), 컨테이너 `mpquic-ho`

---

## 1. 통과 기준 대비 현황

| 지시서 3주차 항목 | 상태 | 남은 것 |
|---|---|---|
| 코드 제약 4항목 점검 문서 | 완료 | 없음(11~15번 원인 기록 완료, 2026-12-22) |
| ID 7 등록·고정 비율 검증, RTT 비대칭 괴리 원인 | 완료(2026-12-23, RTT 비교 실험 추가) | 세미나 안건으로 TLP 처리 방향 |
| 100 ms 시계열과 요약 지표(Layer A/B) | 완료(2026-12-22) | 없음 |
| 프로파일 2개, H1~H3, `run_sweep.py` | 완료 | H3은 경로 추가·제거 없는 에뮬레이션(사용자 결정). 세미나 안건 |
| 7종 × H1~H3 × 5-seed, 대표 seed 시계열 그림 1세트 | 완료(2026-12-23) | 없음. `results/20261222_w3_summary/2a_check_runs.png`, `2b_series_*.png` |
| (7절) 중간 세미나 자료 | 작성 완료(2026-12-22, `docs/report/w3-seminar.md`) | 5-seed 재실행 뒤 수치 갱신 |
| (6절) 결과 폴더·주간 보고 | 일부 | 주간 보고는 작성 완료(`docs/report/w3-weekly-report.md`). `YYYYMMDD_w3_handover/` 폴더와 요약 메모(Task 6) |

**3주차가 아닌 것** (지시서 기준 4주차): 단절 길이 민감도(`w3-sens`), `ho_long`, 30-seed, `stats.py` 짝 비교표, 스케줄러 약점 1페이지.

## 2. 분석에서 나온 것

### 2.1 stall은 앱 수신량으로 재야 한다

지금 시계열의 수신 속도는 IP 수준이다. 이 값으로 `stall_dur_s`를 계산하면 앱 수신이 영구히 멈춘 실행도 0초가 된다.

| 실행 (seed 1) | IP 수준 stall | 실제 앱 수신 |
|---|---|---|
| wifi5g `ho_blackout` RR / MinRTT / MinRTT-multi | 모두 0.0 s | 약 2.0 s에 멈추고 끝까지 재개 없음 |

P1이 계속 받고 있어도 앞쪽 P0 데이터가 비어 앱으로 넘어가지 않기 때문이다(HoL). 지시서의 목적은 "영상·제어 스트림이 체감하는 끊김"이므로 앱 수신량이 맞다. 지금 결과에는 앱 수신 시계열이 없어서 **5-seed를 다시 돌려야 한다**(지난 실측 280회 39분).

### 2.2 ID 7은 비율만 돌려주면 지켜지지 않는다

`SendPendingData`(`quic-socket-base.cc` 1044~)는 `남은 데이터 × 비율`만큼 보내되 경로의 창까지만 보낸다. 남은 데이터가 최대 40 MB로 창보다 훨씬 커서, 비율이 0만 아니면 **두 경로 모두 창을 가득 채운다**. 70:30이든 30:70이든 실제 비율은 창과 RTT가 정하게 된다.

| 방식 | 동작 | 장단점 |
|---|---|---|
| A. 비율을 그대로 반환 | 위와 같음 | 가장 간단하지만 설정 비율이 결과에 거의 반영되지 않음 |
| **B. 부족분 기준 + 창이 차면 다른 경로로** (권장) | 목표보다 덜 보낸 경로에 먼저 배정. 그 경로의 창이 차 있으면 다른 경로로 보내고 횟수를 셈 | 비율을 지키려 하면서 괴리와 그 원인(창 부족)을 함께 측정. 지시서의 "괴리 원인 분석"에 맞음 |
| C. 부족분 기준 + 창이 찰 때까지 기다림 | 비율을 엄격히 지킴 | 괴리가 생기지 않아 분석할 것이 없고, 느린 경로가 전체 속도를 묶음 |

목표가 0인 경로(100:0, 0:100)로는 B에서도 넘기지 않는다.

### 2.3 KPI는 Python에서 계산한다

| 방식 | 장단점 |
|---|---|
| C++에서 계산해 `summary.csv`에 저장 | 후처리가 없지만, 세미나에서 정의가 바뀌면 전부 다시 시뮬레이션해야 함 |
| **시계열에서 Python으로 계산** (권장) | 정의가 바뀌어도 몇 초면 다시 계산. 지시서가 KPI를 세미나에서 확정하도록 했으므로 이쪽이 맞음 |

---

## Global Constraints

- `src/quic`은 ID 7 추가(`mp-quic-scheduler.h/.cc`)만 허용한다. 찾은 버그는 고치지 않고 기록한다.
- 스케줄러 0~6번의 코드와 결과는 그대로여야 한다.
- 추적 코드는 값을 읽기만 한다. 새 열은 CSV 맨 끝에 붙인다.
- `1w-2w/`는 바꾸지 않는다. 경로 수를 2로 고정하지 않는다.
- `run_sweep.py`의 `--schedulers all`은 계속 기존 7종이다(ID 7은 이름을 줄 때만).
- 작업마다 구현 브랜치 → PR → 머지. `CHANGES.md`에 diff를 남기고 문서에 PNG는 넣지 않는다.
- 결과가 같은지 볼 때 drone `ho_mbb_emul`은 쓰지 않는다(12번: 같은 seed로도 달라짐). `wifi5g_ho_fade`, `wifi5g_ho_blackout`의 MinRTT seed 1을 쓴다.

## Review Focus

- 완료되지 않은 실행: KPI 행이 빠지지 않고, 도달하지 못한 시간은 0이 아니라 빈칸이어야 한다 → Task 2
- 이벤트 창이 끝나기 전에 완료된 실행: 완료 뒤 구간을 stall로 세지 않아야 한다 → Task 2
- 강제 종료된 실행(시계열이 중간에 끊김): 다른 실행의 계산을 막지 않아야 한다 → Task 2
- P1이 아직 Active가 아닐 때의 ID 7: 목표가 0:100이어도 연결 초반 데이터가 멈추지 않아야 한다 → Task 3
- 잘못된 비율(`70`, `0:0`, `-1:2`): 조용히 다른 값으로 돌지 않고 오류로 멈춰야 한다 → Task 3

---

### Task 1: 시계열·요약에 KPI 원자료 추가

> **완료 (2026-12-22).**

**Files:**
- Modify: `scratch/mpquic-sched-lab/timeseries.h`, `timeseries.cc`, `mpquic-sched-lab.cc`
- Modify: `3w-4w/run_sweep.py`(`SUMMARY_COLUMNS`), Test: `3w-4w/tests/test_run_sweep.py`

**Interfaces:**
- Produces: `timeseries.csv` 열 `app_rx_bytes_total`(앱 누적 수신, 두 경로 행에 같은 값), `tx_pkts_total`(클라이언트가 그 경로로 보낸 QUIC 패킷 누적)
- Produces: `summary.csv` 끝 열 `p95_pkt_delay_ms`, `p99_pkt_delay_ms`

- [x] **1-1** `run_sweep` 시험: 새 두 열이 있는 `summary.csv`는 값이 행에 들어가고, 없는 예전 파일은 빈칸으로 통과. 실패 확인
- [x] **1-2** `SUMMARY_COLUMNS`에 두 열 추가, 시험 통과
- [x] **1-3** `app_rx_bytes_total`, `tx_pkts_total` 기록. `tx_pkts_total`은 `TsClientTx`에서 short header 패킷마다 1
- [x] **1-4** 패킷 지연: 클라이언트 `SendOutgoing`에서 (경로, 패킷 번호) → 송신 시각을 적고, 서버 `LocalDeliver`에서 도착 시각과의 차를 모은다. STREAM 데이터가 든 패킷만, 사라진 패킷은 제외. 조각난 패킷도 다시 합쳐진 뒤 재므로 FlowMonitor 지연 대신 이 방법을 쓴다
- [x] **1-5** 확인: Global Constraints의 두 실행에서 기존 27개 열과 rx 트레이스가 지금 결과와 같음. 마지막 `app_rx_bytes_total` = `summary.csv`의 `rx_bytes`. `none` wifi5g의 p95가 편도 지연(5 ms)보다 크고 RTT 표본 범위 안
- [x] **1-6** `CHANGES.md`, PR

### Task 2: `kpi.py` (Layer B)와 Layer A 파일

> **완료 (2026-12-22).** 같은 날 열 이름과 순서를 지시서에 맞췄다: Layer A는 `timeseries.csv` 앞 14열, Layer B는 `baseline-handover.csv`(이전 `kpi.csv`), 둘 다 `run_sweep.py`가 자동 생성. `reentry_time_s`는 이벤트 직전 속도가 낮은 실행에서 앱이 멈춰 있어도 0에 가깝게 나올 수 있다. 정의는 그대로 두고 세미나 안건으로 넘긴다.

**Files:**
- Create: `3w-4w/kpi.py`, `3w-4w/tests/test_kpi.py`

**Interfaces:**
- Consumes: Task 1의 열, `events.csv`, `runs.csv`
- Produces: `windows(events) -> dict | None`(키 `t_ev`, `bad_end`, `t_rec`, `t_end`), `compute(ts, events, row) -> dict`, `export_layer_a(run_dir, seeds) -> int`
- Produces: `<결과 폴더>/baseline-handover.csv`(실행마다 한 줄), `<결과 폴더>/layer_a/ts_<profile>_<scenario>_<sched>_seed<k>.csv`

**계산 구간 [제안]** (`events.csv`의 label에서 읽는다. 앱 시각, 기본값 기준)

| 시나리오 | `t_ev` 이벤트 시작 | `bad_end` 불량 구간 끝 | `t_rec` 복구 | `t_end` 관찰 끝 |
|---|---|---|---|---|
| `ho_fade` | 2.0 (`fade_stage0`) | 7.0 | 7.0 (`fade_recover`) | 11.0 |
| `ho_blackout` | 2.0 (`blackout_cut`) | 4.0 | 4.0 (`blackout_recover`) | 8.0 |
| `ho_mbb_emul` | 4.0 (`mbb_p0_degrade`) | 9.0 | 없음 | 9.0 |
| `none` | 이벤트 KPI는 빈칸 | | | |

완료된 실행은 모든 구간을 `fct_s`에서 자른다.

**KPI 정의**

| 열 | 계산 |
|---|---|
| `fct_s`, `avg_thr_mbps`, `completed` | `runs.csv` 값 그대로 |
| `stall_dur_s` | `(t_ev, t_end]`에서 **앱** 수신 속도 < 직전 1초 평균의 10%인 100 ms 구간의 합 |
| `min_thr_mbps` | `(t_ev, t_ev+4]`에서 앱 수신 속도의 최솟값 |
| `switch_time_s` | `t_ev`부터 P1 수신 속도가 P1 정상 대역폭의 80% 이상을 0.5초 연속 유지하기 시작한 때까지 |
| `reentry_time_s` | `t_rec`부터 P0+P1 수신 속도가 이벤트 직전 1초 평균의 80% 이상을 0.5초 연속 유지하기 시작한 때까지 |
| `bad_path_tx_ratio` | `(t_ev, bad_end]`의 P0 송신 바이트 ÷ 전체 송신 바이트 |
| `retrans_ratio` | 전체 실행의 재전송 패킷 ÷ 송신 패킷 |
| `p95_pkt_delay_ms`, `p99_pkt_delay_ms` | Task 1 값 |

도달하지 못한 `switch_time_s`·`reentry_time_s`는 빈칸으로 둔다. 요약 표에는 도달한 실행 수를 같이 적는다.

**Layer A 열** (지시서 순서 그대로): `time_s, path_id, tx_bytes, rx_bytes, inst_thr_mbps, srtt_ms, cwnd_bytes, inflight_bytes, loss_pkts, retrans_pkts, subflow_state, target_ratio, actual_ratio, trigger_event`. 바이트와 패킷 수는 100 ms 구간 값, `srtt_ms`는 EWMA 값(코드 값은 4번 버그), `loss_pkts`는 링크 드롭+큐 드롭, `actual_ratio`는 구간 송신 바이트 비율, ID 7이 아니면 `target_ratio`는 빈칸. 대표 seed는 1~3으로 고정한다(결과를 보고 고르지 않음).

- [x] **2-1** 시험 작성(손으로 만든 100 ms 시계열) 후 실패 확인
  - 앱 수신이 2.0 s에 멈추고 P1은 계속 받는 `ho_blackout` → `stall_dur_s == 6.0`, `min_thr_mbps == 0`
  - P1이 2.7 s부터 정상 대역폭의 90%로 계속 → `switch_time_s == 0.7`, 0.4초만 유지하면 빈칸
  - `fct_s = 3.0`인 완료 실행 → 3.0 s 뒤 구간은 stall에 넣지 않음
  - `P0 100 B, P1 300 B` 송신 → `bad_path_tx_ratio == 0.25`
  - 시계열이 없거나 중간에 끊긴 실행 → 행은 남고 `kpi_note`에 이유
  - `none` → 이벤트 KPI 모두 빈칸
- [x] **2-2** `kpi.py` 구현, 시험 통과
- [x] **2-3** Layer A 시험(열 이름·순서, `trigger_event`가 이벤트가 든 구간에만 한 번) 후 구현
- [x] **2-4** README 사용법, PR

### Task 3: 스케줄러 ID 7 `FIXED_RATIO`

> **완료 (2026-12-22).** 계획과 달라진 점: 기본 동작을 '다른 경로로 넘김'(B안)에서 '기다림'(C안)으로 바꿨다. B안은 목표 비율이 결과에 전혀 반영되지 않아 코드에서 삭제했다. 결과는 `docs/experiment/fixed-ratio-check.md`.

**Files:**
- Modify: `src/quic/model/mp-quic-scheduler.h`, `.cc`(enum, switch, 새 함수, 속성만)
- Modify: `scratch/mpquic-sched-lab/mpquic-sched-lab.cc`, `timeseries.cc`, `3w-4w/run_sweep.py`, `3w-4w/scenarios.json`, `3w-4w/tests/test_run_sweep.py`

**Interfaces:**
- Produces: enum `FIXED_RATIO`(= 7), 속성 `TargetRatio`(문자열, 기본 `"50:50"`), 프로그램 인자 `--ratio=70:30`
- Produces: `timeseries.csv` 열 `target_ratio`(ID 7이 아니면 빈칸), `sched_pkts_total`(이 경로에 배정한 패킷 누적, ID 7이 아니면 0)
- Produces: `SCHEDULERS["FixedRatio"] = 7`, `PROGRAM_ARGS`에 `ratio`, `scenarios.json` 그룹 `w3-ratio`

**배정 규칙** (2.2절 B안): `SendPendingData` 한 번에 보낼 패킷을 하나씩 가상 배정한다.

1. `목표 비율 × 전체 배정 수 − 그 경로의 배정 수`가 가장 큰 경로를 고른다. 목표가 0인 경로는 제외한다.
2. 그 경로의 창이 찼으면 목표가 0이 아닌 다른 경로 중 창이 빈 곳으로 넘기고 `sched_fallback_pkts`를 올린다. 모두 찼으면 끝낸다.
3. 경로별 패킷 수를 `Eat()`처럼 비율로 바꿔 돌려준다. 앞 경로가 보낸 만큼 남은 데이터가 줄어드는 것을 반영해 뒤 경로의 비율을 계산한다.
4. Active 경로가 하나뿐이면 목표와 상관없이 그 경로로 보낸다.

- [x] **3-1** `run_sweep` 시험: `all`은 그대로 7종, `FixedRatio`는 ID 7, `--ratio`가 명령에 들어감. 실패 확인 후 구현
- [x] **3-2** C++ 구현. 비율은 경로 수와 같은 개수의 0 이상 숫자이고 합이 0보다 커야 하며, 아니면 `NS_FATAL_ERROR`
- [x] **3-3** 확인: 스케줄러 0~6을 `wifi5g_none` seed 1로 돌려 지금 `w3-check` 결과와 rx 트레이스가 같음
- [x] **3-4** 확인: `none`에서 100:0은 P1 데이터 배정 0, 0:100은 정상 완료. 잘못된 비율 세 가지는 오류로 종료
- [x] **3-5** `CHANGES.md`(src 변경 전후), PR

### Task 4: 고정 비율 검증과 괴리 원인

**Files:**
- Create: `3w-4w/docs/experiment/fixed-ratio-check.md`

실험: 그룹 `w3-ratio` = {wifi5g, drone} × `none` × 비율 {100:0, 70:30, 50:50, 30:70, 0:100}, FixedRatio, seed 1~5 = 50회. OLIA 영향을 보기 위해 `--set CcType=0`으로 50회 더. 핸드오버 시나리오는 6·10번 버그와 섞이므로 쓰지 않는다.

- [x] **4-1** `CcType=0` 1회로 다중 경로에서 도는지 먼저 확인. 안 되면 기록하고 이 비교를 뺀다
- [x] **4-2** 100회 실행(지난 실측 속도로 약 14분)
- [x] **4-3** 표: 설정 비율, 실제 송신 비율(중앙값, 최소~최대), 넘어간 패킷 비율, 경로별 평균 cwnd·RTT, `cwnd/RTT`로 계산한 비율
- [x] **4-4** 원인 정리: 창 부족(넘어간 패킷 수), RTT 차이(`cwnd/RTT` 비율과 실제 비율 비교), OLIA(CcType 1과 0 비교). 자료로 가를 수 없는 것은 그렇게 적는다

### Task 5: 3단 플롯

> **완료 (2026-12-22).**

**Files:**
- Create: `3w-4w/plot_3panel.py`
- Modify: `3w-4w/plot_sweep.py`(KPI 막대 `07_stall.png`, `08_switch.png`, `09_bad_path.png`)

- [x] **5-1** `python3 plot_3panel.py <실행 폴더>` → `panel3.png`. (상) P0·P1 수신 속도와 앱 수신 속도, 열화·단절 음영 (중) SRTT(EWMA, 왼쪽 축)와 cwnd(오른쪽 축) (하) 경로별 누적 수신 바이트. P0 파란 실선, P1 빨간 점선
- [x] **5-2** 기존 결과 1회로 그려 보고, 앱 수신이 없는 예전 파일이면 그 선만 빼고 그려지는지 확인
- [x] **5-3** `plot_sweep.py`에 KPI 막대 추가(`baseline-handover.csv`가 있을 때만), PR

### Task 6: 5-seed 다시 실행과 결과 폴더

**Files:**
- Create: `3w-4w/results/<YYYYMMDD>_w3_handover/README.md`(결과 폴더라 git에는 넣지 않음)

- [x] **6-1** `run_sweep.py --group w3-check --seeds 1-5 --out results/<YYYYMMDD>_w3_handover`(280회)
- [x] **6-2** 시각화(6-1을 `--viz`로 실행해 함께 끝냄): `--seeds 1 --viz --out results/<YYYYMMDD>_w3_handover_viz`(56회)
- [x] **6-3** `kpi.py`, `plot_sweep.py`, H1~H3 × 7종 × 프로파일 2개 seed 1의 3단 플롯(42장)
- [x] **6-4** 확인: 완료·미완료·실패 수를 이번 5-seed(101/178/1)와 비교하고, 다르면 이유를 적음
- [ ] **6-5** 폴더 `README.md`: 커밋 해시, 전체 명령, 핵심 수치, 파일 안내

예상 실행 시간: 39분 + 9분(2026-12-22 실측과 같은 조건).

### Task 7: 코드 이상 기록 보강 (수정하지 않음)

**Files:**
- Modify: `3w-4w/docs/handover-code-check-bug.md`

- [x] **7-1** 13번 추가: 멈춘 P0가 OLIA의 전체 속도 합에 남아 P1 cwnd 증가량이 1 B 미만이 되고, 정수로 버려져 0이 됨(drone `ho_blackout` RR seed 1)
- [x] **7-2** 11번(강제 종료): gdb로 호출 경로와 잘못된 프레임 값을 확인해 원인 추정을 적음
- [x] **7-3** 12번(재현성): 같은 명령으로 결과가 갈린 두 실행의 `--nsLog=quic-info` 로그를 비교해 처음 달라지는 지점을 찾음. 반나절 안에 못 찾으면 찾은 데까지 적고 세미나 안건으로 넘김

### Task 8: 중간 세미나 자료와 주간 보고

**Files:**
- Create: `3w-4w/docs/report/w3-seminar.md`, `3w-4w/docs/report/w3-weekly-report.md`

- [x] **8-1** 코드 제약 공유: 경로 전환, `ReTxTimeout`, `MP_ACK`, 버그 1~15번 한 줄 요약
- [x] **8-2** 워크스루: H1~H3마다 3단 플롯 1장(파일 경로)과 전환 지연·stall이 생긴 시각
- [x] **8-3** 참고 문헌 2편을 각각 한 페이지 이내로 정리. WNS3 2023 참고문헌 [12](Paasch 외, CellNet 2012), [21](Yang 외, GLOBECOM 2022)과 같은 논문임을 확인했다. PDF는 `QUIC/자료정리/논문/`에 있음(`Exploring Mobile_WiFi Handover with Multipath TCP.pdf`, `Scheduler_Design_for_Mobility-aware_Multipath_QUIC.pdf`)
- [x] **8-4** 합의 안건. 안건마다 근거 수치, 선택지, 추천을 적음
  1. 시뮬레이터 패치 여부: 6·10번(미완료의 원인), 12번(전후 비교의 전제), 13번
  2. 4주차 프로파일 우선순위와 단절 민감도(0.5 / 2 / 4 s)
  3. KPI 정의 확정: 이 문서의 **[제안]** 구간과 기준값
  4. H3을 에뮬레이션으로 둘지, 경로 추가·제거를 구현할지
- [x] **8-5** 주간 보고: 지난주 작업, 핵심 수치 1~2개, 막힌 점과 원인 추정, 다음 주 계획

### Task 9 (선택, 지시서 "권장 확장"): 시각 지정 비율 전환

> **9-1 구현 완료 (2026-12-22)**, 그룹 `w3-ratio-ho` 추가. 9-2와 9-3은 Task 6(5-seed)과 함께 실행한다.

**Interfaces:**
- Consumes: Task 3의 `TargetRatio`
- Produces: 프로그램 인자 `--ratioAt="2.0=0:100,4.0=70:30"`(앱 시각)

- [x] **9-1** 지정 시각에 목표 비율을 바꾸고 배정 누적을 0으로 되돌림(전환 전 부족분을 메우느라 비율이 틀어지지 않게)
- [ ] **9-2** H1~H3 × 프로파일 2개 × seed 1~5 = 30회. 이벤트 시각에 맞춰 P0를 미리 비우는 설정
- [ ] **9-3** 7종 중 가장 좋은 값과 KPI 비교. 6·10번 버그로 멈추는지도 함께 기록

---

## 순서

```
Task 1 → Task 2 → Task 5 ─┐
Task 3 → Task 4           ├→ Task 6 → Task 8
Task 7 ───────────────────┘
Task 9 (선택)는 Task 3 뒤 아무 때나
```

Task 3을 Task 6보다 먼저 끝낸다. `src`가 바뀐 최종 빌드로 5-seed를 한 번만 돌리기 위해서다.
