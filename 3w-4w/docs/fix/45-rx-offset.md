# #45 스트림 수신 버퍼의 데이터 유실 (버그 16번)

- 상태: 완료(2026-12-23)
- 비교 결과: `results/20261223_fix/03-45/`

## 문제
재전송된 조각의 경계가 처음과 다르면 이미 앱에 넘긴 조각이 수신 버퍼 앞에 남는다. 꺼내는 함수가 순서 번호를 보지 않고 맨 앞부터 꺼내서, 새 데이터 대신 이 조각이 앱에 넘어가고 새 데이터는 유실됐다.

## 수정

`quic-stream-rx-buffer.cc`: 순서 번호부터 이어지는 데이터만 꺼내는 함수를 추가했다.

```cpp
Ptr<Packet>
QuicStreamRxBuffer::ExtractFrom (uint64_t offset)
  while (it != m_streamRecvList.end () && (*it)->m_offset <= offset)
      ...
      if (end > offset)
        {
          item->m_packet->RemoveAtStart (offset - item->m_offset);     // part already delivered
          outPkt->AddAtEnd (item->m_packet);
          offset = end;
        }                                                              // else: 이미 넘긴 조각은 버림
```

`quic-stream-base.cc` `Recv`

```cpp
// before
          std::pair<uint64_t, uint64_t> offSetLength = m_rxBuffer->GetDeliverable (m_recvSize);
          ...
              Ptr<Packet> payload = m_rxBuffer->Extract (offSetLength.second);
              m_recvSize += offSetLength.second;                 // 요청한 크기를 더함
// after
          Ptr<Packet> payload = m_rxBuffer->ExtractFrom (m_recvSize);
          if (payload)
            {
              m_recvSize += payload->GetSize ();                 // 실제로 꺼낸 크기를 더함
```

- 막 도착한 조각의 앞부분이 이미 받은 범위면 그 부분을 잘라 내고 이어 붙인다. 전에는 통째로 버퍼에 남았다.
- 전부 이미 받은 조각은 버퍼에 넣지 않고 버린다.
- 버퍼 `Add`: 시작이 같고 더 긴 조각이 오면 긴 것으로 바꾼다. 마지막(FIN) 조각의 크기도 버퍼 크기에 더한다.

## 검증
- 시험 `quic-rx-buffer`에 겹치는 조각 경우를 추가했다(바이트 내용까지 비교). 함수가 새로 생긴 것이라 수정 전 코드에는 이 시험을 돌릴 수 없다.
- 앱이 받은 바이트와 스트림이 진행한 바이트를 비교(H3, seed 1, 20초)

| 조건 | 수정 전 유실 | 수정 후 유실 |
|---|---|---|
| wifi5g RR | 90,985 B | 0 |
| wifi5g EAT | 101,091 B | 0 |
| wifi5g MinRTT-multi | 111,185 B | 0 |
| drone RR | 43,320 B | 0 |

- 이슈의 재현 명령(wifi5g `ho_fade` BLEST seed 2)은 #41 이후 겹치는 조각이 생기지 않아 전후가 같다.

seed 1, 56회 비교(#44 → #45): 종료 유형은 모두 같다. H3 9회의 수신량만 달라졌고 47회는 완전히 같다.

## 영향이 생각보다 컸다
이슈에는 "280회 중 1회"로 적었다. 그것은 조기 종료로 **드러난** 횟수였다. H3은 전송이 먼저 멈춰 유실이 보이지 않았을 뿐이다. 타이머(#42)만 고쳤다면 H3은 데이터가 모자란 채 끝났을 것이다.
