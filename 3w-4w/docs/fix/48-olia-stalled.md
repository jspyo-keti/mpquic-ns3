# #48 OLIA: 멈춘 경로가 다른 경로의 cwnd를 묶음 (버그 13번)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/14-48/`, `results/20261223_fix/diag-50/`(wifi5g 정상, seed 1~3)

## 문제
1. 응답이 없는 경로도 마지막 cwnd와 RTT로 계산해 전체 속도 합계에 넣었다. 합계가 커지면 살아 있는 경로의 증가량이 작아진다.
2. 1 B 미만의 증가량은 정수 cwnd에 더할 때 버려졌다. 작은 증가가 계속돼도 cwnd가 늘지 않았다.

#42, #43, #67을 고친 뒤에도 drone `ho_blackout`에서 단절 뒤 P1의 cwnd가 최소값(2.9 KB) 근처였다.

## 수정
`quic-socket-base.{h,cc}`

```cpp
// before
              sum_rate += m_subflows[pid]->GetRate();
// after: GetOliaSumRate, GetOliaAlpha에서 함께 쓴다
bool
QuicSocketBase::InOliaCoupling (uint8_t i, uint8_t pathId) const
{
  return i == pathId || (m_subflows[i]->m_tcb->m_rtoCount == 0 && !m_subflows[i]->m_tcb->m_pathFailed);
}
```

- RTO 뒤 응답이 없거나 #67에서 끊긴 것으로 판단한 경로를 뺀다. 지금 ACK가 온 경로는 항상 넣는다.
- 속도 합계뿐 아니라 alpha 계산에서도 뺀다. 남겨 두면 #61을 고친 뒤에는 끊긴 P0가 "좋은 경로"로 뽑혀 살아 있는 P1의 cwnd를 줄인다.

`mp-quic-congestion-ops.cc` `OnPacketAckedCC`

```cpp
// before
        int64_t cWnd = (int64_t) tcbd->m_cWnd.Get () + (int64_t) (increase*tcbd->m_segmentSize);
// after
        double bytes = increase*tcbd->m_segmentSize + tcbd->m_cWndFraction;
        tcbd->m_cWndFraction = bytes - std::floor (bytes);
        int64_t cWnd = (int64_t) tcbd->m_cWnd.Get () + (int64_t) std::floor (bytes);
```

## 검증
- 단위 시험 `mp-quic-recovery` 2개 추가. 둘 다 수정 전 코드에서 실패하는 것을 확인했다
  - ACK마다 0.25 B씩 400번 늘리거나 줄이면 cwnd가 100 B 바뀐다
  - 응답이 없는 경로는 속도 합계와 alpha에 들어가지 않는다
- seed 1, 56회 비교(#61 → #48): 완료 56 → 56. 완료 시간은 전체로는 거의 같다(비율의 중앙값 0.999. 1% 넘게 빨라진 것 20회, 느려진 것 18회)

drone `ho_blackout`의 P1 cwnd 중앙값(KB, 실행 전체, seed 1)

| 스케줄러 | #61 | #48 |
|---|---|---|
| RR | 7 | 11 |
| MinRTT | 3 | 8 |
| BLEST | 7 | 14 |

drone `ho_mbb_emul`은 7종 모두 빨라졌다(RR 40.7 → 37.1초, Peekaboo 41.1 → 40.9초).

## 알아 둘 점
drone `ho_mbb_emul`은 여전히 37~41초가 걸린다. 끊긴 뒤 P1의 cwnd 중앙값이 약 17 KB로, 12 Mbps 링크를 채우는 데 필요한 약 75 KB(왕복 50 ms)에 못 미친다. 멈춘 경로와는 다른 원인이다.
