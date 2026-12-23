# #57 손실된 데이터를 패킷 하나로 재전송 (버그 17번)

- 상태: 완료(2026-12-23)
- 비교 결과: `results/20261223_fix/04-57/`

## 문제
`DoRetransmit`이 손실된 바이트의 합을 패킷 최대 크기로 넘겨, 여러 개를 잃으면 7,310 B짜리 패킷 하나로 보냈다. IP 조각이 여러 개라 하나만 잃어도 전부 다시 잃는다.

## 수정
`quic-socket-base.cc` `DoRetransmit`

```cpp
// before
  SendDataPacket (next, toRetx, m_connected,pathId);

// after
  uint32_t s = std::min (toRetx, GetSegSize ());
  while (true)
    {
      uint32_t sent = SendDataPacket (next, s, m_connected, pathId);
      if (sent == 0 || sent >= toRetx)
        {
          break;
        }
      toRetx -= sent;
      s = GetSegSize ();
      next = ++m_subflows[pathId]->m_tcb->m_nextTxSequence;
    }
```

**이슈의 수정안과 다른 점:** 이슈에는 "나머지는 `SendPendingData`가 보내게 한다"고 적었다. 그렇게 하면 손실된 데이터가 다른 경로로 나갈 수 있어 스케줄러 비교의 전제("재전송은 잃은 경로로")가 바뀐다. 그래서 지금처럼 모두 바로 보내되 크기만 나눴다. cwnd를 따르지 않는 것도 전과 같다.

## 검증
- 이슈의 명령: 1,600 B를 넘는 패킷 2개(최대 7,310 B) → 0개(최대 1,476 B). drone `ho_fade` RR seed 1도 2개(7,311 B) → 0개(1,478 B)
- seed 1, 56회 비교(#45 → #57): 완료 17 → 18, 멈춤 39 → 38. 39회는 완전히 같다
- 단위 시험은 없다. 소켓과 노드가 함께 필요해 로그로 확인했다
