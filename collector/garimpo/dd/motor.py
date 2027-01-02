"""Motor da due diligence automática: junta anúncio, documentos e consulta no resultado do contrato.

O resultado é o da seção 4 de ``docs/due-diligence.md``. Três regras governam este módulo:

* texto jurídico vem sempre do catálogo, copiado sem alteração; aqui só se escrevem frases
  factuais ("O edital menciona..."). Do texto e das referências da regra, o achado leva o que
  vale para a modalidade da venda e, nas referências, para o ramo da Justiça do leilão judicial
  (estadual, do trabalho ou federal); o parágrafo do ramo (``notas_ramo``) vem depois do texto;
* o que não foi lido ou consultado aparece em ``documentos``, ``consultas`` e ``limites`` e
  impede o semáforo verde;
* na dúvida, o risco continua no resultado, marcado como "a confirmar".

Número de processo informado por quem pediu a análise (``processo_informado`` no pedido) só é
usado quando nem o anúncio nem os documentos trazem um, e o resultado diz de onde ele veio.

Nome de pessoa só sai em ``fatos["exequente"]`` e ``fatos["executado"]``.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Optional, TypedDict

from .. import enriquecer as _enr
from .. import piso as _piso
from ..modelo import BRT, SINAIS, Praca, de_iso, formatar_cnj, iso
from ..texto import cnj_valido
from .catalogo import (RAMOS, Catalogo, checklist_do_imovel, nota_do_ramo, referencias_para, regras_da_modalidade,
                       texto_da_venda)
from .custos import estimar_custos, itens_de_custo
from .datajud import BASE as BASE_DATAJUD
from .datajud import CATEGORIAS_DE_ATENCAO, Consulta, descrever_movimento, nao_consultada
from .extrair import (NOME_OMITIDO, VEGETACAO_QUE_LIMITA, Extracao, Leilao, _DESTE_PROCESSO, _INSTITUICAO, _RE_DESTE_PROCESSO,
                      _RE_ONUS_DE_PRAXE, _RE_VERIFICAR, _Texto, _numeros_cnj, _txt, extrair, mascarar_documentos)
from .pdf import DocumentoLido, ler_texto
from .recorte import Alvo, alvo_do_anuncio

__all__ = ["DocumentoEntrada", "analisar", "numero_do_processo", "MAX_BYTES_RESULTADO"]

VERSAO = 1
MAX_BYTES_RESULTADO = 200_000  # o banco aceita 256 KiB; o contrato pede 200 KB
MAX_EVIDENCIAS = 3

_GRAVIDADES = ("critico", "atencao", "info", "favoravel")
_TIPOS_DE_ENTRADA = ("edital", "matricula", "laudo", "certidao", "processo", "ccir", "car", "outro")
_ROTULOS = {
    "edital": "Edital", "matricula": "Matrícula", "laudo": "Laudo", "certidao": "Certidão",
    "processo": "Processo", "ccir": "CCIR", "car": "CAR", "outro": "Outro documento", "anuncio": "Anúncio",
}
_COM_ARTIGO = {
    "anuncio": "o anúncio", "edital": "o edital", "matricula": "a matrícula", "laudo": "o laudo",
    "outro": "outro documento",
}
_MODALIDADES = ("judicial", "extrajudicial", "venda_direta", "licitacao")

# quem prevalece: dados registrais (o registro manda) e dados do leilão (o edital manda)
_REGISTRAIS = ("matricula", "edital", "laudo", "outro", "anuncio")
_DO_LEILAO = ("edital", "outro", "laudo", "anuncio")
_PRECEDENCIA = {
    **{c: _REGISTRAIS for c in (
        "matricula", "cartorio", "area_ha", "car", "ccir", "cib", "georreferenciado", "fracao_pct")},
    **{c: _DO_LEILAO for c in (
        "processo", "vara", "comarca", "natureza", "exequente", "executado", "avaliacao", "avaliacao_data",
        "lance_minimo_pct", "comissao_pct", "parcelamento", "debitos", "ocupacao")},
}
# campos de "fatos", na ordem do contrato
_CAMPOS_DE_FATOS = (
    "processo", "processo_origem", "vara", "comarca", "exequente", "executado", "natureza", "matricula", "cartorio",
    "area_ha", "area_origem", "avaliacao", "avaliacao_data", "lance_minimo_pct", "comissao_pct", "parcelamento",
    "ocupacao", "onus", "debitos", "car", "ccir", "cib", "georreferenciado",
)
_NOME_DO_RAMO = {"estadual": "Justiça Estadual", "trabalho": "Justiça do Trabalho", "federal": "Justiça Federal"}
_NOME_DO_CAMPO = {
    "matricula": "matrícula", "cartorio": "cartório", "area_ha": "área", "avaliacao": "avaliação",
    "processo": "número do processo", "ocupacao": "ocupação", "car": "CAR", "ccir": "CCIR", "cib": "CIB",
    "parcelamento": "parcelamento", "lance_minimo_pct": "percentual do lance mínimo",
}

# o que o texto "menciona", por sinal
_MENCAO = {
    "fracao_ideal": "venda de parte ideal do imóvel",
    "direitos_possessorios": "venda de posse ou de direitos, e não da propriedade",
    "nua_propriedade": "nua-propriedade ou usufruto",
    "arrendamento": "arrendamento, parceria ou comodato",
    "ocupado": "imóvel ocupado",
    "sem_matricula": "falta de matrícula",
    "debitos_arrematante": "débitos por conta de quem arrematar",
    "passivo_ambiental": "embargo, autuação ou outra pendência ambiental",
    "sem_georreferenciamento": "falta de georreferenciamento ou providência a cargo do comprador",
    "indisponibilidade": "indisponibilidade de bens",
    "maior_area": "lote que é parte de uma área maior, ainda não desmembrada",
    "penhoras_multiplas": "outras penhoras, hipoteca ou outros credores",
    "recurso_pendente": "recurso, embargos ou ação pendente",
    "condominio_rural": "lote em condomínio ou loteamento de chácaras",
    "preco_vil_risco": "lance mínimo abaixo da metade da avaliação",
    "area_abaixo_fmp": "área abaixo da fração mínima de parcelamento",
}
# como o risco entra no título do parecer
_EM_POUCAS_PALAVRAS = {
    "fracao_ideal": "venda de fração ideal",
    "direitos_possessorios": "venda de posse ou direitos",
    "nua_propriedade": "usufruto de terceiro",
    "sem_matricula": "matrícula não identificada",
    "condominio_rural": "lote em condomínio rural",
    "area_abaixo_fmp": "área abaixo da fração mínima",
    "sem_georreferenciamento": "georreferenciamento pendente",
    "passivo_ambiental": "passivo ambiental",
    "vegetacao_nativa": "vegetação nativa em grande parte da área",
    "debitos_arrematante": "dívidas atribuídas ao arrematante",
    "indisponibilidade": "indisponibilidade de bens",
    "maior_area": "lote que é parte de área maior",
    "penhoras_multiplas": "outros gravames",
    "recurso_pendente": "ação ou recurso pendente",
    "preco_vil_risco": "lance abaixo da metade da avaliação",
    "ocupado": "imóvel ocupado",
    "arrendamento": "arrendamento",
    "extrajudicial_consolidacao": "leilão extrajudicial a conferir",
    "divergencia_matricula": "matrículas diferentes entre as fontes",
    "divergencia_processo": "processos diferentes entre as fontes",
    "datajud_movimentos": "movimentos do processo a conferir",
}


class DocumentoEntrada(TypedDict, total=False):
    tipo: str
    titulo: str
    url: Optional[str]
    lido: Optional[DocumentoLido]
    obs: str


@dataclass
class _Doc:
    tipo: str                 # como veio
    base: str                 # edital | matricula | laudo | outro
    rotulo: str
    url: Optional[str]
    obs: str
    paginas: int = 0
    lido: bool = False        # conta como lido
    parcial: bool = False
    varios_lotes: bool = False
    motivo: str = ""
    avisos: list[str] = field(default_factory=list)
    extracao: Optional[Extracao] = None


@dataclass
class _Sinal:
    origem: str               # anuncio | edital | matricula | laudo | outro | calculo
    certeza: str
    evidencias: list[dict]


@dataclass
class _Achado:
    ordem: int
    dados: dict


# --------------------------------------------------------------------------- #
# Formatação
# --------------------------------------------------------------------------- #

def _numero(valor: float, casas: int = 2) -> str:
    texto = f"{valor:,.{casas}f}".replace(",", "#").replace(".", ",").replace("#", ".")
    return texto.rstrip("0").rstrip(",") if "," in texto else texto


def _pct(valor: float) -> str:
    return _numero(valor) + "%"


def _reais(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "#").replace(".", ",").replace("#", ".")


def _ha(valor: float) -> str:
    return _numero(valor, 4 if valor < 1 else 2) + " ha"


def _dia(texto: str) -> str:
    ano, mes, dia = texto[:10].split("-")
    return f"{dia}/{mes}/{ano}"


PROCESSO_INFORMADO = "número do processo informado por quem pediu a análise; não consta do anúncio"
NAO_BAIXADO = "não foi possível baixar o documento desta vez"
COMO_ANEXAR = "Abra o link, baixe o arquivo e anexe ao pedido para que ele seja lido"


def motivo_de_download(razao: str) -> str:
    """Motivo do documento que não pôde ser baixado: o que houve e o que a pessoa pode fazer."""
    return f"{NAO_BAIXADO} ({razao}). {COMO_ANEXAR}"


def _linha_dos_nao_baixados(motivo: str, rotulos: list[str]) -> str:
    """Uma linha só para os documentos que deixaram de ser baixados pelo mesmo motivo."""
    if len(rotulos) == 1:
        return f"{rotulos[0]}: {motivo}."
    plural = (motivo.replace(NAO_BAIXADO, "não foi possível baixar os documentos desta vez")
              .replace(COMO_ANEXAR, "Abra cada link, baixe o arquivo e anexe ao pedido para que seja lido"))
    return f"{_lista(rotulos)}: {plural}."


def _lista(itens: list[str]) -> str:
    if len(itens) <= 1:
        return "".join(itens)
    return ", ".join(itens[:-1]) + " e " + itens[-1]


def _maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]


def _positivo(valor: Any) -> Optional[float]:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return float(valor) if 0 < valor < float("inf") else None


def _texto(valor: Any) -> str:
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def _https(url: Any) -> Optional[str]:
    if isinstance(url, str) and url.startswith("https://") and mascarar_documentos(url) == url:
        return url
    return None


def _sem_repetir(itens: Iterable) -> list:
    saida: list = []
    for item in itens:
        if item not in saida:
            saida.append(item)
    return saida


# --------------------------------------------------------------------------- #
# Documentos e anúncio
# --------------------------------------------------------------------------- #

def _leilao(imovel: dict, pedido: Optional[dict] = None, docs: Iterable[_Doc] = (),
            base: Optional[Leilao] = None) -> Leilao:
    """O processo, o exequente e o juízo do leilão: é o que permite dizer de quem é cada gravame lido.

    Vale a fonte de maior peso que trouxer número de processo: o anúncio, o pedido (se o anúncio não traz número),
    os editais e, por fim, os laudos. O número que só uma fonte de menor peso dá (o laudo de outra execução, um
    edital que diverge do anúncio) fica como duvidoso: não prova que o gravame é o do leilão nem que é de outro
    credor. Os números que o edital liga ao seu processo (principal, origem, apenso, numeração antiga) ficam
    como aparentados. O exequente e o juízo vêm do edital cujo processo é o do leilão.
    """
    certos = set(base.processos) if base else set()
    duvidosos = set(base.duvidosos) if base else set()
    parentes = set(base.parentes) if base else set()
    campos = {c: getattr(base, c) if base else "" for c in ("exequente", "vara", "comarca", "natureza")}
    do_anuncio = imovel.get("processo") if isinstance(imovel, dict) and isinstance(imovel.get("processo"), str) else None
    informado = _texto(pedido.get("processo_informado")) if isinstance(pedido, dict) else ""
    for bruto in (do_anuncio, None if do_anuncio and cnj_valido(do_anuncio) else informado):
        if bruto and cnj_valido(bruto):
            certos.add(formatar_cnj(bruto))
    lidos = [d for d in docs if d.lido and d.base in ("edital", "laudo")]
    ja_havia = bool(certos)
    for d in lidos:
        # "consta penhora nos autos nº X" no começo do texto dá o número de um gravame, e não o do documento
        numero = None if d.extracao.processo_de_gravame else d.extracao.fatos.get("processo")
        if numero and numero not in certos:
            (duvidosos if ja_havia else certos).add(numero)
    do_leilao = [d for d in lidos if d.extracao.fatos.get("processo") in certos or "processo" not in d.extracao.fatos]
    for d in do_leilao:
        parentes |= d.extracao.parentes
    editais = [d for d in lidos if d.base == "edital"]
    for d in [d for d in editais if d in do_leilao][:1] or editais[:1]:
        for campo in campos:
            campos[campo] = campos[campo] or _texto(d.extracao.fatos.get(campo))
    return Leilao(frozenset(certos), campos["exequente"], campos["vara"], campos["comarca"], campos["natureza"],
                  frozenset(duvidosos - certos), frozenset(parentes - certos))


def _ler_documentos(documentos: Iterable[DocumentoEntrada], alvo: Optional[Alvo] = None,
                    leilao: Optional[Leilao] = None) -> list[_Doc]:
    """Lê os documentos; ``alvo`` é o imóvel do anúncio, para separar o lote certo num edital de vários.

    O edital é lido antes do laudo, e os dois antes da matrícula e dos demais: o processo e o exequente que
    eles informam entram em ``leilao`` para a leitura dos seguintes. A lista sai na ordem de entrada.
    """
    docs: list[_Doc] = []
    quantos: dict[str, int] = {}
    fila: list[tuple[_Doc, Any]] = []
    for entrada in documentos or []:
        tipo = str(entrada.get("tipo") or "").strip().lower()
        tipo = tipo if tipo in _TIPOS_DE_ENTRADA else "outro"
        quantos[tipo] = quantos.get(tipo, 0) + 1
        # o título que veio de fora não é repetido: pode trazer nome de pessoa
        rotulo = _ROTULOS[tipo] + (f" {quantos[tipo]}" if quantos[tipo] > 1 else "")
        url = _https(entrada.get("url"))
        d = _Doc(tipo=tipo, base=tipo if tipo in ("edital", "matricula", "laudo") else "outro",
                 rotulo=rotulo, url=url, obs=_texto(entrada.get("obs")))
        docs.append(d)
        lido = entrada.get("lido")
        if lido is None:
            d.motivo = d.obs or "o documento não foi obtido"
            continue
        d.paginas = lido.total_paginas
        d.avisos = list(lido.avisos)
        if lido.erro:
            d.motivo = lido.erro
            continue
        if lido.digitalizado:
            d.motivo = "sem texto suficiente para a leitura automática (provável documento digitalizado)"
            continue
        fila.append((d, lido))
    leilao = leilao or Leilao()
    for bases in (("edital",), ("laudo",), ("matricula", "outro")):
        for d, lido in fila:
            if d.base not in bases:
                continue
            try:
                d.extracao = extrair(lido, d.base, titulo=d.rotulo, url=d.url, alvo=alvo, leilao=leilao)
            except Exception as erro:  # documento estranho não derruba a análise
                d.motivo = f"falha na leitura automática ({type(erro).__name__})"
                continue
            d.avisos += d.extracao.avisos
            if not d.extracao.reconhecido:
                d.motivo = (f"o texto não parece ser um documento do tipo informado "
                            f"({_ROTULOS[d.base].lower()}); os dados dele não foram usados")
                continue
            d.lido = True
            d.parcial = lido.parcial
            d.varios_lotes = d.extracao.incerto
        leilao = _leilao({}, None, [d for d, _ in fila if d.base in bases], leilao)
    return docs


def _texto_do_anuncio(imovel: dict) -> str:
    return "\n\n".join(t for t in (_texto(imovel.get("titulo")), _texto(imovel.get("descricao"))) if t)


def _ler_anuncio(imovel: dict, leilao: Optional[Leilao] = None) -> Optional[Extracao]:
    """O anúncio passa pelos mesmos extratores: dá trecho (sem nomes) aos sinais e diz de quem é cada gravame."""
    texto = _texto_do_anuncio(imovel)
    if not texto:
        return None
    try:
        return extrair(ler_texto(texto), "outro", titulo="Anúncio", url=_https(imovel.get("url")), leilao=leilao)
    except Exception:
        return None


def _evidencias(extracao: Optional[Extracao], lista: Iterable, anuncio: bool = False) -> list[dict]:
    saida = []
    for ev in lista:
        d = ev.para_dict()
        if anuncio:
            d["fonte"] = "Anúncio"
        saida.append(d)
    return saida


def _pracas_do_imovel(imovel: dict) -> list[Praca]:
    pracas = []
    for p in imovel.get("pracas") or []:
        if not isinstance(p, dict):
            continue
        data = p.get("data")
        try:
            de_iso(data)
        except (TypeError, ValueError):
            data = None
        pracas.append(Praca(n=p.get("n") if isinstance(p.get("n"), int) else 0, data=data,
                            lance_min=_positivo(p.get("lance_min"))))
    return pracas


def _fatos_do_anuncio(imovel: dict) -> dict:
    fatos: dict = {}
    for campo in ("matricula", "cartorio", "car", "ccir", "cib"):
        if _texto(imovel.get(campo)):
            fatos[campo] = _texto(imovel.get(campo))
    processo = formatar_cnj(imovel.get("processo") if isinstance(imovel.get("processo"), str) else None)
    if processo and cnj_valido(processo):
        fatos["processo"] = processo
    for campo in ("area_ha", "avaliacao"):
        if _positivo(imovel.get(campo)):
            fatos[campo] = _positivo(imovel.get(campo))
    if imovel.get("ocupacao") in ("ocupado", "desocupado"):
        fatos["ocupacao"] = imovel["ocupacao"]
    segunda = next((p for p in _pracas_do_imovel(imovel) if p.n == 2 and p.lance_min), None)
    if segunda and fatos.get("avaliacao"):
        pct = round(100 * segunda.lance_min / fatos["avaliacao"], 2)
        if 0 < pct < 100:
            fatos["lance_minimo_pct"] = pct
    if imovel.get("aceita_parcelamento") is True:
        fatos["parcelamento"] = "Admitido, segundo o anúncio."
    return fatos


# --------------------------------------------------------------------------- #
# Junção dos fatos
# --------------------------------------------------------------------------- #

@dataclass
class _Juncao:
    fatos: dict = field(default_factory=dict)
    origem: dict[str, str] = field(default_factory=dict)         # campo -> tipo da fonte escolhida
    evidencias: dict[str, list[dict]] = field(default_factory=dict)
    fontes: dict[str, list[tuple[str, Any, list[dict]]]] = field(default_factory=dict)  # todas as versões

    def versoes(self, campo: str) -> list[tuple[str, Any, list[dict]]]:
        return self.fontes.get(campo, [])


def _juntar(anuncio: dict, docs: list[_Doc]) -> _Juncao:
    j = _Juncao()
    for d in docs:
        if not d.lido:
            continue
        for campo, valor in d.extracao.fatos.items():
            if campo == "onus":
                continue
            evs = _evidencias(d.extracao, d.extracao.evidencias.get(campo, []))
            j.fontes.setdefault(campo, []).append((d.base, valor, evs))
    for campo, valor in anuncio.items():
        j.fontes.setdefault(campo, []).append(("anuncio", valor, []))

    for campo, versoes in j.fontes.items():
        ordem = _PRECEDENCIA.get(campo)
        if not ordem:
            continue
        validas = [v for v in versoes if v[0] in ordem]
        if not validas:
            continue
        origem, valor, evs = min(validas, key=lambda v: ordem.index(v[0]))
        j.fatos[campo], j.origem[campo], j.evidencias[campo] = valor, origem, evs

    # ocupação em conflito: fica a versão que pede cuidado
    ocupados = [v for v in j.versoes("ocupacao") if v[1] == "ocupado"]
    if ocupados and j.fatos.get("ocupacao") != "ocupado":
        origem, valor, evs = ocupados[0]
        j.fatos["ocupacao"], j.origem["ocupacao"], j.evidencias["ocupacao"] = valor, origem, evs
    if "area_ha" in j.fatos:
        j.fatos["area_origem"] = j.origem["area_ha"]
    # a data tem de ser a da avaliação escolhida
    if "avaliacao_data" in j.fatos and j.origem.get("avaliacao_data") != j.origem.get("avaliacao"):
        iguais = [v for v in j.versoes("avaliacao") if v[0] == j.origem["avaliacao_data"]]
        if not iguais or abs(iguais[0][1] - j.fatos.get("avaliacao", 0)) > 0.01:
            del j.fatos["avaliacao_data"]
    return j


def _onus(docs: list[_Doc], j: _Juncao) -> None:
    """A lista de ônus da matrícula prevalece; sem ela, a do edital ou do laudo."""
    for base in _REGISTRAIS[:-1]:
        frases: list[str] = []
        evidencias: list[dict] = []
        for d in docs:
            if d.lido and d.base == base and d.extracao.fatos.get("onus"):
                frases += d.extracao.fatos["onus"]
                evidencias += _evidencias(d.extracao, d.extracao.evidencias.get("onus", []))
        if frases:
            j.fatos["onus"], j.origem["onus"] = _sem_repetir(frases), base
            j.evidencias["onus"] = _sem_repetir(evidencias)
            return


def _processo_do_pedido(imovel: dict, j: _Juncao, pedido: Optional[dict]) -> list[str]:
    """Usa ``processo_informado`` do pedido só quando o anúncio e os documentos não trazem número.

    Quando usa, o número entra em ``j.fatos`` com a origem declarada. Devolve as frases para ``limites``.
    """
    bruto = pedido.get("processo_informado") if isinstance(pedido, dict) else None
    if not _texto(bruto):
        return []
    informado = formatar_cnj(_texto(bruto)) if cnj_valido(_texto(bruto)) else None
    if not informado:
        # o que foi digitado não é repetido: pode ser outra coisa, até um documento pessoal
        return ["O número de processo informado por quem pediu a análise foi ignorado: está fora do formato "
                "NNNNNNN-DD.AAAA.J.TR.OOOO ou tem algum dígito errado."]
    do_anuncio = _texto(imovel.get("processo"))
    existente = j.fatos.get("processo") or formatar_cnj(do_anuncio)
    if existente == informado:
        return []
    if existente or do_anuncio:
        fonte = _COM_ARTIGO[j.origem.get("processo", "anuncio")]
        return [f"O número de processo informado por quem pediu a análise ({informado}) foi ignorado: "
                f"{fonte} traz outro{f' ({existente})' if existente else ''}, que prevalece."]
    j.fatos["processo"], j.origem["processo"] = informado, "pedido"
    j.fatos["processo_origem"] = PROCESSO_INFORMADO
    return [f"Processo {informado}: {PROCESSO_INFORMADO}. Confira no edital se é mesmo o deste leilão."]


def numero_do_processo(imovel: dict, documentos: Iterable[DocumentoEntrada],
                       pedido: Optional[dict] = None) -> Optional[str]:
    """Número a consultar no DataJud: o do edital, senão o do laudo ou o do anúncio.

    Sem nenhum deles, o ``processo_informado`` do pedido, se for um número válido.
    """
    j = _juntar(_fatos_do_anuncio(imovel), _ler_documentos(documentos, alvo_do_anuncio(imovel)))
    _processo_do_pedido(imovel, j, pedido)
    return j.fatos.get("processo")


def _modalidade(imovel: dict, j: _Juncao) -> tuple[str, bool]:
    """``(modalidade, inferida do edital)``."""
    declarada = imovel.get("modalidade")
    if declarada in _MODALIDADES:
        return declarada, False
    natureza = str(j.fatos.get("natureza") or "")
    if "extrajudicial)" in natureza:
        return "extrajudicial", True
    if j.origem.get("vara") in ("edital", "outro"):
        return "judicial", True
    return "outro", False


def _ramo(imovel: dict, j: _Juncao, modalidade: str) -> tuple[Optional[str], Optional[str]]:
    """``(ramo, tribunal)`` do leilão judicial: o campo ``ramo`` do anúncio ou, sem ele, o número CNJ.

    Fora do leilão judicial, ou sem indício seguro, ``(None, None)``: quem lê mostra tudo.
    """
    if modalidade != "judicial":
        return None, None
    pelo_numero = _enr.justica_do_leilao(j.fatos.get("processo") or imovel.get("processo"), None)
    ramo = imovel.get("ramo")
    if ramo not in RAMOS:
        return pelo_numero
    tribunal = _texto(imovel.get("tribunal")) or (pelo_numero[1] if pelo_numero[0] == ramo else None)
    return ramo, tribunal or None


# --------------------------------------------------------------------------- #
# Sinais
# --------------------------------------------------------------------------- #

# texto que parou no meio: "leia mais", pontuação de quem continua, palavra de ligação, ato sem número
_RE_TEXTO_CORTADO = re.compile(
    r"(?:(?i:leia|ver|veja|saiba)\s+mais\W*|[,;:(/\-\u2013\u2014]|(?<!\w)[aeo]s?|"
    r"(?<!\w)(?i:d[aeo]s?|n[ao]s?|em|com|por|pel[ao]s?|para|que|ou|r|av|n[\u00ba\u00b0o.]*)\.?)\s*$")
# a fonte pode cortar a descrição e emendar outra frase depois: reticências contam em qualquer lugar
_RE_RETICENCIAS = re.compile(r"(?<!\.)\.{3}(?!\.)|\u2026")
_RE_EMENDA_DA_FONTE = re.compile(r"\balertas?\s+da\s+fonte\s*:", re.IGNORECASE)

# gravame ou constrição: cada menção precisa da prova de que é a do próprio processo
_RE_CONSTRICAO = re.compile(
    r"\barrest(?:os?|ad[oa]s?)\b|\bsequestr(?:os?|ad[oa]s?)\b(?!\s+de\s+carbono)|"
    r"(?<!pena de )\bbloqueios?\b(?!\s+(?:(?:d[aeo]s?|n[ao]s?|ao)\s+)?(?:estrad|acess|via\b|rua|porteira|passage|"
    r"cadastr|usuari|login|conta|senha|lance|participa|licitant|arrematant|sinal))|"
    r"\bprotestos?\s+contra\s+(?:a\s+)?alienac|\bcauc(?:ao|oes)\s+(?:locatici|rea(?:l|is)\b|hipotecari|averbad|registrad)|"
    r"\bcedulas?\s+(?:de\s+(?:credito\s+(?:rural|industrial|comercial)|produto)|rura(?:l|is)|hipotecari|pignoratici)|"
    r"\bpenhor(?:es)?\s+(?:rura(?:l|is)|agricola|pecuario|cedular|industrial|mercantil)")
_RE_GRAVAME = re.compile(
    r"\bpenhor(?:as?|ad[oa]s?)\b|\bhipotec(?:as?|ad[oa]s?)\b|\baverbac(?:ao|oes)\s+premonitorias?\b|"
    r"\baverbac(?:ao|oes)\s+d[ae]\s+(?:acao|execucao)\b|\b(?:ac(?:ao|oes)|execuc(?:ao|oes))\s+(?:\w+\s+){0,2}averbadas?\b|"
    r"\b(?:ajuizamento|existencia)\s+d[ae]\s+(?:acao|execucao)\b")
_RE_OUTROS_CREDORES = re.compile(
    r"\b(?:outr[oa]s?|divers[oa]s|vari[oa]s|demais|multipl[oa]s|terceir[oa]s|inumer[oa]s)\s+credor(?:es|as?)?\b|"
    r"\bcredor(?:es|as)\s+(?:divers[oa]s|habilitad[oa]s|concorrentes)\b|"
    r"\b(?:pluralidade|multiplicidade|concurso)\s+(?:\w+\s+){0,3}credores\b|"
    r"\bcreditos?\s+(?:\w+\s+){0,3}habilitad[oa]s?\b|\bhabilitac(?:ao|oes)\s+d[eo]s?\s+creditos?\b|"
    r"\b(?:outr[oa]s?|demais|divers[oa]s|vari[oa]s)\s+(?:onus|gravames?|constric(?:ao|oes))\b")
# "o imóvel penhorado" e "os ônus" servem para qualquer coisa: só contam com a marca de outro credor
_RE_GENERICO = re.compile(r"\bpenhorad[oa]s?\b|\bonus\b|\bgravames?\b|\bconstric(?:ao|oes)\b")

# verbo que afirma a existência; "havendo" no meio da frase afirma, e no começo dela é condição
_AFIRMA = r"(?:ha|havia|constam?|existem?|pesam?|recaem|recai|possui|havendo|foi|foram|esta|estao)"
_RE_AFIRMADO_ANTES = re.compile(rf"\b(?:{_AFIRMA}|averbad[oa]s?|registrad[oa]s?)\s+(?:(?!com\b)[^\s.;:,]+\s+){{0,4}}$")
_RE_HIPOTESE_ANTES = re.compile(
    r"(?:\b(?:eventua\w+|possive(?:l|is)|porventura|na\s+hipotese\s+de|em\s+caso\s+de|se\s+houver|se\s+existir\w*|"
    r"quando\s+(?:houver|existir)\w*|pode(?:ra|rao|m)?\s+(?:haver|existir)|"
    r"(?<!no )(?<!neste )(?<!nesse )(?<!todo )caso)\b|(?:^|:)\W*havendo\b)"
    rf"(?:(?!\b{_AFIRMA}\b)[^.;:]){{0,80}}$")
# só a negação colada: "não houve baixa do arresto" afirma o arresto
_RE_NEGADO_JUNTO = re.compile(
    r"\b(?:nao\s+(?:ha|consta\w*|existe\w*|possui)|sem|inexiste\w*|livres?\s+de)\s*,?\s*"
    r"(?:(?:quaisquer|qualquer|nenhum\w*|registros?\s+de|averbac(?:ao|oes)\s+de|outr[oa]s?|demais|credores|penhoras?|"
    r"hipotecas?|onus|gravames?|arrestos?|sequestros?|bloqueios?|n[ao]\s+(?:matricula|imovel)|sobre\s+o\s+imovel|"
    r"ou|nem|e|de)\s*,?\s*)*$")
# cláusula de praxe: baixa, intimação e pagamento, antes ou depois da menção
_RE_PRAXE_ANTES = re.compile(
    r"\b(?:baixas?|cancelamentos?|levantamentos?|desoneracao|extincao|liberacao)\s+(?:e\s+(?:[ao]s?\s+)?\w+\s+)?"
    rf"(?:d[aeo]s?\b|(?=penhor|hipotec|onus|$))(?:(?!\b{_AFIRMA}\b)[^.;:]){{0,80}}$|"
    r"\bser(?:a|ao)\s+(?:baixad|cancelad|levantad)[oa]s?\s+(?:[ao]s?\s+)?$|"
    r"\b(?:intimac(?:ao|oes)|cientificac(?:ao|oes)|pagamento|rateio|ordem\s+de\s+preferencia)\s+(?:d[aeo]s?|aos?)\b"
    rf"(?:(?!\b{_AFIRMA}\b)[^.;:,]|,\s*(?:d[aeo]s?|aos?|e)\b){{0,80}}$")
_RE_SEM_BAIXA = re.compile(
    r"\b(?:nao\s+\w+|sem|aguarda\w*|falta\w*|pendentes?\s+de)\s+(?:a\s+)?(?:baixa|cancelamento|levantamento)\b|"
    r"\b(?:baixa|cancelamento|levantamento)\b[^.;:,]{0,40}\bpendente")
_RE_PRAXE_DEPOIS = re.compile(
    r"(?:(?!\b(?:averbad|registrad|inscrit|constante|existente))[^.;:]){0,60}?(?:\bser(?:a|ao)\s+(?:\w+\s+)?"
    r"(?:baixad|cancelad|levantad|extint|liberad|intimad|cientificad|pag[oa]s?\b|quitad|sub-?\s?rogad)|"
    r"\bsub-?\s?rog|\bextingu|\b(?:por\s+conta|a\s+cargo|responsabilidade)\s+d[oe]\s+(?:arrematante|adquirente|comprador))")

# marca de outro credor: "em favor de", outro processo, "Exequente: X" ou a entidade logo depois do gravame
_RE_EM_FAVOR_DE_OUTRO = re.compile(
    r"\b(?:em|a)\s+favor\s+d[aeo]s?\s+(?!arrematant|adquirent|comprador|licitant)|\bexequentes?\s*:|"
    r"\boutr[oa]s?\s+(?:processos?|autos|ac(?:ao|oes)|execuc(?:ao|oes)|varas?|juizos?|feitos?)\b")
_CREDOR = (
    r"(?:trabalhista|fiscal\b|previdenciari|(?:d[aeo]s?|pel[ao]s?|n[ao]s?|ao?s?|perante\s+[ao]|junto\s+[ao]s?)\s+(?:"
    r"\d+\s*[a\u00aao\u00ba\u00b0]?\.?\s+vara|vara\b|justica|juizo\s+d[ae]\s+(?:\d|outr)|uniao\b|"
    r"fazenda\s+(?:publica|nacional|estadual|municipal|federal|d[oe]\s+(?:estado|municipio))|estado\s+de|"
    r"(?<!no )municipio|prefeitura|inss\b|receita|instituto|procuradoria|banco|caixa|cooperativa|condominio|terceir))")
_RE_CREDOR_JUNTO = re.compile(
    r"\s*,?\s*(?:(?:averbad|registrad|inscrit|promovid|requerid|movid|ajuizad|decretad|determinad|deferid|oriund|"
    rf"proveniente)\w*\s+)?{_CREDOR}")
_RE_MAIS_UM_CREDOR = re.compile(rf"(?:\be|\balem|\bcomo)\s+(?:(?:tambem|ainda|a|as)\s+)?{_CREDOR}")
# a fórmula "destes autos" que qualifica outra coisa: crédito que prefere, credor habilitado ou intimado
_RE_NAO_QUALIFICA = re.compile(r"\b(?:nao|nem|prefer\w+|habilitad\w+|intimad\w+|cientificad\w+|concorr\w+|alhei\w+)\b")
_RE_LIGA_AO_PROCESSO = re.compile(
    r"\bexeque?n[dt]|\b(?:referente|relativ[oa]|expedid[oa]|oriund[oa]|extraid[oa]|decorrente|proveniente|determinad[oa]|"
    r"deferid[oa]|objeto|executad[oa])\b")
_RE_PROCESSO_COM_NUMERO = re.compile(
    r"\b(?:processos?|proc|autos|ac(?:ao|oes)|execuc(?:ao|oes)|feitos?|reclamac(?:ao|oes))\b(?:\s+[a-z]+){0,3}?\.?\s*"
    r"(?:n[\u00ba\u00b0o.]*s?\s*)?:?\s*\d[\d.\-/]{3,}|\b(?:processo|autos)\s+n")

# ato citado: "R.1", "AV-02/12.345", "averbação nº 3", "Registro 3"; "Av. 9 de Julho" é endereço
_MES = r"(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
_RE_ATO_CITADO = re.compile(
    r"(?<![a-z0-9])(?:(?P<t>r|av)\s*(?:n[\u00bao.]*\s*)?[.\-/]?\s*0*(?P<n>\d{1,3})(?!\d)|"
    r"(?P<t2>registros?|averbac(?:ao|oes))\s+(?:(?:de\s+|sob\s+(?:os?\s+)?)?(?:numeros?|n[\u00ba\u00b0o.]*s?\.?)\s*)?"
    rf"0*(?P<n2>\d{{1,2}})(?!\d|\.\d|/\d{{1,2}}/|\s*[\u00ba\u00aa\u00b0]|\s+de\s+{_MES}))(?![a-z])"
    rf"(?!\s+de\s+{_MES}\b(?!\s+de\s+\d{{4}}))")
# "AV.2, 5 e 7": números que continuam a enumeração de atos
_RE_MAIS_ATOS = re.compile(r"(?:\s*(?:,|\be\b|\ba\b)\s*0*\d{1,3}(?=\s*(?:[-:;)]|,(?!\d)|\.(?!\d)|e\s+\d|$)))+")
_RE_ENTRE_ATOS = re.compile(r"\s*(?:,|/|\be\b|\ba\b|,\s*e\b)?\s*")
# entre o número do ato e o nome do gravame (ou o contrário) só cabem a matrícula, a data e palavras de ligação
_RE_LIGACAO = re.compile(
    r"(?:[^a-z;]|\b(?:d[aeo]s?|n[ao]s?|em|m|mat|matricula|data|dia|averbacao|averbad[ao]s?|registro|registrad[ao]s?|"
    rf"ato|auto|termo|sob|n|conforme|objeto|pel[ao]|foi|consta|a|o|{_MES})\b)*$")
# "penhora destes autos (averbação 2)", "..., averbada na Av.2": o ato é o do gravame que acabou de ser citado
_RE_LIGADO_AO_ANTERIOR = re.compile(
    r"(?:\(|\b(?:n[ao]|pel[ao]|sob|conforme|objeto\s+d[ao]|averbad[oa]|registrad[oa])\s+(?:[ao]\s+)?)$")


def _texto_cortado(descricao: Any) -> bool:
    """A descrição parou no meio, ou tem o tamanho exato em que a base corta?"""
    bruto = descricao.strip() if isinstance(descricao, str) else ""
    if _enr.DESCRICAO_MAX - 10 <= len(bruto) <= _enr.DESCRICAO_MAX or _RE_RETICENCIAS.search(bruto):
        return True
    trechos = [t.strip() for t in _RE_EMENDA_DA_FONTE.split(bruto)]
    return any(t.rfind("(") > t.rfind(")") or _RE_TEXTO_CORTADO.search(t) for t in trechos if t)


def _na_ponta_do_corte(descricao: Any, evidencias: list[dict]) -> bool:
    """O anúncio foi cortado bem na frase das evidências? A ressalva que viria depois ("salvo os anteriores") sumiu."""
    if not evidencias or not _texto_cortado(descricao):
        return False
    ponta = re.sub(r"\W+", "", descricao)[-20:]
    return all(re.sub(r"\W+", "", str(e.get("trecho") or "")).endswith(ponta) for e in evidencias)


def _do_processo(mencao: str, janela: str, processo: Optional[str]) -> bool:
    """O texto depois da menção prova que o gravame é o do próprio processo do leilão?

    O número do processo decide. Sem ele, vale a fórmula ("exequente da presente ação", "destes
    autos"), desde que qualifique o gravame, e não outro credor citado ao lado.
    """
    numeros = {n for _, _, n in _numeros_cnj(janela)}
    if numeros:
        return bool(processo) and numeros == {processo} and not _RE_MAIS_UM_CREDOR.search(janela)
    if re.search(r"\boutr[oa]s?\b|\bexequentes?\s*:", janela) or _RE_PROCESSO_COM_NUMERO.search(janela):
        return False
    m = _RE_DESTE_PROCESSO.search(janela)
    if not m or _RE_NAO_QUALIFICA.search(janela[:m.start()]) or _RE_MAIS_UM_CREDOR.search(janela, m.end()):
        return False
    # "em favor do Banco X, nos presentes autos": falta dizer que o credor é o exequente ou o que liga os dois
    if mencao.startswith("hipotec") or _RE_EM_FAVOR_DE_OUTRO.search(janela[:m.start()]):
        return bool(_RE_LIGA_AO_PROCESSO.search(janela[:m.end()]))
    return True


def _ressalvado(frase: str, ini: int, fim: int) -> bool:
    """A menção está negada ou é só hipótese?"""
    depois = frase[fim:]
    return bool(_RE_NEGADO_JUNTO.search(frase[:ini]) or _RE_HIPOTESE_ANTES.search(frase[:ini])
                or _enr._RE_HIPOTESE_DEPOIS.match(depois)
                or (_enr._RE_NEGADO_DEPOIS.match(depois)
                    and not re.match(r"[^.;,]{0,60}\b(?:baix|cancel|levant|quita)", depois)))


def _de_praxe(frase: str, ini: int, fim: int, mencao: str) -> bool:
    """Cláusula que fala do gravame em geral (baixa, intimação, pagamento) e não afirma que ele existe?"""
    antes, depois = frase[:ini], frase[fim:]
    if _RE_AFIRMADO_ANTES.search(antes) or _RE_SEM_BAIXA.search(frase):
        return False
    if _RE_PRAXE_ANTES.search(antes) or _enr._RE_PENHORA_PECA.search(antes) or _RE_VERIFICAR.search(antes):
        return True
    # parcelamento e caução só explicam o gravame que garante o saldo
    if any(m.start() < ini and (not re.match(r"parcel|prestac|cauc", m.group(0)) or "garant" in antes)
           for m in _RE_ONUS_DE_PRAXE.finditer(frase)):
        return True
    # "o arresto será baixado" fala de um arresto que existe
    singular = _RE_CONSTRICAO.match(mencao) and not mencao.endswith("s")
    return not singular and bool(_RE_PRAXE_DEPOIS.match(depois))


def _gravame_sem_dono(frase: str, processo: Optional[str]) -> Optional[int]:
    """Posição do primeiro gravame da frase sem prova de que é o do próprio processo."""
    mencoes = sorted((m for p in (_RE_GRAVAME, _RE_CONSTRICAO, _RE_GENERICO) for m in p.finditer(frase)),
                     key=lambda m: (m.start(), -m.end()))
    mencoes = [m for i, m in enumerate(mencoes) if not i or m.start() >= mencoes[i - 1].end()]
    for i, m in enumerate(mencoes):
        texto, generico = m.group(0), bool(_RE_GENERICO.fullmatch(m.group(0)))
        proxima = mencoes[i + 1].start() if i + 1 < len(mencoes) else len(frase)
        janela = frase[m.end():min(proxima, m.end() + 140)]
        if _ressalvado(frase, m.start(), m.end()) or _do_processo(texto, janela, processo):
            continue
        alheio = (_RE_EM_FAVOR_DE_OUTRO.search(janela) or _RE_CREDOR_JUNTO.match(janela)
                  or {n for _, _, n in _numeros_cnj(janela)} - {processo} or _RE_PROCESSO_COM_NUMERO.search(janela))
        if alheio:
            return m.start()
        if generico:
            if re.search(r"\b(?:tambem|ainda|igualmente)\b[\s,]*(?:\w+\s+)?$", frase[:m.start()]):
                return m.start()
            continue
        if i + 1 < len(mencoes) and not _RE_GENERICO.fullmatch(mencoes[i + 1].group(0)):
            # "penhora e hipoteca destes autos", "Penhoras: AV.2 - PENHORA ...": quem responde é a menção seguinte
            vao = frase[m.end():proxima]
            if re.fullmatch(r"\s*(?:,|/|e|ou|e/ou)\s*", vao) or (
                    ":" in vao and _RE_LIGACAO.match(_RE_ATO_CITADO.sub(" ", vao))):
                continue
        if not _de_praxe(frase, m.start(), m.end(), texto):
            return m.start()
    return None


def _ref_citada(m: re.Match[str]) -> str:
    return ("R." if (m.group("t") or m.group("t2")).startswith("r") else "Av.") + (m.group("n") or m.group("n2"))


def _ato_sem_dono(frase: str, lidos: set[str], processo: Optional[str]) -> Optional[str]:
    """Primeiro ato numerado da frase que não é, com segurança, um gravame do próprio processo."""
    grupos: list[tuple[int, int, list[str]]] = []  # "AV.2, AV.5 e 7 - PENHORA": um grupo só
    for m in _RE_ATO_CITADO.finditer(frase):
        mais = _RE_MAIS_ATOS.match(frase, m.end())
        refs = [_ref_citada(m)]
        refs += [refs[0].split(".")[0] + "." + str(int(n)) for n in re.findall(r"\d+", mais.group(0) if mais else "")]
        fim = mais.end() if mais else m.end()
        if grupos and _RE_ENTRE_ATOS.fullmatch(frase, grupos[-1][1], m.start()):
            grupos[-1] = (grupos[-1][0], fim, grupos[-1][2] + refs)
        else:
            grupos.append((m.start(), fim, refs))
    for i, (ini, fim, refs) in enumerate(grupos):
        proximo = grupos[i + 1][0] if i + 1 < len(grupos) else len(frase)
        antes = frase[grupos[i - 1][1] if i else 0:ini]
        depois = _RE_GRAVAME.search(frase, fim, proximo)
        if depois and not _RE_LIGACAO.match(frase[fim:depois.start()]):
            depois = None
        citado = None if depois else next(reversed(list(_RE_GRAVAME.finditer(antes))), None)
        if citado and _RE_LIGADO_AO_ANTERIOR.search(antes) and _do_processo(citado.group(0), antes[citado.end():], processo):
            continue
        if citado and not _RE_LIGACAO.match(antes[citado.end():]):
            citado = None
        if depois or citado:
            inicio = depois.end() if depois else ini - len(antes) + citado.end()
            if _do_processo((depois or citado).group(0), frase[inicio:min(proximo, inicio + 140)], processo):
                continue
        # "penhora destes autos, AV.3 - protesto": o ato abre outro assunto, ainda que a leitura o ligue à penhora
        abre = not depois and not citado and (re.match(r"\s*(?:/[\d.\s]+)?[-:]", frase[fim:])
                                              or re.search(r"(?:[,:;]|\be)\s*$", antes))
        fora = [ref for ref in refs if abre or ref not in lidos]
        if fora:
            return fora[0]
    return None


def _duvida_sobre_outros_credores(imovel: dict, extracao: Extracao, processo: Optional[str] = None,
                                  documento_inteiro: bool = False) -> tuple[str, list[dict]]:
    """O que impede concluir que o anúncio só cita gravames do próprio processo; vazio se nada impede.

    Só é chamada quando todos os ônus lidos são do processo. A lista de ônus não conhece todo tipo de
    gravame, junta a menção solta ao ato já lido, e a base pode guardar o texto cortado: por isso cada
    menção é conferida no texto e, sem prova de que é do processo, mantém o sinal. O corte do texto deixa
    de pesar quando o edital ou a matrícula foi lido por inteiro e só mostra gravames do processo
    (``documento_inteiro``): o que o anúncio cortou está lá.
    """
    t = _Texto(ler_texto(_texto_do_anuncio(imovel)), "Anúncio", _https(imovel.get("url")))
    processo = processo or extracao.fatos.get("processo")
    lidos = {ref for o in extracao.fatos.get("onus") or [] for ref in re.findall(r"\b(?:R|Av)\.\d+", o)}
    for frase in t.frases:
        def trecho(pos: int) -> list[dict]:
            return [{**t.evidencia_da_frase(frase, pos).para_dict(), "fonte": "Anúncio"}]

        ato = _ato_sem_dono(frase.n, lidos, processo)
        if ato:
            return f"O anúncio cita o ato {ato}, que a leitura não identificou como gravame do próprio processo.", \
                trecho(0)
        posicao = _gravame_sem_dono(frase.n, processo)
        if posicao is not None:
            return "O anúncio cita gravame ou constrição sem deixar claro que é do próprio processo.", trecho(posicao)
        for m in _RE_OUTROS_CREDORES.finditer(frase.n):
            if not (_ressalvado(frase.n, m.start(), m.end()) or _de_praxe(frase.n, m.start(), m.end(), m.group(0))):
                return "O anúncio tem trecho sobre outros credores ou outros ônus.", trecho(m.start())
    if _texto_cortado(imovel.get("descricao")) and not documento_inteiro:
        return ("O texto disponível do anúncio está cortado e pode não mostrar todos os gravames.",
                _evidencias(extracao, extracao.evidencias.get("onus", []), anuncio=True))
    return "", []


def _so_onus_do_processo(extracao: Optional[Extracao]) -> bool:
    """Os ônus lidos no texto são só os do próprio processo, e a leitura não viu outros credores?"""
    if extracao is None or "penhoras_multiplas" in extracao.sinais:
        return False
    onus = extracao.fatos.get("onus") or []
    return bool(onus) and all(any(d in o for d in _DESTE_PROCESSO) for o in onus)


def _sinais(imovel: dict, docs: list[_Doc], anuncio: Optional[Extracao], j: _Juncao,
            modalidade: str) -> tuple[dict[str, list[_Sinal]], dict[str, str]]:
    """Sinais por fonte e as observações que alguns deles pedem."""
    sinais: dict[str, list[_Sinal]] = {}
    notas: dict[str, str] = {}

    def anotar(sinal: str, origem: str, certeza: str = "alta", evidencias: Optional[list[dict]] = None) -> None:
        sinais.setdefault(sinal, []).append(_Sinal(origem, certeza, list(evidencias or [])))

    for d in docs:
        ex = d.extracao
        if ex is None:
            continue
        for sinal in SINAIS:
            if sinal in ex.sinais:
                # documento não reconhecido pode ser de outra coisa, mas o alerta não é jogado fora
                # documento que não conta como lido não afirma nada com certeza, nem vale a leitura "em tese"
                # própria do tipo informado (o texto pode nem ser daquele tipo)
                certeza = ex.certeza_sinais.get(sinal, "baixa") if d.lido else "baixa"
                anotar(sinal, d.base if d.lido else "outro", certeza,
                       _evidencias(ex, ex.evidencias_sinais.get(sinal, [])))

    do_anuncio = imovel.get("sinais") if isinstance(imovel.get("sinais"), list) else []
    # piso de segurança: o sinal que só a leitura anterior sustenta no texto guardado sai "A confirmar:"
    so_anterior = _piso.so_da_leitura_anterior(do_anuncio, imovel.get("titulo"), imovel.get("descricao"), imovel.get("tipo"))
    for sinal in SINAIS:
        if sinal in do_anuncio and sinal not in ("preco_vil_risco", "area_abaixo_fmp"):
            if sinal == "penhoras_multiplas" and _so_onus_do_processo(anuncio):
                # a releitura só mostra a penhora e a hipoteca do próprio processo; o sinal cai se o texto o prova
                inteiro = any(d.lido and not d.parcial and not d.varios_lotes and d.base in ("edital", "matricula")
                              and _so_onus_do_processo(d.extracao) for d in docs)
                duvida, evs = _duvida_sobre_outros_credores(imovel, anuncio, j.fatos.get("processo"), inteiro)
                if duvida:
                    notas["penhoras_multiplas_duvida"] = duvida
                    anotar(sinal, "anuncio", "baixa", evs)
                continue
            evs = []
            if anuncio is not None:
                evs = _evidencias(anuncio, anuncio.evidencias_sinais.get(sinal, []), anuncio=True)
            anotar(sinal, "anuncio", "baixa" if sinal in so_anterior else "alta", evs)
    # o que a releitura do texto do anúncio acha e o coletor não marcou: o coletor só marca três ou mais penhoras,
    # hipoteca ou outros credores declarados, e a releitura vê também a constrição de outro processo ou de outro
    # credor, o arresto e o sequestro; vê ainda a indisponibilidade dita como ato da matrícula. A ocupação segue
    # pelo campo do anúncio e pelos documentos
    for sinal in SINAIS:
        if (anuncio is not None and sinal in anuncio.sinais and sinal not in do_anuncio and sinal != "ocupado"
                and not any(s.origem == "anuncio" for s in sinais.get(sinal, []))):
            evs = _evidencias(anuncio, anuncio.evidencias_sinais.get(sinal, []), anuncio=True)
            certeza = anuncio.certeza_sinais.get(sinal, "baixa")
            # o coletor leu o texto inteiro e não marcou: o que só aparece na frase cortada fica a confirmar
            anotar(sinal, "anuncio", "baixa" if certeza == "alta" and _na_ponta_do_corte(imovel.get("descricao"), evs) else certeza, evs)

    if j.fatos.get("ocupacao") == "ocupado" and "ocupado" not in sinais:
        anotar("ocupado", j.origem["ocupacao"], "alta", j.evidencias.get("ocupacao"))

    _preco_vil(imovel, j, modalidade, sinais, anotar)
    if modalidade == "judicial" and "preco_vil_risco" in do_anuncio and "preco_vil_risco" not in sinais:
        anotar("preco_vil_risco", "calculo", "baixa")  # o coletor viu; os valores atuais não confirmam

    fmp = _enr.carregar_fmp(_enr.ARQUIVO_FMP).get(imovel.get("ibge"))
    area = j.fatos.get("area_ha")
    if (fmp and area and area < fmp) or "area_abaixo_fmp" in do_anuncio:
        anotar("area_abaixo_fmp", "calculo", "alta", j.evidencias.get("area_ha"))
        if fmp and area:
            notas["area_abaixo_fmp"] = (f"A área informada ({_ha(area)}) é menor que a fração mínima de "
                                        f"parcelamento do município ({_ha(fmp)}).")

    tem_matricula = bool(j.fatos.get("matricula")) or any(d.lido and d.base == "matricula" for d in docs)
    if tem_matricula:
        sinais.pop("sem_matricula", None)
    elif "sem_matricula" not in sinais:
        anotar("sem_matricula", "calculo")
        notas["sem_matricula"] = "Nenhum número de matrícula foi identificado no anúncio nem nos documentos lidos."

    matriculas = [d for d in docs if d.lido and d.base == "matricula" and not d.parcial]
    if matriculas:
        if (any(d.extracao.fatos.get("georreferenciado") is True for d in matriculas)
                and "sem_georreferenciamento" in sinais):
            fontes = {s.origem for s in sinais.pop("sem_georreferenciamento")}
            if fontes - {"matricula"}:
                notas["divergencia_georreferenciamento"] = (
                    f"{_maiuscula(_lista([_COM_ARTIGO[f] for f in _REGISTRAIS if f in fontes]))} trata o "
                    "georreferenciamento como pendente, mas a matrícula lida o menciona como feito.")
        usufruto = sinais.get("nua_propriedade")
        if usufruto and not any("nua_propriedade" in d.extracao.sinais for d in matriculas):
            for s in usufruto:
                if s.certeza == "alta":  # o que já era tese continua tese
                    s.certeza = "baixa"
            notas["nua_propriedade_matricula"] = (
                "A matrícula lida não mostra usufruto em vigor: confira a data da certidão.")
    return sinais, notas


def _preco_vil(imovel: dict, j: _Juncao, modalidade: str, sinais: dict, anotar) -> None:
    """Só em leilão judicial: pelo percentual do edital e pelos valores do anúncio."""
    if modalidade != "judicial":
        return
    pct = j.fatos.get("lance_minimo_pct")
    if j.origem.get("lance_minimo_pct") in ("edital", "outro") and pct < 50 and "preco_vil_risco" not in sinais:
        anotar("preco_vil_risco", j.origem["lance_minimo_pct"], "alta", j.evidencias.get("lance_minimo_pct"))
    lances = [p.lance_min for p in _pracas_do_imovel(imovel) if p.lance_min]
    lances += [v for v in [_positivo(imovel.get("lance_min"))] if v]
    avaliacao = j.fatos.get("avaliacao")
    if lances and avaliacao and min(lances) < 0.5 * avaliacao:
        anotar("preco_vil_risco", "calculo", "alta", j.evidencias.get("avaliacao"))


def _frase_do_preco_vil(imovel: dict, j: _Juncao) -> str:
    lances = [p.lance_min for p in _pracas_do_imovel(imovel) if p.lance_min]
    lances += [v for v in [_positivo(imovel.get("lance_min"))] if v]
    avaliacao = j.fatos.get("avaliacao")
    partes = []
    if lances and avaliacao and min(lances) < 0.5 * avaliacao:
        partes.append(f"O menor lance anunciado ({_reais(min(lances))}) corresponde a "
                      f"{_pct(100 * min(lances) / avaliacao)} da avaliação ({_reais(avaliacao)}).")
    pct = j.fatos.get("lance_minimo_pct")
    if j.origem.get("lance_minimo_pct") in ("edital", "outro") and pct < 50:
        partes.append(f"O edital fixa o lance mínimo do 2º leilão em {_pct(pct)} da avaliação.")
    if j.fatos.get("avaliacao_data"):
        partes.append(f"A avaliação é de {_dia(j.fatos['avaliacao_data'])}.")
    return " ".join(partes)


# --------------------------------------------------------------------------- #
# Achados
# --------------------------------------------------------------------------- #

def _achado_da_regra(catalogo: Catalogo, regra: dict, titulo: str, o_que_vimos: str,
                     evidencias: list[dict]) -> _Achado:
    """Título e frase factual são daqui; o resto é cópia da regra."""
    return _Achado(catalogo.ordem(regra["id"]), {
        "id": regra["id"],
        "gravidade": regra["gravidade"],
        "titulo": titulo,
        "o_que_vimos": o_que_vimos,
        "evidencias": evidencias,
        "por_que_importa": regra["por_que_importa"],  # ``_ajustar_ao_leilao`` deixa só o que vale para a venda
        "base_legal": copy.deepcopy(regra["base_legal"]),
        "jurisprudencia": copy.deepcopy(regra["jurisprudencia"]),
        "o_que_fazer": regra["o_que_fazer"],
        "confirmar": copy.deepcopy(regra["confirmar"]),
        "controvertido": bool(regra.get("controvertido")),
        "em_resumo": _texto(regra.get("em_resumo")),
        "controversia": _texto(regra.get("controversia")) or None,
    })


def _ajustar_ao_leilao(achado: dict, catalogo: Catalogo, modalidade: str, ramo: Optional[str]) -> None:
    """Deixa no achado só o texto e as referências da modalidade e do ramo e junta o parágrafo do ramo."""
    regra = catalogo.por_id.get(achado["id"])
    if not regra:
        return
    base, precedentes = referencias_para(regra, modalidade if modalidade in _MODALIDADES else None, ramo)
    achado["em_resumo"] = _texto(texto_da_venda(regra, "em_resumo", modalidade))
    achado["por_que_importa"] = texto_da_venda(regra, "por_que_importa", modalidade)
    achado["o_que_fazer"] = texto_da_venda(regra, "o_que_fazer", modalidade)
    achado["base_legal"] = copy.deepcopy(base)
    achado["jurisprudencia"] = copy.deepcopy(precedentes)
    nota = nota_do_ramo(regra, modalidade, ramo)
    if nota:
        achado["por_que_importa"] += f" {nota}"


_EXTRAS = ("divergencia_matricula", "divergencia_processo", "datajud_movimentos", "divergencia_area",
           "divergencia_avaliacao", "divergencia_lance", "divergencia_praca", "divergencia_ocupacao", "divergencia_onus",
           "divergencia_georreferenciamento", "favoravel_matricula", "favoravel_georreferenciamento",
           "favoravel_desocupado")


def _achado_factual(catalogo: Catalogo, ident: str, gravidade: str, titulo: str, o_que_vimos: str,
                    evidencias: Optional[list[dict]] = None) -> _Achado:
    """Achado sem regra no catálogo: só fatos, sem texto jurídico nenhum."""
    return _Achado(len(catalogo.regras) + _EXTRAS.index(ident), {
        "id": ident, "gravidade": gravidade, "titulo": titulo, "o_que_vimos": o_que_vimos,
        "evidencias": (evidencias or [])[:MAX_EVIDENCIAS], "por_que_importa": "", "base_legal": [],
        "jurisprudencia": [], "o_que_fazer": "", "confirmar": [], "controvertido": False,
        "em_resumo": "", "controversia": None,
    })


def _intercalar(sinais: list[_Sinal]) -> list[dict]:
    """Uma evidência de cada fonte antes da segunda de qualquer uma; o documento antes do anúncio."""
    ordem = sorted(sinais, key=lambda s: (s.certeza != "alta",
                                          _REGISTRAIS.index(s.origem) if s.origem in _REGISTRAIS else 9))
    saida: list[dict] = []
    for i in range(MAX_EVIDENCIAS):
        for s in ordem:
            if i < len(s.evidencias) and s.evidencias[i] not in saida:
                saida.append(s.evidencias[i])
    return saida[:MAX_EVIDENCIAS]


def _achado_de_sinal(catalogo: Catalogo, sinal: str, anotacoes: list[_Sinal], j: _Juncao, imovel: dict,
                     modalidade: str, notas: dict) -> _Achado:
    regra = catalogo.por_sinal[sinal]
    certeza = "alta" if any(s.certeza == "alta" for s in anotacoes) else "baixa"
    origens = [o for o in _REGISTRAIS if any(s.origem == o for s in anotacoes)]
    sujeito = _maiuscula(_lista([_COM_ARTIGO[o] for o in origens]))
    plural = len(origens) > 1
    fracao = j.fatos.get("fracao_pct")

    if certeza == "alta":
        titulo = regra["titulo"]
        verbo = "mencionam" if plural else "menciona"
        frase = f"{sujeito} {verbo} {_MENCAO[sinal]}." if origens else ""
    else:
        titulo = f"A confirmar: {regra['titulo'][:1].lower()}{regra['titulo'][1:]}"
        verbo = "têm trechos que podem" if plural else "tem trecho que pode"
        frase = f"{sujeito} {verbo} indicar {_MENCAO[sinal]}: confira no documento." if origens else ""

    if sinal == "fracao_ideal" and fracao:
        if certeza == "alta":
            verbo_do_titulo = "vai a leilão" if modalidade in ("judicial", "extrajudicial") else "está à venda"
            titulo = f"O que {verbo_do_titulo} é uma fração ideal de {_pct(fracao)}"
        frase = f"{frase} Percentual lido: {_pct(fracao)}.".strip()
    elif sinal == "ocupado" and certeza == "alta":
        titulo = "O imóvel consta como ocupado"
    elif sinal == "debitos_arrematante" and certeza == "alta" and "edital" in origens:
        titulo = "O edital atribui débitos ao arrematante"
    elif sinal == "preco_vil_risco":
        frase = _frase_do_preco_vil(imovel, j) or frase
        pct = j.fatos.get("lance_minimo_pct")
        lances = [p.lance_min for p in _pracas_do_imovel(imovel) if p.lance_min]
        lances += [v for v in [_positivo(imovel.get("lance_min"))] if v]
        if lances and j.fatos.get("avaliacao"):
            menor = 100 * min(lances) / j.fatos["avaliacao"]
            pct = min(menor, pct) if pct else menor
        if pct and pct < 50:
            titulo = f"Lance mínimo em {_pct(pct)} da avaliação"
    elif sinal == "penhoras_multiplas":
        if "penhoras_multiplas_duvida" in notas:
            frase = f"{frase} {notas['penhoras_multiplas_duvida']}".strip()
        if j.fatos.get("onus"):
            frase = f"{frase} Ônus identificados: {_lista(j.fatos['onus'][:6])}.".strip()
    elif sinal == "indisponibilidade":
        averbadas = [o for o in j.fatos.get("onus") or [] if o.lower().startswith("indisponibilidade")]
        if averbadas:
            frase = f"{frase} Ônus identificados: {_lista(averbadas[:6])}.".strip()
    elif sinal == "sem_matricula" and not origens:
        titulo = "Matrícula não identificada"

    if sinal in notas:
        frase = notas[sinal]
    if sinal == "nua_propriedade" and "nua_propriedade_matricula" in notas:
        frase = f"{frase} {notas['nua_propriedade_matricula']}"
    if not frase:
        frase = f"Os dados do imóvel indicam {_MENCAO[sinal]}."
    achado = _achado_da_regra(catalogo, regra, titulo, frase, _intercalar(anotacoes))
    if achado.dados["gravidade"] == "critico" and all(s.certeza == "tese" for s in anotacoes):
        # regra em tese ou história da matrícula: pede conferência, mas não acende o vermelho
        achado.dados["gravidade"] = "atencao"
    return achado


def _vegetacao_nativa(j: _Juncao, anuncio: Optional[Extracao]) -> tuple[str, list[dict]]:
    """Frase e evidências da vegetação nativa em grande parte da área; vazias abaixo do limite.

    Vale o maior percentual entre os documentos e o anúncio. As outras versões são citadas: a
    diferença entre elas não some.
    """
    versoes = list(j.versoes("vegetacao_nativa_pct"))
    if anuncio is not None and anuncio.fatos.get("vegetacao_nativa_pct"):
        versoes.append(("anuncio", anuncio.fatos["vegetacao_nativa_pct"],
                        _evidencias(anuncio, anuncio.evidencias.get("vegetacao_nativa_pct", []), anuncio=True)))
    if not versoes or max(v for _, v, _ in versoes) < VEGETACAO_QUE_LIMITA:
        return "", []
    versoes.sort(key=lambda v: (-v[1], _REGISTRAIS.index(v[0])))
    por_quanto: dict[str, list[str]] = {}
    for origem, pct, _ in versoes:
        quanto = "em toda a área" if pct >= 99.995 else f"em cerca de {_pct(pct)} da área"
        por_quanto.setdefault(quanto, []).append(origem)
    partes: list[str] = []
    citadas: set[str] = set()
    for quanto, origens in por_quanto.items():
        origens = _sem_repetir(origens)
        fontes = _lista([re.sub(r"^([oa]) ", r"outr\1 ", _COM_ARTIGO[o]) if o in citadas else _COM_ARTIGO[o]
                         for o in origens])
        citadas.update(origens)
        if partes:
            partes.append(f"{fontes}, {quanto.removesuffix(' da área')}")
        else:
            partes.append(f"{fontes} {'informam' if len(origens) > 1 else 'informa'} vegetação nativa {quanto} do imóvel")
    evidencias = _sem_repetir([e for v in versoes for e in v[2][:1]] + [e for v in versoes for e in v[2][1:]])
    return _maiuscula("; ".join(partes)) + ".", evidencias


def _achados_gerais(catalogo: Catalogo, modalidade: str, j: _Juncao, docs: list[_Doc],
                    ramo: Optional[str] = None, anuncio: Optional[Extracao] = None) -> list[_Achado]:
    """Regras sem sinal que um fato aciona."""
    saida: list[_Achado] = []
    aplicaveis = {r["id"] for r in regras_da_modalidade(catalogo, modalidade)}

    def incluir(ident: str, frase: str, evidencias: Optional[list[dict]] = None) -> None:
        regra = catalogo.por_id.get(ident)
        if regra and ident in aplicaveis:
            saida.append(_achado_da_regra(catalogo, regra, regra["titulo"], frase,
                                          (evidencias or [])[:MAX_EVIDENCIAS]))

    frase, evidencias = _vegetacao_nativa(j, anuncio)
    if frase:
        incluir("vegetacao_nativa", frase, evidencias)
    matricula_lida = any(d.lido and d.base == "matricula" for d in docs)
    onus = j.fatos.get("onus") or []
    if "comissao_pct" in j.fatos:
        origem = _COM_ARTIGO[j.origem["comissao_pct"]]
        incluir("comissao_leiloeiro",
                f"{_maiuscula(origem)} informa comissão de {_pct(j.fatos['comissao_pct'])} para o leiloeiro.",
                j.evidencias.get("comissao_pct"))
    if str(j.fatos.get("parcelamento", "")).startswith("Admitido"):
        origem = _COM_ARTIGO[j.origem["parcelamento"]]
        incluir("parcelamento_judicial", f"{_maiuscula(origem)} indica que o pagamento parcelado é admitido.",
                j.evidencias.get("parcelamento"))
    if modalidade == "extrajudicial":
        frase = "O leilão é extrajudicial. As intimações do devedor não foram conferidas."
        consolidado = [o for o in onus if "consolidada" in o]
        if consolidado:
            frase += f" A matrícula registra: {_lista(consolidado)}."
        elif not matricula_lida:
            frase += " A matrícula não foi lida, então a consolidação da propriedade não foi conferida."
        else:
            frase += " A averbação da consolidação não foi identificada na matrícula lida."
        incluir("extrajudicial_consolidacao", frase, j.evidencias.get("onus") if consolidado else None)
        if (any(o.startswith("Hipoteca") for o in onus)
                and not any(o.startswith("Alienação fiduciária") for o in onus)):
            incluir("hipoteca_extrajudicial", "Há hipoteca entre os ônus e não foi identificada alienação fiduciária.",
                    j.evidencias.get("onus"))
    if modalidade in ("venda_direta", "licitacao"):
        tipo = "venda direta" if modalidade == "venda_direta" else "licitação"
        incluir("venda_direta_banco", f"O imóvel é oferecido em {tipo}.")
    if modalidade == "judicial":
        if ramo == "trabalho":
            incluir("leilao_trabalhista", "O leilão é da Justiça do Trabalho.")
        incluir("intimacoes_judicial", "O leilão é judicial. As intimações não foram conferidas: os autos não foram lidos.")
        incluir("pagamento_carta", "O leilão é judicial.")
        incluir("quem_pode_lancar", "O leilão é judicial.")
    return saida


def _matriculas(valor: str) -> set[str]:
    return {n.replace(".", "").lstrip("0") for n in re.findall(r"\d[\d.]*", str(valor))} - {""}


def _divergencias(catalogo: Catalogo, imovel: dict, j: _Juncao, docs: list[_Doc], notas: dict) -> list[_Achado]:
    saida: list[_Achado] = []

    def por_fonte(campo: str) -> list[tuple[str, Any, list[dict]]]:
        vistas: list[tuple[str, Any, list[dict]]] = []
        for origem in _REGISTRAIS:
            for versao in j.versoes(campo):
                if versao[0] == origem and not any(v[0] == origem and v[1] == versao[1] for v in vistas):
                    vistas.append(versao)
        return vistas

    def incluir(ident: str, gravidade: str, titulo: str, frase: str, versoes: list) -> None:
        evs = _sem_repetir(e for v in versoes for e in v[2][:1])
        saida.append(_achado_factual(catalogo, ident, gravidade, titulo, frase, evs))

    def informam(versoes: list, formato) -> str:
        partes = [f"{_COM_ARTIGO[o]} informa {formato(v)}" for o, v, _ in versoes]
        return _maiuscula("; ".join(partes)) + "."

    matriculas = por_fonte("matricula")
    conjuntos = [_matriculas(v) for _, v, _ in matriculas]
    if any(a and b and not a & b for i, a in enumerate(conjuntos) for b in conjuntos[i + 1:]):
        incluir("divergencia_matricula", "atencao", "Números de matrícula diferentes entre as fontes",
                informam(matriculas, lambda v: f"a matrícula {v}")
                + " Confira se os documentos são do mesmo imóvel.", matriculas)

    processos = por_fonte("processo")
    if len({v for _, v, _ in processos}) > 1:
        incluir("divergencia_processo", "atencao", "Números de processo diferentes entre as fontes",
                informam(processos, lambda v: f"o processo {v}")
                + " Confira se os documentos são do mesmo leilão.", processos)

    for campo, ident, titulo, margem, formato in (
        ("area_ha", "divergencia_area", "A área muda conforme a fonte", 0.02, _ha),
        ("avaliacao", "divergencia_avaliacao", "O valor de avaliação muda conforme a fonte", 0.01, _reais),
        ("lance_minimo_pct", "divergencia_lance", "O percentual do lance mínimo muda conforme a fonte", 0.01,
         lambda v: f"lance mínimo de {_pct(v)} da avaliação no 2º leilão"),
    ):
        versoes = por_fonte(campo)
        if campo == "avaliacao":
            # a outra fonte que repete o valor original, atualizado num documento, não diverge dele; o valor
            # escolhido fica sempre, mesmo que a correção tenha sido pequena
            originais = j.versoes("avaliacao_original")
            versoes = [v for v in versoes if abs(v[1] - j.fatos.get("avaliacao", 0)) <= 0.01 or not any(
                abs(v[1] - o) <= (0.01 if origem == v[0] else 0.01 * o) for origem, o, _ in originais)]
        valores = [v for _, v, _ in versoes]
        if valores and max(valores) - min(valores) > margem * max(valores):
            incluir(ident, "info", titulo, informam(versoes, formato), versoes)

    ocupacao = por_fonte("ocupacao")
    if len({v for _, v, _ in ocupacao}) > 1:
        incluir("divergencia_ocupacao", "info", "As fontes divergem sobre a ocupação",
                informam(ocupacao, lambda v: f"imóvel {v}") + " Confirme no local.", ocupacao)

    do_anuncio = {p.n: p.data for p in _pracas_do_imovel(imovel) if p.data and p.n}
    diferencas, evs = [], []
    for d in docs:
        if not (d.lido and d.base == "edital"):
            continue
        for praca in d.extracao.fatos.get("pracas", []):
            outra = do_anuncio.get(praca["n"])
            if outra and outra[:10] != praca["data"][:10]:
                diferencas.append(f"{praca['n']}º leilão: o anúncio informa {_dia(outra)} e o edital, "
                                  f"{_dia(praca['data'])}.")
                evs = _evidencias(d.extracao, d.extracao.evidencias.get("pracas", []))
    if diferencas:
        saida.append(_achado_factual(catalogo, "divergencia_praca", "info",
                                     "Datas de leilão diferentes entre o anúncio e o edital",
                                     " ".join(_sem_repetir(diferencas)), evs))

    if j.origem.get("onus") == "matricula":
        na_matricula = {o.split(" (")[0] for o in j.fatos["onus"]}
        fora, evs = [], []
        for d in docs:
            if d.lido and d.base in ("edital", "laudo", "outro"):
                extras = [o for o in d.extracao.fatos.get("onus", []) if o.split(" (")[0] not in na_matricula]
                if extras:
                    fora += extras
                    evs += _evidencias(d.extracao, d.extracao.evidencias.get("onus", []))
        if fora:
            saida.append(_achado_factual(
                catalogo, "divergencia_onus", "info", "O edital ou o laudo cita ônus que a matrícula lida não mostra",
                f"Citados fora da matrícula: {_lista(_sem_repetir(fora)[:6])}. Confira a data da certidão.",
                _sem_repetir(evs)))

    if "divergencia_georreferenciamento" in notas:
        saida.append(_achado_factual(catalogo, "divergencia_georreferenciamento", "info",
                                     "As fontes divergem sobre o georreferenciamento",
                                     notas["divergencia_georreferenciamento"],
                                     j.evidencias.get("georreferenciado")))
    return saida


def _favoraveis(catalogo: Catalogo, j: _Juncao, docs: list[_Doc], sinais: dict,
                matricula_divergente: bool) -> list[_Achado]:
    """Só o que um documento lido comprova. Ausência de problema não é ponto favorável."""
    saida: list[_Achado] = []
    matriculas = [d for d in docs if d.base == "matricula" and d.lido and not d.parcial]
    if matriculas and not matricula_divergente:
        d = matriculas[0]
        numero = d.extracao.fatos.get("matricula")
        if numero:
            saida.append(_achado_factual(
                catalogo, "favoravel_matricula", "favoravel", "Matrícula identificada e lida",
                f"A matrícula {numero} foi lida nesta análise.",
                _evidencias(d.extracao, d.extracao.evidencias.get("matricula", []))))
        if d.extracao.fatos.get("georreferenciado") is True and "sem_georreferenciamento" not in sinais:
            saida.append(_achado_factual(
                catalogo, "favoravel_georreferenciamento", "favoravel", "Georreferenciamento mencionado na matrícula",
                "A matrícula menciona georreferenciamento ou certificação. A parcela não foi consultada no SIGEF.",
                _evidencias(d.extracao, d.extracao.evidencias.get("georreferenciado", []))))
    if (j.fatos.get("ocupacao") == "desocupado" and "ocupado" not in sinais
            and j.origem.get("ocupacao") in ("edital", "laudo", "outro")):
        origem = _COM_ARTIGO[j.origem["ocupacao"]]
        saida.append(_achado_factual(
            catalogo, "favoravel_desocupado", "favoravel", "Imóvel descrito como desocupado",
            f"{_maiuscula(origem)} informa que o imóvel está desocupado. Confirme no local.",
            j.evidencias.get("ocupacao")))
    return saida


def _achado_do_datajud(catalogo: Catalogo, consulta: Consulta, j: _Juncao) -> list[_Achado]:
    movimentos = [m for m in consulta.movimentos if m["categoria"] in CATEGORIAS_DE_ATENCAO]
    if not (consulta.feita and consulta.localizado and not consulta.segredo and movimentos):
        return []
    origem = " (número informado por quem pediu a análise)" if "processo_origem" in j.fatos else ""
    itens = "; ".join(f"{descrever_movimento(m)} ({m['rotulo']})" for m in movimentos[:5])
    return [_achado_factual(
        catalogo, "datajud_movimentos", "atencao", "Movimentos do processo a conferir nos autos",
        f"O DataJud registra no processo {consulta.numero}{origem}: {itens}. A base não informa o teor nem se o efeito "
        "continua: confira nos autos.",
        [{"trecho": descrever_movimento(m), "fonte": BASE_DATAJUD} for m in movimentos[:MAX_EVIDENCIAS]])]


# --------------------------------------------------------------------------- #
# Lista de conferência, custos, limites e parecer
# --------------------------------------------------------------------------- #

# itens da lista que pedem o número do processo
_ITENS_DO_PROCESSO = ("tribunal_processo", "autos_processo", "autos_eproc", "recursos_2grau", "autos_trt2",
                      "autos_trt15", "recursos_trt", "autos_trf3")


def _checklist(catalogo: Catalogo, modalidade: str, j: _Juncao, docs: list[_Doc], sinais: dict,
               matricula_divergente: bool, ramo: Optional[str] = None, tribunal: Optional[str] = None) -> list[dict]:
    def lidos(base: str) -> list[_Doc]:
        return [d for d in docs if d.base == base and d.lido]

    def com_certeza(sinal: str) -> bool:
        return any(s.certeza == "alta" for s in sinais.get(sinal, []))

    fatos = j.fatos
    saida = []
    for item in checklist_do_imovel(catalogo, modalidade, ramo, tribunal):
        ident = item["id"]
        estado, notas = "pendente", []
        if ident == "edital":
            if any(not d.parcial and not d.varios_lotes for d in lidos("edital")):
                estado = "feito"
                notas.append("O edital foi lido nesta análise.")
            elif lidos("edital"):
                notas.append("O edital foi lido só em parte ou traz vários lotes.")
        elif ident == "matricula_atualizada":
            if matricula_divergente:
                estado = "problema"
                notas.append("Os números de matrícula divergem entre as fontes.")
            elif lidos("matricula"):
                notas.append("Há uma matrícula lida nesta análise: confira a data de emissão da certidão.")
            if fatos.get("matricula"):
                notas.append(f"Matrícula: {fatos['matricula']}.")
        elif ident == "laudo_avaliacao" and lidos("laudo"):
            if "avaliacao_data" in fatos:
                estado = "feito"
                notas.append(f"Laudo lido; avaliação de {_dia(fatos['avaliacao_data'])}.")
            else:
                notas.append("Laudo lido, mas sem data de avaliação identificada.")
        elif ident == "ocupacao":
            if com_certeza("ocupado"):
                estado = "problema"
                notas.append("O imóvel consta como ocupado.")
            elif fatos.get("ocupacao") == "desocupado":
                notas.append("Há informação de imóvel desocupado: confirme no local.")
        elif ident == "georreferenciamento":
            if com_certeza("sem_georreferenciamento"):
                estado = "problema"
                notas.append("Há indicação de que falta o georreferenciamento.")
            elif any(d.extracao.fatos.get("georreferenciado") is True for d in lidos("matricula")):
                estado = "feito"
                notas.append("A matrícula lida menciona o georreferenciamento.")
        elif ident == "fmp" and com_certeza("area_abaixo_fmp"):
            estado = "problema"
            notas.append("A área está abaixo da fração mínima de parcelamento.")
        elif ident == "embargos" and com_certeza("passivo_ambiental"):
            estado = "problema"
            notas.append("Há menção a pendência ambiental.")
        elif ident == "consolidacao" and any("consolidada" in o for o in fatos.get("onus", [])):
            notas.append("A matrícula lida registra a consolidação; falta a prova das intimações.")
        elif ident in _ITENS_DO_PROCESSO and fatos.get("processo"):
            informado = "processo_origem" in fatos
            if ident == "tribunal_processo" and informado:
                # o número ainda não foi visto no edital: o item continua pendente
                notas.append("O número foi informado por quem pediu a análise: confirme no edital.")
            elif ident == "tribunal_processo" and ramo:
                estado = "feito"
                notas.append(f"Justiça identificada pelo número do processo ou pelo anúncio: {_NOME_DO_RAMO[ramo]}"
                             f"{f' ({tribunal})' if tribunal else ''}.")
            notas.append(f"Processo{' informado' if informado else ''}: {fatos['processo']}.")
        elif ident == "car" and fatos.get("car"):
            notas.append(f"CAR citado: {fatos['car']}.")
        elif ident == "ccir" and fatos.get("ccir"):
            notas.append(f"Código do imóvel citado: {fatos['ccir']}.")
        elif ident in ("itr", "cafir") and fatos.get("cib"):
            notas.append(f"CIB citado: {fatos['cib']}.")
        if estado != "feito" and item.get("precisa"):
            notas.append(f"Para consultar: {item['precisa']}.")
        novo = {"id": ident, "titulo": item["titulo"], "estado": estado, "onde": item.get("onde", ""),
                "por_que": item.get("por_que", ""), "nota": " ".join(notas)}
        if _https(item.get("url")):
            novo["url"] = item["url"]
            novo["url_confirmada"] = item.get("url_confirmada") is True
        for campo in ("regra", "base"):  # onde está a base legal do que o item afirma
            if _texto(item.get(campo)):
                novo[campo] = item[campo]
        saida.append(novo)
    return saida


def _lance_vigente(imovel: dict, agora: datetime) -> tuple[Optional[float], bool]:
    """``(lance mínimo vigente, todas as datas já passaram)``."""
    pracas = _pracas_do_imovel(imovel)
    proxima = _enr.proxima_praca(pracas, agora)
    encerrado = bool(pracas) and proxima is None
    if proxima and proxima.lance_min:
        return proxima.lance_min, encerrado
    conhecidos = [p.lance_min for p in pracas if p.lance_min]
    return _positivo(imovel.get("lance_min")) or (min(conhecidos) if conhecidos else None), encerrado


def _custos(catalogo: Catalogo, modalidade: str, lance: Optional[float], j: _Juncao) -> dict:
    valores = {}
    if "comissao_pct" in j.fatos:
        valores["comissao"] = j.fatos["comissao_pct"]
    custos = estimar_custos(lance, modalidade, catalogo, valores) if modalidade != "outro" else None
    if custos is None:
        base = lance or 0
        itens = [{"id": i["id"], "titulo": i.get("titulo", ""), "valor": 0, "nota": i.get("nota", ""),
                  **({"confirmar": i["confirmar"]} if _texto(i.get("confirmar")) else {})}
                 for i in itens_de_custo(catalogo, modalidade)]
        return {"base": base, "itens": itens, "total": base}
    return custos


def _documentos(docs: list[_Doc]) -> list[dict]:
    saida = []
    for d in docs:
        if not d.lido:
            obs = [_maiuscula(d.motivo.rstrip(".")) + "."]
        else:
            obs = [d.obs.rstrip(".") + "."] if d.obs else []
            if d.parcial:
                obs.append("Leitura parcial: parte das páginas não tem texto.")
            ex = d.extracao
            if ex is not None and ex.trecho and not ex.incerto and ex.trecho.startswith("registro da matrícula"):
                obs.append(f"O arquivo traz {ex.itens} matrículas: foi lido só o {ex.trecho}, que corresponde ao anúncio.")
            elif ex is not None and ex.trecho and not ex.incerto:
                obs.append(f"Reúne {ex.itens} itens: foi lido o trecho do {ex.trecho}, que corresponde ao anúncio, "
                           "além das cláusulas gerais.")
            elif ex is not None and ex.trecho:
                obs.append(f"Trata de {ex.itens} imóveis sem separá-los em itens: os dados próprios vieram dos "
                           f"trechos que citam a {ex.trecho}; confira no documento.")
            elif d.varios_lotes and d.base == "matricula":
                obs.append("Traz mais de uma matrícula: confira o que se refere a este imóvel.")
            elif d.varios_lotes:
                obs.append("Traz vários lotes: confira o que se refere a este imóvel.")
        item = {"tipo": d.tipo, "titulo": d.rotulo, "lido": d.lido, "paginas": d.paginas, "obs": " ".join(obs)}
        if d.url:
            item["url"] = d.url
        saida.append(item)
    for essencial in ("edital", "matricula"):
        if not any(d.base == essencial for d in docs):
            saida.append({"tipo": essencial, "titulo": _ROTULOS[essencial], "lido": False, "paginas": 0,
                          "obs": "Não fornecido."})
    return saida


def _faltas(docs: list[_Doc], consulta: Consulta) -> list[str]:
    """O que impede o semáforo verde, além dos achados."""
    faltas = []
    for essencial, nome in (("edital", "o edital"), ("matricula", "a matrícula")):
        if not any(d.base == essencial and d.lido and not d.parcial for d in docs):
            faltas.append(f"{nome} por inteiro")
    if any(not d.lido or d.parcial for d in docs):
        faltas.append("todos os documentos fornecidos por inteiro")
    if any(d.lido and d.varios_lotes for d in docs):
        faltas.append("um documento só deste imóvel")
    if not (consulta.feita and consulta.localizado and not consulta.segredo):
        faltas.append("a consulta do processo")
    return faltas


def _limites(imovel: dict, docs: list[_Doc], consulta: Consulta, j: _Juncao, catalogo: Catalogo,
             modalidade: str, inferida: bool, lance: Optional[float], encerrado: bool,
             pedido: Optional[dict], ramo: Optional[str] = None, do_processo: Iterable[str] = ()) -> list[str]:
    limites = [
        "Análise automática por regras: não leu os autos do processo, não pesquisou jurisprudência além do "
        "catálogo e não visitou o imóvel.",
        "A leitura procura redações conhecidas e pode deixar passar cláusulas escritas de outra forma. Falta de "
        "apontamento não quer dizer que o risco não existe.",
        "Não foram consultados: certidões de ações contra o executado, CAR, SIGEF, CCIR, ITR, embargos ambientais, "
        "débitos municipais e o Registro de Imóveis.",
    ]
    for essencial, nome in (("edital", "Edital não fornecido"), ("matricula", "Matrícula não fornecida")):
        if not any(d.base == essencial for d in docs):
            limites.append(f"{nome}: o que só consta desse documento ficou de fora.")
    nao_baixados: dict[str, list[str]] = {}
    for d in docs:
        if not d.lido:
            motivo = d.motivo.rstrip(".")
            if motivo.startswith(NAO_BAIXADO):  # os que falharam pelo mesmo motivo saem juntos, numa linha
                if motivo not in nao_baixados:
                    limites.append(motivo)  # guarda o lugar da linha do grupo, preenchida abaixo
                nao_baixados.setdefault(motivo, []).append(d.rotulo)
            else:
                limites.append(f"Não foi possível ler o documento \"{d.rotulo}\": {motivo}.")
        elif d.parcial:
            limites.append(f"{d.rotulo} lido só em parte.")
        limites += [f"{d.rotulo}: {aviso}" for aviso in d.avisos]
    for motivo, rotulos in nao_baixados.items():
        limites[limites.index(motivo)] = _linha_dos_nao_baixados(motivo, rotulos)
    limites += do_processo
    if not consulta.feita:
        limites.append(f"Processo não consultado no DataJud: {consulta.motivo.rstrip('.')}.")
    elif consulta.segredo:
        limites.append("O DataJud trata o processo como sigiloso: os dados não foram usados.")
    elif not consulta.localizado:
        limites.append("O processo não foi localizado no DataJud, o que não prova que ele não existe.")
    else:
        limites.append("O DataJud pode estar atrasado em relação ao tribunal e não informa o teor das decisões.")

    so_anuncio = [_NOME_DO_CAMPO[c] for c in _CAMPOS_DE_FATOS
                  if j.origem.get(c) == "anuncio" and c in _NOME_DO_CAMPO]
    if so_anuncio:
        limites.append(f"Dados tirados só do anúncio, sem conferência em documento: {_lista(so_anuncio)}.")
    if not _enr.carregar_fmp(_enr.ARQUIVO_FMP).get(imovel.get("ibge")):
        limites.append("A fração mínima de parcelamento do município não foi conferida (sem a tabela).")
    if modalidade == "outro":
        limites.append("Modalidade da venda não identificada: os custos adicionais não foram estimados.")
    elif inferida:
        limites.append("A modalidade do leilão foi deduzida do edital, porque o anúncio não a informa.")
    if modalidade == "judicial" and not ramo:
        limites.append("Não foi possível identificar se o leilão é da Justiça Estadual, do Trabalho ou Federal: a "
                       "lista de verificação traz as consultas dos três ramos.")
    if not lance:
        limites.append("Lance mínimo não informado: os custos não foram calculados.")
    if encerrado:
        limites.append("As datas de leilão do anúncio já passaram: confira se o lote continua disponível.")
    if "comissao_pct" in j.fatos and modalidade in ("venda_direta", "licitacao"):
        limites.append(f"A comissão de {_pct(j.fatos['comissao_pct'])} informada no documento não entrou na "
                       "estimativa de custos desta modalidade.")
    if pedido:
        if _texto(pedido.get("obs")):
            limites.append("O pedido traz uma observação, que a análise automática não interpreta.")
        if pedido.get("nivel") == "aprofundada":
            limites.append("Foi pedida a análise aprofundada: este resultado é só o nível automático.")
        anexos = [a for a in pedido.get("anexos") or [] if isinstance(a, dict)]
        faltando = [a for a in anexos if not any(d.tipo == a.get("tipo") for d in docs)]
        if faltando:
            limites.append(f"{len(faltando)} anexo(s) do pedido não entraram nesta análise.")
    if catalogo.aviso:
        limites.append(catalogo.aviso)
    return _sem_repetir(limites)


def _parecer(semaforo: str, achados: list[dict], docs: list[_Doc], consulta: Consulta, faltas: list[str],
             encerrado: bool) -> dict:
    criticos = [a for a in achados if a["gravidade"] == "critico"]
    atencoes = [a for a in achados if a["gravidade"] == "atencao"]

    def curto(a: dict) -> str:
        texto = _EM_POUCAS_PALAVRAS.get(a["id"], a["titulo"].lower())
        return f"{texto} (a confirmar)" if a["titulo"].startswith("A confirmar:") else texto

    sem_ler = [nome for base, nome in (("edital", "edital"), ("matricula", "matrícula"))
               if not any(d.base == base and d.lido for d in docs)]
    if semaforo == "vermelho":
        titulo = "Risco alto: " + _lista([curto(a) for a in criticos[:2]])
    elif semaforo == "indefinido":
        titulo = "Sem material suficiente para opinar"
    elif semaforo == "verde":
        titulo = "Sem riscos apontados no que foi lido"
    elif atencoes:
        titulo = "Atenção: " + _lista([curto(a) for a in atencoes[:2]])
    elif sem_ler:
        titulo = "Atenção: faltou ler " + _lista(sem_ler)
    else:
        titulo = "Atenção: análise incompleta"

    frases = []
    if criticos or atencoes:
        partes = []
        if criticos:
            partes.append(f"{len(criticos)} {'risco crítico' if len(criticos) == 1 else 'riscos críticos'}")
        if atencoes:
            partes.append(f"{len(atencoes)} {'ponto' if len(atencoes) == 1 else 'pontos'} de atenção")
        verbo = "Foi apontado" if (criticos + atencoes)[1:] == [] else "Foram apontados"
        principais = _lista([curto(a) for a in (criticos + atencoes)[:3]])
        frases.append(f"{verbo} {_lista(partes)}, com destaque para {principais}.")
    else:
        frases.append("Nenhum risco crítico ou ponto de atenção foi apontado no material analisado.")
    if criticos:
        visto = criticos[0]["o_que_vimos"]
        frases.append(re.split(r"(?<=[.!?]) (?=[A-ZÁÉÍÓÚ])", visto)[0])
    lidos = _sem_repetir(_ROTULOS[d.base].lower() for d in docs if d.lido)
    if sem_ler:
        frases.append(f"Não foi possível ler {_lista(sem_ler)}, documento essencial para decidir o lance."
                      if len(sem_ler) == 1 else
                      f"Não foi possível ler {_lista(sem_ler)}, documentos essenciais para decidir o lance.")
    else:
        frases.append(f"Foram lidos: {_lista(lidos)}.")
    if encerrado:
        frases.append("As datas de leilão informadas já passaram.")
    elif not (consulta.feita and consulta.localizado and not consulta.segredo):
        frases.append("O andamento do processo não foi conferido no DataJud." if not consulta.feita
                      else "O DataJud não trouxe dados do processo.")
    elif semaforo == "verde":
        frases.append("Isso não dispensa a leitura do edital, da matrícula atualizada e dos autos.")
    elif faltas:
        frases.append("A análise está incompleta: veja os limites.")
    return {"semaforo": semaforo, "titulo": _maiuscula(titulo), "resumo": " ".join(frases[:5])}


# --------------------------------------------------------------------------- #
# Limpeza e tamanho
# --------------------------------------------------------------------------- #

# textos copiados do catálogo: não passam por limpeza nenhuma
_DO_CATALOGO = frozenset({"base_legal", "jurisprudencia", "confirmar", "por_que_importa", "o_que_fazer",
                          "em_resumo", "controversia", "base"})


def _padroes_de_nomes(extracoes: list[Extracao]) -> list[re.Pattern[str]]:
    nomes = set()
    for ex in extracoes:
        for campo in ("exequente", "executado"):
            nome = ex.fatos.get(campo)
            if nome and not _INSTITUICAO.match(_txt.sem_acento(nome)):
                nomes.add(nome)
    padroes = []
    for nome in sorted(nomes, key=lambda n: (-len(n), n)):
        partes = [re.escape(p) for p in nome.split()]
        padroes.append(re.compile(r"(?<!\w)" + r"\s+".join(partes) + r"(?!\w)", re.IGNORECASE))
    return padroes


def _limpar(valor: Any, nomes: list[re.Pattern[str]]) -> Any:
    """Última barreira: documento pessoal, travessão e nome de parte fora de ``fatos``."""
    if isinstance(valor, str):
        texto = mascarar_documentos(valor).replace("\u2014", "-")
        for padrao in nomes:
            texto = padrao.sub(NOME_OMITIDO, texto)
        return texto
    if isinstance(valor, list):
        return [_limpar(v, nomes) for v in valor]
    if isinstance(valor, dict):
        partes = ("exequente", "executado")
        return {k: (v if k in _DO_CATALOGO or k == "url"
                    else _limpar(v, [] if k in partes else nomes))
                for k, v in valor.items()}
    return valor


def _tamanho(resultado: dict) -> int:
    return len(json.dumps(resultado, ensure_ascii=False).encode("utf-8"))


def _limitar(resultado: dict) -> dict:
    """Corta até caber: trechos longos, depois achados informativos, depois o resto."""
    if _tamanho(resultado) <= MAX_BYTES_RESULTADO:
        return resultado

    def cortar_trechos(maximo: int) -> None:
        for achado in resultado["achados"]:
            for ev in achado["evidencias"]:
                if len(ev["trecho"]) > maximo:
                    ev["trecho"] = ev["trecho"][: maximo - 3].rstrip() + "..."

    def anotar(texto: str) -> None:
        aviso = f"Para caber no limite de tamanho do resultado, {texto}."
        if aviso not in resultado["limites"]:
            resultado["limites"].append(aviso)

    def remover(gravidades: tuple[str, ...], rotulo: str) -> None:
        removidos = 0
        for i in range(len(resultado["achados"]) - 1, -1, -1):
            if _tamanho(resultado) <= MAX_BYTES_RESULTADO:
                break
            if resultado["achados"][i]["gravidade"] in gravidades:
                del resultado["achados"][i]
                removidos += 1
        if removidos:
            anotar(f"{removidos} achado(s) {rotulo} foram retirados")

    cortar_trechos(120)
    anotar("os trechos de evidência foram encurtados")
    if _tamanho(resultado) > MAX_BYTES_RESULTADO:
        remover(("info",), "informativos")
    if _tamanho(resultado) > MAX_BYTES_RESULTADO:
        remover(("favoravel",), "favoráveis")
    if _tamanho(resultado) > MAX_BYTES_RESULTADO:
        for achado in resultado["achados"]:
            del achado["evidencias"][1:]
        fatos = resultado["fatos"]
        if "onus" in fatos:
            fatos["onus"] = [o[:200] for o in fatos["onus"][:30]]
        if "debitos" in fatos:
            fatos["debitos"] = fatos["debitos"][:600]
        for campo in ("limites", "documentos"):
            resultado[campo] = resultado[campo][:40]
        anotar("evidências, ônus, documentos e limites foram resumidos")
    if _tamanho(resultado) > MAX_BYTES_RESULTADO:
        remover(("atencao",), "de atenção")
    if _tamanho(resultado) > MAX_BYTES_RESULTADO:
        remover(("critico",), "críticos")
    return resultado


# --------------------------------------------------------------------------- #
# Interface
# --------------------------------------------------------------------------- #

def analisar(
    imovel: dict,
    documentos: Iterable[DocumentoEntrada],
    *,
    catalogo: Catalogo,
    agora: datetime,
    consulta: Optional[Consulta] = None,
    pedido: Optional[dict] = None,
) -> dict:
    """Devolve o resultado da due diligence (seção 4 do contrato), no nível ``automatica``.

    ``imovel`` é o registro do coletor; ``consulta`` é a do DataJud (``None``: não feita).
    Não acessa a rede nem altera os argumentos.
    """
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=BRT)
    consulta = consulta or nao_consultada("consulta não realizada")
    docs = _ler_documentos(documentos, alvo_do_anuncio(imovel), _leilao(imovel, pedido))
    anuncio = _ler_anuncio(imovel, _leilao(imovel, pedido, docs))
    do_anuncio = _fatos_do_anuncio(imovel)
    j = _juntar(do_anuncio, docs)
    _onus(docs, j)
    modalidade, inferida = _modalidade(imovel, j)
    do_processo = _processo_do_pedido(imovel, j, pedido)
    ramo, tribunal = _ramo(imovel, j, modalidade)
    if ramo and "processo_origem" in j.fatos:
        do_numero = _enr.justica_do_leilao(j.fatos["processo"], None)[0]
        if do_numero != ramo:
            do_processo.append(f"O número de processo informado não é da {_NOME_DO_RAMO[ramo]}, que é a indicada no "
                               "anúncio: confira o número no edital.")
    sinais, notas = _sinais(imovel, docs, anuncio, j, modalidade)

    lista = [_achado_de_sinal(catalogo, s, sinais[s], j, imovel, modalidade, notas)
             for s in SINAIS if s in sinais and s in catalogo.por_sinal]
    lista += _achados_gerais(catalogo, modalidade, j, docs, ramo, anuncio)
    divergencias = _divergencias(catalogo, imovel, j, docs, notas)
    matricula_divergente = any(a.dados["id"] == "divergencia_matricula" for a in divergencias)
    lista += divergencias
    lista += _favoraveis(catalogo, j, docs, sinais, matricula_divergente)
    lista += _achado_do_datajud(catalogo, consulta, j)
    lista.sort(key=lambda a: (_GRAVIDADES.index(a.dados["gravidade"]), a.ordem))
    achados = [a.dados for a in lista]
    for achado in achados:
        _ajustar_ao_leilao(achado, catalogo, modalidade, ramo)

    faltas = _faltas(docs, consulta)
    descricao = _texto(imovel.get("descricao"))
    sem_material = (not any(d.lido for d in docs) and len(descricao) < 80 and not imovel.get("sinais")
                    and not any(do_anuncio.get(c) for c in ("matricula", "avaliacao", "area_ha")))
    if any(a["gravidade"] == "critico" for a in achados):
        semaforo = "vermelho"
    elif sem_material:
        semaforo = "indefinido"
    elif faltas or any(a["gravidade"] == "atencao" for a in achados):
        semaforo = "amarelo"
    else:
        semaforo = "verde"

    lance, encerrado = _lance_vigente(imovel, agora)
    fatos = {c: j.fatos[c] for c in _CAMPOS_DE_FATOS if j.fatos.get(c) not in (None, "", [])}
    corte = f"Análise feita em {agora.astimezone(BRT):%d/%m/%Y}. Confirme a redação vigente das normas e a " \
            "jurisprudência antes de usar."
    resultado = {
        "id": str(imovel.get("id") or ""),
        "versao": VERSAO,
        "nivel": "automatica",
        "gerado_em": iso(agora),
        "parecer": _parecer(semaforo, achados, docs, consulta, faltas, encerrado),
        "fatos": fatos,
        "achados": achados,
        "checklist": _checklist(catalogo, modalidade, j, docs, sinais, matricula_divergente, ramo, tribunal),
        "documentos": _documentos(docs),
        "consultas": [consulta.para_dict()],
        "custos": _custos(catalogo, modalidade, lance, j),
        "limites": _limites(imovel, docs, consulta, j, catalogo, modalidade, inferida, lance, encerrado, pedido,
                            ramo, do_processo),
        "data_corte": corte,
    }
    extracoes = [d.extracao for d in docs if d.extracao] + ([anuncio] if anuncio else [])
    return _limitar(_limpar(resultado, _padroes_de_nomes(extracoes)))
