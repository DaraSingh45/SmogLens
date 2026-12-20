"""Make tests independent of the time of day: the pipeline rejects night photos via sun position,
so pin the sun to mid-morning for every test."""
import pytest


@pytest.fixture(autouse=True)
def daytime_sun(monkeypatch):
    from app.context import sources

    monkeypatch.setattr(sources, "sun_position", lambda lat, lon, when=None: {"elevation_deg": 35.0, "azimuth_deg": 150.0, "is_day": True})
