"""OlhoVivo: decision support for parking enforcement.

The core (street rules, dwell time, infraction decision) is deterministic and
has no dependency on network access or on a vision model. Detections come in
through the ``FonteDeteccao`` protocol. The output is an alert for a human
traffic agent to review; nothing here issues a fine.
"""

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
from olhovivo.fonte import FonteDeteccao, FonteFake, carregar_deteccoes
from olhovivo.geojson import formatar_geojson, mapa_para_geojson, salvar_geojson
from olhovivo.google_maps import (
    AdaptadorGoogleMaps,
    carregar_chave_google_maps,
    enriquecer_mapa,
    enriquecer_trecho,
    ocultar_chave,
)
from olhovivo.mapa import Mapa, carregar_mapa
from olhovivo.modelos import (
    REGRAS_COM_JANELA,
    REGRAS_ONIBUS,
    Deteccao,
    ErroEntrada,
    Infracao,
    MetadadosRotativo,
    PontoGeo,
    PontoPolar,
    Regra,
    Trecho,
    Veiculo,
    ZonaPolar,
)
from olhovivo.pipeline import analisar
from olhovivo.relatorio import montar_relatorio

__version__ = "0.1.0"

__all__ = [
    "REGRAS_COM_JANELA",
    "REGRAS_ONIBUS",
    "AdaptadorGoogleMaps",
    "Deteccao",
    "ErroEntrada",
    "FonteDeteccao",
    "FonteFake",
    "Infracao",
    "Mapa",
    "MetadadosRotativo",
    "PontoCartesiano",
    "PontoGeo",
    "PontoPolar",
    "Regra",
    "Trecho",
    "Veiculo",
    "ZonaPolar",
    "analisar",
    "carregar_chave_google_maps",
    "carregar_deteccoes",
    "carregar_mapa",
    "cartesiano_para_geografico",
    "cartesiano_para_polar",
    "distancia_haversine_m",
    "enriquecer_mapa",
    "enriquecer_trecho",
    "formatar_geojson",
    "geografico_para_cartesiano",
    "geografico_para_polar",
    "mapa_para_geojson",
    "montar_relatorio",
    "ocultar_chave",
    "polar_para_cartesiano",
    "polar_para_geografico",
    "salvar_geojson",
]
