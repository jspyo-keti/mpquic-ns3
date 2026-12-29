# #81 경로를 닫을 때 이미 보낸 패킷 처리 (RFC 10069 3.4절)

- 상태: 완료(2026-12-29)
- 비교 결과: `results/20261223_fix/23-81-mbb/`(`ho_mbb` 14회), `23-81/`(기존 시나리오 56회). 앞 단계는 `22-80-mbb/`, `22-80/`

## 문제
`ho_mbb`는 5초에 P0를 닫으면서 미확인 데이터를 전부 바로 P1로 다시 보냈다. P0 링크는 살아 있어 이미 보낸 패킷이 그 뒤에 도착하지만 ACK를 보내지 않았다. 도착한 데이터도 한 번 더 보낸 셈이다.

## 동작 (사용자 결정, 2026-12-29)

| 시점 | 동작 |
|---|---|
| 닫기 시작 | P0로 새로 보내지 않는다. `PATH_ABANDON`은 P1로 보낸다. 이미 보낸 데이터는 기다린다 |
| P0 패킷이 늦게 도착 | 받은 쪽이 P1로 바로 ACK한다 |
| 그 ACK를 받음 | 확인된 데이터는 다시 보내지 않는다. 손실로 판단된 데이터만 P1로 보낸다 |
| 1 PTO 뒤 | 그때까지 확인되지 않은 데이터를 P1로 보낸다 |
| 상대의 `PATH_ABANDON`을 받고 3 PTO 뒤 | 상태를 지우고 `Closed`가 된다 |

- PTO는 `SRTT + max (4 × RTTVAR, 1 ms) + ACK 지연`이고 쓰는 경로 중 가장 큰 값이다. RTT 표본이 없으면 초기 RTT의 2배(0.2초)다.
- 닫는 경로의 ACK와 손실은 혼잡 제어에 반영하지 않는다.
- 1 PTO 규칙은 RFC에 없다. RFC는 상태를 지울 때 남은 패킷을 손실로 보라고만 한다. 3 PTO까지 앱이 멈추지 않도록 앞당겼다.

## 수정

| 파일 | 내용 |
|---|---|
| `quic-socket-base.{h,cc}` | `AbandonPath`, `OnReceivedPathAbandonFrame`, `SendAck`, `MaybeQueueAck`, `OnReceivedAckFrame` 수정. `AckPath`, `GetPathClosePto`, `OnReceivedAckOfClosingPath`, `MoveDataOfClosingPath`, `FinishPathClose` 추가 |
| `quic-socket-tx-buffer.h` | `CleanSentList`를 public으로 옮김 |

```cpp
// before: AbandonPath
      m_txBuffer->DropProbes (pathId);
      m_txBuffer->ResetSentList (pathId, 0);
      m_txBuffer->Retransmission (path->m_tcb->m_nextTxSequence, pathId);

// after: AbandonPath
  Simulator::Schedule (GetPathClosePto (), &QuicSocketBase::MoveDataOfClosingPath, Ptr<QuicSocketBase> (this), pathId);

// before: OnReceivedPathAbandonFrame
      m_subflows[pathId]->m_subflowState = MpQuicSubFlow::Closed;

// after: OnReceivedPathAbandonFrame
      const Time wait = 3 * GetPathClosePto ();
      Simulator::Schedule (wait, &QuicSocketBase::FinishPathClose, Ptr<QuicSocketBase> (this), pathId);
```

구현 중 고친 문제: 앞 패킷만 P1로 옮기면 이미 확인된 뒤 패킷이 P0 목록에 남아 연결이 닫히지 않는다. 옮긴 뒤 `CleanSentList`로 지운다.

## 확인
- 시험 `mp-quic-path-id`: `PathAbandonTestCase` 수정, `PathDrainTestCase` 추가. 구현을 6가지로 망가뜨리면 모두 실패한다.
- 기존 시나리오 56회의 완료 시간과 수신량이 #80과 모두 같다.
- `ho_mbb` 14회 모두 완료. 7종의 범위(seed 1):

| 항목 | wifi5g #80 → #81 | drone #80 → #81 |
|---|---|---|
| 4.9~8초의 P1 재전송 (KB) | 27.7~42.9 → 4.2~9.7 | 13.8~29.1 → 1.4~6.9 |
| 전체 재전송 (KB) | 54~76 → 33~40 | 39~65 → 32~42 |
| 완료 시간 중앙값 (초) | 11.62 → 11.61 | 24.94 → 24.97 |
| 앱 멈춤 (초) | 0.8~0.9 → 0.9~2.0 | 1.7~1.9 → 1.7~2.9 |

5-seed(70회, #80 `22-80-mbb-5seed/`와 `results/20261229_w3_handover_fix+viz/` 비교)

| 항목 | wifi5g #80 → #81 | drone #80 → #81 |
|---|---|---|
| 완료 시간 중앙값 (초) | 14.20 → 14.17 | 20.17 → 20.09 |
| 전체 재전송 중앙값 (KB) | 60 → 40 | 65 → 50 |
| 앱 멈춤 중앙값 / 최대 (초) | 0.9 / 1.8 → 1.0 / 2.0 | 1.3 / 4.7 → 2.0 / 4.9 |
| 멈춤이 0.5초 이상 길어진 실행 | 35회 중 6회 | 35회 중 12회 |

- 0.5초 이상 짧아진 실행은 없다. 70회 모두 P0 상태가 `Active → Closeing → Closed`이고, 닫은 뒤 P0로 새로 나간 데이터는 0 B다.
- **앱 멈춤은 길어질 수 있다.** seed 1에서 1초 안팎으로 늘어난 것은 14회 중 3회다(drone ECF 1.7 → 2.9초, drone EAT 1.9 → 2.8초, wifi5g MinRTT-multi 0.9 → 2.0초). 로그로 본 두 회(drone ECF, wifi5g MinRTT-multi)는 닫은 뒤 바로 확인되지 않은 데이터가 1 PTO를 기다렸다. 급열화 직후라 PTO가 각각 1.9초, 1.2초였다.

## RFC 10069 3.4절 대조

| 내용 | 현재 구현 |
|---|---|
| `PATH_ABANDON` 뒤 그 경로로 보내지 않음 | 맞음 |
| 다른 열린 경로로 `PATH_ABANDON` 전송(권장) | 맞음 |
| 받은 쪽도 `PATH_ABANDON`으로 응답 | 맞음 |
| 경로 번호를 다시 쓰지 않음 | 맞음 |
| 하나뿐인 경로를 닫으라고 받으면 `CONNECTION_CLOSE` | 맞음 |
| 받은 뒤 3 PTO 동안 경로 상태 유지(권장) | 맞음(#81) |
| 닫은 경로의 늦은 패킷을 다른 경로로 ACK(권장) | 맞음(#81) |
| 상태를 지울 때 확인되지 않은 패킷은 손실로 처리 | 맞음(#81) |
| 연결 ID 폐기 | 없음. 경로별 연결 ID 자체가 없다 |

## 남은 제약
- 서버는 RTT 표본이 없어 3 PTO가 0.6초로 고정된다. 이보다 늦게 도착한 패킷은 ACK하지 않으며, 클라이언트가 1 PTO 뒤 다시 보낸다.
- 상대의 `PATH_ABANDON`이 오지 않으면 `Closeing`에 머문다. 데이터는 1 PTO 뒤 옮겨지므로 전송은 계속된다.
