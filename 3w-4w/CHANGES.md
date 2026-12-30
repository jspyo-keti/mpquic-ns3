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
| 단위 | `RateErrorModel` 기본값 바이트(`error-model.cc` 157~158). `LossRate` 0.000008 = 1500 B 패킷 약 1.2% | 패킷(`ERROR_UNIT_PACKET`). 지시서 값(0.05% 등)은 패킷 손실률이다. IP 패킷마다 적용되므로 조각 2개로 나뉘는 QUIC 데이터 패킷 기준으로는 약 2배다(버그 문서 14번). 바이트 단위로 0.0005면 1500 B 패킷 손실이 50%를 넘는다 |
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

## NetSimulyzer 출력 옵션 `--netsim` (브랜치 feat/w3-netsimulyzer)

- 새 인자: `--netsim=<파일.json>`(비우면 끔), `--netsimInterval`(처리량 그래프 간격, 기본 0.1 s).
- 내용:
  - 노드 6개: 클라이언트(스마트폰 모델), 서버(서버 모델), 라우터 P<k>-A/B(기지국 모델). 위치는 NetAnim과 같다(고정 위치, 난수 사용 없음).
  - 처리량 그래프 1개에 선 3개: P<k> 라우터 B 수신(데이터 방향 손실 모델을 통과한 바이트, `MacRx`), 앱 수신(sink `Rx`). 단위 Mb/s.
  - 로그 "Link events (app time)": `events.csv`와 같은 내용(init 포함)을 문장으로 남긴다.
- 그래프 x축은 시뮬레이션 시각(앱 시각 + commStart)이고, 로그 문장의 `t_app`은 앱 시각이다.
- 앱 수신 그래프는 HoL이 풀릴 때 한꺼번에 넘어오는 데이터 때문에 순간값이 링크 속도보다 크게 나올 수 있다(예: 60.7 Mb/s).
- 확인: wifi5g, ho_fade, MinRTT, seed 1에서 `--netsim`을 켜도 `summary.csv`(sim_wall_s 제외), `events.csv`, `scheduler1-rx.txt`가 끄고 돌린 결과와 같다. JSON 44,765 B, 노드 6, 시리즈 4(선 3 + 묶음 1), 로그 7줄.
- 보는 법: Windows용 NetSimulyzer 뷰어(https://github.com/usnistgov/NetSimulyzer/releases)에서 JSON을 Load.

변경 코드(diff):

```diff
diff --git a/scratch/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab.cc
index bc2bd28..8ab982e 100644
--- a/scratch/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab.cc
@@ -40,4 +40,5 @@
 #include "ns3/flow-monitor-module.h"
 #include "ns3/netanim-module.h"
+#include "ns3/netsimulyzer-module.h"
 #include <chrono>
 #include <algorithm>
@@ -195,4 +196,6 @@ static std::vector<Ptr<RateErrorModel> > g_dataEm;  // router B side device (dat
 static std::vector<Ptr<RateErrorModel> > g_cutEm;   // router A side device (cut only)
 static std::ofstream g_events;
+// NetSimulyzer event log (only with --netsim); null otherwise.
+static Ptr<netsimulyzer::LogStream> g_nsLog;
 
 // Random stream numbers of path k: data loss 1000+10k, rate 1000+10k+1,
@@ -275,4 +278,24 @@ ApplyLinkState (uint32_t k, const LinkState &s, const std::string &label)
   g_events << tApp << "," << k << "," << label << "," << s.rateMbps << "," << s.delayMs
            << "," << s.loss << "," << (s.cut ? 1 : 0) << std::endl;
+  if (g_nsLog)
+    {
+      std::ostringstream m;
+      m << "t_app=" << tApp << " s  P" << k << " " << label << ": " << s.rateMbps << " Mbps, "
+        << s.delayMs << " ms, loss " << s.loss << (s.cut ? ", CUT" : "") << "\n";
+      g_nsLog->Write (m.str ());
+    }
+}
+
+// NetSimulyzer throughput hooks (only with --netsim).
+void
+NsDevRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p)
+{
+  sink->AddPacketSize (p->GetSize ());
+}
+
+void
+NsAppRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p, const Address &)
+{
+  sink->AddPacketSize (p->GetSize ());
 }
 
@@ -478,4 +501,6 @@ main (int argc, char *argv[])
   double animStart = 0.0;         // app time (s)
   double animStop = 5.0;          // app time (s)
+  std::string netsimFile = "";    // empty = no NetSimulyzer output
+  double netsimInterval = 0.1;    // throughput graph interval (s)
 
   // BLEST/ECF attributes: defaults as the week 1-2 sweeps passed them
@@ -503,4 +528,6 @@ main (int argc, char *argv[])
   cmd.AddValue ("animStart", "NetAnim start, app time (s)", animStart);
   cmd.AddValue ("animStop", "NetAnim stop, app time (s)", animStop);
+  cmd.AddValue ("netsim", "NetSimulyzer JSON file; empty = off", netsimFile);
+  cmd.AddValue ("netsimInterval", "NetSimulyzer throughput interval (s)", netsimInterval);
   cmd.Parse (argc, argv);
 
@@ -546,4 +573,8 @@ main (int argc, char *argv[])
       NS_FATAL_ERROR ("--animStart must be >= 0 and --animStop > --animStart");
     }
+  if (!netsimFile.empty () && netsimInterval <= 0)
+    {
+      NS_FATAL_ERROR ("--netsimInterval must be > 0");
+    }
   g_commStart = commStart;
   g_maxSimTime = maxSimTime;
@@ -606,4 +637,15 @@ main (int argc, char *argv[])
   g_events << "t_app_s,path,label,rate_mbps,delay_ms,loss,cut" << std::endl;
   InstallErrorModels (paths);
+
+  // NetSimulyzer: orchestrator and event log are created before the "init" rows so
+  // the initial link states appear in the log too. Writes the JSON on Simulator::Destroy.
+  Ptr<netsimulyzer::Orchestrator> nsOrch;
+  if (!netsimFile.empty ())
+    {
+      nsOrch = CreateObject<netsimulyzer::Orchestrator> (netsimFile);
+      nsOrch->SetAttribute ("PollMobility", BooleanValue (false));   // positions are fixed
+      g_nsLog = CreateObject<netsimulyzer::LogStream> (nsOrch);
+      g_nsLog->SetAttribute ("Name", StringValue ("Link events (app time)"));
+    }
   // Devices stay installed with the normal state (ACK direction keeps it); only the
   // applied initial state differs: ho_mbb_emul starts P1 in the weak 5G state.
@@ -645,7 +687,6 @@ main (int argc, char *argv[])
   ThroughputMonitor (&flowmon, monitor, stream, &paths);
 
-  // NetAnim (only with --anim): fixed positions, no packet metadata, window in app time.
-  AnimationInterface *anim = 0;
-  if (!animFile.empty ())
+  // Fixed positions for NetAnim and NetSimulyzer (constant-position mobility, no randomness).
+  if (!animFile.empty () || !netsimFile.empty ())
     {
       AnimationInterface::SetConstantPosition (cli, 0, 50);
@@ -656,4 +697,58 @@ main (int argc, char *argv[])
           AnimationInterface::SetConstantPosition (paths[k].neck.Get (1)->GetNode (), 70, 20 + 30 * k);
         }
+    }
+
+  // NetSimulyzer (only with --netsim): node models, per-path data throughput at router B
+  // (after the data-direction loss model) and app-level received throughput, one graph.
+  if (nsOrch)
+    {
+      netsimulyzer::NodeConfigurationHelper nodeHelper (nsOrch);
+      nodeHelper.Set ("Height", netsimulyzer::OptionalValue<double> (6.0));
+      nodeHelper.Set ("Model", netsimulyzer::models::SMARTPHONE_VALUE);
+      nodeHelper.Set ("Name", StringValue ("Client (sender)"));
+      nodeHelper.Install (cli);
+      nodeHelper.Set ("Model", netsimulyzer::models::SERVER_VALUE);
+      nodeHelper.Set ("Name", StringValue ("Server (sink)"));
+      nodeHelper.Install (srv);
+      nodeHelper.Set ("Model", netsimulyzer::models::CELL_TOWER_POLE_VALUE);
+      for (uint32_t k = 0; k < paths.size (); ++k)
+        {
+          std::ostringstream a, b;
+          a << "P" << k << "-A";
+          b << "P" << k << "-B";
+          nodeHelper.Set ("Name", StringValue (a.str ()));
+          nodeHelper.Install (paths[k].neck.Get (0)->GetNode ());
+          nodeHelper.Set ("Name", StringValue (b.str ()));
+          nodeHelper.Install (paths[k].neck.Get (1)->GetNode ());
+        }
+
+      const netsimulyzer::Color3Value colors[] = {netsimulyzer::BLUE_VALUE, netsimulyzer::RED_VALUE,
+                                    netsimulyzer::GREEN_VALUE, netsimulyzer::ORANGE_VALUE,
+                                    netsimulyzer::PURPLE_VALUE};
+      Ptr<netsimulyzer::SeriesCollection> coll = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
+      coll->SetAttribute ("Name", StringValue ("Throughput (Mb/s): per path and app"));
+      for (uint32_t k = 0; k < paths.size (); ++k)
+        {
+          std::ostringstream n;
+          n << "P" << k << " data rx at router B";
+          Ptr<netsimulyzer::ThroughputSink> ts = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, n.str ());
+          ts->SetUnit (netsimulyzer::ThroughputSink::MBit);
+          ts->SetInterval (Seconds (netsimInterval));
+          ts->GetSeries ()->SetAttribute ("Color", colors[k % 5]);
+          paths[k].neck.Get (1)->TraceConnectWithoutContext ("MacRx", MakeBoundCallback (&NsDevRx, ts));
+          coll->Add (ts->GetSeries ());
+        }
+      Ptr<netsimulyzer::ThroughputSink> appTs = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, "App rx (sink)");
+      appTs->SetUnit (netsimulyzer::ThroughputSink::MBit);
+      appTs->SetInterval (Seconds (netsimInterval));
+      appTs->GetSeries ()->SetAttribute ("Color", netsimulyzer::BLACK_VALUE);
+      sinkApps.Get (0)->TraceConnectWithoutContext ("Rx", MakeBoundCallback (&NsAppRx, appTs));
+      coll->Add (appTs->GetSeries ());
+    }
+
+  // NetAnim (only with --anim): no packet metadata, window in app time.
+  AnimationInterface *anim = 0;
+  if (!animFile.empty ())
+    {
       anim = new AnimationInterface (animFile);
       anim->SetMaxPktsPerTraceFile (10000000);   // default 100,000 would roll over to a new file silently
@@ -697,4 +792,5 @@ main (int argc, char *argv[])
 
   Simulator::Destroy ();
+  g_nsLog = 0;
   delete anim;
   g_events.close ();
```

## ACK 구분 보기: `--animMeta`, NetSimulyzer ACK 그래프 (브랜치 feat/w3-ack-viz)

- `--animMeta=1`: NetAnim에 패킷 헤더를 글자로 넣는다(`EnablePacketMetadata`). Packets 탭이나 패킷을 누르면 QUIC 헤더 `PathID`와 프레임 종류(`STREAM`, `MP_ACK`, `MAX_DATA` 등)가 보인다. 파일이 커서(앱 시각 1~3 s 구간 8.1 MB) `--animStart`/`--animStop`으로 짧게 잡는다. 켜면 ns-3 패킷 출력 문장이 stderr로 많이 나온다(1~3 s 구간 1.6 MB). 결과에는 영향이 없다.
  - MP_ACK 프레임 안의 경로 번호는 원본 `QuicSubheader::Print`가 `uint8_t`를 문자로 찍어서 깨져 보인다. QUIC 헤더의 `PathID`는 정상이다(src는 고치지 않음).
- `--netsim` 그래프 2개 추가(초당 개수, 0.1 s 간격):
  - "MP_ACK frames/s arriving at the client, by path and link": `MP_ACK(Pj) via link Pk`(경로 j에 대한 MP_ACK가 링크 k로 도착), `ACK-only packets via link Pk`.
  - "MP_ACK frames/s arriving at the server, by link": 클라이언트가 보낸 MP_ACK(데이터에 얹힌 것 포함).
  - 다른 경로의 MP_ACK가 처음 보이면 이벤트 로그에 한 줄 남긴다.
- 세는 위치: QUIC 패킷이 1,504 B UDP라 1,500 B MTU를 넘어 IP 조각으로 나뉜다(NetAnim 메타에서 확인: 1,500 + 44 B). 라우터에서 조각 단위로 보면 프레임을 놓치므로, 받는 호스트의 `Ipv4L3Protocol` `LocalDeliver`(재조립 뒤)에서 센다. 들어온 인터페이스 k+1 = 경로 k. 패킷은 복사해서 읽기만 한다.
- 확인(wifi5g, ho_fade, MinRTT, seed 1): `--netsim`·`--animMeta`를 켜도 `summary.csv`(sim_wall_s 제외), `events.csv`, `scheduler1-rx.txt`가 끄고 돌린 결과와 같다.
  - MP_ACK(P0) via link P0 4,896개, MP_ACK(P1) via link P1 2,137개, 다른 링크로 온 MP_ACK 0개(경로 k의 MP_ACK는 경로 k로만 돌아옴, 논문 3.8절과 일치).
  - 서버에 도착한 MP_ACK: 링크 P0 14,208개, P1 6,044개. 클라이언트가 거의 모든 데이터 패킷에 MP_ACK를 얹는다(받은 번호 목록을 비우지 않기 때문. ACK에 다시 ACK하는 버그와는 별개다. `docs/handover-code-check-bug.md` 15번).

변경 코드(diff, FadeStage 표 줄바꿈은 사용자 편집):

```diff
diff --git a/scratch/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab.cc
index 8ab982e..b434b8d 100644
--- a/scratch/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab.cc
@@ -300,4 +300,159 @@ NsAppRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p, const Addr
 }
 
+// NetSimulyzer ACK view (only with --netsim). QUIC packets are larger than the 1500 B MTU
+// and are IP-fragmented, so frames are counted on the receiving host after reassembly
+// (Ipv4L3Protocol "LocalDeliver", packet starts at the UDP header). The incoming
+// interface gives the link: interface k+1 = path k (CheckInterfaceOrder). Packets are
+// copied and decoded read-only: UDP / QUIC short header / frames, the same frame walk as
+// QuicL5Protocol::DisgregateRecv. Long-header (handshake) packets are skipped.
+struct NsAckView
+{
+  double interval = 0.1;
+  double stop = 0;
+  // srvAck[link][path]: MP_ACK frames for path `path` that arrived at the client
+  // over link `link` (server-to-client direction).
+  std::vector<std::vector<uint32_t> > srvAck;
+  std::vector<uint32_t> srvAckOnly;      // ACK-only packets per link (server to client)
+  std::vector<uint32_t> cliAck;          // MP_ACK frames per link arriving at the server
+  std::vector<std::vector<Ptr<netsimulyzer::XYSeries> > > srvAckSeries;
+  std::vector<Ptr<netsimulyzer::XYSeries> > srvAckOnlySeries;
+  std::vector<Ptr<netsimulyzer::XYSeries> > cliAckSeries;
+  std::vector<std::vector<bool> > crossLogged;
+};
+static NsAckView g_ack;
+
+// Returns false if the packet is not a QUIC short-header packet.
+static bool
+DecodeQuicAcks (const Ipv4Header &ip, Ptr<const Packet> p, std::vector<uint8_t> &mpAckPaths, bool &onlyAck)
+{
+  if (ip.GetProtocol () != UdpL4Protocol::PROT_NUMBER || p->GetSize () < 9)
+    {
+      return false;
+    }
+  Ptr<Packet> c = p->Copy ();
+  UdpHeader udp;
+  c->RemoveHeader (udp);
+  QuicHeader qh;
+  c->RemoveHeader (qh);
+  if (!qh.IsShort ())
+    {
+      return false;
+    }
+  onlyAck = true;
+  while (c->GetSize () > 0)
+    {
+      QuicSubheader sub;
+      if (c->RemoveHeader (sub) == 0)
+        {
+          break;
+        }
+      if (sub.IsMpAck ())
+        {
+          mpAckPaths.push_back (sub.GetPathId ());
+        }
+      else if (!sub.IsAck ())
+        {
+          onlyAck = false;
+        }
+      uint64_t len = sub.GetLength ();
+      if (len > c->GetSize ())
+        {
+          break;
+        }
+      c->RemoveAtStart (len);
+    }
+  return true;
+}
+
+void
+NsAckSrvRx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iif)
+{
+  if (iif == 0 || iif > g_ack.srvAck.size ())
+    {
+      return;
+    }
+  uint32_t link = iif - 1;
+  std::vector<uint8_t> paths;
+  bool onlyAck = false;
+  if (!DecodeQuicAcks (ip, p, paths, onlyAck))
+    {
+      return;
+    }
+  for (uint8_t j : paths)
+    {
+      if (j >= g_ack.srvAck[link].size ())
+        {
+          continue;
+        }
+      g_ack.srvAck[link][j]++;
+      if (j != link && !g_ack.crossLogged[link][j] && g_nsLog)
+        {
+          g_ack.crossLogged[link][j] = true;
+          std::ostringstream m;
+          m << "t_app=" << Simulator::Now ().GetSeconds () - g_commStart << " s  first MP_ACK of P"
+            << unsigned (j) << " seen on link P" << link << " (server to client)\n";
+          g_nsLog->Write (m.str ());
+        }
+    }
+  if (onlyAck && !paths.empty ())
+    {
+      g_ack.srvAckOnly[link]++;
+    }
+}
+
+void
+NsAckCliRx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iif)
+{
+  if (iif == 0 || iif > g_ack.cliAck.size ())
+    {
+      return;
+    }
+  std::vector<uint8_t> paths;
+  bool onlyAck = false;
+  if (DecodeQuicAcks (ip, p, paths, onlyAck))
+    {
+      g_ack.cliAck[iif - 1] += paths.size ();
+    }
+}
+
+// Appends one point per series (frames or packets per second) and resets the counters.
+void
+NsAckFlush ()
+{
+  double t = Simulator::Now ().GetSeconds ();
+  for (uint32_t k = 0; k < g_ack.srvAck.size (); ++k)
+    {
+      for (uint32_t j = 0; j < g_ack.srvAck[k].size (); ++j)
+        {
+          g_ack.srvAckSeries[k][j]->Append (t, g_ack.srvAck[k][j] / g_ack.interval);
+          g_ack.srvAck[k][j] = 0;
+        }
+      g_ack.srvAckOnlySeries[k]->Append (t, g_ack.srvAckOnly[k] / g_ack.interval);
+      g_ack.cliAckSeries[k]->Append (t, g_ack.cliAck[k] / g_ack.interval);
+      g_ack.srvAckOnly[k] = 0;
+      g_ack.cliAck[k] = 0;
+    }
+  if (t + g_ack.interval <= g_ack.stop + 1e-9)
+    {
+      Simulator::Schedule (Seconds (g_ack.interval), &NsAckFlush);
+    }
+}
+
+static Ptr<netsimulyzer::XYSeries>
+NsMakeSeries (Ptr<netsimulyzer::Orchestrator> orch, const std::string &name,
+              const netsimulyzer::Color3Value &color)
+{
+  Ptr<netsimulyzer::XYSeries> s = CreateObject<netsimulyzer::XYSeries> (orch);
+  s->SetAttribute ("Name", StringValue (name));
+  s->SetAttribute ("Legend", StringValue (name));
+  s->SetAttribute ("Color", color);
+  PointerValue x, y;
+  s->GetAttribute ("XAxis", x);
+  s->GetAttribute ("YAxis", y);
+  x.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("Simulation time (s)"));
+  y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("per second"));
+  return s;
+}
+
 // Schedules ApplyLinkState at simulation time commStart + tApp.
 void
@@ -329,8 +484,16 @@ static LinkState
 FadeStage (const std::string &profile, uint32_t i)
 {
-  static const LinkState wifi5g[4] = {{18, 15, 0.005, false}, {10, 35, 0.02, false},
-                                      {4, 70, 0.05, false}, {1, 120, 0.12, false}};
-  static const LinkState drone[4] = {{14, 20, 0.01, false}, {7, 45, 0.03, false},
-                                     {2, 80, 0.08, false}, {0.5, 120, 0.15, false}};
+  static const LinkState wifi5g[4] = {
+                                        {18, 15, 0.005, false}, 
+                                        {10, 35, 0.02, false},
+                                        {4, 70, 0.05, false}, 
+                                        {1, 120, 0.12, false}
+                                    };
+  static const LinkState drone[4] = {
+                                      {14, 20, 0.01, false}, 
+                                      {7, 45, 0.03, false},
+                                      {2, 80, 0.08, false}, 
+                                      {0.5, 120, 0.15, false}
+                                    };
   return (profile == "wifi5g") ? wifi5g[i] : drone[i];
 }
@@ -503,4 +666,5 @@ main (int argc, char *argv[])
   std::string netsimFile = "";    // empty = no NetSimulyzer output
   double netsimInterval = 0.1;    // throughput graph interval (s)
+  bool animMeta = false;          // NetAnim packet metadata (headers as text)
 
   // BLEST/ECF attributes: defaults as the week 1-2 sweeps passed them
@@ -528,4 +692,5 @@ main (int argc, char *argv[])
   cmd.AddValue ("animStart", "NetAnim start, app time (s)", animStart);
   cmd.AddValue ("animStop", "NetAnim stop, app time (s)", animStop);
+  cmd.AddValue ("animMeta", "NetAnim: include packet headers (QUIC PathID, frame types); large file", animMeta);
   cmd.AddValue ("netsim", "NetSimulyzer JSON file; empty = off", netsimFile);
   cmd.AddValue ("netsimInterval", "NetSimulyzer throughput interval (s)", netsimInterval);
@@ -745,4 +910,45 @@ main (int argc, char *argv[])
       sinkApps.Get (0)->TraceConnectWithoutContext ("Rx", MakeBoundCallback (&NsAppRx, appTs));
       coll->Add (appTs->GetSeries ());
+
+      // ACK view: MP_ACK frames per path and link, ACK-only packets, MP_ACKs at the server.
+      const uint32_t n = paths.size ();
+      g_ack.interval = netsimInterval;
+      g_ack.stop = stopTime;
+      g_ack.srvAck.assign (n, std::vector<uint32_t> (n, 0));
+      g_ack.srvAckOnly.assign (n, 0);
+      g_ack.cliAck.assign (n, 0);
+      g_ack.crossLogged.assign (n, std::vector<bool> (n, false));
+      g_ack.srvAckSeries.assign (n, std::vector<Ptr<netsimulyzer::XYSeries> > (n));
+      g_ack.srvAckOnlySeries.resize (n);
+      g_ack.cliAckSeries.resize (n);
+      const netsimulyzer::Color3Value crossColors[] = {netsimulyzer::ORANGE_VALUE, netsimulyzer::PURPLE_VALUE,
+                                                      netsimulyzer::YELLOW_VALUE, netsimulyzer::DARK_GREEN_VALUE};
+      Ptr<netsimulyzer::SeriesCollection> srvColl = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
+      srvColl->SetAttribute ("Name", StringValue ("MP_ACK frames/s arriving at the client, by path and link"));
+      Ptr<netsimulyzer::SeriesCollection> cliColl = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
+      cliColl->SetAttribute ("Name", StringValue ("MP_ACK frames/s arriving at the server, by link"));
+      uint32_t cross = 0;
+      for (uint32_t k = 0; k < n; ++k)
+        {
+          for (uint32_t j = 0; j < n; ++j)
+            {
+              std::ostringstream nm;
+              nm << "MP_ACK(P" << j << ") via link P" << k;
+              g_ack.srvAckSeries[k][j] = NsMakeSeries (nsOrch, nm.str (),
+                                                       j == k ? colors[k % 5] : crossColors[cross++ % 4]);
+              srvColl->Add (g_ack.srvAckSeries[k][j]);
+            }
+          std::ostringstream o, c;
+          o << "ACK-only packets via link P" << k;
+          g_ack.srvAckOnlySeries[k] = NsMakeSeries (nsOrch, o.str (), k == 0 ? netsimulyzer::DARK_BLUE_VALUE
+                                                                             : netsimulyzer::DARK_RED_VALUE);
+          srvColl->Add (g_ack.srvAckOnlySeries[k]);
+          c << "MP_ACK at server via link P" << k;
+          g_ack.cliAckSeries[k] = NsMakeSeries (nsOrch, c.str (), colors[k % 5]);
+          cliColl->Add (g_ack.cliAckSeries[k]);
+        }
+      cli->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("LocalDeliver", MakeCallback (&NsAckSrvRx));
+      srv->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("LocalDeliver", MakeCallback (&NsAckCliRx));
+      Simulator::Schedule (Seconds (netsimInterval), &NsAckFlush);
     }
 
@@ -753,5 +959,5 @@ main (int argc, char *argv[])
       anim = new AnimationInterface (animFile);
       anim->SetMaxPktsPerTraceFile (10000000);   // default 100,000 would roll over to a new file silently
-      anim->EnablePacketMetadata (false);
+      anim->EnablePacketMetadata (animMeta);
       anim->SetStartTime (Seconds (commStart + animStart));
       anim->SetStopTime (Seconds (commStart + animStop));
```

## NetSimulyzer 모듈 v1.0.12, 링크·송신 표시 (브랜치 feat/w3-netsim-upgrade)

- `contrib/netsimulyzer` 서브모듈: `v1.0.0`(a6ebf88) → `v1.0.12`(612c64d, 2024-08). `NodeConfiguration::Transmit`(v1.0.5~)와 `LogicalLink`(v1.0.12~)를 쓰기 위해서다. 최신 v1.0.18은 ns-3.36 이상 호환 검사를 전제로 해서 쓰지 않았다.
  - configure가 설정 헤더를 바꿔 전체 재빌드(14분 7초), 오류·경고 없음. ns-3.33-dev 트리에서 빌드된다.
  - v1.0.12는 그래프 점 라벨 기본값이 숨김(`LabelMode=Hidden`)이라 시간 라벨이 더 이상 보이지 않는다(코드 설정 불필요).
  - v1.0.12는 point-to-point 링크를 회색 선으로 자동으로 그린다.
- `--netsim` 3D 화면 추가:
  - 경로마다 병목 링크(P<k>-A↔P<k>-B)에 경로 색 선(`LogicalLink`, P0 파랑, P1 빨강). 단절(`cut`)이면 회색(GRAY_50), 복구되면 경로 색으로 돌아간다(`ApplyLinkState`에서 바꿈).
  - 송신 원(`Transmit`): 라우터 A가 병목으로 데이터를 보낼 때 경로 색 원(크기 8), 라우터 B가 ACK 방향으로 보낼 때 회색 작은 원(크기 4). 패킷마다 그리면 수만 개라 장치마다 `--netsimInterval`(기본 0.1 s)에 한 번만 그린다.
  - NetSimulyzer는 패킷이 링크를 따라 움직이는 표시는 없다. 패킷 이동은 NetAnim(`--anim`)으로 본다.
- 확인:
  - ho_blackout(5 MB, maxSimTime 10): `--netsim` 켬/끔 `summary.csv`(sim_wall_s 제외), `events.csv`, `scheduler1-rx.txt` 같음. 링크 갱신 2번(시뮬레이션 3 s 회색, 5 s 파랑), 송신 원 196개.
  - ho_fade 기본 인자: fct 13.6299541, p0 18558930, p1 7917217로 v1.0.0 때와 같고 rx 트레이스도 같다.

변경 코드(diff):

```diff
diff --git a/scratch/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab.cc
index 3ad95ce..41a9477 100644
--- a/scratch/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab.cc
@@ -47,4 +47,5 @@
 #include <iostream>
 #include <map>
+#include <memory>
 #include <sstream>
 #include <string>
@@ -198,4 +199,8 @@ static std::ofstream g_events;
 // NetSimulyzer event log (only with --netsim); null otherwise.
 static Ptr<netsimulyzer::LogStream> g_nsLog;
+// NetSimulyzer 3D view (only with --netsim): one logical link per bottleneck (gray while
+// cut) and throttled transmission bubbles at the routers.
+static std::vector<Ptr<netsimulyzer::LogicalLink> > g_nsLinks;
+static std::vector<netsimulyzer::Color3> g_nsPathColor;
 
 // Random stream numbers of path k: data loss 1000+10k, rate 1000+10k+1,
@@ -278,4 +283,8 @@ ApplyLinkState (uint32_t k, const LinkState &s, const std::string &label)
   g_events << tApp << "," << k << "," << label << "," << s.rateMbps << "," << s.delayMs
            << "," << s.loss << "," << (s.cut ? 1 : 0) << std::endl;
+  if (k < g_nsLinks.size ())
+    {
+      g_nsLinks[k]->SetColor (s.cut ? netsimulyzer::GRAY_50 : g_nsPathColor[k]);
+    }
   if (g_nsLog)
     {
@@ -300,4 +309,27 @@ NsAppRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p, const Addr
 }
 
+// Transmission bubbles (only with --netsim): at most one per interval per router device,
+// data direction at router A (path color), ACK direction at router B (gray, smaller).
+struct NsTxBubble
+{
+  Ptr<netsimulyzer::NodeConfiguration> node;
+  netsimulyzer::Color3 color;
+  double size;
+  double interval;
+  double last = -1;
+};
+
+void
+NsTx (std::shared_ptr<NsTxBubble> b, Ptr<const Packet>)
+{
+  double now = Simulator::Now ().GetSeconds ();
+  if (b->last >= 0 && now - b->last < b->interval)
+    {
+      return;
+    }
+  b->last = now;
+  b->node->Transmit (Seconds (b->interval), b->size, b->color);
+}
+
 // NetSimulyzer ACK view (only with --netsim). QUIC packets are larger than the 1500 B MTU
 // and are IP-fragmented, so frames are counted on the receiving host after reassembly
@@ -911,4 +943,36 @@ main (int argc, char *argv[])
       coll->Add (appTs->GetSeries ());
 
+      // 3D view: a colored logical link per bottleneck (the module already draws the
+      // point-to-point links in gray) and transmission bubbles.
+      netsimulyzer::LogicalLinkHelper linkHelper (nsOrch);
+      const netsimulyzer::Color3 pathColors[] = {netsimulyzer::BLUE, netsimulyzer::RED, netsimulyzer::GREEN,
+                                                 netsimulyzer::ORANGE, netsimulyzer::PURPLE};
+      g_nsPathColor.clear ();
+      g_nsLinks.clear ();
+      for (uint32_t k = 0; k < paths.size (); ++k)
+        {
+          Ptr<Node> ra = paths[k].neck.Get (0)->GetNode ();
+          Ptr<Node> rb = paths[k].neck.Get (1)->GetNode ();
+          g_nsPathColor.push_back (pathColors[k % 5]);
+          g_nsLinks.push_back (linkHelper.Link (ra, rb, pathColors[k % 5]));
+          auto dataTx = std::make_shared<NsTxBubble> ();
+          dataTx->node = ra->GetObject<netsimulyzer::NodeConfiguration> ();
+          dataTx->color = pathColors[k % 5];
+          dataTx->size = 8.0;
+          dataTx->interval = netsimInterval;
+          paths[k].neck.Get (0)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, dataTx));
+          auto ackTx = std::make_shared<NsTxBubble> ();
+          ackTx->node = rb->GetObject<netsimulyzer::NodeConfiguration> ();
+          ackTx->color = netsimulyzer::GRAY_50;
+          ackTx->size = 4.0;
+          ackTx->interval = netsimInterval;
+          paths[k].neck.Get (1)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, ackTx));
+        }
+      // Apply the current link state colors (the init states were applied before the links existed).
+      for (uint32_t k = 0; k < paths.size (); ++k)
+        {
+          g_nsLinks[k]->SetColor (g_nsPathColor[k]);
+        }
+
       // ACK view: MP_ACK frames per path and link, ACK-only packets, MP_ACKs at the server.
       const uint32_t n = paths.size ();
@@ -999,4 +1063,5 @@ main (int argc, char *argv[])
   Simulator::Destroy ();
   g_nsLog = 0;
+  g_nsLinks.clear ();
   delete anim;
   g_events.close ();
```

## NetSimulyzer 패킷 비행 표시: `netsim_packets.py` (브랜치 feat/w3-netsim-packets)

- NetSimulyzer에는 패킷이 링크를 따라 움직이는 표시가 없다. 그래서 `--netsim`이 이미 남기는 송신 원 이벤트(`node-transmit`, 라우터 A=데이터, 라우터 B=ACK 방향)를 읽어, 작은 구(sphere)가 날아가는 위치 이벤트를 JSON에 덧붙이는 후처리 스크립트 `3w-4w/netsim_packets.py`를 만들었다.
  - 데이터: 라우터 A → B → 서버(경로 색). ACK 방향: 라우터 B → A → 클라이언트(회색). 그 순간 경로가 끊겨 있으면 검정(잃어버릴 패킷).
  - 시간은 보기 좋게 늘린 값이다: 병목 구간 = (전파 지연 + 1,500 B 전송 시간) × `--scale`(기본 20), 접속 구간 = `--access`(기본 0.05 s). 경로 간 지연 차이는 유지되지만 실제 도착 시각은 아니다.
  - 표시 개수는 송신 원과 같다(장치마다 `--netsimInterval`, 기본 0.1 s에 하나). 더 촘촘히 보려면 `--netsimInterval=0.05` 등으로 돌린다.
- 시뮬레이션 안에서 구를 움직이는 방식(노드 64개 + 이동 모델 + 위치 폴링)을 먼저 해 봤는데, 결과가 달라졌다(ho_blackout 5 MB: rx_bytes 3,796,674 → 4,157,710). 이동만 하거나 폴링만 할 때는 같았고, 둘을 같이 할 때만 달라졌다(원인 미확인, 같은 조건 반복 실행은 결정적). 결과를 건드리지 않도록 후처리 방식으로 바꿨다.
- 프로그램 변경: 경로가 끊긴 동안에는 송신 원을 샘플링하지 않고 모두 검정으로 그린다(단절 중 TLP 몇 개가 샘플링에 가려지지 않게). 켬/끔 결과 같음(ho_blackout 5 MB, ho_fade 기본 인자 fct 13.6299541, rx 트레이스 동일).
- 확인: `tests/test_netsim_packets.py` 3개 포함 단위 시험 18개 통과. ho_fade 토큰 506개, ho_blackout 325개(검정 6개).

사용:

```bash
python3 netsim_packets.py out.json --events events.csv --summary summary.csv -o out_pkts.json
```

변경 코드(diff):

```diff
diff --git a/scratch/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab.cc
index 41a9477..6fdb8e4 100644
--- a/scratch/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab.cc
@@ -203,4 +203,5 @@ static Ptr<netsimulyzer::LogStream> g_nsLog;
 static std::vector<Ptr<netsimulyzer::LogicalLink> > g_nsLinks;
 static std::vector<netsimulyzer::Color3> g_nsPathColor;
+static std::vector<bool> g_pathCut;      // current cut state per path (NetSimulyzer bubbles)
 
 // Random stream numbers of path k: data loss 1000+10k, rate 1000+10k+1,
@@ -283,4 +284,8 @@ ApplyLinkState (uint32_t k, const LinkState &s, const std::string &label)
   g_events << tApp << "," << k << "," << label << "," << s.rateMbps << "," << s.delayMs
            << "," << s.loss << "," << (s.cut ? 1 : 0) << std::endl;
+  if (k < g_pathCut.size ())
+    {
+      g_pathCut[k] = s.cut;
+    }
   if (k < g_nsLinks.size ())
     {
@@ -313,4 +318,5 @@ NsAppRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p, const Addr
 struct NsTxBubble
 {
+  uint32_t path;
   Ptr<netsimulyzer::NodeConfiguration> node;
   netsimulyzer::Color3 color;
@@ -324,10 +330,13 @@ NsTx (std::shared_ptr<NsTxBubble> b, Ptr<const Packet>)
 {
   double now = Simulator::Now ().GetSeconds ();
-  if (b->last >= 0 && now - b->last < b->interval)
+  // While the path is cut every transmission is drawn (black): these few packets
+  // (TLP probes) are lost and would otherwise be hidden by the sampling.
+  bool cut = b->path < g_pathCut.size () && g_pathCut[b->path];
+  if (!cut && b->last >= 0 && now - b->last < b->interval)
     {
       return;
     }
   b->last = now;
-  b->node->Transmit (Seconds (b->interval), b->size, b->color);
+  b->node->Transmit (Seconds (b->interval), b->size, cut ? netsimulyzer::BLACK : b->color);
 }
 
@@ -950,4 +959,5 @@ main (int argc, char *argv[])
       g_nsPathColor.clear ();
       g_nsLinks.clear ();
+      g_pathCut.assign (paths.size (), false);
       for (uint32_t k = 0; k < paths.size (); ++k)
         {
@@ -957,4 +967,5 @@ main (int argc, char *argv[])
           g_nsLinks.push_back (linkHelper.Link (ra, rb, pathColors[k % 5]));
           auto dataTx = std::make_shared<NsTxBubble> ();
+          dataTx->path = k;
           dataTx->node = ra->GetObject<netsimulyzer::NodeConfiguration> ();
           dataTx->color = pathColors[k % 5];
@@ -963,4 +974,5 @@ main (int argc, char *argv[])
           paths[k].neck.Get (0)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, dataTx));
           auto ackTx = std::make_shared<NsTxBubble> ();
+          ackTx->path = k;
           ackTx->node = rb->GetObject<netsimulyzer::NodeConfiguration> ();
           ackTx->color = netsimulyzer::GRAY_50;
```

## 시계열 추적 `timeseries.csv`와 시각화 (브랜치 feat/w3-timeseries)

사전 점검 ④(`docs/handover-code-check-4.md`)에서 정리한 시계열 변수를 실제로 기록한다. 송신 쪽(클라이언트) 경로별 상태를 `--tsInterval`(기본 0.1 s)마다 읽어 `timeseries.csv`에 쓴다. 기본으로 켜져 있고(`--tsLog=0`으로 끔), `run_sweep.py`도 이 파일을 항상 보관한다.

| 열 | 내용 | 얻는 방법 |
|---|---|---|
| `t_app_s`, `path` | 앱 시각, 경로 | |
| `subflow_state` | 0 Validating, 1 Active, 2 Closing, 3 Closed | `MpQuicSubFlow::m_subflowState` |
| `cwnd_B`, `ssthresh_B` | 혼잡 창, 임계값 | `m_tcb->m_cWnd`, `m_ssThresh` |
| `inflight_B` | 보냈지만 ACK 못 받은 바이트 | 송신 버퍼 `BytesInFlight(k)`를 직접 읽음 |
| `rtt_last_ms` | 마지막 RTT 표본 | `m_tcb->m_lastRtt` |
| `srtt_code_ms`, `rttvar_code_ms` | 코드가 계산한 SRTT·RTTVAR(정수 나눗셈 문제 그대로, bug 4번) | `m_smoothedRtt`, `m_rttVar` |
| `srtt_ewma_ms`, `rttvar_ewma_ms` | RTT 표본으로 다시 계산한 EWMA(RFC 6298, 1/8·1/4) | `m_tcb` `RTT` Trace |
| `cong_state` | 혼잡 상태(TcpSocketState CongState) | `m_tcb->m_congState` |
| `tlp_count`, `rto_count` | ACK 없이 보낸 TLP·RTO 횟수 | `m_tcb->m_tlpCount`, `m_rtoCount` |
| `alarm_running`, `alarm_type` | 손실 감지 타이머 동작 여부, 종류(0 핸드셰이크, 1 early, 2 TLP, 3 RTO) | `m_lossDetectionAlarm.IsRunning()`, `m_alarmType` |
| `tx_bytes`, `rx_bytes` | 경로별 데이터 방향 누적 송·수신 IP 바이트 | FlowMonitor |
| `retx_bytes`, `retx_frames` | 다시 보낸 STREAM 바이트·프레임(누적) | 클라이언트 IPv4 `SendOutgoing`에서 STREAM 오프셋이 이미 보낸 최고 오프셋보다 낮으면 재전송으로 셈 |
| `drop_data_pkts`, `drop_ack_pkts` | 병목에서 버려진 패킷(누적, IP 조각 단위) | 라우터 B·A 장치 `PhyRxDrop` |

- 읽기만 한다. `QuicSocketBase`의 protected 멤버(`m_subflows`, `m_txBuffer`)는 멤버 포인터(`QuicPeek`)로 읽는다. `QuicSocketBase::BytesInFlight()`는 `m_tcb->m_bytesInFlight`에 값을 써 넣고 Peekaboo가 그 값을 읽으므로 쓰지 않았다. src는 바꾸지 않았다.
- `srtt_ewma`는 RTT Trace를 연결한 첫 샘플링(앱 시각 0.1 s) 뒤 표본부터 계산한다.
- 재전송 판정은 송신 쪽 오프셋 기준이다. TLP는 새 데이터를 보내므로 재전송으로 세지 않는다.

시각화(옵션을 켰을 때만):

- NetSimulyzer(`--netsim`) 그래프 4개: ① 경로별 cwnd·in-flight(KB) ② RTT 표본·EWMA SRTT·코드 SRTT(ms) ③ 재전송 KB(누적)·병목 드롭(데이터·ACK 방향) ④ TLP 횟수·RTO 횟수·타이머 동작 여부.
- NetAnim(`--anim`) 노드 카운터 7개: 각 경로 라우터 A 노드에 `cwnd KB`, `in-flight KB`, `RTT sample ms`, `SRTT EWMA ms`, `retx KB (cum.)`, `TLP count`, `RTO count`. NetAnim의 Stats 탭에서 노드와 카운터를 골라 본다(애니메이션 구간 안의 값만 기록됨).

확인:

- ho_blackout(5 MB, maxSimTime 10): `--tsLog=0`, 기본(켬), `--netsim --anim`까지 켠 실행 세 가지 모두 `summary.csv`(sim_wall_s 제외), `events.csv`, `scheduler1-rx.txt`가 이 변경 전과 같다. ho_fade 기본 인자도 fct 13.6299541, rx 트레이스 같음.
- ho_blackout `timeseries.csv`에 bug 6번이 그대로 보인다: 단절(앱 2.0 s) 뒤 P0 `tlp_count=2`, `rto_count=0`, `alarm_running=0`, `inflight_B` 16,161 > `cwnd_B` 14,458이 끝까지 유지.
- ho_fade 끝에서 P0 재전송 21,661 B(30프레임), 데이터 방향 드롭 35개. P1은 드롭 3개에 재전송 18프레임(12,996 B)으로 드롭보다 재전송이 많다(원인 확인 안 함).
- 단위 시험 18개 통과(`run_sweep` 보관 파일 5개로 시험 수정).

변경 코드(diff):

```diff
diff --git a/3w-4w/run_sweep.py b/3w-4w/run_sweep.py
index 48f69ac..963a03a 100644
--- a/3w-4w/run_sweep.py
+++ b/3w-4w/run_sweep.py
@@ -78,5 +78,5 @@ COLUMNS = COMMON_COLUMNS + [SUMMARY_RENAME.get(c, c) for c in SUMMARY_COLUMNS
 
 # files kept for every run; everything else (stdout/stderr, ...) only with --keep-raw or when the run failed
-KEEP_ALWAYS = ["summary.csv", "events.csv", "scheduler*-rx.txt", "scheduler*-paths.txt"]
+KEEP_ALWAYS = ["summary.csv", "events.csv", "timeseries.csv", "scheduler*-rx.txt", "scheduler*-paths.txt"]
 
 
@@ -371,5 +371,5 @@ def main():
     ap.add_argument("--timeout", type=int, default=900, help="per-run timeout in seconds")
     ap.add_argument("--keep-raw", action="store_true",
-                    help="keep every file of every run (summary.csv, events.csv, scheduler*-rx.txt, "
+                    help="keep every file of every run (summary.csv, events.csv, timeseries.csv, scheduler*-rx.txt, "
                          "scheduler*-paths.txt are always kept; failed/timeout runs are kept whole)")
     ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
diff --git a/3w-4w/tests/test_run_sweep.py b/3w-4w/tests/test_run_sweep.py
index e5890ec..345dd18 100644
--- a/3w-4w/tests/test_run_sweep.py
+++ b/3w-4w/tests/test_run_sweep.py
@@ -164,8 +164,9 @@ class ArgsAndGroupsTest(unittest.TestCase):
 
 FAKE_PROGRAM = """#!/bin/sh
-# stand-in for mpquic-sched-lab: writes the 4 kept files + one extra file, echoes its args
+# stand-in for mpquic-sched-lab: writes the 5 kept files + one extra file, echoes its args
 echo "$@" > stdout_args.txt
 printf '%s\\n' '{header}' '{row}' > summary.csv
 echo 't_app_s,path,kind,bw_mbps,delay_ms,loss' > events.csv
+echo 't_app_s,path,cwnd_B' > timeseries.csv
 echo 'rx' > scheduler1-rx.txt
 echo 'paths' > scheduler1-paths.txt
@@ -194,5 +195,5 @@ class RunOneTest(unittest.TestCase):
         return r, raw_root / "wifi5g_ho_fade__MinRTT__s3"
 
-    def test_run_one_ok_keeps_four_files(self):
+    def test_run_one_ok_keeps_five_files(self):
         r, d = self.run_fake("wifi5g,ho_fade,1,3,2,2,25000000,60,1,1,9.5,25000000,9.5,21.05,15000000,10000000,1.2")
         self.assertEqual(r["status"], "ok")
@@ -205,5 +206,5 @@ class RunOneTest(unittest.TestCase):
         self.assertEqual(set(set(r) - set(run_sweep.COLUMNS)), set())
         self.assertEqual(sorted(p.name for p in d.iterdir()),
-                         ["events.csv", "scheduler1-paths.txt", "scheduler1-rx.txt", "summary.csv"])
+                         ["events.csv", "scheduler1-paths.txt", "scheduler1-rx.txt", "summary.csv", "timeseries.csv"])
 
     def test_run_one_incomplete_and_keep_raw(self):
diff --git a/scratch/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab.cc
index 6fdb8e4..34588e7 100644
--- a/scratch/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab.cc
@@ -41,4 +41,7 @@
 #include "ns3/netanim-module.h"
 #include "ns3/netsimulyzer-module.h"
+// mpquic-bulk-send-application.h reuses bulk-send's include guard
+#undef BULK_SEND_APPLICATION_H
+#include "ns3/mpquic-bulk-send-application.h"
 #include <chrono>
 #include <algorithm>
@@ -686,4 +689,219 @@ ThroughputMonitor (FlowMonitorHelper *fmhelper, Ptr<FlowMonitor> flowMon,
 }
 
+// ---- time-series tracking (--tsLog, design check-4) ----
+// Sender-side (client) per-path state sampled every --tsInterval and written to
+// timeseries.csv; optional NetSimulyzer graphs and NetAnim node counters.
+// Everything here only reads state: protected members of QuicSocketBase are reached with
+// member pointers (QuicPeek), in-flight is read from the tx buffer (QuicSocketBase::
+// BytesInFlight would also write m_tcb->m_bytesInFlight, which Peekaboo reads), traces are
+// passive. SRTT from the code (m_smoothedRtt) is logged as is; it is known to be wrong
+// (integer division, bug list 4), so an EWMA of the RTT samples is logged next to it.
+struct QuicPeek : public QuicSocketBase
+{
+  static std::vector<Ptr<MpQuicSubFlow> > QuicSocketBase::*Subflows ()
+  {
+    return &QuicPeek::m_subflows;
+  }
+  static Ptr<QuicSocketTxBuffer> QuicSocketBase::*TxBuffer ()
+  {
+    return &QuicPeek::m_txBuffer;
+  }
+};
+
+struct TsPath
+{
+  bool rttHooked = false;
+  double srtt = -1;        // EWMA of RTT samples (ms), RFC 6298 gains
+  double rttvar = 0;
+  uint64_t retxBytes = 0;  // STREAM bytes sent again (offset below the highest sent)
+  uint64_t retxFrames = 0;
+  uint64_t dropData = 0;   // packets dropped on the bottleneck, data direction (router B rx)
+  uint64_t dropAck = 0;    // packets dropped on the bottleneck, ACK direction (router A rx)
+  std::vector<Ptr<netsimulyzer::XYSeries> > ns;   // NetSimulyzer series of this path
+};
+
+struct TsState
+{
+  bool on = false;
+  double interval = 0.1;
+  double stop = 0;
+  Ptr<Application> app;
+  Ptr<QuicSocketBase> sock;
+  std::ofstream out;
+  std::vector<TsPath> p;
+  std::map<uint64_t, uint64_t> maxOffset;   // per stream: highest offset + length sent
+  FlowMonitorHelper *fm = 0;
+  Ptr<FlowMonitor> mon;
+  const std::vector<PathLinks> *paths = 0;
+  AnimationInterface *anim = 0;
+  std::vector<uint32_t> animCounters;
+};
+static TsState g_ts;
+
+enum TsSeries
+{
+  TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_EWMA, TS_SRTT_CODE, TS_RETX, TS_DROP_DATA, TS_DROP_ACK,
+  TS_TLP, TS_RTO, TS_ALARM, TS_N
+};
+
+static void
+TsRtt (uint32_t k, Time, Time v)
+{
+  double r = v.GetSeconds () * 1000.0;
+  if (r <= 0 || k >= g_ts.p.size ())
+    {
+      return;
+    }
+  TsPath &tp = g_ts.p[k];
+  if (tp.srtt < 0)
+    {
+      tp.srtt = r;
+      tp.rttvar = r / 2;
+    }
+  else
+    {
+      tp.rttvar = 0.75 * tp.rttvar + 0.25 * std::fabs (tp.srtt - r);
+      tp.srtt = 0.875 * tp.srtt + 0.125 * r;
+    }
+}
+
+static void
+TsDrop (uint32_t k, bool data, Ptr<const Packet>)
+{
+  if (k < g_ts.p.size ())
+    {
+      (data ? g_ts.p[k].dropData : g_ts.p[k].dropAck)++;
+    }
+}
+
+// Client IPv4 "SendOutgoing" (before fragmentation, packet starts at the UDP header).
+static void
+TsClientTx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iface)
+{
+  if (iface == 0 || iface > g_ts.p.size () || ip.GetProtocol () != UdpL4Protocol::PROT_NUMBER)
+    {
+      return;
+    }
+  Ptr<Packet> c = p->Copy ();
+  UdpHeader udp;
+  c->RemoveHeader (udp);
+  QuicHeader qh;
+  c->RemoveHeader (qh);
+  if (!qh.IsShort ())
+    {
+      return;
+    }
+  TsPath &tp = g_ts.p[iface - 1];
+  while (c->GetSize () > 0)
+    {
+      QuicSubheader sub;
+      if (c->RemoveHeader (sub) == 0)
+        {
+          break;
+        }
+      uint64_t len = sub.GetLength ();
+      if (sub.IsStream () && sub.GetStreamId () != 0 && len > 0)
+        {
+          uint64_t &hi = g_ts.maxOffset[sub.GetStreamId ()];
+          uint64_t start = sub.GetOffset ();
+          if (start < hi)
+            {
+              tp.retxBytes += std::min (hi, start + len) - start;
+              tp.retxFrames++;
+            }
+          hi = std::max (hi, start + len);
+        }
+      if (len > c->GetSize ())
+        {
+          break;
+        }
+      c->RemoveAtStart (len);
+    }
+}
+
+static void
+TsSample ()
+{
+  double now = Simulator::Now ().GetSeconds ();
+  double tApp = now - g_commStart;
+  if (!g_ts.sock && g_ts.app)
+    {
+      Ptr<MpquicBulkSendApplication> a = DynamicCast<MpquicBulkSendApplication> (g_ts.app);
+      if (a)
+        {
+          g_ts.sock = DynamicCast<QuicSocketBase> (a->GetSocket ());
+        }
+    }
+  // per-path data-direction FlowMonitor counters
+  std::vector<uint64_t> tx (g_ts.p.size (), 0), rx (g_ts.p.size (), 0);
+  Ptr<Ipv4FlowClassifier> cls = DynamicCast<Ipv4FlowClassifier> (g_ts.fm->GetClassifier ());
+  FlowMonitor::FlowStatsContainer st = g_ts.mon->GetFlowStats ();
+  for (FlowMonitor::FlowStatsContainer::const_iterator i = st.begin (); i != st.end (); ++i)
+    {
+      int k = DataFlowPath (cls->FindFlow (i->first), *g_ts.paths);
+      if (k >= 0 && k < static_cast<int> (g_ts.p.size ()))
+        {
+          tx[k] += i->second.txBytes;
+          rx[k] += i->second.rxBytes;
+        }
+    }
+  if (g_ts.sock)
+    {
+      std::vector<Ptr<MpQuicSubFlow> > &sf = (*g_ts.sock).*QuicPeek::Subflows ();
+      Ptr<QuicSocketTxBuffer> txb = (*g_ts.sock).*QuicPeek::TxBuffer ();
+      for (uint32_t k = 0; k < g_ts.p.size () && k < sf.size (); ++k)
+        {
+          TsPath &tp = g_ts.p[k];
+          Ptr<QuicSocketState> tcb = sf[k]->m_tcb;
+          if (!tp.rttHooked)
+            {
+              tcb->TraceConnectWithoutContext ("RTT", MakeBoundCallback (&TsRtt, k));
+              tp.rttHooked = true;
+            }
+          double cwnd = tcb->m_cWnd.Get ();
+          double inflight = txb->BytesInFlight (k);
+          double rtt = tcb->m_lastRtt.Get ().GetSeconds () * 1000.0;
+          double srttCode = tcb->m_smoothedRtt.GetSeconds () * 1000.0;
+          bool alarm = tcb->m_lossDetectionAlarm.IsRunning ();
+          g_ts.out << tApp << "," << k << "," << static_cast<int> (sf[k]->m_subflowState.Get ()) << ","
+                   << cwnd << "," << tcb->m_ssThresh.Get () << "," << inflight << "," << rtt << ","
+                   << srttCode << "," << tcb->m_rttVar.GetSeconds () * 1000.0 << ","
+                   << (tp.srtt < 0 ? 0 : tp.srtt) << "," << tp.rttvar << ","
+                   << static_cast<int> (tcb->m_congState.Get ()) << "," << tcb->m_tlpCount << ","
+                   << tcb->m_rtoCount << "," << (alarm ? 1 : 0) << "," << unsigned (tcb->m_alarmType) << ","
+                   << tx[k] << "," << rx[k] << "," << tp.retxBytes << "," << tp.retxFrames << ","
+                   << tp.dropData << "," << tp.dropAck << "\n";
+          if (!tp.ns.empty ())
+            {
+              tp.ns[TS_CWND]->Append (now, cwnd / 1000.0);
+              tp.ns[TS_INFLIGHT]->Append (now, inflight / 1000.0);
+              tp.ns[TS_RTT]->Append (now, rtt);
+              tp.ns[TS_SRTT_EWMA]->Append (now, tp.srtt < 0 ? 0 : tp.srtt);
+              tp.ns[TS_SRTT_CODE]->Append (now, srttCode);
+              tp.ns[TS_RETX]->Append (now, tp.retxBytes / 1000.0);
+              tp.ns[TS_DROP_DATA]->Append (now, tp.dropData);
+              tp.ns[TS_DROP_ACK]->Append (now, tp.dropAck);
+              tp.ns[TS_TLP]->Append (now, tcb->m_tlpCount);
+              tp.ns[TS_RTO]->Append (now, tcb->m_rtoCount);
+              tp.ns[TS_ALARM]->Append (now, alarm ? 1 : 0);
+            }
+          if (g_ts.anim && now >= 0)
+            {
+              uint32_t node = (*g_ts.paths)[k].neck.Get (0)->GetNode ()->GetId ();
+              const double v[] = {cwnd / 1000.0, inflight / 1000.0, rtt, tp.srtt < 0 ? 0 : tp.srtt,
+                                  tp.retxBytes / 1000.0, double (tcb->m_tlpCount), double (tcb->m_rtoCount)};
+              for (uint32_t c = 0; c < g_ts.animCounters.size (); ++c)
+                {
+                  g_ts.anim->UpdateNodeCounter (g_ts.animCounters[c], node, v[c]);
+                }
+            }
+        }
+    }
+  if (now + g_ts.interval <= g_ts.stop + 1e-9)
+    {
+      Simulator::Schedule (Seconds (g_ts.interval), &TsSample);
+    }
+}
+
 int
 main (int argc, char *argv[])
@@ -707,4 +925,6 @@ main (int argc, char *argv[])
   std::string netsimFile = "";    // empty = no NetSimulyzer output
   double netsimInterval = 0.1;    // throughput graph interval (s)
+  bool tsLog = true;              // time-series tracking -> timeseries.csv
+  double tsInterval = 0.1;        // sampling interval (s)
   bool animMeta = false;          // NetAnim packet metadata (headers as text)
 
@@ -733,4 +953,6 @@ main (int argc, char *argv[])
   cmd.AddValue ("animStart", "NetAnim start, app time (s)", animStart);
   cmd.AddValue ("animStop", "NetAnim stop, app time (s)", animStop);
+  cmd.AddValue ("tsLog", "write timeseries.csv (per-path cwnd, in-flight, RTT, retx, drops, TLP/RTO, ...)", tsLog);
+  cmd.AddValue ("tsInterval", "timeseries.csv sampling interval (s)", tsInterval);
   cmd.AddValue ("animMeta", "NetAnim: include packet headers (QUIC PathID, frame types); large file", animMeta);
   cmd.AddValue ("netsim", "NetSimulyzer JSON file; empty = off", netsimFile);
@@ -779,4 +1001,8 @@ main (int argc, char *argv[])
       NS_FATAL_ERROR ("--animStart must be >= 0 and --animStop > --animStart");
     }
+  if (tsLog && tsInterval <= 0)
+    {
+      NS_FATAL_ERROR ("--tsInterval must be > 0");
+    }
   if (!netsimFile.empty () && netsimInterval <= 0)
     {
@@ -1050,4 +1276,81 @@ main (int argc, char *argv[])
     }
 
+  // Time-series tracking (after NetAnim and NetSimulyzer setup, before Run).
+  if (tsLog)
+    {
+      const uint32_t n = paths.size ();
+      g_ts.on = true;
+      g_ts.interval = tsInterval;
+      g_ts.stop = stopTime;
+      g_ts.app = sourceApps.Get (0);
+      g_ts.fm = &flowmon;
+      g_ts.mon = monitor;
+      g_ts.paths = &paths;
+      g_ts.p.assign (n, TsPath ());
+      g_ts.out.open ((outPrefix + "/timeseries.csv").c_str ());
+      g_ts.out << std::setprecision (9);
+      g_ts.out << "t_app_s,path,subflow_state,cwnd_B,ssthresh_B,inflight_B,rtt_last_ms,srtt_code_ms,"
+                  "rttvar_code_ms,srtt_ewma_ms,rttvar_ewma_ms,cong_state,tlp_count,rto_count,alarm_running,"
+                  "alarm_type,tx_bytes,rx_bytes,retx_bytes,retx_frames,drop_data_pkts,drop_ack_pkts\n";
+      for (uint32_t k = 0; k < n; ++k)
+        {
+          paths[k].neck.Get (1)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, true));
+          paths[k].neck.Get (0)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, false));
+        }
+      cli->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("SendOutgoing", MakeCallback (&TsClientTx));
+
+      if (nsOrch)
+        {
+          struct Coll
+          {
+            std::string name;
+            std::vector<int> series;
+          };
+          const Coll colls[] = {
+            {"Congestion window and in-flight (KB) per path", {TS_CWND, TS_INFLIGHT}},
+            {"RTT (ms) per path: last sample, EWMA, code SRTT", {TS_RTT, TS_SRTT_EWMA, TS_SRTT_CODE}},
+            {"Retransmitted KB (cumulative) and bottleneck drops (packets) per path",
+             {TS_RETX, TS_DROP_DATA, TS_DROP_ACK}},
+            {"TLP count, RTO count, loss-detection alarm running per path", {TS_TLP, TS_RTO, TS_ALARM}}};
+          const char *names[TS_N] = {"cwnd", "in-flight", "RTT sample", "SRTT (EWMA)", "SRTT (code)",
+                                     "retx KB", "drops data", "drops ACK", "TLP count", "RTO count",
+                                     "alarm running"};
+          const netsimulyzer::Color3Value pal[2][3] = {
+            {netsimulyzer::BLUE_VALUE, netsimulyzer::DARK_BLUE_VALUE, netsimulyzer::GREEN_VALUE},
+            {netsimulyzer::RED_VALUE, netsimulyzer::DARK_RED_VALUE, netsimulyzer::ORANGE_VALUE}};
+          for (uint32_t k = 0; k < n; ++k)
+            {
+              g_ts.p[k].ns.resize (TS_N);
+            }
+          for (const Coll &cdef : colls)
+            {
+              Ptr<netsimulyzer::SeriesCollection> coll = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
+              coll->SetAttribute ("Name", StringValue (cdef.name));
+              for (uint32_t k = 0; k < n; ++k)
+                {
+                  for (uint32_t j = 0; j < cdef.series.size (); ++j)
+                    {
+                      std::ostringstream nm;
+                      nm << "P" << k << " " << names[cdef.series[j]];
+                      Ptr<netsimulyzer::XYSeries> xs = NsMakeSeries (nsOrch, nm.str (), pal[k % 2][j % 3]);
+                      g_ts.p[k].ns[cdef.series[j]] = xs;
+                      coll->Add (xs);
+                    }
+                }
+            }
+        }
+      if (anim)
+        {
+          const char *cn[] = {"cwnd KB", "in-flight KB", "RTT sample ms", "SRTT EWMA ms", "retx KB (cum.)",
+                              "TLP count", "RTO count"};
+          for (const char *c : cn)
+            {
+              g_ts.animCounters.push_back (anim->AddNodeCounter (c, AnimationInterface::DOUBLE_COUNTER));
+            }
+          g_ts.anim = anim;
+        }
+      Simulator::Schedule (Seconds (commStart + tsInterval), &TsSample);
+    }
+
   Simulator::Stop (Seconds (stopTime));
   Simulator::Run ();
@@ -1075,4 +1378,12 @@ main (int argc, char *argv[])
   Simulator::Destroy ();
   g_nsLog = 0;
+  if (g_ts.on)
+    {
+      g_ts.out.close ();
+      g_ts.sock = 0;
+      g_ts.app = 0;
+      g_ts.mon = 0;
+      g_ts.anim = 0;
+    }
   g_nsLinks.clear ();
   delete anim;
```

## 시계열 그래프 선 구분 (브랜치 feat/w3-ts-style)

- NetSimulyzer 뷰어는 그래프 선을 모두 가는 실선으로 그린다. JSON에 선 두께·점선 항목이 없어 프로그램 쪽에서 바꿀 수 없다. 그래서 시계열 그래프 4개의 계열마다 점 모양을 다르게 줬다. 변수마다 모양이 다르고(첫째 원, 둘째 사각, 셋째 별/삼각), P0는 채운 모양·P1은 테두리 모양이다. 횟수·누적 값(재전송, 드롭, TLP, RTO, 타이머)은 계단선(`StepFloor`)으로 그린다.
- 두껍고 선 모양이 다른 그림은 `3w-4w/plot_timeseries.py <실행 폴더>`로 만든다(`timeseries.png`). 선 두께 2.6, P0 실선·P1 점선, 변수마다 색과 표식, `events.csv`로 단절 구간(회색)·열화 구간(주황)을 칠한다.
- 결과 같음 확인: ho_fade 기본 인자 fct 13.6299541, rx 트레이스 동일.

변경 코드(diff):

```diff
diff --git a/scratch/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab.cc
index 34588e7..6b604d8 100644
--- a/scratch/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab.cc
@@ -1319,4 +1319,8 @@ main (int argc, char *argv[])
             {netsimulyzer::BLUE_VALUE, netsimulyzer::DARK_BLUE_VALUE, netsimulyzer::GREEN_VALUE},
             {netsimulyzer::RED_VALUE, netsimulyzer::DARK_RED_VALUE, netsimulyzer::ORANGE_VALUE}};
+          const netsimulyzer::XYSeries::PointMode mark[2][3] = {
+            {netsimulyzer::XYSeries::Disk, netsimulyzer::XYSeries::CrossSquare, netsimulyzer::XYSeries::Star},
+            {netsimulyzer::XYSeries::Circle, netsimulyzer::XYSeries::Square, netsimulyzer::XYSeries::Triangle}};
+          const bool step[TS_N] = {false, false, false, false, false, true, true, true, true, true, true};
           for (uint32_t k = 0; k < n; ++k)
             {
@@ -1334,4 +1338,15 @@ main (int argc, char *argv[])
                       nm << "P" << k << " " << names[cdef.series[j]];
                       Ptr<netsimulyzer::XYSeries> xs = NsMakeSeries (nsOrch, nm.str (), pal[k % 2][j % 3]);
+                      // The viewer draws every series as a thin solid line (no width or dash
+                      // option), so series are told apart by point markers: shape per variable,
+                      // filled/solid shape for P0 and outline shape for P1. Counters are drawn
+                      // as steps.
+                      xs->SetAttribute ("PointMode", EnumValue (mark[k % 2][j % 3]));
+                      xs->SetAttribute ("PointColor", netsimulyzer::OptionalValue<netsimulyzer::Color3> (
+                                                        pal[k % 2][j % 3].Get ()));
+                      if (step[cdef.series[j]])
+                        {
+                          xs->SetAttribute ("Connection", EnumValue (netsimulyzer::XYSeries::StepFloor));
+                        }
                       g_ts.p[k].ns[cdef.series[j]] = xs;
                       coll->Add (xs);
```

## 시계열 차트 변수별 분리와 반영 검토 (브랜치 feat/w3-ts-split)

지시서 항목 "경로별 송·수신 바이트, SRTT, cwnd, in-flight, 손실·재전송 수, 서브플로우 상태(VALIDATING/ACTIVE/CLOSING/CLOSED)의 Trace/Callback" 반영 검토:

| 항목 | `timeseries.csv` 열 | 이전 차트 | 지금 |
|---|---|---|---|
| 경로별 송신 바이트 | `tx_bytes` | CSV에만 있고 차트 없음 | 차트 추가 |
| 경로별 수신 바이트 | `rx_bytes` | CSV에만 있음(별도 처리량 그래프는 router B 수신률) | 차트 추가 |
| SRTT | `srtt_code_ms`, `srtt_ewma_ms` | RTT 표본과 한 그래프 | 각각 분리 |
| cwnd | `cwnd_B` | in-flight와 한 그래프 | 분리 |
| in-flight | `inflight_B` | cwnd와 한 그래프 | 분리 |
| 손실 수 | `drop_data_pkts`, `drop_ack_pkts` (병목 드롭), 새 열 `lost_marked_B` | 드롭만, 재전송과 한 그래프 | 드롭 2개 분리, 송신 쪽 손실 판정 바이트 추가 |
| 재전송 수 | `retx_bytes`, `retx_frames` | 바이트만 | 바이트·프레임 각각 |
| 서브플로우 상태 | `subflow_state` | CSV에만 있음 | 차트 추가 |

- `lost_marked_B`는 송신 버퍼가 손실로 표시했지만 아직 정리되지 않은 바이트(`QuicSocketTxBuffer::GetLost(k)`, 읽기만 함)의 순간값이다. 손실 판정 직후 바로 재전송되므로 0이 아닌 순간이 드물다(ho_fade 1행). 손실 판정 누적 횟수를 주는 Trace는 src에 없어서, 누적은 `retx_frames`(판정 뒤 재전송)와 병목 드롭으로 본다.
- 서브플로우 상태: src에서 상태를 바꾸는 곳은 Validating·Active뿐이다(`mp-quic-path-manager.cc` 84·109·131행, `quic-socket-base.cc` 3303·3331행). Closing·Closed로 가는 코드가 없어 단절 중에도 Active로 남는다.
- NetSimulyzer: 변수마다 그래프 하나(16개), 그래프 안에 P0(파랑 채운 원)·P1(빨강 사각). NetAnim 노드 카운터도 16개 전부.
- `plot_timeseries.py`: 변수마다 PNG 하나(`<실행 폴더>/timeseries/NN_<변수>.png`, 16장)와 전체를 한 장에 모은 `timeseries.png`. P0 실선·P1 점선, 선 두께 2.6.
- 결과 같음 확인: ho_blackout 5 MB(`--netsim --anim` 켬), ho_fade 기본 인자 fct 13.6299541, rx 트레이스 동일. 단위 시험 18개 통과.

변경 코드(diff):

```diff
diff --git a/scratch/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab.cc
index 6b604d8..9861ce7 100644
--- a/scratch/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab.cc
@@ -739,9 +739,33 @@ struct TsState
 static TsState g_ts;
 
+// One chart (NetSimulyzer collection / NetAnim counter) per variable, P0 and P1 in each.
 enum TsSeries
 {
-  TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_EWMA, TS_SRTT_CODE, TS_RETX, TS_DROP_DATA, TS_DROP_ACK,
-  TS_TLP, TS_RTO, TS_ALARM, TS_N
+  TS_TX, TS_RX, TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_CODE, TS_SRTT_EWMA, TS_RETX_B, TS_RETX_N,
+  TS_LOST_MARKED, TS_DROP_DATA, TS_DROP_ACK, TS_TLP, TS_RTO, TS_ALARM, TS_STATE, TS_N
 };
+struct TsVarDef
+{
+  const char *title;   // chart title
+  const char *shortName;
+  bool step;           // counters and states are drawn as steps
+};
+static const TsVarDef g_tsVar[TS_N] = {
+  {"Sent bytes per path, data direction (MB, cumulative)", "tx MB", false},
+  {"Received bytes per path, data direction (MB, cumulative)", "rx MB", false},
+  {"Congestion window per path (KB)", "cwnd KB", false},
+  {"Bytes in flight per path (KB)", "in-flight KB", false},
+  {"RTT sample per path (ms)", "RTT sample ms", false},
+  {"SRTT used by the code per path (ms, integer-division bug)", "SRTT code ms", false},
+  {"SRTT recomputed as EWMA of RTT samples per path (ms)", "SRTT EWMA ms", false},
+  {"Retransmitted STREAM bytes per path (KB, cumulative)", "retx KB", true},
+  {"Retransmitted STREAM frames per path (cumulative)", "retx frames", true},
+  {"Bytes marked lost by the sender, not yet acked per path (KB)", "lost marked KB", true},
+  {"Bottleneck drops, data direction, per path (packets, cumulative)", "drops data", true},
+  {"Bottleneck drops, ACK direction, per path (packets, cumulative)", "drops ACK", true},
+  {"TLP count per path", "TLP count", true},
+  {"RTO count per path", "RTO count", true},
+  {"Loss-detection alarm running per path (1 = running)", "alarm running", true},
+  {"Subflow state per path (0 Validating, 1 Active, 2 Closing, 3 Closed)", "subflow state", true}};
 
 static void
@@ -864,4 +888,6 @@ TsSample ()
           double srttCode = tcb->m_smoothedRtt.GetSeconds () * 1000.0;
           bool alarm = tcb->m_lossDetectionAlarm.IsRunning ();
+          double lostMarked = txb->GetLost (k);   // read-only loop over the sent list
+          int state = static_cast<int> (sf[k]->m_subflowState.Get ());
           g_ts.out << tApp << "," << k << "," << static_cast<int> (sf[k]->m_subflowState.Get ()) << ","
                    << cwnd << "," << tcb->m_ssThresh.Get () << "," << inflight << "," << rtt << ","
@@ -871,27 +897,35 @@ TsSample ()
                    << tcb->m_rtoCount << "," << (alarm ? 1 : 0) << "," << unsigned (tcb->m_alarmType) << ","
                    << tx[k] << "," << rx[k] << "," << tp.retxBytes << "," << tp.retxFrames << ","
-                   << tp.dropData << "," << tp.dropAck << "\n";
+                   << tp.dropData << "," << tp.dropAck << "," << lostMarked << "\n";
+          double v[TS_N];
+          v[TS_TX] = tx[k] / 1e6;
+          v[TS_RX] = rx[k] / 1e6;
+          v[TS_CWND] = cwnd / 1000.0;
+          v[TS_INFLIGHT] = inflight / 1000.0;
+          v[TS_RTT] = rtt;
+          v[TS_SRTT_CODE] = srttCode;
+          v[TS_SRTT_EWMA] = tp.srtt < 0 ? 0 : tp.srtt;
+          v[TS_RETX_B] = tp.retxBytes / 1000.0;
+          v[TS_RETX_N] = tp.retxFrames;
+          v[TS_LOST_MARKED] = lostMarked / 1000.0;
+          v[TS_DROP_DATA] = tp.dropData;
+          v[TS_DROP_ACK] = tp.dropAck;
+          v[TS_TLP] = tcb->m_tlpCount;
+          v[TS_RTO] = tcb->m_rtoCount;
+          v[TS_ALARM] = alarm ? 1 : 0;
+          v[TS_STATE] = state;
           if (!tp.ns.empty ())
             {
-              tp.ns[TS_CWND]->Append (now, cwnd / 1000.0);
-              tp.ns[TS_INFLIGHT]->Append (now, inflight / 1000.0);
-              tp.ns[TS_RTT]->Append (now, rtt);
-              tp.ns[TS_SRTT_EWMA]->Append (now, tp.srtt < 0 ? 0 : tp.srtt);
-              tp.ns[TS_SRTT_CODE]->Append (now, srttCode);
-              tp.ns[TS_RETX]->Append (now, tp.retxBytes / 1000.0);
-              tp.ns[TS_DROP_DATA]->Append (now, tp.dropData);
-              tp.ns[TS_DROP_ACK]->Append (now, tp.dropAck);
-              tp.ns[TS_TLP]->Append (now, tcb->m_tlpCount);
-              tp.ns[TS_RTO]->Append (now, tcb->m_rtoCount);
-              tp.ns[TS_ALARM]->Append (now, alarm ? 1 : 0);
+              for (uint32_t j = 0; j < TS_N; ++j)
+                {
+                  tp.ns[j]->Append (now, v[j]);
+                }
             }
-          if (g_ts.anim && now >= 0)
+          if (g_ts.anim)
             {
               uint32_t node = (*g_ts.paths)[k].neck.Get (0)->GetNode ()->GetId ();
-              const double v[] = {cwnd / 1000.0, inflight / 1000.0, rtt, tp.srtt < 0 ? 0 : tp.srtt,
-                                  tp.retxBytes / 1000.0, double (tcb->m_tlpCount), double (tcb->m_rtoCount)};
-              for (uint32_t c = 0; c < g_ts.animCounters.size (); ++c)
+              for (uint32_t j = 0; j < g_ts.animCounters.size (); ++j)
                 {
-                  g_ts.anim->UpdateNodeCounter (g_ts.animCounters[c], node, v[c]);
+                  g_ts.anim->UpdateNodeCounter (g_ts.animCounters[j], node, v[j]);
                 }
             }
@@ -1292,5 +1326,5 @@ main (int argc, char *argv[])
       g_ts.out << "t_app_s,path,subflow_state,cwnd_B,ssthresh_B,inflight_B,rtt_last_ms,srtt_code_ms,"
                   "rttvar_code_ms,srtt_ewma_ms,rttvar_ewma_ms,cong_state,tlp_count,rto_count,alarm_running,"
-                  "alarm_type,tx_bytes,rx_bytes,retx_bytes,retx_frames,drop_data_pkts,drop_ack_pkts\n";
+                  "alarm_type,tx_bytes,rx_bytes,retx_bytes,retx_frames,drop_data_pkts,drop_ack_pkts,lost_marked_B\n";
       for (uint32_t k = 0; k < n; ++k)
         {
@@ -1302,54 +1336,36 @@ main (int argc, char *argv[])
       if (nsOrch)
         {
-          struct Coll
-          {
-            std::string name;
-            std::vector<int> series;
-          };
-          const Coll colls[] = {
-            {"Congestion window and in-flight (KB) per path", {TS_CWND, TS_INFLIGHT}},
-            {"RTT (ms) per path: last sample, EWMA, code SRTT", {TS_RTT, TS_SRTT_EWMA, TS_SRTT_CODE}},
-            {"Retransmitted KB (cumulative) and bottleneck drops (packets) per path",
-             {TS_RETX, TS_DROP_DATA, TS_DROP_ACK}},
-            {"TLP count, RTO count, loss-detection alarm running per path", {TS_TLP, TS_RTO, TS_ALARM}}};
-          const char *names[TS_N] = {"cwnd", "in-flight", "RTT sample", "SRTT (EWMA)", "SRTT (code)",
-                                     "retx KB", "drops data", "drops ACK", "TLP count", "RTO count",
-                                     "alarm running"};
-          const netsimulyzer::Color3Value pal[2][3] = {
-            {netsimulyzer::BLUE_VALUE, netsimulyzer::DARK_BLUE_VALUE, netsimulyzer::GREEN_VALUE},
-            {netsimulyzer::RED_VALUE, netsimulyzer::DARK_RED_VALUE, netsimulyzer::ORANGE_VALUE}};
-          const netsimulyzer::XYSeries::PointMode mark[2][3] = {
-            {netsimulyzer::XYSeries::Disk, netsimulyzer::XYSeries::CrossSquare, netsimulyzer::XYSeries::Star},
-            {netsimulyzer::XYSeries::Circle, netsimulyzer::XYSeries::Square, netsimulyzer::XYSeries::Triangle}};
-          const bool step[TS_N] = {false, false, false, false, false, true, true, true, true, true, true};
+          // One graph per variable; P0 and P1 differ by color and point shape (the viewer
+          // draws every line thin and solid, without width or dash options).
+          const netsimulyzer::Color3Value pal[4] = {netsimulyzer::BLUE_VALUE, netsimulyzer::RED_VALUE,
+                                                    netsimulyzer::GREEN_VALUE, netsimulyzer::ORANGE_VALUE};
+          const netsimulyzer::XYSeries::PointMode mark[4] = {
+            netsimulyzer::XYSeries::Disk, netsimulyzer::XYSeries::Square, netsimulyzer::XYSeries::Triangle,
+            netsimulyzer::XYSeries::Diamond};
           for (uint32_t k = 0; k < n; ++k)
             {
               g_ts.p[k].ns.resize (TS_N);
             }
-          for (const Coll &cdef : colls)
+          for (uint32_t j = 0; j < TS_N; ++j)
             {
               Ptr<netsimulyzer::SeriesCollection> coll = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
-              coll->SetAttribute ("Name", StringValue (cdef.name));
+              coll->SetAttribute ("Name", StringValue (g_tsVar[j].title));
               for (uint32_t k = 0; k < n; ++k)
                 {
-                  for (uint32_t j = 0; j < cdef.series.size (); ++j)
+                  std::ostringstream nm;
+                  nm << "P" << k << " " << g_tsVar[j].shortName;
+                  Ptr<netsimulyzer::XYSeries> xs = NsMakeSeries (nsOrch, nm.str (), pal[k % 4]);
+                  xs->SetAttribute ("PointMode", EnumValue (mark[k % 4]));
+                  xs->SetAttribute ("PointColor",
+                                    netsimulyzer::OptionalValue<netsimulyzer::Color3> (pal[k % 4].Get ()));
+                  if (g_tsVar[j].step)
                     {
-                      std::ostringstream nm;
-                      nm << "P" << k << " " << names[cdef.series[j]];
-                      Ptr<netsimulyzer::XYSeries> xs = NsMakeSeries (nsOrch, nm.str (), pal[k % 2][j % 3]);
-                      // The viewer draws every series as a thin solid line (no width or dash
-                      // option), so series are told apart by point markers: shape per variable,
-                      // filled/solid shape for P0 and outline shape for P1. Counters are drawn
-                      // as steps.
-                      xs->SetAttribute ("PointMode", EnumValue (mark[k % 2][j % 3]));
-                      xs->SetAttribute ("PointColor", netsimulyzer::OptionalValue<netsimulyzer::Color3> (
-                                                        pal[k % 2][j % 3].Get ()));
-                      if (step[cdef.series[j]])
-                        {
-                          xs->SetAttribute ("Connection", EnumValue (netsimulyzer::XYSeries::StepFloor));
-                        }
-                      g_ts.p[k].ns[cdef.series[j]] = xs;
-                      coll->Add (xs);
+                      xs->SetAttribute ("Connection", EnumValue (netsimulyzer::XYSeries::StepFloor));
                     }
+                  PointerValue y;
+                  xs->GetAttribute ("YAxis", y);
+                  y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue (g_tsVar[j].shortName));
+                  g_ts.p[k].ns[j] = xs;
+                  coll->Add (xs);
                 }
             }
@@ -1357,9 +1373,8 @@ main (int argc, char *argv[])
       if (anim)
         {
-          const char *cn[] = {"cwnd KB", "in-flight KB", "RTT sample ms", "SRTT EWMA ms", "retx KB (cum.)",
-                              "TLP count", "RTO count"};
-          for (const char *c : cn)
+          for (uint32_t j = 0; j < TS_N; ++j)
             {
-              g_ts.animCounters.push_back (anim->AddNodeCounter (c, AnimationInterface::DOUBLE_COUNTER));
+              g_ts.animCounters.push_back (
+                anim->AddNodeCounter (g_tsVar[j].shortName, AnimationInterface::DOUBLE_COUNTER));
             }
           g_ts.anim = anim;
```

## 실험 프로그램 파일 분리, P0 위·P1 아래 배치, ho_mbb_emul 충돌 수정 (브랜치 feat/w3-lab-split)

### 파일 분리

`scratch/mpquic-sched-lab.cc`(1,460줄)를 폴더 `scratch/mpquic-sched-lab/`로 나눴다. waf는 scratch 아래 폴더의 `.cc`를 모두 묶어 프로그램 하나로 빌드하므로, 실행 파일은 `build/scratch/mpquic-sched-lab/mpquic-sched-lab`이 된다. 함수 본문은 옮기기만 했다(아래 "동작 변경" 3가지 제외).

| 파일 | 내용 | 옛 파일 줄 |
|---|---|---|
| `lab-common.h` | 공통 include | 34~57 |
| `topology.h/.cc` | `PathSpec`, `PathLinks`, `MakeProfile`, `BuildTopology`, `CheckInterfaceOrder`, `DataFlowPath` | 61~183, 648~667 |
| `link-state.h/.cc` | `LinkState`, 오류 모델, `ApplyLinkState`, `ScheduleLinkState`, `events.csv` | 186~304, 501~511 |
| `scenarios.h/.cc` | `FadeStage`, `MbbP1Weak`, `ScheduleScenario` | 513~626 |
| `timeseries.h/.cc` | 시계열 추적 전체, `TimeseriesSetup`/`TimeseriesClose` | 691~938, 1312~1383 |
| `visual.h/.cc` | NetSimulyzer(링크, 송신 원, ACK 보기, 처리량), NetAnim, 배치 `SetLayout` | 306~499, 1106~1115, 1155~1310 |
| `mpquic-sched-lab.cc` | 인자, 설정 순서, 실행 상태(`SinkRx`, `ThroughputMonitor`), `summary.csv` | 나머지 |

- `ApplyLinkState`가 NetSimulyzer 전역 변수를 직접 건드리던 부분은 `VisualLinkState(k, cut, 로그 한 줄)` 호출로 바꿨다(같은 동작).
- 다른 파일에서 쓰는 함수·변수만 `static`을 뗐다(`DataFlowPath`, `InstallErrorModels`, `InitialLinkState`, `MbbP1Weak`, `NsMakeSeries`, `g_commStart`, `g_events`, `g_normal`, `g_maxSimTime`).
- `run_sweep.py`: 실행 파일 경로를 `program_path()`로 찾는다(`build/scratch/<이름>/<이름>`이 있으면 그것, 없으면 `build/scratch/<이름>`).
- 빌드 주의: 옛 실행 파일 `build/scratch/mpquic-sched-lab`가 남아 있으면 waf가 같은 이름의 폴더를 못 만들어 실패한다("Could not create the directory"). 한 번 지우고 빌드한다.

### 동작 변경 1: P0 위, P1 아래 (NetAnim·NetSimulyzer 같게)

NetAnim은 y가 아래로, NetSimulyzer는 위로 커져서 같은 좌표가 두 도구에서 위아래가 뒤집혀 보였다. 도구마다 y를 뒤집은 배치를 준다. NetAnim은 writer를 만들 때, NetSimulyzer는 시뮬레이션 시작 때 위치를 읽으므로, NetAnim 배치 → NetAnim writer 생성 → NetSimulyzer 배치 순서로 둔다. NetAnim 위치 폴링은 꺼서(위치는 고정) 바꾼 배치가 NetAnim 파일에 들어가지 않게 했다. 클라이언트·서버는 두 경로의 가운데(y 35)로 옮겼다.

```diff
-  // Fixed positions for NetAnim and NetSimulyzer (constant-position mobility, no randomness).
-  if (!animFile.empty () || !netsimFile.empty ())
-    {
-      AnimationInterface::SetConstantPosition (cli, 0, 50);
-      AnimationInterface::SetConstantPosition (srv, 100, 50);
-      for (uint32_t k = 0; k < paths.size (); ++k)
-        {
-          AnimationInterface::SetConstantPosition (paths[k].neck.Get (0)->GetNode (), 30, 20 + 30 * k);
-          AnimationInterface::SetConstantPosition (paths[k].neck.Get (1)->GetNode (), 70, 20 + 30 * k);
-        }
-    }
+  if (!animFile.empty () || !netsimFile.empty ())
+    {
+      SetLayout (cli, srv, paths, LAYOUT_NETANIM);
+    }
   ... NetsimSetup (...)
+  anim = NetAnimSetup (...);
+  anim->SetMobilityPollInterval (Seconds (stopTime + 1));
+  if (nsOrch)
+    {
+      SetLayout (cli, srv, paths, LAYOUT_NETSIM);
+    }
```

```cpp
// visual.cc
void
SetLayout (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathLinks> &paths, LayoutFor tool)
{
  const double top = 20;
  const double bottom = 20 + 30.0 * (paths.size () - 1);
  const double mid = (top + bottom) / 2;
  for (uint32_t k = 0; k < paths.size (); ++k)
    {
      double y = top + 30.0 * k;
      if (tool == LAYOUT_NETSIM)
        {
          y = top + bottom - y;
        }
      AnimationInterface::SetConstantPosition (paths[k].neck.Get (0)->GetNode (), 30, y);
      AnimationInterface::SetConstantPosition (paths[k].neck.Get (1)->GetNode (), 70, y);
    }
  AnimationInterface::SetConstantPosition (cli, 0, mid);
  AnimationInterface::SetConstantPosition (srv, 100, mid);
}
```

결과(2경로): NetAnim P0 y 20·P1 y 50, NetSimulyzer P0 y 50·P1 y 20, 클라이언트·서버 y 35. 두 도구 모두 P0가 위다.

### 동작 변경 2: 시계열 추적이 ho_mbb_emul에서 충돌하던 문제 (PR #8부터)

파일을 나눈 뒤 시나리오 5개를 옛·새 실행 파일로 비교하다 찾았다. `ho_mbb_emul`은 PR #8(시계열 추적, 기본 켬) 이후 옛 실행 파일도 시작 직후 Segmentation fault(139)로 끝났다. 송신 버퍼의 경로별 목록은 서브플로우가 Active가 될 때 생기는데(`QuicSocketTxBuffer::AddSentList`, `quic-socket-base.cc` 3305·3332행), ho_mbb_emul은 P1이 1 Mbps/100 ms로 늦게 검증돼 그 전에 `BytesInFlight(1)`을 읽어 범위를 벗어났다(gdb: `quic-socket-tx-buffer.cc:704`, `TsSample`). Active일 때만 읽고 그 전에는 0을 쓴다.

```diff
-          double inflight = txb->BytesInFlight (k);
+          bool hasSentList = sf[k]->m_subflowState.Get () == MpQuicSubFlow::Active;
+          double inflight = hasSentList ? txb->BytesInFlight (k) : 0;
 ...
-          double lostMarked = txb->GetLost (k);
+          double lostMarked = hasSentList ? txb->GetLost (k) : 0;
```

### 동작 변경 3: run_sweep 실행 파일 경로

```diff
diff --git a/3w-4w/run_sweep.py b/3w-4w/run_sweep.py
index b1d6d4f..c5a75b2 100644
--- a/3w-4w/run_sweep.py
+++ b/3w-4w/run_sweep.py
@@ -2,7 +2,7 @@
 """run_sweep.py - run handover scenario x scheduler x seed sweeps of mpquic-sched-lab, one CSV row per run.
 
 Week 3-4 copy of 1w-2w/run_sweep.py (1w-2w/ is unchanged). Runs inside the mpquic-ns3 container
-(fork layout: <repo>/3w-4w). Each run executes build/scratch/mpquic-sched-lab directly (no ./waf) in its
+(fork layout: <repo>/3w-4w). Each run executes build/scratch/mpquic-sched-lab/mpquic-sched-lab directly (no ./waf) in its
 own temp directory, because the program writes fixed-name files (summary.csv, events.csv, timeseries.csv,
 scheduler<N>-rx.txt, scheduler<N>-paths.txt) into the current directory.
 
@@ -235,10 +235,17 @@ def row_status(returncode, timed_out, summary):
     return "failed"
 
 
+def program_path(prog):
+    """build/scratch/<prog>/<prog> for a multi-file scratch program (waf builds scratch/<dir>/ that way),
+    else build/scratch/<prog> for a single-file one."""
+    sub = REPO / "build" / "scratch" / prog / prog
+    return sub if sub.exists() else REPO / "build" / "scratch" / prog
+
+
 def run_one(job, keep_raw, raw_root, timeout):
     scen_name, scen, sched, sid, seed = job["scenario"], job["scen"], job["scheduler"], job["sid"], job["seed"]
     prog = scen.get("program", DEFAULT_PROGRAM)
-    exe = REPO / "build" / "scratch" / prog
+    exe = program_path(prog)
     args = [str(exe)] + build_args(scen, sid, seed)
     row = {"scenario": scen_name, "scheduler": sched, "scheduler_id": sid, "seed": seed,
            "cmd": " ".join([prog] + args[1:])}
@@ -430,7 +437,7 @@ def main():
         check_resume_overrides(json.loads(meta_path.read_text()), overrides)
 
     for n in names:
-        exe = REPO / "build" / "scratch" / scen_all[n].get("program", DEFAULT_PROGRAM)
+        exe = program_path(scen_all[n].get("program", DEFAULT_PROGRAM))
         if not exe.exists() and not a.dry_run:
             raise SystemExit(f"missing {exe} - build it first (cd {REPO} && ./waf build)")
 
```

### 확인

- 옛 실행 파일(분리 전)과 새 실행 파일 비교, drone·MinRTT·seed 2·4 MB·maxSimTime 12: none, ho_fade, ho_blackout, ho_long은 `summary.csv`(sim_wall_s 제외), `events.csv`, `scheduler1-rx.txt`, `scheduler1-paths.txt`, `timeseries.csv` 모두 같음. ho_mbb_emul은 옛 파일을 `--tsLog=0`으로 돌려 비교해 `timeseries.csv` 외 모두 같음(새 파일은 충돌 없이 끝남).
- ho_fade 기본 인자 fct 13.6299541, rx 트레이스 같음. NetAnim 파일에 위치 갱신(`<nu p="p"`) 0개.
- 단위 시험 18개 통과.

## 시계열: 구간 송·수신 속도, 큐 드롭 추가, 손실 표시 바이트 제거, SRTT 비교 그래프 (브랜치 feat/w3-ts-rates)

- `lost_marked_B` 열·그래프 제거(손실은 드롭 수로 본다).
- 새 열 `tx_rate_mbps`, `rx_rate_mbps`: 샘플 간격(기본 0.1 s) 동안 보낸·받은 양(FlowMonitor 차이 × 8 / 간격).
- 새 열 `qdrop_data_pkts`, `qdrop_ack_pkts`: 큐 드롭(누적). 라우터 장치에는 `Ipv4AddressHelper::Assign`이 기본 큐 디스크 FqCoDel을 설치한다(`ipv4-address-helper.cc` 168~183행, `TrafficControlHelper::Default`). 기존 `drop_*_pkts`(`PhyRxDrop`)는 오류 모델이 버린 것(링크 손실·단절)만 센다. 큐 디스크 `Drop`과 장치 큐 `Drop`을 라우터 A(데이터 방향)·B(ACK 방향)에 연결했다.
  - ho_blackout(wifi5g, MinRTT, seed 1)에서 P0 단절 뒤 P1으로 몰린 2.2~2.7 s에 P1 큐 드롭 12개(CoDel), 그때 P1 cwnd가 537 KB → 292 → 146 → 73 KB로 줄었다. 이전에는 이 드롭이 어디에도 보이지 않았다.
- NetSimulyzer에 "SRTT per path: code value vs EWMA" 비교 그래프 추가(같은 계열을 한 그래프에), PNG도 `10_srtt_compare.png`.
- 열 순서: 기존 열 뒤에 `tx_rate_mbps,rx_rate_mbps,qdrop_data_pkts,qdrop_ack_pkts`(맨 끝의 `lost_marked_B` 자리).
- 확인: ho_fade 기본 인자 fct 13.6299541, rx 트레이스 같음. ho_blackout·ho_long(BLEST seed 3) 분리 전 실행 파일과 summary·events·rx 같음. 단위 시험 18개 통과.

변경 코드(diff):

```diff
diff --git a/3w-4w/plot_timeseries.py b/3w-4w/plot_timeseries.py
index 75cc8d8..89ae01f 100644
--- a/3w-4w/plot_timeseries.py
+++ b/3w-4w/plot_timeseries.py
@@ -28,4 +28,6 @@ VARS = [
     ("tx_bytes", "tx_bytes", 1e-6, "MB", "Sent bytes, data direction (cumulative)", False),
     ("rx_bytes", "rx_bytes", 1e-6, "MB", "Received bytes, data direction (cumulative)", False),
+    ("tx_rate", "tx_rate_mbps", 1, "Mb/s", "Sent per interval, data direction", False),
+    ("rx_rate", "rx_rate_mbps", 1, "Mb/s", "Received per interval, data direction", False),
     ("cwnd", "cwnd_B", 1e-3, "KB", "Congestion window", False),
     ("inflight", "inflight_B", 1e-3, "KB", "Bytes in flight", False),
@@ -33,9 +35,11 @@ VARS = [
     ("srtt_code", "srtt_code_ms", 1, "ms", "SRTT used by the code (integer-division bug)", False),
     ("srtt_ewma", "srtt_ewma_ms", 1, "ms", "SRTT recomputed as EWMA of RTT samples", False),
+    ("srtt_compare", ["srtt_code_ms", "srtt_ewma_ms"], 1, "ms", "SRTT: code value (thin) vs EWMA (thick)", False),
     ("retx_bytes", "retx_bytes", 1e-3, "KB", "Retransmitted STREAM bytes (cumulative)", True),
     ("retx_frames", "retx_frames", 1, "frames", "Retransmitted STREAM frames (cumulative)", True),
-    ("lost_marked", "lost_marked_B", 1e-3, "KB", "Bytes marked lost by the sender, not yet acked", True),
-    ("drops_data", "drop_data_pkts", 1, "packets", "Bottleneck drops, data direction (cumulative)", True),
-    ("drops_ack", "drop_ack_pkts", 1, "packets", "Bottleneck drops, ACK direction (cumulative)", True),
+    ("drops_data", "drop_data_pkts", 1, "packets", "Link loss/cut drops, data direction (cumulative)", True),
+    ("drops_ack", "drop_ack_pkts", 1, "packets", "Link loss/cut drops, ACK direction (cumulative)", True),
+    ("qdrops_data", "qdrop_data_pkts", 1, "packets", "Queue drops at router A, data direction (cumulative)", True),
+    ("qdrops_ack", "qdrop_ack_pkts", 1, "packets", "Queue drops at router B, ACK direction (cumulative)", True),
     ("tlp_count", "tlp_count", 1, "count", "TLP count", True),
     ("rto_count", "rto_count", 1, "count", "RTO count", True),
@@ -63,5 +67,11 @@ def draw(ax, ts, ev, tmax, var, every):
     _, col, scale, ylabel, title, step = var
     shade_events(ax, ev, tmax)
-    if col not in ts.columns:
+    if isinstance(col, list):
+        # comparison: first column thin, second thick, same path color
+        for k, g in ts.groupby("path"):
+            for c, lw, lab in ((col[0], 1.2, "code"), (col[1], LW, "EWMA")):
+                ax.plot(g["t_app_s"], g[c] * scale, color=PATH_COLOR.get(k, "k"), lw=lw,
+                        ls=PATH_STYLE.get(k, "-"), label="P%d %s" % (k, lab))
+    elif col not in ts.columns:
         ax.text(0.5, 0.5, "no column %s" % col, transform=ax.transAxes, ha="center")
     else:
diff --git a/scratch/mpquic-sched-lab/timeseries.cc b/scratch/mpquic-sched-lab/timeseries.cc
index f385f4e..cb79e4e 100644
--- a/scratch/mpquic-sched-lab/timeseries.cc
+++ b/scratch/mpquic-sched-lab/timeseries.cc
@@ -3,4 +3,5 @@
 #include "link-state.h"
 #include "visual.h"
+#include "ns3/traffic-control-module.h"
 // mpquic-bulk-send-application.h reuses bulk-send's include guard
 #undef BULK_SEND_APPLICATION_H
@@ -34,6 +35,10 @@ struct TsPath
   uint64_t retxBytes = 0;  // STREAM bytes sent again (offset below the highest sent)
   uint64_t retxFrames = 0;
-  uint64_t dropData = 0;   // packets dropped on the bottleneck, data direction (router B rx)
-  uint64_t dropAck = 0;    // packets dropped on the bottleneck, ACK direction (router A rx)
+  uint64_t dropData = 0;   // link loss/cut drops, data direction (router B rx error model)
+  uint64_t dropAck = 0;    // link loss/cut drops, ACK direction (router A rx error model)
+  uint64_t qdropData = 0;  // queue drops at router A (queue disc FqCoDel + device queue), data direction
+  uint64_t qdropAck = 0;   // queue drops at router B, ACK direction
+  uint64_t lastTx = 0;     // FlowMonitor bytes at the previous sample (for per-interval rates)
+  uint64_t lastRx = 0;
   std::vector<Ptr<netsimulyzer::XYSeries> > ns;   // NetSimulyzer series of this path
 };
@@ -60,6 +65,7 @@ static TsState g_ts;
 enum TsSeries
 {
-  TS_TX, TS_RX, TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_CODE, TS_SRTT_EWMA, TS_RETX_B, TS_RETX_N,
-  TS_LOST_MARKED, TS_DROP_DATA, TS_DROP_ACK, TS_TLP, TS_RTO, TS_ALARM, TS_STATE, TS_N
+  TS_TX, TS_RX, TS_TX_RATE, TS_RX_RATE, TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_CODE, TS_SRTT_EWMA,
+  TS_RETX_B, TS_RETX_N, TS_DROP_DATA, TS_DROP_ACK, TS_QDROP_DATA, TS_QDROP_ACK, TS_TLP, TS_RTO, TS_ALARM,
+  TS_STATE, TS_N
 };
 struct TsVarDef
@@ -72,4 +78,6 @@ static const TsVarDef g_tsVar[TS_N] = {
   {"Sent bytes per path, data direction (MB, cumulative)", "tx MB", false},
   {"Received bytes per path, data direction (MB, cumulative)", "rx MB", false},
+  {"Sent per interval per path, data direction (Mb/s)", "tx Mb/s", false},
+  {"Received per interval per path, data direction (Mb/s)", "rx Mb/s", false},
   {"Congestion window per path (KB)", "cwnd KB", false},
   {"Bytes in flight per path (KB)", "in-flight KB", false},
@@ -79,7 +87,8 @@ static const TsVarDef g_tsVar[TS_N] = {
   {"Retransmitted STREAM bytes per path (KB, cumulative)", "retx KB", true},
   {"Retransmitted STREAM frames per path (cumulative)", "retx frames", true},
-  {"Bytes marked lost by the sender, not yet acked per path (KB)", "lost marked KB", true},
-  {"Bottleneck drops, data direction, per path (packets, cumulative)", "drops data", true},
-  {"Bottleneck drops, ACK direction, per path (packets, cumulative)", "drops ACK", true},
+  {"Link loss/cut drops, data direction, per path (packets, cumulative)", "drops data", true},
+  {"Link loss/cut drops, ACK direction, per path (packets, cumulative)", "drops ACK", true},
+  {"Queue drops at router A, data direction, per path (packets, cumulative)", "queue drops data", true},
+  {"Queue drops at router B, ACK direction, per path (packets, cumulative)", "queue drops ACK", true},
   {"TLP count per path", "TLP count", true},
   {"RTO count per path", "RTO count", true},
@@ -117,4 +126,22 @@ TsDrop (uint32_t k, bool data, Ptr<const Packet>)
 }
 
+static void
+TsQueueDiscDrop (uint32_t k, bool data, Ptr<const QueueDiscItem>)
+{
+  if (k < g_ts.p.size ())
+    {
+      (data ? g_ts.p[k].qdropData : g_ts.p[k].qdropAck)++;
+    }
+}
+
+static void
+TsDevQueueDrop (uint32_t k, bool data, Ptr<const Packet>)
+{
+  if (k < g_ts.p.size ())
+    {
+      (data ? g_ts.p[k].qdropData : g_ts.p[k].qdropAck)++;
+    }
+}
+
 // Client IPv4 "SendOutgoing" (before fragmentation, packet starts at the UDP header).
 static void
@@ -204,5 +231,5 @@ TsSample ()
           // The tx buffer gets the sent list of path k only when the subflow becomes Active
           // (QuicSocketTxBuffer::AddSentList); reading it earlier indexes past the end
-          // (crashed ho_mbb_emul, where P1 validates late). Until then in-flight/lost are 0.
+          // (crashed ho_mbb_emul, where P1 validates late). Until then in-flight is 0.
           bool hasSentList = sf[k]->m_subflowState.Get () == MpQuicSubFlow::Active;
           double inflight = hasSentList ? txb->BytesInFlight (k) : 0;
@@ -210,6 +237,9 @@ TsSample ()
           double srttCode = tcb->m_smoothedRtt.GetSeconds () * 1000.0;
           bool alarm = tcb->m_lossDetectionAlarm.IsRunning ();
-          double lostMarked = hasSentList ? txb->GetLost (k) : 0;   // read-only loop over the sent list
           int state = static_cast<int> (sf[k]->m_subflowState.Get ());
+          double txRate = (tx[k] - tp.lastTx) * 8.0 / g_ts.interval / 1e6;
+          double rxRate = (rx[k] - tp.lastRx) * 8.0 / g_ts.interval / 1e6;
+          tp.lastTx = tx[k];
+          tp.lastRx = rx[k];
           g_ts.out << tApp << "," << k << "," << static_cast<int> (sf[k]->m_subflowState.Get ()) << ","
                    << cwnd << "," << tcb->m_ssThresh.Get () << "," << inflight << "," << rtt << ","
@@ -219,8 +249,11 @@ TsSample ()
                    << tcb->m_rtoCount << "," << (alarm ? 1 : 0) << "," << unsigned (tcb->m_alarmType) << ","
                    << tx[k] << "," << rx[k] << "," << tp.retxBytes << "," << tp.retxFrames << ","
-                   << tp.dropData << "," << tp.dropAck << "," << lostMarked << "\n";
+                   << tp.dropData << "," << tp.dropAck << "," << txRate << "," << rxRate << "," << tp.qdropData << ","
+                   << tp.qdropAck << "\n";
           double v[TS_N];
           v[TS_TX] = tx[k] / 1e6;
           v[TS_RX] = rx[k] / 1e6;
+          v[TS_TX_RATE] = txRate;
+          v[TS_RX_RATE] = rxRate;
           v[TS_CWND] = cwnd / 1000.0;
           v[TS_INFLIGHT] = inflight / 1000.0;
@@ -230,7 +263,8 @@ TsSample ()
           v[TS_RETX_B] = tp.retxBytes / 1000.0;
           v[TS_RETX_N] = tp.retxFrames;
-          v[TS_LOST_MARKED] = lostMarked / 1000.0;
           v[TS_DROP_DATA] = tp.dropData;
           v[TS_DROP_ACK] = tp.dropAck;
+          v[TS_QDROP_DATA] = tp.qdropData;
+          v[TS_QDROP_ACK] = tp.qdropAck;
           v[TS_TLP] = tcb->m_tlpCount;
           v[TS_RTO] = tcb->m_rtoCount;
@@ -279,9 +313,25 @@ TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commSta
   g_ts.out << "t_app_s,path,subflow_state,cwnd_B,ssthresh_B,inflight_B,rtt_last_ms,srtt_code_ms,"
               "rttvar_code_ms,srtt_ewma_ms,rttvar_ewma_ms,cong_state,tlp_count,rto_count,alarm_running,"
-              "alarm_type,tx_bytes,rx_bytes,retx_bytes,retx_frames,drop_data_pkts,drop_ack_pkts,lost_marked_B\n";
+              "alarm_type,tx_bytes,rx_bytes,retx_bytes,retx_frames,drop_data_pkts,drop_ack_pkts,tx_rate_mbps,rx_rate_mbps,"
+                "qdrop_data_pkts,qdrop_ack_pkts\n";
   for (uint32_t k = 0; k < n; ++k)
     {
       (*paths)[k].neck.Get (1)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, true));
       (*paths)[k].neck.Get (0)->TraceConnectWithoutContext ("PhyRxDrop", MakeBoundCallback (&TsDrop, k, false));
+      // Queue drops: root queue disc (FqCoDel, installed by Ipv4AddressHelper) and the device
+      // queue below it, at router A (data direction) and router B (ACK direction).
+      for (uint32_t side = 0; side < 2; ++side)
+        {
+          Ptr<NetDevice> dev = (*paths)[k].neck.Get (side);
+          bool data = (side == 0);
+          Ptr<TrafficControlLayer> tc = dev->GetNode ()->GetObject<TrafficControlLayer> ();
+          Ptr<QueueDisc> qd = tc ? tc->GetRootQueueDiscOnDevice (dev) : 0;
+          if (qd)
+            {
+              qd->TraceConnectWithoutContext ("Drop", MakeBoundCallback (&TsQueueDiscDrop, k, data));
+            }
+          Ptr<PointToPointNetDevice> p2p = DynamicCast<PointToPointNetDevice> (dev);
+          p2p->GetQueue ()->TraceConnectWithoutContext ("Drop", MakeBoundCallback (&TsDevQueueDrop, k, data));
+        }
     }
   cli->GetObject<Ipv4L3Protocol> ()->TraceConnectWithoutContext ("SendOutgoing", MakeCallback (&TsClientTx));
@@ -323,4 +373,11 @@ TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commSta
             }
         }
+      Ptr<netsimulyzer::SeriesCollection> cmp = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
+      cmp->SetAttribute ("Name", StringValue ("SRTT per path: code value vs EWMA (ms)"));
+      for (uint32_t k = 0; k < n; ++k)
+        {
+          cmp->Add (g_ts.p[k].ns[TS_SRTT_CODE]);
+          cmp->Add (g_ts.p[k].ns[TS_SRTT_EWMA]);
+        }
     }
   if (anim)
```

## 시계열: 재전송 패킷 수 `retx_pkts` (브랜치 feat/w3-retx-pkts)

- 재전송된 STREAM 프레임을 하나라도 실은 QUIC 패킷 수(누적). 재전송 패킷은 보통 STREAM 프레임 2개를 실어 `retx_frames`가 패킷 수의 약 2배라, 드롭 수와 바로 비교하려고 넣었다. 열은 맨 끝, 그래프는 `retx_frames` 다음.
- ho_blackout(wifi5g, MinRTT, seed 1, 15 s) P1: `retx_pkts` 16 = 큐 드롭 12 + 링크 드롭 5 − 데이터 없는 작은 패킷 드롭 1(7.93 s, 60 B). 디버그 출력으로 드롭 시각마다 재전송 1번과 cwnd 절반을 확인했다(큐 드롭 구간은 손실 묶음마다 절반 1번).
- 결과 같음(ho_fade fct 13.6299541, rx 트레이스 같음), 단위 시험 18개 통과.

변경 코드(diff):

```diff
diff --git a/3w-4w/plot_timeseries.py b/3w-4w/plot_timeseries.py
index 89ae01f..6f8d821 100644
--- a/3w-4w/plot_timeseries.py
+++ b/3w-4w/plot_timeseries.py
@@ -38,4 +38,5 @@ VARS = [
     ("retx_bytes", "retx_bytes", 1e-3, "KB", "Retransmitted STREAM bytes (cumulative)", True),
     ("retx_frames", "retx_frames", 1, "frames", "Retransmitted STREAM frames (cumulative)", True),
+    ("retx_pkts", "retx_pkts", 1, "packets", "Retransmitted QUIC packets (cumulative; compare with drops)", True),
     ("drops_data", "drop_data_pkts", 1, "packets", "Link loss/cut drops, data direction (cumulative)", True),
     ("drops_ack", "drop_ack_pkts", 1, "packets", "Link loss/cut drops, ACK direction (cumulative)", True),
diff --git a/scratch/mpquic-sched-lab/timeseries.cc b/scratch/mpquic-sched-lab/timeseries.cc
index cb79e4e..2751a36 100644
--- a/scratch/mpquic-sched-lab/timeseries.cc
+++ b/scratch/mpquic-sched-lab/timeseries.cc
@@ -35,4 +35,5 @@ struct TsPath
   uint64_t retxBytes = 0;  // STREAM bytes sent again (offset below the highest sent)
   uint64_t retxFrames = 0;
+  uint64_t retxPkts = 0;   // QUIC packets carrying at least one retransmitted STREAM frame
   uint64_t dropData = 0;   // link loss/cut drops, data direction (router B rx error model)
   uint64_t dropAck = 0;    // link loss/cut drops, ACK direction (router A rx error model)
@@ -66,5 +67,5 @@ enum TsSeries
 {
   TS_TX, TS_RX, TS_TX_RATE, TS_RX_RATE, TS_CWND, TS_INFLIGHT, TS_RTT, TS_SRTT_CODE, TS_SRTT_EWMA,
-  TS_RETX_B, TS_RETX_N, TS_DROP_DATA, TS_DROP_ACK, TS_QDROP_DATA, TS_QDROP_ACK, TS_TLP, TS_RTO, TS_ALARM,
+  TS_RETX_B, TS_RETX_N, TS_RETX_P, TS_DROP_DATA, TS_DROP_ACK, TS_QDROP_DATA, TS_QDROP_ACK, TS_TLP, TS_RTO, TS_ALARM,
   TS_STATE, TS_N
 };
@@ -87,4 +88,5 @@ static const TsVarDef g_tsVar[TS_N] = {
   {"Retransmitted STREAM bytes per path (KB, cumulative)", "retx KB", true},
   {"Retransmitted STREAM frames per path (cumulative)", "retx frames", true},
+  {"Retransmitted QUIC packets per path (cumulative; compare with drops)", "retx packets", true},
   {"Link loss/cut drops, data direction, per path (packets, cumulative)", "drops data", true},
   {"Link loss/cut drops, ACK direction, per path (packets, cumulative)", "drops ACK", true},
@@ -162,4 +164,5 @@ TsClientTx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iface)
     }
   TsPath &tp = g_ts.p[iface - 1];
+  bool retxInPkt = false;
   while (c->GetSize () > 0)
     {
@@ -178,4 +181,5 @@ TsClientTx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iface)
               tp.retxBytes += std::min (hi, start + len) - start;
               tp.retxFrames++;
+              retxInPkt = true;
             }
           hi = std::max (hi, start + len);
@@ -187,4 +191,8 @@ TsClientTx (const Ipv4Header &ip, Ptr<const Packet> p, uint32_t iface)
       c->RemoveAtStart (len);
     }
+  if (retxInPkt)
+    {
+      tp.retxPkts++;
+    }
 }
 
@@ -250,5 +258,5 @@ TsSample ()
                    << tx[k] << "," << rx[k] << "," << tp.retxBytes << "," << tp.retxFrames << ","
                    << tp.dropData << "," << tp.dropAck << "," << txRate << "," << rxRate << "," << tp.qdropData << ","
-                   << tp.qdropAck << "\n";
+                   << tp.qdropAck << "," << tp.retxPkts << "\n";
           double v[TS_N];
           v[TS_TX] = tx[k] / 1e6;
@@ -263,4 +271,5 @@ TsSample ()
           v[TS_RETX_B] = tp.retxBytes / 1000.0;
           v[TS_RETX_N] = tp.retxFrames;
+          v[TS_RETX_P] = tp.retxPkts;
           v[TS_DROP_DATA] = tp.dropData;
           v[TS_DROP_ACK] = tp.dropAck;
@@ -314,5 +323,5 @@ TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commSta
               "rttvar_code_ms,srtt_ewma_ms,rttvar_ewma_ms,cong_state,tlp_count,rto_count,alarm_running,"
               "alarm_type,tx_bytes,rx_bytes,retx_bytes,retx_frames,drop_data_pkts,drop_ack_pkts,tx_rate_mbps,rx_rate_mbps,"
-                "qdrop_data_pkts,qdrop_ack_pkts\n";
+                "qdrop_data_pkts,qdrop_ack_pkts,retx_pkts\n";
   for (uint32_t k = 0; k < n; ++k)
     {
```

## NetSimulyzer 송신 원 제거(→ `netsim-tx.csv`), ns-3 로그 기본 저장 `ns-log.txt` (브랜치 feat/w3-nslog-nobubble)

### 송신 원 제거

- 라우터에서 커지는 반원(NetSimulyzer `Transmit`)을 더 이상 그리지 않는다. 같은 표본(라우터 장치마다 `--netsimInterval`에 하나, 단절 중에는 전부)을 `--outPrefix/netsim-tx.csv`(`t_sim_ns,node,path,data,cut`)에 쓴다.
- `netsim_packets.py`는 JSON 옆의 `netsim-tx.csv`를 읽어 패킷 비행을 만든다(`--tx`로 지정 가능, 파일이 없으면 예전 JSON의 송신 원 이벤트를 쓴다). 경로 색은 NetSimulyzer BLUE·RED 등 같은 값. 결과 같음: ho_fade 토큰 506개, ho_blackout 325개(단절 중 6개)로 이전과 같다.

### ns-3 로그 저장

- 새 파일 `nslog.h/.cc`. 인자 `--nsLog=off|warn|quic-info|info`(기본 `warn`). ns-3 로그 출력(`std::clog`)을 `--outPrefix/ns-log.txt`로 돌리고, `LogComponentEnableAll`로 모든 구성 요소를 켠다(접두어: 시각, 노드, 함수, 수준). `quic-info`는 `src/quic/model`의 구성 요소 23개만 info까지.
- 인자 검사 직후(설정 단계 포함)부터 기록한다. 그래서 `outPrefix` 폴더 생성도 그 앞으로 옮겼고, `.`(기본)일 때는 만들지 않는다(`SystemPath::MakeDirectories (".")`가 오류 로그를 남겨서).
- 측정(앱 시각 1 s, wifi5g ho_blackout MinRTT): 모든 구성 요소 info 98 MB·19 s(로그 없이 4 s), QUIC info 60 MB·11 s, warn 0.5 MB·4 s. `level_all`은 Segmentation fault(`ns3::ParameterLogger::operator<< <Ipv4RoutingTableEntry*>`, ns-3 라우팅 로그)라 선택지에 넣지 않았다.
- 결과 같음: 분리 전 실행 파일(`--tsLog=0`)과 `--nsLog=off/warn/quic-info` 세 경우 모두 summary(sim_wall_s 제외)·events·rx 트레이스 같음. ho_fade 기본 인자 fct 13.6299541. 단위 시험 19개 통과(`netsim-tx.csv` 읽기 시험 추가).

변경 코드(diff):

```diff
diff --git a/3w-4w/netsim_packets.py b/3w-4w/netsim_packets.py
index 776f9c6..6465dcb 100644
--- a/3w-4w/netsim_packets.py
+++ b/3w-4w/netsim_packets.py
@@ -2,8 +2,10 @@
 """Add flying packet tokens to a mpquic-sched-lab NetSimulyzer JSON (post-processing).
 
-NetSimulyzer has no packet animation. mpquic-sched-lab --netsim already writes sampled
-"node-transmit" events (one per router device per --netsimInterval):
+NetSimulyzer has no packet animation. mpquic-sched-lab --netsim writes sampled router
+transmissions to netsim-tx.csv (one per router device per --netsimInterval, every one while
+the path is cut):
   router A of path k (node 2+2k): data leaving on the bottleneck (path color)
   router B of path k (node 3+2k): ACK direction leaving on the bottleneck (gray)
+(Older JSON files drew them as "node-transmit" bubbles; those are used if no --tx is given.)
 This script turns each of them into a small sphere that flies
   data: router A -> router B -> server        ACK: router B -> router A -> client
@@ -17,9 +19,11 @@ ones. Tokens are black while the path is cut (the packet is lost).
 Usage:
   python3 netsim_packets.py ho_fade.json --events events.csv --summary summary.csv \
-      -o ho_fade_pkts.json [--scale 20] [--access 0.05] [--step 0.02]
+      [--tx netsim-tx.csv] -o ho_fade_pkts.json [--scale 20] [--access 0.05] [--step 0.02]
+  (--tx defaults to netsim-tx.csv next to the JSON if that file exists)
 """
 import argparse
 import csv
 import json
+import os
 
 BLACK = {"red": 0, "green": 0, "blue": 0}
@@ -29,4 +33,19 @@ POOL = 64
 TOKEN_Z = 3.0
 PKT_BYTES = 1500
+# NetSimulyzer BLUE, RED, GREEN, ORANGE, PURPLE (color-palette.h): path colors of --netsim
+PATH_COLORS = [{"red": 37, "green": 137, "blue": 189}, {"red": 245, "green": 61, "blue": 0},
+               {"red": 9, "green": 232, "blue": 94}, {"red": 255, "green": 167, "blue": 51},
+               {"red": 120, "green": 41, "blue": 163}]
+
+
+def load_tx(path):
+    """netsim-tx.csv -> transmit events in the shape of NetSimulyzer node-transmit events."""
+    out = []
+    with open(path, newline="") as f:
+        for r in csv.DictReader(f):
+            k = int(r["path"])
+            out.append({"type": "node-transmit", "id": int(r["node"]), "nanoseconds": int(r["t_sim_ns"]),
+                        "color": PATH_COLORS[k % len(PATH_COLORS)]})
+    return out
 
 
@@ -74,5 +93,5 @@ def flight(points, t0, durations, step):
 
 
-def add_tokens(doc, states, t_comm, scale=20.0, access=0.05, step=0.02):
+def add_tokens(doc, states, t_comm, scale=20.0, access=0.05, step=0.02, tx=None):
     nodes = {n["id"]: n for n in doc["nodes"]}
     pos = {i: (n["position"]["x"], n["position"]["y"]) for i, n in nodes.items()}
@@ -92,5 +111,5 @@ def add_tokens(doc, states, t_comm, scale=20.0, access=0.05, step=0.02):
     nxt = 0
     launched = 0
-    for e in doc["events"]:
+    for e in (tx if tx is not None else doc["events"]):
         if e.get("type") != "node-transmit":
             continue
@@ -142,4 +161,5 @@ def main():
     ap.add_argument("--events", required=True, help="events.csv of the same run")
     ap.add_argument("--summary", required=True, help="summary.csv of the same run (comm_start_s)")
+    ap.add_argument("--tx", help="netsim-tx.csv of the same run (default: next to the JSON)")
     ap.add_argument("-o", "--out", required=True)
     ap.add_argument("--scale", type=float, default=20.0)
@@ -149,5 +169,7 @@ def main():
     with open(a.json) as f:
         doc = json.load(f)
-    n = add_tokens(doc, load_link_states(a.events), comm_start(a.summary), a.scale, a.access, a.step)
+    tx_path = a.tx or os.path.join(os.path.dirname(os.path.abspath(a.json)), "netsim-tx.csv")
+    tx = load_tx(tx_path) if os.path.exists(tx_path) else None
+    n = add_tokens(doc, load_link_states(a.events), comm_start(a.summary), a.scale, a.access, a.step, tx)
     with open(a.out, "w") as f:
         json.dump(doc, f)
diff --git a/3w-4w/tests/test_netsim_packets.py b/3w-4w/tests/test_netsim_packets.py
index de39c97..a8dbde8 100644
--- a/3w-4w/tests/test_netsim_packets.py
+++ b/3w-4w/tests/test_netsim_packets.py
@@ -40,4 +40,14 @@ class NetsimPacketsTest(unittest.TestCase):
 
 
+    def test_load_tx_csv(self):
+        import tempfile
+        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
+            f.write("t_sim_ns,node,path,data,cut\n1500000000,2,0,1,0\n1600000000,5,1,0,0\n")
+        tx = nsp.load_tx(f.name)
+        os.remove(f.name)
+        self.assertEqual([(e["id"], e["nanoseconds"]) for e in tx], [(2, 1500000000), (5, 1600000000)])
+        self.assertEqual(tx[0]["color"], nsp.PATH_COLORS[0])
+
+
 if __name__ == "__main__":
     unittest.main()
diff --git a/scratch/mpquic-sched-lab/mpquic-sched-lab.cc b/scratch/mpquic-sched-lab/mpquic-sched-lab.cc
index 6812117..78ce01a 100644
--- a/scratch/mpquic-sched-lab/mpquic-sched-lab.cc
+++ b/scratch/mpquic-sched-lab/mpquic-sched-lab.cc
@@ -32,5 +32,6 @@
  *   scenarios.*          handover scenarios (link events)
  *   timeseries.*         timeseries.csv (+ NetSimulyzer graphs / NetAnim counters)
- *   visual.*             NetSimulyzer and NetAnim (layout, links, bubbles, ACK view)
+ *   visual.*             NetSimulyzer and NetAnim (layout, links, ACK view, netsim-tx.csv)
+ *   nslog.*              ns-3 log to ns-log.txt (--nsLog)
  *
  * Link state (ApplyLinkState): rate on the router A side device only (data
@@ -46,4 +47,5 @@
 #include "timeseries.h"
 #include "visual.h"
+#include "nslog.h"
 
 NS_LOG_COMPONENT_DEFINE ("MpquicSchedLab");
@@ -114,4 +116,5 @@ main (int argc, char *argv[])
   bool tsLog = true;              // time-series tracking -> timeseries.csv
   double tsInterval = 0.1;        // sampling interval (s)
+  std::string nsLog = "warn";     // ns-3 log level saved to ns-log.txt
   bool animMeta = false;          // NetAnim packet metadata (headers as text)
 
@@ -142,4 +145,5 @@ main (int argc, char *argv[])
   cmd.AddValue ("tsLog", "write timeseries.csv (per-path cwnd, in-flight, RTT, retx, drops, TLP/RTO, ...)", tsLog);
   cmd.AddValue ("tsInterval", "timeseries.csv sampling interval (s)", tsInterval);
+  cmd.AddValue ("nsLog", "ns-3 log to <outPrefix>/ns-log.txt: off | warn | quic-info | info", nsLog);
   cmd.AddValue ("animMeta", "NetAnim: include packet headers (QUIC PathID, frame types); large file", animMeta);
   cmd.AddValue ("netsim", "NetSimulyzer JSON file; empty = off", netsimFile);
@@ -200,4 +204,11 @@ main (int argc, char *argv[])
   g_dataSize = static_cast<uint64_t> (dataSize);
 
+  // ns-3 log from here on (setup included) to <outPrefix>/ns-log.txt.
+  if (outPrefix != ".")
+    {
+      SystemPath::MakeDirectories (outPrefix);   // "." exists; MakeDirectories would log an error for it
+    }
+  NsLogStart (outPrefix, nsLog);
+
   Time::SetResolution (Time::NS);
   RngSeedManager::SetSeed (seed);
@@ -251,5 +262,4 @@ main (int argc, char *argv[])
   CheckInterfaceOrder (srv, paths, false);
 
-  SystemPath::MakeDirectories (outPrefix);
   g_events.open ((outPrefix + "/events.csv").c_str ());
   g_events << std::setprecision (9);
@@ -310,5 +320,5 @@ main (int argc, char *argv[])
   if (nsOrch)
     {
-      NetsimSetup (nsOrch, cli, srv, paths, sinkApps.Get (0), netsimInterval, stopTime);
+      NetsimSetup (nsOrch, cli, srv, paths, sinkApps.Get (0), netsimInterval, stopTime, outPrefix);
     }
 
@@ -360,4 +370,5 @@ main (int argc, char *argv[])
   TimeseriesClose ();
   VisualCleanup ();
+  NsLogStop ();
   delete anim;
   g_events.close ();
diff --git a/scratch/mpquic-sched-lab/visual.cc b/scratch/mpquic-sched-lab/visual.cc
index 004b1c6..9b72d41 100644
--- a/scratch/mpquic-sched-lab/visual.cc
+++ b/scratch/mpquic-sched-lab/visual.cc
@@ -6,8 +6,9 @@
 static Ptr<netsimulyzer::LogStream> g_nsLog;
 // NetSimulyzer 3D view (only with --netsim): one logical link per bottleneck (gray while
-// cut) and throttled transmission bubbles at the routers.
+// cut); sampled router transmissions go to netsim-tx.csv (input of 3w-4w/netsim_packets.py).
 static std::vector<Ptr<netsimulyzer::LogicalLink> > g_nsLinks;
 static std::vector<netsimulyzer::Color3> g_nsPathColor;
-static std::vector<bool> g_pathCut;      // current cut state per path (NetSimulyzer bubbles)
+static std::vector<bool> g_pathCut;      // current cut state per path (netsim-tx.csv)
+static std::ofstream g_nsTx;             // netsim-tx.csv
 
 // NetSimulyzer throughput hooks (only with --netsim).
@@ -24,12 +25,12 @@ NsAppRx (Ptr<netsimulyzer::ThroughputSink> sink, Ptr<const Packet> p, const Addr
 }
 
-// Transmission bubbles (only with --netsim): at most one per interval per router device,
-// data direction at router A (path color), ACK direction at router B (gray, smaller).
-struct NsTxBubble
+// Sampled router transmissions (only with --netsim): at most one per interval per router
+// device (data direction at router A, ACK direction at router B), written to netsim-tx.csv.
+// Nothing is drawn in the 3D view; 3w-4w/netsim_packets.py turns the rows into flying packets.
+struct NsTxSample
 {
   uint32_t path;
-  Ptr<netsimulyzer::NodeConfiguration> node;
-  netsimulyzer::Color3 color;
-  double size;
+  uint32_t node;
+  bool data;
   double interval;
   double last = -1;
@@ -37,9 +38,9 @@ struct NsTxBubble
 
 void
-NsTx (std::shared_ptr<NsTxBubble> b, Ptr<const Packet>)
+NsTx (std::shared_ptr<NsTxSample> b, Ptr<const Packet>)
 {
   double now = Simulator::Now ().GetSeconds ();
-  // While the path is cut every transmission is drawn (black): these few packets
-  // (TLP probes) are lost and would otherwise be hidden by the sampling.
+  // While the path is cut every transmission is written: these few packets (TLP probes)
+  // are lost and would otherwise be hidden by the sampling.
   bool cut = b->path < g_pathCut.size () && g_pathCut[b->path];
   if (!cut && b->last >= 0 && now - b->last < b->interval)
@@ -48,5 +49,6 @@ NsTx (std::shared_ptr<NsTxBubble> b, Ptr<const Packet>)
     }
   b->last = now;
-  b->node->Transmit (Seconds (b->interval), b->size, cut ? netsimulyzer::BLACK : b->color);
+  g_nsTx << Simulator::Now ().GetNanoSeconds () << "," << b->node << "," << b->path << ","
+         << (b->data ? 1 : 0) << "," << (cut ? 1 : 0) << "\n";
 }
 
@@ -263,5 +265,5 @@ void
 NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> srv,
              const std::vector<PathLinks> &paths, Ptr<Application> sinkApp, double netsimInterval,
-             double stopTime)
+             double stopTime, const std::string &outPrefix)
 {
   netsimulyzer::NodeConfigurationHelper nodeHelper (nsOrch);
@@ -309,5 +311,5 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
 
   // 3D view: a colored logical link per bottleneck (the module already draws the
-  // point-to-point links in gray) and transmission bubbles.
+  // point-to-point links in gray); sampled transmissions to netsim-tx.csv.
   netsimulyzer::LogicalLinkHelper linkHelper (nsOrch);
   const netsimulyzer::Color3 pathColors[] = {netsimulyzer::BLUE, netsimulyzer::RED, netsimulyzer::GREEN,
@@ -316,4 +318,6 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
   g_nsLinks.clear ();
   g_pathCut.assign (paths.size (), false);
+  g_nsTx.open ((outPrefix + "/netsim-tx.csv").c_str ());
+  g_nsTx << "t_sim_ns,node,path,data,cut\n";
   for (uint32_t k = 0; k < paths.size (); ++k)
     {
@@ -322,16 +326,14 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
       g_nsPathColor.push_back (pathColors[k % 5]);
       g_nsLinks.push_back (linkHelper.Link (ra, rb, pathColors[k % 5]));
-      auto dataTx = std::make_shared<NsTxBubble> ();
+      auto dataTx = std::make_shared<NsTxSample> ();
       dataTx->path = k;
-      dataTx->node = ra->GetObject<netsimulyzer::NodeConfiguration> ();
-      dataTx->color = pathColors[k % 5];
-      dataTx->size = 8.0;
+      dataTx->node = ra->GetId ();
+      dataTx->data = true;
       dataTx->interval = netsimInterval;
       paths[k].neck.Get (0)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, dataTx));
-      auto ackTx = std::make_shared<NsTxBubble> ();
+      auto ackTx = std::make_shared<NsTxSample> ();
       ackTx->path = k;
-      ackTx->node = rb->GetObject<netsimulyzer::NodeConfiguration> ();
-      ackTx->color = netsimulyzer::GRAY_50;
-      ackTx->size = 4.0;
+      ackTx->node = rb->GetId ();
+      ackTx->data = false;
       ackTx->interval = netsimInterval;
       paths[k].neck.Get (1)->TraceConnectWithoutContext ("MacTx", MakeBoundCallback (&NsTx, ackTx));
@@ -413,3 +415,7 @@ VisualCleanup ()
   g_nsLog = 0;
   g_nsLinks.clear ();
+  if (g_nsTx.is_open ())
+    {
+      g_nsTx.close ();
+    }
 }
diff --git a/scratch/mpquic-sched-lab/visual.h b/scratch/mpquic-sched-lab/visual.h
index 2d62c4b..d38fa55 100644
--- a/scratch/mpquic-sched-lab/visual.h
+++ b/scratch/mpquic-sched-lab/visual.h
@@ -17,11 +17,12 @@ void SetLayout (Ptr<Node> cli, Ptr<Node> srv, const std::vector<PathLinks> &path
 // NetSimulyzer orchestrator and event log; null if file is empty.
 Ptr<netsimulyzer::Orchestrator> NetsimCreate (const std::string &file);
-// Node models, throughput graph, colored bottleneck links, transmission bubbles, ACK view.
+// Node models, throughput graph, colored bottleneck links, ACK view; sampled router
+// transmissions to <outPrefix>/netsim-tx.csv (for 3w-4w/netsim_packets.py).
 void NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> srv,
                   const std::vector<PathLinks> &paths, Ptr<Application> sinkApp, double netsimInterval,
-                  double stopTime);
+                  double stopTime, const std::string &outPrefix);
 Ptr<netsimulyzer::XYSeries> NsMakeSeries (Ptr<netsimulyzer::Orchestrator> orch, const std::string &name,
                                           const netsimulyzer::Color3Value &color);
-// Called by ApplyLinkState: link color, cut state for the bubbles, event log line.
+// Called by ApplyLinkState: link color, cut state for netsim-tx.csv, event log line.
 void VisualLinkState (uint32_t k, bool cut, const std::string &logLine);
 
```

새 파일 `scratch/mpquic-sched-lab/nslog.cc`:

```cpp
/* -*- Mode:C++; c-file-style:"gnu"; indent-tabs-mode:nil; -*- */
#include "nslog.h"

static std::ofstream g_nsLogFile;
static std::streambuf *g_clogBuf = 0;

void
NsLogStart (const std::string &outPrefix, const std::string &level)
{
  if (level == "off")
    {
      return;
    }
  if (level != "warn" && level != "quic-info" && level != "info")
    {
      NS_FATAL_ERROR ("Unknown --nsLog '" << level << "' (expected off | warn | quic-info | info)");
    }
  // ns-3 writes NS_LOG output to std::clog; send it to the file.
  g_nsLogFile.open ((outPrefix + "/ns-log.txt").c_str ());
  g_clogBuf = std::clog.rdbuf (g_nsLogFile.rdbuf ());
  const LogLevel prefix = static_cast<LogLevel> (LOG_PREFIX_TIME | LOG_PREFIX_NODE | LOG_PREFIX_FUNC
                                                 | LOG_PREFIX_LEVEL);
  const LogLevel base = static_cast<LogLevel> ((level == "info" ? LOG_LEVEL_INFO : LOG_LEVEL_WARN) | prefix);
  LogComponentEnableAll (base);
  if (level == "quic-info")
    {
      static const char *quic[] = {
        "MpQuicCongestionControl", "MpQuicPathManager", "MpQuicScheduler", "MpQuicSubFlow", "QuicBbr",
        "QuicCongestionControl", "QuicHeader", "QuicL4Protocol", "QuicL5Protocol", "QuicSocket",
        "QuicSocketBase", "QuicSocketFactory", "QuicSocketRxBuffer", "QuicSocketTxBuffer",
        "QuicSocketTxEdfScheduler", "QuicSocketTxPFifoScheduler", "QuicSocketTxScheduler", "QuicStream",
        "QuicStreamBase", "QuicStreamRxBuffer", "QuicStreamTxBuffer", "QuicSubheader",
        "QuicTransportParameters"};
      for (const char *c : quic)
        {
          LogComponentEnable (c, static_cast<LogLevel> (LOG_LEVEL_INFO | prefix));
        }
    }
}

void
NsLogStop ()
{
  if (g_clogBuf)
    {
      std::clog.flush ();
      std::clog.rdbuf (g_clogBuf);
      g_clogBuf = 0;
      g_nsLogFile.close ();
    }
}
```

## 패킷 비행: ACK 색을 경로별 연한 색으로 (브랜치 feat/w3-ack-color)

- `netsim_packets.py`에서 ACK 토큰이 모두 회색이라 어느 경로의 ACK인지 구분이 안 됐다. 같은 경로 색을 흰색 쪽으로 50% 섞은 색으로 바꿨다: P0 파랑(37,137,189) → 연한 파랑(146,196,222), P1 빨강(245,61,0) → 연한 빨강(250,158,128). 단절 중 검정은 그대로.
- 후처리만 바뀌어 시뮬레이션 결과와는 무관하다. 토큰 수 같음(ho_fade 506, ho_blackout 325). 단위 시험 20개 통과.

변경 코드(diff):

```diff
diff --git a/3w-4w/netsim_packets.py b/3w-4w/netsim_packets.py
index 6465dcb..ad352d4 100644
--- a/3w-4w/netsim_packets.py
+++ b/3w-4w/netsim_packets.py
@@ -6,5 +6,5 @@ transmissions to netsim-tx.csv (one per router device per --netsimInterval, ever
 the path is cut):
   router A of path k (node 2+2k): data leaving on the bottleneck (path color)
-  router B of path k (node 3+2k): ACK direction leaving on the bottleneck (gray)
+  router B of path k (node 3+2k): ACK direction leaving on the bottleneck (light path color)
 (Older JSON files drew them as "node-transmit" bubbles; those are used if no --tx is given.)
 This script turns each of them into a small sphere that flies
@@ -39,4 +39,9 @@ PATH_COLORS = [{"red": 37, "green": 137, "blue": 189}, {"red": 245, "green": 61,
 
 
+def light(c, f=0.5):
+    """Path color blended toward white (ACK tokens): red -> light red, blue -> light blue."""
+    return {ch: int(round(c[ch] + (255 - c[ch]) * f)) for ch in ("red", "green", "blue")}
+
+
 def load_tx(path):
     """netsim-tx.csv -> transmit events in the shape of NetSimulyzer node-transmit events."""
@@ -135,5 +140,6 @@ def add_tokens(doc, states, t_comm, scale=20.0, access=0.05, step=0.02, tx=None)
         busy_until[nxt] = samples[-1][0]
         nxt = (nxt + 1) % POOL
-        color = BLACK if st[3] else (e.get("color", GRAY) if data else GRAY)
+        path_color = PATH_COLORS[k % len(PATH_COLORS)]
+        color = BLACK if st[3] else (e.get("color", path_color) if data else light(path_color))
         ns = int(round(t * 1e9))
         new_events.append({"color": color, "color-type": "base", "id": tok, "nanoseconds": ns,
diff --git a/3w-4w/tests/test_netsim_packets.py b/3w-4w/tests/test_netsim_packets.py
index a8dbde8..d866bc4 100644
--- a/3w-4w/tests/test_netsim_packets.py
+++ b/3w-4w/tests/test_netsim_packets.py
@@ -49,4 +49,8 @@ class NetsimPacketsTest(unittest.TestCase):
         self.assertEqual(tx[0]["color"], nsp.PATH_COLORS[0])
 
+    def test_ack_light_path_color(self):
+        self.assertEqual(nsp.light(nsp.PATH_COLORS[0]), {"red": 146, "green": 196, "blue": 222})
+        self.assertEqual(nsp.light(nsp.PATH_COLORS[1]), {"red": 250, "green": 158, "blue": 128})
+
 
 if __name__ == "__main__":
```

## sweep 시각화 `--viz`, 5-seed 집계 그림 `plot_sweep.py`, 그래프 이름 국문 (브랜치 feat/w3-plot-sweep)

- `run_sweep.py --viz`: 실행마다 `netsim.json`, `netsim_pkts.json`, `netsim-tx.csv`, `anim.xml`을 `raw/<실행>/`에 보관한다. 결과 폴더 끝에 `+viz`가 붙고, `--viz` 없이 돌린 폴더에 이어 쓰면 오류로 멈춘다.
- `plot_sweep.py`(새 파일): `runs.csv`와 `timeseries.csv`를 seed 전체로 집계해 `plots/`에 그림 38장(w3-check 기준)과 `summary.csv`·`summary.md`를 만든다.
- `timeseries.cc`의 그래프 20개와 SRTT 비교 그래프, `visual.cc`의 가로축 이름을 국문으로 바꿨다. NetAnim 카운터도 같은 이름을 쓴다. CSV 열 이름과 PNG는 영문 그대로다. 처리량·MP_ACK 그래프와 이벤트 로그는 바꾸지 않았다.
- 확인: 단위 시험 23개 통과. `w3-check` seed 1 56회를 `--viz`로 다시 돌려 54회가 5-seed 결과와 같았다. 다른 2회는 시각화 없이 반복해도 달라지는 조건이다(`docs/handover-code-check-bug.md` 12번).

변경 코드(diff):

```diff
diff --git a/3w-4w/run_sweep.py b/3w-4w/run_sweep.py
index c5a75b2..04d020f 100644
--- a/3w-4w/run_sweep.py
+++ b/3w-4w/run_sweep.py
@@ -12,2 +12,3 @@ Examples
   python3 run_sweep.py --scenarios ho_fade --schedulers MinRTT --seeds 1 --set profile=wifi5g
+  python3 run_sweep.py --group w3-check --seeds 1 --viz              # + NetSimulyzer/NetAnim files per run
   python3 run_sweep.py --list                                        # show scenarios/schedulers
@@ -80,2 +81,4 @@ COLUMNS = COMMON_COLUMNS + [SUMMARY_RENAME.get(c, c) for c in SUMMARY_COLUMNS
 KEEP_ALWAYS = ["summary.csv", "events.csv", "timeseries.csv", "scheduler*-rx.txt", "scheduler*-paths.txt"]
+# --viz: visualization files, also kept. They do not change the simulation result.
+VIZ_FILES = ["netsim.json", "netsim_pkts.json", "netsim-tx.csv", "anim.xml"]
 
@@ -159,2 +162,10 @@ def build_args(scen, sid, seed):
 
+def viz_args(params):
+    """--viz arguments: NetSimulyzer JSON of the whole run and NetAnim XML from 0.5 s before the first
+    event to 1.5 s after hoStart + hoDur (blackout recovery and the ho_mbb_emul cut are inside)."""
+    start, dur = float(params.get("hoStart", 2.0)), float(params.get("hoDur", 2.0))
+    return ["--netsim=netsim.json", "--anim=anim.xml", f"--animStart={max(0.0, start - 0.5):g}",
+            f"--animStop={start + dur + 1.5:g}"]
+
+
 def make_jobs(names, scen_all, scheds, seeds, overrides=None, done=(), supported=None, enum_names=None):
@@ -244,3 +255,3 @@ def program_path(prog):
 
-def run_one(job, keep_raw, raw_root, timeout):
+def run_one(job, keep_raw, raw_root, timeout, viz=False):
     scen_name, scen, sched, sid, seed = job["scenario"], job["scen"], job["scheduler"], job["sid"], job["seed"]
@@ -248,3 +259,3 @@ def run_one(job, keep_raw, raw_root, timeout):
     exe = program_path(prog)
-    args = [str(exe)] + build_args(scen, sid, seed)
+    args = [str(exe)] + build_args(scen, sid, seed) + (viz_args(scen["params"]) if viz else [])
     row = {"scenario": scen_name, "scheduler": sched, "scheduler_id": sid, "seed": seed,
@@ -286,2 +297,8 @@ def run_one(job, keep_raw, raw_root, timeout):
                      f"last rx {summary.get('last_rx_s', '?')} s")
+    if viz and (tmp / "netsim.json").exists() and status in ("ok", "incomplete"):
+        r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "netsim_packets.py"),
+                            "netsim.json", "--events", "events.csv", "--summary", "summary.csv",
+                            "-o", "netsim_pkts.json"], cwd=tmp, capture_output=True, text=True)
+        if r.returncode != 0:
+            notes.append("netsim_packets.py failed: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
     stderr_text = (tmp / "stderr.txt").read_text(errors="replace")
@@ -298,3 +315,3 @@ def run_one(job, keep_raw, raw_root, timeout):
         dst.mkdir(parents=True, exist_ok=True)
-        for pat in KEEP_ALWAYS:
+        for pat in KEEP_ALWAYS + (VIZ_FILES if viz else []):
             for f in sorted(tmp.glob(pat)):
@@ -381,2 +398,5 @@ def main():
                          "scheduler*-paths.txt are always kept; failed/timeout runs are kept whole)")
+    ap.add_argument("--viz", action="store_true",
+                    help="also write and keep NetSimulyzer (netsim.json, netsim_pkts.json) and NetAnim (anim.xml) "
+                         "files for every run; the default result folder gets the suffix +viz")
     ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
@@ -430,3 +450,3 @@ def main():
 
-    tag = a.tag or default_tag(a.group, names, overrides)
+    tag = a.tag or default_tag(a.group, names, overrides) + ("+viz" if a.viz else "")
     out = Path(a.out) if a.out else WS / "results" / f"{dt.datetime.now().strftime('%Y%m%d')}_{tag}"
@@ -436,3 +456,7 @@ def main():
     if meta_path.exists():
-        check_resume_overrides(json.loads(meta_path.read_text()), overrides)
+        old_meta = json.loads(meta_path.read_text())
+        check_resume_overrides(old_meta, overrides)
+        if a.viz and any(not inv.get("viz") for inv in old_meta.get("invocations", [])):
+            raise SystemExit(f"{out} was run without --viz; its finished runs would be skipped without "
+                             f"visualization files. Use another --tag/--out")
 
@@ -457,3 +481,4 @@ def main():
         for j in jobs:
-            print("  ", j["scen"].get("program", DEFAULT_PROGRAM), " ".join(build_args(j["scen"], j["sid"], j["seed"])))
+            print("  ", j["scen"].get("program", DEFAULT_PROGRAM), " ".join(build_args(j["scen"], j["sid"], j["seed"])
+                                                                               + (viz_args(j["scen"]["params"]) if a.viz else [])))
         return 0
@@ -468,3 +493,3 @@ def main():
         "scheduler_enum": enum_names,
-        "scenarios": {n: scen_all[n] for n in names}, "overrides": overrides,
+        "scenarios": {n: scen_all[n] for n in names}, "overrides": overrides, "viz": a.viz,
         "seeds": seeds, "schedulers": scheds,
@@ -485,3 +510,3 @@ def main():
     with cf.ProcessPoolExecutor(max_workers=max(1, a.jobs)) as ex:
-        futs = {ex.submit(run_one, j, a.keep_raw, raw_root, a.timeout): j for j in jobs}
+        futs = {ex.submit(run_one, j, a.keep_raw, raw_root, a.timeout, a.viz): j for j in jobs}
         for i, fu in enumerate(cf.as_completed(futs), 1):
diff --git a/scratch/mpquic-sched-lab/timeseries.cc b/scratch/mpquic-sched-lab/timeseries.cc
index 2751a36..8ca478e 100644
--- a/scratch/mpquic-sched-lab/timeseries.cc
+++ b/scratch/mpquic-sched-lab/timeseries.cc
@@ -78,22 +78,22 @@ struct TsVarDef
 static const TsVarDef g_tsVar[TS_N] = {
-  {"Sent bytes per path, data direction (MB, cumulative)", "tx MB", false},
-  {"Received bytes per path, data direction (MB, cumulative)", "rx MB", false},
-  {"Sent per interval per path, data direction (Mb/s)", "tx Mb/s", false},
-  {"Received per interval per path, data direction (Mb/s)", "rx Mb/s", false},
-  {"Congestion window per path (KB)", "cwnd KB", false},
-  {"Bytes in flight per path (KB)", "in-flight KB", false},
-  {"RTT sample per path (ms)", "RTT sample ms", false},
-  {"SRTT used by the code per path (ms, integer-division bug)", "SRTT code ms", false},
-  {"SRTT recomputed as EWMA of RTT samples per path (ms)", "SRTT EWMA ms", false},
-  {"Retransmitted STREAM bytes per path (KB, cumulative)", "retx KB", true},
-  {"Retransmitted STREAM frames per path (cumulative)", "retx frames", true},
-  {"Retransmitted QUIC packets per path (cumulative; compare with drops)", "retx packets", true},
-  {"Link loss/cut drops, data direction, per path (packets, cumulative)", "drops data", true},
-  {"Link loss/cut drops, ACK direction, per path (packets, cumulative)", "drops ACK", true},
-  {"Queue drops at router A, data direction, per path (packets, cumulative)", "queue drops data", true},
-  {"Queue drops at router B, ACK direction, per path (packets, cumulative)", "queue drops ACK", true},
-  {"TLP count per path", "TLP count", true},
-  {"RTO count per path", "RTO count", true},
-  {"Loss-detection alarm running per path (1 = running)", "alarm running", true},
-  {"Subflow state per path (0 Validating, 1 Active, 2 Closing, 3 Closed)", "subflow state", true}};
+  {"경로별 송신 바이트 (데이터 방향, 누적, MB)", "송신 누적 MB", false},
+  {"경로별 수신 바이트 (데이터 방향, 누적, MB)", "수신 누적 MB", false},
+  {"경로별 구간 송신 속도 (데이터 방향, Mb/s)", "송신 속도 Mb/s", false},
+  {"경로별 구간 수신 속도 (데이터 방향, Mb/s)", "수신 속도 Mb/s", false},
+  {"경로별 혼잡 윈도 cwnd (KB)", "혼잡 윈도 KB", false},
+  {"경로별 전송 중 바이트 in-flight (KB)", "전송 중 KB", false},
+  {"경로별 RTT 표본 (ms)", "RTT 표본 ms", false},
+  {"경로별 SRTT 코드 값 (ms, 정수 나눗셈 버그 포함)", "SRTT 코드 값 ms", false},
+  {"경로별 SRTT 재계산 값 (RTT 표본의 EWMA, ms)", "SRTT EWMA ms", false},
+  {"경로별 재전송 STREAM 바이트 (누적, KB)", "재전송 KB", true},
+  {"경로별 재전송 STREAM 프레임 수 (누적)", "재전송 프레임", true},
+  {"경로별 재전송 QUIC 패킷 수 (누적, 드롭 수와 비교용)", "재전송 패킷", true},
+  {"경로별 링크 손실·단절 드롭, 데이터 방향 (패킷, 누적)", "링크 드롭 데이터", true},
+  {"경로별 링크 손실·단절 드롭, ACK 방향 (패킷, 누적)", "링크 드롭 ACK", true},
+  {"경로별 라우터 A 큐 드롭, 데이터 방향 (패킷, 누적)", "큐 드롭 데이터", true},
+  {"경로별 라우터 B 큐 드롭, ACK 방향 (패킷, 누적)", "큐 드롭 ACK", true},
+  {"경로별 TLP 횟수", "TLP 횟수", true},
+  {"경로별 RTO 횟수", "RTO 횟수", true},
+  {"경로별 손실 감지 타이머 동작 여부 (1 = 동작 중)", "손실 타이머 동작", true},
+  {"경로별 서브플로우 상태 (0 Validating, 1 Active, 2 Closing, 3 Closed)", "서브플로우 상태", true}};
 
@@ -384,3 +384,3 @@ TimeseriesSetup (const std::string &outPrefix, double tsInterval, double commSta
       Ptr<netsimulyzer::SeriesCollection> cmp = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
-      cmp->SetAttribute ("Name", StringValue ("SRTT per path: code value vs EWMA (ms)"));
+      cmp->SetAttribute ("Name", StringValue ("경로별 SRTT 비교: 코드 값과 EWMA (ms)"));
       for (uint32_t k = 0; k < n; ++k)
diff --git a/scratch/mpquic-sched-lab/visual.cc b/scratch/mpquic-sched-lab/visual.cc
index 9b72d41..d8d2231 100644
--- a/scratch/mpquic-sched-lab/visual.cc
+++ b/scratch/mpquic-sched-lab/visual.cc
@@ -204,3 +204,3 @@ NsMakeSeries (Ptr<netsimulyzer::Orchestrator> orch, const std::string &name,
   s->GetAttribute ("YAxis", y);
-  x.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("Simulation time (s)"));
+  x.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("시뮬레이션 시각 (s)"));
   y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("per second"));
```

## 남은 그래프 3개 이름 국문 (브랜치 feat/w3-ko-graphs)

- `visual.cc`의 처리량 그래프와 MP_ACK 그래프 2개: 제목, 범례, 축 이름을 국문으로 바꿨다. 이벤트 로그와 노드 이름은 영문 그대로다.
- 이미 만든 `results/20261222_w3-check+viz`의 JSON 112개는 다시 돌리지 않고 이름만 바꿨다. 새로 실행한 결과와 이름·이벤트 수가 같다(drone `ho_blackout` RR seed 1).
- 결과 같음: 같은 실행의 events·timeseries·rx 트레이스.

변경 코드(diff):

```diff
diff --git a/scratch/mpquic-sched-lab/visual.cc b/scratch/mpquic-sched-lab/visual.cc
index d8d2231..908a90d 100644
--- a/scratch/mpquic-sched-lab/visual.cc
+++ b/scratch/mpquic-sched-lab/visual.cc
@@ -193,2 +193,12 @@ NsAckFlush ()
 
+static void
+NsNameAxes (Ptr<netsimulyzer::XYSeries> s, const std::string &xName, const std::string &yName)
+{
+  PointerValue x, y;
+  s->GetAttribute ("XAxis", x);
+  s->GetAttribute ("YAxis", y);
+  x.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue (xName));
+  y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue (yName));
+}
+
 Ptr<netsimulyzer::XYSeries>
@@ -201,7 +211,3 @@ NsMakeSeries (Ptr<netsimulyzer::Orchestrator> orch, const std::string &name,
   s->SetAttribute ("Color", color);
-  PointerValue x, y;
-  s->GetAttribute ("XAxis", x);
-  s->GetAttribute ("YAxis", y);
-  x.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("시뮬레이션 시각 (s)"));
-  y.Get<netsimulyzer::ValueAxis> ()->SetAttribute ("Name", StringValue ("per second"));
+  NsNameAxes (s, "시뮬레이션 시각 (s)", "초당 개수");
   return s;
@@ -292,3 +298,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
   Ptr<netsimulyzer::SeriesCollection> coll = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
-  coll->SetAttribute ("Name", StringValue ("Throughput (Mb/s): per path and app"));
+  coll->SetAttribute ("Name", StringValue ("경로별·앱 수신 처리량 (Mb/s)"));
   for (uint32_t k = 0; k < paths.size (); ++k)
@@ -296,3 +302,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
       std::ostringstream n;
-      n << "P" << k << " data rx at router B";
+      n << "P" << k << " 수신 (라우터 B)";
       Ptr<netsimulyzer::ThroughputSink> ts = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, n.str ());
@@ -301,2 +307,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
       ts->GetSeries ()->SetAttribute ("Color", colors[k % 5]);
+      NsNameAxes (ts->GetSeries (), "시뮬레이션 시각 (s)", "처리량 (Mb/s)");
       paths[k].neck.Get (1)->TraceConnectWithoutContext ("MacRx", MakeBoundCallback (&NsDevRx, ts));
@@ -304,3 +311,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
     }
-  Ptr<netsimulyzer::ThroughputSink> appTs = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, "App rx (sink)");
+  Ptr<netsimulyzer::ThroughputSink> appTs = CreateObject<netsimulyzer::ThroughputSink> (nsOrch, "앱 수신 (서버)");
   appTs->SetUnit (netsimulyzer::ThroughputSink::MBit);
@@ -308,2 +315,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
   appTs->GetSeries ()->SetAttribute ("Color", netsimulyzer::BLACK_VALUE);
+  NsNameAxes (appTs->GetSeries (), "시뮬레이션 시각 (s)", "처리량 (Mb/s)");
   sinkApp->TraceConnectWithoutContext ("Rx", MakeBoundCallback (&NsAppRx, appTs));
@@ -360,5 +368,5 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
   Ptr<netsimulyzer::SeriesCollection> srvColl = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
-  srvColl->SetAttribute ("Name", StringValue ("MP_ACK frames/s arriving at the client, by path and link"));
+  srvColl->SetAttribute ("Name", StringValue ("클라이언트에 도착한 MP_ACK 프레임 (초당, 경로·링크별)"));
   Ptr<netsimulyzer::SeriesCollection> cliColl = CreateObject<netsimulyzer::SeriesCollection> (nsOrch);
-  cliColl->SetAttribute ("Name", StringValue ("MP_ACK frames/s arriving at the server, by link"));
+  cliColl->SetAttribute ("Name", StringValue ("서버에 도착한 MP_ACK 프레임 (초당, 링크별)"));
   uint32_t cross = 0;
@@ -369,3 +377,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
           std::ostringstream nm;
-          nm << "MP_ACK(P" << j << ") via link P" << k;
+          nm << "P" << j << "용 MP_ACK (링크 P" << k << ")";
           g_ack.srvAckSeries[k][j] = NsMakeSeries (nsOrch, nm.str (),
@@ -375,3 +383,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
       std::ostringstream o, c;
-      o << "ACK-only packets via link P" << k;
+      o << "ACK 전용 패킷 (링크 P" << k << ")";
       g_ack.srvAckOnlySeries[k] = NsMakeSeries (nsOrch, o.str (), k == 0 ? netsimulyzer::DARK_BLUE_VALUE
@@ -379,3 +387,3 @@ NetsimSetup (Ptr<netsimulyzer::Orchestrator> nsOrch, Ptr<Node> cli, Ptr<Node> sr
       srvColl->Add (g_ack.srvAckOnlySeries[k]);
-      c << "MP_ACK at server via link P" << k;
+      c << "서버 도착 MP_ACK (링크 P" << k << ")";
       g_ack.cliAckSeries[k] = NsMakeSeries (nsOrch, c.str (), colors[k % 5]);
```

## `scenarios.json`에 국문 설명 `desc_ko` (브랜치 feat/w3-desc-ko)

- 시나리오 19개 모두에 `desc_ko`를 추가했다. 설명용이라 프로그램 인자는 그대로다(추가 전후 실행 인자 같음).

```diff
     "ho_fade": {
       "desc": "H1 soft HO: ...",
+      "desc_ko": "H1 점진 열화(소프트 핸드오버): 2.0 s부터 0.5 s 간격 4단계로 P0가 나빠지고(끊기지는 않음), 7.0 s에 정상 복구. P1은 계속 정상",
```

## 스케줄러 ID 7 FixedRatio (브랜치 feat/w3-id7)

- `src/quic/model/mp-quic-scheduler.h/.cc`: 새 스케줄러만 추가했다. 0~6번 코드는 그대로다.
- 확인: 7종 `wifi5g_none`과 MinRTT `wifi5g_ho_fade`·`wifi5g_ho_blackout`(seed 1)의 rx 트레이스, 시계열, 요약이 추가 전과 같음.

```diff
-      MIN_RTT_MULTI     // 6: lowest RTT among paths with free cwnd, N paths (lab)
+      MIN_RTT_MULTI,    // 6: lowest RTT among paths with free cwnd, N paths (lab)
+      FIXED_RATIO       // 7: fixed target ratio per path (attributes TargetRatio, RatioStrict), N paths (lab)
```

```diff
+    case FIXED_RATIO:
+      tosend = FixedRatio();
+      break;
```

- 배정: 보낼 패킷을 하나씩, 목표보다 가장 덜 받은 경로에 배정한다. 그 경로의 창이 차면 `strict`는 기다리고 `spill`은 다른 경로로 넘긴다.
- 프로그램 인자: `--ratio=70:30`, `--ratioMode=strict|spill`(기본 strict). 잘못된 값은 오류로 종료한다.
- `timeseries.csv` 끝 열: `target_ratio`, `sched_pkts`, `sched_spill_pkts`(다른 스케줄러는 -1, 0, 0).
- `run_sweep.py`: `FixedRatio` 추가. `--schedulers all`은 계속 기존 7종이다. `scenarios.json`에 그룹 `w3-ratio`(10개) 추가.
- `ratio_check.py`: 목표·실제 비율 표와 그림.

## 핸드오버 KPI, 3단 그림, 시각 지정 비율 전환 (브랜치 feat/w3-kpi)

기존 스케줄러 7종 `wifi5g_none`, MinRTT `ho_fade`·`ho_blackout`·`ho_mbb_emul`, FixedRatio 70:30(모두 wifi5g seed 1, 11회)의 rx 트레이스, 시계열의 기존 열, 요약이 변경 전과 같다.

- `timeseries.csv` 끝 열 추가: `app_rx_bytes`(서버 앱이 받은 누적 바이트, 두 경로 행에 같은 값), `tx_pkts`(클라이언트가 보낸 QUIC 패킷 누적)
- `summary.csv` 끝 열 추가: `p95_pkt_delay_ms`, `p99_pkt_delay_ms`(STREAM 데이터가 든 QUIC 패킷의 편도 지연, 사라진 패킷 제외)

```diff
-         "...,sim_wall_s"
+         "...,sim_wall_s,p95_pkt_delay_ms,p99_pkt_delay_ms"
```

- `run_sweep.py`: 두 열을 `runs.csv` 끝에 추가. 이전에 만든 폴더에 이어서 실행하면 그 파일의 열을 그대로 쓴다(열이 밀리지 않게).

```diff
-    w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
+    w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")   # fields = 기존 runs.csv의 열, 없으면 COLUMNS
```

- `--ratioAt=2.0=0:100,4.0=70:30`(`ratio-switch.*`): 지정한 앱 시각에 ID 7의 목표 비율을 바꾼다. 스케줄러는 바뀐 시점부터 비율을 다시 센다(이전 목표의 부족분을 메우지 않음). `src` 변경은 `mp-quic-scheduler.h/.cc`의 ID 7 부분뿐이다.

```diff
-        double lag = m_ratioTarget[j] * (total + 1) - m_ratioAssigned[j];
+        double lag = m_ratioTarget[j] * (total + 1) - (m_ratioAssigned[j] - m_ratioBase[j]);
```

- `scenarios.json`: 그룹 `w3-ratio-ho`(6개) 추가. 이벤트 시각에 맞춰 P0를 비우고 복구 때 70:30으로 되돌린다.
- 새 파일: `kpi.py`, `plot_3panel.py`, `tests/test_kpi.py`. `plot_sweep.py`는 `kpi.csv`가 있으면 KPI 막대 3장을 더 그린다.

## 로그 열 이름·순서를 지시서에 맞춤, spill 삭제 (브랜치 feat/w3-log-columns)

모든 시나리오와 스케줄러에 똑같이 적용된다. 바꾸기 전 결과가 있는 24회와 비교해 23회가 같다. 다른 1회는 drone `ho_mbb_emul` EAT이며, 같은 명령을 반복해도 결과가 달라지는 조건이다(버그 문서 12번).

### `timeseries.csv` 열

앞 14열이 지시서 Layer A의 이름과 순서다. 나머지는 뒤쪽 진단 열이다.

| 전 | 후 |
|---|---|
| `t_app_s`, `path` | `time_s`, `path_id` |
| `tx_bytes`, `rx_bytes` (누적) | `tx_bytes_total`, `rx_bytes_total`. `tx_bytes`, `rx_bytes`는 구간 값 |
| `rx_rate_mbps` | `inst_thr_mbps` |
| `srtt_ewma_ms`, `rttvar_ewma_ms` | `srtt_ms`, `rttvar_ms` (표본이 없으면 0 대신 빈칸) |
| `cwnd_B`, `ssthresh_B`, `inflight_B` | `cwnd_bytes`, `ssthresh_bytes`, `inflight_bytes` |
| `retx_pkts`, `retx_frames`, `retx_bytes` | `retrans_pkts_total`, `retrans_frames_total`, `retrans_bytes_total` |
| `drop_*_pkts`, `qdrop_*_pkts`, `app_rx_bytes`, `tx_pkts`, `sched_pkts` | 이름 뒤에 `_total` |
| 없음 | `loss_pkts`, `retrans_pkts`, `actual_ratio`, `trigger_event` |
| `target_ratio` = -1 (FixedRatio가 아닐 때) | 빈칸 |

- `summary.csv`, `runs.csv`: 결과 열을 `fct_s, avg_thr_mbps, completed, p95_pkt_delay_ms, p99_pkt_delay_ms, rx_bytes, last_rx_s, ...` 순서로 바꿨다.
- `kpi.csv` → `baseline-handover.csv`. `run_sweep.py`가 끝날 때 이 파일과 `layer_a/`를 자동으로 만든다.
- 이름 정의와 예전 형식 읽기는 새 파일 `log_columns.py`에 모았다.

### 검토에서 찾아 고친 로그 오류

- 60 s까지 도는 실행에 마지막 구간(59.9~60.0 s)이 없었다. 종료 이벤트가 마지막 기록보다 먼저 실행됐기 때문이다. `TimeseriesLastSample`로 채운다.
- 첫 0.1 s의 RTT 표본이 `srtt_ms`에 들어가지 않아 0으로 적혔다. RTT 추적을 서브플로우가 생기는 즉시 연결한다(`TsHook`). 비교한 실행에서 5 s 이후의 `srtt_ms`는 전과 같다.

### spill 삭제

```diff
-  cmd.AddValue ("ratioMode", ...);
-    .AddAttribute ("RatioStrict", ...)
-          j = m_ratioStrict ? -1 : pick (true);
```

FixedRatio는 목표 경로의 창이 차면 항상 기다린다. `--ratioMode`, `RatioStrict`, `sched_spill_pkts`가 없어졌다.

## 링크 이벤트 로그에 두 시각 표시 (브랜치 feat/w3-event-time)

뷰어 시계는 시뮬레이션 시각인데 로그에는 앱 시각만 있어 1 s 어긋나 보였다. 이벤트가 일어나는 시각과 실험 결과는 그대로다.

```diff
-  m << "t_app=" << tApp << " s  P" << k ...
+  m << BothTimes () << "  P" << k ...
```

- 전: `t_app=7 s  P0 fade_recover: 20 Mbps, 6 ms, loss 0.0005`
- 후: `시뮬레이션 8 s (앱 7 s)  P0 fade_recover: 20 Mbps, 6 ms, loss 0.0005`
- 로그 이름은 "Link events (app time)"에서 "링크 이벤트"로 바꿨다. `BothTimes`는 `visual.cc`에 있다.
- 기존 `netsim.json`, `netsim_pkts.json` 112개도 로그 문구만 같은 형식으로 바꿨다.

## 종료 유형 분류 (브랜치 feat/w3-end-type)

미완료(`incomplete`) 하나에 조기 종료, 멈춤, 시간 부족이 섞여 있어 나눴다. `kpi.py`만 고쳤고 시뮬레이션 프로그램과 `runs.csv`는 그대로다.

```diff
-    return pd.DataFrame(rows)[ID_COLUMNS + LAYER_B + ["kpi_note"]]
+    return pd.DataFrame(rows)[ID_COLUMNS + END_COLUMNS + LAYER_B + ["kpi_note"]]
```

- `end_state(ts, status)`: `completed / early_close / stalled(timer_off, timer_on) / time_limit / crashed / killed`. 정의는 README "종료 유형".
- `kpi_summary.md` 맨 위에 시나리오별 유형 개수 표를 추가했다.
- 최종 결과 폴더 4개를 다시 집계했다. 기존 열의 값과 `layer_a/`는 바뀌지 않았다.

| 2026-12-22 최종 결과 | 완료 | 조기 종료 | 멈춤(타이머 꺼짐) | 멈춤(타이머 켜짐) | 시간 부족 | 강제 종료 |
|---|---|---|---|---|---|---|
| 7종 × 정상·H1~H3 (280회) | 101 | 1 | 140 | 37 | 0 | 1 |
| FixedRatio (130회) | 63 | 0 | 18 | 21 | 28 | 0 |

## 시간 그림 개선 (브랜치 feat/w3-time-charts)

그림만 바꿨다. 시뮬레이션, KPI, 결과 CSV는 그대로다.

| 문제 | 전 | 후 |
|---|---|---|
| 앱 멈춤이 안 보임 | 0에 붙은 가는 검은 선 | 맨 위 초록·빨강 띠와 멈춘 시간(s) |
| 링크를 못 쓰는지 알 수 없음 | 수신 속도만 | 경로마다 한 칸, 링크 속도선과 비교 |
| 표본이 없는 RTT가 평평한 선으로 이어짐 | 마지막 값을 계속 그림 | 1초 넘게 새 표본이 없으면 선을 끊음. 왕복 전파 지연선 추가 |
| SRTT와 cwnd가 한 칸에 겹침 | 축 2개 | 칸을 나누고 cwnd·전송 중은 로그 축. 손실 타이머가 꺼진 구간 표시 |
| 완료된 실행과 멈춘 실행을 중앙값으로 합침 | `timeseries/`의 중앙값·범위 | `timeline/`: 합치지 않고 실행마다 한 줄 |

- `plot_3panel.py`: 다시 작성. 지시서 4.3의 상·중·하 순서는 유지하고 상단을 P0·P1, 중단을 RTT·cwnd로 나눴다.
- `plot_timeline.py`, `plot_style.py`: 새 파일. 시험 `tests/test_time_charts.py`.
- 확인: 그림의 빨간 구간 길이가 KPI `stall_dur_s`와 핸드오버 실행 209회 모두 같다.
- `timeseries/`의 중앙값 그림은 그대로 만든다. 완료와 멈춤이 섞인 시나리오에서는 `timeline/`을 본다.

## 통과 기준 요약 그림과 RTT 비교 실험 (브랜치 feat/w3-criteria-charts)

통과 기준 2개(ID 7 비율 검증, 7종 × H1~H3 × 5-seed)의 결과가 여러 파일에 흩어져 있어 `plot_w3_summary.py`로 모았다. `src/`, `scratch/`는 바꾸지 않았다.

| 그림 (`results/20261222_w3_summary/`) | 답하는 질문 |
|---|---|
| `1a_id7_ratio.png` | 스케줄러가 목표대로 배정했나, 차이는 어디서 생기나 |
| `1b_id7_rtt.png` | RTT 비대칭이 괴리에 어떤 영향을 주나 |
| `2a_check_runs.png` | 280회가 각각 어떻게 끝났고 얼마나 걸렸나 |
| `2b_series_wifi5g.png`, `2b_series_drone.png` | 대표 seed 1의 시계열, 7종 × H1~H3 한 장 |

RTT 비교 실험은 저장소 밖 복사본에서 `topology.cc`의 P1 지연만 환경 변수로 바꿔 돌렸다. 차이(`topology.diff`)와 명령(`run.sh`)은 `results/20261222_w3_ratio_rtt/`에 있다.

## 송신·수신 버퍼 그래프 (브랜치 feat/w3-buffer-graphs)

앱이 멈췄을 때 데이터가 어디에 있는지 볼 수 없어 추가했다. `scratch/mpquic-sched-lab/timeseries.cc`만 바꿨다(값을 읽기만 함, `src/`는 그대로).

```diff
-              "qdrop_ack_pkts_total,sched_pkts_total\n";
+              "qdrop_ack_pkts_total,sched_pkts_total,send_buffer_bytes,recv_buffer_bytes\n";
```

- NetSimulyzer 그래프 2개: "데이터 위치: 송신 버퍼, 수신 버퍼, 앱 (MB)", "수신 버퍼: 앞 데이터를 기다리는 양 (서버, MB)".
- 서버의 연결 소켓은 `QuicL4Protocol`이 복제해 만들어 `PacketSink`가 모른다. `SocketList` 속성에서 찾는다.
- 확인: H1~H3 × 프로파일 2개 × RR·MinRTT, seed 1(12회). 기존 열은 최종 결과와 모두 같다. 송신 버퍼 + 전송 중 + 수신 버퍼 + 앱 수신의 합이 모든 시각에 전송량과 1% 이내로 맞는다(차이는 프레임 헤더).

## 발표·논문용 처리율 그림 (브랜치 feat/w3-paper-style)

`wns3-draw-figures`의 그림 스타일(8×6, 굵은 선, 점선 격자, Times New Roman 20 pt 굵게)로 한 장에 실행 1회를 그리는 `plot_paper.py`를 추가했다. 기존 그림과 결과 수치는 그대로다.

| 항목 | `wns3-draw-figures` | `plot_paper.py` |
|---|---|---|
| 경로 색 | P0 초록, P1 빨강 | P0 파랑, P1 빨강(시뮬레이터 화면과 같은 계열) |
| 링크 상태 | 없음 | 연한 회색 = 열화(weak), 진한 회색 = 단절(cut) |
| 미완료 실행 | 없음 | 점선 = 앱이 마지막으로 데이터를 받은 시각 |
| 범례 | 그림 안 | 그림 위(선을 가리지 않게) |

- `plot_style.py`: `use_paper_style()` 추가. 시험: `tests/test_plot_paper.py`.
- 그림: `results/20261223_w3_paper_figs/`(H1~H3 × 프로파일 2개, MinRTT, seed 1).

## 그림 글꼴 통일 (브랜치 feat/w3-fig-fonts)

모든 그림의 한글을 맑은 고딕, 영문·숫자를 Times New Roman으로 맞추고 203장을 다시 그렸다. 시뮬레이션은 다시 돌리지 않았고 CSV·MD 결과 파일은 앞뒤 md5가 같다.

| 파일 | before | after |
|---|---|---|
| `plot_style.py` | `fonts/`의 첫 글꼴 하나(맑은 고딕)만 사용 | 두 글꼴을 합친 글꼴을 만들어 사용. 파일이 없으면 예전처럼 하나만 사용 |
| `plot_sweep.py` | 시간표 그림에만 글꼴 적용 | 모든 그림에 적용 |
| `plot_timeseries.py`, `ratio_check.py` | matplotlib 기본 글꼴 | 같은 글꼴 적용 |

글꼴을 합친 이유: 컨테이너의 matplotlib 3.5는 한 문자열을 글꼴 하나로만 그려서 한글과 영문의 글꼴을 따로 지정할 수 없다.

## 논문 스타일 그림에 다른 지표 추가 (브랜치 feat/w3-paper-metrics)

`plot_paper.py`가 처리율만 그리던 것을 시계열 6종과 KPI 8종으로 늘렸다. 시뮬레이션과 결과 수치는 그대로다.

| | before | after |
|---|---|---|
| 시계열 | 처리율 42장 | 처리율, RTT, cwnd, 전송 중 데이터, 누적 수신(경로·앱), 재전송 패킷 수. 42회 × 6종 = 252장 |
| KPI | 없음 | 완료 시간, 앱 멈춤, 최소 앱 처리율, P1 전환 시간, 재진입 시간, 나쁜 경로 송신 비율, 재전송 비율, p95 지연. 상자 = seed 5개, 점 = seed. 48장 |
| 위치 | `<out>/thr_<실행>.png` | `<out>/timeseries/<지표>/`, `<out>/kpi/<지표>/` |

- KPI 위의 `3/5`는 값이 있는 seed 수다. 완료하지 못한 실행은 완료 시간이 없다. 값이 하나도 없는 조합(H2·H3의 완료 시간 등)은 그리지 않는다.

## 버그 7·9번 수정: 경로 번호 (이슈 #51, 브랜치 fix/51-path-id)

`src/quic`의 첫 버그 수정이다. 지금의 2경로 실험 결과는 바뀌지 않는다.

| 파일(`src/quic/`) | before | after |
|---|---|---|
| `model/mp-quic-scheduler.{cc,h}` | 결과와 소켓 조회에 활성 경로 목록의 순번 사용 | `PathId (i)`로 실제 경로 번호 사용. 호출 사이에 남는 상태(EAT의 SRTT, ID 7의 배정 수, Peekaboo 보상)도 경로 번호로 저장 |
| `model/quic-socket-base.cc` `SendPendingData` | 순번 = 경로 번호로 가정 | 경로 번호로 받고, 비활성 경로의 빈 자리는 건너뜀 |
| 같은 파일, 전체 창 합산 | `uint32_t win;`(초기화 없음), 순번으로 조회 | `win = 0`, 경로 번호로 조회 |
| `model/quic-socket-base.{cc,h}` Trace | 경로 0 외 모두 `CongestionWindow1` 등에 연결, 서버 쪽 추가 경로는 연결 없음 | `...1`은 경로 1만. 서버 쪽도 연결. 경로 번호를 함께 넘기는 `PathCongestionWindow`, `PathSlowStartThreshold`, `PathRtt` 추가 |
| `model/mp-quic-path-manager.cc` | 여기서 Trace 연결 | 삭제(소켓의 `SubflowInsert`에서 한 번에 연결) |
| `test/mp-quic-path-id-test.cc`, `wscript` | 없음 | 경로 0이 비활성일 때의 스케줄러 8종, 3경로 Trace 시험 |

검증
- 새 시험: 수정 전 코드에서는 중단(exit 134), 수정 후 9개 통과.
- 전후 비교: 시나리오 4종 × 프로파일 2개 × 스케줄러 8종(seed 1, 6초)과 four-path 2건, 합계 66조건. 62조건은 `summary.csv`의 실행 소요 시간 말고는 모든 출력 파일이 같다(`summary.csv`의 열은 7조건만 직접 대조).
- 나머지 4조건(drone `ho_mbb_emul` RR, MinRTT, Peekaboo, MinRTT-multi)은 12번 버그(#41) 때문에 수정 전 코드도 결과가 흔들린다. 새로 할당한 메모리를 0으로 고정하면(`MALLOC_PERTURB_=255`) 이 시나리오의 스케줄러 8종 모두 전후가 같다(각 4회).
- `quic-header`, `quic-tx-buffer` 시험은 실패하지만 수정 전에도 실패한다.

## 버그 수정 기록의 위치

#41부터의 `src/quic` 버그 수정은 이슈마다 `docs/fix/<이슈>-<이름>.md`에 before/after 코드와 검증 결과를 적는다. 진행 현황은 `plan/w3-bug-fix-plan.md`.

## QUIC 패킷 크기 1,400 B (이슈 #49, 브랜치 fix/49-packet-size)

| 파일(`scratch/mpquic-sched-lab/`) | before | after |
|---|---|---|
| `mpquic-sched-lab.cc` | 지정 없음(`src/quic` 기본값 1,460 B) | `Config::SetDefault ("ns3::QuicSocketBase::MaxPacketSize", UintegerValue (1400))`. `cmd.Parse` 앞이라 명령줄로 바꿀 수 있다 |
| `visual.cc` | 주석: 패킷이 항상 조각으로 나뉜다고 설명 | 주석: 1,460 B일 때만 나뉜다고 설명 |
| `3w-4w/ratio_check.py`, `plot_w3_summary.py` | `WIRE = 1520` 고정 | `wire_size (ts)`: cwnd 최소값이 2,920 B면 1,520, 아니면 1,450 |

이유와 비교 결과: `docs/fix/49-packet-size.md`

## NetSimulyzer 패킷 점이 다른 경로 색으로 보임 (브랜치 fix/netsim-tokens)

| 파일 | before | after |
|---|---|---|
| `netsim_packets.py` | 점 64개를 돌려 씀. 모두 날아가는 중이면 날아가던 점을 다시 써서, 원래 경로 위에서 새 패킷의 색으로 보임 | 날아가는 점은 다시 쓰지 않고, 모자라면 점을 더 만듦 |
| `tests/test_netsim_packets.py` | - | 동시에 64개가 넘을 때 점의 색과 경로가 맞는지 시험 |

- 지연이 큰 `ho_mbb_emul`에서만 나타났다(seed 1 결과 56개 중 14개). 표시만 틀렸고 시뮬레이션 결과는 맞다.
- `20261228_w3_handover_seed1+viz`의 `netsim_pkts.json` 56개를 새로 만들었다(폴더는 2026-12-29에 정리, 지금은 `20261229_w3_handover_fix+viz`).

## H3 `ho_mbb`: 실행 중 경로 추가와 제거 (#75, 브랜치 feat/75-ho-mbb)

| 파일 | before | after |
|---|---|---|
| `quic-socket-base.{h,cc}` | 경로는 연결 시작 때만 추가, `PATH_ABANDON`을 받으면 연결 종료 | `OpenPath`, `AbandonPath`, 속성 `OpenPathsAtStart` |
| `quic-socket-base.cc` | `MAX_DATA`, `CONNECTION_CLOSE`는 경로 0 고정 | 살아 있는 첫 경로(`ControlPath`) |
| `quic-socket-base.cc` | 끊긴 경로의 탐색 간격이 2배씩 늘어남 | 다른 경로가 살아 있으면 일정한 간격 |
| `quic-socket-tx-buffer.{h,cc}` | 스트림 0은 경로 0에만 기록, 탐색 기록은 1개만 남김 | 보낸 경로에 기록, 탐색 기록은 최근 4개 |
| `scenarios.{h,cc}`, `visual.{h,cc}`, `mpquic-sched-lab.cc` | `ho_mbb_emul`만 있음 | `ho_mbb` 추가. 열리지 않은 경로는 회색 링크 |
| `scenarios.json`, `plot_style.py`, `plot_sweep.py`, `plot_w3_summary.py` | - | `wifi5g_ho_mbb`, `drone_ho_mbb`, 그룹 `w3-mbb` |
| `log_columns.py`, `kpi.py`, `plot_*.py` | 그림이 `events.csv`를 그대로 읽어, `ho_mbb`에서 열리지 않은 P1과 닫힌 P0가 정상 링크로 보임 | `read_events`가 경로가 없는 구간을 끊김으로 표시. KPI 값은 그대로 |
| `tests/test_w3_summary.py` | 없어진 `WIRE`를 씀(#73에서 놓침) | `ratio_check`의 값을 씀 |

이유와 비교 결과: `docs/fix/75-ho-mbb.md`

## 시각화: SRTT 하나로 정리, 끊긴 경로의 패킷 구분 (브랜치 fix/viz-srtt-cut)

| 파일 | before | after |
|---|---|---|
| `timeseries.cc` | NetSimulyzer 그래프 3개(코드 값, EWMA, 비교), NetAnim 카운터 2개 | `경로별 SRTT (ms)` 하나 |
| `timeseries.cc`의 `timeseries.csv` | `srtt_ms`, `rttvar_ms` = 따로 계산한 EWMA, `srtt_code_ms`, `rttvar_code_ms` = 시뮬레이터 값 | `srtt_ms`, `rttvar_ms` = 시뮬레이터 값. `_code_` 열 2개 삭제 |
| `plot_timeseries.py`, `plot_sweep.py` | SRTT 그림 3장 | 1장 |
| `plot_3panel.py` | RTT 표본이 바뀐 구간만 SRTT 선에 그림 | 표본이나 SRTT가 바뀐 구간을 그림 |
| `netsim_packets.py` | 단절 중 패킷은 방향과 상관없이 검정 | 데이터 방향 검정, ACK 방향 연한 검정(`LIGHT_BLACK`) |

- 시뮬레이터 값을 남긴 이유: EWMA는 RTT가 **바뀔 때만** 갱신됐다(`TracedValue`). 같은 RTT가 반복되면 멈춘다. wifi5g `ho_mbb_emul` EAT의 P1은 3.0초에 RTT 표본 66 ms, EWMA 160 ms, 시뮬레이터 값 98 ms였다.
- 시뮬레이션 동작은 바뀌지 않는다.

## #80 MAX_DATA와 끊김 감지 타이머 (브랜치 fix/80-max-data-timer)

| 파일 | before | after |
|---|---|---|
| `src/quic/model/quic-socket-base.{h,cc}` | 패킷을 보낼 때마다 타이머를 다시 건다 | stream 0 패킷은 돌고 있는 타이머를 그대로 둔다(`SetReTxTimeoutAfterSend`) |
| `src/quic/test/mp-quic-path-id-test.cc` | - | `StreamZeroTimerTestCase` |

이유와 비교 결과: `docs/fix/80-max-data-timer.md`

## #81 경로를 닫을 때 이미 보낸 패킷 처리 (브랜치 fix/81-path-drain)

| 파일 | before | after |
|---|---|---|
| `src/quic/model/quic-socket-base.{h,cc}` | 닫을 때 미확인 데이터를 바로 P1로 재전송, 늦은 패킷은 ACK하지 않음, `PATH_ABANDON`을 받으면 바로 `Closed` | 늦은 패킷을 P1로 ACK, 손실된 것과 1 PTO 동안 확인되지 않은 것만 재전송, 3 PTO 뒤 `Closed` |
| `src/quic/model/quic-socket-tx-buffer.h` | `CleanSentList` private | public |
| `src/quic/test/mp-quic-path-id-test.cc` | 닫으면 바로 옮기는지 확인 | 새 동작 확인, `PathDrainTestCase` 추가 |

이유와 비교 결과: `docs/fix/81-path-drain.md`

## 수정 전과 후의 5-seed 비교 (브랜치 feat/w3-before-after)

| 파일 | 내용 |
|---|---|
| `plot_before_after.py`, `tests/test_before_after.py` | sweep 폴더 2개를 한 장의 그림과 표로 비교(새 파일) |
| `docs/experiment/bug-fix-before-after.md` | 비교 결과(새 파일) |

시뮬레이션 코드는 바뀌지 않는다.

## 닫힌 경로의 점 표시와 전송 중 데이터 (브랜치 fix/viz-path-close, 2026-12-29)

| 파일 | before | after |
|---|---|---|
| `netsim_packets.py` | 닫기 전에 보낸 패킷의 점이 20배 늘린 시간으로 계속 날아가, P0를 닫은 뒤 약 2.8초까지 화면에 남음 | 닫는 시점(먼저 도착한 패킷)이나 실제 도착 시각(닫은 뒤 도착한 패킷)에 맞춰 도착하고 사라짐 |
| `timeseries.cc` | 경로가 `Active`가 아니면 `inflight_bytes` = 0 | 닫는 중(`Closeing`)에는 ACK를 기다리는 실제 양 |
| `log_columns.py`(`timer_off`), `kpi.py`, `plot_3panel.py` | 전송 중 데이터가 있고 타이머가 꺼져 있으면 멈춤(타이머 꺼짐) | 닫는 중인 경로는 타이머가 없는 것이 정상이므로 제외 |

- `ho_mbb` 70회를 다시 돌려 `results/20261229_w3_handover_fix+viz`에 반영했다. 완료 시간, 수신량, 패킷 지연은 모두 같고 시계열은 닫는 중인 P0의 `inflight_bytes`만 달라졌다.
- 경로를 닫지 않는 시나리오의 화면과 값은 그대로다.

## 버그 수정 단계별 재실행 (브랜치 feat/w3-fix-steps, 2026-12-29)

| 파일 | 내용 |
|---|---|
| `fix_steps.py`, `fix_steps.json`, `tests/test_fix_steps.py` | 단계별 README, 비교 그림, 전체 요약을 만드는 스크립트와 단계 목록(새 파일) |

- 결과 폴더: `results/20261229_w3_fix_steps+viz/`. 수정 전(`ccf0834`)부터 머지한 순서대로 수정을 쌓은 18단계다.
- 단계마다 그 시점의 `src/quic`과 `scratch`를 쓰고, 기록 형식을 맞추려고 `timeseries.cc`만 최신 것을 쓴다.
- 시뮬레이션 코드는 바뀌지 않는다.

## 버그 수정 비교에 "직접 바뀐 값" 추가 (2026-12-29)

- before: 단계별 비교(`fix_steps.py`)에 완료 횟수와 완료 시간만 있어, 무엇이 고쳐졌는지 보이지 않았다.
- after: 이슈마다 그 수정이 바로 바꾸는 값을 앞 단계와 비교한다(`fix_metrics.py`). 단계별 `README.md`의 "고친 값이 어떻게 달라졌나"와 `cause.png`, 전체 `README.md`의 "단계마다 직접 바뀐 값"에 있다.
- 실행 결과에 드러나지 않는 수정(#44, #45, #47, #51)은 그래프 대신 단위 시험의 값, 따로 잰 값, 계산값이라고 밝혀 적는다.
- 시뮬레이션은 다시 돌리지 않았다.

## #90 창이 1패킷보다 적게 남은 경로를 고르지 않음 (2026-12-29)

`mp-quic-scheduler.{h,cc}`, 속성 `FullPacketWindow`(기본 끔). MinRTT, BLEST, ECF, Peekaboo

```cpp
// before
  if (m_socket->AvailableWindow (PathId (fastPathId)) > 0){
// after: 속성을 켜면 1패킷 이상 남아야 한다
  if (HasWindow (fastPathId)){
```

`run_sweep.py --set`이 ns-3 속성(`ns3::...`)도 받는다. 결과와 주의할 점: `docs/fix/90-packet-window.md`

## #92 초기 RTT, #97 서버의 RTT (2026-12-30)

- `quic-socket-base.cc` `SetReTxTimeout`: RTT 표본이 없으면 0 대신 초기 RTT(333 ms, 전에는 기본값 100 ms이고 여기서는 쓰지 않음)로 계산한다.
- `quic-socket-base.cc` `OnReceivedAckFrame`: stream 0만 확인한 ACK에서도 RTT를 잰다. `quic-congestion-ops.h`의 `UpdateRtt`를 public으로 옮겼다.
- 모든 시나리오의 결과가 바뀐다. 전후 코드, 비교, 주의할 점: `docs/fix/92-initial-rtt.md`, `docs/fix/97-server-rtt.md`

## `run_sweep.py --viz`가 NetAnim 파일을 만들지 않음 (2026-12-30)

NetAnim을 쓰지 않고, `anim.xml`이 결과 용량의 약 1/3이었다. 실험 프로그램의 `--anim` 인자는 그대로 있다.

```python
# before
    return ["--netsim=netsim.json", "--anim=anim.xml", f"--animStart={max(0.0, start - 0.5):g}", ...]
# after
VIZ_ARGS = ["--netsim=netsim.json"]
```
