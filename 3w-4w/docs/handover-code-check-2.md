# 사전 점검 ② 타임아웃 재전송 경로

과업지시서 확인 포인트: 타임아웃 재전송이 손실 경로에만 일어나는지, 다른 활성 경로로 옮겨 가는지 (논문 3.6절 "손실이 감지된 경로로만 재전송").

기준 코드: 브랜치 `feat/w3-w4-handover` (`72f820d`). 파일은 `src/quic/model/` 아래.

## 결론

- 손실 감지·재전송·TLP·RTO가 모두 `pathId` 하나에 묶여 있고, **손실이 난 경로로만** 다시 보낸다. 다른 경로로 옮기는 분기는 없다. 논문 3.6절 설명과 같다.
- 손실 판정은 **그 경로로 돌아온 ACK**가 있어야 일어난다(기본 설정에서 시간 기반 판정은 꺼져 있다). 경로가 완전히 끊기면 그 경로의 잃은 패킷은 손실 판정도 재전송도 되지 않은 채 남는다.
- 타이머 계산에 원래 의도와 다른 부분이 있다(고치지 않고 기록): RTO 백오프가 XOR(`2 ^ n`)로 되어 있고, TLP 식의 `3 / 2`, `kTimeReorderingFraction`의 `9 / 8`, SRTT·RTTVAR 갱신식의 `7 / 8`·`1 / 8`·`3 / 4`·`1 / 4`가 정수 나눗셈이다. 그래서 SRTT가 최근 RTT 표본과 0을 번갈아 가지고, TLP·RTO 대기 시간도 그에 따라 흔들린다.
- 경로가 완전히 끊기면 TLP 2번 뒤 RTO로 넘어가지 못하고 타이머가 멈출 수 있다(급단절 절 참고, 코드상 추정).

## 1. 경로별 상태

경로마다 `MpQuicSubFlow`가 있고, 그 안의 `m_tcb`(`QuicSocketState`)에 타이머와 카운터가 따로 있다.

```cpp
// src/quic/model/quic-socket-base.h
84    EventId m_lossDetectionAlarm;            //!< Multi-modal alarm used for loss detection.
87    uint32_t m_tlpCount;                     /**< The number of times a tail loss probe has been sent without
89    uint32_t m_rtoCount;                      //!< The number of times an rto has been sent without receiving an ack.
```

보낸 패킷 목록도 경로마다 따로다.

```cpp
// src/quic/model/quic-socket-tx-buffer.h
396    std::vector<QuicTxPacketList> m_subflowSentList;
397    std::vector<uint32_t> m_sentSizeList;                       //!< Size of all data in the sent list
```

## 2. ACK로 손실을 찾고 재전송

경로 k로 MP_ACK가 오면 (`quic-socket-base.cc`):

```cpp
2257  QuicSocketBase::OnReceivedAckFrame (QuicSubheader &sub)
...
2263    uint8_t pathId = sub.GetPathId();
...
2286    std::vector<Ptr<QuicSocketTxItem> > ackedPackets = m_txBuffer->OnAckUpdate (
2287      m_subflows[pathId]->m_tcb, largestAcknowledged, additionalAckBlocks, gaps, pathId);
...
2335    std::vector<Ptr<QuicSocketTxItem> > lostPackets = m_txBuffer->DetectLostPackets (pathId);
...
2346    if (!lostPackets.empty ())
2347      {
...
2368        DoRetransmit (lostPackets,pathId);
2369      }
```

손실 표시는 `OnAckUpdate`가 한다. 그 경로의 sent list에서, ACK된 가장 큰 번호보다 3개 이상 앞선 미확인 패킷을 잃은 것으로 본다. 번호는 경로별 패킷 번호이고(ACK만 담은 패킷도 번호를 쓴다), 하나가 손실로 판정되면 그보다 앞의 미확인 패킷도 거리와 관계없이 모두 손실로 표시한다(468~476줄). 이 판정은 ACK된 가장 큰 번호의 패킷이 그 경로 sent list에 남아 있을 때만 돈다(480~485줄) (`quic-socket-tx-buffer.cc`):

```cpp
486            else if (outstanding && !(*sent_it)->m_sacked)
487              {
488                //ACK-based detection
489                if (largestAcknowledged - (*sent_it)->m_packetNumber.GetValue ()
490                    >= tcbd->m_kReorderingThreshold)
491                  {
492                    (*sent_it)->m_lost = true;
```

재전송 (`quic-socket-base.cc`):

```cpp
1464  QuicSocketBase::DoRetransmit (std::vector<Ptr<QuicSocketTxItem> > lostPackets, uint8_t pathId)
1465  {
1468    SequenceNumber32 next = ++m_subflows[pathId]->m_tcb->m_nextTxSequence;
1469    uint32_t toRetx = m_txBuffer->Retransmission (next, pathId);
...
1483    SendDataPacket (next, toRetx, m_connected,pathId);
1484  }
```

`Retransmission`은 경로 k의 sent list에서 잃은 패킷만 꺼내 송신 버퍼 맨 앞에 다시 넣는다 (`quic-socket-tx-buffer.cc`):

```cpp
556  uint32_t QuicSocketTxBuffer::Retransmission (SequenceNumber32 packetNumber, uint8_t pathId)
...
562    for (auto sent_it = m_subflowSentList[pathId].rbegin (); sent_it != m_subflowSentList[pathId].rend ();
...
566        if (item->m_lost)
...
579            retx->m_retrans = true;
...
591                m_scheduler->Add (retx, true);
```

- `m_scheduler->Add(retx, true)`는 스트림 송신 큐(`QuicSocketTxScheduler`) 맨 앞에 넣는다(우선순위 −1). 그리고 바로 `SendDataPacket(..., pathId)`가 그 데이터를 **경로 k로** 보낸다.
- `SendDataPacket`은 cwnd를 확인하지 않는다(1267줄 `maxSize = min(cWnd, …)`이 주석 처리됨). 재전송은 창이 차 있어도 나간다.
- `SendDataPacket(next, toRetx, …)`의 크기는 잃은 데이터 전체(`toRetx`)이고 MSS로 자르지 않는다. 보통은 잃은 데이터가 모두 경로 k로 한 패킷에 나간다.
- 예외적으로 스트림 0 프레임이 대기 중이거나(1283~1293줄, 이 분기를 먼저 검사함) draining 중이라 바로 반환하면(1269~1279줄) 재전송 데이터가 큐에 남는다. 이 데이터는 다음 `SendPendingData`에서 스케줄러가 고른 경로로 나갈 수 있다. 다른 경로로 옮겨 가는 것은 이 경우뿐이다(코드상 가능성, 실행 확인 안 함).

## 3. 타이머: 조기 재전송 / TLP / RTO

```cpp
1395  QuicSocketBase::SetReTxTimeout (uint8_t pathId)
...
1408    if (m_subflows[pathId]->m_tcb->m_kUsingTimeLossDetection)
1409      {
1410        m_subflows[pathId]->m_tcb->m_lossTime = Simulator::Now () + m_subflows[pathId]->m_tcb->m_kTimeReorderingFraction * m_subflows[pathId]->m_tcb->m_smoothedRtt;
1411      }
...
1432    else if (m_subflows[pathId]->m_tcb->m_lossTime != Seconds (0))
1433      {
1434        NS_LOG_INFO ("Early retransmit timer");
...
1437        m_subflows[pathId]->m_tcb->m_alarmType = 1;
1438      }
1439    else if (m_subflows[pathId]->m_tcb->m_tlpCount < m_subflows[pathId]->m_tcb->m_kMaxTLPs)
1440      {
1443        alarmDuration = std::max ((3 / 2) * m_subflows[pathId]->m_tcb->m_smoothedRtt + m_subflows[pathId]->m_tcb->m_maxAckDelay,
1444                                  m_subflows[pathId]->m_tcb->m_kMinTLPTimeout);
1445        m_subflows[pathId]->m_tcb->m_alarmType = 2;
1446      }
1447    else
1448      {
1449        NS_LOG_LOGIC ("RTO");
1450        alarmDuration = m_subflows[pathId]->m_tcb->m_smoothedRtt + 4 * m_subflows[pathId]->m_tcb->m_rttVar
1451                      + m_subflows[pathId]->m_tcb->m_maxAckDelay;
1452        alarmDuration = std::max (alarmDuration, m_subflows[pathId]->m_tcb->m_kMinRTOTimeout);
1453        alarmDuration = alarmDuration * (2 ^ m_subflows[pathId]->m_tcb->m_rtoCount);
1454        m_subflows[pathId]->m_tcb->m_alarmType = 3;
1455      }
...
1459    m_subflows[pathId]->m_tcb->m_lossDetectionAlarm = Simulator::Schedule (alarmDuration, &QuicSocketBase::ReTxTimeout, this, pathId);
```

타이머가 울리면 (`ReTxTimeout(pathId)`):

```cpp
1505    else if (m_subflows[pathId]->m_tcb->m_alarmType == 1 && m_subflows[pathId]->m_tcb->m_lossTime != Seconds (0))
1506      {
1507        std::vector<Ptr<QuicSocketTxItem> > lostPackets = m_txBuffer->DetectLostPackets (pathId);
...
1531        DoRetransmit (lostPackets, pathId);
1532      }
1533    else if (m_subflows[pathId]->m_tcb->m_alarmType == 2 && m_subflows[pathId]->m_tcb->m_tlpCount < m_subflows[pathId]->m_tcb->m_kMaxTLPs)
1534      {
1535        // Tail Loss Probe. Send one new data packet, do not retransmit - IETF Draft QUIC Recovery, Sec. 4.3.2
...
1542        SendDataPacket (next, s, m_connected,pathId);
1543        m_subflows[pathId]->m_tcb->m_tlpCount++;
1544      }
1545    else if (m_subflows[pathId]->m_tcb->m_alarmType == 3)
1546      {
...
1552        // RTO. Send two new data packets, do not retransmit - IETF Draft QUIC Recovery, Sec. 4.3.3
...
1560        SendDataPacket (next, s, m_connected,pathId);
...
1568        SendDataPacket (next, s, m_connected,pathId);
1570        m_subflows[pathId]->m_tcb->m_rtoCount++;
1571      }
```

- 세 갈래 모두 **같은 `pathId`로** 보낸다.
- TLP·RTO는 잃은 패킷을 다시 보내지 않고 송신 큐 맨 앞의 데이터를 1개·2개 보낸다(IETF draft 방식). 보통은 새 데이터이고, 큐에 재전송 항목이 남아 있으면 그것이 먼저 나간다. 잃은 패킷의 재전송은 그 경로에 ACK가 다시 와서 `OnAckUpdate`/`ResetSentList`(2307줄)가 손실 표시를 한 뒤에야 일어난다.
- 패킷 크기: TLP는 `min(ConnectionWindow, MSS)`(1538줄, 흐름 제어 창만 봄)라 보통 데이터가 실린다. RTO는 `min(AvailableWindow, MSS)`(1555·1563줄)라 cwnd가 차 있으면 0바이트가 된다. 이때는 ACK 전용 패킷이 되고(`isAckOnly`, 1321줄), ACK 전용 패킷은 타이머를 다시 걸지 않는다(1386~1389줄).
- 기본값 (`quic-socket-base.cc` 348~388줄 `QuicSocketState` 속성, 416~430줄 생성자): `kMaxTLPs` 2, `kReorderingThreshold` 3, `kUsingTimeLossDetection` false, `kMinTLPTimeout` 10 ms, `kMinRTOTimeout` 200 ms. `m_maxAckDelay`는 갱신 코드가 주석 처리되어(`mp-quic-congestion-ops.cc` 159줄, `quic-congestion-ops.cc` 155줄) 항상 0이다. 시간 기반 판정이 꺼져 있어 `m_lossTime`이 설정되지 않으므로, **기본 설정에서 alarmType 1(조기 재전송)은 쓰이지 않는다**.

## 4. 원래 의도와 다른 계산 (고치지 않음, 기록만)

| 위치 | 코드 | 실제 동작 |
|---|---|---|
| 1453줄 RTO 백오프 | `alarmDuration * (2 ^ m_rtoCount)` | C++에서 `^`는 XOR. `m_rtoCount` 0, 1, 2, 3 → 2, 3, 0, 1배. 지수 증가가 아니다. RTO 처리 중 패킷을 보내며 타이머를 다시 거는 것이 `m_rtoCount++`(1570줄)보다 먼저라서, 실제 RTO 간격은 ×2, ×2, ×3, ×0, ×1 순이고 **네 번째 RTO가 즉시** 울린다 |
| 1429줄 핸드셰이크 | `alarmDuration * (2 ^ m_handshakeCount)` | 같은 XOR |
| 1443줄 TLP | `(3 / 2) * m_smoothedRtt` | 정수 나눗셈이라 `1 * SRTT` |
| 177·419줄 | `kTimeReorderingFraction` 기본값 `9 / 8` | 정수 나눗셈이라 1.0 (시간 기반 판정이 꺼져 있어 지금은 영향 없음) |
| `mp-quic-congestion-ops.cc` 174~175줄, `quic-congestion-ops.cc` 170~171줄 SRTT·RTTVAR 갱신 | `3 / 4 * m_rttVar + 1 / 4 * rttVarSample`, `7 / 8 * m_smoothedRtt + 1 / 8 * latestRtt` | 계수가 모두 정수 나눗셈이라 0. 두 번째 표본에서 SRTT·RTTVAR가 0이 되고, 다음 표본에서 SRTT = 최근 표본, RTTVAR = 표본/2로 다시 초기화된다(번갈아 반복). SRTT가 0일 때 TLP는 10 ms(`kMinTLPTimeout`), RTO 기본값은 200 ms(`kMinRTOTimeout`)가 된다. 연구실 스케줄러 5·6번은 이 때문에 자체 EWMA를 쓴다(`mp-quic-scheduler.cc` 347~350줄 주석) |

1~2주차 실험은 모두 이 동작 그대로 돌았다. 기준선과 비교하려면 이 계산을 그대로 둬야 한다.

## 급단절에서 예상되는 흐름 (코드 경로상의 추정, 실행 확인 필요)

경로 k가 양방향으로 끊기면:

1. 경로 k로 ACK가 오지 않아 `OnAckUpdate`가 불리지 않고, 경로 k의 미확인 패킷에 손실 표시가 붙지 않는다.
2. 타이머는 TLP를 2번 보낸다(경로 k로 보내므로 그 데이터도 사라진다). 그런데 `m_tlpCount++`(1543줄)가 TLP 패킷을 보내며 타이머를 다시 거는 것(1542 → 1388줄)보다 뒤라서, 두 번째 TLP 뒤에 걸리는 타이머도 TLP 타이머(alarmType 2)가 된다. 세 번째로 울릴 때는 `m_tlpCount`가 2라 TLP 조건이 거짓이고 alarmType이 3도 아니어서 **아무것도 보내지 않고 타이머도 다시 걸지 않는다**. 경로 k로 다른 패킷이 나가거나 경로 k의 ACK가 와야 RTO 타이머가 걸린다. 완전 단절에서는 cwnd가 차 있고 ACK도 없으므로 RTO에 도달하지 못할 수 있다.
   RTO에 도달하더라도 간격은 XOR 때문에 ×2, ×2, ×3, ×0, ×1로 불규칙하고, cwnd가 차 있으면 RTO 패킷이 0바이트(ACK 전용)라 타이머가 다시 걸리지 않는다.
3. 경로 k의 sent list에 묶인 데이터는 경로 k가 복구되어 ACK가 다시 올 때까지 재전송되지 않는다. 수신 측은 그 구간이 비어 순서 대기(HoL)가 생기고, 다른 경로로 온 데이터도 앱에 넘기지 못한다.

이전 작업에서 seed 1로 관찰한 내용(원인 미확인): 데이터 방향 손실을 1로 두면 약 0.8초 뒤부터 그 경로로 보내지 않았고 복구 뒤에도 다시 쓰지 않았다. 2경로 중 하나가 끊기면 120초 안에 끝나지 않았다. 이 문서의 흐름과 맞는지는 실행해서 확인해야 한다. "그 경로로 보내지 않고 복구 뒤에도 다시 쓰지 않음"은 2번의 타이머 정지(RTO 미도달)와 맞아떨어지는 관찰이다.

## 세미나 안건

- 급단절 길이(0.5 / 2 / 4초)별 stall 측정 전, 위 흐름을 실행으로 확인 (재현 명령·로그 기록).
- 손실 경로에만 재전송·XOR 백오프를 시뮬레이터 제약으로 둘지, 고칠지 (고치면 1~2주차 기준선과 비교 불가).
