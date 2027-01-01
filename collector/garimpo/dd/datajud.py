"""Consulta de um processo, pelo número CNJ, na API Pública do DataJud (CNJ).

O que a base dá é metadado: classe, assunto, órgão julgador e a lista de movimentos (nome,
código e data). Não dá o teor das decisões, costuma atrasar e não devolve processos em
segredo de justiça. Por isso "não localizado" nunca é tratado como "não existe", e movimento
é só indício do que conferir nos autos.

Nada aqui lança exceção por causa de rede ou de resposta: tudo volta como :class:`Consulta`.
A chave de acesso NÃO fica no código: vem do parâmetro ou da variável de ambiente
``GARIMPO_DATAJUD_CHAVE``. Quando a chave está guardada como segredo de rede do ambiente, a variável
traz só o marcador :data:`CHAVE_PELA_REDE`: o pedido sai com ele e é a rede do ambiente que põe a chave
verdadeira no cabeçalho, sem que ela passe por este programa.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from ..modelo import BRT, iso
from ..rede import Cliente, ErroDeRede
from ..texto import cnj_valido, sem_acento
from .extrair import mascarar_documentos

__all__ = [
    "BASE",
    "VARIAVEL_DA_CHAVE",
    "CHAVE_PELA_REDE",
    "Consulta",
    "consultar_processo",
    "nao_consultada",
    "tribunal_do_numero",
    "data_do_datajud",
    "classificar_movimento",
    "CATEGORIAS_DE_ATENCAO",
]

BASE = "DataJud (CNJ)"
VARIAVEL_DA_CHAVE = "GARIMPO_DATAJUD_CHAVE"
#: Valor da variável quando a chave verdadeira é um segredo de rede do ambiente (não é chave, é só um marcador).
CHAVE_PELA_REDE = "segredo-de-rede"
ENDERECO = "https://api-publica.datajud.cnj.jus.br/api_publica_{alias}/_search"
MAX_MOVIMENTOS = 12

# (J, TR) dos tribunais cobertos
_TRIBUNAIS = {("8", "26"): "tjsp", ("4", "03"): "trf3", ("5", "02"): "trt2", ("5", "15"): "trt15", ("3", "00"): "stj"}

# nome primeiro: (categoria, rótulo, padrão sobre o nome sem acento)
_CATEGORIAS = (
    ("suspensao", "suspensão", r"\bsuspens|\bsobrestament|\bsobrestad"),
    ("impugnacao", "embargos ou impugnação", r"\bembargos\b(?!\s+de\s+declaracao)|\bimpugnac"),
    ("recurso", "recurso", r"\bagravo\b|\bapelacao\b|\brecurso\b"),
    ("acordo", "acordo ou transação", r"\bacordo\b|\btransacao\b"),
    ("pagamento", "remição ou pagamento", r"\bremicao\b|\bsatisfacao\b|\bpagamento\s+(?:integral|do\s+debito)\b|^pagamento\b"),
    ("desistencia", "desistência", r"\bdesistencia\b"),
    ("encerramento", "extinção ou arquivamento", r"\bextinc|\barquivamento\s+definitivo\b|\bbaixa\s+definitiva\b"),
    ("insolvencia", "recuperação judicial ou falência", r"\brecuperacao\s+judicial\b|\bfalencia\b"),
    ("arrematacao", "arrematação ou adjudicação", r"\barrematac|\badjudicac"),
    ("leilao", "leilão ou praça", r"\bleilao\b|\bhasta\s+publica\b|\bpraca\b"),
    ("constricao", "penhora ou avaliação", r"\bpenhora\b|\bavaliacao\b"),
)
# "levantamento da suspensão", "reativação": desfazem, não criam
_RE_DESFAZ = re.compile(r"\blevantament|\breativa|\bdessobrest|\bcessacao|\brevogac|\brevogad")
# reforço pelo código TPU quando o nome não diz nada (conferir: os tribunais preenchem de forma desigual)
_POR_CODIGO = {25: "suspensao", 314: "suspensao", 22: "encerramento", 246: "encerramento", 466: "acordo"}
_ROTULOS = {chave: rotulo for chave, rotulo, _ in _CATEGORIAS}

#: categorias de movimento que pedem conferência nos autos antes do lance
CATEGORIAS_DE_ATENCAO = frozenset({
    "suspensao", "impugnacao", "recurso", "acordo", "pagamento", "desistencia", "encerramento",
    "insolvencia", "arrematacao",
})


@dataclass
class Consulta:
    """Resultado de uma consulta. ``feita`` só é ``True`` quando a base respondeu por inteiro.

    ``localizado`` separa "respondeu e achou" de "respondeu e não achou"; ``segredo`` indica
    processo sigiloso (os dados são descartados).
    """

    feita: bool = False
    motivo: str = ""
    quando: Optional[str] = None
    numero: Optional[str] = None
    tribunal: Optional[str] = None
    localizado: bool = False
    segredo: bool = False
    classe: str = ""
    assuntos: list[str] = field(default_factory=list)
    orgao: str = ""
    grau: str = ""
    ultimo_movimento: Optional[str] = None  # data ISO do movimento mais recente
    movimentos: list[dict] = field(default_factory=list)  # {categoria, rotulo, nome, codigo, data, pelo_codigo}

    @property
    def resultado(self) -> str:
        """Resumo factual em texto corrido (vazio quando a consulta não foi feita)."""
        if not self.feita:
            return ""
        if self.segredo:
            return "O processo consta como sigiloso no DataJud. Os dados não foram usados."
        if not self.localizado:
            return ("Processo não localizado na base do DataJud. Pode ser segredo de justiça, processo antigo, "
                    "ainda não enviado pelo tribunal ou atraso de indexação: confira nos autos.")
        partes = []
        if self.classe:
            partes.append(f"Classe: {self.classe}")
        if self.assuntos:
            partes.append(f"Assunto: {', '.join(self.assuntos[:3])}")
        if self.orgao:
            partes.append(f"Órgão julgador: {self.orgao}")
        if self.ultimo_movimento:
            partes.append(f"Último movimento registrado em {_dia(self.ultimo_movimento)}")
        else:
            partes.append("A base não trouxe a data dos movimentos")
        if self.movimentos:
            itens = "; ".join(descrever_movimento(m) for m in self.movimentos[:6])
            partes.append(f"Movimentos a conferir: {itens}")
        else:
            partes.append("Nenhum movimento ligado a leilão, suspensão ou recurso foi reconhecido pelo nome")
        return ". ".join(p.rstrip(".") for p in partes) + "."

    def para_dict(self) -> dict:
        """Entrada de ``consultas`` do resultado da due diligence."""
        return {"base": BASE, "feita": self.feita, "quando": self.quando, "resultado": self.resultado,
                "motivo": self.motivo}


def nao_consultada(motivo: str, numero: Optional[str] = None) -> Consulta:
    return Consulta(feita=False, motivo=motivo, numero=numero)


def _dia(texto_iso: str) -> str:
    ano, mes, dia = texto_iso[:10].split("-")
    return f"{dia}/{mes}/{ano}"


def descrever_movimento(m: Mapping[str, Any]) -> str:
    """``"Suspensão do Processo" em 10/12/2026``."""
    quando = f" em {_dia(m['data'])}" if m.get("data") else " sem data"
    codigo = " (reconhecido pelo código)" if m.get("pelo_codigo") else ""
    return f"\"{m.get('nome') or m.get('rotulo')}\"{quando}{codigo}"


def tribunal_do_numero(numero: str) -> Optional[str]:
    """Sigla usada no endereço (``tjsp``, ``trf3``...) ou ``None`` se o tribunal não é coberto."""
    d = re.sub(r"\D", "", numero or "")
    if len(d) != 20:
        return None
    return _TRIBUNAIS.get((d[13], d[14:16]))


def data_do_datajud(bruto: Any) -> Optional[datetime]:
    """Aceita 14 dígitos (horário de Brasília), epoch em milissegundos ou ISO."""
    if bruto is None or isinstance(bruto, bool):
        return None
    s = str(bruto).strip()
    try:
        if re.fullmatch(r"\d{14}", s):
            dt = datetime.strptime(s, "%Y%m%d%H%M%S").replace(tzinfo=BRT)
        elif re.fullmatch(r"\d{13}", s):
            dt = datetime.fromtimestamp(int(s) / 1000, tz=timezone.utc)
        elif re.match(r"\d{4}-\d{2}-\d{2}", s):
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            return None
        dt = dt.astimezone(BRT)
    except (ValueError, OverflowError, OSError):
        return None
    return dt if 1900 <= dt.year <= 2200 else None


def _limpo(valor: Any, limite: int = 120) -> str:
    """Texto vindo da base: uma linha, sem travessão, sem documento pessoal, curto."""
    if not isinstance(valor, str):
        return ""
    texto = mascarar_documentos(" ".join(valor.split())).replace("\u2014", "-").replace('"', "'")
    return texto if len(texto) <= limite else texto[: limite - 3].rstrip() + "..."


def classificar_movimento(nome: str, codigo: Any = None) -> tuple[Optional[str], bool]:
    """``(categoria, reconhecido pelo código)``. O nome vem primeiro; o código é reforço."""
    n = sem_acento(nome or "")
    if _RE_DESFAZ.search(n):
        return None, False
    for categoria, _, padrao in _CATEGORIAS:
        if re.search(padrao, n):
            return categoria, False
    try:
        categoria = _POR_CODIGO.get(int(codigo))
    except (TypeError, ValueError):
        categoria = None
    return categoria, categoria is not None


def _inteiro(valor: Any) -> Optional[int]:
    texto = str(valor).strip()
    return int(texto) if re.fullmatch(r"\d{1,9}", texto) else None


def _movimentos(fontes: list[dict]) -> list[dict]:
    """Todos os movimentos dos documentos, do mais recente para o mais antigo, sem repetidos."""
    vistos: set[tuple] = set()
    saida = []
    for fonte in fontes:
        brutos = fonte.get("movimentos")
        for mov in brutos if isinstance(brutos, list) else []:
            if not isinstance(mov, dict):
                continue
            nacional = mov.get("movimentoNacional") if isinstance(mov.get("movimentoNacional"), dict) else {}
            nome = _limpo(mov.get("nome") or nacional.get("nome"))
            codigo = _inteiro(mov.get("codigo") if mov.get("codigo") is not None else nacional.get("codigo"))
            complementos = mov.get("complementosTabelados")
            detalhe = " ".join(
                _limpo(c.get("nome"), 60) for c in (complementos if isinstance(complementos, list) else [])
                if isinstance(c, dict)
            ).strip()
            quando = data_do_datajud(mov.get("dataHora"))
            data = iso(quando) if quando else None
            chave = (data, str(codigo), nome, detalhe)
            if chave in vistos:
                continue
            vistos.add(chave)
            saida.append({"nome": nome, "codigo": codigo, "data": data, "detalhe": detalhe})
    saida.sort(key=lambda m: (m["data"] is not None, m["data"] or "", m["nome"]), reverse=True)
    return saida


def _interpretar(corpo: Any, digitos: str, base: Consulta) -> Consulta:
    """Lê a resposta sem confiar na forma dela."""
    def falha(motivo: str) -> Consulta:
        base.feita, base.motivo = False, motivo
        return base

    if not isinstance(corpo, dict):
        return falha("resposta do DataJud em formato inesperado")
    shards = corpo.get("_shards")
    parcial = corpo.get("timed_out") is True or (
        isinstance(shards, dict) and isinstance(shards.get("failed"), int) and shards["failed"] > 0)
    hits = corpo.get("hits")
    lista = hits.get("hits") if isinstance(hits, dict) else None
    if not isinstance(lista, list):
        return falha("resposta do DataJud em formato inesperado")
    total = hits.get("total")
    total = total.get("value") if isinstance(total, dict) else total
    fontes = [h["_source"] for h in lista
              if isinstance(h, dict) and isinstance(h.get("_source"), dict) and h["_source"]]
    certas = [f for f in fontes if re.sub(r"\D", "", str(f.get("numeroProcesso") or "")) == digitos]

    if not certas:
        if parcial:
            return falha("o DataJud respondeu só em parte (sobrecarga): a falta de resultado não é conclusiva")
        if fontes:
            return falha("o DataJud devolveu um processo diferente do pedido; a resposta foi descartada")
        if lista or (isinstance(total, int) and total > 0):
            return falha("resposta do DataJud em formato inesperado")
        base.feita = True
        return base

    base.feita = base.localizado = True

    def sigilo(valor: Any) -> bool:
        if valor in (None, "", 0, "0"):
            return False
        return True  # qualquer outro valor, inclusive ilegível, é tratado como sigilo

    if any(sigilo(f.get("nivelSigilo")) for f in certas):
        base.segredo = True
        return base

    movimentos = _movimentos(certas)
    datas = [m["data"] for m in movimentos if m["data"]]
    base.ultimo_movimento = datas[0] if datas else None
    for m in movimentos:
        categoria, pelo_codigo = classificar_movimento(f"{m['nome']} {m['detalhe']}".strip(), m["codigo"])
        if categoria and len(base.movimentos) < MAX_MOVIMENTOS:
            base.movimentos.append({
                "categoria": categoria, "rotulo": _ROTULOS[categoria], "nome": m["nome"], "codigo": m["codigo"],
                "data": m["data"], "pelo_codigo": pelo_codigo,
            })

    def nome_de(valor: Any) -> str:
        return _limpo(valor.get("nome")) if isinstance(valor, dict) else ""

    for fonte in certas:
        base.classe = base.classe or nome_de(fonte.get("classe"))
        base.orgao = base.orgao or nome_de(fonte.get("orgaoJulgador"))
        base.grau = base.grau or _limpo(fonte.get("grau"), 10)
        assuntos = fonte.get("assuntos")
        for item in assuntos if isinstance(assuntos, list) else []:
            for assunto in item if isinstance(item, list) else [item]:  # há tribunais que aninham
                nome = nome_de(assunto)
                if nome and nome not in base.assuntos:
                    base.assuntos.append(nome)
    return base


def consultar_processo(
    numero_cnj: Optional[str],
    cliente: Cliente,
    *,
    chave: Optional[str] = None,
    agora: datetime,
) -> Consulta:
    """Consulta um processo. Nunca lança: o que deu errado vai em ``motivo``.

    Faz uma única chamada; quantas vezes o :class:`~garimpo.rede.Cliente` insiste é decisão de
    quem o criou (use ``tentativas=1`` para o DataJud, que é lento e de cota compartilhada).
    """
    digitos = re.sub(r"\D", "", numero_cnj or "")
    if not digitos:
        return nao_consultada("sem número de processo para consultar")
    if len(digitos) != 20 or not cnj_valido(digitos):
        return nao_consultada("número de processo inválido (formato ou dígito verificador não conferem)")
    formatado = f"{digitos[:7]}-{digitos[7:9]}.{digitos[9:13]}.{digitos[13]}.{digitos[14:16]}.{digitos[16:]}"
    tribunal = tribunal_do_numero(digitos)
    if tribunal is None:
        return nao_consultada("tribunal não coberto", formatado)
    chave = (chave if chave is not None else os.environ.get(VARIAVEL_DA_CHAVE, "")).strip()
    chave = re.sub(r"^apikey\s+", "", chave, flags=re.I)
    if not chave:
        return nao_consultada("chave do DataJud não configurada", formatado)
    if not (chave.isascii() and chave.isprintable()):
        return nao_consultada("a chave do DataJud tem caracteres inválidos", formatado)

    base = Consulta(numero=formatado, tribunal=tribunal, quando=iso(agora))
    try:
        corpo = cliente.post_json(
            ENDERECO.format(alias=tribunal),
            json={"query": {"match": {"numeroProcesso": digitos}}, "size": 10},
            headers={"Authorization": f"APIKey {chave}", "Content-Type": "application/json"},
        )
    except ErroDeRede as erro:
        base.motivo = _motivo_da_falha(erro, pela_rede=chave == CHAVE_PELA_REDE)
        return base
    except Exception as erro:  # a consulta é acessória: nada daqui pode derrubar a análise
        base.motivo = f"falha na consulta ({type(erro).__name__})"
        return base
    try:
        return _interpretar(corpo, digitos, base)
    except Exception as erro:  # resposta com tipos que ninguém previu
        return Consulta(numero=formatado, tribunal=tribunal, quando=base.quando,
                        motivo=f"resposta do DataJud em formato inesperado ({type(erro).__name__})")


def _motivo_da_falha(erro: ErroDeRede, *, pela_rede: bool = False) -> str:
    """Motivo curto, sem endereço nem chave."""
    if erro.motivo == "bloqueio_antibot":
        return "o DataJud bloqueou o acesso automatizado"
    if erro.status in (401, 403) and pela_rede:
        return (f"o DataJud recusou o acesso (HTTP {erro.status}): a chave ainda não foi salva como segredo de rede "
                "do ambiente, ou a chave salva não é mais a vigente")
    if erro.status in (401, 403):
        return f"o DataJud recusou a chave (HTTP {erro.status}): confira a chave vigente na wiki do CNJ"
    if erro.status == 429:
        return "limite de consultas do DataJud atingido (HTTP 429): tente mais tarde"
    if erro.motivo == "tempo_esgotado" or erro.status == 504:
        return "o DataJud não respondeu a tempo (sobrecarga)"
    if erro.motivo == "json_invalido":
        return "o DataJud devolveu uma resposta que não é JSON válido"
    if erro.motivo == "conexao":
        return "sem conexão com o DataJud"
    if erro.status is not None:
        return f"o DataJud respondeu com erro (HTTP {erro.status})"
    return "falha de rede na consulta ao DataJud"
