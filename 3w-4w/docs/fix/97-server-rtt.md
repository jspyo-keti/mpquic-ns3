# #97 서버가 RTT를 재지 못함

- 상태: 완료(2026-12-30). #92와 함께 머지. 완료 시간 비교는 `92-initial-rtt.md`에 있다

## 문제
받기만 하는 서버는 RTT를 한 번도 재지 못했다. RTT는 `ackedBytes > 0`일 때만 갱신되는데, 이 값(`BytesInFlight`의 차이)은 stream 0을 뺀다. 서버는 stream 0의 `MAX_DATA`만 보내므로 항상 0이다. 그래서 서버의 타이머는 실제 RTT를 따르지 않았다.

RFC 9002 5.1절: 가장 큰 번호의 패킷이 새로 확인됐고 그중 ACK를 요구하는 패킷이 있으면 RTT 표본을 만든다. `MAX_DATA`는 ACK를 요구하는 프레임이다.

## 수정
`quic-socket-base.cc` `OnReceivedAckFrame`. RTT만 갱신하고 혼잡 창은 바꾸지 않는다. `UpdateRtt`를 소켓에서 부를 수 있게 `quic-congestion-ops.h`에서 public으로 옮겼다.

```cpp
// after: if (ackedBytes > 0) { ... } 다음에 추가
  else if (!m_quicCongestionControlLegacy && !ackedPackets.empty ()
           && ackedPackets.at (0)->m_packetNumber.GetValue () == largestAcknowledged)
    {
      Ptr<QuicSocketState> tcb = m_subflows[pathId]->m_tcb;
      tcb->m_lastRtt = Now () - ackedPackets.at (0)->m_lastSent;
      DynamicCast<QuicCongestionOps> (m_congestionControl)->UpdateRtt (tcb, tcb->m_lastRtt, MicroSeconds (sub.GetAckDelay ()));
      m_lastRtt = tcb->m_lastRtt;
    }
```

## 검증
- 단위 시험 `mp-quic-recovery`의 `RttOfReceiverTestCase`. 수정을 끄면 실패한다
- 난수 20개 × 시나리오 10개(EAT) 모두 완료

직접 바뀐 값: 서버 P0의 타이머 설정 중 RTT 표본이 없던 횟수와 평균 SRTT(EAT, 3회의 중앙값)

| 시나리오 | 표본 없음: 전 → 후 | 서버 SRTT: 전 → 후 | 클라이언트 SRTT |
|---|---|---|---|
| wifi5g `none` | 900/900 → 3/903 | 없음 → 28.5 ms | 25.7 ms |
| wifi5g `ho_fade` | 881/881 → 3/975 | 없음 → 46.0 ms | 27.5 ms |
| drone `none` | 634/634 → 3/655 | 없음 → 23.1 ms | 31.9 ms |
| drone `ho_fade` | 505/505 → 3/543 | 없음 → 27.4 ms | 32.8 ms |

SRTT는 타이머를 설정한 시점들의 평균이다. 서버와 클라이언트는 설정하는 시점이 달라 값이 꼭 같지는 않다.

## 알아 둘 점
- #92만 넣은 것과 비교하면 완료 시간의 차이는 중앙값 1% 이내다(`ho_fade` -0.8%, 나머지 -0.3 ~ 0%).
- ACK 지연은 µs로 보내는데 `OnAckReceived`는 ns로 읽는다. 새 코드는 µs로 읽는다. 기존 부분은 고치지 않았다.
