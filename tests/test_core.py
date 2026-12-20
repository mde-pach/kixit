import pytest

from kixit.core.plan import FileChange, Kind


@pytest.mark.parametrize(
    ("old", "new", "kind"),
    [(None, "x", Kind.CREATE), ("x", None, Kind.REMOVE), ("x", "x", Kind.UNCHANGED), ("x", "y", Kind.UPDATE)],
)
def test_change_kind(old: str | None, new: str | None, kind: Kind) -> None:
    assert FileChange.between("f", old, new).kind is kind


def test_nothing_to_nothing_is_an_error() -> None:
    with pytest.raises(ValueError, match="nothing before"):
        FileChange.between("f", None, None)


def test_counts() -> None:
    assert FileChange.between("f", "a\nb\nc\n", "a\nB\nc\nd\n").counts() == (2, 1)
