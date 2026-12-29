# #80 MAX_DATA를 보낼 때마다 끊김 감지 타이머가 다시 시작됨

- 상태: 완료(2026-12-29)
- 비교 결과: `results/20261223_fix/22-80/`(기존 시나리오 56회), `22-80-mbb/`(`ho_mbb` 14회). 앞 단계는 `19-75c/`, `19-75c-mbb/`

## 문제
`SendDataPacket`이 패킷을 보낼 때마다 손실 감지 타이머를 처음부터 다시 건다. 서버는 데이터를 보내지 않고 `MAX_DATA`만 최대 0.15초 간격으로 보내는데 타이머는 0.2초라서 울리지 않았다. 그래서 P0가 끊긴 것을 모르고 `MAX_DATA`를 계속 P0로 보냈다. `ho_mbb_emul` 14회 중 5회가 그랬다.

## 수정
`quic-socket-base.{h,cc}`

```cpp
// before: SendDataPacket
  if (!isAckOnly)
    {
      SetReTxTimeout (pathId);
    }

// after: SetReTxTimeoutAfterSend (pathId, streamZero)
  // the timer of the handshake (type 0) does nothing once the connection is open: it is always replaced
  if (streamZero && m_socketState == OPEN && tcb->m_lossDetectionAlarm.IsRunning () && tcb->m_alarmType != 0)
    {
      return;
    }
  SetReTxTimeout (pathId);
```

- stream 0 패킷(`MAX_DATA`, `PATH_ABANDON`)은 이미 돌고 있는 타이머를 그대로 둔다. 꺼져 있으면 켠다.
- 스트림 데이터를 보낼 때의 동작은 그대로다.
- TCP의 방식(RFC 6298 5.1절)이다. QUIC 표준(RFC 9002 6.2.1절)은 ACK가 필요한 패킷을 보낼 때마다 다시 걸도록 권하므로, 이 부분은 표준과 다르다.

## 확인
- 시험 `mp-quic-path-id`의 `StreamZeroTimerTestCase`: 수정 전 동작에서 실패하고 수정 뒤 통과한다.
- 70회 모두 완료했다.
- 단절 뒤 P0에서 잃은 서버 → 클라이언트 패킷(`ho_mbb_emul`, seed 1)

| 프로파일 | 스케줄러 | 수정 전 → 후 |
|---|---|---|
| wifi5g | MinRTT-multi | 724 → 64 |
| wifi5g | EAT | 795 → 61 |
| drone | MinRTT | 608 → 115 |
| drone | BLEST | 622 → 121 |
| drone | Peekaboo | 620 → 118 |
| 나머지 9회 | | 62~132 → 58~131 |

남은 패킷은 끊긴 경로가 돌아왔는지 확인하는 탐색 패킷이다.

완료 시간 중앙값(초, 7종, seed 1)

| 시나리오 | wifi5g 수정 전 → 후 | drone 수정 전 → 후 |
|---|---|---|
| `none` | 7.78 → 7.78 | 8.35 → 8.37 |
| `ho_fade` | 11.09 → 12.78 | 13.60 → 13.32 |
| `ho_blackout` | 8.91 → 8.89 | 10.13 → 10.17 |
| `ho_mbb_emul` | 16.26 → 16.14 | 30.08 → 29.93 |
| `ho_mbb` | 11.62 → 11.62 | 25.01 → 24.94 |

- wifi5g `ho_fade`의 중앙값은 Peekaboo 한 회(11.09 → 12.78초) 때문에 커졌다. 나머지 6종은 모두 빨라졌다(예: MinRTT 20.53 → 18.29초). seed 1개라 우열은 판단하지 않는다.
