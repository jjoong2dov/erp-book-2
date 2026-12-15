# 예제상사 ERP 확장편

전자책 「엑셀 대신 쓰는 우리 회사 ERP, 직접 만들기 2: 확장편」의 예제 코드입니다. 1권 완성본(`v2-start` 태그)에서 출발해
부서 트리·결재선 규칙·여러 창고·회계·근태·급여·조립을 붙입니다.

- 급여·세금·보험의 시험용 요율(`tests/payroll_rates.py`)은 실제 값이 아닙니다. 실제 요율은 `payroll/seed.py` 의 근거와
  적용 기간을 보고, 쓰기 전에 법령과 공단 안내로 다시 확인하세요.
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

## 1권에서 옮겨 오기

`scripts/upgrade_check.sh` 는 1권 코드로 만든 DB 를 이 코드로 옮긴 뒤, 전표·재고·결재 숫자가 그대로인지 비교합니다.

## 운영 점검

```bash
python manage.py daily_check --backup-dir /srv/erp/backup   # 재고·장부·감사 기록·백업
deploy/restore_drill.sh                                     # 최신 백업을 연습용 DB 에 되살려 점검
```

## 라이선스

MIT. `static/vendor/` 의 Bootstrap 은 Bootstrap 의 MIT 라이선스(`static/vendor/BOOTSTRAP_LICENSE`)를 따릅니다.
