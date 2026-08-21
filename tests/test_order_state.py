from app.order_state import is_valid_transition


def test_valid_pending_to_processing():
    assert is_valid_transition("pending", "processing") is True


def test_valid_pending_to_rejected():
    assert is_valid_transition("pending", "rejected") is True


def test_valid_processing_to_ready_for_delivery():
    assert is_valid_transition("processing", "ready_for_delivery") is True


def test_valid_ready_for_delivery_to_out_for_delivery():
    assert is_valid_transition("ready_for_delivery", "out_for_delivery") is True


def test_valid_out_for_delivery_to_delivered():
    assert is_valid_transition("out_for_delivery", "delivered") is True


def test_invalid_pending_to_delivered():
    assert is_valid_transition("pending", "delivered") is False


def test_invalid_processing_to_pending():
    assert is_valid_transition("processing", "pending") is False


def test_delivered_is_terminal():
    assert is_valid_transition("delivered", "pending") is False


def test_rejected_is_terminal():
    assert is_valid_transition("rejected", "processing") is False
