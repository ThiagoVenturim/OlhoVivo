"""Spatial coordinate conversions: polar <-> cartesian <-> geographic (WGS84).

Used to describe parking stretches relative to a reference point (such as a
camera pole) using radial distance in metres and azimuth/angle in degrees, or
to map local offsets in metres to latitude and longitude for GeoJSON rendering
and street-map enrichment.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from olhovivo.modelos import ErroEntrada, PontoGeo, PontoPolar

# Mean Earth radius in metres (WGS84 spherical local tangent plane approximation).
RAIO_TERRA_M = 6_371_008.8


@dataclass(frozen=True, slots=True)
class PontoCartesiano:
    """Local tangent plane offset in metres from a reference origin: x = East, y = North."""

    x_m: float
    y_m: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.x_m) and math.isfinite(self.y_m)):
            raise ErroEntrada("ponto cartesiano: coordenadas x_m e y_m devem ser finitas")


def polar_para_cartesiano(polar: PontoPolar) -> PontoCartesiano:
    """Convert polar coordinates (radius in m, mathematical angle in degrees) to local (x, y).

    Angle convention: 0 degrees points East (+x), 90 degrees points North (+y),
    counter-clockwise in standard polar coordinates.
    """
    rad = math.radians(polar.angulo_graus)
    x = polar.raio_m * math.cos(rad)
    y = polar.raio_m * math.sin(rad)
    return PontoCartesiano(x_m=round(x, 9), y_m=round(y, 9))


def cartesiano_para_polar(ponto: PontoCartesiano) -> PontoPolar:
    """Convert local cartesian coordinates (x_m East, y_m North) to polar (radius, angle)."""
    raio = math.hypot(ponto.x_m, ponto.y_m)
    if raio == 0.0:
        return PontoPolar(raio_m=0.0, angulo_graus=0.0)
    angulo = math.degrees(math.atan2(ponto.y_m, ponto.x_m)) % 360.0
    if math.isclose(angulo, 360.0, abs_tol=1e-9):
        angulo = 0.0
    return PontoPolar(raio_m=raio, angulo_graus=angulo)


def cartesiano_para_geografico(ponto: PontoCartesiano, origem: PontoGeo) -> PontoGeo:
    """Project local (x_m East, y_m North) offset onto WGS84 (lat, lon) around ``origem``."""
    if abs(origem.lat) >= 89.9:
        raise ErroEntrada("origem geografica muito proxima aos polos para projecao local")
    dlat = math.degrees(ponto.y_m / RAIO_TERRA_M)
    fator_lon = RAIO_TERRA_M * math.cos(math.radians(origem.lat))
    dlon = math.degrees(ponto.x_m / fator_lon)
    lat = origem.lat + dlat
    lon = ((origem.lon + dlon + 180.0) % 360.0) - 180.0
    if not (-90.0 <= lat <= 90.0):
        raise ErroEntrada(f"deslocamento cartesiano resultou em latitude fora de [-90, 90]: {lat}")
    return PontoGeo(lat=round(lat, 8), lon=round(lon, 8))


def geografico_para_cartesiano(destino: PontoGeo, origem: PontoGeo) -> PontoCartesiano:
    """Compute local (x_m East, y_m North) in metres of ``destino`` relative to ``origem``."""
    if abs(origem.lat) >= 89.9:
        raise ErroEntrada("origem geografica muito proxima aos polos para projecao local")
    dlat_rad = math.radians(destino.lat - origem.lat)
    dlon_rad = math.radians(destino.lon - origem.lon)
    y_m = dlat_rad * RAIO_TERRA_M
    x_m = dlon_rad * RAIO_TERRA_M * math.cos(math.radians(origem.lat))
    return PontoCartesiano(x_m=round(x_m, 6), y_m=round(y_m, 6))


def polar_para_geografico(polar: PontoPolar, origem: PontoGeo) -> PontoGeo:
    """Convert polar coordinates relative to ``origem`` directly to WGS84 (lat, lon)."""
    return cartesiano_para_geografico(polar_para_cartesiano(polar), origem)


def geografico_para_polar(destino: PontoGeo, origem: PontoGeo) -> PontoPolar:
    """Convert a geographic point ``destino`` into polar coordinates relative to ``origem``."""
    return cartesiano_para_polar(geografico_para_cartesiano(destino, origem))


def distancia_haversine_m(a: PontoGeo, b: PontoGeo) -> float:
    """Great-circle distance in metres between two WGS84 points."""
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    return 2 * RAIO_TERRA_M * math.asin(min(1.0, math.sqrt(h)))
