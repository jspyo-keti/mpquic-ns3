# #50 불필요한 MP_ACK (버그 8번, 15번)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/15-50/`, `results/20261223_fix/diag-50/`(wifi5g 정상)
- `11-50a/`, `12-50b/`는 OLIA(#61, #48)를 고치기 전에 돌린 결과다. 최종 비교에는 쓰지 않는다.

## 문제
1. **ACK에도 ACK를 보냈다(8번).** ACK만 담은 패킷인지 볼 때 일반 ACK만 확인해, MP_ACK만 담은 패킷에도 답했다. RFC 9000 13.2.1절 위반이다.
2. **새로 받은 것이 없어도 데이터 패킷에 MP_ACK를 붙였다(15번).** 받은 번호 목록이 비지 않아 조건이 항상 참이었다.

## 수정
`quic-l5-protocol.cc` `DispatchRecv`

```cpp
// before
      if (!sub.IsAck ())
// after
      if (!sub.IsAck () && !sub.IsMpAck ())
```

`quic-socket-base.cc` `SendDataPacket`

```cpp
// before
  if (withAck && !m_subflows[pathId]->m_receivedPacketNumbers.empty ())
    {
      p->AddAtEnd (OnSendingAckFrame (pathId));
    }
// after
  if (withAck && m_subflows[pathId]->m_numPacketsReceivedSinceLastAckSent > 0
      && !m_subflows[pathId]->m_receivedPacketNumbers.empty ())
    {
      p->AddAtEnd (OnSendingAckFrame (pathId));
      m_subflows[pathId]->m_delAckEvent.Cancel ();
      m_subflows[pathId]->m_sendAckEvent.Cancel ();
      m_subflows[pathId]->m_queue_ack = false;
      m_subflows[pathId]->m_numPacketsReceivedSinceLastAckSent = 0;
    }
```

데이터에 ACK를 붙였으면 보내려고 기다리던 ACK는 취소한다.

## 검증
클라이언트가 보낸 수(wifi5g 정상, RR, seed 1, 5 MB)

| 항목 | #48 | #50 |
|---|---|---|
| 데이터 패킷 | 3,479 | 3,482 |
| 붙이거나 보낸 MP_ACK 프레임 | 3,967 | **206** |
| ACK만 담은 패킷 | 488 | **13** |

- seed 1, 56회 비교(#48 → #50): 완료 56 → 56
- 완료 시간: 1% 넘게 느려진 것 38회, 빨라진 것 7회. 비율의 중앙값은 1.019(약 2% 느려짐). 가장 큰 차이는 drone `ho_mbb_emul` RR의 37.1 → 40.6초다

## 느려진 이유
코드는 ACK 하나에 패킷이 몇 개 확인됐든 cwnd를 한 패킷분만 늘린다(`OnAckReceived`의 `m_inCCAvoid`, `61-olia-alpha.md`의 "알아 둘 점"). 불필요한 ACK가 사라지면서 cwnd를 늘리는 횟수도 줄었다.

| RR, seed 1 | #48 | #50 |
|---|---|---|
| wifi5g 정상: cwnd를 늘린 ACK 수 | 6,087 | 5,304 |
| drone `ho_mbb_emul`: cwnd를 늘린 ACK 수 | 5,070 | 4,462 |

느려진 방향과 맞지만, 이 계산을 고쳐서 확인한 것은 아니다.

## 순서를 바꾼 이유
#61, #48을 고치기 전에 #50을 넣으면 wifi5g 정상에서 3회가 끝나지 않았다(56 → 53). 같은 조건을 NewReno로 돌리면 문제가 없었다(12회 모두 7.9~8.4초). OLIA를 먼저 고친 뒤에는 56회 모두 완료된다.
