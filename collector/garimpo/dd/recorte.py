"""Recorte de um documento pelo imóvel do anúncio.

Edital de vários lotes e laudo de mais de um imóvel trazem, no mesmo arquivo, dados de imóveis
vizinhos. Lido de ponta a ponta, o arquivo empresta ao imóvel do anúncio a área, a avaliação e os
ônus do lote ao lado. Este módulo separa o texto em três partes:

* o que é do imóvel procurado (o "alvo", reconhecido pela matrícula, pelos códigos rurais, pelos
  valores e pela área do anúncio);
* o que é de outro imóvel;
* o que é geral (cláusulas do leilão, que valem para todos).

Devolve duas versões do documento, com as mesmas páginas e linhas em branco no lugar do que saiu:
``geral`` (tudo menos os outros imóveis) e ``proprio`` (só os trechos do alvo).

Dois modos:

* ``"itens"``: há títulos de item ("Lote 1 -", "ITEM 02)"); cada título abre um trecho;
* ``"matriculas"``: não há títulos, mas duas ou mais matrículas são tratadas ao longo do texto
  (laudo conjunto); vale a vizinhança de cada menção.

Sem alvo reconhecível o documento não é recortado. ``varios`` avisa quem chama de que o texto
trata de mais de um imóvel, para que os dados próprios não sejam aproveitados às cegas;
``conjunto`` diz que o anúncio reúne mais de um item do documento (vendidos juntos).

:func:`sem_fichas_de_pesquisa` tira do laudo as fichas de pesquisa de mercado, que descrevem
outros imóveis (as amostras usadas na comparação).
"""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from typing import Any, Optional

from .. import texto as _txt
from .pdf import DocumentoLido, chave_de_linha, linhas_repetidas

__all__ = ["Alvo", "Recorte", "alvo_do_anuncio", "recortar", "sem_fichas_de_pesquisa"]

LINHAS_DO_TRECHO_PROPRIO = 12   # linhas depois da menção à matrícula que ainda contam como do imóvel
LINHAS_ANTES_DA_MENCAO = 3      # a frase da menção pode ter começado nas linhas de cima
MENCOES_DE_OUTRO_IMOVEL = 3     # a partir de quantas menções outra matrícula é outro imóvel tratado
PONTOS_MINIMOS = 2              # abaixo disso o alvo não foi reconhecido
FOLGA_ENTRE_ITENS = 2           # o melhor item precisa ficar à frente do segundo por esta margem


# --------------------------------------------------------------------------- #
# O imóvel procurado
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Alvo:
    """O imóvel do anúncio, pelo que permite reconhecê-lo dentro de um documento."""

    matriculas: frozenset = frozenset()   # só dígitos, sem zeros à esquerda
    area_ha: Optional[float] = None
    valores: tuple = ()                   # avaliação e lances do anúncio, em reais
    codigos: frozenset = frozenset()      # CCIR/INCRA e CIB, só dígitos

    @property
    def vazio(self) -> bool:
        return not (self.matriculas or self.area_ha or self.valores or self.codigos)


def _positivo(valor: Any) -> Optional[float]:
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if 0 < numero < float("inf") else None


def alvo_do_anuncio(imovel: Optional[dict]) -> Alvo:
    """Identificadores do imóvel tirados do registro do anúncio (o que faltar fica vazio)."""
    imovel = imovel if isinstance(imovel, dict) else {}
    matriculas = set()
    for numero in re.findall(r"\d[\d.]*\d|\d", str(imovel.get("matricula") or "")):
        digitos = numero.replace(".", "").lstrip("0")
        if digitos and len(digitos) <= 7:
            matriculas.add(digitos)
    brutos = [imovel.get("avaliacao"), imovel.get("lance_min")]
    pracas = imovel.get("pracas")
    brutos += [p.get("lance_min") for p in pracas if isinstance(p, dict)] if isinstance(pracas, list) else []
    valores = sorted({round(v, 2) for v in map(_positivo, brutos) if v and v >= 100})
    codigos = set()
    for campo in ("ccir", "cib"):
        digitos = re.sub(r"\D", "", str(imovel.get(campo) or ""))
        if len(digitos) >= 8:
            codigos.add(digitos)
    return Alvo(frozenset(matriculas), _positivo(imovel.get("area_ha")), tuple(valores), frozenset(codigos))


# --------------------------------------------------------------------------- #
# Resultado
# --------------------------------------------------------------------------- #

@dataclass
class Recorte:
    """``modo`` vazio: nada foi recortado (``geral`` e ``proprio`` ficam ``None``)."""

    modo: str = ""
    itens: int = 0          # quantos imóveis (lotes, itens ou matrículas) o documento trata
    escolhido: str = ""     # "Lote 2", "Item 2", "matrícula 22.222"
    varios: bool = False    # o documento trata de mais de um imóvel
    conjunto: bool = False  # o anúncio reúne mais de um item do documento
    geral: Optional[DocumentoLido] = None
    proprio: Optional[DocumentoLido] = None


# --------------------------------------------------------------------------- #
# Linhas do documento
# --------------------------------------------------------------------------- #

@dataclass
class _Linha:
    pagina: int     # índice da página
    indice: int     # índice da linha dentro da página
    texto: str
    n: str          # minúsculas, sem acento, espaços colapsados
    borda: bool     # cabeçalho ou rodapé repetido
    ini: int = -1   # posição no texto corrido (linhas de borda e vazias ficam fora)


def _linhas(doc: DocumentoLido) -> tuple[list[_Linha], str]:
    """Linhas do documento e o texto corrido normalizado (sem cabeçalhos repetidos)."""
    repetidas = linhas_repetidas(doc.paginas)
    linhas: list[_Linha] = []
    pedacos: list[str] = []
    tamanho = 0
    for p, pagina in enumerate(doc.paginas):
        for i, bruta in enumerate(pagina.split("\n")):
            n = " ".join(_txt._posicional(bruta)[1].split())
            borda = bool(n) and chave_de_linha(bruta) in repetidas
            linha = _Linha(p, i, bruta, n, borda)
            if n and not borda:
                linha.ini = tamanho
                pedacos.append(n)
                tamanho += len(n) + 1
            linhas.append(linha)
    return linhas, " ".join(pedacos)


def _linha_da_posicao(linhas: list[_Linha], inicios: list[int], indices: list[int], pos: int) -> int:
    return indices[max(0, bisect_right(inicios, pos) - 1)]


def _montar(doc: DocumentoLido, linhas: list[_Linha], manter: list[bool]) -> DocumentoLido:
    """Cópia do documento com linha vazia onde ``manter`` é falso (as páginas não mudam)."""
    paginas: list[list[str]] = [[] for _ in doc.paginas]
    for linha, fica in zip(linhas, manter):
        paginas[linha.pagina].append(linha.texto if fica else "")
    return DocumentoLido(
        paginas=["\n".join(p) for p in paginas], total_paginas=doc.total_paginas, digitalizado=doc.digitalizado,
        erro=doc.erro, paginas_sem_texto=list(doc.paginas_sem_texto), avisos=list(doc.avisos),
    )


# --------------------------------------------------------------------------- #
# O que o texto de um trecho cita
# --------------------------------------------------------------------------- #

_RE_MATRICULA_ANTERIOR = re.compile(r"\b(?:anterior\w*|origem|oriund\w+|desmembrad\w+|aberta\s+a\s+partir|encerrad\w+)\b")
_NUMERO = r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"
_RE_HECTARES = re.compile(_NUMERO + r"\s*(?:ha\b|hectares?\b)")
_RE_METROS = re.compile(_NUMERO + r"\s*(?:m2\b|metros\s+quadrados)")


def _mencoes_de_matricula(n: str) -> list[tuple[int, list[str]]]:
    """``(posição, números)`` de cada menção a matrícula de imóvel no texto normalizado."""
    mencoes = []
    for m in _txt._RE_MATRICULA.finditer(n):
        if _txt._e_matricula_de_leiloeiro(n, m) or not _txt._numero_plausivel(m.group("n1")):
            continue
        if _RE_MATRICULA_ANTERIOR.search(n[max(0, m.start() - 50):m.start()]):
            continue
        numeros, _ = _txt._lista_de_numeros(n, m)
        mencoes.append((m.start(), [d.lstrip("0") for d in numeros if d.lstrip("0")]))
    return mencoes


def _valores_em(n: str) -> list[float]:
    valores = []
    for m in _txt._RE_VALOR_COM_CIFRAO.finditer(n):
        valor = _txt.parse_brl(m.group(0))
        if valor:
            valores.append(valor)
    return valores


def _areas_em(n: str) -> list[float]:
    areas = []
    for padrao, divisor in ((_RE_HECTARES, 1.0), (_RE_METROS, 10000.0)):
        for m in padrao.finditer(n):
            numero = _txt.parse_numero_br(m.group(1))
            if numero and numero > 0:
                areas.append(numero / divisor)
    return areas


def _matricula_propria(n: str) -> set[str]:
    """Matrícula do item: a primeira que o texto dele cita (as demais costumam ser de vizinhos)."""
    mencoes = _mencoes_de_matricula(n)
    return set(mencoes[0][1]) if mencoes else set()


def _pontos(alvo: Alvo, n: str) -> int:
    """Quanto o texto de um item se parece com o imóvel do anúncio."""
    pontos = 0
    citadas = {numero for _, numeros in _mencoes_de_matricula(n) for numero in numeros}
    if alvo.matriculas & _matricula_propria(n):
        pontos += 4
    elif alvo.matriculas & citadas:
        pontos += 1
    if alvo.codigos:
        digitos = re.sub(r"\D", "", n)
        if any(codigo in digitos for codigo in alvo.codigos):
            pontos += 4
    if alvo.valores:
        vistos = _valores_em(n)
        iguais = sum(1 for v in alvo.valores if any(abs(v - x) <= 0.5 for x in vistos))
        pontos += min(4, 2 * iguais)
    if alvo.area_ha and any(abs(a - alvo.area_ha) <= 0.005 * alvo.area_ha for a in _areas_em(n)):
        pontos += 2
    return pontos


# --------------------------------------------------------------------------- #
# Modo "itens": títulos de lote ou de item
# --------------------------------------------------------------------------- #

_RE_TITULO_DE_ITEM = re.compile(
    r"^(?P<rotulo>lote|item|bem|imovel)\s+(?:n[º°o.]*\s*)?0*(?P<n>\d{1,3})\s*(?:(?:[-:)]|\.(?!\d))(?!\s*quadra\b)|$)"
)
_NOME_DO_ROTULO = {"lote": "Lote", "item": "Item", "bem": "Bem", "imovel": "Imóvel"}
_RE_ROTULO_DE_LINHA = re.compile(r"^(?P<rotulo>[a-z][a-z0-9 ºª./()-]{1,44}?)\s*:(?!\d)")
_RE_ROTULO_COM_TRACO = re.compile(r"^(?P<rotulo>[a-z][a-z0-9 ºª./()]{2,44}?)\s+-\s")
_RE_ATO_DE_MATRICULA = re.compile(r"^(?:r|av)\s*[.\-]?\s*\d")
_ARTIGO = r"(?:d[aeo]s?|d[ao]\(s\))\s+"
# títulos das cláusulas que valem para todos os itens; os da primeira linha só contam com o artigo
# ("DOS LANCES"), porque sem ele também rotulam dados de um item ("LANCE MÍNIMO:")
_RE_TITULO_GERAL = re.compile(
    rf"^{_ARTIGO}(?:leil(?:ao|oes)|lances?|debitos|pracas?|preco|onus|hipoteca|bens?\s+em\s+geral)\b|"
    rf"^(?:{_ARTIGO})?(?:condicoes|disposicoes|pagamento|forma\s+de\s+pagamento|comissao|leiloeir[oa]|"
    r"visitacao|arrematacao|auto\s+de\s+arrematacao|carta\s+de\s+arrematacao|intimac\w+|publicacao|duvidas|"
    r"remicao|parcelamento|proposta|como\s+participar|participacao|venda\s+direta|repasse|recursos?|"
    r"direito\s+de\s+preferencia|transferencia|imissao|penalidades?|atraso|acordo|adjudicacao|advertencias?|"
    r"meacao|baixa\s+(?:d[aeo]s?\s+)?penhoras?|informacoes\s+gerais|observacoes\s+gerais)\b"
)
_RE_ROTULO_DE_TOTAL = re.compile(r"\b(?:tota(?:l|is)|global|globais|conjunto|soma)\b")
_RE_VARIOS_ITENS = re.compile(r"\b(?:itens|lotes|bens|imoveis)\s+0*\d{1,3}\s*(?:,|e|a|ao)\s*0*\d{1,3}\b")
_RE_LOCAL_E_DATA = re.compile(r"^[a-z][a-z .'/-]{2,40},\s*\d{1,2}\s+de\s+[a-z]+\s+de\s+\d{4}\.?$")


def _em_caixa_alta(texto: str, tamanho: int) -> bool:
    letras = [ch for ch in texto.strip()[:tamanho] if ch.isalpha()]
    return len(letras) >= 2 and sum(ch.isupper() for ch in letras) >= 0.8 * len(letras)


def _rotulo(linha: _Linha) -> str:
    """Rótulo que abre a linha ("Débitos:", "DO PAGAMENTO -"), já normalizado; vazio se não há."""
    if _RE_ATO_DE_MATRICULA.match(linha.n):
        return ""  # "AV.4 - PENHORA" é um ato da lista de ônus, não um título
    m = _RE_ROTULO_DE_LINHA.match(linha.n)
    if m:
        return m.group("rotulo").strip()
    m = _RE_ROTULO_COM_TRACO.match(linha.n)
    if m and _em_caixa_alta(linha.texto, len(m.group("rotulo"))):
        return m.group("rotulo").strip()
    if len(linha.n) <= 60 and _em_caixa_alta(linha.texto, len(linha.texto)) and _RE_TITULO_GERAL.match(linha.n):
        return linha.n  # título sozinho na linha: "CONDIÇÕES GERAIS"
    return ""


def _titulos(linhas: list[_Linha]) -> tuple[str, list[tuple[int, int]]]:
    """Rótulo usado e ``(índice da linha, número do item)`` de cada título; vazio se não há série."""
    por_rotulo: dict[str, list[tuple[int, int]]] = {}
    for i, linha in enumerate(linhas):
        if linha.borda or not linha.n:
            continue
        m = _RE_TITULO_DE_ITEM.match(linha.n)
        if m:
            por_rotulo.setdefault(m.group("rotulo"), []).append((i, int(m.group("n"))))
    if not por_rotulo:
        return "", []
    rotulo, lista = max(por_rotulo.items(), key=lambda par: len({n for _, n in par[1]}))
    ordem = list(dict.fromkeys(n for _, n in lista))
    # uma série de itens sobe (1, 2, 3...); números soltos ou fora de ordem são referências no texto
    if len(ordem) < 2 or ordem != sorted(ordem):
        return "", []
    return rotulo, lista


def _fim_do_ultimo(linhas: list[_Linha], inicio: int, *, do_alvo: bool) -> int:
    """Onde acaba o último item: no primeiro título que já não é dele.

    Encerram o item o título de uma cláusula geral, a linha que cita vários itens pelo número e o
    fecho com local e data. Quando o último item é o do anúncio, um rótulo de total também encerra
    ("AVALIAÇÃO TOTAL:"), para que a soma não passe por dado do item. Quando é de outro imóvel e
    nada disso aparece, o trecho vai até o fim: é melhor perder uma cláusula geral do que aproveitar
    dados do imóvel vizinho.
    """
    for i in range(inicio + 1, len(linhas)):
        linha = linhas[i]
        if linha.borda or not linha.n:
            continue
        if _RE_LOCAL_E_DATA.match(linha.n):
            return i
        rotulo = _rotulo(linha)
        if not rotulo:
            continue
        if _RE_VARIOS_ITENS.search(linha.n[:90]):
            return i
        if _RE_TITULO_GERAL.match(rotulo) and _em_caixa_alta(linha.texto, len(rotulo)):
            return i
        if do_alvo and _RE_ROTULO_DE_TOTAL.search(rotulo):
            return i
    return len(linhas)


def _por_itens(doc: DocumentoLido, linhas: list[_Linha], alvo: Optional[Alvo]) -> Optional[Recorte]:
    rotulo, titulos = _titulos(linhas)
    if not titulos:
        return None
    numeros = list(dict.fromkeys(n for _, n in titulos))
    sem_recorte = Recorte(itens=len(numeros), varios=True)
    if alvo is None or alvo.vazio:
        return sem_recorte

    # trechos: de cada título até o seguinte; o do último depende de quem é o alvo
    limites = [i for i, _ in titulos] + [len(linhas)]
    trechos = [(titulos[k][0], limites[k + 1], titulos[k][1]) for k in range(len(titulos))]
    ultimo_ini, _, ultimo_numero = trechos[-1]
    fim_se_alvo = _fim_do_ultimo(linhas, ultimo_ini, do_alvo=True)

    def texto_do_item(numero: int) -> str:
        partes = []
        for k, (ini, fim, n) in enumerate(trechos):
            if n != numero:
                continue
            fim = fim_se_alvo if k == len(trechos) - 1 else fim
            partes += [l.n for l in linhas[ini:fim] if l.n and not l.borda]
        return " ".join(partes)

    textos = {n: texto_do_item(n) for n in numeros}
    # o anúncio cita a matrícula de mais de um item, ou o valor dele é o de uma linha de total
    proprios = [n for n in numeros if alvo.matriculas & _matricula_propria(textos[n])]
    totais = " ".join(l.n for l in linhas[fim_se_alvo:] if l.n and not l.borda and _RE_ROTULO_DE_TOTAL.search(_rotulo(l)))
    vistos = _valores_em(totais)
    if len(proprios) > 1 or any(abs(v - x) <= 0.5 for v in alvo.valores for x in vistos):
        return Recorte(itens=len(numeros), conjunto=True)

    pontos = sorted(((_pontos(alvo, textos[n]), n) for n in numeros), reverse=True)
    melhor, escolhido = pontos[0]
    if melhor < PONTOS_MINIMOS or melhor - pontos[1][0] < FOLGA_ENTRE_ITENS:
        return sem_recorte

    fim_do_ultimo = fim_se_alvo if ultimo_numero == escolhido else _fim_do_ultimo(linhas, ultimo_ini, do_alvo=False)
    estado = [""] * len(linhas)  # "T" do alvo, "O" de outro imóvel, "" geral
    for k, (ini, fim, n) in enumerate(trechos):
        fim = fim_do_ultimo if k == len(trechos) - 1 else fim
        for i in range(ini, fim):
            estado[i] = "T" if n == escolhido else "O"
    geral = _montar(doc, linhas, [estado[i] != "O" or l.borda for i, l in enumerate(linhas)])
    proprio = _montar(doc, linhas, [estado[i] == "T" and not l.borda for i, l in enumerate(linhas)])
    return Recorte(modo="itens", itens=len(numeros), escolhido=f"{_NOME_DO_ROTULO[rotulo]} {escolhido}", varios=True,
                   geral=geral, proprio=proprio)


# --------------------------------------------------------------------------- #
# Modo "matriculas": várias matrículas tratadas ao longo do texto
# --------------------------------------------------------------------------- #

_RE_FIM_DE_FRASE = re.compile(r"[.:;!?]\s*$")


def _com_pontos(digitos: str) -> str:
    return f"{int(digitos):,}".replace(",", ".") if digitos.isdigit() else digitos


def _por_matriculas(doc: DocumentoLido, linhas: list[_Linha], plano: str, alvo: Optional[Alvo]) -> Optional[Recorte]:
    com_texto = [i for i, l in enumerate(linhas) if l.ini >= 0]
    inicios = [linhas[i].ini for i in com_texto]
    mencoes = [(_linha_da_posicao(linhas, inicios, com_texto, pos), numeros)
               for pos, numeros in _mencoes_de_matricula(plano)] if com_texto else []
    contagem = Counter(numero for _, numeros in mencoes for numero in numeros)
    do_alvo = alvo.matriculas if alvo else frozenset()
    proprias = sum(contagem[numero] for numero in do_alvo)
    minimo = max(MENCOES_DE_OUTRO_IMOVEL, -(-proprias // 2))
    outras = {numero for numero, vezes in contagem.items() if numero not in do_alvo and vezes >= minimo}
    tratados = len(outras) + (1 if proprias else 0)
    if tratados < 2:
        return None
    if not proprias:
        return Recorte(itens=tratados, varios=True)

    tipo_da_linha: dict[int, str] = {}
    for i, numeros in mencoes:
        tipos = {("T" if numero in do_alvo else "O") for numero in numeros if numero in do_alvo or numero in outras}
        if not tipos:
            continue  # referência passageira a outra matrícula: não muda de quem é o trecho
        novo = tipos.pop() if len(tipos) == 1 else "M"
        tipo_da_linha[i] = novo if tipo_da_linha.get(i, novo) == novo else "M"

    estado = [""] * len(linhas)
    zona, conta = "", 0
    for i, linha in enumerate(linhas):
        if i and linha.pagina != linhas[i - 1].pagina:
            zona = ""  # o trecho não atravessa a página
        if linha.borda or not linha.n:
            continue
        tipo = tipo_da_linha.get(i)
        if tipo == "M":
            zona = ""  # a linha cita os dois imóveis: é geral
            continue
        if tipo:
            zona, conta = tipo, 0
        elif zona == "T":
            conta += 1
            if conta > LINHAS_DO_TRECHO_PROPRIO:
                zona = ""
        if zona:
            estado[i] = zona
    # a frase da menção pode ter começado nas linhas de cima
    for i in sorted(k for k, tipo in tipo_da_linha.items() if tipo in ("T", "O")):
        for j in range(i - 1, max(-1, i - 1 - LINHAS_ANTES_DA_MENCAO), -1):
            anterior = linhas[j]
            if (anterior.pagina != linhas[i].pagina or anterior.borda or not anterior.n or estado[j]
                    or j in tipo_da_linha or _RE_FIM_DE_FRASE.search(anterior.texto)):
                break
            estado[j] = tipo_da_linha[i]

    geral = _montar(doc, linhas, [estado[i] != "O" or l.borda for i, l in enumerate(linhas)])
    proprio = _montar(doc, linhas, [estado[i] == "T" and not l.borda for i, l in enumerate(linhas)])
    nomes = ", ".join(_com_pontos(numero) for numero in sorted(do_alvo & set(contagem), key=int))
    return Recorte(modo="matriculas", itens=tratados, escolhido=f"matrícula {nomes}", varios=True,
                   geral=geral, proprio=proprio)


# --------------------------------------------------------------------------- #
# Fichas de pesquisa de mercado do laudo
# --------------------------------------------------------------------------- #

_RE_FICHA = re.compile(
    r"^(?:amostra|elemento|paradigma|comparativo|ficha)\s+(?:n[º°o.]*\s*)?0*\d{1,3}\s*$|^oferta\s*:\s*r\s?\$|"
    r"\bem\s+oferta\s+por\s+r\s?\$|\bvalor\s+(?:de\s+oferta|ofertado|pedido)\s*:?\s*r\s?\$"
)
_RE_ANEXO = re.compile(r"^anexo\s+(?:[ivxlc]+|\d{1,2})\b")
_RE_ANEXO_DE_FICHAS = re.compile(
    r"^anexo\s+(?:[ivxlc]+|\d{1,2})\s*[-\u2013\u2014:.]?\s*(?:fichas?\s+d[ae]s?\s+pesquisas?|pesquisas?\s+de\s+(?:mercado|precos|"
    r"valores|campo)|elementos?\s+(?:comparativos?|amostrais|de\s+pesquisa|pesquisados)|amostras?\b|dados\s+de\s+mercado)"
)


def sem_fichas_de_pesquisa(doc: Optional[DocumentoLido]) -> tuple[Optional[DocumentoLido], list[int]]:
    """Laudo sem as páginas das fichas de pesquisa de mercado, e quais páginas saíram (a partir de 1).

    As fichas ("AMOSTRA 03", "ELEMENTO 2", "OFERTA: R$ ...", "em oferta por R$ ...") descrevem os
    imóveis usados na comparação: dizem que um deles está arrendado ou ocupado, ou têm outra área,
    e isso não é o imóvel avaliado. Saem as páginas da primeira à última ficha, mais a continuação
    da última; o anexo que se anuncia como de fichas sai inteiro.
    """
    if doc is None or doc.erro or len(doc.paginas) < 3:
        return doc, []
    por_pagina: list[list[str]] = [[] for _ in doc.paginas]  # linhas com texto, sem cabeçalho nem rodapé repetidos
    for linha in _linhas(doc)[0]:
        if linha.n and not linha.borda:
            por_pagina[linha.pagina].append(linha.n)
    com_ficha = [p for p, linhas in enumerate(por_pagina) if any(_RE_FICHA.search(n) for n in linhas)]
    com_anexo = {p for p, linhas in enumerate(por_pagina) if any(_RE_ANEXO.match(n) for n in linhas[:6])}
    de_fichas = [p for p in sorted(com_anexo) if any(_RE_ANEXO_DE_FICHAS.match(n) for n in por_pagina[p][:6])]
    fora: set[int] = set()
    if len(com_ficha) >= 2 and max(b - a for a, b in zip(com_ficha, com_ficha[1:])) <= 3:
        passo = min(b - a for a, b in zip(com_ficha, com_ficha[1:]))
        fim = com_ficha[-1]
        for _ in range(passo - 1):  # a última ficha ocupa tantas páginas quanto as outras
            if fim + 1 >= len(doc.paginas) or fim + 1 in com_anexo:
                break
            fim += 1
        fora.update(range(com_ficha[0], fim + 1))
    for inicio in de_fichas:  # do título do anexo até o anexo seguinte (ou o fim do documento)
        fim = next((p for p in sorted(com_anexo) if p > inicio and p not in de_fichas), len(doc.paginas))
        if any(inicio <= p < fim for p in com_ficha):
            fora.update(range(inicio, fim))
    if not fora or len(fora) >= len(doc.paginas) - 1:
        return doc, []  # nada a tirar, ou quase tudo sairia: o documento não é um laudo comum
    paginas = ["" if p in fora else pagina for p, pagina in enumerate(doc.paginas)]
    novo = DocumentoLido(paginas=paginas, total_paginas=doc.total_paginas, digitalizado=doc.digitalizado, erro=doc.erro,
                         paginas_sem_texto=list(doc.paginas_sem_texto), avisos=list(doc.avisos))
    return novo, [p + 1 for p in sorted(fora)]


def recortar(doc: Optional[DocumentoLido], alvo: Optional[Alvo]) -> Recorte:
    """Separa o que é do imóvel do anúncio. Nunca lança exceção por causa do conteúdo."""
    if doc is None or doc.erro or not doc.paginas:
        return Recorte()
    try:
        linhas, plano = _linhas(doc)
        return _por_itens(doc, linhas, alvo) or _por_matriculas(doc, linhas, plano, alvo) or Recorte()
    except Exception:  # documento estranho: segue sem recorte
        return Recorte()
