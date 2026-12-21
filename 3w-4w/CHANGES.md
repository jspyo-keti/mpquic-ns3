# 3w-4w 변경 기록

## Task 1: 토폴로지·앱·요약 출력 (`--scenario=none`)

### 새로 만듦: `scratch/mpquic-sched-lab.cc`

`scratch/wns3-mpquic-two-path.cc`를 바탕으로 만든 새 실험 프로그램이다. 원래 파일은 바꾸지 않았다.

주요 구조

- `struct PathSpec { rateA, rateB, delayA, delayB, loss }`: 경로 하나의 병목 링크 값(Mbps, 편도 ms, 패킷 손실률).
- `MakeProfile (profile)`: `wifi5g`는 P0 {25,25,5,5,0.0005}, P1 {15,15,20,20,0.001}, `drone`은 P0 {20,20,6,6,0.0005}, P1 {12,12,25,25,0.002}. 다른 이름은 `NS_FATAL_ERROR`.
- `struct PathLinks { ra, rb, acc0, neck, acc1, cliAddr, srvAddr }`: 경로 하나의 라우터·장치·주소. `neck.Get(0)`은 라우터 A쪽, `neck.Get(1)`은 라우터 B쪽.
- `BuildTopology (cli, srv, spec)`: 경로마다 라우터 2개를 만들고 클라이언트–A(100 Mbps/0 ms), A–B(프로파일 값), B–서버(100 Mbps/0 ms)를 반복문으로 설치한다. 주소 할당, 클라이언트·서버 정적 경로, 라우터 전역 라우팅까지 한다.
- `CheckInterfaceOrder (node, paths, client)`: 인터페이스 k+1의 주소가 경로 k 주소가 아니면 `NS_FATAL_ERROR`. QUIC 멀티패스는 인터페이스 번호로 경로를 찾기 때문에 둔다.
- 완료 판정: 서버 `PacketSink`의 `Rx` 트레이스로 누적 바이트를 센다. `dataSize`에 이르면 그 시각이 완료 시각이고, 1 s 뒤 시뮬레이션을 멈춘다. 못 이르면 시뮬레이션 시각 `commStart + maxSimTime`에 멈춘다. `dataSize=0`이면 완료 판정을 하지 않는다.
- 출력(`--outPrefix` 아래)
  - `summary.csv`: 헤더와 1줄. `profile,scenario,scheduler_id,seed,ho_start_s,ho_dur_s,data_size,max_sim_time_s,comm_start_s,completed,fct_s,rx_bytes,last_rx_s,avg_thr_mbps,p0_rx_bytes,p1_rx_bytes,sim_wall_s`. 경로가 N개면 `p<k>_rx_bytes`가 N개다. 미완료면 `fct_s`는 빈칸.
  - `scheduler<N>-rx.txt`: 1~2주차와 같은 6열을 50 ms마다 경로별 데이터 flow(클라이언트 → 서버)마다 쓴다.
  - `scheduler<N>-paths.txt`: 첫 줄 `path flowId`, 그다음 데이터 flow마다 `경로 flowId`.
- CLI: `--profile`(wifi5g), `--scenario`(none만 받음), `--hoStart`(시나리오별, none은 2.0), `--hoDur`(2.0), `--dataSize`(wifi5g 25,000,000 / drone 20,000,000), `--maxSimTime`(60), `--commStart`(1.0), `--SchedulerType`(0), `--Seed`(1), `--CcType`(1, OLIA), `--outPrefix`(.).

### `wns3-mpquic-two-path.cc`와 다른 점

| 항목 | 원래 코드 | 새 코드 |
|---|---|---|
| 링크·노드 생성 | 경로마다 변수(`n1n8`, `d6d9`, `rate0a` 등)를 따로 씀 | 경로 설정 배열과 반복문. 경로 수 N을 늘릴 수 있음 |
| 링크 값 | 0.1 s마다 [a, b]에서 무작위로 다시 뽑는 루프 | 루프 없음. 프로파일 값 고정(`rateA`, `delayA`) |
| 지연 값 | `Time::FromInteger (…, Time::MS)` (소수점 버림) | `Time::FromDouble (ms, Time::MS)` (소수점 유지. 이 ns-3의 `MilliSeconds`는 `uint64_t`·`int64x64_t` 오버로드뿐이라(`nstime.h` 1297·1301) double을 넣으면 `uint64_t`로 바뀌어 소수점이 버려진다. Task 1의 `MilliSeconds (double)`은 Task 2 검토에서 고침) |
| 교차 트래픽 노드 | 노드 0, 2, 3, 7 (TCP 쪽 노드, 앱 없음) | 없음 |
| 노드 번호 | 클라이언트 4, 서버 5, 라우터 1·8·6·9 | 클라이언트 0, 서버 1, 경로 k 라우터 A = 2+2k, B = 3+2k |
| IP 주소 | 10.1.4~10.1.10 등 구간별로 임의 | `10.<k+1>.<구간>.0/24` (구간 1 = 클라이언트–A, 2 = A–B, 3 = B–서버), 왼쪽 .1, 오른쪽 .2 |
| 접속 주소 | 10.1.5.2:9 | 10.1.3.2:9 (P0 서버 주소) |
| 정적 경로 | 클라이언트 `10.1.5.2 → 10.1.9.2`처럼 병목 주소를 게이트웨이로 줌 | 클라이언트 `10.n.3.2 → 10.n.1.2, if n`, 서버 `10.n.1.1 → 10.n.3.1, if n` (바로 옆 라우터) |
| 앱 시작·종료 | 클라이언트 1 s 시작, 30 s 고정 종료 | 클라이언트 `--commStart`(기본 1.0 s) 시작, 완료 1 s 뒤 또는 `commStart + maxSimTime`에 종료 |
| 전송량 | `--Size` 기본 5,242,880 | `--dataSize`, 프로파일별 기본값 |
| 경로별 flow 구분 | flow 번호 1·3 고정 | FlowMonitor 5-tuple 목적지 주소 둘째 자리 − 1 (서버 주소로 가는 flow만) |
| rx.txt 6열 처리량 | 첫·마지막 수신 시각이 같으면 0으로 나눔(inf) | 그 경우 0을 씀 |
| 실행 요약 | 없음(NS_LOG 출력만) | `summary.csv`, `scheduler<N>-paths.txt` |
| 손실 | 오류 모델 하나(`em`, 바이트 단위)를 두 병목 서버 쪽 장치에 같이 걸음 | Task 1에서는 손실을 걸지 않음(프로파일 `loss` 값은 읽기만 함). 경로별 오류 모델은 Task 2 |
| 그 밖의 CLI | `BVar`, `BLambda`, `MabRate`, `Select`, `Rate*`, `Delay*`, `LossRate` | 없음. `BlestVar`·`BlestLambda`·`MabRate`·`Select`는 원래 기본값(2, 100, 52428800, 3)을 그대로 넣음 |

QUIC 설정(`Config::SetDefault` 버퍼 4개 40,000,000, `EnableMultipath`, `CcType`, `SocketType`, 스케줄러 속성 5개)은 원래 코드와 같다.

## Task 2: 링크 상태 적용과 `events.csv`

### `scratch/mpquic-sched-lab.cc` 추가 구조

- `struct LinkState { rateMbps, delayMs, loss, cut }`: 경로 하나의 병목 상태.
- `InstallErrorModels (paths)`: 경로마다 `RateErrorModel` 2개를 처음에 한 번 만들어 붙인다. 데이터 방향용은 라우터 B쪽 장치(`neck.Get(1)`) `ReceiveErrorModel`, 단절용은 라우터 A쪽 장치(`neck.Get(0)`) `ReceiveErrorModel`(평소 손실률 0). 둘 다 패킷 단위(`ERROR_UNIT_PACKET`). 이벤트 때는 `ErrorRate`만 바꾸고 다시 붙이지 않는다.
- `ApplyLinkState (k, s, label)`: 라우터 A쪽 장치 `SetDataRate`(데이터 방향만), 채널 `Delay` = `Time::FromDouble (delayMs, Time::MS)`(양방향, 소수점 유지), 데이터 방향 오류 모델 손실률 = `cut ? 1 : loss`, 단절용 오류 모델 = `cut ? 1 : 0`. 부를 때마다 `events.csv`에 1줄. 대역폭 0 이하, 지연 음수, 손실 [0, 1] 밖이면 `NS_FATAL_ERROR`.
- `ScheduleLinkState (tApp, k, s, label)`: 시뮬레이션 시각 `commStart + tApp`에 `ApplyLinkState`를 예약한다. 과거 시각이면 `NS_FATAL_ERROR`. (Task 3 시나리오가 쓴다. `--scenario=none`에서는 부르지 않는다.)
- 초기 상태: `InitialLinkState (k, spec)`이 [a, b]에서 값을 정한다(a < b일 때만 난수, 프로파일 기본값은 a = b라 난수를 쓰지 않음). 이 값으로 병목 양쪽 장치를 설치하고, 이어서 `ApplyLinkState (k, init, "init")`를 부른다(초기 설정 경로 통일).
- 난수 스트림(경로 k): 데이터 방향 오류 모델 `UniformRandomVariable` `SetStream (1000 + 10k)`, 대역폭 `1000 + 10k + 1`, 지연 `1000 + 10k + 2`, 단절용 오류 모델 `1000 + 10k + 3`(손실률이 0 또는 1이라 결과에 영향 없음. 자동 스트림 번호를 소비하지 않게 고정).
- `events.csv`(`--outPrefix` 아래, `std::setprecision (9)`): `t_app_s,path,label,rate_mbps,delay_ms,loss,cut`. 시각은 앱 시각이다. 초기 상태는 클라이언트 시작 전(시뮬레이션 0 s)에 적용되지만 앱 시각 0으로 적는다.

### 손실 처리: `wns3-mpquic-two-path.cc`와 다른 점

| 항목 | 원래 코드 | 새 코드 |
|---|---|---|
| 오류 모델 수 | `em` 하나를 두 병목 서버 쪽 장치(`d1d8.Get(1)`, `d6d9.Get(1)`)에 같이 걸음. 손실률·난수 스트림 공유 | 경로마다 데이터 방향 1개 + 단절용 1개. 프로파일 손실률이 경로마다 달라서 나눔 |
| 단위 | `RateErrorModel` 기본값 바이트(`error-model.cc` 157~158). `LossRate` 0.000008 = 1500 B 패킷 약 1.2% | 패킷(`ERROR_UNIT_PACKET`). 지시서 값(0.05% 등)은 패킷 손실률이다. 바이트 단위로 0.0005면 1500 B 패킷 손실이 50%를 넘는다 |
| 난수 스트림 | 자동 번호(오류 모델 생성 순서에 따라 바뀜) | 경로별 고정 번호(위). 다른 경로 손실률을 바꿔도 그 경로 손실 패턴(몇 번째 패킷이 버려지는지)이 바뀌지 않는다 |
| 단절 | 없음 | 라우터 A·B쪽 장치 모두 손실 1 (양방향) |

- `RateErrorModel`은 손실률이 0이나 1이어도 패킷마다 난수를 하나 뽑는다. 그래서 경로 k에 단절을 걸면 단절 동안 받은 패킷 수만큼 경로 k 데이터 방향 스트림이 진행해, 그 뒤 경로 k의 손실 순서가 바뀐다(다른 경로 스트림은 영향 없음).

### 그 밖의 변경 (Task 1 검토 반영)

- BLEST/ECF 속성: 1~2주차 sweep은 항상 `BLambda=200`, `BVar=0`(`1w-2w/scenarios.json` 기본값)을 넘겼다. 같은 조건으로 비교하려고 CLI `--BLambda`, `--BVar`를 두고 기본값을 맞췄다.

```diff
-  int bVar = 2;
-  int bLambda = 100;
+  int bVar = 0;
+  int bLambda = 200;
+  cmd.AddValue ("BLambda", "BLEST lambda (ns3::MpQuicScheduler::BlestLambda)", bLambda);
+  cmd.AddValue ("BVar", "BLEST/ECF var (ns3::MpQuicScheduler::BlestVar)", bVar);
```

- `summary.csv` 숫자를 `std::setprecision (9)`로 쓴다(`fct_s`·`last_rx_s` µs 해상도 유지).
- `--dataSize`: `-1`(CLI 기본값)만 프로파일 기본값. `-1`보다 작은 음수는 `NS_FATAL_ERROR`.
- `#include <algorithm>`, `<iomanip>`, `<map>` 추가.
- `--scenario` 기본값 줄에 Task 3에서 `ho_fade`로 바꾼다는 주석(설계 6.1).

## Task 3: 시나리오 `ho_fade`, `ho_blackout`, `ho_mbb_emul`, `ho_long`

### `scratch/mpquic-sched-lab.cc` 추가 구조

- `ScheduleScenario (scenario, profile, hoStart, hoDur)`: 시나리오 이벤트 목록(앱 시각, 경로, `LinkState`, 라벨)을 만들고 Task 2의 `ScheduleLinkState`로 예약한다. `none`은 이벤트 없음. 그 밖의 이름은 `NS_FATAL_ERROR`.
- `FadeStage (profile, i)`: 설계 4.1절 P0 열화 단계 i = 0..3. wifi5g {18/15/0.005, 10/35/0.02, 4/70/0.05, 1/120/0.12}, drone {14/20/0.01, 7/45/0.03, 2/80/0.08, 0.5/120/0.15} (Mbps / 편도 ms / 패킷 손실률, 데이터 방향).
- `g_normal`: 경로별 정상값 = 초기 상태(`init`). 복구·복귀 이벤트가 쓴다. `g_maxSimTime`: 종료 시각 확인용.
- `WithCut (s, cut)`: 같은 값에 `cut`만 바꾼 상태.

| 시나리오 | 이벤트 (앱 시각, 라벨) |
|---|---|
| `ho_fade` | `hoStart + i·hoDur/4` P0 `fade_stage<i>` (i = 0..3) → `hoStart + hoDur + 3` P0 정상값 `fade_recover` |
| `ho_blackout` | `hoStart` P0 정상값 + cut `blackout_cut` → `hoStart + hoDur` P0 정상값 `blackout_recover` |
| `ho_mbb_emul` | 0 P1 {1 Mbps, 100 ms, 프로파일 P1 손실} `mbb_p1_weak` (Task 4 C3 이후 init 행으로 대체) → `hoStart` P1 정상값 `mbb_p1_up` → `hoStart + hoDur` P0 단계 3 `mbb_p0_degrade` → `hoStart + hoDur + 1` P0 단계 3 + cut `mbb_p0_cut` (복구 없음) |
| `ho_long` | `hoStart` P0 단계 2 `long_p0_degrade` → `hoStart + 10` P0 단계 2 + cut `long_p0_cut` → `hoStart + 10 + hoDur` P0 단계 2 `long_p0_recover` → `hoStart + 20` P1 차폐(wifi5g 2.5/72/0.06, drone 2/90/0.06) `long_p1_shield` + P0 정상값 `long_p0_return` |

- 단절 이벤트의 대역폭·지연은 그 시점 값을 그대로 두고 `cut=1`만 켠다(`events.csv`에 그 값으로 남음).
- `hoStart + 10 + hoDur`의 P0 복구값(단계 2, 아직 실외)은 계획이 정한 값이다(설계 문서에 없음).
- 종료 시각 확인: 앱 시각이 `maxSimTime` 이상인 이벤트는 예약하지 않고, 그런 이벤트가 있으면 stderr에 한 줄 경고(`warning: events at or after maxSimTime <T> s are not applied: <label>@<t> ...`)를 쓴다. 오류로 끝내지 않는다.

### `main` 변경 (diff)

```diff
-  std::string scenario = "none";   // Task 3 switches the default to ho_fade (design 6.1)
-  double hoStart = -1.0;          // scenario dependent; none: 2.0
-  double hoDur = 2.0;
-  int64_t dataSize = -1;          // -1 = profile default
+  std::string scenario = "ho_fade";
+  double hoStart = -1.0;          // -1 = scenario default (ho_long 5.0, others 2.0)
+  double hoDur = -1.0;            // -1 = scenario default (2.0)
+  int64_t dataSize = -1;          // -1 = profile/scenario default
...
-  if (scenario != "none")
-    {
-      NS_FATAL_ERROR ("Unknown --scenario '" << scenario << "' (expected none)");
-    }
-  if (hoStart < 0)
-    {
-      hoStart = 2.0;
-    }
+  if (hoStart < 0)
+    {
+      hoStart = (scenario == "ho_long") ? 5.0 : 2.0;
+    }
+  if (hoDur < 0)
+    {
+      hoDur = 2.0;
+    }
...
-      dataSize = (profile == "wifi5g") ? 25000000 : 20000000;
+      if (scenario == "ho_long")
+        {
+          dataSize = (profile == "wifi5g") ? 75000000 : 60000000;
+        }
+      else
+        {
+          dataSize = (profile == "wifi5g") ? 25000000 : 20000000;
+        }
...
+  g_maxSimTime = maxSimTime;
...
+  g_normal = init;
+  ScheduleScenario (scenario, profile, hoStart, hoDur);
```

- CLI 도움말: `--scenario`에 다섯 이름, `--hoStart`·`--hoDur`·`--dataSize`에 `-1` = 시나리오별 기본값을 적었다.
- `hoStart`·`hoDur`는 CLI 기본값 `-1`(음수)이면 시나리오 기본값으로 채운다. `summary.csv`의 `ho_start_s`·`ho_dur_s`는 채운 뒤의 실제 값이다.
- Task 1의 "`none`만 받음" 검사는 없앴다. 시나리오 이름 검사는 `ScheduleScenario`가 한다.

### 첫 확인 결과 (seed 1, MinRTT, not a baseline)

wifi5g, `--SchedulerType=1 --Seed=1`. 한 번씩만 돌린 값이라 기준선이 아니다.

| 실행 | maxSimTime | completed | rx_bytes | last_rx_s |
|---|---|---|---|---|
| `ho_fade` | 15 | 1 | 25000000 | 13.6299541 |
| `ho_blackout` | 15 | 0 | 3796674 | 1.99987516 |
| `ho_mbb_emul` | 15 | 0 | 10588418 | 4.84135492 |
| `ho_long` | 40 | 0 | 17898606 | 15.1561221 |
| `ho_blackout --hoStart=3 --hoDur=0.5` | 15 | 0 | 4920202 | 2.99809652 |

- `ho_blackout`·`ho_mbb_emul`의 `completed=0`은 설계 4.2·4.3절 예상과 같다(P0 단절 뒤 수신이 멈춤). `ho_long`도 `long_p0_cut`(15 s) 직후 수신이 멈췄다(설계 4.4절 예상: t=15 s 단절에 bug 6). 우회하지 않았다.

## Task 4: NetAnim 옵션과 인자 검사

### `scratch/mpquic-sched-lab.cc` 추가 구조

- 인자 `--anim=<파일>`(빈 값 = 끔, 기본), `--animStart`(앱 시각, 기본 0), `--animStop`(앱 시각, 기본 5). `--anim`이 있을 때만 `AnimationInterface`를 만든다(`new`, `Simulator::Destroy` 뒤 `delete`). `--anim`이 있으면 `animStart >= 0`, `animStop > animStart`가 아니면 `NS_FATAL_ERROR`.
- `SetStartTime`/`SetStopTime`은 시뮬레이션 시각 `commStart + animStart`/`commStart + animStop`.
- 고정 위치(`AnimationInterface::SetConstantPosition`): 클라이언트 (0, 50), 서버 (100, 50), 경로 k 라우터 A (30, 20+30k), B (70, 20+30k). 노드 설명 `Client`, `Server`, `P<k>-A`, `P<k>-B`. `EnablePacketMetadata (false)`.
- `#include "ns3/netanim-module.h"` 추가. scratch 프로그램은 waf가 모든 모듈을 링크하므로 빌드 설정 변경은 없다.

### Task 3 검토 반영 (C1~C3)

```diff
-  if (hoStart < 0)
+  if ((hoStart < 0 && hoStart != -1.0) || (hoDur < 0 && hoDur != -1.0))
+    {
+      NS_FATAL_ERROR ("--hoStart and --hoDur must be >= 0, or -1 for the scenario default");
+    }
+  if (hoStart == -1.0)
...
-  if (hoDur < 0)
+  if (hoDur == -1.0)
...
+  if (scenario == "ho_long" && hoDur >= 10)
+    {
+      NS_FATAL_ERROR ("ho_long: --hoDur must be < 10 (P0 recover at hoStart+10+hoDur would be at "
+                      "or after the P1 shield / P0 return at hoStart+20)");
+    }
...
-      LinkState weak = {1, 100, p1.loss, false};
       LinkState p0Fade = FadeStage (profile, 3);
-      ev.push_back ({0.0, 1, weak, "mbb_p1_weak"});
...
+  g_normal = init;
+  std::vector<LinkState> start = init;
+  if (scenario == "ho_mbb_emul")
+    {
+      start[1] = MbbP1Weak (init[1]);   // {1 Mbps, 100 ms, P1 loss}
+    }
   for (uint32_t k = 0; k < paths.size (); ++k)
     {
-      ApplyLinkState (k, init[k], "init");
+      ApplyLinkState (k, start[k], "init");
     }
-  g_normal = init;
```

- C1: `--hoStart`/`--hoDur`는 정확히 `-1`만 "미지정"이다. 그 밖의 음수는 `NS_FATAL_ERROR`(`--dataSize`와 같은 방식).
- C2: `ho_long`에서 `hoDur >= 10`이면 `NS_FATAL_ERROR`(P0 복구가 P1 차폐·P0 복귀 시점 이후가 됨).
- C3: `ho_mbb_emul`의 P1 처음 상태가 약한 5G 상태다. `events.csv`에 P1 `init` 행이 `1, 100`으로 찍히고, Task 3 표(위)의 `mbb_p1_weak` 행은 더 이상 없다. 장치 설치 값(ACK 방향 대역폭 포함)은 정상값 그대로이고, 적용 시점만 앱 시각 0(시뮬레이션 `commStart`)에서 시뮬레이션 0 s로 당겨졌다(그 사이 트래픽 없음). 같은 인자로 이전 바이너리와 `summary.csv`(`sim_wall_s` 제외)·`scheduler1-rx.txt`가 같았다.

### 확인 결과 (wifi5g, MinRTT, seed 1)

- `--scenario=ho_blackout --dataSize=5000000 --maxSimTime=10 --anim=anim.xml --animStart=1.5 --animStop=4.5`: `anim.xml` 923,827 B. 같은 실행을 `--anim` 없이 돌린 결과와 `summary.csv`(`sim_wall_s` 제외)·`events.csv`·`scheduler1-rx.txt`가 같았다.
- 4-4(사용자 NetAnim 확인)는 통제자 결정(C4)으로 XML 검사로 대신했다: `<node>` 6개(2+2N, N=2), 위치·설명 모두 위 값과 일치, 패킷 기록 시각 2.500~5.496 s(시뮬레이션 시각 = 앱 1.5~4.5 s 창). NetAnim으로 여는 확인은 PR 때 사용자가 한다.

## Task 6: 실행 시간 측정과 README 실행 방법

코드 변경 없음(`scratch/mpquic-sched-lab.cc`, `run_sweep.py`, `scenarios.json` 그대로, 커밋 `2e7da9a` 빌드).

- 측정: `python3 run_sweep.py --group w3-check --schedulers MinRTT --seeds 1 --jobs 1 --out /tmp/w3-timing`. 8회 모두 정상 종료(ok 4, incomplete 4), 합계 517 s, 평균 64.65 s/회(22.58~90.63 s). 표는 `README.md` "실행 시간 측정".
- `README.md`
  - 문서 표에 `docs/handover-code-check-bug.md`, `plan/handover-scenario-design.md`, `plan/handover-scenario-tasks.md`, `../scratch/mpquic-sched-lab.cc`, `run_sweep.py`·`scenarios.json`, `CHANGES.md` 행 추가.
  - 새 절 "핸드오버 시나리오 실행 (3주차)": 빌드, 1회 실행 예, tmux 5-seed 명령(세션 `w3check`), 결과 폴더(`3w-4w/results/<YYYYMMDD>_<tag>/`), 알려진 제약(단절 시나리오 `completed=0`, bug 6번), 미정 사항(seed `SetSeed` 유지 / `RngRun` 방식은 4주차 30-seed 전에 결정), 측정표, `w3-check`·`w3-sens`·`w4-main`·`w4-long` 예상 소요 시간과 가정.
- 예상(16개 병렬, 이상적 / 물리 8코어 기준 ×2): `w3-check` 19 / 38 분, `w3-sens` 8 / 17 분, `w4-main` 2.2 / 4.3 h, `w4-long` 1.5 / 3.1 h(`ho_fade` × 3 추정).

## 최종 검토 반영 (브랜치 전체 검토)

### 코드

1. `run_sweep.py` `row_status`: `dataSize=0`(끝없이 보내기, 완료 판정 없음)인 실행은 프로그램이 `completed=1`을 쓰지 않는다. 정상 종료(종료 코드 0, timeout 아님)면 `incomplete`가 아니라 `ok`로 적는다. 테스트 `test_continuous_mode_is_ok`.

```diff
     c = str(summary.get("completed", "")).strip()
     if c == "0":
-        return "incomplete"
+        return "ok" if str(summary.get("data_size", "")).strip() == "0" else "incomplete"
```

2. `run_sweep.py` `--set profile=...`/`--set scenario=...`: 그 키를 scenarios.json 항목(자기 `params`나 `base` 사슬, `defaults` 제외)이 이미 정했으면 오류로 멈춘다. 예: `--group w3-check --set profile=drone`은 drone 조건을 `wifi5g_ho_fade` 이름 행으로 적게 된다. `ho_fade`처럼 `profile`을 `defaults`에서 받는 항목에는 그대로 쓸 수 있다. 테스트 `test_set_label_override_rejected`.

```diff
+LABEL_ARGS = ("profile", "scenario")
+
+def entry_keys(raw, name):
+    """Program args an entry sets itself or through its "base" chain (not from "defaults")."""
+    keys = set()
+    while name in raw:
+        s = raw[name]
+        keys |= set(s.get("params", {})) | (set(s) & set(PROGRAM_ARGS))
+        name = s.get("base")
+    return keys
+
+def check_label_overrides(names, overrides, path=None):
+    raw = json.loads(Path(path or SCENARIO_FILE).read_text(encoding="utf-8"))["scenarios"]
+    for k in LABEL_ARGS:
+        if k not in overrides:
+            continue
+        bad = [n for n in names if k in entry_keys(raw, n)]
+        if bad:
+            raise SystemExit(f"--set {k}={overrides[k]}: scenario entries {bad} already set {k} ...")
 ...
         overrides[k] = parse_value(v)
+    check_label_overrides(names, overrides)
```

3. `scratch/mpquic-sched-lab.cc` NetAnim: 라우터 노드를 노드 번호(`NodeList` 2+2k, 3+2k) 대신 경로 k의 병목 장치에서 얻는다. `SetMaxPktsPerTraceFile (10000000)`: 기본값 100,000개를 넘으면 `anim.xml`이 다른 파일로 넘어가는데 알리지 않으므로 크게 잡았다.

```diff
-          AnimationInterface::SetConstantPosition (NodeList::GetNode (2 + 2 * k), 30, 20 + 30 * k);
-          AnimationInterface::SetConstantPosition (NodeList::GetNode (3 + 2 * k), 70, 20 + 30 * k);
+          AnimationInterface::SetConstantPosition (paths[k].neck.Get (0)->GetNode (), 30, 20 + 30 * k);
+          AnimationInterface::SetConstantPosition (paths[k].neck.Get (1)->GetNode (), 70, 20 + 30 * k);
         }
       anim = new AnimationInterface (animFile);
+      anim->SetMaxPktsPerTraceFile (10000000);   // default 100,000 would roll over to a new file silently
 ...
-          anim->UpdateNodeDescription (2 + 2 * k, a.str ());
-          anim->UpdateNodeDescription (3 + 2 * k, b.str ());
+          anim->UpdateNodeDescription (paths[k].neck.Get (0)->GetNode (), a.str ());
+          anim->UpdateNodeDescription (paths[k].neck.Get (1)->GetNode (), b.str ());
```

- 확인(wifi5g `ho_blackout`, MinRTT, seed 1, `--dataSize=5000000 --maxSimTime=10 --anim=anim.xml --animStart=1.5 --animStop=4.5`): `anim.xml` 923,827 B(Task 4와 같음), 노드 설명 `Client`/`Server`/`P0-A`/`P0-B`/`P1-A`/`P1-B`가 id 0~5에 붙음. `--anim` 없이 돌린 결과와 `summary.csv`(`sim_wall_s` 제외)·`events.csv`·`scheduler1-rx.txt`가 같았다.

### 문서·설정

- `3w-4w/.gitignore` 추가(`results/`, `__pycache__/`, `*.pyc`, `1w-2w/.gitignore`와 같음).
- `README.md` 알려진 제약: `none` 기준선이 P0를 다 쓰지 못함(MinRTT seed 1에서 wifi5g P0 25 Mbps 중 약 10, drone 20 중 약 11). 그래서 `none`(20.6 s)이 `ho_fade`(13.6 s)보다 늦게 끝남. 프로그램 버그가 아니고 QUIC 스택 쪽(OLIA 결합, bug 4번 SRTT)으로 보임. `w3-check`를 `none`과 비교하기 전에 모든 스케줄러의 경로별 처리량을 확인.
- `README.md` 새 절 "출력 파일 읽는 법"과 프로그램 머리 주석: `scheduler<N>-rx.txt` 시각은 시뮬레이션 시각(앱 시각 + `commStart`), `summary.csv`·`events.csv`는 앱 시각. rx.txt 6열 처리량은 `wns3-mpquic-two-path.cc`와 같은 정수 나눗셈이라 버림 값이므로 3열(바이트)을 쓴다. `p<k>_rx_bytes`는 FlowMonitor IP 수준 바이트(헤더·재전송 포함)라 경로 비율은 `pK / (pK 합)`. 출력 형식은 바꾸지 않았다.
- `README.md` 미정 사항: seed 방식(`SetSeed` 유지 / `SetRun`)은 4주차가 아니라 `w3-check` 5-seed 실행 전에 정해야 한다고 고쳤다. `SetSeed`는 그대로다.
- `scenarios.json` `ho_long` 설명: "P1 blocked" → P1 차폐(wifi5g 2.5 Mbps/72 ms/6%, drone 2 Mbps/90 ms/6%, 단절 아님).
- 위 Task 3 표 `mbb_p1_weak` 행에 "Task 4 C3 이후 init 행으로 대체"를 덧붙였다.

## NetSimulyzer 모듈 추가 (브랜치 feat/w3-netsimulyzer)

- `contrib/netsimulyzer`를 git 서브모듈로 추가했다. 원격 `https://github.com/usnistgov/NetSimulyzer-ns3-module`, 태그 `v1.0.0`(a6ebf88, 2021-03). 최신 master는 ns-3.36 이상 API를 전제로 하므로 ns-3.33-dev 시기 버전에 고정했다.
- `contrib/.gitignore`가 모든 파일을 무시하므로 `git submodule add -f`로 추가했다.
- 이 모듈의 wscript가 configure에서 전역 `CXXFLAGS`에 `-std=c++17`을 덧붙인다. 그래서 ns-3 전체가 C++17로 다시 빌드된다.

```
before: CXXFLAGS = ['-O0', '-ggdb', '-g3', '-Wall', '-Werror', '-std=c++11', ...]
after:  CXXFLAGS = ['-O0', '-ggdb', '-g3', '-Wall', '-Werror', '-std=c++11', '-std=c++17', ...]   # 뒤의 c++17이 적용됨
```

- 확인: `./waf configure --enable-examples --enable-tests` 후 `./waf build` 성공(경고 없음, 13분 24초). 같은 인자(wifi5g, ho_fade, MinRTT, seed 1)로 돌린 결과가 C++11 빌드 때와 같다: fct_s 13.6299541, p0_rx_bytes 18558930, p1_rx_bytes 7917217.
- 새로 클론할 때는 `git clone --recurse-submodules` 또는 클론 뒤 `git submodule update --init`이 필요하다.
