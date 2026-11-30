from datetime import timedelta

import pytest
from conftest import T0, estadia

from olhovivo.fonte import FonteFake
from olhovivo.modelos import Deteccao, Regra
from olhovivo.pipeline import analisar
from olhovivo.regras import avaliar
from olhovivo.tracking import medir_permanencias


def rodar(deteccoes, mapa, **kwargs):
    return analisar(FonteFake(deteccoes), mapa, **kwargs)


# rotativo


def test_rotativo_acima_da_janela_gera_infracao(mapa):
    (infracao,) = rodar(estadia("rot-2h", 150), mapa)
    assert infracao.regra is Regra.ROTATIVO
    assert infracao.trecho == "rot-2h"
    assert infracao.placa == "FAKE001"
    assert infracao.duracao_min == 150.0
    assert infracao.inicio == T0
    assert infracao.fim == T0 + timedelta(minutes=150)
    assert "120 min" in infracao.evidencia


def test_rotativo_dentro_da_janela_nao_gera_infracao(mapa):
    assert rodar(estadia("rot-2h", 90), mapa) == []


def test_rotativo_exatamente_na_janela_nao_gera_infracao(mapa):
    assert rodar(estadia("rot-2h", 120), mapa) == []


def test_rotativo_um_segundo_acima_da_janela_gera_infracao(mapa):
    assert len(rodar(estadia("rot-2h", 120 + 1 / 60), mapa)) == 1


# carga e descarga


def test_carga_descarga_acima_da_janela_gera_infracao(mapa):
    (infracao,) = rodar(estadia("carga", 45), mapa)
    assert infracao.regra is Regra.CARGA_DESCARGA
    assert infracao.duracao_min == 45.0


def test_carga_descarga_dentro_da_janela_nao_gera_infracao(mapa):
    assert rodar(estadia("carga", 20), mapa) == []


# proibido


def test_proibido_parado_gera_infracao(mapa):
    (infracao,) = rodar(estadia("proibido", 10), mapa)
    assert infracao.regra is Regra.PROIBIDO


def test_proibido_de_passagem_nao_gera_infracao(mapa):
    assert rodar(estadia("proibido", 20 / 60), mapa) == []


def test_proibido_respeita_limiar_de_parado_configurado(mapa):
    deteccoes = estadia("proibido", 2)
    assert len(rodar(deteccoes, mapa, parado_min=timedelta(minutes=1))) == 1
    assert rodar(deteccoes, mapa, parado_min=timedelta(minutes=5)) == []


def test_proibido_com_uma_unica_deteccao_nao_gera_infracao(mapa):
    assert rodar(estadia("proibido", 10)[:1], mapa) == []


# ponto_onibus e faixa_onibus


def test_ponto_onibus_parado_gera_infracao(mapa):
    (infracao,) = rodar(estadia("ponto-onibus", 3, placa="FAKE010"), mapa)
    assert infracao.regra is Regra.PONTO_ONIBUS
    assert infracao.trecho == "ponto-onibus"
    assert infracao.placa == "FAKE010"
    assert infracao.duracao_min == 3.0
    assert "ponto de onibus" in infracao.evidencia


def test_ponto_onibus_de_passagem_nao_gera_infracao(mapa):
    assert rodar(estadia("ponto-onibus", 20 / 60), mapa) == []


def test_faixa_onibus_parado_gera_infracao(mapa):
    (infracao,) = rodar(estadia("faixa-onibus", 2, placa="FAKE011"), mapa)
    assert infracao.regra is Regra.FAIXA_ONIBUS
    assert infracao.trecho == "faixa-onibus"
    assert infracao.placa == "FAKE011"
    assert infracao.duracao_min == 2.0
    assert "faixa exclusiva de onibus" in infracao.evidencia


def test_faixa_onibus_de_passagem_nao_gera_infracao(mapa):
    assert rodar(estadia("faixa-onibus", 30 / 60), mapa) == []


# so_pisca


def test_so_pisca_parado_sem_pisca_gera_infracao(mapa):
    (infracao,) = rodar(estadia("pisca", 5, pisca=False), mapa)
    assert infracao.regra is Regra.SO_PISCA
    assert "sem pisca-alerta" in infracao.evidencia


def test_so_pisca_com_pisca_ligado_nao_gera_infracao(mapa):
    assert rodar(estadia("pisca", 5, pisca=True), mapa) == []


def test_so_pisca_visto_ligado_uma_vez_conta_como_ligado(mapa):
    deteccoes = estadia("pisca", 5, pisca=False)
    deteccoes.append(Deteccao("t1", deteccoes[0].bbox, T0 + timedelta(minutes=2), None, True))
    assert rodar(deteccoes, mapa) == []


def test_so_pisca_sem_informacao_de_pisca_nao_gera_infracao(mapa):
    assert rodar(estadia("pisca", 5, pisca=None), mapa) == []


def test_so_pisca_de_passagem_sem_pisca_nao_gera_infracao(mapa):
    assert rodar(estadia("pisca", 0.5, pisca=False), mapa) == []


def test_so_pisca_com_janela_excedida_gera_infracao_mesmo_com_pisca(mapa):
    (infracao,) = rodar(estadia("pisca-30", 40, pisca=True), mapa)
    assert "30 min" in infracao.evidencia
    assert rodar(estadia("pisca-30", 20, pisca=True), mapa) == []


# general behaviour


def test_veiculo_fora_de_qualquer_trecho_nao_gera_infracao(mapa):
    assert rodar(estadia("fora", 600), mapa) == []


def test_varios_veiculos_saem_ordenados_e_so_os_irregulares(mapa):
    deteccoes = (
        estadia("carga", 45, track="t8", placa="FAKE008", inicio=T0 + timedelta(hours=1))
        + estadia("rot-2h", 150, track="t1", placa="FAKE001")
        + estadia("rot-2h", 60, track="t2", placa="FAKE002")
    )
    infracoes = rodar(deteccoes, mapa)
    assert [i.track_id for i in infracoes] == ["t1", "t8"]


def test_resultado_e_deterministico_e_independe_da_ordem_de_entrada(mapa):
    deteccoes = estadia("rot-2h", 150) + estadia("proibido", 10, track="t4", placa="FAKE004")
    assert rodar(deteccoes, mapa) == rodar(list(reversed(deteccoes)), mapa)
    assert rodar(deteccoes, mapa) == rodar(deteccoes, mapa)


def test_avaliar_recusa_trecho_que_nao_e_o_da_permanencia(mapa):
    (permanencia,) = medir_permanencias(estadia("rot-2h", 150), mapa)
    with pytest.raises(ValueError):
        avaliar(permanencia, mapa.trecho("carga"))


def test_ponto_e_faixa_onibus_com_zona_polar_e_geo_geram_alerta_revisao_humana():
    from olhovivo.coordenadas import polar_para_geografico
    from olhovivo.mapa import Mapa
    from olhovivo.modelos import PontoGeo, PontoPolar, Trecho, ZonaPolar
    from olhovivo.relatorio import STATUS_PENDENTE, montar_relatorio

    origem = PontoGeo(lat=-23.55052, lon=-46.633308)
    mapa_onibus = Mapa(
        [
            Trecho(
                id="ponto-1",
                nome="Baia de Ponto de Onibus Central",
                regra=Regra.PONTO_ONIBUS,
                area=(0, 0, 10, 10),
                zona_polar=ZonaPolar(10.0, 30.0, 270.0, 330.0),
            ),
            Trecho(
                id="faixa-1",
                nome="Faixa Exclusiva Corredor Leste",
                regra=Regra.FAIXA_ONIBUS,
                area=(0, 0, 10, 10),
                zona_polar=ZonaPolar(10.0, 40.0, 330.0, 360.0),
            ),
        ],
        referencia=origem,
    )

    ponto_no_ponto = PontoPolar(20.0, 300.0)
    geo_na_faixa = polar_para_geografico(PontoPolar(25.0, 345.0), origem)
    fora = PontoPolar(50.0, 120.0)

    deteccoes = [
        # Veiculo parado no ponto de onibus (coordenada polar dentro da zona)
        Deteccao("t-ponto", (500, 500, 600, 600), T0, "FAKE010", polar=ponto_no_ponto),
        Deteccao(
            "t-ponto",
            (500, 500, 600, 600),
            T0 + timedelta(minutes=3),
            "FAKE010",
            polar=ponto_no_ponto,
        ),
        # Veiculo parado na faixa de onibus (coordenada geografica projetada na zona polar)
        Deteccao("t-faixa", (500, 500, 600, 600), T0, "FAKE011", geo=geo_na_faixa),
        Deteccao(
            "t-faixa",
            (500, 500, 600, 600),
            T0 + timedelta(minutes=2),
            "FAKE011",
            geo=geo_na_faixa,
        ),
        # Veiculo fora das zonas de onibus
        Deteccao("t-fora", (500, 500, 600, 600), T0, "FAKE012", polar=fora),
        Deteccao(
            "t-fora",
            (500, 500, 600, 600),
            T0 + timedelta(minutes=10),
            "FAKE012",
            polar=fora,
        ),
    ]

    infracoes = rodar(deteccoes, mapa_onibus)
    assert [(i.track_id, i.regra) for i in infracoes] == [
        ("t-faixa", Regra.FAIXA_ONIBUS),
        ("t-ponto", Regra.PONTO_ONIBUS),
    ]
    relatorio = montar_relatorio(infracoes, mascarar_placas=True)
    assert relatorio["total_alertas"] == 2
    assert all(a["status"] == STATUS_PENDENTE for a in relatorio["alertas"])
    assert all(a["placa"].startswith("FAK*") for a in relatorio["alertas"])
