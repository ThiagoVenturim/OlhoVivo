"""Optional Google Maps Platform adapter to enrich street-rule maps.

Uses the official Google Maps Web Services endpoints (Geocoding, Roads, Places)
over HTTPS. The API key is loaded exclusively from environment variables or a
local ``.env`` file, never logged or included in error messages.

Google Maps Platform Terms of Service notice:
- Only official HTTP APIs are called (no scraping, no undocumented tile URLs).
- Responses are used in-memory for the requested enrichment and are not bulk-cached
  or redistributed as a standalone dataset.
- Tests and offline demos use an injected ``TransporteHTTP`` mock and never hit
  the network.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from olhovivo.coordenadas import polar_para_geografico
from olhovivo.mapa import Mapa
from olhovivo.modelos import ErroEntrada, PontoGeo, Trecho

VAR_CHAVE_PADRAO = "GOOGLE_MAPS_API_KEY"

URL_GEOCODE = "https://maps.googleapis.com/maps/api/geocode/json"
URL_ROADS_SNAP = "https://roads.googleapis.com/v1/snapToRoads"
URL_PLACES_NEARBY = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"

_PADRAO_CHAVE_URL = re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE)


def ocultar_chave(texto: str, chave: str | None = None) -> str:
    """Redact any ``key=...`` query parameter or literal API key from a string."""
    limpo = _PADRAO_CHAVE_URL.sub(r"\1***", texto)
    if chave:
        limpo = limpo.replace(chave, "***")
    return limpo


def carregar_chave_google_maps(
    *,
    env: Mapping[str, str] | None = None,
    caminho_dotenv: str | Path | None = None,
    nome_variavel: str = VAR_CHAVE_PADRAO,
) -> str:
    """Load the Google Maps API key from ``env`` (default ``os.environ``) or a ``.env`` file."""
    ambiente = os.environ if env is None else env
    valor = ambiente.get(nome_variavel, "").strip()
    if valor:
        return valor

    arquivo = Path(".env") if caminho_dotenv is None else Path(caminho_dotenv)
    if arquivo.is_file():
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            texto = linha.strip()
            if not texto or texto.startswith("#") or "=" not in texto:
                continue
            chave_item, _, valor_item = texto.partition("=")
            if chave_item.strip() == nome_variavel:
                desempacotado = valor_item.strip().strip("\"'").strip()
                if desempacotado:
                    return desempacotado

    raise ErroEntrada(
        f"chave do Google Maps ausente: defina a variavel de ambiente {nome_variavel} "
        "ou configure um arquivo .env local (nunca versione a chave no repositorio)"
    )


class TransporteHTTP(Protocol):
    """Callable that performs an HTTPS GET and returns the parsed JSON dictionary."""

    def __call__(self, url: str, params: Mapping[str, str]) -> dict[str, Any]: ...


def _transporte_urllib(url: str, params: Mapping[str, str]) -> dict[str, Any]:
    if not url.startswith("https://"):
        raise ErroEntrada("apenas endpoints HTTPS oficiais do Google Maps sao permitidos")
    query = urlencode(dict(params))
    url_completa = f"{url}?{query}"
    req = Request(url_completa, headers={"Accept": "application/json"})  # noqa: S310
    try:
        with urlopen(req, timeout=10) as resp:  # noqa: S310
            corpo = resp.read().decode("utf-8")
    except HTTPError as erro:
        raise ErroEntrada(
            f"falha HTTP {erro.code} ao consultar {ocultar_chave(url_completa)}"
        ) from None
    except URLError as erro:
        motivo = ocultar_chave(str(erro.reason))
        raise ErroEntrada(f"falha de rede ao consultar Google Maps: {motivo}") from None
    try:
        dados = json.loads(corpo)
    except json.JSONDecodeError as erro:
        raise ErroEntrada("resposta do Google Maps nao e um JSON valido") from erro
    if not isinstance(dados, dict):
        raise ErroEntrada("resposta do Google Maps deve ser um objeto JSON")
    return dados


@dataclass(frozen=True, slots=True)
class ResultadoGeocodificacao:
    """Result from the Google Maps Geocoding API."""

    coordenadas: PontoGeo
    endereco_formatado: str
    place_id: str | None = None


@dataclass(frozen=True, slots=True)
class PontoViaAjustado:
    """Result item from the Google Maps Roads API (snapToRoads)."""

    coordenadas: PontoGeo
    place_id: str | None = None
    indice_original: int | None = None


@dataclass(frozen=True, slots=True)
class LugarProximo:
    """Result item from the Google Maps Places API (Nearby Search)."""

    nome: str
    place_id: str
    coordenadas: PontoGeo
    vicinity: str | None = None


class AdaptadorGoogleMaps:
    """Adapter around Google Maps Geocoding, Roads and Places APIs.

    ``chave_api`` is never exposed in ``repr`` or error strings.
    """

    def __init__(
        self,
        chave_api: str | None = None,
        *,
        transporte: TransporteHTTP | None = None,
        env: Mapping[str, str] | None = None,
        caminho_dotenv: str | Path | None = None,
    ) -> None:
        chave = (
            chave_api.strip()
            if chave_api is not None
            else carregar_chave_google_maps(env=env, caminho_dotenv=caminho_dotenv)
        )
        if not chave:
            raise ErroEntrada("chave do Google Maps nao pode ser vazia")
        self._chave_api = chave
        self._transporte: TransporteHTTP = (
            _transporte_urllib if transporte is None else transporte
        )

    def __repr__(self) -> str:
        return "AdaptadorGoogleMaps(chave_api='***')"

    def _chamar(self, url: str, params: Mapping[str, str]) -> dict[str, Any]:
        com_chave = {**params, "key": self._chave_api}
        try:
            return self._transporte(url, com_chave)
        except ErroEntrada as erro:
            raise ErroEntrada(ocultar_chave(str(erro), self._chave_api)) from None
        except Exception as erro:
            raise ErroEntrada(
                f"erro ao consultar Google Maps: {ocultar_chave(str(erro), self._chave_api)}"
            ) from None

    def geocodificar(self, endereco: str) -> ResultadoGeocodificacao:
        """Resolve a street address to coordinates and place_id via Geocoding API."""
        if not endereco or not endereco.strip():
            raise ErroEntrada("geocodificar: endereco nao pode ser vazio")
        dados = self._chamar(URL_GEOCODE, {"address": endereco.strip()})
        return _interpretar_geocodificacao(dados, self._chave_api)

    def geocodificar_reverso(self, ponto: PontoGeo) -> ResultadoGeocodificacao:
        """Resolve coordinates to a formatted street address via Geocoding API."""
        dados = self._chamar(URL_GEOCODE, {"latlng": f"{ponto.lat},{ponto.lon}"})
        return _interpretar_geocodificacao(dados, self._chave_api)

    def ajustar_a_via(
        self, pontos: Sequence[PontoGeo], *, interpolar: bool = True
    ) -> list[PontoViaAjustado]:
        """Snap a sequence of points to the road geometry via Roads API (snapToRoads)."""
        if not pontos:
            raise ErroEntrada("ajustar_a_via: forneca ao menos um ponto")
        caminho = "|".join(f"{p.lat},{p.lon}" for p in pontos)
        dados = self._chamar(
            URL_ROADS_SNAP,
            {"path": caminho, "interpolate": "true" if interpolar else "false"},
        )
        if "error" in dados:
            msg = dados["error"].get("message", "erro na Roads API")
            raise ErroEntrada(
                f"Google Maps Roads API: {ocultar_chave(str(msg), self._chave_api)}"
            )
        ajustados: list[PontoViaAjustado] = []
        for item in dados.get("snappedPoints", []):
            loc = item.get("location", {})
            lat = loc.get("latitude")
            lon = loc.get("longitude")
            if isinstance(lat, int | float) and isinstance(lon, int | float):
                ajustados.append(
                    PontoViaAjustado(
                        coordenadas=PontoGeo(lat=float(lat), lon=float(lon)),
                        place_id=item.get("placeId"),
                        indice_original=item.get("originalIndex"),
                    )
                )
        return ajustados

    def buscar_lugares_proximos(
        self, ponto: PontoGeo, *, raio_m: int = 50, palavra_chave: str | None = None
    ) -> list[LugarProximo]:
        """Find nearby places/landmarks around ``ponto`` via Places API Nearby Search."""
        if raio_m <= 0:
            raise ErroEntrada("buscar_lugares_proximos: raio_m deve ser positivo")
        params: dict[str, str] = {
            "location": f"{ponto.lat},{ponto.lon}",
            "radius": str(raio_m),
        }
        if palavra_chave:
            params["keyword"] = palavra_chave
        dados = self._chamar(URL_PLACES_NEARBY, params)
        status = dados.get("status", "OK")
        if status not in ("OK", "ZERO_RESULTS"):
            detalhe = dados.get("error_message", status)
            raise ErroEntrada(
                f"Google Maps Places API: {ocultar_chave(str(detalhe), self._chave_api)}"
            )
        lugares: list[LugarProximo] = []
        for item in dados.get("results", []):
            nome = item.get("name")
            place_id = item.get("place_id")
            loc = item.get("geometry", {}).get("location", {})
            lat, lon = loc.get("lat"), loc.get("lng")
            if (
                isinstance(nome, str)
                and isinstance(place_id, str)
                and isinstance(lat, int | float)
                and isinstance(lon, int | float)
            ):
                lugares.append(
                    LugarProximo(
                        nome=nome,
                        place_id=place_id,
                        coordenadas=PontoGeo(lat=float(lat), lon=float(lon)),
                        vicinity=item.get("vicinity"),
                    )
                )
        return lugares


def _interpretar_geocodificacao(
    dados: dict[str, Any], chave: str
) -> ResultadoGeocodificacao:
    status = dados.get("status", "OK")
    if status != "OK" or not dados.get("results"):
        detalhe = dados.get("error_message", status)
        raise ErroEntrada(f"Google Maps Geocoding API: {ocultar_chave(str(detalhe), chave)}")
    primeiro = dados["results"][0]
    loc = primeiro.get("geometry", {}).get("location", {})
    lat, lon = loc.get("lat"), loc.get("lng")
    if not (isinstance(lat, int | float) and isinstance(lon, int | float)):
        raise ErroEntrada("Google Maps Geocoding API: resposta sem lat/lng validos")
    return ResultadoGeocodificacao(
        coordenadas=PontoGeo(lat=float(lat), lon=float(lon)),
        endereco_formatado=str(primeiro.get("formatted_address", "")),
        place_id=primeiro.get("place_id"),
    )


def enriquecer_trecho(
    trecho: Trecho,
    adaptador: AdaptadorGoogleMaps,
    *,
    referencia: PontoGeo | None = None,
    ajustar_via: bool = True,
    buscar_referencia_proxima: bool = True,
) -> Trecho:
    """Return a copy of ``trecho`` enriched with coordinates, address, road path and landmark."""
    coordenadas = trecho.coordenadas
    endereco = trecho.endereco
    place_id = trecho.place_id
    geometria_geo = trecho.geometria_geo
    referencia_proxima = trecho.referencia_proxima

    if coordenadas is None and trecho.zona_polar is not None and referencia is not None:
        coordenadas = polar_para_geografico(trecho.zona_polar.centro_polar, referencia)

    if coordenadas is None and endereco:
        geo = adaptador.geocodificar(endereco)
        coordenadas = geo.coordenadas
        endereco = geo.endereco_formatado or endereco
        place_id = place_id or geo.place_id
    elif coordenadas is not None and not endereco:
        geo = adaptador.geocodificar_reverso(coordenadas)
        endereco = geo.endereco_formatado or endereco
        place_id = place_id or geo.place_id

    if ajustar_via:
        pontos_base = list(geometria_geo)
        if not pontos_base and coordenadas is not None:
            pontos_base = [coordenadas]
        if pontos_base:
            ajustados = adaptador.ajustar_a_via(pontos_base)
            if ajustados:
                geometria_geo = tuple(p.coordenadas for p in ajustados)
                if coordenadas is None:
                    coordenadas = ajustados[0].coordenadas
                if place_id is None and ajustados[0].place_id:
                    place_id = ajustados[0].place_id

    if buscar_referencia_proxima and referencia_proxima is None and coordenadas is not None:
        lugares = adaptador.buscar_lugares_proximos(coordenadas)
        if lugares:
            referencia_proxima = lugares[0].nome
            if place_id is None:
                place_id = lugares[0].place_id

    return replace(
        trecho,
        coordenadas=coordenadas,
        geometria_geo=geometria_geo,
        endereco=endereco,
        place_id=place_id,
        referencia_proxima=referencia_proxima,
    )


def enriquecer_mapa(
    mapa: Mapa,
    adaptador: AdaptadorGoogleMaps,
    *,
    ajustar_via: bool = True,
    buscar_referencia_proxima: bool = True,
) -> Mapa:
    """Return a new ``Mapa`` with all stretches enriched via ``adaptador``."""
    novos_trechos = [
        enriquecer_trecho(
            t,
            adaptador,
            referencia=mapa.referencia,
            ajustar_via=ajustar_via,
            buscar_referencia_proxima=buscar_referencia_proxima,
        )
        for t in mapa.trechos
    ]
    return Mapa(
        novos_trechos,
        referencia=mapa.referencia,
        referencia_nome=mapa.referencia_nome,
    )
