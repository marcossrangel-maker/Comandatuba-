"""Lista de imóveis da Caixa Econômica Federal (SP), lida de um espelho público no GitHub.

Origem: repositório de terceiros ``xnetinho/caixa-imoveis`` (sem licença declarada), que
republica o CSV oficial byte a byte. O endereço de cada item é o link oficial de detalhe que
vem no próprio CSV.

Formato esperado: cp1252, delimitado por ``;``, sem aspas, primeira linha em branco, linha de
título com a data de geração, cabeçalho com 12 colunas e uma linha por imóvel. O arquivo é
recusado inteiro quando a assinatura, o cabeçalho ou a data não conferem, ou quando a lista
tem mais de :data:`IDADE_MAXIMA_DIAS` dias. Linhas isoladas com defeito são descartadas e
contadas em :attr:`CaixaEspelho.ignorados`.

A lista não traz datas de leilão nem informação de ocupação.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable, Iterator, Optional

from .. import municipios
from ..modelo import Imovel, Praca, agora, fazer_id
from ..rede import Cliente
from ..texto import sem_acento
from .base import Fonte, registrar

URL_ESPELHO = "https://raw.githubusercontent.com/xnetinho/caixa-imoveis/master/data/SP/imoveis.csv"

IDADE_MAXIMA_DIAS = 10          # acima disso a lista é recusada
IDADE_AVISO_DIAS = 4            # acima disso há aviso (cobre fim de semana prolongado)
TAMANHO_MINIMO_BYTES = 500
AREA_RURAL_M2 = 5_000.0         # terreno a partir do qual uma linha não urbana entra
AREA_PALAVRA_M2 = 500.0         # terreno mínimo para que uma palavra-chave conte

_COLUNAS = frozenset({
    "ndoimovel", "uf", "cidade", "bairro", "endereco", "preco", "valordeavaliacao",
    "desconto", "financiamento", "descricao", "modalidadedevenda", "linkdeacesso",
})
_TIPOS_SEMPRE = frozenset({"imovel rural", "gleba"})
# Apartamento, sala e loja nunca são rurais. Comercial, galpão e prédio só interessariam por
# escolha explícita de quem busca, e ficam de fora.
_TIPOS_FORA = frozenset({"apartamento", "sala", "loja", "comercial", "galpao", "predio"})

# A ordem importa: "venda online" não pode capturar "venda direta online".
_MODALIDADES = (
    ("venda direta online", "venda_direta"),
    ("venda online", "venda_direta"),
    ("licitacao aberta", "licitacao"),
    ("leilao sfi", "extrajudicial"),
)

_RE_DATA_GERACAO = re.compile(r"data de geracao:\s*;\s*(\d{2}/\d{2}/\d{4})")
_RE_DINHEIRO = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}")
_RE_DESCONTO = re.compile(r"\d{1,3}\.\d{1,2}")
_RE_DESCRICAO = re.compile(
    r"^(?P<tipo>[^,]+), (?P<total>[\d.]+) de área total, (?P<privativa>[\d.]+) de área privativa, "
    r"(?P<terreno>[\d.]+) de área do terreno(?P<resto>.*)$"
)
_RE_LINK = re.compile(
    r"https://venda-imoveis\.caixa\.gov\.br/\S*?[?&](?:hdnimovel|txtImovel)=(\d+)(?:&\S*)?"
)
_RE_BAIRRO_RURAL = re.compile(r"^(?:zona|area) rural\b|\(zona rural\)")
_RE_PALAVRA_RURAL = re.compile(
    r"\b(?:sitios?|chacaras?|fazendas?|estancias?|ranchos?|glebas?|zona rural|area rural|"
    r"estradas?|rodovias?|vicinal|km)\b"
)


class ErroListaCaixa(ValueError):
    """O arquivo recebido não pode ser aceito como lista vigente da Caixa."""


@dataclass(frozen=True)
class LinhaCaixa:
    numero: str
    cidade: str
    bairro: Optional[str]
    endereco: Optional[str]
    preco: Optional[float]
    avaliacao: Optional[float]
    desconto: Optional[float]
    financiamento: Optional[bool]
    tipo: str
    area_total_m2: Optional[float]
    area_privativa_m2: Optional[float]
    area_terreno_m2: Optional[float]
    complemento: Optional[str]      # cômodos, como a Caixa escreve
    modalidade: str                 # texto literal da Caixa
    link: str


@dataclass(frozen=True)
class ListaCaixa:
    data_geracao: date
    linhas: list[LinhaCaixa]
    ignoradas: int


# --------------------------------------------------------------------------- #
# Leitura do arquivo
# --------------------------------------------------------------------------- #

def _decodificar(conteudo: bytes) -> str:
    # UTF-8 estrito primeiro, para o caso de o espelho passar a converter o arquivo.
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            return conteudo.decode(codificacao)
        except UnicodeDecodeError:
            continue
    raise ErroListaCaixa("o arquivo não está em cp1252 nem em UTF-8")


def _chave_coluna(nome: str) -> str:
    return re.sub(r"[^a-z0-9]", "", sem_acento(nome))


def _espacos(texto: str) -> Optional[str]:
    return " ".join(texto.split()) or None


def _dinheiro(texto: str) -> Optional[float]:
    if not _RE_DINHEIRO.fullmatch(texto):
        return None
    valor = float(texto.replace(".", "").replace(",", "."))
    return valor if valor > 0 else None


def _area_m2(texto: str) -> Optional[float]:
    """Área com ponto decimal. ``0.00`` significa "não informada"."""
    try:
        valor = float(texto)
    except ValueError:
        return None
    return valor if valor > 0 else None


def _montar_linha(campos: dict[str, str]) -> Optional[tuple[LinhaCaixa, bool]]:
    """``(linha, descrição_no_padrão)``; ``None`` se a linha não puder ser aproveitada."""
    if campos["uf"].upper() != "SP":
        return None
    link = campos["linkdeacesso"]
    achado = _RE_LINK.fullmatch(link)
    if not achado:
        return None
    numero = achado.group(1).lstrip("0")
    coluna = campos["ndoimovel"]
    # Se a coluna for legível, precisa concordar com o link.
    if not numero or (coluna.isdigit() and coluna.lstrip("0") != numero):
        return None

    descricao = campos["descricao"]
    padrao = _RE_DESCRICAO.match(descricao)
    if padrao:
        tipo = padrao["tipo"].strip()
        areas = tuple(_area_m2(padrao[g]) for g in ("total", "privativa", "terreno"))
        complemento = _espacos(padrao["resto"].strip(" ,.").replace("a.serv", "área de serviço"))
    else:
        tipo = descricao.split(",")[0].strip(" .")
        areas, complemento = (None, None, None), None
    if not tipo or not campos["cidade"]:
        return None

    desconto = campos["desconto"]
    linha = LinhaCaixa(
        numero=numero,
        cidade=" ".join(campos["cidade"].split()),
        bairro=_espacos(campos["bairro"]),
        endereco=_espacos(campos["endereco"]),
        preco=_dinheiro(campos["preco"]),
        avaliacao=_dinheiro(campos["valordeavaliacao"]),
        desconto=float(desconto) if _RE_DESCONTO.fullmatch(desconto) else None,
        financiamento={"sim": True, "nao": False}.get(sem_acento(campos["financiamento"])),
        tipo=tipo,
        area_total_m2=areas[0],
        area_privativa_m2=areas[1],
        area_terreno_m2=areas[2],
        complemento=complemento,
        modalidade=" ".join(campos["modalidadedevenda"].split()),
        link=link,
    )
    return linha, padrao is not None


def ler_lista(conteudo: bytes) -> ListaCaixa:
    """Valida e lê o CSV. Levanta :class:`ErroListaCaixa` se o arquivo não for confiável."""
    inicio = conteudo.lstrip()[:4000].lower()
    if inicio.startswith((b"<", b"\xef\xbb\xbf<")) or any(
            marca in inicio for marca in (b"<html", b"<!doctype", b"radware", b"captcha")):
        raise ErroListaCaixa("a resposta é uma página HTML (ou de bloqueio), não o CSV")
    if len(conteudo) < TAMANHO_MINIMO_BYTES:
        raise ErroListaCaixa(f"arquivo pequeno demais ({len(conteudo)} bytes)")

    texto = _decodificar(conteudo).replace("\r\n", "\n").replace("\r", "\n")
    nao_vazias = [linha for linha in texto.split("\n") if linha.strip()]
    if len(nao_vazias) < 3 or "lista de im" not in sem_acento(nao_vazias[0]):
        raise ErroListaCaixa("assinatura 'Lista de Imóveis da Caixa' ausente ou lista sem imóveis")

    achado = _RE_DATA_GERACAO.search(sem_acento(nao_vazias[0]))
    if not achado:
        raise ErroListaCaixa("a linha de título não traz a data de geração")
    try:
        data_geracao = datetime.strptime(achado.group(1), "%d/%m/%Y").date()
    except ValueError:
        raise ErroListaCaixa(f"data de geração inválida: {achado.group(1)}") from None

    colunas = [_chave_coluna(c) for c in nao_vazias[1].split(";")]
    if len(colunas) != len(_COLUNAS) or set(colunas) != _COLUNAS:
        raise ErroListaCaixa(
            f"cabeçalho diferente do esperado ({len(colunas)} colunas: {', '.join(colunas)})")

    linhas: list[LinhaCaixa] = []
    vistos: set[str] = set()
    ignoradas = fora_do_padrao = 0
    dados = nao_vazias[2:]
    for bruta in dados:
        valores = [v.strip() for v in bruta.split(";")]  # o arquivo não usa aspas
        lida = _montar_linha(dict(zip(colunas, valores))) if len(valores) == len(colunas) else None
        if lida is None or lida[0].numero in vistos:
            ignoradas += 1
            continue
        vistos.add(lida[0].numero)
        fora_do_padrao += not lida[1]
        linhas.append(lida[0])

    # Um registro ruim é descartado; muitos indicam arquivo truncado ou formato novo.
    if not linhas or ignoradas > max(1, int(0.005 * len(dados))):
        raise ErroListaCaixa(f"{ignoradas} de {len(dados)} linhas fora do padrão")
    if fora_do_padrao > max(1, int(0.05 * len(linhas))):
        raise ErroListaCaixa(
            f"o formato da coluna Descrição mudou ({fora_do_padrao} de {len(linhas)} linhas)")
    return ListaCaixa(data_geracao, linhas, ignoradas)


# --------------------------------------------------------------------------- #
# Pré-seleção rural e conversão
# --------------------------------------------------------------------------- #

def motivo_rural(linha: LinhaCaixa) -> Optional[str]:
    """Por que a linha merece ser classificada como possível imóvel rural (``None`` se não)."""
    tipo = sem_acento(linha.tipo)
    if tipo in _TIPOS_SEMPRE:
        return "tipo"
    if tipo in _TIPOS_FORA:
        return None
    if _RE_BAIRRO_RURAL.search(sem_acento(linha.bairro)):
        return "bairro"
    terreno = linha.area_terreno_m2 or 0.0
    if terreno >= AREA_RURAL_M2:
        return "area"
    local = f"{sem_acento(linha.endereco)} | {sem_acento(linha.bairro)}"
    if terreno >= AREA_PALAVRA_M2 and _RE_PALAVRA_RURAL.search(local):
        return "palavra"
    return None


def _numero_br(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _nome_proprio(texto: str) -> str:
    palavras = texto.lower().split()
    return " ".join(p if i and p in ("de", "da", "do", "das", "dos", "e") else p[:1].upper() + p[1:]
                    for i, p in enumerate(palavras))


def _descrever(linha: LinhaCaixa, data_geracao: date) -> str:
    partes = [f"Tipo na lista da Caixa: {linha.tipo}"]
    # O rótulo "construída" impede que metragem de construção seja lida como área de terra.
    if linha.area_terreno_m2:
        partes.append(f"Área do terreno: {_numero_br(linha.area_terreno_m2)} m²")
    if linha.area_privativa_m2:
        partes.append(f"Área construída de {_numero_br(linha.area_privativa_m2)} m² (privativa)")
    if linha.area_total_m2:
        partes.append(f"Área construída total de {_numero_br(linha.area_total_m2)} m²")
    if linha.complemento:
        partes.append(f"Cômodos: {linha.complemento}")
    local = linha.endereco or ""
    if linha.bairro:
        local = f"{local}, bairro {linha.bairro}" if local else f"bairro {linha.bairro}"
    if local:
        partes.append(f"Endereço: {local}")
    if linha.modalidade:
        partes.append(f"Modalidade de venda: {linha.modalidade}")
    financiamento = {True: "Sim", False: "Não"}.get(linha.financiamento)
    if financiamento:
        partes.append(f"Aceita financiamento, segundo a lista: {financiamento}")
    if linha.desconto is not None:
        partes.append(f"Desconto informado na lista: {_numero_br(linha.desconto)}%")
    if sem_acento(linha.modalidade).startswith("leilao sfi"):
        partes.append("A lista não informa a qual dos leilões o preço se refere; confira o edital")
    partes.append(
        f"Lista gerada em {data_geracao:%d/%m/%Y}, sem datas de venda ou de leilão; "
        "confira na página oficial")
    return ". ".join(p.rstrip(". ") for p in partes) + "."


def para_imovel(linha: LinhaCaixa, data_geracao: date) -> Imovel:
    """Converte uma linha da lista em candidato (classificação e localização vêm depois)."""
    municipio = municipios.achar(linha.cidade)
    titulo = f"{linha.tipo} em {municipio['nome'] if municipio else _nome_proprio(linha.cidade)}"
    if linha.bairro:
        titulo += f", bairro {_nome_proprio(linha.bairro)}"

    modalidade_norm = sem_acento(linha.modalidade)
    modalidade = next((m for prefixo, m in _MODALIDADES if modalidade_norm.startswith(prefixo)),
                      "outro")
    terreno = linha.area_terreno_m2
    return Imovel(
        id=fazer_id(CaixaEspelho.id, linha.numero),
        fonte=CaixaEspelho.id,
        url=linha.link,
        titulo=titulo,
        descricao=_descrever(linha, data_geracao),
        municipio=linha.cidade,
        bairro=linha.bairro,
        endereco=linha.endereco,
        area_ha=round(terreno / 10_000, 4) if terreno else None,
        area_texto=f"{_numero_br(terreno)} m² de terreno" if terreno else None,
        area_construida_m2=linha.area_privativa_m2 or linha.area_total_m2,
        modalidade=modalidade,
        origem="Caixa Econômica Federal",
        avaliacao=linha.avaliacao,
        # Sem data: pelo contrato de dados, a praça segue aberta enquanto estiver na lista.
        pracas=[Praca(n=1, data=None, lance_min=linha.preco)],
        aceita_financiamento=linha.financiamento,
        categoria_fonte=linha.tipo,
    )


@registrar
class CaixaEspelho(Fonte):
    id = "caixa"
    nome = "Caixa Econômica Federal (lista de imóveis, via espelho público)"
    url_base = "https://venda-imoveis.caixa.gov.br"
    prioridade = 40
    modalidades = ("extrajudicial", "licitacao", "venda_direta")

    def __init__(self, relogio: Callable[[], datetime] = agora):
        self.relogio = relogio
        self.aviso: Optional[str] = None
        self.ignorados = 0

    def coletar(self, cliente: Cliente) -> Iterator[Imovel]:
        self.aviso, self.ignorados = None, 0
        lista = ler_lista(cliente.get_bytes(URL_ESPELHO))

        idade = (self.relogio().date() - lista.data_geracao).days
        gerada = f"{lista.data_geracao:%d/%m/%Y}"
        if idade > IDADE_MAXIMA_DIAS:
            raise ErroListaCaixa(
                f"lista desatualizada: gerada em {gerada}, há {idade} dias "
                f"(limite de {IDADE_MAXIMA_DIAS}); o espelho pode ter parado")
        if idade < -1:
            raise ErroListaCaixa(f"data de geração no futuro: {gerada}")

        self.ignorados = lista.ignoradas
        avisos = []
        if idade > IDADE_AVISO_DIAS:
            avisos.append(f"lista gerada há {idade} dias ({gerada})")

        for linha in lista.linhas:
            if not motivo_rural(linha):
                continue
            try:
                imovel = para_imovel(linha, lista.data_geracao)
            except Exception:  # um registro estranho não derruba a fonte
                self.ignorados += 1
                continue
            yield imovel

        if self.ignorados:
            avisos.append(f"{self.ignorados} linha(s) descartada(s) por defeito")
        self.aviso = "; ".join(avisos) or None
