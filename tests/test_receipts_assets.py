"""Regression tests for receipt HTML escaping and generated vehicle assets."""
import pytest

import assets
import receipts


def test_colour_for_normalizes_known_colour_names():
    assert assets.colour_for("  BLUE ") == "#1E88E5"
    assert assets.colour_for("unknown", default="#123456") == "#123456"


@pytest.mark.parametrize("kind,expected_height", [("car", 90), ("scooter", 111), ("bike", 111)])
def test_vehicle_returns_rgba_image_with_expected_aspect_ratio(kind, expected_height):
    image = assets.vehicle(kind, "#FFC107", 180)

    assert image.mode == "RGBA"
    assert image.size == (180, expected_height)


def test_vehicle_rejects_unknown_kind():
    with pytest.raises(KeyError):
        assets.vehicle("spaceship", "#FFC107", 180)


def sample_receipt(**overrides):
    receipt = {
        "pid": "P12345",
        "paid_at": "2026-12-23 12:00",
        "customer": "Asha",
        "customer_id": "1001",
        "provider": "Suresh",
        "provider_label": "Driver",
        "vehicle": "Swift Dzire",
        "kind": "car",
        "pickup": "Kochi",
        "dest": "Ernakulam",
        "km": 12.5,
        "rate": 10,
        "base": 125.0,
        "offer": "Christmas",
        "disc": 0.5,
        "discount_amt": 62.5,
        "gst_amt": 3.125,
        "total": 65.63,
        "method": "UPI",
    }
    receipt.update(overrides)
    return receipt


def test_receipt_contains_trip_and_payment_details():
    rendered = receipts.build_receipt(sample_receipt())

    assert "P12345" in rendered
    assert "Kochi" in rendered
    assert "Ernakulam" in rendered
    assert "₹65.63" in rendered
    assert "UPI" in rendered


def test_receipt_escapes_untrusted_place_and_customer_text():
    rendered = receipts.build_receipt(sample_receipt(
        customer='<img src=x onerror="alert(1)">',
        pickup='<script>alert("pickup")</script>',
    ))

    assert '<script>alert("pickup")</script>' not in rendered
    assert '<img src=x onerror="alert(1)">' not in rendered
    assert "&lt;script&gt;" in rendered
    assert "&lt;img" in rendered
