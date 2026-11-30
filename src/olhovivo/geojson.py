"""Export an enriched street-rule ``Mapa`` to GeoJSON (RFC 7946) for map visualization.

GeoJSON coordinates use ``[longitude, latitude]`` order per RFC 7946.
Polar zones are rendered as closed ``Polygon`` annular sectors around the map's
reference point; stretches with road-snapped paths become ``LineString`` features;
stretches with a single geographic point become ``Point`` features.

The FeatureCollection includes the decision-support notice and carries no
personal data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from olhovivo.coordenadas import polar_para_geografico
from olhovivo.mapa import Mapa
from olhovivo.modelos import REGRAS_ONIBUS, PontoGeo, PontoPolar, Regra, Trecho, ZonaPolar
from olhovivo.relatorio import AVISO


def _coord(ponto: PontoGeo) -> list[float]:
    return [round(ponto.lon, 7), round(ponto.lat, 7)]


def _poligono_zona_polar(
    zona: ZonaPolar, origem: PontoGeo, passos_arco: int = 16
) -> list[list[float]]:
    """Build a closed GeoJSON linear ring ``[[lon, lat], ...]`` for an annular polar sector."""
    ini = zona.angulo_inicio_graus % 360.0
    fim = 360.0 if zona.angulo_fim_graus == 360.0 else zona.angulo_fim_graus % 360.0
    arco = fim - ini if ini <= fim else (360.0 - ini) + fim
    n = max(4, passos_arco)

    anel: list[list[float]] = []
    # Outer arc from start angle to end angle.
    for i in range(n + 1):
        ang = (ini + arco * (i / n)) % 360.0
        p = polar_para_geografico(PontoPolar(zona.raio_max_m, ang), origem)
        anel.append(_coord(p))

    # Inner arc back from end angle to start angle.
    if zona.raio_min_m > 0:
        for i in range(n, -1, -1):
            ang = (ini + arco * (i / n)) % 360.0
            p = polar_para_geografico(PontoPolar(zona.raio_min_m, ang), origem)
            anel.append(_coord(p))
    else:
        anel.append(_coord(origem))

    if anel[0] != anel[-1]:
        anel.append(list(anel[0]))
    return anel


def _geometria_trecho(trecho: Trecho, referencia: PontoGeo | None) -> dict[str, Any] | None:
    if len(trecho.geometria_geo) >= 2:
        return {
            "type": "LineString",
            "coordinates": [_coord(p) for p in trecho.geometria_geo],
        }
    if trecho.zona_polar is not None and referencia is not None:
        return {
            "type": "Polygon",
            "coordinates": [_poligono_zona_polar(trecho.zona_polar, referencia)],
        }
    if len(trecho.geometria_geo) == 1:
        return {
            "type": "Point",
            "coordinates": _coord(trecho.geometria_geo[0]),
        }
    if trecho.coordenadas is not None:
        return {
            "type": "Point",
            "coordinates": _coord(trecho.coordenadas),
        }
    return None


def _propriedades_trecho(trecho: Trecho) -> dict[str, Any]:
    eh_rotativo = trecho.regra is Regra.ROTATIVO
    eh_onibus = trecho.regra in REGRAS_ONIBUS
    janela = trecho.janela_efetiva_minutos
    props: dict[str, Any] = {
        "id": trecho.id,
        "nome": trecho.nome,
        "regra": trecho.regra.value,
        "area_frame": list(trecho.area),
        "janela_minutos": janela,
        "rotativo": eh_rotativo,
        "zona_onibus": eh_onibus,
    }
    if eh_rotativo:
        rot = trecho.rotativo
        if rot is not None:
            props["rotativo_limite"] = rot.rotulo_limite
            props["rotativo_limite_minutos"] = rot.limite_minutos
            if rot.horario is not None:
                props["rotativo_horario"] = rot.horario
            if rot.dias is not None:
                props["rotativo_dias"] = rot.dias
            if rot.tarifa_descricao is not None:
                props["rotativo_tarifa"] = rot.tarifa_descricao
        elif janela is not None:
            rotulo = f"{janela // 60}h" if janela % 60 == 0 else f"{janela}min"
            props["rotativo_limite"] = rotulo
            props["rotativo_limite_minutos"] = janela

    if trecho.zona_polar is not None:
        zp = trecho.zona_polar
        props["zona_polar"] = {
            "raio_min_m": zp.raio_min_m,
            "raio_max_m": zp.raio_max_m,
            "angulo_inicio_graus": zp.angulo_inicio_graus,
            "angulo_fim_graus": zp.angulo_fim_graus,
        }
    if trecho.coordenadas is not None:
        props["coordenadas"] = {
            "lat": trecho.coordenadas.lat,
            "lon": trecho.coordenadas.lon,
        }
    if trecho.endereco is not None:
        props["endereco"] = trecho.endereco
    if trecho.place_id is not None:
        props["place_id"] = trecho.place_id
    if trecho.referencia_proxima is not None:
        props["referencia_proxima"] = trecho.referencia_proxima
    return props


def mapa_para_geojson(mapa: Mapa, *, incluir_referencia: bool = True) -> dict[str, Any]:
    """Build a GeoJSON ``FeatureCollection`` dictionary from ``mapa``."""
    features: list[dict[str, Any]] = []

    if incluir_referencia and mapa.referencia is not None:
        features.append(
            {
                "type": "Feature",
                "id": "referencia",
                "geometry": {
                    "type": "Point",
                    "coordinates": _coord(mapa.referencia),
                },
                "properties": {
                    "tipo": "ponto_referencia",
                    "nome": mapa.referencia_nome or "Ponto de referencia (poste/camera)",
                },
            }
        )

    for trecho in mapa.trechos:
        features.append(
            {
                "type": "Feature",
                "id": trecho.id,
                "geometry": _geometria_trecho(trecho, mapa.referencia),
                "properties": _propriedades_trecho(trecho),
            }
        )

    return {
        "type": "FeatureCollection",
        "metadata": {
            "aviso": AVISO,
            "total_trechos": len(mapa.trechos),
            "total_rotativos": len(mapa.trechos_rotativos()),
            "total_zonas_onibus": len(mapa.trechos_onibus()),
        },
        "features": features,
    }


def formatar_geojson(mapa: Mapa, *, incluir_referencia: bool = True) -> str:
    """Serialize ``mapa`` as a formatted GeoJSON string."""
    colecao = mapa_para_geojson(mapa, incluir_referencia=incluir_referencia)
    return json.dumps(colecao, ensure_ascii=False, indent=2)


def salvar_geojson(
    mapa: Mapa, caminho: str | Path, *, incluir_referencia: bool = True
) -> Path:
    """Write ``mapa`` as a GeoJSON file to ``caminho`` and return the ``Path``."""
    destino = Path(caminho)
    destino.write_text(
        formatar_geojson(mapa, incluir_referencia=incluir_referencia) + "\n",
        encoding="utf-8",
    )
    return destino
