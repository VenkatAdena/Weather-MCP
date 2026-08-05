"""Tests for global_weather_mcp_server module."""

import pytest
from global_weather_mcp_server import format_alert


def test_format_alert():
    """Test the format_alert function."""
    feature = {
        "properties": {
            "event": "Tornado Warning",
            "areaDesc": "Cook County",
            "severity": "Extreme",
            "description": "A tornado has been sighted.",
            "instruction": "Take shelter immediately.",
        }
    }
    result = format_alert(feature)
    assert "Tornado Warning" in result
    assert "Cook County" in result
    assert "Extreme" in result
    assert "A tornado has been sighted." in result
    assert "Take shelter immediately." in result


def test_format_alert_with_missing_fields():
    """Test format_alert with missing optional fields."""
    feature = {
        "properties": {
            "event": "Wind Advisory",
        }
    }
    result = format_alert(feature)
    assert "Wind Advisory" in result
    assert "Unknown" in result
    assert "No description available" in result
    assert "No specific instructions provided" in result
