"""Extratores determinísticos sobre edital, matrícula e laudo.

Princípios:

* todo fato e todo sinal sai com evidência: trecho literal e fonte ("Edital, p. 3");
* na dúvida o fato não sai, e o motivo vai para ``avisos``;
* CPF, CNPJ e RG são mascarados antes de qualquer leitura;
* nome de pessoa só sai em ``fatos["exequente"]`` e ``fatos["executado"]``; nos trechos de
  evidência vira ``[nome omitido]`` (melhor esforço, ver :func:`_mascarar_nomes`).

Os padrões dos sinais são os de :mod:`garimpo.enriquecer`, aplicados frase a frase. O que
está aqui a mais são as proteções de que um documento longo precisa: cabeçalhos repetidos,
cláusulas de praxe, negações em enumeração e atos cancelados na matrícula.
"""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from .. import enriquecer as _enr
from .. import municipios
from .. import texto as _txt
from ..modelo import iso
from .pdf import DocumentoLido, chave_de_linha, e_carimbo, linhas_repetidas
from .recorte import Alvo, Recorte, recortar, sem_fichas_de_pesquisa

__all__ = ["Evidencia", "Extracao", "extrair", "mascarar_documentos", "TIPOS_DE_DOCUMENTO", "TRECHO_MAX"]

TRECHO_MAX = 240
MAX_EVIDENCIAS = 3
TIPOS_DE_DOCUMENTO = ("edital", "matricula", "laudo", "outro")

_ROTULOS = {"edital": "Edital", "matricula": "Matrícula", "laudo": "Laudo", "outro": "Documento"}

# sinais que cada tipo de documento pode gerar (os demais dependem de dados do imóvel)
_SINAIS_DE_TEXTO = (
    "fracao_ideal", "direitos_possessorios", "nua_propriedade", "maior_area", "arrendamento", "sem_matricula",
    "debitos_arrematante", "passivo_ambiental", "sem_georreferenciamento", "indisponibilidade",
    "penhoras_multiplas", "recurso_pendente", "condominio_rural",
)
_SINAIS_POR_TIPO = {
    "edital": _SINAIS_DE_TEXTO,
    "outro": _SINAIS_DE_TEXTO,
    "laudo": (
        "fracao_ideal", "direitos_possessorios", "nua_propriedade", "maior_area", "arrendamento", "sem_matricula",
        "passivo_ambiental", "sem_georreferenciamento", "condominio_rural",
    ),
    "matricula": (
        "fracao_ideal", "direitos_possessorios", "nua_propriedade", "maior_area", "arrendamento",
        "passivo_ambiental", "sem_georreferenciamento", "indisponibilidade", "penhoras_multiplas",
        "recurso_pendente", "condominio_rural",
    ),
}


# --------------------------------------------------------------------------- #
# Resultado
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Evidencia:
    """Trecho literal (até 240 caracteres, mascarado) e de onde saiu."""

    trecho: str
    fonte: str
    url: Optional[str] = None

    def para_dict(self) -> dict:
        d = {"trecho": self.trecho, "fonte": self.fonte}
        if self.url:
            d["url"] = self.url
        return d


@dataclass
class Extracao:
    """O que um documento permitiu afirmar.

    ``certeza_sinais[s]`` é "alta", "baixa" (o texto afirma, mas a fonte ou o alcance é duvidoso) ou
    "tese" (a menção é regra em tese ou história do imóvel, e não afirmação sobre o que se vende);
    as duas últimas saem como "pode indicar". ``reconhecido`` diz se o texto tem cara do tipo
    informado: documento não reconhecido não deve contar como lido.

    Documento de mais de um imóvel: ``itens`` diz quantos são; ``trecho`` nomeia o que foi lido
    para o imóvel do anúncio ("Lote 2", "matrícula 22.222"), quando foi possível separá-lo;
    ``incerto`` avisa que os dados próprios do imóvel não puderam ser separados com segurança.
    """

    tipo: str = "outro"
    fatos: dict = field(default_factory=dict)
    evidencias: dict[str, list[Evidencia]] = field(default_factory=dict)
    sinais: set[str] = field(default_factory=set)
    evidencias_sinais: dict[str, list[Evidencia]] = field(default_factory=dict)
    certeza_sinais: dict[str, str] = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)
    reconhecido: bool = False
    itens: int = 0
    trecho: str = ""
    incerto: bool = False

    def avisar(self, mensagem: str) -> None:
        if mensagem not in self.avisos:
            self.avisos.append(mensagem)


# --------------------------------------------------------------------------- #
# Dados pessoais
# --------------------------------------------------------------------------- #

mascarar_documentos = _txt.mascarar_documentos  # mora em garimpo/texto.py: o coletor também usa


_MAIUSCULA = "A-ZÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇÑ"
_PALAVRA_DE_NOME = rf"[{_MAIUSCULA}](?:[^\W\d_]|['’])*\.?"
_NOME = (
    rf"{_PALAVRA_DE_NOME}(?:[ ]+(?:(?:d[aeo]s?|e|y|D[AEO]S?|E|&)[ ]+)?(?:S[./]A\.?|{_PALAVRA_DE_NOME})){{0,9}}"
)
# palavras que não fazem parte de nome e encerram a captura
_FORA_DO_NOME = frozenset(
    "cpf cnpj rg executado executada executados exequente requerente requerido requerida autor reu processo "
    "vara comarca matricula av rua avenida lote o a os as no na em que por para conforme nos nas inscrito "
    "inscrita brasileiro brasileira casado casada solteiro solteira advogado advogada oab credor credora "
    "devedor devedora edital leilao imovel valor avaliacao onus debitos comissao leiloeiro portador".split()
)
# começo de nome de instituição: não é pessoa e fica no trecho
_INSTITUICAO = re.compile(
    r"(?:banco|caixa|prefeitura|municipio|fazenda\s+(?:publica|nacional|do\s+estado|estadual|municipal)|"
    r"uniao|estado|instituto|cooperativa|condominio|associacao|inss|ibama|cetesb|incra|receita|cartorio|"
    r"oficial\s+de\s+registro|registro|tribunal|juizo|comarca|vara|justica|sicredi|sicoob|bradesco|itau|santander)\b"
)
_PRENOMES = frozenset(
    "adao adriana adriano alessandra alessandro alex alexandre aline amanda ana anderson andre andrea andreia "
    "angela antonia antonio aparecida aparecido arlindo armando artur beatriz benedita benedito bruna bruno "
    "camila carla carlos carmen cassio cecilia celia celso cesar cicero claudia claudio cleber cleide cristiane "
    "cristiano cristina daniel daniela danilo davi debora denise diego diogo dirceu domingos douglas edilson "
    "edivaldo edna edson eduardo elaine elias eliane elisabete elizabeth emerson erica erick fabiana fabiano "
    "fabio fatima felipe fernanda fernando flavia flavio francisca francisco gabriel gabriela geraldo gerson "
    "gilberto gilson giovana giovanni gisele glaucia guilherme gustavo helena helio henrique hugo igor ines "
    "irene isabel isabela ivan ivone jaime jair janaina jaqueline jean jefferson joana joao joaquim joel jonas "
    "jorge jose josefa josiane juarez julia juliana juliano julio jurandir katia laercio laura lauro leandro "
    "leonardo leticia lidia lilian lourdes lucas luciana luciano lucia luis luiz luiza luzia magda manoel manuel "
    "marcela marcelo marcia marcio marcos margarida maria mariana marilene marina mario marisa marlene marta "
    "mateus matheus mauricio mauro michel miguel milton moacir monica nadia natalia neide nelson neusa nilson "
    "nilton nivaldo noemia odair olga orlando osvaldo otavio otto patricia paula paulo pedro priscila rafael "
    "raimundo raquel regiane regina reginaldo renan renata renato ricardo rita roberta roberto robson rodolfo "
    "rodrigo rogerio romulo ronaldo rosa rosana rosangela roseli rubens ruth samuel sandra sandro sebastiana "
    "sebastiao sergio sidnei silvana silvia silvio simone solange sonia sueli suzana tadeu tais tatiana tereza "
    "terezinha thiago tiago valdemar valdir valeria valter vanderlei vanessa vera vicente vilma vinicius vitor "
    "vitoria viviane wagner waldemar walter wanderley washington wellington wesley william wilson yara".split()
)
_RE_GATILHO_DE_NOME = re.compile(
    r"(?i:\b(?:ocupad[oa]s?\s+(?:atualmente\s+)?(?:pel[oa]s?|por)|arrendad[oa]s?\s+(?:a|ao|à|para)|"
    r"(?:em|a)\s+favor\s+de|em\s+nome\s+de|em\s+face\s+de|contra|movid[ao]\s+(?:por|pel[oa])|"
    r"ajuizad[ao]\s+(?:por|pel[oa])|requerid[ao]\s+(?:por|pel[oa])|propriet[áa]ri[oa]s?\s*:?|usufrutu[áa]ri[oa]s?\s*:?|"
    r"(?:executad|exequent|requerent|requerid|devedor|credor|fiduciante|arrendat[áa]ri|comprador|vendedor|"
    r"leiloeir[oa]\s+oficial|leiloeir|depositári|perit)[\wáéíóú]*\s*(?:\([ao]s?\))?\s*:?|"
    r"sr\.|sra\.|senhora?|dr\.|dra\.|esp[óo]lio\s+de|vendeu\s+a|adquirid[oa]\s+por|doad[oa]\s+a))[ ]+"
    rf"(?P<nome>{_NOME})"
)
_RE_NOME_QUALIFICADO = re.compile(
    rf"(?P<nome>{_NOME})(?=\s*,\s*(?i:brasileir|portador|inscrit|casad|solteir|divorciad|vi[úu]v|"
    r"(?:c\.?p\.?f|r\.?g)\b))"
)
_RE_SEQUENCIA = re.compile(_NOME)
_RE_ANTES_DE_LUGAR = re.compile(
    r"(?i)\b(?:rua|r\.|avenida|av\.|estrada|rodovia|alameda|travessa|pra[çc]a|s[íi]tio|fazenda|ch[áa]cara|bairro|"
    r"jardim|vila|parque|s[ãa]o|santo|santa|dom|comarca\s+de|munic[íi]pio\s+de|cidade\s+de)\s+$"
)
NOME_OMITIDO = "[nome omitido]"


def _aparar_nome(nome: str) -> str:
    """Corta o nome capturado na primeira palavra que não é de nome ou no fim de frase."""
    partes = nome.split()
    aceitas: list[str] = []
    for i, parte in enumerate(partes):
        chave = _txt.sem_acento(parte).strip(".")
        inicial = len(chave) == 1 and parte.endswith(".")  # "João A. Silva"
        if chave in _FORA_DO_NOME and not (aceitas and inicial):
            break
        aceitas.append(parte)
        # "Silva." encerra o nome; iniciais ("J.") e "Ltda." não
        if parte.endswith(".") and len(chave) > 1 and chave not in ("s.a", "s/a", "ltda", "cia", "jr"):
            aceitas[-1] = parte.rstrip(".")
            break
    while aceitas and _txt.sem_acento(aceitas[-1]).strip(".") in ("de", "da", "do", "das", "dos", "e", "y", "&"):
        aceitas.pop()
    return " ".join(aceitas).rstrip(",;:-")


def _achar_nomes(texto: str) -> set[str]:
    nomes: set[str] = set()
    for padrao in (_RE_GATILHO_DE_NOME, _RE_NOME_QUALIFICADO):
        for m in padrao.finditer(texto):
            nome = _aparar_nome(m.group("nome"))
            if len(nome.split()) >= 2 and not _INSTITUICAO.match(_txt.sem_acento(nome)):
                nomes.add(nome)
    for m in _RE_SEQUENCIA.finditer(texto):
        partes = m.group(0).split()
        for i, parte in enumerate(partes):
            if _txt.sem_acento(parte) not in _PRENOMES:
                continue
            nome = _aparar_nome(" ".join(partes[i:]))
            antes = texto[max(0, m.start() - 20):m.start()] + " ".join(partes[:i]) + (" " if i else "")
            if len(nome.split()) >= 2 and not _RE_ANTES_DE_LUGAR.search(antes) and not municipios.achar(nome):
                nomes.add(nome)
            break
    return nomes


def _intervalos_de_nomes(n: str, nomes: Iterable[str]) -> list[tuple[int, int]]:
    """Onde os nomes aparecem no texto normalizado (sem ligar para caixa e acento).

    Os nomes são achados por contexto ("executado:", "ocupado por", ", brasileiro") e por
    prenomes comuns. Nome fora desses dois casos pode escapar.
    """
    achados: list[tuple[int, int]] = []
    for nome in nomes:
        alvo = _txt._posicional(nome)[1].split()
        padrao = r"(?<![a-z0-9])" + r"\s+".join(re.escape(p) for p in alvo) + r"(?![a-z0-9])"
        achados.extend(m.span() for m in re.finditer(padrao, n))
    unidos: list[tuple[int, int]] = []
    for ini, fim in sorted(achados):
        if unidos and ini <= unidos[-1][1] + 1:
            unidos[-1] = (unidos[-1][0], max(unidos[-1][1], fim))
        else:
            unidos.append((ini, fim))
    return unidos


# --------------------------------------------------------------------------- #
# O documento como um texto só, com página e frases
# --------------------------------------------------------------------------- #

_RE_INICIO_DE_ITEM = re.compile(
    r"^\s*(?:[^\W\d_][\w ºª./()-]{0,45}:(?!\d)|(?:R|Av|AV)\s*[.\-]\s*\d|[•▪●\-\u2013\u2014]\s|\d{1,2}(?:\.\d{1,2})*\s*[.)\-\u2013]\s+[^\W\d_]|"
    r"(?i:lote)\s+(?:n[º°o.]*\s*)?\d+\s*[-\u2013:])"
)
_RE_PEDE_CONTINUACAO = re.compile(r"(?i)(?:\b(?:do|no|sob|o|pelo|na|da|ao|e|de|ato|registro|n[º°.])|,)\s*$")
_ABREVIATURAS = _enr._ABREVIATURAS | frozenset(
    "s a ltda cia rel min des exmo exma cep tel jr me ri cri of sro".split()
)


# "que se encontra ocupado" não é condição, mas o padrão de hipótese lê todo "se" como tal
_RE_SE_REFLEXIVO = re.compile(r"(?<![-\w])se(?=\s+(?:encontra|encontram|encontrava|encontravam|acha|acham|achava|achavam)\b)")


@dataclass(frozen=True)
class _Frase:
    ini: int
    fim: int
    n: str  # minúsculas, sem acento; mesma posição do original


class _Texto:
    """Texto corrido do documento, com a página de cada posição e a divisão em frases."""

    def __init__(self, doc: DocumentoLido, rotulo: str, url: Optional[str]):
        self.rotulo, self.url = rotulo, url
        repetidas = linhas_repetidas(doc.paginas)
        vistas: set[str] = set()
        pedacos: list[str] = []
        self.inicios: list[int] = []  # posição em que começa cada página
        fronteiras: set[int] = set()
        cabeca: list[str] = []  # começo do documento sem carimbos, para reconhecer o tipo
        tamanho = tamanho_da_cabeca = 0
        for pagina in doc.paginas:
            self.inicios.append(tamanho)
            em_branco, anterior = False, ""
            linhas = unicodedata.normalize("NFC", pagina).split("\n")
            for indice, linha in enumerate(linhas):
                linha = " ".join(linha.split())
                if not linha:
                    em_branco = True
                    continue
                chave = chave_de_linha(linha)
                if chave in repetidas:  # cabeçalho e rodapé contam uma vez só
                    if chave in vistas:
                        continue
                    vistas.add(chave)
                    em_branco = True
                elif tamanho_da_cabeca < 600 and not e_carimbo(linha):
                    cabeca.append(linha)
                    tamanho_da_cabeca += len(linha) + 1
                if em_branco or (_RE_INICIO_DE_ITEM.match(linha) and not _RE_PEDE_CONTINUACAO.search(anterior)):
                    fronteiras.add(tamanho)
                em_branco, anterior = False, linha
                pedacos.append(linha)
                tamanho += len(linha) + 1
        self.orig, self.n = _txt._posicional(mascarar_documentos(" ".join(pedacos)))
        self.cabeca = _txt._posicional(" ".join(cabeca))[1][:600]
        self.nomes = _intervalos_de_nomes(self.n, _achar_nomes(self.orig))
        self.frases = self._dividir(fronteiras)
        self._inicios_de_frase = [f.ini for f in self.frases]

    def _dividir(self, fronteiras: set[int]) -> list[_Frase]:
        cortes = {p: p for p in fronteiras}  # posição do corte -> onde a frase seguinte começa
        for m in _enr._RE_FIM_FRASE.finditer(self.n):
            if m.group(0) == ".":
                anterior = re.search(r"([a-z0-9º]+)$", self.n[max(0, m.start() - 12):m.start()])
                if anterior and anterior.group(1) in _ABREVIATURAS:
                    continue
            cortes[m.start()] = m.end()
        frases: list[_Frase] = []
        inicio = 0
        for corte, proximo in sorted(cortes.items()) + [(len(self.n), len(self.n))]:
            if corte < inicio:
                continue
            a, b = inicio, corte
            while a < b and self.n[a] == " ":
                a += 1
            while b > a and self.n[b - 1] == " ":
                b -= 1
            if b > a:
                frases.append(_Frase(a, b, _RE_SE_REFLEXIVO.sub("  ", self.n[a:b])))
            inicio = proximo
        return frases

    def frase_em(self, pos: int) -> _Frase:
        i = max(0, bisect_right(self._inicios_de_frase, pos) - 1)
        if not self.frases:
            return _Frase(0, len(self.n), self.n)
        return self.frases[i]

    def pagina(self, pos: int) -> int:
        return max(1, bisect_right(self.inicios, pos))

    def sem_nomes(self, ini: int, fim: int) -> str:
        """``orig[ini:fim]`` com todo nome que encostar no intervalo trocado por ``[nome omitido]``."""
        pedacos, pos = [], ini
        for a, b in self.nomes:
            if b <= ini or a >= fim:
                continue
            pedacos.append(self.orig[pos:max(a, pos)] + NOME_OMITIDO)
            pos = b
        pedacos.append(self.orig[pos:fim] if pos < fim else "")
        return "".join(pedacos).strip().replace("\u2014", "-").replace("\u2013", "-")

    def evidencia(self, ini: int, fim: int, foco: Optional[int] = None) -> Evidencia:
        """Evidência do intervalo ``[ini, fim)``; se passar de 240, centra em ``foco``."""
        foco = ini if foco is None else min(max(foco, ini), max(ini, fim - 1))
        a, b = ini, fim
        if fim - ini > TRECHO_MAX:
            a = max(ini, min(foco - 90, fim - (TRECHO_MAX - 6)))
            b = min(fim, a + TRECHO_MAX - 6)
            if a > ini:
                espaco = self.orig.find(" ", a, foco)
                a = espaco + 1 if espaco >= 0 else a
            if b < fim:
                espaco = self.orig.rfind(" ", max(foco, a), b)
                b = espaco if espaco > a else b
        trecho = ("..." if a > ini else "") + self.sem_nomes(a, b) + ("..." if b < fim else "")
        if len(trecho) > TRECHO_MAX:
            trecho = trecho[:TRECHO_MAX - 3].rstrip() + "..."
        return Evidencia(trecho=trecho, fonte=f"{self.rotulo}, p. {self.pagina(foco)}", url=self.url)

    def evidencia_da_frase(self, frase: _Frase, pos: int = 0) -> Evidencia:
        """``pos`` é relativa ao começo da frase."""
        return self.evidencia(frase.ini, frase.fim, frase.ini + pos)


def _registrar(ex: Extracao, campo: str, valor: Any, *evidencias: Evidencia) -> None:
    """Grava um fato; sem evidência ou sem valor, não há fato."""
    if valor is None or valor == "" or valor == [] or not evidencias:
        return
    ex.fatos[campo] = valor
    unicas: list[Evidencia] = []
    for ev in evidencias:
        if ev not in unicas:
            unicas.append(ev)
    ex.evidencias[campo] = unicas[:MAX_EVIDENCIAS]


# --------------------------------------------------------------------------- #
# Processo, vara, natureza e partes
# --------------------------------------------------------------------------- #

_RE_CITACAO = re.compile(
    r"\b(?:agravo|apelacao|recurso\s+especial|resp|aresp|precedente|sumula|acordao|jurisprudencia|relator\w*|rel\.|"
    r"julgad[oa]|stj|stf|tema\s+n?\.?\s*\d)\b"
)
_RE_PROCESSO_PRINCIPAL = re.compile(
    r"\b(?:processo|proc\.|autos|execucao|acao|cumprimento\s+de\s+sentenca|feito)\b"
)
_RE_CNJ_PONTUADO = re.compile(r"(?<![\d.-])\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}(?!\d)")


def _numeros_cnj(n: str) -> list[tuple[int, int, str]]:
    """Números com dígito verificador conferido: ``(início, fim, número formatado)``."""
    achados = []
    for m in _txt._RE_CNJ_FLEX.finditer(n):
        a, dd, aaaa, j, tr, oooo = m.groups()
        numero = f"{a}-{dd}.{aaaa}.{j}.{tr}.{oooo}"
        if _txt.cnj_valido(numero) and 1980 <= int(aaaa) <= 2100:
            achados.append((m.start(), m.end(), numero))
    return achados


def _processo(t: _Texto, ex: Extracao) -> None:
    principais, outros = [], []
    for ini, fim, numero in _numeros_cnj(t.n):
        antes = t.n[max(0, ini - 160):ini]
        marcas = list(_RE_PROCESSO_PRINCIPAL.finditer(antes, max(0, len(antes) - 90)))
        citacoes = list(_RE_CITACAO.finditer(antes))
        # "há agravo pendente nos autos do processo X": o X é o principal
        if numero.endswith(".0000") or (citacoes and not (marcas and marcas[-1].start() > citacoes[-1].start())):
            continue  # segundo grau ou jurisprudência citada
        (principais if marcas else outros).append((ini, fim, numero))
    candidatos = principais or outros
    if not candidatos:
        if _RE_CNJ_PONTUADO.search(t.n) and not _numeros_cnj(t.n):
            ex.avisar("O documento traz número de processo cujos dígitos verificadores não conferem.")
        elif _numeros_cnj(t.n):
            ex.avisar("Os números de processo do documento parecem ser de recursos ou de precedentes citados.")
        return
    ini, fim, numero = candidatos[0]
    frase = t.frase_em(ini)
    _registrar(ex, "processo", numero, t.evidencia(frase.ini, max(frase.fim, fim), ini))
    if len({c[2] for c in principais or outros}) > 1:
        ex.avisar("O documento cita mais de um número de processo; confira qual é o do leilão.")


_RE_VARA = re.compile(
    r"(?:(?<![\d.])(?P<ord>\d{1,2})\s?\.?\s?[ºªoa°]?\.?\s*|\b(?:primeira|segunda|terceira|quarta|quinta)\s+)?"
    r"(?:\bvara\s+(?:civel|unica|do\s+trabalho|federal|da\s+fazenda\s+publica|de\s+execuc\w+\s+fisca\w+|"
    r"de\s+execuc\w+\s+de\s+titulos?\s+extrajudicia\w+|de\s+falencias(?:\s+e\s+recuperac\w+\s+judicia\w+)?|"
    r"da\s+familia\s+e\s+das?\s+sucessoes|judicial|empresarial)(?:\s+e\s+(?:empresarial|criminal|comercial))?\b|"
    r"\bvara(?=\s+(?:d[ae]\s+comarca|do\s+foro)\b))"
)
_RE_LIGA_CIDADE = re.compile(
    r"\s*,?\s*(?:(?:d[aoe]|no|na)\s+)?(?:(?:comarca|foro)\s+(?:regional\s+)?(?:(?:d[aoe]|central)\s+)?|d[eo]\s+)?"
)
_RE_COMARCA = re.compile(r"\b(?:comarca|foro)\s+(?:d[aoe]\s+)?")


def _cidade_apos(t: _Texto, pos: int) -> tuple[Optional[str], int]:
    """Município de SP escrito a partir de ``pos``: ``(nome, fim)``."""
    if re.match(r"capital\b", t.n[pos:pos + 10]):
        return "Capital", pos + len("capital")
    palavras = list(re.finditer(r"[a-z']+(?:-[a-z]+)*\.?", t.n[pos:pos + 60]))[:6]
    if not palavras or palavras[0].start() != 0:
        return None, pos
    for qtd in range(len(palavras), 0, -1):
        fim = pos + palavras[qtd - 1].end()
        trecho = t.orig[pos:fim].rstrip(".")
        if not trecho[:1].isupper():
            return None, pos
        achado = municipios.achar(trecho)
        # a correspondência aproximada não pode engolir palavras a mais
        if achado and len(achado["nome"].split()) == len(trecho.split()):
            return achado["nome"], pos + len(trecho)
    return None, pos


def _vara_e_comarca(t: _Texto, ex: Extracao) -> None:
    for m in _RE_VARA.finditer(t.n):
        antes = t.n[max(0, m.start() - 160):m.start()]
        if _RE_CITACAO.search(antes):
            continue
        frase = t.frase_em(m.start())
        fim = m.end()
        liga = _RE_LIGA_CIDADE.match(t.n, m.end())
        cidade, fim_cidade = _cidade_apos(t, liga.end()) if liga else (None, m.end())
        if cidade:
            fim = fim_cidade
        ev = t.evidencia(frase.ini, max(frase.fim, fim), m.start())
        _registrar(ex, "vara", t.sem_nomes(m.start(), fim), ev)
        if cidade:
            _registrar(ex, "comarca", cidade, ev)
        break
    if "comarca" in ex.fatos:
        return
    for m in _RE_COMARCA.finditer(t.n):
        antes = t.n[max(0, m.start() - 40):m.start()]
        if re.search(r"imoveis|cartorio|registro", antes):
            continue
        cidade, fim = _cidade_apos(t, m.end())
        if cidade:
            frase = t.frase_em(m.start())
            _registrar(ex, "comarca", cidade, t.evidencia(frase.ini, max(frase.fim, fim), m.start()))
            return


_NATUREZAS = (
    ("Execução fiscal", r"execucao\s+fiscal"),
    ("Execução de título extrajudicial", r"execucao\s+(?:de\s+)?titulos?\s+extrajudicia(?:l|is)"),
    ("Execução hipotecária", r"execucao\s+hipotecaria"),
    ("Cumprimento de sentença", r"cumprimento\s+de\s+sentenca"),
    ("Extinção de condomínio", r"extincao\s+(?:de|do)\s+condominio|alienacao\s+judicial\s+de\s+(?:bem\s+|coisa\s+)?comum"),
    ("Falência", r"\bfalencia\s+(?:de|da|do)\b|\bmassa\s+falida\b"),
    ("Reclamação trabalhista", r"reclama(?:cao|toria)\s+trabalhista|execucao\s+trabalhista"),
    ("Inventário", r"(?:acao|autos)\s+d[eo]\s+inventario"),
    ("Ação monitória", r"acao\s+monitoria"),
    ("Ação de cobrança", r"acao\s+de\s+cobranca"),
)
_RE_CONTEXTO_DE_ACAO = re.compile(
    r"\b(?:processo|proc\.|autos|acao|vara|classe|natureza|movid[ao]|ajuizad[ao]|exequente|requerente|massa\s+falida)\b"
)
_RE_EXTRAJUDICIAL = re.compile(r"\b9\.?514\b|\bcredor[a]?\s+fiduciari[oa]\b|\bconsolidacao\s+da\s+propriedade\b")


def _natureza(t: _Texto, ex: Extracao) -> None:
    melhor: Optional[tuple[int, str]] = None
    for rotulo, padrao in _NATUREZAS:
        for m in re.finditer(padrao, t.n):
            frase = t.frase_em(m.start())
            # o nome da ação costuma vir numa frase própria, logo depois de "Processo nº ..."
            em_contexto = (_RE_CONTEXTO_DE_ACAO.search(frase.n)
                           or _RE_CONTEXTO_DE_ACAO.search(t.n[max(0, m.start() - 80):m.start()]))
            if em_contexto and not _enr._RE_HIPOTESE.search(frase.n[:m.start() - frase.ini]):
                if melhor is None or m.start() < melhor[0]:
                    melhor = (m.start(), rotulo)
                break
    if melhor is None and "vara" not in ex.fatos:
        m = _RE_EXTRAJUDICIAL.search(t.n)
        if m:
            melhor = (m.start(), "Alienação fiduciária (leilão extrajudicial)")
    if melhor:
        frase = t.frase_em(melhor[0])
        _registrar(ex, "natureza", melhor[1], t.evidencia_da_frase(frase, melhor[0] - frase.ini))


_RE_EXEQUENTE = re.compile(
    r"(?:(?i:\b(?:exequente|requerente|autora?|credora?\s+fiduci[áa]ri[oa]|comitente(?:\s+vendedor[a]?)?)s?"
    r"\s*(?:\([ao]s?\))?\s*[:\-])|(?i:\b(?:movid[ao]|ajuizad[ao]|requerid[ao])\s+(?:por|pel[oa])\b))[ ]*"
    rf"(?P<nome>{_NOME})"
)
_RE_EXECUTADO = re.compile(
    r"(?i:\b(?:executad[oa]s?|requerid[oa]s?|r[ée]us?|devedor(?:a|es)?(?:\s+fiduciantes?)?|fiduciantes?)"
    r"\s*(?:\([ao]s?\))?\s*[:\-])[ ]*"
    rf"(?P<nome>{_NOME})"
)
_RE_CONTRA = re.compile(rf"(?i:\b(?:contra|em\s+face\s+de|em\s+desfavor\s+de))[ ]+(?P<nome>{_NOME})")


def _nome_de_parte(bruto: str) -> Optional[str]:
    nome = _aparar_nome(bruto)
    partes = nome.split()
    if not partes or _txt.sem_acento(partes[0]).strip(".") in _FORA_DO_NOME:
        return None
    if len(partes) < 2 and not re.search(r"(?i)s[./]a\.?$|ltda", nome):
        return None
    return nome[:120]


def _partes(t: _Texto, ex: Extracao) -> None:
    """Exequente e executado, só quando o documento os rotula. Só saem em ``fatos``."""
    exequente = None
    for m in _RE_EXEQUENTE.finditer(t.orig):
        nome = _nome_de_parte(m.group("nome"))
        if nome:
            frase = t.frase_em(m.start())
            _registrar(ex, "exequente", nome, t.evidencia_da_frase(frase, m.start() - frase.ini))
            exequente = m
            break
    for m in _RE_EXECUTADO.finditer(t.orig):
        nome = _nome_de_parte(m.group("nome"))
        if nome:
            frase = t.frase_em(m.start())
            _registrar(ex, "executado", nome, t.evidencia_da_frase(frase, m.start() - frase.ini))
            return
    if exequente:
        m = _RE_CONTRA.search(t.orig, exequente.end(), exequente.end() + 200)
        nome = _nome_de_parte(m.group("nome")) if m else None
        if nome:
            frase = t.frase_em(m.start())
            _registrar(ex, "executado", nome, t.evidencia_da_frase(frase, m.start() - frase.ini))


# --------------------------------------------------------------------------- #
# Matrícula, cartório e códigos rurais
# --------------------------------------------------------------------------- #

_RE_MATRICULA_ANTERIOR = re.compile(r"\b(?:anterior\w*|origem|oriund\w+|desmembrad\w+|aberta\s+a\s+partir|encerrad\w+)\b")


def _matricula(t: _Texto, ex: Extracao) -> bool:
    """Devolve ``True`` quando o documento parece um catálogo com vários imóveis."""
    mencoes: list[tuple[int, str]] = []
    for m in _txt._RE_MATRICULA.finditer(t.n):
        if _txt._e_matricula_de_leiloeiro(t.n, m) or not _txt._numero_plausivel(m.group("n1")):
            continue
        if _RE_MATRICULA_ANTERIOR.search(t.n[max(0, m.start() - 50):m.start()]):
            continue
        numeros, _ = _txt._lista_de_numeros(t.n, m)
        mencoes.append((m.start(), ", ".join(numeros)))
    numero_geral, cartorio = _txt.extrair_matricula(t.orig)
    if mencoes:
        pos, numero = mencoes[0]
    else:
        numero = numero_geral
        if not numero:
            return False
        chave = numero.split(",")[0].split()[-1]
        achado = re.search(r"(?<!\d)" + r"\.?".join(chave) + r"(?!\d)", t.n)
        if not achado:
            return False
        pos = achado.start()
    frase = t.frase_em(pos)
    ev = t.evidencia_da_frase(frase, pos - frase.ini)
    _registrar(ex, "matricula", numero, ev)
    distintos = {n for _, lista in mencoes for n in lista.split(", ")}
    if len(distintos) > 1 and ex.tipo != "matricula":
        ex.avisar("O documento menciona mais de uma matrícula; confira quais compõem o que vai a leilão.")
    if cartorio:
        nas_frases = [f for f in (frase, *t.frases) if _txt._RE_CARTORIO.search(f.n)]
        if nas_frases:
            f = nas_frases[0]
            _registrar(ex, "cartorio", cartorio, t.evidencia_da_frase(f, _txt._RE_CARTORIO.search(f.n).start()))
    # quatro ou mais matrículas citadas em pontos separados (não numa lista só): catálogo de imóveis
    return ex.tipo != "matricula" and len({lista.split(", ")[0] for _, lista in mencoes}) >= 4


def _codigos_rurais(t: _Texto, ex: Extracao) -> None:
    for campo, extrator in (("car", _txt.extrair_car), ("ccir", _txt.extrair_ccir), ("cib", _txt.extrair_cib)):
        valor = extrator(t.orig)
        if not valor:
            continue
        nucleo = valor[3:] if campo == "car" else valor
        chars = [re.escape(c) for c in nucleo.lower() if c.isalnum()]
        m = re.search(r"[\s.\-/]*".join(chars), t.n)
        if not m:
            continue
        ini = max(0, m.start() - 90)
        espaco = t.n.find(" ", ini, m.start())
        frase = t.frase_em(m.start())
        ini = max(frase.ini, espaco + 1 if ini and espaco >= 0 else ini)
        _registrar(ex, campo, valor, t.evidencia(ini, min(len(t.n), m.end() + 20), m.start()))


# --------------------------------------------------------------------------- #
# Área
# --------------------------------------------------------------------------- #

_RE_AREA_QUE_NAO_E_DO_IMOVEL = re.compile(
    r"\b(?:modulos?\s+(?:rura(?:l|is)|fisca(?:l|is)|minimo)|fracao\s+minima(?:\s+de\s+parcelamento)?|f\.?m\.?p\.?)\b"
    r"[^;|]{0,30}?\d[\d.,]*\s*(?:hectares?|has?|m2|alqueires?)\b"
)
_RE_AREA_PRINCIPAL = re.compile(
    r"\b(?:area\s+(?:total|superficial|de\s+terras?|do\s+imovel|da\s+gleba|da\s+propriedade)|com\s+(?:a\s+)?area\b|"
    r"com\s+\d[\d.,]*\s*(?:hectares?|ha|alqueires?)\b|encerra\w*|perfaz\w*|totaliza\w*|contendo)"
)
_RE_AREA_DE_PARTE = re.compile(r"\b(?:reserva|preservacao|app|servidao|construid\w|edificad\w|desapropriad\w|faixa)\b")
_RE_AREA_ALTERADA = re.compile(r"\b(?:retific\w+|remanescente|passa\s+a\s+(?:ter|contar|possuir))\b")
_RE_DESTAQUE = re.compile(r"\b(?:desmembr\w+|destac\w+|desfalc\w+|desapropria\w+|unifica\w+|fusao)\b")


def _area(t: _Texto, ex: Extracao) -> None:
    candidatas: list[tuple[int, int, _Frase, _txt.AreaLida]] = []
    for frase in t.frases:
        n = _RE_AREA_QUE_NAO_E_DO_IMOVEL.sub(lambda m: " " * len(m.group(0)), frase.n)
        original = t.orig[frase.ini:frase.fim]
        original = "".join(" " if a == " " else b for a, b in zip(n, original))
        lida = _txt.parse_area(original)
        if lida is None:
            continue
        pontos = 3 if _RE_AREA_PRINCIPAL.search(n) else 1
        if re.search(r"\b(?:sitio|fazenda|chacara|gleba|imovel|terras)\b", n):
            pontos += 1
        if _RE_AREA_DE_PARTE.search(n) and not _RE_AREA_PRINCIPAL.search(n):
            pontos -= 2
        if ex.tipo == "matricula" and _RE_AREA_ALTERADA.search(n):
            pontos += 10  # a descrição mais recente substitui a da abertura
        candidatas.append((pontos, frase.ini, frase, lida))
    if not candidatas:
        return
    if ex.tipo == "matricula":
        alteradas = [c for c in candidatas if c[0] >= 10]
        escolhida = max(alteradas, key=lambda c: c[1]) if alteradas else max(candidatas, key=lambda c: (c[0], -c[1]))
    else:
        escolhida = max(candidatas, key=lambda c: (c[0], -c[1]))
    _, _, frase, lida = escolhida
    pos = max(0, t.orig[frase.ini:frase.fim].find(lida.texto))
    ev = t.evidencia_da_frase(frase, pos)
    _registrar(ex, "area_ha", lida.ha, ev)
    _registrar(ex, "area_origem", ex.tipo, ev)
    _registrar(ex, "area_texto", lida.texto, ev)
    _registrar(ex, "area_unidade", lida.unidade, ev)

    outras = [c for c in candidatas if c[0] >= 3 and abs(c[3].ha - lida.ha) > 0.02 * lida.ha]
    if outras:
        ex.avisar("O documento traz mais de uma medida de área; confira qual é a do imóvel.")
    if ex.tipo == "matricula" and _RE_DESTAQUE.search(t.n):
        ex.avisar("A matrícula menciona desmembramento, destaque ou unificação; a área atual precisa de conferência.")
    if lida.unidade == "alqueire":
        texto = _txt.sem_acento(frase.n[pos:pos + len(lida.texto) + 20])
        if not re.search(r"paulista|mineiro|goiano|geometrico", texto):
            ex.avisar("A área está em alqueires sem indicar o tipo; a conversão supõe o alqueire paulista (2,42 ha).")


# --------------------------------------------------------------------------- #
# Avaliação, lance, comissão, parcelamento e praças
# --------------------------------------------------------------------------- #

_RE_PALAVRA_AVALIACAO = re.compile(r"\b(?:avaliad[oa]s?|avaliac(?:ao|oes)|avalio|avaliamos|valor\s+de\s+mercado)\b")
# no laudo o total costuma vir sem a palavra "avaliação"
_RE_PALAVRA_AVALIACAO_DO_LAUDO = re.compile(
    _RE_PALAVRA_AVALIACAO.pattern
    + r"|\bvalor\s+(?:total|final)(?:\s+d[oe]\s+(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade))?\b"
    + r"|\bvalor\s+d[oe]\s+(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade)\b"
)
_RE_DATA_DO_LAUDO = re.compile(r"\bdata\s+d[aoe]\s+(?:avaliacao|vistoria|laudo)\s*[:\-]?\s*")
_RE_ATUALIZADO_DEPOIS = re.compile(r"\s*\(?\s*(?:valor\s+)?(?:ja\s+)?atualizad")
_RE_REAIS = re.compile(r"r\s?\$\s*\d[\d.]*(?:,\d{1,2})?(?:\s*(?:mil|milhao|milhoes)\b)?")
_RE_DATA = (_txt._RE_DATA_NUM, _txt._RE_DATA_EXTENSO)
_RE_MES_ANO = re.compile(
    r"(?<![\d/])(?:0?[1-9]|1[0-2])/(?:19|20)\d{2}\b|"
    r"\b(?:janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"
    r"\s*(?:/|de\s+)\s*(?:19|20)\d{2}\b"
)


def _datas(t: _Texto, ini: int, fim: int) -> list[tuple[int, int, Any]]:
    """Datas completas do intervalo: ``(início, fim, datetime)``."""
    achadas = sorted(
        (m for padrao in _RE_DATA for m in padrao.finditer(t.n, ini, fim)), key=lambda m: m.start()
    )
    saida, anterior = [], ini
    for m in achadas:
        if m.start() < anterior:
            continue
        lida = _txt.parse_data_hora(t.orig[max(anterior, m.start() - 30):m.end() + 30])
        anterior = m.end()
        if lida:
            saida.append((m.start(), m.end(), lida))
    return saida


# "58,15% do valor da avaliação (R$ ...)": o que vem antes da palavra é uma fração dela
_RE_FRACAO_ANTES_DA_AVALIACAO = re.compile(
    r"(?:%|\bpor\s+cento|\bmetade|\bdois\s+tercos)\s*(?:\([^)]*\)\s*)?(?:(?:d[oa]|sobre\s+[oa]|ao)\s+)?"
    r"(?:(?:valor|preco)\s+(?:atualizad[oa]\s+)?(?:d[aeo]\s+)?)?"
    r"(?:(?:ultim[oa]|respectiv[oa]|referid[oa]|mencionad[oa])\s+)?$"
)
# o que separa a palavra do valor quando este é o montante da fração, e não a avaliação
_RE_MONTANTE_DA_FRACAO = re.compile(
    r"(?:\s+atualizad[oa])?\s*[,;]?\s*(?:\(\s*)?(?:(?:ou\s+seja|isto\s+e|equivalente\s+a|correspondente\s+a|"
    r"que\s+corresponde\s+a|no\s+valor\s+de)\s*[,:]?\s*)?"
)


# "avaliado em R$ 100.000,00, em 10/01/2025. Atualizado para R$ 110.000,00, em 05/06/2026"
_RE_ATUALIZADO_PARA = re.compile(r"\W*(?:(?:valor|montante)\s+)?atualizad[oa]s?\b[^$.;]{0,60}?(?=r\s?\$)")


def _avaliacao(t: _Texto, ex: Extracao) -> None:
    candidatas: dict[int, tuple[int, float, _Frase]] = {}  # posição do "R$" -> (pontos, valor, frase)
    ultima: Optional[tuple[int, int]] = None  # frase e posição da última candidata
    palavra = _RE_PALAVRA_AVALIACAO_DO_LAUDO if ex.tipo == "laudo" else _RE_PALAVRA_AVALIACAO
    for i, frase in enumerate(t.frases):
        chaves = list(palavra.finditer(frase.n))
        if not chaves:
            # a atualização pode vir na frase seguinte à da avaliação, sem repetir a palavra
            inicio = _RE_ATUALIZADO_PARA.match(frase.n) if ultima and ultima[0] == i - 1 else None
            m = _RE_REAIS.match(frase.n, inicio.end()) if inicio else None
            valor = _txt.parse_brl(t.orig[frase.ini + m.start():frase.ini + m.end()]) if m else None
            if valor and valor >= 100:
                candidatas[frase.ini + m.start()] = (4, valor, frase)
            continue
        anterior = 0  # fim do valor anterior na mesma frase
        for m in _RE_REAIS.finditer(frase.n):
            desde_o_anterior, anterior = frase.n[anterior:m.start()], m.end()
            if re.match(r"\s*(?:por|/)\s*(?:ha\b|hectare|alqueire|m2)", frase.n[m.end():]):
                continue  # preço unitário
            entre = None
            de_fracao = False  # a "avaliação" citada vem precedida de um percentual
            for chave in chaves:
                if 0 <= m.start() - chave.end() <= 120:
                    de_fracao = bool(_RE_FRACAO_ANTES_DA_AVALIACAO.search(
                        frase.n[max(0, chave.start() - 60):chave.start()]))
                    entre = frase.n[chave.end():m.start()]
                    contexto = frase.n[max(0, chave.start() - 40):m.start()]
                elif 0 <= chave.start() - m.end() <= 30 and entre is None:
                    entre = frase.n[m.end():chave.start()]
                    contexto = frase.n[max(0, m.start() - 40):chave.end() + 20]
            if entre is None:
                continue
            if re.search(r"%|\blances?\b|\bleilao\b|\bpraca\b|comiss|debito|iptu|\bitr\b|minim|parcela|entrada|multa", entre):
                continue
            if de_fracao and _RE_MONTANTE_DA_FRACAO.fullmatch(entre):
                continue
            pontos = 1
            # "atualizada" vale para o valor que vem depois dela, não para o antigo que a antecede
            if "atualizad" in desde_o_anterior or _RE_ATUALIZADO_DEPOIS.match(frase.n, m.end()):
                pontos = 4
            elif re.search(r"valor\s+(?:d[ae]\s+)?avalia|valor\s+total|valor\s+de\s+mercado|avaliad|avalio|avaliamos", contexto):
                pontos = 2
            if de_fracao:
                pontos = 0  # só vale se o documento não disser a avaliação em outro lugar
            if re.search(r"benfeitoria|terra\s+nua|construc|cada\b", contexto):
                pontos -= 2
            elif ex.tipo == "laudo" and re.search(r"total|mercado", contexto):
                pontos += 3
            valor = _txt.parse_brl(t.orig[frase.ini + m.start():frase.ini + m.end()])
            if valor and valor >= 100:
                candidatas[frase.ini + m.start()] = (pontos, valor, frase)
                ultima = (i, frase.ini + m.start())
    if not candidatas:
        return
    pos, (pontos, valor, frase) = max(candidatas.items(), key=lambda c: (c[1][0], -c[0]))
    if pontos < 0:
        ex.avisar("Só há valores de partes do imóvel (benfeitorias ou terra nua); o total não foi identificado.")
        return
    ev = t.evidencia_da_frase(frase, pos - frase.ini)
    _registrar(ex, "avaliacao", valor, ev)
    if any(abs(v - valor) > 0.01 and p >= 1 for p, v, _ in candidatas.values()):
        ex.avisar(
            "O documento traz mais de um valor ligado à avaliação; "
            + ("foi usado o atualizado." if pontos == 4 else "confira qual vale.")
        )
    datas = [d for d in _datas(t, frase.ini, frase.fim)
             if abs(d[0] - pos) <= 120 and not re.search(r"leilao|praca|pregao", t.n[min(d[1], pos):max(d[0], pos)])]
    # valor atualizado: o original é o que vem logo antes, e a data que conta é a da avaliação original
    antes = [p for p, (pts, v, _) in candidatas.items()
             if pontos == 4 and pts >= 1 and p < pos and pos - p <= 400 and abs(v - valor) > 0.01]
    if antes:
        p0 = max(antes)
        f0 = candidatas[p0][2]
        _registrar(ex, "avaliacao_original", candidatas[p0][1], t.evidencia_da_frase(f0, p0 - f0.ini))
        fim = min(f0.fim, pos) if f0 is frase else f0.fim
        marca = t.n.find("atualizad", p0, fim)
        da_original = [d for d in _datas(t, p0, fim if marca < 0 else marca) if d[0] - p0 <= 160]
        if da_original:
            datas, pos = da_original[:1], da_original[0][0]
            frase = f0
    if datas:
        d = min(datas, key=lambda d: abs(d[0] - pos))
        _registrar(ex, "avaliacao_data", d[2].date().isoformat(), t.evidencia(frase.ini, frase.fim, d[0]))
    else:
        rotulada = _RE_DATA_DO_LAUDO.search(t.n) if ex.tipo == "laudo" else None
        proximas = _datas(t, rotulada.end(), min(len(t.n), rotulada.end() + 40)) if rotulada else []
        if proximas:
            f = t.frase_em(rotulada.start())
            _registrar(ex, "avaliacao_data", proximas[0][2].date().isoformat(),
                       t.evidencia(f.ini, max(f.fim, proximas[0][1]), proximas[0][0]))
        elif _RE_MES_ANO.search(frase.n):
            ex.avisar("A data da avaliação só informa mês e ano; não foi registrada como data.")


_RE_ROTULO_PRACA = re.compile(
    r"(?<![\d.,/])\b(?P<n>1|2|primeir[oa]|segund[oa])\s?\.?\s?[ºªoa°]?\.?\s*\(?\s*(?:e\s+ultim[oa]\s+)?"
    r"(?:leilao|praca|pregao|hasta)\b"
)


def _ordem_da_praca(rotulo: str) -> int:
    return 1 if rotulo[0] in ("1", "p") else 2


def _rotulos_de_praca(n: str) -> list[re.Match[str]]:
    """Rótulos de cada praça; o "2º" de "1º e 2º leilão" é título e não conta."""
    return [m for m in _RE_ROTULO_PRACA.finditer(n)
            if not re.search(r"(?:\b1\s?\.?\s?[ºªoa°]?|primeir[oa])\s*(?:e|/)\s*$", n[max(0, m.start() - 14):m.start()])]


def _pracas(t: _Texto, ex: Extracao) -> None:
    rotulos = _rotulos_de_praca(t.n)
    pracas: dict[int, dict] = {}
    evidencias: list[Evidencia] = []
    for i, m in enumerate(rotulos):
        ordem = _ordem_da_praca(m.group("n"))
        if ordem in pracas:
            continue
        fim = min(m.end() + 280, rotulos[i + 1].start() if i + 1 < len(rotulos) else len(t.n))
        datas = [d for d in _datas(t, m.end(), fim)
                 if not re.search(r"avalia|atualiz|matricula|publica", t.n[max(m.end(), d[0] - 35):d[0]])]
        if not datas:
            continue
        praca = {"n": ordem, "data": iso(datas[0][2])}
        ultimo = datas[0]
        if len(datas) > 1:
            entre = t.n[datas[0][1]:datas[1][0]]
            if len(entre) <= 120 and re.search(r"encerr|termin|\bate\b|fech|\ba\s*$", entre):
                praca = {"n": ordem, "inicio": iso(datas[0][2]), "data": iso(datas[1][2])}
                ultimo = datas[1]
        pracas[ordem] = praca
        frase = t.frase_em(m.start())
        evidencias.append(t.evidencia(frase.ini, max(frase.fim, ultimo[1]), m.start()))
    if not pracas:
        return
    lista = [pracas[n] for n in sorted(pracas)]
    if len(lista) == 2 and lista[1]["data"] < lista[0]["data"]:
        ex.avisar("As datas das praças parecem fora de ordem; confira no edital.")
    _registrar(ex, "pracas", lista, *evidencias)


_RE_PCT_DA_AVALIACAO = re.compile(
    r"(?<![\d,.])(?P<pct>\d{2}(?:,\d{1,2})?)\s*(?:%|por\s+cento)\s*(?:\([^)]*\)\s*)?(?:d[oa]|sobre\s+[oa]|ao)\s+"
    r"(?:(?:valor|preco)\s+(?:d[aeo]\s+)?)?(?:(?:ultim[oa]|respectiv[oa])\s+)?avaliac"
)
_RE_PCT_DE_LANCE = re.compile(
    r"\blances?\b[^.;%]{0,60}?(?:inferior(?:es)?\s+a|minim\w+(?:\s+(?:de|sera|correspondente\s+a|sera\s+de))?|"
    r"a\s+partir\s+de)\s*(?<![\d,.])(?P<pct>\d{2}(?:,\d{1,2})?)\s*(?:%|por\s+cento)"
)
_RE_METADE_DA_AVALIACAO = re.compile(r"\b(?P<pct>metade)\s+do\s+(?:valor\s+d[ae]\s+)?avaliac")


_RE_RESSALVA = re.compile(r"\b(?:exceto|salvo|ressalvad[oa]s?|com\s+excecao|a\s+excecao)\b")


def _lance_minimo(t: _Texto, ex: Extracao) -> None:
    rotulos = [(m.start(), _ordem_da_praca(m.group("n"))) for m in _rotulos_de_praca(t.n)]
    achados: list[tuple[int, int, float]] = []  # (pontos, posição, percentual)
    for padrao in (_RE_PCT_DA_AVALIACAO, _RE_PCT_DE_LANCE, _RE_METADE_DA_AVALIACAO):
        for m in padrao.finditer(t.n):
            frase = t.frase_em(m.start())
            # a ressalva que vem depois ("exceto nos casos de reserva de quota-parte") não muda o piso
            ressalva = _RE_RESSALVA.search(frase.n, max(0, m.end() - frase.ini))
            contexto = frase.n[:ressalva.start()] if ressalva else frase.n
            if re.search(r"parcel|entrada|comissao|quota|parte\s+ideal|fracao|caucao|multa", contexto):
                continue
            pct = 50.0 if m.group("pct") == "metade" else float(m.group("pct").replace(",", "."))
            if not 0 < pct < 100:
                continue
            anteriores = [o for p, o in rotulos if m.start() - 350 <= p <= m.start()]
            pontos = 0
            if anteriores and anteriores[-1] == 2:
                pontos = 3
            elif re.search(r"nao\s+(?:serao|sera)\s+(?:aceit|admitid)\w+\s+lances?\s+inferior", frase.n) and not anteriores:
                pontos = 1
            if pontos:
                achados.append((pontos, m.start("pct"), pct))
    if not achados:
        return
    _, pos, pct = max(achados, key=lambda a: (a[0], -a[1]))
    frase = t.frase_em(pos)
    _registrar(ex, "lance_minimo_pct", pct, t.evidencia_da_frase(frase, pos - frase.ini))
    if len({a[2] for a in achados}) > 1:
        ex.avisar("O edital traz mais de um percentual mínimo para o 2º leilão; confira qual vale.")


_RE_COMISSAO = (
    re.compile(r"\bcomiss(?:ao|oes)\b[^.;%]{0,100}?(?<![\d,.])(?P<pct>\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|por\s+cento)"),
    re.compile(r"(?<![\d,.])(?P<pct>\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|por\s+cento)\s*(?:\([^)]*\)\s*)?"
               r"[^.;%]{0,50}?\b(?:de|a\s+titulo\s+de)\s+comissao\b"),
)


def _comissao(t: _Texto, ex: Extracao) -> None:
    achados: list[tuple[int, float]] = []
    for padrao in _RE_COMISSAO:
        for m in padrao.finditer(t.n):
            frase = t.frase_em(m.start())
            if "permanencia" in frase.n or re.search(r"nao\s+(?:ha|havera|sera\s+devida)\b", frase.n):
                continue
            pct = float(m.group("pct").replace(",", "."))
            if 0 < pct <= 20:
                achados.append((m.start("pct"), pct))
    if not achados:
        return
    pos, pct = min(achados)
    frase = t.frase_em(pos)
    _registrar(ex, "comissao_pct", pct, t.evidencia_da_frase(frase, pos - frase.ini))
    if len({a[1] for a in achados}) > 1:
        ex.avisar("O documento traz percentuais de comissão diferentes; confira qual vale.")


_RE_PARCELA = re.compile(r"\bparcelad[oa]s?\b|\bparcelamento\b|\bparcelas?\b|\bprestac(?:ao|oes)\b|\bart(?:igo)?\.?\s*895\b")
_RE_PAGAMENTO = re.compile(r"arremat|pagamento|\blance|proposta|\bpreco\b|\bsaldo\b|\bentrada\b|a\s+vista|adquir|compra")
_RE_PARCELA_DE_OUTRA_COISA = re.compile(
    r"parcelamento\s+(?:d[oe]\s+(?:solo|debito|divida|credito)|de\s+(?:debitos|dividas|solo)|fiscal|tributario|irregular|rural)|"
    r"(?:fracao|modulo)\s+minim\w+\s+de\s+parcelamento"
)
_RE_SEM_PARCELAMENTO = re.compile(
    r"\bnao\s+(?:(?:sera|e|serao|sao|havera|ha|se)\s+)?(?:admit|permit|aceit|possibilidade)[^.;]{0,50}?(?:parcel|prestac)|"
    r"\b(?:vedad[oa]|proibid[oa])\b[^.;]{0,30}?(?:parcel|prestac)|\bsem\s+(?:possibilidade\s+de\s+)?parcelamento\b|"
    r"\b(?:parcelamento|pagamento\s+parcelado)\b[^.;]{0,30}?\bnao\s+(?:sera\s+|e\s+)?(?:admitid|permitid|aceit)|"
    r"\b(?:somente|apenas|exclusivamente|obrigatoriamente)\s+a\s+vista\b"
)


def _parcelamento(t: _Texto, ex: Extracao) -> None:
    admitido: list[_Frase] = []
    negado: list[_Frase] = []
    for frase in t.frases:
        n = _RE_PARCELA_DE_OUTRA_COISA.sub(" ", frase.n)
        if _RE_SEM_PARCELAMENTO.search(n) and _RE_PAGAMENTO.search(n):
            negado.append(frase)
        elif _RE_PARCELA.search(n) and _RE_PAGAMENTO.search(n):
            admitido.append(frase)
    if admitido and negado:
        ex.avisar("O documento tem cláusulas que admitem e que negam parcelamento; leia as condições de pagamento.")
        return
    if negado:
        _registrar(ex, "parcelamento", "Não admitido: o edital indica pagamento sem parcelamento.",
                   t.evidencia_da_frase(negado[0]))
        return
    if not admitido:
        return
    entrada = parcelas = None
    escolhidas: list[_Frase] = []
    for frase in admitido:
        e = re.search(
            r"(?:entrada|sinal|a\s+vista)\b[^.;%]{0,50}?(?<![\d,.])(\d{1,2})\s*%|"
            r"(?<![\d,.])(\d{1,2})\s*%\s*(?:\([^)]*\)\s*)?[^.;%]{0,30}?(?:de\s+entrada|a\s+vista|de\s+sinal)", frase.n)
        p = re.search(r"(?<![\d,.])(\d{1,3})\s*(?:\([^)]*\)\s*)?(?:parcelas|prestacoes|meses|vezes)\b", frase.n)
        if e and entrada is None:
            entrada = e.group(1) or e.group(2)
            escolhidas.append(frase)
        if p and parcelas is None:
            parcelas = p.group(1)
            escolhidas.append(frase)
    partes = []
    if entrada:
        partes.append(f"entrada de {entrada}%")
    if parcelas:
        partes.append(f"saldo em até {parcelas} parcelas")
    valor = "Admitido" + (": " + "; ".join(partes) if partes else " (condições no trecho do edital)") + "."
    _registrar(ex, "parcelamento", valor, *[t.evidencia_da_frase(f) for f in (escolhidas or admitido[:1])])


# --------------------------------------------------------------------------- #
# Ocupação e georreferenciamento
# --------------------------------------------------------------------------- #

_RE_TERMO_DE_OCUPACAO = re.compile(
    r"\b(?:des)?ocupad[oa]s?\b|\bdesabitad|\binvadid|\bhabitad|\blocad[oa]|\balugad|\barrendad|\bocupantes?\b|\bmoradores\b|"
    r"\binvasores\b|\bposseiros\b|\bocupacao\b|\bposse\s+(?:livre|direta\s+de\s+terceiros|de\s+terceiros)|\bvag[oa]\b|"
    r"\bvazi[oa]\b|livres?\s+de\s+pessoas"
)
_RE_OCUPACAO_GENERICA = re.compile(
    r"eventua|porventura|ocupad[oa]s?\s+ou\b|ou\s+desocupad|estado\s+(?:de\s+)?(?:ocupacao|conservacao)|"
    r"preferencia|ocupante\s+nao\s+esta\s+dispensado|habilitacao|independentemente"
)
_RE_DESOCUPACAO_DE_PRAXE = re.compile(r"\bdesocupacao\b")
_RE_SEM_OCUPANTES = re.compile(
    r"\bnao\s+(?:ha|possui|tem|existem?|constam?|foram\s+(?:encontrados|identificados|constatados))\s+"
    r"(?:(?:quaisquer|a\s+presenca\s+de)\s+)?(?:ocupantes?|moradores|invasores|posseiros|ocupacao)\b"
)


# "área ocupada por pastagem" fala do uso do solo; "a região é ocupada por sítios", da vizinhança
_RE_OCUPADO_POR_USO = re.compile(
    r"\s+(?:(?:em\s+sua\s+(?:maioria|maior\s+parte|totalidade)|predominantemente|principalmente|parcialmente|"
    r"totalmente|quase\s+tod[ao]|quase\s+totalmente|atualmente)\s+)?(?:por|com|de)\s+"
    r"(?:(?:um|uma|uns|umas|o|a|os|as|sua|seu)\s+)?(?:propriedades|pastage|pasto|lavoura|cultur|plantac|plantio|"
    r"vegetac|mata\b|matas\b|floresta|eucalipt|cana\b|cafe\b|citr|laranja|soja|milho|reflorest|benfeitoria|"
    r"construc|edificac|capoeira|brejo|varzea|reserva|app\b|area|residencia|chacara|sitio|fazenda|industria|"
    r"comercio|galpo|estrada|represa|lago|acude)"
)
_RE_SUJEITO_VIZINHANCA = re.compile(
    r"\b(?:regiao|entorno|vizinhanca|arredores|bairro|redondezas?|circunvizinhanca|municipio|cidade)\b[^.;:]{0,70}$"
)


def _termo_de_ocupacao(n: str) -> tuple[Optional[re.Match[str]], str]:
    """Primeiro termo da frase que fala da ocupação do imóvel, e a frase sem os que não falam."""
    pos = 0
    while True:
        m = _RE_TERMO_DE_OCUPACAO.search(n, pos)
        if not m:
            return None, n
        titulo = re.match(r"\s*:(?!\s*(?:sim\b|pel[oa]s?\b|por\b))", n[m.end():m.end() + 12])  # "IMÓVEL OCUPADO: a desocupação será..."
        fora = (titulo or _RE_OCUPADO_POR_USO.match(n, m.end())
                or (m.group(0).startswith("ocupad") and _RE_SUJEITO_VIZINHANCA.search(n[:m.start()])))
        if not fora:
            return m, n
        n = n[:m.start()] + " " * (m.end() - m.start()) + n[m.end():]
        pos = m.end()


def _ocupacao(t: _Texto, ex: Extracao) -> None:
    achados: dict[str, list[tuple[_Frase, int]]] = {}
    praxe = False
    for frase in t.frases:
        m, n = _termo_de_ocupacao(frase.n)
        if not m:
            praxe = praxe or bool(_RE_DESOCUPACAO_DE_PRAXE.search(frase.n))
            continue
        generica = _RE_OCUPACAO_GENERICA.search(n)
        if (generica and generica.start() < m.start() + 20) or _RE_GENERICA.search(n[max(0, m.start() - 60):m.start()]) or _enr._RE_HIPOTESE.search(n[max(0, m.start() - 100):m.start()]):
            continue
        presente = re.sub(r"\bencontrava(-se)?\b", r"encontra\1", n)
        presente = re.sub(r"\b(?:se\s+)?(?:estava|achava(?:-se)?)\b", "esta", presente)
        # "não possui ocupantes": texto.detectar_ocupacao só enxerga o "possui ocupantes"
        presente = _RE_SEM_OCUPANTES.sub("sem ocupantes", presente)
        estado = _txt.detectar_ocupacao(presente)
        if estado:
            achados.setdefault(estado, []).append((frase, m.start()))
    if len(achados) == 2:
        ex.avisar("O documento afirma ocupação e desocupação em pontos diferentes; confirme no local.")
        evs = [t.evidencia_da_frase(f, p) for f, p in achados["ocupado"][:MAX_EVIDENCIAS]]
        ex.sinais.add("ocupado")
        ex.evidencias_sinais["ocupado"] = evs
        ex.certeza_sinais["ocupado"] = "baixa"
        return
    if not achados:
        if praxe:
            ex.avisar("O documento trata da desocupação por cláusula geral, sem dizer se o imóvel está ocupado.")
        return
    estado, ocorrencias = next(iter(achados.items()))
    evs = [t.evidencia_da_frase(f, p) for f, p in ocorrencias[:MAX_EVIDENCIAS]]
    _registrar(ex, "ocupacao", estado, *evs)
    if estado == "ocupado":
        ex.sinais.add("ocupado")
        ex.evidencias_sinais["ocupado"] = evs
        ex.certeza_sinais["ocupado"] = "alta"


_RE_COM_GEO = re.compile(
    r"\bgeo[\s-]?r{1,2}eferenciad[oa]s?\b|\bgeo[\s-]?r{1,2}eferenciamento\s+(?:ja\s+)?(?:averbado|certificado|realizado|"
    r"concluido|aprovado)\b|\baverbac\w+\s+d[oe]\s+geo[\s-]?r{1,2}eferenciamento\b|"
    r"\bcertificad[oa]\s+(?:pelo|no|junto\s+ao)\s+(?:incra|sigef)\b|\bcertificacao\s+(?:d[oe]\s+|pelo\s+)?(?:incra|sigef)\b"
)
_RE_GEO_A_FAZER = re.compile(
    r"\b(?:devera\w*|dever|exig\w+|necessar\w+|providenciar|regularizar|cargo|conta|precisa\w*|sera\s+necessari\w+|antes\s+de)\b"
)
_RE_NEGACAO_PERTO = re.compile(r"\b(?:nao|sem|falta|ausencia|pendente|carece)\b[^.;,]{0,30}$")


def _georreferenciamento(t: _Texto, ex: Extracao) -> None:
    com: list[tuple[_Frase, int]] = []
    sem: list[tuple[_Frase, int]] = []
    for frase in t.frases:
        if _enr._sem_georreferenciamento([frase.n]):
            if not _geo_declarado_ausente(frase.n):
                continue  # atribuir a providência ao comprador não prova que falta
            m = _enr._RE_SEM_GEO.search(frase.n)
            sem.append((frase, m.start() if m else 0))
            continue
        for m in _RE_COM_GEO.finditer(frase.n):
            if (_RE_NEGACAO_PERTO.search(frase.n[:m.start()]) or _enr._hipotetico(frase.n, m.start())
                    or _RE_GEO_A_FAZER.search(frase.n)):
                continue
            com.append((frase, m.start()))
            break
    if com and sem:
        ex.avisar("O documento traz indicações opostas sobre georreferenciamento; confira na matrícula e no SIGEF.")
    elif com or sem:
        escolhidas = com or sem
        _registrar(ex, "georreferenciado", bool(com), *[t.evidencia_da_frase(f, p) for f, p in escolhidas])


# --------------------------------------------------------------------------- #
# Vegetação nativa
# --------------------------------------------------------------------------- #

_VEGETACAO_NATIVA = r"(?:vegetacao|mata|floresta|cobertura\s+(?:vegetal|florestal))\s+nativa"
_RE_PCT_DE_VEGETACAO = (
    re.compile(
        rf"(?<![\d.,])(?P<pct>\d{{1,3}}(?:[.,]\d+)?)\s*%\s*(?:\([^)]*\)\s*)?(?:d[aeo]\s+)?(?:sua\s+)?(?:area\s+)?"
        rf"(?:total\s+)?(?:(?:e|esta|sao|estao)\s+)?(?:de\s+|com\s+|em\s+|(?:cobert|compost|ocupad|constituid)[ao]s?\s+"
        rf"(?:por|de|com)\s+)?(?:area\s+de\s+)?{_VEGETACAO_NATIVA}"),
    re.compile(
        rf"{_VEGETACAO_NATIVA}\s+(?:em|de|correspondente\s+a|equivalente\s+a|ocupa(?:ndo)?|cobr(?:e|indo))\s+"
        rf"(?:cerca\s+de\s+|aproximadamente\s+)?(?P<pct>\d{{1,3}}(?:[.,]\d+)?)\s*%"),
)
_RE_TODA_EM_VEGETACAO = re.compile(
    rf"\b(?:toda\s+a|totalidade\s+da)\s+area\b[^.;]{{0,60}}?\b(?:compost|cobert|ocupad|constituid)[ao]s?\s+"
    rf"(?:por|de|com)\s+{_VEGETACAO_NATIVA}"
)
VEGETACAO_QUE_LIMITA = 50.0  # a partir deste percentual a vegetação nativa vira ponto de atenção


def _vegetacao_nativa(t: _Texto, ex: Extracao) -> None:
    """Percentual do imóvel coberto por vegetação nativa, quando o documento o declara."""
    achados: list[tuple[float, Evidencia]] = []
    for frase in t.frases:
        for padrao in _RE_PCT_DE_VEGETACAO:
            m = padrao.search(frase.n)
            if m and not _enr._negado(frase.n, m.start()) and not _RE_GENERICA.search(frase.n[:m.start()]):
                pct = _txt.parse_numero_br(m.group("pct"))
                if pct and 0 < pct <= 100:
                    achados.append((float(pct), t.evidencia_da_frase(frase, m.start())))
                break
        else:
            m = _RE_TODA_EM_VEGETACAO.search(frase.n)
            if m and not _enr._negado(frase.n, m.start()) and not _RE_GENERICA.search(frase.n[:m.start()]):
                achados.append((100.0, t.evidencia_da_frase(frase, m.start())))
    if not achados:
        return
    maior = max(pct for pct, _ in achados)
    _registrar(ex, "vegetacao_nativa_pct", maior, *[ev for pct, ev in achados if pct == maior])


# --------------------------------------------------------------------------- #
# Frases: negação em enumeração e cláusulas de praxe
# --------------------------------------------------------------------------- #

_RE_NEGACAO_VERBAL = re.compile(r"^(?:nao\b|livres?\b|desembaracad|isent)")
_RE_VERIFICAR = re.compile(
    r"\b(?:cab\w+|compet\w+|dever\w+|incumb\w+)\b[^.;]{0,90}?\b(?:verificar|pesquisar|consultar|apurar|certificar|"
    r"informar-se|se\s+informar|inteirar|vistoriar|examinar|tomar\s+conhecimento|cientificar)|"
    r"\brecomenda-?se\b|\bsendo\s+de\s+responsabilidade\b[^.;]{0,60}\b(?:verificar|pesquisa|consulta)"
)
_RE_GENERICA = re.compile(
    r"(?<![-\w])(?:caso|nos\s+casos|na\s+hipotese|nas\s+hipoteses|se\s+houver|havendo|porventura|acaso|eventual\w*|"
    r"eventuais|na\s+eventualidade|quando\s+for|quando\s+(?:houver|existir|se\s+tratar)|se\s+for\s+o\s+caso|"
    r"se\s+existente\w*|(?:em\s+se\s+)?tratando-?\s?se\s+de|em\s+se\s+tratando\s+de|se\s+se\s+tratar\s+de|"
    r"pode(?:ra|rao|m)?\s+(?:estar|haver|existir|ter|ser)|possivelmente|provavelmente)(?![-\w])"
)
# art. 843 do CPC: o bem indivisível vai inteiro a leilão e a cota do coproprietário sai do preço
_RE_QUOTA_SOBRE_O_PRODUTO = re.compile(
    r"\bart(?:igo)?\.?\s*843\b|\bsobre\s+o\s+produto\s+d[ae]\s+(?:alienacao|arrematacao|venda)\b"
)
_RE_REGRA_EM_TESE = re.compile(r"\b(?:podera|poderao|tera|terao|devera|deverao|assegurad\w+)\b")
_RE_CITA_LEI = re.compile(r"\bart(?:igo)?s?\.?\s*\d|\blei\s+(?:n[º.o]*\s*)?\d|\bestatuto\s+da\s+terra\b|\bcodigo\s+(?:civil|de\s+processo)\b")


def _negado_em_lista(frase: str, pos: int) -> bool:
    """"Não há penhora, arrendamento ou usufruto": a negação alcança todos os itens.

    Complementa ``enriquecer._negado``, que de propósito para na vírgula.
    """
    antes = frase[max(0, pos - 150):pos]
    negacoes = list(_enr._RE_NEGACAO.finditer(antes))
    if not negacoes:
        return False
    negacao = negacoes[-1]
    entre = antes[negacao.end():]
    if _enr._RE_FIM_NEGACAO.search(entre) or re.search(r"\d|%|:|\b(?:fracao|parte\s+ideal)\b", entre):
        return False
    if not re.search(r"(?:,|\bou\b|\bnem\b|\be\b)\s*(?:de\s+|qualquer\s+)?$", entre):
        return False
    return bool(_RE_NEGACAO_VERBAL.match(negacao.group(0))) or bool(re.search(r"\b(?:ou|nem)\b", entre + frase[pos:pos + 80]))


def _padroes_do_sinal(sinal: str) -> tuple[re.Pattern[str], ...]:
    return {
        "fracao_ideal": (_enr._RE_FRACAO_TERMO, _enr._RE_FRACAO_PERCENTUAL, _enr._RE_FRACAO_ORDINARIA,
                         _enr._RE_FRACAO_DECLARADA),
        "direitos_possessorios": (_enr._RE_DIREITOS, _enr._RE_CESSAO, _enr._RE_POSSE),
        "nua_propriedade": (_enr._RE_NUA, _enr._RE_USUFRUTO),
        "maior_area": (_enr._RE_MAIOR_AREA,),
        "arrendamento": (_enr._RE_ARRENDAMENTO,),
        "sem_matricula": (_enr._RE_SEM_MATRICULA,),
        "debitos_arrematante": (_enr._RE_DEBITO,),
        "passivo_ambiental": (_enr._RE_AMBIENTAL, _enr._RE_ORGAO_AMBIENTAL),
        "sem_georreferenciamento": (_enr._RE_SEM_GEO,),
        "indisponibilidade": (_enr._RE_INDISPONIBILIDADE,),
        "penhoras_multiplas": (_enr._RE_PENHORAS_DECLARADAS, _enr._RE_GRAVAME_DE_TERCEIRO, _enr._RE_PENHORA),
        "recurso_pendente": (_enr._RE_RECURSO, _enr._RE_ACAO),
        "condominio_rural": (_enr._RE_CONDOMINIO_CHACARAS, _enr._RE_LOTE_DE_LOTEAMENTO, _enr._RE_FRACAO_EM_CONDOMINIO),
    }.get(sinal, ())


def _ancora(sinal: str, frase: str) -> int:
    """Posição, na frase, do termo que acionou o sinal (para o recorte e os filtros)."""
    posicoes = [m.start() for p in _padroes_do_sinal(sinal) for m in [p.search(frase)] if m]
    return min(posicoes) if posicoes else 0


# sinais cujos termos costumam vir enumerados numa só negação
_NEGADOS_EM_ENUMERACAO = ("arrendamento", "nua_propriedade", "direitos_possessorios")


def _tudo_negado(sinal: str, frase: str) -> bool:
    """"Livre de arrendamento, parceria ou comodato": cada termo da frase está sob a negação.

    ``enriquecer._negado`` para na vírgula e leria "parceria" como afirmada.
    """
    if sinal not in _NEGADOS_EM_ENUMERACAO:
        return False
    posicoes = [m.start() for p in _padroes_do_sinal(sinal) for m in p.finditer(frase)]
    return bool(posicoes) and all(_enr._negado(frase, p) or _negado_em_lista(frase, p) for p in posicoes)


def _detecta(sinal: str, frase: str, original: str) -> bool:
    """Roda sobre uma frase o detector do sinal que está em ``enriquecer``."""
    if sinal == "passivo_ambiental":
        return _enr._passivo_ambiental([frase], original)
    if sinal == "condominio_rural":
        return _enr._condominio_rural([frase], None)
    if sinal == "sem_matricula":
        return _enr._sem_matricula([frase])
    return _enr._DETECTORES[sinal]([frase])


def _depois_de(padrao: re.Pattern[str], frase: str, pos: int) -> bool:
    """A fórmula ``padrao`` começa antes da posição (e portanto a governa)?"""
    m = padrao.search(frase)
    return bool(m) and m.start() <= pos


def _julgar(sinal: str, frase: str, pos: int, tipo: str) -> Optional[str]:
    """"alta", "baixa" ou "tese" (pode indicar) ou ``None`` (cláusula que não afirma nada sobre o imóvel)."""
    if _negado_em_lista(frase, pos) or _tudo_negado(sinal, frase):
        return None
    if (sinal == "fracao_ideal" and _RE_QUOTA_SOBRE_O_PRODUTO.search(frase)
            and not _enr._RE_FRACAO_PERCENTUAL.search(frase) and not re.search(r"\b(?:apenas|somente)\b", frase)):
        return None
    if sinal == "passivo_ambiental" and _so_custo_de_desmatar(frase):
        return None
    if sinal == "debitos_arrematante":
        # "regularização de CCIR, ITR... por conta do adquirente" não diz que há dívida
        so_regularizacao = "regulariza" in frase and not re.search(r"\b(?:debitos?|dividas?)\b", frase)
        return "baixa" if so_regularizacao or _RE_GENERICA.search(frase) else "alta"
    if sinal == "sem_georreferenciamento" and not _geo_declarado_ausente(frase):
        return "baixa"  # cláusula que só passa a providência ao comprador
    # só o que vem depois de "cabe ao interessado verificar" é que fica em aberto
    if _depois_de(_RE_VERIFICAR, frase, pos) or _RE_GENERICA.search(frase[max(0, pos - 120):pos]):
        return None
    if sinal in ("arrendamento", "nua_propriedade", "direitos_possessorios", "recurso_pendente", "fracao_ideal"):
        if _RE_CITA_LEI.search(frase) and _RE_REGRA_EM_TESE.search(frase):
            return "tese"
        if "preferencia" in frase and sinal == "arrendamento":
            return "tese"
    if sinal == "passivo_ambiental":
        concreto = re.search(r"embarg|auto\s+de\s+infracao|\bmultas?\b|\btac\b|termo\s+de\s+ajustamento|degradad|desmatamento", frase)
        if not concreto and re.search(r"arrematante|adquirente|comprador", frase):
            return "baixa"
    if tipo == "matricula" and sinal in ("fracao_ideal", "direitos_possessorios"):
        return "tese"  # pode ser uma transmissão antiga, e não o que se vende agora
    if tipo == "matricula" and sinal == "maior_area":
        # "destacado de área maior" na matrícula conta a origem do imóvel, que já tem matrícula própria
        m = _enr._RE_MAIOR_AREA.search(frase)
        if m and _RE_ORIGEM_EM_AREA_MAIOR.match(m.group(0)):
            return None
        return "baixa"
    return "alta"


_RE_ORIGEM_EM_AREA_MAIOR = re.compile(r"(?:destacad|desmembrad|extraid)[oa]s?\s+d[ea]\b")


def _so_custo_de_desmatar(frase: str) -> bool:
    """"Os custos para desmatamento deverão ser computados": fala do que custaria, não de infração."""
    termos = {m.group(0) for m in _enr._RE_AMBIENTAL.finditer(frase)}
    return (termos == {"desmatamento"} and not _enr._RE_ORGAO_AMBIENTAL.search(frase)
            and bool(re.search(r"\b(?:custos?|depreciacao|fator|necessidade|autorizacao|licenca|licenciamento)\b", frase))
            and not re.search(r"\b(?:ilegal|irregular|autuad|embarg|multa|constatad|infrac)", frase))


def _geo_declarado_ausente(frase: str) -> bool:
    """A frase diz que falta o georreferenciamento (e não só quem deve providenciá-lo)?"""
    return any(re.search(r"\b(?:nao|sem|falta|ausencia|pendente)\b", m.group(0))
               for m in _enr._RE_SEM_GEO.finditer(frase))


_FORCA_DA_CERTEZA = {"tese": 1, "baixa": 2, "alta": 3}


def _rebaixar(ex: Extracao, sinais: Optional[Iterable[str]] = None) -> None:
    """Passa a "pode indicar" os sinais dados (todos, se nenhum for dado); o que já era tese continua tese."""
    for sinal in list(ex.certeza_sinais if sinais is None else sinais):
        if ex.certeza_sinais.get(sinal) != "tese":
            ex.certeza_sinais[sinal] = "baixa"


def _anotar_sinal(ex: Extracao, sinal: str, certeza: str, evidencias: list[Evidencia]) -> None:
    if not evidencias:
        return
    ex.sinais.add(sinal)
    atuais = ex.evidencias_sinais.get(sinal, [])
    if certeza == "alta" and ex.certeza_sinais.get(sinal) != "alta":
        novas = evidencias + atuais
    else:
        novas = atuais + evidencias
    unicas: list[Evidencia] = []
    for ev in novas:
        if ev not in unicas:
            unicas.append(ev)
    ex.evidencias_sinais[sinal] = unicas[:MAX_EVIDENCIAS]
    if _FORCA_DA_CERTEZA[certeza] > _FORCA_DA_CERTEZA.get(ex.certeza_sinais.get(sinal, ""), 0):
        ex.certeza_sinais[sinal] = certeza


# redações de edital que o padrão do anúncio não cobre; saem sempre como "pode indicar"
_RE_PARTE_DO_BEM = re.compile(
    r"\b(?:parte|quinhao)\s+(?:de|correspondente\s+a|equivalente\s+a)\s+\d{1,2}(?:[.,]\d+)?\s*%|\bmeacao\b"
)
_RE_PARTE_RESGUARDADA = re.compile(r"resguard|reserv|respeit|preserv|produto|preco|reserva\s+legal|mata|pastage")


def _sinais(t: _Texto, ex: Extracao, sinais: Iterable[str]) -> None:
    for sinal in sinais:
        if sinal == "penhoras_multiplas":
            continue  # depende do conjunto dos ônus
        if sinal == "indisponibilidade" and ex.tipo == "matricula":
            continue  # na matrícula vale a lista de ônus em vigor, não a menção a ato já cancelado
        for frase in t.frases:
            original = t.orig[frase.ini:frase.fim]
            if not _detecta(sinal, frase.n, original):
                continue
            pos = _ancora(sinal, frase.n)
            certeza = _julgar(sinal, frase.n, pos, ex.tipo)
            if certeza:
                _anotar_sinal(ex, sinal, certeza, [t.evidencia_da_frase(frase, pos)])
    if "fracao_ideal" in sinais:
        for frase in t.frases:
            m = _RE_PARTE_DO_BEM.search(frase.n)
            if (m and not _RE_PARTE_RESGUARDADA.search(frase.n) and not _negado_em_lista(frase.n, m.start())
                    and not _enr._negado(frase.n, m.start()) and not _RE_GENERICA.search(frase.n[:m.start()])):
                certeza = "tese" if m.group(0) == "meacao" else "baixa"
                _anotar_sinal(ex, "fracao_ideal", certeza, [t.evidencia_da_frase(frase, m.start())])
    # na matrícula com atos separados quem decide é a lista de atos em vigor
    if "nua_propriedade" in ex.sinais and not (ex.tipo == "matricula" and _atos(t)) and any(_enr._RE_USUFRUTO_EXTINTO.search(f.n) for f in t.frases):
        ex.certeza_sinais["nua_propriedade"] = "baixa"
        ex.avisar("O documento menciona usufruto extinto ou cancelado; confira na matrícula se ainda há usufruto.")


# --------------------------------------------------------------------------- #
# Ônus e gravames
# --------------------------------------------------------------------------- #

_TIPOS_DE_ONUS = (
    ("hipoteca", "Hipoteca", r"\bhipotec(?:as?|ad[oa]s?|ou)\b"),
    ("penhora", "Penhora", r"\bpenhoras?\b"),
    ("usufruto", "Usufruto", r"\busufruto\b"),
    ("indisponibilidade", "Indisponibilidade",
     r"\bindisponibilidades?\b(?!\s+d[eo]\s+(?:sistema|site|energia|internet|portal))"),
    ("alienacao_fiduciaria", "Alienação fiduciária",
     r"\balienacao\s+fiduciaria\b|\bpropriedade\s+fiduciaria\b|\balienad[oa]\s+fiduciariamente\b|\balienou\s+fiduciariamente\b"),
    ("servidao", "Servidão", r"\bservidao\b|\bservidoes\b"),
    ("arrolamento", "Arrolamento", r"\barrolamento\b(?!\s+sumario)(?!\s+d[eo]\s+(?:inventario|espolio))"),
    ("acao_averbada", "Averbação de ação",
     r"\bajuizamento\s+d[ae]\s+(?:acao|execucao)\b|\baverbacao\s+premonitoria\b|\bexistencia\s+d[ae]\s+acao\b"),
)
_ORDEM_DE_ONUS = [chave for chave, _, _ in _TIPOS_DE_ONUS]
_ROTULO_DE_ONUS = {chave: rotulo for chave, rotulo, _ in _TIPOS_DE_ONUS}
_RE_REF_ATO = re.compile(r"(?<![a-z0-9])(?P<t>r|av)\s*[.\-]?\s*0*(?P<n>\d{1,3})(?![\d./]\d)(?![a-z])")
# só formas inequívocas: tirar da lista um ônus em vigor é o erro mais caro ("quitação" e "baixa"
# soltas aparecem em quem constitui a garantia e em nome de lugar)
_RE_CANCELA = re.compile(
    r"\b(?:cancelamento|cancelad[oa]s?|cancela-se|cancelo|baixa\s+d[aeo]s?|baixad[oa]s?|levantamento|levantad[oa]s?|"
    r"extincao(?!\s+d[eo]\s+condominio)|extint[oa]s?|liberacao\s+d[aeo]s?)\b"
)
_RE_ONUS_DE_PRAXE = re.compile(
    r"\bintimad|\bcientificad|\bcredor(?:es)?\s+(?:hipotecari|fiduciari|pignoratici|com\s+penhora|concorrent)|"
    r"\btitular(?:es)?\s+d[eo]\s*:?\s*(?:usufruto|uso|servidao|enfiteuse|direito)|\busufruto,\s*(?:d[eo]\s+)?uso\b|"
    r"\bart(?:igo)?s?\.?\s*(?:889|804|799|1\.?499|895)\b|"
    r"garantid[oa]s?\b[^.;]{0,60}?\bpor\s+hipoteca|"
    r"hipoteca\s+(?:judicial\s+)?(?:sobre|d[oe])\s+(?:o\s+)?(?:proprio|imovel\s+arrematado)|"
    r"\bcaucao\b|\bparcelamento\b|\bprestac|\bextingu\w+-?se\b"
)
# título de cláusula que fala de ônus em geral: "BAIXA PENHORAS, DEMAIS ÔNUS E TRIBUTOS:"
_RE_TITULO_SOBRE_ONUS = re.compile(
    r"\b(?:baixa|cancelamento|levantamento|extincao|sub-?rogacao|responsabilidade|demais|eventuais|tributos)\b"
)
# a servidão só conta quando o texto a afirma; "estradas e servidões de passagem" é item de tabela
_RE_SERVIDAO_AFIRMADA = re.compile(
    r"\b(?:instituid|constituid|averbad|registrad|gravad|onerad|sujeit|atravessad|cortad)\w*|\bem\s+favor\b|"
    r"\badministrativa\b|\b(?:ha|existem?|possui|constam?)\b"
)
# gravame do próprio processo: "em favor de ... (exequente da presente ação)", "referente aos autos da presente ação"
_RE_DESTE_PROCESSO = re.compile(
    r"\(\s*(?:(?:or)?a\s+|o\s+)?exequentes?\b|\b(?:em|a)\s+favor\s+d[oa]s?\s+(?:ora\s+)?exequentes?\b|"
    r"\b(?:ora|credor[a]?)\s+exequentes?\b|\bexequentes?\s+(?:d[ae]st[ae]s?|d[ao]s?\s+presentes?|nest[ae]s?)\b|"
    r"\bpresente\s+(?:acao|execucao|feito|demanda|processo)\b|\b(?:destes|nestes|dos\s+presentes)\s+autos\b|"
    r"\b(?:dest[ae]|nest[ae])\s+(?:processo|feito|acao|execucao)\b|\bexequenda\b"
)
_DESTE_PROCESSO = ("a deste processo", "em favor do exequente")


def _e_deste_processo(janela: str, processo: Optional[str]) -> bool:
    """O gravame descrito na janela é o do próprio processo do leilão?

    Havendo número de processo, ele decide; sem número, valem as fórmulas ("exequente da presente
    ação", "destes autos"), desde que o trecho não fale de outro processo.
    """
    numeros = {numero for _, _, numero in _numeros_cnj(janela)}
    if numeros:
        return bool(processo) and numeros == {processo}
    if re.search(r"\boutr[oa]s?\b|\b(?:processo|autos)\s+n", janela):
        return False
    return bool(_RE_DESTE_PROCESSO.search(janela))


def _mencoes_de_onus(frase: str) -> list[tuple[int, int, str]]:
    return sorted((m.start(), m.end(), chave) for chave, _, padrao in _TIPOS_DE_ONUS for m in re.finditer(padrao, frase))


def _so_gravames_deste_processo(frase: str, processo: Optional[str]) -> bool:
    """A frase só fala da penhora ou da hipoteca do próprio processo?"""
    mencoes = _mencoes_de_onus(frase)
    proprias = 0
    for i, (_, fim, chave) in enumerate(mencoes):
        if chave not in ("penhora", "hipoteca"):
            continue
        proxima = mencoes[i + 1][0] if i + 1 < len(mencoes) else len(frase)
        if not _e_deste_processo(frase[fim:min(proxima, fim + 140)], processo):
            return False
        proprias += 1
    return proprias > 0


def _ref(m: re.Match[str]) -> str:
    return ("R." if m.group("t") == "r" else "Av.") + m.group("n")


@dataclass
class _Onus:
    chave: str
    refs: tuple[str, ...]
    evidencia: Evidencia
    detalhes: list[str] = field(default_factory=list)

    def frase(self) -> str:
        complemento = [", ".join(self.refs)] if self.refs else []
        complemento += self.detalhes
        return _ROTULO_DE_ONUS[self.chave] + (f" ({', '.join(complemento)})" if complemento else "")


def _ref_junto(frase: str, ini: int, fim: int) -> Optional[str]:
    """Ato a que a menção se refere: "R.5 - hipoteca", "penhora (R.7)", "hipoteca registrada no R.3"."""
    for m in reversed(list(_RE_REF_ATO.finditer(frase, max(0, ini - 30), ini))):
        if re.fullmatch(r"[\s.:/\-)\d]{0,14}(?:(?:de|da)\s+)?", frase[m.end():ini]):
            return _ref(m)
    m = _RE_REF_ATO.search(frase, fim, fim + 70)
    if m and not re.search(r"\b(?:hipotec|penhor|usufruto|indisponib|alienac|servidao|arrolamento|ajuizamento)", frase[fim:m.start()]):
        return _ref(m)
    return None


def _onus_do_texto(t: _Texto, ex: Extracao) -> list[_Onus]:
    """Ônus afirmados nas frases (edital, laudo e, na falta dos atos, matrícula)."""
    achados: list[_Onus] = []
    cancelados: set[str] = set()
    cancelamento_solto = False
    for frase in t.frases:
        mencoes = _mencoes_de_onus(frase.n)
        titulo = re.match(r"[^:]{1,60}:", frase.n)
        if titulo and (_RE_REF_ATO.search(titulo.group(0)) or len(titulo.group(0).split()) > 8):
            titulo = None  # "R.5 - hipoteca em favor do banco: ..." afirma o ônus
        for i, (ini, fim, chave) in enumerate(mencoes):
            anterior = mencoes[i - 1][1] if i else 0
            proxima = mencoes[i + 1][0] if i + 1 < len(mencoes) else len(frase.n)
            antes, depois = frase.n[max(anterior, ini - 40):ini], frase.n[fim:min(proxima, fim + 60)]
            ref = _ref_junto(frase.n, ini, fim)
            # cláusula de praxe só alcança o que vem depois dela: "hipoteca, cujo credor será intimado" fica
            if _depois_de(_RE_ONUS_DE_PRAXE, frase.n, ini) or _depois_de(_RE_VERIFICAR, frase.n, ini):
                continue
            if not ref and re.match(r"\s*(?:se\s+)?extingu", frase.n[fim:]):
                continue
            if titulo and fim < titulo.end():
                # a menção está no título da cláusula: só vale se o que vem depois afirma o ônus
                resto = frase.n[titulo.end():]
                if (_RE_TITULO_SOBRE_ONUS.search(titulo.group(0)) or _RE_GENERICA.search(resto[:120])
                        or _RE_ONUS_DE_PRAXE.search(resto)):
                    continue
            # a hipótese vem antes do cancelamento: "caso haja penhoras, serão baixadas" não cancela nada
            if not ref and _RE_GENERICA.search(frase.n[:ini]):
                continue
            if chave == "servidao" and not ref and not _RE_SERVIDAO_AFIRMADA.search(frase.n):
                continue
            if _RE_CANCELA.search(antes) or re.match(r"[^,;]{0,45}?" + _RE_CANCELA.pattern, depois):
                if ref:
                    cancelados.add(ref)
                else:
                    cancelamento_solto = True
                continue
            # "consulte a Central de Indisponibilidade" e "indisponibilidade do sistema" não são gravame
            if chave == "indisponibilidade" and (
                _enr._RE_INDISP_DE_OUTRA_COISA.match(frase.n, ini)
                or _enr._RE_INDISP_DESCARTAR_ANTES.search(frase.n[:ini])
                or _enr._RE_PARTICIPACAO_VEDADA.search(frase.n)
            ):
                continue
            ressalvado = re.search(_RE_RESSALVA.pattern + r"[^.;:]{0,30}$", frase.n[:ini])
            if not ressalvado and (_enr._negado(frase.n, ini, 70, lista=True) or _RE_GENERICA.search(frase.n[:ini])
                                   or re.search(r"\bsem\s*$|\blivres?\s+de\b[^.;:]{0,60}$", antes)):
                continue
            detalhes = []
            janela = frase.n[fim:min(proxima, fim + 140)]
            if chave in ("penhora", "hipoteca", "acao_averbada") and _e_deste_processo(janela, ex.fatos.get("processo")):
                detalhes.append(_DESTE_PROCESSO[1] if chave == "hipoteca" else _DESTE_PROCESSO[0])
            elif chave == "penhora" and re.match(r"\s*(?:exequenda|destes\b|deste\b|desta\b)", depois):
                detalhes.append(_DESTE_PROCESSO[0])
            achados.append(_Onus(chave, (ref,) if ref else (), t.evidencia_da_frase(frase, ini), detalhes))
    if cancelamento_solto:
        ex.avisar("O documento menciona cancelamento de ônus sem indicar o ato; confira quais continuam em vigor.")
    return [o for o in achados if not (o.refs and o.refs[0] in cancelados)]


# -- atos da matrícula ------------------------------------------------------- #

_RE_ATO = re.compile(
    r"(?<![a-z0-9])(?P<t>r|av)\s*[.\-]\s*0*(?P<n>\d{1,3})(?P<mat>\s*[/\-]\s*(?:m[.\s\-]*)?\d[\d.]*)?(?!\d)"
)
_RE_REFERENCIA_ANTES = re.compile(
    r"(?:\b(?:do|no|sob|o|pelo|na|da|ao|ato|registro|registrad[oa]|averbacao|averbad[oa]|objeto|n[º.]?)|,|\be)\s*$"
)


@dataclass
class _Ato:
    ref: str
    ini: int
    fim: int
    n: str  # texto do ato sem o cabeçalho


def _atos(t: _Texto) -> list[_Ato]:
    """Separa a matrícula em atos (R.1, Av.2...). A numeração é uma só e crescente."""
    inicios = {f.ini for f in t.frases}
    cabecalhos: list[re.Match[str]] = []
    ultimo = 0
    for m in _RE_ATO.finditer(t.n):
        numero = int(m.group("n"))
        antes = t.n[max(0, m.start() - 20):m.start()]
        referencia = bool(_RE_REFERENCIA_ANTES.search(antes))
        cabeca = m.start() in inicios or (m.group("mat") is not None) or bool(re.match(r"\s*[-:]\s|\s*,?\s*em\s+\d", t.n[m.end():m.end() + 12]))
        if referencia or not cabeca or numero <= ultimo:
            continue
        ultimo = numero
        cabecalhos.append(m)
    atos = []
    for i, m in enumerate(cabecalhos):
        fim = cabecalhos[i + 1].start() if i + 1 < len(cabecalhos) else len(t.n)
        atos.append(_Ato(_ref(m), m.start(), fim, t.n[m.end():fim]))
    return atos


def _tipos_no_ato(n: str) -> list[tuple[int, str]]:
    achados = []
    for chave, _, padrao in _TIPOS_DE_ONUS:
        for m in re.finditer(padrao, n):
            if not _enr._negado(n, m.start(), 70, lista=True):
                achados.append((m.start(), chave))
                break
    return sorted(achados)


def _onus_da_matricula(t: _Texto, ex: Extracao, atos: list[_Ato]) -> list[_Onus]:
    """Ônus em vigor: os atos que os criam menos os que os cancelam."""
    ativos: list[_Onus] = []
    nao_vinculado = False
    for ato in atos:
        cabeca = ato.n[:160]
        tipos = _tipos_no_ato(ato.n)
        cancela = _RE_CANCELA.search(cabeca)
        # "hipoteca ... para quitação da dívida" constitui, não cancela
        if cancela and (not tipos or cancela.start() < tipos[0][0] or re.match(r"[^.;]{0,40}?" + _RE_CANCELA.pattern, ato.n[tipos[0][0]:])):
            if re.search(r"\bparcial", cabeca):
                ex.avisar(f"A matrícula traz cancelamento parcial ({ato.ref}); o ônus foi mantido na lista.")
                continue
            chaves = {c for _, c in tipos}
            refs = {_ref(m) for m in _RE_REF_ATO.finditer(ato.n)}
            refs |= {("R." if m.group(1) == "registro" else "Av.") + m.group(2)
                     for m in re.finditer(r"\b(registro|averbacao)\s+(?:n[º.o]*\s*)?0*(\d{1,3})\b(?![./]\d)", ato.n)}
            alvos = [o for o in ativos if o.refs[0] in refs]
            if not alvos:
                for chave in chaves:
                    do_tipo = [o for o in ativos if o.chave == chave]
                    if len(do_tipo) == 1:
                        alvos.extend(do_tipo)
                    elif do_tipo:
                        nao_vinculado = True
                if not chaves:
                    nao_vinculado = True
            for alvo in alvos:
                if alvo in ativos:
                    ativos.remove(alvo)
            continue
        fim_ev = min(ato.fim, ato.ini + 4000)
        if re.search(r"\bconsolidacao\s+da\s+propriedade\b|\bconsolidad[ao]\s+a\s+propriedade\b", cabeca):
            for o in ativos:
                if o.chave == "alienacao_fiduciaria":
                    o.detalhes.append(f"propriedade consolidada no credor pela {ato.ref}")
                    o.evidencia = t.evidencia(ato.ini, fim_ev, ato.ini)
            continue
        if not tipos:
            continue
        posicao, chave = tipos[0]
        chaves = [chave]
        if chave != "usufruto" and re.search(r"\b(?:reserva\w*|institui\w+)\s+(?:de\s+|do\s+|o\s+)?usufruto\b", ato.n):
            chaves.append("usufruto")
        detalhes = []
        numeros = _numeros_cnj(ato.n)
        if chave in ("penhora", "indisponibilidade") and numeros:
            detalhes.append(f"processo {numeros[0][2]}")
        if chave == "penhora":
            fracao = _percentuais_de_fracao(ato.n)
            if len(fracao) == 1:
                detalhes.append(f"sobre parte ideal de {_pct(next(iter(fracao)))}")
        # a cópia de edital que lista os atos diz qual é o gravame do próprio processo; a certidão não diz
        if chave in ("penhora", "hipoteca", "acao_averbada") and not numeros and _e_deste_processo(ato.n[posicao:posicao + 200], None):
            detalhes.append(_DESTE_PROCESSO[1] if chave == "hipoteca" else _DESTE_PROCESSO[0])
        inicio = ato.ini + len(t.n[ato.ini:ato.fim]) - len(ato.n)
        for c in chaves:
            ativos.append(_Onus(c, (ato.ref,), t.evidencia(ato.ini, fim_ev, inicio + posicao), list(detalhes)))
    if nao_vinculado:
        ex.avisar("Há cancelamento na matrícula que não foi possível ligar a um ato; os ônus foram mantidos na lista.")
    return ativos


def _registrar_onus(ex: Extracao, onus: list[_Onus]) -> None:
    com_ato = {o.chave for o in onus if o.refs}
    vistos: dict[tuple, _Onus] = {}
    for o in onus:
        if not o.refs and o.chave in com_ato:
            continue  # menção genérica a um ônus já identificado pelo ato
        atual = vistos.setdefault((o.chave, o.refs), o)
        if atual is not o:
            atual.detalhes += [d for d in o.detalhes if d not in atual.detalhes]
    ordenados = sorted(
        vistos.values(),
        key=lambda o: (_ORDEM_DE_ONUS.index(o.chave), int(o.refs[0].split(".")[1]) if o.refs else 0),
    )
    if not ordenados:
        return
    ex.fatos["onus"] = [o.frase() for o in ordenados]
    ex.evidencias["onus"] = list(dict.fromkeys(o.evidencia for o in ordenados))[:12]


_RE_OUTRAS_PENHORAS = re.compile(
    r"\boutras\s+penhoras\b|\bpenhoras\s+(?:(?:de|em|oriundas?\s+de|decorrentes?\s+de|provenientes?\s+de)\s+)"
    r"outr[oa]s\s+(?:processos|acoes|execucoes|juizos|credores|feitos)\b"
)


def _indisponibilidade(ex: Extracao, onus: list[_Onus]) -> None:
    """Indisponibilidade entre os ônus em vigor: sinal próprio, com o trecho do ônus como evidência."""
    evidencias = list(dict.fromkeys(o.evidencia for o in onus if o.chave == "indisponibilidade"))
    if evidencias:
        _anotar_sinal(ex, "indisponibilidade", "alta", evidencias[:MAX_EVIDENCIAS])


def _penhoras_multiplas(t: _Texto, ex: Extracao, onus: list[_Onus]) -> None:
    """Outros credores sobre o imóvel: várias penhoras, hipoteca ou garantias somadas.

    A indisponibilidade tem sinal próprio (:func:`_indisponibilidade`) e não entra nesta conta.
    """
    do_processo = [o for o in onus if any(d in _DESTE_PROCESSO for d in o.detalhes)]
    gravames = {(o.chave, o.refs): o for o in onus
                if o.chave in ("penhora", "hipoteca", "arrolamento", "acao_averbada") and o not in do_processo}
    lista = list(gravames.values())
    processo = ex.fatos.get("processo")
    frases = [f for f in t.frases
              if not (_RE_ONUS_DE_PRAXE.search(f.n) or _RE_VERIFICAR.search(f.n) or _RE_GENERICA.search(f.n)
                      or _so_gravames_deste_processo(f.n, processo))]
    declaradas = ex.tipo != "matricula" and (
        _enr._penhoras_multiplas([f.n for f in frases])
        or any(True for _ in _enr._afirmacoes([f.n for f in frases], _RE_OUTRAS_PENHORAS, lista=True)))
    penhoras = [o for o in lista if o.chave == "penhora"]
    hipotecas = [o for o in lista if o.chave == "hipoteca"]
    evidencias = list(dict.fromkeys(o.evidencia for o in hipotecas + lista))
    if not evidencias and declaradas:
        padroes = _padroes_do_sinal("penhoras_multiplas")
        citam = [f for f in frases if any(p.search(f.n) for p in padroes)]
        afirmam = [f for f in citam if _enr._penhoras_multiplas([f.n])]
        evidencias = [t.evidencia_da_frase(f, _ancora("penhoras_multiplas", f.n)) for f in afirmam or citam]
    com_ato = [o for o in lista if o.refs]
    acoes = [o for o in com_ato if o.chave == "acao_averbada"]  # ação de outro credor averbada na matrícula
    # identificada a penhora do próprio processo, outra penhora com ato próprio já é de outro credor
    de_outro = [o for o in com_ato if o.chave == "penhora"] if any(o.chave == "penhora" for o in do_processo) else []
    if acoes or de_outro:
        evidencias = list(dict.fromkeys([o.evidencia for o in acoes + de_outro] + evidencias))
    if declaradas or hipotecas or acoes or de_outro or len(penhoras) >= 3:
        _anotar_sinal(ex, "penhoras_multiplas", "alta", evidencias[:MAX_EVIDENCIAS])
    elif len(com_ato) >= 2 or any(o.chave == "acao_averbada" for o in lista):
        _anotar_sinal(ex, "penhoras_multiplas", "baixa", evidencias[:MAX_EVIDENCIAS])


# --------------------------------------------------------------------------- #
# Débitos e fração ideal
# --------------------------------------------------------------------------- #

_RE_SUB_ROGA = re.compile(
    r"sub[\s-]?rog\w*[^.;]{0,80}\b(?:preco|lance|produto|valor)\b|\b(?:preco|produto)\b[^.;]{0,60}sub[\s-]?rog|"
    r"\b(?:debitos?|tributos?|iptu|itr)\b[^.;]{0,100}sub[\s-]?rog|sub[\s-]?rog\w*[^.;]{0,80}\b(?:debitos?|tributos?)\b"
)


def _debitos(t: _Texto, ex: Extracao) -> None:
    partes, evidencias = [], []
    arrematante = ex.evidencias_sinais.get("debitos_arrematante", [])
    em_hipotese = arrematante and ex.certeza_sinais.get("debitos_arrematante") != "alta"
    if arrematante and not em_hipotese:
        partes.append(f"Ao arrematante: \"{arrematante[0].trecho}\"")
        evidencias.extend(arrematante)
    for frase in t.frases:
        m = _RE_SUB_ROGA.search(frase.n)
        if m and re.search(r"debito|tributo|iptu|\bitr\b|divida|sub[\s-]?rog\w*\s+no\s+preco", frase.n):
            ev = t.evidencia_da_frase(frase, m.start())
            if ev not in evidencias:
                partes.append(f"Sub-rogação no preço: \"{ev.trecho}\"")
                evidencias.append(ev)
            break
    for frase in t.frases:
        m = re.search(r"\b(?:debitos?|dividas?)\b[^.;]{0,80}?r\s?\$\s*\d", frase.n)
        if m and not re.search(r"avalia|lance", frase.n[m.start():m.end()]):
            ev = t.evidencia_da_frase(frase, m.start())
            if ev not in evidencias:
                partes.append(f"Valor informado: \"{ev.trecho}\"")
                evidencias.append(ev)
            break
    if em_hipotese:  # a regra geral vem primeiro; a hipótese, depois
        partes.append(f"Ao arrematante, em hipótese que o documento prevê: \"{arrematante[0].trecho}\"")
        evidencias.extend(ev for ev in arrematante if ev not in evidencias)
    if partes:
        _registrar(ex, "debitos", " ".join(partes), *evidencias)


_EXTENSO_DE_FRACAO = {"metade": 50.0, "um terco": 33.33, "dois tercos": 66.67, "um quarto": 25.0,
                      "um quinto": 20.0, "um sexto": 16.67}
_BEM_DE_FRACAO = r"(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade|terreno|area|nua)"
_RE_FRACAO_PCT = (
    re.compile(r"\b(?:parte|fracao|quota|cota|metade)(?:[\s-]+(?:ideal|parte))?\b[^.;%]{0,45}?(?<![\d,.])"
               r"(\d{1,2}(?:[.,]\d{1,4})?)\s*(?:%|por\s+cento)"),
    re.compile(r"(?<![\d,.])(\d{1,2}(?:[.,]\d{1,4})?)\s*(?:%|por\s+cento)\s*(?:\([^)]*\)\s*)?(?:d[oa]|sobre\s+[oa])\s+"
               r"(?:(?:referid|descrit|mencionad)\w+\s+)?" + _BEM_DE_FRACAO + r"\b"),
)
_RE_FRACAO_ORDINARIA = re.compile(
    r"(?<![\d/.,])(\d{1,2})\s*/\s*(\d{1,3})(?![\d/])\s*(?:\([^)]*\)\s*)?(?:avos\s+)?(?:d[oa]|sobre\s+[oa])\s+"
    r"(?:(?:referid|descrit|mencionad)\w+\s+)?" + _BEM_DE_FRACAO + r"\b"
)
_RE_FRACAO_EXTENSO = re.compile(
    r"\b(metade|um\s+terco|dois\s+tercos|um\s+quarto|um\s+quinto|um\s+sexto)\b\s*(?:ideal\b|(?:d[oa]|sobre\s+[oa])\s+" + _BEM_DE_FRACAO + r"\b)"
)


def _percentuais_de_fracao(n: str) -> dict[float, int]:
    """Percentuais do imóvel ditos na frase: ``{percentual: posição}``."""
    achados: dict[float, int] = {}
    for padrao in _RE_FRACAO_PCT:
        for m in padrao.finditer(n):
            if re.search(r"reserva|mata|pastage|comissao|entrada|sinal|avaliac|lance|multa|desconto|parcel",
                         n[max(0, m.start() - 30):m.end()]):
                continue
            valor = float(m.group(1).replace(",", "."))
            if 0 < valor < 100:
                achados.setdefault(valor, m.start(1))
    for m in _RE_FRACAO_ORDINARIA.finditer(n):
        num, den = int(m.group(1)), int(m.group(2))
        if 0 < num < den <= 100:
            achados.setdefault(round(100 * num / den, 2), m.start())
    for m in _RE_FRACAO_EXTENSO.finditer(n):
        achados.setdefault(_EXTENSO_DE_FRACAO[" ".join(m.group(1).split())], m.start())
    return achados


def _pct(valor: float) -> str:
    return (f"{valor:.2f}".rstrip("0").rstrip(".")).replace(".", ",") + "%"


def _fracao_pct(t: _Texto, ex: Extracao, onus: list[_Onus]) -> None:
    if "fracao_ideal" not in ex.sinais:
        return
    valores: dict[float, Evidencia] = {}
    for frase in t.frases:
        if not _detecta("fracao_ideal", frase.n, ""):
            continue
        if _julgar("fracao_ideal", frase.n, _ancora("fracao_ideal", frase.n), "edital") is None:
            continue
        for valor, pos in _percentuais_de_fracao(frase.n).items():
            valores.setdefault(valor, t.evidencia_da_frase(frase, pos))
    if len(valores) == 1:
        valor, ev = next(iter(valores.items()))
        _registrar(ex, "fracao_pct", valor, ev)
    elif valores:
        ex.avisar("O documento cita percentuais diferentes de fração ideal; confira qual é o que vai a leilão.")


# --------------------------------------------------------------------------- #
# Interface
# --------------------------------------------------------------------------- #

_RE_MARCAS_DE_EDITAL = tuple(re.compile(p) for p in (
    r"\bleil(?:ao|oes|oeir)", r"arremat", r"\blances?\b", r"\b(?:praca|pregao|hasta)\b", r"venda\s+(?:direta|online)",
    r"\bproposta", r"\blicitacao\b", r"\bedital\b",
))
_RE_CABECALHO_DE_LOTE = re.compile(r"^lote\s+(?:n[º.o]*\s*)?0*(\d{1,3})\s*(?:[-:]|$)")
_CAMPOS_DE_UM_IMOVEL = (
    "matricula", "cartorio", "area_ha", "area_origem", "area_texto", "area_unidade", "avaliacao", "avaliacao_data",
    "car", "ccir", "cib", "georreferenciado", "ocupacao", "fracao_pct",
)


def _reconhecer(t: _Texto, tipo: str, atos: list[_Ato]) -> bool:
    """O texto tem cara do tipo de documento informado?

    ``t.cabeca`` é o começo sem carimbos: numa certidão digitalizada seguida da cópia de outra peça,
    o que se lê primeiro é a outra peça, e não a matrícula.
    """
    cabeca = t.cabeca
    if tipo == "edital":
        if re.search(r"\bregistro\s+geral\b|\blivro\s+(?:n\.?\s?[º.o]*\s*)?2\b", cabeca) and "edital" not in cabeca:
            return False  # é a matrícula, ainda que mencione uma arrematação antiga
        return sum(bool(p.search(t.n)) for p in _RE_MARCAS_DE_EDITAL) >= 2
    if tipo == "matricula":
        if re.search(r"\bedital\b|\blaudo\b|\bleiloeir", cabeca):
            return False
        return bool(re.search(r"\bmatricula\b|\bm\.\s?\d", t.n)) and bool(
            atos or re.search(r"registro\s+de\s+imoveis|registro\s+geral|\blivro\s+(?:n|2)|proprietari", t.n)
        )
    if tipo == "laudo":
        return bool(re.search(r"\blaudo\b|avalia|vistoria|\bperit", t.n)) and bool(
            re.search(r"imovel|terreno|sitio|fazenda|chacara|gleba", t.n)
        )
    return bool(t.n.strip())


# fatos de uso interno do motor (não vão para a saída) que também são de um imóvel só
_PROPRIOS_INTERNOS = ("vegetacao_nativa_pct", "avaliacao_original")
_CAMPOS_SO_DO_ITEM = tuple(c for c in _CAMPOS_DE_UM_IMOVEL if c not in ("ocupacao", "georreferenciado")) + ("avaliacao_original",)
_AVISO_DE_VARIOS = ("O documento traz vários lotes: os dados próprios de cada imóvel não foram extraídos e os riscos "
                    "podem ser de outro lote.")
_AVISO_DE_OCUPACAO_DIVERGENTE = "O documento afirma ocupação e desocupação em pontos diferentes; confirme no local."


def _extrair_um(doc: DocumentoLido, tipo: str, rotulo: str, url: Optional[str]) -> tuple[Extracao, bool, bool]:
    """Lê o texto como se tratasse de um só imóvel.

    Devolve a extração, se o texto parece reunir vários imóveis e se havia texto para analisar.
    """
    ex = Extracao(tipo=tipo)
    t = _Texto(doc, rotulo, url)
    if not t.frases:
        return ex, False, False

    atos = _atos(t) if tipo == "matricula" else []
    ex.reconhecido = _reconhecer(t, tipo, atos)

    if tipo in ("edital", "laudo", "outro"):
        _processo(t, ex)
        _vara_e_comarca(t, ex)
        _natureza(t, ex)
        _partes(t, ex)
        _avaliacao(t, ex)
        _ocupacao(t, ex)
        _vegetacao_nativa(t, ex)
    if tipo in ("edital", "outro"):
        _pracas(t, ex)
        _lance_minimo(t, ex)
        _comissao(t, ex)
        _parcelamento(t, ex)
    catalogo = _matricula(t, ex)
    _codigos_rurais(t, ex)
    _area(t, ex)
    _georreferenciamento(t, ex)
    _sinais(t, ex, _SINAIS_POR_TIPO[tipo])

    if atos:
        onus = _onus_da_matricula(t, ex, atos)
    else:
        onus = _onus_do_texto(t, ex)
        if tipo == "matricula" and onus:
            ex.avisar("Não foi possível separar os atos da matrícula; os ônus podem incluir registros já cancelados.")
    _registrar_onus(ex, onus)

    if tipo == "matricula":
        _sinais_da_matricula(t, ex, atos, onus)
    if "indisponibilidade" in _SINAIS_POR_TIPO[tipo]:
        _indisponibilidade(ex, onus)
    if "penhoras_multiplas" in _SINAIS_POR_TIPO[tipo]:
        _penhoras_multiplas(t, ex, onus)
    if tipo in ("edital", "outro"):
        _debitos(t, ex)
    _fracao_pct(t, ex, onus)

    judicial = "vara" in ex.fatos or "exequente" in ex.fatos
    if tipo == "edital" and judicial and ex.fatos.get("lance_minimo_pct", 100) < 50:
        _anotar_sinal(ex, "preco_vil_risco", "alta", ex.evidencias["lance_minimo_pct"])
    _sem_matricula_so_sem_numero(ex)

    lotes = {m.group(1) for f in t.frases for m in [_RE_CABECALHO_DE_LOTE.match(f.n)] if m}
    return ex, len(lotes) > 1 or catalogo, True


def _sem_matricula_so_sem_numero(ex: Extracao) -> None:
    if "matricula" in ex.fatos:
        _tirar_sinal(ex, "sem_matricula")


def _tirar_sinal(ex: Extracao, sinal: str) -> None:
    ex.sinais.discard(sinal)
    ex.evidencias_sinais.pop(sinal, None)
    ex.certeza_sinais.pop(sinal, None)


def _trocar_fato(ex: Extracao, de: Extracao, campo: str) -> None:
    """O fato passa a ser o de ``de``; se lá não existe, sai."""
    if campo in de.fatos:
        ex.fatos[campo] = de.fatos[campo]
        ex.evidencias[campo] = list(de.evidencias.get(campo, []))
    else:
        ex.fatos.pop(campo, None)
        ex.evidencias.pop(campo, None)


def _juntar_recorte(ex: Extracao, proprio: Extracao, recorte: Recorte) -> None:
    """Acerta a leitura do texto geral (``ex``) com a do trecho do imóvel do anúncio (``proprio``).

    Recorte por itens: os dados que identificam o imóvel só valem se estiverem no trecho dele; a
    ocupação e o georreferenciamento podem vir de cláusula geral quando o trecho se cala; os sinais
    e os ônus ficam como lidos, porque o texto geral já não traz os outros itens.

    Recorte por matrículas (não há títulos, só a vizinhança de cada menção): o que sobra fora dos
    trechos pode ser de qualquer um dos imóveis. Dados próprios e ônus vêm só do trecho; sinal que
    não aparece nele fica como "pode indicar".
    """
    por_itens = recorte.modo == "itens"
    for campo in _CAMPOS_DE_UM_IMOVEL + _PROPRIOS_INTERNOS:
        if por_itens and campo not in _CAMPOS_SO_DO_ITEM and campo not in proprio.fatos:
            continue  # a cláusula geral fala pelo item
        _trocar_fato(ex, proprio, campo)
    if "ocupacao" in proprio.fatos:
        if _AVISO_DE_OCUPACAO_DIVERGENTE in ex.avisos:
            ex.avisos.remove(_AVISO_DE_OCUPACAO_DIVERGENTE)
        _tirar_sinal(ex, "ocupado")
        if proprio.fatos["ocupacao"] == "ocupado":
            _anotar_sinal(ex, "ocupado", "alta", proprio.evidencias_sinais.get("ocupado") or proprio.evidencias["ocupacao"])
    if not por_itens:
        _trocar_fato(ex, proprio, "onus")
        for sinal in sorted(ex.sinais | proprio.sinais):
            if sinal in proprio.sinais:
                ex.sinais.add(sinal)
                ex.certeza_sinais[sinal] = proprio.certeza_sinais.get(sinal, "baixa")
                ex.evidencias_sinais[sinal] = list(proprio.evidencias_sinais.get(sinal) or ex.evidencias_sinais.get(sinal, []))
            else:
                _rebaixar(ex, [sinal])
    _sem_matricula_so_sem_numero(ex)
    ex.itens, ex.trecho, ex.incerto = recorte.itens, recorte.escolhido, not por_itens
    if por_itens:
        ex.avisar(f"O documento reúne {recorte.itens} itens: foram lidos o trecho do {recorte.escolhido}, que "
                  "corresponde ao anúncio, e as cláusulas gerais.")
    else:
        ex.avisar(f"O documento trata de {recorte.itens} imóveis sem separá-los em itens: os dados próprios vieram só "
                  f"dos trechos que citam a {recorte.escolhido}, e os riscos lidos no restante podem ser de outro imóvel.")


def _e_matricula(doc: DocumentoLido, rotulo: str, url: Optional[str]) -> bool:
    t = _Texto(doc, rotulo, url)
    return bool(t.frases) and _reconhecer(t, "matricula", _atos(t))


def extrair(doc: DocumentoLido, tipo: str, *, titulo: Optional[str] = None, url: Optional[str] = None,
            alvo: Optional[Alvo] = None) -> Extracao:
    """Extrai fatos e sinais de um documento lido.

    ``tipo``: "edital", "matricula", "laudo" ou "outro" (qualquer outro valor vira "outro").
    ``titulo`` substitui o rótulo da fonte nas evidências; ``url`` é copiada nelas.
    ``alvo`` é o imóvel do anúncio (:func:`garimpo.dd.recorte.alvo_do_anuncio`): num documento de
    vários imóveis, só o trecho dele e as cláusulas gerais são lidos.
    Nunca lança exceção por causa do conteúdo.
    """
    tipo = tipo if tipo in TIPOS_DE_DOCUMENTO else "outro"
    if doc is None or doc.erro or not doc.paginas:
        ex = Extracao(tipo=tipo)
        ex.avisar("O documento não pôde ser lido.")
        return ex
    rotulo = (" ".join(str(titulo or "").split()) or _ROTULOS[tipo]).replace("\u2014", "-")
    lido = doc
    fichas: list[int] = []
    if tipo == "laudo":
        doc, fichas = sem_fichas_de_pesquisa(doc)
    # a matrícula é de um imóvel só; o arquivo que não é matrícula pode ser a cópia de um edital de vários lotes
    recorte = recortar(doc, alvo) if tipo != "matricula" or not _e_matricula(doc, rotulo, url) else Recorte()

    ex, varios, tem_texto = _extrair_um(recorte.geral if recorte.modo else doc, tipo, rotulo, url)
    if not tem_texto:
        ex.avisar("O documento não tem texto para analisar.")
        return ex
    do_conteudo, ex.avisos = ex.avisos, []
    if lido.digitalizado:
        ex.avisar("O documento parece digitalizado: quase nada do texto pôde ser lido.")
    elif lido.parcial:
        ex.avisar("Parte das páginas não tem texto extraível e não foi analisada.")
    if not ex.reconhecido:
        ex.avisar(f"O texto não parece ser um documento do tipo informado ({_ROTULOS[tipo].lower()}).")
    for aviso in do_conteudo:
        ex.avisar(aviso)

    if recorte.modo:
        proprio, _, _ = _extrair_um(recorte.proprio, tipo, rotulo, url)
        _juntar_recorte(ex, proprio, recorte)
    elif recorte.conjunto:
        for campo in _CAMPOS_DE_UM_IMOVEL + _PROPRIOS_INTERNOS:
            ex.fatos.pop(campo, None)
            ex.evidencias.pop(campo, None)
        ex.itens, ex.incerto = recorte.itens, True
        ex.avisar(f"O anúncio reúne mais de um dos {recorte.itens} itens deste documento: os dados próprios de cada "
                  "imóvel não foram extraídos; confira item por item.")
    elif varios or recorte.varios:
        # sem saber qual é o imóvel do anúncio, nem a lista de ônus pode ser atribuída a ele
        for campo in _CAMPOS_DE_UM_IMOVEL + _PROPRIOS_INTERNOS + ("onus",):
            ex.fatos.pop(campo, None)
            ex.evidencias.pop(campo, None)
        _rebaixar(ex)
        ex.itens, ex.incerto = recorte.itens, True
        ex.avisar(_AVISO_DE_VARIOS)
    if fichas:
        ex.avisar("As fichas de pesquisa de mercado do laudo não foram analisadas: descrevem outros imóveis "
                  f"(p. {fichas[0]} a {fichas[-1]}).")
    return ex


def _sinais_da_matricula(t: _Texto, ex: Extracao, atos: list[_Ato], onus: list[_Onus]) -> None:
    """Na matrícula com atos separados, o que vale é o que está em vigor, não o histórico."""
    if not atos:
        return
    if "arrendamento" in ex.sinais and any(
        _RE_CANCELA.search(a.n) and re.search(r"arrendament|parceria|comodato", a.n) for a in atos
    ):
        ex.certeza_sinais["arrendamento"] = "baixa"
        ex.avisar("A matrícula menciona cancelamento de arrendamento, parceria ou comodato; confira o que continua.")
    if "sem_georreferenciamento" in ex.sinais:
        falta = max((a.ini for a in atos if _geo_declarado_ausente(a.n)), default=-1)
        feito = max((a.ini for a in atos for m in [_RE_COM_GEO.search(a.n)]
                     if m and not _RE_NEGACAO_PERTO.search(a.n[:m.start()])), default=-1)
        if feito > falta:  # um ato posterior certificou o imóvel
            for dicionario in (ex.evidencias_sinais, ex.certeza_sinais):
                dicionario.pop("sem_georreferenciamento", None)
            ex.sinais.discard("sem_georreferenciamento")
    usufrutos = [o for o in onus if o.chave == "usufruto"]
    ex.sinais.discard("nua_propriedade")
    ex.evidencias_sinais.pop("nua_propriedade", None)
    ex.certeza_sinais.pop("nua_propriedade", None)
    if usufrutos:
        _anotar_sinal(ex, "nua_propriedade", "alta", [o.evidencia for o in usufrutos][:MAX_EVIDENCIAS])
    for o in onus:
        if o.chave == "penhora" and any(d.startswith("sobre parte ideal") for d in o.detalhes):
            _anotar_sinal(ex, "fracao_ideal", "alta", [o.evidencia])
