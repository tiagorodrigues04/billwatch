"""Contas de utilizador (ui/conta.py): entrar, guardar o resumo do talão, voltar a vê-lo e apagar.

Tudo sem rede: o Supabase é trocado pelo ArmazemFalso (tests/armazem_falso.py). O RLS a sério só se
testa no próprio Supabase; aqui confirma-se que o SQL o liga e que a app nunca envia mais do que o resumo.
"""

import json
import re
import sys
from pathlib import Path

import pytest

from armazem_falso import ArmazemFalso, ServidorFalso
from cenarios import csv_tres_casos, extrato_tres_casos

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
RAIZ = Path(__file__).resolve().parent.parent
APP = str(RAIZ / "app.py")
SQL = (RAIZ / "supabase" / "taloes.sql").read_text(encoding="utf-8")


@pytest.fixture()
def servidor(monkeypatch):
    """Liga as contas: cada sessão da app recebe um ArmazemFalso, todos no mesmo servidor."""
    import ui.conta
    servidor = ServidorFalso()
    monkeypatch.setattr(ui.conta, "_criar", lambda: ArmazemFalso(servidor))
    return servidor


def _sessao(com_extrato: bool = False):
    """Uma pessoa a abrir a app (opcionalmente com os extratos dela já carregados)."""
    from ui.extratos import FicheiroGuardado
    at = AppTest.from_file(APP, default_timeout=60)
    if com_extrato:
        dados = csv_tres_casos()
        at.session_state["_extratos_guardados"] = [FicheiroGuardado("extrato.csv", len(dados), "id-1", dados)]
    return at.run()


def _botao(at, rotulo: str):
    return next(b for b in at.button if b.label == rotulo)


def _criar_conta(at, email: str, palavra_passe: str = "palavra-passe-boa"):
    at.text_input(key="conta_novo_email").set_value(email)
    at.text_input(key="conta_nova_palavra_passe").set_value(palavra_passe)
    return _botao(at, "Criar conta").click().run()


def _entrar(at, email: str, palavra_passe: str = "palavra-passe-boa"):
    at.text_input(key="conta_email").set_value(email)
    at.text_input(key="conta_palavra_passe").set_value(palavra_passe)
    return _botao(at, "Entrar").click().run()


def _chaves(at) -> set:
    return {b.key for b in at.button}


def _talao(at, cabecalho: str) -> str:
    import html
    corpo = next(e.proto.body for e in at.get("html") if "bw-talao" in e.proto.body and cabecalho in e.proto.body)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", corpo)))


# --- sem contas ---------------------------------------------------------------------------

def test_sem_chaves_a_app_fica_como_hoje():
    import ui.conta
    at = _sessao(com_extrato=True)
    assert not at.exception
    assert not ui.conta.disponivel()
    assert not any(k and k.startswith("conta_") for k in _chaves(at))
    assert "Os teus talões guardados" not in [s.value for s in at.subheader]


def test_sem_o_pacote_supabase_como_no_browser(monkeypatch):
    import ui.conta
    monkeypatch.setenv("SUPABASE_URL", "https://exemplo.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "sb_publishable_teste")
    monkeypatch.setitem(sys.modules, "supabase", None)       # "import supabase" falha, como no stlite
    assert ui.conta._criar() is None


def test_com_chaves_e_pacote_cria_o_cliente_sem_ir_a_rede(monkeypatch):
    pytest.importorskip("supabase")
    import ui.conta
    monkeypatch.setenv("SUPABASE_URL", "https://exemplo.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "sb_publishable_teste")
    armazem = ui.conta._criar()
    assert isinstance(armazem, ui.conta.ArmazemSupabase) and armazem.email() is None


# --- criar conta, entrar e sair -----------------------------------------------------------

def test_criar_conta_entrar_e_sair(servidor):
    at = _criar_conta(_sessao(), "ana@exemplo.pt")
    assert not at.exception
    assert any("Entraste como ana@exemplo.pt" in c.value for c in at.caption)
    assert "Os teus talões guardados" in [s.value for s in at.subheader]
    _botao(at, "Sair").click().run()
    assert not any("Entraste como" in c.value for c in at.caption)
    assert "Os teus talões guardados" not in [s.value for s in at.subheader]
    at = _entrar(at, "ana@exemplo.pt")
    assert any("Entraste como ana@exemplo.pt" in c.value for c in at.caption)


def test_palavra_passe_errada_e_curta(servidor):
    at = _criar_conta(_sessao(), "ana@exemplo.pt", "curta")
    assert any("pelo menos 8 caracteres" in e.value for e in at.error)
    at = _entrar(_sessao(), "ninguem@exemplo.pt")
    assert any("O email ou a palavra-passe não estão certos." in e.value for e in at.error)


def test_com_confirmacao_de_email(servidor):
    servidor.confirmar_email = True
    at = _criar_conta(_sessao(), "ana@exemplo.pt")
    assert any("Enviámos-te um email" in s.value for s in at.success)
    assert not any("Entraste como" in c.value for c in at.caption)
    at = _entrar(at, "ana@exemplo.pt")
    assert any("Ainda não confirmaste o email" in e.value for e in at.error)


# --- guardar, abrir e apagar ---------------------------------------------------------------

def test_guardar_so_o_resumo_e_abrir_sem_o_extrato(servidor):
    at = _criar_conta(_sessao(com_extrato=True), "ana@exemplo.pt")
    at.button(key="conta_guardar").click().run()
    assert not at.exception
    assert len(servidor.taloes) == 1
    guardado = servidor.taloes[0]
    assert set(guardado) == {"id", "user_id", "guardado_em", "total_mensal", "servicos"}
    texto = json.dumps(guardado["servicos"], ensure_ascii=False).upper()
    for descricao in extrato_tres_casos()["descricao"].unique():
        assert descricao.upper() not in texto
    for pessoa in ("TIAGO", "RODRIGUES", "JOAO", "SILVA", "ANA COSTA"):
        assert pessoa not in texto
    assert guardado["total_mensal"] == pytest.approx(183.99)   # o "Total por mês" do talão

    # Noutro dia, sem carregar nada: entra e abre o talão guardado.
    at = _entrar(_sessao(), "ana@exemplo.pt")
    assert any("183,99 €" in m.value for m in at.markdown)
    at.button(key=f"conta_abrir_{guardado['id']}").click().run()
    t = _talao(at, "Talão guardado")
    assert "Total por mês 183,99 €" in t and "Netflix 13,99 €" in t and "MEO 20,00 €" in t
    assert "Transferência para uma pessoa 150,00 €" in t


def test_o_talao_do_exemplo_nao_se_guarda(servidor):
    at = _criar_conta(_sessao(), "ana@exemplo.pt")
    assert "O talão do exemplo" in [s.value for s in at.subheader]
    assert "conta_guardar" not in _chaves(at)


def test_cada_pessoa_so_ve_e_apaga_os_seus(servidor):
    ana = _criar_conta(_sessao(com_extrato=True), "ana@exemplo.pt")
    ana.button(key="conta_guardar").click().run()
    rui = _criar_conta(_sessao(com_extrato=True), "rui@exemplo.pt")
    assert not any(k and k.startswith("conta_abrir_") for k in _chaves(rui))     # não vê o talão da Ana
    rui.button(key="conta_guardar").click().run()
    rui = rui.run()
    assert sum(1 for k in _chaves(rui) if k and k.startswith("conta_abrir_")) == 1   # só o dele
    _botao(rui, "Apagar os meus dados").click().run()
    _botao(rui, "Sim, apagar tudo").click().run()
    assert not rui.exception
    assert [t["user_id"] for t in servidor.taloes] == [servidor.contas["ana@exemplo.pt"]["id"]]   # o da Ana fica


def test_apagar_um_e_cancelar_apagar_tudo(servidor):
    at = _criar_conta(_sessao(com_extrato=True), "ana@exemplo.pt")
    at.button(key="conta_guardar").click().run()
    at.button(key="conta_guardar").click().run()
    assert len(servidor.taloes) == 2
    _botao(at, "Apagar os meus dados").click().run()
    assert any("os teus 2 talões guardados" in w.value for w in at.warning)
    _botao(at, "Cancelar").click().run()
    assert len(servidor.taloes) == 2
    at.button(key=f"conta_apagar_{servidor.taloes[0]['id']}").click().run()
    assert not at.exception and len(servidor.taloes) == 1


# --- a ligação ao Supabase (sem rede: um cliente falso que regista os pedidos) ------------------

class _Pedido:
    """Imita o encadeado do cliente supabase: table(...).insert(...).execute(), etc."""

    def __init__(self, registo: list, tabela: str):
        self.registo, self.tabela = registo, tabela

    def __getattr__(self, metodo):
        def chamar(*args, **kwargs):
            self.registo.append((self.tabela, metodo, args, kwargs))
            return self
        return chamar

    def execute(self):
        return type("Resposta", (), {"data": []})()


class _ClienteFalso:
    def __init__(self, erro: Exception | None = None):
        self.registo: list = []
        utilizador = type("Utilizador", (), {"email": "ana@exemplo.pt", "id": "uuid-ana"})()
        resposta = type("Resposta", (), {"user": utilizador, "session": object()})()

        def entrar(credenciais):
            if erro:
                raise erro
            self.registo.append(("auth", "entrar", credenciais))
            return resposta

        self.auth = type("Auth", (), {"sign_in_with_password": staticmethod(entrar),
                                      "sign_up": staticmethod(entrar), "sign_out": staticmethod(lambda: None)})()

    def table(self, nome):
        return _Pedido(self.registo, nome)


def test_armazem_supabase_envia_so_o_resumo_e_apaga_so_o_teu():
    from contas.talao_guardado import validar
    from ui.conta import ArmazemSupabase
    cliente = _ClienteFalso()
    armazem = ArmazemSupabase(cliente)
    armazem.entrar("ana@exemplo.pt", "palavra-passe-boa")
    resumo = validar({"total_mensal": 9.99, "servicos": [{"nome": "Netflix", "categoria": "Streaming",
                                                          "valor_mensal": 9.99, "frequencia": "Mensal"}]})
    armazem.guardar(resumo)
    armazem.apagar_tudo()
    pedidos = [(t, m, a) for t, m, a, _ in (p for p in cliente.registo if p[0] == "taloes")]
    assert ("taloes", "insert", (resumo,)) in pedidos
    assert ("taloes", "eq", ("user_id", "uuid-ana")) in pedidos      # apaga só os teus (e o RLS confirma)


def test_armazem_supabase_traduz_os_erros():
    from ui.conta import ERRO_GERAL, ArmazemSupabase, ErroConta

    class ErroAuth(Exception):
        code = "invalid_credentials"

    with pytest.raises(ErroConta, match="não estão certos"):
        ArmazemSupabase(_ClienteFalso(ErroAuth("Invalid login credentials"))).entrar("a@b.pt", "x" * 8)
    with pytest.raises(ErroConta, match=re.escape(ERRO_GERAL)):
        ArmazemSupabase(_ClienteFalso(ConnectionError("rede"))).entrar("a@b.pt", "x" * 8)


# --- o SQL da tabela -----------------------------------------------------------------------------

def test_sql_liga_o_rls_e_as_politicas():
    sql = re.sub(r"--.*", "", SQL).lower()
    assert "alter table public.taloes enable row level security" in sql
    for operacao, clausula in (("select", "using"), ("insert", "with check"), ("delete", "using")):
        assert re.search(rf"for {operacao} to authenticated {clausula} \(auth\.uid\(\) = user_id\)", sql), operacao
    assert "for update" not in sql and "for all" not in sql      # um talão guardado não se altera
    assert "revoke all on public.taloes from anon" in sql
    colunas = set(re.findall(r"^\s+(\w+)\s+(?:uuid|timestamptz|numeric|jsonb)", sql, re.M))
    assert colunas == {"id", "user_id", "guardado_em", "total_mensal", "servicos"}


def test_como_funciona_diz_o_que_se_guarda_so_com_contas(servidor):
    at = _sessao()
    at.switch_page("paginas/sobre.py").run()
    assert not at.exception
    texto = " ".join(m.value for m in at.markdown)
    assert "**só o resumo**" in texto and "Apagar os meus dados" in texto and "nem o teu nome" in texto


def test_como_funciona_sem_contas_nao_fala_delas():
    at = _sessao()
    at.switch_page("paginas/sobre.py").run()
    assert not any("Se criares uma conta" in m.value for m in at.markdown)
