"""Nghiệp vụ danh sách chiến sĩ: kiểm tra, lọc, sắp xếp."""

from collections.abc import Iterable
from dataclasses import dataclass

from app.core.vietnamese import contains_words, fold, name_key, normalize_text, text_key

RANKS = (
    "Binh nhì",
    "Binh nhất",
    "Hạ sĩ",
    "Trung sĩ",
    "Thượng sĩ",
    "Thiếu úy",
    "Trung úy",
    "Thượng úy",
    "Đại úy",
    "Thiếu tá",
    "Trung tá",
    "Thượng tá",
    "Đại tá",
)
_RANK_ORDER = {fold(rank): index for index, rank in enumerate(RANKS)}

FIELD_LABELS = {
    "full_name": "Họ và tên",
    "rank": "Cấp bậc",
    "position": "Chức vụ",
    "hometown": "Quê quán",
    "squad": "Tiểu đội/Khẩu đội",
}
MAX_LENGTH = 100


@dataclass(frozen=True)
class SubUnit:
    id: int
    name: str
    soldier_count: int = 0


@dataclass(frozen=True)
class Soldier:
    id: int
    full_name: str
    rank: str
    position: str
    hometown: str
    squad: str
    sub_unit_id: int
    sub_unit_name: str


@dataclass(frozen=True)
class SoldierInput:
    """Dữ liệu người dùng nhập. Chỉ họ tên là bắt buộc."""

    full_name: str
    rank: str = ""
    position: str = ""
    hometown: str = ""
    squad: str = ""

    @classmethod
    def clean(cls, **values: object) -> "SoldierInput":
        return cls(**{name: normalize_text(value) for name, value in values.items()})

    def errors(self) -> dict[str, str]:
        result = {}
        for field, label in FIELD_LABELS.items():
            value = getattr(self, field)
            if field == "full_name" and not value:
                result[field] = "Thiếu họ và tên"
            elif len(value) > MAX_LENGTH:
                result[field] = f"{label} dài quá {MAX_LENGTH} ký tự"
        return result


@dataclass(frozen=True)
class SoldierFilter:
    keyword: str = ""
    sub_unit_id: int | None = None
    rank: str = ""
    position: str = ""
    squad: str = ""

    @property
    def active(self) -> bool:
        return self != SoldierFilter()


def rank_key(rank: str) -> tuple:
    """Xếp theo thứ bậc quân hàm; nhận cả dạng "Thiếu úy QNCN"."""
    folded = fold(rank)
    for name, order in _RANK_ORDER.items():
        if folded == name or folded.startswith(name + " "):
            return order, text_key(rank)
    return len(RANKS), text_key(rank)


def filter_soldiers(soldiers: Iterable[Soldier], criteria: SoldierFilter) -> list[Soldier]:
    def matches(s: Soldier) -> bool:
        if criteria.sub_unit_id is not None and s.sub_unit_id != criteria.sub_unit_id:
            return False
        if criteria.rank and s.rank != criteria.rank:
            return False
        if criteria.position and s.position != criteria.position:
            return False
        if criteria.squad and s.squad != criteria.squad:
            return False
        text = " ".join((s.full_name, s.rank, s.position, s.hometown, s.squad))
        return contains_words(text, criteria.keyword)

    return [s for s in soldiers if matches(s)]


def _blank_last(value: str) -> tuple:
    return not value, text_key(value)


SORT_KEYS = {
    "full_name": lambda s: name_key(s.full_name),
    "rank": lambda s: rank_key(s.rank),
    "position": lambda s: _blank_last(s.position),
    "sub_unit": lambda s: (text_key(s.sub_unit_name), _blank_last(s.squad)),
    "squad": lambda s: _blank_last(s.squad),
    "hometown": lambda s: _blank_last(s.hometown),
    "created": lambda s: s.id,
}


def sort_soldiers(
    soldiers: Iterable[Soldier], field: str = "full_name", descending: bool = False
) -> list[Soldier]:
    """Sắp xếp; các dòng bằng nhau luôn theo thứ tự tên A đến Z."""
    by_name = sorted(soldiers, key=SORT_KEYS["full_name"])
    return sorted(by_name, key=SORT_KEYS[field], reverse=descending)


def distinct(values: Iterable[str], key=text_key) -> list[str]:
    return sorted({v for v in values if v}, key=key)
