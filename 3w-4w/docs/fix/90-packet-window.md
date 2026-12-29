# #90 창이 1패킷보다 적게 남아도 빠른 경로를 고름

- 상태: 완료(2026-12-29). 속성으로 켠다. **기본값은 끔**(원본과 같은 동작)
- 비교 결과: `results/20261229_w3_fix90_window+viz/`(4종 200회), `results/20261229_w3_fix90_blest_l1+viz/`(BLEST lambda 1, 50회). 수정 전: `results/20261229_w3_handover_fix+viz/`

## 문제
MinRTT, BLEST, ECF, Peekaboo는 빠른 경로에 1바이트라도 창이 남으면 그 경로를 골랐다. 소켓은 가득 찬 패킷만 보내므로 1,400 B보다 적게 남으면 0개를 보낸다. cwnd는 바이트 단위로 늘어 창을 채우면 거의 항상 1~1,399 B가 남는다. 그래서 P0를 고르고 아무것도 보내지 않는 일이 반복되고, P1은 창이 비어 있어도 쓰이지 않았다.

## 수정
`mp-quic-scheduler.{h,cc}`. 네 스케줄러의 조건을 함수 하나로 모았다.

```cpp
// before (네 곳)
  if (m_socket->AvailableWindow (PathId (fastPathId)) > 0){

// after
  if (HasWindow (fastPathId)){

bool
MpQuicScheduler::HasWindow (uint8_t i) const
{
  return m_socket->AvailableWindow (PathId (i)) >= (m_fullPacketWindow ? m_socket->GetSegSize () : 1);
}
```

- 켜는 법: `--ns3::MpQuicScheduler::FullPacketWindow=true`. sweep은 `run_sweep.py --set ns3::MpQuicScheduler::FullPacketWindow=true`(`--set`이 ns-3 속성도 받도록 고쳤다)
- 속성으로 둔 이유: 원본 스케줄러와 동작이 달라지고, 1~2주차 재현과 기존 결과를 그대로 두기 위해서다.
- EAT, MinRTT-multi, RR, 고정 비율은 이 조건을 쓰지 않는다.

## 검증
- 단위 시험 `mp-quic-path-id`의 `PacketWindowTestCase`: 1바이트 모자란 창과 딱 1패킷인 창, 속성을 켤 때와 끌 때, 스케줄러 4종
- 속성을 끄면 7종 14개 조건의 출력이 수정 전과 같다.
- 250회 모두 완료했다.

직접 바뀐 값: P0는 1패킷도 못 보내는데 P1의 창이 놀고 있던 표본(정상, 4종, `fix_metrics.py 90`)

| 스케줄러 | 수정 전 | 수정 후 |
|---|---|---|
| MinRTT | 91.7% | **0%** |
| ECF | 90.5% | **0%** |
| Peekaboo | 92.3% | **0%** |
| BLEST, lambda 200 | 93.9% | 89.0% (아래 "알아 둘 점") |

두 프로파일, seed 1~5의 중앙값이다.

완료 시간 중앙값(초, seed 1~5)

| 스케줄러 | wifi5g 정상 | drone 정상 | 50회의 변화(중앙값) | 빨라짐 / 느려짐(1% 넘게) |
|---|---|---|---|---|
| MinRTT | 8.29 → 6.15 | 8.37 → 6.80 | -9.3% | 42 / 3 |
| ECF | 8.10 → 6.11 | 8.50 → 6.73 | -9.8% | 44 / 3 |
| Peekaboo | 8.62 → 6.28 | 8.59 → 6.99 | -10.8% | 41 / 0 |
| BLEST, lambda 200 | 8.65 → 8.08 | 8.46 → 7.81 | -2.1% | 31 / 2 |
| BLEST, lambda 1 | 8.65 → 6.15 | 8.46 → 6.80 | -10.9% | 42 / 2 |

`ho_mbb_emul`은 거의 바뀌지 않는다(네 스케줄러 모두 중앙값 1% 이내). 끊긴 뒤에는 경로가 하나라 고를 것이 없다.

## 알아 둘 점
- **빨라진 대신 순서를 기다리는 데이터(HoL)가 늘었다.** 수신 버퍼에서 기다리는 데이터의 평균이 2.3~2.6배(BLEST lambda 200은 1.3배)다. P1을 쓰기 시작하면서 EAT, MinRTT-multi, RR과 비슷한 양(정상에서 140~180 KB)이 됐다. 수정 전의 적은 HoL은 P1을 쓰지 않아서 나온 값이다.
- **스케줄러 사이의 차이가 거의 없어진다.** 수정한 MinRTT와 ECF는 MinRTT-multi와 완료 시간이 중앙값 1% 이내다. 큰 파일 하나를 보내면 모든 창이 차기 때문이다.
- **BLEST는 lambda가 결과를 정한다.** lambda 200에서는 느린 경로를 막는 식(`X * lambda > comp`)이 거의 항상 참이다. lambda 1에서는 한 번도 막지 않은 것으로 보인다. 50회 모두 완료 시간이 MinRTT와 똑같다. 두 값 모두 이 조건에서 BLEST의 특징을 보여 주지 못한다.
