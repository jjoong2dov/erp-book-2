# 예제상사 ERP

전자책 「ERP 따라 만들기 1권: 기본 ERP」의 예제 코드입니다. 가상의 문구 도매상 "예제상사"의 구매·재고·판매·결재·거래 전표를 다루는 작은 ERP입니다.

- Python 3.12, Django 5.2, PostgreSQL 16, Bootstrap 5.3(파일로 포함)
- 회사 데이터는 들어 있지 않습니다. 사람·거래처·품목은 모두 지어낸 예제입니다.

## 바로 돌려 보기

```bash
# PostgreSQL 준비는 1권 2장, 2권용 DB(yeje2)와 접속 정보 파일은 2권 1장
python3 -m venv ../.venv && . ../.venv/bin/activate
pip install -r requirements.txt
. ~/work/erp-dev2.env           # ERP_DB_* 접속 정보(2권 1장)
echo "$ERP_DB_NAME"             # yeje2 인지 꼭 보세요. yeje 면 1권 DB 입니다
python manage.py migrate
python manage.py test tests     # 모두 OK 면 환경이 맞습니다
python manage.py seed_demo      # 예제 데이터, 비밀번호 demo-pass-2027(예제 전용)
python manage.py runserver
```

## 장별 태그

`chNN` 태그는 책의 NN장을 마친 상태입니다. 장마다 그 장까지의 시험이 모두 통과합니다.

| 태그 | 상태 |
|---|---|
| `ch04` | 설계 문서(데이터 사전·ERD)와 도구만. 여기서 내 가지를 만들어 5장부터 따라 만듭니다 |
| `ch05` | 프로젝트 뼈대, 사용자 모델, 공통 필드·업무 오류·화면 틀 |
| `ch06` | 부서·사용자·퇴사 처리 |
| `ch07` | 권한 그룹·데이터 범위 |
| `ch08` | 공통 코드·문서 번호·요청 열쇠·감사 기록 함수 |
| `ch09` | 거래처·품목·창고·거래처별 단가 |
| `ch10` | 재고 원장·잔액, 이동평균, 기초 재고, 대사 |
| `ch11` | 발주·입고 |
| `ch12` | 수주·출고, 동시 출고 시험 |
| `ch13` | 반품·재고 조정·재고 실사 |
| `ch14` | 전자결재·첨부 |
| `ch15` | 거래 전표·수금·지급·월 마감 |
| `ch16` | 조회·엑셀·인덱스 |
| `ch17` | 감사 기록 조회·보호·점검 |
| `ch18` | 한 달 시나리오 시험 |
| `ch19` | 배포·백업 (= `main`) |

```bash
git switch -c my-erp ch04       # 4장 상태에서 내 가지를 만들어 시작
git diff ch11 -- purchase/      # 11장을 마친 뒤 책의 코드와 비교
git show ch11:docs/data_dictionary.md > book_ch11.md   # 그 장의 데이터 사전
```

## 라이선스

MIT. `static/vendor/` 의 Bootstrap 은 Bootstrap 의 MIT 라이선스(`static/vendor/BOOTSTRAP_LICENSE`)를 따릅니다.
