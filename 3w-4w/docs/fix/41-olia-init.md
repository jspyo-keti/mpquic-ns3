# #41 초기화되지 않은 변수 (버그 12번)

- 상태: 완료(2026-12-23)
- 결과 변화: **있음.** 이후 비교는 이 수정을 넣은 `results/20261223_fix/01-41/`을 출발점으로 한다.

## 문제
같은 명령을 반복해도 결과가 달라지고 완료 여부까지 바뀌었다. 이슈에는 OLIA 변수 2개만 적었지만, 새 메모리를 일부러 다른 값으로 채워 돌려 보니(`MALLOC_PERTURB_`) 같은 종류가 더 나왔다.

| 변수 | 쓰는 곳 | 영향 |
|---|---|---|
| `m_bytesBeforeLost1`, `m_bytesBeforeLost2` | OLIA `GetOliaAlpha` | cwnd 증가량이 달라짐(이슈에 적은 것) |
| `rtt[8]` | Peekaboo `PeekabooReward` | 경로 선택이 달라짐 |
| `m_flushOnClose` | 서버 소켓의 연결 종료 | 전송이 끝난 뒤의 패킷 수가 달라짐 |
| `m_initialPacketSize` | 서버의 첫 응답(HANDSHAKE) 크기 | 1,200 B로 채워야 하는데 채우지 않음 |
| `m_ccType` 등 | 서버 소켓의 혼잡 제어 종류 | 서버는 데이터를 거의 보내지 않아 영향이 드러나지 않음 |

아래 세 줄은 서버 소켓을 **복사해서** 만들 때 복사 생성자가 값을 빠뜨린 것이다.

## 수정

`quic-socket-base.h` (`QuicSocketState`)
```cpp
// before
  uint32_t m_bytesBeforeLost1;
  uint32_t m_bytesBeforeLost2;
// after
  uint32_t m_bytesBeforeLost1 {0};
  uint32_t m_bytesBeforeLost2 {0};
```

`mp-quic-scheduler.h`
```cpp
// before
  double T_r, g = 1, R = 0, T_e;
  double rtt[8];
// after
  double T_r = 0, g = 1, R = 0, T_e = 0;
  double rtt[8] = {};        // 0이면 PeekabooReward가 10으로 시작(원래 코드의 의도)
```

`quic-socket-base.cc` 복사 생성자: 없던 줄을 추가
```cpp
    m_flushOnClose (sock.m_flushOnClose),
    m_initialPacketSize (sock.m_initialPacketSize),
    m_ccType (sock.m_ccType),
    ...
  m_schedulingTypeId = sock.m_schedulingTypeId;
  m_defaultLatency = sock.m_defaultLatency;
```
`QuicSocketState`의 복사 생성자에도 `m_alarmType`, `m_nextAlarmTrigger`, `m_bytesBeforeLost1/2`를 추가했고, `m_lostPackets`, `m_currentPathId`, `m_lastMaxData`, `m_maxDataInterval`에 초기값을 주었다.

## 검증
- 이슈의 명령(drone `ho_mbb_emul` ECF seed 4)을 4회 반복: 모두 같다. OLIA 변수만 고친 중간 빌드에서도 60초 실행 8회가 모두 같았다
- 스케줄러 7종 × (wifi5g `ho_fade`, drone `ho_mbb_emul`) × `MALLOC_PERTURB_` 없음, 85, 170 = 42회(15초 실행): 14조건 모두 값과 관계없이 같다

## 결과가 얼마나 달라졌나 (seed 1, 56회)

| 종료 유형 | 수정 전 | 수정 후 |
|---|---|---|
| 완료 | 22 | 17 |
| 조기 종료 | 0 | 1 |
| 멈춤(타이머 꺼짐) | 28 | 28 |
| 멈춤(타이머 켜짐) | 6 | 10 |

- 달라진 것은 H1뿐이다(완료 8 → 3). 정상 14회는 모두 완료, H2·H3 28회는 모두 멈춤으로 전과 같다.
- **수정이 전송을 나쁘게 만든 것이 아니다.** 서버의 첫 응답 크기가 바로잡혀 이후 패킷의 순서가 조금 밀렸고, 손실이 떨어지는 패킷이 바뀌었다. `m_initialPacketSize` 한 줄만 빼면 wifi5g `ho_fade` RR과 ECF의 완료 시간과 마지막 수신 시각이 수정 전과 정확히 같다.
- 뜻: H1의 완료 여부는 작은 변화에도 뒤집힌다. seed 1개로 스케줄러를 비교하면 안 된다. 멈춤 자체는 #42, #43에서 고친다.
