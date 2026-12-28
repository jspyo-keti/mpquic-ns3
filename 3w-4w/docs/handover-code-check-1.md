# 사전 점검 ① 경로 변화 구현 방식

과업지시서 확인 포인트: 기존 degrade 시나리오가 링크 속성(대역폭·지연·손실)을 동적으로 바꾸는지, ADD_ADDRESS / REMOVE_ADDRESS / PATH_ABANDON 경로 수명주기까지 제어하는지.

기준 코드: 브랜치 `feat/w3-w4-handover` (`72f820d`). 줄 번호는 이 커밋 기준. 파일은 따로 적지 않으면 `src/quic/model/` 아래.

## 결론

- 기존 degrade는 **링크 속성만** 바꾼다.
  - 0.1초마다 P2P 장치의 전송 속도와 채널 지연을 다시 설정한다.
  - 5초에 두 경로의 설정을 맞바꾼다.
  - QUIC 경로 수명주기(추가·제거·상태)는 건드리지 않는다.
- 손실은 오류 모델 하나를 두 경로가 공유하고, 데이터 방향에만 걸린다.
- 프레임별 구현 상태

| 프레임 | 프레임 형식(직렬화) | 보내는 코드 | 받았을 때 처리 |
|---|---|---|---|
| ADD_ADDRESS | 있음 | 있음. 연결 시작 때 서버가 추가 경로마다 한 번(2경로면 1회) | 상대가 UDP 바인딩·서브플로우를 만들고 PATH_CHALLENGE로 검증 시작 |
| PATH_CHALLENGE / PATH_RESPONSE | 있음 | 있음 | 서브플로우를 Active로 바꿈 |
| REMOVE_ADDRESS | 있음 | **없음** (`CreateRemoveAddress()` 호출하는 곳 없음) | 로그만 남김 |
| PATH_ABANDON | 있음 | **없음** (`CreatePathAbandon()` 호출하는 곳 없음) | `switch`에 case가 없어 **연결 전체 중단** (`AbortConnection`) |
| PATH_STATUS | **없음** (프레임 종류에 없음) | 없음 | — |

- 서브플로우 상태는 Validating → Active만 쓰인다. Closeing·Closed는 정의만 있고 어디서도 설정하지 않는다.
- 경로를 추가하는 함수(`CreateNewSubflows`)는 protected이고 HANDSHAKE 받을 때 한 번만 불린다. 실행 중에 경로를 추가하는 공개 함수(API)가 없다(경로 관리자 `m_pathManager`도 protected). 공개된 하위 함수(`SubflowInsert`·`AddPath`·`SendAddAddress`, `quic-socket-base.h` 675~683줄)를 직접 조합하는 방법만 이론상 가능하다. 경로를 제거하는 방법은 없다.
- 따라서
  - `ho_fade`·`ho_blackout`은 링크 속성 변경으로 만들 수 있다(경로별 오류 모델 필요).
  - `ho_mbb`(실행 중 P1 추가 VALIDATING→ACTIVE, P0 PATH_ABANDON→CLOSED)는 **현재 코드로 불가**하다. (2026-12-28 #75에서 구현: `fix/75-ho-mbb.md`)

## 1. 기존 degrade: 링크 속성 변경

`scratch/wns3-mpquic-two-path-flip.cc`

```cpp
65  void
66  ModifyLinkRate(NetDeviceContainer *ptp, DataRate lr, Time delay) {
67      StaticCast<PointToPointNetDevice>(ptp->Get(0))->SetDataRate(lr);
68      StaticCast<PointToPointChannel>(StaticCast<PointToPointNetDevice>(ptp->Get(0))->GetChannel())->SetAttribute("Delay", TimeValue(delay));
69  }
```

```cpp
313      for (double i = 1.0; i < 5; i = i+0.1){
314          Simulator::Schedule (Seconds (i), &ModifyLinkRate, &d1d8  , DataRate(std::to_string(rateVal0->GetValue())+"Mbps"),  Time::FromInteger(delayVal0->GetValue(), Time::MS));
315          Simulator::Schedule (Seconds (i), &ModifyLinkRate, &d6d9  , DataRate(std::to_string(rateVal1->GetValue())+"Mbps"),Time::FromInteger(delayVal1->GetValue(), Time::MS));
316      }
318      for (double i = 5.0; i < simulationEndTime; i = i+0.1){
319          Simulator::Schedule (Seconds (i), &ModifyLinkRate, &d1d8  , DataRate(std::to_string(rateVal1->GetValue())+"Mbps"),  Time::FromInteger(delayVal1->GetValue(), Time::MS));
320          Simulator::Schedule (Seconds (i), &ModifyLinkRate, &d6d9  , DataRate(std::to_string(rateVal0->GetValue())+"Mbps"),Time::FromInteger(delayVal0->GetValue(), Time::MS));
321      }
```

- `d1d8`은 P0의 병목 링크(노드 1→8), `d6d9`는 P1의 병목 링크(노드 6→9)다.
- 전송 속도는 `Get(0)`(데이터를 보내는 쪽 장치)에만 걸린다. 반대 방향(ACK)은 처음 설치한 속도 그대로다.
- 지연은 채널 속성이라 양방향에 같이 걸린다.
- 1~5초는 P0 = Setting 0 범위, P1 = Setting 1 범위에서 0.1초 간격 값을 뽑는다. 5초부터는 범위를 맞바꾼다.

손실:

```cpp
150      Ptr<RateErrorModel> em = CreateObjectWithAttributes<RateErrorModel> (
151      "RanVar", StringValue ("ns3::UniformRandomVariable[Min=0.0|Max=1.0]"),
152      "ErrorRate", DoubleValue (stod(lossrate)));
...
214      NetDeviceContainer d1d8 = p2p.Install (n1n8);
215      d1d8.Get (1)->SetAttribute ("ReceiveErrorModel", PointerValue (em));
...
219      NetDeviceContainer d6d9 = p2p.Install (n6n9);
220      d6d9.Get (1)->SetAttribute ("ReceiveErrorModel", PointerValue (em));
```

- 오류 모델 객체 `em` **하나를** 두 경로 수신 장치(`Get(1)`, 데이터를 받는 쪽)에 같이 붙인다. 그래서 손실률은 두 경로가 같고, 난수열도 공유한다.
- 손실은 **데이터 방향에만** 생긴다. ACK 방향에는 오류 모델이 없다.
- 기본 단위가 바이트라(`ERROR_UNIT_BYTE`) 8e-6은 데이터 패킷(약 1,520 B)당 약 1.2%다.
- 원저자 스크립트·`scratch/` 프로그램 5개·`1w-2w/scenarios.json` 어디에도 두 경로 손실률이 다른 실험은 없다. 경로별로 다르게 주려면 실험 프로그램에서 오류 모델을 경로마다 따로 만들어야 한다(`src/quic` 변경 아님).

## 2. 경로 추가: 연결 시작 때 한 번

서버가 HANDSHAKE를 받을 때 (`src/quic/model/quic-socket-base.cc`):

```cpp
2757    else if (quicHeader.IsHandshake () and m_socketState == CONNECTING_SVR)
2758      {
2759        NS_LOG_INFO ("Server receives HANDSHAKE");
2760
2761        //For multipath implementation
2762        CreateNewSubflows();
```

```cpp
3214  QuicSocketBase::CreateNewSubflows ()
3215  {
3216    NS_LOG_FUNCTION (this);
3217    int16_t addrNum = m_node->GetObject<Ipv4>()->GetNInterfaces();
3218    if (m_enableMultipath && addrNum > 2)
3219    {
3220      m_quicl4->Allow0RTTHandshake(true);
3221      for(int16_t num = 2; num < addrNum; num++)
3222      {
3223        Ptr<MpQuicSubFlow> subflow = m_pathManager->AddSubflow(InetSocketAddress(m_node->GetObject<Ipv4>()->GetAddress(num,0).GetLocal(), m_endPoint->GetLocalPort()+num-1), m_currentFromAddress, num-1);
3224      }
3225    }
3226  }
```

- 루프백(인터페이스 0)과 경로 0(인터페이스 1)을 뺀 나머지 인터페이스(2번부터)마다 경로를 하나씩 추가한다(멀티패스가 켜져 있고 인터페이스가 3개 이상일 때). 호출 위치는 이곳 하나뿐이라, **실행 중에 경로를 추가하는 경로가 없다**.

경로 관리자 (`src/quic/model/mp-quic-path-manager.cc`):

```cpp
100  MpQuicPathManager::AddSubflow(Address localAddress, Address peerAddress, uint8_t pathId)
...
109    sFlow->m_subflowState = MpQuicSubFlow::Validating;
...
114    m_socket->SubflowInsert(sFlow);
115    m_socket->AddPath(localAddress, peerAddress, pathId);
116    m_socket->SendAddAddress(localAddress, pathId);
```

```cpp
124  MpQuicPathManager::AddSubflowWithPeerAddress(Address localAddress, Address peerAddress, uint8_t pathId)
...
131    sFlow->m_subflowState = MpQuicSubFlow::Validating;
...
136    m_socket->SubflowInsert(sFlow);
137    m_socket->SendPathChallenge(pathId);
```

검증이 끝나면 Active가 된다 (`quic-socket-base.cc`):

```cpp
3299  QuicSocketBase::OnReceivedPathChallengeFrame (QuicSubheader &sub)
3300  {
3301    NS_LOG_FUNCTION (this);
3302    m_subflows[m_currentPathId]->m_peerAddr = m_currentFromAddress;
3303    m_subflows[m_currentPathId]->m_subflowState = MpQuicSubFlow::Active;
3304    m_quicl4->ReDoUdpConnect(m_currentPathId, m_currentFromAddress);
3305    m_txBuffer->AddSentList(m_currentPathId);
3306    SendPathResponse(m_currentPathId);
3307  }
...
3328  QuicSocketBase::OnReceivedPathResponseFrame (QuicSubheader &sub)
3329  {
3330    NS_LOG_FUNCTION (this);
3331    m_subflows[m_currentPathId]->m_subflowState = MpQuicSubFlow::Active;
3332    m_txBuffer->AddSentList(m_currentPathId);
3333  }
```

순서: `AddSubflow`(Validating) → `SendAddAddress`(ADD_ADDRESS를 경로 0으로) → 상대 `OnReceivedAddAddressFrame` → `AddSubflowWithPeerAddress`(Validating) → PATH_CHALLENGE → `OnReceivedPathChallengeFrame`(Active) → PATH_RESPONSE → `OnReceivedPathResponseFrame`(Active).

## 3. 경로 제거: REMOVE_ADDRESS / PATH_ABANDON

프레임 종류와 직렬화는 둘 다 있다.

```cpp
// quic-subheader.h
134      ADD_ADDRESS = 0x18,        //!< Multipath Implementation: Add address
135      REMOVE_ADDRESS = 0x19,     //!< Multipath Implementation: Remove address
136      MP_ACK = 0x1A,             //!< Multipath Implementation: Mp Ack
137      PATH_ABANDON = 0X1B        //!< Multipath Implementation: Path Abandon
```

```cpp
// quic-subheader.cc  Serialize / Deserialize
529        case REMOVE_ADDRESS:
530          WriteTo(i, m_address);
531          WriteVarInt64 (i, m_pathId);
...
548        case PATH_ABANDON:
549          WriteVarInt64 (i, m_pathId);
...
728        case REMOVE_ADDRESS:
729          ReadFrom(i, m_address, 7);
730          m_pathId = ReadVarInt64(i);
...
748        case PATH_ABANDON:
749          m_pathId = ReadVarInt64(i);
750          m_errorCode = ReadVarInt64(i);
```

프레임을 만드는 함수도 있다.

```cpp
1685  QuicSubheader::CreateRemoveAddress(Address addr, uint8_t pathId)
...
1715  QuicSubheader::CreatePathAbandon (uint8_t pathId, uint16_t errorCode)
```

하지만 `src/quic` 전체에서 `CreateRemoveAddress`·`CreatePathAbandon`을 부르는 곳이 없다. 보내는 코드가 없다.

받는 쪽 (`quic-socket-base.cc` `OnReceivedFrame`, `quic-l5-protocol.cc` 298줄에서 스트림 프레임이 아닌 것은 모두 여기로 온다):

```cpp
2165        case QuicSubheader::REMOVE_ADDRESS:
2166          // TODO check if it matches what was sent in a PATH_CHALLENGE
2167          // otherwise abort with a UNSOLICITED_PATH_RESPONSE error
2168          NS_LOG_INFO ("Received REMOVE_ADDRESS frame");
2169          break;
...
2171        case QuicSubheader::MP_ACK:
...
2175          OnReceivedAckFrame (sub);
2176          break;
2177
2178        default:
2179          AbortConnection (
2180            QuicSubheader::TransportErrorCodes_t::PROTOCOL_VIOLATION,
2181            "Received Corrupted Frame");
2182          return;
```

- REMOVE_ADDRESS: 로그만 남기고 서브플로우·UDP 바인딩·상태 어느 것도 바꾸지 않는다.
- PATH_ABANDON: case가 없어 `default`로 간다. `AbortConnection`이 CONNECTION_CLOSE를 보내고 **연결 전체를** 닫는다(2910줄~). 경로 하나만 닫는 동작이 아니다.
- 경로를 지우는 코드도 없다. `m_subflows`에서 원소를 빼는 곳은 소켓 소멸자의 `m_subflows.clear()`(646줄)뿐이고, `QuicL4Protocol`에도 경로(pathId) 단위로 UDP 바인딩을 지우는 함수가 없다. `RemoveSocket`(`quic-l4-protocol.cc` 836~858줄)은 소켓 기준으로 바인딩 하나를 지우는 소켓 종료용이다.

## 4. 경로 상태

```cpp
// mp-quic-subflow.h
51      typedef enum
52      {
53        Validating,       //!< subflow is initialed, cannot send data yet
54        Active,           //!< sublfow is fully active
55        Closeing,         //!< subflow is closing
56        Closed            //!< subflow is fully closed
57      } SubflowStates_t;
...
68      TracedValue<SubflowStates_t> m_subflowState;     //!< State
```

값을 넣는 곳 전체:

| 위치 | 값 | 언제 |
|---|---|---|
| `mp-quic-path-manager.cc` 84줄 `InitialSubflow0` | Active | 경로 0 생성 |
| `mp-quic-path-manager.cc` 109줄 `AddSubflow` | Validating | 서버, 경로 추가 |
| `mp-quic-path-manager.cc` 131줄 `AddSubflowWithPeerAddress` | Validating | 클라이언트, ADD_ADDRESS 받음 |
| `quic-socket-base.cc` 3303줄 | Active | 서버, PATH_CHALLENGE 받음 |
| `quic-socket-base.cc` 3331줄 | Active | 클라이언트, PATH_RESPONSE 받음 |

- Closeing·Closed를 넣는 곳은 없다. Active에서 다른 상태로 돌아가는 전환도 없다.
- 경로 단위 타임아웃도 없다. 유휴 타이머(`m_idleTimeoutEvent`)는 연결 전체를 닫는다(1273·1291·2666줄 `Schedule (m_idleTimeout, &QuicSocketBase::Close, this)`).
- PATH_STATUS는 프레임 종류에 없다. 원저자 문서도 미구현으로 적었다: `src/quic/README.md` 25·48줄 "PATH_STATUS frame (x)", `src/quic/doc/mpquic.rst` 42줄 "we do not support transmitting the path status between peers currently".
- 원저자 README의 "Path Close => `SendConnectionClosePacket`"(26줄)은 연결 종료다. 이 함수는 CONNECTION_CLOSE를 경로 0으로 보낸다(1737~1762줄, `SetPathId(0)` 1756줄).

## 5. ho_mbb에 걸리는 추가 제약: 경로 번호

```cpp
// mp-quic-scheduler.cc
113    m_subflows = m_socket->GetActiveSubflows();

// quic-socket-base.cc  SendPendingData
1044    std::vector<double> sendP = m_scheduler->GetNextPathIdToUse();
1046    for (uint8_t sendingPathId = 0; sendingPathId < sendP.size(); sendingPathId++)
1047    {
1048      uint32_t availableWindow = AvailableWindow (sendingPathId);
```

- 스케줄러는 Active 경로만 모은 목록의 i번째에 대한 비율을 돌려주고, 소켓은 그 i를 전체 목록 `m_subflows[i]`의 경로 번호로 쓴다. Active 경로가 앞 번호부터 빈틈없이 이어질 때(지금 코드에서는 항상 그렇다)만 둘이 일치한다. 낮은 번호 경로(P0)가 Active가 아니게 되면 어긋난다.
- P0를 Closed로 바꾸거나 목록에서 빼면 경로 번호가 한 칸씩 밀린다. 실행 중 경로 제거를 넣으려면 이 매핑도 같이 고쳐야 한다.

## 6. 원저자 문서의 범위·한계와 실제 코드 비교

원저자 문서 `src/quic/doc/mpquic.rst` "Scope and Limitations" (40~42줄):

> It likes the other transport layer protocols in |ns3|, supporting most of the transmission and multipath features, including handshake negotiation and transport parameters , path setup and removal, multipath operation with multiple packet number spaces, path scheduling, and congestion control.
>
> ... IETF introduces a ``PATH_STATUS`` frame that informs the peer to send packets in the preference. Our implementation is able to have the path status locally, however, we do not support transmitting the path status between peers currently. In the path close stage, IETF includes a ``RETIRE_CONNECTION_ID`` frame ..., which is not included in our current version. On the other hand, our implementation of MPQUIC currently only supports transmitting ``MP_ACK`` with the path given by the coming packets. ... the security features are not considered in our current stage.

원저자가 밝힌 IETF draft(2023.03)와의 차이:

| 항목 | IETF draft | 원저자 구현 (문서 기준) |
|---|---|---|
| PATH_STATUS | 경로 사용 선호도를 상대에게 알리는 프레임 | 상태를 자기 쪽에만 가지고 있고 상대에게 보내지 않음 |
| RETIRE_CONNECTION_ID | 경로를 닫을 때 그 경로의 연결 ID를 더 쓰지 않는다고 알림 | 없음 |
| MP_ACK 반환 경로 | 다른 경로로도 돌려보낼 수 있음 | 받은 경로로만 (다른 경로 반환은 향후 과제) |
| 보안 (TLS·AEAD) | 연결 ID 등 패킷 보호 | 고려하지 않음 |

문서와 실제 코드 비교:

| 원저자 문서 | 실제 코드 | 판정 |
|---|---|---|
| path setup 지원 | ADD_ADDRESS → PATH_CHALLENGE/RESPONSE로 경로 추가 (2절). 연결 시작 때 한 번만 | 일치 (범위 제한) |
| path removal 지원 | REMOVE_ADDRESS·PATH_ABANDON 보내는 코드 없음, PATH_ABANDON 받으면 연결 전체 중단, Closeing·Closed 미사용 (3·4절) | **불일치: 문서는 지원, 코드는 미구현** |
| path status를 로컬로 가짐 | `m_subflowState`. 실제로는 Validating → Active만 사용 (4절) | 일치. 단 IETF PATH_STATUS(사용 선호도)와 `m_subflowState`(수명주기)는 다른 개념 |
| MP_ACK는 받은 경로로만 | 코드 그대로 (`handover-code-check-3.md`) | 일치 |
| RETIRE_CONNECTION_ID 없음 | 없음 | 일치 |

- 원저자 README(`src/quic/README.md` 26줄)의 "Path Close => `QuicSocketBase::SendConnectionClosePacket`"도 연결 전체 종료 함수다(4절).
- 따라서 경로 하나만 닫는 동작은 원저자 버전 1.2에 없다. `ho_mbb` 범위를 정할 때 근거로 쓴다.

## 세미나 안건

- `ho_mbb`: 실행 중 경로 추가 진입점, REMOVE_ADDRESS·PATH_ABANDON 송수신, Closeing·Closed 전환, 경로 번호 매핑이 모두 없음 → 시뮬레이터 패치로 갈지, 시나리오를 "처음부터 두 경로 + P0 급열화·단절"로 줄일지 결정.
- 경로별 손실: 지금은 오류 모델 하나를 두 경로가 공유 → `ho_blackout`에 경로별 오류 모델 필요(실험 프로그램 변경, 시뮬레이터 코어 아님).
- 제어 프레임(ADD_ADDRESS·PATH_CHALLENGE·PATH_RESPONSE) 재전송 없음: 급단절을 연결 초기(경로 검증 전)에 넣지 않도록 시나리오 시각을 정할 것.
