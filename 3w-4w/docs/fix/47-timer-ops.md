# #47 타이머 계산식의 연산자 오류 (버그 1, 2, 3, 5번)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/06-47/`

## 문제
| 식 | 의도 | 실제 |
|---|---|---|
| `2 ^ count` (RTO, 핸드셰이크) | 2의 거듭제곱 | XOR. 네 번째 RTO가 바로 울린다 |
| `(3 / 2) * SRTT` (TLP) | 1.5배 | 1배 |
| `9 / 8` (시간 기반 손실 판정) | 1.125 | 1.0 |

## 수정
`quic-socket-base.cc`

```cpp
// before
      alarmDuration = alarmDuration * (2 ^ m_subflows[pathId]->m_tcb->m_rtoCount);
      alarmDuration = std::max ((3 / 2) * m_subflows[pathId]->m_tcb->m_smoothedRtt + ...
                   DoubleValue (9 / 8),
// after
      alarmDuration = Backoff (alarmDuration, m_subflows[pathId]->m_tcb->m_rtoCount);   // d * 2^count, 최대 60초
      alarmDuration = std::max (3 * m_subflows[pathId]->m_tcb->m_smoothedRtt / 2 + ...
                   DoubleValue (9.0 / 8),
```

핸드셰이크 타이머도 `Backoff`를 쓴다. 60초 상한은 RFC 6298 2.5절을 따랐다.

## 검증
- 단위 시험 `mp-quic-recovery`: TLP와 RTO의 대기 시간
- RTO 간격이 2배씩 느는지는 RTO가 실제로 쓰이는 #42 뒤에 확인했다(`42-timer-off.md`)
- seed 1, 56회 비교(#46 → #47): 완료 21 → 13

| 시나리오 | 완료 |
|---|---|
| 정상 | 11 → **10** |
| `ho_fade` | 10 → **3** |
| `ho_blackout`, `ho_mbb_emul` | 0 → 0 |

**이 단계만으로는 더 많이 멈춘다.** #42, #43과 함께 써야 한다. drone `ho_fade` MinRTT-multi 1회는 실행 제한 900초를 넘겨 중단됐다. 원인은 확인하지 않았고, #42 뒤에는 완료된다.
