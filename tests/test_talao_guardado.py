"""O resumo do talão que se guarda na conta: só nomes de serviços, categorias, valores por mês e frequências."""

import json

import pandas as pd
import pytest

from cenarios import extrato_tres_casos, juntar, mensal, ruido
from contas.exemplo import gerar_extrato
from contas.partilhas import aplicar_partilhas, detetar_partilhas
from contas.recorrentes import (confirmados, detetar_recorrentes, juntar_linhas, linha_fixa, possiveis_subscricoes,
                                resumo)
from contas.talao_guardado import (CAMPOS, CAMPOS_SERVICO, TRANSFERENCIA_PARA_PESSOA, e_transferencia,
                                   resumo_para_guardar, validar)


def _talao(extrato: pd.DataFrame, nome: str | None = None, extra: list | None = None) -> pd.DataFrame:
    """O talão como a página Contas fixas o monta (deteção, linhas à mão e contas divididas)."""
    recorrentes = juntar_linhas(detetar_recorrentes(extrato, nome=nome), extra or [])
    return aplicar_partilhas(recorrentes, detetar_partilhas(extrato, recorrentes, nome=nome))


def _extrato_com_pessoas() -> pd.DataFrame:
    """Os três casos, mais uma renda paga à senhoria e um MB WAY fixo a uma amiga."""
    return juntar(extrato_tres_casos(),
                  mensal("TRF P/ MARIA SENHORIA", -300.0, inicio="2026-05-01"),
                  mensal("MB WAY PARA RITA COSTA", -25.0, inicio="2026-05-03"))


def test_so_os_campos_permitidos():
    guardado = resumo_para_guardar(_talao(gerar_extrato()), gerar_extrato())
    assert set(guardado) == set(CAMPOS)
    assert guardado["servicos"] and all(set(s) == set(CAMPOS_SERVICO) for s in guardado["servicos"])
    assert validar(guardado) is guardado


def test_nunca_leva_descricoes_movimentos_nem_datas():
    extrato = _extrato_com_pessoas()
    texto = json.dumps(resumo_para_guardar(_talao(extrato), extrato), ensure_ascii=False).upper()
    for descricao in extrato["descricao"].unique():
        assert descricao.upper() not in texto
    for pedaco in ("2026", "REF", "COIMBRA", "AMSTERDAM", "ENT 12345", "CAFE CENTRAL", "PINGO DOCE"):
        assert pedaco not in texto
    # Nenhum valor de um movimento solto (só valores por mês de serviços fixos)
    assert "-" not in texto


def test_nomes_de_pessoas_nunca_sao_guardados():
    """Nem o titular (mesmo sem ter escrito o nome), nem a senhoria, nem a amiga, nem os colegas de casa."""
    extrato = _extrato_com_pessoas()
    for nome in (None, "Tiago Rodrigues"):
        texto = json.dumps(resumo_para_guardar(_talao(extrato, nome), extrato, nome), ensure_ascii=False).upper()
        for pessoa in ("TIAGO", "RODRIGUES", "MARIA", "SENHORIA", "RITA", "COSTA", "JOAO", "SILVA", "ANA"):
            assert pessoa not in texto, pessoa
    nomes = [s["nome"] for s in resumo_para_guardar(_talao(extrato), extrato)["servicos"]]
    assert nomes.count(TRANSFERENCIA_PARA_PESSOA) == 3        # titular, senhoria e amiga
    assert {"Netflix", "MEO"} <= set(nomes)                  # os serviços ficam com o nome


def test_total_e_a_tua_parte_e_bate_com_o_talao():
    extrato = extrato_tres_casos()
    talao = _talao(extrato, "Tiago Rodrigues")
    guardado = resumo_para_guardar(talao, extrato, "Tiago Rodrigues")
    assert guardado["total_mensal"] == pytest.approx(resumo(talao)["mensal"]) == pytest.approx(33.99)
    meo = next(s for s in guardado["servicos"] if s["nome"] == "MEO")
    assert meo["valor_mensal"] == pytest.approx(20.0)        # 40 € menos os 20 € dos colegas
    assert sum(s["valor_mensal"] for s in guardado["servicos"]) == pytest.approx(guardado["total_mensal"])


def test_so_entram_as_linhas_que_contam_para_o_total():
    extrato = gerar_extrato()
    recorrentes = detetar_recorrentes(extrato)
    possiveis = possiveis_subscricoes(extrato, recorrentes)
    escolhido = possiveis["comerciante"].iloc[0] if not possiveis.empty else None
    extra = [linha_fixa("Seguro do carro", "Adicionado por ti", 90.0, "Trimestral")]
    if escolhido:
        extra += confirmados(possiveis, {escolhido: "Anual"})
    talao = aplicar_partilhas(juntar_linhas(recorrentes, extra))
    nomes = {s["nome"] for s in resumo_para_guardar(talao, extrato)["servicos"]}
    assert "Seguro do carro" in nomes and (escolhido is None or escolhido in nomes)
    assert "Disney+" not in nomes                            # deixou de ser cobrado (riscado no talão)
    seguro = next(s for s in resumo_para_guardar(talao, extrato)["servicos"] if s["nome"] == "Seguro do carro")
    assert seguro == {"nome": "Seguro do carro", "categoria": "Adicionado por ti", "valor_mensal": 30.0,
                      "frequencia": "Trimestral"}


def test_poupanca_e_entre_contas_ficam_de_fora():
    extrato = juntar(mensal("TRF IMEDIATA P/ REVOLUT", -100.0), mensal("COMPRA NETFLIX.COM", -13.99), ruido())
    nomes = {s["nome"] for s in resumo_para_guardar(_talao(extrato), extrato)["servicos"]}
    assert nomes == {"Netflix"}


def test_talao_vazio():
    assert resumo_para_guardar(pd.DataFrame(), pd.DataFrame()) == {"total_mensal": 0.0, "servicos": []}


@pytest.mark.parametrize("resumo_mau", [
    {"total_mensal": 1.0, "servicos": [], "descricao": "COMPRA NETFLIX"},
    {"total_mensal": 1.0, "servicos": [{"nome": "x", "categoria": "y", "valor_mensal": 1, "frequencia": "Mensal",
                                        "datas": ["2026-01-01"]}]},
    {"total_mensal": 1.0},
])
def test_validar_recusa_campos_a_mais(resumo_mau):
    with pytest.raises(ValueError):
        validar(resumo_mau)


@pytest.mark.parametrize("descricao, esperado", [
    ("TRF P/ JOAO SILVA", True), ("MB WAY PARA RITA", True), ("TRANSFERENCIA SEPA MARIA", True),
    ("COMPRA NETFLIX.COM", False), ("DD MEO SA", False), ("COMPRA CAFE CENTRAL", False),
])
def test_e_transferencia(descricao, esperado):
    assert e_transferencia(descricao) is esperado
