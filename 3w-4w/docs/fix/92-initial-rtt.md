# #92 RTT 표본이 없으면 타이머가 RTT를 0으로 계산함

- 상태: 완료(2026-12-30). #97과 함께 머지. 끄는 속성은 없다
- 비교: EAT, `--Seed=1 --RngRun=101~120`(겹치지 않는 난수 20개), 시나리오 10개. 원본은 보관하지 않는다

## 문제
경로를 쓰기 시작해 첫 RTT를 재기 전에는 SRTT가 0이다. 손실 감지 타이머가 이 0을 그대로 써서 최소 시간 만에 울렸다. `ho_mbb_emul`에서 P1의 첫 ACK는 약 237 ms 뒤에 오는데, 타이머는 약 200 ms 만에 단절로 판단했다. 잃은 패킷이 없는데 P1의 창이 2패킷이 됐다.

RFC 9002 6.2.2절은 초기 RTT로 333 ms를 권한다.

## 수정
`quic-socket-base.cc` `SetReTxTimeout`. `kDefaultInitialRtt`의 기본값도 100 → 333 ms로 바꿨다.

```cpp
// before
      alarmDuration = std::max (3 * m_subflows[pathId]->m_tcb->m_smoothedRtt / 2 + ...

// after
  const bool noSample = m_subflows[pathId]->m_tcb->m_smoothedRtt.IsZero ();
  const Time srtt = noSample ? m_subflows[pathId]->m_tcb->m_kDefaultInitialRtt : m_subflows[pathId]->m_tcb->m_smoothedRtt;
  const Time rttVar = noSample ? m_subflows[pathId]->m_tcb->m_kDefaultInitialRtt / 2 : m_subflows[pathId]->m_tcb->m_rttVar;
      alarmDuration = std::max (3 * srtt / 2 + ...
```

## 검증
- 단위 시험 `mp-quic-recovery`의 `TimerWithoutSampleTestCase`
- 직접 바뀐 값: P1의 첫 RTT 표본 전에 울린 타이머가 모든 실행에서 0이 됐다(7종, seed 1~5, 350회. 수정 전 최대 3회). 350회 모두 완료

완료 시간의 변화(EAT, 같은 난수끼리 비교한 중앙값, 괄호는 95% 구간)

| 시나리오 | wifi5g #92 | wifi5g #92 + #97 | drone #92 | drone #92 + #97 |
|---|---|---|---|---|
| `none` | +0.6% | +0.7% (0.5 ~ 0.9) | +1.0% | +0.9% (0.7 ~ 1.0) |
| `ho_fade` | +7.1% | +5.5% (3.6 ~ 7.5) | +6.3% | +5.4% (3.9 ~ 7.1) |
| `ho_blackout` | +1.4% | +1.2% (0.9 ~ 1.4) | +1.1% | +0.9% (0.5 ~ 1.4) |
| `ho_mbb` | +3.7% | +3.6% (3.3 ~ 4.1) | +4.1% | +4.1% (3.2 ~ 4.6) |
| `ho_mbb_emul` | -13.2% | **-13.4%** (-17.4 ~ -11.3) | -11.2% | **-11.5%** (-13.4 ~ -10.4) |

## 알아 둘 점
- **`ho_fade`와 `ho_mbb`는 느려진다.** 수정을 한쪽에만 넣어 보면(난수 10개) 클라이언트만 고칠 때 -0.3 ~ +0.7%, 서버만 고칠 때 +3.2 ~ +7.9%다. 수정 전에는 서버의 타이머가 너무 일찍 울려 불필요한 패킷을 보냈고, 거기 실린 ACK가 OLIA의 창 회복을 앞당긴 것으로 보인다. 버그가 준 이득이라 되살리지 않는다.
- **이 수정 전의 결과와 섞어 비교하면 안 된다.** `20261229_w3_handover_fix+viz`는 수정 전 코드다.
- **40 MB가 넘는 전송은 시작 직후 멈춘다(2,785 B).** `Close ()`가 전송 중인 패킷만 보고, 보내지 않고 남은 데이터를 확인하지 않는다. 원래 있던 버그이고, 전에는 일찍 울린 타이머의 패킷이 전송 중이라 드러나지 않은 것으로 보인다. 수정 전에도 이런 전송은 39.8 MB에서 멈춰 완료되지 않았다. 25 MB와 20 MB 전송에는 영향이 없다. 아직 고치지 않았다.
