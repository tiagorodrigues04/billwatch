"""Uma versão falsa, em memória, das contas do Supabase (ui/conta.py), para os testes não precisarem de rede.

ServidorFalso faz de projeto Supabase: guarda as contas e a tabela taloes, e aplica as mesmas regras
que supabase/taloes.sql (cada pessoa só vê e só apaga os seus talões; a tabela só tem estas colunas).
Cada sessão da app tem o seu ArmazemFalso, ligado ao mesmo servidor.
"""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta

from ui.conta import MENSAGENS, ErroConta

COLUNAS_DA_TABELA = {"id", "user_id", "guardado_em", "total_mensal", "servicos"}


class ServidorFalso:
    def __init__(self, confirmar_email: bool = False):
        self.confirmar_email = confirmar_email      # como no Supabase: pedir para confirmar o email
        self.contas: dict[str, dict] = {}           # email -> {"id", "palavra_passe", "confirmado"}
        self.taloes: list[dict] = []
        self._ids = itertools.count(1)
        self._relogio = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)

    def novo_id(self) -> str:
        return f"id-{next(self._ids)}"

    def agora(self) -> str:
        self._relogio += timedelta(minutes=1)
        return self._relogio.isoformat()


class ArmazemFalso:
    def __init__(self, servidor: ServidorFalso):
        self.servidor = servidor
        self._email: str | None = None

    def _erro(self, codigo: str) -> ErroConta:
        return ErroConta(MENSAGENS[codigo])

    def _id(self) -> str:
        if self._email is None:
            raise ErroConta("Sem sessão iniciada.")
        return self.servidor.contas[self._email]["id"]

    def email(self) -> str | None:
        return self._email

    def criar_conta(self, email: str, palavra_passe: str) -> bool:
        if email in self.servidor.contas:
            raise self._erro("user_already_exists")
        self.servidor.contas[email] = {"id": self.servidor.novo_id(), "palavra_passe": palavra_passe,
                                       "confirmado": not self.servidor.confirmar_email}
        if self.servidor.confirmar_email:
            return False
        self._email = email
        return True

    def entrar(self, email: str, palavra_passe: str) -> None:
        conta = self.servidor.contas.get(email)
        if conta is None or conta["palavra_passe"] != palavra_passe:
            raise self._erro("invalid_credentials")
        if not conta["confirmado"]:
            raise self._erro("email_not_confirmed")
        self._email = email

    def sair(self) -> None:
        self._email = None

    def guardar(self, resumo: dict) -> None:
        linha = {"id": self.servidor.novo_id(), "user_id": self._id(), "guardado_em": self.servidor.agora(), **resumo}
        if set(linha) != COLUNAS_DA_TABELA:      # o PostgREST recusa colunas que a tabela não tem
            raise ErroConta("Coluna desconhecida.")
        self.servidor.taloes.append(linha)

    def listar(self) -> list[dict]:
        meus = [t for t in self.servidor.taloes if t["user_id"] == self._id()]
        return [{k: t[k] for k in ("id", "guardado_em", "total_mensal", "servicos")}
                for t in sorted(meus, key=lambda t: t["guardado_em"], reverse=True)]

    def apagar(self, talao_id: str) -> None:
        eu = self._id()
        self.servidor.taloes = [t for t in self.servidor.taloes if not (t["id"] == talao_id and t["user_id"] == eu)]

    def apagar_tudo(self) -> None:
        eu = self._id()
        self.servidor.taloes = [t for t in self.servidor.taloes if t["user_id"] != eu]
