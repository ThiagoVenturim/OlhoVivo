from collections.abc import Mapping
from typing import Any

import pytest
from conftest import EXEMPLOS

from olhovivo.geojson import formatar_geojson, mapa_para_geojson, salvar_geojson
from olhovivo.google_maps import (
    URL_GEOCODE,
    URL_PLACES_NEARBY,
    URL_ROADS_SNAP,
    AdaptadorGoogleMaps,
    carregar_chave_google_maps,
    enriquecer_mapa,
    ocultar_chave,
)
from olhovivo.mapa import carregar_mapa
from olhovivo.modelos import ErroEntrada


class TransporteMock:
    """Offline mock transport for Google Maps Geocoding, Roads and Places APIs."""

    def __init__(self) -> None:
        self.chamadas: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: Mapping[str, str]) -> dict[str, Any]:
        copia = dict(params)
        self.chamadas.append((url, copia))
        if url == URL_GEOCODE:
            endereco = copia.get("address", "Via Sintetica, 200")
            return {
                "status": "OK",
                "results": [
                    {
                        "formatted_address": f"{endereco}, Cidade Sintetica",
                        "place_id": "place_geo_001",
                        "geometry": {
                            "location": {"lat": -23.5505, "lng": -46.6333},
                        },
                    }
                ],
            }
        if url == URL_ROADS_SNAP:
            return {
                "snappedPoints": [
                    {
                        "location": {"latitude": -23.55051, "longitude": -46.63331},
                        "originalIndex": 0,
                        "placeId": "place_road_001",
                    },
                    {
                        "location": {"latitude": -23.55055, "longitude": -46.63335},
                        "originalIndex": 1,
                        "placeId": "place_road_001",
                    },
                ]
            }
        if url == URL_PLACES_NEARBY:
            return {
                "status": "OK",
                "results": [
                    {
                        "name": "Parquimetro Central Sintetico",
                        "place_id": "place_nearby_001",
                        "vicinity": "Rua Ficticia",
                        "geometry": {
                            "location": {"lat": -23.55049, "lng": -46.63329},
                        },
                    }
                ],
            }
        raise AssertionError(f"URL inesperada: {url}")


def test_carrega_chave_de_env_ou_dotenv(tmp_path):
    assert carregar_chave_google_maps(env={"GOOGLE_MAPS_API_KEY": "chave_teste_123"}) == "chave_teste_123"

    dotenv = tmp_path / ".env"
    dotenv.write_text("# comentario\nGOOGLE_MAPS_API_KEY=\"chave_dotenv_456\"\n", encoding="utf-8")
    assert (
        carregar_chave_google_maps(env={}, caminho_dotenv=dotenv)
        == "chave_dotenv_456"
    )

    with pytest.raises(ErroEntrada, match="GOOGLE_MAPS_API_KEY"):
        carregar_chave_google_maps(env={}, caminho_dotenv=tmp_path / "inexistente.env")


def test_chave_nunca_vaza_em_repr_ou_erro():
    segredo = "SEGREDO_MUITO_SENSIVEL_999"

    def transporte_Com_Erro(url: str, params: Mapping[str, str]) -> dict[str, Any]:
        raise RuntimeError(f"falha em {url}?key={params['key']}")

    adaptador = AdaptadorGoogleMaps(chave_api=segredo, transporte=transporte_Com_Erro)
    assert segredo not in repr(adaptador)
    assert "***" in repr(adaptador)

    with pytest.raises(ErroEntrada) as exc:
        adaptador.geocodificar("Rua Ficticia, 10")
    assert segredo not in str(exc.value)
    assert "***" in str(exc.value)
    assert segredo not in ocultar_chave(f"https://example.com?a=1&key={segredo}&b=2", segredo)


def test_enriquece_mapa_offline_e_exporta_geojson(tmp_path):
    mapa = carregar_mapa(EXEMPLOS / "mapa.yaml")
    mock = TransporteMock()
    adaptador = AdaptadorGoogleMaps(chave_api="chave_falsa_offline", transporte=mock)

    enriquecido = enriquecer_mapa(mapa, adaptador)
    assert mock.chamadas

    rot_2h = enriquecido.trecho("rot-2h")
    assert rot_2h.coordenadas is not None
    assert len(rot_2h.geometria_geo) == 2
    assert rot_2h.referencia_proxima == "Parquimetro Central Sintetico"
    assert rot_2h.rotativo is not None
    assert rot_2h.rotativo.rotulo_limite == "2h"
    assert rot_2h.rotativo.horario == "08:00-18:00"

    rot_5h = enriquecido.trecho("rot-5h")
    assert rot_5h.rotativo is not None
    assert rot_5h.rotativo.rotulo_limite == "5h"

    carga = enriquecido.trecho("carga")
    assert carga.endereco is not None
    assert "Cidade Sintetica" in carga.endereco

    colecao = mapa_para_geojson(enriquecido)
    assert colecao["type"] == "FeatureCollection"
    assert colecao["metadata"]["total_trechos"] == 7
    assert colecao["metadata"]["total_rotativos"] == 2
    assert colecao["metadata"]["total_zonas_onibus"] == 2
    assert "NAO sao autuacoes" in colecao["metadata"]["aviso"]

    por_id = {f["id"]: f for f in colecao["features"]}
    assert "referencia" in por_id
    assert por_id["rot-2h"]["properties"]["rotativo"] is True
    assert por_id["rot-2h"]["properties"]["rotativo_limite"] == "2h"
    assert por_id["rot-2h"]["properties"]["rotativo_horario"] == "08:00-18:00"
    assert por_id["rot-2h"]["geometry"]["type"] == "LineString"
    assert por_id["rot-5h"]["properties"]["rotativo_limite"] == "5h"
    assert por_id["proibido"]["properties"]["rotativo"] is False
    assert por_id["ponto-onibus"]["properties"]["zona_onibus"] is True
    assert por_id["faixa-onibus"]["properties"]["zona_onibus"] is True

    destino = salvar_geojson(enriquecido, tmp_path / "saida.geojson")
    assert destino.is_file()
    assert '"FeatureCollection"' in formatar_geojson(enriquecido)


def test_geojson_de_zona_polar_gera_poligono_fechado():
    mapa = carregar_mapa(EXEMPLOS / "mapa.yaml")
    colecao = mapa_para_geojson(mapa)
    por_id = {f["id"]: f for f in colecao["features"]}
    geom = por_id["rot-2h"]["geometry"]
    assert geom["type"] == "Polygon"
    anel = geom["coordinates"][0]
    assert len(anel) > 4
    assert anel[0] == anel[-1]
