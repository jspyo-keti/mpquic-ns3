# none 기준선 점검 (2026-12-21)

## 왜 봤나

MinRTT seed 1에서 wifi5g `none`(이벤트 없음)이 fct 20.62 s로, `ho_fade`(13.63 s)보다 늦게 끝났다. 이대로면 핸드오버가 오히려 전송을 빠르게 하는 것처럼 보인다. 프로그램(토폴로지·링크 설정) 문제인지, 스케줄러 동작인지 가렸다.

## 실행

- 커밋 `764104f`(feat/w3-w4-handover), 기본 인자(`maxSimTime` 60, 25 MB / 20 MB).
- `python3 run_sweep.py --scenarios wifi5g_none drone_none --seeds 1 --jobs 14 --out /tmp/none-check`
- 이어서 MinRTT, MinRTT-multi, RR만 seed 2~5를 더 돌렸다(`--schedulers MinRTT MinRTT-multi RR --seeds 2-5`).
- 경로별 처리량 = `p<k>_rx_bytes` × 8 / fct (FlowMonitor IP 바이트라 헤더·재전송 포함).

## 결과: seed 1, 7종

| 프로파일 | 스케줄러 | fct (s) | P0 (Mbps) | P1 (Mbps) | P0 비중 |
|---|---|---|---|---|---|
| wifi5g | RR | 7.91 | 17.9 | 8.8 | 0.67 |
| wifi5g | MinRTT | 20.62 | 8.1 | 2.2 | 0.79 |
| wifi5g | BLEST | 14.05 | 14.2 | 0.9 | 0.94 |
| wifi5g | ECF | 12.75 | 14.0 | 2.6 | 0.84 |
| wifi5g | Peekaboo | 20.62 | 8.1 | 2.2 | 0.79 |
| wifi5g | EAT | 7.48 | 19.2 | 9.1 | 0.68 |
| wifi5g | MinRTT-multi | 7.30 | 19.6 | 9.3 | 0.68 |
| drone | RR | 9.10 | 17.6 | 1.0 | 0.95 |
| drone | MinRTT | 13.39 | 11.1 | 1.5 | 0.88 |
| drone | BLEST | 17.42 | 9.1 | 0.6 | 0.94 |
| drone | ECF | 9.46 | 17.6 | 0.3 | 0.98 |
| drone | Peekaboo | 13.39 | 11.1 | 1.5 | 0.88 |
| drone | EAT | 8.70 | 18.4 | 1.0 | 0.95 |
| drone | MinRTT-multi | 8.75 | 18.3 | 1.0 | 0.95 |

## 결과: seed 1~5 (fct, s)

| 프로파일 | 스케줄러 | seed 1 | 2 | 3 | 4 | 5 | 중앙값 |
|---|---|---|---|---|---|---|---|
| wifi5g | MinRTT | 20.62 | 16.01 | 15.21 | 20.10 | 15.20 | 16.01 |
| wifi5g | MinRTT-multi | 7.30 | 8.13 | 9.70 | 10.11 | 8.50 | 8.50 |
| wifi5g | RR | 7.91 | 9.25 | 10.38 | 9.84 | 9.12 | 9.25 |
| drone | MinRTT | 13.39 | 11.65 | 13.49 | 12.48 | 11.41 | 12.48 |
| drone | MinRTT-multi | 8.75 | 8.07 | 9.31 | 9.79 | 8.48 | 8.75 |
| drone | RR | 9.10 | 8.62 | 10.26 | 10.36 | 9.29 | 9.29 |

## 판단

- **프로그램 문제는 아니다.** 같은 토폴로지·링크에서 RR, EAT, MinRTT-multi는 wifi5g P0를 18~20 Mbps, 합계 27~29 Mbps까지 쓴다(링크 25 + 15 Mbps에 손실 0.05%·0.1%). 링크 설정이나 경로 생성이 막고 있지 않다.
- **느린 것은 MinRTT 계열 스케줄러다.** MinRTT, Peekaboo, BLEST, ECF(wifi5g)가 P0를 8~14 Mbps만 쓴다. MinRTT는 seed 5개 모두에서 MinRTT-multi·RR보다 약 1.4~2배 늦다(seed 1만의 우연이 아님).
- MinRTT의 P0 처리량을 0.5 s 단위로 보면 한동안 3~4 Mbps로 떨어졌다가 다시 오르는 구간이 있다(seed 1: 시뮬레이션 시각 약 5.5~9.5 s). MinRTT-multi와 RR에는 이런 구간이 없다. 평균 패킷 크기는 MinRTT 1,316 B, MinRTT-multi 1,325 B로 비슷하다(작은 패킷을 쪼개 보내서 느린 것은 아님).
- 원인 후보(확인하지 않음): 원래 MinRTT·BLEST·ECF는 남은 창이 0보다 크면 경로를 쓸 수 있다고 보지만 MinRTT-multi는 1 MSS 이상일 때만 쓴다(1w-2w/CHANGES.md ③). 이미 알려진 SRTT 0 문제(`../handover-code-check-bug.md` 4번)가 MinRTT의 경로 선택에 영향을 줄 수 있다. 버그 미수정 원칙에 따라 고치지 않고 기록만 한다.
  - **2026-12-29 확인:** 앞의 후보가 맞다. 조건을 1패킷 이상으로 바꾸면 네 스케줄러가 P1을 쓰고, BLEST(lambda 200)를 뺀 셋은 MinRTT-multi와 비슷해진다(`../fix/90-packet-window.md`).
- Peekaboo는 seed 1의 두 프로파일 모두에서 MinRTT와 fct·경로 바이트가 똑같다. Peekaboo가 이 조건에서 MinRTT와 같은 선택을 하는 것으로 보인다(원인 확인 안 함).

## 해석 규칙 (w3-check부터 적용)

1. 핸드오버 시나리오의 영향은 **같은 스케줄러·같은 seed의 `none`과 비교**한다. 스케줄러끼리의 `none` 차이(위 표)가 크므로, 시나리오 간 절대 fct로 스케줄러를 비교하지 않는다.
2. MinRTT 계열에서 `ho_fade`가 `none`보다 빠르게 나오는 경우는 위의 저활용 구간 때문일 수 있다. 그런 경우 `scheduler<N>-rx.txt`로 P0 저하 구간을 확인하고 표에 표시한다.
3. 따라서 `w3-check`와 4주차 본 실험에는 `none`을 항상 같이 돌린다(`w3-check` 그룹에는 이미 들어 있다. 4주차 `w4-main`에도 `none`을 넣는다).
