# #46 SRTT·RTTVAR 계산의 계수가 모두 0 (버그 4번)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/05-46/`

## 문제
`3 / 4`, `1 / 4`, `7 / 8`, `1 / 8`이 정수 나눗셈이라 모두 0이다. SRTT와 RTTVAR가 표본을 받을 때마다 0이 됐다.

## 수정
`mp-quic-congestion-ops.cc`, `quic-congestion-ops.cc`의 `UpdateRtt`

```cpp
// before
      tcbd->m_rttVar = 3 / 4 * tcbd->m_rttVar + 1 / 4 * rttVarSample;
      tcbd->m_smoothedRtt = 7 / 8 * tcbd->m_smoothedRtt + 1 / 8 * latestRtt;
// after
      tcbd->m_rttVar = (3 * tcbd->m_rttVar + rttVarSample) / 4;
      tcbd->m_smoothedRtt = (7 * tcbd->m_smoothedRtt + latestRtt) / 8;
```

## 검증
- 단위 시험 `mp-quic-recovery`: 표본을 차례로 넣은 값이 손으로 계산한 값과 같다(NewReno, OLIA)
- `timeseries.csv`의 SRTT(코드 값)가 첫 값 뒤에 0으로 떨어진 기록: #57 20,240개 → #43까지 고친 결과 0개
- seed 1, 56회 비교(#57 → #46): 완료 18 → 21

| 시나리오 | 완료 |
|---|---|
| 정상 | 14 → **11** |
| `ho_fade` | 4 → 10 |
| `ho_blackout`, `ho_mbb_emul` | 0 → 0 |

**이 단계만으로는 정상 시나리오가 나빠진다.** drone 정상의 RR, EAT, MinRTT-multi가 약 7 MB에서 멈춘다. #42까지 고치면 셋 다 다시 완료된다.
