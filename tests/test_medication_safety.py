from app.medication_safety import medication_requires_prescription


def test_medication_requires_prescription():
    assert medication_requires_prescription("Amoxicillin") is True


def test_unknown_medication_requires_prescription():
    assert medication_requires_prescription("Unknown Medicine") is True


def test_empty_medication_name_requires_prescription():
    assert medication_requires_prescription("") is True


def test_whitespace_medication_name_requires_prescription():
    assert medication_requires_prescription("   ") is True