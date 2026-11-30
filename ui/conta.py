"""Contas de utilizador (Supabase): entrar, guardar o resumo do talão e voltar a vê-lo.

Só existe na app com servidor e só se SUPABASE_URL e SUPABASE_KEY (a chave publicável, nunca a
service_role) estiverem nos Secrets do Streamlit. Sem chaves, ou na versão do browser (onde o pacote
supabase nem existe), armazem() devolve None e nenhuma destas peças aparece.

O que se guarda é o resumo de contas/talao_guardado.py e mais nada. Na base de dados, a tabela tem
Row Level Security (supabase/taloes.sql): cada pessoa só vê e só apaga os seus talões.

A parte que fala com o Supabase está atrás de uma interface pequena (Armazem). Nos testes troca-se por
uma versão falsa em memória (tests/armazem_falso.py), por isso os testes não precisam de rede.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import pandas as pd
import streamlit as st

from contas.recorrentes import euro
from contas.talao_guardado import validar

from . import telemetria
from .componentes import Linha, discreto, talao

VARIAVEL_URL = "SUPABASE_URL"
VARIAVEL_CHAVE = "SUPABASE_KEY"
TABELA = "taloes"

_ARMAZEM = "_conta_armazem"          # o cliente de cada sessão (cada pessoa tem o seu login)
_TALOES = "_conta_taloes"            # a lista de talões, para não a pedir ao Supabase a cada clique
_ABERTO = "_conta_aberto"            # o talão guardado que está aberto
_CONFIRMAR = "_conta_confirmar_apagar"


class ErroConta(Exception):
    """Um erro com uma mensagem para mostrar à pessoa, em português."""


class Armazem(Protocol):
    """O que a app precisa de uma conta. A versão a sério é ArmazemSupabase."""

    def email(self) -> str | None: ...                                     # None: sem sessão iniciada
    def criar_conta(self, email: str, palavra_passe: str) -> bool: ...     # False: falta confirmar o email
    def entrar(self, email: str, palavra_passe: str) -> None: ...
    def sair(self) -> None: ...
    def guardar(self, resumo: dict) -> None: ...
    def listar(self) -> list[dict]: ...    # {id, guardado_em, total_mensal, servicos}, do mais recente
    def apagar(self, talao_id: str) -> None: ...
    def apagar_tudo(self) -> None: ...


# Os códigos de erro do Supabase Auth que a pessoa pode resolver sozinha.
MENSAGENS = {
    "invalid_credentials": "O email ou a palavra-passe não estão certos.",
    "email_not_confirmed": "Ainda não confirmaste o email. Abre o link que te enviámos e depois entra.",
    "user_already_exists": "Já existe uma conta com este email. Entra em vez de criar outra.",
    "email_exists": "Já existe uma conta com este email. Entra em vez de criar outra.",
    "weak_password": "A palavra-passe é fraca: usa uma mais comprida, com letras e números.",
    "validation_failed": "Confirma o email e a palavra-passe.",
    "email_address_invalid": "Este email não parece válido.",
    "email_address_not_authorized": "Ainda não é possível criar contas com este email. Tenta mais tarde.",
    "over_email_send_rate_limit": "Foram enviados emails a mais. Espera uns minutos e tenta outra vez.",
    "over_request_rate_limit": "Muitas tentativas seguidas. Espera uns minutos e tenta outra vez.",
}
ERRO_GERAL = "Não consegui falar com o servidor das contas. Tenta outra vez daqui a pouco."


class ArmazemSupabase:
    """A conta no Supabase: o login (Supabase Auth) e a tabela taloes (com Row Level Security)."""

    def __init__(self, cliente):
        self._cliente = cliente
        self._email: str | None = None
        self._id: str | None = None

    def _pedir(self, pedido: Callable):
        """Faz um pedido ao Supabase e troca qualquer erro por um ErroConta com uma mensagem simples."""
        try:
            return pedido()
        except Exception as erro:  # noqa: BLE001  erro do Supabase, da rede ou da base de dados
            codigo = getattr(erro, "code", None)
            if codigo in MENSAGENS:
                raise ErroConta(MENSAGENS[codigo]) from erro
            telemetria.registar_erro(erro, "conta")
            raise ErroConta(ERRO_GERAL) from erro

    def _lembrar(self, utilizador) -> None:
        self._email, self._id = utilizador.email, str(utilizador.id)

    def _tabela(self):
        return self._cliente.table(TABELA)

    def email(self) -> str | None:
        return self._email

    def criar_conta(self, email: str, palavra_passe: str) -> bool:
        resposta = self._pedir(lambda: self._cliente.auth.sign_up({"email": email, "password": palavra_passe}))
        if resposta.session is None:     # o Supabase pede para confirmar o email antes de entrar
            return False
        self._lembrar(resposta.user)
        return True

    def entrar(self, email: str, palavra_passe: str) -> None:
        resposta = self._pedir(lambda: self._cliente.auth.sign_in_with_password(
            {"email": email, "password": palavra_passe}))
        self._lembrar(resposta.user)

    def sair(self) -> None:
        try:
            self._cliente.auth.sign_out()
        except Exception:  # noqa: BLE001  sair tem de funcionar mesmo sem rede
            pass
        self._email = self._id = None

    def guardar(self, resumo: dict) -> None:
        # O user_id é posto pela base de dados (default auth.uid()), e o RLS confirma que é o teu.
        self._pedir(lambda: self._tabela().insert(resumo).execute())

    def listar(self) -> list[dict]:
        resposta = self._pedir(lambda: self._tabela().select("id, guardado_em, total_mensal, servicos")
                               .order("guardado_em", desc=True).execute())
        return resposta.data or []

    def apagar(self, talao_id: str) -> None:
        self._pedir(lambda: self._tabela().delete().eq("id", talao_id).execute())

    def apagar_tudo(self) -> None:
        self._pedir(lambda: self._tabela().delete().eq("user_id", self._id).execute())


def _criar() -> Armazem | None:
    """O armazém de uma sessão nova. None sem chaves, ou sem o pacote supabase (versão do browser)."""
    url, chave = telemetria.configuracao(VARIAVEL_URL), telemetria.configuracao(VARIAVEL_CHAVE)
    if not (url and chave):
        return None
    try:
        from supabase import create_client
    except ImportError:
        return None
    try:
        return ArmazemSupabase(create_client(url, chave))
    except Exception as erro:  # noqa: BLE001  URL ou chave mal escritas: a app continua sem contas
        telemetria.registar_erro(erro, "conta")
        return None


def armazem() -> Armazem | None:
    """O armazém desta sessão (cada pessoa que abre a app tem o seu cliente e o seu login)."""
    if _ARMAZEM not in st.session_state:
        st.session_state[_ARMAZEM] = _criar()
    return st.session_state[_ARMAZEM]


def disponivel() -> bool:
    return armazem() is not None


def _com_sessao() -> Armazem | None:
    a = armazem()
    return a if a is not None and a.email() else None


def _esquecer_lista() -> None:
    st.session_state.pop(_TALOES, None)


def _taloes(a: Armazem) -> list[dict]:
    if _TALOES not in st.session_state:
        st.session_state[_TALOES] = a.listar()
    return st.session_state[_TALOES]


# ---------------------------------------------------------------------------
# Peças de interface
# ---------------------------------------------------------------------------

def entrar_ou_sair(onde=st) -> None:
    """O sítio discreto para entrar, criar conta ou sair (não aparece sem contas)."""
    a = armazem()
    if a is None:
        return
    if a.email():
        onde.caption(f"Entraste como {a.email()}")
        if onde.button("Sair", type="tertiary", key="conta_sair", icon=":material/logout:"):
            a.sair()
            for chave in (_TALOES, _ABERTO, _CONFIRMAR):
                st.session_state.pop(chave, None)
            st.rerun()
        return
    with onde.popover("Entrar para guardar talões", type="tertiary", icon=":material/person:"):
        entrar, criar = st.tabs(["Entrar", "Criar conta"])
        with entrar, st.form("conta_entrar", border=False):
            email = st.text_input("Email", key="conta_email")
            palavra_passe = st.text_input("Palavra-passe", type="password", key="conta_palavra_passe")
            if st.form_submit_button("Entrar", type="primary"):
                try:
                    a.entrar(email.strip(), palavra_passe)
                except ErroConta as erro:
                    st.error(str(erro))
                else:
                    _esquecer_lista()
                    st.rerun()
        with criar, st.form("conta_criar", border=False):
            st.caption("Com uma conta guardas o resumo do talão e voltas a vê-lo sem carregar o extrato. "
                       "Vê em *Como funciona* o que é guardado.")
            email = st.text_input("Email", key="conta_novo_email")
            palavra_passe = st.text_input("Palavra-passe", type="password", key="conta_nova_palavra_passe",
                                          help="Pelo menos 8 caracteres.")
            if st.form_submit_button("Criar conta", type="primary"):
                if len(palavra_passe) < 8:
                    st.error("Usa uma palavra-passe com pelo menos 8 caracteres.")
                else:
                    try:
                        entrou = a.criar_conta(email.strip(), palavra_passe)
                    except ErroConta as erro:
                        st.error(str(erro))
                    else:
                        if entrou:
                            _esquecer_lista()
                            st.rerun()
                        st.success("Enviámos-te um email para confirmares a conta. Depois de confirmares, "
                                   "entra aqui com o mesmo email e palavra-passe.")


def botao_guardar(resumo: Callable[[], dict]) -> None:
    """ "Guardar este talão": só com sessão iniciada. `resumo` só é calculado quando se carrega no botão."""
    a = _com_sessao()
    if a is None:
        return
    if st.button("Guardar este talão", key="conta_guardar", icon=":material/bookmark_add:"):
        try:
            a.guardar(validar(resumo()))
        except ErroConta as erro:
            st.error(str(erro))
        else:
            _esquecer_lista()
            st.toast("Talão guardado. Está em *Os teus talões guardados*, no fim da página.",
                     icon=":material/bookmark_added:")


def _data(guardado_em) -> str:
    momento = pd.Timestamp(guardado_em)
    if momento.tzinfo is not None:
        momento = momento.tz_convert("Europe/Lisbon")
    return f"{momento:%d/%m/%Y, %H:%M}"


def _mostrar_talao(guardado: dict) -> None:
    linhas = [Linha(s["nome"], euro(float(s["valor_mensal"])),
                    nota="" if s["frequencia"] == "Mensal" else f"pagamento {str(s['frequencia']).lower()}")
              for s in guardado["servicos"]]
    total = float(guardado["total_mensal"])
    blocos = [(None, linhas or [Linha("Pagamentos fixos", "0")]), ("---", []),
              (None, [Linha("Total por mês", euro(total), "total"), Linha("Total por ano", euro(12 * total))])]
    talao(["BillWatch", "Talão guardado", _data(guardado["guardado_em"])], blocos,
          "A tua parte por mês, em cada serviço.")


def os_meus_taloes() -> None:
    """A lista dos talões guardados, para abrir ou apagar, e o "Apagar os meus dados"."""
    a = _com_sessao()
    if a is None:
        return
    st.subheader("Os teus talões guardados", anchor=False)
    try:
        lista = _taloes(a)
    except ErroConta as erro:
        st.error(str(erro))
        return
    if not lista:
        discreto("Ainda não guardaste nenhum talão. Carrega os teus extratos e usa Guardar este talão.")
        return
    aberto = st.session_state.get(_ABERTO)
    for guardado in lista:
        linha = st.container(horizontal=True, vertical_alignment="center", gap="small")
        linha.markdown(f"{_data(guardado['guardado_em'])} · **{euro(float(guardado['total_mensal']))}** por mês")
        e_aberto = aberto == guardado["id"]
        if linha.button("Fechar" if e_aberto else "Abrir", key=f"conta_abrir_{guardado['id']}", type="tertiary"):
            st.session_state[_ABERTO] = None if e_aberto else guardado["id"]
            st.rerun()
        if linha.button("Apagar", key=f"conta_apagar_{guardado['id']}", type="tertiary", icon=":material/delete:"):
            try:
                a.apagar(guardado["id"])
            except ErroConta as erro:
                st.error(str(erro))
            else:
                _esquecer_lista()
                st.rerun()
        if e_aberto:
            _mostrar_talao(guardado)

    if not st.session_state.get(_CONFIRMAR):
        if st.button("Apagar os meus dados", key="conta_apagar_tudo", type="tertiary"):
            st.session_state[_CONFIRMAR] = True
            st.rerun()
        return
    quantos = "o teu talão guardado" if len(lista) == 1 else f"os teus {len(lista)} talões guardados"
    st.warning(f"Isto apaga {quantos}. Não dá para desfazer.")
    sim, nao = st.columns(2)
    if sim.button("Sim, apagar tudo", key="conta_apagar_tudo_sim", type="primary"):
        try:
            a.apagar_tudo()
        except ErroConta as erro:
            st.error(str(erro))
        else:
            for chave in (_TALOES, _ABERTO, _CONFIRMAR):
                st.session_state.pop(chave, None)
            st.rerun()
    if nao.button("Cancelar", key="conta_apagar_tudo_nao"):
        st.session_state[_CONFIRMAR] = False
        st.rerun()
