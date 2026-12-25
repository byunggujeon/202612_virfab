# 시험 결과와 실험 예제

[프로젝트 안내](../README.md) · [검증 방법과 판정 근거](../docs/VALIDATION.md)

이 폴더에는 개발 검증과 실습에 사용한 파일을 모았습니다. 실제 운전 이력은 프로젝트 루트의 `virfab.db`에 저장됩니다. 아래 보고서는 운영 DB와 독립적으로 생성합니다.

## 시험 보고서

| 파일 | 확인할 내용 |
|---|---|
| [인수 시험](tests/acceptance.csv) | 명세 90개 항목의 예상값, 실제값, 판정, 시험 코드와 빌드 |
| [기본 부하](tests/endurance.csv) | 가상 30일의 일별 투입·재공·완료 수와 복원 검증 |
| [자동 분할·정비 적용](tests/production.csv) | 동일 부하에서 M19 분할과 MET-01 정비를 적용한 결과 |
| [동시 운전 성능](tests/performance.csv) | 1·5·20개 운전의 처리 시간과 자원 사용량을 측정한 기록 |

## 실험 예제와 조건표

| 목적 | 파일 | 생성 모듈 |
|---|---|---|
| 공정별 실험 조건 확인 | [Step별 조건표](examples/conditions.csv) | `tools.condition_list` |
| 한 Lot의 여러 실험 비교 | [25장 Wafer별 실적](examples/lot_example.csv) | `tools.lot_example` |
| 노광과 수율의 관계 분석 | [노광 분석 Excel](examples/gate_study.xlsx) · [요약 CSV](examples/gate_study.csv) · [동일 UID 대조](examples/gate_paired.csv) · [SS 실험](examples/ss_study.csv) | `tools.research_example` |
| 실험 설계와 통합 비교 | [DOE 배정](examples/doe_assignments.csv) · [운전별 품질 비교](examples/doe_quality.xlsx) | `tools.optimization_example` |
| 배정 정책 비교 | [네 가지 배정 정책](examples/dispatch_example.csv) | `tools.dispatch_example` |
| Inline Gate CD 분석 | [분석 Excel](examples/inline_gate.xlsx) · [측정 위치별 기록](examples/inline_gate.csv) | `tools.inline_example` |
| 정기 투입과 기존 Lot 예약 | [30일 투입 이력](examples/intake_example.csv) | `tools.intake_example` |

## 다시 생성하기

프로젝트 루트에서 다음 명령을 실행하면 `examples/inline_gate.csv`와 `examples/inline_gate.xlsx`가 갱신됩니다. 다른 예제는 마지막 인자를 표의 생성 모듈로 바꾸세요. 같은 이름의 기존 출력 파일을 유지하려면 먼저 사본을 보관하세요.

```bash
uv run --frozen python -m tools.inline_example
```

시험 보고서는 [시험 및 배포 절차](../docs/VALIDATION.md)에 따라 생성합니다. `--report`와 `--endurance`에 별도 경로를 지정하면 배포용 보고서를 유지하면서 다른 시험 결과를 저장할 수 있습니다.
