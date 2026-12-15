"""2권 6장: 결재 문서 종류마다 '결재가 끝났을 때 부를 함수'를 한곳에 등록한다.

결재 모듈은 발주·구매 요청·지출 결의가 무엇인지 모른다. 종류 코드로 아래 표를 찾아 부를 뿐이다.
처리 함수는 결재와 같은 트랜잭션 안에서 불린다 → 처리 함수가 실패하면 결재 승인도 함께 취소된다.
"""
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Kind:
    code: str                # 'PO'
    name: str                # '발주'
    field: str               # ApprovalDoc 에서 대상을 가리키는 칸 이름
    get: Callable            # (id) -> 대상 문서(잠그지 않음)
    title: Callable          # (대상) -> 결재 제목
    submit: Callable         # (id, user) 대상 상태를 '결재 중'으로
    approved: Callable       # (id, user) 마지막 승인 때
    rejected: Callable       # (id, user)
    recalled: Callable       # (id, user)
    amount: Callable = lambda t: 0   # (대상) -> 결재선 규칙을 고를 금액
    facts: Callable = lambda t: []   # (대상) -> 결재 화면에 보일 [(이름, 값)]


KINDS = {}


def register(kind):
    KINDS[kind.code] = kind


def kind_of(code):
    try:
        return KINDS[code]
    except KeyError:
        raise LookupError(f'등록되지 않은 결재 종류: {code}')
