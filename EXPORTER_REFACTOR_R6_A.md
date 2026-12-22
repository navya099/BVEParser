# R6-A — R6-1 핵심 코드 점검 / R6-2 LandXML 기하 개선

기준: 사용자 검증 완료 R5 ZIP. 이 버전은 R6의 첫 번째 검증 후보이며 최종 RELEASE가 아니다.

## 변경
- `expor_module/landxml_exporter.py`: 고정 25m 제거. 직선은 XY 거리, 곡선은 현장과 반경에서 계산한 수평 호장. 실제 측점 간격 및 구배로 곡선 현장 교차 검증. 양/음 반경을 cw/ccw로 작성. 방위각은 북=0°, 시계 방향. 원의 중심·접선 교점을 수학적으로 직접 구하고 실패 시 원점으로 대체하지 않는다. 반원 이상의 블록 및 불일치 좌표는 오류 처리. 빈 데이터 및 중복 측점 오류 처리. 시작 BVE 측점을 기준값으로 유지하되 이후 XML 측점은 수평 누적거리로 해석해야 한다. 전체 길이는 요소별 수평 길이의 합. 기존 Y X 좌표 순서, 파일명, API 유지. 생성 날짜/시간 UTC 추가.
- `helper.py`, `extractor.py`: 빈 레일 오브젝트 판정 캐시를 추출 단위로 관리한다. 새 추출 시 파일 변경 사항 반영. `utils/math_utils.py`에서 사용하지 않는 ezdxf import 제거.
- `tests/output_compare.py`: 동일 버전 XML 비교에서 생성 날짜·시간만 제외. 기존 테스트의 기타 비교 기준 유지. 과거 버전의 compare_r*_outputs.py는 당시 산출물 비교용이므로 R6 검증에는 compare_r6_outputs.py 사용.

## 검증 (Linux / Python, GUI는 Xvfb 및 대화상자 응답 모의)
- R1~R5 기존 테스트 46개 + R6 신규 8개 = 54/54. `tests/results/r6/regression_all.log`.
- R5와 6종 시험노선 상세출력 비교: 84개 중 XML 6개 의도된 변경, 나머지 78개 동일 (텍스트 계열 60개 바이트 일치, DXF 18개 엔티티 및 좌표 일치). 기본/상세의 공통 72개 산출물도 일치 (XML timestamp 제외, DXF 도형 비교).
- XML 189개 요소의 시작·끝, 수평 거리, 곡선 반경/방위각/접선 교점, 총연장 검증. 최대 수평 구간 오차 3.66e-13 m (6종 fixture). 별도 20m 구배 및 좌우 곡선 fixture: 38개 요소, 4.69e-13 m. 이 오차는 시험 데이터의 내부 수치 검증이지 실노선 측량 정확도를 뜻하지 않는다.
- 캐시 테스트는 실제 CSV 파싱 후 동일 레일 파일에 Cube 명령 추가, 동일 추출기 재실행 후 drawn=0에서 1로 갱신 확인.

## R6-1 점검 결과 및 보류
| 위치 | 발견 내용 | 상태 |
|---|---|---|
| LandXMLExporter | 고정 25m, 시작 측점 포함 연장 오류, 수학각/방위각 혼용, PI 실패 시 원점 대체 | 이번 수정 |
| helper / extractor | 전역 empty object 캐시의 반복 실행 stale 값 | 이번 수정 |
| TextEncoding / Plugin | UTF32 LE BOM이 UTF16 LE 분기에 먼저 걸림, 인코딩 감지 중복, codec alias 문제, errors=ignore | R6-3 |
| ApplyRouteData | 1-cos(b)로 극소 교각 계산 시 정밀도 손실 가능; parser padding +600m | 극소 교각 추가 검증 예정; padding 기존 유지 |
| Plugin | CurrentRoute/CurrentHost 클래스 변수 공유, 동시 파싱 제한 | 동시 실행 검증 및 설계 별도 |
| Writers | 출력 중 실패 시 부분 파일 남을 가능성, 빈 CSV 출력 시 기존 파일 유지 | R6-5 |
| DXFManager | legacy 2D 폭 호환성 유지 | 상세 DXF로 대체 가능, R5 기본 출력 유지 |
| Host / 구조물 | 실제 메시 미복원, GroundFreeObj 미추출 | 기능 범위 유지 |

## 제한 및 사용법
- R5의 파서 샘플 끝까지 (파서가 생성한 여유 구간 포함) 기존 범위를 유지. 지오리퍼런싱, 실제 설계 선형 역산, 완화곡선/종단 LandXML, 측점 방정식(3D STA ↔ 수평 STA) 미구현. Civil3D에서 구배 구간의 누적 측점은 BVE와 달라지는 것이 정상이다.
- 반원 이상 단일 블록, 중복 XY 및 불일치 곡선은 명시적으로 실패한다. 극소 교각과 특이/비정상 실노선, 전체 LandXML XSD 검증, Windows AutoCAD/Civil3D import는 미검증.
- R6-3~R6-8(인코딩/명령 호환, 대용량 성능, 파일 실패 복구, 최종 통합, CAD 실사용, RELEASE)은 후속 단계.
- `python tests/test_landxml_r6.py`
- `python tests/test_stability_r6.py`
- `python tests/run_r6_tests.py` (Linux: `xvfb-run -a python tests/run_r6_tests.py`)
- `python tests/compare_r6_outputs.py "D:\\BVEParser_R5"` (R5 main_cui.py가 있는 경로)

참고: buildingSMART LandXML 1.2 route data https://buildingsmart.fi/infra/bSI_LandXML12_MVD/pages/3_Alignments.html ; Autodesk Civil3D LandXML coordinate and station convention https://help.autodesk.com/cloudhelp/2026/ENU/Civil3D-UserGuide/files/GUID-4D10ABA5-5EA0-41A8-BB61-C3F446CE7C6B.htm .
