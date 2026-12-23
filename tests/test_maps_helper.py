"""Unit tests for Sawaari's map and routing helpers.

All HTTP calls are mocked: this suite is deterministic and does not depend on
OpenStreetMap or OSRM being online.
"""
from unittest.mock import Mock, patch

import pytest
import requests

import maps_helper


def fake_response(payload):
    response = Mock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


@patch("maps_helper.requests.get")
def test_search_place_parses_coordinates_and_names(mock_get):
    mock_get.return_value = fake_response([
        {"lat": "9.9816", "lon": "76.2999", "display_name": "Kochi, Kerala"}
    ])

    places = maps_helper.search_place("Kochi")

    assert places == [(9.9816, 76.2999, "Kochi, Kerala")]
    args, kwargs = mock_get.call_args
    assert args[0].endswith("/search")
    assert kwargs["params"]["format"] == "json"
    assert kwargs["params"]["countrycodes"] == "in"
    assert kwargs["timeout"] == 10
    assert kwargs["headers"]["User-Agent"]


@patch("maps_helper.requests.get")
def test_search_place_returns_empty_list_when_no_match(mock_get):
    mock_get.return_value = fake_response([])

    assert maps_helper.search_place("not a real place") == []


@patch("maps_helper.requests.get")
def test_search_place_propagates_http_errors(mock_get):
    mock_get.return_value.raise_for_status.side_effect = requests.HTTPError("429")

    with pytest.raises(requests.HTTPError):
        maps_helper.search_place("Kochi")


@patch("maps_helper.requests.get")
def test_get_route_converts_osrm_coordinates_and_units(mock_get):
    mock_get.return_value = fake_response({
        "code": "Ok",
        "routes": [{
            "distance": 12500,
            "duration": 1800,
            "geometry": {
                "coordinates": [[76.2999, 9.9816], [76.3100, 9.9900]]
            },
        }],
    })

    km, minutes, points = maps_helper.get_route(
        (9.9816, 76.2999, "Pickup"),
        (9.9900, 76.3100, "Drop"),
    )

    assert km == 12.5
    assert minutes == 30
    # OSRM uses [longitude, latitude]; map libraries use (latitude, longitude).
    assert points == [(9.9816, 76.2999), (9.9900, 76.3100)]
    args, kwargs = mock_get.call_args
    assert "/76.2999,9.9816;76.31,9.99" in args[0]
    assert kwargs["params"] == {"overview": "full", "geometries": "geojson"}
    assert kwargs["timeout"] == 15


@patch("maps_helper.requests.get")
def test_get_route_rejects_missing_routes(mock_get):
    mock_get.return_value = fake_response({"code": "NoRoute", "routes": []})

    with pytest.raises(ValueError, match="No road route found"):
        maps_helper.get_route(
            (9.9816, 76.2999, "Pickup"),
            (9.9900, 76.3100, "Drop"),
        )


@patch("maps_helper.requests.get")
def test_get_route_propagates_network_errors(mock_get):
    mock_get.side_effect = requests.Timeout("OSRM timed out")

    with pytest.raises(requests.Timeout):
        maps_helper.get_route(
            (9.9816, 76.2999, "Pickup"),
            (9.9900, 76.3100, "Drop"),
        )


def test_build_map_returns_folium_map_with_route_layers():
    folium = pytest.importorskip("folium")

    route_map = maps_helper.build_map(
        (9.9816, 76.2999, "Pickup"),
        (9.9900, 76.3100, "Drop"),
        [(9.9816, 76.2999), (9.9900, 76.3100)],
        2.4,
        8,
    )

    assert isinstance(route_map, folium.Map)
    rendered = route_map.get_root().render()
    assert "Pickup" in rendered
    assert "Destination" in rendered
    assert "Street map" in rendered
    assert "Satellite" in rendered
    assert "2.4 km" in rendered
