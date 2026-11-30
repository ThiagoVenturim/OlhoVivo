"""Data model shared by every module. Plain frozen dataclasses, no behaviour beyond validation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

# Rectangle in frame pixels: (x1, y1, x2, y2) with x1 < x2 and y1 < y2.
Caixa = tuple[float, float, float, float]


class ErroEntrada(ValueError):
    """Invalid map, detection file or model value supplied by the user."""


class Regra(StrEnum):
    ROTATIVO = "rotativo"
    PROIBIDO = "proibido"
    CARGA_DESCARGA = "carga_descarga"
    SO_PISCA = "so_pisca"
    PONTO_ONIBUS = "ponto_onibus"
    FAIXA_ONIBUS = "faixa_onibus"


# Rules that only make sense with a time window.
REGRAS_COM_JANELA = frozenset({Regra.ROTATIVO, Regra.CARGA_DESCARGA})
REGRAS_ONIBUS = frozenset({Regra.PONTO_ONIBUS, Regra.FAIXA_ONIBUS})


def _validar_caixa(caixa: Caixa, rotulo: str) -> None:
    if len(caixa) != 4:
        raise ErroEntrada(f"{rotulo}: esperados 4 numeros (x1, y1, x2, y2)")
    x1, y1, x2, y2 = caixa
    if not (x1 < x2 and y1 < y2):
        raise ErroEntrada(f"{rotulo}: exige x1 < x2 e y1 < y2, recebido {list(caixa)}")


@dataclass(frozen=True, slots=True)
class PontoGeo:
    """Geographic coordinate in WGS84 decimal degrees."""

    lat: float
    lon: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.lat) and math.isfinite(self.lon)):
            raise ErroEntrada("ponto geografico: lat e lon devem ser finitos")
        if not (-90.0 <= self.lat <= 90.0):
            raise ErroEntrada(f"ponto geografico: lat fora de [-90, 90]: {self.lat}")
        if not (-180.0 <= self.lon <= 180.0):
            raise ErroEntrada(f"ponto geografico: lon fora de [-180, 180]: {self.lon}")


@dataclass(frozen=True, slots=True)
class PontoPolar:
    """Polar coordinate relative to a reference origin (radius in metres, angle in degrees)."""

    raio_m: float
    angulo_graus: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.raio_m) and math.isfinite(self.angulo_graus)):
            raise ErroEntrada("ponto polar: raio_m e angulo_graus devem ser finitos")
        if self.raio_m < 0:
            raise ErroEntrada(f"ponto polar: raio_m deve ser >= 0, recebido {self.raio_m}")
        if not (-360.0 <= self.angulo_graus <= 360.0):
            raise ErroEntrada(
                f"ponto polar: angulo_graus deve estar em [-360, 360], recebido {self.angulo_graus}"
            )


@dataclass(frozen=True, slots=True)
class ZonaPolar:
    """Annular sector relative to a reference origin (pole/camera) in polar coordinates.

    ``angulo_inicio_graus`` and ``angulo_fim_graus`` are normalised to [0, 360).
    When ``angulo_inicio_graus <= angulo_fim_graus``, the sector spans counter-clockwise
    from start to end; when ``angulo_inicio_graus > angulo_fim_graus``, it wraps across 0.
    """

    raio_min_m: float
    raio_max_m: float
    angulo_inicio_graus: float
    angulo_fim_graus: float

    def __post_init__(self) -> None:
        valores = (
            self.raio_min_m,
            self.raio_max_m,
            self.angulo_inicio_graus,
            self.angulo_fim_graus,
        )
        if not all(math.isfinite(v) for v in valores):
            raise ErroEntrada("zona polar: valores devem ser finitos")
        if self.raio_min_m < 0:
            raise ErroEntrada("zona polar: raio_min_m deve ser >= 0")
        if self.raio_max_m <= self.raio_min_m:
            raise ErroEntrada("zona polar: exige raio_min_m < raio_max_m")
        if not (0.0 <= self.angulo_inicio_graus <= 360.0 and 0.0 <= self.angulo_fim_graus <= 360.0):
            raise ErroEntrada("zona polar: angulos devem estar entre 0 e 360 graus")
        if math.isclose(self.angulo_inicio_graus, self.angulo_fim_graus, abs_tol=1e-9):
            raise ErroEntrada(
                "zona polar: angulo_inicio_graus e angulo_fim_graus nao podem ser iguais"
            )

    def contem_polar(self, ponto: PontoPolar) -> bool:
        if not (self.raio_min_m <= ponto.raio_m <= self.raio_max_m):
            return False
        ang = ponto.angulo_graus % 360.0
        ini = self.angulo_inicio_graus % 360.0
        fim = 360.0 if self.angulo_fim_graus == 360.0 else self.angulo_fim_graus % 360.0
        if ini <= fim:
            return ini <= ang <= fim
        return ang >= ini or ang <= fim

    @property
    def centro_polar(self) -> PontoPolar:
        raio_medio = (self.raio_min_m + self.raio_max_m) / 2.0
        ini = self.angulo_inicio_graus % 360.0
        fim = 360.0 if self.angulo_fim_graus == 360.0 else self.angulo_fim_graus % 360.0
        if ini <= fim:
            ang_medio = (ini + fim) / 2.0
        else:
            arco = (360.0 - ini) + fim
            ang_medio = (ini + arco / 2.0) % 360.0
        return PontoPolar(raio_m=raio_medio, angulo_graus=ang_medio)


@dataclass(frozen=True, slots=True)
class MetadadosRotativo:
    """Metadata for a rotating paid parking stretch (e.g. 2h or 5h limit, schedule)."""

    limite_minutos: int
    horario: str | None = None
    dias: str | None = None
    tarifa_descricao: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.limite_minutos, bool) or self.limite_minutos <= 0:
            raise ErroEntrada("rotativo: limite_minutos deve ser inteiro positivo")
        if self.horario is not None and not self.horario.strip():
            raise ErroEntrada("rotativo: horario nao pode ser vazio")

    @property
    def rotulo_limite(self) -> str:
        if self.limite_minutos % 60 == 0:
            return f"{self.limite_minutos // 60}h"
        return f"{self.limite_minutos}min"


@dataclass(frozen=True, slots=True)
class Deteccao:
    """One vehicle sighting in one frame, as produced by a detection source."""

    id_track: str
    bbox: Caixa
    timestamp: datetime
    placa: str | None = None
    # True/False when the source could tell whether hazard lights were on, None when unknown.
    tem_pisca: bool | None = None
    polar: PontoPolar | None = None
    geo: PontoGeo | None = None

    def __post_init__(self) -> None:
        _validar_caixa(self.bbox, f"deteccao {self.id_track!r}: bbox")

    @property
    def centro(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.bbox
        return ((x1 + x2) / 2, (y1 + y2) / 2)


@dataclass(frozen=True, slots=True)
class Trecho:
    """A stretch of kerb with one parking rule, located by frame rectangle and/or polar/geo data."""

    id: str
    nome: str
    regra: Regra
    area: Caixa
    janela_minutos: int | None = None
    rotativo: MetadadosRotativo | None = None
    zona_polar: ZonaPolar | None = None
    coordenadas: PontoGeo | None = None
    geometria_geo: tuple[PontoGeo, ...] = ()
    endereco: str | None = None
    place_id: str | None = None
    referencia_proxima: str | None = None

    def __post_init__(self) -> None:
        _validar_caixa(self.area, f"trecho {self.id!r}: area")
        if self.janela_minutos is not None and self.janela_minutos <= 0:
            raise ErroEntrada(f"trecho {self.id!r}: janela_minutos deve ser positivo")
        if self.rotativo is not None:
            if self.regra is not Regra.ROTATIVO:
                raise ErroEntrada(
                    f"trecho {self.id!r}: metadados 'rotativo' so sao validos para a regra rotativo"
                )
            if (
                self.janela_minutos is not None
                and self.janela_minutos != self.rotativo.limite_minutos
            ):
                raise ErroEntrada(
                    f"trecho {self.id!r}: janela_minutos ({self.janela_minutos}) diverge de "
                    f"rotativo.limite_minutos ({self.rotativo.limite_minutos})"
                )
        sem_janela = self.janela_minutos is None and self.rotativo is None
        if self.regra in REGRAS_COM_JANELA and sem_janela:
            raise ErroEntrada(
                f"trecho {self.id!r}: a regra {self.regra.value} exige janela_minutos"
            )

    @property
    def janela_efetiva_minutos(self) -> int | None:
        if self.janela_minutos is not None:
            return self.janela_minutos
        if self.rotativo is not None:
            return self.rotativo.limite_minutos
        return None

    def contem(self, ponto: tuple[float, float]) -> bool:
        x, y = ponto
        x1, y1, x2, y2 = self.area
        return x1 <= x <= x2 and y1 <= y <= y2

    def contem_polar(self, ponto: PontoPolar) -> bool:
        if self.zona_polar is None:
            return False
        return self.zona_polar.contem_polar(ponto)


@dataclass(frozen=True, slots=True)
class Veiculo:
    """Summary of one track over the whole analysed period."""

    track_id: str
    placa: str | None
    primeira_visao: datetime
    ultima_visao: datetime
    tem_pisca: bool | None


@dataclass(frozen=True, slots=True)
class Infracao:
    """A suspected rule violation. It is an alert for human review, not a fine."""

    track_id: str
    placa: str | None
    trecho: str
    trecho_nome: str
    regra: Regra
    inicio: datetime
    fim: datetime
    duracao_min: float
    evidencia: str
