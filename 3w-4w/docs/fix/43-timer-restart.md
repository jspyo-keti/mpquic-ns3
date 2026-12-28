# #43 ACK를 받을 때마다 타이머가 밀림 (버그 10번)

- 상태: 완료(2026-12-28)
- 비교 결과: `results/20261223_fix/08-43/`

## 문제
1. 새로 확인된 것이 없는 ACK에도 타이머를 다시 걸었다. 그런 ACK가 타이머보다 자주 오면 끝내 울리지 않는다.
2. 손실 판정이 "가장 큰 확인 번호의 패킷"을 보낸 목록에서 찾은 뒤에야 시작됐다. ACK만 담은 패킷도 번호를 쓰지만 목록에는 없어서, 그 번호가 가장 크면 손실을 찾지 못했다.

## 수정
`quic-socket-base.cc` `OnReceivedAckFrame`

```cpp
// before
  SetReTxTimeout (pathId);
// after
  if (!ackedPackets.empty ())
    {
      SetReTxTimeout (pathId);
    }
```

`quic-socket-tx-buffer.cc` `OnAckUpdate`

```cpp
// before
          else if (outstanding && !(*sent_it)->m_sacked)
// after
          else if ((*sent_it)->m_packetNumber.GetValue () < largestAcknowledged && !(*sent_it)->m_sacked)
```

두 번째는 이슈에 없던 원인이다. 첫 번째만 고치면 손실을 찾지 못하는 경우가 남아 함께 고쳤다.

## 검증
- 단위 시험 `mp-quic-recovery`: 가장 큰 확인 번호가 ACK 전용 패킷일 때의 손실 판정
- seed 1, 56회 비교(#42 → #43): 완료 30 → 42

| 시나리오 | #42 → #43 | 참고: #57 (네 이슈 수정 전) |
|---|---|---|
| 정상 | 13 → **14** | 14 |
| `ho_fade` | 9 → **14** | 4 |
| `ho_blackout` | 8 → **14** | 0 |
| `ho_mbb_emul` | 0 → 0 | 0 |

- 이슈의 조건(wifi5g `ho_fade` MinRTT seed 4)은 #42에서 이미 완료됐다. 완료 시각은 앱 시각 기준 #42 19.8초, #43 18.5초다.
- 단위 시험 `quic-tx-buffer`와 `quic-header`는 실패하지만, 네 이슈를 고치기 전(`2d80796`)에도 같았다.
