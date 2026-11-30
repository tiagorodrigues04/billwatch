"""O resumo de um talão que a pessoa pode guardar na conta dela (ui/conta.py).

Guarda-se SÓ isto: para cada serviço o nome, a categoria, o valor por mês e a frequência, mais o total
por mês (a data em que foi guardado é posta pela base de dados). Nunca os movimentos, as descrições,
as datas dos pagamentos, os ficheiros, o nome do titular nem os nomes de quem divide as contas.

Regras:
- Entram só as linhas que contam para o total do talão: os pagamentos fixos ativos, os que a pessoa
  confirmou e os que acrescentou à mão. A poupança, o dinheiro entre contas tuas, o que deixou de ser
  cobrado e o "A confirmar" ficam de fora.
- O valor por mês é a tua parte (já sem o que os outros pagam numa conta dividida), por isso as
  linhas somam o total.
- Um serviço desconhecido tem o nome tirado da descrição. Numa transferência fixa para alguém
  ("MB WAY PARA RITA COSTA", a renda paga ao senhorio) esse nome seria o de outra pessoa, por isso
  guarda-se como "Transferência para uma pessoa".
"""

from __future__ import annotations

import re

import pandas as pd

from .extrato import e_transferencia_para_pessoa
from .recorrentes import preparar, sem_sufixo
from .texto import corrigir_texto_pdf, sem_acentos

TRANSFERENCIA_PARA_PESSOA = "Transferência para uma pessoa"
CAMPOS = ("total_mensal", "servicos")                                  # o resumo tem estas chaves e só estas
CAMPOS_SERVICO = ("nome", "categoria", "valor_mensal", "frequencia")   # e cada serviço estas
MAXIMO_SERVICOS = 100                                                  # o mesmo limite que a tabela no Supabase

_TRANSFERENCIA = re.compile(r"\b(TRF|TRANSF\w*|MB ?WAY|MBWAY|SEPA|IMEDIATA)\b")


def e_transferencia(descricao: str) -> bool:
    """'TRF P/ JOAO SILVA', 'MB WAY PARA RITA', 'TRANSFERENCIA SEPA ...': dinheiro enviado por transferência."""
    texto = sem_acentos(corrigir_texto_pdf(str(descricao))).upper()
    return bool(_TRANSFERENCIA.search(texto)) or e_transferencia_para_pessoa(descricao)


def _nomes_de_pessoas(extrato: pd.DataFrame, nome: str | None) -> set[str]:
    """Os "serviços" que são só transferências para alguém: o nome deles é o de uma pessoa."""
    saidas = preparar(extrato, nome)
    return {comerciante for comerciante, g in saidas.groupby("comerciante")
            if not g["conhecido"].any() and not g["debito_direto"].any() and g["descricao"].map(e_transferencia).all()}


def _coluna(df: pd.DataFrame, nome: str, padrao) -> pd.Series:
    return df[nome] if nome in df else pd.Series(padrao, index=df.index)


def resumo_para_guardar(recorrentes: pd.DataFrame, extrato: pd.DataFrame, nome: str | None = None) -> dict:
    """O talão (já com as correções e as contas divididas) reduzido ao que se guarda.

    `recorrentes` é o que o talão mostra (detetar_recorrentes + juntar_linhas + aplicar_partilhas);
    `extrato` e `nome` servem só para reconhecer as transferências para pessoas, e não são guardados.
    """
    if recorrentes.empty:
        return {"total_mensal": 0.0, "servicos": []}
    nao_custo = _coluna(recorrentes, "poupanca", False).fillna(False).astype(bool) | \
        _coluna(recorrentes, "entre_contas", False).fillna(False).astype(bool)
    custos = recorrentes[recorrentes["ativa"].astype(bool) & ~nao_custo]
    valores = _coluna(custos, "custo_real_mensal", None).fillna(custos["custo_mensal"])
    origens = _coluna(custos, "origem", "detetado").fillna("detetado")
    pessoas = _nomes_de_pessoas(extrato, nome) if not extrato.empty else set()

    servicos = []
    for comerciante, categoria, valor, frequencia, origem in zip(
            custos["comerciante"], custos["categoria"], valores, custos["periodicidade"], origens):
        nome_servico = sem_sufixo(str(comerciante))
        if origem == "detetado" and nome_servico in pessoas:
            nome_servico, categoria = TRANSFERENCIA_PARA_PESSOA, "Outros"
        servicos.append({"nome": nome_servico, "categoria": str(categoria),
                         "valor_mensal": round(float(valor), 2), "frequencia": str(frequencia)})
    servicos.sort(key=lambda s: s["valor_mensal"], reverse=True)
    servicos = servicos[:MAXIMO_SERVICOS]
    return {"total_mensal": round(sum(s["valor_mensal"] for s in servicos), 2), "servicos": servicos}


def validar(resumo: dict) -> dict:
    """Confirma que o resumo só tem os campos permitidos, antes de sair da app. Lança ValueError se não."""
    if set(resumo) != set(CAMPOS) or not isinstance(resumo["servicos"], list):
        raise ValueError("O resumo do talão tem campos que não se guardam.")
    if len(resumo["servicos"]) > MAXIMO_SERVICOS:
        raise ValueError("O talão tem serviços a mais para guardar.")
    for servico in resumo["servicos"]:
        if not isinstance(servico, dict) or set(servico) != set(CAMPOS_SERVICO):
            raise ValueError("Um serviço do talão tem campos que não se guardam.")
    return resumo
