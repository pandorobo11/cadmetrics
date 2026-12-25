from cadmetrics.units import normalize_unit


def test_normalize_unit_aliases() -> None:
    assert normalize_unit("meters") == "m"
    assert normalize_unit("millimeter") == "mm"
    assert normalize_unit("inch") == "in"
