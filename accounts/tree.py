"""2권 4장: 부서 트리. 재귀 CTE 로 "이 부서와 그 아래 모든 부서"를 한 번에 구한다."""
from django.db import connection

SUBTREE_SQL = """
WITH RECURSIVE t(id) AS (
    SELECT id FROM accounts_department WHERE id = %s
    UNION                                   -- UNION(ALL 아님): 혹시 순환이 있어도 끝난다
    SELECT d.id FROM accounts_department d JOIN t ON d.parent_id = t.id
)
SELECT id FROM t
"""


def subtree_ids(dept_id):
    """dept_id 와 그 아래 모든 부서의 id 목록. dept_id 가 없으면 빈 목록."""
    if not dept_id:
        return []
    with connection.cursor() as cur:
        cur.execute(SUBTREE_SQL, [dept_id])
        return [r[0] for r in cur.fetchall()]


ANCESTORS_SQL = """
WITH RECURSIVE t(id, parent_id) AS (
    SELECT id, parent_id FROM accounts_department WHERE id = %s
    UNION
    SELECT d.id, d.parent_id FROM accounts_department d JOIN t ON d.id = t.parent_id
)
SELECT id FROM t
"""


def ancestor_ids(dept_id):
    """dept_id 와 그 위 모든 부서(맨 위까지)."""
    with connection.cursor() as cur:
        cur.execute(ANCESTORS_SQL, [dept_id])
        return [r[0] for r in cur.fetchall()]
