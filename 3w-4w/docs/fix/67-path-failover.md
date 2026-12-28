# #67 끊긴 경로의 데이터를 다른 경로로 재전송

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/10-67b/`(`09-67/`은 아래 "구현 중 고친 문제"를 고치기 전 결과)

## 문제
잃은 데이터를 잃은 경로로만 다시 보내서, P0가 끊긴 채로 있으면 P0의 미확인 데이터가 도착하지 못한다. H3(`ho_mbb_emul`)가 14회 모두 끝나지 않았다.

## 동작 (사용자 결정, 2026-12-28)

| 상황 | 동작 |
|---|---|
| 평소 | 전과 같다. ACK는 받은 경로로, 재전송은 잃은 경로로 보낸다 |
| 끊김: TLP 2회 뒤 첫 RTO | 그 경로의 미확인 데이터를 다른 경로로 다시 보낸다. 새 데이터도 다른 경로로만 보낸다 |
| 끊긴 동안 | RTO마다 확인용 패킷을 하나 보낸다. 사본이라서 같은 데이터가 다른 경로로도 나간다 |
| 복구: 끊긴 뒤에 보낸 패킷이 하나라도 확인됨 | 다시 두 경로를 쓴다 |

- ACK를 다른 경로로 보내는 기능은 넣지 않았다. 다시 보낸 데이터의 ACK는 받은 경로로 돌아온다.
- 도착했는데 ACK만 잃은 데이터는 한 번 더 간다. 수신 쪽이 버린다(#45).
- 쓸 수 있는 다른 경로가 없으면 전과 같이 동작한다.
- 표준: draft-ietf-quic-multipath-21 5.6절이 다른 경로로의 재전송을 허용한다.

## 수정
`quic-socket-base.{h,cc}`, `quic-socket-tx-buffer.{h,cc}`. 스케줄러는 고치지 않았다.

```cpp
// ReTxTimeout, RTO
// before
      SendProbe (pathId);
      SendProbe (pathId);
// after
      if (m_pathFailover && m_socketState == OPEN && HasOtherPath (pathId))
        {
          FailOver (pathId);
          return;
        }
      SendProbe (pathId);
      SendProbe (pathId);

// GetActiveSubflows: 스케줄러가 보는 경로 목록
// before
    if (m_subflows[i]->m_subflowState == MpQuicSubFlow::Active){
// after
    if (m_subflows[i]->m_subflowState == MpQuicSubFlow::Active && !m_subflows[i]->m_tcb->m_pathFailed){
```

- `FailOver`: 미확인 데이터를 공용 대기열 앞으로 옮기고, 끊긴 경로의 cwnd를 최소값으로 줄인 뒤 확인용 패킷을 보낸다.
- `KeepAsProbe`, `DropProbes`: 확인용 패킷의 표시와 삭제. 확인용 패킷만 남으면 연결을 닫을 수 있다.
- 속성 `PathFailover`(기본 켜짐). 끄려면 `--ns3::QuicSocketBase::PathFailover=false`

### 구현 중 고친 문제
처음에는 확인용 패킷의 ACK가 와야 복구로 보았다. 복구 직후 그보다 큰 번호의 ACK 전용 패킷이 먼저 확인되면 확인용 패킷을 손실로 판단해 `ssthresh`가 최소값으로 떨어졌고, P0의 cwnd가 거의 크지 못했다. 끊긴 뒤에 보낸 번호가 하나라도 확인되면 복구로 보도록 바꿨다.

wifi5g `ho_blackout` MinRTT seed 1, 복구 직후 P0의 cwnd: 0.2초 뒤 약 3 KB → 20 KB.

## 검증
- 단위 시험 `mp-quic-recovery`: 끊긴 경로의 데이터가 순서대로 다른 경로로 나가고, 확인용 패킷은 다시 보내지 않는다
- 속성을 끄고 돌린 6개 조건이 #43 결과와 같다(완료 시각, 앱 수신량, 경로별 수신량, p95 지연)
- seed 1, 56회 비교(#43 → #67): 완료 42 → **56**

| 시나리오 | 완료 | 완료 시간 |
|---|---|---|
| 정상 | 14 → 14 | 14회 모두 같다 |
| `ho_fade` | 14 → 14 | 차이 0.8초 이내 |
| `ho_blackout` | 14 → 14 | 12회 빨라짐, 2회 느려짐 |
| `ho_mbb_emul` | **0 → 14** | wifi5g 23~24초, drone 40~41초 |

`ho_blackout`의 앱 수신 멈춤 시간(`stall_dur_s`, 7종 중앙값)

| 프로파일 | #43 | #67 |
|---|---|---|
| wifi5g | 3.0초 | 0.4초 |
| drone | 3.0초 | 0.6초 |

## 알아 둘 점
- **느려진 2회:** wifi5g `ho_blackout`의 MinRTT(11.9 → 13.8초)와 Peekaboo(11.6 → 13.9초). seed 1개라 원인은 단정하지 않는다.
- **drone H3이 오래 걸리는 이유:** 끊긴 뒤 P1이 12 Mbps 링크에서 1~5 Mbps만 낸다(RR). OLIA의 cwnd 증가가 느린 것으로 보인다(#61).
- **판단이 늦을 수 있다:** RTO는 RTT에 따라 길어진다. drone H3 RR은 끊긴 지 약 1.5초 뒤에 판단했다. 끊기기 전 1초 동안 0.5 Mbps, 120 ms로 약해져 RTT가 커져 있었다.
- **정상 경로도 RTO가 울리면 잠시 빠진다.** drone H3 RR에서 1 Mbps, 100 ms였던 P1이 0.24초 동안 빠졌다가 돌아왔다.
- **확인용 패킷은 연결이 닫힐 때까지 계속 나간다.** 간격은 2배씩 늘고 최대 60초다. 유휴 시간 제한으로 연결이 닫히지 않는다.
