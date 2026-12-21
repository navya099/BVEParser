# 🚉 BVEParser

C#로 작성된 오픈BVE(OpenBVE) 루트 파서 엔진을 **Python으로 포팅한 프로젝트**입니다.  
BVE는 일본에서 개발된 열차 시뮬레이터이며, 다양한 사용자 정의 경로(CSV, RW 등)를 지원합니다.

---

## 🎯 프로젝트 개요

- **원본 프로젝트**: [OpenBVE by leezer3](https://github.com/leezer3/OpenBVE)
- **포팅 목적**: 
  - Python 환경에서 BVE 루트 데이터를 분석하거나 자동화된 도구를 개발하고자 함
  - 교육, 시각화, AI 활용 등을 위한 백엔드 구축 기반 제공

---

## 📦 주요 기능

- BVE CSV / RW 파일 파싱
- 표현식(Expression) 분리 및 정렬
- 단위 변환 및 트랙 위치 추적 처리
- 구조화된 객체지향 코드 구성
- 선형·구조물·역 정보 추출 (TXT, CSV, JSON, DXF, LandXML)
- 역방향 루트 생성

## ▶️ 실행

```bash
pip install -r requirements.txt
python main_GUI.py
python main_cui.py route.csv -o 저장폴더              # 추출
python main_cui.py route.csv -o 저장폴더 --reverse    # route_reversed.csv 추가 출력
python main_cui.py route.csv -o 저장폴더 --preview    # 구조물 없이 선형만
```

테스트는 파일별로 실행합니다: `python tests/test_reverse.py`

---

## 📁 디렉토리 구조 예시

+OPENBVE
+BVEPARSER

---

## ⚠️ 라이선스 및 저작권

- 이 프로젝트는 [leezer3](https://github.com/leezer3)님의 OpenBVE 프로젝트의 일부를 **Python으로 포팅한 비공식 프로젝트**입니다.
- **모든 원본 코드에 대한 저작권은 leezer3에게 있으며**, 본 포팅 프로젝트는 학습 및 비상업적 목적에 한해 공개되어 있습니다.
- 상업적 사용, 수정 및 재배포는 반드시 원저작자의 라이선스를 따르세요.

---

## 🙏 Special Thanks

- 오픈 소스 생태계에 기여해주신 **leezer3**님께 감사드립니다.
- 오픈BVE 프로젝트의 놀라운 구조와 확장성에 감탄하며 작업 중입니다.

---

## 📌 향후 계획

- 오브젝트 파서 구현

---

## 🛠 개발 환경

- Python 3.10 이상 권장
- Windows / Linux 호환
- `pydxf`, `pytest` 등 연동 가능

---

## 💬 문의 및 피드백

> 질문, 제안, 피드백은 언제든지 환영합니다.  
> 이슈 또는 PR을 자유롭게 남겨주세요!

---


---

## 🔖 참고

- [OpenBVE 공식 깃허브](https://github.com/leezer3/OpenBVE)
- [BVE Format 설명 (Wiki)](https://wiki.bve-routes.com/)


