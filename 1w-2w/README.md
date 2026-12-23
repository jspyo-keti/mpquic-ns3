# 1w-2w: 기존 7종 스케줄러 기준선 (1~2주차)

> **이 브랜치(`feat/w1-w2-packet-loss`)는 `feat/w1-w2-base`에서 손실만 바꾼 재실험이다.** 손실을 바이트당(원저자 스크립트)에서 IP 패킷당(논문 Table 1의 값)으로 바꿨다. 결과: [`packet-loss.md`](packet-loss.md)

원본 MPQUIC(ns-3, WNS3 2023) 코드에 스케줄러 EAT(5)·MinRTT-multi(6)와 조기 종료 수정을 넣고,
기존 7종 × 시나리오 3종 × seed 30 = 630회의 기준선(`baseline/baseline.csv`)과 같은 seed 짝 비교(`stats.py`)를 만든다.
3~4주차(핸드오버) 작업은 이 브랜치에서 갈라진 `feat/w3-w4-handover`에서 한다.

무엇을 왜 바꿨는지: [`CHANGES.md`](CHANGES.md)

## 코드

| 항목 | 값 |
|---|---|
| 저장소 | `https://github.com/jspyo-keti/mpquic-ns3` (원본 `ssjShirley/mpquic-ns3` 포크) |
| 브랜치 | `feat/w1-w2-base` = 원본 `99df419`(mpquic-1.2) + C++ 커밋 3개 + 이 폴더 |
| 스케줄러 | 0 RR, 1 MinRTT, 2 BLEST, 3 ECF, 4 Peekaboo (원본), 5 EAT, 6 MinRTT-multi |
| 실험 프로그램 | 원본 `scratch/wns3-mpquic-two-path.cc`(dominating·competing), `wns3-mpquic-two-path-flip.cc`(degrade) |

## 워크스페이스 만들기 (처음 한 번)

이미지는 툴체인만 담고, 소스는 바인드 마운트한 작업 폴더에 둔다(ns-3.33-dev, waf, Ubuntu 22.04).
이미지 `mpquic-ns3:1.2`가 이미 있으면 그대로 쓰고, 없으면 `docker/Dockerfile`로 만든다.

```bash
# 호스트: 새 작업 폴더
mkdir -p mpquic-handover/workspace && cd mpquic-handover
cp <이 저장소>/1w-2w/docker/docker-compose.yml .      # 컨테이너 mpquic-ho, ./workspace -> /workspace
git clone -b feat/w1-w2-base https://github.com/jspyo-keti/mpquic-ns3.git workspace/mpquic
docker compose up -d

# 컨테이너 안: 빌드(바인드 마운트라 20분 안팎) + 3-seed 빠른 확인(63회)
docker exec -it mpquic-ho bash -lc 'cd /workspace/mpquic/1w-2w && ./setup.sh'
```

`setup.sh`는 저장소 설정(`core.fileMode false`, 태그 `upstream-base`), `./waf configure --enable-examples --enable-tests && ./waf build`,
열람용 사본 `/workspace/files/` 갱신, 3-seed 빠른 확인을 한다.

## 기준선 실행 (630회)

```bash
tmux new -s base
cd /workspace/mpquic/1w-2w
TS=$(date +%F_%H%M%S); mkdir -p results
python3 run_sweep.py --group w1 --seeds 1-30 --tag w2 --jobs 16 --out results/w2/$TS 2>&1 | tee results/w2_$TS.log
R=results/w2/$TS
python3 analyze.py $R --out $R/w2.csv          # 요약표·그림, w2_report.md
python3 stats.py $R --make-baseline            # 같은 seed 짝 비교 + baseline.csv (복사본 baseline/baseline.csv)
python3 summary.py $R                          # 한눈에 보는 요약표·그림
# 분리 Ctrl-b d, 진행 확인 tail -f results/w2_$TS.log
```

- 결과는 `results/` 아래에 생기고 git에는 올리지 않는다(`.gitignore`). 기준선 `baseline/baseline.csv`(바이트당 손실)와 `baseline/baseline-packet-loss.csv`(패킷당 손실), `baseline/SOURCE.txt`(만든 실행, 커밋 해시)만 커밋한다.
- 이후 주차에서 기준선과 비교: `python3 ../1w-2w/stats.py <결과 폴더> --baseline ../1w-2w/baseline/baseline.csv`

## 시나리오 (`scenarios.json`, 그룹 `w1`)

| 시나리오 | P0 | P1 | 손실 (IP 패킷당, `LossUnit=packet`) | 프로그램 |
|---|---|---|---|---|
| dominating | 5~5.75 Mbps, 50~54 ms | 10~11.5 Mbps, 10~10.8 ms | 0.0008 = 0.08% | two-path |
| competing | 5~5.75 Mbps, 10~10.8 ms | 10~11.5 Mbps, 50~54 ms | 0.0001 = 0.01% | two-path |
| degrade | dominating과 같고 5초에 P0·P1 설정 교환 | | 0.0008 = 0.08% | two-path-flip |

대역폭·지연은 0.1초마다 범위 안에서 새로 뽑는다(원저자 스크립트와 같음). 전송량 5,242,800 B, 시뮬레이션 30초, 혼잡 제어 OLIA.

## 측정값 (`run_sweep.py`)

- 완료 시간 `completion_s` = 마지막 스트림 프레임 수신 시각 − 1초(앱 시작)
- 완료 판정 = 받은 offset > 5,000,000 B (원저자 그림 스크립트 기준)
- 경로별 수신량·비율은 FlowMonitor(flow 1 = P0, flow 3 = P1)

## 폴더

```
1w-2w/
├── README.md, CHANGES.md
├── setup.sh               빌드 + 빠른 확인
├── run_sweep.py           실행 (시나리오 × 스케줄러 × seed → runs.csv, raw/)
├── scenarios.json         시나리오·그룹
├── analyze.py, paper_figs.py   요약표·논문 형식 그림
├── stats.py               같은 seed 짝 비교, 기준선 생성·비교
├── summary.py             요약표·그림
├── reference.csv          참고값 (비어 있음)
├── docker/                Dockerfile, docker-compose.yml
├── baseline/              기준선 (기준선 실행 뒤 생성)
└── results/               실행 결과 (git 제외)
```
