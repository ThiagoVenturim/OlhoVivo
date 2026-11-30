import math

import pytest

from olhovivo.coordenadas import (
    PontoCartesiano,
    cartesiano_para_geografico,
    cartesiano_para_polar,
    distancia_haversine_m,
    geografico_para_cartesiano,
    geografico_para_polar,
    polar_para_cartesiano,
    polar_para_geografico,
)
from olhovivo.modelos import ErroEntrada, PontoGeo, PontoPolar, ZonaPolar

ORIGEM = PontoGeo(lat=-23.55052, lon=-46.633308)


def test_polar_para_cartesiano_angulos_cardeais():
    assert polar_para_cartesiano(PontoPolar(10.0, 0.0)) == PontoCartesiano(10.0, 0.0)
    assert polar_para_cartesiano(PontoPolar(10.0, 90.0)) == PontoCartesiano(0.0, 10.0)
    assert polar_para_cartesiano(PontoPolar(10.0, 180.0)) == PontoCartesiano(-10.0, 0.0)
    assert polar_para_cartesiano(PontoPolar(10.0, 270.0)) == PontoCartesiano(0.0, -10.0)


@pytest.mark.parametrize(
    ("raio", "angulo"),
    [
        (0.0, 0.0),
        (12.5, 0.0),
        (25.0, 37.5),
        (40.0, 135.0),
        (18.2, 240.0),
        (99.9, 359.5),
    ],
)
def test_ida_e_volta_polar_cartesiano(raio, angulo):
    original = PontoPolar(raio, angulo)
    cart = polar_para_cartesiano(original)
    recuperado = cartesiano_para_polar(cart)
    assert math.isclose(recuperado.raio_m, original.raio_m, abs_tol=1e-6)
    assert math.isclose(recuperado.angulo_graus, original.angulo_graus, abs_tol=1e-6)


@pytest.mark.parametrize(
    ("x_m", "y_m"),
    [
        (0.0, 0.0),
        (30.0, 40.0),
        (-25.0, 15.0),
        (-10.0, -50.0),
        (45.0, -20.0),
    ],
)
def test_ida_e_volta_cartesiano_geografico(x_m, y_m):
    original = PontoCartesiano(x_m, y_m)
    geo = cartesiano_para_geografico(original, ORIGEM)
    recuperado = geografico_para_cartesiano(geo, ORIGEM)
    assert math.isclose(recuperado.x_m, original.x_m, abs_tol=1e-2)
    assert math.isclose(recuperado.y_m, original.y_m, abs_tol=1e-2)


@pytest.mark.parametrize(
    ("raio", "angulo"),
    [
        (15.0, 30.0),
        (50.0, 120.0),
        (80.0, 215.0),
        (25.0, 330.0),
    ],
)
def test_ida_e_volta_polar_geografico_e_distancia(raio, angulo):
    polar = PontoPolar(raio, angulo)
    geo = polar_para_geografico(polar, ORIGEM)
    assert math.isclose(distancia_haversine_m(ORIGEM, geo), raio, rel_tol=1e-3)
    polar_rec = geografico_para_polar(geo, ORIGEM)
    assert math.isclose(polar_rec.raio_m, raio, abs_tol=2e-2)
    assert math.isclose(polar_rec.angulo_graus, angulo, abs_tol=1e-2)


def test_zona_polar_contem_e_envolve_zero_graus():
    setor = ZonaPolar(5.0, 30.0, 0.0, 90.0)
    assert setor.contem_polar(PontoPolar(15.0, 45.0))
    assert not setor.contem_polar(PontoPolar(3.0, 45.0))
    assert not setor.contem_polar(PontoPolar(15.0, 180.0))
    assert setor.centro_polar == PontoPolar(17.5, 45.0)

    setor_wrap = ZonaPolar(10.0, 20.0, 350.0, 20.0)
    assert setor_wrap.contem_polar(PontoPolar(15.0, 355.0))
    assert setor_wrap.contem_polar(PontoPolar(15.0, 10.0))
    assert not setor_wrap.contem_polar(PontoPolar(15.0, 180.0))
    assert setor_wrap.centro_polar == PontoPolar(15.0, 5.0)


def test_validacoes_de_coordenadas_e_zona_polar():
    with pytest.raises(ErroEntrada, match="lat"):
        PontoGeo(95.0, 0.0)
    with pytest.raises(ErroEntrada, match="lon"):
        PontoGeo(0.0, 190.0)
    with pytest.raises(ErroEntrada, match="raio_m"):
        PontoPolar(-1.0, 45.0)
    with pytest.raises(ErroEntrada, match="angulo_graus"):
        PontoPolar(10.0, 400.0)
    with pytest.raises(ErroEntrada, match="raio_min_m < raio_max_m"):
        ZonaPolar(20.0, 10.0, 0.0, 90.0)
    with pytest.raises(ErroEntrada, match="iguais"):
        ZonaPolar(5.0, 10.0, 45.0, 45.0)
    with pytest.raises(ErroEntrada, match="finitas"):
        PontoCartesiano(float("nan"), 0.0)
    with pytest.raises(ErroEntrada, match="polos"):
        cartesiano_para_geografico(PontoCartesiano(10.0, 10.0), PontoGeo(89.95, 0.0))
