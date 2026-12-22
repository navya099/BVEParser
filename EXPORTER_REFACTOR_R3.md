# Exporter Refactor R3 — 구조물 추출

기준: 사용자 정상 작동 확인을 받은 R2 ZIP. GUI/CUI, 선형 계산, 기존 TXT/CSV/DXF/LandXML writer의 출력 규칙은 유지.

## 변경 내용
- `expor_module/structure_extractor.py`: Wall/Dike, rail-aligned FreeObj, Pole, Form/Roof edge 삽입점 추출 공통 모듈.
- `helper.py`: P = P0 + dx*Side + dy*Up + (STA-STA0)*Direction. 원본 절대 좌표를 오프셋으로 잘못 사용하지 않음. 입력 벡터를 변경하지 않음. 출력 축은 X,Z,Y. 문자열 및 [경로] 객체 정의를 경로 문자열로 정규화.
- `extractor.py`: block index - FirstUsedBlock 로 레일 요소를 선택하고 측점까지 검증. padding은 구조물 위치로 사용하지 않음. 레일 FreeObj 좌표는 한 번 계산하여 JSON/TXT에 공유.
- `RouteData.py`: Wall/Dike의 블록별 상태를 clone하고 Pole의 scalar 상태를 복사. End 명령이 앞 블록 상태를 바꾸지 않음.
- `Namespaces/NonTrack/Structure.py`: 누락된 Wall/Dike/Form/Roof 좌우/중앙 객체 등록을 추가. 실제 메시 로딩은 기존처럼 하지 않음.
- `Namespaces/Track/Track.py`: FreeObj -1 및 미등록 rail 검사 조건의 우선순위 수정.

## 출력 계약
12개 출력 파일 이름 및 `structures.json`의 기존 7개 키 유지. JSON에 wall/dike/freeobj/form/roof/pole category 추가. 양측 Wall/Dike는 각각 한 레코드. Form/Roof는 양쪽 edge(또는 L/R 지정 한쪽)의 레일 삽입점. Pole은 절대 측점이 지정 간격의 배수인 블록에 배치하고, 복수 레일 mode의 Location은 3.8m 배수의 횡방향 오프셋. 단일 레일 pole은 좌우 반전되더라도 삽입점은 동일함.

`structures.json` 좌표는 메시 중심, 벽면 위치, 전주 기초 중심 또는 승강장 경계가 아니라 **오브젝트 삽입 기준점**이다. 실제 모델 자체의 좌표/변형은 포함하지 않는다. 기존 7개 키를 보존하기 위해 반전/회전 정보는 따로 출력하지 않는다.

OpenBVE 공식 CSV 명세 참고: https://openbve-project.net/documentation/HTML/route_csv.html (Track.Wall, Track.Dike, Track.Pole, Track.FreeObj, Structure namespace).

## 검증
- Linux + Xvfb, Python 실제 파서와 Tk 이벤트 루프. 대화상자 응답은 테스트 코드로 대체.
- 기존 테스트 23개 (구조물 관련 2개는 R3 의도적 변경에 맞추어 mock 제거 및 기대값 갱신), R3 신규 9개.
- R2 비교: 4개 시험 노선 x 12개 파일. 47개 동일(43개 바이트 일치 + DXF 4개 도형 일치), 1개 JSON은 FreeObj 2개 추가가 의도적이며 기존 TXT의 좌표와 일치하는지 확인.
- 새 구조물 시험 노선은 시작 측점 100m, rail offset 4m, pole offset 7.6m, 25m 및 20m 블록, 곡선과 구배, rail end/restart 등을 검증.
- 시험 노선 15개 구조물 레코드 생성 및 GUI/CUI 12개 파일 비교.
- 명령: `python tests/run_r3_tests.py` (Linux GUI 포함: `xvfb-run -a python tests/run_r3_tests.py`). 이전 `test_adapters.py`의 모의 모듈은 프로세스 전역에 설치되므로 `unittest discover`로 한 프로세스에서 섞어 실행하지 말 것. 전용 runner는 프로세스를 분리함.
- `python tests/compare_exporter_outputs.py <압축 해제한 R2 프로젝트 루트>`.

## 남은 범위
- GroundFreeObj(-1)는 파싱 오류 수정 및 파싱 테스트만 완료; 지면 기준 실제 월드 좌표 추출은 아직 지원하지 않음.
- Form/Roof 중앙 변형 메시 및 secondary=0(stub) 배치, 단일 전주 반전/FreeObj yaw-pitch-roll 출력, 오브젝트 실제 메시 분석은 미구현.
- Wall/Dike/Pole/Form/Roof의 RW 전용 문법에 대한 별도 실노선 검증, Windows 환경 및 대용량 실노선 검증은 미완료. LandXML 25m 하드코딩 등 기존 선형 writer 문제는 변경하지 않음.
- 본 버전은 R3 지원 범위에 대한 자동검증 후보이며 사용자의 최종 승인 전이다.
