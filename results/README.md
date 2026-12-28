# 시험 결과와 실험 예제

## 공통 RMS · 2026-12-28

[지원 범위와 동작](../docs/RMS.md) · [인수 결과 해설](../docs/RMS_VALIDATION.md) · [74개 판정](tests/rms_acceptance.csv) · [기존 90개 재실행](tests/acceptance-rms.csv) · [30일 운전](tests/endurance-rms.csv)

외부 연동용 데이터는 [공개 파라미터 목록](examples/parameter_catalog.json)이다. [방문별 지원 범위](examples/rms_steps.csv), [이관표](examples/rms_mapping.csv), [기준 개정](examples/rms_standards.csv), [내부 HTTP 요청 자료](tests/rms_requests.json), [실행 결과](tests/rms_http.json) 및 [시험 요약](tests/rms_checks.txt)은 개발·검증 전용이다.

[프로젝트 안내](../README.md) · [검증 방법과 판정 근거](../docs/VALIDATION.md)

운전 이력은 프로젝트 루트의 `virfab.db`에 저장됩니다. 새 파일은 용도에 맞게 아래 경로에 저장합니다.

| 용도 | 프로젝트 루트 기준 경로 | 관리 방법 |
|---|---|---|
| 개발 검증 결과 | `results/tests/` | [출력 도구](../tools/outputs.py)의 `report_path()` 사용 |
| 재현 가능한 실습 예제 | `results/examples/` | 같은 도구의 `example_path()` 사용 |
| 실제 운전에서 생성한 분석표, 보고서, 시안 | `results/analysis/` | Run ID와 조회 시점을 파일명에 포함하고 Git과 배포 ZIP에서 제외 |

아래 시험 보고서와 실습 예제는 운영 DB와 독립적으로 생성합니다.

## 시험 보고서

| 파일 | 확인할 내용 |
|---|---|
| [인수 시험](tests/acceptance.csv) | 명세 90개 항목의 예상값, 실제값, 판정, 시험 코드와 빌드 |
| [수율 모델 개정 후 재검증](tests/acceptance-yield-v2.csv) | F08-UID@2 도입 후 81건 통과, 기존 AT-055 불일치 1건, 8건 미실행 |
| [기본 부하](tests/endurance.csv) | 가상 30일의 일별 투입·재공·완료 수와 복원 검증 |
| [자동 분할 적용](tests/production.csv) | M19 자동 분할, 장비별 정비, Stocker 자동 우회 및 전기검사 완료량 |
| [동시 운전 성능](tests/performance.csv) | 1·5·20개 운전의 처리 시간과 자원 사용량을 측정한 기록 |

## 실험 예제와 조건표

| 목적 | 파일 | 생성 모듈 |
|---|---|---|
| 공정별 실험 조건 확인 | [Step별 조건표](examples/conditions.csv) | `tools.condition_list` |
| 한 Lot의 여러 실험 비교 | [25장 Wafer별 실적](examples/lot_example.csv) | `tools.lot_example` |
| 노광과 수율의 관계 분석 | [노광 분석 Excel](examples/gate_study.xlsx) · [요약 CSV](examples/gate_study.csv) · [동일 UID 대조](examples/gate_paired.csv) · [SS 실험](examples/ss_study.csv) | `tools.research_example` |
| 실험 설계와 통합 비교 | [DOE 배정](examples/doe_assignments.csv) · [운전별 품질 비교](examples/doe_quality.xlsx) | `tools.optimization_example` |
| 배정 정책 비교 | [네 가지 배정 정책](examples/dispatch_example.csv) | `tools.dispatch_example` |
| 동일 UID로 장비 고유 편차와 Drift 비교 | [전기검사 셀 2대와 기준값](examples/tool_effects.csv) | `tools.realism_example` |
| SS 개선 8개 조합의 모의 결과와 발행·실행 대조 | [24장 실험 Excel](examples/yield_experiment.xlsx) | `tools.improvement_example` |
| 5개 Seed별로 동일한 4장의 조건 8개 비교 | [수율·SS·Ig 모의 결과](examples/yield_window.csv) | `tools.improvement_example` |
| M21 최종 열처리와 SS 비교 | [실험 효과와 Wafer 통합표](examples/yield_insights.xlsx) | `tools.insights_example` |
| Inline Gate CD 분석 | [분석 Excel](examples/inline_gate.xlsx) · [측정 위치별 기록](examples/inline_gate.csv) | `tools.inline_example` |
| 정기 투입과 기존 Lot 예약 | [30일 투입 이력](examples/intake_example.csv) | `tools.intake_example` |

## 다시 생성하기

프로젝트 루트에서 다음 명령을 실행하면 `examples/inline_gate.csv`와 `examples/inline_gate.xlsx`가 갱신됩니다. 다른 예제는 마지막 인자를 표의 생성 모듈로 바꾸세요. 같은 이름의 기존 출력 파일을 유지하려면 먼저 사본을 보관하세요.

```bash
uv run --frozen python -m tools.inline_example
```

시험 보고서는 [시험 및 배포 절차](../docs/VALIDATION.md)에 따라 생성합니다. `--report`와 `--endurance`에 별도 경로를 지정하면 배포용 보고서를 유지하면서 다른 시험 결과를 저장할 수 있습니다.
