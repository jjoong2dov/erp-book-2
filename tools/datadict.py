#!/usr/bin/env python3
"""실제 PostgreSQL 에서 데이터 사전(테이블·컬럼·제약·인덱스)을 뽑아 Markdown 으로.
사용: datadict.py --db yeje > data_dictionary.md  (psql 필요)"""
import argparse
import subprocess

AREAS = [('accounts_', '사용자·권한'), ('common_', '공통'), ('masters_', '기준 정보'),
         ('inventory_', '재고'), ('purchase_', '구매'), ('sales_', '판매'),
         ('approval_', '결재'), ('finance_', '재무'),
         ('accounting_', '회계'), ('hr_', '인사·근태'), ('payroll_', '급여')]


def q(args, sql):
    out = subprocess.run(['psql', '-h', 'localhost', '-p', str(args.port), '-U', args.user,
                          '-d', args.db, '-AtF', '\t', '-c', sql],
                         capture_output=True, text=True, check=True).stdout
    return [l.split('\t') for l in out.splitlines() if l]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', default='5432')
    ap.add_argument('--user', default='erpbook')
    ap.add_argument('--db', default='yeje')
    a = ap.parse_args()
    tables = [r[0] for r in q(a, "select table_name from information_schema.tables "
                                 "where table_schema='public' and table_type='BASE TABLE' order by 1")]
    print('# 데이터 사전 (실제 DB에서 자동 생성)\n')
    for prefix, area in AREAS:
        ts = [t for t in tables if t.startswith(prefix)]
        if not ts:
            continue
        print(f'## {area}\n')
        for t in ts:
            print(f'### {t}\n')
            print('| 컬럼 | 자료형 | NULL | 기본값 |\n|---|---|---|---|')
            for c, typ, nn, d in q(a, f"select a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull, "
                                      f"coalesce(pg_get_expr(d.adbin, d.adrelid), '') from pg_attribute a "
                                      f"left join pg_attrdef d on d.adrelid=a.attrelid and d.adnum=a.attnum "
                                      f"where a.attrelid='{t}'::regclass and a.attnum>0 and not a.attisdropped "
                                      f"order by a.attnum"):
                d = '' if d.startswith('nextval') else d
                print(f'| {c} | {typ} | {"아니오" if nn == "t" else "예"} | {d} |')
            cons = q(a, f"select conname, pg_get_constraintdef(oid) from pg_constraint "
                        f"where conrelid='{t}'::regclass and contype<>'p' order by contype, conname")
            if cons:
                print('\n제약:\n')
                for n, d in cons:
                    print(f'- `{n}` {d}')
            idx = q(a, f"select indexname, indexdef from pg_indexes where tablename='{t}' "
                       f"and indexname not like '%_pkey' order by 1")
            idx = [(n, d) for n, d in idx if not any(n == c[0] for c in cons)]
            if idx:
                print('\n인덱스:\n')
                for n, d in idx:
                    print(f'- `{n}` {d.split(" USING ")[1] if " USING " in d else d}')
            print()


if __name__ == '__main__':
    main()
