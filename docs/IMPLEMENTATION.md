# 시스템 구현 범위와 설계 가정

[프로젝트 안내](../README.md) · [시험 결과와 예제](../results/README.md)

## 명세 분석과 구현 위치

통합 MD의 01~16장과 ZIP 내 본문을 대조했다. 00장은 ZIP에 파일별 경로가 더 있다. ZIP은 17개 본문과 master, contracts, fixtures, review 및 manifest로 구성된다. 01장의 불변 규칙, review/decisions.md, 업무별 본문과 계약표 순으로 판단한다. master는 기준 개정이며, 제안값과 합성 시험의 범위를 구분한다. 장비 방문 108개 중 103개는 시간 예산을 제공한다. 상세 시간 정책이 있으면 그 값을 먼저 사용한다.

| 요구 | 구현 위치 | 현재 범위 및 남은 작업 |
|---|---|---|
| REQ-01 | [master.py](../virfab/master.py), [catalog.py](../virfab/catalog.py) | CSV·JSON 참조, 도형, 좌표, 장비, 경로 검사. [design.py](../virfab/design.py)에서 빈 Fab, 장비·Stocker 배치, 구역 내 선로, Recipe 개정 검증. 선로 지점과 장비 모델은 템플릿 기반 |
| REQ-02 | [data.py](../virfab/data.py), [engine.py](../virfab/engine.py), [planning.py](../virfab/planning.py) | [가상 시각과 원본 Lot 재공량에 따른 자동 투입](../virfab/intake.py). FULL 108방문과 M15, M20~23, M22~23 구간. 연속 구간과 직전 Lot의 물성 복제. 계측 순서·횟수와 선택 방문 편집 및 QA 보류. 외부 인증 Snapshot 가져오기는 미구현 |
| REQ-03 | [scheduling.py](../virfab/scheduling.py), [batch.py](../virfab/batch.py), [pvd.py](../virfab/pvd.py) | [Lot 배정 정책](DISPATCH.md)과 Q-Time 경고를 지원한다. [realism.py](../virfab/realism.py)에서 장비별 편차·Drift, 확률 고장·복구와 공정 이상을 처리한다. [transport.py](../virfab/transport.py)에서 Port와 Stocker, OHT 고장과 복구를 관리한다. Batch 적격성, 셀 동시 점유, 복수 PVD와 내부 장치 고장·복구, [장비별 자동 정비·병목 분석과 생산 추이](FAB.md), 부하·이동 시간을 고려한 장비 배정과 Stocker 우회, 용량 대기 진단과 제한적 우회를 지원한다. [기간별 Unit 집계](../virfab/utilization.py)를 지원한다. 전역 최단 도착 탐색은 후속 범위다 |
| REQ-04 | [engine.py](../virfab/engine.py), [store.py](../virfab/store.py) | 정수 ms, phase와 seq, 시계 epoch, 자동·수동 실행과 복구. 반송 예약의 세대 변경과 무효 사건 기록을 지원한다. [정지 시점 저장과 독립 분기](../virfab/checkpoints.py)를 지원한다 |
| REQ-05 | [sorting.py](../virfab/sorting.py), [lineage.py](../virfab/lineage.py), [handoff.py](../virfab/handoff.py) | UID·FOUP·Slot, Lot 보류, 인계와 스캔 격리, 기본 FULL의 계보, 분할·병합, M07 재작업, Sorter 폐기 승인. 실험 중 재편과 임의 재작업 경로는 후속 범위 |
| REQ-06 | [commands.py](../virfab/commands.py), [issuance.py](../virfab/issuance.py) | 신청·발행, 반려·철회, JOINT 전원 승인, READ, 작업별 EPS 변경·부분 취소, Wafer별 그룹 편성과 발행 시 분할, 예비 그룹 및 그룹별 복수 Recipe 지정. [Lot별 실험](../virfab/lot_trials.py)은 같은 Lot의 UID·공정별 예약과 진행 중 추가 신청을 지원한다 |
| REQ-07 | [physics.py](../virfab/physics.py), [p2.py](../virfab/p2.py) | F08 물성 전파, 조건별 응답, 전류 7회 반복, Vth·SS 추출, Bin, 단일 모듈 F07 편차. Particle 생성기는 독립 시험용. 재접촉·오류와 임의 신규 계수 모델은 미구현 |
| REQ-08 | [data.py](../virfab/data.py), [analysis.py](../virfab/analysis.py) | 공개 시각 필터, 물성 격리, Map·곡선·CSV, P2 재측정·정정·군 비교와 참조 분석. M23 실험군·조건별 수율·불량·분포와 JSON 저장. [EPS 대조, M23 통계와 버전 저장](../virfab/monitoring.py). [Inline 계측·SPC·실행 장비 비교](../virfab/inline.py). [M23 수율 추이·불량 기여도·Wafer 통합·정비 및 실험 효과](../virfab/insights.py). [수율 개선 모의 계산·Wafer 배정과 실행 검증](../virfab/improvement.py). [일반 Inline 재측정](REALISM.md) 지원. 일반 계측 정정은 후속 범위 |
| REQ-09 | [index.html](../virfab/index.html), [app.js](../virfab/app.js) | 기본 메뉴 7개와 [ENGR 내 업무](../virfab/engineer.js)에서 주요 작업을 처리한다. [공정 경로와 Wafer 이력](../virfab/tracking.py)에서 진행과 실적을 확인한다. [Lot 실험](../virfab/workspace.js)과 [Wafer 조건표](../virfab/matrix.js)에서 신청·진행·실적을 관리한다. 배치 지도, 공정 경로 확인, Lot·UID 조회, M23 관측 상세 복귀와 ECO 초안 충돌 검토를 지원한다. 26개 화면 전반의 검색·비교와 과거 상태 동기화는 후속 범위다 |
| REQ-10 | [main.py](../main.py), [store.py](../virfab/store.py), [tests](../tests) | 역할과 감사, 명령 중복 방지, 충돌·동시성, 백업·복원. 단일 PC에서 전체 Fab 30일, 1/5/20 Run 성능과 새 가상환경 설치를 시험했다 |

### 구현 가정과 해석상 제한

- Run의 상태와 대기열은 JSON으로, 명령·감사·확정 사건·내부 물성·공개 관측은 별도 테이블로 저장한다. SQLite WAL과 쓰기 트랜잭션으로 단일 작성자를 보장한다. ADVANCE는 요청한 시점까지 하나의 트랜잭션을 사용한다. 장시간 계산 중 같은 설치의 다른 쓰기가 지연될 수 있다. 관측·집계·사건·감사는 과거 조회가 가능하다. 운전 전체 상태의 과거 조회와 분기는 저장한 복구 지점에 한정된다.
- M01~14의 상세 설계 원문과 전체 장비 Recipe는 제공 범위가 제한적이다. F08-UID@2와 기존 F08-UID@1은 UID와 모듈·난수 원인을 고정한다. M15의 초기 누적량은 50, M21의 기본값은 균일 400 ℃, M23은 전 위치 접촉 성공 1회로 계산한다. 검증된 수치 모델이 없는 계측은 관측을 생성하지 않는다. M15 잔류 표시는 모델 기반 검토이며 독립 검사 장비의 측정값과 구분한다.
- Port는 각 FOUP이 독립적으로 점유하며 장비당 한 번에 한 Lot을 가공한다. S형의 동등 Unit은 처리 시간에 반영한다. M14 PVD는 서로 다른 Chamber에서 여러 장을 동시에 처리하고 나머지 C/T형 내부 동작과 반송은 보수적으로 직렬화한다. OHT는 지선으로 복귀하고 직선 구간의 노드를 함께 보호한다. 경계는 해당 수순과 제조 출고 상태로 제한한다. B형 장비의 초기 Dummy는 장비·Slot별로 승인된 것으로 두고 사용 한도는 기본 미설정이다. 사용 횟수는 적재 시 증가하며 열 이력은 남아 있는 작업별 Recipe와 처리 시각에서 조회한다. 오염은 수동으로 등록한다.
- OHT는 차량별로 복귀까지 한 번의 운행을 예약한다. 500 ms 보호를 포함해 남은 구간을 공유하는 예약도 함께 정지한다. 새 경로는 차단 노드를 피해 탐색하고, 복구 시 같은 차량이 남은 시간을 이어 간다. 독립된 고장 구역은 따로 복구할 수 있다. 차량 출발 전 취소는 예약을 즉시 해제하고, 접근 중 취소는 도착 칸을 해제하면서 공차의 복귀 경로를 유지한다. 일반 도착은 정상 인계로 가정한다. 실물 스캔 불일치 격리는 M22 인계와 Sorter에서 지원한다.
- 한 FOUP은 최대 25장이다. 기본 M20 경로에서는 22장부터 첫 장의 Q가 120분을 초과하므로 화면에서 21장 단위 분할 입고를 제안한다. 별도 입고 명령 중 실패하면 앞선 입고분은 유지된다. M21은 한 Lot을 한 회차로 처리한다. 5장 이상은 1번부터 순서대로 제품을 배치한다. 세정 전에는 한 번에 한 그룹씩 검사·반송·FGA 정비 일정을 예측하고 적재 시 UID별 Q를 확정한다. 예약 이후 새 지연이 발생할 수 있다. 7,200,001 ms부터 해당 UID를 기록하고 같은 FOUP을 보류한다. QA가 두께 하한을 검토한 후 같은 묶음의 재세정을 1회 승인할 수 있다. Q 초과 후 자동 재편과 폐기 판정은 후속 범위다.
- M22는 선행 작업과 UID별 완료, 발행된 EPS 범위, 보류와 승인 문서를 확인한다. 자동 모드는 SYSTEM이 시뮬레이션의 Slot 지도를 읽고 수동 모드는 OP가 실물 스캔을 입력한다. 승인된 예외의 별도 범위 지정과 외부 스캐너 연동은 미구현이다.
