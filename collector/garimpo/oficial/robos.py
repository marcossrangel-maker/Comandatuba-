"""Regras de ``robots.txt``: o coletor só lê, no site do leiloeiro, o que o site permite a robôs.

Vale o grupo do nosso agente (``GarimpoRural``) se houver; senão, o grupo ``*``. Dentro do grupo ganha
a regra de caminho mais longo e, no empate, a que permite, com ``*`` e ``$`` como nos buscadores.
Sem ``robots.txt`` (404), tudo é permitido. Se o site recusa até o ``robots.txt`` (403, tela de
verificação), o site inteiro é tratado como bloqueado nesta rodada: bloqueio se respeita.

Vale também para os documentos (edital, matrícula, laudo): há sites que publicam a página do lote
para robôs mas vedam o endereço onde guardam os PDFs. Nesses, o coletor só mostra o link.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlsplit

from ..rede import ErroDeRede

AGENTE = "GarimpoRural/1.0 (monitor pessoal de leiloes; consulta individual de baixo volume)"
NOME_DO_AGENTE = "garimporural"
_MAX_REGRAS = 2000


@dataclass
class Regras:
    """As regras de um site para o nosso agente."""

    permitir: list[str] = field(default_factory=list)
    proibir: list[str] = field(default_factory=list)
    bloqueado: bool = False          # o site recusou o próprio robots.txt
    motivo: str = ""

    def pode(self, url: str) -> bool:
        if self.bloqueado:
            return False
        partes = urlsplit(url)
        caminho = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
        melhor_proibe = max((len(r) for r in self.proibir if _casa(r, caminho)), default=-1)
        melhor_permite = max((len(r) for r in self.permitir if _casa(r, caminho)), default=-1)
        return melhor_permite >= melhor_proibe


def _casa(regra: str, caminho: str) -> bool:
    if not regra:
        return False
    ancorada = regra.endswith("$")
    padrao = ".*".join(re.escape(parte) for parte in regra.rstrip("$").split("*"))
    return re.match(padrao + ("$" if ancorada else ""), caminho) is not None


def interpretar(texto: str) -> Regras:
    """Lê um ``robots.txt``. Linhas que não entendemos são ignoradas."""
    grupos: dict[str, Regras] = {}
    agentes: list[str] = []
    lendo_agentes = False
    for linha in (texto or "").splitlines()[:20_000]:
        linha = linha.split("#", 1)[0].strip()
        if ":" not in linha:
            continue
        campo, valor = (p.strip() for p in linha.split(":", 1))
        campo = campo.lower()
        if campo == "user-agent":
            if not lendo_agentes:
                agentes = []
            agentes.append(valor.lower())
            lendo_agentes = True
            for a in agentes:
                grupos.setdefault(a, Regras())
            continue
        lendo_agentes = False
        if campo not in ("allow", "disallow") or not valor:
            continue  # "Disallow:" vazio libera tudo: é o mesmo que não ter a regra
        for a in agentes:
            regras = grupos[a]
            if len(regras.permitir) + len(regras.proibir) < _MAX_REGRAS:
                (regras.permitir if campo == "allow" else regras.proibir).append(valor)
    for nome, regras in grupos.items():
        if nome != "*" and nome in NOME_DO_AGENTE:
            return regras
    return grupos.get("*", Regras())


def _arquivo_inexistente(erro: ErroDeRede) -> bool:
    """Serviço de armazenamento de arquivos responde 403, em XML, quando o arquivo pedido não existe."""
    amostra = getattr(erro, "amostra", b"") or b""
    return erro.status == 403 and (b"<Code>AccessDenied</Code>" in amostra or b"<Code>NoSuchKey</Code>" in amostra)


class Porteiro:
    """Guarda as regras de cada site durante uma rodada (um pedido de ``robots.txt`` por site)."""

    def __init__(self, cliente: Any):
        self._cliente = cliente
        self._por_site: dict[str, Regras] = {}

    def regras(self, url: str) -> Regras:
        partes = urlsplit(url)
        site = f"{partes.scheme}://{partes.netloc.lower()}"
        if site not in self._por_site:
            self._por_site[site] = self._buscar(site)
        return self._por_site[site]

    def pode(self, url: str) -> bool:
        return self.regras(url).pode(url)

    def motivo(self, url: str) -> Optional[str]:
        """``None`` se pode buscar; senão ``"bloqueio"`` (site recusa robôs) ou ``"robots"`` (caminho vedado)."""
        regras = self.regras(url)
        if regras.bloqueado:
            return regras.motivo or "bloqueio"
        return None if regras.pode(url) else "robots"

    def _buscar(self, site: str) -> Regras:
        try:
            texto = self._cliente.get_texto(site + "/robots.txt")
        except ErroDeRede as erro:
            if erro.status in (404, 410) or _arquivo_inexistente(erro):
                return Regras()
            if erro.motivo in ("tempo_esgotado", "conexao"):
                return Regras(bloqueado=True, motivo="rede")
            return Regras(bloqueado=True, motivo="bloqueio")
        if texto.lstrip()[:1] == "<":  # página de erro no lugar do robots.txt: sem regras a seguir
            return Regras()
        return interpretar(texto)
