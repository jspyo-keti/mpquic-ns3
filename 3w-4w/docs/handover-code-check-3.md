# 사전 점검 ③ MP_ACK 반환 경로

과업지시서 확인 포인트: 논문 3.8절 기준 MP_ACK는 받은 경로로만 돌아간다. 급단절 때 역방향 ACK가 사라지면 상대 경로 전송과 전체 완료 시간에 어떤 정체가 생기는지 코드 경로를 확인한다.

기준 코드: 브랜치 `feat/w3-w4-handover` (`72f820d`). 파일은 `src/quic/model/` 아래.

## 결론

- 경로 k로 받은 패킷의 ACK는 **경로 k로만** 돌아간다. 받는 쪽은 경로마다 받은 패킷 번호를 따로 모으고, ACK 프레임과 헤더에 그 경로 번호를 넣어 그 경로의 UDP 소켓으로 보낸다. 논문 3.8절과 같다.
- 보내는 쪽은 MP_ACK에 적힌 경로의 상태(sent list, cwnd, RTT, 손실 판정)만 갱신한다. 다른 경로로 온 ACK가 경로 k의 상태를 대신 갱신하는 경로는 없다.
- 순서가 어긋난 패킷을 받았을 때 즉시 ACK를 보내는 기능은 비어 있다(`HasReceivedMissing()`이 항상 `false`).
- 급단절에서 경로 k의 ACK가 끊기면 ACK로 일어나는 경로 k의 손실 판정·재전송·cwnd 갱신이 멈춘다. 경로 k의 타이머(TLP/RTO)만 경로 k로 패킷을 보낸다(② 문서와 연결). 그 경로에 묶인 데이터 때문에 수신 쪽에서 순서 대기가 생길 수 있다(코드 경로상의 추정, 실행 확인 필요).

## 1. 받는 쪽: 경로별로 받은 번호를 모음

```cpp
// src/quic/model/quic-socket-base.cc  ReceivedData
2656    uint8_t pathId = quicHeader.GetPathId();
2657    m_currentPathId = pathId;
...
2820    else if (quicHeader.IsShort () and m_socketState == OPEN)
2821      {
...
2827        m_subflows[pathId]->m_receivedPacketNumbers.push_back (quicHeader.GetPacketNumber ());
2828        onlyAckFrames = m_quicl5->DispatchRecv (p, address);
2830      }
...
2843    if (onlyAckFrames == 1 && !unsupportedVersion)
2844      {
2845        m_lastReceived = Simulator::Now ();
2847        MaybeQueueAck (pathId);
2848      }
```

- 받은 패킷 헤더의 경로 번호로 `m_subflows[pathId]`를 골라, 그 경로의 `m_receivedPacketNumbers`에만 넣는다.
- `DispatchRecv`는 ACK만 담은 패킷이면 0을 돌려줘 `MaybeQueueAck`를 건너뛰게 되어 있다. 그런데 ACK 여부를 `IsAck()`(프레임 종류가 ACK일 때만 참, `quic-subheader.cc` 1425~1428줄)로만 판단한다(`quic-l5-protocol.cc` 259줄). 이 코드가 보내는 ACK는 모두 MP_ACK라서, **MP_ACK만 담은 패킷도 ACK 대상이 되고** 3개·25 ms 계산에도 들어간다(ACK에 대한 ACK가 오간다). 자세한 내용은 아래 "ACK에 대한 ACK" 절.

### ACK에 대한 ACK (규약 위반, 고치지 않고 기록)

규약: RFC 9000 §13.2.1 — ACK 프레임만 담은 패킷은 non-ack-eliciting이고, non-ack-eliciting 패킷에 대한 응답으로 non-ack-eliciting 패킷을 보내면 안 된다(MUST NOT). Multipath QUIC의 경로별 ACK 프레임도 마찬가지다. 원래 ns-3 QUIC 모듈은 아래 검사로 이 규칙을 지킨다.

```cpp
// src/quic/model/quic-l5-protocol.cc  DispatchRecv
252    bool onlyAckFrames = true;
...
258        // check if this is an ack frame
259        if (!sub.IsAck ())
260          {
261            onlyAckFrames = false;
262          }
...
301    // trigger ACK TX if the received packet was not ACK-only
302    return !onlyAckFrames;
```

```cpp
// src/quic/model/quic-subheader.cc
1425  QuicSubheader::IsAck () const
1426  {
1427    return m_frameType == ACK;
1428  }
```

- 멀티패스를 넣으면서 ACK는 모두 `CreateMpAck`(MP_ACK, 2234줄)로 바뀌었는데 이 검사는 그대로다. `IsMpAck()`(1653줄)는 정의만 있고 쓰는 곳이 없다.
- 그래서 MP_ACK만 담은 패킷을 받아도 2843줄 조건이 참이 되어 `MaybeQueueAck`가 불린다. 마지막 ACK 뒤로 3번째 패킷이면 즉시(`> 2`, 1196줄), 아니면 25 ms 뒤 ACK를 보낸다.

영향 (코드상 추정, 실행 확인 필요):

- **데이터 송신 쪽(클라이언트)이 ACK 전용 패킷을 보내게 된다.** 서버는 데이터를 보내지 않고 MP_ACK만 보내므로, 규약대로라면 클라이언트가 ACK 전용 패킷을 보낼 일이 없다(서버 패킷 번호는 데이터 패킷에 실어 확인하면 된다).
- **ACK에 대한 ACK 자체는 RTT·cwnd를 갱신하지 않는다.** ACK 전용 패킷은 sent list에 들어가지 않고(`UpdateAckSent`, tx-buffer 762~771줄은 바이트 수만 더함), 이를 확인하는 ACK는 확인된 데이터가 0이라 `"Received an ACK to ack an ACK"`(2448줄) 로그만 남긴다.
- **오히려 일부 ACK에서 RTT 측정과 손실 판정이 빠진다.** 클라이언트의 ACK 전용 패킷도 경로 패킷 번호를 쓴다. 서버 MP_ACK의 가장 큰 확인 번호가 이 번호가 되면
  - RTT는 가장 큰 확인 번호가 데이터 패킷일 때만 측정하므로(`mp-quic-congestion-ops.cc` 117줄) 그 ACK로는 RTT를 재지 못한다.
  - 손실 판정은 가장 큰 확인 번호가 sent list에 있어야 시작되므로(tx-buffer 480~485줄) 그 ACK로는 손실 판정이 돌지 않는다.
  - 데이터가 계속 흐를 때는 가장 큰 번호가 대개 데이터 패킷이라 빈도는 낮고, 송신이 뜸한 데이터 끝부분에서 더 자주 생길 수 있다.
- **ACK 핑퐁.** 받은 번호 목록(`m_receivedPacketNumbers`)을 비우는 코드가 없어 ACK할 내용이 항상 있고, 받을 때마다 유휴 타이머가 다시 시작된다(2661~2666줄). 그래서 데이터가 끝난 뒤에도 경로마다 약 25 ms 간격으로 MP_ACK가 오갈 수 있다. 1~2주차 실험은 모든 sent list가 비면 Close하는 연구실 수정(2337~2342줄)이 있어 실제로 얼마나 이어지는지는 확인이 필요하다.
- 확인 방법: `NS_LOG=QuicSocketBase=level_info`로 실행해 "Send ACK packet"과 "Received an ACK to ack an ACK" 횟수를 센다.
- 수정안(세미나 안건, `src/quic` 변경): `quic-l5-protocol.cc` 259줄을 `if (!sub.IsAck () && !sub.IsMpAck ())`로. 요인 분석 시 수정 전·후를 ACK 전용 패킷 수, RTT 샘플 수, 손실 판정 횟수로 비교한다.

## 2. 언제 ACK를 보내나

```cpp
1160  QuicSocketBase::MaybeQueueAck (uint8_t pathId)
...
1174    if (m_subflows[pathId]->m_numPacketsReceivedSinceLastAckSent > m_subflows[pathId]->m_tcb->m_kMaxPacketsReceivedBeforeAckSend)
...
1180            m_subflows[pathId]->m_sendAckEvent = Simulator::Schedule (TimeStep (1), &QuicSocketBase::SendAck, this, pathId);
...
1184    if (HasReceivedMissing ())  // immediately queue the ACK
...
1196        if (m_subflows[pathId]->m_numPacketsReceivedSinceLastAckSent > 2) // QUIC decimation option
...
1202                m_subflows[pathId]->m_sendAckEvent = Simulator::Schedule (TimeStep (1), &QuicSocketBase::SendAck, this, pathId);
...
1211                m_subflows[pathId]->m_delAckEvent = Simulator::Schedule (
1212                  m_subflows[pathId]->m_tcb->m_kDelayedAckTimeout, &QuicSocketBase::SendAck, this, pathId);
```

```cpp
1222  bool
1223  QuicSocketBase::HasReceivedMissing ()
1224  {
1225    // TODO implement this
1226    return false;
1227  }
```

- 마지막 `SendAck` 뒤로 그 경로에서 3번째 패킷을 받으면 바로 보내고, 그 전에는 지연 ACK 타이머(`kDelayedAckTimeout` 25 ms)를 건다. `kMaxPacketsReceivedBeforeAckSend`(기본 20) 분기는 3번째에서 이미 ACK가 예약되므로 사실상 쓰이지 않는다.
- 구멍이 생겨도 즉시 ACK하지 않는다(TODO). 그래서 보내는 쪽의 손실 감지가 최대 25 ms 늦어질 수 있다.
- 모든 ACK 예약이 `SendAck(pathId)`로, 받은 경로 번호 그대로다.

## 3. ACK 프레임을 만들어 보냄

```cpp
1230  QuicSocketBase::SendAck (uint8_t pathId)
...
1243      p->AddAtEnd (OnSendingAckFrame (pathId));
1244      SequenceNumber32 packetNumber = ++m_subflows[pathId]->m_tcb->m_nextTxSequence;
...
1252      head.SetPathId(pathId);
1253      m_quicl4->SendPacket (this, p, head);
```

```cpp
2188  QuicSocketBase::OnSendingAckFrame (uint8_t pathId)
...
2198    std::sort (m_subflows[pathId]->m_receivedPacketNumbers.begin (), m_subflows[pathId]->m_receivedPacketNumbers.end (),
2199               std::greater<SequenceNumber32> ());
...
2234    QuicSubheader sub = QuicSubheader::CreateMpAck (
2235      largestAcknowledged.GetValue (), ack_delay, largestAcknowledged.GetValue (),
2236      gaps, additionalAckBlocks, pathId);
```

- ACK 내용은 경로 k의 받은 번호로만 만들고(`CreateMpAck(..., pathId)`), 헤더 경로 번호도 k다.
- 데이터 패킷에도 ACK를 얹는다. 연결 뒤에는 `SendPendingData(m_connected)`로 `withAck`가 참이라, 그 경로에서 받은 번호가 있으면 **거의 모든 데이터 패킷이 그 송신 경로의 MP_ACK를 싣는다**. 이때도 같은 경로의 번호만 쓴다. 다만 ACK를 얹은 데이터 패킷은 지연 ACK 카운터·타이머를 초기화하지 않아(초기화는 `SendAck` 1233~1237줄에서만) 별도 ACK 패킷도 계속 나간다:

```cpp
1324    if (withAck && !m_subflows[pathId]->m_receivedPacketNumbers.empty ())
1325      {
1326        p->AddAtEnd (OnSendingAckFrame (pathId));
1327      }
```

실제 전송 경로는 헤더의 경로 번호로 UDP 소켓을 골라 정한다 (`src/quic/model/quic-l4-protocol.cc`):

```cpp
795  QuicL4Protocol::SendPacket (Ptr<QuicSocketBase> socket, Ptr<Packet> pkt, const QuicHeader &outgoing) const
...
798    uint8_t pathId = outgoing.GetPathId ();
...
823    for (it = m_quicUdpBindingList.begin (); it != m_quicUdpBindingList.end (); ++it)
824      {
825        Ptr<QuicUdpBinding> item = *it;
826        if (item->m_quicSocket == socket && item->m_pathId == pathId)
827          {
828            UdpSend (item->m_budpSocket, packetSent, 0);
```

## 4. 보내는 쪽: 적힌 경로만 갱신

```cpp
// OnReceivedFrame
2092      case QuicSubheader::ACK:
2093        NS_LOG_INFO ("Received ACK frame");
2094        // OnReceivedAckFrame (sub);
2095        break;
...
2171      case QuicSubheader::MP_ACK:
...
2175        OnReceivedAckFrame (sub);
2176        break;
```

```cpp
2257  QuicSocketBase::OnReceivedAckFrame (QuicSubheader &sub)
...
2263    uint8_t pathId = sub.GetPathId();
...
2286    std::vector<Ptr<QuicSocketTxItem> > ackedPackets = m_txBuffer->OnAckUpdate (
2287      m_subflows[pathId]->m_tcb, largestAcknowledged, additionalAckBlocks, gaps, pathId);
```

- 일반 `ACK` 프레임은 처리하지 않고(주석 처리), `MP_ACK`만 처리한다.
- `OnReceivedAckFrame`은 프레임에 적힌 `pathId`의 sent list·cwnd·RTT만 갱신한다. ② 문서의 손실 판정과 재전송도 이 안에서 일어난다. 단, 연결 공통 값인 `m_lastRtt`(2397·2414줄)와 `lastAckTime`(2440~2441줄)도 덮어쓰고, 끝에서 `SendPendingData`(2457줄)로 모든 경로의 송신을 다시 시도한다.

## 급단절 때 예상되는 흐름 (코드 경로상의 추정, 실행 확인 필요)

경로 k가 양방향으로 끊기면(데이터·ACK 방향 모두):

1. 경로 k로 MP_ACK가 오지 않는다. 다른 경로 j의 MP_ACK에는 경로 j 정보만 있으므로 경로 k는 갱신되지 않는다.
2. 경로 k의 `BytesInFlight`가 줄지 않는다. cwnd까지 찬 뒤에는 가용창이 0이 되어 스케줄러가 경로 k에 새 데이터를 배정하지 않는다(TLP·RTO 탐침만 경로 k로 나간다). 다만 RTT 기반 스케줄러(MinRTT 등)는 마지막 RTT 값이 그대로 남아 경로 k를 계속 "빠른 경로"로 볼 수 있다.
3. 경로 k의 sent list에 있는 데이터는 손실 판정이 되지 않아 다른 경로로 재전송되지 않는다(② 문서). TLP·RTO는 경로 k로만 나간다.
4. 받는 쪽 스트림은 오프셋 순서로 앱에 넘긴다. 경로 k에 묶인 구간이 빠지면 경로 j로 온 뒤 데이터도 앱에 넘기지 못하고 기다린다(HoL). 이 대기는 경로 k가 복구되어 ACK가 다시 돌고 재전송이 끝날 때까지 이어진다.
5. 결과적으로 단절 시간보다 완료 시간이 더 늘 수 있다. 얼마나 늘어나는지는 단절 길이(0.5 / 2 / 4초)별로 실행해서 확인해야 한다.

데이터 방향만 끊기는 경우(ACK 방향은 살아 있음)에는 경로 k로 보낸 데이터의 ACK가 오지 않을 뿐, 이미 받은 데이터의 ACK는 돌아오므로 위 흐름과 다를 수 있다. 1~2주차 실험 프로그램은 손실을 데이터 방향에만 넣는다(① 문서).

## 세미나 안건

- "받은 경로로만 MP_ACK"를 그대로 둘지(논문 3.8절 그대로), 다른 경로로 ACK를 보내는 옵션을 넣을지.
- 급단절을 양방향으로 넣을지, 데이터 방향만 넣을지 (시나리오 정의).
- `HasReceivedMissing()` 미구현은 그대로 둔다(1~2주차 기준선과 같은 조건).
