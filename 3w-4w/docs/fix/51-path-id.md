# #51 경로 번호 처리 (버그 7, 9번)

- 상태: 완료, PR #54(2026-12-23)
- 결과 변화: 없음(2경로 실험)

## 문제
- **7번:** 스케줄러는 "활성 경로 중 몇 번째"로 답하는데 소켓은 그 숫자를 경로 번호로 썼다. P0를 빼면 P1에 줄 데이터가 P0로 간다.
- **9번:** 경로 1 이상이 모두 `CongestionWindow1` 등 같은 Trace에 연결됐고, 서버 쪽 추가 경로는 연결되지 않았다.

## 수정

**`mp-quic-scheduler.cc` `GetNextPathIdToUse`**: 돌려주기 직전에 경로 번호 순서로 바꾼다.

```cpp
// before
  return tosend;                                  // tosend[i] = 활성 경로 중 i번째

// after
  std::vector<double> byPathId;
  for (uint8_t i = 0; i < m_subflows.size (); i++)
    {
      if (byPathId.size () <= PathId (i))
        {
          byPathId.resize (PathId (i) + 1, 0.0);
        }
      byPathId[PathId (i)] = tosend[i];           // PathId (i) = m_subflows[i]->m_flowId
    }
  return byPathId;
```

같은 파일의 소켓 조회와, 호출 사이에 남는 상태(EAT의 SRTT, ID 7의 배정 수, Peekaboo 보상)도 경로 번호를 쓴다.

```cpp
// before
m_socket->AvailableWindow (fastPathId)
// after
m_socket->AvailableWindow (PathId (fastPathId))
```

**`quic-socket-base.cc` `SendPendingData`**

```cpp
// before
          uint32_t win;                                                   // 초기값 없음
          for (uint16_t i = 0; i < GetActiveSubflows().size(); i++){
            win += AvailableWindow (i);
          }
// after
          uint32_t win = 0;
          for (const Ptr<MpQuicSubFlow> &sflow : GetActiveSubflows()){
            win += AvailableWindow (sflow->m_flowId);
          }
```

보내는 반복문은 비활성 경로의 빈 자리를 건너뛴다.

**Trace 연결**: `mp-quic-path-manager.cc`에 있던 연결을 지우고, 모든 경로가 거치는 `QuicSocketBase::SubflowInsert`에서 한 번에 연결한다(`ConnectPathTraces`).

| Trace | before | after |
|---|---|---|
| `CongestionWindow1`, `SlowStartThreshold1`, `RTT1` | 경로 1 이상 전부 | 경로 1만 |
| `PathCongestionWindow`, `PathSlowStartThreshold`, `PathRtt` | 없음 | 모든 경로, 경로 번호를 함께 넘김 |
| 서버 쪽 추가 경로 | 연결 없음 | 연결 |

## 검증
- 시험 `mp-quic-path-id`(경로 0이 비활성일 때 스케줄러 8종, 3경로 Trace): 수정 전 중단(exit 134), 수정 후 9개 통과
- 전후 비교 66조건(시나리오 4 × 프로파일 2 × 스케줄러 8, seed 1, 6초 + four-path 2건): 62조건은 실행 소요 시간 말고 모든 출력이 같다
- 나머지 4조건(drone `ho_mbb_emul`의 RR, MinRTT, Peekaboo, MinRTT-multi)은 #41 때문에 수정 전 코드도 결과가 흔들린다. 새 메모리를 0으로 고정하면(`MALLOC_PERTURB_=255`) 이 시나리오의 8종 모두 전후가 같다

## 남은 것
- 실행 중 경로를 빼는 기능은 아직 없다. 단위 시험으로만 확인했다.
