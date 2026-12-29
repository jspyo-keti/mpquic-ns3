# #75 실행 중 경로 추가와 제거 (H3 `ho_mbb`)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/19-75c/`(기존 시나리오 56회), `19-75c-mbb/`(`ho_mbb` 14회), 시각화는 #81까지 반영한 `results/20261229_w3_handover_fix+viz/`(당시 파일은 2026-12-29에 정리)
- `17-75/`, `18-75b/`, `18-75b-mbb/`는 중간 단계다. 최종 비교에는 쓰지 않는다.

## 문제
1. H3을 `ho_mbb_emul`로 흉내 냈다. 5초에 P0의 손실을 100%로 만들 뿐이라 P0가 끝까지 `Active`였다. 지시서는 2초에 P1 추가(VALIDATING → ACTIVE), 5초에 P0 제거(`PATH_ABANDON` → CLOSED)다.
2. `MAX_DATA`와 `CONNECTION_CLOSE`를 경로 0으로만 보냈다. P0가 끊기면 상대에게 가지 않는다.

## 수정
**경로 추가** `QuicSocketBase::OpenPath (pathId)`
- 속성 `OpenPathsAtStart=false`이면 상대가 알린 주소(`ADD_ADDRESS`)를 보관만 하고, `OpenPath`를 부를 때 `PATH_CHALLENGE`를 보낸다. 기본값 `true`는 전과 같다.
- 답이 없으면 `PATH_CHALLENGE`를 최대 5번 다시 보낸다.

**경로 제거** `QuicSocketBase::AbandonPath (pathId)` (draft-ietf-quic-multipath-21 3.4절)
- (#81에서 바뀜: `81-path-drain.md`) 그 경로로는 더 보내지 않고, 미확인 데이터를 바로 다른 경로로 옮긴다. 혼잡 손실로 세지 않는다.
- `PATH_ABANDON`을 살아 있는 경로로 보내고 `Closeing`이 된다. 상대의 `PATH_ABANDON`을 받으면 `Closed`가 된다.
- 받은 쪽은 `PATH_ABANDON`으로 답하고 같은 순서로 닫는다. 마지막 남은 경로는 닫지 않는다.

**제어 프레임** `ControlPath ()`: `MAX_DATA`, `PATH_ABANDON`, `CONNECTION_CLOSE`는 살아 있는 첫 경로로 보낸다.

**끊긴 경로 탐색(#67 보완)**
- `MAX_DATA`가 P1로 옮겨 가자 H2에서 P0로 돌아오는 시점이 약 1초 늦어졌다. P0로 나가던 `MAX_DATA`가 우연히 탐색 역할을 하고 있었기 때문이다. 다른 경로가 살아 있으면 탐색 간격을 늘리지 않게 했다.
- 간격만 고치면 `ho_mbb_emul`의 MinRTT, EAT가 느려졌다. 왕복 시간(약 237 ms)이 탐색 간격(200 ms)보다 긴 경로에서는 ACK가 오기 전에 탐색 기록을 지워 RTT를 재지 못하고, 끊김과 복구를 되풀이했다. 최근 탐색 4개의 기록을 남기게 했다.

**시나리오** `ho_mbb`: 0초 P0 단독, 2초 P1 추가, 4초 P0 급열화, 5초 P0 제거. 그룹 `w3-mbb`. `ho_mbb_emul`은 비교용으로 둔다.

## 확인
- 시험: `mp-quic-path-id`(경로 닫기, 제어 프레임 경로), `mp-quic-recovery`(탐색 간격, 탐색 기록)
- `ho_mbb` 14회 모두 완료. 상태는 P0 `Active → Closeing → Closed`, P1 `Validating → Active`이고, 닫은 뒤 P0로 새로 나간 패킷이 없다.
- 기존 시나리오 56회 모두 완료

완료 시간 중앙값(초, 7종, seed 1)

| 시나리오 | wifi5g 수정 전 → 후 | drone 수정 전 → 후 |
|---|---|---|
| `none` | 7.78 → 7.78 | 8.35 → 8.35 |
| `ho_fade` | 11.09 → 11.09 | 13.24 → 13.60 |
| `ho_blackout` | 8.90 → 8.91 | 10.14 → 10.13 |
| `ho_mbb_emul` | 16.42 → 16.26 | 30.24 → 30.08 |
| `ho_mbb`(새 시나리오) | 11.6 | 25.0 |

- 가장 크게 느려진 것은 wifi5g `ho_fade` ECF의 15.8 → 18.4초다. 원인은 조사하지 않았다.
- `ho_mbb_emul`은 P1이 처음 2초 동안 느린 링크로 연결돼 있고 `ho_mbb`는 P1이 없다. 두 시나리오의 차이가 모두 `PATH_ABANDON`의 효과는 아니다.

## 남은 제약
- 경로는 0번부터 차례로만 연다. 닫은 경로를 다시 열 수 없다.
- 연결 ID 정리는 구현하지 않았다. `PATH_ABANDON` 뒤 3 PTO 동안 상태를 유지하는 과정은 #81에서 넣었다(`81-path-drain.md`).
- `PATH_STATUS`는 구현하지 않았다.
