# 사전 점검 ④ 시계열로 뽑을 수 있는 변수

과업지시서 확인 포인트: 경로별 송·수신 바이트, SRTT, cwnd, in-flight, 손실·재전송 수, 서브플로우 상태(VALIDATING / ACTIVE / CLOSING / CLOSED, 코드 이름은 `Validating`·`Active`·`Closeing`·`Closed`)를 Trace/Callback으로 얻을 수 있는지.

기준 코드: 브랜치 `feat/w3-w4-handover` (`72f820d`). 파일은 `src/quic/model/` 아래, 실험 프로그램은 `scratch/wns3-mpquic-two-path-flip.cc`.

## 결론

| 변수 | 경로별 값이 있는 곳 | Trace로 얻기 | 방법 |
|---|---|---|---|
| cwnd | `m_subflows[k]->m_tcb->m_cWnd` | 가능 | `TcpSocketState` `CongestionWindow`, 서브플로우 `CWindow`(모든 경로에 연결됨), 또는 소켓 `CongestionWindow`/`CongestionWindow1` |
| ssthresh | `m_tcb->m_ssThresh` | 가능 | `SlowStartThreshold`(`1`) |
| RTT (마지막 샘플) | `m_tcb->m_lastRtt` | 가능 | `TcpSocketState` `RTT`, 소켓 `RTT0`/`RTT1` |
| SRTT, rttvar | `m_tcb->m_smoothedRtt`, `m_rttVar` | 불가 | Trace 없음. 게다가 갱신식이 정수 나눗셈이라 값이 최근 표본과 0을 번갈아 가져 SRTT로 쓸 수 없다(② 문서 4절) → RTT Trace(`m_lastRtt`)를 받아 실험 프로그램에서 직접 EWMA 계산(스케줄러 5·6번과 같은 방식) |
| RTO | 경로별 저장 변수 없음(타이머 설정 때 계산) | 불가 | 소켓 `RTO` Trace는 등록돼 있지만 `m_rto`가 생성자(515줄)에서만 정해지고 갱신되지 않아 상수만 나온다 |
| in-flight | `QuicSocketTxBuffer::BytesInFlight(k)` / `m_tcb->m_bytesInFlight` | 부분 | `TcpSocketState` `BytesInFlight`는 `QuicSocketBase::BytesInFlight(k)`가 불릴 때만 갱신 → 주기적으로 읽는 편이 정확 |
| 혼잡 상태 | `m_tcb->m_congState` | 가능 | `TcpSocketState` `CongState` |
| 송신 바이트 | `m_sentSizeList[k]`(미확인 분량만) | 불가 | 누적 송신량 변수 없음 → FlowMonitor txBytes 또는 새 카운터 |
| 수신 바이트·패킷·지연 | FlowMonitor (flow 1 = P0, flow 3 = P1) | 지금 쓰는 방식 | `ThroughputMonitor()`가 0.05초마다 기록 |
| 손실 | `GetLost(k)`(지금 표시된 분량), `m_tlpCount`, `m_rtoCount` | 불가 | 누적 손실·재전송 횟수 변수 없음 → 새 카운터 |
| 재전송 | `QuicSocketTxItem::m_retrans` 표시 | 불가 | 누적 횟수 변수 없음 |
| 서브플로우 상태 | `MpQuicSubFlow::m_subflowState` (`TracedValue`) | 불가 | TypeId에 등록 안 됨. 실제로 쓰는 값은 Validating/Active 둘뿐 |
| 스케줄러 판단 | `MpQuicScheduler::GetNextPathIdToUse()` 반환값 | 불가 | 기록 코드 없음 |

→ cwnd·ssthresh·RTT·혼잡 상태는 기존 Trace로 100 ms 시계열을 만들 수 있다. SRTT·in-flight·손실·재전송·송신 바이트·서브플로우 상태는 Trace가 없어, 실험 프로그램에서 경로 객체를 주기적으로 읽거나 카운터를 새로 넣어야 한다.

> 구현(2026-12-21): `scratch/mpquic-sched-lab/`(당시 `scratch/mpquic-sched-lab.cc`)가 이 표의 변수를 `timeseries.csv`로 기록한다. src는 바꾸지 않고 읽기만 한다. SRTT는 코드 값과 RTT 표본 EWMA를 함께, 송신 바이트는 FlowMonitor, 재전송은 송신 쪽 STREAM 오프셋, 손실은 병목 드롭 수로 대신했다. 스케줄러 판단은 아직 기록하지 않는다. 열 설명은 `../README.md`의 "로그". (2026-12-28 변경: #46에서 SRTT 계산을 고쳐, 이제 `srtt_ms`와 `rttvar_ms`는 `m_smoothedRtt`와 `m_rttVar`를 그대로 기록하고 따로 계산한 EWMA는 없앴다.)

## 지시서 항목별 접근 가능 여부와 추적 방법 (2026-12-21, 기본 지원)

실험 프로그램 `scratch/mpquic-sched-lab/`은 아래 항목을 기본으로 추적한다(`timeseries.csv`, 0.1 s, `--tsLog=0`이면 끔). src는 바꾸지 않았고 읽기만 한다.

| 지시서 항목 | src의 Trace/Callback | 접근 가능 여부 | 실험 프로그램의 추적 방법 | `timeseries.csv` 열 |
|---|---|---|---|---|
| 경로별 송신 바이트 | 없음(누적 변수 없음) | Trace 불가, 우회 가능 | FlowMonitor 데이터 방향 flow의 txBytes(IP 바이트), 누적과 샘플 간격당 속도 | `tx_bytes`(구간), `tx_bytes_total`, `tx_rate_mbps` |
| 경로별 수신 바이트 | 없음 | Trace 불가, 우회 가능 | FlowMonitor rxBytes, 누적과 샘플 간격당 속도 | `rx_bytes`(구간), `rx_bytes_total`, `inst_thr_mbps` |
| SRTT | 없음(`m_smoothedRtt`는 일반 멤버, 값도 정수 나눗셈 버그) | Trace 불가, 직접 읽기 가능 | `m_tcb->m_smoothedRtt` 직접 읽기 + `TcpSocketState` `RTT` Trace로 EWMA 재계산 | `srtt_ms`(2026-12-28부터 `m_smoothedRtt`), `rtt_last_ms` |
| cwnd | `TcpSocketState` `CongestionWindow`(경로별 `m_tcb`) | 가능 | `m_tcb->m_cWnd` 주기적으로 읽기(같은 값) | `cwnd_bytes` |
| in-flight | `TcpSocketState` `BytesInFlight`(호출될 때만 갱신) | 부분 | 송신 버퍼 `BytesInFlight(k)` 직접 계산(서브플로우가 Active가 된 뒤부터. 2026-12-29부터 닫는 중에도 계산, 그 전에는 경로 목록이 없음) | `inflight_bytes` |
| 손실 수 | 없음 | Trace 불가, 우회 가능 | 병목에서 실제로 버려진 패킷을 원인·방향별로 셈: 링크 손실·단절은 병목 장치 `PhyRxDrop`, 큐 드롭은 라우터의 큐 디스크(FqCoDel, `Ipv4AddressHelper`가 기본 설치) `Drop`과 장치 큐 `Drop` | `loss_pkts`(구간, 데이터 방향 합계), `drop_data_pkts_total`, `drop_ack_pkts_total`, `qdrop_data_pkts_total`, `qdrop_ack_pkts_total` |
| 재전송 수 | 없음 | Trace 불가, 우회 가능 | 클라이언트 IPv4 `SendOutgoing` Trace에서 STREAM 오프셋이 이미 보낸 범위 안이면 재전송으로 셈 | `retrans_pkts`(구간), `retrans_pkts_total`, `retrans_frames_total`, `retrans_bytes_total` |
| 서브플로우 상태 | 없음(`m_subflowState`는 `TracedValue`지만 TypeId에 등록 안 됨) | Trace 불가, 직접 읽기 가능 | `m_subflowState` 직접 읽기. src가 Validating·Active만 쓰고 Closing·Closed로 바꾸는 코드가 없음 | `subflow_state` |
| (참고) TLP·RTO·손실 타이머 | 없음 | 직접 읽기 가능 | `m_tlpCount`, `m_rtoCount`, `m_lossDetectionAlarm.IsRunning()`, `m_alarmType` | `tlp_count`, `rto_count`, `alarm_running`, `alarm_type` |

- `m_subflows`, `m_txBuffer`는 `QuicSocketBase`의 protected 멤버라 멤버 포인터(`QuicPeek`)로 읽는다.
- `QuicSocketBase::BytesInFlight()`는 `m_tcb->m_bytesInFlight`에 값을 써 넣고 Peekaboo가 그 값을 읽으므로 부르지 않는다.
- 그림: `--netsim`이면 NetSimulyzer 그래프, `--anim`이면 NetAnim 노드 카운터, `3w-4w/plot_timeseries.py`로 PNG(변수마다 한 장).

## 1. 경로별 혼잡 제어 상태 (`m_tcb`)

경로마다 `QuicSocketState`가 하나씩 있고, ns-3 `TcpSocketState`를 상속한다.

```cpp
// src/quic/model/quic-socket-base.h
68  class QuicSocketState : public TcpSocketState
...
84    EventId m_lossDetectionAlarm;            //!< Multi-modal alarm used for loss detection.
87    uint32_t m_tlpCount;
89    uint32_t m_rtoCount;
```

`TcpSocketState`가 등록한 Trace (`src/internet/model/tcp-socket-state.cc`):

```cpp
51      .AddTraceSource ("PacingRate",
55      .AddTraceSource ("CongestionWindow",
59      .AddTraceSource ("CongestionWindowInflated",
63      .AddTraceSource ("SlowStartThreshold",
67      .AddTraceSource ("CongState",
71      .AddTraceSource ("EcnState",
75      .AddTraceSource ("HighestSequence",
79      .AddTraceSource ("NextTxSequence",
83      .AddTraceSource ("BytesInFlight",
87      .AddTraceSource ("RTT",
```

- `m_subflows[k]->m_tcb`에 `TraceConnectWithoutContext`로 직접 붙이면 경로 수와 상관없이 경로별로 받을 수 있다.
- `SRTT`(`m_smoothedRtt`), `m_rttVar`, `m_tlpCount`, `m_rtoCount`는 `QuicSocketState`에 추가된 일반 멤버라 Trace가 없다.

in-flight는 계산할 때만 `m_tcb`에 써 넣는다 (`quic-socket-base.cc`):

```cpp
1609  QuicSocketBase::BytesInFlight (uint8_t pathId)
1610  {
1613    uint32_t bytesInFlight = m_txBuffer->BytesInFlight (pathId);
1616    m_subflows[pathId]->m_tcb->m_bytesInFlight = bytesInFlight;
1617    return bytesInFlight;
1618  }
```

## 2. 소켓 수준 Trace: 경로 0·1만

```cpp
// src/quic/model/quic-socket-base.cc  QuicSocketBase::GetTypeId
303      .AddTraceSource ("CongestionWindow",
305                       MakeTraceSourceAccessor (&QuicSocketBase::m_cWndTrace),
307      .AddTraceSource ("CongestionWindow1",
309                       MakeTraceSourceAccessor (&QuicSocketBase::m_cWndTrace1),
311      .AddTraceSource ("SlowStartThreshold",
315      .AddTraceSource ("SlowStartThreshold1",
319      .AddTraceSource ("RTT0",
323      .AddTraceSource ("RTT1",
```

연결은 경로 관리자가 한다 (`src/quic/model/mp-quic-path-manager.cc`):

```cpp
76  MpQuicPathManager::InitialSubflow0 (Address localAddress, Address peerAddress)
...
89    ok = sFlow->m_tcb->TraceConnectWithoutContext ("CongestionWindow", MakeCallback (&QuicSocketBase::UpdateCwnd, m_socket));
91    ok = sFlow->m_tcb->TraceConnectWithoutContext ("SlowStartThreshold", MakeCallback (&QuicSocketBase::UpdateSsThresh, m_socket));
93    ok = sFlow->m_tcb->TraceConnectWithoutContext ("RTT", MakeCallback (&QuicSocketBase::TraceRTT0, m_socket));
...
124  MpQuicPathManager::AddSubflowWithPeerAddress(Address localAddress, Address peerAddress, uint8_t pathId)
...
139    ok = sFlow->m_tcb->TraceConnectWithoutContext ("CongestionWindow", MakeCallback (&QuicSocketBase::UpdateCwnd1, m_socket));
141    ok = sFlow->m_tcb->TraceConnectWithoutContext ("SlowStartThreshold", MakeCallback (&QuicSocketBase::UpdateSsThresh1, m_socket));
143    ok = sFlow->m_tcb->TraceConnectWithoutContext ("RTT", MakeCallback (&QuicSocketBase::TraceRTT1, m_socket));
```

- 경로 0은 `CongestionWindow`·`SlowStartThreshold`·`RTT0`, 그 밖의 경로는 **모두** `CongestionWindow1`·`SlowStartThreshold1`·`RTT1`에 연결된다. 경로가 3개 이상이면 `CongestionWindow1`에 여러 경로 값이 섞인다. 지금 실험은 2경로라 문제없다.
- `AddSubflow()`(서버 쪽에서 경로를 만들 때, 100~120줄)는 Trace를 연결하지 않는다. 그 쪽 소켓의 `CongestionWindow1`에는 아무것도 오지 않는다. 대신 서브플로우 객체의 `CWindow` Trace는 생성자(`mp-quic-subflow.cc` 83~84줄)에서 연결되므로 서버 쪽을 포함한 모든 경로에서 쓸 수 있다.
- 소켓의 `CongState`·`NextTxSequence`·`HighestSequence` Trace는 등록만 돼 있고, 값을 넘겨주는 `UpdateCongState`·`UpdateNextTxSequence`·`UpdateHighTxMark`를 연결하는 코드가 없어 발생하지 않는다. 혼잡 상태는 각 경로 `m_tcb`의 `CongState`에 직접 연결해야 한다.
- 소켓 `RTT`(263줄)는 `m_lastRtt` 하나뿐이라 경로를 구분하지 않는다.

## 3. 송신·손실·재전송: 누적 카운터 없음

```cpp
// src/quic/model/quic-socket-tx-buffer.h
227    uint32_t GetLost (uint8_t pathId);
396    std::vector<QuicTxPacketList> m_subflowSentList;
397    std::vector<uint32_t> m_sentSizeList;                       //!< Size of all data in the sent list
```

```cpp
// src/quic/model/quic-socket-tx-buffer.cc
633  uint32_t QuicSocketTxBuffer::GetLost (uint8_t pathId)
...
639    for (auto sent_it = m_subflowSentList[pathId].begin ();
...
642        if ((*sent_it)->m_lost)
643          {
644            lostCount += (*sent_it)->m_packet->GetSize ();
```

- `GetLost(k)`는 지금 sent list에 손실 표시로 남아 있는 바이트다. 재전송하면 목록에서 빠지므로(② 문서 `Retransmission`) 누적값이 아니다.
- `m_sentSizeList[k]`도 아직 ACK되지 않은 분량이라 누적 송신량이 아니다.
- 재전송은 `retx->m_retrans = true`(579줄)로 표시만 하고 세는 변수가 없다.
- `QuicSocketTxBuffer`·`QuicSocketTxItem`의 Trace(`UnackSequence`)는 주석 처리돼 있다(`quic-socket-tx-buffer.cc` 51~54줄, 200~203줄). 송신 버퍼 쪽에 연결할 Trace가 없다.

→ 경로별 누적 송신 바이트·손실 패킷·재전송 횟수가 필요하면 카운터를 새로 넣어야 한다. 이건 `src/quic` 코드 변경이라 과업지시서 원칙상 범위를 먼저 합의해야 한다. 송신 바이트만은 FlowMonitor의 `txBytes`(데이터 방향 flow)로 대신할 수 있다.

## 4. 수신 쪽: 지금 쓰는 FlowMonitor 기록

```cpp
// scratch/wns3-mpquic-two-path-flip.cc
52  void ThroughputMonitor (FlowMonitorHelper *fmhelper, Ptr<FlowMonitor> flowMon, Ptr<OutputStreamWrapper> stream)
...
58          if (stats->first == 1 || stats->first == 3){
59              *stream->GetStream () << stats->first  << "\t" << Simulator::Now().GetSeconds() << "\t" << stats->second.rxBytes << "\t" << stats->second.rxPackets << "\t" << stats->second.lastDelay.GetMilliSeconds() << "\t" << ...
...
62      Simulator::Schedule(Seconds(0.05),&ThroughputMonitor, fmhelper, flowMon, stream);
```

- flow 1(P0)·flow 3(P1)의 누적 수신 바이트·패킷·마지막 지연을 0.05초마다 `scheduler<N>-rx.txt`에 쓴다. 1~2주차의 처리량(논문 Fig.9b/10b 정의)과 경로별 수신 바이트 그림은 이 파일에서 나왔다. 완료 시간은 프로그램 stdout의 스트림 프레임 수신 로그(마지막 줄 시각), 경로 비율은 종료 때 stderr에 찍히는 FlowMonitor 통계(flow 1·3 rxBytes)에서 계산했다(`1w-2w/run_sweep.py` 15~19줄, 181~222줄).
- flow 번호는 FlowMonitor가 처음 본 순서로 붙인 것이라, 토폴로지나 흐름 순서가 바뀌면 달라질 수 있다.

## 5. 서브플로우 상태

```cpp
// src/quic/model/mp-quic-subflow.h
68      TracedValue<SubflowStates_t> m_subflowState;     //!< State
```

```cpp
// src/quic/model/mp-quic-subflow.cc
53      static TypeId tid = TypeId ("ns3::MpQuicSubFlow")
54          .SetParent (Object::GetTypeId ())
56          .AddTraceSource ("CWindow",
57                       "The QUIC connection's congestion window",
58                       MakeTraceSourceAccessor (&MpQuicSubFlow::m_cWndTrace),
59                       "ns3::TracedValueCallback::Uint32")
60          ;
```

- `m_subflowState`는 `TracedValue`로 선언됐지만 TypeId에 Trace로 등록되지 않아 이름으로 연결할 수 없다. 멤버가 public이라 객체에서 직접 `ConnectWithoutContext`할 수는 있다.
- 실제로 쓰는 값은 Validating·Active뿐이다(① 문서). CLOSING·CLOSED 전환을 기록할 대상이 없다.

## 6. 스케줄러 판단

`MpQuicScheduler::GetNextPathIdToUse()`는 경로별 보낼 비율 벡터를 돌려주고 `SendPendingData`가 바로 쓴다(① 문서 5절). 판단 근거(경로별 추정 RTT·가용창 등)를 남기는 코드는 없다. 새 스케줄러(ID 7)의 판단 로그는 새로 넣어야 한다.

## STEP 3에서 합의할 것

- Trace로 되는 것(cwnd·ssthresh·RTT·혼잡 상태)은 실험 프로그램에서 `m_tcb`에 직접 연결. `src/quic` 변경 없음.
- SRTT·in-flight·서브플로우 상태는 실험 프로그램에서 100 ms마다 경로 객체를 읽는 방식. SRTT는 `m_smoothedRtt`를 그대로 읽지 않고 RTT 표본으로 직접 계산한다(1절 표). 경로 객체는 소켓의 `SubflowList` 속성(ObjectVector, `quic-socket-base.cc` 246~249줄)으로 얻을 수 있다(`m_tcb`·`m_subflowState`는 public). 소켓 객체를 실험 프로그램에서 얻는 방법은 STEP 3에서 확인.
- 누적 손실·재전송·송신 바이트는 `src/quic`에 카운터를 넣어야 함 → 변경 범위·파일 목록을 먼저 합의.
