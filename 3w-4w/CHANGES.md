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
| 지연 값 | `Time::FromInteger (…, Time::MS)` (소수점 버림) | `MilliSeconds (double)` |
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
