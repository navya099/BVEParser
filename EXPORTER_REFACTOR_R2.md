# Exporter Refactor R2 — 데이터 추출 엔진 통합

기준: BVEParser_Exporter_Refactor_R1.zip (사용자 정상 작동 확인).

## 변경
- `expor_module/extractor.py`: 신규. 파서 객체를 읽어 공용 스냅샷을 구축. 전체 추출에서는 트랙 엘리먼트와 블록을 각각 한 번 순회하며 본선 위치의 좌표축 변환을 공유한다.
- `expor_module/schemas.py`: 기존 AlignmentRecord/StructureRecord의 필드와 순서를 유지. BlockRecord, RailRecord, StationRecord, FormRecord, FreeObjectRecord, RouteExportData 추가.
- `expor_module/legacy_writer.py`: 신규. 기존 TXT 8개를 스냅샷에서 직렬화하며 기존 구분자/공백/헤더/정렬/줄바꿈 유지.
- `expor_module/exporter.py`: 호출 조정 역할. 기존 생성자, extract_and_save, extract_alignment, extract_structure, export_route_data API 유지. extract/save API 추가. CSV/JSON 저장은 R4에서 분리할 예정.
- GUI/CUI, RouteLoader, 파서, DXF 및 LandXML 계산 코드 변경 없음.

## 사용법
기존 GUI/CUI 실행과 호출 방식은 그대로.

```python
from expor_module.exporter import BVEExporter
exporter = BVEExporter(output_dir="output")
# data/current_route: 기존 파서에서 얻은 객체
exporter.extract_and_save(data, current_route)
# 또는 별도 추출/저장
snapshot = exporter.extract(data, current_route)
exporter.save(snapshot)
BVEExporter(output_dir="output2").save(snapshot)
```

`RouteDataExtractor(current_route, data).extract()`는 파일 I/O 없이 스냅샷을 반환한다. 단, 기존 레일 객체의 가시성 판정은 객체 파일을 읽을 수 있다. `BVEExporter` 생성자는 기존과 같이 출력 디렉터리를 생성한다. DXF/LandXML 작성기는 기존 포맷별 기하 계산을 유지한다.

## 호환성 규칙
- CSV/DXF/LandXML은 기존 TrackElement 기준 (비증가 측점 padding에서 종료).
- TXT는 기존 FirstUsedBlock/BlockInterval과 블록 Pitch/Height 기준. 두 데이터 범위를 임의로 동일하게 만들지 않는다.
- 구조물은 기존 첫 일치 측점 검색이며 alignment cutoff 이후의 padding도 검색 대상이다.
- 레일 종료 좌표, 가시성, 정렬, FreeObj 계산과 명칭, 구조물 공식 그대로.

## 검증
- 8 adapter + 5 helper + 5 real integration + 5 R2 model = 23 PASS.
- R1과 실제 CSV/RW/offset/rail+FreeObj fixture 4개 x 12개 산출물 = 48 PASS (44 byte-identical, 4 DXF geometry).
- R2 model: 1회 순회, 좌표 재사용, 독립적인 두 뷰, 스냅샷 재사용/재추출, 기존 TXT API, 정거장/승강장 레코드 및 출력.
- Linux/Xvfb GUI 반복 테스트 (대화상자는 모의 응답); Windows 실노선은 사용자 검증 필요.
- 벽체 계산 타입 오류는 R3 범위로 유지. 모델 테스트에서는 벽체 계산만 모의 처리. 정거장/승강장 신규 테스트는 모의 데이터 사용.
- 대용량 노선 시간 및 메모리 사용량은 미측정. 모델/캐시 추가로 메모리 사용량이 달라질 수 있음.

## 재현 명령
```
python tests/test_adapters.py
python tests/test_exporter_helpers.py
python tests/test_extraction_model.py
python tests/test_integration.py
python tests/compare_exporter_outputs.py <R1 압축 해제 프로젝트 루트>
```
Linux GUI 테스트: `xvfb-run -a python tests/test_integration.py`.
