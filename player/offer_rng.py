"""[2026-12-04 신설, 신민용 확정 — 플레이어 오퍼 창 전용 난수]

오퍼 창(OfferWindow)이 카드마다 정하는 값 세 가지 — 연봉 협상 횟수, 구단 제시 계약 기간, 기간 협상 횟수 — 를
게임 공용 random(AI 세계가 같이 쓰는 흐름)이 아니라 카드마다 따로 만든 random.Random(시드)로 굴린다.

왜: 예전엔 창을 열 때 성인 카드 수만큼 공용 난수를 썼다. 그래서 오퍼 수가 1장만 달라져도(유스 노출 효과 등)
AI 세계의 이적·경기·선수 생성 결과가 통째로 달라졌고, 창을 닫았다 다시 열거나 불러오기만 해도 계약 기간을
다시 굴려 같은 일이 생겼다. 이제 창은 공용 난수를 한 번도 쓰지 않는다.

시드 키 = 이 모듈 버전 | 월드 소금 | 선수 식별자 | 오퍼 창 키 | 카드 식별자 | 값 종류
  · 월드 소금: database.get_world_salt() — 세이브 내용으로 정해 meta에 저장, 새 프로세스·불러오기에도 같다.
  · 선수 식별자: 이름·국적·출생 연도.
  · 오퍼 창 키: 창을 처음 만든 (연도:구간). 카드에 박아 저장하므로 다른 주에 복원해도 바뀌지 않는다.
  · 카드 식별자: 계약 형태·구역·구단 id·자기 구단 제안 종류·유스 단계·직접 지원 순번 + 같은 식별자 안의 차례.
    표시 순서(목록 위치)는 키에 넣지 않는다 — 카드 순서를 바꿔도 각 카드의 값은 같다.
  · 직접 지원 카드는 그 창에서 몇 번째로 성공한 지원인지(_apply_seq)를 키에 넣는다 — 지원마다 따로, 같은 지원은 같은 값.
해시는 hashlib.blake2b(프로세스마다 바뀌는 내장 hash() 쓰지 않음) → 64비트 정수 시드.

키는 창을 처음 만들 때 카드 dict의 "_rng_key"에 박고, 오퍼 목록과 함께 저장(save_pending_offer_state)된다.
값 자체도 창 상태(offer_years·neg_used·years_used)로 저장되므로 복원 때는 저장값을 그대로 쓰고, 다시 계산이
필요해도 같은 키라 같은 값이 나온다.

협상 버튼을 누를 때 쓰는 OfferWindow._neg_rng(시드 없는 별도 Random)는 이 모듈과 무관하다(그대로 둔다).
"""
import hashlib
import random

VERSION = "offer_card_rng_v1"
_KEY = "_rng_key"
_APPLY_SEQ = "_apply_seq"


def _seed(*parts) -> int:
    h = hashlib.blake2b("|".join(str(x) for x in parts).encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(h, "big")


def player_key(p) -> str:
    p = p or {}
    return f"{p.get('name') or ''}/{p.get('nationality') or ''}/{p.get('birth_year') or 0}"


def window_key() -> str:
    """지금 오퍼 창 키(연도:구간). 구간 밖에서 열린 창이면 연도:주."""
    import game_engine as ge
    st = ge.get_state() or {}
    return ge.offer_window_key(st.get("current_year"), st.get("current_week")) \
        or f"{st.get('current_year')}:w{st.get('current_week')}"


def card_ident(o) -> str:
    o = o or {}
    return "/".join(str(x) for x in (o.get("contract_kind") or "", o.get("_zone") or "", o.get("team_id") or 0,
                                     o.get("myv_kind") or "", o.get("vy_stage") or "", o.get(_APPLY_SEQ) or 0))


def stamp(offers, p=None, wkey=None):
    """키가 없는 카드에 시드 키를 박는다(이미 있는 카드는 그대로 — 복원·직접 지원 추가 때 기존 카드 값 보존).
    공용 random을 쓰지 않는다."""
    todo = [o for o in offers if not o.get(_KEY)]
    if not todo:
        return offers
    from database import get_world_salt
    if p is None:
        import game_engine as ge
        p = ge.get_player() or {}
    base = f"{VERSION}|{get_world_salt()}|{player_key(p)}|{wkey or window_key()}"
    used = {}
    for o in offers:          # 차례는 이미 키가 있는 카드까지 세어 같은 식별자끼리 겹치지 않게
        k = o.get(_KEY)
        if k:
            used[k] = True
    seen = {}
    for o in offers:
        if o.get(_KEY):
            continue
        ident = card_ident(o)
        n = seen.get(ident, 0)
        while f"{base}|{ident}#{n}" in used:
            n += 1
        seen[ident] = n + 1
        o[_KEY] = f"{base}|{ident}#{n}"
        used[o[_KEY]] = True
    return offers


def rng(o, tag) -> random.Random:
    """카드 o의 값 종류 tag("neg" 연봉 협상 횟수 / "cy" 제시 계약 기간 / "yrs" 기간 협상 횟수) 전용 난수."""
    return random.Random(_seed(o[_KEY], tag))


def _no_neg(o):
    from youth import my_youth as _MYV
    return _MYV.youth_section(o) and o.get("no_negotiation")


def roll_attempts(offers, prob_fn, tag):
    """협상 시도 횟수 {목록 위치: 횟수}. 협상 없는 유스 카드는 0."""
    import game_engine as ge
    out = {}
    for i, o in enumerate(offers):
        out[i] = 0 if _no_neg(o) else ge.roll_negotiation_attempts(prob_fn(i), rng=rng(o, tag))
    return out


def roll_years(offers, age):
    """구단 제시 계약 기간 [목록 순서]. 협상 없는 유스 카드는 0."""
    import game_engine as ge
    return [0 if _no_neg(o) else ge._calc_contract_years(age, o.get("tier", 3), o.get("country"), rng=rng(o, "cy"))
            for o in offers]


def window_rolls(offers, age, prob_fn):
    """OfferWindow 새 창(복원 아님)의 초기값 — (협상 횟수, 제시 계약 기간, 기간 협상 횟수). 카드에 키가 박혀 있어야 한다."""
    return roll_attempts(offers, prob_fn, "neg"), roll_years(offers, age), roll_attempts(offers, prob_fn, "yrs")