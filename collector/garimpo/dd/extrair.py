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
from bisect import bisect_left, bisect_right
from functools import lru_cache
from itertools import islice
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

from .. import enriquecer as _enr
from .. import municipios
from .. import piso as _piso
from .. import texto as _txt
from ..modelo import iso
from .pdf import DocumentoLido, chave_de_linha, e_carimbo, linhas_repetidas
from .recorte import (Alvo, DadosDeOutro, Recorte, _divisas_em, dados_de_outro_imovel, recortar, recortar_certidoes,
                      sem_fichas_de_pesquisa)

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
        "passivo_ambiental", "sem_georreferenciamento", "condominio_rural", "penhoras_multiplas",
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


@dataclass(frozen=True)
class Leilao:
    """O que já se sabe do leilão para o qual o documento é lido (pelo anúncio, pelo pedido e pelo edital).

    Serve para dizer de quem é cada gravame quando o próprio documento não diz: a matrícula não cita o
    processo do leilão. O nome do exequente só é comparado; não sai em trecho nem em fato.
    """

    processos: frozenset = frozenset()  # números no formato CNJ
    exequente: str = ""
    vara: str = ""
    comarca: str = ""
    natureza: str = ""
    # número que só uma fonte de menor peso dá ao leilão (o laudo, ou um edital que diverge do anúncio): não afirma
    duvidosos: frozenset = frozenset()
    # número que o edital liga ao do leilão (principal, origem, apenso, numeração antiga): não é de outro credor
    parentes: frozenset = frozenset()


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
    leilao: Leilao = field(default_factory=Leilao, repr=False, compare=False)  # contexto da leitura, não resultado
    # o número gravado em fatos["processo"] veio da descrição de um gravame ("penhora nos autos nº ..."), e não da
    # identificação do documento: não serve para dizer qual é o processo do leilão
    processo_de_gravame: bool = field(default=False, repr=False, compare=False)
    # números que o documento liga ao seu processo ("processo principal nº ...", "apensos: ...")
    parentes: frozenset = field(default=frozenset(), repr=False, compare=False)
    # posição, no texto, do nome lido como exequente (-1: o documento não o nomeia)
    exequente_em: int = field(default=-1, repr=False, compare=False)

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
    "s a ltda cia rel min des exmo exma cep tel jr me ri cri of sro bco cond coop assoc".split()
)


# "que se encontra ocupado" e "quando da vistoria" não são condição, mas o padrão de hipótese lê todo
# "se" e todo "quando" como tal
_RE_SE_REFLEXIVO = re.compile(
    r"(?<![-\w])se(?=\s+(?:encontra|encontram|encontrava|encontravam|acha|acham|achava|achavam)\b)|"
    r"(?<=\bque\s)se(?=\s+(?:vende|leiloa|aliena|oferta)m?\b)|"
    r"\bquando(?=\s+d[aeo]\s+(?:(?:sua|nossa|realizacao\s+da|ultima)\s+)?(?:vistoria|visita|diligencia|constatacao|"
    r"inspecao|pericia|avaliacao)\b)"
)


def _apagar(m: re.Match[str]) -> str:
    return " " * len(m.group(0))


@dataclass(frozen=True)
class _Frase:
    ini: int
    fim: int
    n: str  # minúsculas, sem acento; mesma posição do original
    em_rol: bool = False  # pedaço de uma frase longa que já trouxe o rótulo "Ônus:"


# "EDITAL DE LEILÃO" no topo de todas as páginas é o título; "Documento anexo ao Edital", não
_RE_TITULO_DO_DOCUMENTO = re.compile(r"(?i)\W*(?:edital\s+(?:de|do|da|para|[úu]nico|judicial|eletr[ôo]nico)\b|laudo\b)")


class _Texto:
    """Texto corrido do documento, com a página de cada posição e a divisão em frases."""

    def __init__(self, doc: DocumentoLido, rotulo: str, url: Optional[str]):
        self.rotulo, self.url = rotulo, url
        repetidas = linhas_repetidas(doc.paginas)
        vistas: set[str] = set()
        pedacos: list[str] = []
        self.inicios: list[int] = []  # posição em que começa cada página
        self.linhas: list[int] = []  # e cada linha
        fronteiras: set[int] = set()
        cabeca: list[str] = []  # começo do documento sem carimbos, para reconhecer o tipo
        corpo: list[str] = []  # o mesmo, sem o cabeçalho e o rodapé que se repetem (salvo o próprio título)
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
                if tamanho_da_cabeca < 600 and not e_carimbo(linha):
                    cabeca.append(linha)
                    tamanho_da_cabeca += len(linha) + 1
                    if chave not in repetidas or _RE_TITULO_DO_DOCUMENTO.match(linha):
                        corpo.append(linha)
                if em_branco or (_RE_INICIO_DE_ITEM.match(linha) and not _RE_PEDE_CONTINUACAO.search(anterior)):
                    fronteiras.add(tamanho)
                em_branco, anterior = False, linha
                self.linhas.append(tamanho)
                pedacos.append(linha)
                tamanho += len(linha) + 1
        self.orig, self.n = _txt._posicional(mascarar_documentos(" ".join(pedacos)))
        self.cabeca = _txt._posicional(" ".join(cabeca))[1][:600]
        self.corpo = _txt._posicional(" ".join(corpo))[1][:600]
        self.nomes = _intervalos_de_nomes(self.n, _achar_nomes(self.orig))
        self.frases = self._dividir(fronteiras)
        self._inicios_de_frase = [f.ini for f in self.frases]
        self._de_outro: Optional[DadosDeOutro] = None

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
                frases.append(_Frase(a, b, _RE_SE_REFLEXIVO.sub(_apagar, self.n[a:b])))
            inicio = proximo
        return frases

    def frase_em(self, pos: int) -> _Frase:
        i = max(0, bisect_right(self._inicios_de_frase, pos) - 1)
        if not self.frases:
            return _Frase(0, len(self.n), self.n)
        return self.frases[i]

    @property
    def de_outro(self) -> DadosDeOutro:
        """As matrículas e as medidas do texto que são do confrontante ou do imóvel de origem."""
        if self._de_outro is None:
            self._de_outro = dados_de_outro_imovel(self.n, self.orig, self.linhas, [(f.ini, f.fim) for f in self.frases])
        return self._de_outro

    def sem(self, intervalos: Iterable[tuple[int, int]]) -> str:
        """O texto original com os intervalos em branco (as posições não mudam)."""
        letras = list(self.orig)
        for a, b in intervalos:
            letras[a:b] = " " * (b - a)
        return "".join(letras)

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
# "consta penhora nos autos nº X": o X é o processo do gravame; "edital de leilão ... da penhora, processo nº X" identifica o documento
_RE_GRAVAME_ANTES_DO_NUMERO = re.compile(
    r"\bpenhoras?\b|\barrestos?\b|\bsequestros?\b|\bindisponibilidades?\b|\bhipotecas?\b|\bconstric(?:ao|oes)\b|\bpremonitoria\b")
_RE_IDENTIFICA_O_DOCUMENTO = re.compile(r"\bedita(?:l|is)\b|\bleil(?:ao|oes)\b|\bhastas?\b|\bpracas?\b|\bintimac(?:ao|oes)\b|\blaudo\b")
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
    # "carta precatória extraída do processo nº X" e "processo principal nº X" ligam o X ao processo do documento
    ligados = _parentes_do_documento(t.n, None)
    ini, fim, numero = next((c for c in candidatos if c[2] not in ligados), candidatos[0])
    ex.parentes = ligados - {numero}
    frase = t.frase_em(ini)
    _registrar(ex, "processo", numero, t.evidencia(frase.ini, max(frase.fim, fim), ini))
    # a linha inteira, e não só a célula da tabela: "Av.6 | Penhora | nº ... | Credor"
    linha = next((u for u in _unidades_de_onus(t) if u.ini <= ini < u.fim), frase)
    antes = linha.n[:ini - linha.ini]
    ex.processo_de_gravame = not _RE_IDENTIFICA_O_DOCUMENTO.search(antes) and bool(
        _RE_GRAVAME_ANTES_DO_NUMERO.search(antes) or _RE_REF_ATO.match(linha.n))
    if len({c[2] for c in principais or outros}) > 1:
        ex.avisar("O documento cita mais de um número de processo; confira qual é o do leilão.")


_RE_VARA = re.compile(
    r"(?:(?<![\d.])(?P<ord>\d{1,2})\s?\.?\s?[ºªoa°]?\.?\s*|\b(?:primeira|segunda|terceira|quarta|quinta)\s+)?"
    r"(?:\bvara\s+(?:civel|unica|do\s+trabalho|federal|da\s+fazenda\s+publica|d[aeo]s?\s+execuc\w+\s+fisca\w+|"
    r"de\s+execuc\w+\s+de\s+titulos?\s+extrajudicia\w+|de\s+falencias(?:\s+e\s+recuperac\w+\s+judicia\w+)?|"
    r"da\s+familia\s+e\s+das?\s+sucessoes|judicial|empresarial)(?:\s+e\s+(?:empresarial|criminal|comercial))?\b|"
    r"\bvara(?=\s+(?:d[ae]\s+comarca|do\s+foro)\b)|"
    r"\b(?:servico|setor|secao|oficio)\s+(?:d[aeo]s?\s+)?(?:anexo\s+fiscal|execuc\w+\s+fisca\w+)\b|\banexo\s+fiscal\b)"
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
    ("Execução fiscal", r"execuc(?:ao|oes)\s+fisca(?:l|is)|executivos?\s+fisca(?:l|is)|anexo\s+fiscal"),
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
# "Exequente: Fulano de Tal e sua mulher Beltrana de Tal": os dois são exequentes
_RE_CONJUGE_DA_PARTE = re.compile(
    rf"(?i:[ ]*,?[ ]+e[ ]+(?:su[ao][ ]+(?:mulher|esposa|marido|c[ôo]njuge|companheir[oa])|s/m)[ ]*,?[ ]+)(?P<nome>{_NOME})")


# "Condomínio Exemplar Torre 1", "Associação Exemplar, Fase 2": o número ou a letra que fecha o nome da parte
_RE_RESTO_DO_NOME = re.compile(
    r"[ ]*(?:,|[-\u2013])?[ ]*(?P<rotulo>(?i:blocos?|torres?|quadras?|lotes?|fases?|alas?|setor|etapas?|m[óo]dulos?)[ ]+)?(?:\d{1,4}|[A-Z])(?![\w/]|[.]\d)")
_RE_FECHA_COM_PARTE = re.compile(r"\b(?:bloco|torre|quadra|lote|fase|ala|setor|etapa|modulo)$")
_RE_NOME_NUMERADO = re.compile(r"(?:condominio|associacao|residencial|loteamento|fundo)\b")  # "Condomínio Exemplar 1"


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
            fim = m.start("nome") + len(nome)
            parte = _RE_RESTO_DO_NOME.match(t.orig, fim) if t.orig[m.start("nome"):fim] == nome else None
            if parte and (parte.group("rotulo") or _RE_FECHA_COM_PARTE.search(_txt.sem_acento(nome))
                          or _RE_NOME_NUMERADO.match(_txt.sem_acento(nome)) and re.fullmatch(r"[ ]+\d{1,4}", parte.group(0))):
                fim = parte.end()
                nome = " ".join(t.orig[m.start("nome"):fim].split())
            conjuge = _RE_CONJUGE_DA_PARTE.match(t.orig, fim) if t.orig[m.start("nome"):fim] == nome else None
            outro = _nome_de_parte(conjuge.group("nome")) if conjuge else None
            if outro:
                nome = f"{nome} e {outro}"[:160]
            frase = t.frase_em(m.start())
            _registrar(ex, "exequente", nome, t.evidencia_da_frase(frase, m.start() - frase.ini))
            exequente, ex.exequente_em = m, m.start("nome")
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

# quadro no alto da ficha: "MATRÍCULA   FICHA" e, na linha de baixo, "22.222   01"
_RE_MATRICULA_NO_QUADRO = re.compile(r"\bmatricula(?:\s*n[º°o.]*)?\W+(?:ficha|folha)\W+(?P<n>\d{1,3}(?:\.\d{3})+|\d{3,7})(?![\d.,/])")
_RE_LIVRO_2 = re.compile(r"\blivro\s+(?:n[º°o.]*\s*)?0?2\b")  # o "nº 2" do livro não é a matrícula
# "Matrícula atual: 22.222", que _RE_MATRICULA não lê
_RE_MATRICULA_ATUAL = re.compile(rf"\bmatricula\s+atual\s*[:\-]?\s*(?:n[º°o.]*\s*)?(?P<n>{_txt._NUM_MATRICULA})(?![\d/])")
_AVISO_DE_MATRICULA_DE_VIZINHO = ("A matrícula lida pode ser a de outro imóvel (confrontante, ou citado de passagem); "
                                  "confira se é a do imóvel.")


def _matricula(t: _Texto, ex: Extracao, alvo: Optional[Alvo] = None) -> bool:
    """Devolve ``True`` quando o documento parece um catálogo com vários imóveis.

    A matrícula do confrontante, a anterior e a citada de passagem (reserva compensada, servidão) não
    são a do imóvel. A que vem depois de uma divisa sem dizer de quem é só vale se não houver outra.
    """
    mencoes: list[tuple[int, str]] = []
    duvidosas: list[tuple[int, str]] = []
    provaveis: list[tuple[int, str]] = []  # de vizinho, ao que parece
    do_anuncio: list[tuple[int, str]] = []  # com o número do anúncio, seja de quem for
    fora: list[tuple[int, int]] = []  # as menções que não são do imóvel
    do_alvo = alvo.matriculas if alvo else frozenset()
    for m in _txt._RE_MATRICULA.finditer(t.n):
        if m.start() not in t.de_outro.matriculas:
            continue
        numeros, fim = _txt._lista_de_numeros(t.n, m)
        dono, mencao = t.de_outro.matriculas[m.start()], (m.start(), ", ".join(numeros))
        if dono in ("", "duvida", "provavel", "passagem"):
            {"": mencoes, "duvida": duvidosas}.get(dono, provaveis).append(mencao)
        else:
            fora.append((m.start(), fim))
        if dono != "duvida" and do_alvo & {n.lstrip("0") for n in numeros}:
            do_anuncio.append(mencao)
    if not mencoes and (atual := _RE_MATRICULA_ATUAL.search(t.n)) and _txt._numero_plausivel(atual.group("n")):
        mencoes.append((atual.start(), atual.group("n").replace(".", "")))
    certas = len(mencoes)
    if not any(do_alvo & {n.lstrip("0") for n in lista.split(", ")} for _, lista in mencoes):
        # nenhuma é a do anúncio: a duvidosa que for a dele é a do imóvel
        mencoes = [d for d in duvidosas if do_alvo & {n.lstrip("0") for n in d[1].split(", ")}] + mencoes or do_anuncio or duvidosas
    if not mencoes and provaveis:
        mencoes = provaveis
        ex.avisar(_AVISO_DE_MATRICULA_DE_VIZINHO)
    if not mencoes and ex.tipo == "matricula" and (ficha := _RE_MATRICULA_NO_QUADRO.search(t.n)):
        mencoes = [(ficha.start("n"), ficha.group("n").replace(".", ""))]
    fora = [f for f in fora if not mencoes or f[0] != mencoes[0][0]] + [m.span() for m in _RE_LIVRO_2.finditer(t.n)]
    numero_geral, cartorio = _txt.extrair_matricula(t.sem(fora))
    if mencoes:
        pos, numero = mencoes[0]
    else:
        numero = numero_geral
        if not numero:
            if t.de_outro.matriculas:
                ex.avisar("As matrículas que o documento cita são de confrontante ou de origem; a do imóvel não foi identificada.")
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
    return ex.tipo != "matricula" and len({lista.split(", ")[0] for _, lista in (mencoes if certas else []) + duvidosas}) >= 4


def _codigos_rurais(t: _Texto, ex: Extracao) -> None:
    texto = t.sem(t.de_outro.fichas)  # o CCIR dito na ficha do confrontante é dele
    # a lista de divisas que não cita matrícula nenhuma pode acabar no código do próprio imóvel
    de_alguem = [f for f in t.de_outro.fichas if any(f[0] <= pos < f[1] for pos in t.de_outro.matriculas)]
    for campo, extrator in (("car", _txt.extrair_car), ("ccir", _txt.extrair_ccir), ("cib", _txt.extrair_cib)):
        valor = extrator(texto)
        if not valor and len(de_alguem) < len(t.de_outro.fichas) and (valor := extrator(t.sem(de_alguem))):
            ex.avisar(f"O {campo.upper()} vem junto da descrição das divisas; confira se é o do imóvel.")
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
_RE_AREA_ALTERADA = re.compile(r"\b(?:retific\w+|remanesc\w+|passa(?:ndo|ou)?\s+a\s+(?:ter|contar|possuir|ser\s+de|medir))\b")
_RE_AREA_NOVA = re.compile(r"\b(?:remanesc\w+|passa(?:ndo|ou)?\s+a\s+(?:ter|contar|possuir|ser\s+de|medir)|retific\w+\b[^.;]{0,120}?\bpara)\b")
# "Gleba A - 2,00 ha", "Quinhão 2, com área de 2,84 ha": a medida é de uma parte
_RE_PARTE_COM_NOME = re.compile(
    r"\b(?P<nome>lote|gleba|area|quinhao|parte|parcela|porcao)\s+(?:n[º°o.]*\s*)?(?P<n>\d{1,3}|[a-h]|[ivx]{1,4})\b(?!\s*(?:ha\b|,\d|ser\b))"
    r"[^\d;]{0,70}?(?P<area>\d[\d.]*(?:,\d+)?\s*(?:has?|hectares?|m2|metros\s+quadrados|alqueires?)\b)")
# o texto diz que o imóvel se divide nelas: "formado pelas glebas", "composto da Gleba A", "glebas A e B"
_PARTES = r"(?:lotes?|glebas?|areas?|quinh(?:ao|oes)|partes?|parcelas?|porc(?:ao|oes))"
_RE_FORMADO_DE_PARTES = re.compile(
    rf"\b(?P<peca>(?:edital|laudo|trabalho|relatorio|documento)\s+(?:\w+\s+){{0,2}})?"
    rf"(?:(?:formad|compost|constituid|(?:sub)?dividid|integrad|parcelad|distribuid|repartid)[oa]s?|"
    rf"compreend\w+|abrang\w+|englob\w+|compoe(?:-se)?|reun\w+|resulta\w*)\b[^.;]{{0,60}}?\b(?P<parte>{_PARTES})\b|"
    r"\b(?P<plural>lotes|glebas|areas|quinhoes|partes|parcelas|porcoes)\s+(?:n[º°o.]*s?\s*)?(?:\d{1,3}|[a-h]|[ivx]{1,4})\s*(?:,|e|a)\s*(?:\d{1,3}|[a-h]|[ivx]{1,4})\b")
_RE_CONSTRUCAO = re.compile(r"\b(?:casas?|sede|benfeitorias?|constru\w+|edific\w+|galpa\w*|galpoes|barrac\w+|predios?)\b")
_RE_PARTE_ALHEIA = re.compile(  # "a Gleba B não integra o leilão", "o Quinhão 4 é de terceiros"
    r"\b(?:de\s+(?:terceiros?|outr[oa]s?\s+(?:proprietari|don|condomin)\w+)|"
    r"nao\s+(?:(?:faz|fazem)\s+parte|integra\w*|inclui\w*|(?:e|sao|sera|serao|esta|estao)\s+(?:objeto|inclui|abrangid|penhorad|leiload)\w*|"
    r"compoe\w*)|exclui\w*|excet\w+|estranh[oa]s?\s+a)\b")
_RE_USO_DO_SOLO = re.compile(r"\b(?:pastage\w*|pastos?|matas?|lavouras?|cultiv\w+|cultura|eucalipt\w*|cafe\w*|plant\w+|vegetac\w+|brejos?)\b")
_RE_AREA_DO_TODO = re.compile(r"\barea\s+(?:total|superficial|do\s+imovel|da\s+(?:gleba|propriedade|matricula))\b|\b(?:o|este|presente|referido)\s+imovel\b")
_RE_AREA_OU_IMOVEL = re.compile(r"\barea\b|(?<!\bdo )(?<!\bno )\bimovel\b|\b(?:area|descricao|medidas?)\s+do\s+imovel\b|\b(?:gleba|sitio|fazenda|propriedade)\b")
_RE_MEDIDA_DE_TERRA = re.compile(r"(?<![\d.,])\d[\d.]*(?:,\d+)?\s*(?:has?|hectares?|m2|metros\s+quadrados|alqueires?)\b")
_RE_DESTAQUE = re.compile(r"\b(?:desmembr\w+|destac\w+|desfalc\w+|desapropria\w+|unifica\w+|fusao)\b")


def _e_a_area_do_anuncio(t: _Texto, ini: int, fim: int, alvo: Optional[Alvo]) -> bool:
    lida = _txt.parse_area(t.orig[ini:fim]) if alvo and alvo.area_ha else None
    return lida is not None and abs(lida.ha - alvo.area_ha) <= 0.005 * alvo.area_ha


def _altera_a_area(n: str) -> bool:
    """A frase muda a medida do imóvel, e não a de uma cultura, da reserva ou de uma construção?"""
    def ultimo(padroes: tuple[re.Pattern[str], ...], texto: str) -> int:
        return max((m.end() for padrao in padroes for m in padrao.finditer(texto)), default=-1)

    outros = (_RE_USO_DO_SOLO, _RE_AREA_DE_PARTE, _RE_CONSTRUCAO)
    for m in _RE_AREA_ALTERADA.finditer(n):
        antes, depois = n[max(0, m.start() - 120):m.start()], re.split(r"[\d,;]", n[m.end():m.end() + 60])[0]
        # de quem se fala: "a cultura de eucalipto passa a ser de", "área remanescente de mata"
        if m.group(0).startswith("passa") and ultimo(outros, antes) > ultimo((_RE_AREA_OU_IMOVEL,), antes) and not _RE_AREA_DO_TODO.search(antes):
            continue
        if ultimo(outros, depois) < 0 or _RE_AREA_DO_TODO.search(depois):
            return True
    return False


def _e_parte_alheia(t: _Texto, m: re.Match[str], seguinte: int) -> bool:
    """O lote, a gleba ou o quinhão que fica fora do que se vende, ou com que o imóvel confronta."""
    frase = t.frase_em(m.start())
    if _RE_PARTE_ALHEIA.search(t.n[m.start():min(frase.fim, seguinte, m.end() + 200)]):
        return True
    antes = t.n[max(frase.ini, m.start() - 250):m.start()]
    return bool(re.search(r"\b(?:com|ao|d[oa])\s+(?:[oa]\s+)?$", antes)) and bool(_divisas_em(antes))


def _areas_das_partes(t: _Texto, alvo: Optional[Alvo] = None) -> tuple[list[tuple[int, int]], list[tuple[int, int]], bool]:
    """As medidas das partes do imóvel ("Gleba A", "Gleba B"), as das que não são dele, e se há partes sem dizer de quê.

    Só são partes do imóvel se o texto diz que ele se compõe delas, ou se somam uma área que ele ou o anúncio dá:
    o lote 12 que confronta com o lote 13, ou o quinhão que se avalia, é o próprio imóvel.
    """
    achadas = [m for m in _RE_PARTE_COM_NOME.finditer(t.n) if (m.group("n").isdigit() or t.orig[m.start("n")].isupper())
               and not _RE_CONSTRUCAO.search(m.group(0))]
    nomes: dict[str, dict[str, re.Match[str]]] = {}
    alheia: dict[int, bool] = {}
    for m, seguinte in zip(achadas, [s.start() for s in achadas[1:]] + [len(t.n)]):
        nomes.setdefault(m.group("nome"), {}).setdefault(m.group("n"), m)
        alheia[m.start()] = _e_parte_alheia(t, m, seguinte)
    do_imovel, alheias, soltas = [], [], False
    for nome, por_numero in nomes.items():
        do_nome = [m for m in achadas if m.group("nome") == nome]
        de_fora = [m for m in do_nome if alheia[m.start()]]
        alheias += [m.span("area") for m in de_fora]
        if len(por_numero) < 2:
            continue
        compoem = any(nome[:5] in (c.group("parte") or c.group("plural")) and not c.group("peca") for c in
                      _RE_FORMADO_DE_PARTES.finditer(t.n, max(0, do_nome[0].start() - 300), do_nome[0].end()))
        medidas = [lida.ha for m in por_numero.values() for lida in [_txt.parse_area(t.orig[m.start("area"):m.end("area")])] if lida]
        soma, vaos = sum(medidas), {m.span("area") for m in do_nome}
        dadas = [alvo.area_ha] if alvo and alvo.area_ha else []
        dadas += [lida.ha for m in _RE_MEDIDA_DE_TERRA.finditer(t.n) if m.span() not in vaos
                  for lida in [_txt.parse_area(t.orig[m.start():m.end()])] if lida]
        somam = len(medidas) > 1 and any(abs(dada - soma) <= 0.005 * soma for dada in dadas)
        if (compoem or somam) and not de_fora:
            do_imovel += [m.span("area") for m in do_nome]
        elif len(do_nome) - len(de_fora) > 1:
            soltas = True
    return do_imovel, alheias, soltas


def _area(t: _Texto, ex: Extracao, alvo: Optional[Alvo] = None) -> None:
    candidatas: list[tuple[int, int, _Frase, _txt.AreaLida]] = []
    em_duvida: list[tuple[int, int, _Frase, _txt.AreaLida]] = []  # podem ser do confrontante
    alheias = [(a, b) for a, b, dono in t.de_outro.areas if not (dono == "origem" and _e_a_area_do_anuncio(t, a, b, alvo))]
    partes, de_fora, soltas = _areas_das_partes(t, alvo)
    fora = sorted(alheias + partes + de_fora)
    duvidas_do_texto = sorted(d for d in t.de_outro.areas_em_duvida if not _e_a_area_do_anuncio(t, *d, alvo))

    def na_frase(intervalos: list[tuple[int, int]], frase: _Frase) -> list[tuple[int, int]]:
        desde = bisect_left(intervalos, (frase.ini, 0))
        return [(a - frase.ini, b - frase.ini) for a, b in intervalos[desde:bisect_left(intervalos, (frase.fim, 0))]]

    def apagar(texto: str, intervalos: list[tuple[int, int]]) -> str:
        letras = list(texto)
        for a, b in intervalos:
            letras[a:b] = " " * (b - a)
        return "".join(letras)

    for frase in t.frases:
        n = _RE_AREA_QUE_NAO_E_DO_IMOVEL.sub(lambda m: " " * len(m.group(0)), frase.n)
        n = apagar(n, na_frase(fora, frase))
        original = t.orig[frase.ini:frase.fim]
        original = "".join(" " if a == " " else b for a, b in zip(n, original))
        duvidas = na_frase(duvidas_do_texto, frase)
        firme = apagar(original, duvidas)
        lida = _txt.parse_area(firme)
        duvidosa = lida is None and bool(duvidas)
        lida = _txt.parse_area(original) if duvidosa else lida
        if lida is None:
            continue
        alterada = ex.tipo == "matricula" and _altera_a_area(n)
        if alterada and (nova := list(_RE_AREA_NOVA.finditer(n))):
            # "desapropriada a faixa de 5,16 ha, remanescendo 4,84 ha": vale a medida que vem depois
            texto = original if duvidosa else firme
            lida = _txt.parse_area(" " * nova[-1].end() + texto[nova[-1].end():]) or lida
        pontos = 3 if _RE_AREA_PRINCIPAL.search(n) else 1
        if re.search(r"\b(?:sitio|fazenda|chacara|gleba|imovel|terras)\b", n):
            pontos += 1
        if _RE_AREA_DE_PARTE.search(n) and not _RE_AREA_PRINCIPAL.search(n):
            pontos -= 2
        if alterada:
            pontos += 10  # a descrição mais recente substitui a da abertura
        (em_duvida if duvidosa else candidatas).append((pontos, frase.ini, frase, lida))
    if em_duvida and not any(c[0] >= 1 and not _RE_USO_DO_SOLO.search(c[2].n) for c in candidatas):
        candidatas += em_duvida
        ex.avisar("A medida de área vem junto da descrição de outro imóvel (confrontante ou de origem); confira se é a do imóvel.")
    if not candidatas:
        if partes:
            ex.avisar("O documento só dá a área de cada parte do imóvel, e não a do todo; some as partes e confira.")
        elif alheias:
            ex.avisar("As medidas de área do documento são de confrontante ou do imóvel de origem; a do imóvel não foi identificada.")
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

    if soltas:
        ex.avisar("O documento dá a área de mais de um lote, gleba ou parte; confira se a lida é a do imóvel inteiro.")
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
_RE_MARCA_DE_ATUALIZACAO = re.compile(r"\b(?:atualizad|corrigid)[oa]s?\b")
# "R$ 560.000,00 (valor já atualizado até...)", "R$ 560.000,00, atualizado até..."
_RE_ATUALIZADO_DEPOIS = re.compile(
    r"\s*[,\-]?\s*\(?\s*(?:(?:valor|montante)\s+)?(?:(?:ja|devidamente|monetariamente)\s+)*(?:atualizad|corrigid)[oa]s?\b(?P<resto>[^$;]{0,80})")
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
_RE_ATUALIZADO_PARA = re.compile(
    r"\W*(?:(?:o\s+)?(?:valor|montante)\s+(?P<de>[^$.;:]{0,40}?)\s*)?(?:(?:ja|devidamente|monetariamente)\s+)*(?:atualizad|corrigid)[oa]s?\b"
    r"(?P<ate>[^$;]{0,90}?)(?=r\s?\$)"
)
_NOME_DO_BEM = r"(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade|terreno)"
# o que cabe entre "atualizado" e o valor quando se atualiza a própria avaliação; outro complemento ("do contrato",
# "devido ao banco") mostra que o valor é de outra coisa
_RE_COMPLEMENTO_DA_ATUALIZACAO = re.compile(
    rf"\bd[aeo]\s+(?:(?:referid|presente)\w*\s+)?(?:(?:valor\s+d[ao]\s+)?avaliacao|laudo|{_NOME_DO_BEM})(?:\s+(?:avaliad|penhorad|periciad)[oa])?\b|"
    r"\b(?:pel[oa]s?|segundo|conforme|com\s+base|de\s+acordo|nos\s+termos|mediante)\b[^$;:()]*?(?=\bate\b|\bpara\b|\bem\s+\d|[,:;()]|$)|"
    r"\b(?:monetariamente|judicialmente|oficialmente|aproximadamente|ate|em|para|desde|de|a\s+partir|a|o|e|sera|importa|corresponde|"
    r"perfaz|totaliza|resulta|passa|(?:data\s+d[ao]|presente|est[ea])\s+(?:edital|leilao|praca|publicacao)|valor|montante|quantia|total|presente|atual|esta|nesta|data|mes|dia|hoje|cerca|n[oa]|ja|"
    r"agora|ora|janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\b|\d[\d./]*"
)


def _atualiza_a_avaliacao(complemento: str) -> bool:
    """O complemento de "atualizado" só traz data, índice ou a própria avaliação, e não o nome de outra conta?"""
    if _RE_VALOR_DE_OUTRA_COISA.search(complemento):
        return False
    return not re.search(r"[a-z]", _RE_COMPLEMENTO_DA_ATUALIZACAO.sub(" ", complemento))


# valor atualizado que não é o da avaliação: a dívida costuma vir logo depois dela no edital
_RE_VALOR_DE_OUTRA_COISA = re.compile(
    r"\b(?:dividas?|debitos?|creditos?|execuc(?:ao|oes)|exequend[oa]s?|condenac(?:ao|oes)|causa|iptu|itr|tributos?|"
    r"impostos?|taxas?|"
    r"condomini\w+|custas|honorarios|multas?|saldo|financiament\w+|contrat\w+|emprestimos?|mutuo|cedulas?|garantias?|quitacao|"
    r"remanescente|devid[oa]s?|lances?|parcelas?|caucao|(?:quota|cota)s?|partes?\s+idea(?:l|is)|"
    r"frac(?:ao|oes))\b"
)
# o mesmo, na frase da própria avaliação, em que "execução" pode ser só o processo em que se avaliou
_RE_DIVIDA_ATUALIZADA = re.compile(
    r"\b(?:dividas?|debitos?|creditos?|exequend[oa]s?|condenac(?:ao|oes)|iptu|itr|saldo|financiament\w+|contrat\w+|emprestimos?|"
    r"mutuo|cedulas?|devid[oa]s?)\b|\b(?:valor|"
    r"montante)\s+(?:atualizado\s+)?da\s+(?:execucao|causa)\b"
)


def _datas_da_avaliacao(t: _Texto, ini: int, fim: int, pos: int, alcance: int = 120) -> list[tuple[int, int, Any]]:
    """Datas do intervalo que estão perto do valor e não são as do leilão."""
    return [d for d in _datas(t, ini, fim)
            if abs(d[0] - pos) <= alcance and not re.search(r"leilao|praca|pregao", t.n[min(d[1], pos):max(d[0], pos)])]


def _atualizado_ate(frase: str, fim: int) -> bool:
    """O valor que termina em ``fim`` é o atualizado ("R$ X, atualizado até 05/2026"), e não o que se atualizou ("para R$ Y")?"""
    m = _RE_ATUALIZADO_DEPOIS.match(frase, fim)
    if not m:
        return False
    proximo = _RE_REAIS.search(frase, m.end("resto") - len(m.group("resto")), m.end("resto") + 30)
    return not proximo or not _atualiza_a_avaliacao(frase[m.start("resto"):proximo.start()].replace(")", " "))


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
            if not m or not all(_atualiza_a_avaliacao(inicio.group(g) or "") for g in ("de", "ate")):
                continue
            valor = _txt.parse_brl(t.orig[frase.ini + m.start():frase.ini + m.end()])
            # correção monetária não reduz: valor menor que o da avaliação é de outra coisa
            if valor and valor >= 100 and valor >= candidatas[ultima[1]][1]:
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
            desde = frase.n[max([m.start() - len(desde_o_anterior)] + [c.end() for c in chaves if c.end() <= m.start()]):m.start()]
            atualizado = _RE_MARCA_DE_ATUALIZACAO.search(desde_o_anterior)
            if atualizado and _RE_DIVIDA_ATUALIZADA.search(desde):
                continue
            pontos = 1
            # "atualizada" vale para o valor que vem depois dela, não para o antigo que a antecede
            if atualizado or _atualizado_ate(frase.n, m.end()):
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
                original = candidatas[ultima[1]] if pontos == 4 and ultima and ultima[0] >= i - 1 else None
                if original and original[0] >= 1 and valor < original[1]:
                    pontos = 1  # valor "atualizado" menor que o original não o substitui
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
    # valor atualizado: o original é o que vem logo antes, e a data que conta é a da avaliação original
    antes = [p for p, (pts, v, _) in candidatas.items()
             if pontos == 4 and pts >= 1 and p < pos and pos - p <= 400 and abs(v - valor) > 0.01]
    fim = frase.fim
    if antes:
        anterior, pos = pos, max(antes)
        frase = candidatas[pos][2]
        _registrar(ex, "avaliacao_original", candidatas[pos][1], t.evidencia_da_frase(frase, pos - frase.ini))
        na_mesma_frase = frase.ini <= anterior < frase.fim
        fim = anterior if na_mesma_frase else frase.fim
    if pontos == 4:
        # a data que vem depois de "atualizado" é a da correção, e não a da avaliação
        marca = _RE_MARCA_DE_ATUALIZACAO.search(t.n, pos if antes else frase.ini, fim)
    else:
        marca = _RE_MARCA_DE_ATUALIZACAO.search(t.n, pos, fim)
    fim = marca.start() if marca else fim
    datas = _datas_da_avaliacao(t, frase.ini, fim, pos, 160 if antes else 120)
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
        elif _RE_MES_ANO.search(t.n, frase.ini, fim):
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
    r"\b(?:des)?ocupad[oa]s?\b|\bdesabitad|\binvadid[oa]s?\b|\bhabitad|\blocad[oa]|\balugad|\barrendad|\bocupantes?\b|\bmorador(?:es)?\b|"
    r"\binvasor(?:es)?\b|\bposseiros?\b|\bocupac(?:ao|oes)\b|\binvas(?:ao|oes)\b|"
    r"\bposse\s+(?:livre|direta\s+de\s+terceiros|de\s+terceiros)|\bvag[oa]\b|"
    r"\bvazi[oa]\b|livres?\s+de\s+pessoas"
)
_RE_OCUPACAO_GENERICA = re.compile(
    r"eventua|porventura|ocupad[oa]s?\s+ou\b|\bou\s+desocupad|"
    r"estado\s+(?:de\s+)?(?:ocupacao|conservacao)(?!\s*:\s*(?:des)?ocupad)|"
    r"(?<!direito\sde\s)preferencia|direito\s+de\s+preferencia(?!\s*(?:[:?(-]|nao\b|$)|\s+e\s+(?:[oa]\s+)?(?:imovel|sitio|fazenda|chacara))|ocupante\s+nao\s+esta\s+dispensado|habilitacao|independentemente"
)
_RE_DESOCUPACAO_DE_PRAXE = re.compile(r"\bdesocupacao\b")


# "área ocupada por pastagem" fala do uso do solo; "a região é ocupada por sítios", da vizinhança
_RE_OCUPADO_POR_USO = re.compile(
    r"\s+(?:(?:em\s+sua\s+(?:maioria|maior\s+parte|totalidade)|predominantemente|principalmente|parcialmente|"
    r"totalmente|quase\s+tod[ao]|quase\s+totalmente|atualmente)\s+)?(?:por|com|de)\s+"
    r"(?:(?:um|uma|uns|umas|o|a|os|as|sua|seu)\s+)?(?:propriedades|pastage|pasto|lavoura|cultur|plantac|plantio|"
    r"vegetac|mata\b|matas\b|mato\b|capim|braquiaria|floresta|eucalipt|cana\b|cafe\b|citr|laranja|soja|milho|"
    r"reflorest|benfeitoria|construc|edificac|capoeira|brejo|varzea|reserva|app\b|area|residencia|chacara|sitio|fazenda|industria|"
    r"comercio|galpo|estrada|represa|lago|acude)"
)
_REGIAO = r"(?:regiao|entorno|vizinhanca|arredores|bairro|redondezas?|circunvizinhanca|municipio|cidade)\b"
_DONO_DA_FRASE = r"(?:imove(?:l|is)|bem|sitios?|fazendas?|chacaras?|glebas?|propriedades?|terrenos?|areas?|lotes?|casas?)\b"
# a região só importa quando é o sujeito ("o bairro é ocupado por chácaras"); no endereço, não
_RE_REGIAO_COMO_SUJEITO = re.compile(
    rf"(?:(?:^|[,;:]|\b(?:e|que|enquanto|mas|onde)\b)\W*(?:tod[oa]\s+)?[oa]s?\s+|^\W*(?:n?[oa]s?\s+)?)(?P<regiao>{_REGIAO})")
_RE_VERBO_ATE_O_TERMO = re.compile(r"\b(?:e|sao|esta|estao|foi|encontra(?:m|-se|m-se)?)\b[^.;:]{0,25}$|^\s*(?:\w+\s+)?$")
_RE_REGIAO_FEMININA = re.compile(r"regiao|vizinhanca|redondeza|circunvizinhanca|cidade")
# "em bairro residencial, ocupado por casas": o aposto é do bairro
_RE_BAIRRO_ANTES = re.compile(rf"\b{_REGIAO}[^,;]{{0,40}},\s*$")
_RE_POR_CONSTRUCOES = re.compile(r"\s+(?:\w+\s+)?por\s+(?:\w+\s+)?(?:casas|chacaras|sitios|predios|residencias|industrias|condominios|propriedades)\b")
_BENS = r"(?:imove(?:l|is)|sitios?|fazendas?|chacaras?|glebas?|propriedades?|terrenos?|areas?|lotes?)"
# "imóvel vizinho ao avaliando" e "sítio lindeiro ao norte" são o do lado; "imóvel vizinho ao parque" pode ser o próprio
_RE_IMOVEL_VIZINHO = re.compile(
    rf"\b(?:{_BENS}|casas?)\s+(?:(?!(?:e|sao|esta|estao|fica|ficam|com|sem|em|tem|possui)\b)\w+\s+)?(?:vizinh[oa]s?|lindeir[oa]s?|limitrofes?|confinantes?|confrontantes?)\b"
    r"(?!\s+(?:a|ao|aos|as|da|do|de|com)\s+(?!(?:(?:referid|presente|mesm|nosso|propri)\w*\s+)?(?:avaliand|avaliad|penhorad|leiload|norte\b|sul\b|leste\b|"
    rf"oeste\b|direita\b|esquerda\b|montante\b|jusante\b|nascente\b|poente\b|nordeste\b|sudeste\b|sudoeste\b|noroeste\b|lado\b|fundos?\b|{_BENS}(?=\s+(?:avaliad|"
    r"avaliand|em\s+(?:questao|analise|leilao|tela)|objeto|penhorad|leiload|periciad|vistoriad|descrit|e\b|esta|encontra|tem\b|possui)|"
    r"\s*(?:[,.;]|$)))))"
)
_PESSOA = (
    r"(?:terceir[oa]s?|executad[oa]s?|devedor\w*|requerid[oa]s?|invasor\w*|posseir\w*|inquilin\w*|locatari\w*|"
    r"arrendatari\w*|"
    r"comodatari\w*|parceir[oa]s?|meeir\w*|caseir\w*|famili(?:as?|ares)|morador\w*|herdeir\w*|filh[oa]s?|"
    r"genitor\w*|espos[oa]|"
    r"conjuge|parentes?|coproprietari\w*|possuidor\w*|ocupantes?|funcionari\w*|empregad[oa]s?|pessoas?|"
    r"sem[\s-]terras?|assentad[oa]s?|"
    r"acampad[oa]s?|empresas?|ltda|eireli|s[./]\s?a)\b"
)
_RE_POR_PESSOA = re.compile(
    rf"\s+(?:\w+\s+){{0,2}}?(?:por|pel[oa]s?)\s+(?:(?:\w+\s+){{0,2}}?{_PESSOA}|(?:[\w./&'-]+\s+){{1,6}}?(?:ltda|"
    rf"eireli|s[./]\s?a)\b)")
# quem usa o solo: "lavoura explorada por terceiros", "residência do executado", "indústria X, locatária"
_RE_PESSOA_NO_USO = re.compile(rf"\b(?:{_PESSOA}|proprietari[oa]s?\b)|{_txt.RE_ONDE_ALGUEM_ESTA.pattern}")
_RE_SEM_LIGACAO = re.compile(
    r"\b(?:sem|nao|nem|livre)\b[^,;]{0,40}$|\b(?:conforme|segundo|inform\w+|declar\w+|relat\w+|intim\w+|"
    r"cientific\w+)\b[^;]{0,50}$")
# "IMÓVEL OCUPADO:" como título de cláusula: o resto trata do que fazer, e não de quem está no imóvel
_RE_PROVIDENCIA = re.compile(
    r"\b(?:desocup|imiss|imitid|providenc|responsab|arrematant|adquirent|comprador|mandado|despej|reintegr|"
    r"medidas?\b|por\s+conta\b)")
_RE_SEM_RESPOSTA = re.compile(
    r"\W*(?:$|(?:nao|nada|sem|nenhum\w*|desconhec\w*|ignorad\w*|prejudicad\w*|verificar|consultar|a\s+(?:verificar|"
    r"confirmar|apurar)|"
    r"n/\s?[acid])(?![\w]))")
_RE_QUEM_ESTA = re.compile(
    rf"\b(?:resid(?:e|em|indo)|mora|moram|morando|habita|habitam|vive|vivem)\b|^\W*(?:(?:o|a|os|as|um|uma|por|"
    rf"pel[oa]s?)\s+)?(?:\w+\s+)?{_PESSOA}|"
    rf"\b(?:ocupad[oa]s?|(?:na|sob\s+a|em)\s+posse)\s+(?:por|pel[oa]s?|d[eoa]s?)\s+(?:\w+\s+)?{_PESSOA}"
)


# "IMÓVEL OCUPADO: a desocupação será feita por mandado de imissão na posse": o título de cláusula não afirma como o texto
# corrido, mas dá o imóvel por ocupado, e sai a confirmar. "Imóvel ocupado: não" e a cláusula em tese não dizem nada
_RE_TITULO_OCUPADO = re.compile(
    r"\b(?:imove(?:l|is)|bem|bens|area|sitio|fazenda|chacara|gleba|lote|terreno|propriedade)\s+(?P<termo>ocupad[oa]s?)\s*:\s*(?P<resto>.+)", re.S)


def _titulo_que_da_por_ocupado(n: str) -> Optional[int]:
    """Posição do termo no título "IMÓVEL OCUPADO:" seguido só da providência de desocupação."""
    m = _RE_TITULO_OCUPADO.search(n)
    if not m or _enr._RE_HIPOTESE.search(n[:m.start()]):
        return None
    resto = m.group("resto")
    if _RE_SEM_RESPOSTA.match(resto) or not _RE_PROVIDENCIA.search(resto):
        return None
    if _enr._RE_HIPOTESE.search(resto[:200]) or _RE_OCUPACAO_GENERICA.search(resto[:60]):
        return None
    return m.start("termo")


# edital de modelo, com uma cláusula por título em maiúsculas ("HIPOTECA:", "MEAÇÃO:", "IMÓVEL OCUPADO:", "COMISSÃO:"): ali o
# título nomeia a hipótese de que a cláusula trata, e não o estado do imóvel
_RE_TITULO_EM_MAIUSCULAS = re.compile(r"(?:\d+[.)]\s*)?[A-ZÀ-Ý][A-ZÀ-Ý0-9 ,/()\-]{3,70}:")


def _serie_de_titulos(t: _Texto) -> bool:
    return sum(1 for p in t.linhas if _RE_TITULO_EM_MAIUSCULAS.match(t.orig, p)) >= 4


def _titulo_de_clausula(resto: str) -> bool:
    """O que vem depois de "IMÓVEL OCUPADO:" é cláusula (ou resposta em branco), e não afirmação?"""
    if re.match(r"\s*(?:sim\b|pel[oa]s?\b|por\b)", resto):
        return False
    if _RE_SEM_RESPOSTA.match(resto):
        return True
    clausula = _RE_PROVIDENCIA.search(resto) or _RE_OCUPACAO_GENERICA.search(resto[:60]) or _enr._RE_HIPOTESE.search(resto[:60])
    quem = _RE_QUEM_ESTA.search(resto)
    return bool(clausula) and not (quem and not _RE_SOB_CONDICAO.search(resto[:quem.start()]))


def _nomeia_pessoa(trecho: str, nomes: Iterable[tuple[int, int]] = ()) -> bool:
    """O trecho que segue "ocupado por ..." liga o uso do solo a alguém?"""
    achados = [m.start() for m in _RE_PESSOA_NO_USO.finditer(trecho[:160])] + [a for a, _ in nomes if 0 <= a < 160]
    return any(";" not in trecho[:p] and not _RE_SEM_LIGACAO.search(trecho[:p]) for p in achados)


# "o imóvel é vizinho de sítio [ocupado por posseiros]"
_RE_AO_LADO_DE = re.compile(
    rf"\b(?:(?:vizinh|lindeir|confront|confin|limitrof)\w*\s+(?:a|ao|de|do|da|com)|divisas?\s+com)\s+(?:(?:um|uma|o|a|outr[oa])\s+)?{_BENS}\s*$")


def _e_do_vizinho(antes: str) -> bool:
    """O que vem antes do termo de ocupação tem por sujeito o imóvel do lado?"""
    if _RE_AO_LADO_DE.search(antes):
        return True
    mencoes = list(_RE_IMOVEL_VIZINHO.finditer(antes))
    if not mencoes:
        return False
    vizinho, entre = mencoes[-1], antes[mencoes[-1].end():]
    if _txt.volta_ao_imovel(antes[:vizinho.start()], entre):
        return False
    if re.search(rf";|\b(?:[oa]s?|est[ea]s?|n[oa]s?)\s+{_DONO_DA_FRASE}|\b(?:e|como|quanto)\s+[oa]\s+avalia[dn]", entre):
        return False
    # "o imóvel e a área vizinha estão ocupados": o sujeito são os dois
    if re.search(r"\b(?:estao|sao|encontram)\b", entre) and re.search(
            rf"{_DONO_DA_FRASE}[^,;]{{0,40}}\be\s+(?:[oa]s?\s+)?$", antes[:vizinho.start()]):
        return False
    if "," not in entre:
        return len(entre) <= 60
    if re.fullmatch(r"\s*,\s*(?:que\s+(?:esta|(?:se\s+)?encontra(?:-se)?)\s+)?(?:atualmente\s+)?", entre):
        return True  # "o imóvel vizinho, ocupado por invasores, não interfere"
    # "o sítio vizinho, ao norte, está ocupado": o aposto não muda o sujeito que abre a frase
    return entre.count(",") == 2 and bool(re.fullmatch(r"\W*(?:[oa]s?\s+)?", antes[:vizinho.start()]))


def _e_da_regiao(antes: str, termo: str, por_pessoa: Optional[re.Match[str]]) -> bool:
    """O sujeito de "ocupado" é o bairro ou a vizinhança, e não o imóvel que fica nele?

    "Ocupado pelo executado" nunca é do bairro; "ocupado por famílias" pode ser, se o bairro é o sujeito.
    """
    sujeitos = list(_RE_REGIAO_COMO_SUJEITO.finditer(antes))
    if not sujeitos or por_pessoa and re.search(r"\bpel[oa]s?\b", por_pessoa.group(0)):
        return False
    sujeito, entre = sujeitos[-1], antes[sujeitos[-1].end():]
    if bool(_RE_REGIAO_FEMININA.match(sujeito.group("regiao"))) != (termo.rstrip("s")[-1] == "a"):
        return False
    # "a região do imóvel é ocupada" ainda é a região; "a região é boa e o imóvel está ocupado", não
    entre = re.sub(rf"\bd[oa]\s+(?:\w+\s+)?{_DONO_DA_FRASE}", " ", entre)
    return not re.search(rf"[;:]|\b{_DONO_DA_FRASE}", entre) and bool(_RE_VERBO_ATE_O_TERMO.search(entre))


_SUBSTANTIVOS_DE_OCUPACAO = ("ocupac", "invas", "posseiro", "ocupante", "morador")


_RE_CAMPO_NEGADO = re.compile(rf"\s*{_txt.CAMPO_NEGADO}")  # "Imóvel ocupado: não" responde o campo
# "Situação: imóvel ocupado: a desocupação correrá por conta do arrematante": o rótulo faz do termo a resposta, e não o título
_RE_ROTULO_DE_SITUACAO = re.compile(r"\b(?:situacao|status|condicao|estado)(?:\s+(?:atual|d[oa]\s+\w+|de\s+ocupacao))?\s*:\s*(?:\w+\s+){0,2}$")


def _termo_de_ocupacao(n: str, seguinte: str = "", nomes: Iterable[tuple[int, int]] = ()) -> tuple[Optional[re.Match[str]], str]:
    """Primeiro termo da frase que fala da ocupação do imóvel, e a frase sem os que não falam.

    ``seguinte`` é a frase que vem depois, para o título que termina nos dois-pontos; ``nomes``, as
    posições dos nomes de pessoa na frase.
    """
    primeiro = None
    for m in _RE_TERMO_DE_OCUPACAO.finditer(n):
        # tabela sem pontuação vira uma frase enorme: basta o que está perto do termo
        antes, depois = n[max(0, m.start() - 1500):m.start()], n[m.end():m.end() + 1500]
        dois_pontos = re.match(r"\s*:", depois)
        por_pessoa = _RE_POR_PESSOA.match(depois)
        fora = (
            bool(dois_pontos) and not _RE_CAMPO_NEGADO.match(depois, dois_pontos.end()) and not _RE_ROTULO_DE_SITUACAO.search(antes)
            and _titulo_de_clausula(depois[dois_pontos.end():].strip() or seguinte)
            or bool(_RE_OCUPADO_POR_USO.match(depois)) and not _nomeia_pessoa(depois, [(a - m.end(), b) for a, b in nomes]) and not _txt.obra_de_alguem(depois)
            or bool(_RE_BAIRRO_ANTES.search(antes) and _RE_POR_CONSTRUCOES.match(depois)) and not _nomeia_pessoa(depois)
            or _e_do_vizinho(antes)
            or m.group(0).startswith(("ocupad", "habitad")) and _e_da_regiao(antes, re.match(r"\w+", n[m.start():]).group(0), por_pessoa)
            or m.group(0).startswith("ocupad") and _txt.lugar_ocupado(m.group(0), antes, depois)
            or m.group(0).startswith(_SUBSTANTIVOS_DE_OCUPACAO) and _txt.ocupacao_de_outra_coisa(m.group(0), antes, depois)
        )
        if fora:
            n = n[:m.start()] + " " * (m.end() - m.start()) + n[m.end():]
        else:
            primeiro = primeiro or m
    return primeiro, n


# a oração principal diz como o imóvel está, e não só o que fazer com quem o ocupa
_RE_OCUPACAO_AFIRMADA = re.compile(
    rf"\b(?:esta|estao|encontra\w*|acha\w*|permanece\w*|e|possui|ha|existem?|constat\w+|verific\w+)(?:-se)?\s+(?:se\s+)?(?:\w+\s+){{0,2}}?"
    rf"(?:{_RE_TERMO_DE_OCUPACAO.pattern})|\bocupad[oa]s?\s+(?:\w+\s+)?(?:por|pel[oa]s?)\b")


# "o acesso é bom, estando o imóvel ocupado pelo executado" afirma; "Estando o imóvel ocupado, ..." é condição
_RE_ESTANDO_OCUPADO = re.compile(
    rf"(?<=[a-z0-9)], )estando(?=\s+[^,;:]{{0,60}}?\bocupad[oa]s?{_RE_POR_PESSOA.pattern})")


# "não se constatou ocupação": o "se" não é o da condição
_RE_SE_CONSTATOU = re.compile(r"(?<![-\w])se(?=\s+(?:constat|verific|apur|identific)ou\b)")


# "há posseiros na região do imóvel" não diz que estão nele, nem que não estão
_RE_GENTE_NA_REGIAO = re.compile(
    rf"\b(?:ha|existem?|constat\w+|verific\w+|encontrad\w+)(?:-se)?\s+(?:\w+\s+){{0,3}}?(?:posseiros?|invasor(?:es)?|ocupantes)\s+n[oa]s?\s+"
    rf"{_REGIAO}\s+d[oa]s?\s+{_BENS}\b")


def _so_hipotese(n: str, desde: int, pos: int) -> bool:
    """O termo em ``pos`` só é suposto pela oração que começa em ``desde``: "caso esteja", "eventual", "poderá"?"""
    generica = _RE_OCUPACAO_GENERICA.search(n, desde)
    return bool((generica and generica.start() < pos + 20) or _RE_GENERICA.search(n[max(desde, pos - 60):pos]) or _enr._RE_HIPOTESE.search(n[max(desde, pos - 100):pos]))


def _ocupacao(t: _Texto, ex: Extracao) -> None:
    achados: dict[str, list[tuple[_Frase, int]]] = {}
    em_hipotese: list[tuple[_Frase, int]] = []  # "tratando-se de imóvel ocupado pelo executado"
    praxe = False
    # pergunta, campo, formulário de marcar, passado e cláusula geral são lidos no documento inteiro, e saem do texto das frases
    linhas = list(t.n)
    for p in t.linhas:
        if p and linhas[p - 1] == " ":
            linhas[p - 1] = "\n"
    respondidos, limpo = _txt.ocupacao_respondida("".join(linhas), t.orig)
    # a linha nova que é outra frase, sem ponto na de cima, e a oração que afirma por si ("não há direito de preferência e o imóvel está ocupado")
    novas = [p + 1 for p, c in enumerate(limpo) if c == ";" and t.n[p] in " -\u2013\u2014"]
    frases = [f if limpo[f.ini:f.fim] == t.n[f.ini:f.fim] else _Frase(f.ini, f.fim, _RE_SE_REFLEXIVO.sub(_apagar, limpo[f.ini:f.fim])) for f in t.frases]
    for ini, fim, estado in respondidos:
        frase = t.frase_em(ini)
        achado = (_Frase(ini, fim, ""), 0) if fim - ini > 20 or not t.frases else (frase, ini - frase.ini)
        (em_hipotese if estado in ("a confirmar", "duvidoso", *_txt.TIRA_A_BASE_DO_VAZIO) else achados.setdefault(estado, [])).append(achado)
    for i, frase in enumerate(frases):
        nomes = [(a - frase.ini, b - frase.ini) for a, b in t.nomes if frase.ini <= a < frase.fim]
        lida = _txt.sem_formulas(frase.n)
        m, n = _termo_de_ocupacao(lida, frases[i + 1].n if i + 1 < len(frases) else "", nomes)
        if not m:
            praxe = praxe or bool(_RE_DESOCUPACAO_DE_PRAXE.search(frase.n))
            titulo = _titulo_que_da_por_ocupado(lida)
            if titulo is not None and not (t.orig[frase.ini + titulo:frase.ini + titulo + 7].isupper() and _serie_de_titulos(t)):
                em_hipotese.append((frase, titulo))
            perto = _RE_GENTE_NA_REGIAO.search(frase.n)
            if perto and not _enr._RE_HIPOTESE.search(frase.n[:perto.start()]):
                em_hipotese.append((frase, perto.start()))
            continue
        if _txt.RE_CONSTATADA_COMO_CONDICAO.match(n):  # "constatada a ocupação por posseiros, caberá ao arrematante ..."
            if _RE_POR_PESSOA.match(n, m.end()) or m.group(0).startswith(("posseiro", "invasor")):
                em_hipotese.append((frase, m.start()))
            continue
        n = _RE_SE_CONSTATOU.sub(_apagar, n)
        nova = bisect_right(novas, frase.ini + m.start())
        desde = max(0, novas[nova - 1] - frase.ini) if nova else 0  # "Não poderá ser visitado<linha>Imóvel ocupado": o "poderá" é da linha de cima
        while m and _so_hipotese(n, desde, m.start()):
            # "não poderão ser visitados os imóveis ocupados, e este está ocupado pelo executado": a oração seguinte afirma por si
            nova = bisect_right(novas, frase.ini + m.start())
            desde = novas[nova] - frase.ini if nova < len(novas) and novas[nova] < frase.fim else len(n)
            m = _RE_TERMO_DE_OCUPACAO.search(n, desde)
        if not m:
            continue
        while m and _oracao_do_tratando_se(n, m.start()):
            if m.group(0).startswith("ocupad") and _RE_POR_PESSOA.match(n, m.end()):
                em_hipotese.append((frase, m.start()))
            # "tratando-se de imóvel ocupado, informa-se que o sítio está ocupado pelo executado": vale a menção seguinte
            n = n[:m.start()] + " " * (m.end() - m.start()) + n[m.end():]
            m = _RE_TERMO_DE_OCUPACAO.search(n, m.end())
            principal = re.match(r"[^,;:]*", n[m.end():]).group(0) if m else ""
            if m and not _RE_OCUPACAO_AFIRMADA.search(n[max(0, m.start() - 60):m.end()] + principal):
                m = None
        if not m:
            continue
        presente = re.sub(r"\bencontrava(-se)?\b", r"encontra\1", n)
        presente = re.sub(r"(?<=[a-z])-se\b", "", presente)  # "encontra-se", "informa-se": não é o "se" da condição
        presente = re.sub(r"\b(?:se\s+)?(?:estava|achava(?:-se)?)\b", "esta", presente)
        presente = _RE_ESTANDO_OCUPADO.sub("esta", presente)
        # "O imóvel está ocupado? Não.": a frase acaba na interrogação, e a resposta vem na seguinte
        pergunta = "? " + (_txt.resposta_da_pergunta(limpo, frase.fim) or "") if limpo[frase.fim:frase.fim + 1] == "?" else ""
        forca = _txt.forcas_da_ocupacao(presente + pergunta, sujeito_conferido=True)
        if forca.pop("a confirmar") and not any(forca.values()):  # "nenhum posseiro concordou em sair"
            em_hipotese.append((frase, m.start()))
        # "o lote 1 está desocupado e o lote 2 está ocupado": os dois estados valem, e o achado sai a confirmar
        for estado in forca:
            if forca[estado] and forca[estado] == max(forca.values()):
                achados.setdefault(estado, []).append((frase, m.start()))
    for frase in frases:  # "o executado reside no imóvel", "posseiros ocupam a área"
        pergunta = " ".join(limpo[frase.fim:frase.fim + 200].split())[:16] if limpo[frase.fim:frase.fim + 1] == "?" else ""  # "... reside no imóvel? Sim."
        for pos, estado in _txt.moradia_declarada(frase.n + pergunta, t.n):
            lista = achados.setdefault("ocupado", []) if estado == "ocupado" else em_hipotese
            if pos < len(frase.n) and all(f is not frase for f, _ in lista):
                lista.append((frase, pos))
    if len(achados) == 2:
        ex.avisar("O documento afirma ocupação e desocupação em pontos diferentes; confirme no local.")
        evs = [t.evidencia_da_frase(f, p) for f, p in achados["ocupado"][:MAX_EVIDENCIAS]]
        ex.sinais.add("ocupado")
        ex.evidencias_sinais["ocupado"] = evs
        ex.certeza_sinais["ocupado"] = "baixa"
        return
    if list(achados) == ["desocupado"] and any(estado in _txt.TIRA_A_BASE_DO_VAZIO for _, _, estado in respondidos):
        achados.clear()  # "O imóvel está desocupado. Será entregue desocupado? Não."
    if not achados and em_hipotese:
        _anotar_sinal(ex, "ocupado", "baixa", [t.evidencia_da_frase(f, p) for f, p in em_hipotese[:MAX_EVIDENCIAS]])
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
        if _detecta("sem_georreferenciamento", frase.n, ""):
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
        rf"(?:total\s+)?(?:d[oa]\s+)?(?:(?:referid|presente)\w*\s+)?(?:(?:imovel|sitio|fazenda|chacara|gleba|propriedade|terreno)\s+)?"
        rf"(?:(?:e|esta|sao|estao)\s+)?(?:de\s+|com\s+|em\s+|(?:cobert|compost|ocupad|constituid)[ao]s?\s+"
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


# de que é o percentual: o próprio imóvel, outra coisa (vizinho, município, amostra) ou uma parte dele
_RE_DO_PROPRIO_IMOVEL = re.compile(
    r"(?:^\W*|\b(?:n?[oa]|est[ea]|nest[ea])\s+(?:\w+\s+)?)(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade|"
    r"terreno)\b(?!\s+(?:\w+\s+)?(?:vizinh|lindeir|limitrof|confinant|paradigma|ofertad|pesquisad|comparativ))|\barea\s+total\b|\b[oa]\s+avaliand[oa]\b"
)
# depois do percentual, diz de quem ele é: "70% de vegetação nativa no imóvel"
_RE_DEPOIS_DO_PROPRIO_IMOVEL = re.compile(
    r"\s*(?:\([^)]*\)\s*)?(?:d[oa]|n[oa])\s+(?:area\s+(?:total\s+)?d[oa]\s+)?(?:(?:referid|presente)\w*\s+)?"
    r"(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade|terreno)\b"
    r"(?!\s+(?:\w+\s+)?(?:vizinh|lindeir|limitrof|confinant))")
_RE_DE_OUTRA_COISA = re.compile(
    r"(?:^|[,;:]|\b(?:e|que|enquanto|mas)\b)\W*(?:n?[oa]s?\s+)(?:vizinh[oa]s?|lindeir[oa]s?|confrontantes?)\b|"
    r"\b(?:amostras?|paradigmas?|comparativ[oa]s?|elementos?\s+(?:de\s+pesquisa|n?[º.o]*\s*\d)|ofertad[oa]s?|"
    r"pesquisad[oa]s?)\b|\barea\s+(?:restante|dos\s+fundos)\b|"
    r"(?:^|[,;:]|\b(?:e|que|enquanto|mas)\b)\W*[oa]\s+(?:bacia|bioma|estado\s+de)\b|^\W*n[oa]\s+(?:bacia|bioma|estado)\b"
)
# uma parte do imóvel: o percentual só é dela quando ela é o sujeito ("da reserva legal, 90%...") ou quando
# o percentual a qualifica ("possui APP com 90%..."); em "possui reserva legal e 85% de mata nativa", não
_RE_PARTE_DO_IMOVEL = re.compile(
    r"\b(?P<area>areas?\s+(?:de|da|das|destinada\s+a)\s+)?(?:reservas?\s+(?:legal|florestal|legais)|preservacao\s+permanente|apps?\b|"
    r"mata\s+ciliar|faixas?\s+de\s+servidao|faixas?\b|servidao\b)"
)
_RE_ABRE_COM_A_PARTE = re.compile(
    r"(?:(?:^|[;:])\W*(?:(?:(?:tod)?[oa]s?|d[aeo]s?|n[ao]s?|sua|dentro\s+d[ao])\s+){0,3}|"
    r"(?:,|\b(?:e|que|enquanto|mas)\b)\W*(?:tod[oa]\s+)?(?:as?|os?|d[ao]s?|n[ao]s?|sua)\s+)$"
)
_RE_QUALIFICA_A_PARTE = re.compile(r"^[^,;]{0,60}?\b(?:com|compost[ao]|cobert[ao]|formad[ao]|constituid[ao]|que|cuj[ao]|onde)\b[^,;]{0,40}$")
_RE_NOVO_ITEM = re.compile(r"(?:,|\be)\s+(?:(?:cerca\s+de|aproximadamente|outros|os|mais|ha|tem|possui|com)\s+)*$")
_RE_SUJEITO_DE_FORA = re.compile(
    rf"(?:^|[,;:]|\be\b|\benquanto\b|\bque\b)\W*(?:tod[oa]\s+)?(?:o|a|os|as)\s+{_REGIAO}|"
    rf"^\W*(?:em\s+)?(?:n[oa]s?\s+)?{_REGIAO}|"
    rf"\barea\s+d[oa]\s+{_REGIAO}|\bmedia\s+d[oa]\s+{_REGIAO}"
)
_RE_DEPOIS_DE_OUTRA_COISA = re.compile(
    rf"\s*(?:\([^)]*\)\s*)?(?:d[oa]s?|n[oa]s?)\s+(?:area\s+(?:total\s+)?d[oa]\s+)?(?:{_REGIAO}|estado\b|bacia\b|"
    rf"reserva\s+(?:legal|florestal)|"
    r"area\s+de\s+(?:preservacao|reserva)|app\b|faixa\b|(?:imovel|sitio|propriedade|fazenda|area)\s+(?:vizinh|"
    r"lindeir|limitrof))"
)
_RE_TITULO_DE_AMOSTRA = re.compile(r"^\W*(?:amostras?|paradigmas?|elementos?|comparativos?|ofertas?)\b")


def _vegetacao_de_outra_coisa(frase: str, m: re.Match[str], anterior: str) -> bool:
    """O percentual é do vizinho, do município, de uma amostra do laudo ou só de uma parte do imóvel?"""
    if _RE_DEPOIS_DE_OUTRA_COISA.match(frase, m.end()) or _percentual_de_uma_parte(frase, m):
        return True
    if _RE_DEPOIS_DO_PROPRIO_IMOVEL.match(frase, m.end()):
        return False
    ate = frase[:m.end()]
    proprio = max((x.end() for x in _RE_DO_PROPRIO_IMOVEL.finditer(ate)), default=-1)
    alheio = [x.end() for padrao in (_RE_DE_OUTRA_COISA, _RE_SUJEITO_DE_FORA, _RE_IMOVEL_VIZINHO) for x in padrao.finditer(ate)]
    if alheio:
        return max(alheio) > proprio
    # "Amostra 2: Fazenda X. Possui 90% de mata nativa": a frase continua a falar da amostra
    return proprio < 0 and bool(_RE_TITULO_DE_AMOSTRA.match(anterior))


def _percentual_de_uma_parte(frase: str, m: re.Match[str]) -> bool:
    """O percentual é da reserva legal, da APP ou de uma faixa, e não do imóvel?"""
    partes = list(_RE_PARTE_DO_IMOVEL.finditer(frase, 0, m.end()))
    if not partes:
        return False
    parte = partes[-1]
    if parte.start() >= m.start():
        # "toda a área de preservação permanente é composta": a própria área é a parte
        return bool(parte.group("area") and re.fullmatch(r"(?:toda\s+a|totalidade\s+da)\s+", frase[m.start():parte.start()]))
    entre = frase[parte.end():m.start()]
    if _RE_DO_PROPRIO_IMOVEL.search(" " + entre):
        return False
    if _RE_ABRE_COM_A_PARTE.search(frase[:parte.start()]):
        # "reserva legal averbada, e 85% de mata nativa": outro item, a não ser que a parte venha com artigo
        return not (_RE_NOVO_ITEM.search(entre) and not re.search(r"\b(?:[oa]s?|d[ao]s?|n[ao]s?|sua)\s+$", frase[:parte.start()]))
    return bool(_RE_QUALIFICA_A_PARTE.search(entre)) and not _RE_NOVO_ITEM.search(entre)


def _vegetacao_nativa(t: _Texto, ex: Extracao) -> None:
    """Percentual do imóvel coberto por vegetação nativa, quando o documento o declara."""
    achados: list[tuple[float, Evidencia]] = []
    for i, frase in enumerate(t.frases):
        anterior = t.frases[i - 1].n if i else ""
        for padrao in (*_RE_PCT_DE_VEGETACAO, _RE_TODA_EM_VEGETACAO):
            for m in padrao.finditer(frase.n):
                if (_enr._negado(frase.n, m.start()) or _RE_GENERICA.search(frase.n[:m.start()])
                        or _vegetacao_de_outra_coisa(frase.n, m, anterior)):
                    continue
                pct = 100.0 if padrao is _RE_TODA_EM_VEGETACAO else _txt.parse_numero_br(m.group("pct"))
                if pct and 0 < pct <= 100:
                    achados.append((float(pct), t.evidencia_da_frase(frase, m.start())))
    if not achados:
        return
    maior = max(pct for pct, _ in achados)
    _registrar(ex, "vegetacao_nativa_pct", maior, *[ev for pct, ev in achados if pct == maior])


# --------------------------------------------------------------------------- #
# Frases: negação em enumeração e cláusulas de praxe
# --------------------------------------------------------------------------- #

_RE_VERIFICAR = re.compile(
    r"\b(?:cab\w+|compet\w+|dever\w+|incumb\w+)\b[^.;]{0,90}?\b(?:verificar|pesquisar|consultar|apurar|certificar|"
    r"informar-se|se\s+informar|inteirar|vistoriar|examinar|tomar\s+conhecimento|cientificar)|"
    r"\brecomenda-?se\b|\bsendo\s+de\s+responsabilidade\b[^.;]{0,60}\b(?:verificar|pesquisa|consulta)"
)
_RE_GENERICA = re.compile(
    r"(?<![-\w])(?:caso|nos\s+casos|na\s+hipotese|nas\s+hipoteses|se\s+houver|havendo|porventura|acaso|eventual\w*|"
    r"eventuais|na\s+eventualidade|quando\s+for|quando\s+(?:houver|existir|se\s+tratar)|se\s+for\s+o\s+caso|"
    r"se\s+existente\w*|se\s+se\s+tratar\s+de|"
    r"pode(?:ra|rao|m)?\s+(?:estar|haver|existir|ter|ser)|possivelmente|provavelmente)(?![-\w])"
)
# "tratando-se de X, ..." supõe X (ou o dá como causa) só até a vírgula que fecha a oração; o que a oração
# principal diz depois dela é afirmação
_RE_TRATANDO_SE = re.compile(r"(?<![-\w])(?:em\s+se\s+tratando|(?:em\s+se\s+)?tratando-?\s?se)\s+d[eoa]s?\b")
_RE_FECHA_ORACAO = re.compile(r"[;:]|,(?!\d)")
_BEM_DO_LEILAO = r"(?:(?:referid|descrit|mencionad|citad|presente)\w*\s+)?(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade|terreno|area)\b"
# dado que só cabe ao objeto deste leilão: percentual, ato, número de processo, titular, prazo, órgão que embargou
_RE_DADO_CONCRETO = re.compile(
    r"\d\s*%|\bpor\s+cento\b|(?<![\d/.])\d{1,2}/\d{1,3}(?![\d/])|\b(?:metade|um\s+terco|dois\s+tercos|um\s+quarto)\b|"
    r"(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\b|\d{7}-\d{2}|\b(?:executad|devedor)\w*|\bem\s+(?:favor|"
    r"nome)\s+d[eoa]s?\b|"
    r"\bate\s+(?:[\w/]+\s+){0,4}?(?:\d{2}/)*20\d{2}\b|\b(?:ibama|cetesb)\b"
)
_RE_BEM_DETERMINADO = re.compile(r"\b(?:[oa]|[dn][oa])\s+" + _BEM_DO_LEILAO)
# verbo ou fórmula que afirma a existência do gravame ou da situação
_RE_AFIRMA = re.compile(
    r"\b(?:consta\w*|ha|existem?|pesa\w*|recai\w*|incide\w*|possui|tem|esta|estao|encontra\w*|acha|permanece|"
    r"gravad\w*|onerad\w*|averb\w*|registr\w*|instituid\w*|constituid\w*)\b"
)


@lru_cache(maxsize=256)
def _oracoes_abertas(padrao: re.Pattern[str], frase: str) -> tuple[list[int], list[tuple[int, int, int]]]:
    """As orações que ``padrao`` abre: os fins delas, em ordem, e ``(início, fim da fórmula, fim da oração)`` de cada uma.

    O fim é -1 quando nada fecha a oração. Lidas uma vez por frase: refazer a conta a cada menção seria quadrático.
    """
    fechos = [m.start() for m in _RE_FECHA_ORACAO.finditer(frase)]
    oracoes = []
    for m in padrao.finditer(frase):
        k = bisect_left(fechos, m.end())
        oracoes.append((m.start(), m.end(), fechos[k] if k < len(fechos) else -1))
    return [fim if fim >= 0 else len(frase) for _, _, fim in oracoes], oracoes


def _oracao_do_tratando_se(frase: str, pos: int) -> str:
    """A oração "tratando-se de ..." em que a menção está; vazio quando ela está fora de uma."""
    fins, oracoes = _oracoes_abertas(_RE_TRATANDO_SE, frase)
    k = bisect_right(fins, pos)
    return frase[oracoes[k][0]:fins[k]] if k < len(fins) and oracoes[k][1] <= pos else ""


# art. 843 do CPC: o bem indivisível vai inteiro a leilão e a cota do coproprietário sai do preço
_RE_QUOTA_SOBRE_O_PRODUTO = re.compile(
    r"\bart(?:igo)?\.?\s*843\b|\b(?:sobre|com)\s+o\s+produto\s+d[ae]\s+(?:alienacao|arrematacao|venda)\b"
)
# de quem é a quota que se paga com o produto da venda
_RE_QUOTA_ALHEIA = re.compile(r"\bco-?proprietari\w*|\bcondomin\w*|\bconjuge\w*|\bmeeir\w*|\bsobre\s+o\s+produto\b")
_RE_REGRA_EM_TESE = re.compile(r"\b(?:podera|poderao|tera|terao|devera|deverao|assegurad\w+)\b")
_RE_CITA_LEI = re.compile(r"\bart(?:igo)?s?\.?\s*\d|\blei\s+(?:n[º.o]*\s*)?\d|\bestatuto\s+da\s+terra\b|\bcodigo\s+(?:civil|de\s+processo)\b")


def _padroes_do_sinal(sinal: str) -> tuple[re.Pattern[str], ...]:
    return {
        "fracao_ideal": (_enr._RE_FRACAO_TERMO, _enr._RE_FRACAO_PERCENTUAL, _enr._RE_FRACAO_ORDINARIA,
                         _enr._RE_FRACAO_DECLARADA),
        "direitos_possessorios": (_enr._RE_DIREITOS, _enr._RE_CESSAO, _enr._RE_POSSE),
        "nua_propriedade": (_enr._RE_NUA, _enr._RE_USUFRUTO, _enr._RE_USUFRUTO_SECO),
        "maior_area": (_enr._RE_MAIOR_AREA,),
        "arrendamento": (_enr._RE_ARRENDAMENTO,),
        "sem_matricula": (_enr._RE_SEM_MATRICULA,),
        "debitos_arrematante": (_enr._RE_DEBITO,),
        "passivo_ambiental": (_enr._RE_AMBIENTAL, _enr._RE_ORGAO_AMBIENTAL),
        "sem_georreferenciamento": (_enr._RE_SEM_GEO,),
        "indisponibilidade": (_enr._RE_PALAVRA_INDISP, _enr._RE_INDISPONIVEL),
        "penhoras_multiplas": (_enr._RE_PENHORAS_DECLARADAS, _enr._RE_GRAVAME_DE_TERCEIRO, _enr._RE_PENHORA),
        "recurso_pendente": (_enr._RE_RECURSO, _enr._RE_ACAO),
        "condominio_rural": (_enr._RE_CONDOMINIO_CHACARAS, _enr._RE_LOTE_DE_LOTEAMENTO, _enr._RE_FRACAO_EM_CONDOMINIO),
    }.get(sinal, ())


@lru_cache(maxsize=256)
def _ancora(sinal: str, frase: str) -> int:
    """Posição, na frase, do primeiro termo do sinal (para o recorte)."""
    posicoes = [m.start() for p in _padroes_do_sinal(sinal) for m in [p.search(frase)] if m]
    return min(posicoes) if posicoes else 0


# sinais cujos termos costumam vir enumerados numa só negação
_NEGADOS_EM_ENUMERACAO = ("arrendamento", "nua_propriedade", "direitos_possessorios")


@lru_cache(maxsize=256)
def _tudo_negado(sinal: str, frase: str) -> bool:
    """"Livre de arrendamento, parceria ou comodato": cada termo da frase está sob a negação.

    ``enriquecer._negado`` para na vírgula e leria "parceria" como afirmada.
    """
    if sinal not in _NEGADOS_EM_ENUMERACAO:
        return False
    posicoes = [m.start() for p in _padroes_do_sinal(sinal) for m in p.finditer(frase)]
    return bool(posicoes) and all(_enr._negado(frase, p) or _enr.negado_em_lista(frase, p) for p in posicoes)


# "sem autorização para o desmatamento" nega a licença, e não o desmatamento
_RE_SEM_LICENCA = re.compile(
    r"\b(?:sem|(?:falta|ausencia|inexistencia)\s+de|nao\s+(?:ha|havia|houve|consta\w*|possui\w*|(?:foi|"
    r"foram)\s+\w+))\s+(?:(?!necessidade\b)\w+\s+){0,2}?(?:autorizac|licenc|permiss|alvara)\w*")

# licença que não cobre o que foi feito
_LICENCA_SEM_VALOR = (
    r"vencid|expir|caduc|cassad|revogad|cancelad|anulad|suspens|indeferid|negad|falsa|falsific|"
    r"(?:nao|nunca|jamais)\s+(?:(?:foi|foram|fora|haver|ter|sido|se)\s+)*(?:obti|obtev|apresent|conced|emiti|expedi|renov|localiz|"
    r"encontr|comprov|consta|requeri|solicit|exib)"
)

# "não houve desmatamento", "desmatamento realizado com autorização": nega o passivo, ou o dá por regular
_RE_DESMATAMENTO_REGULAR = re.compile(
    r"\bnao\s+(?:houve|ocorreu|(?:foi|foram|se)\s+\w+|[a-z]+(?:ou|eu)(?:-se)?)\s+(?:(?!mas\b|e\b|autoriz|"
    r"licen)\w+\s+){0,3}?desmatamento\b|"
    r"\bdesmatamento\s+(?:(?!nao\b|sem\b)\w+\s+){0,3}?(?:com\s+(?:(?!falta\b|ausencia\b)\w+\s+){0,2}?(?:autorizac|"
    r"licenc)\w+|(?:autorizad|licenciad)o)\b"
    rf"(?![^.;]{{0,60}}\b(?:{_LICENCA_SEM_VALOR}|irregular|alem\b|exced))"
)


def _onde_afirma(sinal: str, frase: str, original: str) -> list[int]:
    """Posições, em ordem, das menções que fundam o sinal na frase, pelo leitor que está em ``enriquecer``."""
    if sinal == "passivo_ambiental":
        frase = _RE_SEM_LICENCA.sub(_apagar, _RE_DESMATAMENTO_REGULAR.sub(_apagar, frase))
    if sinal == "fracao_ideal" and _enr._RE_QUOTA_NO_PRECO.search(frase) and _e_objeto_da_venda(sinal, frase):
        # o leitor toma toda quota-parte citada com o art. 843 pela que se paga com o preço
        frase = _enr._RE_QUOTA_NO_PRECO.sub(_apagar, frase)
    if sinal == "fracao_ideal":  # "60% da gleba é de vegetação nativa" não é fração à venda
        frase = _RE_PCT_DE_VEGETACAO[0].sub(_apagar, frase)
    return sorted({pos for _, pos in _enr.mencoes_do_sinal(sinal, [frase], original)})


def _detecta(sinal: str, frase: str, original: str) -> bool:
    return bool(_onde_afirma(sinal, frase, original))


def _depois_de(padrao: re.Pattern[str], frase: str, pos: int) -> bool:
    """A fórmula ``padrao`` começa antes da posição (e portanto a governa)?"""
    m = _enr.na_frase(padrao, frase)
    return bool(m) and m.start() <= pos


# -- a frase diz que a parte ideal (ou a posse) é o que se vende? ------------- #

_SER = r"\b(?:sera|serao|e|sao|foi|foram|esta\s+sendo|estao\s+sendo)\s+(?:\w+\s+){0,2}?"
_LEVADO = r"levad[oa]s?\s+(?:a|ao)\s+(?:\w+\s+)?(?:leilao|hasta|praca|pregao|venda)"
_VENDIDO = rf"(?:(?:leiload|alienad|vendid|ofertad|apregoad|pracead|arrematad|penhorad|constrit)[oa]s?|{_LEVADO})\b"
_VAI_A_LEILAO = r"\b(?:vai|vao|ira|irao|segue|seguem)\s+(?:a|ao|para)\s+(?:\w+\s+)?(?:leilao|hasta|praca|pregao|venda)\b"
_DA_VENDA = r"(?:(?:judicial|eletronic[oa]|publica|unico|em\s+(?:leilao|hasta\s+publica|praca))\s+)*"
# verbo que, antes da menção, faz dela o objeto da venda
_RE_VERBO_DA_VENDA = re.compile(
    rf"{_SER}{_VENDIDO}|{_VAI_A_LEILAO}|\b(?:leiloa|aliena|vende|penhora|oferta)m?-se\b|(?:\bse|(?<=\bque))\s+(?:leiloa|aliena|"
    rf"vende|oferta)m?\b|"
    r"\b(?:tem|tera|tendo|teve)\s+(?:por|como)\s+objeto\b|\b(?:recai|recaem|recaiu|recairam|recaira|recairao|recaindo|incidente|"
    r"incide|incidira|incidiu)\s+(?:\w+\s+)?sobre\b|"
    rf"\b(?:objeto\b[^,;]{{0,45}}?|(?:bem|bens|imovel|imoveis)\s+(?:(?:a\s+ser(?:em)?|ora|que\s+(?:sera|serao|foi|foram|e|sao))\s+)?{_VENDIDO}\s*)"
    rf"(?:\b(?:e|sera|compreende|corresponde\s+a)\b|\bconsist\w+\s+(?:em|n[oa])\b|\bconstitui-se\s+d[eoa]\b)|"
    rf"\b(?:leilao|hasta\s+publica|praca|venda|alienacao|penhora)\s+{_DA_VENDA}(?:compreende\w*|abrange\w*|alcanca\w*|"
    r"atinge\w*|consist\w+\s+(?:em|n[oa])|refere-se\s+a|versa\w*\s+sobre|limita-se\s+a|restringe-se\s+a|e|sera|foi)\b|"
    r"\b(?:arrematante|comprador|adquirente)\s+(?:adquire|adquirira|recebera|comprara)\b"
)
# o mesmo com substantivo ("leilão da parte ideal", "penhora de 50% do imóvel") ou infinitivo, que também servem à regra geral
_RE_NOME_DA_VENDA = re.compile(
    rf"\b(?:leilao|hasta\s+publica|praca|venda|alienacao|arrematacao|penhora|constricao|lances?)\s+{_DA_VENDA}"
    r"(?=(?:d[aeo]s?|sobre|pel[ao]s?)\b)|\b(?:arrematante|adquirente|comprador)\s+(?=d[ao]\b)|\barrematar(?:em)?(?:-se-[aá]o?)?\b|"
    r"\b(?:apenas|somente|tao[\s-]somente|exclusivamente|unicamente)\b"
)
_RE_ROTULO_DO_BEM = re.compile(
    r"^[^:;,]{0,40}\b(?:bem|bens|imove(?:l|is)|objeto|lote|item|descricao)\b[^:;,]{0,30}(?::|"
    r"\s-)\s*(?:\w+\s+){0,2}$|^\W*lote\s+\w+\W*$|"
    # "Percentual leiloado: 50% do imóvel", "PARTE PENHORADA: metade ideal do sítio"
    r"^\W*(?:(?:percentual|porcentagem|proporcao|parte|fracao|quota|cota|quinhao)\b(?:\s+(?:parte|ideal))?[^:;,]{0,15}?\s+"
    r"(?:(?:a\s+ser|em|objeto\s+d[aeo])\s+)?(?:leilao|hasta|venda|penhora|(?:leiload|vendid|alienad|ofertad|penhorad)[oa])|"
    r"leilao|penhora|venda)\s*(?::|\s-)\s*(?:\w+\s+){0,2}$"
)
_RE_VENDA_DEPOIS = re.compile(
    rf"{_SER}{_VENDIDO}|{_VAI_A_LEILAO}|\b(?:e|sera|constitui|como)\s+(?:o\s+)?objeto\b|"
    rf"^\s*(?:\w+\s+){{0,2}}?penhorad[oa]s?\b"
)
# a ligação é só com a constrição: penhorar a parte não impede que o bem indivisível vá inteiro a leilão
_RE_SO_CONSTRICAO = re.compile(r"\b(?:penhor|constri|arrest)\w*|\b(?:apenas|somente|tao[\s-]somente|exclusivamente|unicamente)\b")
_RE_TERMO_DE_VENDA = re.compile(r"\b(?:leil|alien|vend[ae]|vendid|arremat|hasta\b|praca\b|lances?\b)")
_INTEIRO = (
    r"(?:\bpor\s+inteiro\b|\binteir[oa]s?\b|\bintegralmente\b|\b(?:totalidade|integralidade)\b|\bem\s+sua\s+integra\b|"
    r"\b(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade|terreno)\s+(?:como\s+um\s+)?tod[oa]\b|"
    r"\btod[oa]\s+[oa]\s+(?:imovel|bem|sitio|fazenda|chacara|gleba|propriedade|terreno)\b|\bsobre\s+o\s+todo\b|(?<!\d)100\s*%)"
)
# entre a venda e o "inteiro" não cabe a própria parte ("leilão de 50% da totalidade") nem outra afirmação
_SEM_PARTE = (r"(?:(?!\b(?:parte|partes|fracao|quota|cota|quinhao|metade|meacao|nao|avaliad|avaliac|pag|preco|valor|e\s+a|e\s+o)\w*\b|"
              r"(?<!\d)\d{1,2}(?:,\d+)?\s*%|\d/\d)[^,;:]){0,70}?")
_RE_VENDA_POR_INTEIRO = re.compile(
    rf"(?:\b(?:leilao|hasta\s+publica|praca|venda|alienacao|expropriacao)\b|{_VENDIDO}|{_VAI_A_LEILAO}|\b(?:leiloa|aliena|vende)-se\b){_SEM_PARTE}{_INTEIRO}|"
    rf"{_INTEIRO}{_SEM_PARTE}(?:\b(?:e|sera|serao|ira|vai)\s+(?:\w+\s+)?{_VENDIDO}|{_VAI_A_LEILAO})|"
    r"\b(?:estendid|ampliad)[oa]\s+(?:a|ao|para)\s+(?:\w+\s+)?(?:totalidade|integralidade|todo)\b"
)
# entre o verbo e a menção, mostra que o que se vende é outra coisa, ou que a menção é só uma ressalva
_RE_OUTRO_OBJETO = re.compile(
    r"\b(?:imove(?:l|is)|bem|bens|sitio|fazenda|chacara|gleba|propriedade|terreno|integral\w*|inteir\w*|totalidade|"
    r"produto|"
    r"preferencia|valor|preco|quantia|montante|equivalente|nao)\b|\b(?:resguard|reserv|ressalv|respeit|assegur|"
    r"preserv)\w*|"
    r"\be\s+(?:a|o|as|os)\b"
)
_RE_SUJEITO_DO_PRODUTO = re.compile(
    r"\b(?:co-?proprietari|condomin|conjuge|meeir|alhei)\w*(?![^,;]{0,25}\bexecutad)|\b(?:produto|preferencia|"
    r"recaira|nao|tera|terao)\b|"
    r"\b(?:resguard|reserv|ressalv|respeit)\w*|(?:,|\b(?:e|mas|porem|contudo|todavia|entretanto|embora))\s+(?:o|a|os|as)\s+"
    r"(?:\w+\s+)?(?:bem|imovel|sitio|fazenda|chacara|gleba)\b"
)
# "penhorada a parte ideal, vai a leilão o bem inteiro", "50% do imóvel, que será leiloado por inteiro"
_RE_OUTRO_SUJEITO_DEPOIS = re.compile(
    rf"\s+(?:[oa]\s+(?:bem|imovel|sitio|fazenda|chacara|gleba|propriedade|terreno)\b|(?:\w+\s+){{0,2}}?{_INTEIRO})")
_RE_RESSALVA_ANTES = re.compile(
    r"(?:\b(?:resguard|reserv|ressalv|respeit|assegur|preserv)\w*|\b(?:equivalente|correspondente|referente|"
    r"relativ[oa]|preferencia|direito)\b)"
    r"[^,;:]{0,40}$"
)
_RE_SOB_CONDICAO = re.compile(
    r"(?<![-\w])(?:se(?!\s+(?:leiloa|aliena|vende|oferta))|caso|casos|quando|hipoteses?|sempre\s+que|sempre|"
    r"em\s+que|ainda\s+que|"
    r"mesmo\s+que|eventual\w*|eventuais|porventura)(?![-\w])"
)
_RE_DO_EXECUTADO = re.compile(
    r"^[^;]{0,120}?\b(?:d[oa]s?|ao?s?|pel[oa]s?)\s+(?:[\w-]+\s+)?(?:executad|devedor|requerid|reus?\b)"
)
_RE_DONO_ALHEIO = re.compile(r"^[^,;]{0,30}?\bd[oa]s?\s+(?:co-?proprietari|condomin|conjuge|meeir)\w*(?![^,;]{0,25}\bexecutad)")
_RE_TITULO_NOMINAL = re.compile(r"\b(?:matricula|denominad|situad|localizad)\w*|\bpertencente\s+a\w*\s+executad")


_COPROPRIETARIO = r"(?:co-?proprietari|condomin|conjuge|meeir)\w*"
# "o condômino poderá arrematar a parte ideal": o que se diz é o direito dele, e não o que vai a leilão
_RE_DIREITO_DO_COPROPRIETARIO = re.compile(
    rf"\b{_COPROPRIETARIO}(?![^,;]{{0,25}}\bexecutad)[^;]{{0,80}}?\b(?:pod(?:e|em|era|erao)|te[mr]|tera|terao|exerc\w+|facultad\w+|"
    r"preferencia|direito|adquirir|aquisicao|arrematar)\b[^;]{0,80}$|"
    rf"\bpreferencia\b[^;]{{0,40}}\b{_COPROPRIETARIO}[^;]{{0,80}}$"
)
# "recaindo a penhora sobre parte ideal, ..." abre a frase como condição
_RE_GERUNDIO_QUE_SUPOE = re.compile(r"(?:^|[;:,])\W*(?:em\s+)?(?:recaindo|incidindo|sendo|havendo|existindo|ocorrendo)\b")
_RE_ARTIGO_DE_LEI = re.compile(
    r"\b(?:art(?:igo)?s?\.?)\s*\d[\d.]*\s*[ºo°]?(?:\s*,?\s*(?:§+|paragrafo|inciso|inc\.?|caput|[ivxl]+\b)\s*(?:\d+|unico)?\s*[ºo°]?)*"
    r"(?:\s*,?\s*(?:tod[oa]s\s+)?d[oa]\s+(?:(?:novo\s+)?cpc|ccb?\b|codigo\s+(?:civil|de\s+processo\s+civil)))?"
)
_RE_APARTE = re.compile(
    r",\s*(?:nos?\s+termos?|na\s+forma|conforme|consoante|segundo|com\s+(?:base|fundamento|fulcro|amparo)|a\s+teor|por|em|"
    r"nest[ea]s?|observad[oa]s?|respeitad[oa]s?)\b[^,]{0,90},"
)
# "parte do executado, equivalente a 50% do imóvel": o aposto só dá a medida da parte
_RE_MEDIDA_DA_PARTE = re.compile(
    r"(\b(?:partes?|frac(?:ao|oes)|(?:quota|cota)s?|quinhao|metade|meacao)\b[^,;]{0,50}?),?\s*(?:ou\s+seja|isto\s+e|"
    r"(?:que\s+)?(?:equivalentes?|equivale|correspondentes?|corresponde)\s+a|no\s+percentual\s+de|na\s+proporcao\s+de)\s*,?"
)


def _sem_apartes(trecho: str) -> str:
    """Tira a citação de lei, o parêntese e o aposto que separam o verbo do objeto dele."""
    trecho = re.sub(r"\([^)]*\)", " ", _RE_ARTIGO_DE_LEI.sub(" ", trecho))
    return _RE_MEDIDA_DA_PARTE.sub(r"\1 ", _RE_APARTE.sub(" ", trecho))


_RE_FALA_DO_COPROPRIETARIO = re.compile(rf"\b(?:{_COPROPRIETARIO}|preferencia)\b")


@lru_cache(maxsize=64)
def _ultima_fala_do_coproprietario(frase: str) -> int:
    return max((m.start() for m in _RE_FALA_DO_COPROPRIETARIO.finditer(frase)), default=-1)


def _so_supoe(frase: str, pos: int) -> bool:
    """A menção está numa oração de condição ("tratando-se de", "recaindo a penhora sobre") sem dado do imóvel?"""
    hipotese = _oracao_do_tratando_se(frase, pos)
    fins, oracoes = _oracoes_abertas(_RE_GERUNDIO_QUE_SUPOE, frase)
    for ini, fim, fecha in oracoes[bisect_right(fins, pos):]:
        if fim > pos or hipotese:
            break
        # no meio da frase o gerúndio costuma afirmar ("foi deferida a penhora, recaindo sobre a parte ideal")
        if fecha >= 0 and (not frase[:ini].strip() or _ultima_fala_do_coproprietario(frase) > fecha):
            hipotese = frase[ini:fecha]
    return bool(hipotese) and not _enr.na_frase(_RE_DADO_CONCRETO, hipotese)


def _mencoes_do_objeto(sinal: str, frase: str) -> list[re.Match[str]]:
    padroes = _padroes_do_sinal(sinal) + ((_RE_PARTE_DO_BEM,) if sinal == "fracao_ideal" else ())
    return sorted((m for p in padroes for m in p.finditer(frase)), key=lambda m: m.start())


@lru_cache(maxsize=256)
def _ligacao_com_a_venda(sinal: str, frase: str) -> str:
    """Como a frase liga a parte ideal, a posse ou a nua-propriedade ao leilão: "venda", "penhora" ou vazio.

    Decide a ligação entre o verbo da venda e a menção: "será leiloada a parte ideal", "a parte ideal
    vai a leilão", "BEM: parte ideal...". A quota do coproprietário sobre o produto e a preferência
    dele não têm essa ligação e continuam a ser regra em tese, mesmo com percentual.
    """
    ligacao = ""
    for alvo in _mencoes_do_objeto(sinal, frase):
        if _so_supoe(frase, alvo.start()):
            continue
        antes, depois = frase[max(0, alvo.start() - 400):alvo.start()], frase[alvo.end():alvo.end() + 400]
        oracao = antes[max(antes.rfind(";"), 0):]
        alheio = bool(_RE_DONO_ALHEIO.match(depois))
        rotulo = _RE_ROTULO_DO_BEM.search(antes)
        if rotulo and not alheio:
            if not _RE_SO_CONSTRICAO.search(rotulo.group(0)):
                return "venda"
            ligacao = "penhora"
        if not antes.strip(" -.(\"'") and not alheio and _RE_TITULO_NOMINAL.search(depois[:160]):
            return "venda"  # "Parte ideal de 1/2 do Sítio X, matrícula nº ...": título do lote
        do_coproprietario = bool(_RE_DIREITO_DO_COPROPRIETARIO.search(oracao))
        verbos = [(m, True) for m in _RE_VERBO_DA_VENDA.finditer(oracao)]
        verbos += [(m, False) for m in _RE_NOME_DA_VENDA.finditer(oracao) if not do_coproprietario]
        for verbo, finito in verbos:
            entre = _sem_apartes(oracao[verbo.end():])
            if re.search(r"\bque\s*$", oracao[:verbo.start()]):
                entre = re.sub(r"^\s*(?:e|sera|sao)\s+", " ", entre)  # "o que se leiloa é a parte ideal"
            if len(entre) > 70 or re.search(r"[,:](?!\d)", entre) or _RE_OUTRO_OBJETO.search(entre):
                continue
            inicio = oracao[:verbo.start()]
            if _RE_SOB_CONDICAO.search(inicio[-120:]) or re.search(r"\b(?:nao|preferencia|usufruto|hipoteca|servidao|itbi|imposto|"
                                                                  r"comissao|produto)\b[^,;]{0,60}$", inicio):
                continue
            if not finito:
                # "na alienação de quota-parte, o coproprietário terá preferência" é regra, e não objeto
                regra = (alheio or re.search(r"\b(?:n[oa]s?|em)\s*$", inicio) or re.match(r"\s*de\s*$", entre)
                         or re.match(r"arrematar|arrematante|adquirente|comprador", verbo.group(0)) and not re.sub(r"^\s*d[ao]\b", "", entre).strip())
                if regra and (alheio or not _RE_DADO_CONCRETO.search(alvo.group(0) + depois[:60])):
                    continue
            # "a penhora recaiu sobre": quem rege o verbo é a penhora, e não o leilão
            sujeito = re.search(r"\b(penhora|constricao|leilao|venda|alienacao|praca|hasta)\b[^,;]{0,40}$", inicio)
            so_penhora = _RE_SO_CONSTRICAO.search(verbo.group(0)) or (
                sujeito and sujeito.group(1) in ("penhora", "constricao") and re.match(r"recai|incid", verbo.group(0)))
            if not so_penhora:
                return "venda"
            ligacao = "penhora"
        m = _RE_VENDA_DEPOIS.search(depois[:260])
        if (m and ";" not in depois[:m.start()] and not _RE_SUJEITO_DO_PRODUTO.search(depois[:m.start()])
                and not _RE_OUTRO_SUJEITO_DEPOIS.match(depois, m.end())
                and not _RE_RESSALVA_ANTES.search(antes) and not _RE_SOB_CONDICAO.search(oracao[-60:])):
            if not _RE_SO_CONSTRICAO.search(m.group(0)):
                return "venda"
            if not do_coproprietario:
                ligacao = "penhora"
    return ligacao


# "a integralidade da fração ideal", "a parte ideal será leiloada por inteiro": inteira é a parte, e não o imóvel
_UMA_PARTE = r"(?:partes?|frac(?:ao|oes)|quotas?|cotas?|quinhao|metade|meacao)"
_RE_INTEIRO_DA_PARTE = re.compile(rf"\s*d[aeo]s?\s+(?:\w+\s+){{0,2}}?(?:{_UMA_PARTE}\b|\d{{1,2}}(?:,\d+)?\s*%|\d/\d)")
_RE_PARTE_COMO_SUJEITO = re.compile(rf"\b{_UMA_PARTE}\b(?:(?!\b[oa]\s+{_NOME_DO_BEM}\b)[^,;]){{0,60}}$")


@lru_cache(maxsize=256)
def _vendido_por_inteiro(frase: str) -> bool:
    """A frase diz que o imóvel inteiro vai a leilão, ainda que a penhora seja só de uma parte?"""
    for m in _RE_VENDA_POR_INTEIRO.finditer(frase):
        antes = frase[:m.start()]
        # "não impede a alienação do bem na totalidade" ainda diz que se vende o todo
        if (re.search(r"\bnao\b(?!\s+(?:imped|obst|prejudic|afast|impossibilit|inviabiliz))[^,;]{0,30}$", antes)
                or _RE_SOB_CONDICAO.search(antes[-40:])):
            continue
        if _RE_INTEIRO_DA_PARTE.match(frase, m.end()):
            continue
        if re.search(r"(?:inteir[oa]s?|integralmente)$", m.group(0)) and not re.search(rf"\b{_NOME_DO_BEM}\b", m.group(0)) \
                and _RE_PARTE_COMO_SUJEITO.search(antes):
            continue
        return True
    return False


def _e_objeto_da_venda(sinal: str, frase: str) -> bool:
    """A frase diz que o que vai a leilão (ou foi penhorado) é a parte ideal, a posse ou a nua-propriedade?

    A penhora de uma parte não basta quando a própria frase diz que o bem será vendido por inteiro
    (art. 843 do CPC).
    """
    ligacao = _ligacao_com_a_venda(sinal, frase)
    return ligacao == "venda" or ligacao == "penhora" and not (sinal == "fracao_ideal" and _vendido_por_inteiro(frase))


# de quem é o percentual: "coproprietário de 50% do imóvel", "50% do imóvel pertencentes ao cônjuge"
_RE_DONO_ALHEIO_ANTES = re.compile(
    rf"\b{_COPROPRIETARIO}(?![^,;]{{0,25}}\bexecutad)(?:(?:(?!\bpreferenc)[^,;]){{0,60}}|\s*,\s*(?:titular|proprietari|detentor|don[oa]|que|com)\b[^,;]{{0,40}})$")
_RE_DONO_ALHEIO_DEPOIS = re.compile(
    r"^(?:(?!\b(?:preferenc|assegur|intim|cientific|notific|resguard|ressalv|observ|respeit)\w*)[^,;]){0,60}?\b(?:d[oa]s?|ao?s?)\s+"
    rf"(?:\w+\s+)?{_COPROPRIETARIO}(?![^,;]{{0,25}}\bexecutad)")


def _fracao_e_do_coproprietario(frase: str) -> bool:
    """Todo percentual do imóvel que a frase traz é o do coproprietário ou do cônjuge?"""
    posicoes = list(_percentuais_de_fracao(frase).values()) + [m.start() for m in _enr._RE_FRACAO_PERCENTUAL.finditer(frase)]
    return all(_RE_DONO_ALHEIO_ANTES.search(frase[:p]) or _RE_DONO_ALHEIO_DEPOIS.match(frase[p:])
               or re.search(r"\b(?:resguard|ressalv|respeit|reserv)\w*[^,;]{0,40}$", frase[:p]) for p in posicoes)


def _certeza_do_objeto(sinal: str, frase: str) -> str:
    """O objeto da venda é certo quando a frase traz a fração ou diz que a parte é do executado."""
    if sinal != "fracao_ideal" or _percentuais_de_fracao(frase):
        return "alta"
    return "alta" if any(_RE_DO_EXECUTADO.match(frase[m.end():]) for m in _mencoes_do_objeto(sinal, frase)) else "baixa"


_SINAIS_DO_OBJETO = ("fracao_ideal", "direitos_possessorios", "nua_propriedade")
# o que a cláusula manda fazer se a hipótese se confirmar
_RE_CONSEQUENCIA = re.compile(
    rf"{_RE_REGRA_EM_TESE.pattern}|\b(?:preferencia|cabera|cabe|cabem|caberao|sera|serao)\b|\bpor\s+conta\b|\bresponsab"
)


def _mais_forte(*certezas: Optional[str]) -> Optional[str]:
    return max(certezas, key=lambda c: _FORCA_DA_CERTEZA.get(c or "", 0))


def _julgar_depois_da_hipotese(sinal: str, frase: str, pos: int, tipo: str) -> Optional[str]:
    """"Tratando-se de parte ideal, o leilão recairá sobre a parte ideal de 50%": julga a menção seguinte.

    Ela só afirma se a oração principal a liga à venda, traz dado do imóvel ou a dá por existente; o que
    decorre da hipótese ("o arrendatário terá preferência") continua a ser cláusula geral.
    """
    adiante = [m for m in _mencoes_do_objeto(sinal, frase) if m.start() > pos and not _oracao_do_tratando_se(frase, m.start())]
    if not adiante:
        return None
    alvo = adiante[0]
    certeza = _julgar(sinal, frase, alvo.start(), tipo)
    if certeza in (None, "tese") or sinal in _SINAIS_DO_OBJETO and _e_objeto_da_venda(sinal, frase):
        return None if certeza == "tese" else certeza
    inicio = max((m.end() for m in _RE_FECHA_ORACAO.finditer(frase, 0, alvo.start())), default=0)
    fecha = _RE_FECHA_ORACAO.search(frase, alvo.end())
    oracao = frase[inicio:fecha.start() if fecha else len(frase)]
    if _RE_AFIRMA.search(oracao) or _RE_DADO_CONCRETO.search(oracao):
        return certeza
    return None if _RE_CONSEQUENCIA.search(oracao) else "baixa"


def _julgar(sinal: str, frase: str, pos: int, tipo: str) -> Optional[str]:
    """"alta", "baixa" ou "tese" (pode indicar) ou ``None`` (cláusula que não afirma nada sobre o imóvel)."""
    if sinal == "nua_propriedade" and _enr._RE_USUFRUTO_POR_CANCELAR.match(frase, pos):
        return "baixa"  # "não consta o cancelamento do usufruto": a negação é do cancelamento
    if sinal == "indisponibilidade":
        adjetivo = _enr._RE_INDISPONIVEL.match(frase, pos)
        if adjetivo and _enr.indisponivel_sem_dizer_por_que(frase, pos, adjetivo.end()):
            return "baixa"
    if _enr.negado_em_lista(frase, pos) or _tudo_negado(sinal, frase):
        return None
    objeto = sinal in _SINAIS_DO_OBJETO and _e_objeto_da_venda(sinal, frase)
    if sinal == "fracao_ideal" and not objeto:
        com_fracao = bool(_percentuais_de_fracao(frase) or _enr._RE_FRACAO_PERCENTUAL.search(frase))
        da_lei = _RE_QUOTA_SOBRE_O_PRODUTO.search(frase)
        if da_lei and not com_fracao and not re.search(r"\b(?:apenas|somente)\b", frase):
            return None
        supoe = bool(_RE_GENERICA.search(frase[max(0, pos - 120):pos])) or _so_supoe(frase, pos)
        if not supoe and _vendido_por_inteiro(frase):
            return "tese"  # a parte foi penhorada, mas a frase diz que o imóvel inteiro é que se vende
        alheia = _RE_QUOTA_ALHEIA.search(frase)
        if com_fracao and not supoe and (da_lei or alheia and _RE_CITA_LEI.search(frase)) and not _fracao_e_do_coproprietario(frase):
            if _RE_TERMO_DE_VENDA.search(frase) or not alheia and da_lei and _enr._RE_FRACAO_PERCENTUAL.search(frase):
                # a fração não é a do coproprietário e a frase fala da venda: é risco, ainda que a ligação não seja clara
                return "baixa" if alheia or _RE_REGRA_EM_TESE.search(frase) else "alta"
        if da_lei and (alheia or not _enr._RE_FRACAO_PERCENTUAL.search(frase)):
            return "tese"
        if not com_fracao and not supoe and _RE_DIREITO_DO_COPROPRIETARIO.search(frase[:pos]):
            return "tese"  # a preferência do coproprietário, mesmo sem a lei citada
    if sinal == "passivo_ambiental" and _so_custo_de_desmatar(frase):
        return None
    if sinal == "debitos_arrematante":
        # "regularização de CCIR, ITR... por conta do adquirente" não diz que há dívida
        so_regularizacao = "regulariza" in frase and not re.search(r"\b(?:debitos?|dividas?)\b", frase)
        hipotese = _RE_GENERICA.search(frase) or _RE_TRATANDO_SE.search(frase)
        return "baixa" if so_regularizacao or hipotese else "alta"
    if sinal == "sem_georreferenciamento" and not _geo_declarado_ausente(frase):
        return "baixa"  # cláusula que só passa a providência ao comprador
    # só o que vem depois de "cabe ao interessado verificar" é que fica em aberto
    if _depois_de(_RE_VERIFICAR, frase, pos) or _RE_GENERICA.search(frase[max(0, pos - 120):pos]):
        return None
    em_tese = bool(_RE_CITA_LEI.search(frase) and _RE_REGRA_EM_TESE.search(frase))
    hipotese = _oracao_do_tratando_se(frase, pos)
    if hipotese:
        da_hipotese: Optional[str] = "baixa"
        if not _RE_DADO_CONCRETO.search(hipotese):
            # "tratando-se de direitos sobre imóvel alienado" é cláusula geral; "... sobre o imóvel" fala deste
            da_hipotese = None if not _RE_BEM_DETERMINADO.search(hipotese) else "tese" if em_tese else "baixa"
        return _mais_forte(da_hipotese, _julgar_depois_da_hipotese(sinal, frase, pos, tipo))
    if sinal in ("arrendamento", "nua_propriedade", "direitos_possessorios", "recurso_pendente", "fracao_ideal"):
        if tipo != "matricula" and objeto and (em_tese or _RE_QUOTA_SOBRE_O_PRODUTO.search(frase)):
            return _certeza_do_objeto(sinal, frase)  # a lei citada na sequência não muda o que se vende
        if em_tese and not objeto:
            # "consta usufruto em favor de X, que deverá ser respeitado (art. ...)" afirma o usufruto
            afirmado = sinal == "nua_propriedade" and re.search(
                r"\b(?:consta\w*|ha|existe|pesa|"
                r"incide)\b[^.;,]{0,40}$", frase[:pos]) and not _RE_SOB_CONDICAO.search(frase[:pos])
            return "baixa" if afirmado else "tese"
        if "preferencia" in frase and sinal == "arrendamento":
            return "tese"
        if sinal == "nua_propriedade" and _enr._RE_USUFRUTO_RESSALVADO.search(frase) and not _enr._RE_USUFRUTO.search(frase):
            return "baixa"  # "o arrematante deverá respeitar o usufruto" não diz de quem é nem em que ato está
    if sinal == "passivo_ambiental":
        concreto = re.search(r"embarg|auto\s+de\s+infracao|\bmultas?\b|\btac\b|termo\s+de\s+ajustamento|degradad|desmatamento", frase)
        if not concreto and re.search(r"arrematante|adquirente|comprador", frase):
            return "baixa"
    if tipo == "matricula" and sinal in ("fracao_ideal", "direitos_possessorios"):
        # a transmissão pode ser antiga, e não o que se vende agora; a penhora é o que leva a parte a leilão
        return "baixa" if re.search(r"\bpenhor(?:as?|ad[oa]s?)\b", frase) and not _RE_CANCELA.search(frase) else "tese"
    if tipo == "matricula" and sinal == "maior_area":
        # "destacado de área maior" na matrícula conta a origem do imóvel, que já tem matrícula própria
        m = _enr._RE_MAIOR_AREA.search(frase)
        if m and _RE_ORIGEM_EM_AREA_MAIOR.match(m.group(0)):
            return None
        return "baixa"
    return "alta"


# a frase pode trazer centenas de menções (texto sem ponto final): bastam as primeiras para julgá-la
_MAX_MENCOES_JULGADAS = 12
_RE_VOLTA_A_AFIRMAR = re.compile(
    r"\b(?:mas|porem|contudo|entretanto|todavia|consta[m]?|ha|existem?|pesa[m]?|recai|recaem|possui|tem|esta|estao|encontra[m]?|permanece[m]?|continua[m]?)\b")


def _julgar_mencoes(sinal: str, frase: str, posicoes: list[int], tipo: str) -> tuple[int, Optional[str]]:
    """A menção que mais afirma e a certeza dela: a primeira pode estar negada, e a seguinte afirmar o risco.

    Se a primeira menção da frase é hipótese, a seguinte só conta quando algo no meio volta a afirmar: em "havendo
    contrato de arrendamento, ..., o arrendatário será intimado", a segunda fala da mesma hipótese.
    """
    escolhida, melhor = posicoes[0], None
    primeira = _ancora(sinal, frase)
    suposta = bool(_RE_GENERICA.search(frase[max(0, primeira - 120):primeira])) or _enr._hipotetico(frase, primeira)
    julgadas = 0
    for pos in posicoes:
        if _enr.negado_em_lista(frase, pos):
            continue
        # nos débitos a hipótese não apaga a cláusula ("eventuais débitos de IPTU, ..., bem como quaisquer tributos, correrão
        # por conta do arrematante"): `_julgar` a rebaixa para "A confirmar:", em qualquer ponto da enumeração
        if suposta and pos > primeira and sinal != "debitos_arrematante" and not _RE_VOLTA_A_AFIRMAR.search(frase, primeira, pos + 60):
            continue
        certeza = _julgar(sinal, frase, pos, tipo)
        if certeza == "alta" and _enr.a_confirmar(sinal, frase, pos):
            certeza = "baixa"
        if certeza and _FORCA_DA_CERTEZA[certeza] > _FORCA_DA_CERTEZA.get(melhor or "", 0):
            escolhida, melhor = pos, certeza
        julgadas += 1
        if melhor == "alta" or julgadas >= _MAX_MENCOES_JULGADAS:
            break
    return escolhida, melhor


_RE_ORIGEM_EM_AREA_MAIOR = re.compile(r"(?:destacad|desmembrad|extraid)[oa]s?\s+d[ea]\b")


# custo, licença ou autorização que rege o desmatamento ("custo de desmatamento", "licença para o desmatamento")
_RE_REGE_O_DESMATAMENTO = re.compile(
    r"\b(?:custos?|despesas?|depreciacao|fator(?:es)?|autorizac(?:ao|oes)|licenc(?:as?|iamento)|necessidade)\s+"
    # "custos e processos para desmatamento": o segundo nome da dupla segue regido pelo primeiro
    r"(?:e\s+(?:os\s+|as\s+)?(?:processos?|procedimentos?|tramites?|prazos?|taxas?|despesas?|custos?|licencas?|autorizacoes)\s+)?"
    r"(?:(?!(?:e|com|em|no|na|por|razao|causa|virtude)\b)\w+\s+){0,5}?(?:de|do|para|com|ao?)\s+(?:o\s+|a\s+)?(?:\w+\s+)?$"
)
# "o desmatamento dependerá de licença" também só fala do que será preciso
_RE_DEPENDE_DE_LICENCA = re.compile(
    r"\s+(?:\w+\s+){0,3}?(?:depende(?:m|ra|rao|ria)?|necessit(?:a|am|ara|arao|aria)|exig(?:e|em|ira|irao|iria)|"
    r"requer(?:em|era|erao|eria)?|sujeit[oa]s?)\s+(?:\w+\s+){0,3}?(?:autoriza|licen)\w+")
# o desmatamento que já aconteceu não é custo nem projeto
_RE_DESMATAMENTO_FEITO = re.compile(
    r"\bdesmatamento\s+(?:(?:ja|entao|anteriormente|recentemente)\s+)?(?:realizad|ocorrid|existente|praticad|efetuad|promovid|havid|"
    r"constatad|verificad|identificad|apurad)")
_RE_FALTA_ANTES = re.compile(r"\b(?:sem|falta|ausencia|inexist\w+|desprovid\w+|nao|nem)\b[^.;]{0,40}$")


def _so_custo_de_desmatar(frase: str) -> bool:
    """"Os custos para desmatamento deverão ser computados": fala do que custaria, não de infração."""
    mencoes = list(_enr._RE_AMBIENTAL.finditer(frase))
    if not mencoes or any(m.group(0) != "desmatamento" for m in mencoes) or _enr._RE_ORGAO_AMBIENTAL.search(frase):
        return False
    if re.search(r"\b(?:ilegal|irregular|clandestin|autua|embarg|multa|infrac|recupera|recompo|regulariza|repara|dano|sofreu)", frase):
        return False
    if re.search(rf"\b(?:{_LICENCA_SEM_VALOR})", frase) or _RE_DESMATAMENTO_FEITO.search(frase):
        return False
    for m in mencoes:
        regente = _RE_REGE_O_DESMATAMENTO.search(frase[:m.start()])
        if regente and not _RE_FALTA_ANTES.search(frase[:regente.start()]):
            continue
        if not _RE_DEPENDE_DE_LICENCA.match(frase, m.end()):
            return False
    return True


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


# "Há usufruto sobre o imóvel? Não.", "O imóvel está arrendado? Resposta: não."
_SINAIS_COM_RESPOSTA = ("nua_propriedade", "arrendamento", "recurso_pendente", "passivo_ambiental", "indisponibilidade")
_SINAIS_COM_FIM_PERGUNTADO = {"nua_propriedade": re.compile(r"\busufruto\b"), "indisponibilidade": re.compile(r"\bindisponibilidades?\b")}
_SINAIS_DA_PENHORA_DE_PARTE = ("fracao_ideal", "direitos_possessorios")


# a célula que só nega ou está em branco: "Não", "Não há", "Nada consta", "Inexistente", "N/A", "-"
_RE_CELULA_QUE_NEGA = re.compile(
    r"(?:nao(?:\s+(?:ha|consta|existe|possui|tem|se\s+aplica))?|nada(?:\s+consta)?|nenhum[a]?|inexistente|negativ[oa]|n\s*/\s*a|-{1,3})")
# o que faz do "não" outra resposta: a coluna que pergunta pela baixa ("Cancelado?"), o ato na mesma linha ("R.4 | Usufruto | Não")
_RE_COLUNA_DA_BAIXA = re.compile(r"\b(?:cancel|baix|extin|quit|levant|liber|revog|vigen|vigor|ativ[oa]s?\b)\w*")


def _celula_negada(t: _Texto, frase: _Frase) -> bool:
    """"Usufruto | Não": o rótulo sozinho na célula, e a célula ao lado, que fecha a linha ou antecede outro rótulo, só nega.

    Não vale quando a tabela tem coluna que pergunta pela baixa ou pela vigência, nem quando a linha traz o ato do gravame:
    em "R.4 | Usufruto | Não" o "não" pode responder a "Cancelado?".
    """
    if len(frase.n) > 40 or not re.match(r"\s*\|", t.n[frase.fim:frase.fim + 3]) or _RE_REF_ATO.search(frase.n):
        return False
    i = bisect_right(t._inicios_de_frase, frase.ini) - 1
    if i + 1 >= len(t.frases) or not _RE_CELULA_QUE_NEGA.fullmatch(t.frases[i + 1].n):
        return False
    antes = t.n[max(0, frase.ini - 300):frase.ini]
    if _RE_COLUNA_DA_BAIXA.search(antes) or (i > 0 and "|" in t.n[t.frases[i - 1].fim:frase.ini] and _RE_REF_ATO.search(t.frases[i - 1].n)):
        return False
    depois = t.frases[i + 2] if i + 2 < len(t.frases) else None
    # depois do "não" a linha acaba, ou vem outra dupla de rótulo e resposta; a célula de observação ("vitalício, em favor de ...") desfaz
    if depois is None or "|" not in t.n[t.frases[i + 1].fim:depois.ini]:
        return True
    return len(depois.n) <= 40 and not _RE_REF_ATO.search(depois.n) and bool(re.match(r"\s*\|", t.n[depois.fim:depois.fim + 3]))


def _sem_usufruto_cancelado(frases: list[_Frase]) -> list[_Frase]:
    """As frases sem o item de rol do usufruto que outro item dá por cancelado ("R.4 - usufruto; Av.5 - cancelamento do usufruto").

    Só sai o que o cancelamento alcança: o ato que ele cita ou, sem ato citado, o único usufruto do rol. O usufruto
    reservado ou em favor de alguém continua, com o aviso de que há cancelamento.
    """
    com_usufruto = [f for f in frases if "usufruto" in f.n]
    fins = [f for f in com_usufruto if _enr._usufruto_extinto([f.n])] if len(com_usufruto) > 1 else []
    if not fins:
        return frases
    secos = [f for f in com_usufruto if f not in fins and not (_enr._RE_USUFRUTO.search(f.n) or _enr._RE_NUA.search(f.n))]
    alcanca = {_ref(m) for f in fins for m in _RE_REF_ATO.finditer(f.n, f.n.index("usufruto"))}
    saem = [f for f in secos if alcanca & {_ref(m) for m in _RE_REF_ATO.finditer(f.n)}] if alcanca else secos if len(secos) == 1 else []
    return [f for f in frases if f not in saem]


def _sinais(t: _Texto, ex: Extracao, sinais: Iterable[str]) -> None:
    com_atos = ex.tipo == "matricula" and bool(_atos(t))
    for sinal in sinais:
        if sinal == "penhoras_multiplas":
            continue  # depende do conjunto dos ônus
        if sinal == "indisponibilidade" and ex.tipo == "matricula":
            continue  # na matrícula vale a lista de ônus em vigor, não a menção a ato já cancelado
        lidas = _sem_usufruto_cancelado(t.frases) if sinal == "nua_propriedade" and not com_atos else t.frases
        for frase in lidas:
            original = t.orig[frase.ini:frase.fim]
            posicoes = _onde_afirma(sinal, frase.n, original)
            if (sinal in _SINAIS_COM_FIM_PERGUNTADO and not posicoes and _resposta_da_pergunta(t, frase) in ("existe", "?")
                    and _enr.pergunta_pela_baixa(frase.n)):
                # "O usufruto foi extinto? Não.": quem pergunta pelo fim e ouve que não, ou que não se sabe, tem o direito por conferir
                m = _SINAIS_COM_FIM_PERGUNTADO[sinal].search(frase.n)
                if m:
                    _anotar_sinal(ex, sinal, "baixa", [t.evidencia_da_frase(frase, m.start())])
                continue
            resposta = _resposta_da_pergunta(t, frase) if posicoes and sinal in _SINAIS_COM_RESPOSTA else ""
            if not posicoes or resposta == "nao":
                continue
            if sinal in _SINAIS_COM_RESPOSTA and _celula_negada(t, frase):
                continue  # "Usufruto | Não": na tabela, a célula ao lado responde pelo rótulo
            pos, certeza = _julgar_mencoes(sinal, frase.n, posicoes, ex.tipo)
            if certeza == "alta" and resposta == "?":
                certeza = "baixa"  # "Há arrendamento? Não consultado."
            if sinal == "direitos_possessorios" and certeza == "alta" and _enr.posse_com_titulo_a_seguir(frase.n, pos, _frase_seguinte(t, frase.fim)):
                certeza = "baixa"  # "Imóvel de posse. Matrícula nº 12.345 ...": o título dito a seguir pede conferência
            if com_atos and certeza == "baixa" and sinal in _SINAIS_DA_PENHORA_DE_PARTE:
                certeza = "tese"  # a penhora pode estar cancelada: vale a lista dos atos em vigor
            if certeza:
                _anotar_sinal(ex, sinal, certeza, [t.evidencia_da_frase(frase, pos)])
    if "fracao_ideal" in sinais:
        for frase in t.frases:
            m = _RE_PARTE_DO_BEM.search(frase.n)
            if (not m or _enr.negado_em_lista(frase.n, m.start()) or _enr._negado(frase.n, m.start())
                    or _RE_GENERICA.search(frase.n[:m.start()])):
                continue
            objeto = ex.tipo != "matricula" and _e_objeto_da_venda("fracao_ideal", frase.n)
            if _RE_PARTE_RESGUARDADA.search(frase.n) and not objeto:
                continue
            certeza = "baixa"
            if m.group(0) == "meacao" and not objeto:
                if _oracao_do_tratando_se(frase.n, m.start()):
                    continue
                certeza = "tese"
            if not objeto and _vendido_por_inteiro(frase.n):
                certeza = "tese"
            _anotar_sinal(ex, "fracao_ideal", certeza, [t.evidencia_da_frase(frase, m.start())])
    # na matrícula com atos separados quem decide é a lista de atos em vigor
    if "nua_propriedade" in ex.sinais and not com_atos and any(
            _enr._usufruto_extinto([f.n]) and _resposta_da_pergunta(t, f) != "existe" for f in t.frases if "usufruto" in f.n):
        ex.certeza_sinais["nua_propriedade"] = "baixa"
        ex.avisar("O documento menciona usufruto extinto ou cancelado; confira na matrícula se ainda há usufruto.")


# --------------------------------------------------------------------------- #
# Ônus e gravames
# --------------------------------------------------------------------------- #

# a hipoteca dita pelo adjetivo: "cédula rural pignoratícia e hipotecária", "garantia hipotecária", "ônus
# hipotecário". A cédula só pignoratícia é penhor de safra ou de gado, e não gravame do imóvel
_HIPOTECA_ADJETIVA = (r"\b(?:(?:cedulas?|notas?)\s+(?:de\s+|d[oe]\s+)?(?:[a-z/]+\s+(?:e\s+|ou\s+|e/ou\s+|,\s*)?){0,8}?|"
                      r"(?:garantias?|onus|gravames?|direito\s+real|registro|vinculo)\s+(?:(?:real|cedular|de\s+natureza)\s+)?)"
                      r"hipotecari[oa]s?\b")
_TIPOS_DE_ONUS = (
    ("hipoteca", "Hipoteca", r"\bhipotec(?:as?|ad[oa]s?|ou)\b|" + _HIPOTECA_ADJETIVA),
    ("penhora", "Penhora", r"\bpenhoras?\b"),
    ("arresto", "Arresto", r"\barrestos?\b|\barrestad[oa]s?\b"),
    ("sequestro", "Sequestro", r"\bsequestros?\b(?!\s+de\s+(?:carbono|co2|gas))|\bsequestrad[oa]s?\b"),
    ("usufruto", "Usufruto", r"\busufruto\b"),
    ("indisponibilidade", "Indisponibilidade",
     # o adjetivo ("bens do executado declarados indisponíveis, Av.5") diz a mesma restrição
     r"\bindisponibilidades?\b(?!\s+d[eo]\s+(?:sistema|site|energia|internet|portal))|" + _enr.PADRAO_INDISPONIVEL),
    ("alienacao_fiduciaria", "Alienação fiduciária",
     r"\balienacao\s+fiduciaria\b|\bpropriedade\s+fiduciaria\b|\balienad[oa]\s+fiduciariamente\b|\balienou\s+fiduciariamente\b"),
    ("servidao", "Servidão", r"\bservidao\b|\bservidoes\b"),
    ("arrolamento", "Arrolamento", r"\barrolamento\b(?!\s+sumario)(?!\s+d[eo]\s+(?:inventario|espolio))"),
    ("protesto", "Protesto contra alienação de bens", r"\bprotestos?\s+contra\s+(?:a\s+)?alienac(?:ao|oes)\s+de\s+bens\b"),
    ("constricao", "Constrição judicial", r"\bconstric(?:ao|oes)\s+judicia(?:l|is)\b"),
    ("acao_averbada", "Averbação de ação",
     r"\bajuizamento\s+d[ae]\s+(?:acao|execucao)\b|\b(?:(?:averbacao|certidao|anotacao|nota)\s+)?premonitoria\b|\bexistencia\s+d[ae]\s+(?:acao|execucao)\b|"
     r"\b(?:distribuicao|admissao|averbacao)\s+d[ae]\s+(?:acao\s+de\s+)?execucao\b(?!\s+d[aeo]\s+(?:partilha|obra|servic|desmembr|plano|projeto))|\bdistribuicao\s+d[ae]\s+acao\b|"
     r"\b(?:admitid|distribuid|ajuizad|propost)[oa]\s+(?:a\s+)?(?:acao\s+de\s+)?execucao\b|"
     # a averbação da execução admitida (CPC, art. 828; no Código de 1973, art. 615-A)
     r"(?:\baverbac(?:ao|oes)\s+(?:(?:nos\s+termos|na\s+forma|prevista|de\s+que\s+trata)\s+)?(?:d?[oa]\s+|n[oa]\s+)?)?"
     r"\bart(?:igo)?\.?\s*(?:828|615\s*-?\s*a)\b"),
)
_CONSTRICOES = ("penhora", "arresto", "sequestro", "constricao")  # atos de credor no processo dele
_COM_MARCA = _CONSTRICOES + ("hipoteca", "acao_averbada")  # os que podem ser do próprio processo do leilão
_ORDEM_DE_ONUS = [chave for chave, _, _ in _TIPOS_DE_ONUS]
_ROTULO_DE_ONUS = {chave: rotulo for chave, rotulo, _ in _TIPOS_DE_ONUS}
# o número da matrícula pode vir colado no do ato ("AV-06/12.345", "Av.5/M-12.345")
_RE_REF_ATO = re.compile(r"(?<![a-z0-9])(?P<t>r|av)\s*[.\-]?\s*0*(?P<n>\d{1,3})(?:\s?/\s?(?:m[.\-]?\s?)?\d{1,3}\.\d{3}(?![\d/]))?(?![\d./]\d)(?![a-z])")
# só formas inequívocas: tirar da lista um ônus em vigor é o erro mais caro ("quitação" e "baixa"
# soltas aparecem em quem constitui a garantia e em nome de lugar)
_RE_CANCELA = _enr._RE_CANCELA
_RE_ONUS_DE_PRAXE = re.compile(
    r"\bintimad|\bcientificad|\bcredor(?:es)?\s+(?:hipotecari|fiduciari|pignoratici|com\s+penhora|concorrent)|"
    r"\btitular(?:es)?\s+d[eo]\s*:?\s*(?:usufruto|uso|servidao|enfiteuse|direito)|\busufruto,\s*(?:d[eo]\s+)?uso\b|"
    r"\bart(?:igo)?s?\.?\s*(?:889|804|799|1\.?499|895)\b|"
    r"garantid[oa]s?\b[^.;]{0,60}?\bpor\s+(?:hipoteca|garantia\s+hipotecaria)|"
    r"hipotec(?:a|aria)\s+(?:judicial\s+)?(?:sobre|d[oe])\s+(?:o\s+)?(?:proprio|imovel\s+arrematado)|"
    r"\bcaucao\b|\bparcelamento\b|\bprestac|\bextingu\w+-?se\b"
)
# título de cláusula que fala de ônus em geral: "BAIXA PENHORAS, DEMAIS ÔNUS E TRIBUTOS:"
_RE_TITULO_SOBRE_ONUS = re.compile(
    r"\b(?:baixa|cancelamento|levantamento|extincao|sub-?rogacao|responsabilidade|demais|eventuais|tributos)\b"
)
_RE_TITULO_DE_BAIXA = re.compile(r"\b(?:baixa|cancelamento|levantamento|extincao|sub-?rogacao|responsabilidade)\b")
# credor chamado pelo nome: a cláusula de praxe fala de "credores", "terceiros", "exequente"
_RE_CREDOR_NOMEADO = re.compile(
    r"\b(?:em|a)\s+favor\s+d[eoa]s?\s+(?!(?:terceir|credor|eventua|qualquer|quem|quaisquer|arrematant|adquirent|"
    r"outr[oa]s?\s+credor(?:es)?\b|"
    r"(?:ora\s+)?exequent|respectiv|juizo|banco\s+credor|instituic)\w*)[a-z]|"
    r"\bbanco\s+(?!credor)[a-z]|\bcooperativa\s+(?!credora)[a-z]|\bcaixa\s+economica\b|\bfazenda\s+(?:nacional|"
    r"publica|estadual|municipal|do\s+estado)\b|"
    r"\buniao\b(?!\s+(?:estavel|de\b))|\bmunicipio\s+d[eo]\b|\bprefeitura\b|\binss\b|\bs[./]\s?a\b|\bltda\b"
)
# "baixa das penhoras, arrestos e hipotecas": o cancelamento alcança a enumeração inteira
_RE_CANCELA_ENUMERACAO = re.compile(
    r"\b(?:cancelamento|baixa|levantamento|extincao|liberacao)\s+d[aeo]s?\s+(?:(?:outr[oa]s|demais|todos|todas|os|"
    r"as|d[aeo]s?|e|ou|onus|gravames?|"
    r"averbac(?:ao|oes)|registros?|hipotecas?|penhoras?|arrestos?|sequestros?|usufruto|indisponibilidades?|"
    r"alienac(?:ao|oes)|fiduciarias?|"
    r"eventuais)\b[\s,/]*)+$"
)
# "arresto convertido em penhora", "conversão em penhora do arresto", "penhora por conversão do arresto"
_RE_ARRESTO_CONVERTIDO = re.compile(
    r"\barrest(?:o|ad[oa])\b[^,;]{0,40}?\bem\s+penhora\b|"
    r"\bconver(?:sao|te|teu|tid[oa]|tendo)\b[^;]{0,40}?\bem\s+penhora\s+(?:d?[oe]\s+)?(?:\w+\s+)?arresto\b|"
    r"\bpenhora\b[^;]{0,60}?\b(?:conversao|convertid[oa]|convolacao)\s+(?:d?[oa]\s+)?(?:\w+\s+)?arresto\b"
)
# lista de gravames do imóvel ("ÔNUS: servidão de gasoduto", "Imóvel com servidão de passagem da CESP")
_RE_ROTULO_DE_ONUS = re.compile(r"\b(?:onus|gravames?|restric(?:ao|oes))\b[^:]{0,40}:(?![^:]*\b(?:nao|nada|nenhum\w*|inexist\w*)\b)")
_RE_IMOVEL_COM = re.compile(r"\b(?:com|possui|sob)\s+(?:uma?\s+|faixas?\s+de\s+)?$")
# a ação só é gravame quando está averbada; "desde o ajuizamento da ação" é termo de juros
_RE_ACAO_NA_MATRICULA = re.compile(r"\baverb\w+|\bpremonitoria\b|\b(?:consta\w*|registrad[oa]|anotad[oa])\s+(?:d[ao]s?|n[ao]s?|[aà])\s+(?:\w+\s+)?matricula\b")
_RE_ACAO_COMO_MARCO = re.compile(
    r"\b(?:desde|ate|apos|antes|contar|partir|data|dia|momento|epoca|cientes?|ciencia|cientificad\w+|"
    r"quando)\s+(?:(?:d?[oae]s?|ao)\s+)?(?:data\s+d[oe]\s+)?$")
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
    r"\b(?:dest[ae]|nest[ae])\s+(?:processo|feito|acao|execucao)\b|\bexequend[oa]\b|"
    r"\b(?:banco|instituicao(?:\s+financeira)?|cooperativa|condominio|empresa|parte|autarquia|fazenda|municipio)\s+exequente\b|"
    # "Distribuição de ação: estes autos", "penhora do processo em epígrafe"
    r"\b(?:estes|(?:os\s+)?presentes)\s+autos\b|\beste\s+(?:processo|feito)\b|\besta\s+(?:acao|execucao|demanda)\b|"
    r"\b(?:processo|autos|acao|execucao|feito|demanda)\s+(?:em\s+epigrafe|supra(?:mencionad[oa]s?|citad[oa]s?|referid[oa]s?)?|"
    r"acima\s+(?:mencionad|referid|indicad|citad)[oa]s?)(?![a-z])"
)
_DESTE_PROCESSO = ("a deste processo", "em favor do exequente", "movida pelo exequente")


# "penhora anterior à deste processo", "diversa da destes autos", "além da destes autos": a fórmula é o termo da
# comparação, e o gravame de que se fala é outro
_RE_COMPARA = re.compile(
    r"\b(?:anterior(?:es|mente)?|posterior(?:es|mente)?|alem|divers[oa]s?|distint[oa]s?|diferentes?|antes|depois|apos|preced\w+|prefer\w+|"
    r"prevalec\w+|estranh[oa]s?|alhei[oa]s?|mais\s+(?:antig[oa]s?|recentes?|nov[oa]s?)|nao\s+(?:e|sao|se\s+(?:trata|refere|confunde))|"
    r"concorr\w+|em\s+relacao|independente\w*)\b"
    r"(?:\s+(?:a|ao|as|aos|d[aeo]s?|que|sobre|com|em|relacao|esta|nao|aquela|propri[oa]s?|penhoras?|constric\w+|arrestos?|averbad\w+|realizad[oa]s?|efetivad[oa]s?|deferid[oa]s?|lavrad[oa]s?|"
    r"processos?|autos|feito|acao|execucao|n[º°o.]*)(?![a-z0-9]))*\s*$")


def _marca(chave: str) -> str:
    return _DESTE_PROCESSO[1] if chave == "hipoteca" else _DESTE_PROCESSO[0]


def _marca_do_exequente(chave: str) -> str:
    """O gravame é do exequente do leilão pelo nome, ainda que o número do processo não seja o mesmo."""
    return _DESTE_PROCESSO[2] if chave == "acao_averbada" else _DESTE_PROCESSO[1]


_RE_FORMULA_DO_EXEQUENTE = re.compile(r"\bexequentes?\b")
# a fórmula fala de outra relação com o processo: crédito que prefere, credor habilitado ou intimado, certidão juntada
_RE_NAO_QUALIFICA = re.compile(
    r"\b(?:nao\b|nem\b|prefer|cuj[oa]s?\b|habilit|cientific|concorr|preced|junt|certid|notici|inform|alhei|no\s+rosto\b|"
    r"(?:pedido|requerimento)\s+de\b|reservas?\s+d[eo]|"
    r"intimad[oa]s?\b(?!\s+[oa]s?\s+(?:executad|devedor)))"
)
_RE_LIGA_AO_PROCESSO = re.compile(r"\b(?:referente|relativ[oa]|expedid[oa]|oriund[oa]|extraid[oa]|decorrente|proveniente|determinad[oa]|deferid[oa])\b")
_RE_GARANTIA_EXECUTADA = re.compile(r"\b(?:objeto|executad[oa]|exequend[oa]|cobrad[oa])\b")
# "execução fiscal nº 789/2014", "processo 123/2018", "carta precatória nº ..."
_RE_NUMERO_DE_PROCESSO = re.compile(
    r"\b(?:processos?|proc\.?|autos|execuc(?:ao|oes)|ac(?:ao|oes)|feitos?|precatoria|reclamac(?:ao|oes)|"
    r"reclamatoria|cumprimento|sentenca|demanda)"
    r"(?:\s+(?:fisca(?:l|is)|trabalhista|hipotecaria|civil|civel|judicial|digital|principal|cautelar|monitoria|"
    r"eletronic[oa]|extrajudicial|sob|"
    r"de|d[oa]|titulo|sentenca|cobranca))*\s*(?:,?\s*(?:sob\s+)?(?:o\s+)?(?:n[º°.o]*s?|"
    r"numeros?)\s*)?:?\s*(?P<num>\d[\d.\-/]*\d)"
)
_RE_VARA_CITADA = re.compile(
    r"(?:(?<!\d)(?P<ord>\d{1,2})\s?\.?\s?[ºªoa°]?\.?\s*)?\bvaras?\b(?P<tipo>\s+(?:d[oae]\s+)?(?:civel|unica|"
    r"trabalho|federal|fazenda|judicial|"
    r"execuc\w+|familia|empresarial))?"
)
_RE_LUGAR_DO_JUIZO = re.compile(
    r"\b(?:comarca|foro)\s+(?:regional\s+)?d[eoa]\s+(?!presente)[a-z]|\bvaras?(?:\s+(?:civel|unica|federal|"
    r"judicial|criminal|do\s+trabalho))?\s+de\s+"
    r"(?!familia|execuc|falenc|regist|fazenda|titulo)[a-z]"
)


# o nome do credor acaba onde a frase passa a falar do ato, do processo ou do valor
_RE_FIM_DO_NOME = re.compile(
    r"[,;:()]|\s-\s|\b(?:conforme|n[ao]s?|em|para|por|pel[oa]s?|sobre|que|cuj[oa]|referente|relativ[oa]|averbad\w|registrad\w|av|"
    r"credor\w*|exequente|autos|processo|execucao|acao|com|sem|valor|inscrit\w|cnpj|cpf|sendo|ora|junto|perante|expedid\w|determinad\w|"
    r"oriund\w|extraid\w|destes?|destas?|dest[ea]|dos\s+presentes|da\s+presente|objeto|garant\w+|e\s+outr[oa]s?|sob|ate|"
    r"(?:r|av)\s*[.\-]?\s*\d)\b")
# no nome do credor, também fecham o ponto final, a barra da tabela e o "x" que separa as partes
_RE_CORTE_DO_NOME = re.compile(r"\||\s\u2013\s|(?<!\b[a-z])\.(?=\s|$)|\s(?:x|vs?\.?|versus)\s|" + _RE_FIM_DO_NOME.pattern)
# palavras que não distinguem um credor de outro: sobrando só elas, vale o nome todo
_PALAVRAS_DE_ESPECIE = frozenset(
    "banco cooperativa caixa economica credito investimento investimentos financiamento financiamentos financeira cia companhia "
    "associacao condominio instituto fundo fundacao empresa brasil brasileiro brasileira nacional federal estadual municipal "
    "estado municipio prefeitura fazenda uniao sao paulo rural agricola agropecuaria comercial industrial geral".split()
)
_ESPECIES_DE_CREDOR = ({"banco"}, {"cooperativa"}, {"caixa", "caixaeconomica"}, {"condominio"}, {"associacao"}, {"fundo", "fidc"},
                       {"fazenda", "municipio", "prefeitura", "estado", "uniao", "uniaofederal", "fazendaestadual", "inss"})
_SEM_PESO_NO_NOME = frozenset({"de", "do", "da", "dos", "das", "ltda", "me", "epp", "eireli", "publica"})
# o mesmo credor escrito de outro jeito: a sigla, o órgão que o representa, a abreviatura
_APELIDOS_DE_CREDOR = tuple((re.compile(padrao), troca) for padrao, troca in (
    (r"\b(?:uniao\s+federal|fazenda\s+(?:publica\s+)?nacional|procuradoria[\s-]+geral\s+da\s+fazenda\s+nacional|pgfn)\b", " uniaofederal "),
    (r"\b(?:caixa\s+economica(?:\s+federal)?|cef)\b", " caixaeconomica "),
    (r"\b(?:instituto\s+nacional\s+d[eo]\s+seguro\s+social|inss)\b", " inss "),
    (r"\b(?:fundos?\s+de\s+investimentos?\s+em\s+direitos\s+creditorios|fidc)\b", " fidc "),
    (r"\b(?:fazenda\s+(?:publica\s+)?(?:do\s+estado|estadual)(?:\s+de\s+sao\s+paulo)?|(?:governo\s+do\s+)?estado\s+de\s+sao\s+paulo|fesp)\b",
     " fazendaestadual "),
    (r"\b(?:prefeitura(?:\s+municipal)?|fazenda\s+(?:publica\s+)?(?:municipal|do\s+municipio)|municipalidade)\s+d[eoa]\s+", " municipio de "),
    (r"\bbco\b\.?", "banco"), (r"\bcond\b\.?", "condominio"), (r"\bres\b\.?", "residencial"), (r"\bcoop\b\.?", "cooperativa"),
    (r"\bassoc\b\.?", "associacao"), (r"\bcia\b\.?", "companhia"), (r"\bsta\b\.?", "santa"), (r"\bsto\b\.?", "santo"),
))
_RE_TRATAMENTO = re.compile(r"\b(?:srs?|sras?|dr|dra|exmo|exma)\b\.?\s*")
# "S.A.", "S/A", "S A", "Sociedade Anônima", "Ltda.", "Limitada"; "SA" sem pontuação só no fim do nome, e não no nome
# de gente ("Maria de Sá")
_RE_FORMA_SOCIETARIA = re.compile(
    r"\b(?:s[./]\s?a|sociedade\s+(?:anonima|limitada)|ltda|limitada|eireli)\b\.?|"
    r"(?<!\bd[aeo]\s)(?<!\be\s)\b(?:sa|s\sa)\b(?=\s*(?:$|[^\w\s]|(?:agencia|cnpj|cpf|valor|processo|autos|em|no|na|contra|e|x|conforme|"
    r"averbad|registrad|inscrit|devedor|executad|exequente|credor|sucessor|antig|ora)\w*\b))")
# o que separa um credor de outro de mesmo nome: "Bloco A" e "Bloco B", "Torre 1" e "Torre 2"
_PARTE_NUMERADA = (r"(?:blocos?|bl|torres?|quadras?|qd|lotes?|fases?|alas?|setor(?:es)?|etapas?|modulos?|unidades?|edificios?|predios?|"
                   r"conjuntos?|glebas?|secao|nucleos?|regiao|regional|filial|agencia|numero|n[º°o])")
_RE_PARTE_NUMERADA = re.compile(rf"{_PARTE_NUMERADA}\.?\s+(?:n[º°o.]*\s*)?(?:\d{{1,4}}|[a-z]|[ivx]{{1,4}})\b")
_RE_NAO_E_OUTRA_FORMA = re.compile(r"(?:agencia|filial|matriz|sucursal|unidade|posto|pa\b|em\s+(?:liquidacao|recuperacao))")


# o espólio e a massa falida ocupam o lugar da parte no mesmo crédito
_RE_QUEM_SUCEDE = re.compile(r"\b(?:espolio|massa\s+falida)\s+d[eoa]s?\s+")
# "Fulano de Tal e sua mulher Beltrana de Tal": dois exequentes
_RE_ENTRE_EXEQUENTES = re.compile(r"\s+e\s+(?:(?:su[ao]|seu)\s+(?:mulher|esposa|marido|conjuge|companheir[oa])\s*,?\s+|s/m\s+)?")
_ENTES_DE_UMA_PALAVRA = frozenset({"uniaofederal", "caixaeconomica", "inss", "fidc", "fazendaestadual"})


def _palavras_que_distinguem(parte: str) -> list[str]:
    """As palavras do nome, na ordem. A letra e o número soltos contam: "Bloco A" não é "Bloco B", "Fase 1" não é "Fase 2"."""
    palavras: list[str] = []
    anterior = ""
    for p in re.findall(r"[a-z0-9&]+", parte):
        # a letra depois de "bloco" ou de um prenome ("José A Fictício") é do nome; "e", "o" e o "d" de "d'Ávila", não
        solta = len(p) == 1 and not p.isdigit() and not (
            re.fullmatch(_PARTE_NUMERADA, anterior) or p not in "aeod&" or p == "a" and anterior in _PRENOMES)
        if not solta and p not in _SEM_PESO_NO_NOME:
            palavras.append(p.lstrip("0") or p if p.isdigit() else p)
        anterior = p
    return palavras


def _formas_do_nome(nome: str) -> list[list[str]]:
    """As palavras de cada forma do nome, na ordem ("Cooperativa X - SIGLA" tem duas), sem o que não distingue um credor."""
    n = re.sub(r"^\W*(?:(?:em|a)\s+favor\s+)?(?:d[eoa]s?\s+)?(?:ora\s+)?(?:exequentes?\s*:?\s+)?", "", _txt.sem_acento(nome))
    n = _RE_TRATAMENTO.sub("", n)
    n = _RE_QUEM_SUCEDE.sub("", n)
    for padrao, troca in _APELIDOS_DE_CREDOR:
        n = padrao.sub(troca, n)
    # a forma societária fecha o nome: "Banco X S.A., sucessor de Y" e "Banco X S.A. Valor: ..." são o Banco X
    forma = _RE_FORMA_SOCIETARIA.search(n)
    if forma and re.match(r"sa|s\s", forma.group(0)) and n.split(None, 1)[0] in _PRENOMES:
        forma = None  # "João Sá": o sobrenome, e não a forma societária
    if forma and re.search(r"[a-z0-9]", n[:forma.start()]):
        n = n[:forma.start()]
    n = _RE_FORMA_SOCIETARIA.sub(" ", n).strip()
    # "Condomínio Exemplar - Bloco B" e "Condomínio Exemplar, Bloco B": a parte numerada é do nome
    n = re.sub(rf"(?:\s[-\u2013]|,)\s+(?={_RE_PARTE_NUMERADA.pattern})", " ", n[:200])
    formas: list[list[str]] = []
    for i, parte in enumerate(re.split(r"\s[-\u2013]\s", n)[:2]):
        parte = parte.strip()
        if i and (_RE_CORTE_DO_NOME.match(parte) or _RE_NAO_E_OUTRA_FORMA.match(parte)):
            continue
        fecha = _RE_CORTE_DO_NOME.search(parte, 1)
        palavras = _palavras_que_distinguem(parte[:fecha.start()] if fecha else parte)
        if palavras == ["uniao"]:
            palavras = ["uniaofederal"]
        elif palavras == ["caixa"]:
            palavras = ["caixaeconomica"]
        if palavras:
            formas.append(palavras)
    return formas


def _palavras_do_nome(nome: str) -> set[str]:
    formas = _formas_do_nome(nome)
    return set(formas[0]) if formas else set()


def _compara_palavras(a: set[str], b: set[str]) -> str:
    especies = [{i for i, grupo in enumerate(_ESPECIES_DE_CREDOR) if grupo & x} for x in (a, b)]
    if not a or not b or all(especies) and not especies[0] & especies[1]:
        return "outro"
    proprias_a, proprias_b = a - _PALAVRAS_DE_ESPECIE, b - _PALAVRAS_DE_ESPECIE
    if not proprias_a and not proprias_b:
        return "mesmo" if a == b else "parecido" if a <= b or b <= a else "outro"
    if not (proprias_a and proprias_b):
        return "outro"
    if proprias_a == proprias_b:
        return "mesmo"
    return "parecido" if proprias_a <= proprias_b or proprias_b <= proprias_a else "outro"


def _membros_do_exequente(nome: str) -> list[str]:
    """Os exequentes de "Fulano de Tal e Beltrana de Tal", um a um; vazio quando o nome é de um só.

    Só divide quando cada lado tem cara de nome inteiro: duas palavras, uma delas própria, ou fechado pela forma
    societária, ou um ente conhecido. "Comércio e Indústria Exemplar Ltda." e "Silva e Souza Advogados" são um só.
    """
    partes = [p.strip() for p in _RE_ENTRE_EXEQUENTES.split(_txt.sem_acento(nome)) if p.strip()]
    if not 2 <= len(partes) <= 4:
        return []
    for parte in partes:
        formas = _formas_do_nome(parte)
        palavras = set(formas[0]) if formas else set()
        inteiro = bool(palavras & _ENTES_DE_UMA_PALAVRA) or len(palavras) >= 2 and bool(
            palavras - _PALAVRAS_DE_ESPECIE or _RE_FORMA_SOCIETARIA.search(parte))
        if not inteiro:
            return []
    return partes


_ORDEM_DE_CREDOR = ("mesmo", "parecido", "outro")


def _compara_credor(nome: str, outro: str) -> str:
    """Os dois textos nomeiam o mesmo credor? "mesmo", "parecido" ou "outro".

    Um nome pode vir abreviado ("Inventado", "Banco Inventado de Investimentos S.A."), mas a palavra em comum não
    basta: "Banco do Brasil" e "Banco Mercantil do Brasil" são dois, e duas pessoas de mesmo sobrenome, também.
    "Parecido" é o nome que contém o outro e mais alguma palavra própria ("Banco Exemplo Leasing" diante de "Banco
    Exemplo"): pode ser outra empresa do grupo. A forma societária e as palavras de espécie não contam, e o credor
    público vale pelo ente ("Fazenda Nacional" é a União).
    """
    melhor = "outro"
    # com mais de um exequente ("Fulano e Beltrana"), o credor que é um deles é o exequente
    alvos = [b for alvo in (outro, *_membros_do_exequente(outro)) for b in _formas_do_nome(alvo)]
    for a in _formas_do_nome(nome):
        for b in alvos:
            achado = _compara_palavras(set(a), set(b))
            if _ORDEM_DE_CREDOR.index(achado) < _ORDEM_DE_CREDOR.index(melhor):
                melhor = achado
    return melhor


def _nome_parecido(nome: str, outro: str) -> bool:
    """Os dois textos nomeiam o mesmo credor, ainda que um deles venha abreviado?"""
    return _compara_credor(nome, outro) != "outro"


def _mesmo_credor(nome: str, outro: str) -> bool:
    """Os dois textos dão o mesmo nome de credor? Mais estrito que :func:`_nome_parecido`: "Banco Exemplo Leasing" e
    "Banco Exemplo do Nordeste" não são o "Banco Exemplo"."""
    return _compara_credor(nome, outro) == "mesmo"


# "o exequente acima qualificado", "a parte credora", "seu advogado": a fórmula não dá nome a ninguém
_SEM_NOME_PROPRIO = frozenset(
    "exequente exequentes credor credora credores autor autora autores requerente requerentes parte partes proprio propria ja acima "
    "retro supra qualificado qualificada qualificados qualificadas referido referida mencionado mencionada citado citada dito dita "
    "aludido aludida nomeado nomeada indicado indicada mesmo mesma seu sua seus suas advogado advogada procurador procuradora ora neste "
    "nesta deste desta destes destas presente presentes acao execucao processo autos feito ato averbacao registro matricula av "
    "instituicao financeira cnpj cpf mf inscrito inscrita numero no na nos nas em por pelo pela ao aos os as que com sem para um uma "
    "conforme fiduciario fiduciaria hipotecario hipotecaria de do da dos das esposa marido conjuge mulher terceiro terceiros "
    "interessado interessada interessados".split())
_RE_ESPECIE_COM_PAPEL = re.compile(
    r"\s*(?:[oa]\s+)?(?:banco|cooperativa|instituicao(?:\s+financeira)?|condominio|empresa|sociedade|autarquia|fazenda|municipio|"
    r"companhia|associacao|entidade)\s+(?:exequente|credor[a]?|autor[a]?|requerente)s?\b")


def _nomeia_alguem(nome: str) -> bool:
    """O texto dá um nome de credor, e não só "o exequente", "a parte credora" ou "o banco exequente"?"""
    n = re.split(r"[,;:()|]", _txt.sem_acento(nome), maxsplit=1)[0]
    if _RE_ESPECIE_COM_PAPEL.match(n):
        return False
    palavras = re.findall(r"[a-z0-9&]+", _RE_FORMA_SOCIETARIA.sub(" ", n))
    return any(len(p) > 1 and not p.isdigit() and p not in _SEM_NOME_PROPRIO for p in palavras)


# credor nomeado sem que se saiba quem é o exequente: entre ele e "destes autos" só cabe o que liga o ato ao processo
_RE_SO_LIGA_O_ATO = re.compile(
    r"[\s,;(]*(?:(?:e|a|o|as|os|d[eoa]s?|n[oa]s?|pel[oa]s?|em|para|por|aos?|ja|conforme|referente|relativ[oa]|expedid[oa]|oriund[oa]|extraid[oa]|"
    r"decorrente|proveniente|determinad[oa]|deferid[oa]|realizad[oa]|efetivad[oa]|lavrad[oa]|averbad[oa]|registrad[oa]|formalizad[oa]|"
    r"garantia|garantir|satisfacao|pagamento|divida|credito|debito|execucao|autos|acao|processo|mandado|termo|auto|penhora|decisao|"
    r"objeto|executad[oa])\b[\s,;(]*)*"
)
_RE_BEM_OBJETO = re.compile(rf"\b{_NOME_DO_BEM}\s+(?:\w+\s+)?objeto\b")


def _do_leilao(ex: Extracao) -> dict:
    """Os fatos do documento mais o que se sabe do leilão por fora: a visão usada para dizer de quem é o gravame."""
    fatos = dict(ex.fatos)
    do_documento = None if ex.processo_de_gravame else ex.fatos.get("processo")
    fatos["processos"] = frozenset(filter(None, [do_documento, *ex.leilao.processos]))
    fatos["parentes"] = frozenset(ex.parentes | ex.leilao.parentes) - fatos["processos"]
    fatos["duvidosos"] = ex.leilao.duvidosos - fatos["processos"] - fatos["parentes"]
    for campo in ("exequente", "vara", "comarca", "natureza"):
        if not fatos.get(campo) and getattr(ex.leilao, campo):
            fatos[campo] = getattr(ex.leilao, campo)
    return fatos


def _processos_de(fatos: dict) -> frozenset:
    return fatos["processos"] if "processos" in fatos else frozenset(filter(None, [fatos.get("processo")]))


# o número da carta precatória, do recurso, dos embargos e do incidente é desdobramento de um processo
_RE_DESDOBRAMENTO = re.compile(
    r"\b(?:precatoria|agravo(?:\s+de\s+instrumento|\s+interno)?|apelacao(?:\s+civel)?|"
    r"recurso(?:\s+(?:especial|inominado|ordinario|de\s+revista))?|"
    r"embargos(?:\s+(?:a\s+execucao|de\s+terceiros?|do\s+devedor|a\s+arrematacao|de\s+declaracao))?|"
    r"incidente(?:\s+de\s+desconsideracao(?:\s+da\s+personalidade(?:\s+juridica)?)?|\s+de\s+impugnacao)?)"
    r"[\s,]*(?:autuad[oa]s?\s+)?(?:sob\s+)?(?:o\s+)?(?:n[º°o.]*s?|numeros?)?[\s:]*$")


# "autos nº ... (carta precatória)": o número é o da carta, e não o do processo
_RE_PRECATORIA_DEPOIS = re.compile(r"\s*\(\s*(?:carta\s+)?precatoria\b")
# o documento liga o número ao seu processo: "processo principal nº", "autos de origem nº", "apensos:", "numeração antiga"
_RE_PARENTE_ANTES = re.compile(
    r"\b(?:(?:processos?|autos|ac(?:ao|oes)|feitos?|execuc(?:ao|oes)|demandas?)\s+(?:principa(?:l|is)|originari[oa]s?|de\s+origem|"
    r"fisic[oa]s?|digita(?:l|is)|eletronic[oa]s?|apens(?:o|ad[oa])s?|primitiv[oa]s?)|"
    r"principal|originario|de\s+origem|apens(?:o|ad[oa])s?(?:\s+a[os]?)?|numerac(?:ao|oes)\s+antigas?|"
    r"(?:antig[oa]|anterior)\s+(?:n[º°o.]*|numero|numeracao)|"
    r"dependencia(?:\s+a[os]?)?(?:\s+(?:d[oa]s?\s+)?(?:autos|processo|acao|execucao))?|"
    r"precatoria\s+(?:extraid|expedid|oriund|tirad|deprecad)[ao]\s+d[oae]s?(?:\s+(?:autos|processo|acao|execucao|reclamac\w+|"
    r"reclamatoria|cumprimento)(?:\s+(?:trabalhista|fiscal|de\s+\w+(?:\s+de\s+\w+)?))?)?)"
    r"[\s,]*(?:(?:sob\s+)?(?:o\s+)?(?:n[º°o.]*s?|numeros?))?[\s:]*$")
_RE_PARENTE_DEPOIS = re.compile(
    r"\s*\(\s*(?:processo\s+principal|autos\s+principais|principal|(?:processo\s+)?de\s+origem|origem|originario|(?:em\s+)?apenso|"
    r"apensad[oa]|numeracao\s+antiga|antigo|(?:autos\s+)?fisicos?|digital|eletronico)\b")
_RE_NUMERO_COORDENADO = re.compile(
    r"\s*(?:,|;|/|\be\b|\bou\b|\bbem\s+como\b)\s*(?:(?:d?[oa]s?\s+)?(?:processos?|autos|feitos?)\s+)?(?:(?:sob\s+)?(?:o\s+)?(?:n[º°o.]*s?|numeros?)\s*)?")


def _parentes_do_documento(n: str, proprio: Optional[str]) -> frozenset:
    """Números que o edital, o laudo ou o anúncio ligam ao processo do leilão, sem serem o dele."""
    achados: set[str] = set()
    numeros = _numeros_cnj(n)
    fim_do_anterior, anterior_e_parente = -1, False
    for ini, fim, numero in numeros:
        parente = bool(_RE_PARENTE_ANTES.search(n[max(0, ini - 90):ini]) or _RE_PARENTE_DEPOIS.match(n, fim))
        # "Apensos: A e B": o segundo número da lista segue o primeiro
        if not parente and anterior_e_parente and _RE_NUMERO_COORDENADO.fullmatch(n[fim_do_anterior:ini]):
            parente = True
        if parente and numero != proprio:
            achados.add(numero)
        fim_do_anterior, anterior_e_parente = fim, parente
    return frozenset(achados)


def _numeros_do_gravame(texto: str, fatos: dict) -> list[tuple[int, int, str]]:
    """Números de processo de primeiro grau que o texto dá ao gravame.

    Ficam fora os que não dizem de quem ele é: o de segundo grau, o de desdobramento (carta precatória, recurso,
    embargos, incidente) e o que o edital liga ao processo do leilão.
    """
    parentes = fatos.get("parentes") or frozenset()
    return [(ini, fim, n) for ini, fim, n in _numeros_cnj(texto)
            if not (n.endswith(".0000") or n in parentes or _RE_DESDOBRAMENTO.search(texto[max(0, ini - 70):ini])
                    or _RE_PRECATORIA_DEPOIS.match(texto, fim))]


def _numero_que_decide(texto: str, fatos: dict) -> str:
    """O primeiro número de processo que o texto dá ao gravame: "proprio", "duvidoso", "outro", "parente" ou vazio.

    O número do leilão citado depois ("comunicada ao juízo do processo nº ...", "a penhora da Av.5, do processo nº
    ...") não faz do gravame o do leilão. "Duvidoso" é o número que só uma fonte de menor peso dá ao leilão;
    "parente", o texto que só traz número ligado ao do leilão (principal, origem, apenso): nem o número nem o
    juízo dizem de quem é o gravame.
    """
    proprios = _processos_de(fatos)
    for _, _, n in _numeros_do_gravame(texto, fatos):
        if n in proprios:
            return "proprio"
        return "duvidoso" if n in (fatos.get("duvidosos") or ()) else "outro"
    parentes = fatos.get("parentes") or frozenset()
    return "parente" if any(n in parentes for _, _, n in _numeros_cnj(texto)) else ""


def _numero_da_janela(janela: str, fatos: dict) -> str:
    """O que os números de processo da oração dizem do gravame: "outro", "misto", "duvidoso", "parente" ou vazio.

    Só afirma com o número do leilão conhecido. "Misto" é a lista que junta o número do leilão e o de outro processo
    ("penhoras nos processos nº A e nº B"). A oração que também traz o número ou a fórmula do próprio processo não
    dá o gravame a outro.
    """
    proprios = _processos_de(fatos)
    numeros = _numeros_do_gravame(janela, fatos)
    if not proprios or not numeros:
        parentes = fatos.get("parentes") or frozenset()
        return "parente" if any(n in parentes for _, _, n in _numeros_cnj(janela)) else ""
    for (_, fim, a), (ini, _, b) in zip(numeros, numeros[1:]):
        if (a in proprios) != (b in proprios) and _RE_NUMERO_COORDENADO.fullmatch(janela[fim:ini]):
            return "misto"
    if (any(n in proprios and not _formula_comparada(janela, ini) for ini, _, n in _numeros_cnj(janela))
            or any(not _formula_comparada(janela, m.start()) for m in _RE_DESTE_PROCESSO.finditer(janela))):
        return ""
    duvidosos = fatos.get("duvidosos") or frozenset()
    return "duvidoso" if all(n in duvidosos for _, _, n in numeros) else "outro"


def _formula_comparada(janela: str, pos: int) -> bool:
    return bool(_RE_COMPARA.search(janela[max(0, pos - 90):pos]))


def _comparado_ao_do_processo(janela: str, fatos: dict) -> bool:
    """A oração só cita o processo do leilão para dizer que o gravame é outro ("anterior à destes autos")?"""
    proprios = _processos_de(fatos)
    citacoes = [m.start() for m in _RE_DESTE_PROCESSO.finditer(janela)] + [ini for ini, _, n in _numeros_cnj(janela) if n in proprios]
    return bool(citacoes) and all(_formula_comparada(janela, pos) for pos in citacoes)


def _de_outro_processo(janela: str, fatos: dict) -> bool:
    """A janela dá ao gravame um número de processo que não é o do leilão?"""
    return _numero_da_janela(janela, fatos) in ("outro", "misto")


# "penhorado em outro processo", "penhora de outro juízo", "arresto em favor de outro credor"
_RE_EM_OUTRO_PROCESSO = re.compile(
    r"\b(?:em|n[oa]s?|por|pel[oa]s?|de|d[oa]s?)\s+outr[oa]s?\s+(?:processos?|acoes|acao|execuc(?:ao|oes)|juizos?|autos|feitos?|"
    r"credor(?:es|as?)?|varas?|demandas?)\b|"
    r"\b(?:referentes?|relativ[oa]s?|vinculad[oa]s?|pertencentes?)\s+ao?s?\s+outr[oa]s?\s+(?:processos?|acoes|acao|execuc(?:ao|oes)|autos|feitos?|credor(?:es|as?)?)\b|"
    # "em autos diversos destes", "não relacionada a este processo", "referente a outro processo que não este"
    r"\b(?:processos?|autos|acoes|acao|execuc(?:ao|oes)|feitos?)\s+(?:divers|distint|estranh)[oa]s?\b|"
    r"\bnao\s+(?:\w+\s+)?(?:relacionad|vinculad|referent|relativ|ligad|decorrent|oriund)\w*\s+(?:a|ao|com|d[eoa])?\s*(?:d?est[ea]s?|(?:o\s+)?presente)\b")
_RE_SO_CITA_OUTROS = re.compile(r"\b(?:prejuizo|prefer\w*|cienc\w*|cientific\w*|intim\w*|habilit\w*|concorr\w*|concurso)\b")


# entre o gravame e o que diz de onde ele vem: o endereço do imóvel, a ressalva de preferência e a narrativa do
# processo não ligam um ao outro
_RE_NAO_LIGA = re.compile(
    r"\b(?:prefer\w*|respeit\w*|situad\w*|localiz\w*|proxim\w*|frente|rua|estrada|avenida|rodovia|bairro|sede|divisa\w*|confront\w*|"
    r"prejuizo|cienc\w*|cientific\w*|intim\w*|habilit\w*|concorr\w*|concurso|vizinh\w*|distante|acesso|embargos|recursos?)\b")
_RE_ABRE_ORIGEM = re.compile(
    r"\s*(?:(?:e|a|o|as|os|que|foi|foram|esta|se|ja|tambem|ainda)\s+)*(?:oriund|extraid|expedid|determinad|deferid|decretad|ordenad|"
    r"efetivad|realizad|lavrad|averbad|registrad|requisitad|procedid|efetuad|provenient|decorrent|referent|relativ|conforme|movid|"
    r"promovid|requerid|ajuizad|por\s+(?:ordem|determinacao|oficio|mandado|decisao|forca)|"
    r"em\s+(?:cumprimento|virtude|razao|favor|tramite|curso)|a\s+(?:favor|requerimento|pedido)|"
    r"n[oa]s?\s+(?:autos|processos?|acao|execucao|reclamacao|reclamatoria|feito)|"
    r"d[oa]s?\s+(?:autos|processos?|acao|execucao|reclamacao|reclamatoria|juizo|justica)|"
    r"processos?|autos|acao|execucao|reclamacao|reclamatoria|exequente|credor|pel[oa]s?\s+(?:juizo|mm|vara|justica|\d))")
_RE_SO_LIGACAO = re.compile(
    r"(?:\s|\b(?:a|o|as|os|um|uma|d[eoa]s?|n[oa]s?|em|por|pel[oa]s?|aos?|e|mm|juizo|n[º°o.]*|\d{1,2}\s?[ºªoa°]?)(?![a-z0-9]))*")


def _ligado_ao_gravame(vao: str) -> bool:
    """O que separa a menção do gravame daquilo que diz de onde ele vem deixa os dois ligados?

    Vale a mesma oração ("penhora em execução fiscal", "penhorado e avaliado em outro processo") e a oração
    seguinte que só diz a origem ("PENHORA. Extraída dos autos da reclamação trabalhista ..."). O endereço do
    imóvel, a ressalva de preferência e a narrativa do processo não ligam.
    """
    if len(vao) > 240 or _RE_NAO_LIGA.search(vao):
        return False
    partes = re.split(r"[,;:()]+|\.(?=\s|$)", re.sub(r"\d[\d.\-/]*\d", "0", vao))
    if len(partes[0].split()) > 12:
        return False
    return all(not p.strip() or _RE_ABRE_ORIGEM.match(p) or _RE_SO_LIGACAO.fullmatch(p) for p in partes[1:])


def _em_outro_processo(perto: str) -> bool:
    """A oração diz que a constrição vem de outro processo, juízo ou credor?"""
    m = _RE_EM_OUTRO_PROCESSO.search(perto)
    return bool(m) and _ligado_ao_gravame(perto[:m.start()])


# o ramo do gravame, dito junto dele: "penhora trabalhista", "penhora em execução fiscal"
_RE_GRAVAME_TRABALHISTA = re.compile(r"\btrabalhistas?\b|\bjustica\s+do\s+trabalho\b|\bvaras?\s+do\s+trabalho\b|\breclamatoria\b")
_RE_GRAVAME_FISCAL = re.compile(r"\bexecuc(?:ao|oes)\s+fisca(?:l|is)\b|\bexecutivos?\s+fisca(?:l|is)\b|^\s*fisca(?:l|is)\b|\bdivida\s+ativa\b")
_RE_CREDOR_PUBLICO = re.compile(
    r"\b(?:fazenda|uniao|municipio|prefeitura|estado|inss|procuradoria|instituto\s+nacional|conselho\s+(?:regional|federal)|"
    r"autarquia|departamento|agencia\s+nacional|servico\s+autonomo|ibama|inmetro|dnit)\b")
_RAMOS_DE_GRAVAME = (("trabalhista", _RE_GRAVAME_TRABALHISTA), ("fiscal", _RE_GRAVAME_FISCAL))


def _ramo_e_outro(ramo: str, fatos: dict) -> bool:
    """O ramo dito do gravame não é o do processo do leilão? Só afirma com dado positivo do leilão."""
    proprios = _processos_de(fatos)
    vara, natureza, exequente = (_txt.sem_acento(fatos.get(campo) or "") for campo in ("vara", "natureza", "exequente"))
    if ramo == "trabalhista":
        if not (proprios or vara):
            return False
        numeros = proprios | (fatos.get("parentes") or frozenset())
        return not (any(n.split(".")[2:3] == ["5"] for n in numeros) or "trabalh" in vara or "trabalh" in natureza)
    if not (natureza or exequente):
        return False
    return not ("fisca" in natureza or "fisca" in vara or "fazenda" in vara or _RE_CREDOR_PUBLICO.search(exequente))


def _de_outro_ramo(perto: str, fatos: dict, solto: bool = False) -> bool:
    """O gravame é dito trabalhista ou fiscal, e o processo do leilão não é?

    ``solto``: o texto é o do próprio ato da matrícula, em que tudo fala do gravame; basta a oração do ramo não
    falar de outra coisa.
    """
    for ramo, padrao in _RAMOS_DE_GRAVAME:
        for m in islice(padrao.finditer(perto), 4):
            ligado = not _RE_NAO_LIGA.search(perto[max(0, m.start() - 80):m.start()]) if solto else _ligado_ao_gravame(perto[:m.start()])
            if ligado:
                return _ramo_e_outro(ramo, fatos)
    return False


# a frase abre dizendo de onde vem o gravame: "Por ordem da 2ª Vara do Trabalho de X, foi averbada penhora"
_RE_GUIA_DE_ORIGEM = re.compile(
    r"\b(?:por\s+(?:ordem|determinacao|oficio|mandado|decisao|forca)|conforme|em\s+cumprimento|em\s+virtude|em\s+razao|"
    r"(?:expedid|oriund|extraid|determinad|deferid|decretad|ordenad)[oa]s?|n[oa]s?\s+(?:autos|processos?|acao|execucao|reclamacao|"
    r"reclamatoria|feito|cumprimento)|pel[oa]\s+(?:juizo|mm|justica|vara|\d))\b[^.;]{0,90}$")
_RE_CIDADE_DO_JUIZO = re.compile(r"\s*,?\s*(?:d[aoe]\s+)?(?:(?:comarca|foro)\s+(?:regional\s+)?)?d[eoa]\s+[a-z'\s-]{2,40}?(?=,|$)")
_RE_CAUDA_DA_ORIGEM = re.compile(
    r"(?:[\s,:()/\-\u2013]|\b(?:a|o|as|os|d[eoa]s?|n[oa]s?|em|aos?|e|foi|foram|fica|ficou|ficam|esta|estao|se|ja|tambem|ainda|"
    r"(?:averbad|registrad|deferid|determinad|efetivad|realizad|lavrad|decretad|ordenad|procedid|efetuad)[oa]s?|procede-se|procedo|"
    r"averba-se|averbo|imovel|bem|matricula|dest[ae]|objeto|sobre|sob|tramite|curso|numero|n[º°o.]*|\d[\d.\-/]*[ºªoa°]?)(?![a-z]))*")


def _origem_antes(antes: str, m: re.Match[str]) -> bool:
    """O que foi achado antes da menção (juízo, ramo) é a origem que a frase dá ao gravame?"""
    cauda = antes[m.end():]
    cidade = _RE_CIDADE_DO_JUIZO.match(cauda)
    cauda = cauda[cidade.end():] if cidade else cauda
    return bool(_RE_GUIA_DE_ORIGEM.search(antes[:m.end()]) and _RE_CAUDA_DA_ORIGEM.fullmatch(cauda) and not _RE_NAO_LIGA.search(antes))


def _ramo_antes(antes: str, fatos: dict) -> bool:
    """A frase dá ao gravame, antes de nomeá-lo, a origem trabalhista ou fiscal, e o processo do leilão não é desse ramo?"""
    for ramo, padrao in _RAMOS_DE_GRAVAME:
        achados = list(islice(padrao.finditer(antes), 6))
        if achados and _origem_antes(antes, achados[-1]):
            return _ramo_e_outro(ramo, fatos)
    return False


_RE_JUIZO_CITADO = re.compile(
    r"(?:(?<![\d.])(?P<ord>\d{1,2})\s?\.?\s?[ºªoa°]?\.?\s*)?\bvaras?\b"
    r"(?P<tipo>(?:\s+(?:d[oae]s?\s+)?(?:civel|civeis|unica|trabalho|federal|fazenda(?:\s+publica)?|judicial|execuc\w+(?:\s+fisca\w+)?|"
    r"familia(?:\s+e\s+(?:das?\s+)?sucessoes)?|empresarial|criminal|falencias?|registros\s+publicos))?)"
    r"(?P<liga>\s*,?\s*(?:(?:d[aoe]|no|na)\s+)?(?:(?:comarca|foro)\s+(?:regional\s+)?(?:(?:d[aoe]|central)\s+)?|d[eo]\s+))?")
_CLASSES_DE_VARA = (("trabalho", "trabalho"), ("federal", "federal"), ("fazenda", "fazenda"), ("execuc", "fazenda"), ("familia", "familia"),
                    ("criminal", "criminal"), ("falencia", "falencia"), ("registros", "registros"))


def _classe_de_vara(tipo: Optional[str]) -> str:
    """A competência que o nome da vara mostra; a cível, a única e a judicial ficam sem classe (acumulam)."""
    return next((classe for marca, classe in _CLASSES_DE_VARA if marca in (tipo or "")), "")


def _cidade_em(n: str, pos: int) -> Optional[str]:
    """Município de SP escrito a partir de ``pos`` no texto sem acento (a comparação de juízos dispensa a maiúscula)."""
    if re.match(r"capital\b", n[pos:pos + 10]):
        return "São Paulo"
    palavras = list(re.finditer(r"[a-z']+(?:-[a-z]+)*", n[pos:pos + 60]))[:5]
    if not palavras or palavras[0].start() != 0:
        return None
    for qtd in range(len(palavras), 0, -1):
        trecho = n[pos:pos + palavras[qtd - 1].end()]
        achado = municipios.achar(trecho)
        if achado and len(achado["nome"].split()) == len(trecho.split()):
            return achado["nome"]
    return None


def _juizo_diferente(texto: str, fatos: dict, so_ligado: bool = False) -> bool:
    """O texto cita, com segurança, um juízo que não é o do leilão?

    Exige o juízo do leilão conhecido. Diferem a cidade, a competência que o nome da vara mostra (trabalho,
    federal, fazenda) ou, na mesma competência, o número da vara. Também o número de processo truncado que não é
    o começo do número do leilão. No leilão por carta precatória, ou com processo de origem declarado, o juízo
    de origem é outro por definição: o teste não se aplica. ``so_ligado``: só vale o juízo que o texto liga ao
    gravame (e não o do endereço do imóvel).
    """
    if fatos.get("parentes") or "precatoria" in _txt.sem_acento(fatos.get("natureza") or ""):
        return False
    vara = _txt.sem_acento(fatos.get("vara") or "")
    nosso = _RE_JUIZO_CITADO.search(vara)
    comarca = fatos.get("comarca") or (_cidade_em(vara, nosso.end()) if nosso and nosso.group("liga") else None) or ""
    comarca = "São Paulo" if comarca == "Capital" else comarca
    for m in islice(_RE_JUIZO_CITADO.finditer(texto), 6) if (nosso or comarca) else ():
        if so_ligado and not _ligado_ao_gravame(texto[:m.start()]):
            continue
        cidade = _cidade_em(texto, m.end()) if m.group("liga") else None
        if cidade and comarca and cidade != comarca:
            return True
        if not nosso:
            continue
        classe, nossa = _classe_de_vara(m.group("tipo")), _classe_de_vara(nosso.group("tipo"))
        if m.group("tipo") and nosso.group("tipo") and classe != nossa:
            return True
        if m.group("ord") and nosso.group("ord") and classe == nossa and int(m.group("ord")) != int(nosso.group("ord")):
            return True
    numeros = [re.sub(r"\D", "", n) for campo in ("processos", "parentes", "duvidosos") for n in fatos.get(campo) or ()]
    for m in islice(_RE_NUMERO_DE_PROCESSO.finditer(texto), 6) if _processos_de(fatos) else ():
        digitos = re.sub(r"\D", "", m.group("num"))
        if (9 <= len(digitos) < 20 and re.search(r"\d{4,}-\d", m.group("num")) and not any(p.startswith(digitos) for p in numeros)
                and not (so_ligado and not _ligado_ao_gravame(texto[:m.start()]))):
            return True
    return False


def _juizo_antes(antes: str, fatos: dict) -> bool:
    """A frase dá ao gravame, antes de nomeá-lo, a origem num juízo que não é o do leilão?"""
    achados = list(islice(_RE_JUIZO_CITADO.finditer(antes), 6))
    return bool(achados) and _origem_antes(antes, achados[-1]) and _juizo_diferente(antes[achados[-1].start():], fatos)


def _de_outro_juizo(janela: str, fatos: dict) -> bool:
    """A janela cita número de processo, vara ou comarca que não são os do leilão?"""
    proprios = [re.sub(r"\D", "", n) for n in _processos_de(fatos)]
    for m in _RE_NUMERO_DE_PROCESSO.finditer(janela):
        digitos = re.sub(r"\D", "", m.group("num"))
        if not any(len(digitos) >= 9 and p.startswith(digitos) for p in proprios):
            return True
    vara, comarca = (_txt._posicional(fatos.get(c) or "")[1] for c in ("vara", "comarca"))
    if _RE_LUGAR_DO_JUIZO.search(janela) and not (comarca and comarca in janela):
        return True
    for m in _RE_VARA_CITADA.finditer(janela):
        nossa = _RE_VARA_CITADA.search(vara)
        if not nossa or any(m.group(g) and nossa.group(g) and m.group(g).split()[-1] != nossa.group(g).split()[-1]
                            for g in ("ord", "tipo")):
            return True
    return False


def _e_deste_processo(janela: str, chave: str, fatos: dict) -> str:
    """O gravame descrito na janela é o do próprio processo do leilão? "numero", "texto" ou vazio (não).

    Havendo número de processo, ele decide. Sem número, a fórmula ("exequente da presente ação",
    "destes autos") tem de qualificar o credor ou a penhora: "crédito que prefere ao da presente
    execução" e "credor habilitado nestes autos" são de outro. A hipoteca só é do exequente quando o
    texto diz que o credor é ele ou que é ela que se executa.
    """
    proprios, exequente = _processos_de(fatos), fatos.get("exequente") or ""
    credor = re.search(r"\b(?:em|a)\s+favor\s+d[eoa]s?\s+([^,;()]{3,80})", janela)
    de_outro = bool(credor and exequente and "exequente" not in credor.group(1) and _nomeia_alguem(credor.group(1))
                    and not _nome_parecido(credor.group(1), exequente))
    numeros = _numeros_cnj(janela)
    if numeros:
        antes = janela[:numeros[0][0]]
        citados = {n for _, _, n in numeros}
        # o número aparentado ao lado do número do leilão ("processo nº A, principal nº B") não tira a marca
        proprio = (bool(citados & proprios) and citados <= proprios | (fatos.get("parentes") or frozenset())
                   and not _RE_NAO_QUALIFICA.search(antes) and not _formula_comparada(janela, numeros[0][0]))
        return "numero" if proprio and not (chave == "hipoteca" and de_outro) else ""
    if re.search(r"\boutr[oa]s?\b", janela) or _de_outro_juizo(janela, fatos):
        return ""
    for m in _RE_DESTE_PROCESSO.finditer(janela):
        # a oração da fórmula e a anterior: "habilitado, com preferência, nestes autos"
        separadores = [x.start() for x in re.finditer(r"[,;(](?!\d)", janela[:m.start() + 1])]
        inicio = separadores[-2] if len(separadores) > 1 else 0
        oracao = janela[inicio:m.end()] + re.match(r"[^,;).]{0,25}", janela[m.end():]).group(0)
        if _RE_NAO_QUALIFICA.search(oracao) or _formula_comparada(janela, m.start()):
            continue
        formula = m.group(0)
        if _RE_FORMULA_DO_EXEQUENTE.search(formula):
            if re.search(r"present|dest|nest", janela[m.start():m.end() + 25]):
                return "texto"
            # "em favor do Condomínio X, ora exequente": o texto diz que o credor nomeado é o exequente, ainda que
            # o nome não seja o que o edital dá a ele
            if credor and credor.end(1) <= m.start() and re.fullmatch(r"[\s,(]*(?:[oa]\s+)?", janela[credor.end(1):m.start()]):
                return "texto"
            nome = re.match(r"\s*,?\s*((?!(?:d[aoe]s?|n[ao]s?|em|que|e|conforme|referente|registrad|averbad|sobre|para|com|r|av)\b)[a-z][^,;()]{2,60})",
                            janela[m.end():])
            citado = nome.group(1) if nome else credor.group(1) if credor and "exequente" not in credor.group(1) else ""
            if not (citado and exequente) or _nome_parecido(citado, exequente):
                return "texto"
            continue
        # "sobre o imóvel objeto da presente execução" fala do imóvel, e não da garantia
        if chave == "hipoteca" and (_RE_BEM_OBJETO.search(oracao) or not _RE_GARANTIA_EXECUTADA.search(oracao)):
            continue
        if credor and not exequente:
            nomeado = credor.start(1) + len(re.split(_RE_FIM_DO_NOME, credor.group(1), maxsplit=1)[0])
            if nomeado < m.start() and not _RE_SO_LIGA_O_ATO.fullmatch(janela[nomeado:m.start()]):
                continue
        if de_outro and not _RE_LIGA_AO_PROCESSO.search(oracao):
            continue
        return "texto"
    # a hipoteca cujo credor tem o nome do exequente é a dele, ainda que o texto não use a palavra "exequente"
    if chave == "hipoteca" and credor and exequente and "exequente" not in credor.group(1) and _mesmo_credor(credor.group(1), exequente):
        return "texto"
    return ""


def _mencoes_de_onus(frase: str) -> list[tuple[int, int, str]]:
    return sorted((m.start(), m.end(), chave) for chave, _, padrao in _TIPOS_DE_ONUS for m in re.finditer(padrao, frase))


def _so_gravames_deste_processo(frase: str, fatos: dict) -> bool:
    """A frase só fala da constrição ou da hipoteca do próprio processo?"""
    mencoes = _mencoes_de_onus(frase)
    proprias = 0
    for i, (_, fim, chave) in enumerate(mencoes):
        if chave not in _CONSTRICOES + ("hipoteca",):
            continue
        proxima = mencoes[i + 1][0] if i + 1 < len(mencoes) else len(frase)
        if not _e_deste_processo(frase[fim:proxima], chave, fatos):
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
    pelo_numero: bool = False  # a marca do próprio processo veio do número, e não só do texto
    de_outro: bool = False  # o texto nomeia um credor que não é o exequente, ou diz que o gravame é mais um
    outro_processo: bool = False  # o texto dá ao gravame o número ou o ramo de outro processo
    duvidoso: bool = False  # o gravame existe, mas não se afirma que seja de outro credor: sai no máximo "A confirmar:"
    onde: tuple[int, int] = (-1, -1)  # a menção, no documento
    processo: str = ""  # o número que o ato dá ao gravame (só na matrícula)
    credor: str = ""  # quem o ato nomeia como credor: só serve para comparar
    desfeito_por: str = ""  # o ato que o cancelou (só na matrícula)

    def deste_processo(self) -> bool:
        return any(d in _DESTE_PROCESSO for d in self.detalhes)

    def frase(self) -> str:
        complemento = [", ".join(self.refs)] if self.refs else []
        complemento += self.detalhes
        return _ROTULO_DE_ONUS[self.chave] + (f" ({', '.join(complemento)})" if complemento else "")


# "penhora destes autos e, na Av.7, arresto": o ato é do ônus que vem depois
_RE_ATO_ADIANTE = re.compile(r"(?:\be|,|;)\s*,?\s*n[oa]\s+$")


_RE_TITULO_DE_OUTRO_ATO = re.compile(
    r"\s*[-\u2013:.]\s*(?:hipotec|penhor|arrest|sequestr|indisp|usufr|alienac|servid|arrolam|protest|cancel|baixa|levant|"
    r"ajuizament|(?:averbacao\s+|certidao\s+|anotacao\s+)?premonit|existencia\s+d|cedula|garantia\s+hipot|onus\s+hipot|credor[a]?\s+hipot|"
    r"aditiv|aditam|re-?ratific|retific|prorrog|cessao|desconst|revog|constru|edific|casament|divorc|venda|compra|doac|partilha)")
# "R.4 - Cédula de Crédito Bancário garantida por hipoteca": o ato abre o item, e o gravame vem adiante
_RE_ATO_QUE_ABRE = re.compile(r"(?:^|[;:,.(]\s*|\s)" + _RE_REF_ATO.pattern + r"\s*(?:[-\u2013:.]\s*)+(?P<vao>[^;:|]{0,90}?)$")


def _ref_junto(frase: str, ini: int, fim: int, limite: Optional[int] = None) -> Optional[str]:
    """Ato a que a menção se refere: "R.5 - hipoteca", "penhora (R.7)", "hipoteca registrada no R.3".

    ``limite``: onde acaba o que o texto diz desta menção, quando o ato seguinte é de outra.
    """
    for m in reversed(list(_RE_REF_ATO.finditer(frase, max(0, ini - 30), ini))):
        vao = frase[m.end():ini]
        if re.fullmatch(r"[\s.:/\-()\d]{0,14}(?:(?:de|da)\s+)?", vao) or (
                re.fullmatch(r",\s*(?:[ao]\s+)?", vao) and _RE_ATO_ADIANTE.search(frase[:m.start()])):
            return _ref(m)
    m = _RE_REF_ATO.search(frase, fim, min(fim + 70, len(frase) if limite is None else limite))
    if (m and _RE_ATO_ADIANTE.search(frase[:m.start()])
            and re.match(r",\s*(?:[ao]\s+)?(?:hipotec|penhor|arrest|sequestr|indisp|usufr)", frase[m.end():])):
        return None
    if m and _RE_TITULO_DE_OUTRO_ATO.match(frase, m.end()):
        return None  # "penhora em favor de X, Av.7 - penhora destes autos": a Av.7 abre o ato seguinte
    if m and not re.search(r"\b(?:hipotec|penhor|usufruto|indisponib|alienac|servidao|arrolamento|ajuizamento|arrest|sequestr)",
                           frase[fim:m.start()]):
        return _ref(m)
    return None


def _titulo_sem_onus(titulo: str, resto: str) -> bool:
    """Título de cláusula que fala do ônus em geral ("HIPOTECA: eventual gravame extingue-se...")?

    O ato (R.3) ou o credor nomeado no resto mostra que o título afirma o ônus; a praxe só vale quando
    vem antes deles ("HIPOTECA: em favor do Banco X, R.3, credor hipotecário já intimado" afirma).
    """
    if _RE_REF_ATO.search(resto):
        return False
    if re.fullmatch(r"\W*(?:nao\s+(?:ha|consta\w*|existe\w*)|nada\s+consta|inexistentes?|nenhum[a]?)\W*", resto):
        return True
    praxe = _RE_ONUS_DE_PRAXE.search(resto)
    generica = _RE_GENERICA.search(resto[:120])
    credor = None if _RE_TITULO_DE_BAIXA.search(titulo) else _RE_CREDOR_NOMEADO.search(resto)
    if credor:
        # "credor hipotecário Banco X" qualifica o credor, e não é a praxe da intimação
        return any(m and m.end() + 3 < credor.start() for m in (praxe, generica))
    return bool(_RE_TITULO_SOBRE_ONUS.search(titulo) or praxe or generica)


def _so_em_hipotese(frase: str, ini: int, fim: int) -> bool:
    """O ônus só é citado dentro de "tratando-se de ..." ou no que decorre dessa hipótese?

    Depois da vírgula ele vale quando a oração o afirma ("tratando-se de imóvel rural, consta usufruto").
    """
    tratando = list(_RE_TRATANDO_SE.finditer(frase, 0, ini))
    if not tratando or _RE_CREDOR_NOMEADO.search(frase[fim:fim + 60]):
        return False
    fecha = _RE_FECHA_ORACAO.search(frase, tratando[-1].end(), ini)
    return not fecha or not _RE_AFIRMA.search(frase[fecha.end():ini])


def _arrestado_em_outro(frase: str, ini: int, fim: int) -> bool:
    """"O imóvel foi arrestado nos autos nº ...": o verbo afirma, quando a oração diz de que processo ou credor."""
    if not (frase[ini:fim].startswith(("arrestad", "sequestrad"))
            and re.search(r"\b(?:foi|foram|ficou|fica|sido)\s+(?:\w+\s+){0,2}$", frase[max(0, ini - 40):ini])
            and _RE_PODE_SER_DE_OUTRO.search(frase, fim, fim + 200)):
        return False
    antes = frase[max(0, ini - 120):ini]
    return bool(_RE_BEM_IMOVEL.search(antes)) or not _RE_OUTROS_BENS.search(antes + frase[ini:fim + 160])


_RE_GARANTIA_FUTURA = re.compile(r"\b(?:aceita\w*|admite\w*|permit\w+|podera[o]?|devera[o]?|sera|serao|mediante|parcelad\w+|parcelamento|extingue\w*)\b")


def _falta_afirmar(chave: str, frase: str, ini: int, fim: int) -> bool:
    """Tipos que também aparecem em texto comum só contam quando a frase diz que o imóvel os tem."""
    antes = frase[:ini]
    if chave == "servidao":
        return not (_RE_SERVIDAO_AFIRMADA.search(frase) or _RE_ROTULO_DE_ONUS.search(antes) or _RE_IMOVEL_COM.search(antes))
    if chave in ("arresto", "sequestro", "constricao"):
        return not (_RE_AFIRMA.search(frase) or _RE_ROTULO_DE_ONUS.search(antes) or _RE_CREDOR_NOMEADO.search(frase[fim:])
                    or _RE_DESTE_PROCESSO.search(frase[fim:]) or _arrestado_em_outro(frase, ini, fim))
    if chave == "hipoteca" and "hipotecari" in frase[ini:fim]:
        # "aceita financiamento com garantia hipotecária": a forma do pagamento, e não gravame do imóvel
        perto = frase[max(0, ini - 90):ini]
        return (bool(_RE_GARANTIA_FUTURA.search(perto)) or not (
            _RE_AFIRMA.search(perto) or re.search(r"\bdad[oa]s?\s+em\s+$", perto) or _RE_ROTULO_DE_ONUS.search(antes)
            or _RE_CREDOR_NOMEADO.search(frase[fim:fim + 160])))
    if chave == "hipoteca" and _enr.hipoteca_do_parcelamento(frase, ini):
        return True
    if chave == "acao_averbada":
        inicio = max((m.end() for m in _RE_FECHA_ORACAO.finditer(antes)), default=0)
        fecha = _RE_FECHA_ORACAO.search(frase, fim)
        oracao = frase[inicio:fecha.start() if fecha else len(frase)]
        # "o exequente poderá averbar a execução (art. 828)" fala da faculdade, e não de averbação feita
        faculdade = re.search(r"\b(?:podera[o]?|pode[m]?|devera[o]?|faculta\w*|cabera|cabe|direito\s+de)\b", frase)
        return bool(_RE_ACAO_COMO_MARCO.search(antes) or faculdade) or not _RE_ACAO_NA_MATRICULA.search(oracao)
    return False


# "há ainda penhora", "consta também o arresto", "outra penhora": o gravame é mais um, além do já dito. "Ainda",
# "também" e "nova" só contam com o verbo que afirma a existência: "determinou-se, ainda, a penhora" e "deferida
# nova penhora" narram a penhora do próprio processo
_EXISTE = r"(?:ha|consta[m]?|existe[m]?|pesa[m]?|recai|recaem|incide[m]?|possui|tem|averbad[oa]s?|registrad[oa]s?)"
_ATE_O_GRAVAME = r"[\s,]*(?:(?:a|o|uma?|de|sobre\s+o\s+imovel|na\s+matricula|averbad[oa]|registrad[oa])\s+)*$"
_RE_MAIS_UM_GRAVAME = re.compile(
    rf"\b(?:outr[oa]|mais\s+uma?)\b{_ATE_O_GRAVAME}|"
    rf"\b{_EXISTE}\s*,?\s*(?:ainda|tambem|igualmente)\b{_ATE_O_GRAVAME}|"
    rf"\b(?:ainda|tambem|igualmente)\s*,?\s*{_EXISTE}\b{_ATE_O_GRAVAME}|"
    rf"\b{_EXISTE}\s+(?:(?:ainda|tambem)\s+)?(?:uma?\s+)?(?:nov[oa]|segund[oa]|terceir[oa])\s+$")


# quem pede ou aproveita a constrição, como o ato da matrícula o nomeia
_RE_CREDOR_DO_ATO = re.compile(
    r"\b(?P<rot>(?:em|a)\s+favor\s+d[eoa]s?|(?:movid|promovid|requerid|ajuizad|propost|intentad)[oa]s?\s+p(?:or|el[oa]s?)|"
    r"a\s+requerimento\s+d[eoa]s?|penhorad[oa]s?\s+p(?:or|el[oa]s?)|"
    r"(?:como\s+)?(?:exequentes?|credor(?:a|es)?|requerentes?|autor(?:a|es)?)(?:\s*:|\s+(?:o|a)\b)?)\s+"
    r"(?:(?:cnpj|cpf)(?:/mf)?\s*(?:n[º°.o]*\s*)?[\d*./\-]+\s*,?\s*)?"
    r"(?!(?:d[eoa]s?|e|o|a|como|que|executad\w*|devedor\w*|requerid\w*|reu|interessad\w*|mesm[oa]|referid[oa]|"
    r"juizo|mm|dr[a]?|meritissim\w*)\b)(?P<nome>[^,;()|]{3,80}(?:,\s+" + _RE_PARTE_NUMERADA.pattern + r")?)")
_RE_FIM_DE_CREDOR = re.compile(
    r"\b(?:contra|em\s+face|em\s+desfavor|e\s+como|tendo|figurando|executad\w*|devedor\w*|requerid\w*|reu|agencia|"
    r"representad\w*|sociedade|instituicao|pessoa|move[mu]?)\b")
# "emolumentos recolhidos em favor do Estado", "hipotecado em favor de X": não é o credor da constrição
_RE_CUSTAS_ANTES = re.compile(r"\b(?:emolumentos?|custas|taxas?|recolhid[oa]s?|recolhimento|selos?|iss|tribut\w+)\b")
_RE_GARANTIA_ANTES = re.compile(r"\b(?:hipotec\w+|alienad[oa]s?|fiduci\w+|garanti\w+|gravad[oa]s?|onerad[oa]s?)\s+$")
# "em favor do exequente Banco X": o nome vem depois do papel, que o rótulo seguinte apresenta
_RE_PAPEL_ANTES_DO_NOME = re.compile(r"(?:ora\s+)?(?:exequentes?|credor(?:a|es)?|autor(?:a|es)?|requerentes?)\b")
# quem aparece no ato sem ser o credor: o juízo, o oficial, o depositário, o mandado
_RE_NAO_E_CREDOR = re.compile(
    r"(?:[oa]s?\s+)?(?:\d|oficia(?:l|is)|juiz[oa]?|juizo|mm|meritissim\w*|escriva[o]?|escrevente|depositari[oa]|leiloeir[oa]|"
    r"perit[oa]|tabelia[o]?|cartorio|registrador[a]?|serventia|ordem|determinacao|forca|decisao|mandado|oficio|conta|meio|via|"
    r"carta|hipotecari[oa]|fiduciari[oa]|pignoratici[oa]|executad[oa]s?|devedor(?:a|es)?|requerid[oa]s?|reu|re|terceiros?|"
    r"arrematante|adquirente|qualquer|eventua(?:l|is)|quem|advogad[oa]|varas?|justica|tribunal|forum|foro|comarca|secretaria|"
    r"central|poder|despacho|sentenca|acordo|certidao|termo|autos?|requerimento|peticao|pedido|lei|art(?:igo)?|foi|foram|se|"
    r"ele|ela|este|esta|lhe|ora\s+executad\w*)\b")
# "em favor do Banco X e de Cooperativa Y": dois credores
_RE_CREDORES_COORDENADOS = re.compile(
    r"\s+e\s+(?:(?:em\s+favor\s+)?d[eoa]s?\s+)?(?=(?:banco|bco|cooperativa|caixa\s+economica|cef|fazenda|uniao|municipio|"
    r"prefeitura|condominio|inss)\b)|(?<=s\.a\.)\s+e\s+d[eoa]s?\s+|(?<=ltda\.)\s+e\s+d[eoa]s?\s+|(?<=ltda)\s+e\s+d[eoa]s?\s+")
_RE_QUE_MOVE = re.compile(r"\bque\s+(?P<nome>[^,;()|.]{3,70}?(?:s\.\s?a\.?)?)\s+move[mu]?\b")


def _credores_do_ato(texto: str, so_papel: bool = False) -> list[str]:
    """Os credores que o texto nomeia para o gravame, na ordem em que aparecem.

    Ficam fora quem recebe as custas, o credor da garantia ("hipotecado em favor de X"), o juízo, o oficial, o
    depositário e a fórmula que não dá nome a ninguém ("o exequente acima qualificado"). ``so_papel``: só o nome
    que vem com o papel ("Exequente: X", "credor X", "movida por X"), e não o de "em favor de" ou "requerida por",
    que nas custas e no fecho da certidão falam de quem recebe ou de quem pediu a certidão.
    """
    achados: list[tuple[int, str]] = []
    pos = 0
    for _ in range(8):
        m = _RE_CREDOR_DO_ATO.search(texto, pos)
        if not m:
            break
        pos = m.end("rot")  # o rótulo seguinte pode estar dentro deste nome ("em favor do exequente Banco X")
        if so_papel and not re.match(r"(?:como\s+)?(?:exequente|credor|requerente|autor|movid|promovid|ajuizad)", m.group("rot")):
            continue
        nome, antes = m.group("nome"), texto[max(0, m.start() - 60):m.start()]
        if "favor" in m.group("rot") and (_RE_CUSTAS_ANTES.search(antes) or _RE_GARANTIA_ANTES.search(antes)):
            continue
        if _RE_PAPEL_ANTES_DO_NOME.match(nome) or _RE_NAO_E_CREDOR.match(nome):
            continue
        if re.match(r"\s*,?\s*(?:como|na\s+qualidade\s+de)\s+(?:fiel\s+)?depositari", texto[m.end("nome"):m.end("nome") + 40]):
            continue
        nome = _RE_FIM_DE_CREDOR.split(nome, maxsplit=1)[0].strip() or nome.strip()
        if _nomeia_alguem(nome):
            achados.append((m.start("nome"), nome))
    for m in islice(_RE_QUE_MOVE.finditer(texto), 0 if so_papel else 3):  # "execução que Fulano move contra Beltrano"
        if not _RE_NAO_E_CREDOR.match(m.group("nome")) and _nomeia_alguem(m.group("nome")):
            achados.append((m.start("nome"), m.group("nome").strip()))
    return [nome for _, nome in sorted(achados)]


def _credor_do_ato(texto: str) -> str:
    """Quem pede ou aproveita a constrição, como o texto o nomeia logo depois dela; vazio se não nomeia."""
    return next(iter(_credores_do_ato(texto)), "")


# antes do nome, o papel de quem sofre a constrição ou dá a garantia: não é o credor
_RE_PAPEL_DE_DEVEDOR = re.compile(
    r"(?:\bcontra|\bem\s+face\s+d[eoa]s?|\bem\s+desfavor\s+d[eoa]s?|\bexecutad[oa]s?|\bdevedor(?:a|es)?|\breu|\bre|\brequerid[oa]s?|"
    r"\bfiduciantes?|\bproprietari[oa]s?|\bdepositari[oa]s?|\bhipotecad[oa]s?\s+a[o]?|\bfiduciariamente\s+a[o]?|"
    r"\bem\s+garantia\s+a[o]?)\s*:?\s*(?:[oa]s?\s+)?$")


def _nomeia_o_exequente(texto: str, exequente: str) -> str:
    """O texto traz o nome do exequente do leilão sem o rótulo de credor ("BANCO X (exequente) e Fulano (executado)",
    "Banco X x Fulano")? Devolve "mesmo", "parecido" ou vazio."""
    n = texto
    for padrao, troca in _APELIDOS_DE_CREDOR:
        n = padrao.sub(troca, n)
    melhor = ""
    for nome in (exequente, *_membros_do_exequente(exequente)):
        formas = _formas_do_nome(nome)
        if not formas or not set(formas[0]) - _PALAVRAS_DE_ESPECIE:
            continue  # só palavras de espécie ("Banco do Brasil"): sem rótulo, não dá para separar o nome do texto comum
        procurado = r"\b" + r"\W+(?:d[eoa]s?\W+)?".join(map(re.escape, formas[0])) + r"\b"
        for m in islice(re.finditer(procurado, n), 6):
            if _RE_PAPEL_DE_DEVEDOR.search(n[max(0, m.start() - 40):m.start()]):
                continue
            achado = _compara_credor(n[m.start():m.start() + 120], exequente)
            if achado == "mesmo":
                return achado
            melhor = melhor or ("parecido" if achado == "parecido" else "")
    return melhor


def _quem_e_o_credor(texto: str, exequente: str, so_papel: bool = False) -> str:
    """De quem é o gravame, pelo nome do credor: "mesmo", "parecido", "outro", "alguem" ou vazio.

    "Alguem": o texto nomeia um credor, mas não se sabe quem é o exequente do leilão. Com dois credores na mesma
    menção ("em favor do Banco X e de Cooperativa Y"), vale o que menos se parece com o exequente. ``so_papel``:
    só vale o nome que vem com o papel de credor ("Exequente: X").
    """
    credores = _credores_do_ato(texto, so_papel)
    if not credores:
        return _nomeia_o_exequente(texto, exequente) if exequente and not so_papel else ""
    if not exequente:
        return "alguem"
    partes = [p for p in _RE_CREDORES_COORDENADOS.split(credores[0]) if p and p.strip()]
    return max((_compara_credor(p, exequente) for p in partes), key=_ORDEM_DE_CREDOR.index, default="outro")


# "penhorado" repete o que o edital já diz do bem do leilão: só vira gravame quando a oração o dá a outro credor
_RE_PENHORADO = re.compile(r"\bpenhorad[oa]s?\b")
_RE_PODE_SER_DE_OUTRO = re.compile(
    r"\d{7}|\boutr[oa]s?\b|trabalh|\bfisca|\bdivida\s+ativa\b|\bfavor\b|\bmovid|\bpromovid|\brequerid|\brequerimento\b|\bexequente|"
    r"\bcredor|\bajuizad|\bpropost|\bvaras?\b|\bcomarca\b|\bjuizo\b|\bpenhorad[oa]s?\s+p(?:or|el[oa]s?)\b")
# "foram penhorados os veículos do executado em outro processo": a oração fala de outros bens
_RE_OUTROS_BENS = re.compile(
    r"\b(?:veiculos?|semoventes|gado|rebanho|valores|cotas|quotas|maquinas?|maquinario|placa|automove(?:l|is)|caminh(?:ao|oes)|"
    r"trator(?:es)?|creditos?|ativos|contas?|dinheiro|safra|faturamento|alugue(?:l|is)|acoes\s+d[ae]|salarios?|proventos)\b")
_RE_BEM_IMOVEL = re.compile(r"\b(?:imove(?:l|is)|matriculas?|sitios?|fazendas?|chacaras?|glebas?|terrenos?|lotes?|propriedades?|terras|area)\b")
# sem rótulo de credor: "PENHORA, Banco X", "Penhora | nº ... | Cooperativa Y"
_RE_ENTE_CREDOR = re.compile(
    r"\bbanco\s+(?!credor|exequente)[a-z]|\bcooperativa\s+(?!credora|exequente)[a-z]|\bcaixa\s+economica\b|"
    r"\bfazenda\s+(?:nacional|publica|estadual|municipal|do\s+estado)\b|\buniao\b(?!\s+(?:estavel|de\b))|\bmunicipio\s+d[eo]\b|"
    r"\bprefeitura\b|\binss\b|\bs[./]\s?a\b|\bltda\b")


def _credor_da_mencao(texto: str, fatos: dict) -> str:
    """De quem é o gravame, pelo credor que a oração nomeia: "mesmo", "parecido", "outro", "alguem" ou vazio."""
    exequente = fatos.get("exequente") or ""
    texto = texto[:240]
    quem = _quem_e_o_credor(texto, exequente)
    if quem:
        return quem
    m = _RE_ENTE_CREDOR.search(texto)
    if not m:
        return ""
    inicio = m.start()
    if re.match(r"s[./]|ltda", m.group(0)):  # a forma societária fecha o nome, que vem antes dela
        nome = re.search(r"(?:[a-z0-9&]+\s+){1,6}$", texto[:m.start()])
        if not nome:
            return ""
        inicio = nome.start()
    if not _ligado_ao_gravame(texto[:inicio]):
        return ""  # "situado na estrada da Fazenda do Estado" não nomeia credor
    return _compara_credor(texto[inicio:inicio + 160], exequente) if exequente else "alguem"


# "Cooperativa X possui penhora averbada": o credor vem antes, como sujeito
_RE_CREDOR_ANTES = re.compile(
    r"(?:^|[.;:]\s+)(?P<nome>[^,;:()|]{3,80}?)\s+(?:possui|possuem|tem|detem|obteve|obtiveram|registrou|averbou|requereu|promoveu)\s+"
    r"(?:(?:a|o|uma?|tambem|ainda|em\s+seu\s+favor)\s+)*$")
# "Terceiro interessado: Cooperativa X (credora com penhora averbada na Av.6)"
_RE_CREDOR_COM_O_GRAVAME = re.compile(
    r"(?:^|[.;:]\s+)(?P<nome>[^;:()|]{3,80}?)\s*[,(]\s*(?:ora\s+)?(?:credor[a]?|titular|beneficiari[oa]|detentor[a]?)\s+(?:com|d[ao]|de|por)\s+$")
_RE_NAO_E_SUJEITO_CREDOR = re.compile(
    r"(?:[oa]s?\s+)?(?:imove(?:l|is)|bem|bens|matricula|executad[oa]s?|devedor(?:a|es)?|lote|terreno|sitio|chacara|gleba|area|"
    r"propriedade|predio|fazenda(?!\s+(?:nacional|publica|estadual|municipal|do\s+estado))|referid[oa]|mesm[oa]|qual|que|ele|ela|"
    r"arrematante|adquirente|interessad[oa]s?)\b")


def _credor_antes(antes: str, fatos: dict) -> str:
    m = _RE_CREDOR_ANTES.search(antes) or _RE_CREDOR_COM_O_GRAVAME.search(antes)
    if not m or _RE_NAO_E_SUJEITO_CREDOR.match(m.group("nome").strip()) or not _nomeia_alguem(m.group("nome")):
        return ""
    exequente = fatos.get("exequente") or ""
    return _compara_credor(m.group("nome"), exequente) if exequente else "alguem"


def _pelo_que_vem_antes(chave: str, antes: str, fatos: dict, em_rol: bool, outro_credor: bool) -> tuple[bool, bool, bool]:
    """O que a frase diz do gravame antes de nomeá-lo ("No processo nº X, da 3ª Vara de Y, foi deferida a penhora").

    Devolve: é de outro; tem o número ou o ramo de outro processo; é do exequente pelo nome. O número do leilão
    dito antes não faz do gravame o do leilão: a frase pode só situar o documento.
    """
    proprios, duvidosos = _processos_de(fatos), fatos.get("duvidosos") or frozenset()
    quem = _credor_antes(antes, fatos)
    if proprios and quem != "mesmo" and not any(n in proprios for _, _, n in _numeros_cnj(antes)):
        if any(n not in duvidosos for _, _, n in _numeros_do_gravame(antes, fatos)):
            # no rol de ônus, ou com o juízo, o ramo ou o credor também diferentes, o número é o do gravame
            forte = (em_rol or outro_credor or quem in ("parecido", "outro") or _juizo_diferente(antes, fatos)
                     or any(padrao.search(antes) and _ramo_e_outro(ramo, fatos) for ramo, padrao in _RAMOS_DE_GRAVAME))
            return True, forte, False
    if chave in _CONSTRICOES:
        if _ramo_antes(antes, fatos):
            return True, True, False
        if _juizo_antes(antes, fatos):
            return True, False, False
    return quem in ("parecido", "outro"), False, quem == "mesmo"


@dataclass
class _Dono:
    marca: str = ""  # uma das marcas de ``_DESTE_PROCESSO``, quando o gravame é do processo ou do exequente do leilão
    pelo_numero: bool = False
    de_outro: bool = False
    outro_processo: bool = False


# "hipoteca (Banco X)", "Hipoteca: R.3, credor Banco X": o nome colado à garantia, sem o "em favor de"
_RE_ATE_O_CREDOR = re.compile(
    r"[\s:,(\-\u2013]*(?:" + _RE_REF_ATO.pattern + r")?[\s:,()\-\u2013]*(?P<papel>credor[a]?\s*:?\s*(?:[oa]\s+)?)?")


def _credor_logo_depois(depois: str, exequente: str) -> bool:
    """O credor nomeado logo depois da hipoteca é o exequente do leilão, e só ele?"""
    m = _RE_ATE_O_CREDOR.match(depois)
    resto = depois[m.end():m.end() + 200] if m else ""
    if not exequente or not (m and m.group("papel") or _RE_ENTE_CREDOR.match(resto)) or _numeros_cnj(depois):
        return False
    nome = re.split(r"[,;:()|]", resto, maxsplit=1)[0]
    partes = [p for p in _RE_CREDORES_COORDENADOS.split(nome) if p and p.strip()]
    return bool(partes) and all(_nomeia_alguem(p) and _mesmo_credor(p, exequente) for p in partes)


_RE_AINDA_DE_PE = re.compile(r"[\s:,(\-\u2013]*nao\s+(?:foi\s+)?(?:levantad|baixad|cancelad)[oa]s?\b")


def _outro_credor_logo_depois(depois: str, exequente: str) -> bool:
    """"Penhora: Av.6, Cooperativa Exemplar": o nome colado ao ato é de quem não é o exequente do leilão?"""
    de_pe = _RE_AINDA_DE_PE.match(depois)
    m = _RE_ATE_O_CREDOR.match(depois, de_pe.end() if de_pe else 0)
    resto = depois[m.end():m.end() + 200] if m and m.end() else ""
    if not exequente or not _RE_ENTE_CREDOR.match(resto):
        return False
    return not _mesmo_credor(re.split(r"[,;:()|]", resto, maxsplit=1)[0], exequente)


def _dono_do_gravame(chave: str, depois: str, antes: Optional[str], fatos: dict, *, em_rol: bool = False, mais_um: bool = False,
                     outra_propria: Optional[Callable[[], bool]] = None, credor_em: Optional[str] = None) -> _Dono:
    """De quem é o gravame que o texto afirma: do processo do leilão, do exequente, de outro credor ou não se sabe.

    ``depois`` vai da menção ao gravame seguinte; ``antes`` é o começo da frase (só para a primeira menção dela).
    Decidem, nesta ordem: o número do processo e a fórmula ("destes autos"); o número de outro processo, o ramo
    (trabalhista, fiscal) e o "em outro processo" ditos do gravame; o nome do credor; o juízo; e o que a frase diz
    antes de nomear o gravame.
    """
    proprio = _e_deste_processo(depois, chave, fatos)
    if proprio:
        return _Dono(_marca(chave), proprio == "numero")
    if chave == "acao_averbada" and re.match(r"\s*(?:d[oa]|pel[oa])\s+(?:ora\s+)?exequente\s*(?:$|[.,;)(]|(?:averbad|registrad|lancad|lavrad|constante|convertid|objeto|n[ao]|sob)\w*\b)", depois):
        return _Dono(_marca(chave))  # "averbação premonitória do exequente"
    if chave == "hipoteca":
        return _Dono(_marca(chave)) if _credor_logo_depois(depois, fatos.get("exequente") or "") else _Dono()
    constricao = chave in _CONSTRICOES
    perto = depois.split(";", 1)[0][:300]  # o que a oração diz do próprio gravame
    numero = _numero_da_janela(perto, fatos)
    quem = _credor_da_mencao(perto if credor_em is None else credor_em, fatos)
    if numero == "misto" or (numero == "outro" and quem != "mesmo") or (
            constricao and (_de_outro_ramo(perto, fatos) or _em_outro_processo(perto))):
        return _Dono(de_outro=True, outro_processo=True)
    if quem == "mesmo":
        # o mesmo credor com outro número pode ser o processo de origem, o cumprimento ou outra execução dele
        return _Dono(_marca_do_exequente(chave))
    de_outro = quem in ("parecido", "outro") or numero == "duvidoso" or bool(quem == "alguem" and outra_propria and outra_propria())
    if not de_outro and constricao and numero != "parente":
        de_outro = mais_um or not numero and _outro_credor_logo_depois(perto, fatos.get("exequente") or "") or _comparado_ao_do_processo(perto, fatos) or _juizo_diferente(perto, fatos, so_ligado=True)
    if antes is not None:
        fora, forte, do_exequente = _pelo_que_vem_antes(chave, antes, fatos, em_rol, de_outro)
        if fora:
            return _Dono(de_outro=True, outro_processo=forte)
        if do_exequente and not de_outro:
            return _Dono(_marca_do_exequente(chave))
    return _Dono(de_outro=de_outro)


def _sem_circulo(fatos: dict, ex: Extracao, ini: int, fim: int) -> dict:
    """Os fatos para julgar o gravame dito entre ``ini`` e ``fim`` (posições no documento).

    "Consta a existência da ação movida por Cooperativa X": quando o documento não nomeia o exequente em outro
    lugar, o nome lido como exequente é o do credor do próprio gravame, e dizer que o gravame é "do exequente"
    seria andar em círculo. Vale então o exequente sabido por fora (o do edital, na leitura do laudo), ou nenhum.
    """
    if ini <= ex.exequente_em < fim:
        return {**fatos, "exequente": ex.leilao.exequente or ""}
    return fatos


def _penhorado_por_outro(t: _Texto, ex: Extracao, frase: _Frase, m: re.Match[str], mencoes: list, fatos: dict) -> Optional[_Onus]:
    """A penhora dita pelo verbo ("também penhorado em outro processo"), quando a oração a dá a outro credor."""
    n, (ini, fim) = frase.n, m.span()
    fatos = _sem_circulo(fatos, ex, frase.ini + ini, frase.ini + len(n))
    if (_depois_de(_RE_ONUS_DE_PRAXE, n, ini) or _depois_de(_RE_VERIFICAR, n, ini) or _RE_GENERICA.search(n[:ini])
            or _so_em_hipotese(n, ini, fim) or _enr._negado(n, ini, 70, lista=True)):
        return None
    oracao = n[max(0, ini - 120):fim + 160]
    if _RE_OUTROS_BENS.search(oracao) and not _RE_BEM_IMOVEL.search(oracao):
        return None
    janela = n[fim:min([a for a, _, _ in mencoes if a >= fim] + [len(n)])]
    primeira = not any(a < ini for a, _, _ in mencoes) and not _RE_PENHORADO.search(n, 0, ini)
    dono = _dono_do_gravame("penhora", janela, n[max(0, ini - 220):ini] if primeira else None, fatos,
                            credor_em=n[ini:fim + len(janela)].split(";", 1)[0][:300])
    if not dono.de_outro:
        return None
    return _Onus("penhora", (), t.evidencia_da_frase(frase, ini), [], de_outro=True, outro_processo=dono.outro_processo)

# -- cancelamento ------------------------------------------------------------ #

# o que desfaz um gravame, além das formas de ``_RE_CANCELA``: a desconstituição, a insubsistência, a revogação, o
# "sem efeito" e o verbo no passado ("a Av.9 cancelou a hipoteca")
_RE_DESFAZ = _enr._RE_DESFAZ
_RE_CANCELAMENTO_COMO_NOME = _enr._RE_CANCELAMENTO_COMO_NOME
_desfaz_mesmo = _enr.desfaz_mesmo
_RE_ATO_DE_PEDIDO_NEGADO = re.compile(
    r"\bnota\s+devolutiva\b|\bpedidos?\b[^.;]{0,60}?\b(?:indefer|negad|rejeit|improced)|\b(?:indefer|negad|rejeit)\w*\s+(?:o\s+)?(?:pedido|requerimento)")
# entre o cancelamento e o ato citado, o que mostra que esse ato fica, ou que só situa o outro
_RE_ATO_QUE_FICA = re.compile(
    r"\b(?:permanec\w+|subsist\w+|mantid[oa]s?|manten\w+|mantem\w*|mantev\w+|em\s+vigor|vigent\w*|exce\w+|salvo|ressalv\w+|anuenc\w+|anuent\w*|"
    r"concordanc\w+|posterior\w*|anterior\w*|prefer\w+|prejuizo|inalterad\w+|remanesc\w+|rest(?:a|am|ando|ou|aram)|restabelec\w+|continua\w*|nao|"
    r"credor(?:a|es|as)?\s+d[aeo]s?)\b")
_RE_ATO_FICA_DEPOIS = re.compile(
    r"[^,;.]{0,40}?\b(?:permanec\w+|subsist\w+|mantid[oa]s?|em\s+vigor|vigent\w*|inalterad\w+|remanesc\w+|continua\w*|nao)\b")
# "cancelada a hipoteca do R.3, em virtude da arrematação na execução da Av.5": a razão do cancelamento, e não outro alvo
_RE_RAZAO_DO_CANCELAMENTO = re.compile(
    r"\b(?:em\s+(?:virtude|razao|decorrencia|face|que)|por\s+forca|arrematac\w+|arrematad\w+|adjudicac\w+|quando|onde|cuj[oa]s?|tendo\s+em\s+vista)\b")
# "Av.1 - hipoteca cancelada, Av.2 - PENHORA ...": o ato seguinte do rol não é o cancelado
_RE_ITEM_SEGUINTE = re.compile(r"[,)|]\s*(?:e\s+)?(?:r|av)\s*[.\-]?\s*\d{1,3}(?:/[\d.]+)?\s*[-\u2013:]")
# "cancelada pela Av.9", "conforme Av.4": o ato que cancela, e não o cancelado
_RE_ATO_QUE_CANCELA = re.compile(r"\b(?:pel[oa]s?|conforme|consoante|segundo|vide|cf)\.?\s+(?:[ao]s?\s+)?(?:(?:averbac|registr)\w+\s+)?$")
# o ponto que fecha a oração, e não o de "Av.", "R.", "nº." e "fls."
_RE_FIM_DE_PERIODO = _enr._RE_FIM_DE_PERIODO
# as formas de citar um ato: "Av.6", "AV-06/12.345", "averbação nº 6", "averbação seis (6)", "averbada sob nº 6"
_RE_ATO_CITADO = re.compile(
    _RE_REF_ATO.pattern.replace("?P<t>", "?P<ta>").replace("?P<n>", "?P<na>")
    + r"|\b(?P<tb>registr|averb)(?:os?|ac(?:ao|oes)|ad[oa]s?)\s+(?:sob\s+)?(?:o\s+)?(?:n[º°o.]*s?\.?\s*|numeros?\s+)?(?:[a-z]+\s*\(\s*)?"
    r"0*(?P<nb>\d{1,3})\b(?![./]\d)")
_RE_MAIS_UM_NUMERO = re.compile(r"\)?\s*(?:,|\be\b)\s*0*(?P<n>\d{1,3})\b(?![./]\d)(?!\s*(?:%|dias|de\s+[a-z]+\s+de))")


def _atos_citados(texto: str) -> list[tuple[int, int, str]]:
    """Os atos da matrícula que o texto cita: ``(início, fim, "Av.6")``. "Averbações nºs 5 e 6" e "Av.5 e 6" são dois."""
    achados = []
    for m in _RE_ATO_CITADO.finditer(texto):
        letra = "R." if (m.group("ta") or m.group("tb")) in ("r", "registr") else "Av."
        achados.append((m.start(), m.end(), letra + (m.group("na") or m.group("nb"))))
        fim = m.end()
        for _ in range(12):
            outro = _RE_MAIS_UM_NUMERO.match(texto, fim)
            if not outro:
                break
            achados.append((outro.start("n"), outro.end(), letra + outro.group("n")))
            fim = outro.end()
    return achados


def _desfazimentos(n: str) -> list[re.Match[str]]:
    """As palavras de cancelamento que desfazem mesmo o gravame; ver :func:`_desfaz_mesmo`."""
    return [m for m in _RE_DESFAZ.finditer(n) if _desfaz_mesmo(n, m)]


@dataclass
class _Cancelamento:
    """O que um texto de cancelamento desfaz: os atos que ele nomeia e os tipos de gravame de que fala."""

    refs: set[str] = field(default_factory=set)
    chaves: set[str] = field(default_factory=set)


def _tipos_citados(texto: str) -> set[str]:
    return {chave for _, _, chave in _mencoes_de_onus(texto)}


# depois do particípio, o que mostra que a oração do cancelamento já acabou
_RE_DEPOIS_DE_CANCELADA = re.compile(
    r"\s*(?:$|[.;,)|]|(?:pel[oa]s?|conforme|consoante|segundo|n[oa]s?|sob|em|por|atraves|mediante|desde|e|ha|nos\s+termos)\b)")


def _cancela_o_que_veio_antes(n: str, m: re.Match[str]) -> bool:
    """"A penhora da Av.5 foi baixada e a hipoteca ...": o particípio fecha a oração de quem veio antes dele, e o que vem
    depois é outro gravame. Não vale para "cancelada a hipoteca" nem para "cancelamento da hipoteca"."""
    if not re.search(r"[dt][oa]s?$", m.group(0)) or not _RE_DEPOIS_DE_CANCELADA.match(n, m.end()):
        return False
    antes = n[max(0, m.start() - 110):m.start()]
    antes = antes[max((x.end() for x in _RE_FIM_DE_PERIODO.finditer(antes)), default=0):]
    return not re.search(r"[-:\u2013]\s*$", antes) and bool(_atos_citados(antes) or _tipos_citados(antes))


def _o_que_cancela(n: str, desfazem: list[re.Match[str]]) -> _Cancelamento:
    """Os atos e os tipos de gravame que as palavras de cancelamento alcançam.

    Cada uma alcança o que vem depois dela na mesma oração, até o que mostra que o ato citado fica ("permanecendo a
    penhora da Av.5", "com anuência da credora da Av.5"), ou o que vem logo antes ("a penhora da Av.5 fica
    cancelada"). O ato citado para dizer quem cancela ("pela Av.9") ou que outro gravame continua não sai da lista.
    """
    achado = _Cancelamento()
    for m in desfazem:
        fecha = _RE_FIM_DE_PERIODO.search(n, m.end(), m.end() + 400)
        alcance = "" if _cancela_o_que_veio_antes(n, m) else n[m.end():fecha.start() if fecha else m.end() + 400]
        seguinte = _RE_ITEM_SEGUINTE.search(alcance)
        alcance = alcance[:seguinte.start()] if seguinte else alcance
        fica = _RE_ATO_QUE_FICA.search(alcance)
        alcance = alcance[:fica.start()] if fica else alcance
        primeiro = next(iter(_atos_citados(alcance)), None)
        razao = _RE_RAZAO_DO_CANCELAMENTO.search(alcance, primeiro[1]) if primeiro else None
        alcance = alcance[:razao.start()] if razao else alcance
        refs = {ref for ini, _, ref in _atos_citados(alcance) if not _RE_ATO_QUE_CANCELA.search(alcance[max(0, ini - 40):ini])}
        chaves = _tipos_citados(alcance)
        fim_do_ultimo = max((fim for _, fim, _ in _atos_citados(alcance)), default=-1)
        if fica and fim_do_ultimo >= 0 and _RE_ATO_FICA_DEPOIS.match(n, m.end() + fim_do_ultimo):
            # "cancelado o R.3, e a penhora da Av.5 permanece": o que fica é o último ato dito antes do verbo
            ultimo = max(_atos_citados(alcance), key=lambda a: a[1])
            refs.discard(ultimo[2])
            if refs:
                corte = max(fim for _, fim, ref in _atos_citados(alcance) if ref in refs)
                chaves = _tipos_citados(alcance[:corte])
        if not refs and not chaves:
            antes = n[max(0, m.start() - 110):m.start()]
            abre = max((x.end() for x in _RE_FIM_DE_PERIODO.finditer(antes)), default=0)
            antes = antes[abre:]
            # "cancelado o registro anterior" diz depois o que cancela; "Empresa X, extinta" fala da empresa
            objeto_depois = re.match(r"\s+(?:o|a|os|as)\s", n[m.end():m.end() + 6])
            da_empresa = m.group(0).startswith("extint") and re.search(r"\b(?:favor|credor\w*)\b", antes)
            if not (_RE_ATO_QUE_FICA.search(antes) or objeto_depois or da_empresa):
                chaves = _tipos_citados(antes)
                if not _RE_CANCELAMENTO_COMO_NOME.match(m.group(0)):
                    # "a penhora da Av.5 e a da Av.6 ficam canceladas": no plural, os últimos; no singular, só o último
                    refs = {ref for _, _, ref in _atos_citados(antes)[-3 if m.group(0).endswith("s") else -1:]}
        achado.refs |= refs
        achado.chaves |= chaves
    return achado


def _atos_das_outras_oracoes(n: str) -> set[str]:
    """Os atos citados no cancelamento fora da oração que cancela ("PENHORA - CANCELAMENTO. Referente à Av.6")."""
    refs: set[str] = set()
    pos = 0
    for fim in [m.start() for m in _RE_FIM_DE_PERIODO.finditer(n)] + [len(n)]:
        oracao, pos = n[pos:fim], fim + 1
        if not (_RE_ATO_QUE_FICA.search(oracao) or re.search(r"\b(?:indefer|negad|rejeit|improced|suspens|embargos|agravo|recurso)", oracao)):
            refs |= {ref for ini, _, ref in _atos_citados(oracao) if not _RE_ATO_QUE_CANCELA.search(oracao[max(0, ini - 40):ini])}
    return refs


def _mesmo_tipo(chave: str, chaves: set[str]) -> bool:
    """O gravame é de um dos tipos ditos? O arresto, o sequestro e a penhora passam um pelo outro na linguagem do ato."""
    return not chaves or chave in chaves or chave in _CONSTRICOES and bool(chaves & set(_CONSTRICOES))


# a menção só diz que o gravame sai com a arrematação, sem afirmar que ele existe
_RE_LIMPEZA_DEPOIS = re.compile(
    r"[^.;]{0,80}?\b(?:a\s+serem|ser(?:a|ao)|devera[o]?\s+ser|deve[m]?\s+ser)\s+(?:oportunamente\s+)?(?:cancelad|baixad|levantad|extint)")
_RE_LIMPEZA_ANTES = re.compile(
    r"\b(?:nao\s+respond\w+\s+p(?:or|el[oa]s?)|livres?\s+(?:e\s+desembaracad[oa]s?\s+)?de|cancelamento\s+d[aeo]s?|baixa\s+d[aeo]s?|"
    r"levantamento\s+d[aeo]s?)\s+(?:(?:as|os|eventuais|quaisquer|todas\s+as|todos\s+os)\s+)?$")
_RE_EXISTE_ANTES = re.compile(r"\b(?:consta\w*|ha|existe[m]?|pesa[m]?|recai|recaem|incide[m]?)\b[^.;]{0,40}$")


# "o arrematante providenciará o cancelamento das penhoras": a praxe do edital, e não gravame afirmado
_RE_LIMPEZA_A_CARGO = re.compile(
    r"\b(?:arrematante|comprador|adquirente|juizo|interessado|providenci\w*|promov\w*|requerer|expedi\w*|oficiar|sera|serao|cabera|incumb\w*|despesas?|custas|emolumentos?)\b")


def _so_limpeza(frase: str, ini: int, fim: int) -> bool:
    """A menção é cláusula de limpeza ("as penhoras serão canceladas", "não responde por penhoras")?

    "Constam outras penhoras, que serão canceladas" afirma que elas existem: fica.
    """
    if _RE_EXISTE_ANTES.search(frase[max(0, ini - 160):ini]) or _enr.na_frase(_RE_REF_ATO, frase) or _numeros_cnj(frase):
        return False
    return bool(_RE_LIMPEZA_ANTES.search(frase[max(0, ini - 160):ini]) or _RE_LIMPEZA_DEPOIS.match(frase, fim))


# "penhoras das Av.5, Av.6 e Av.7": uma em cada ato
_RE_ANTES_DA_LISTA_DE_ATOS = re.compile(
    r"\s*(?:(?:averbad|registrad|inscrit|objeto|constante)\w*\s+)?(?:(?:d|n)[ao]s?\s+|sob(?:\s+[ao]s?)?\s+|conforme\s+)?"
    r"(?:(?:averbac|registr)\w+\s+)?(?=(?:r|av)\s*[.\-]?\s*\d)")


def _atos_em_lista(depois: str) -> list[str]:
    m = _RE_ANTES_DA_LISTA_DE_ATOS.match(depois)
    refs: list[str] = []
    pos = m.end() if m else 0
    while m and len(refs) < 12:
        ato = _RE_REF_ATO.match(depois, pos)
        if not ato:
            break
        refs.append(_ref(ato))
        liga = re.compile(r"\s*(?:,|;|/|\be\b)\s*(?:(?:d|n)?[ao]s?\s+)?").match(depois, ato.end())
        if not liga:
            break
        pos = liga.end()
    return refs if len(refs) > 1 else []


# tamanho a partir do qual a frase é lida aos pedaços: o rol extraído de PDF sem pontuação vira uma frase só
_FRASE_LONGA = 2000
_RE_ANTES_DE_ATO = re.compile(r"[,|]?\s+(?=(?:r|av)\s*[.\-]?\s*\d)")
_RE_ENTRE_ITENS = re.compile(r"[,;|]\s+")


def _pedacos(f: _Frase) -> list[_Frase]:
    """A frase longa em pedaços, cortada antes de um ato ou numa vírgula: o tempo de leitura segue o tamanho do texto."""
    if len(f.n) <= _FRASE_LONGA:
        return [f]
    pedacos, pos, em_rol = [], 0, f.em_rol
    while len(f.n) - pos > _FRASE_LONGA:
        meio, limite = pos + _FRASE_LONGA // 2, pos + _FRASE_LONGA
        corte = next((c[-1] for c in ([m.end() for m in padrao.finditer(f.n, meio, limite)]
                                      for padrao in (_RE_ANTES_DE_ATO, _RE_ENTRE_ITENS, re.compile(r"\s+"))) if c), limite)
        pedacos.append(_Frase(f.ini + pos, f.ini + corte, f.n[pos:corte], em_rol))
        em_rol = em_rol or bool(_RE_ROTULO_DE_ONUS.search(f.n[pos:corte]))
        pos = corte
    return pedacos + [_Frase(f.ini + pos, f.fim, f.n[pos:], em_rol)]


def _unidades_de_onus(t: _Texto) -> list[_Frase]:
    """As frases para a leitura dos ônus: as células de uma linha de tabela ("Av.6 | Penhora | nº ... | Credor") viram
    uma frase só, com a barra lida como vírgula (as posições não mudam), e a frase muito longa é lida aos pedaços."""
    unidades: Optional[list[_Frase]] = getattr(t, "linhas_de_onus", None)
    if unidades is not None:
        return unidades
    inicios_de_linha = set(t.linhas)
    linhas: list[list[_Frase]] = []
    for f in t.frases:
        if linhas and f.ini not in inicios_de_linha and re.fullmatch(r"\s*\|\s*", t.n[linhas[-1][-1].fim:f.ini]):
            linhas[-1].append(f)
        elif linhas and re.fullmatch(r"\s*\|\s*", t.n[linhas[-1][-1].fim:f.ini]):
            linhas[-1].append(f)
        else:
            linhas.append([f])
    unidades = []
    for celulas in linhas:
        pedacos = [celulas[0].n]
        for antes, f in zip(celulas, celulas[1:]):
            pedacos += [t.n[antes.fim:f.ini].replace("|", ","), f.n]
        unidades += _pedacos(_Frase(celulas[0].ini, celulas[-1].fim, "".join(pedacos)))
    t.linhas_de_onus = unidades
    return unidades


# -- a pergunta e o campo respondidos ---------------------------------------- #

# quem responde, antes da resposta: "Resposta:", "Resposta do perito:", "Perito:", "O perito responde que", "Conforme matrícula,"
_RESPOSTA = (
    r"\W*(?:(?:resposta|resp|r)\b(?:\s+d[aeo]s?\s+(?:\w+\s+){0,2}?\w+)?\s*[.:\-\u2013]+\s*|(?:[oa]\s+)?(?:sr\.?\s+)?perit[oa](?:\s+judicial)?\s*:\s*|"
    r"(?:[oa]\s+)?(?:perit[oa]|leiloeir[oa]|cartorio|exequente|oficial)(?:\s+judicial)?\s+(?:respond|inform|esclarec|declar|afirm)\w+\s+que\s+|"
    r"(?:conforme|segundo|pela|de\s+acordo\s+com)\s+(?:[oa]\s+)?(?:matricula|certidao|laudo|perit[oa]|documentos?)(?:\s+\w+)?\s*,\s*)?"
)
_NAO_HA = r"(?:\(\s*\)\s*sim\s*\(\s*x\s*\)\s*nao|nao|nada\s+consta|nenhum[a]?|inexist\w+|negativ[oa]s?)\b"
_RE_RESPONDE_NAO = re.compile(_RESPOSTA + _NAO_HA)
# "não foi possível verificar", "não sei", "não, salvo a da Av.6", "não apenas uma, mas duas", "não consta baixa da hipoteca": não negam
_RE_RESPOSTA_NEGATIVA = re.compile(
    _RESPOSTA + _NAO_HA + r"(?!\s+(?:foi\s+possivel|se\s+sabe|sei|sabe\w*|soube|informad|dispo\w*|temos|consegui\w*|pude\w*|ha\s+como|ha\s+informac\w*|apenas|so\b|somente|so-?mente))"
    r"(?![^.;]{0,90}\b(?:salvo|exceto|excecao|alem(?!\s+d[aeo]s?\s+(?:(?:penhora\s+)?d?est[ae]s?\s+(?:autos|processo|feito|execucao)|presente|exequend|propri))|ressalvad\w*)\b)"
    r"(?![^.;]{0,90}\b(?:baix|cancel|quit|levant|liber|extin|desfeit|revog)\w*)"
    r"(?!\s*,\s*(?:mas|porem|(?:ha|consta|constam|existem?|pesam?|recai|recaem)\s+(?!apenas|somente|so\b)))")
# quem não olhou ou não pode dizer: "não consultado", "não se pode afirmar", "não foi verificada a matrícula"
# o "não" só nega o gravame quando a resposta para nele ou diz que não há; com outra palavra, fica a pergunta
_RE_NAO_QUE_NEGA = re.compile(
    _RESPOSTA + r"(?:\(\s*\)\s*sim|(?!nao\b)|nao\b\s*(?:$|[.,;:()|/\-\u2013]|(?:ha|havia|houve|consta\w*|existe\w*|possui\w*|tem|pesa\w*|recai\w*|recaem|incide\w*|mais|senhor\w*|registr\w+|apresent[ao]\w*|"
    r"(?:(?:se|foi|foram)\s+)?(?:identific|localiz|encontr|constat|detect|observ)\w+|se\s+verific\w+|ate|sobre|no|na|neste|nesta|ao|outr[oa]s?|qualquer|nenhum\w*)\b))")
_RE_RESPOSTA_NAO_SABIDA = re.compile(
    _RESPOSTA + r"(?:nao\s+(?:(?:se|foi|foram|ha|houve|tive|tivemos|e|era|sendo|me|nos|lhe|fo[ir]\s+a)\s+)*(?:possive[li]\w*|pod\w+|pude\w*|sei|sabe\w*|soube\w*|inform\w+|dispo\w+|temos|tive\w*|consegu\w+|como|meios?|elementos?|dados|"
    r"acesso|consult\w+|verific(?:ad|ou|amos|aram|uei|o\b)\w*|examin\w+|apur\w+|analis\w+|confer\w+|confirm\w+|averigu\w+|pesquis\w+|diligenci\w+|vistori\w+|juntad\w+|apresentad\w+|fornecid\w+|exibid\w+|obtid\w+|obtiv\w+|"
    r"conhe\w+|esclarec\w+|respond\w+|declarad\w+)|a\s+(?:verificar|apurar|confirmar|conferir|esclarecer)|sem\s+(?:resposta|elementos|dados|condic\w+|acesso)|"
    r"desconhec\w+|ignorad[oa]|sem\s+informac\w*|"
    # prejudicado por falta do documento: o perito não olhou
    r"prejudicad[oa]\b[^.;]{0,40}?\b(?:matricula|certidao|documento\w*)\s+nao\s+(?:foi|foram|apresent\w+|juntad\w+|exibid\w+|disponi\w+)|"
    r"prejudicad[oa]\b[^.;]{0,20}?\b(?:falta|ausencia)\s+d[aeo]s?\s+(?:matricula|certidao|documento\w*))\b")
# "Hipoteca: não", "Outras penhoras ou arrestos: não há", "Penhora trabalhista: não"
_RE_CAMPO_DE_ONUS_NEGADO = re.compile(
    r"(?:\(s\)|[\s,/]|\b(?:e|ou|d[aeo]s?|sobre|na|no|nas|o|a|os|as|imovel|bem|bens|matricula|trabalhistas?|fisca(?:l|is)|averbad[oa]s?|registrad[oa]s?|"
    r"anterior(?:es)?|judicia(?:l|is)|cive(?:l|is)|outr[oa]s?|demais|onus|gravames?|hipotecas?|penhoras?|arrestos?|sequestros?|usufruto|"
    r"indisponibilidades?|alienac(?:ao|oes)|fiduciarias?|servidao|servidoes|constric(?:ao|oes)|acoes|restric(?:ao|oes)|cedular)\b){0,24}"
    r"\s*[:\-\u2013]\s*" + _NAO_HA +
    r"(?:\s+(?:ha|consta\w*|existe\w*|possui\w*|tem|foram|foi|encontrad\w+|localizad\w+|identificad\w+|constatad\w+|registrad\w+|averbad\w+|"
    r"onus|nenhum\w*|na\s+matricula|sobre\s+o\s+(?:imovel|bem)|ate\s+a\s+presente\s+data|neste\s+momento)\b)*\s*(?:$|[.;,|)]|\s[-\u2013]\s)"
    r"(?!\s*(?:salvo|exceto|com\s+excecao|alem|ressalvad))")


# "prejudicado" sozinho não diz que não há: quem responde não entrou no mérito. Só nega quando a razão dada é essa ("prejudicado,
# pois não há hipoteca") ou quando a pergunta depende da anterior, que já teve o não ("Em caso positivo, ...?")
_RE_PREJUDICADO = re.compile(_RESPOSTA + r"prejudicad[oa]\b")
_RE_PREJUDICADO_POR_NAO_HAVER = re.compile(
    _RESPOSTA + r"prejudicad[oa]\b\s*[,:(\-\u2013]?\s*(?:(?:pois|porque|porquanto|ja\s+que|visto\s+que|uma\s+vez\s+que|por)\s+)?"
    r"(?:nao\s+(?:ha|havia|houve|existe\w*|haver|existir)(?!\s+(?:\w+\s+){0,2}?(?:dados?|elementos?|informac\w*|documento\w*|matricula|certidao|acesso|como|meios?|condic\w*))|"
    r"inexist\w+(?!\s+(?:\w+\s+){0,2}?(?:dados?|elementos?|informac\w*|documento\w*|matricula|certidao)))")
_RE_PERGUNTA_DEPENDENTE = re.compile(
    r"\W*(?:(?:quesito\s+)?(?:n[\u00bao.]*\s*)?(?:\d{1,3}|[a-z])(?:\.\d{1,2})?\s*[).:\-\u2013]+\s*)?"
    r"(?:(?:em\s+)?caso\s+(?:positivo|afirmativo|haja|exista|sim)|(?:se|sendo)\s+(?:positiv|afirmativ|sim\b|houver)\w*|em\s+havendo|havendo|existindo|qua(?:l|is)|quem|quando|desde\s+quando|a\s+quem)\b")


def _frase_seguinte(t: _Texto, pos: int) -> str:
    i = bisect_right(t._inicios_de_frase, pos - 1)
    return t.frases[i].n if i < len(t.frases) else ""


def _resposta_da_pergunta(t: _Texto, frase: _Frase) -> str:
    """O que se responde à pergunta do quesito ("Existe hipoteca sobre o imóvel? Resposta: Não.").

    "nao" nega o gravame; "existe" é o não a quem pergunta se ele já foi baixado ou se o imóvel está livre dele ("As
    hipotecas foram quitadas? Não."), e afirma o gravame; "?" é quem responde sem saber dizer. Vazio, quando a frase não é
    pergunta ou a resposta não a nega.
    """
    if not re.match(r"\s*\?", t.n[frase.fim:frase.fim + 4]):
        return ""
    resposta = _frase_seguinte(t, frase.fim)
    if _RE_RESPOSTA_NAO_SABIDA.match(resposta):
        return "?"
    if _RE_PREJUDICADO.match(resposta):
        return "nao" if _RE_PREJUDICADO_POR_NAO_HAVER.match(resposta) or _RE_PERGUNTA_DEPENDENTE.match(frase.n) else "?"
    if _enr.pergunta_pela_baixa(frase.n):
        return "existe" if _RE_RESPONDE_NAO.match(resposta) else ""
    if not _RE_RESPOSTA_NEGATIVA.match(resposta):
        return ""
    return "nao" if _RE_NAO_QUE_NEGA.match(resposta) else "?"


# -- o rol com um rótulo só -------------------------------------------------- #

# "Penhoras: Av.05 - Proc. X; Av.06 - Proc. Y": o rótulo vem uma vez, e cada item é um gravame
_RE_ABRE_ROL = re.compile(
    r"(?:\(s\))?(?:\s+(?:averbad\w+|registrad\w+|anterior\w*|existent\w+|constant\w+|incident\w+|vigent\w+|ativ[oa]s?|judicia\w+|em\s+vigor|que\s+recaem|"
    r"sobre\s+(?:o|a)\s+\w+|na\s+matricula|da\s+matricula|d[oa]\s+(?:imovel|bem)))*\s*(?::|\s[-\u2013]\s|(?=\s(?:r|av)\s*[.\-]?\s*\d))\s*")
_RE_MARCA_DE_ITEM = re.compile(r"(?<![\w.,/])\(?(?:[a-h]|\d{1,2}|i{1,3}|iv|vi{0,3})\s?[).]\s+(?=[a-z])")
# o ato dito por preposição ("registrada na Av.7") não abre item
_RE_ATO_POR_PREPOSICAO = re.compile(r"\b(?:d[oa]s?|n[oa]s?|sob|pel[oa]s?|ao?|conforme|ato|registr\w+|averb\w+|objeto|n[º.]?)\s*$")
# item que não é gravame: a construção, o casamento, a venda, o cancelamento, ou o campo seguinte da ficha
_RE_ITEM_ALHEIO = re.compile(
    r"[\W\d]*(?:averbacao\s+d[aeo]s?\s+)?(?:constru|edific|demol|casament|divorc|obito|venda|compra|doac|partilha|usucap|reserva|georref|retific|"
    r"desmembr|alterac|qualific|cadastr|ccir|incra|denominac|aditiv|aditam|cancel|baixa|levant|desconst|revog|servid|usufr|inscric|contribuinte|"
    r"numerac|unificac|abertura|matricula|avaliac|area\b|ocupac|"
    r"(?!(?:proc|autos|exequente|credor|juizo|vara|autor|requerente))[a-z][a-z ]{2,28}:)")
_RE_ITEM_DE_GRAVAME = re.compile(
    r"\d{7}-|\bproc(?:essos?|\.)|\bautos\b|\bexequen|\bcredor|\bfavor\b|\bmovid|\bvaras?\b|\bjuizo\b|\btrabalh|\bfisca|\b(?:n?est[ea]|dest[ea])s?\s|"
    + _RE_ENTE_CREDOR.pattern)
# "Da penhora: 1) o imóvel foi penhorado ...; 2) o credor deverá ser intimado": itens de cláusula, e não de rol
_RE_CLAUSULA = re.compile(r"\b(?:deve\w*|sera|serao|fica|ficam|foi|foram|caso|cabera|podera|poderao|cumpre|compete|se\s+houver)\b")
# "averbada na Av.5 por este processo e na Av.6 pelo processo nº ...": cada ato, o seu processo
_RE_OUTRO_ATO_COORDENADO = re.compile(r"(?:\be|,|;)\s+(?:(?:a|outra)\s+)?(?:n[ao]|d[ao]|sob\s+(?:[ao]\s+)?)\s+(?=(?:r|av)\s*[.\-]?\s*\d)")
# "além da penhora destes autos, consta a da Av.6"
_ATO_A_SEGUIR = r"(?=(?:r|av)\s*[.\-]?\s*\d)"
_RE_A_DE_OUTRO_ATO = re.compile(
    r"\b(?:consta\w*|ha|existe\w*|recai\w*|recaem|pesa\w*|incide\w*|subsist\w*|permanec\w*|remanesc\w*|rest(?:a|am|ando)|mantid[oa]s?)\s+"
    r"(?:(?:tambem|ainda|igualmente|apenas|somente)\s*,?\s*)?(?:a|o|outra|outro)\s+"
    r"(?:d[ao]|n[ao]|averbad[oa]\s+n[ao]|registrad[oa]\s+n[ao])\s+" + _ATO_A_SEGUIR)
# "a deste processo e a da Av.6", "a penhora destes autos concorre com a da Av.6", "e outra na Av.6", "anterior à do processo nº ..."
_RE_DEPOIS_DA_DESTES_AUTOS = re.compile(
    r"\b(?:as?|outras?|mais\s+(?:uma|duas))\s+(?:outras?\s+)?constric\w+\s*,?\s*(?:(?:averbad|registrad)\w+\s+)?(?:d|n)[ao]s?\s+" + _ATO_A_SEGUIR + r"|"
    r"(?:(?:,|\b(?:e|com|mais|alem\s+d[ae]|anterior|posterior|inferior|preferencial|concorrente))\s*(?:tambem\s+|ainda\s+)?|"
    r",\s*(?:(?:foi|foram)\s+(?:averbad|registrad|lavrad)\w+|pende\w*|consta\w*|recai\w*|existe\w*|ha)\s+[^.;,]{0,30}?)(?:as?\s+(?:segunda|ultima|outra|demais)|as?|outras?)\s+"
    r"(?:(?:d[aeo]s?|n[ao]s?|averbad[oa]\s+n[ao]|registrad[oa]\s+n[ao])\s+" + _ATO_A_SEGUIR + r"|(?:d[oa]s?|n[oa]s?)\s+(?=(?:processo|autos|execucao)\s+(?:n[\u00bao.]*\s*)?\d))")
_RE_DESTES_AUTOS = re.compile(r"\b(?:d?est[ea]s?\s+(?:autos|processo|execucao|feito|acao)|presentes?\s+(?:autos|processo|execucao|feito)|exequend[ao]|d[oa]\s+exequente)\b")


@dataclass
class _ItemDeRol:
    ini: int  # onde começa o que o texto diz do item, depois do número do ato
    fim: int
    ref: str = ""
    de_outro: bool = False


def _item(n: str, ini: int, fim: int) -> _ItemDeRol:
    marca = _RE_MARCA_DE_ITEM.match(n, ini, fim)
    ini = marca.end() if marca else ini
    ato = _RE_REF_ATO.search(n, ini, fim)
    if ato and not re.search(r"[a-z0-9]", n[ini:ato.start()]):
        ini = ato.end()  # "Av.06 - Proc. ...": o ato abre o item
    return _ItemDeRol(ini, fim, _ref(ato) if ato else "")


def _e_item_do_gravame(n: str, item: _ItemDeRol, plural: bool) -> bool:
    """O item do rol é mais um gravame do tipo que o rótulo anuncia?"""
    texto = n[item.ini:item.fim]
    if _RE_ITEM_ALHEIO.match(texto):
        return False
    if not re.search(r"[a-z0-9]", texto):
        return bool(item.ref) and not re.search(r"[-\u2013:]\s*$", texto)  # "Av.5, Av.6 e Av.7"; "R.3 - " abre outro gravame
    if not item.ref and _RE_CLAUSULA.search(texto):
        return False
    return bool(_RE_ITEM_DE_GRAVAME.search(texto)) or plural and bool(item.ref)


def _atos_que_abrem_item(n: str, corpo: int, fim: int) -> list[int]:
    return [m.start() for m in _RE_REF_ATO.finditer(n, corpo, fim)
            if m.start() == corpo or not _RE_ATO_POR_PREPOSICAO.search(n[max(corpo, m.start() - 14):m.start()])]


def _itens_da_linha(n: str) -> list[_ItemDeRol]:
    """Os gravames de uma linha de rol, cortados nos atos que os abrem."""
    cortes = _atos_que_abrem_item(n, 0, len(n))
    if len(cortes) < 2 or re.search(r"[a-z0-9]", n[:cortes[0]]):
        return [_item(n, 0, len(n))]
    return [_item(n, a, b) for a, b in zip(cortes, _fins_dos_itens(n, cortes, len(n)))]


def _fins_dos_itens(n: str, cortes: list[int], proxima: int) -> list[int]:
    """Onde acaba cada item. "R.3, R.4 e R.5 em favor do Banco X": o que se diz do último vale para os só citados antes dele."""
    fins = cortes[1:] + [proxima]
    for k in range(len(fins) - 2, -1, -1):
        so_cita = not re.search(r"[a-z]{2}", _RE_REF_ATO.sub(" ", n[cortes[k]:cortes[k + 1]]))
        ultimo_diz = re.search(r"[a-z]{2}", _RE_REF_ATO.sub(" ", n[cortes[k + 1]:fins[k + 1]]))
        if so_cita and ultimo_diz and ";" not in n[cortes[k]:cortes[k + 1]]:
            fins[k] = fins[k + 1]
    return fins


def _itens_do_rol(n: str, fim: int, proxima: int, plural: bool) -> tuple[int, list[_ItemDeRol]]:
    """Os demais gravames que a menção anuncia, e onde acaba o que o texto diz do primeiro.

    ``n[fim:proxima]`` é o que vem depois da palavra ("penhoras") até o gravame seguinte.
    """
    abre = _RE_ABRE_ROL.match(n, fim, proxima)
    cortes: list[int] = []
    if abre:
        corpo = abre.end()
        if _RE_MARCA_DE_ITEM.match(n, corpo, proxima):
            cortes = [m.start() for m in _RE_MARCA_DE_ITEM.finditer(n, corpo, proxima)]
        elif _RE_REF_ATO.match(n, corpo, proxima):
            cortes = _atos_que_abrem_item(n, corpo, proxima)
        else:
            cortes = [corpo] + [m.end() for m in re.compile(r";\s*(?:e\s+)?").finditer(n, corpo, proxima)
                                if re.match(r"(?:n[oa]s?\s+)?(?:proc|autos|\d{7}-)|" + _RE_ENTE_CREDOR.pattern, n[m.end():m.end() + 40])]
    if len(cortes) > 1:
        fins = _fins_dos_itens(n, cortes, proxima)
        itens = [_item(n, a, b) for a, b in zip(cortes, fins)]
        return fins[0], [i for i in itens[1:] if _e_item_do_gravame(n, i, plural)]
    elipse = _RE_A_DE_OUTRO_ATO.search(n, fim, proxima)
    propria = None if elipse else _RE_DESTES_AUTOS.search(n, fim, proxima)
    if propria:
        elipse = _RE_DEPOIS_DA_DESTES_AUTOS.search(n, propria.end(), min(proxima, propria.end() + 160))
    if elipse:
        item = _item(n, elipse.end(), proxima)
        item.de_outro = True
        return elipse.start(), [] if _RE_ITEM_ALHEIO.match(n[item.ini:item.fim]) else [item]
    primeiro = _RE_REF_ATO.search(n, fim, proxima)
    outro = _RE_OUTRO_ATO_COORDENADO.search(n, primeiro.end(), proxima) if primeiro else None
    if outro:
        item = _item(n, outro.end(), proxima)
        texto = n[item.ini:item.fim]
        if _RE_ITEM_DE_GRAVAME.search(texto) and not _RE_ITEM_ALHEIO.match(texto):
            return outro.start(), [item]
    return proxima, []


def _so_abre_rol(n: str, ini: int, fim: int) -> bool:
    """A frase é só o título do rol ("PENHORAS", "Penhoras averbadas:"), e os itens vêm nas linhas seguintes?"""
    abre = _RE_ABRE_ROL.match(n + ":", fim)
    return not re.search(r"[a-z]", n[:ini]) and bool(abre) and abre.end() >= len(n)


# -- credor com garantia, chamado pelo nome ---------------------------------- #

_RE_CREDOR_HIPOTECARIO = re.compile(r"\bcredor(?:a|es|as)?\s+hipotecari[oa]s?\b")
_RE_NOME_DEPOIS_DO_PAPEL = re.compile(r"\s*(?P<rotulo>[:\-\u2013])?[\s,(]*(?:[oa]\s+)?(?P<nome>[^,;()|:]{3,80})")
_RE_NOME_ANTES_DO_PAPEL = re.compile(
    r"(?:^|[;:,.]\s+|\b(?:o|a|e|ao?)\s+)(?P<nome>(?:" + _RE_ENTE_CREDOR.pattern + r")[^;:()|]{0,70}|"
    r"[^;:()|,]{3,60}\b(?:s[./]\s?a|ltda)\b\.?)\s*[(,]\s*(?:ora\s+|(?:na\s+(?:qualidade|condicao)\s+de|como)\s+)?$")


def _credores_hipotecarios(t: _Texto, frase: _Frase, mencoes: list, fatos: dict) -> list[_Onus]:
    """"Credor hipotecário: Banco X (R.3)": o nome do credor mostra que a hipoteca existe, e não a praxe da intimação.

    Com o ato da matrícula, vale como a hipoteca dita pelo nome; só com o nome, fica "A confirmar:".
    """
    n = frase.n
    achados: list[_Onus] = []
    if any(c == "hipoteca" for _, _, c in mencoes):
        return achados
    for m in islice(_RE_CREDOR_HIPOTECARIO.finditer(n), 12):
        depois = _RE_NOME_DEPOIS_DO_PAPEL.match(n, m.end())
        nome = depois.group("nome") if depois else ""
        if nome and not (_RE_ENTE_CREDOR.search(nome[:60]) or depois.group("rotulo") == ":" and _nome_proprio(t, frase, depois)):
            nome = ""
        if not nome:
            antes = _RE_NOME_ANTES_DO_PAPEL.search(n[max(0, m.start() - 110):m.start()])
            nome = antes.group("nome") if antes else ""
        if not nome or not _nomeia_alguem(nome) or _RE_GENERICA.search(n[:m.start()]):
            continue
        atos = list(_RE_REF_ATO.finditer(n, max(0, m.start() - 40), m.end() + 130))
        ref = _ref(atos[0]) if atos else ""
        proprio = bool(fatos.get("exequente")) and _mesmo_credor(nome, fatos["exequente"])
        achados.append(_Onus("hipoteca", (ref,) if ref else (), t.evidencia_da_frase(frase, m.start()),
                             [_marca("hipoteca")] if proprio else [], duvidoso=not ref, onde=(frase.ini + m.start(), frase.ini + m.end())))
    return achados


def _nome_proprio(t: _Texto, frase: _Frase, m: re.Match[str]) -> bool:
    """O que vem depois do rótulo está escrito como nome ("Credor hipotecário: Maria da Silva")?"""
    escrito = t.orig[frase.ini + m.start("nome"):frase.ini + m.end("nome")].strip()
    nome = re.match(_NOME, escrito)
    return bool(nome) and len(nome.group(0).split()) >= 2


# -- a menção cancelada ------------------------------------------------------ #

_RE_QUITADO = re.compile(r"\b(?:quitad|liberad|resgatad)[oa]s?\b")
_quitacao_em_duvida = _enr.quitacao_em_duvida

_RE_LIGA_AO_CANCELAMENTO = re.compile(
    r"[,(]\s*(?:(?:ja|hoje|que|foi|posteriormente|devidamente|sendo|tendo|sido|estando|encontra-se|a\s+qual|mas|porem|atualmente)\s+)*$")


def _mencao_cancelada(n: str, chave: str, anterior: int, ini: int, fim: int, proxima: int, desfazem: list[re.Match[str]]) -> bool:
    """O texto diz que este gravame foi cancelado ("cancelamento da hipoteca", "hipoteca quitada", "..., cancelada pela Av.4")?"""
    for m in desfazem:
        if m.end() <= ini:
            vao = n[m.end():ini]
            # "Av.3 cancelada, Av.4 - penhora": o cancelamento é do ato anterior; "cancelado o R.3, subsiste a penhora", também
            if (m.start() >= anterior and len(vao) <= 40 and not re.match(r"\s*[,);.|]", vao) and not _RE_ATO_QUE_FICA.search(vao)
                    and not re.search(r";|(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\s*[-\u2013:]", vao) and not _cancela_o_que_veio_antes(n, m)):
                return True
        elif fim <= m.start() < proxima:
            vao, resto = n[fim:m.start()], n[m.end():m.end() + 30]
            if _RE_CANCELAMENTO_COMO_NOME.match(m.group(0)):
                if re.fullmatch(r"\W*(?:(?:com|teve|houve)\s+)?(?:(?:o|a|seu|sua)\s+)?", vao):
                    return True
                continue
            if re.match(r"\s+(?:o|a|os|as)\s", resto):
                continue  # "penhora em favor de X, cancelada a hipoteca do R.3": o que se cancela vem depois
            if len(vao) <= 45 and not re.search(r"[,;]", vao):
                return True
            if (len(vao) <= 220 and ";" not in vao and _RE_LIGA_AO_CANCELAMENTO.search(vao) and _RE_DEPOIS_DE_CANCELADA.match(resto)
                    and not (m.group(0).startswith("extint") and not re.match(r"\s*(?:pel[oa]|conforme)\b", resto))
                    and not re.search(r"(?<![a-z0-9])(?:r|av)\s*[.\-]?\s*\d{1,3}\s*[-\u2013:]", vao)):
                return True
    return False


def _item_cancelado(texto: str) -> bool:
    """O item do rol vem com a nota de que foi cancelado ("Av.6 - Proc. Y, cancelada pela Av.9")?"""
    return any(re.search(r"[dt][oa]s?$", m.group(0)) and _RE_DEPOIS_DE_CANCELADA.match(texto, m.end())
               and not re.search(r"\s(?:penhora|hipoteca|arresto)\b[^,;(]*$", texto[:m.start()]) for m in _desfazimentos(texto))


def _quitacoes(n: str) -> list[re.Match[str]]:
    return [m for m in _RE_QUITADO.finditer(n) if not _quitacao_em_duvida(n, m)]


def _quitada_em_duvida(n: str, fim: int, proxima: int) -> bool:
    """O que o texto diz do gravame que acaba em ``fim`` é que a dívida foi quitada, sem dar o registro por cancelado?"""
    m = _RE_QUITADO.search(n, fim, min(proxima, fim + 220))
    # "não quitada", "ainda não foi quitada": aí não há dúvida, a hipoteca está de pé
    return (bool(m) and ";" not in n[fim:m.start()] and not re.search(r"\bnao\s+(?:\w+\s+){0,3}$", n[fim:m.start()])
            and _quitacao_em_duvida(n, m))


def _sem_mencoes_desfeitas(t: _Texto) -> list[_Frase]:
    """As frases sem as palavras dos gravames que a leitura deu por cancelados ou negados: o sinal não as conta."""
    desfeitas = sorted(getattr(t, "mencoes_desfeitas", ()))
    frases = [p for f in t.frases for p in _pedacos(f)]
    if not desfeitas:
        return frases
    limpas, i = [], 0
    for f in frases:
        n = f.n
        while i < len(desfeitas) and desfeitas[i][0] < f.fim:
            a, b = desfeitas[i][0] - f.ini, desfeitas[i][1] - f.ini
            if a >= 0:
                n = n[:a] + " " * (min(b, len(n)) - a) + n[b:]
            i += 1
        limpas.append(f if n is f.n else _Frase(f.ini, f.fim, n, f.em_rol))
    return limpas


def _onus_do_texto(t: _Texto, ex: Extracao) -> list[_Onus]:
    """Ônus afirmados nas frases (edital, laudo e, na falta dos atos, matrícula)."""
    achados: list[_Onus] = []
    fatos = do_documento = _do_leilao(ex)
    cancelados: set[str] = set()
    cancelamento_solto = False
    desfeitas: list[tuple[int, int]] = []  # menções canceladas ou negadas
    t.mencoes_desfeitas = desfeitas
    rol: Optional[tuple[str, bool]] = None  # tipo e número do rótulo cujos itens vêm nas linhas seguintes

    def ler_item(frase: _Frase, item: _ItemDeRol, chave: str, foco: int) -> None:
        if _item_cancelado(frase.n[item.ini:item.fim]):
            if item.ref:
                cancelados.add(item.ref)
            return
        achados.append(_onus_do_item(t, ex, frase, item, chave, do_documento, foco))

    for frase in _unidades_de_onus(t):
        mencoes = _mencoes_de_onus(frase.n)
        if rol and not mencoes:
            abre = _item(frase.n, 0, len(frase.n)).ini > 0 or re.match(r"(?:proc|autos|\d{7}-)", frase.n)
            # "Av.4 - Proc. X, Av.5 - Proc. Y": a linha traz mais de um ato
            itens = [item for item in _itens_da_linha(frase.n) if _e_item_do_gravame(frase.n, item, rol[1])] if abre else []
            for item in itens:
                ler_item(frase, item, rol[0], 0)
            if itens:
                continue
            if re.fullmatch(r"\W*(?:\d{1,2}|[a-h]|i{1,3}|iv)\W*", frase.n):
                continue  # o "1." do item, que a pontuação separou dele
        rol = None
        pergunta = _resposta_da_pergunta(t, frase) if mencoes else ""
        # "As hipotecas foram quitadas? Não.": a baixa por que se pergunta não aconteceu
        desfazem = _desfazimentos(frase.n) if _RE_DESFAZ.search(frase.n) and pergunta not in ("existe", "?") else []
        if desfazem and _enr.decisao_que_caiu(_frase_seguinte(t, frase.fim)):
            desfazem = []  # "A hipoteca do R.3 foi cancelada. A decisão foi reformada pelo Tribunal."
        if desfazem:
            cancelados |= _o_que_cancela(frase.n, desfazem).refs
        com_quitacao = desfazem + _quitacoes(frase.n) if mencoes and pergunta not in ("existe", "?") else []
        # o que governa as menções seguintes acha-se uma vez só
        praxe, verificar, generica = (m.start() if m else len(frase.n) for m in (
            _RE_ONUS_DE_PRAXE.search(frase.n), _RE_VERIFICAR.search(frase.n), _RE_GENERICA.search(frase.n)))
        # "em caso de X o leilão prossegue, e consta Y": a hipótese acaba onde a frase volta a afirmar
        volta = _enr._RE_FIM_HIPOTESE.search(frase.n, generica)
        afirma_de_novo = volta.start() if volta else len(frase.n)
        convertidos = [m.span() for m in _RE_ARRESTO_CONVERTIDO.finditer(frase.n)] if any(c == "arresto" for _, _, c in mencoes) else []
        titulo = re.match(r"[^:]{1,60}:", frase.n)
        if titulo and (_RE_REF_ATO.search(titulo.group(0)) or len(titulo.group(0).split()) > 8):
            titulo = None  # "R.5 - hipoteca em favor do banco: ..." afirma o ônus
        no_comeco = _RE_REF_ATO.match(frase.n)  # linha de rol: "Av.6 - ...", "Av.6 | 11/02/2024 | Penhora | ..."
        for i, (ini, fim, chave) in enumerate(mencoes):
            anterior = mencoes[i - 1][1] if i else 0
            proxima = mencoes[i + 1][0] if i + 1 < len(mencoes) else len(frase.n)
            onde = (frase.ini + ini, frase.ini + fim)
            if pergunta == "nao" or _RE_CAMPO_DE_ONUS_NEGADO.match(frase.n, fim):
                desfeitas.append(onde)  # "Existe hipoteca? Não.", "Outras penhoras: não há"
                continue
            if pergunta == "?":
                desfeitas.append(onde)  # o gravame fica na lista; o sinal só sai "A confirmar:"
            plural = frase.n[ini:fim].endswith("s")
            acaba, itens = _itens_do_rol(frase.n, fim, proxima, plural) if chave in _COM_MARCA else (proxima, [])
            # o rol continua depois do ponto e vírgula ou na linha seguinte
            abre_rol = chave in _COM_MARCA and i + 1 == len(mencoes) and bool(_RE_ABRE_ROL.match(frase.n, fim))
            antes = frase.n[max(anterior, ini - 40):ini]
            ref = _ref_junto(frase.n, ini, fim, acaba if itens else None)
            if not ref and chave in _COM_MARCA:
                abre = _RE_ATO_QUE_ABRE.search(frase.n[max(anterior, ini - 110):ini])
                if abre and not _RE_REF_ATO.search(abre.group("vao")) and not _RE_DESFAZ.search(abre.group("vao")):
                    ref = _ref(abre)
            # cláusula de praxe só alcança o que vem depois dela ("hipoteca, cujo credor será intimado" fica) e não
            # alcança o gravame com ato ou com número de outro processo ("credor hipotecário: Banco X, hipoteca do R.3")
            if verificar <= ini or praxe <= ini and not (
                    ref or chave in _CONSTRICOES and _numero_da_janela(frase.n[fim:acaba][:300], do_documento) in ("outro", "misto")):
                continue
            if not ref and re.match(r"(?:\s*(?:,|\be\b|\bou\b)\s*(?:[ao]s\s+|demais\s+)*[a-z]+){0,5}\s*(?:se\s+)?extingu", frase.n[fim:fim + 120]):
                continue
            if titulo and fim < titulo.end():
                # a menção está no título da cláusula: só vale se o que vem depois afirma o ônus
                resto = frase.n[titulo.end():]
                if not itens and _titulo_sem_onus(titulo.group(0), resto):
                    continue
                no_resto = _RE_REF_ATO.search(resto[:acaba - titulo.end()] if itens else resto)
                if not ref and no_resto and not _mencoes_de_onus(resto[:no_resto.start()]):
                    ref = _ref(no_resto)
            # a hipótese vem antes do cancelamento: "caso haja penhoras, serão baixadas" não cancela nada
            suposto = generica < ini < afirma_de_novo
            if not ref and (suposto or _so_em_hipotese(frase.n, ini, fim)):
                continue
            if not ref and _falta_afirmar(chave, frase.n, ini, fim):
                continue
            if chave == "arresto" and any(a <= ini < b for a, b in convertidos):
                if ref and {_ref(m) for m in _RE_REF_ATO.finditer(frase.n)} - {ref}:
                    cancelados.add(ref)  # convertido por outro ato: conta a penhora, e não o ato do arresto
                continue
            if not ref and pergunta != "existe" and _so_limpeza(frase.n, ini, fim):
                continue  # "as penhoras em outros processos serão canceladas": praxe, e não gravame afirmado
            if not ref and _RE_CANCELA_ENUMERACAO.search(frase.n[max(0, ini - 300):ini]) and (
                    desfazem or pergunta != "existe" and _RE_LIMPEZA_A_CARGO.search(frase.n[:ini])):
                cancelamento_solto = True
                desfeitas.append(onde)
                continue
            if com_quitacao and _mencao_cancelada(frase.n, chave, anterior, ini, fim, acaba, com_quitacao):
                desfeitas.append(onde)
                if ref:
                    cancelados.add(ref)
                else:
                    cancelamento_solto = True
                for item in itens:
                    if item.de_outro:  # "canceladas as penhoras das Av.4 e Av.5, subsistindo a da Av.6"
                        ler_item(frase, item, chave, ini)
                if abre_rol and frase.n[:fim].rstrip().endswith(("penhora", "penhoras", "hipotecas", "arrestos")):
                    rol = (chave, plural)  # "Penhoras: Av.5 cancelada; Av.6 ...": só o primeiro item foi cancelado
                    for item in itens:
                        ler_item(frase, item, chave, ini)
                continue
            # "consulte a Central de Indisponibilidade", a do site e a já cancelada não são gravame
            if chave == "indisponibilidade" and pergunta != "existe" and not _enr.indisponibilidade_afirmada(frase.n, ini, fim):
                continue
            if chave == "usufruto" and not ref and _enr._RE_USUFRUTO_DE_COMODIDADE.match(frase.n, ini):
                continue
            ressalvado = re.search(_RE_RESSALVA.pattern + r"[^.;:]{0,30}$", frase.n[max(0, ini - 60):ini])
            negado = pergunta != "existe" and not _enr.negacao_da_baixa(frase.n, ini)
            if not ressalvado and negado and (_enr._negado(frase.n, ini, 70, lista=True) or suposto
                                   or _enr.nada_consta(frase.n, ini, fim)
                                   or re.search(r"\bsem\s*$|\blivres?\s+de\b[^.;:]{0,60}$", antes)):
                continue
            if chave in _COM_MARCA and not ref and not itens and _so_abre_rol(frase.n, ini, fim):
                rol = (chave, plural)
            if not ref and no_comeco and len(mencoes) == 1:
                ref = _ref(no_comeco)  # "Av.6  nº ...  Credor  Penhora": o ato da linha é o do gravame
            janela = frase.n[fim:acaba]
            dono = _Dono()
            if chave in _COM_MARCA:
                fatos = _sem_circulo(do_documento, ex, frase.ini + ini, frase.ini + proxima)

                def outra_propria(chave: str = chave, ini: int = ini, fatos: dict = fatos) -> bool:
                    # a mesma frase distingue a constrição do próprio processo
                    return any(c == chave and a != ini and _e_deste_processo(
                        frase.n[b:mencoes[j + 1][0] if j + 1 < len(mencoes) else len(frase.n)], c, fatos)
                        for j, (a, b, c) in enumerate(mencoes))
                dono = _dono_do_gravame(
                    chave, janela, frase.n[max(0, ini - 220):ini] if i == 0 else None, fatos,
                    em_rol=bool(no_comeco or frase.em_rol or _RE_ROTULO_DE_ONUS.search(frase.n[:ini])),
                    mais_um=bool(_RE_MAIS_UM_GRAVAME.search(frase.n[max(anterior, ini - 40):ini])), outra_propria=outra_propria)
                seguinte = mencoes[i + 1] if i + 1 < len(mencoes) else None
                if (chave in _CONSTRICOES and not dono.marca and not dono.de_outro and seguinte and seguinte[2] == chave
                        and _RE_COMPARA.search(frase.n[max(fim, proxima - 90):proxima])
                        and _e_deste_processo(frase.n[seguinte[1]:mencoes[i + 2][0] if i + 2 < len(mencoes) else len(frase.n)], chave, fatos)):
                    dono.de_outro = True  # "consta penhora em grau anterior à penhora realizada nestes autos"
            onus = _Onus(chave, (ref,) if ref else (), t.evidencia_da_frase(frase, ini), [dono.marca] if dono.marca else [],
                         pelo_numero=dono.pelo_numero, de_outro=dono.de_outro, outro_processo=dono.outro_processo,
                         duvidoso=pergunta == "?" or chave in _COM_MARCA and _quitada_em_duvida(frase.n, fim, acaba) or chave == "indisponibilidade" and _enr.indisponivel_sem_dizer_por_que(frase.n, ini, fim),
                         onde=onde)
            if pergunta == "existe" and re.match(r"\s+de\s+(?:terceir|outr)", frase.n[fim:fim + 20]):
                onus.de_outro = True  # "O imóvel está livre de penhoras de terceiros? Não, há a da Av.6"
            achados.append(onus)
            for item in itens:
                ler_item(frase, item, chave, ini)
            if abre_rol:
                rol = (chave, plural)
            if not itens and plural:
                for outro in _atos_em_lista(frase.n[fim:proxima]):
                    if outro != ref:
                        achados.append(_Onus(chave, (outro,), onus.evidencia, list(onus.detalhes), pelo_numero=onus.pelo_numero,
                                             de_outro=onus.de_outro, outro_processo=onus.outro_processo, duvidoso=onus.duvidoso, onde=onde))
        if "hipotecari" in frase.n:
            achados += _credores_hipotecarios(t, frase, mencoes, do_documento)
        for m in islice(_RE_PENHORADO.finditer(frase.n), 60):
            if not _RE_PODE_SER_DE_OUTRO.search(frase.n, max(0, m.start() - 240), m.end() + 320):
                continue  # "imóvel penhorado" sem nada que o dê a outro credor: não vale o custo da conferência
            outro = _penhorado_por_outro(t, ex, frase, m, mencoes, do_documento)
            if outro:
                achados.append(outro)
    _tirar_marca_repetida(achados)
    if cancelamento_solto:
        ex.avisar("O documento menciona cancelamento de ônus sem indicar o ato; confira quais continuam em vigor.")
    desfeitas += [o.onde for o in achados if o.refs and o.refs[0] in cancelados and o.onde[0] >= 0]
    return [o for o in achados if not (o.refs and o.refs[0] in cancelados)]


def _onus_do_item(t: _Texto, ex: Extracao, frase: _Frase, item: _ItemDeRol, chave: str, fatos: dict, foco: int) -> _Onus:
    """O gravame de um item do rol ("Penhoras: ...; Av.06 - Proc. Y"), lido pelo que o próprio item diz."""
    fatos = _sem_circulo(fatos, ex, frase.ini + item.ini, frase.ini + item.fim)
    texto = re.sub(r"^[\s:,.\-\u2013]+", " ", frase.n[item.ini:item.fim])
    dono = _dono_do_gravame(chave, texto, None, fatos, em_rol=True)
    onde = frase.ini + min(item.ini, len(frase.n) - 1) if foco or item.ini else None
    return _Onus(chave, (item.ref,) if item.ref else (), t.evidencia(frase.ini, frase.fim, onde),
                 [dono.marca] if dono.marca else [], pelo_numero=dono.pelo_numero,
                 de_outro=dono.de_outro or item.de_outro and not dono.marca, outro_processo=dono.outro_processo)


def _tirar_marca_repetida(onus: list[_Onus]) -> None:
    """Duas penhoras em atos diferentes, ambas "a deste processo" só pelo texto: sinal de leitura errada."""
    for chave in _CONSTRICOES:
        # a constrição do exequente pelo nome ("em favor do exequente") pode repetir: é o mesmo credor
        marcadas = [o for o in onus if o.chave == chave and o.refs and _DESTE_PROCESSO[0] in o.detalhes]
        if len({o.refs for o in marcadas}) > 1:
            for o in marcadas:
                if not o.pelo_numero:
                    o.detalhes = [d for d in o.detalhes if d != _DESTE_PROCESSO[0]]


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


# "o imóvel desta matrícula foi penhorado": o ato diz a constrição pelo verbo
_RE_PENHORA_PELO_VERBO = re.compile(r"\b(?:foi|foram|fica|ficam|ficou|ficaram)\s+penhorad[oa]s?\b|\bpenhorou-se\b|\bpenhora-se\b")
# atos que transmitem o imóvel e só contam a história da penhora
_RE_ATO_DE_TRANSMISSAO = re.compile(
    r"\b(?:arrematac|adjudicac|carta\s+de|venda\b|compra\b|doac|partilha|formal\s+de|usucapiao|desapropriac|permuta|dacao|"
    r"heranca|inventario|incorporac|integralizac)")


def _tipos_no_ato(n: str) -> list[tuple[int, str]]:
    achados = []
    for chave, _, padrao in _TIPOS_DE_ONUS:
        for m in re.finditer(padrao, n):
            if not _enr._negado(n, m.start(), 70, lista=True):
                achados.append((m.start(), chave))
                break
    if not any(c in _CONSTRICOES for _, c in achados) and not _RE_ATO_DE_TRANSMISSAO.search(n[:160]):
        verbo = next((m for m in islice(_RE_PENHORA_PELO_VERBO.finditer(n), 4) if not _enr._negado(n, m.start(), 70, lista=True)), None)
        if verbo:
            achados.append((verbo.start(), "penhora"))
    return sorted(achados)


# "INDISPONIBILIDADE E PENHORA": o título do ato traz dois gravames
_RE_ENTRE_DOIS_TIPOS = re.compile(r"[\s\w]{0,24}?\s*(?:,|\be)\s*(?:(?:d[eoa]|a|o)\s+)?")


def _tipo_principal(n: str, tipos: list[tuple[int, str]]) -> tuple[int, str, list[str]]:
    """Posição e tipo do gravame que o ato constitui, e os tipos que entram na lista de ônus.

    A penhora dos direitos do devedor fiduciante é uma penhora, e não a alienação fiduciária que o ato só cita. No
    título com dois gravames ("INDISPONIBILIDADE E PENHORA"), os dois entram, e a constrição é a que tem credor e
    processo.
    """
    posicao, chave = tipos[0]
    constricao = next(((p, c) for p, c in tipos[1:] if c in _CONSTRICOES), None)
    if constricao and chave not in _CONSTRICOES:
        if chave == "alienacao_fiduciaria" and re.search(r"\bdireitos\b[^.;]{0,80}$", n[:posicao]):
            return constricao[0], constricao[1], [constricao[1]]
        padrao = next(p for c, _, p in _TIPOS_DE_ONUS if c == chave)
        fim = re.compile(padrao).match(n, posicao)
        if fim and constricao == tipos[1] and _RE_ENTRE_DOIS_TIPOS.fullmatch(n, fim.end(), constricao[0]):
            return constricao[0], constricao[1], [constricao[1], chave]
    return posicao, chave, [chave]


_FECHO_FORTE = (r"certifico|o\s+referido\s+e\s+verdade|nada\s+mais\s+(?:consta|havendo|ha)|era\s+o\s+que\s+(?:se\s+)?continha|"
                r"pedido\s+de\s+certidao|certidao\s+(?:expedida|emitida|extraida|lavrada)")
# as custas também fecham o ato, mas podem vir no meio dele ("Emolumentos: ... Exequente: Banco X")
_FECHO_FRACO = r"emolumentos|selo\s+digital"
_RE_FECHO_FRACO = re.compile(rf"\b(?:{_FECHO_FRACO})\b")
_RE_FECHO_FORTE = re.compile(rf"\b(?:{_FECHO_FORTE})\b")
# "conforme certidão expedida em 10/03/2024 pela 3ª Vara", "FORMA DO TÍTULO: certidão expedida ...": a certidão do juízo
# é o título do ato, e não o fecho da certidão do cartório
_RE_CERTIDAO_E_O_TITULO = re.compile(
    r"(?:\b(?:conforme|consoante|segundo|por|pel[ao]s?|d[aeo]s?|a|na|com|em|mediante|apresentad[ao]|foi|fica)|:)\s+$")
_RE_CERTIDAO_DO_JUIZO = re.compile(
    r"[^;]{0,140}?\b(?:varas?|juizo|escriva[o]?|oficio\s+(?:civel|judicial|do\s+juizo)|exequente|credor[a]?|movid[oa]s?|n?[oa]s\s+autos|dos\s+autos|"
    r"processo|execucao)\b")
_RE_CERTIDAO_PARA_O_PEDIDO = re.compile(r"[^;]{0,140}?\b(?:para\s+(?:instru|fins|os\s+fins|junt|uso|ser)|a\s+pedido|solicitad|requerid[oa]\s+por)")


def _fecho_da_certidao(n: str, pos: int) -> int:
    """Onde começa, depois de ``pos``, o fecho da certidão do cartório; o fim do texto quando não há."""
    for m in _RE_FECHO_FORTE.finditer(n, pos):
        if m.group(0).startswith("certidao") and (
                _RE_CERTIDAO_E_O_TITULO.search(n[max(0, m.start() - 20):m.start()])
                or _RE_CERTIDAO_DO_JUIZO.match(n, m.end()) and not _RE_CERTIDAO_PARA_O_PEDIDO.match(n, m.end())):
            continue
        return m.start()
    return len(n)


_RE_REFORCO_DE_ATO = re.compile(r"\b(?:ampliac|retificac|reforc|complement|aditament|extens)\w+")
# o ato que só mexe num gravame já lido: aditivo, retificação, prorrogação, depositário, cessão do crédito
_RE_ALTERA_O_GRAVAME = re.compile(
    r"\b(?:aditiv|aditad|aditament|re-?ratific|ratific|retific|prorrog|alterad|alterac|substituic|substituid|nomeac|nomead|cessao|cessionari|"
    r"cedeu|cedid|cedente|sub-?rog|transferenc|transferid|reavaliac|renovac|endoss|mantid|mantem|permanec|indefer|negad|rejeit)\w*")
_RE_CEDE_O_CREDITO = re.compile(
    r"\b(?:cessao|cessionari[oa]|cedeu|cedid[oa]s?|cedente|endoss\w+|sub-?rog\w+|transferi\w+\s+o\s+credito|transferencia\s+d[oae]\s+(?:credito|credor|titularidade|penhora|hipoteca|garantia|arresto)|"
    r"credito\s+[^.;]{0,60}?\btransferid|(?:substituicao|alteracao|mudanca|troca|sucessao)\s+d[aoe]\s+(?:credor|exequente|polo\s+ativo|titular))\w*")
# quem recebe o crédito: "para Banco X", "ao Banco X", "cessionário: Banco X", "por Banco X", ou "Banco X sub-rogou-se"
_RE_RECEBE_ANTES = re.compile(
    r"\b(?:para|aos?|as?|por|pel[oa]|cessionari[oa]|novo\s+credor|nova\s+credora|em\s+favor\s+d[oae]|endossatari[oa]|(?:passa|passou|passando)\s+a\s+ser)\s*:?\s*(?:[oa]\s+)?$")
_RE_RECEBE_DEPOIS = re.compile(r"(?:\s*s\.\s?a\.)?[^.;]{0,40}?\b(?:sub-?rog|assum|adquir|passa\s+a\s+ser|passou\s+a\s+ser|na\s+qualidade\s+de\s+cessionari|cessionari)")
_RE_CEDENTE_ANTES = re.compile(r"\b(?:cedentes?|cedid[oa]s?\s+pel[oa]|transferid[oa]s?\s+pel[oa])\s*:?\s*(?:[oa]\s+)?$")
_RE_CEDE_DEPOIS = re.compile(r"(?:\s*s\.\s?a\.)?[^.;]{0,60}?\b(?:cedeu|cedente|cede\b|transferiu|endossou|por\b|para\b)")
# quem passa a ter a garantia, no aditivo: "garantir também dívida com a Cooperativa X", "em favor do novo credor Banco Y"
_RE_MAIS_UM_CREDOR = re.compile(
    r"\b(?:tambem|novo\s+credor|nova\s+credora|(?:divida|debito|credito|obrigac\w+|garantia|contrato|emprestimo|cedula)\w*(?:\s+(?!com\b|junto\b|d[aeo]\b|em\b)\w+){0,4}\s+"
    r"(?:com|junto\s+a[o]?|d[aeo]|em\s+favor\s+d[aeo]))\b(?=(?P<trecho>[^.;]{0,160}))")
_RE_RESTABELECE = re.compile(
    _enr._RE_VOLTOU_A_VALER.pattern + r"|\b(?:cancelamento|revogacao|desconstituicao|anulacao|cassacao)\s+d[eo]\s+(?:cancelamento|levantamento)\b|"
    r"\b(?:sem\s+efeito|revogad[oa]|reformad[oa]|cassad[oa]|anulad[oa]|insubsistente)\b[^.;]{0,80}?\b(?:cancelamento|levantamento|desconstituicao|(?:que|qual)\s+(?:\w+\s+){0,2}?"
    r"(?:cancel|levant|desconstitu|torn\w+\s+sem\s+efeito|declar\w+\s+insubsist)\w*)")
# o título do ato que averba uma ação contra o dono, sem as fórmulas de "averbação premonitória"
_RE_ACAO_NO_TITULO = re.compile(
    r"[\s\W]*(?:em\s+\d[\d/.\s]*(?:de\s+[a-z]+\s+de\s+\d{4})?\W*)?(?:(?:averbac(?:ao|oes)|averba-se|noticia|anotacao|registro|"
    r"ajuizamento|citacao|existencia)\s+(?:(?:d[aeo]s?|em|que|a|o)\s+)*)?(?P<acao>"
    r"(?:acao\s+de\s+)?execuc(?:ao|oes)\b(?!\s+d[aeo]s?\s+(?!titulo|sentenca|alimento|honorari|divida|credito|debito|cedula|contrato|quantia|cobranca|custas|multa|nota|cheque|duplicata|"
    r"confissao|acordo|aluguel|alugueis|taxa|tributo|despesa|cota))|cumprimento\s+de\s+sentenca|"
    r"acao\s+(?:judicial|reipersecutoria|real|pauliana|revocatoria|monitoria|reivindicatoria|civil\s+publica|de\s+cobranca|de\s+improbidade|"
    r"anulatoria|declaratoria|cautelar)(?:\s+(?:e|ou)\s+(?:pessoal\s+)?reipersecutoria)?)")
_RE_ACAO_PELO_VERBO = re.compile(
    r"\b(?:averba-se|averbo|procede-se)\b[^.;]{0,80}?\b(?:tramita|corre|foi\s+(?:distribuid|ajuizad|propost)|existe)\w*\b[^.;]{0,90}?"
    r"\b(?P<acao>(?:acao\s+de\s+)?execucao|cumprimento\s+de\s+sentenca|acao\s+(?:reipersecutoria|real|pauliana))\b")
# "AÇÃO JUDICIAL. Em cumprimento à sentença da ação de retificação de área, averba-se a nova descrição": não há cobrança
_RE_ACAO_JA_CUMPRIDA = re.compile(
    r"\bem\s+cumprimento\s+[^.;]{0,60}?\b(?:retificac|usucap|demarcac|divis|desmembr|partilha|inventari|divorci|registro\s+publico)\w*")
_RE_ACAO_DE_COBRANCA = re.compile(r"execuc|cumprimento|cobranca|monitoria")


def _acao_no_ato(n: str) -> Optional[tuple[int, str]]:
    """Posição e nome da ação que o ato averba ("EXECUÇÃO DE TÍTULO EXTRAJUDICIAL nº ...", "AÇÃO REIPERSECUTÓRIA")."""
    if _RE_ACAO_JA_CUMPRIDA.search(n[:260]):
        return None
    m = _RE_ACAO_NO_TITULO.match(n)
    # "AÇÃO ANULATÓRIA de doação": o que se anula é a transmissão, e o ato não transmite nada
    if not (m and re.match(r"acao\s+(?!judicial|real|de\b)", m.group("acao"))) and _RE_ATO_DE_TRANSMISSAO.search(n[:160]):
        return None
    m = m or _RE_ACAO_PELO_VERBO.search(n[:400])
    return (m.start("acao"), m.group("acao")) if m else None


def _segue_outro_gravame(ato: _Ato, tipos: list[tuple[int, str]], ativos: list[_Onus], fatos: dict) -> bool:
    """O ato só altera um gravame já lido (aditivo, retificação, prorrogação, depositário, cessão do crédito)?

    Não é gravame novo: fica o que ele altera, com o credor que já tinha. Vale quando o ato cita o gravame em vigor e
    não traz número de outro processo nem outro credor. A cessão muda o credor: a do crédito de outro ao exequente
    do leilão, e a do exequente a outro, deixam o gravame "A confirmar:".
    """
    altera = _RE_ALTERA_O_GRAVAME.search(ato.n[:220])
    if not altera or tipos and tipos[0][0] < altera.start() and not re.match(r"[^.;]{0,30}$", ato.n[tipos[0][0]:altera.start()]):
        return False
    if re.search(r"\bnov[ao]s?\s+(?:hipoteca|penhora|arresto|gravame|onus)", ato.n):
        return False  # o ato altera um e cria outro: vale o que ele cria
    chaves = {c for _, c in tipos}
    citados = {ref for _, _, ref in _atos_citados(ato.n)} - {ato.ref}
    alvos = [o for o in ativos if o.refs[0] in citados and _mesmo_tipo(o.chave, chaves)]
    if not alvos:
        do_tipo = [o for o in ativos if chaves and o.chave in chaves]
        # sem ato citado, só o pedido negado e o gravame único do tipo dispensam a dúvida
        if citados or len(do_tipo) != 1 or not re.match(r"indefer|negad|rejeit|mantid|permanec", altera.group(0)):
            return False
        alvos = do_tipo
    exequente = fatos.get("exequente") or ""
    if _RE_CEDE_O_CREDITO.search(ato.n):
        do_exequente = _cede_ou_recebe(ato.n, exequente)
        for alvo in alvos:
            if do_exequente == "recebe" and not alvo.deste_processo():
                alvo.duvidoso = True
            elif do_exequente != "recebe" and alvo.deste_processo():
                _passa_a_outro(alvo, ato.ref)
        return True
    corpo = ato.n[:_fecho_da_certidao(ato.n, 0)]
    if _numero_que_decide(corpo, fatos) == "outro" and any(o.processo not in {n for _, _, n in _numeros_cnj(corpo)} for o in alvos):
        if tipos:
            return False
        # "RETIFICAÇÃO da Av.5: o processo correto é ...": o ato não diz gravame novo, mas o que ele altera mudou de processo
        for alvo in alvos:
            if alvo.deste_processo():
                _passa_a_outro(alvo, ato.ref)
        return True
    mais_um = _RE_MAIS_UM_CREDOR.search(corpo)
    if mais_um and any(o.deste_processo() for o in alvos) and _ha_outro_credor(mais_um.group("trecho"), exequente):
        for alvo in alvos:
            _passa_a_outro(alvo, ato.ref)
        return True
    return _quem_e_o_credor(corpo, exequente) != "outro" or not any(o.deste_processo() for o in alvos)


def _passa_a_outro(onus: _Onus, ref: str) -> None:
    """O gravame do exequente que o ato ``ref`` passa, no todo ou em parte, a outro credor: fica "A confirmar:"."""
    onus.detalhes = [d for d in onus.detalhes if d not in _DESTE_PROCESSO] + [f"credor alterado pela {ref}"]
    onus.de_outro = onus.duvidoso = True
    onus.pelo_numero = False


def _ha_outro_credor(trecho: str, exequente: str) -> bool:
    m = _RE_ENTE_CREDOR.search(trecho)
    return bool(m) and (not exequente or _compara_credor(trecho[m.start():], exequente) != "mesmo")


def _cede_ou_recebe(n: str, exequente: str) -> str:
    """Na cessão do crédito, o exequente do leilão é quem "cede", quem "recebe" ou não aparece (vazio)?"""
    if not exequente:
        return ""
    for nome in (exequente, *_membros_do_exequente(exequente)):
        formas = _formas_do_nome(nome)
        if not formas:
            continue
        procurado = r"\b" + r"\W+(?:d[eoa]s?\W+)?".join(map(re.escape, formas[0])) + r"\b"
        for m in islice(re.finditer(procurado, n), 4):
            if _compara_credor(n[m.start():m.start() + 120], exequente) != "mesmo":
                continue
            antes = n[max(0, m.start() - 40):m.start()]
            if _RE_CEDENTE_ANTES.search(antes):
                return "cede"
            if _RE_RECEBE_ANTES.search(antes) or _RE_RECEBE_DEPOIS.match(n, m.end()):
                return "recebe"
            if _RE_CEDE_DEPOIS.match(n, m.end()):
                return "cede"
    return ""


def _alvos_do_cancelamento(ato: _Ato, desfazem: list[re.Match[str]], ativos: list[_Onus]) -> tuple[list[_Onus], bool]:
    """Os gravames em vigor que o ato cancela, e se ficou cancelamento sem ligação com um deles.

    Decide o ato citado; sem ele, o número do processo, o credor nomeado e, por fim, o tipo, quando só há um. Na
    dúvida nada sai da lista: o gravame em vigor que some é o erro mais caro.
    """
    cancela = _o_que_cancela(ato.n, desfazem)
    refs = (cancela.refs - {ato.ref}) or (_atos_das_outras_oracoes(ato.n) - {ato.ref})
    if refs:
        alvos = [o for o in ativos if o.refs[0] in refs and _mesmo_tipo(o.chave, cancela.chaves)]
        # o ato cancelado pode ser outro, que não está entre os ônus em vigor: nada sai da lista
        return alvos, not alvos and any(_mesmo_tipo(o.chave, cancela.chaves) for o in ativos)
    if not cancela.chaves:
        return [], True
    alvos, solto = [], False
    numeros = {n for _, _, n in _numeros_cnj(ato.n[:_fecho_da_certidao(ato.n, 0)])}
    credores = _credores_do_ato(ato.n)
    for chave in cancela.chaves:
        do_tipo = [o for o in ativos if o.chave == chave]
        pelo_numero = [o for o in do_tipo if o.processo and o.processo in numeros]
        pelo_credor = [o for o in do_tipo if o.credor and any(_mesmo_credor(c, o.credor) for c in credores)]
        if pelo_numero:
            alvos += pelo_numero
        elif len(do_tipo) == 1 and not (numeros and do_tipo[0].processo):
            alvos += do_tipo
        elif len(pelo_credor) == 1 and not (numeros and pelo_credor[0].processo):
            alvos += pelo_credor
        elif do_tipo:
            solto = True
    return alvos, solto


def _e_cancelamento(n: str, tipos: list[tuple[int, str]], desfazem: list[re.Match[str]]) -> bool:
    """O ato é de cancelamento? "Hipoteca ... para quitação da dívida" constitui, não cancela."""
    if not desfazem or desfazem[0].start() >= 160:
        return False
    return (not tipos or desfazem[0].start() < tipos[0][0]
            or any(re.fullmatch(r"(?:[^.;]|(?<=\bav)\.|(?<=\br)\.|\.(?=\d)){0,60}?", n[tipos[0][0]:m.start()]) for m in desfazem[:3]))


def _so_fala_de_ato_em_vigor(ato: _Ato, ativos: list[_Onus]) -> bool:
    """O ato que fala em cancelar, sem cancelar, só menciona gravames que já estão na lista?"""
    if not _RE_DESFAZ.search(ato.n):
        return False
    mencoes = _mencoes_de_onus(ato.n[:_fecho_da_certidao(ato.n, 0)])
    em_vigor = {o.refs[0] for o in ativos}
    return bool(mencoes) and all(
        any(ref in em_vigor for _, _, ref in _atos_citados(re.split(r"[;,]", ato.n[fim:fim + 60], maxsplit=1)[0])) for _, fim, _ in mencoes)


_DUVIDA_DO_CANCELAMENTO = {
    "caiu": "por decisão que caiu depois", "provisorio": "provisório", "recurso": "sujeito a recurso", "parcial": "parcial", "fracao": "parcial"}


def _cancela_a_mesma_fracao(ato: _Ato, ativos: list[_Onus]) -> bool:
    """O cancelamento fala da mesma parte ideal sobre a qual o ato citado constituiu o gravame?"""
    refs = {ref for _, _, ref in _atos_citados(ato.n)}
    partes = {f"sobre parte ideal de {_pct(p)}" for p in _percentuais_de_fracao(ato.n)}
    alvos = [o for o in ativos if o.refs[0] in refs]
    return bool(alvos) and all(partes & set(o.detalhes) for o in alvos)


def _onus_da_matricula(t: _Texto, ex: Extracao, atos: list[_Ato]) -> list[_Onus]:
    """Ônus em vigor: os atos que os criam menos os que os cancelam."""
    ativos: list[_Onus] = []
    desfeitos: list[_Onus] = []
    nao_vinculado = False
    fatos = _do_leilao(ex)
    exequente = fatos.get("exequente") or ""
    proprios = _processos_de(fatos)
    for ato in atos:
        cabeca = ato.n[:160]
        tipos = _tipos_no_ato(ato.n)
        if _RE_RESTABELECE.search(cabeca):
            # o cancelamento foi desfeito: volta o gravame que ele tinha tirado
            citados = {ref for _, _, ref in _atos_citados(ato.n)}
            voltam = [o for o in desfeitos if o.refs[0] in citados or o.desfeito_por in citados]
            ativos += voltam
            desfeitos = [o for o in desfeitos if o not in voltam]
            if voltam or any(o.refs[0] in citados for o in ativos):
                continue
        desfazem = [] if _RE_ATO_DE_PEDIDO_NEGADO.search(ato.n) else _desfazimentos(ato.n)
        duvidas = {d for m in _RE_DESFAZ.finditer(ato.n[:_fecho_da_certidao(ato.n, 0)]) if _enr._diz_que_desfaz(ato.n, m)
                   for d in [_enr.duvida_do_cancelamento(ato.n, m)] if d}
        if duvidas == {"fracao"} and _cancela_a_mesma_fracao(ato, ativos):
            # "cancelada a penhora da Av.5 sobre a parte ideal de 50%": a penhora era só dessa parte, e acabou inteira
            desfazem, duvidas = [m for m in _RE_DESFAZ.finditer(ato.n) if _enr._diz_que_desfaz(ato.n, m)], set()
        if duvidas and any(ref in {o.refs[0] for o in ativos} for _, _, ref in _atos_citados(ato.n)):
            ex.avisar(f"A matrícula traz cancelamento {_DUVIDA_DO_CANCELAMENTO[min(duvidas)]} ({ato.ref}); o ônus foi mantido na lista.")
            continue
        if not desfazem and _so_fala_de_ato_em_vigor(ato, ativos):
            continue  # "embargos para desconstituição da penhora da Av.5": a penhora fica, e o ato não traz outra
        if _e_cancelamento(ato.n, tipos, desfazem):
            if re.search(r"\bparcial", cabeca):
                ex.avisar(f"A matrícula traz cancelamento parcial ({ato.ref}); o ônus foi mantido na lista.")
                continue
            do_ato = _o_que_cancela(ato.n, desfazem).refs
            voltam = [o for o in desfeitos if o.desfeito_por in do_ato and o.refs[0] not in do_ato]
            if voltam:
                # "Av.7 - cancelamento da Av.6", que tinha cancelado a penhora da Av.5: a penhora volta
                ativos += voltam
                desfeitos = [o for o in desfeitos if o not in voltam]
                continue
            alvos, solto = _alvos_do_cancelamento(ato, desfazem, ativos)
            nao_vinculado = nao_vinculado or solto
            for alvo in alvos:
                if alvo in ativos:
                    ativos.remove(alvo)
                    alvo.desfeito_por = ato.ref
                    desfeitos.append(alvo)
            continue
        fim_ev = min(ato.fim, ato.ini + 4000)
        if re.search(r"\bconsolidacao\s+da\s+propriedade\b|\bconsolidad[ao]\s+a\s+propriedade\b", cabeca):
            for o in ativos:
                if o.chave == "alienacao_fiduciaria":
                    o.detalhes.append(f"propriedade consolidada no credor pela {ato.ref}")
                    o.evidencia = t.evidencia(ato.ini, fim_ev, ato.ini)
            continue
        if _segue_outro_gravame(ato, tipos, ativos, fatos):
            continue
        if _RE_ARRESTO_CONVERTIDO.search(ato.n) and any(c == "penhora" for _, c in tipos):
            # a conversão substitui o arresto anterior pela penhora do mesmo credor
            tipos = [(p, c) for p, c in tipos if c != "arresto"]
            refs = {_ref(m) for m in _RE_REF_ATO.finditer(ato.n)}
            arrestos = [o for o in ativos if o.chave == "arresto"]
            for o in [o for o in arrestos if o.refs[0] in refs] or (arrestos if len(arrestos) == 1 else []):
                ativos.remove(o)
        acao = None if tipos else _acao_no_ato(ato.n)
        if acao:
            tipos = [(acao[0], "acao_averbada")]
        if not tipos:
            continue
        posicao, chave, chaves = _tipo_principal(ato.n, tipos)
        if "usufruto" not in chaves and re.search(r"\b(?:reserva\w*|institui\w+)\s+(?:de\s+|do\s+|o\s+)?usufruto\b", ato.n):
            chaves.append("usufruto")
        detalhes = []
        numeros = _numeros_cnj(ato.n)
        if chave in _CONSTRICOES + ("indisponibilidade",) and numeros:
            detalhes.append(f"processo {numeros[0][2]}")
        if chave in _CONSTRICOES:
            fracao = _percentuais_de_fracao(ato.n)
            if len(fracao) == 1:
                detalhes.append(f"sobre parte ideal de {_pct(next(iter(fracao)))}")
        # a certidão não diz qual é o gravame do leilão, mas cada constrição cita o processo e o credor dela: com o
        # número e o exequente do leilão conhecidos (pelo anúncio ou pelo edital), eles decidem. O último ato vai até
        # o fim do documento: o fecho da certidão não é dele
        inteiro = ato.n[:min(posicao + 4000, _fecho_da_certidao(ato.n, posicao))]
        custas = _RE_FECHO_FRACO.search(inteiro, posicao)
        do_ato = inteiro[:custas.start()] if custas else inteiro
        depois_das_custas = inteiro[custas.start():] if custas else ""
        com_marca = chave in _COM_MARCA
        quem = _quem_e_o_credor(do_ato, exequente) if com_marca else ""
        if com_marca and not quem and custas:
            # depois das custas e antes do fecho da certidão, só vale o nome que vem com o papel de credor
            quem = _quem_e_o_credor(depois_das_custas, exequente, so_papel=True)
        decide = _numero_que_decide(do_ato, fatos) if com_marca and proprios else ""
        if com_marca and proprios and not decide and custas:
            decide = _numero_que_decide(depois_das_custas, fatos)
            if decide == "proprio" and quem not in ("", "mesmo"):
                decide = ""  # o número do leilão pode ser o de quem pediu a certidão
        pelo_numero = de_outro = outro_processo = False
        if decide == "proprio":
            detalhes.append(_marca(chave))
            pelo_numero = True
        elif quem == "mesmo":
            # o mesmo credor com outro número pode ser o processo de origem, o cumprimento ou outra execução dele:
            # não há outro credor a considerar
            detalhes.append(_marca_do_exequente(chave))
        elif com_marca and not ex.reconhecido and not numeros and _e_deste_processo(ato.n[posicao:], chave, fatos):
            # a cópia de edital que lista os atos diz qual é o gravame do próprio processo; a certidão não diz:
            # nela, cada penhora nomeia o exequente da sua ação
            detalhes.append(_marca(chave))
        elif chave == "hipoteca" or not com_marca:
            pass  # a hipoteca só é a do exequente pelo nome do credor
        elif decide == "outro":
            de_outro = outro_processo = True
        elif decide == "duvidoso" or quem in ("parecido", "outro"):
            de_outro = True
        elif chave in _CONSTRICOES and decide != "parente":
            # sem número de processo e sem credor, fica o que o ato diz do juízo: o ramo e a vara
            if _de_outro_ramo(do_ato[posicao:], fatos, solto=True) or _de_outro_ramo(depois_das_custas, fatos, solto=True):
                de_outro = outro_processo = True
            elif _juizo_diferente(do_ato, fatos) or _juizo_diferente(depois_das_custas, fatos):
                de_outro = True
            elif _RE_REFORCO_DE_ATO.search(do_ato[:posicao + 200]):
                # "ampliação da penhora da Av.5": o ato segue o gravame que ele altera
                citados = {ref for _, _, ref in _atos_citados(do_ato)} - {ato.ref}
                origem = next((o for o in ativos if o.chave == chave and o.refs[0] in citados and o.deste_processo()), None)
                if origem:
                    detalhes += [d for d in origem.detalhes if d in _DESTE_PROCESSO]
                    pelo_numero = origem.pelo_numero
        # a ação real não é cobrança de outro credor, e o crédito que o próprio ato diz cedido ao exequente é o dele
        duvidoso = bool(acao and not _RE_ACAO_DE_COBRANCA.search(ato.n[:400])
                        or com_marca and _RE_CEDE_O_CREDITO.search(do_ato) and _cede_ou_recebe(do_ato, exequente) == "recebe")
        inicio = ato.ini + len(t.n[ato.ini:ato.fim]) - len(ato.n)
        do_gravame = _numeros_do_gravame(inteiro, fatos)
        # "HIPOTECA em favor de X": lido a partir da palavra, o nome é o do credor da própria garantia
        credor = _credor_do_ato(inteiro) or _credor_do_ato(re.sub(r"^[a-z]+", "", inteiro[posicao:]))
        for c in chaves:
            principal = c == chave
            ativos.append(_Onus(c, (ato.ref,), t.evidencia(ato.ini, fim_ev, inicio + posicao),
                                list(detalhes) if principal else [d for d in detalhes if d not in _DESTE_PROCESSO],
                                pelo_numero=pelo_numero and principal, de_outro=de_outro and principal,
                                outro_processo=outro_processo and principal, duvidoso=duvidoso and principal,
                                processo=do_gravame[0][2] if do_gravame else "", credor=credor))
    if nao_vinculado:
        ex.avisar("Há cancelamento na matrícula que não foi possível ligar a um ato; os ônus foram mantidos na lista.")
    _tirar_marca_repetida(ativos)
    return ativos


def _registrar_onus(ex: Extracao, onus: list[_Onus]) -> None:
    com_ato = {o.chave for o in onus if o.refs}
    vistos: dict[tuple, _Onus] = {}
    for o in onus:
        if not o.refs and o.chave in com_ato and not o.de_outro:
            continue  # menção genérica a um ônus já identificado pelo ato; a que o texto dá a outro credor fica
        atual = vistos.setdefault((o.chave, o.refs, o.de_outro and not o.refs), o)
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
# mais de uma penhora afirmada sobre o imóvel: "pesam duas penhoras", "constam penhoras sobre o imóvel"
_RE_PENHORAS_AFIRMADAS = re.compile(
    r"\b(?:(?:consta\w*|ha|existem?|pesam|recaem|incidem|possui|tem)\s+"
    r"(?:(?:as|ainda|tambem|sobre\s+o\s+imovel|sobre\s+ele|na\s+matricula|averbadas|registradas)\s+)*"
    r"(?:(?P<n>duas|2|02)\s+)?|"
    # "imóvel com penhoras" é descrição genérica; "com duas penhoras" conta
    r"com\s+(?:(?:as|averbadas|registradas)\s+)*(?P<n2>duas|2|02)\s+)penhoras\b")
_RE_VARIOS_BENS = re.compile(r"\b(?:imoveis|bens|lotes|matriculas|glebas|fazendas|sitios|areas|propriedades|terrenos|chacaras)\b")
# o plural que o próprio texto dá ao processo ou ao exequente do leilão
_RE_PLURAL_COM_DONO = re.compile(
    r"\bamb[ao]s\s+(?:d[oa]|n[oa]|em\s+favor\s+d[oa])\s+(?:mesm[oa]|presente|propri[oa])\b|\b(?:tod[ao]s|amb[ao]s)\s+(?:dest[ea]s?|nest[ea]s?)\b|"
    r"\bd[oa]\s+mesmo\s+(?:processo|credor|exequente)\b|\bobjeto\s+dest[ea]\s+(?:leilao|processo|execucao|edital)\b|"
    r"\bem\s+reforco\b|\breforco\s+d[ea]\s+penhora\b")


def _plural_com_dono(frase: str, m: re.Match[str], fatos: dict) -> bool:
    """"Duas penhoras, ambas do mesmo processo" e "duas penhoras em favor do <exequente>" não são de outro credor."""
    depois = frase[m.end():m.end() + 200]
    return bool(_RE_PLURAL_COM_DONO.search(depois)) or _credor_da_mencao(depois, fatos) == "mesmo"


def _frase_so_de_limpeza(frase: str) -> bool:
    m = re.search(r"\bpenhoras?\b", frase)
    return bool(m) and _so_limpeza(frase, m.start(), m.end())


def _indisponibilidade(ex: Extracao, onus: list[_Onus]) -> None:
    """Indisponibilidade entre os ônus em vigor: sinal próprio, com o trecho do ônus como evidência."""
    lidos = [o for o in onus if o.chave == "indisponibilidade"]
    # a pergunta sem resposta e o "imóvel indisponível" sem juízo nem ato só saem "A confirmar:"
    certos = [o for o in lidos if not o.duvidoso]
    evidencias = list(dict.fromkeys(o.evidencia for o in certos or lidos))
    if evidencias:
        _anotar_sinal(ex, "indisponibilidade", "alta" if certos else "baixa", evidencias[:MAX_EVIDENCIAS])


def _penhoras_multiplas(t: _Texto, ex: Extracao, onus: list[_Onus]) -> None:
    """Outros credores sobre o imóvel: várias penhoras, hipoteca ou garantias somadas.

    A indisponibilidade tem sinal próprio (:func:`_indisponibilidade`) e não entra nesta conta.
    """
    do_processo = [o for o in onus if o.deste_processo()]
    gravames: dict[tuple, _Onus] = {}
    refs_proprias = {(o.chave, o.refs) for o in do_processo if o.refs}
    for o in onus:
        if (o.chave, o.refs) in refs_proprias and not (o.de_outro or o.outro_processo):
            continue  # a segunda menção ao mesmo ato ("aditivo da hipoteca do R.3") não é outro gravame
        if o.chave in _COM_MARCA + ("arrolamento", "protesto") and o not in do_processo:
            atual = gravames.setdefault((o.chave, o.refs, o.de_outro and not o.refs), o)
            atual.outro_processo = atual.outro_processo or o.outro_processo
            atual.duvidoso = atual.duvidoso and o.duvidoso
    lista = list(gravames.values())
    # a cessão do crédito ao exequente, a ação real e o credor só nomeado não afirmam gravame de outro credor
    incertos = [o for o in lista if o.duvidoso]
    lista = [o for o in lista if not o.duvidoso]
    fatos = _do_leilao(ex)
    frases = [f for f in _sem_mencoes_desfeitas(t)
              if not (_RE_ONUS_DE_PRAXE.search(f.n) or _RE_VERIFICAR.search(f.n) or _RE_GENERICA.search(f.n)
                      or _so_em_hipotese(f.n, *[_ancora("penhoras_multiplas", f.n)] * 2)
                      or _so_gravames_deste_processo(f.n, fatos) or _frase_so_de_limpeza(f.n))]
    # a negação se mede do substantivo: em "não constam penhoras", o verbo faz parte do achado
    no_plural = [(f.n, m) for f in frases if ex.tipo != "matricula" for m in _RE_PENHORAS_AFIRMADAS.finditer(f.n)
                 if not (_enr._negado(f.n, m.end() - len("penhoras"), lista=True) or _enr._hipotetico(f.n, m.start())
                         or _plural_com_dono(f.n, m, fatos))]
    # "duas penhoras" sobre um imóvel só: ao menos uma não é a do leilão; com vários bens na frase, pode ser uma de cada
    contadas = [m for frase, m in no_plural if (m.group("n") or m.group("n2")) and not _RE_VARIOS_BENS.search(frase)]
    no_plural = [m for frase, m in no_plural if m.group("n") or m.group("n2") or not _RE_VARIOS_BENS.search(frase)]
    declaradas = ex.tipo != "matricula" and bool(
        contadas or _enr._penhoras_multiplas([f.n for f in frases])
        or any(not _enr.nada_consta(n, m.start(), m.end()) for n, m in _enr._afirmacoes([f.n for f in frases], _RE_OUTRAS_PENHORAS, lista=True)))
    penhoras = [o for o in lista if o.chave == "penhora"]
    hipotecas = [o for o in lista if o.chave == "hipoteca"]
    evidencias = list(dict.fromkeys(o.evidencia for o in hipotecas + lista))
    if not evidencias and (declaradas or no_plural):
        padroes = _padroes_do_sinal("penhoras_multiplas")
        citam = [f for f in frases if any(p.search(f.n) for p in padroes)]
        afirmam = [f for f in citam if _enr._penhoras_multiplas([f.n])]
        evidencias = [t.evidencia_da_frase(f, _ancora("penhoras_multiplas", f.n)) for f in afirmam or citam]
    com_ato = [o for o in lista if o.refs]
    # ação de outro credor averbada na matrícula: a que tem ato próprio ou o número de outro processo
    acoes = [o for o in lista if o.chave == "acao_averbada" and (o.refs or o.outro_processo)]
    # o gravame com o número ou o ramo de outro processo é de outro credor; identificada a penhora do próprio
    # processo, também o é a outra constrição com ato próprio ou com outro credor nomeado
    com_a_propria = any(o.chave == "penhora" for o in do_processo)
    constricoes = [o for o in lista if o.chave in _CONSTRICOES]
    de_outro = [o for o in constricoes if o.outro_processo or (com_a_propria and (o.refs or o.de_outro))]
    # sem a penhora do processo identificada, o credor de outro nome pode ser o mesmo crédito (cessão), e o arresto e
    # o sequestro podem ser os do próprio processo: fica a confirmar
    a_confirmar = [o for o in constricoes if o not in de_outro and (o.de_outro or o.chave in ("arresto", "sequestro"))]
    if acoes or de_outro or a_confirmar or incertos:
        evidencias = list(dict.fromkeys([o.evidencia for o in acoes + de_outro + a_confirmar + incertos] + evidencias))
    if declaradas or hipotecas or acoes or de_outro or len(penhoras) >= 3:
        _anotar_sinal(ex, "penhoras_multiplas", "alta", evidencias[:MAX_EVIDENCIAS])
    elif incertos or a_confirmar or no_plural or len(com_ato) >= 2 or any(o.chave in ("acao_averbada", "protesto") for o in lista):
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


# palavra inteira: "arrematação" não é mata, "encontrada" não é entrada, "assinalada" não é sinal
_RE_PERCENTUAL_DE_OUTRA_COISA = re.compile(
    r"reserva|\bmatas?\b|\bpastage|\bcomiss|\bentradas?\b|\bsina(?:l|is)\b|\bmultas?\b|\bdescontos?\b|\bparcel")
# "a parte ideal, por 60% da avaliação": o percentual é do preço
_RE_PERCENTUAL_DO_PRECO = re.compile(
    r"\s*(?:\([^)]*\)\s*)?(?:d[oa]|sobre\s+[oa])\s+(?:(?:respectiv|ultim|referid)[oa]\s+)?(?:valor|preco|avaliac|lance|produto)")


def _percentuais_de_fracao(n: str) -> dict[float, int]:
    """Percentuais do imóvel ditos na frase: ``{percentual: posição}``."""
    achados: dict[float, int] = {}
    for padrao in _RE_FRACAO_PCT:
        for m in padrao.finditer(n):
            if (_RE_PERCENTUAL_DE_OUTRA_COISA.search(n[max(0, m.start() - 30):m.end()])
                    or re.search(r"avaliac|\blances?\b", m.group(0)) or _RE_PERCENTUAL_DO_PRECO.match(n, m.end())):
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
        posicoes = _onde_afirma("fracao_ideal", frase.n, "")
        if not posicoes or _julgar_mencoes("fracao_ideal", frase.n, posicoes, "edital")[1] is None:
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
        if re.search(r"\bregistro\s+geral\b|\blivro\s+(?:n\.?\s?[º.o]*\s*)?2\b", cabeca) and "edital" not in t.corpo:
            return False  # é a matrícula, ainda que mencione uma arrematação antiga
        return sum(bool(p.search(t.n)) for p in _RE_MARCAS_DE_EDITAL) >= 2
    if tipo == "matricula":
        # a marca do site do leiloeiro no topo das páginas não muda o que o documento é
        certidao = atos or re.search(r"\bregistro\s+geral\b|\blivro\s+(?:n\.?\s?[º.o]*\s*)?2\b", cabeca)
        if re.search(r"\bedital\b|\blaudo\b", t.corpo if certidao else cabeca) or re.search(r"\bleiloeir", t.corpo):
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
_AVISO_DE_VARIAS_MATRICULAS = ("O arquivo traz mais de uma matrícula e a do anúncio não foi identificada: os dados próprios do imóvel "
                               "não foram extraídos e os riscos podem ser de outro imóvel.")
_AVISO_DE_OCUPACAO_DIVERGENTE = "O documento afirma ocupação e desocupação em pontos diferentes; confirme no local."


def _extrair_um(doc: DocumentoLido, tipo: str, rotulo: str, url: Optional[str], alvo: Optional[Alvo] = None,
                leilao: Optional[Leilao] = None, *, partes: bool = False) -> tuple[Extracao, bool, bool]:
    """Lê o texto como se tratasse de um só imóvel.

    ``partes``: o recorte concluiu que os "Lote N" do texto são as partes de um imóvel só.

    Devolve a extração, se o texto parece reunir vários imóveis e se havia texto para analisar.
    """
    ex = Extracao(tipo=tipo, leilao=leilao or Leilao())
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
    catalogo = _matricula(t, ex, alvo)
    _codigos_rurais(t, ex)
    _area(t, ex, alvo)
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
    if "sem_matricula" in ex.sinais and _AVISO_DE_MATRICULA_DE_VIZINHO in ex.avisos and _imovel_sem_matricula(t):
        ex.fatos.pop("matricula", None)  # o texto diz que o imóvel não tem matrícula: a citada é mesmo a do vizinho
        ex.evidencias.pop("matricula", None)
        ex.avisos.remove(_AVISO_DE_MATRICULA_DE_VIZINHO)
    _sem_matricula_so_sem_numero(ex)

    lotes = {m.group(1) for f in t.frases for m in [_RE_CABECALHO_DE_LOTE.match(f.n)] if m}
    return ex, (len(lotes) > 1 and not partes) or catalogo, True


_RE_DEIXOU_DE_SER_SEM_MATRICULA = re.compile(r"[^.;]{0,40}\b(?:ate|antes)\b")


def _imovel_sem_matricula(t: _Texto) -> bool:
    """É o imóvel que o texto diz não ter matrícula hoje, e não uma construção dele?"""
    return any(not _RE_CONSTRUCAO.search(f.n[:m.start()]) and not _RE_DEIXOU_DE_SER_SEM_MATRICULA.match(f.n, m.end())
               for f in t.frases for m in _enr._RE_SEM_MATRICULA.finditer(f.n))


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


_AVISO_DE_TRECHO_DUVIDOSO = ("Parte do documento não pôde ser atribuída a um dos imóveis nem às cláusulas gerais: os "
                             "riscos lidos nela podem ser de outro imóvel.")


def _juntar_duvidoso(ex: Extracao, duvidoso: Extracao) -> None:
    """Trecho sem dono certo: dele só se aproveitam os sinais que faltavam, e como "pode indicar"."""
    novos = [sinal for sinal in sorted(duvidoso.sinais) if sinal not in ex.sinais]
    for sinal in novos:
        certeza = "tese" if duvidoso.certeza_sinais.get(sinal) == "tese" else "baixa"
        _anotar_sinal(ex, sinal, certeza, list(duvidoso.evidencias_sinais.get(sinal, [])))
    _sem_matricula_so_sem_numero(ex)
    if any(sinal in ex.sinais for sinal in novos):
        ex.avisar(_AVISO_DE_TRECHO_DUVIDOSO)


def _e_matricula(doc: DocumentoLido, rotulo: str, url: Optional[str]) -> bool:
    t = _Texto(doc, rotulo, url)
    return bool(t.frases) and _reconhecer(t, "matricula", _atos(t))


def extrair(doc: DocumentoLido, tipo: str, *, titulo: Optional[str] = None, url: Optional[str] = None,
            alvo: Optional[Alvo] = None, leilao: Optional[Leilao] = None) -> Extracao:
    """Extrai fatos e sinais de um documento lido, com o piso de segurança (``garimpo.piso``).

    É a leitura de :func:`extrair_sem_piso` mais o risco que só a leitura anterior afirma, que entra como
    "a confirmar"; o imóvel só sai "desocupado" se as duas leituras concordam. Mesmos argumentos.
    """
    ex = extrair_sem_piso(doc, tipo, titulo=titulo, url=url, alvo=alvo, leilao=leilao)
    _piso.completar_extracao(ex, doc, tipo, titulo=titulo, url=url, alvo=alvo, leilao=leilao)
    return ex


def extrair_sem_piso(doc: DocumentoLido, tipo: str, *, titulo: Optional[str] = None, url: Optional[str] = None,
                     alvo: Optional[Alvo] = None, leilao: Optional[Leilao] = None) -> Extracao:
    """Extrai fatos e sinais de um documento lido.

    ``tipo``: "edital", "matricula", "laudo" ou "outro" (qualquer outro valor vira "outro").
    ``titulo`` substitui o rótulo da fonte nas evidências; ``url`` é copiada nelas.
    ``alvo`` é o imóvel do anúncio (:func:`garimpo.dd.recorte.alvo_do_anuncio`): num documento de
    vários imóveis, só o trecho dele e as cláusulas gerais são lidos.
    ``leilao`` é o que já se sabe do leilão (processo e exequente): com ele, a penhora que cita outro
    processo ou outro credor deixa de passar pela do próprio leilão, também na matrícula.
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
    # a matrícula é de um imóvel só, mas o arquivo pode trazer mais de uma certidão; o que não é matrícula pode
    # ser a cópia de um edital de vários lotes
    certidao = tipo == "matricula" and _e_matricula(doc, rotulo, url)
    recorte = recortar_certidoes(doc, alvo) if certidao else recortar(doc, alvo)
    if recorte.modo == "certidao":
        doc = recorte.proprio

    texto = recorte.geral if recorte.geral is not None else recorte.certidoes[0] if recorte.certidoes else doc
    ex, varios, tem_texto = _extrair_um(texto, tipo, rotulo, url, alvo, leilao, partes=recorte.partes)
    ex.reconhecido = ex.reconhecido or certidao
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

    for outra in recorte.certidoes[1:]:  # cada certidão tem a sua numeração de atos: lê-se uma de cada vez
        _juntar_duvidoso(ex, _extrair_um(outra, tipo, rotulo, url, None, leilao)[0])
    if recorte.modo == "certidao":
        ex.itens, ex.trecho = recorte.itens, recorte.escolhido
        ex.avisar(f"O arquivo traz {recorte.itens} matrículas: foi lido só o {recorte.escolhido}, que corresponde ao anúncio.")
    elif recorte.modo:
        proprio, _, _ = _extrair_um(recorte.proprio, tipo, rotulo, url, alvo, leilao)
        _juntar_recorte(ex, proprio, recorte)
        if recorte.duvidoso is not None:
            _juntar_duvidoso(ex, _extrair_um(recorte.duvidoso, tipo, rotulo, url, None, leilao)[0])
    elif recorte.conjunto:
        # vendidos juntos: o que se lê pode ser de qualquer um dos itens, e nem os ônus têm dono certo
        for campo in _CAMPOS_DE_UM_IMOVEL + _PROPRIOS_INTERNOS + ("onus",):
            ex.fatos.pop(campo, None)
            ex.evidencias.pop(campo, None)
        _rebaixar(ex)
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
        ex.avisar(_AVISO_DE_VARIAS_MATRICULAS if recorte.certidoes else _AVISO_DE_VARIOS)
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
    textos = {a.ref: a.n for a in atos}
    for o in onus:
        if o.chave not in _CONSTRICOES:
            continue
        if any(d.startswith("sobre parte ideal") for d in o.detalhes):
            _anotar_sinal(ex, "fracao_ideal", "alta", [o.evidencia])
        for sinal in _SINAIS_DA_PENHORA_DE_PARTE:
            if _detecta(sinal, textos[o.refs[0]], ""):
                _anotar_sinal(ex, sinal, "baixa", [o.evidencia])
