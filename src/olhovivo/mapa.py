"""Street map: which rule applies to which area of the camera frame or polar/geographic zone."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from olhovivo.coordenadas import distancia_haversine_m, geografico_para_polar
from olhovivo.modelos import (
    REGRAS_ONIBUS,
    Deteccao,
    ErroEntrada,
    MetadadosRotativo,
    PontoGeo,
    PontoPolar,
    Regra,
    Trecho,
    ZonaPolar,
)

# Tolerance in metres around a stretch's geographic coordinate when no polar zone is set.
RAIO_PONTO_GEO_PADRAO_M = 10.0


class Mapa:
    """Ordered set of stretches. When areas overlap, the first one listed wins."""

    def __init__(
        self,
        trechos: Iterable[Trecho],
        *,
        referencia: PontoGeo | None = None,
        referencia_nome: str | None = None,
    ) -> None:
        self.trechos: tuple[Trecho, ...] = tuple(trechos)
        self.referencia = referencia
        self.referencia_nome = referencia_nome
        self._por_id: dict[str, Trecho] = {}
        for trecho in self.trechos:
            if trecho.id in self._por_id:
                raise ErroEntrada(f"id de trecho duplicado: {trecho.id!r}")
            self._por_id[trecho.id] = trecho

    def trecho(self, trecho_id: str) -> Trecho:
        return self._por_id[trecho_id]

    def trecho_por_polar(self, ponto: PontoPolar) -> Trecho | None:
        """First stretch whose polar zone contains ``ponto``, if any."""
        for trecho in self.trechos:
            if trecho.contem_polar(ponto):
                return trecho
        return None

    def trecho_por_geo(
        self, ponto: PontoGeo, *, raio_m: float = RAIO_PONTO_GEO_PADRAO_M
    ) -> Trecho | None:
        """First stretch matching ``ponto`` via polar projection or geographic proximity."""
        if self.referencia is not None:
            por_polar = self.trecho_por_polar(geografico_para_polar(ponto, self.referencia))
            if por_polar is not None:
                return por_polar
        for trecho in self.trechos:
            if (
                trecho.coordenadas is not None
                and distancia_haversine_m(ponto, trecho.coordenadas) <= raio_m
            ):
                return trecho
            if any(distancia_haversine_m(ponto, g) <= raio_m for g in trecho.geometria_geo):
                return trecho
        return None

    def trecho_de(self, deteccao: Deteccao) -> Trecho | None:
        """Stretch that matches the detection by polar zone, geographic point or frame rectangle."""
        if deteccao.polar is not None:
            por_polar = self.trecho_por_polar(deteccao.polar)
            if por_polar is not None:
                return por_polar
        if deteccao.geo is not None:
            por_geo = self.trecho_por_geo(deteccao.geo)
            if por_geo is not None:
                return por_geo

        centro = deteccao.centro
        for trecho in self.trechos:
            if trecho.contem(centro):
                return trecho
        return None

    def trechos_rotativos(self) -> list[Trecho]:
        """Return all stretches governed by the rotating paid parking rule."""
        return [t for t in self.trechos if t.regra is Regra.ROTATIVO]

    def trechos_onibus(self) -> list[Trecho]:
        """Return all stretches governed by a bus stop or exclusive bus lane rule."""
        return [t for t in self.trechos if t.regra in REGRAS_ONIBUS]


def _numero(valor: Any, rotulo: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        raise ErroEntrada(f"{rotulo}: esperado um numero")
    return float(valor)


def _ponto_geo_de_dados(dados: Any, rotulo: str) -> PontoGeo:
    if isinstance(dados, dict):
        if "lat" not in dados or "lon" not in dados:
            raise ErroEntrada(f"{rotulo}: esperadas as chaves 'lat' e 'lon'")
        return PontoGeo(
            lat=_numero(dados["lat"], f"{rotulo}.lat"),
            lon=_numero(dados["lon"], f"{rotulo}.lon"),
        )
    if isinstance(dados, list | tuple) and len(dados) == 2:
        return PontoGeo(
            lat=_numero(dados[0], f"{rotulo}[0]"),
            lon=_numero(dados[1], f"{rotulo}[1]"),
        )
    raise ErroEntrada(f"{rotulo}: esperado {{lat, lon}} ou [lat, lon]")


def _zona_polar_de_dict(dados: Any, rotulo: str) -> ZonaPolar:
    if not isinstance(dados, dict):
        raise ErroEntrada(f"{rotulo}: zona_polar deve ser um mapeamento")
    campos = ("raio_min_m", "raio_max_m", "angulo_inicio_graus", "angulo_fim_graus")
    for campo in campos:
        if campo not in dados:
            raise ErroEntrada(f"{rotulo}: zona_polar exige o campo {campo!r}")
    return ZonaPolar(
        raio_min_m=_numero(dados["raio_min_m"], f"{rotulo}.zona_polar.raio_min_m"),
        raio_max_m=_numero(dados["raio_max_m"], f"{rotulo}.zona_polar.raio_max_m"),
        angulo_inicio_graus=_numero(
            dados["angulo_inicio_graus"], f"{rotulo}.zona_polar.angulo_inicio_graus"
        ),
        angulo_fim_graus=_numero(
            dados["angulo_fim_graus"], f"{rotulo}.zona_polar.angulo_fim_graus"
        ),
    )


def _rotativo_de_dict(
    dados: Any, janela_minutos: int | None, rotulo: str
) -> MetadadosRotativo:
    if not isinstance(dados, dict):
        raise ErroEntrada(f"{rotulo}: rotativo deve ser um mapeamento")
    limite = dados.get("limite_minutos", janela_minutos)
    if limite is None or isinstance(limite, bool) or not isinstance(limite, int):
        raise ErroEntrada(f"{rotulo}: rotativo.limite_minutos deve ser um inteiro positivo")
    horario = dados.get("horario")
    if horario is not None and not isinstance(horario, str):
        raise ErroEntrada(f"{rotulo}: rotativo.horario deve ser texto")
    dias = dados.get("dias")
    if dias is not None and not isinstance(dias, str):
        raise ErroEntrada(f"{rotulo}: rotativo.dias deve ser texto")
    tarifa = dados.get("tarifa_descricao")
    if tarifa is not None and not isinstance(tarifa, str):
        raise ErroEntrada(f"{rotulo}: rotativo.tarifa_descricao deve ser texto")
    return MetadadosRotativo(
        limite_minutos=limite,
        horario=horario,
        dias=dias,
        tarifa_descricao=tarifa,
    )


def _trecho_de_dict(dados: Any, indice: int) -> Trecho:
    rotulo = f"trecho #{indice}"
    if not isinstance(dados, dict):
        raise ErroEntrada(f"{rotulo}: esperado um mapeamento")
    for campo in ("id", "regra"):
        if campo not in dados:
            raise ErroEntrada(f"{rotulo}: campo obrigatorio ausente: {campo}")

    trecho_id = str(dados["id"])
    rotulo = f"trecho {trecho_id!r}"

    try:
        regra = Regra(dados["regra"])
    except ValueError as erro:
        validas = ", ".join(r.value for r in Regra)
        raise ErroEntrada(
            f"{rotulo}: regra desconhecida {dados['regra']!r} (validas: {validas})"
        ) from erro

    zona_polar = None
    if "zona_polar" in dados and dados["zona_polar"] is not None:
        zona_polar = _zona_polar_de_dict(dados["zona_polar"], rotulo)

    coordenadas = None
    if "coordenadas" in dados and dados["coordenadas"] is not None:
        coordenadas = _ponto_geo_de_dados(dados["coordenadas"], f"{rotulo}.coordenadas")

    geometria_geo: tuple[PontoGeo, ...] = ()
    if "geometria_geo" in dados and dados["geometria_geo"] is not None:
        bruto_geo = dados["geometria_geo"]
        if not isinstance(bruto_geo, list):
            raise ErroEntrada(f"{rotulo}: geometria_geo deve ser uma lista de pontos")
        geometria_geo = tuple(
            _ponto_geo_de_dados(p, f"{rotulo}.geometria_geo[{i}]")
            for i, p in enumerate(bruto_geo)
        )

    if "area" not in dados:
        if zona_polar is None and coordenadas is None and not geometria_geo:
            raise ErroEntrada(f"{rotulo}: campo obrigatorio ausente: area")
        # Default placeholder frame box when a stretch is defined purely by polar/geo zone.
        area_tupla = (0.0, 0.0, 1.0, 1.0)
    else:
        area = dados["area"]
        if (
            not isinstance(area, list)
            or len(area) != 4
            or any(isinstance(v, bool) or not isinstance(v, int | float) for v in area)
        ):
            raise ErroEntrada(
                f"{rotulo}: area deve ser uma lista de 4 numeros [x1, y1, x2, y2]"
            )
        area_tupla = (float(area[0]), float(area[1]), float(area[2]), float(area[3]))

    janela = dados.get("janela_minutos")
    if janela is not None and (isinstance(janela, bool) or not isinstance(janela, int)):
        raise ErroEntrada(f"{rotulo}: janela_minutos deve ser um inteiro")

    rotativo = None
    if "rotativo" in dados and dados["rotativo"] is not None:
        rotativo = _rotativo_de_dict(dados["rotativo"], janela, rotulo)
        if janela is None:
            janela = rotativo.limite_minutos

    endereco = dados.get("endereco")
    if endereco is not None and not isinstance(endereco, str):
        raise ErroEntrada(f"{rotulo}: endereco deve ser texto")

    place_id = dados.get("place_id")
    if place_id is not None and not isinstance(place_id, str):
        raise ErroEntrada(f"{rotulo}: place_id deve ser texto")

    referencia_proxima = dados.get("referencia_proxima")
    if referencia_proxima is not None and not isinstance(referencia_proxima, str):
        raise ErroEntrada(f"{rotulo}: referencia_proxima deve ser texto")

    return Trecho(
        id=trecho_id,
        nome=str(dados.get("nome", trecho_id)),
        regra=regra,
        area=area_tupla,
        janela_minutos=janela,
        rotativo=rotativo,
        zona_polar=zona_polar,
        coordenadas=coordenadas,
        geometria_geo=geometria_geo,
        endereco=endereco,
        place_id=place_id,
        referencia_proxima=referencia_proxima,
    )


def mapa_de_dict(dados: Any) -> Mapa:
    if not isinstance(dados, dict) or not isinstance(dados.get("trechos"), list):
        raise ErroEntrada("mapa: esperada a chave 'trechos' com uma lista")
    if not dados["trechos"]:
        raise ErroEntrada("mapa: a lista 'trechos' esta vazia")

    referencia = None
    referencia_nome = None
    if "referencia" in dados and dados["referencia"] is not None:
        ref_bruta = dados["referencia"]
        if isinstance(ref_bruta, dict) and "nome" in ref_bruta:
            if not isinstance(ref_bruta["nome"], str):
                raise ErroEntrada("mapa.referencia.nome: deve ser texto")
            referencia_nome = ref_bruta["nome"]
        referencia = _ponto_geo_de_dados(ref_bruta, "mapa.referencia")

    return Mapa(
        (_trecho_de_dict(item, i) for i, item in enumerate(dados["trechos"])),
        referencia=referencia,
        referencia_nome=referencia_nome,
    )


def carregar_mapa(caminho: str | Path) -> Mapa:
    try:
        dados = yaml.safe_load(Path(caminho).read_text(encoding="utf-8"))
    except yaml.YAMLError as erro:
        raise ErroEntrada(f"{caminho}: YAML invalido: {erro}") from erro
    try:
        return mapa_de_dict(dados)
    except ErroEntrada as erro:
        raise ErroEntrada(f"{caminho}: {erro}") from erro
