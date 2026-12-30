# 3w-4w: 핸드오버 사전 점검 (3주차 STEP 1)

브랜치: 버그 수정 전 `feat/w3-w4-handover`, 수정 후 `feat/w3-w4-handover-fix`(이 폴더). 1~2주차 기준선은 `1w-2w/` (`1w-2w/baseline/baseline.csv`).
시뮬레이터 버그는 고치지 않은 채 3주차 결과를 만들었고(`results/20261222_*`), 2026-12-23부터 이슈별로 수정한다(`plan/w3-bug-fix-plan.md`).

## 문서

- `docs/`: 코드 사전 점검 문서(`handover-code-check-*`)만 둔다
- `docs/experiment/`: 실험 결과를 점검한 문서
- `docs/report/`: 세미나 자료와 주간 보고
- `docs/fix/`: 버그 수정 기록(이슈마다 파일 하나, before/after 코드와 검증)
- `plan/`: 설계와 작업 계획

| 파일 | 내용 |
|---|---|
| `docs/handover-code-check-overview.md` | 전체 요약: 4항목 결론, 발견한 코드 이상, 1~2주차 degrade 결과 연계, 세미나 안건 |
| `docs/handover-code-check-1.md` | ① 경로 변화 구현 방식: degrade의 링크 속성 변경, 경로 추가(시작 때만), 경로 제거·PATH_ABANDON 미구현 |
| `docs/handover-code-check-2.md` | ② 타임아웃 재전송 경로: 손실 경로로만 재전송, TLP·RTO, 타이머 계산 오류(XOR 백오프 등) |
| `docs/handover-code-check-3.md` | ③ MP_ACK 반환 경로: 받은 경로로만 ACK, 급단절 때 예상 흐름 |
| `docs/handover-code-check-4.md` | ④ 시계열 변수: Trace로 얻을 수 있는 것과 추가 계측이 필요한 것 |
| `docs/handover-code-check-bug.md` | 코드 이상 1~16번(재현 조건, 원인, 영향, 수정안, GitHub 이슈 번호). 10~13번은 3주차 5-seed 실행에서, 14~15번은 발표 자료의 추가 확인 항목에서, 16번은 최종 결과 검증에서 옴 |
| `docs/experiment/fixed-ratio-check.md` | 고정 비율 스케줄러(ID 7) 검증: 목표와 실제 비율, 괴리 원인(TLP, cwnd/RTT, OLIA) |
| `docs/experiment/none-baseline-check.md` | `none` 기준선 점검(스케줄러 7종 seed 1, MinRTT·MinRTT-multi·RR seed 1~5), 해석 규칙 |
| `docs/experiment/bug-fix-before-after.md` | 버그 수정 전과 후의 5-seed 비교(완료 횟수, 완료 시간, 어느 수정이 효과를 냈나) |
| `docs/experiment/olia-vs-newreno.md` | 혼잡 제어 비교(EAT, 5-seed): 완료 시간, 창이 커지는 속도, 차이의 원인 |
| `docs/report/w3-seminar.md` | 3주차 중간 세미나: 코드 제약, 5-seed 결과, 워크스루, 문헌 2편, 합의 안건 |
| `docs/report/w3-weekly-report.md` | 3주차 주간 보고 |
| `plan/handover-scenario-design.md` | 핸드오버 시나리오 설계(3주차 STEP 2): 프로파일, 시나리오 H1~H4, 프로그램·sweep 구조, 세미나로 넘기는 것 |
| `plan/handover-scenario-tasks.md` | 위 설계의 구현 작업 목록(Task 1~6)과 공통 제약 |
| `plan/w3-remaining-plan.md` | 3주차 남은 작업 분석과 계획(Task 1~9) |
| `plan/w3-bug-fix-plan.md` | 버그 수정 계획과 진행 현황(이슈 #41~#51) |
| `docs/fix/<이슈>-<이름>.md` | 이슈별 수정 기록 |
| `../scratch/mpquic-sched-lab/` | 실험 프로그램(waf가 폴더 안 `.cc`를 묶어 `build/scratch/mpquic-sched-lab/mpquic-sched-lab` 하나로 빌드). `mpquic-sched-lab.cc` 인자·실행 순서·summary, `topology.*` 경로·토폴로지, `link-state.*` 링크 상태·events.csv, `scenarios.*` 시나리오, `timeseries.*` 시계열, `visual.*` NetSimulyzer·NetAnim. 변경 내용은 `CHANGES.md` |
| `plot_timeseries.py` | `timeseries.csv`를 변수별 그림(PNG)으로 |
| `plot_sweep.py` | sweep 결과 폴더 하나를 seed 전체로 집계한 그림과 표(`<결과 폴더>/plots/`) |
| `kpi.py` | sweep 결과 폴더에서 핸드오버 KPI(Layer B `baseline-handover.csv`, `kpi_summary.md`)와 Layer A 시계열(`layer_a/`) 계산 |
| `plot_3panel.py` | 1회 실행의 3단 그림: 링크 상태와 앱 멈춤 띠, 경로별 수신 속도(링크 속도와 비교), RTT·cwnd·전송 중, 누적 수신 |
| `plot_timeline.py` | 시나리오별 시간표 그림: 실행 1회가 한 줄. 앱 수신·멈춤, P0·P1 수신 속도, 종료 유형. `plot_sweep.py`가 자동으로 부름 |
| `plot_w3_summary.py` | 3주차 통과 기준 2개의 요약 그림: ID 7 배정·실제 비율과 RTT 비교, 5-seed 실행 결과·시간, 대표 seed 시계열 한 장 |
| `plot_paper.py` | 발표·논문용 그림(`wns3-draw-figures` 스타일, 영문, P0 파랑·P1 빨강). 실행별 시계열 6종(처리율, RTT, cwnd, 전송 중, 누적 수신, 재전송)과 `--kpi`로 스케줄러별 KPI 8종 |
| `plot_style.py` | 그림의 색, 국문 이름, 글꼴(한글 맑은 고딕, 영문·숫자 Times New Roman). `C:/Windows/Fonts/`의 `malgun.ttf`, `malgunbd.ttf`, `times*.ttf`를 `fonts/`에 복사해야 한다(git에는 넣지 않음). 처음 그릴 때 두 글꼴을 합친 `fonts/_TimesMalgun-*.ttf`를 만든다(약 16초) |
| `log_columns.py` | Layer A·B의 열 이름과 순서, `timeseries.csv` 읽기(예전 형식 포함) |
| `fix_compare.py` | 버그 수정 전후의 sweep 폴더 2개를 비교(종료 유형, 완료 시간, 앱 수신량) |
| `plot_before_after.py` | sweep 폴더 2개를 한 장으로 비교(시나리오별 완료 횟수와 완료 시간)와 표 |
| `fix_steps.py`, `fix_steps.json` | 버그를 하나씩 고쳐 가며 돌린 결과 폴더에 단계별 README(문제, 코드 전후, 결과), 비교 그림, 전체 요약(`README.md`, `steps.png`)을 만듦 |
| `fix_metrics.py` | 수정이 직접 바꾸는 값(RTT 수정이면 SRTT, 타이머 수정이면 타이머가 꺼진 시간 등)의 전후 비교. `python3 fix_metrics.py <이슈> <수정 전 폴더> <수정 후 폴더> -o cause.png`. `fix_steps.py`가 단계마다 부른다 |
| `ratio_check.py` | FixedRatio sweep의 목표·실제 비율 표와 그림 |
| `netsim_packets.py` | NetSimulyzer JSON에 패킷 비행 표시를 덧붙이는 후처리 |
| `run_sweep.py`, `scenarios.json` | 시나리오 × 스케줄러 × seed sweep 실행기와 시나리오·그룹 정의 |
| `CHANGES.md` | 3w-4w 코드 변경 기록(Task 1~6) |

1~4번 문서는 결론 → 실제 코드(파일·줄 번호와 인용) → 동작 설명 → 세미나 안건 순서다. 줄 번호는 커밋 `72f820d` 기준.

## 핸드오버 시나리오 실행 (3주차)

작업 브랜치 `feat/w3-handover-scenario`. 명령은 모두 컨테이너 `mpquic-ho` 안에서 실행한다(`docker exec -it mpquic-ho bash`).

### 빌드

```bash
cd /workspace/mpquic && ./waf build      # scratch만 바뀌었으면 수 분 이내
```

### 1회 실행 예

```bash
# 프로그램 직접 실행 (결과: --outPrefix 폴더의 summary.csv, events.csv, timeseries.csv, scheduler1-rx.txt, scheduler1-paths.txt)
cd /workspace/mpquic
LD_LIBRARY_PATH=build/lib build/scratch/mpquic-sched-lab/mpquic-sched-lab --profile=wifi5g --scenario=ho_fade \
  --SchedulerType=1 --Seed=1 --outPrefix=/tmp/one

# run_sweep.py로 1회 (scenarios.json 값 그대로, 결과: /tmp/one-sweep/runs.csv)
cd /workspace/mpquic/3w-4w
python3 run_sweep.py --scenarios wifi5g_ho_fade --schedulers MinRTT --seeds 1 --jobs 1 --out /tmp/one-sweep
```

- 시나리오: `none`, `ho_fade`, `ho_blackout`, `ho_mbb`(2초에 P1을 열고 5초에 P0를 `PATH_ABANDON`으로 닫음), `ho_mbb_emul`(링크 값만 바꾼 이전 방식), `ho_long`. 프로파일: `wifi5g`, `drone`. 그 밖의 인자는 `CHANGES.md` Task 1·3·4.
- 기본값(`maxSimTime` 60)으로 1회에 20~90초 걸린다(아래 표). 짧게 확인할 때는 `--dataSize=2000000 --maxSimTime=10`(3초 안팎).
- `python3 run_sweep.py --list`로 시나리오·그룹·스케줄러 목록, `--dry-run`으로 실행할 명령만 볼 수 있다.

### 로그: 과업지시서 4.2의 두 계층

어떤 시나리오와 스케줄러로 돌려도 열 이름과 순서가 같다. 정의는 `log_columns.py` 한 곳에 있다.

| 계층 | 파일 | 만드는 곳 | 열 |
|---|---|---|---|
| A (100 ms 시계열) | 실행 폴더의 `timeseries.csv` 앞 14열 | `mpquic-sched-lab` | `time_s, path_id, tx_bytes, rx_bytes, inst_thr_mbps, srtt_ms, cwnd_bytes, inflight_bytes, loss_pkts, retrans_pkts, subflow_state, target_ratio, actual_ratio, trigger_event` |
| A (대표 seed 1~3) | `layer_a/ts_<profile>_<scenario>_<sched>_seed<k>.csv` | `run_sweep.py`가 끝날 때 자동 | 위 14열만 |
| B (전체 seed) | `baseline-handover.csv` | `run_sweep.py`가 끝날 때 자동 | 실행 정보 뒤에 `fct_s, avg_thr_mbps, completed, stall_dur_s, min_thr_mbps, switch_time_s, reentry_time_s, bad_path_tx_ratio, retrans_ratio, p95_pkt_delay_ms, p99_pkt_delay_ms` |

- `baseline-handover.csv`의 `end_type`, `end_detail`은 실행이 어떻게 끝났는지다. 아래 "종료 유형" 참고.
- 한 행은 경로 하나의 구간 `(t - 0.1, t]`이다. `tx_bytes`, `rx_bytes`, `loss_pkts`, `retrans_pkts`는 **그 구간의 값**이다. 누적값은 뒤쪽 진단 열에 `_total`로 있다.
- `srtt_ms`는 시뮬레이터가 쓰는 SRTT다. 2026-12-28 이전 결과에서는 따로 계산한 EWMA이며, 같은 RTT가 반복되면 갱신되지 않아 실제보다 크거나 작을 수 있다(시뮬레이터 값은 `srtt_code_ms`).
- `loss_pkts`는 데이터 방향의 링크 손실·단절과 큐 드롭을 IP 패킷 단위로 센다. `retrans_pkts`는 QUIC 패킷 단위라 둘이 같지 않을 수 있다.
- `actual_ratio`는 그 구간의 송신 바이트 중 이 경로의 비율이며 모든 스케줄러에서 기록한다. `target_ratio`는 목표가 있는 FixedRatio만 값이 있고 나머지는 빈칸이다.
- `trigger_event`는 이벤트가 작용하기 시작한 구간에 한 번만 적는다(2.0 s 이벤트는 `time_s` 2.1 행).
- 미완료 실행의 `avg_thr_mbps`는 받은 바이트 ÷ `maxSimTime`이다.
- 2026-12-22 이전 형식의 `timeseries.csv`는 `log_columns.read_timeseries`가 새 이름으로 바꿔 읽는다. 원본 파일은 바꾸지 않는다.

### 종료 유형

`runs.csv`의 `status=incomplete`에는 성격이 다른 세 가지가 섞여 있어 `kpi.py`가 마지막 5초의 상태로 나눈다. 유형별 개수는 `kpi_summary.md` 맨 위에 있다.

| `end_type` | `end_detail` | 뜻 | 판정 |
|---|---|---|---|
| `completed` | | 정상 완료 | 앱이 데이터를 모두 받음 |
| `early_close` | | 조기 종료: 앱에 데이터가 덜 갔는데 연결이 닫힘 | 전송 중 데이터 0, 두 경로 모두 송신 없음 |
| `stalled` | `timer_off` | 멈춤: 다시 보낼 타이머가 꺼짐(버그 6번의 상태) | 앱 수신 없음, 미확인 데이터가 있는 경로의 손실 타이머가 5초 내내 꺼짐. 닫는 중인 경로는 제외 |
| `stalled` | `timer_on` | 멈춤: 타이머는 켜져 있음(버그 10번의 상태) | 앱 수신 없음, 그 밖의 경우 |
| `time_limit` | | 시간 부족: 느리지만 계속 받는 중 | 마지막 5초에도 앱 수신이 있음 |
| `crashed` | | 프로그램 강제 종료 | `status=failed` |
| `killed` | | `run_sweep.py`의 실행 시간 제한 초과 | `status=timeout` |

- `stalled`는 `maxSimTime` 시점의 상태이지 영구히 회복하지 못한다는 뜻이 아니다. 완료된 실행도 최대 37.1초 멈췄다가 이어진 적이 있다.
- 유형은 끝날 때의 상태만 본다. 버그 번호는 같은 상태를 만드는 버그이며 원인을 실행마다 확인한 것은 아니다.
- 시각 기준: CSV와 PNG는 앱 시각, NetSimulyzer·NetAnim·`ns-log.txt`·`scheduler<N>-rx.txt`는 시뮬레이션 시각(+`commStart`, 기본 1.0 s)이다. NetSimulyzer의 "링크 이벤트" 로그에는 둘 다 적는다.
- 버퍼(`timeseries.csv` 맨 뒤 두 열, 경로가 아니라 연결 전체 값이라 두 경로 행이 같음). `send_buffer_bytes`: 클라이언트에 남은 데이터(아직 안 보냄 + 재전송 대기, 전송 중은 제외). `recv_buffer_bytes`: 서버에 도착했지만 앞 데이터가 없어 앱에 못 넘긴 양. NetSimulyzer에서는 "데이터 위치"와 "수신 버퍼" 그래프로 보인다. 2026-12-23 이전 결과에는 없다.
- `--netsim`이면 NetSimulyzer 그래프, `--anim`이면 NetAnim 노드 카운터(Stats 탭)로도 볼 수 있다.
- 그림: `python3 plot_timeseries.py <실행 폴더>` → 변수마다 한 장(`timeseries/NN_<변수>.png`, 21장)과 모음 `timeseries.png`(P0 실선, P1 점선, 회색 = 단절, 주황 = 열화).

### 시각화 옵션

- `--anim=anim.xml` (`--animStart`, `--animStop`, 앱 시각): NetAnim. `--animMeta=1`이면 패킷마다 QUIC `PathID`·프레임 종류가 글자로 들어간다(파일이 크므로 구간을 짧게).
- `--netsim=out.json` (`--netsimInterval`): NetSimulyzer(모듈 v1.0.12). 3D 화면에 병목 링크 선(경로 색, 단절 중 회색), 그래프로 경로별 처리량·경로/링크별 MP_ACK·서버에 도착한 MP_ACK, 링크 이벤트 로그. 라우터 송신을 간격마다 하나씩 골라 `netsim-tx.csv`에 쓴다(화면에는 그리지 않음). Windows용 뷰어(https://github.com/usnistgov/NetSimulyzer/releases)에서 연다.
- 패킷이 날아가는 모습: `python3 netsim_packets.py out.json --events events.csv --summary summary.csv -o out_pkts.json`(같은 폴더의 `netsim-tx.csv`를 읽음)으로 후처리한 JSON을 연다(데이터=경로 색, ACK=같은 경로의 연한 색(P0 연한 파랑, P1 연한 빨강), 단절 중 잃은 패킷: 데이터=검정, ACK 방향=연한 검정, 시간은 늘린 값. 경로를 닫으면 그 경로의 점은 실제 도착 시각에 맞춰 사라진다).
- sweep에서는 `run_sweep.py --viz`를 붙이면 실행마다 `netsim.json`, `netsim_pkts.json`(패킷 비행 포함), `netsim-tx.csv`를 `raw/<실행>/`에 같이 보관한다. NetAnim용 `anim.xml`은 만들지 않는다(필요하면 프로그램을 `--anim=anim.xml`로 직접 실행). 결과 폴더 이름 끝에 `+viz`가 붙는다. `--viz` 없이 돌린 폴더에는 이어서 쓸 수 없다. 예: `python3 run_sweep.py --group w3-check --seeds 1 --viz`.
- 시각화는 결과에 영향을 주지 않는다. 다만 일부 조건은 시각화와 상관없이 같은 seed로도 결과가 조금 달라진다(`docs/handover-code-check-bug.md` 12번). 자세한 내용은 `CHANGES.md`.

### ns-3 로그 (`ns-log.txt`)

- 기본으로 모든 구성 요소의 error·warn 로그를 `--outPrefix` 폴더의 `ns-log.txt`에 저장한다(시각, 노드, 함수, 수준 접두어). `--nsLog`로 바꾼다: `off`, `warn`(기본), `quic-info`(QUIC 구성 요소만 info까지), `info`(모든 구성 요소 info까지).
- 크기·속도(wifi5g ho_blackout MinRTT, 앱 시각 1 s 기준): `warn` 약 0.5 MB(대부분 FlowMonitor의 "Not counting fragmented packets"), `quic-info` 약 60 MB·약 3배 느림, `info` 약 98 MB·약 5배 느림. 긴 실행이나 sweep에서는 `warn`으로 둔다. `level_all`은 ns-3 라우팅 로그에서 Segmentation fault가 나서 넣지 않았다.
- `run_sweep.py`는 `ns-log.txt`를 보관하지 않는다(`--keep-raw`일 때만).

### 3주차 5-seed 실행 (tmux)

```bash
docker exec -it mpquic-ho bash
tmux new -s w3check
cd /workspace/mpquic/3w-4w && python3 run_sweep.py --group w3-check --seeds 1-5
# 분리 Ctrl-b d, 다시 붙기 tmux attach -t w3check

# w3-check가 끝난 뒤 (같은 세션에서)
python3 run_sweep.py --group w3-sens --seeds 1-5
```

- `--jobs` 기본값은 CPU 수(컨테이너 `nproc` = 16)다.
- 결과 폴더: `3w-4w/results/<YYYYMMDD>_<tag>/`. tag 기본값은 그룹 이름이라 `results/<YYYYMMDD>_w3-check/`, `results/<YYYYMMDD>_w3-sens/`가 된다.
  - `runs.csv`: 실행마다 1줄(`status` ok / incomplete / failed / timeout, `wall_s`, `summary.csv` 열).
  - `meta.json`: 실행 명령, 커밋 해시, 시나리오 값.
  - `raw/<시나리오>__<스케줄러>__s<seed>/`: `summary.csv`, `events.csv`, `timeseries.csv`, `scheduler*-rx.txt`, `scheduler*-paths.txt`(failed·timeout은 stdout·stderr까지, `--viz`면 시각화 파일도).
- 집계 그림: `python3 plot_sweep.py results/<YYYYMMDD>_w3-check` → `plots/`에 완료 시간, 완료 횟수, 수신량, 마지막 수신 시각, 경로 비율, `none` 대비 차이, 시간별 그림(`plots/timeline/`은 실행마다 한 줄, `plots/timeseries/`는 seed 중앙값), `summary.csv`·`summary.md`.
- 진행 확인: `wc -l results/<YYYYMMDD>_w3-check/runs.csv`(헤더 포함 281줄이면 끝), `tail -3 results/<YYYYMMDD>_w3-check/runs.csv`.
- 중간에 끊겨도 같은 명령을 같은 날 다시 실행하면(또는 `--out`으로 같은 폴더를 주면) 이미 ok·incomplete인 실행은 건너뛴다.
- `3w-4w/results/`는 `3w-4w/.gitignore`로 git에서 빠진다. 결과는 `git add`하지 않는다.
- `--dataSize=0`(끝없이 보내기, 완료 판정 없음)으로 정상 종료한 실행은 `completed=0`이어도 `status=ok`다.
- `--set profile=...`/`--set scenario=...`는 그 값을 이미 정한 항목(예: `wifi5g_ho_fade`)에 주면 오류로 멈춘다. 행 이름과 실제 조건이 달라지기 때문이다. 프로파일을 바꿔 돌릴 때는 `ho_fade`처럼 프로파일을 정하지 않은 항목을 쓴다.

### 출력 파일 읽는 법

- 시각: `summary.csv`(`fct_s`, `last_rx_s`)와 `events.csv`(`t_app_s`)는 앱 시각이다. `scheduler<N>-rx.txt` 2열은 시뮬레이션 시각(= 앱 시각 + `commStart`, 기본 +1.0 s)이다. 두 파일을 같은 축에 그릴 때는 rx.txt 시각에서 `commStart`를 뺀다.
- `scheduler<N>-rx.txt` 6열(처리량)은 1~2주차 `wns3-mpquic-two-path.cc`와 같은 정수 나눗셈(`rxBytes * 8 / 1024 / 1024`)이라 소수점이 버려진다. 형식은 1~2주차와 맞추려고 그대로 두었다. 처리량은 3열(누적 바이트)로 계산한다.
- `summary.csv`의 `p<k>_rx_bytes`는 FlowMonitor가 센 IP 수준 바이트다(헤더와 재전송 포함). 그래서 `rx_bytes`(앱이 받은 바이트)보다 크고, 경로 비율을 `pK / rx_bytes`로 계산하면 안 된다. `pK / (p0 + p1 + …)`로 계산한다.

### 알려진 제약

- `ho_fade`도 5-seed에서 절반 이상이 `completed=0`으로 끝났다(wifi5g 19/35, drone 18/35 + 중단 1). 원인은 단절과 다르며 `docs/handover-code-check-bug.md` 10번에 적었다. `ho_fade`의 완료 시간은 완료한 seed만의 값이므로 완료 횟수와 같이 읽는다.
- **패킷 크기는 1,400 B다**(#49, 2026-12-28). 전에는 1,460 B라 IP 조각으로 나뉘었다. 그때의 결과와 완료 시간을 직접 비교하지 않는다. 전처럼 돌리려면 `--ns3::QuicSocketBase::MaxPacketSize=1460`.
- **버그 수정(#41~#67) 뒤에는** 정상과 H1~H3 56회(7종, 프로파일 2개, seed 1)가 모두 완료된다(`docs/fix/`). 이 목록의 `ho_fade`, `ho_blackout`, `ho_mbb_emul`, `none` 설명은 고치기 전 동작이다.
- `ho_blackout`, `ho_mbb_emul`, `ho_long`은 P0 단절 뒤 수신이 멈춰 `completed=0`(`status=incomplete`)으로 끝난다. TLP 타이머가 두 번 뒤 멈추는 문제(`docs/handover-code-check-bug.md` 6번) 때문이다. 원칙대로 우회하지 않고 `rx_bytes`·`last_rx_s`만 기록한다. 이런 실행도 `maxSimTime`(60 s)까지 시뮬레이션이 돌기 때문에 시간이 걸린다.
- `none` 기준선은 스케줄러마다 크게 다르다. RR·EAT·MinRTT-multi는 wifi5g P0를 18~20 Mbps까지 쓰지만, MinRTT·Peekaboo·BLEST·ECF는 8~14 Mbps만 쓴다(MinRTT는 seed 5개 모두 MinRTT-multi보다 1.4~2배 늦음). 프로그램 문제가 아니라 MinRTT 계열 스케줄러 동작이며, 그래서 MinRTT에서는 `none`이 `ho_fade`보다 늦게 끝날 수 있다. 핸드오버 영향은 같은 스케줄러·seed의 `none`과 비교한다. 자세한 표와 해석 규칙은 `docs/experiment/none-baseline-check.md`.

### 미정 사항

- seed: 1~2주차와 같이 `RngSeedManager::SetSeed (seed)`로 seed를 바꾼다(`RngRun`은 1 고정). 2026-12-21에 이 방식을 유지하기로 정했다(4주차 30-seed도 같음). 이 방식에서는 seed끼리 손실 위치가 일부 겹칠 수 있다는 점만 기억해 둔다.

### 실행 시간 측정 (Task 6, MinRTT seed 1)

`python3 run_sweep.py --group w3-check --schedulers MinRTT --seeds 1 --jobs 1 --out /tmp/w3-timing`, 커밋 `2e7da9a`, 기본 인자(`maxSimTime` 60). 한 번에 1개씩 돌렸고 8회 합계 517 s.

| 시나리오 | status | completed | fct_s | rx_bytes | wall_s |
|---|---|---|---|---|---|
| `wifi5g_none` | ok | 1 | 20.62 | 25,000,000 | 87.27 |
| `wifi5g_ho_fade` | ok | 1 | 13.63 | 25,000,000 | 81.11 |
| `wifi5g_ho_blackout` | incomplete | 0 | | 3,796,674 | 53.77 |
| `wifi5g_ho_mbb_emul` | incomplete | 0 | | 10,588,418 | 90.63 |
| `drone_none` | ok | 1 | 13.39 | 20,000,000 | 64.55 |
| `drone_ho_fade` | ok | 1 | 13.46 | 20,000,000 | 59.39 |
| `drone_ho_blackout` | incomplete | 0 | | 3,424,086 | 22.58 |
| `drone_ho_mbb_emul` | incomplete | 0 | | 7,788,250 | 57.93 |

평균 64.65 s/회.

### KPI와 3단 그림

```bash
cd /workspace/mpquic/3w-4w
D=results/<날짜>_w3_handover
python3 plot_sweep.py $D                           # KPI 그림(07_stall, 08_switch, 09_bad_path)과 시간표 그림(timeline/)
python3 kpi.py $D                                  # KPI만 다시 계산할 때 (sweep이 끝나면 자동으로 한 번 계산됨)
python3 plot_3panel.py $D/raw/*_ho_*__s1 --out $D/plots/panel3
python3 plot_paper.py $D/raw/*_ho_*__s1 --kpi $D --out results/<날짜>_w3_paper_figs
R=results/<날짜>_w3_ratio
python3 plot_w3_summary.py --check $D --ratio ${R}_cc1 ${R}_cc0 --rtt ${R}_rtt/rtt_control.csv --out results/<날짜>_w3_summary
```

- KPI 정의와 계산 구간은 `kpi.py` 머리말에 있다. 도달하지 못한 시간은 0이 아니라 빈칸이다. `stall_dur_s`와 `min_thr_mbps`는 앱 수신 속도로 잰다. `ho_long`의 계산 구간은 아직 정하지 않아 이벤트 KPI가 빈칸이다.
- `switch_time_s`, `reentry_time_s`는 경로(IP) 수신 속도로 잰다. 앱 수신이 멈춰 있어도 짧게 나올 수 있으므로 `stall_dur_s`와 함께 읽는다.
- 2026-12-22 이전에 만든 폴더에는 앱 수신량이 없어 `stall_dur_s`, `min_thr_mbps`, `retrans_ratio`, 패킷 지연이 빈칸이다.
- 시각 지정 비율 전환: `run_sweep.py --group w3-ratio-ho --schedulers FixedRatio`. 직접 실행할 때는 `--SchedulerType=7 --ratio=70:30 --ratioAt=2.0=0:100,4.0=70:30`(앱 시각).

### 예상 소요 시간

실측: `w3-check` 5-seed 280회는 16개 병렬로 2,363 s(약 39 분)였고, 병렬 때 1회 평균은 132 s였다(2026-12-22).

| 그룹 | 실행 수 | 1회 값(s) | 직렬 합계 | 16개 병렬(이상적) | 여유 ×2 |
|---|---|---|---|---|---|
| `w3-check` (5-seed) | 8 × 7 × 5 = 280 | 64.65 (8개 평균) | 5.0 h | 19 분 | 38 분 |
| `w3-sens` (5-seed) | 6 × 7 × 5 = 210 | 38.17 (`ho_blackout` 2개 평균) | 2.2 h | 8 분 | 17 분 |
| `w4-main` 본 실험 (30-seed) | 2 × 3 × 7 × 30 = 1,260 | 60.90 (H1~H3 6개 평균) | 21.3 h | 80 분 | 160 분 |
| `w4-main` 민감도 (30-seed) | 6 × 7 × 30 = 1,260 | 38.17 (`ho_blackout` 2개 평균) | 13.4 h | 50 분 | 100 분 |
| `w4-main` 합계 | 2,520 | | 34.7 h | 2.2 h | 4.3 h |
| `w4-long` (30-seed, 추정) | 2 × 7 × 30 = 420 | 210.75 (`ho_fade` × 3) | 24.6 h | 92 분 | 3.1 h |

가정
- 1회 값은 MinRTT seed 1의 값이다. 다른 스케줄러·seed는 수신량과 멈추는 시점이 달라 1회 시간이 다를 수 있다. `w3-check` 5-seed 결과의 `wall_s`로 다시 계산한다.
- 16개 병렬은 직렬 합계 ÷ 16이다. 컨테이너 `nproc` = 16이지만 CPU는 i9-9900K 8코어 16스레드(하이퍼스레딩)라, 병렬 실행 때 1회 시간이 `--jobs 1` 측정값보다 길어진다. 그래서 물리 코어 8개 기준(×2)을 여유 값으로 같이 적었다.
- `w3-sens`의 `hoDur` 0.5 / 2.0 / 4.0은 모두 `hoDur` 2.0 측정값으로 계산했다.
- `w4-main`은 프로파일 2개 × H1~H3 × 7종 × 30 + 민감도 6개(`ho_blackout` `hoDur` 3개 × 프로파일 2개) × 7종 × 30으로 가정했다. 세미나에서 프로파일이나 민감도 범위가 바뀌면 다시 계산한다. `none`을 30-seed로 같이 돌리면 420회, 직렬 8.9 h(16개 병렬 33 분)가 더 든다(`none` 2개 평균 75.91 s).
- `w4-long`(`ho_long`)은 측정하지 않았다. 전송량이 `ho_fade`의 3배(wifi5g 75,000,000 B, drone 60,000,000 B)라 `ho_fade` 1회 값을 3배 해 추정했다(wifi5g 243.3 s, drone 178.2 s). 실제로는 15 s 단절 뒤 수신이 멈추면(`completed=0`) 이보다 짧을 수 있다. 1회 timeout(`--timeout` 기본 900 s)보다는 짧다.
