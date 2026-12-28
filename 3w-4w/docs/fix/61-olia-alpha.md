# #61 OLIA: 경로 사이 조정(alpha)이 일어나지 않음 (버그 18번)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/13-61/`, `results/20261223_fix/diag-50/`(wifi5g 정상, seed 1~3)

## 문제
OLIA는 "가장 좋은 경로인데 cwnd가 작은 경로"를 키우고 "cwnd가 가장 큰 경로"를 줄인다. 코드는 두 군데가 달랐다.

1. 최댓값이 바뀔 때마다 경로를 목록에 넣고 앞의 것을 지우지 않았다. 처음 비교하는 경로 0은 항상 두 목록에 모두 들어가, 경로 0이 좋은 경로일 때 조정값이 0이 됐다.
2. cwnd를 줄여야 할 때(증가량이 음수) `fabs` 때문에 같은 크기만큼 늘렸다.

그래서 P0의 cwnd가 한번 작아지면 되돌아오지 못했다. RTT가 짧은 P0를 고르는 스케줄러(MinRTT, BLEST, ECF, Peekaboo)가 특히 느렸다.

기준 문서: draft-khalili-mptcp-congestion-control-05 2~3절

## 수정
`quic-socket-base.cc` `GetOliaAlpha`. 좋은 경로 목록(`B`)도 같은 방식으로 고쳤다.

```cpp
// before
      if (m_subflows[i]->m_tcb->m_cWnd > maxCwnd)
      {
        maxCwnd = m_subflows[i]->m_tcb->m_cWnd;
        M.push_back(i);
      }
// after
      if (m_subflows[i]->m_tcb->m_cWnd > maxCwnd)
      {
        maxCwnd = m_subflows[i]->m_tcb->m_cWnd;
        M.clear();        // only the paths with the largest value stay in the set
      }
      if (m_subflows[i]->m_tcb->m_cWnd == maxCwnd)
      {
        M.push_back(i);
      }
```

`mp-quic-congestion-ops.cc` `OnPacketAckedCC`

```cpp
// before
        tcbd->m_cWnd += fabs(increase)*tcbd->m_segmentSize;
// after
        int64_t cWnd = (int64_t) tcbd->m_cWnd.Get () + (int64_t) (increase*tcbd->m_segmentSize);
        tcbd->m_cWnd = (uint32_t) std::max (cWnd, (int64_t) tcbd->m_kMinimumWindow);
```

## 검증
- 단위 시험 `mp-quic-recovery`: 좋은 경로가 0번이든 1번이든 alpha가 +0.5, -0.5다. alpha가 음수면 cwnd가 줄고 최소값 아래로는 내려가지 않는다. 두 시험 모두 이번에 추가했고, alpha 시험은 수정 전 코드에서 실패하는 것을 확인했다
- seed 1, 56회 비교(#67 → #61): 완료 56 → 56. 완료 시간이 1% 넘게 빨라진 것 37회, 느려진 것 6회

wifi5g 정상, seed 1~3의 완료 시간(초)

| 스케줄러 | #67 | #61 |
|---|---|---|
| MinRTT | 14.8 ~ 19.6 | 8.8 ~ 9.8 |
| BLEST | 17.6 ~ 38.2 | 9.2 ~ 10.2 |
| ECF | 19.3 ~ 25.6 | 8.7 ~ 9.5 |
| Peekaboo | 12.2 ~ 17.7 | 8.8 ~ 9.2 |

- 느려진 6회는 모두 1.1초 이내다(`ho_mbb_emul`의 RR, BLEST 등).
- P0 cwnd 중앙값(wifi5g 정상, BLEST, seed 1): 7 KB → 39 KB

## 알아 둘 점
- **원본 MPQUIC 코드와 동작이 다르다.** 1~2주차 재현 브랜치(`feat/w1-w2-base`, `feat/w1-w2-packet-loss`)에는 넣지 않았다. 두 결과의 OLIA 수치를 직접 비교하면 안 된다.
- **초안과 다른 점이 하나 남아 있다.** 초안은 확인된 바이트 수에 비례해 cwnd를 늘리는데, 코드는 ACK 하나에 여러 패킷이 확인돼도 한 패킷분만 늘린다(`OnAckReceived`의 `m_inCCAvoid`). 이 이슈의 범위가 아니라 고치지 않았다.
