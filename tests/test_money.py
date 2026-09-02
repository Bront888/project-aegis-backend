from decimal import Decimal

import pytest

from app.money import naira_to_kobo


def test_naira_to_kobo_converts_integer_naira():
    assert naira_to_kobo(1500) == 150000


def test_naira_to_kobo_converts_decimal_naira():
    assert naira_to_kobo(1500.50) == 150050
    assert naira_to_kobo(Decimal("1500.99")) == 150099


def test_naira_to_kobo_rejects_non_positive_amounts():
    for amount in (0, -1, "0", "-1"):
        with pytest.raises(ValueError, match="greater than zero"):
            naira_to_kobo(amount)


def test_naira_to_kobo_rejects_sub_kobo_precision():
    for amount in ("1500.001", "0.005"):
        with pytest.raises(ValueError, match="smaller than one kobo"):
            naira_to_kobo(amount)
