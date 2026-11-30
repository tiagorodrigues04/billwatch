"""A interface abre sem erros em todas as páginas (teste de fumo com o AppTest do Streamlit)."""

from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture()
def app():
    return AppTest.from_file(APP, default_timeout=60).run()


def test_pagina_principal_mostra_o_talao_do_exemplo(app):
    assert not app.exception
    assert app.title[0].value == "Quanto pagas, todos os meses?"
    assert "O talão do exemplo" in [s.value for s in app.subheader]


def test_pagina_da_luz_compara_ofertas(app):
    app.switch_page("paginas/luz.py").run()
    assert not app.exception
    app.number_input(key="consumo").set_value(185.0)
    app.number_input(key="preco_kwh").set_value(0.158)
    app.number_input(key="termo_fixo").set_value(0.265)
    app.run()
    assert not app.exception
    assert "A comparação" in [s.value for s in app.subheader]


def test_pagina_como_funciona(app):
    app.switch_page("paginas/sobre.py").run()
    assert not app.exception
    assert app.title[0].value == "Como funciona"


# --- os três casos: entre contas, anuais e contas divididas --------------------

@pytest.fixture()
def app_tres_casos(monkeypatch):
    """A página principal a abrir com um extrato que tem os três casos (ver tests/cenarios.py)."""
    import ui.dados
    from cenarios import csv_tres_casos
    monkeypatch.setattr(ui.dados, "csv_exemplo", csv_tres_casos)
    return AppTest.from_file(APP, default_timeout=60).run()


def _talao(at) -> str:
    import html
    import re
    corpo = next(e.proto.body for e in at.get("html") if "bw-talao" in e.proto.body)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", corpo)))


def test_talao_mostra_entre_contas_anuais_e_partes_de_colegas(app_tres_casos):
    at = app_tres_casos
    assert not at.exception
    t = _talao(at)
    assert "Entre contas tuas, não conta como custo Revolut 100,00 €/mês" in t
    assert "A confirmar: pagamentos que só apareceram uma vez Amazon Prime 49,90 €" in t
    assert "Partes pagas por outros −20,00 €" in t
    assert "a tua parte é 20,00 €" in t


def test_o_teu_nome_tira_a_transferencia_para_ti_do_total(app_tres_casos):
    at = app_tres_casos
    assert "Total por mês 183,99 €" in _talao(at)            # 13,99 + 150 + 40 − 20
    at.text_input(key="nome_titular").set_value("Tiago Rodrigues").run()
    assert not at.exception
    t = _talao(at)
    assert "Total por mês 33,99 €" in t
    assert "Tiago Rodrigues 150,00 €/mês" in t                 # agora no bloco "Entre contas tuas"


def test_confirmar_o_anual_e_adicionar_a_mao_contam_no_total(app_tres_casos):
    at = app_tres_casos
    at.selectbox(key="confirmar_qual").set_value("Amazon Prime").run()
    assert at.selectbox(key="confirmar_freq_Amazon Prime").value == "Anual"
    at.button(key="confirmar_botao").click().run()
    assert not at.exception
    t = _talao(at)
    assert "Total por mês 188,15 €" in t and "confirmado por ti" in t
    assert "Amazon Prime 4,16 €" in t and "A confirmar" not in t
    at.text_input(key="manual_servico").set_value("Seguro do carro")
    at.number_input(key="manual_valor").set_value(90.0)
    at.selectbox(key="manual_freq").set_value("Trimestral")
    at.button(key="manual_adicionar").click().run()
    assert not at.exception
    t = _talao(at)
    assert "Seguro do carro 30,00 €" in t and "Total por mês 218,15 €" in t


def test_dividir_a_mao_e_recusar_uma_parte_detetada(app_tres_casos):
    at = app_tres_casos
    at.checkbox(key="partilha::Ana Costa::MEO").uncheck().run()
    assert "Partes pagas por outros −10,00 €" in _talao(at)
    at.selectbox(key="dividir_qual").set_value("MEO").run()
    at.number_input(key="dividir_pessoas").set_value(4).run()
    at.button(key="dividir_botao").click().run()
    assert not at.exception
    t = _talao(at)
    assert "dividida por 4: a tua parte é 10,00 €" in t and "Partes pagas por outros −30,00 €" in t


# --- supermercado e extratos partilhados entre as páginas ------------------------------

def test_pagina_do_supermercado_com_o_exemplo(app):
    app.switch_page("paginas/supermercado.py").run()
    assert not app.exception
    assert app.title[0].value == "Quanto gastas no supermercado?"
    assert {"O talão do exemplo", "Mês a mês", "Mudar de cadeia compensa?"} <= {s.value for s in app.subheader}
    t = _talao(app)
    assert "Total por mês 240,17 €" in t and "Idas pequenas, abaixo de 10 €" in t
    assert any(m.value.startswith("Quase nada.") for m in app.markdown)


def test_supermercado_usa_o_extrato_carregado_em_contas_fixas(app):
    import pandas as pd
    from ui.extratos import ExtratoPublicado
    extrato = pd.DataFrame({"data": pd.to_datetime(["2026-03-01", "2026-03-20", "2026-04-28"]),
                            "descricao": ["COMPRA PINGO DOCE", "COMPRA MINIPRECO", "COMPRA LIDL"],
                            "valor": [-5.0, -52.0, -40.0]})
    app.session_state["_extrato_publicado"] = ExtratoPublicado(extrato, exemplo=False, ficheiros=2)
    app.switch_page("paginas/supermercado.py").run()
    assert not app.exception
    assert "O teu talão" in [s.value for s in app.subheader]
    t = _talao(app)
    assert "3 compras" in t and "Minipreço" in t and "Exemplo" not in t


def test_ao_voltar_de_outra_pagina_os_ficheiros_continuam(app):
    """O carregador esvazia-se ao mudar de página, mas os ficheiros guardados na sessão continuam a contar."""
    from contas.exemplo import extrato_csv_banco, gerar_extrato
    from ui.extratos import FicheiroGuardado
    dados = extrato_csv_banco(gerar_extrato(meses=4))
    app.session_state["_extratos_guardados"] = [FicheiroGuardado("extrato.csv", len(dados), "id-1", dados)]
    app.switch_page("paginas/luz.py").run()
    app.switch_page("paginas/subscricoes.py").run()
    assert not app.exception
    assert "O teu talão" in [s.value for s in app.subheader]
    assert any("A usar extrato.csv, que carregaste antes." in c.value for c in app.caption)
    next(b for b in app.button if b.label == "Tirar").click().run()
    assert "O talão do exemplo" in [s.value for s in app.subheader]


def test_supermercado_com_uma_cadeia_so_com_devolucoes(app):
    """A compra foi antes do início do extrato e só a devolução aparece: 0 idas, sem dividir por zero."""
    import pandas as pd
    from ui.extratos import ExtratoPublicado
    extrato = pd.DataFrame({"data": pd.to_datetime(["2026-03-01", "2026-03-20", "2026-04-28"]),
                            "descricao": ["COMPRA CONTINENTE", "DEVOLUCAO LIDL", "COMPRA CONTINENTE"],
                            "valor": [-50.0, 10.0, -40.0]})
    app.session_state["_extrato_publicado"] = ExtratoPublicado(extrato, exemplo=False, ficheiros=1)
    app.switch_page("paginas/supermercado.py").run()
    assert not app.exception
    assert "Lidl" in _talao(app) and "só devoluções" in _talao(app)


def test_dois_ficheiros_com_o_mesmo_nome_num_formato_desconhecido(app):
    """O mesmo ficheiro carregado duas vezes: as escolhas de colunas de cada um não podem ter a mesma chave."""
    from ui.extratos import FicheiroGuardado
    dados = b"a;b;c\n01/03/2026;NETFLIX;-9,99\n01/04/2026;NETFLIX;-9,99\n01/05/2026;NETFLIX;-9,99\n"
    app.session_state["_extratos_guardados"] = [FicheiroGuardado("x.csv", len(dados), "id-1", dados),
                                               FicheiroGuardado("x.csv", len(dados), "id-2", dados)]
    app.run()
    assert not app.exception
    assert len(app.selectbox(key="mapa_id-1_data").options) == len(app.selectbox(key="mapa_id-2_data").options)


def test_luz_com_uma_tabela_de_ofertas_invalida_nao_rebenta():
    """Uma tabela sem as colunas certas dá uma mensagem, e a comparação continua com as ofertas de exemplo."""
    from contas.energia import ler_ofertas
    with pytest.raises(ValueError, match="Faltam colunas"):
        ler_ofertas(b"nome,preco\nA,0.14\n")


def test_pdf_danificado_mostra_um_erro_e_nao_rebenta(app):
    """A estrutura anónima, por baixo do erro, também tem de aguentar um PDF que não abre."""
    from ui.extratos import FicheiroGuardado
    dados = b"%PDF-1.4 isto nao e um pdf"
    app.session_state["_extratos_guardados"] = [FicheiroGuardado("extrato.pdf", len(dados), "id-1", dados)]
    app.run()
    assert not app.exception
    assert any("extrato.pdf" in e.value for e in app.error)


def test_supermercado_so_com_devolucoes_nao_mostra_um_total_negativo(app):
    import pandas as pd
    from ui.extratos import ExtratoPublicado
    extrato = pd.DataFrame({"data": pd.to_datetime(["2026-03-01", "2026-03-05"]),
                            "descricao": ["DEVOLUCAO LIDL", "SALARIO"], "valor": [9.99, 900.0]})
    app.session_state["_extrato_publicado"] = ExtratoPublicado(extrato, exemplo=False, ficheiros=1)
    app.switch_page("paginas/supermercado.py").run()
    assert not app.exception
    assert any(i.value.startswith("Não encontrei compras") for i in app.info)


def test_um_so_dia_e_um_so_movimento_no_singular(app):
    from ui.extratos import FicheiroGuardado
    dados = "Data;Descrição;Montante\n01/03/2026;NETFLIX;-9,99\n".encode()
    app.session_state["_extratos_guardados"] = [FicheiroGuardado("x.csv", len(dados), "id-1", dados)]
    app.run()
    assert not app.exception
    assert any("cobrem só 1 dia." in i.value for i in app.info)
    assert "1 movimento de 1 ficheiro" in _talao(app)


# --- as escolhas ficam quando se vai a outra página e se volta -----------------------

def _ir_e_voltar(at, pagina: str, outra: str = "paginas/sobre.py"):
    at.switch_page(outra).run()
    return at.switch_page(pagina).run()


def test_as_escolhas_em_contas_fixas_ficam_ao_ir_a_outra_pagina(app_tres_casos):
    at = app_tres_casos
    at.text_input(key="nome_titular").set_value("Tiago Rodrigues")
    at.checkbox(key="partilha::Joao Silva::MEO").uncheck()
    at.multiselect(key="excluir").select("Netflix")
    at.slider(key="p_min").set_value(5)
    at.slider(key="p_reg").set_value(0.9)
    at.slider(key="p_var").set_value(0.3)
    antes = _talao(at.run())
    assert "Total por mês 30,00 €" in antes                    # só a MEO (40 €), menos a parte da Ana (10 €)
    _ir_e_voltar(at, "paginas/subscricoes.py", "paginas/supermercado.py")
    assert not at.exception
    assert _talao(at) == antes
    assert (at.slider(key="p_min").value, at.slider(key="p_reg").value, at.slider(key="p_var").value) == (5, 0.9, 0.3)


def test_inverter_os_sinais_fica_ao_ir_a_outra_pagina(app):
    antes = _talao(app.toggle(key="inverter_todos").set_value(True).run())
    _ir_e_voltar(app, "paginas/subscricoes.py")
    assert not app.exception
    assert app.toggle(key="inverter_todos").value is True
    assert _talao(app) == antes


def test_desligar_o_exemplo_fica_ao_ir_a_outra_pagina(app):
    next(t for t in app.toggle if t.label == "Ver com dados de exemplo").set_value(False).run()
    assert "O talão do exemplo" not in [s.value for s in app.subheader]
    _ir_e_voltar(app, "paginas/subscricoes.py")
    assert not app.exception
    assert "O talão do exemplo" not in [s.value for s in app.subheader]


def test_o_limite_das_idas_pequenas_fica_ao_ir_a_outra_pagina(app):
    app.switch_page("paginas/supermercado.py").run()
    app.slider(key="limite_ida_pequena").set_value(20).run()
    assert "Idas pequenas, abaixo de 20 €" in _talao(app)
    _ir_e_voltar(app, "paginas/supermercado.py")
    assert not app.exception
    assert "Idas pequenas, abaixo de 20 €" in _talao(app)


def test_os_valores_da_fatura_da_luz_ficam_ao_ir_a_outra_pagina(app):
    app.switch_page("paginas/luz.py").run()
    app.number_input(key="consumo").set_value(185.0)
    app.number_input(key="dias").set_value(31)
    app.selectbox(key="potencia").set_value(6.9)
    app.number_input(key="preco_kwh").set_value(0.158)
    app.number_input(key="termo_fixo").set_value(0.265)
    antes = _talao(app.run())
    assert "185 kWh em 31 dias, 6,9 kVA" in antes and "A tua fatura" in antes
    _ir_e_voltar(app, "paginas/luz.py")
    assert not app.exception
    assert _talao(app) == antes


def test_as_colunas_escolhidas_para_um_formato_desconhecido_ficam_ao_ir_a_outra_pagina(app):
    """Um ficheiro num formato que o BillWatch não conhece: a pessoa diz que coluna é qual, e não tem de repetir."""
    from ui.extratos import FicheiroGuardado
    dados = b"a;b;c\n" + b"".join(b"01/%02d/2026;NETFLIX;9,99\n" % mes for mes in range(3, 8))
    app.session_state["_extratos_guardados"] = [FicheiroGuardado("x.csv", len(dados), "id-1", dados)]
    app.run()
    app.selectbox(key="mapa_id-1_valor").set_value("c")
    app.checkbox(key="mapa_id-1_inverter").check()           # as saídas vêm sem o sinal -
    antes = _talao(app.run())
    assert "Netflix" in antes
    _ir_e_voltar(app, "paginas/subscricoes.py")
    assert not app.exception
    assert _talao(app) == antes


def test_usar_uma_leitura_duvidosa_fica_confirmado_ao_ir_a_outra_pagina(app):
    """A leitura parece estranha (quase sem descrições) e a pessoa confirma que quer usar o ficheiro."""
    from ui.extratos import FicheiroGuardado
    dados = "Data;Descrição;Montante\n01/03/2026;;-9,99\n01/04/2026;;-9,99\n01/05/2026;NETFLIX;-9,99\n".encode()
    app.session_state["_extratos_guardados"] = [FicheiroGuardado("x.csv", len(dados), "id-1", dados)]
    app.run()
    app.checkbox(key="mapa_id-1_ok").check().run()
    assert "O teu talão" in [s.value for s in app.subheader]
    _ir_e_voltar(app, "paginas/subscricoes.py")
    assert not app.exception
    assert "O teu talão" in [s.value for s in app.subheader]


def test_a_tabela_de_ofertas_carregada_fica_ao_ir_a_outra_pagina(app):
    """Como os extratos: o carregador esvazia-se ao mudar de página, mas a tabela guardada continua a contar."""
    from ui.extratos import FicheiroGuardado
    dados = (b"comercializadora,tarifario,potencia_kva,termo_fixo_eur_dia,preco_kwh\n"
             b"Luz do Bairro,Simples,4.6,0.25,0.14\n")
    app.session_state["_ofertas_guardadas"] = FicheiroGuardado("ofertas.csv", len(dados), "id-1", dados)
    app.switch_page("paginas/luz.py").run()
    app.number_input(key="consumo").set_value(185.0).run()
    assert not app.exception
    assert "Ofertas da tua tabela" in _talao(app) and "Luz do Bairro" in _talao(app)
    assert any("A usar ofertas.csv, que carregaste antes." in c.value for c in app.caption)
    next(b for b in app.button if b.label == "Tirar").click().run()
    assert "Ofertas de exemplo, não são preços reais" in _talao(app)


def test_luz_vazia_tem_um_botao_para_experimentar_com_valores_de_exemplo(app):
    app.switch_page("paginas/luz.py").run()
    assert "A comparação" not in [s.value for s in app.subheader]
    assert app.selectbox(key="potencia").format_func(4.6) == "4,6 kVA"     # vírgula, como em Portugal
    app.button(key="luz_exemplo").click().run()
    assert not app.exception
    assert app.number_input(key="consumo").value == 185.0
    assert "A comparação" in [s.value for s in app.subheader]
    t = _talao(app)
    assert "185 kWh em 30 dias, 4,6 kVA" in t and "Poupavas por ano" in t
