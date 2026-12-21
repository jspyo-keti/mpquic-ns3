# 3w-4w: 핸드오버 사전 점검 (3주차 STEP 1)

브랜치 `feat/w3-w4-handover`. 1~2주차 기준선은 `1w-2w/` (`1w-2w/baseline/baseline.csv`).
과업지시서 원칙대로 시뮬레이터 제약은 코드를 고치지 않고 기록만 하며, 처리 방향은 3주차 중간 세미나에서 정한다.

## 문서

| 파일 | 내용 |
|---|---|
| `docs/handover-code-check-overview.md` | 전체 요약: 4항목 결론, 발견한 코드 이상, 1~2주차 degrade 결과 연계, 세미나 안건 |
| `docs/handover-code-check-1.md` | ① 경로 변화 구현 방식: degrade의 링크 속성 변경, 경로 추가(시작 때만), 경로 제거·PATH_ABANDON 미구현 |
| `docs/handover-code-check-2.md` | ② 타임아웃 재전송 경로: 손실 경로로만 재전송, TLP·RTO, 타이머 계산 오류(XOR 백오프 등) |
| `docs/handover-code-check-3.md` | ③ MP_ACK 반환 경로: 받은 경로로만 ACK, 급단절 때 예상 흐름 |
| `docs/handover-code-check-4.md` | ④ 시계열 변수: Trace로 얻을 수 있는 것과 추가 계측이 필요한 것 |

1~4번 문서는 결론 → 실제 코드(파일·줄 번호와 인용) → 동작 설명 → 세미나 안건 순서다. 줄 번호는 커밋 `72f820d` 기준.
