# 1~2주차 재실험: 손실을 패킷당으로

- 날짜: 2026-12-23
- 비교: `feat/w1-w2-base`의 기준선(바이트당)과 이 브랜치의 재실험(패킷당)
- 규모: 스케줄러 7종 × 시나리오 3개 × seed 30 = 630회. **바꾼 것은 손실뿐이다**

## 무엇을 바꿨나

| 시나리오 | 기존 (바이트당) | 기존 값의 실제 손실 (1,502 B 패킷) | 재실험 (IP 패킷당) |
|---|---|---|---|
| dominating, degrade | 8e-6 | 약 1.2% | **0.08%** |
| competing | 1e-6 | 약 0.15% | **0.01%** |

- 재실험 값은 논문 Table 1의 상한이다. 표는 0~0.08%처럼 범위로 적혀 있지만 원저자 프로그램처럼 실행 내내 고정했다.
- 단위는 3~4주차와 같은 **IP 패킷**이다. 꽉 찬 QUIC 데이터 패킷은 IP 조각 2개로 나뉘므로 QUIC 패킷 기준 손실은 약 2배(0.16%, 0.02%)다.

## 실행 전 확인
- `LossUnit=byte`로 돌리면 기존 기준선과 63회(7종 × 3개 × seed 1~3) 모두 같다
- 실제 손실률(dominating, RR, seed 30개): IP 패킷 237,140개 중 197개 = 0.083%

## 결과

완료 시간 중앙값(초). 완료한 실행만 계산했다.

| 스케줄러 | dominating 전 → 후 | competing 전 → 후 | degrade 전 → 후 |
|---|---|---|---|
| RR | 12.20 → 3.60 | 4.01 → 3.45 | 11.95 → 3.60 |
| MinRTT | 11.91 → 4.18 | 6.13 → 5.77 | 11.20 → 4.16 |
| BLEST | 11.79 → 4.84 | 6.27 → 5.80 | 11.39 → 4.62 |
| ECF | 11.43 → 4.13 | 6.01 → 6.12 | 11.52 → 4.11 |
| Peekaboo | 11.82 → 4.18 | 7.69 → 6.34 | 12.99 → 4.10 |
| EAT | 10.38 → 3.62 | 3.99 → 3.46 | 10.14 → 3.62 |
| MinRTT-multi | 11.04 → 3.61 | 4.02 → 3.43 | 10.85 → 3.61 |

- **dominating:** 약 3배 빨라졌고 순위도 바뀌었다. 가장 느리던 RR이 가장 빠른 그룹(RR, EAT, MinRTT-multi)에 들어간다.
- **competing:** 변화가 작다. RR, EAT, MinRTT-multi가 빠른 그룹인 것도 그대로다.
- **degrade:** 시나리오가 제 역할을 하지 못한다. 210회 중 104회가 5초의 경로 교체 전에 끝났고, 82회는 dominating과 결과가 완전히 같다(기존에는 모두 0회).
- 완료: 624/630(기존 624/630)

## 해석할 때 주의
- **논문 그림과는 더 멀어진다.** 논문 그림 9~13은 바이트당 값으로 만든 것이라(재현 결과와 일치) 이 결과와 비교하면 안 된다. 논문 재현은 `feat/w1-w2-base`를 쓴다.
- degrade로 경로 교체를 비교하려면 전송량을 키우거나 교체 시각을 앞당겨야 한다. 이번에는 손실만 바꾸려고 그대로 두었다.

## 전후 비교 그림
`loss_compare.py`가 두 손실 조건을 한 그림에 겹쳐 그린다. 위치: `results/w2_packetloss/loss_compare/`(git에는 올리지 않음)

| 파일 | 내용 |
|---|---|
| `<시나리오>_overlay.png` | 경로별 cwnd(로그 축), 수신 속도, HOL 버퍼. 점선 = 바이트당, 실선 = 패킷당 |
| `<시나리오>_before.png`, `_after.png` | 같은 형식으로 한 조건만 |
| `completion.png` | 완료 시간 전후 |

그림에서 보이는 것(3~4초 구간의 중앙값, 앱 시작은 1초)
- **dominating:** 전에는 P1(10 Mbps) cwnd가 약 10 KB에 묶여 2.7~3.2 Mbps만 받았다. 후에는 cwnd 32~46 KB로 약 10 Mbps를 받는다. 기존 결과는 링크 속도가 아니라 손실이 정하고 있었다.
- **P0 사용량이 스케줄러를 가른다:** 후에는 RR, EAT, MinRTT-multi가 P0도 4.5~5.0 Mbps로 쓰고, BLEST, MinRTT는 0.4 Mbps 이하다. 기존 손실에서는 모두 0.6~1.1 Mbps라 차이가 작았다.
- **HOL 버퍼는 커진다:** 두 경로를 함께 많이 쓰기 때문이다(dominating RR 실행 평균 26 → 126 KB).
- **degrade:** 교체 시각(5초)에 이미 대부분 끝나 있다.

```bash
C="--seeds 1-30 --jobs 16 --keep-raw --set CwndTrace=1"
python3 run_sweep.py --group w1 $C --out T/after
python3 run_sweep.py --scenarios dominating degrade $C --set LossUnit=byte --set LossRate=8e-6 --out T/before-a
python3 run_sweep.py --scenarios competing $C --set LossUnit=byte --set LossRate=1e-6 --out T/before-b
python3 loss_compare.py --before T/before-a T/before-b --after T/after --out <그림 폴더>
```

`T`는 컨테이너 안 디스크(`/tmp/...`)로 둔다. 바인드 마운트보다 빠르다.

## 다시 실행
```bash
python3 run_sweep.py --group w1 --seeds 1-30 --tag w2 --jobs 16 --out results/w2_packetloss/<시각>
```
결과 원본: `results/w2_packetloss/2026-12-23_180734/`(git에는 올리지 않음)
