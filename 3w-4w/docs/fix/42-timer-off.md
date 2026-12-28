# #42 단절 뒤 타이머가 꺼져 경로가 복구되지 않음 (버그 6번)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/07-42/`

## 문제
TLP 횟수를 보낸 뒤에 올려 세 번째 타이머가 아무 일도 하지 않고 끝났다. RTO에 도달하지 못하고 타이머가 꺼져, 링크가 복구돼도 그 경로가 다시 움직이지 않았다.

이슈에 적은 수정(횟수를 먼저 올리기)만으로는 부족했다. RTO가 cwnd에 막혀 빈 패킷을 보냈고, 빈 패킷은 타이머를 다시 걸지 않았다.

## 수정
`quic-socket-base.{h,cc}`, `quic-socket-tx-buffer.{h,cc}`

1. TLP와 RTO의 횟수를 보내기 전에 올리고, 보낸 뒤 타이머를 다시 건다.
2. 탐색 패킷을 새 함수 `SendProbe`로 보낸다. cwnd로 막지 않고(RFC 9002 7.5절), 새 데이터가 없으면 확인받지 못한 가장 오래된 데이터를 다시 보낸다(6.2.4절).
3. 경로마다 타이머를 하나만 둔다. 보낼 데이터나 확인받지 못한 데이터가 있으면 끄지 않는다.
4. RTO 뒤 첫 ACK의 처리(남은 패킷을 손실로 표시)를 한 번만 한다.

```cpp
// before
      SendDataPacket (next, s, m_connected,pathId);      // RTO: s가 0이 될 수 있다
      ...
      m_subflows[pathId]->m_tcb->m_rtoCount++;
// after
      m_subflows[pathId]->m_tcb->m_rtoCount++;
      SendProbe (pathId);
      SendProbe (pathId);
      SetReTxTimeout (pathId);
```

## 검증
drone `ho_blackout` RR seed 1. 단절은 시뮬레이션 시각 3~5초.

| | 타이머 (단절 뒤) | 앱 수신 |
|---|---|---|
| 수정 전(#47) | TLP뿐이고 RTO 없음 | 4,388,762 B에서 멈춤 |
| 수정 후 | RTO 동작 | 20,000,000 B 완료 |

#43까지 고친 코드에서는 RTO가 3.242, 3.642, 4.442, 6.042초에 울려 간격이 0.4, 0.8, 1.6초로 2배씩 늘어난다.

seed 1, 56회 비교(#47 → #42): 완료 13 → 30

| 시나리오 | 완료 |
|---|---|
| 정상 | 10 → 13 |
| `ho_fade` | 3 → 9 |
| `ho_blackout` | 0 → 8 |
| `ho_mbb_emul` | 0 → 0 |

`ho_mbb_emul`은 끊긴 P0의 데이터를 P1로 다시 보내는 기능이 없어 끝나지 않는다. 다만 타이머는 이제 계속 돈다. `SendProbe`의 단위 시험은 없다. 소켓과 노드가 함께 필요해 로그로 확인했다.
