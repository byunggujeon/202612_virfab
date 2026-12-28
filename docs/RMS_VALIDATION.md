# RMS 인수·회귀 보고서 · 개발자 전용

2026-12-28 · Python 3.11 · 기준 커밋 `b6de19ee63782ec05df5f9a45ecdcc05db6de7a1` 이후 작업 트리 · 빌드 `a8d8de35c64733bd`. 빌드는 기존 인수 도구와 같이 main.py, uv.lock, virfab의 파일과 tests의 Python 파일을 정렬해 연결한 SHA-256의 앞 16자다. 문서와 tools는 해시 범위 밖이다.

Master `c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed` · PARAMETRIC@1 · NMOS_01.controls@1. 별도 표시가 없으면 임시 SQLite와 초기 seed 101을 사용했다. 시험·로그·본 보고서는 연구 Agent에 제공하지 않는다.

## 판정

| 범위 | 관측 결과 | 증거 |
|---|---|---|
| 변경 요구 VF-P-001~074 | PASS 74, FAIL 0, BLOCKED 0, NOT_RUN 0 | [기준별 판정과 시험 함수](../results/tests/rms_acceptance.csv) |
| 단위 및 통합 회귀 | 193개 통과. 기존 178개와 추가 15개 | [실행 로그](../results/tests/rms_checks.txt) |
| 기존 AT-001~090 | PASS 89, FAIL 1, 미실행 0 | [전체 결과](../results/tests/acceptance-rms.csv) · [일별 운전](../results/tests/endurance-rms.csv) |
| 제한 프로필 HTTP | A 첫 Lot 4장, 후속 2장, B 2장. 같은 등록 개정으로 재실행 | [요청과 응답 발췌](../results/tests/rms_requests.json) · [실제 Job과 최종 집계](../results/tests/rms_http.json) |
| Chromium UI | 검색·두 제어 편집·검증·등록·비교·활성화·배정·승인·발행·진행·조회·후속 초안·사용 중지 통과 | [브라우저 절차](../tests/browser_rms.py) · [실행 로그](../results/tests/rms_checks.txt) |

VF-P는 요구사항별 검증 판정이다. 74개 독립 함수로 집계하지 않는다. 여러 항목이 한 시나리오와 동일 증거를 공유한다. 062의 문서와 073의 표현은 수동 검토를 포함한다. 061은 기존 결과 대비 신규 회귀가 없는지로 판정했다. **원본 인수 시험 전체는 불합격 1건이 남는다.** 기존 [수율 개정 시험](../results/tests/acceptance-yield-v2.csv)과 동일하게 AT-055에서 시험표의 9.7778 → 13.2778 µm와 식 및 fixture의 9.7986 → 13.2986 µm가 다르다. 증가분과 ION 판정은 일치한다. 원본 ZIP과 판정 기준을 유지했다.

초기 브라우저 회귀에서 마지막 운전 삭제 후 작업 화면이 남는 문제를 발견해 수정했다. 전체 재실행에서 해당 경로와 신규 RMS 화면을 확인했다. 30일 부하 시험은 기존 Fab의 15일 백업에서 복원 후 16~30일 재실행과 연속 실행을 비교한다. 신규 모델의 30일 대량 등록 부하를 측정한 자료는 아니다.

## 물성·시간 검증

- [사전 수치 기준](../tests/test_parametric.py)의 동일 UID L-W01, 사용량 50에서 기본 물성 배열을 비교한다. 기준 설정의 정규화 이득이 1인 점을 근거로 상대 허용 오차 0, 절대 허용 오차 1e-10을 사용했다. M05.03과 M23.01은 관측을 그대로 대조했다. 별도 FULL L 4장 기본 운전은 두 모델 모두 52개 공개 묶음, 유효 2,484개, PASS 874개, 수율 35.1852%다.
- 223개 제조 항목의 전달을 점검했다. M02·M20은 동일 난수의 이산 판정을 고려해 제거율 계산 근거를 확인한다. 대표 반응과 2×2 상호작용 대비 검출 기준은 1e-8이다. 산화의 비선형성, M16과 M21의 선후 관계, 약한 유량 항과 게이트 누설·구동 전류의 상충을 확인했다.
- min과 max 조합, 비유한 입력 거절, 명칭만 바꾼 동일 설정, 서로 다른 UID·seed·가상 장비 편차를 확인했다. [실행 통합 시험](../tests/test_rms.py)에서는 19개 방문 설정을 변경하고 실제 소요 시간·관측 수와 결과 차이를 비교했다. 측정 실패 후 재측정 시 제조 상태 보존, 보류와 재세정, 진행 Lot 변경, 인접 실험 공유, 분기와 복원도 확인했다.

## HTTP와 브라우저에서 확인한 경계

1. [HTTP 시험](../tests/rms_http.py)은 격리된 로컬 서버에 관리자와 독립 ENGR·ECO·OP를 발급한다. M15.05의 main_s 100/99와 finish_s 122/125를 조합한다. 첫 Lot은 POR 1개를 재사용하고 미등록 조합 3개를 생성한다. 4 UID의 조건 해시가 모두 다르고 M15.08의 source 설정이 실행 Job과 일치했다.
2. 첫 결과 공개 후 `X-138235bb3c523a772a29@1`을 기반으로 @2를 등록했다. 기존 EPS 4건이 그대로였다. A의 후속 Lot에서 두 개정을 비교하고 B에서 @1의 ID와 해시를 그대로 재사용했다. B의 유효 Die는 1,242개다. 중지 후 신규 후보에서 제외되고 이전 snapshot과 실행 기록이 보존됐다. ID는 실행마다 새로 생성된다.
3. 공개 직전·직후 관측, CSV와 XLSX, 다른 영역과 금지된 조회·예측·로그 접근을 시험했다. 요청 기록에서 토큰과 HTTP 헤더는 수집하지 않았고 응답의 event_refs, 바이너리 본문은 생략했다. 웹 시험은 내부 복수 역할로 2장을 진행하고 제한 ENGR로 재접속해 개정 초안을 만들었다. 별도 시험에서 EQ 검토와 작성자 분리를 확인했다.
4. 운영 DB는 읽기 전용 연결로 임시 복사했다. 새 버전으로 두 번 열기 전후 11개 기존 테이블의 순서별 행 수와 내용 해시가 일치했다. Run 2개, 명령 41개, 사건 38,782개, 물성 4,803개, 계측 묶음 2,801개였다. 신규 자산·초안·분기 상태 복구는 별도 시험 DB에서 수행했다.

## 재실행

설치된 Chromium과 Playwright가 필요하다. 실제 운영 서버를 대상으로 실행하지 않는다. 아래 인수 시험은 AT-055가 일치하지 않으면 종료 코드 1을 반환한다. 기존 결과를 보존하려면 출력 경로를 새 이름으로 지정한다.

```bash
uv run --frozen python -m unittest discover -v
uv run --frozen python -m tests.rms_http
uv run --frozen --with playwright==1.62.0 python -m tests.browser_rms
uv run --frozen --with playwright==1.62.0 python -m tests.acceptance --browser --reference --install --endurance results/tests/endurance-local.csv --report results/tests/acceptance-local.csv
uv run --frozen python -m tools.rms_catalog
uv run --frozen python -m tools.rms_migration_check virfab.db
```

검증 범위는 기본 NMOS_01 Master와 시험한 경로에 한한다. 모든 변경 Master의 설비 조합, 모든 파라미터의 전수 곱, 임의 동시 사용자 수와 실제 반도체 공정 성능을 보증하지 않는다. 단일 조합당 1장인 HTTP 실험은 통합 확인용이다. 기존 계정은 자동으로 연구 계정이 되지 않는다. 배포 전 [영역 설정과 복원 절차](ADMIN.md)를 따른다.
