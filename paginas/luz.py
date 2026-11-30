"""Página da luz: ler a fatura e comparar com outras ofertas."""

from __future__ import annotations

import streamlit as st

from contas.energia import POTENCIAS_PADRAO, DadosFatura, comparar, custo_periodo, ler_fatura_pdf, ler_ofertas
from contas.recorrentes import euro
from ui import telemetria
from ui.componentes import Linha, cabecalho, contagem, discreto, em_euros, talao
from ui.dados import ofertas_base
from ui.extratos import FicheiroGuardado

# O carregador de ficheiros esquece a tabela de ofertas quando se muda de página (o persist_state não serve
# para ficheiros), por isso ela fica guardada na sessão, como os extratos.
_OFERTAS_GUARDADAS = "_ofertas_guardadas"


def _guardar_ofertas() -> None:
    """Chamado só quando o carregador muda: ao voltar de outra página aparece vazio, e a tabela guardada vale."""
    f = st.session_state.get("ofertas_csv")
    st.session_state[_OFERTAS_GUARDADAS] = None if f is None else FicheiroGuardado(f.name, f.size, f.file_id,
                                                                                   f.getvalue())


def _esquecer_ofertas() -> None:
    st.session_state[_OFERTAS_GUARDADAS] = None


def _valores_de_exemplo() -> None:
    """Uma fatura típica de um T2 (inventada), para ver a comparação sem ter a fatura à mão."""
    st.session_state.update(EXEMPLO)


EXEMPLO = {"consumo": 185.0, "dias": 30, "potencia": 4.6, "preco_kwh": 0.158, "termo_fixo": 0.265}

cabecalho("A tua luz está cara?",
          "Carrega a fatura da luz em PDF ou escreve os valores à mão. O BillWatch calcula quanto pagarias "
          "com outras ofertas, para o mesmo consumo.")

_base = ofertas_base()
if "fonte" in _base and _base["fonte"].astype(str).str.contains("EXEMPLO", case=False).any():
    st.warning("**Demonstração:** as ofertas são de comercializadoras fictícias, com preços inventados. Para "
               "preços reais, usa *Usar a minha tabela de ofertas* ou o simulador da ERSE.", icon=":material/science:")

LIMITES = {"consumo": 10000.0, "dias": 90, "preco_kwh": 1.0, "termo_fixo": 3.0}   # máximos dos campos

for chave, padrao in {"consumo": None, "dias": 30, "potencia": 4.6, "preco_kwh": None, "termo_fixo": None}.items():
    st.session_state.setdefault(chave, padrao)

pdf = st.file_uploader("Fatura da luz", type=["pdf"], help="O PDF que a comercializadora te envia.")
# Preencher os campos uma única vez por ficheiro (para não apagar correções do utilizador).
if pdf is not None and st.session_state.get("pdf_lido") != pdf.file_id:
    try:
        dados, texto = ler_fatura_pdf(pdf.getvalue())
    except Exception as erro:  # noqa: BLE001  PDF protegido, digitalizado ou danificado
        telemetria.registar_erro(erro, "ler_fatura")
        dados, texto = DadosFatura(), ""
    st.session_state["pdf_lido"] = pdf.file_id
    st.session_state["texto_pdf"] = texto
    # Só valores dentro dos limites dos campos: fora deles o Streamlit dava erro ao desenhar o campo.
    if dados.consumo_kwh and 0 < dados.consumo_kwh <= LIMITES["consumo"]:
        st.session_state["consumo"] = float(dados.consumo_kwh)
    if dados.dias and 1 <= dados.dias <= LIMITES["dias"]:
        st.session_state["dias"] = int(dados.dias)
    if dados.potencia_kva in POTENCIAS_PADRAO:
        st.session_state["potencia"] = dados.potencia_kva
    if dados.preco_kwh and 0 < dados.preco_kwh <= LIMITES["preco_kwh"]:
        st.session_state["preco_kwh"] = float(dados.preco_kwh)
    if dados.termo_fixo_dia and 0 < dados.termo_fixo_dia <= LIMITES["termo_fixo"]:
        st.session_state["termo_fixo"] = float(dados.termo_fixo_dia)
    encontrados = dados.campos_encontrados()
    st.session_state["pdf_msg"] = (f"Li {len(encontrados)} de 6 valores da fatura. Confirma-os em baixo."
                                   if encontrados else
                                   "Não consegui ler valores desta fatura. Escreve-os à mão em baixo.")
if pdf is not None and "pdf_msg" in st.session_state:
    st.info(st.session_state["pdf_msg"])

st.subheader("Os valores da tua fatura", anchor=False)
c1, c2 = st.columns(2)
# persist_state="session": os valores ficam quando se vai a outra página e se volta (o Streamlit apagava-os).
consumo = c1.number_input("Consumo no período (kWh)", 0.0, LIMITES["consumo"], key="consumo", placeholder="ex.: 185",
                          step=1.0, persist_state="session")
dias = c2.number_input("Dias do período", 1, LIMITES["dias"], key="dias", persist_state="session")
potencia = c1.selectbox("Potência contratada (kVA)", POTENCIAS_PADRAO, key="potencia", persist_state="session",
                        format_func=lambda kva: f"{kva:g} kVA".replace(".", ","))
preco_kwh = c2.number_input("Preço da energia (€/kWh)", 0.0, LIMITES["preco_kwh"], key="preco_kwh", placeholder="ex.: 0,1580",
                            step=0.001, format="%.4f", persist_state="session")
termo_fixo = c1.number_input("Termo fixo (€/dia)", 0.0, LIMITES["termo_fixo"], key="termo_fixo", placeholder="ex.: 0,2650",
                             step=0.001, format="%.4f", persist_state="session")

with st.expander("Usar a minha tabela de ofertas"):
    discreto("CSV com as colunas comercializadora, tarifario, potencia_kva, termo_fixo_eur_dia e preco_kwh.")
    carregada = st.file_uploader("Tabela de ofertas", type=["csv"], key="ofertas_csv", on_change=_guardar_ofertas)
    proprio = carregada or st.session_state.get(_OFERTAS_GUARDADAS)
    if proprio is not None and carregada is None:
        # Voltou de outra página: o carregador aparece vazio, mas a tabela continua na sessão.
        guardada = st.container(horizontal=True, vertical_alignment="center", gap="small")
        guardada.caption(f"A usar {proprio.name}, que carregaste antes.")
        guardada.button("Tirar", on_click=_esquecer_ofertas, type="tertiary", icon=":material/close:")
ofertas = ofertas_base()
if proprio is not None:
    try:
        ofertas = ler_ofertas(proprio.getvalue())
    except ValueError as erro:
        st.error(f"{erro} Por agora uso as ofertas de exemplo.")
        proprio = None

if not consumo:
    discreto("Escreve pelo menos o consumo para ver a comparação.")
    st.button("Experimentar com valores de exemplo", on_click=_valores_de_exemplo, type="tertiary",
              icon=":material/bolt:", key="luz_exemplo")
else:
    custo_atual = custo_periodo(consumo, dias, termo_fixo, preco_kwh) if preco_kwh and termo_fixo else None
    resultado = comparar(consumo, potencia, ofertas, custo_atual=custo_atual, dias=dias)
    st.divider()
    st.subheader("A comparação", anchor=False)
    if resultado.empty:
        st.warning(f"A tabela de ofertas não tem nenhuma oferta para {potencia:g} kVA.".replace(".", ",", 1))
    else:
        melhor = resultado.iloc[0]
        nome_melhor = f"{melhor['comercializadora']}, {melhor['tarifario']}"
        linhas = []
        if custo_atual is not None:
            linhas.append(Linha("A tua fatura", euro(custo_atual * 30.4 / dias) + "/mês"))
        linhas.append(Linha(nome_melhor, euro(melhor["custo_mensal"]) + "/mês",
                            nota="a oferta mais barata para o teu consumo"))
        blocos = [(None, linhas)]
        if custo_atual is not None:
            poupanca = float(melhor["poupanca_anual"])
            blocos += [("---", []), (None, [Linha("Poupavas por ano", euro(max(poupanca, 0)), "total",
                                                   "" if poupanca > 0 else "já tens uma das ofertas mais baratas")])]
        fonte = ("Ofertas da tua tabela" if proprio is not None else
                 "Ofertas de exemplo, não são preços reais")
        kva = f"{potencia:g}".replace(".", ",")
        talao(["BillWatch", "Fatura da luz", f"{consumo:g} kWh em {contagem(dias, 'dia')}, {kva} kVA", fonte], blocos,
              "Valores antes de IVA e taxas, que são quase iguais em todas as comercializadoras.")
        if custo_atual is None:
            discreto("Escreve o preço da energia e o termo fixo da tua fatura para saber quanto poupavas.")

        with st.expander(f"Ver as {len(resultado)} ofertas para {kva} kVA"):
            colunas = ["comercializadora", "tarifario", "custo_mensal", "custo_anual", "fidelizacao"]
            if "poupanca_anual" in resultado:
                colunas.insert(4, "poupanca_anual")
            st.dataframe(em_euros(resultado[[c for c in colunas if c in resultado]],
                                  ["custo_mensal", "custo_anual", "poupanca_anual"]), hide_index=True, width="stretch",
                         column_config={
                             "comercializadora": "Comercializadora", "tarifario": "Tarifário",
                             "custo_mensal": "Por mês", "custo_anual": "Por ano", "poupanca_anual": "Poupança por ano",
                             "fidelizacao": "Fidelização"})
        if pdf is not None and st.session_state.get("texto_pdf"):
            with st.expander("Ver o texto lido da fatura"):
                st.text(st.session_state["texto_pdf"][:3000])
