# 핸드오버 시나리오 구현 Task 계획

> 실행 방식: 승인 뒤 Task 순서대로 진행한다. 각 Task는 체크박스(`- [ ]`)로 진행 상황을 표시한다. Task 하나가 끝날 때마다 사용자 검토를 받고 커밋한다(push는 승인 뒤).

- **목표**: 과업지시서 3절의 프로파일 2개(`wifi5g`, `drone`) × 시나리오(`ho_fade`, `ho_blackout`, `ho_mbb_emul`, `ho_long`)를 하나의 실험 프로그램과 sweep 스크립트로 돌릴 수 있게 만든다.
- **구조**: `scratch/wns3-mpquic-two-path.cc`를 바탕으로 새 실험 프로그램 `scratch/mpquic-sched-lab.cc`를 만든다. 경로 설정·노드·링크·주소를 반복문으로 만들고, 시나리오 이벤트는 경로별 링크 상태 변경으로 적용한다. sweep은 `1w-2w/run_sweep.py`를 `3w-4w/`에 복사해 고친다.
- **기술**: ns-3.33-dev(mpquic-ns3 포크, waf, C++11, debug 빌드), Python 3(컨테이너 `mpquic-ho`, pandas 있음, pytest 없음 → `unittest`)
- **설계 문서**: `3w-4w/plan/handover-scenario-design.md` (이 계획은 그 문서를 구현한다. 둘을 함께 읽는다)

## 공통 제약

- `src/quic`은 건드리지 않는다. 사전 점검 버그(`docs/handover-code-check-bug.md` 1~9번)도 고치지 않는다(2026-12-21 결정). ID 7 스케줄러 등록은 이 계획 범위 밖(STEP 3)이다.
- `scratch/wns3-mpquic-two-path.cc`와 `1w-2w/` 아래 파일은 바꾸지 않는다.
- 시각 기준: 서버 앱 시뮬레이션 0 s 시작, 클라이언트 앱 `--commStart`(기본 1.0 s) 시작 = **앱 시각 0 s**. 이벤트·`maxSimTime`·`fct_s`·`events.csv` 시각은 모두 앱 시각.
- 랜덤 손실(프로파일 값, H1 열화 손실)은 **데이터 방향만**(라우터 B의 A쪽 장치 수신). 급단절만 **양방향**(라우터 A·B 양쪽 장치 수신 손실 1).
- 링크 방향 처리는 원래 코드(`wns3-mpquic-two-path.cc`)와 같게 한다(2026-12-21 검토 반영).
  - 손실: 데이터 방향만(위 항목). 원래 코드도 병목 서버 쪽 장치(`d1d8.Get(1)`, `d6d9.Get(1)`)에만 오류 모델을 건다.
  - 대역폭: 처음 설정은 병목 양쪽 장치(`p2p.Install` 때 같은 값), **이벤트 변경은 라우터 A쪽 장치(데이터 방향)만**. 원래 `ModifyLinkRate`(66~69줄)도 `ptp->Get(0)`만 바꾼다. ACK 방향은 처음 값 그대로다.
  - 지연: 채널 `Delay` 속성 → 양방향 같은 값(`point-to-point-channel.cc` 98~102, 방향과 무관하게 `txTime + m_delay`). 원래 코드와 같다.
  - 지연 값은 `Time::FromDouble (ms, Time::MS)` (이 ns-3의 `MilliSeconds`는 정수·int64x64 오버로드만 있어 double을 넘기면 정수로 잘림)로 넣는다. 원래 코드는 `Time::FromInteger (…, Time::MS)`(315·316줄)라 소수점 아래가 버려졌다(예: 10.8 ms → 10 ms). 지시서 값은 정수 ms라 결과 차이는 없다.
  - 지연을 바꿔도 이미 링크에 올라간 패킷은 이전 지연으로 도착한다(지연은 송신 순간 도착 이벤트로 예약됨). 열화 이벤트 해석 때 참고한다.
- 링크 값은 지시서 값 그대로(설계 문서 3·4절). 0.1초 무작위 재설정 루프는 넣지 않는다. 경로 설정은 [a, b] 범위로 받되 프로파일 기본값은 a = b(고정).
- 빌드: `cd /workspace/mpquic && ./waf build` (scratch만 바뀌므로 수 분 이내). 30초 넘는 sweep·장시간 실행은 사용자가 tmux에서 한다. 에이전트는 단일 확인 실행(1회 1분 이내)만 한다.
- 코드를 바꾸면 `3w-4w/CHANGES.md`에 before/after(또는 diff)를 남긴다. 새 파일은 "새로 만듦"과 주요 구조만 적는다.

## 토폴로지·주소 (사용자 확정, 2026-12-21)

| 항목 | 규칙 |
|---|---|
| 노드 | 클라이언트 0, 서버 1, 경로 k 라우터 A = 2+2k, B = 3+2k |
| 링크 | 경로 k: 클라이언트–A(접속, 100 Mbps/0 ms), A–B(병목, 프로파일 값), B–서버(접속, 100 Mbps/0 ms) |
| 주소 | `10.<k+1>.<구간>.0/24`, 구간 1 = 클라이언트–A, 2 = A–B, 3 = B–서버. 각 구간 왼쪽 .1, 오른쪽 .2 |
| 인터페이스 | 클라이언트·서버 모두 경로 k = 인터페이스 k+1 (if0 루프백). 장치를 경로 순서대로 설치 |
| 접속 주소 | 서버 P0 주소 10.1.3.2, 포트 9 |
| 정적 라우팅 | 클라이언트: 10.n.3.2 → 10.n.1.2, if n / 서버: 10.n.1.1 → 10.n.3.1, if n. 라우터는 전역 라우팅 |
| 경로 판별 | FlowMonitor 5-tuple 주소 둘째 자리 − 1 (flow 번호 쓰지 않음) |

## 파일 구조

| 파일 | 역할 | Task |
|---|---|---|
| `scratch/mpquic-sched-lab.cc` (새로 만듦) | 실험 프로그램: 인자, 토폴로지, 앱, 링크 상태·이벤트, 시나리오, 요약 출력, 시각화 | 1~4 |
| `3w-4w/run_sweep.py` (1w-2w에서 복사 후 수정) | 스케줄러 × 프로파일 × 시나리오 × seed 실행, 결과 CSV | 5 |
| `3w-4w/scenarios.json` (새로 만듦) | sweep 그룹(`w3-check`, `w3-sens`, `w4-main`, `w4-long`) | 5 |
| `3w-4w/tests/test_run_sweep.py` (새로 만듦) | `summary.csv` 파싱·인자 조립 단위 시험 | 5 |
| `3w-4w/CHANGES.md` (새로 만듦) | 변경 기록 | 1~6 |
| `3w-4w/README.md` (수정) | 실행 방법, 결과 위치 | 6 |

한 파일 프로그램으로 두는 이유: ns-3 scratch는 `scratch/<이름>.cc` 하나가 프로그램 하나이고, 1~2주차 프로그램도 같은 방식이다. 파일 안에서 `struct PathSpec`, `struct PathLinks`, `struct LinkState`, 시나리오 함수로 나눈다.

## 검토 때 볼 위험

1. 인터페이스 순서가 어긋나면 경로 번호와 링크가 조용히 엇갈린다 → Task 1 시작 검사(중단)로 막는다.
2. 반복문으로 난수 객체를 만들면 경로 수에 따라 다른 경로의 손실 패턴이 바뀐다 → Task 2에서 스트림 번호 고정 + "경로 설정 하나 바꿔도 다른 경로 손실 위치 동일" 확인.
3. 끝나지 않는 실행이 CSV에서 빠지거나 완료로 섞인다 → Task 1 `completed=0` 확인, Task 5 시험.
4. 시각화를 켜면 결과가 바뀐다 → Task 4에서 켬/끔 `summary.csv` 비교.
5. 이벤트 시각이 시뮬레이션 시각으로 섞인다(1 s 차이) → Task 3에서 `events.csv` 시각 확인.

---

### Task 1: 토폴로지·앱·요약 출력 (`--scenario=none`)

**파일**: 새로 `scratch/mpquic-sched-lab.cc`, 새로 `3w-4w/CHANGES.md`

**만드는 것 (다음 Task가 씀)**
- `struct PathSpec { double rateA, rateB, delayA, delayB, loss; };` (Mbps, 편도 ms, 패킷 손실률)
- `std::vector<PathSpec> MakeProfile (const std::string &profile)` — `wifi5g`: P0 {25,25,5,5,0.0005}, P1 {15,15,20,20,0.001} / `drone`: P0 {20,20,6,6,0.0005}, P1 {12,12,25,25,0.002}. 그 밖의 이름은 `NS_FATAL_ERROR`.
- `struct PathLinks { Ptr<Node> ra, rb; NetDeviceContainer acc0, neck, acc1; Ipv4Address cliAddr, srvAddr; };` (`neck.Get(0)` = 라우터 A쪽, `neck.Get(1)` = 라우터 B쪽)
- `std::vector<PathLinks> BuildTopology (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathSpec> &spec)` — 위 토폴로지·주소 표대로 반복문으로 생성, 정적 라우팅 설정
- `void CheckInterfaceOrder (Ptr<Node> n, const std::vector<PathLinks> &paths, bool client)` — 인터페이스 k+1의 주소가 경로 k 주소가 아니면 `NS_FATAL_ERROR`
- CLI: `--profile --scenario --hoStart --hoDur --dataSize --maxSimTime --commStart --SchedulerType --Seed --CcType --outPrefix` (기본값은 설계 문서 6.1 표). 이 Task에서 `--scenario`는 `none`만 받는다.
- `--dataSize` 기본: `wifi5g` 25,000,000 / `drone` 20,000,000 (`ho_long`은 Task 3에서 75,000,000 / 60,000,000)
- 완료 판정: 서버 `PacketSink` `Rx` 누적 ≥ `dataSize`인 시각 → 1 s 뒤 `Simulator::Stop`. 아니면 시뮬레이션 시각 `commStart + maxSimTime`에 멈춤. `dataSize=0`이면 완료 판정 없음.
- 출력 (`--outPrefix` 아래)
  - `summary.csv` (헤더 + 1줄): `profile,scenario,scheduler_id,seed,ho_start_s,ho_dur_s,data_size,max_sim_time_s,comm_start_s,completed,fct_s,rx_bytes,last_rx_s,avg_thr_mbps,p0_rx_bytes,p1_rx_bytes,sim_wall_s`. 경로가 N개면 `p<k>_rx_bytes`를 k = 0..N−1로 늘린다. `fct_s`는 미완료면 빈칸.
  - `scheduler<N>-rx.txt`: 1~2주차와 같은 6열(flowId, t, rxBytes, rxPackets, lastDelay_ms, avgThr_Mbps)을 50 ms마다 경로별 데이터 flow로. 옆에 `scheduler<N>-paths.txt`(`path flowId`)를 쓴다.

- [x] **1-1** 1~2주차 프로그램의 QUIC 설정(`Config::SetDefault` 버퍼 4개, `EnableMultipath`, `CcType`, `SocketType`, 스케줄러 속성 5개)을 그대로 옮기고, 위 구조체·함수로 토폴로지를 만든다. 교차 트래픽 노드는 넣지 않는다. — ✅ `010dbfd`
- [x] **1-2** 빌드: `docker exec mpquic-ho bash -lc 'cd /workspace/mpquic && ./waf build 2>&1 | tail -3'` → `'build' finished successfully` — ✅ 현재 빌드도 성공(파일 분리 뒤 `build/scratch/mpquic-sched-lab/mpquic-sched-lab`)
- [x] **1-3** 확인 실행 (MinRTT, seed 1): — ✅ 재확인 2026-12-21: rc 0, completed 1, p0 20,879,615 / p1 5,603,167 B, avg 9.70 Mbps, paths.txt 경로 0 → flow 1, 경로 1 → flow 3
  `cd /tmp/lab-t1 && LD_LIBRARY_PATH=/workspace/mpquic/build/lib /workspace/mpquic/build/scratch/mpquic-sched-lab --profile=wifi5g --scenario=none --SchedulerType=1 --Seed=1`
  통과 기준: 종료 코드 0, `summary.csv`의 `completed=1`, `p0_rx_bytes`와 `p1_rx_bytes` 모두 0보다 큼, `avg_thr_mbps` ≤ 40(두 경로 합), `scheduler1-paths.txt`에 경로 0·1이 각각 하나의 flow로 나옴
- [x] **1-4** `--profile=drone`으로 같은 확인. `avg_thr_mbps` ≤ 32 — ✅ 재확인: rc 0, completed 1, avg 11.95 Mbps
- [x] **1-5** 미완료 경로 확인: `--dataSize=200000000 --maxSimTime=5` → `completed=0`, `fct_s` 빈칸, `rx_bytes` > 0, 종료 코드 0, 시뮬레이션이 앱 시각 5 s에 끝남 — ✅ 재확인: completed 0, fct_s 빈칸, rx 14,320,050 B, rc 0, sim_end_app_s=5
- [x] **1-6** 잘못된 값 확인: `--profile=lte` → 0이 아닌 종료 코드와 오류 메시지 — ✅ 재확인: rc 134, `Unknown --profile 'lte' (expected wifi5g | drone)`
- [x] **1-7** `CHANGES.md` 작성 → 사용자 검토 → 커밋 `3w-4w: mpquic-sched-lab topology, apps and run summary (scenario none)` — ✅ `010dbfd`, PR #1로 머지

### Task 2: 링크 상태 적용과 이벤트 기록

**파일**: 수정 `scratch/mpquic-sched-lab.cc`, `3w-4w/CHANGES.md`

**쓰는 것**: Task 1의 `PathLinks`, `PathSpec`
**만드는 것**
- `struct LinkState { double rateMbps; double delayMs; double loss; bool cut; };`
- `void ApplyLinkState (uint32_t k, const LinkState &s, const std::string &label)` — 라우터 A쪽 장치(`neck.Get(0)`, 데이터 방향) `DataRate`, 채널 `Delay`(`Time::FromDouble (ms, Time::MS)` (이 ns-3의 `MilliSeconds`는 정수·int64x64 오버로드만 있어 double을 넘기면 정수로 잘림)), 라우터 B쪽 장치(`neck.Get(1)`) 데이터 방향 오류 모델 손실률. `cut=true`면 라우터 A·B쪽 장치 모두 손실 1. `cut=false`로 돌아오면 라우터 A쪽 장치 손실 0, B쪽은 `loss`.
- 오류 모델: 경로마다 데이터 방향 `RateErrorModel` 1개와 단절용(A쪽 장치) 1개를 처음부터 만들어 두고, 이벤트 때는 `ErrorRate` 속성만 바꾼다(장치에 다시 붙이지 않음). 원래 코드는 오류 모델 하나(`em`)를 두 경로에 같이 걸어 손실률·난수 스트림을 공유했다. 프로파일은 경로마다 손실률이 달라 나눈다.
- 단위는 패킷(`ERROR_UNIT_PACKET`). `RateErrorModel` 기본값은 바이트(`error-model.cc` 157~158)이고 1~2주차 `LossRate`(0.000008 = 1500 B 패킷 약 1.2%)도 바이트당 확률이었다. 지시서 값(0.05% 등)은 패킷 손실률이므로 패킷 단위로 둔다(바이트 단위로 0.0005면 패킷 손실 50% 초과). 두 차이 모두 `CHANGES.md`에 적는다.
- 난수 스트림: 경로 k 데이터 방향 오류 모델의 `UniformRandomVariable`은 `SetStream (1000 + 10*k)`, 대역폭·지연 난수(a < b일 때만 씀)는 `1000 + 10*k + 1`, `+2`.
- `events.csv`: `t_app_s,path,label,rate_mbps,delay_ms,loss,cut` — `ApplyLinkState`가 부를 때마다 1줄. 앱 시각 0 s에 각 경로 초기 상태도 1줄씩 쓴다.
- `void ScheduleLinkState (double tApp, uint32_t k, LinkState s, std::string label)` — 시뮬레이션 시각 `commStart + tApp`에 `ApplyLinkState` 예약

- [x] **2-1** 구현. 초기 링크 설정도 `ApplyLinkState(k, profile 값, "init")`로 통일한다. — ✅ `72a6fb6`
- [x] **2-2** 빌드 (Task 1-2와 같음)
- [x] **2-3** 재현성: 같은 인자 2회(`--scenario=none --Seed=3`)의 `summary.csv`에서 `sim_wall_s`를 뺀 값이 같다. `--Seed=4`는 `p0_rx_bytes` 또는 `fct_s`가 다르다. — ✅ 재확인: Seed 3 두 번 summary 같음(sim_wall_s 제외), Seed 4는 fct 9.836 / p0 16,761,613(Seed 3: 10.380 / 20,437,263)
- [x] **2-4** 스트림 독립성: 임시로 P1 손실만 0으로 바꾼 실행(디버그 인자 `--debugP1Loss=0`, 확인 뒤 지움)과 원래 실행에서, 라우터 B 장치 `PhyRxDrop` 트레이스로 본 P0 손실 시각 목록이 같다. — ✅ 재확인(임시 디버그 코드, 확인 뒤 되돌림): 시각이 아니라 "P0 라우터 B에 도착한 몇 번째 패킷이 버려졌는지"로 비교. P1 손실 0과 원래 실행에서 P0 드롭 순번이 앞 19개 모두 같음(200, 1368, 2284, 4055, ...). 시각은 P1 손실이 트래픽 흐름을 바꾸므로 달라지는 게 정상이라 기준을 순번으로 바꿈
- [x] **2-5** `events.csv`에 `0,0,init,25,5,0.0005,0`과 `0,1,init,15,20,0.001,0`(wifi5g) 2줄이 있다. — ✅ 재확인: 두 줄 그대로
- [x] **2-6** `CHANGES.md` → 검토 → 커밋 `3w-4w: mpquic-sched-lab link state engine and events.csv` — ✅ `72a6fb6`, `e9b4d53`, PR #1

### Task 3: 시나리오 H1~H4

**파일**: 수정 `scratch/mpquic-sched-lab.cc`, `3w-4w/CHANGES.md`

**쓰는 것**: Task 2의 `ScheduleLinkState`, `LinkState`
**만드는 것**: `void ScheduleScenario (const std::string &scenario, const std::string &profile, double hoStart, double hoDur)` — `none`, `ho_fade`, `ho_blackout`, `ho_mbb_emul`, `ho_long`. 그 밖은 `NS_FATAL_ERROR`.

시나리오별 일정(앱 시각, 기본 `hoStart`·`hoDur`은 괄호 값). 열화 단계표는 설계 문서 4.1절 값을 그대로 쓴다.

| 시나리오 | 일정 |
|---|---|
| `ho_fade` (2.0, 2.0) | P0 단계 i = 0..3을 `hoStart + i·hoDur/4`에 적용 → `hoStart + hoDur + 3`에 P0 정상값 복귀 |
| `ho_blackout` (2.0, 2.0) | `hoStart`에 P0 `cut=true` → `hoStart + hoDur`에 P0 정상값 `cut=false` |
| `ho_mbb_emul` (2.0, 2.0) | 0 s P1 약한 5G {1 Mbps, 100 ms, 프로파일 P1 손실} → `hoStart`에 P1 정상값 → `hoStart + hoDur`에 P0를 ho_fade 마지막 단계 값으로 → `hoStart + hoDur + 1`에 P0 `cut=true`(복구 없음) |
| `ho_long` (5.0, 2.0) | `hoStart`에 P0를 ho_fade 단계 2 값(wifi5g 4/70/5%, drone 2/80/8%) → `hoStart + 10`에 P0 `cut=true` → `hoStart + 10 + hoDur`에 P0 단계 2 값으로 복구 → `hoStart + 20`에 P1 차폐(drone 2 Mbps/90 ms/6%, wifi5g 2.5 Mbps/72 ms/6%) + P0 정상값 |

- `ho_long`의 `dataSize` 기본: wifi5g 75,000,000 / drone 60,000,000. `hoStart + 10 + hoDur`의 P0 복구값(단계 2, 아직 실외)은 이 계획이 정한 값이다(설계 문서에 없음). 세미나 전에 바꿀 수 있다.
- 실행 결과에 `ho_mbb_emul`임을 남기기 위해 `summary.csv`의 `scenario` 열 값을 그대로 쓴다(이름에 `_emul`이 들어 있음).

- [x] **3-1** 구현 — ✅ `40fdb54`
- [x] **3-2** 빌드
- [x] **3-3** 시나리오마다 1회(wifi5g, MinRTT, seed 1, `--maxSimTime=15`, `ho_long`만 40)를 돌려 `events.csv`의 시각·값이 위 표와 같은지 확인. 예: `ho_fade`는 P0 줄이 `2,2.5,3,3.5,7` 시각에 나온다. — ✅ 재확인: ho_fade P0 2/2.5/3/3.5/7, ho_blackout 2(cut)/4, ho_mbb_emul P1 2, P0 4/5(cut), ho_long P0 5/15(cut)/17, 25 P1 차폐 + P0 복귀
- [x] **3-4** 인자 반영: `ho_blackout --hoStart=3 --hoDur=0.5` → P0 줄이 `3`(cut 1)과 `3.5`(cut 0) — ✅ 재확인: P0 3(cut 1), 3.5(cut 0)
- [x] **3-5** 각 실행의 `completed`, `rx_bytes`, `last_rx_s`를 표로 남긴다(통과 기준 아님. `ho_blackout`·`ho_mbb_emul`은 `completed=0`이 예상됨, 설계 문서 4.2·4.3절) — ✅ `CHANGES.md` Task 3 표. 재확인 값도 같음(ho_fade 1/25,000,000/13.630, ho_blackout 0/3,796,674/2.000, ho_mbb_emul 0/10,588,418/4.841, ho_long 0/17,898,606/15.156)
- [x] **3-6** `CHANGES.md` → 검토 → 커밋 `3w-4w: mpquic-sched-lab scenarios ho_fade, ho_blackout, ho_mbb_emul, ho_long` — ✅ `40fdb54`, PR #1

### Task 4: NetAnim 시각화

**파일**: 수정 `scratch/mpquic-sched-lab.cc`, `3w-4w/CHANGES.md`

**만드는 것**: 인자 `--anim=<파일>`(빈 값 = 끔, 기본), `--animStart`(앱 시각, 기본 0), `--animStop`(기본 5). `AnimationInterface`를 `--anim`이 있을 때만 만든다. `SetStartTime/SetStopTime`은 시뮬레이션 시각(`commStart` 더함).
- 노드 위치(고정): 클라이언트 (0, 50), 서버 (100, 50), 경로 k 라우터 A (30, 20+30k), B (70, 20+30k). 노드 설명: `Client`, `Server`, `P<k>-A`, `P<k>-B`.
- 패킷 메타데이터는 끈다(파일 크기).

- [x] **4-1** 구현, 빌드 — ✅ `2e7da9a`
- [x] **4-2** `--scenario=ho_blackout --anim=anim.xml --animStart=1.5 --animStop=4.5` 실행 → `anim.xml` 생성, 크기 기록 — ✅ 923,827 B (`CHANGES.md` Task 4)
- [x] **4-3** 같은 실행을 `--anim` 없이 → `summary.csv`(`sim_wall_s` 제외)가 4-2와 같다 — ✅ summary·events·rx 같음
- [x] **4-4** 사용자가 NetAnim으로 열어 노드 배치 확인(NetAnim 실행 환경은 사용자 쪽). 확인 결과를 `CHANGES.md`에 적고 커밋 `3w-4w: mpquic-sched-lab NetAnim option` — ✅ 사용자가 WSL NetAnim으로 확인("잘나온다"). 배치는 이후 P0 위·P1 아래로 바뀜(PR #12)

### Task 5: `3w-4w/run_sweep.py`, `scenarios.json`, 단위 시험

**파일**: 복사 후 수정 `3w-4w/run_sweep.py`, 새로 `3w-4w/scenarios.json`, 새로 `3w-4w/tests/test_run_sweep.py`

**쓰는 것**: Task 1~3의 CLI와 `summary.csv` 열
**만드는 것**
- `PROGRAM_ARGS = ["profile", "scenario", "hoStart", "hoDur", "dataSize", "maxSimTime", "commStart", "CcType"]`
- `parse_summary(path: Path) -> dict` — `summary.csv` 1줄을 dict로. 파일이 없거나 비면 `{"completed": ""}`와 `note="no summary.csv"`
- 실행 행 상태: 종료 코드 ≠ 0 → `failed`, 시간 초과 → `timeout`, `completed=0` → `incomplete`, 그 외 `ok`. 어느 경우든 행을 남긴다.
- 결과 열: 기존 공통 열(`scenario, scheduler, scheduler_id, seed, status, wall_s, returncode, note, cmd`) + `summary.csv` 열 전부
- 실행마다 `summary.csv`, `events.csv`, `scheduler*-rx.txt`, `scheduler*-paths.txt`는 항상 보관, 나머지는 `--keep-raw`일 때만
- 결과 폴더 기본: `3w-4w/results/<YYYYMMDD>_<tag>/`(지시서 6절 날짜별 폴더), `meta.json`에 커밋 해시·전체 명령(기존 기록 그대로)
- `scenarios.json` 그룹: `w3-check` = {wifi5g, drone} × {none, ho_fade, ho_blackout, ho_mbb_emul}, `w3-sens` = ho_blackout × hoDur {0.5, 2.0, 4.0} × {wifi5g, drone}, `w4-main`·`w4-long`은 자리만 두고 세미나 뒤 채운다. 스케줄러는 1~2주차 7종, `BLambda 200`·`BVar 0`은 1~2주차 기본값.

- [x] **5-1** 시험 작성 `3w-4w/tests/test_run_sweep.py` — ✅ `0843b4a`
  - `test_parse_summary_completed`: `completed=1, fct_s=9.5` 줄 → `{"completed": "1", "fct_s": "9.5", ...}`
  - `test_parse_summary_incomplete`: `completed=0, fct_s=` → 행 상태 `incomplete`, `fct_s == ""`
  - `test_parse_summary_missing`: 없는 파일 → `note == "no summary.csv"`
  - `test_build_args`: 시나리오 하나 → 인자 목록에 `--profile=wifi5g --scenario=ho_fade --hoStart=2.0 ... --SchedulerType=1 --Seed=3`
  - `test_groups`: `w3-check` 펼친 작업 수 = 2 × 4 × 7 × (seed 수)
- [x] **5-2** 실행해서 실패 확인: `docker exec -w /workspace/mpquic/3w-4w mpquic-ho python3 -m unittest tests.test_run_sweep -v` → 함수 없음으로 FAIL — ✅ SDD로 진행(당시 기록은 남아 있지 않아 재확인 불가)
- [x] **5-3** 구현 — ✅ `0843b4a`, `bc348ba`
- [x] **5-4** 같은 명령으로 PASS — ✅ 재확인: 단위 시험 OK(지금은 18개, `test_netsim_packets` 포함)
- [x] **5-5** `--group w3-check --seeds 1 --dry-run` → 명령 56줄 — ✅ 재확인: 56줄
- [x] **5-6** 작은 실제 실행: `--scenarios ho_fade --schedulers MinRTT --seeds 1 --set profile=wifi5g` → 결과 CSV 1행, `status`가 `ok` 또는 `incomplete`, 보관 파일 4종 존재 — ✅ 재확인: 1행 `ok`, fct 13.6299541, 보관 파일 5종(이후 `timeseries.csv` 추가)
- [x] **5-7** `CHANGES.md` → 검토 → 커밋 `3w-4w: run_sweep.py and scenarios.json for handover scenarios` — ✅ `0843b4a`, PR #1

### Task 6: 실행 시간 측정과 3주차 5-seed 실행 준비

**파일**: 수정 `3w-4w/README.md`, `3w-4w/CHANGES.md`

- [x] **6-1** 프로파일 2개 × 시나리오 4개를 MinRTT seed 1로 1회씩 돌려(병렬 1개) `wall_s`를 표로 남긴다. — ✅ MinRTT seed 1 8회 합계 517 s (`README.md` 측정표)
- [x] **6-2** 그 값으로 `w3-check`(280회), `w3-sens`(210회), `w4-main` 예상 소요 시간을 코어 수(컨테이너 `nproc` = 16) 기준으로 계산해 README에 적는다. — ✅ README 예상 소요 시간 표
- [x] **6-3** 사용자용 tmux 명령을 README에 적는다(세션 이름, `run_sweep.py --group w3-check --seeds 1-5`, 결과 폴더 확인 방법). — ✅ README tmux 명령(세션 `w3check`)
- [x] **6-4** 커밋 `3w-4w: README run commands and timing estimate`. push는 승인 뒤. — ✅ `35d66f5`, PR #1

### Task 7: NetSimulyzer (보류였으나 진행 완료)

1차 구성(Task 1~6) 뒤에 따로 진행한다. 지금 빌드에는 NetSimulyzer 모듈이 없다.
- [x] **7-1** ns-3.33-dev(waf, C++11)와 맞는 NetSimulyzer ns-3 모듈 버전 확인, 필요한 빌드 변경 정리 → 사용자 승인 — ✅ v1.0.0으로 시작(C++17 전환), 뒤에 v1.0.12로 올림(PR #6). v1.0.18은 ns-3.36 이상 전제
- [x] **7-2** 사용자가 `contrib/netsimulyzer` 설치 후 waf configure·build (tmux) — ✅ 서브모듈 `contrib/netsimulyzer`(PR #2), 빌드는 에이전트가 진행
- [x] **7-3** `--netsim=<파일>` 인자 추가, 노드 위치는 Task 4와 같게, 켬/끔 결과 동일 확인 — ✅ `--netsim`(PR #2), 켬/끔 결과 같음 확인

## 진행 현황 (2026-12-21)

- Task 1~7 완료(위 체크). Task 1~6은 PR #1, Task 7은 PR #2·#6으로 머지했다. 재확인은 현재 빌드(`9f059cd`)로 다시 돌린 값이다.
- [x] `w3-check` 5-seed 280회 실행과 집계 그림(2026-12-22, `results/20261222_w3_handover/`): ok 101, incomplete 178, failed 1.
- 아직 안 한 것: `w3-sens` 5-seed(단절 길이 민감도).
- 계획 밖에서 추가로 한 것(모두 PR로 머지)
  - [x] `none` 기준선 점검, seed 방식 `SetSeed` 확정 (PR #3)
  - [x] ACK 구분 보기: NetAnim `--animMeta`, NetSimulyzer MP_ACK 그래프 (PR #4)
  - [x] NetSimulyzer v1.0.12, 병목 링크 색(단절 중 회색), 송신 표시 (PR #6), 패킷 비행 후처리 `netsim_packets.py` (PR #7)
  - [x] 시계열 `timeseries.csv` 기본 기록과 그래프(NetSimulyzer, NetAnim 카운터, `plot_timeseries.py`) (PR #8~#11, #14, #16)
  - [x] 실험 프로그램 파일 분리 `scratch/mpquic-sched-lab/`, P0 위·P1 아래 배치, ho_mbb_emul 시계열 충돌 수정 (PR #12)

## 이 계획 범위 밖 (다음 계획)

- STEP 3: 100 ms 시계열(Layer A, **진행됨**: `timeseries.csv`), 핸드오버 KPI(Layer B: `stall_dur_s`, `min_thr_mbps`, `switch_time_s`, `reentry_time_s`, `bad_path_tx_ratio`, `retrans_ratio`, `p95_pkt_delay_ms`, 아직 안 함), ID 7 스케줄러(안 함), 3단 플롯(안 함, 변수별 그림은 있음), `stats.py` 연동(안 함)
- 단절 시점 진단용 관찰(1 ms 경로 상태, `NS_LOG`) — 3주차 5-seed 결과를 보고 대표 seed만
