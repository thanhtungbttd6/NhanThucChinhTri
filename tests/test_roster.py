import sqlite3

import pytest

from app.core.roster import Soldier, SoldierFilter, SoldierInput, filter_soldiers, sort_soldiers
from app.core.vietnamese import fold, normalize_text
from app.data import database
from app.data.database import Database
from app.data.roster_repository import RosterRepository


def person(id, name, rank="Binh nhì", position="Chiến sĩ", hometown="Hà Nội", unit=1, squad=""):
    return Soldier(id, name, rank, position, hometown, squad, unit, f"Trung đội {unit}")


@pytest.fixture
def repo(tmp_path):
    db = Database(tmp_path / "t.db")
    yield RosterRepository(db)
    db.close()


def names(soldiers):
    return [s.full_name for s in soldiers]


def test_text_helpers():
    assert fold("Đặng Thị Ưởng") == "dang thi uong"
    assert normalize_text("  Ngu\u0079e\u0302\u0303n   Văn ") == "Nguyễn Văn"


def test_sort_by_given_name_in_vietnamese_order():
    people = ["Lê Văn Đức", "Trần Bình", "Phạm Văn Dũng", "Lê Ân", "Lê An", "Bùi Văn An", "Lê Ánh"]
    result = names(sort_soldiers([person(i, n) for i, n in enumerate(people)]))
    assert result == [
        "Bùi Văn An", "Lê An", "Lê Ánh", "Lê Ân", "Trần Bình", "Phạm Văn Dũng", "Lê Văn Đức",
    ]  # fmt: skip


def test_sort_by_rank_uses_hierarchy_and_keeps_names_ascending():
    people = [
        person(1, "Lê C", "Thượng sĩ"),
        person(2, "Lê B", "Binh nhất"),
        person(3, "Lê A", "Binh nhất"),
        person(4, "Lê D", "Thiếu úy QNCN"),
        person(5, "Lê E", "Khác"),
    ]
    assert names(sort_soldiers(people, "rank")) == ["Lê A", "Lê B", "Lê C", "Lê D", "Lê E"]
    assert names(sort_soldiers(people, "rank", True)) == ["Lê E", "Lê D", "Lê C", "Lê A", "Lê B"]


def test_filter_combines_conditions_and_ignores_accents():
    people = [
        person(1, "Đỗ Văn Hùng", hometown="Nghệ An"),
        person(2, "Đỗ Văn Hưng", unit=2),
        person(3, "Trần Văn Hùng", rank="Hạ sĩ"),
    ]
    assert len(filter_soldiers(people, SoldierFilter())) == 3
    assert names(filter_soldiers(people, SoldierFilter(keyword="hung do"))) == [
        "Đỗ Văn Hùng",
        "Đỗ Văn Hưng",
    ]
    assert names(filter_soldiers(people, SoldierFilter(keyword="hùng đỗ"))) == ["Đỗ Văn Hùng"]
    assert names(filter_soldiers(people, SoldierFilter(keyword="nghệ an"))) == ["Đỗ Văn Hùng"]
    in_squad = person(4, "Vũ An", squad="Tiểu đội 2")
    assert filter_soldiers([*people, in_squad], SoldierFilter(squad="Tiểu đội 2")) == [in_squad]
    assert filter_soldiers(people, SoldierFilter(rank="Hạ sĩ", sub_unit_id=2)) == []


def test_add_update_delete(repo):
    first, second, *_ = repo.sub_units()
    repo.add_many(first.id, [SoldierInput.clean(full_name=" Lê  An ", hometown=None)])
    soldier = repo.soldiers()[0]
    assert soldier.full_name == "Lê An"
    repo.update(soldier.id, second.id, SoldierInput("Lê An", "Binh nhất", "", "", "Tiểu đội 1"))
    changed = repo.soldiers()[0]
    assert (changed.rank, changed.squad, changed.sub_unit_name) == (
        "Binh nhất",
        "Tiểu đội 1",
        second.name,
    )
    repo.delete([soldier.id])
    assert repo.count() == 0


def test_bulk_add_is_all_or_nothing(repo):
    good = SoldierInput("Lê An", "Binh nhì", "Chiến sĩ", "Huế")
    with pytest.raises(ValueError):
        repo.add_many(repo.sub_units()[0].id, [good, SoldierInput("")])
    with pytest.raises(sqlite3.IntegrityError):
        repo.add_many(999, [good])
    assert repo.count() == 0


def test_sub_unit_rules(repo):
    unit = repo.sub_units()[0]
    repo.add_many(unit.id, [SoldierInput("Lê An", "Binh nhì", "Chiến sĩ", "Huế")])
    with pytest.raises(ValueError, match="vẫn còn chiến sĩ"):
        repo.delete_sub_unit(unit.id)
    with pytest.raises(ValueError, match="đã có"):
        repo.save_sub_unit("trung đội 2")
    repo.save_sub_unit("Trung đội 10")
    assert [u.name for u in repo.sub_units()][-1] == "Trung đội 10"
    repo.save_sub_unit("Tiểu đội cối", unit.id)
    assert repo.soldiers()[0].sub_unit_name == "Tiểu đội cối"


def test_data_survives_reopen_and_is_backed_up_before_migration(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    db = Database(path)
    db.set_setting("sound", "0")
    db.close()
    monkeypatch.setattr(database, "MIGRATIONS", (*database.MIGRATIONS, "CREATE TABLE x (id)"))
    db = Database(path)
    assert db.get_setting("sound") == "0"
    db.close()
    monkeypatch.undo()
    version = len(database.MIGRATIONS)
    assert list((tmp_path / "backups").glob(f"*truoc-nang-cap-v{version}-*"))
    with pytest.raises(RuntimeError, match="mới hơn"):
        Database(path)
