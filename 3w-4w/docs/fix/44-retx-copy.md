# #44 재전송 패킷에 옛 ACK가 쌓임 (버그 11번)

- 상태: 완료(2026-12-23)
- 비교 결과: `results/20261223_fix/02-44/`

## 문제
전송 버퍼가 **저장해 둔 패킷 자체**를 돌려주고, 소켓이 거기에 ACK를 붙였다. 재전송할 때 옛 ACK가 붙은 채로 나가고 새 ACK가 또 붙어 패킷이 계속 커졌다.

## 수정
`quic-socket-tx-buffer.cc`의 `NextStream0Sequence`, `NextSequence`

```cpp
// before
      Ptr<Packet> toRet = outItem->m_packet;
// after
      Ptr<Packet> toRet = outItem->m_packet->Copy ();     // the caller adds an ACK; keep it out of the stored packet
```

저장한 크기에 ACK가 섞이지 않으므로 `inflight_bytes`와 OLIA의 증가량도 데이터 크기만으로 계산된다.

## 검증
- 시험 `mp-quic-recovery`(1,000 B를 5번 잃고 재전송, 매번 50 B를 덧붙임)
  - 수정 전: 1,004 → 1,254 B로 커져 실패. 수정 후: 항상 1,004 B
- 이슈의 명령(drone `ho_fade` EAT seed 4): 정상 종료(rc 0)
  - **단, #41 이후에는 고치기 전 빌드도 강제 종료되지 않는다.** 패킷 순서가 바뀌어 그 상황이 생기지 않기 때문이다. 이 수정의 근거는 단위 시험이다.

seed 1, 56회 비교(#41 → #44)

| 종료 유형 | 전 | 후 |
|---|---|---|
| 완료 | 17 | 17 |
| 조기 종료 | 1 | 0 |
| 멈춤(타이머 꺼짐) | 28 | 28 |
| 멈춤(타이머 켜짐) | 10 | 11 |

멈춤은 이 버그와 관계가 없다(#42, #43). 완료가 바뀐 H1 실행은 작은 변화에도 뒤집히는 조건이다.

## 확인하다 찾은 것
고친 뒤에도 7,310 B짜리 패킷이 있었다. 손실된 데이터를 모두 합쳐 패킷 하나로 보내는 다른 버그다(17번, #57).
