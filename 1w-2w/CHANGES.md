# 1~2주차 코드 변경 기록: 무엇을, 왜 바꿨는가

이 브랜치(`feat/w1-w2`)는 원본 `ssjShirley/mpquic-ns3` 커밋 `99df419`(mpquic-1.2)에 **1~2주차 기준선에 필요한 변경만** 올린 것이다.
1~2주차 기준선(기존 7종 스케줄러 × dominating·competing·degrade × seed 30)은 원본 실험 프로그램
`scratch/wns3-mpquic-two-path.cc`, `wns3-mpquic-two-path-flip.cc`로 실행하므로, 바뀐 C++ 파일은 스케줄러와 소켓 두 곳뿐이다.

## C++ 변경 (커밋 3개)

| 커밋 | 파일 | 내용 |
|---|---|---|
| ① EAT·MinRTT-multi 추가 | `src/quic/model/mp-quic-scheduler.{h,cc}` | 스케줄러 ID 5(EAT), 6(MinRTT-multi) |
| ② 조기 종료 수정 | `src/quic/model/quic-socket-base.{h,cc}` | 앱이 닫기를 요청했을 때 보내지 않은 데이터가 남아 있으면 닫지 않음, 변수 초기화 |
| ③ MinRTT-multi 1 MSS 조건 | `src/quic/model/mp-quic-scheduler.cc` | cwnd 여유가 1 MSS 이상인 경로만 "사용 가능"으로 봄 |

### ① EAT(ID 5)·MinRTT-multi(ID 6) 추가

**왜**: 원본은 RR(0)·MinRTT(1)·BLEST(2)·ECF(3)·Peekaboo(4) 다섯 가지뿐이고, MinRTT·BLEST·ECF·Peekaboo는 코드상 `m_subflows[0]`과 `[1]`만 비교하는 2경로 전용이다. 비교 기준선에 "경로 수에 상관없이 동작하는" 대표 스케줄러가 필요해서 두 가지를 넣었다.

- **MinRTT-multi(6)**: Linux MPTCP 기본 스케줄러와 같은 규칙. 창(cwnd)에 여유가 있는 경로 중 RTT가 가장 작은 경로를 고른다. 여유 있는 경로가 없으면 전체 중 RTT가 가장 작은 경로.
- **EAT(5)**: OTIAS(earliest arrival time) 식 (1)~(3)을 스케줄러 안에서 근사한다.
  - 식 (1) 경로 j가 지금 보낼 수 있는 패킷 수 = 남은 창 / MSS
  - 식 (2) 그 이상은 `floor((대기 패킷 − 보낼 수 있는 수) / cwnd)` RTT만큼 기다림
  - 식 (3) 예상 도착 시각 = (대기 RTT 수 + 0.5) × SRTT
  - 보낼 데이터를 패킷 단위로 예상 도착이 가장 이른 경로에 가상 배정한 뒤 경로별 비율로 돌려준다. 경로별 송신 큐가 따로 없는 구조(공유 FIFO)라 근사이다.
- **공통**: 두 스케줄러 모두 `m_lastRtt`의 EWMA(7/8, `PathSrtt`)를 스케줄러가 직접 유지해 SRTT로 쓴다. 샘플이 없는 경로는 RTT 0으로 보아 먼저 시험한다.
- **영향**: ID 0~4의 동작은 바뀌지 않는다(새 `case`만 추가).

### ② 조기 종료 수정 (`QuicSocketBase::OnReceivedAckFrame`, upstream issue #6)

**문제**: 앱(MpquicBulkSend)이 데이터를 모두 넘기고 닫기를 요청하면, 원본은 모든 경로의 송신 목록(sent list)이 **잠깐이라도 비는 순간** 연결을 닫았다. 아직 보내지 않은 앱 데이터가 버퍼에 남아 있어도 닫혀서 전송이 중간에 잘렸다. 또 그 판단에 쓰는 `m_appCloseSentListNoEmpty`가 초기화되지 않은 변수였다(issue #6, 정의되지 않은 동작).

**수정**:
- 조건에 `m_txBuffer->AppSize () == 0`을 추가했다. 모든 송신 목록이 비어 있고 **보낼 앱 데이터도 없을 때만** 닫는다.
- `int m_appCloseSentListNoEmpty {0};`으로 초기화했다.

**근거** (2026-12-07, 630회를 수정 전후로 비교):

| 구분 | 수 |
|---|---|
| 완료 시간·마지막 offset·수신 프레임 수까지 완전히 같음 | 375 / 630 |
| 달라짐 | 255 / 630 (모두 수정 전 코드가 중간에 닫은 실행) |
| 상태 ok (offset > 5,000,000) | 수정 전 509 → 수정 후 624 |

- 달라진 255회는 수정 후 같은 궤적을 그대로 이어서 끝까지 보냈다. 시뮬레이션은 결정적이라 닫히기 전까지는 출력이 바이트 단위로 같다.
- 그중 134회는 수정 전에도 "완료"로 집계돼 있었다. 완료 판정이 5,000,000 B(5,242,800의 95.4%)라 95.4~99.9%에서 잘린 실행이 완료로 세어졌던 것이다. 예: dominating RR seed 3은 12.98초에 5,112,920 B에서 끝났는데, 수정 후 13.44초에 5,242,800 B를 다 받았다.
- 끝까지 받았던 실행의 결과는 바뀌지 않는다. 바뀌는 것은 잘렸던 실행뿐이다.

이 수정이 없으면 기준선의 완료 시간이 "잘린 시각"을 포함하게 되어 스케줄러 비교가 왜곡된다.

### ③ MinRTT-multi: cwnd 여유 1 MSS 이상인 경로만 사용

**문제**: 처음 구현은 `AvailableWindow (i) == 0`인 경로만 "꽉 참"으로 봤다. 창이 1~MSS−1 바이트만 남은 경로가 RTT가 가장 작으면 그 경로가 선택되는데, `SendPendingData`는 MSS보다 작은 조각을 보내지 않아(silly window 방지) 아무것도 나가지 않았다. 그동안 창에 여유가 있는 다른 경로는 놀았다.

**수정**: `AvailableWindow (i) < MSS`이면 건너뛴다. Linux out-of-tree MPTCP(`mptcp_is_temp_unavailable`, in_flight ≥ cwnd)와 같은 기준이다.

**근거** (2026-12-14 기준선 재측정, 수정 전 `2026-12-07` 결과와 같은 seed 짝 비교):

| 시나리오 | 완료 시간 중앙값 (전 → 후) | 빨라진 / 느려진 seed | Wilcoxon p |
|---|---|---|---|
| competing | 5.99 → 4.02 초 | 29 / 1 | ≈ 0 |
| dominating | 11.23 → 11.04 초 | 15 / 15 | 0.60 |
| degrade | 11.03 → 10.85 초 | 18 / 11 | 0.57 |

- 다른 6종 스케줄러의 결과는 두 실행에서 완전히 같다.
- 효과는 competing에서만 크다. competing에서는 P0(RTT가 작은 경로)의 창이 1 MSS 미만으로 남는 순간이 잦기 때문이다.

**의도된 구현으로 유지 (2026-12-17 결정)**: 이 조건은 시뮬레이터 제약을 우회한 것이 아니라 MinRTT-multi(새로 넣은 스케줄러)를 참조 알고리즘인 Linux MPTCP 기본 스케줄러와 같게 맞춘 것이다. 시뮬레이터 코드(`QuicSocketBase::SendPendingData` 등)는 바꾸지 않는다.

**비교할 때 주의**: 원본 MinRTT·BLEST·ECF는 지금도 `AvailableWindow (fast) > 0`이면 빠른 경로를 고른다(`mp-quic-scheduler.cc`의 각 스케줄러). 창이 1 MSS 미만으로 남은 빠른 경로를 고르면 아무것도 보내지 못하는 현상이 원본 스케줄러에는 그대로 있다. 따라서 MinRTT와 MinRTT-multi의 차이(특히 competing)에는 "N경로 대응"뿐 아니라 이 조건 차이가 포함된다. 원본 스케줄러의 이 동작은 바꾸지 않고 관찰 사항으로 기록한다.

## 스크립트 (이 폴더)

| 파일 | 메모 |
|---|---|
| `run_sweep.py` | 이 폴더가 저장소 안(`<repo>/1w-2w`)에 있으면 그 저장소를 씀. 스케줄러 번호를 헤더에서 읽을 때 `= 20` 같은 지정값도 처리 |
| `scenarios.json` | w1·noloss·symmetry·size·newreno 그룹 |
| `analyze.py`, `paper_figs.py`, `verify_scenarios.py`, `reference.csv` | 요약표·논문 형식 그림, 원저자 스크립트 대조 |
| `stats.py` | 기준선 복사본은 `1w-2w/baseline/` |
| `summary.py` | 요약표·그림 |
| `setup.sh` | 포크를 먼저 복제한 뒤 실행(원본 복제 단계 없음), GCC 11 수정은 99df419에 이미 있어 확인만, 저장소 = 이 폴더의 상위, `waf configure`를 3번까지 재시도(Windows 바인드 마운트에서 configure 시험 프로그램이 잠시 잠겨 실패하는 경우가 있음) |

## 확인한 원본 코드 동작 (핸드오버 과업의 코드 점검에 참고)

아래는 이 브랜치에서 바꾸지 않은 원본 동작이다.

- 타임아웃·손실 재전송은 **손실이 난 경로로만** 보낸다(`QuicSocketBase::DoRetransmit (lostPackets, pathId)`).
- `QuicSubheader::IsAck ()`는 ACK만 보고 MP_ACK는 보지 않는다(`IsMpAck` 별도). "ACK만 든 패킷" 판정에 영향이 있다.
- 한 경로의 데이터 방향을 끊으면(손실 1) 송신 측은 약 0.8초 뒤부터 그 경로로 아무것도 보내지 않는다. 경로를 다시 살려도 그 경로를 다시 쓰지 않았다.
- 2경로 중 하나가 끊기면 남은 경로가 살아 있어도 120초 안에 전송을 끝내지 못했다. 3경로에서는 끝났다.
- 위 두 관찰은 seed 1에서 확인한 것이다. 원인은 코드로 확인하지 않았다.
