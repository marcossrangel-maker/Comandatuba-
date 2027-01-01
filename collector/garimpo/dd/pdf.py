"""Leitura dos documentos (PDF ou texto) sem OCR.

Nada aqui lança exceção por causa do conteúdo: PDF protegido, corrompido ou vazio volta com
``erro`` preenchido. PDF sem camada de texto (digitalizado) volta com ``digitalizado=True``.
A medida de "texto útil" desconta cabeçalhos e rodapés repetidos e o carimbo de assinatura
digital dos sistemas dos tribunais, que sozinho faria uma página escaneada parecer lida.

As mensagens de erro nunca incluem caminho, nome de arquivo nem conteúdo do documento.
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

from pypdf import PdfReader

__all__ = [
    "DocumentoLido",
    "ler_pdf",
    "ler_texto",
    "linhas_repetidas",
    "chave_de_linha",
    "CARACTERES_MINIMOS_POR_PAGINA",
    "MAX_PAGINAS",
    "MAX_BYTES",
]

CARACTERES_MINIMOS_POR_PAGINA = 80  # letras e dígitos, em média, abaixo disso é digitalizado
MAX_PAGINAS = 800
MAX_CARACTERES = 4_000_000
MAX_BYTES = 60 * 1024 * 1024
LINHAS_DE_BORDA = 4  # linhas do topo e do pé de cada página que podem ser cabeçalho ou rodapé

_RE_CARIMBO = re.compile(
    r"este documento (?:e|é) c[oó]pia do original|assinado digitalmente por|assinado eletronicamente por|"
    r"para conferir o original|valide (?:aqui )?este documento|validar (?:o )?documento|"
    r"visualiza[çc][ãa]o disponibilizada|registradores\.onr\.org\.br|assinador\.|protocolado em \d|"
    r"documento assinado (?:digital|eletronica)mente|^\s*solicitado por\s*:",
    re.I,
)


def e_carimbo(linha: str) -> bool:
    """A linha é carimbo de assinatura, de conferência ou de emissão, e não texto do documento?"""
    return bool(_RE_CARIMBO.search(linha))


# O carimbo que o tribunal ou o cartório imprime em cada página não é texto do documento: traz o número do processo em
# que a cópia foi juntada e o nome de quem assinou, e, lido no meio de uma frase, passa esses dados ao ato vizinho.
# Sai só o que tem a forma exata do carimbo; na dúvida, a linha fica.
_RE_CARIMBO_NO_MEIO = re.compile(
    r"\s*para conferir o original,? acesse o site \S+,? informe o processo [\d.\-]+ e (?:o )?c[oó]digo \w+\s*\.?|"
    r"\s*este documento (?:e|é) c[oó]pia do original,? assinado digitalmente por [^\n]{0,200}?"
    r"(?:protocolado|liberado nos autos) em \d{2}/\d{2}/\d{4} [aà]s \d{2}:\d{2}\s*,?\s*(?:sob o n[uú]mero \w+\s*)?\.?",
    re.I,
)
_RE_LINHA_DE_CARIMBO = re.compile(
    r"\s*(?:para conferir o original,? acesse\b|este documento (?:e|é) c[oó]pia do original\b|"
    r"assinado eletronicamente por\s*:|documento assinado (?:digital|eletronica)mente\b|"
    r"visualiza[çc][ãa]o disponibilizada\b|solicitado por\s*:)",
    re.I,
)


def _sem_carimbos(pagina: str) -> str:
    """A página sem as linhas de carimbo (e sem o carimbo colado no fim de uma linha de texto)."""
    if not _RE_CARIMBO.search(pagina):
        return pagina
    linhas = []
    for linha in pagina.split("\n"):
        if _RE_CARIMBO.search(linha):
            linha = _RE_CARIMBO_NO_MEIO.sub("", linha)
            if not linha.strip() or _RE_LINHA_DE_CARIMBO.match(linha):
                continue
        linhas.append(linha)
    return "\n".join(linhas)


@dataclass
class DocumentoLido:
    """Texto de um documento, página por página.

    ``paginas[i]`` é o texto da página ``i + 1`` (pode ser vazio). ``total_paginas`` é o do
    arquivo, mesmo quando a leitura foi cortada. ``paginas_sem_texto`` traz os números das
    páginas sem texto útil, inclusive num documento que no conjunto não é digitalizado.
    """

    paginas: list[str] = field(default_factory=list)
    total_paginas: int = 0
    digitalizado: bool = False
    erro: Optional[str] = None
    paginas_sem_texto: list[int] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def parcial(self) -> bool:
        """Há páginas que não puderam ser lidas num documento que, no conjunto, tem texto."""
        cortado = self.total_paginas > len(self.paginas)
        return not self.erro and not self.digitalizado and (bool(self.paginas_sem_texto) or cortado)

    @property
    def legivel(self) -> bool:
        """Há texto suficiente para dizer que o documento foi lido (ainda que em parte)."""
        return not self.erro and not self.digitalizado


_RE_NUMERACAO = re.compile(
    r"\b(?:p[áa]g(?:ina)?|fls?|folhas?)\.?\s*\d+(?:\s*(?:de|/)\s*\d+)?|^\W*\d+(?:\s*(?:de|/)\s*\d+)?\W*$"
)


def chave_de_linha(linha: str) -> str:
    """Iguala linhas que só mudam na numeração de página ou folha.

    Os demais números são mantidos: "R.5 PENHORA" e "R.7 PENHORA" são linhas diferentes.
    """
    return _RE_NUMERACAO.sub(lambda m: re.sub(r"\d+", "#", m.group(0)), " ".join(linha.split()).lower())


def linhas_repetidas(paginas: list[str]) -> set[str]:
    """Chaves das linhas de borda que se repetem na maioria das páginas (cabeçalho e rodapé)."""
    if len(paginas) < 2:
        return set()
    contagem: Counter[str] = Counter()
    for pagina in paginas:
        linhas = [ln for ln in pagina.split("\n") if ln.strip()]
        borda = linhas[:LINHAS_DE_BORDA] + linhas[max(LINHAS_DE_BORDA, len(linhas) - LINHAS_DE_BORDA):]
        contagem.update({chave_de_linha(ln) for ln in borda})
    minimo = max(2, -(-len(paginas) * 3 // 5))  # ao menos 60% das páginas
    return {chave for chave, n in contagem.items() if n >= minimo}


def _caracteres_uteis(pagina: str, repetidas: set[str]) -> int:
    total = 0
    for linha in pagina.split("\n"):
        if chave_de_linha(linha) in repetidas or _RE_CARIMBO.search(linha):
            continue
        total += sum(ch.isalnum() for ch in linha)
    return total


# ligaduras que a fonte junta num só desenho e o PDF devolve como um caractere
_LIGADURAS = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\u02da": "\u00ba"}
# certas fontes (Calibri, por exemplo) devolvem "ti", "tt" e "ft" como letras de outros alfabetos: "in\u019fma\u00e7\u00e3o"
# por "intimação". Só se desfaz quando o documento traz as marcas inequívocas desse defeito.
_MARCAS_DE_LIGADURA = ("\u019f", "\u01a9")
_LIGADURAS_DE_FONTE = {"\u019f": "ti", "\u01a1": "t\u00ed", "\u01a9": "tt", "\u014c": "ft", "\u0130": "f\u00ed"}


def _arrumar(texto: str) -> str:
    texto = unicodedata.normalize("NFC", texto)
    for ligadura, letras in _LIGADURAS.items():
        texto = texto.replace(ligadura, letras)
    texto = texto.replace("\u00a0", " ").replace("\u00ad", "")
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[\x00-\x08\x0b\x0e-\x1f\x7f\ud800-\udfff]", " ", texto)


def _desfazer_ligaduras(paginas: list[str]) -> list[str]:
    """Devolve as páginas com as ligaduras de fonte desfeitas, se o documento tiver esse defeito."""
    if not any(marca in pagina for pagina in paginas for marca in _MARCAS_DE_LIGADURA):
        return paginas
    tabela = str.maketrans(_LIGADURAS_DE_FONTE)
    return [pagina.translate(tabela) for pagina in paginas]


def _medir(doc: DocumentoLido) -> DocumentoLido:
    """Preenche ``digitalizado`` e ``paginas_sem_texto``."""
    if not doc.paginas:
        return doc
    repetidas = linhas_repetidas(doc.paginas)
    uteis = [_caracteres_uteis(p, repetidas) for p in doc.paginas]
    # cabeçalho repetido conta uma vez: num documento curto ele pode ser conteúdo de verdade
    total = sum(uteis)
    if repetidas:
        total += sum(
            sum(ch.isalnum() for ch in linha)
            for linha in doc.paginas[0].split("\n")
            if chave_de_linha(linha) in repetidas and not _RE_CARIMBO.search(linha)
        )
    sem_texto = [i + 1 for i, n in enumerate(uteis) if n < CARACTERES_MINIMOS_POR_PAGINA]
    media = total / len(doc.paginas)
    # a maioria das páginas sem texto também conta: uma capa digitada não faz o resto lido
    maioria_vazia = len(sem_texto) * 2 > len(doc.paginas)
    doc.digitalizado = media < CARACTERES_MINIMOS_POR_PAGINA or maioria_vazia
    doc.paginas_sem_texto = sem_texto
    return doc


def _falha(mensagem: str, total: int = 0) -> DocumentoLido:
    return DocumentoLido(paginas=[], total_paginas=total, erro=mensagem)


def ler_pdf(origem: Union[bytes, bytearray, str, Path]) -> DocumentoLido:
    """Lê um PDF a partir dos bytes ou do caminho do arquivo."""
    if isinstance(origem, (bytes, bytearray)):
        dados = bytes(origem)
    else:
        try:
            caminho = Path(origem)
            if caminho.stat().st_size > MAX_BYTES:
                return _falha("arquivo grande demais para a leitura automática")
            dados = caminho.read_bytes()
        except (OSError, ValueError) as erro:
            return _falha(f"não foi possível abrir o arquivo ({type(erro).__name__})")
    if not dados:
        return _falha("arquivo vazio")
    if len(dados) > MAX_BYTES:
        return _falha("arquivo grande demais para a leitura automática")
    if b"%PDF" not in dados[:1024]:
        return _falha("o arquivo não é um PDF")

    try:
        leitor = PdfReader(io.BytesIO(dados), strict=False)
        if leitor.is_encrypted and not leitor.decrypt(""):
            return _falha("PDF protegido por senha")
        total = len(leitor.pages)
    except Exception as erro:  # pypdf lança tipos variados em arquivo defeituoso
        nome = type(erro).__name__
        if "Decrypt" in nome or "Dependency" in nome or "Password" in nome:
            return _falha("PDF protegido: não foi possível decifrar")
        return _falha(f"PDF corrompido ou ilegível ({nome})")
    if total == 0:
        return _falha("PDF sem páginas")

    paginas: list[str] = []
    avisos: list[str] = []
    falhas: list[int] = []
    tamanho = 0
    for indice in range(min(total, MAX_PAGINAS)):
        try:
            texto = _arrumar(leitor.pages[indice].extract_text() or "")
        except Exception:
            texto = ""
            falhas.append(indice + 1)
        paginas.append(texto)
        tamanho += len(texto)
        if tamanho > MAX_CARACTERES:
            break
    if falhas:
        avisos.append(f"Falha ao extrair o texto de {len(falhas)} página(s) do PDF.")
    if len(falhas) == len(paginas):
        return _falha("PDF corrompido ou ilegível: nenhuma página pôde ser lida", total)
    if len(paginas) < total:
        avisos.append(f"Só as primeiras {len(paginas)} de {total} páginas foram lidas.")
    paginas = [_sem_carimbos(pagina) for pagina in _desfazer_ligaduras(paginas)]
    doc = _medir(DocumentoLido(paginas=paginas, total_paginas=total, avisos=avisos))
    if doc.parcial and doc.paginas_sem_texto:
        doc.avisos.append(
            f"{len(doc.paginas_sem_texto)} de {total} página(s) sem texto extraível (provável imagem)."
        )
    return doc


def ler_texto(texto: str) -> DocumentoLido:
    """Trata um texto já extraído; cada quebra de página (``\\f``) começa uma página."""
    if not isinstance(texto, str) or not any(ch.isalnum() for ch in texto):
        return _falha("texto vazio")
    cortado = len(texto) > MAX_CARACTERES
    paginas = [_sem_carimbos(pagina) for pagina in _desfazer_ligaduras(_arrumar(texto[:MAX_CARACTERES]).split("\f"))]
    if len(paginas) > 1 and not paginas[-1].strip():
        paginas.pop()  # o pdftotext termina cada página, inclusive a última, com \f
    total = len(paginas)
    avisos = ["O texto é grande demais e foi cortado."] if cortado else []
    if cortado:
        total += 1
    return _medir(DocumentoLido(paginas=paginas, total_paginas=total, avisos=avisos))
