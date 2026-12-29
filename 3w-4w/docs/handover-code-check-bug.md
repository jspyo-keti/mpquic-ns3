# 사전 점검: 점검 중 발견한 코드 이상 (고치지 않고 기록)

사전 점검 ①~④를 하면서 찾은 코드 이상 9건과, 3주차 5-seed 실행(2026-12-22)에서 찾은 4건(10~13번), 발표 자료에 "추가로 확인할 항목"으로 적어 둔 2건(14~15번), 최종 결과 검증에서 찾은 1건(16번)을 한곳에 모았다. 모두 `src/quic`을 **고치지 않고** 기록만 한다. 1~2주차 실험은 모두 이 동작 그대로 돌았으므로, 고치면 1~2주차 기준선과 직접 비교할 수 없다. 처리 방향(시뮬레이터 패치 vs 시나리오 범위 조정)은 3주차 중간 세미나에서 정한다. 수정 작업은 GitHub 이슈([#41~#51](https://github.com/jspyo-keti/mpquic-ns3/issues))에서 추적한다.

- 코드 줄 번호는 브랜치 `feat/w3-w4-handover` 기준이다. 파일 이름만 적은 것은 `src/quic/model/` 아래 파일이다.
- "확인 수준"은 다음 셋으로 나눈다.
  - 코드: 코드를 읽어서 확인했다.
  - 실행: 실제로 실행해서 확인했다(시드 1, 1회. 아래 "실행 확인 조건" 참고).
  - 추정: 코드상 가능성만 있고 실행으로 확인하지 않았다.

## 요약

| # | 항목 | 위치 | 의도 | 실제 동작 | 확인 수준 | 이슈 |
|---|---|---|---|---|---|---|
| 1 | RTO 백오프 | `quic-socket-base.cc` 1453 | 2ⁿ배로 증가 | `^`가 XOR → 실제 간격 ×2, ×2, ×3, ×0, ×1. **네 번째 RTO가 즉시 울림** | 코드 | [#47](https://github.com/jspyo-keti/mpquic-ns3/issues/47) |
| 2 | 핸드셰이크 타이머 백오프 | `quic-socket-base.cc` 1429 | 2ⁿ배로 증가 | 같은 XOR | 코드 | [#47](https://github.com/jspyo-keti/mpquic-ns3/issues/47) |
| 3 | TLP 대기 시간 | `quic-socket-base.cc` 1443 | 1.5 × SRTT | 정수 나눗셈 → 1 × SRTT | 코드 | [#47](https://github.com/jspyo-keti/mpquic-ns3/issues/47) |
| 4 | SRTT·RTTVAR 갱신 | `mp-quic-congestion-ops.cc` 174~175, `quic-congestion-ops.cc` 170~171 | 7/8·1/8 가중 평균 | 계수가 정수 나눗셈으로 0 → **SRTT가 최근 표본과 0을 번갈아 가짐**, TLP·RTO가 최소값으로 자주 떨어짐 | 코드, 실행 | [#46](https://github.com/jspyo-keti/mpquic-ns3/issues/46) |
| 5 | 시간 기반 손실 판정 비율 | `quic-socket-base.cc` 177, 419 | 9/8 | 정수 나눗셈 → 1.0 (판정이 꺼져 있어 지금은 영향 없음) | 코드 | [#47](https://github.com/jspyo-keti/mpquic-ns3/issues/47) |
| 6 | TLP 횟수 증가 순서 | `quic-socket-base.cc` 1542~1543 | TLP 2회 뒤 RTO | 세 번째 타이머가 아무 동작도 하지 않음 → **완전 단절 시 RTO에 도달하지 못함** | 코드, 실행 | [#42](https://github.com/jspyo-keti/mpquic-ns3/issues/42) |
| 7 | 경로 번호 매핑 | `quic-socket-base.cc` 1044~1048, `mp-quic-scheduler.cc` 119 | 경로 번호 사용 | 활성 경로 목록의 순번을 경로 번호로 씀 → 실행 중 경로를 빼면 번호가 밀림 | 코드 | [#51](https://github.com/jspyo-keti/mpquic-ns3/issues/51) |
| 8 | ACK 전용 패킷 판별 | `quic-l5-protocol.cc` 259 | MP_ACK도 ACK로 판별 | 일반 ACK만 봄 → MP_ACK만 담은 패킷에도 ACK 전송 (RFC 9000 §13.2.1 위반) | 코드, 실행(로그 집계) | [#50](https://github.com/jspyo-keti/mpquic-ns3/issues/50) |
| 9 | 소켓 Trace 연결 | `mp-quic-path-manager.cc` 89~94, 139~144 | 경로별 연결 | 경로 0 외 모든 경로를 같은 Trace에 연결, 서버 쪽 경로는 연결 안 됨 | 코드 | [#51](https://github.com/jspyo-keti/mpquic-ns3/issues/51) |
| 10 | 손실 감지 타이머 재설정 | `quic-socket-base.cc` 2460 | 응답이 없으면 만료 | ACK를 받을 때마다 다시 걸림 → ACK만 오가면 **TLP·RTO가 끝내 울리지 않음** (`ho_fade` 미완료의 주원인) | 코드, 실행(로그 1회, 5-seed 시계열) | [#43](https://github.com/jspyo-keti/mpquic-ns3/issues/43) |
| 11 | 재전송 패킷에 ACK 누적 | `quic-socket-tx-buffer.cc` 325·345, `quic-socket-base.cc` 1326 | 재전송 때 ACK는 새로 하나만 | 저장된 패킷에 ACK가 덧붙어 **재전송할 때마다 커짐**(5 B → 40 KB 이상) → `ho_fade` 1회에서 assert로 프로그램 중단 | 코드, 실행(1회). 중단 직전 단계는 추정 | [#44](https://github.com/jspyo-keti/mpquic-ns3/issues/44) |
| 12 | 초기화되지 않은 OLIA 변수 | `quic-socket-base.h` 139~140 | 같은 seed면 같은 결과 | `m_bytesBeforeLost1/2`가 쓰레기 값으로 시작 → **같은 명령을 반복해도 결과가 달라지고 완료 여부까지 바뀜** | 코드, 실행(3개 조건) | [#41](https://github.com/jspyo-keti/mpquic-ns3/issues/41) |
| 13 | 멈춘 경로가 남은 OLIA 증가량 | `mp-quic-congestion-ops.cc` 240~242, `quic-socket-base.cc` 2385 | 남은 경로의 cwnd가 회복 | 멈춘 경로의 속도가 합계에 남아 증가량이 1 B 미만 → 정수 버림으로 0 → **P1 cwnd가 최소값에 고정** | 코드, 실행(1회) | [#48](https://github.com/jspyo-keti/mpquic-ns3/issues/48) |
| 14 | IP 조각화 | `quic-socket-base.cc` 137 (`MaxPacketSize` 1460) | UDP 데이터그램이 MTU 안에 들어감 | 1,460 B에 헤더가 더 붙어 MTU 1,500 B를 넘음 → **가득 찬 데이터 패킷이 매번 IP 조각 2개로 나뉨** (RFC 9000 §14 위반) → 패킷 단위 손실률이 약 2배로 작용 | 코드, 실행 | [#49](https://github.com/jspyo-keti/mpquic-ns3/issues/49) |
| 15 | 데이터 패킷의 MP_ACK 동봉 | `quic-socket-base.cc` 1324, `mp-quic-subflow.h` 99 | 새로 받은 것이 있을 때 ACK를 얹음 | 받은 번호 목록을 비우지 않음 → **데이터 패킷의 99.9%에 MP_ACK가 붙고 72% 이상이 중복** | 코드, 실행(1회) | [#50](https://github.com/jspyo-keti/mpquic-ns3/issues/50) |
| 16 | 스트림 수신 버퍼 | `quic-stream-rx-buffer.cc` 172~222, `quic-stream-base.cc` 478 | 순서대로 앱에 전달 | 순서 번호를 보지 않고 맨 앞부터 꺼냄 → **데이터 유실**, 잘못된 내용 전달 | 코드, 실행(1개 조건, 3회) | [#45](https://github.com/jspyo-keti/mpquic-ns3/issues/45) |
| 17 | 재전송 패킷 크기 | `quic-socket-base.cc` `DoRetransmit` | 패킷 하나는 최대 크기까지 | 손실된 데이터를 모두 합쳐 한 패킷으로 보냄(7,310 B) → IP 조각 여러 개 | 코드, 실행(1개 조건) | [#57](https://github.com/jspyo-keti/mpquic-ns3/issues/57) |
| 18 | OLIA 경로 사이 조정 | `quic-socket-base.cc` `GetOliaAlpha`, `mp-quic-congestion-ops.cc` `OnPacketAckedCC` | 좋은 경로의 cwnd를 키우고 가장 큰 cwnd를 줄임 | 경로 0이 항상 "cwnd가 가장 큰 경로"에 들고, 줄여야 할 때도 늘림 → **P0 cwnd가 작아지면 회복이 어려움** | 코드, 실행 | [#61](https://github.com/jspyo-keti/mpquic-ns3/issues/61) |
| 19 | `MAX_DATA`와 손실 감지 타이머 | `quic-socket-base.cc` `SendDataPacket` | 응답이 없으면 만료 | `MAX_DATA`를 보낼 때마다 다시 걸림 → **서버가 끊긴 경로를 알아채지 못하고 계속 보냄**(#67 뒤에 드러남) | 코드, 실행 | [#80](https://github.com/jspyo-keti/mpquic-ns3/issues/80) |

### 실행 확인 조건

- 시나리오: dominating(P0 5 Mbps/50 ms, P1 10 Mbps/10 ms), MinRTT, OLIA, 5,242,800 B, seed 1.
- 급단절: 3.0~8.0 s 동안 P1 중간 링크(n6–n9) 양쪽 장치의 수신 손실률 1(양방향 완전 단절), 8 s에 원래 손실률로 복구.
- 비교용으로 같은 시드에서 단절 없이 한 번 더 실행했다.
- 저장소 파일은 바꾸지 않았다. `scratch/wns3-mpquic-two-path.cc`를 복사해 단절과 관찰 기능(1 ms마다 클라이언트 경로 상태 기록, 링크별 송신 패킷, 앱 수신 바이트)만 붙인 별도 프로그램을 컨테이너 `/tmp/abrupt`에서 따로 컴파일해 돌렸다. `NS_LOG=QuicSocketBase=level_info`를 켰다.
- 재현 명령: `cd /tmp/abrupt/brk && LD_LIBRARY_PATH=/workspace/mpquic/build/lib ../abrupt-break-test --Seed=1 --BreakPath=1 --BreakStart=3 --BreakEnd=8`

---

## 1. RTO 백오프: `^`가 XOR

> **수정됨**(2026-12-28, #47). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/47-timer-ops.md`

```cpp
// quic-socket-base.cc  SetReTxTimeout
1447    else
1448      {
1449        NS_LOG_LOGIC ("RTO");
1450        alarmDuration = m_subflows[pathId]->m_tcb->m_smoothedRtt + 4 * m_subflows[pathId]->m_tcb->m_rttVar
1451                      + m_subflows[pathId]->m_tcb->m_maxAckDelay;
1452        alarmDuration = std::max (alarmDuration, m_subflows[pathId]->m_tcb->m_kMinRTOTimeout);
1453        alarmDuration = alarmDuration * (2 ^ m_subflows[pathId]->m_tcb->m_rtoCount);
1454        m_subflows[pathId]->m_tcb->m_alarmType = 3;
1455      }
```

- 의도는 `2`의 `m_rtoCount` 제곱(1, 2, 4, 8, …)배다. C++에서 `^`는 거듭제곱이 아니라 비트 XOR이다.
- `2 ^ n`은 n = 0, 1, 2, 3, 4, 5, 6, 7일 때 2, 3, 0, 1, 6, 7, 4, 5다.
- RTO가 울리면 패킷 2개를 보내는데(`ReTxTimeout` 1545~1571), 보낼 때마다 `SendDataPacket` → `SetReTxTimeout`으로 타이머를 다시 건다. `m_rtoCount++`(1570)는 그 뒤에 있다. 그래서 n번째 RTO 뒤 타이머는 증가 전 횟수로 계산되고, 실제 간격은 다음과 같다.

| RTO 순서 | 타이머 계산에 쓰인 `m_rtoCount` | 배수 |
|---|---|---|
| 첫 RTO까지 | 0 | ×2 |
| 1번째 RTO 뒤 | 0 | ×2 |
| 2번째 RTO 뒤 | 1 | ×3 |
| 3번째 RTO 뒤 | 2 | **×0 (즉시)** |
| 4번째 RTO 뒤 | 3 | ×1 |

- 영향: 연속 RTO 간격이 지수로 늘지 않고 불규칙하다. 네 번째 RTO는 대기 없이 바로 울린다. 다만 지금은 6번 문제 때문에 완전 단절 시 RTO 단계까지 가지 못하는 경우가 있다.
- 수정안: `alarmDuration * (1 << m_rtoCount)`. 횟수가 커질 때의 상한도 함께 정해야 한다.

## 2. 핸드셰이크 타이머 백오프: 같은 XOR

> **수정됨**(2026-12-28, #47). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/47-timer-ops.md`

```cpp
// quic-socket-base.cc  SetReTxTimeout
1427        alarmDuration = std::max (alarmDuration + m_subflows[pathId]->m_tcb->m_maxAckDelay,
1428                                  m_subflows[pathId]->m_tcb->m_kMinTLPTimeout);
1429        alarmDuration = alarmDuration * (2 ^ m_subflows[pathId]->m_tcb->m_handshakeCount);
1430        m_subflows[pathId]->m_tcb->m_alarmType = 0;
```

- 1번과 같은 XOR이다.
- 영향: 핸드셰이크 재전송 자체가 구현되어 있지 않아(`ReTxTimeout` 1499~1504, `RetransmitAllHandshakePackets` 1502줄 주석 처리) 지금 실험에서는 의미가 없다. 핸드셰이크 손실을 다루게 되면 문제가 된다.
- 수정안: `(1 << m_handshakeCount)`.

## 3. TLP 대기 시간: `3 / 2`가 정수 나눗셈

> **수정됨**(2026-12-28, #47). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/47-timer-ops.md`

```cpp
// quic-socket-base.cc  SetReTxTimeout
1439    else if (m_subflows[pathId]->m_tcb->m_tlpCount < m_subflows[pathId]->m_tcb->m_kMaxTLPs)
1440      {
...
1443        alarmDuration = std::max ((3 / 2) * m_subflows[pathId]->m_tcb->m_smoothedRtt + m_subflows[pathId]->m_tcb->m_maxAckDelay,
1444                                  m_subflows[pathId]->m_tcb->m_kMinTLPTimeout);
1445        m_subflows[pathId]->m_tcb->m_alarmType = 2;
```

- `3 / 2`는 정수끼리의 나눗셈이라 1이다. TLP 대기 시간은 1.5 × SRTT가 아니라 1 × SRTT이고, 하한은 `kMinTLPTimeout` 10 ms(422)다.
- `m_maxAckDelay`는 갱신 코드가 주석 처리되어(`mp-quic-congestion-ops.cc` 157~160) 항상 0이다.
- 영향: TLP가 의도보다 이르게 울린다. 4번 때문에 SRTT가 0이면 10 ms로 떨어진다.
- 수정안: `m_smoothedRtt * 3 / 2` 또는 `1.5 * m_smoothedRtt` (컴파일 확인 안 함).

## 4. SRTT·RTTVAR 갱신: 계수가 모두 0

> **수정됨**(2026-12-28, #46). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/46-srtt.md`

```cpp
// mp-quic-congestion-ops.cc  UpdateRtt  (quic-congestion-ops.cc 161~172도 같음)
165    if (tcbd->m_smoothedRtt == Seconds (0))
166      {
167        tcbd->m_smoothedRtt = latestRtt;
168        tcbd->m_rttVar = latestRtt / 2;
169      }
170    else
171      {
172        Time rttVarSample = Time (
173          std::abs ((tcbd->m_smoothedRtt - latestRtt).GetDouble ()));
174        tcbd->m_rttVar = 3 / 4 * tcbd->m_rttVar + 1 / 4 * rttVarSample;
175        tcbd->m_smoothedRtt = 7 / 8 * tcbd->m_smoothedRtt + 1 / 8 * latestRtt;
176      }
```

- `3 / 4`, `1 / 4`, `7 / 8`, `1 / 8`이 모두 정수 나눗셈이라 0이다. 그래서 다음이 반복된다.
  1. SRTT가 0이면 165줄 분기로 SRTT = 최근 표본, RTTVAR = 표본/2.
  2. 다음 표본에서 174~175줄이 SRTT = 0, RTTVAR = 0으로 만든다.
  3. 그다음 표본에서 다시 1번.
- 영향
  - SRTT가 평균이 아니라 "최근 표본"과 "0"을 번갈아 가진다.
  - SRTT가 0일 때 TLP 대기 시간은 10 ms(`kMinTLPTimeout`), RTO는 200 ms(`kMinRTOTimeout`)로 떨어진다.
  - SRTT를 읽는 스케줄러(MinRTT 등)는 0과 표본값을 번갈아 보게 된다. 연구실 스케줄러 5·6번은 이 때문에 자체 EWMA를 쓴다(`mp-quic-scheduler.cc` 347~350 주석).
  - ④ 시계열 수집에서도 `m_smoothedRtt`를 그대로 쓸 수 없다. RTT 표본으로 직접 계산해야 한다.
- 실행 확인: 급단절 실행에서 P1 SRTT가 2.951 s에 0 ms, 2.986 s에 21 ms였다. 그에 따라 TLP 타이머 간격도 약 10 ms(2.955 → 2.965 → 2.975 s)와 약 21 ms(2.986 → 3.008 → 3.029 s)로 바뀌었다.
- 수정안: `tcbd->m_rttVar = (tcbd->m_rttVar * 3 + rttVarSample) / 4;`, `tcbd->m_smoothedRtt = (tcbd->m_smoothedRtt * 7 + latestRtt) / 8;` (컴파일 확인 안 함). 두 파일을 함께 고쳐야 한다.

## 5. 시간 기반 손실 판정 비율: `9 / 8`이 1.0

> **수정됨**(2026-12-28, #47). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/47-timer-ops.md`

```cpp
// quic-socket-base.cc
176      .AddAttribute ("kTimeReorderingFraction", "Maximum reordering in time space before time based loss detection considers a packet lost",
177                     DoubleValue (9 / 8),
...
418      m_kReorderingThreshold (3),
419      m_kTimeReorderingFraction (9 / 8),
420      m_kUsingTimeLossDetection (
421        false),
```

- `9 / 8`이 정수 나눗셈이라 1이고, 그 뒤에 double로 바뀌어 1.0이 된다.
- 영향: 시간 기반 손실 판정(`kUsingTimeLossDetection`)이 꺼져 있어 지금은 쓰이지 않는다. 켜면 1.125 × SRTT가 아니라 1.0 × SRTT로 판정한다(4번 때문에 SRTT 자체도 맞지 않는다).
- 수정안: `9.0 / 8`.

## 6. TLP 횟수 증가 순서: 세 번째 타이머가 아무것도 하지 않음

> **수정됨**(2026-12-28, #42). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/42-timer-off.md`

```cpp
// quic-socket-base.cc  ReTxTimeout
1533    else if (m_subflows[pathId]->m_tcb->m_alarmType == 2 && m_subflows[pathId]->m_tcb->m_tlpCount < m_subflows[pathId]->m_tcb->m_kMaxTLPs)
1534      {
1535        // Tail Loss Probe. Send one new data packet, do not retransmit - IETF Draft QUIC Recovery, Sec. 4.3.2
1536        SequenceNumber32 next = ++m_subflows[pathId]->m_tcb->m_nextTxSequence;
1537        NS_LOG_INFO ("TLP triggered");
1538        uint32_t s = std::min (ConnectionWindow (pathId), GetSegSize ());
1539        // cancel pacing to send packet immediately
1540        m_pacingTimer.Cancel ();
1541  
1542        SendDataPacket (next, s, m_connected,pathId);
1543        m_subflows[pathId]->m_tcb->m_tlpCount++;
1544      }
1545    else if (m_subflows[pathId]->m_tcb->m_alarmType == 3)
```

- `SendDataPacket`(1542)이 데이터 패킷을 보내며 `SetReTxTimeout`으로 타이머를 다시 건다(1385~1388). 그 시점에는 `m_tlpCount`가 아직 1이라 1439줄 조건이 참이고, **두 번째 TLP 뒤에도 TLP 타이머(alarmType 2)가 걸린다**. 그 뒤 1543줄에서 `m_tlpCount`가 2가 된다.
- 이 타이머가 울리면 `m_tlpCount`(2) < `kMaxTLPs`(2)가 거짓이고 alarmType이 3도 아니다. 그래서 **아무것도 보내지 않고 타이머도 다시 걸지 않는다**.
- 그 뒤 RTO 타이머가 걸리려면 그 경로로 다른 패킷이 나가거나 그 경로의 ACK가 와야 한다. 완전 단절에서는 cwnd가 차 있어 스케줄러가 그 경로에 데이터를 배정하지 않고, ACK도 오지 않는다. 결국 타이머가 영영 걸리지 않는다.
- 실행 확인 (P1 급단절 3~8 s)

| 시각(s) | 클라이언트 P1 상태 |
|---|---|
| 2.997 | P1 마지막 수신(서버 → 클라이언트) |
| 3.007 | TLP 1 → P1으로 1502 B 송신, 사라짐 |
| 3.029 | TLP 2 → P1으로 1502 B 송신, 사라짐. 다시 걸린 타이머는 alarmType 2 |
| 3.050 | "ReTxTimeout Expired"만 찍히고 송신 없음. 이후 `tlpCount=2`, `rtoCount=0`, `alarmType=2`, **타이머 꺼짐**이 30 s까지 유지 |
| 8.0 | 링크 복구. P1로 나가는 패킷이 없어 돌아오는 ACK도 없음 |

  - P1 in-flight 5,885 B > cwnd 2,920 B라 가용창이 없어 스케줄러도 P1을 고르지 않았다.
  - P1에 묶인 데이터는 끝내 재전송되지 않았다. 앱 수신은 3.059 s에 976,290 B에서 멈췄고 30 s까지 완료되지 않았다(같은 시드의 단절 없는 실행은 13.68 s에 완료).
  - P0은 30 s까지 계속 데이터를 보냈지만(수신 2.47 MB), 수신 쪽은 P1 구간이 비어 앱에 넘기지 못했다(HoL).
- 영향: 급단절 시나리오에서는 단절이 끝나도 경로가 살아나지 않고 전송이 끝나지 않는다. 이전에 관찰한 "끊긴 경로를 복구 뒤에도 다시 쓰지 않음, 2경로 중 하나가 끊기면 120초 안에 안 끝남"과 같은 현상이다. 3~4주차 급단절 실험의 직접적인 제약이다.
- 수정안: `m_tlpCount++`를 `SendDataPacket` 앞으로 옮긴다. RTO 분기의 `m_rtoCount++`(1570)도 같은 이유로 앞으로 옮길지 함께 정한다. 이렇게 하면 1번의 실제 배수 순서도 바뀐다.

## 7. 경로 번호 매핑: 활성 경로 목록의 순번을 경로 번호로 씀

> **수정됨**(2026-12-23, #51, 브랜치 `fix/51-path-id`). 아래는 수정 전 코드 기준이다. 바뀐 내용은 `../CHANGES.md` 참고.

```cpp
// mp-quic-scheduler.cc  GetNextPathIdToUse
111  MpQuicScheduler::GetNextPathIdToUse()
112  {
113    m_subflows = m_socket->GetActiveSubflows();
114    std::vector<double> tosend(m_subflows.size(), 0.0);
```

```cpp
// quic-socket-base.cc
3337  QuicSocketBase::GetActiveSubflows()
...
3341    for (uint16_t i = 0; i < m_subflows.size(); i++)
3342    {
3343      if (m_subflows[i]->m_subflowState == MpQuicSubFlow::Active){
3344        sflows.insert(sflows.end(), m_subflows[i]);

// quic-socket-base.cc  SendPendingData
1044    std::vector<double> sendP = m_scheduler->GetNextPathIdToUse();
1045  
1046    for (uint8_t sendingPathId = 0; sendingPathId < sendP.size(); sendingPathId++)
1047    {
1048      uint32_t availableWindow = AvailableWindow (sendingPathId);
```

- 스케줄러는 Active 경로만 모은 목록의 순번으로 비율을 돌려준다. 소켓은 그 순번을 그대로 `m_subflows[i]`의 경로 번호로 쓴다.
- Active 경로가 앞 번호부터 빈틈없이 이어질 때만 둘이 일치한다. 지금 코드에서는 경로를 빼는 기능이 없어 항상 일치한다.
- 영향: ho_mbb처럼 실행 중 P0을 Active에서 빼면 순번이 밀린다. 스케줄러가 "순번 0(실제 P1)"에 준 비율이 소켓에서는 P0에 적용된다.
- 수정안: 스케줄러가 순번 대신 `m_flowId`(경로 번호)로 결과를 돌려주거나, 소켓이 순번을 `GetActiveSubflows()[i]->m_flowId`로 바꿔 쓴다.

## 8. ACK 전용 패킷 판별: MP_ACK만 담은 패킷에도 ACK를 보냄

> **수정됨**(2026-12-28, #50). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/50-mp-ack.md`

### 규약

RFC 9000 §13.2.1: ACK 프레임만 담은 패킷은 non-ack-eliciting이다. non-ack-eliciting 패킷에 대한 응답으로 non-ack-eliciting 패킷을 보내면 안 된다(MUST NOT). ACK에 ACK를 하면 끝없이 주고받게 되기 때문이다. 그런 패킷의 번호를 나중에 다른 ACK에 함께 실어 확인하는 것은 허용된다. Multipath QUIC의 경로별 ACK 프레임(MP_ACK)도 마찬가지다.

### 코드

원래 ns-3 QUIC 모듈은 아래 검사로 이 규칙을 지킨다.

```cpp
// quic-l5-protocol.cc  DispatchRecv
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
// quic-subheader.cc
1425  QuicSubheader::IsAck () const
1426  {
1427    return m_frameType == ACK;
1428  }
```

```cpp
// quic-socket-base.cc  ReceivedData
2827      m_subflows[pathId]->m_receivedPacketNumbers.push_back (quicHeader.GetPacketNumber ());
2828      onlyAckFrames = m_quicl5->DispatchRecv (p, address);
...
2843    if (onlyAckFrames == 1 && !unsupportedVersion)
2844      {
2845        m_lastReceived = Simulator::Now ();
2846        NS_LOG_DEBUG ("Call MaybeQueueAck");
2847        MaybeQueueAck (pathId);
2848      }
```

- 멀티패스를 넣으면서 ACK는 모두 `CreateMpAck`(MP_ACK, 0x1A)로 만들게 바뀌었다(`OnSendingAckFrame` 2234). 그런데 259줄 검사는 그대로이고, `IsAck()`는 일반 ACK(0x0D)만 참으로 본다. MP_ACK 판별 함수 `IsMpAck()`(1653)는 정의만 있고 쓰는 곳이 없다.
- 그래서 MP_ACK만 담은 패킷도 "ACK가 아닌 내용이 있음"으로 판정되고 2847줄 `MaybeQueueAck`가 불린다. 마지막 ACK 뒤로 3번째 패킷이면 즉시(`> 2`, 1196), 아니면 25 ms 뒤(`kDelayedAckTimeout`, 1210~1212) `SendAck`가 ACK 전용 패킷을 보낸다.

### 덧붙일 사항

- **MAX_DATA**: ACK 패킷 11개 중 1개에는 MAX_DATA 프레임이 함께 실린다(`OnSendingAckFrame` 2242~2251, `m_maxDataInterval` 10). MAX_DATA는 원래 ACK를 받아야 하는 프레임이므로 그 패킷에 ACK하는 것은 정상이다. 259줄을 고쳐도 이 경우는 ACK가 나간다.
- **얹어 보낸 ACK는 카운터를 초기화하지 않음**: 데이터 패킷에 ACK를 얹어도(`SendDataPacket` 1324~1328) 지연 ACK 카운터와 타이머는 그대로다(초기화는 `SendAck` 1233~1237에서만 함). 그래서 데이터를 보내는 쪽도 ACK 전용 패킷을 따로 보낸다.

### 영향

1. **데이터를 보내는 클라이언트가 ACK 전용 패킷을 보낸다** (코드, 실행). 서버는 데이터를 보내지 않으므로 서버가 보내는 ACK 패킷은 MP_ACK만 담고 있다. 규약대로라면 클라이언트는 MAX_DATA가 실린 서버 ACK에만 반응해야 한다.
2. **ACK에 대한 ACK 자체는 RTT·cwnd를 갱신하지 않는다** (코드). ACK 전용 패킷은 sent list에 들어가지 않는다(`UpdateAckSent`, `quic-socket-tx-buffer.cc` 762~771은 바이트 수만 더함). 그래서 이를 확인하는 ACK는 새로 확인된 데이터가 0이고, `"Received an ACK to ack an ACK"`(2445) 로그만 남긴다.
3. **그 ACK 한 번에서는 RTT 측정과 손실 판정이 미뤄진다** (코드). ACK 전용 패킷도 데이터와 같은 경로 패킷 번호를 쓴다(`SendAck` 1244 `++m_nextTxSequence`). 서버 MP_ACK의 가장 큰 확인 번호가 이 ACK 전용 번호이면 다음과 같이 된다.
   - RTT: 가장 큰 확인 번호와 새로 확인된 가장 큰 데이터 패킷 번호가 달라 측정을 건너뛴다(`mp-quic-congestion-ops.cc` 110~121).
   - 손실 판정: 손실 표시는 `OnAckUpdate`에서만 한다. 이 함수는 sent list에서 가장 큰 확인 번호를 찾아야 판정을 시작하는데(tx-buffer 480~485), 없으니 아무것도 표시하지 않는다. `DetectLostPackets`(tx-buffer 615)는 이미 표시된 것을 모으기만 한다.
   - cwnd·in-flight: 확인된 데이터 패킷은 정상 처리되므로 영향이 없다.
   - 다음 ACK의 가장 큰 번호가 데이터 패킷이면 정상으로 돌아온다. 영구히 빠지는 것이 아니라 그 ACK 한 번에서 RTT 표본이 하나 줄고 손실 판정이 늦어진다.
   - 클라이언트의 ACK 전용 패킷도 서버의 "3개째 즉시 ACK" 카운트에 들어간다. 그 패킷이 3번째가 되면 서버가 곧바로 ACK를 보내고, 그 ACK의 가장 큰 번호가 바로 그 ACK 전용 패킷이 된다. 그래서 드문 일이 아니다. 정확한 빈도는 측정하지 않았다.
4. **전송이 끝난 뒤의 ACK 핑퐁은 정상 완료 시 사실상 없다** (코드).
   - 정상 완료 때 클라이언트는 마지막 데이터 ACK를 받는 시점에 닫힌다. 모든 sent list가 비고 앱 데이터가 0이면 `Close()`(2337~2342) → CLOSING(`FlushOnClose` 기본 true, 1698~1701) → CONNECTION_CLOSE 송신(986~989)이다. 이후 받는 패킷에는 ACK하지 않는다.
   - 유휴 타이머 재시작도 영향이 없다. `IdleTimeout` 기본값이 300 s(104~107)이고 시뮬레이션은 30 s에 끝난다.
   - 그래서 이 버그는 주로 **전송 중** ACK 전용 패킷이 추가로 오가는 형태로 나타난다. 연결이 닫히지 않는 경우(예: 6번처럼 한 경로가 영구히 막힌 경우)에만 데이터가 끝난 뒤에도 이어질 수 있다(추정). 이때 한 방향 간격은 정확히 25 ms가 아니라 약 2 × (25 ms + 편도 지연)이다.

### 실행 확인 (로그 집계)

급단절 실행 로그 중 단절 전 정상 구간(1~3 s)만 집계했다.

| 노드 | ACK 전용 패킷 송신 (`Send ACK packet`) | 새 데이터 0인 ACK 수신 (`ACK to ack an ACK`) | ACK 프레임 처리 (`Process ACK`) |
|---|---|---|---|
| 클라이언트(4) | **131** | 61 | 313 |
| 서버(5) | 276 | 807 | 807 |

- 클라이언트가 데이터를 보내면서도 ACK 전용 패킷을 131개 보냈다. 규약대로라면 MAX_DATA가 실린 서버 ACK(276 ÷ 11 ≈ 25개)에 대해서만 보내야 한다.
- 클라이언트가 받은 ACK 중 61개는 새로 확인된 데이터가 없었다. 서버 ACK가 클라이언트의 ACK 전용 패킷만 확인한 경우로, 영향 3번 상황이 실제로 생긴다. RTT를 건너뛴 횟수는 해당 로그(혼잡 제어 컴포넌트)를 켜지 않아 세지 않았다.
- 서버 쪽 807/807은 정상이다. 서버는 데이터를 보내지 않으므로 받는 ACK에 새로 확인될 데이터가 없다.

### 수정안 (세미나 안건)

```cpp
// quic-l5-protocol.cc 259
// before
      if (!sub.IsAck ())
// after
      if (!sub.IsAck () && !sub.IsMpAck ())
```

- 요인 분석에서 수정 전·후를 비교한다. 비교 지표는 처리량보다 ACK 전용 패킷 수, RTT 표본 수, 손실 판정 횟수가 직접적이다.

## 9. 소켓 Trace 연결: 경로 0 외 모든 경로가 같은 Trace

> **수정됨**(2026-12-23, #51, 브랜치 `fix/51-path-id`). 아래는 수정 전 코드 기준이다. 바뀐 내용은 `../CHANGES.md` 참고.

```cpp
// mp-quic-path-manager.cc  InitialSubflow0 (경로 0)
89    ok = sFlow->m_tcb->TraceConnectWithoutContext ("CongestionWindow", MakeCallback (&QuicSocketBase::UpdateCwnd, m_socket));
...
91    ok = sFlow->m_tcb->TraceConnectWithoutContext ("SlowStartThreshold", MakeCallback (&QuicSocketBase::UpdateSsThresh, m_socket));
...
93    ok = sFlow->m_tcb->TraceConnectWithoutContext ("RTT", MakeCallback (&QuicSocketBase::TraceRTT0, m_socket));
```

```cpp
// mp-quic-path-manager.cc  AddSubflowWithPeerAddress (클라이언트 쪽 추가 경로)
139    ok = sFlow->m_tcb->TraceConnectWithoutContext ("CongestionWindow", MakeCallback (&QuicSocketBase::UpdateCwnd1, m_socket));
...
141    ok = sFlow->m_tcb->TraceConnectWithoutContext ("SlowStartThreshold", MakeCallback (&QuicSocketBase::UpdateSsThresh1, m_socket));
...
143    ok = sFlow->m_tcb->TraceConnectWithoutContext ("RTT", MakeCallback (&QuicSocketBase::TraceRTT1, m_socket));
```

```cpp
// mp-quic-path-manager.cc  AddSubflow (서버 쪽 추가 경로) — Trace 연결 없음
100  MpQuicPathManager::AddSubflow(Address localAddress, Address peerAddress, uint8_t pathId)
...
114    m_socket->SubflowInsert(sFlow);
115    m_socket->AddPath(localAddress, peerAddress, pathId);
116    m_socket->SendAddAddress(localAddress, pathId);
117    
118    return sFlow;
```

- 경로 0은 소켓의 `CongestionWindow`·`SlowStartThreshold`·`RTT0`, 그 밖의 경로는 **모두** `CongestionWindow1`·`SlowStartThreshold1`·`RTT1`에 연결된다.
- 서버 쪽에서 만드는 경로(`AddSubflow`)는 Trace를 연결하지 않는다.
- 영향
  - 경로가 3개 이상이면(four-path) `CongestionWindow1`에 여러 경로 값이 섞인다. 지금 2경로 실험은 문제없다.
  - 서버 쪽 소켓의 `CongestionWindow1`에는 아무것도 오지 않는다.
  - 경로별 시계열이 필요하면 서브플로우 객체의 `CWindow` Trace(생성자 `mp-quic-subflow.cc` 83~84에서 모든 경로에 연결됨)나 각 경로 `m_tcb`의 Trace에 직접 연결하면 된다(④ 문서 참고). 이 방법은 `src/quic` 수정 없이 실험 프로그램에서 할 수 있다.
- 수정안: 경로 번호별로 Trace를 따로 두거나, 경로 번호를 함께 넘기는 Trace로 바꾼다. 실험 프로그램 쪽 우회가 가능하므로 우선순위는 낮다.

---

## 10. 손실 감지 타이머 재설정: ACK를 받을 때마다 다시 걸림

> **수정됨**(2026-12-28, #43). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/43-timer-restart.md`

`OnReceivedAckFrame`의 마지막 줄(2460)이 새로 확인된 데이터가 있는지와 상관없이 `SetReTxTimeout (pathId)`를 부른다. "ACK에 대한 ACK"를 받아도 타이머가 처음부터 다시 시작된다.

- 8번 때문에 데이터가 없어도 ACK 전용 패킷이 계속 오간다. 그 간격이 타이머보다 짧으면 타이머는 만료되지 않는다.
- 열화 구간의 큰 RTT 표본이 SRTT에 그대로 남으면(4번) 타이머가 길어져 이 상태에 들어가기 쉽다.
- 미확인 패킷 1~4개가 재전송되지 않아 앱 수신이 멈춘다(HoL).
- 6번과의 차이: 6번은 타이머가 **꺼진 채** 남고, 10번은 타이머가 **켜져 있지만 계속 미뤄진다**.

실행 확인 (wifi5g `ho_fade`, MinRTT, seed 4, 앱 시각 7.2~9.9 s, 링크 복구 뒤)

| 항목 | 값 |
|---|---|
| P0 타이머 길이 | 278 ms |
| 타이머를 다시 건 간격 | 평균 30 ms, 최대 34 ms (89회) |
| P0 in-flight | 1,478 B, 60 s까지 그대로 |
| 앱 수신 | 3.46 s에 7,050,304 B에서 멈춤 |

```bash
cd /tmp && LD_LIBRARY_PATH=/workspace/mpquic/build/lib /workspace/mpquic/build/scratch/mpquic-sched-lab/mpquic-sched-lab \
  --profile=wifi5g --scenario=ho_fade --hoStart=2.0 --hoDur=2.0 --maxSimTime=10 --commStart=1.0 --CcType=1 \
  --BLambda=200 --BVar=0 --SchedulerType=1 --Seed=4 --nsLog=quic-info   # ns-log.txt의 "Alarm after"
```

5-seed(`w3-check`, 2026-12-22)의 `ho_fade` 미완료 37회 중 36회가 같은 끝 상태다(P0 in-flight > 0, 타이머 켜짐, 60 s까지 작은 패킷만 오감). `drone_none` EAT seed 2는 P1에서 같은 상태다(1,474 B). 타이머가 미뤄지는 것을 로그로 직접 본 것은 위 1회다. 미확인 패킷이 순번 차이(3개)로 손실 판정되지 않는 이유는 확인하지 않았다.

나머지 1회(`wifi5g_ho_fade` BLEST seed 2)는 다르다. 두 경로 모두 in-flight 0인데 4,218 B가 모자란 채 끝났다. 원인은 16번이다.

## 11. 재전송할 때마다 옛 ACK가 쌓여 패킷이 커짐 → 프로그램 중단

> **수정됨**(2026-12-23, #44). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/44-retx-copy.md`

`drone_ho_fade` EAT seed 4가 앱 시각 약 12.3 s에 중단됐다(종료 코드 -6). 5-seed 280회 중 1회다.

```
assert failed. cond="m_frameType >= PADDING and m_frameType <= PATH_ABANDON", file=../src/quic/model/quic-subheader.cc, line=563
```

호출 경로(gdb): `QuicSubheader::Deserialize`(563) ← `QuicL5Protocol::DisgregateRecv`(376) ← `DispatchRecv`(240) ← `QuicSocketBase::ReceivedData`(2828)

### 원인 (코드에서 확인)

```cpp
// quic-socket-tx-buffer.cc  NextStream0Sequence, NextSequence
325/345   Ptr<Packet> toRet = outItem->m_packet;      // 보낸 목록에 저장된 패킷과 같은 객체
// quic-socket-base.cc  SendDataPacket
1326      p->AddAtEnd (OnSendingAckFrame (pathId));   // 저장된 패킷에도 ACK가 붙음
```

손실로 판정되면 `Retransmission`이 저장된 패킷을 통째로(옛 ACK 포함) 다시 보낼 목록에 넣고, 보낼 때 새 ACK를 또 붙인다. 그래서 재전송할 때마다 커진다.

서버의 재전송 크기(앱 시각, `--nsLog=quic-info`)

| 시각(s) | 재전송할 바이트 | 새 ACK를 붙인 크기 |
|---|---|---|
| 6.53127 | 5 | 90 |
| 6.53224 | 90 | 180 |
| 6.82285 | 545 | 605 |
| 7.02776 | 4,642 | 4,681 |
| 7.10346 | 21,004 | 21,042 |
| 7.21222 | 40,697 | 40,712 |

`m_sentSize`가 4,294,966,089로 찍힌 것도 같은 원인과 맞는다. 더할 때는 ACK가 붙기 전 크기, 뺄 때는 붙은 뒤 크기라서 0 아래로 내려가 32비트가 넘친 값이다.

### 중단까지의 과정 (마지막 단계는 추정)

1. 서버가 앱 7 s대에 1초 동안 P0로 42,492개를 보낸다. 전체 113,811개 중 53,969개가 1,480 B를 넘어 IP 조각으로 나뉜다. 이렇게 많이 보내는 이유는 확인하지 않았다.
2. 16비트 IP ID가 한 바퀴 돈다. ID 14696은 7.41514 s(1,913 B)와 12.05550 s(47,989 B)에 두 번 쓰였다. 조각 보관 시간은 30 s다.
3. **추정**: ID가 같은 서로 다른 패킷의 조각이 섞여 조립된다. 잘못된 ACK 프레임에서 정상 블록 목록이 조각 경계(1,480 B) 근처에서 끊기고 다른 목록이 이어진 것은 확인했다. 섞이는 순간을 직접 기록하지는 않았다.
4. 깨진 위치를 프레임 종류로 읽어 assert에 걸린다.

- 영향: 280회 중 ACK 방향 큐 드롭이 1,000개를 넘은 실행은 이 1회뿐이다. 중단되지 않는 실행에서도 재전송 패킷에 옛 ACK가 섞일 수 있다(코드상 같은 경로, 크기는 재지 않음).
- 수정안: 보낼 때 저장된 패킷의 복사본을 쓴다(`toRet = outItem->m_packet->Copy ()`, 두 곳).

```bash
mpquic-sched-lab --profile=drone --scenario=ho_fade --hoStart=2.0 --hoDur=2.0 --maxSimTime=60 --commStart=1.0 \
  --CcType=1 --BLambda=200 --BVar=0 --SchedulerType=5 --Seed=4      # 크기 증가만 볼 때는 --maxSimTime=7.3 --nsLog=quic-info
```

## 12. 초기화되지 않은 OLIA 변수: 같은 seed인데 결과가 달라짐

> **수정됨**(2026-12-23, #41). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/41-olia-init.md`

`QuicSocketState`의 `m_bytesBeforeLost1`, `m_bytesBeforeLost2`(`quic-socket-base.h` 139~140)를 생성자가 초기화하지 않는다. `GetOliaAlpha`(`quic-socket-base.cc` 3364)가 두 값 중 큰 값으로 가장 좋은 경로를 고르므로, 그 경로에서 손실이 두 번 나서 두 값이 모두 바뀔 때까지 메모리에 남아 있던 값이 cwnd에 영향을 준다.

앱 0.026 s의 P1 `m_bytesBeforeLost2`는 실행마다 865072752, 1425430128, 1083274864 등으로 달랐고 P0는 0이었다.

실행 확인: drone `ho_mbb_emul` seed 1, `--maxSimTime=6`, 6회씩. 저장소 밖 복사본에서 P1의 두 값을 0으로 둔 것과 비교했다.

| 스케줄러 | 그대로 실행한 앱 수신 바이트 | 0으로 초기화 |
|---|---|---|
| RR | 9,369,582 / 9,389,798 / 9,394,130 / 9,431,674 | 6회 모두 9,457,661 |
| EAT | 9,163,059 / 9,164,503 / 9,165,947 / 9,246,822 | 6회 모두 8,985,434 |

- 처음 찾은 계기: `w3-check` seed 1을 시각화를 켜고 다시 돌렸더니 56회 중 이 두 조건만 결과가 달랐다. 시각화를 꺼도 달라진다.
- 위 두 조건의 차이는 앱 수신량 기준 1% 안팎이지만, **조건에 따라 완료 여부까지 바뀐다.** drone `ho_mbb_emul` ECF seed 4(`--maxSimTime=60`)를 8회 돌리니 7회는 41.37 s에 완료, 1회는 6,859,674 B에서 멈춰 미완료였다(2026-12-23). `w3-check`에 기록된 실행도 미완료다. 이 조건은 0으로 초기화해 비교하지 않았다.
- 영향: 수정 전·후를 같은 seed로 짝지어 비교할 때 이 차이가 섞인다. OLIA(`CcType=1`)만 이 값을 쓴다.
- 수정안: 생성자에서 두 값을 0으로 초기화한다. 고치면 OLIA 결과의 숫자가 달라지므로 1~2주차 기준선도 다시 만들어야 한다.

## 13. OLIA: 멈춘 경로가 합계에 남아 남은 경로의 cwnd가 늘지 않음

> **수정됨**(2026-12-28, #48). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/48-olia-stalled.md`

```cpp
// quic-socket-base.cc 2385: 모든 서브플로우를 더함. 멈춘 경로도 마지막 cwnd와 RTT로 계산됨
sum_rate += m_subflows[pid]->GetRate();
// mp-quic-congestion-ops.cc 240~242
double increase = (tcbd->m_cWnd/tcbd->m_segmentSize/pow(tcbd->m_lastRtt.Get().GetSeconds(),2))/pow(sum_rate,2)
                + alpha/(tcbd->m_cWnd/tcbd->m_segmentSize);
tcbd->m_cWnd += fabs(increase)*tcbd->m_segmentSize;   // cwnd는 정수, 1 B 미만은 버려짐
```

실행 확인: drone `ho_blackout` RR seed 1(P0는 앱 2.0 s에 단절, 6번 때문에 복구 뒤에도 멈춤)

| 앱 시각(s) | P0 cwnd / RTT (멈춘 값) | P1 cwnd / RTT | 확인된 패킷당 P1 증가량 | P0를 합계에서 빼면 |
|---|---|---|---|---|
| 3 | 32,693 B / 12.9 ms | 5,239 B / 51.3 ms | 0.53 B | 487 B |
| 5~15 | 같음 | 2,920 B / 51.3 ms | 0.36 B | 730 B |
| 20~50 | 같음 | 2,920 B / 65.1 ms | 0.23 B | 730 B |

- 증가량은 시계열 값으로 위 식을 계산한 것이다(alpha = 0으로 둠). 실제 cwnd도 5 s부터 50 s까지 2,920 B(패킷 2개)에서 움직이지 않는다.
- 모든 경로를 합하는 것 자체는 OLIA의 정의다. 문제는 멈춘 경로를 빼지 않는 것과 1 B 미만을 버리는 것이 겹친 데 있다.
- 영향: P0가 끊기면 살아 있는 P1도 느려진다. 6번을 고쳐 P0가 살아나면 줄어들 수 있으나 확인하지 않았다.
- 수정안: 응답이 없는 경로를 합계에서 빼거나, 1 B 미만 증가분을 모아 두었다가 더한다.

## 14. IP 조각화: 데이터 패킷이 MTU를 넘어 매번 둘로 나뉨

> **수정됨**(2026-12-28, #49). 핸드오버 실험 프로그램의 패킷 크기를 1,400 B로 정했다. 아래는 수정 전 기준이다. 수정 내용: `fix/49-packet-size.md`

발표 자료의 10번 항목이다(이 문서의 10번과 다름).

### 규약

RFC 9000 §14: "UDP datagrams MUST NOT be fragmented at the IP layer." 경로 MTU를 모르면 1,200 B보다 큰 데이터그램을 보내지 않는 것이 권장된다(SHOULD NOT).

### 코드와 크기

`MaxPacketSize` 기본값 1460(`quic-socket-base.cc` 137)은 헤더를 뺀 내용의 크기다. TCP의 MSS와 같은 값이지만 QUIC·UDP 헤더와 ACK가 더 붙는다.

| 구성 | ACK 없음 | 가장 흔한 경우 | ACK가 조금 큰 경우 |
|---|---|---|---|
| QUIC 내용 (STREAM + MP_ACK) | 1,460 | 1,469 | 1,474 |
| + QUIC 헤더 22 + UDP 8 | 1,490 | 1,499 | 1,504 |
| + IP 20 | 1,510 | 1,519 | 1,524 |
| IP 조각 | 1,500 + 30 | 1,500 + 39 | 1,500 + 44 |

ACK를 얹지 않아도 1,510 B라 MTU 1,500 B를 넘는다. 15번을 고쳐도 조각화는 남는다. 1~2주차를 포함해 원래 코드부터 같은 동작이다.

### 손실률에 주는 영향

조각 하나만 잃어도 QUIC 패킷 전체를 잃는다.

| 손실 단위 | 실험 | QUIC 패킷 손실률 | 조각화 영향 |
|---|---|---|---|
| 바이트 | 1~2주차 | `1 - (1-p)^L`. 8e-6에서 1,520 B면 1.21%, 조각 2개 합계 1,543 B면 1.23% | **거의 없음** |
| IP 패킷 | 3주차 핸드오버 | `1 - (1-p)²` ≈ 2p | **약 2배** |

실행 확인: wifi5g `none`, RR, OLIA, 25 MB, seed 1~5. `MaxPacketSize`만 1400으로 줄여 비교했다. src는 바꾸지 않았다.

| | 1460 (지금) | 1400 |
|---|---|---|
| `fct_s` 중앙값 (seed 1~5) | 9.25 (7.91, 9.25, 10.38, 9.84, 9.12) | 6.58 (6.09, 6.58, 6.32, 8.29, 6.73) |
| P0 손실 / QUIC 패킷 수 (설정 0.05%) | 72 / 73,278 = 0.098% | 42 / 66,893 = 0.063% |
| P0 재전송 QUIC 패킷 | 67 | 34 |

- P0 손실이 설정값의 약 2배라는 계산과 맞는다. 줄이면 재전송이 절반이 되고 전송은 약 29% 빨라졌다.
- P1(설정 0.1%)은 같은 조건에서 26 / 26,172 = 0.099%로, 계산값 0.2%보다 적게 나왔다. seed 5개로는 P1의 2배를 확인하지 못했다.
- 다른 스케줄러와 핸드오버 시나리오에서는 비교하지 않았다.

### 그 밖의 영향

- 로그의 `loss_pkts`는 IP 조각 단위, `retrans_pkts`는 QUIC 패킷 단위라 바로 비교할 수 없다.
- 11번의 강제 종료는 IP 조각이 잘못 합쳐진 것으로 추정한다. 다만 그때의 패킷은 최대 48 KB라 `MaxPacketSize`만 줄여서는 막을 수 없다.

### 수정안 (세미나 안건)

실험 인자 `--ns3::QuicSocketBase::MaxPacketSize=1400`이면 된다. src를 고칠 필요가 없지만 1~3주차 결과와 직접 비교할 수 없게 된다. 지금 값을 유지한다면 손실률을 "IP 패킷 기준"이라고 밝힌다.

## 15. 데이터 패킷마다 MP_ACK를 얹음: 받은 번호 목록을 비우지 않음

> **수정됨**(2026-12-28, #50). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/50-mp-ack.md`

발표 자료의 11번 항목이다(이 문서의 11번과 다름).

```cpp
// quic-socket-base.cc  SendDataPacket
1324  if (withAck && !m_subflows[pathId]->m_receivedPacketNumbers.empty ())
1326      p->AddAtEnd (OnSendingAckFrame (pathId));
```

- `m_receivedPacketNumbers`는 받을 때 추가만 하고(2689, 2723, 2745, 2765, 2827) **지우는 코드가 없다**. 서버에서 패킷을 하나라도 받으면 그 뒤로 조건이 항상 참이다.
- 연결된 뒤에는 `withAck`(`m_connected`)도 항상 참이다. 그래서 새로 받은 것이 없어도 같은 ACK를 다시 붙인다.

### 8번과의 관계

발표 자료에는 8번(ACK에 대한 ACK)과 관련된 것으로 적었지만, **코드상 별개다**. 받은 번호는 ACK 전용 패킷인지 판별하기(2828) 전에 목록에 들어간다(2827). 8번을 고쳐도 목록은 비지 않으므로 동봉은 그대로다. 8번을 고친 빌드로 돌려 본 것은 아니다.

### 실행 확인

wifi5g `none`, RR, seed 1, 5 MB, 클라이언트 로그(`--nsLog=quic-info`)

| 항목 | 값 |
|---|---|
| 데이터 패킷 | 3,480 |
| MP_ACK가 붙은 것 | 3,475 (99.9%) |
| 그중 직전 ACK 이후 받은 패킷이 하나도 없는 것 | 2,509 (72.2%) |

- 72.2%는 최소값이다. 두 경로를 구분하지 않고 셌으므로, 다른 경로에서 받은 경우도 "받은 것 있음"에 들어갔다.
- 앞서 시각화 실행에서 센 서버 도착 MP_ACK는 P0 14,208개, P1 6,044개였다.

### 영향

- 규약 위반은 아니다. RFC 9000 §13.2.1은 새로 확인할 패킷이 있을 때 ACK를 함께 보내라고 권하고(SHOULD), 중복을 금지하지는 않는다.
- 헤더 부담은 작다. 가장 흔한 크기 기준 패킷당 9 B로 약 0.6%다. 손실이 많으면 ACK 블록이 늘어 더 커진다.
- **11번이 일어나는 조건이다.** 붙인 ACK가 저장된 패킷에 남기 때문에, 자주 붙일수록 재전송 패킷이 커진다.
- 목록이 계속 길어지는데 ACK를 만들 때마다 전체를 정렬한다(2198). 시뮬레이션이 느려질 수 있다(시간은 재지 않음).

### 수정안 (세미나 안건)

마지막 ACK 뒤에 새로 받은 패킷이 있을 때만 얹고, 상대가 확인한 ACK 범위는 목록에서 지운다(RFC 9000 §13.2.4). 급한 문제는 아니다. 11번을 먼저 고친다.

## 16. 스트림 수신 버퍼: 순서 번호를 보지 않고 꺼내 데이터가 유실됨

> **수정됨**(2026-12-23, #45). 아래는 수정 전 코드 기준이다. 확인한 H3 4회 모두에서 43~111 KB가 유실되고 있어 영향은 아래 설명보다 컸다. 수정 내용: `fix/45-rx-offset.md`

`wifi5g_ho_fade` BLEST seed 2가 조기 종료로 끝난 원인이다. 25,000,000 B 중 4,218 B가 앱에 도착하지 않았고, 3회 돌려도 같다(2026-12-23).

```cpp
// quic-stream-base.cc  Recv
473  std::pair<uint64_t, uint64_t> offSetLength = m_rxBuffer->GetDeliverable (m_recvSize);   // 순서 번호가 이어지는 조각의 길이
477      Ptr<Packet> payload = m_rxBuffer->Extract (offSetLength.second);                    // 목록 맨 앞부터 꺼냄
478      m_recvSize += offSetLength.second;                                                  // 실제로 꺼낸 크기가 아님
```

1. 재전송된 조각의 경계가 처음과 다르면, 이미 앱에 넘긴 범위의 조각이 버퍼 앞에 남는다.
2. `Extract`(`quic-stream-rx-buffer.cc` 172~222)는 순서 번호를 보지 않으므로 이 지난 조각을 먼저 꺼낸다.
3. 다음 조각이 남은 길이보다 크면 요청보다 적게 꺼내고 멈춘다.
4. `m_recvSize`에는 요청한 길이가 더해져 차이가 유실된다. 보내는 쪽은 모두 ACK받았으므로 다시 보내지 않는다.

확인: 로그(`--nsLog=quic-info`)의 조각 도착 순서로 버퍼를 재현했다. 모자란 11번 모두 `Extract`가 돌려준 크기가 재현값과 같고, 합도 4,218 B다. 조각 자체는 온전했다(머리말과 내용의 합이 받은 패킷 크기와 같음).

- 같은 실행에서 지난 조각이 섞였지만 크기는 맞은 경우가 45번 더 있다. 바이트 수로는 드러나지 않고 앱에 잘못된 내용이 넘어간다. 다른 실행에서도 생기는지는 확인하지 않았다.
- 6·10번과 다르다. 양쪽 모두 끝난 것으로 알고 있어 타이머를 고쳐도 해결되지 않는다.
- 수정안: 기대하는 순서 번호부터 꺼내고, 지난 조각은 버리고, 겹친 앞부분은 잘라 낸다. `m_recvSize`에는 실제로 꺼낸 크기를 더한다.

```bash
mpquic-sched-lab --profile=wifi5g --scenario=ho_fade --hoStart=2.0 --hoDur=2.0 --maxSimTime=60 --commStart=1.0 \
  --CcType=1 --BLambda=200 --BVar=0 --SchedulerType=2 --Seed=2      # summary.csv의 rx_bytes = 24,995,782
```

## 17. 재전송: 손실된 데이터를 모두 합쳐 패킷 하나로 보냄

> **수정됨**(2026-12-23, #57). 아래는 수정 전 코드 기준이다. 수정 내용: `fix/57-retx-size.md`

2026-12-23에 #44를 고치고 확인하다가 찾았다. `DoRetransmit`이 손실된 바이트의 합을 `SendDataPacket`의 최대 크기로 그대로 넘긴다.

```cpp
// quic-socket-base.cc  DoRetransmit
  uint32_t toRetx = m_txBuffer->Retransmission (next, pathId);     // 손실된 데이터 전체
  ...
  SendDataPacket (next, toRetx, m_connected,pathId);               // GetSegSize () 제한 없음
```

- 확인: drone `ho_fade` EAT seed 2에서 7,299 B를 한 패킷으로 재전송(시뮬레이션 8.041 s, #44까지 고친 빌드).
- 영향: IP 조각이 여러 개로 나뉘고, 그중 하나만 잃어도 재전송 전체를 다시 잃는다.
- 수정안: 패킷 하나를 `GetSegSize ()`로 제한하고 나머지는 `SendPendingData`가 보내게 한다.

## 세미나 안건

1. 6번(TLP 횟수 순서)은 급단절 실험을 막는 문제다. 시뮬레이터를 고칠지(`m_tlpCount++` 위치 이동), 시나리오 범위를 조정할지 정한다. 고친다면 1번(XOR)과 함께 고칠지도 정한다.
2. 4번(SRTT)과 3번(TLP 1.5배)은 타이머와 MinRTT 계열 스케줄러 판단에 모두 영향을 준다. 고치면 1~2주차 기준선을 다시 만들어야 한다.
3. 8번(ACK 판별)은 한 줄 수정이다. 수정 전·후 비교를 요인 분석 항목에 넣을지 정한다.
4. 7번(경로 번호)은 ho_mbb에서 경로를 빼는 기능을 넣을 때 함께 고쳐야 한다.
5. 10번(타이머 재설정)은 완전 단절이 없는 `ho_fade`에서도 절반 이상을 미완료로 만든다. 6번만 고쳐서는 `ho_fade`가 풀리지 않을 수 있으므로 6·8·10번을 함께 논의한다.
6. 11번(ACK 누적)은 두 줄 수정이다. 6·10번과 함께 고칠지, 해당 실행만 제외할지 정한다.
7. 12번(초기화 누락)은 버그 수정 전·후 비교의 전제라서 가장 먼저 고칠지 정한다. 고치면 기준선을 다시 만들어야 한다.
8. 13번(OLIA 증가량)은 6번을 고친 뒤에도 남는지 보고 정한다.
9. 14번(IP 조각화)은 `MaxPacketSize`를 1400으로 줄일지, 지금 값을 두고 손실률을 IP 패킷 기준이라고 밝힐지 정한다. 줄이면 1~3주차 결과를 다시 만들어야 한다.
10. 15번(MP_ACK 동봉)은 11번을 고친 뒤에 정한다.
11. 2·5·9번은 지금 실험에 영향이 없거나 실험 프로그램 쪽에서 우회할 수 있다. 기록만 유지한다.

## 18. OLIA: 경로 사이 조정이 일어나지 않음

> **수정됨**(2026-12-28, #61). 원인, 수정 내용, 결과: `fix/61-olia-alpha.md`

## 19. MAX_DATA가 손실 감지 타이머를 계속 다시 시작함

> **수정됨**(2026-12-29, #80). 원인, 수정 내용, 결과: `fix/80-max-data-timer.md`
