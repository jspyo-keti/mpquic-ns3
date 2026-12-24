# 20 MB 실험: 손실 단위 × 혼잡 제어

- 날짜: 2026-12-24
- 조건: 손실 2종(바이트당, 패킷당) × 혼잡 제어 2종(OLIA, NewReno)
- 규모: 스케줄러 7종 × 시나리오 3개 × seed 10개 × 조건 4개 = 840회
- 전송량 20,971,200 B(5 MB 실험의 4배), 종료 시각 200초(`SimEnd`). 나머지는 [`packet-loss.md`](packet-loss.md)와 같다

5 MB는 3~4초면 끝나 cwnd가 회복되는 모습과 degrade의 경로 교체(5초)를 볼 수 없어서 늘렸다.

## 완료 시간
중앙값(초). 마지막 패킷을 뺀 시간이다(이유는 아래).

| 시나리오 | 스케줄러 | 바이트당 OLIA | 바이트당 NewReno | 패킷당 OLIA | 패킷당 NewReno |
|---|---|---|---|---|---|
| dominating | RR | 59.0 | 30.1 | 16.7 | 13.0 |
| dominating | EAT | 50.7 | 26.5 | 15.8 | 12.7 |
| dominating | MinRTT-multi | 53.0 | 26.4 | 16.5 | 12.7 |
| dominating | MinRTT | 51.4 | 28.8 | 17.6 | 15.3 |
| dominating | BLEST | 51.5 | 29.5 | 19.5 | 17.1 |
| dominating | ECF | 50.7 | 29.2 | 17.6 | 15.5 |
| dominating | Peekaboo | 49.8 | 28.8 | 17.8 | 15.7 |
| competing | RR | 26.2 | 18.9 | 14.6 | 12.3 |
| competing | EAT | 24.9 | 18.8 | 14.2 | 12.7 |
| competing | MinRTT-multi | 25.8 | 18.4 | 14.9 | 12.8 |
| competing | MinRTT | 32.0 | 27.3 | 29.3 | 21.3 |
| competing | BLEST | 32.4 | 27.9 | 29.9 | 23.9 |
| competing | ECF | 32.1 | 27.4 | 29.1 | 21.1 |
| competing | Peekaboo | 72.0 | 31.7 | 31.5 | 30.6 |
| degrade | RR | 53.3 | 29.5 | 18.1 | 13.1 |
| degrade | EAT | 48.4 | 26.6 | 17.5 | 12.9 |
| degrade | MinRTT-multi | 48.3 | 26.5 | 17.8 | 12.8 |
| degrade | MinRTT | 49.0 | 28.4 | 18.6 | 15.7 |
| degrade | BLEST | 48.7 | 29.5 | 19.4 | 16.8 |
| degrade | ECF | 50.4 | 29.7 | 18.9 | 15.9 |
| degrade | Peekaboo | 56.2 | 32.1 | 19.6 | 16.6 |

- 완료: 835/840. 미완료 5회는 모두 바이트당 OLIA다(Peekaboo 4회, EAT 1회).

## cwnd
실행별 중앙값의 중앙값(KB), RR.

| 시나리오 | 경로 | 바이트당 OLIA | 바이트당 NewReno | 패킷당 OLIA | 패킷당 NewReno |
|---|---|---|---|---|---|
| dominating | P0 | 3.2 | 15.6 | 20.6 | 50.8 |
| dominating | P1 | 9.6 | 15.1 | 33.6 | 61.9 |
| competing | P0 | 33.9 | 57.0 | 56.2 | 70.8 |
| competing | P1 | 11.2 | 47.6 | 76.7 | 147.0 |
| degrade | P0 | 10.2 | 16.0 | 30.4 | 56.9 |
| degrade | P1 | 3.2 | 15.0 | 14.0 | 53.1 |

- **OLIA에서는 20 MB로 늘려도 cwnd가 회복되지 않는다.** 초반에 줄어든 뒤 dominating의 P0는 끝날 때까지 계속 내려간다.
- **NewReno는 회복한다.** 패킷당 손실의 dominating에서 두 경로 모두 약 50~60 KB를 유지한다.
- OLIA는 설계상 두 경로를 묶어 천천히 늘린다. 이 코드의 OLIA 계산 오류(이슈 #61)도 섞여 있으며, 각각의 비중은 나눠 보지 않았다.

## 마지막 패킷 대기
마지막 패킷(1,500 B)이 손실되면 재전송까지 수십 초가 걸리는 실행이 있다. 2초 넘게 기다린 실행은 840회 중 22회다. 스케줄러나 혼잡 제어의 차이가 아니므로 기본 그림은 이 대기를 뺐다. 포함한 값은 `completion_last.png`와 `summary.csv`의 `completion_s`에 있다.

## 그림
위치: `results/w2_20mb/2026-12-24_seed1-10/`(git에는 올리지 않음)

| 파일 | 비교 |
|---|---|
| `loss_<olia,newreno>_<시나리오>.png` | 바이트당(점선) 대 패킷당(실선) |
| `cc_<byte,packet>_<시나리오>.png` | OLIA(점선) 대 NewReno(실선) |
| `completion.png`, `completion_last.png` | 완료 시간(마지막 패킷 대기 제외, 포함) |

## 다시 실행
```bash
C="--seeds 1-10 --jobs 16 --keep-raw --set CwndTrace=1 --set Size=20971200 --set SimEnd=200"
for cc in 1 0; do   # 1 = OLIA, 0 = NewReno
  python3 run_sweep.py --group w1 $C --set CcType=$cc --out T/packet-cc$cc
  python3 run_sweep.py --scenarios dominating degrade $C --set CcType=$cc --set LossUnit=byte --set LossRate=8e-6 --out T/byteA-cc$cc
  python3 run_sweep.py --scenarios competing $C --set CcType=$cc --set LossUnit=byte --set LossRate=1e-6 --out T/byteB-cc$cc
done
python3 cond_compare.py --byte-olia T/byte[AB]-cc1 --packet-olia T/packet-cc1 \
  --byte-newreno T/byte[AB]-cc0 --packet-newreno T/packet-cc0 --out <그림 폴더>
```
16개 병렬로 약 2시간 걸린다.
