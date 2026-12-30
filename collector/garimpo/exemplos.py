"""Gerador determinístico de dados FICTÍCIOS de demonstração.

Serve para mostrar o app, o widget e o relatório sem depender de coleta real. Todo registro tem
``url`` no domínio reservado ``exemplo.invalid``, fontes com prefixo ``exemplo-`` e descrição
terminada em :data:`AVISO`. Nenhuma pessoa ou empresa citada existe.

A mesma combinação de ``agora``, ``quantidade`` e ``semente`` produz exatamente os mesmos
registros. As datas são sempre relativas a ``agora``.
"""
from __future__ import annotations

import copy
import math
import random
from datetime import datetime, time, timedelta
from typing import Any, Optional

from . import municipios
from .modelo import BRT, Documento, Imovel, Praca, de_iso, fazer_id, iso

AVISO = "(Registro fictício para demonstração.)"
BASE_URL = "https://exemplo.invalid"

FONTES_EXEMPLO = {
    "exemplo-leiloeiro": "Leiloeiro Exemplo",
    "exemplo-banco": "Banco Exemplo",
    "exemplo-judicial": "Judicial Exemplo",
}

# Conferência na página do leiloeiro (bloco ``oficial``): nome de um site com leitor próprio e domínio de
# um site sem leitor, ambos fictícios.
SITE_EXEMPLO = "Leilões Exemplo"
DOMINIO_EXEMPLO = "exemplo.invalid"

DUPLICATAS = 6
LIMITE_PERTO_KM = 250
FRACAO_PERTO = 0.70

_MUNICIPIOS = (
    # até cerca de 250 km da capital
    "Atibaia", "Bragança Paulista", "Piracaia", "Joanópolis", "Nazaré Paulista", "Ibiúna",
    "São Roque", "Mairinque", "Itu", "Cabreúva", "Jundiaí", "Itatiba", "Morungaba", "Amparo",
    "Serra Negra", "Socorro", "Águas de Lindóia", "Monte Alegre do Sul", "Pedra Bela",
    "São Luiz do Paraitinga", "Cunha", "Paraibuna", "Natividade da Serra",
    "São Bento do Sapucaí", "Santo Antônio do Pinhal", "Campos do Jordão", "Guararema",
    "Santa Isabel", "Igaratá", "Juquitiba", "São Lourenço da Serra", "Piedade", "Pilar do Sul",
    "Tapiraí", "Botucatu", "Avaré", "Brotas", "Analândia", "São Pedro", "Águas de São Pedro",
    "Itirapina", "Porto Feliz", "Tatuí", "Capão Bonito", "Lindóia", "Pinhalzinho",
    "Bom Jesus dos Perdões", "Salesópolis", "Lagoinha", "Redenção da Serra", "Iporanga",
    "Registro",
    # regiões mais distantes
    "Ribeirão Preto", "Franca", "São José do Rio Preto", "Presidente Prudente", "Marília",
    "Bauru", "Araçatuba", "Itapeva", "Assis", "Ourinhos", "Barretos", "Catanduva",
    "Votuporanga", "Fernandópolis", "Jales", "Andradina", "Dracena", "Adamantina", "Tupã",
    "Lins", "Itararé", "Apiaí",
)

_TIPOS_PESOS = (
    ("sitio", 0.30), ("chacara", 0.26), ("fazenda", 0.14), ("gleba", 0.10),
    ("area_rural", 0.10), ("haras", 0.05), ("terreno", 0.05),
)
_MODALIDADES_PESOS = (
    ("judicial", 0.55), ("extrajudicial", 0.25), ("venda_direta", 0.12), ("licitacao", 0.08),
)
_DATAS_PESOS = (
    ("passado", 0.12), ("hoje", 0.04), ("proximos", 0.10), ("sem_data", 0.10), ("futuro", 0.64),
)
# faixa de área por tipo, em hectares
_AREAS = {
    "chacara": (0.1, 3.0),
    "sitio": (2.0, 40.0),
    "fazenda": (40.0, 2000.0),
    "haras": (5.0, 80.0),
    "gleba": (1.0, 100.0),
    "area_rural": (1.0, 100.0),
    "terreno": (0.1, 0.19),  # lote maior que isso já é lido como área rural
}
PRECO_HA_MIN = 25_000.0
PRECO_HA_MAX = 600_000.0

_BAIRROS = (
    "Bairro do Córrego Fundo", "Bairro dos Pinheiros", "Bairro Água Clara", "Bairro do Ribeirão",
    "Bairro Boa Esperança", "Bairro da Pedra Branca", "Bairro do Moinho", "Bairro Três Barras",
    "Bairro da Cachoeirinha", "Bairro do Rio Abaixo", "Bairro dos Ipês", "Bairro Pedra Grande",
)
_NATUREZA = (
    "nascente própria", "córrego nos fundos", "pequena represa", "açude para criação de peixes",
    "trecho de mata nativa", "pomar formado", "vista para as montanhas", "pastagem formada",
    "energia elétrica na propriedade", "poço artesiano", "topografia suavemente ondulada",
    "área plana apta ao plantio",
)
# (frase, área construída mínima, máxima, valor por m²)
_BENFEITORIAS = {
    "casa": ("casa sede", 90, 380, 2200.0),
    "caseiro": ("casa de caseiro", 45, 90, 1400.0),
    "galpao": ("galpão", 80, 500, 700.0),
    "curral": ("curral", 60, 300, 350.0),
    "baias": ("baias e picadeiro", 150, 600, 900.0),
}
# (chave, frase). Cada frase aciona um sinal de atenção.
_RISCOS = (
    ("fracao", "O leilão recai sobre a fração ideal de 50% do imóvel (parte ideal)."),
    ("posse", "São vendidos apenas os direitos possessórios sobre a área, e não a propriedade."),
    ("ocupado", "Imóvel ocupado. A desocupação correrá por conta do arrematante."),
    ("arrendamento", "Há contrato de arrendamento rural em vigor sobre parte da área."),
    ("debitos", "Débitos de ITR e de energia em atraso ficam por conta do arrematante."),
    ("usufruto", "Venda da nua-propriedade: consta usufruto vitalício em favor de terceiro."),
    ("embargo", "Consta embargo ambiental sobre parte da área, conforme o edital."),
)
_FRACAO_RISCO = 0.20


def _cotas(rng: random.Random, n: int, pesos: tuple) -> list:
    """Lista com ``n`` itens nas proporções de ``pesos`` (maiores restos), embaralhada."""
    exatos = [(valor, peso * n) for valor, peso in pesos]
    contagem = {valor: int(x) for valor, x in exatos}
    faltam = n - sum(contagem.values())
    por_resto = sorted(range(len(exatos)), key=lambda i: (-(exatos[i][1] % 1), i))
    for i in por_resto[:faltam]:
        contagem[exatos[i][0]] += 1
    saida = [valor for valor, _ in pesos for _ in range(contagem[valor])]
    rng.shuffle(saida)
    return saida


class _Rodizio:
    """Percorre uma lista embaralhada antes de repetir, para espalhar os municípios."""

    def __init__(self, rng: random.Random, itens: list) -> None:
        self._rng = rng
        self._itens = itens
        self._fila: list = []

    def proximo(self) -> Any:
        if not self._fila:
            self._fila = list(self._itens)
            self._rng.shuffle(self._fila)
        return self._fila.pop()


def _pools_de_municipios(rng: random.Random) -> tuple[_Rodizio, _Rodizio]:
    perto, longe = [], []
    for nome in _MUNICIPIOS:
        m = municipios.achar(nome)
        if m is None:
            raise ValueError(f"município de exemplo fora da tabela do IBGE: {nome}")
        (perto if m["dist_capital_km"] <= LIMITE_PERTO_KM else longe).append(m)
    return _Rodizio(rng, perto), _Rodizio(rng, longe)


def _numero_br(valor: float, casas: int = 2) -> str:
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _area(rng: random.Random, tipo: str, dist: float) -> tuple[float, str]:
    """Sorteia a área (distribuição log-uniforme) e o modo como o anúncio a escreve."""
    minimo, maximo = _AREAS[tipo]
    if tipo == "fazenda" and dist <= LIMITE_PERTO_KM:
        maximo = 400.0  # fazendas enormes perto da capital seriam implausíveis
    ha = math.exp(rng.uniform(math.log(minimo), math.log(maximo)))
    formato = rng.random()
    if ha >= 4.84 and tipo in ("sitio", "fazenda", "gleba") and formato < 0.20:
        alqueires = max(1, int(ha / 2.42))
        ha_alq = round(alqueires * 2.42, 4)
        if minimo <= ha_alq <= maximo:
            plural = "alqueires paulistas" if alqueires > 1 else "alqueire paulista"
            return ha_alq, f"{_numero_br(alqueires, 0)} {plural}"
    if ha < 3 or tipo == "terreno":
        m2 = int(round(ha * 10_000, -1))
        return m2 / 10_000, f"{_numero_br(m2, 0)} m²"
    ha = round(ha, 2)
    return ha, f"{_numero_br(ha)} ha"


def _preco_por_ha(rng: random.Random, area_ha: float, dist: float) -> float:
    """R$/ha: cai com a distância da capital e com o tamanho da área."""
    base = 45_000 + 300_000 * math.exp(-dist / 110)
    fator_tamanho = (max(area_ha, 0.1) / 10) ** -0.22
    return min(PRECO_HA_MAX, max(PRECO_HA_MIN, base * fator_tamanho * rng.uniform(0.75, 1.3)))


def _benfeitorias(rng: random.Random, tipo: str) -> list[tuple[str, int, float]]:
    """Lista de (nome, m², valor) das construções. Pode ser vazia."""
    if tipo == "terreno" or (tipo != "haras" and rng.random() < 0.30):
        return []
    if tipo == "haras":
        chaves = ["casa", "baias", "galpao"]
    elif tipo == "chacara":
        chaves = ["casa"] + (["caseiro"] if rng.random() < 0.25 else [])
    else:
        chaves = ["casa"]
        for chave, chance in (("caseiro", 0.5), ("galpao", 0.4), ("curral", 0.45)):
            if rng.random() < chance:
                chaves.append(chave)
    saida = []
    for chave in chaves:
        nome, a, b, valor_m2 = _BENFEITORIAS[chave]
        m2 = rng.randrange(a, b + 1, 5)
        saida.append((nome, m2, m2 * valor_m2))
    return saida


def _cnj(rng: random.Random, ano: int, sequencial: int) -> str:
    """Número no padrão CNJ (TJSP, J=8, TR=26) com dígito válido e foro fictício (99xx)."""
    n = f"{1_000_000 + sequencial * 37 % 9_000_000:07d}"
    foro = f"{9900 + rng.randrange(100):04d}"
    dv = 98 - (int(f"{n}{ano:04d}826{foro}") * 100) % 97
    return f"{n}-{dv:02d}.{ano:04d}.8.26.{foro}"


def _momento(agora: datetime, dias: int, hora: int) -> datetime:
    return datetime.combine(agora.date() + timedelta(days=dias), time(hora, 0), tzinfo=BRT)


def _data_alvo(rng: random.Random, agora: datetime, categoria: str, dias_passado: int) -> Optional[datetime]:
    """Data da praça que interessa (a próxima, ou a última quando já passou)."""
    hora = rng.choice((10, 11, 13, 14, 15, 16))
    if categoria == "passado":
        return _momento(agora, -dias_passado, hora)
    if categoria == "hoje":
        alvo = (agora + timedelta(hours=rng.randint(2, 6))).replace(minute=0, second=0)
        if alvo.date() != agora.date():
            alvo = agora.replace(hour=23, minute=59, second=59)
        return alvo
    if categoria == "proximos":
        return _momento(agora, rng.randint(1, 5), hora)
    if categoria == "futuro":
        return _momento(agora, rng.randint(6, 60), hora)
    return None


def _arredondar(valor: float) -> float:
    return float(round(valor, -2))


def _pracas(
    rng: random.Random,
    agora: datetime,
    modalidade: str,
    categoria: str,
    avaliacao: float,
    dias_passado: int,
) -> list[Praca]:
    alvo = _data_alvo(rng, agora, categoria, dias_passado)

    if modalidade in ("venda_direta", "licitacao"):
        fator = rng.uniform(0.55, 0.95)
        return [Praca(n=0, data=iso(alvo), lance_min=_arredondar(avaliacao * fator))]

    if modalidade == "judicial":
        lance_1 = avaliacao
        lance_2 = _arredondar(avaliacao * rng.uniform(0.50, 0.60))
        intervalo_min, intervalo_max = 14, 30
    else:  # extrajudicial: o 2º leilão segue o valor da dívida, às vezes acima da avaliação
        lance_1 = avaliacao
        fator = rng.uniform(1.03, 1.18) if rng.random() < 0.10 else rng.uniform(0.42, 0.85)
        lance_2 = _arredondar(avaliacao * fator)
        intervalo_min, intervalo_max = 3, 15

    data_1: Optional[datetime] = alvo
    data_2: Optional[datetime] = None
    if categoria == "passado":
        data_2 = alvo
        data_1 = alvo - timedelta(days=rng.randint(intervalo_min, intervalo_max))
    elif alvo is not None:
        intervalo = rng.randint(intervalo_min, intervalo_max)
        dias_ate = (alvo.date() - agora.date()).days
        if dias_ate < intervalo_max and rng.random() < 0.5:
            # a 1ª praça já passou e a data sorteada é a da 2ª
            intervalo = max(intervalo, dias_ate + rng.randint(1, 8))
            data_1, data_2 = alvo - timedelta(days=intervalo), alvo
        else:
            data_2 = alvo + timedelta(days=intervalo)
    elif rng.random() < 0.3:
        lance_2 = None  # edital ainda sem o valor da 2ª praça

    return [Praca(n=1, data=iso(data_1), lance_min=lance_1),
            Praca(n=2, data=iso(data_2), lance_min=lance_2)]


def _titulo(rng: random.Random, tipo: str, area_texto: str, cidade: str, itens: list[str]) -> str:
    extra = " e casa sede" if "casa sede" in itens else ""
    if tipo == "terreno":
        return f"Terreno de {area_texto} em loteamento de chácaras, {cidade}/SP"
    nomes = {
        "fazenda": ("Fazenda", "Fazenda rural"),
        "sitio": ("Sítio", "Sítio rural"),
        "chacara": ("Chácara", "Chácara rural"),
        "haras": ("Haras", "Haras completo"),
        "gleba": ("Gleba de terras", "Gleba rural"),
        "area_rural": ("Imóvel rural", "Área rural"),
    }[tipo]
    nome = rng.choice(nomes)
    modelos = (
        f"{nome} com {area_texto}{extra} em {cidade}/SP",
        f"{nome} de {area_texto}{extra}, município de {cidade}/SP",
        f"{nome} em {cidade}/SP com {area_texto}{extra}",
    )
    return rng.choice(modelos)


def _descricao(
    rng: random.Random,
    tipo: str,
    modalidade: str,
    area_texto: str,
    area_ha: float,
    cidade: str,
    bairro: str,
    itens: list[tuple[str, int, float]],
    ocupacao: Optional[str],
    risco: Optional[tuple[str, str]],
) -> str:
    abertura = {
        "fazenda": "Fazenda",
        "sitio": "Sítio",
        "chacara": "Chácara",
        "haras": "Haras",
        "gleba": "Gleba de terras",
        "area_rural": "Imóvel rural",
        "terreno": "Lote",
    }[tipo]
    artigo_localizado = "localizado" if tipo not in ("fazenda", "chacara", "gleba") else "localizada"
    equivalencia = "" if area_texto.endswith(" ha") else f" ({_numero_br(area_ha)} ha)"
    partes = [f"{abertura} com área total de {area_texto}{equivalencia}, {artigo_localizado} no "
              f"{bairro}, zona rural de {cidade}/SP."]
    if tipo == "terreno":
        partes = [f"Lote com {area_texto} em loteamento de chácaras no {bairro}, em {cidade}/SP, "
                  "com acesso por estrada municipal."]
    else:
        piso = rng.choice(("estrada de terra em bom estado", "asfalto e um trecho final de terra"))
        partes.append(f"Acesso por {piso}, a {rng.randint(3, 22)} km do centro.")
    if itens:
        lista = ", ".join(nome for nome, _, _ in itens)
        total = sum(m2 for _, m2, _ in itens)
        partes.append(f"Benfeitorias: {lista}. Área construída de {_numero_br(total, 0)} m².")
    if tipo != "terreno":
        atributos = rng.sample(_NATUREZA, rng.randint(2, 4))
        partes.append("Conta com " + ", ".join(atributos[:-1]) + " e " + atributos[-1] + ".")
    if ocupacao == "desocupado":
        partes.append("Imóvel desocupado.")
    partes.append({
        "judicial": "Venda em leilão judicial eletrônico, conforme as condições do edital.",
        "extrajudicial": "Leilão extrajudicial de bem consolidado em favor do credor fiduciário.",
        "venda_direta": "Venda direta pelo banco, com proposta pelo site até o encerramento.",
        "licitacao": "Licitação para alienação de imóvel de órgão público fictício.",
    }[modalidade])
    if risco:
        partes.append(risco[1])
    partes.append(AVISO)
    return " ".join(partes)


def _docs(rng: random.Random, n: int, modalidade: str) -> list[Documento]:
    docs = [Documento("edital", f"{BASE_URL}/doc/{n}/edital.pdf", "Edital")]
    if rng.random() < 0.7:
        docs.append(Documento("matricula", f"{BASE_URL}/doc/{n}/matricula.pdf", "Matrícula"))
    if modalidade == "judicial" and rng.random() < 0.6:
        docs.append(Documento("laudo", f"{BASE_URL}/doc/{n}/laudo.pdf", "Laudo de avaliação"))
    return docs


def _criar_base(agora: datetime, quantidade: int, rng: random.Random) -> list[Imovel]:
    tipos = _cotas(rng, quantidade, _TIPOS_PESOS)
    modalidades = _cotas(rng, quantidade, _MODALIDADES_PESOS)
    categorias = _cotas(rng, quantidade, _DATAS_PESOS)
    zonas = _cotas(rng, quantidade, (("perto", FRACAO_PERTO), ("longe", 1 - FRACAO_PERTO)))
    perto, longe = _pools_de_municipios(rng)

    # situação: cerca de 8% saem de "aberto"; os demais vencidos ficam "encerrado"
    status = ["encerrado" if c == "passado" else "aberto" for c in categorias]
    vencidos = [i for i, c in enumerate(categorias) if c == "passado"]
    for i in rng.sample(vencidos, min(len(vencidos), round(quantidade * 0.03))):
        status[i] = "arrematado"
    futuros = [i for i, c in enumerate(categorias) if c in ("futuro", "sem_data")]
    n_suspensos, n_removidos = round(quantidade * 0.03), round(quantidade * 0.02)
    retirados = rng.sample(futuros, min(len(futuros), n_suspensos + n_removidos))
    for ordem, i in enumerate(retirados):
        status[i] = "suspenso" if ordem < n_suspensos else "removido"

    # cerca de 12% apareceram nos últimos 3 dias
    candidatos_novos = [i for i, s in enumerate(status) if s == "aberto"]
    novos = set(rng.sample(candidatos_novos, min(len(candidatos_novos), round(quantidade * 0.12))))

    com_risco = rng.sample(range(quantidade), round(quantidade * _FRACAO_RISCO))
    primeiro_risco = rng.randrange(len(_RISCOS))
    riscos = {i: _RISCOS[(primeiro_risco + k) % len(_RISCOS)] for k, i in enumerate(com_risco)}

    imoveis = []
    for i in range(quantidade):
        n = i + 1
        tipo, modalidade, categoria = tipos[i], modalidades[i], categorias[i]
        m = (perto if zonas[i] == "perto" else longe).proximo()
        cidade, dist = m["nome"], float(m["dist_capital_km"])
        bairro = rng.choice(_BAIRROS)
        area_ha, area_texto = _area(rng, tipo, dist)
        itens = _benfeitorias(rng, tipo)

        preco_ha = _preco_por_ha(rng, area_ha, dist)
        # os limites de R$/ha valem para a terra; as construções somam por fora
        valor = preco_ha * area_ha + sum(v for _, _, v in itens)
        avaliacao = _arredondar(valor)

        risco = riscos.get(i)
        chave_risco = risco[0] if risco else None
        if chave_risco == "ocupado":
            ocupacao: Optional[str] = "ocupado"
        else:
            ocupacao = "desocupado" if rng.random() < 0.45 else None

        dias_passado = rng.randint(1, 25)
        pracas = _pracas(rng, agora, modalidade, categoria, avaliacao, dias_passado)

        if i in novos:
            idade = rng.randint(0, 2)
        elif categoria == "passado":
            idade = rng.randint(max(4, dias_passado + 1), 40)
        else:
            idade = rng.randint(3 if status[i] == "aberto" else 4, 40)
        primeira = agora.date() - timedelta(days=idade)
        visto = agora.date()
        if status[i] == "removido":
            visto -= timedelta(days=rng.randint(1, 3))
        atualizado = primeira + timedelta(days=rng.randint(0, (visto - primeira).days))

        if modalidade == "judicial":
            fonte = "exemplo-judicial" if rng.random() < 0.75 else "exemplo-leiloeiro"
        elif modalidade == "extrajudicial":
            fonte = "exemplo-banco" if rng.random() < 0.6 else "exemplo-leiloeiro"
        elif modalidade == "venda_direta":
            fonte = "exemplo-banco"
        else:
            fonte = "exemplo-leiloeiro"

        im = Imovel(
            id=fazer_id(fonte, 1000 + n),
            fonte=fonte,
            url=f"{BASE_URL}/lote/{n}",
            titulo=_titulo(rng, tipo, area_texto, cidade, [nome for nome, _, _ in itens]),
            descricao=_descricao(rng, tipo, modalidade, area_texto, area_ha, cidade, bairro,
                                 itens, ocupacao, risco),
            tipo=tipo,
            confianca_rural=0.4 if tipo == "terreno" else round(rng.uniform(0.8, 0.98), 2),
            municipio=cidade,
            ibge=int(m["ibge"]),
            bairro=bairro,
            lat=m["lat"],
            lon=m["lon"],
            geo_precisao="municipio",
            dist_capital_km=int(round(dist)),
            mesorregiao=m["mesorregiao"],
            area_ha=area_ha,
            area_texto=area_texto,
            area_construida_m2=float(sum(m2 for _, m2, _ in itens)) if itens else None,
            modalidade=modalidade,
            origem={
                "judicial": f"Vara Cível de Exemplo, comarca de {cidade}",
                "extrajudicial": "Banco Exemplo",
                "venda_direta": "Banco Exemplo",
                "licitacao": "Órgão Público Exemplo",
            }[modalidade],
            leiloeiro="Leiloeiro Exemplo" if modalidade != "venda_direta" else None,
            processo=_cnj(rng, agora.year - rng.randint(2, 9), n) if modalidade == "judicial" else None,
            avaliacao=avaliacao,
            pracas=pracas,
            aceita_parcelamento=rng.random() < 0.5 if modalidade == "judicial" else None,
            aceita_financiamento=rng.random() < 0.4 if modalidade == "venda_direta" else None,
            ocupacao=ocupacao,
            matricula=None if chave_risco == "posse" else str(10_000 + n * 13),
            cartorio=None if chave_risco == "posse" else f"Registro de Imóveis Exemplo de {cidade}",
            fotos=[f"{BASE_URL}/foto/{n}.jpg"] if i % 5 in (1, 3) else [],
            docs=_docs(rng, n, modalidade),
            status=status[i],
            primeira_vez=primeira.isoformat(),
            visto_em=visto.isoformat(),
            atualizado_em=atualizado.isoformat(),
        )
        imoveis.append(im)
    return imoveis


def _duplicar(imoveis: list[Imovel], quantas: int, rng: random.Random) -> list[Imovel]:
    """Repete lotes judiciais como se outro site os anunciasse (para exercitar a deduplicação)."""
    if quantas <= 0:
        return []
    preferidos = [im for im in imoveis
                  if im.fonte == "exemplo-judicial" and im.status == "aberto"]
    reserva = [im for im in imoveis if im not in preferidos]
    escolhidos = rng.sample(preferidos, min(quantas, len(preferidos)))
    escolhidos += rng.sample(reserva, quantas - len(escolhidos))

    copias = []
    for k, original in enumerate(escolhidos, start=1):
        n = len(imoveis) + k
        dup = copy.deepcopy(original)
        dup.fonte = "exemplo-leiloeiro" if original.fonte != "exemplo-leiloeiro" else "exemplo-banco"
        dup.id = fazer_id(dup.fonte, 1000 + n)
        dup.url = f"{BASE_URL}/lote/{n}"
        dup.descricao = "Lote anunciado também por leiloeiro credenciado. " + original.descricao
        copias.append(dup)
    return copias


def gerar_exemplos(agora: datetime, quantidade: int = 160, semente: int = 7) -> list[Imovel]:
    """Gera ``quantidade`` registros fictícios, datados em relação a ``agora``.

    Dentro do total há até :data:`DUPLICATAS` anúncios repetidos em outra fonte. Quando
    ``garimpo.enriquecer`` existe, cada registro passa por ele, para que campos derivados, sinais
    e notas sejam os de verdade.
    """
    if quantidade < 0:
        raise ValueError("a quantidade não pode ser negativa")
    if agora.tzinfo is None:
        agora = agora.replace(tzinfo=BRT)
    agora = agora.astimezone(BRT).replace(microsecond=0)

    rng = random.Random(semente)
    n_duplicatas = min(DUPLICATAS, quantidade // 8)
    imoveis = _criar_base(agora, quantidade - n_duplicatas, rng)
    imoveis += _duplicar(imoveis, n_duplicatas, rng)

    try:
        from .enriquecer import enriquecer
    except ModuleNotFoundError as erro:
        if erro.name != f"{__package__}.enriquecer":
            raise
        return imoveis

    saida = []
    for im in imoveis:
        enriquecido = enriquecer(copy.deepcopy(im), agora)
        # o coletor real descarta o que não reconhece como rural; na demonstração o registro
        # fica como foi gerado, para que o total pedido seja respeitado
        saida.append(enriquecido if enriquecido is not None else im)
    return saida


def acrescentar_divergencias(imoveis: list[Imovel], agora: datetime) -> Optional[Imovel]:
    """Dá a um imóvel já reunido mais dois anúncios que discordam dele, um no preço e outro na data.

    É o último passo da demonstração: altera só esse registro (o primeiro aberto, por id, que já
    tenha outro anúncio, praça futura e preço) e não usa números aleatórios. Devolve o registro, ou
    ``None`` se nenhum serve.
    """
    from .enriquecer import recalcular_derivados

    for posicao, im in enumerate(imoveis):
        quando = de_iso(im.proxima_data) if im.proxima_data else None
        if (im.status != "aberto" or not im.outras_fontes or not im.lance_min or quando is None
                or (quando - agora).days < 3):
            continue
        novo = copy.deepcopy(im)
        fonte = novo.outras_fontes[0]["fonte"]
        novo.outras_fontes += [
            {"fonte": fonte, "url": f"{BASE_URL}/outros/{im.id}-preco", "lance_min": _arredondar(im.lance_min * 0.97),
             "proxima_data": im.proxima_data},
            {"fonte": fonte, "url": f"{BASE_URL}/outros/{im.id}-data", "lance_min": _arredondar(im.lance_min * 0.99),
             "proxima_data": iso(quando - timedelta(days=1))},
        ]
        derivado = recalcular_derivados(novo, agora)
        novo.data_divergente, novo.lance_divergente = derivado.data_divergente, derivado.lance_divergente
        imoveis[posicao] = novo
        return novo
    return None


def _proxima_praca(imovel: Imovel, agora: datetime) -> Optional[Praca]:
    futuras = [p for p in imovel.pracas if p.data and de_iso(p.data) >= agora]
    return min(futuras, key=lambda p: (de_iso(p.data), p.n)) if futuras else None


def _um_tanto_acima(valor: float) -> float:
    """Cerca de 10% acima, em centenas inteiras e nunca igual ao próprio valor."""
    return valor + max(100.0, _arredondar(valor * 0.1))


def acrescentar_conferencias(imoveis: list[Imovel], agora: datetime) -> Optional[dict]:
    """Dá a alguns imóveis o bloco ``oficial``, um para cada estado da conferência na página do leiloeiro.

    Os estados: conferido sem correção, lance mínimo corrigido, conferência simples (site sem leitor
    próprio), site que não permite leitura automática e página não encontrada, nesta ordem, para os
    primeiros anúncios abertos com praça futura e preço que ainda não tenham outro anúncio reunido
    (esses ficam para :func:`acrescentar_divergencias`); compra imediata com nomes próprios para as
    datas, para um leilão extrajudicial de duas datas; e lote que o site dá como arrematado. Com
    poucos registros, os estados que não acham um imóvel ficam de fora.

    Não usa números aleatórios e só mexe no campo ``oficial``: os valores do registro já são os da
    página, e o que a base de terceiros dizia antes é inventado a partir deles. Devolve o resumo da
    rodada, no formato de ``meta.oficial`` (ou ``None`` se nenhum registro serve).
    """
    em = iso(agora)
    aberto = {"situacao": "aberto", "situacao_texto": "Aberto para lances"}

    def lido(**campos: Any) -> dict:
        return {"em": em, "site": SITE_EXEMPLO, "lido": True, **campos}

    def nao_lido(motivo: str) -> dict:
        return {"em": em, "site": DOMINIO_EXEMPLO, "lido": False, "motivo": motivo}

    def lance(posicao: int) -> float:
        return _proxima_praca(imoveis[posicao], agora).lance_min

    livres = [posicao for posicao, im in enumerate(imoveis)
              if im.status == "aberto" and not im.outras_fontes
              and (praca := _proxima_praca(im, agora)) is not None and praca.lance_min]
    em_ciclos = next((posicao for posicao in livres
                      if imoveis[posicao].modalidade == "extrajudicial" and len(imoveis[posicao].pracas) == 2), None)
    if em_ciclos is not None:
        livres.remove(em_ciclos)

    montagens = (
        lambda posicao: lido(**aberto),
        lambda posicao: lido(**aberto, corrigido=[
            {"campo": "lance_min", "de": _um_tanto_acima(lance(posicao)), "para": lance(posicao)}]),
        lambda posicao: {"em": em, "site": DOMINIO_EXEMPLO, "lido": True, "metodo": "presenca", "confere": True},
        lambda posicao: nao_lido("bloqueio"),
        lambda posicao: nao_lido("nao_encontrada"),
    )
    blocos = {posicao: montar(posicao) for posicao, montar in zip(livres, montagens)}
    if em_ciclos is not None:
        blocos[em_ciclos] = lido(**aberto, modalidade="Venda Direta", rotulos=["1º Ciclo", "2º Ciclo"],
                                 compre_ja=_um_tanto_acima(lance(em_ciclos)))
    arrematado = next((posicao for posicao, im in enumerate(imoveis) if im.status == "arrematado"), None)
    if arrematado is not None:
        blocos[arrematado] = lido(situacao="arrematado", situacao_texto="Arrematado",
                                  corrigido=[{"campo": "status", "de": "aberto", "para": "arrematado"}])
    if not blocos:
        return None

    for posicao, bloco in blocos.items():
        novo = copy.deepcopy(imoveis[posicao])
        novo.oficial = bloco
        imoveis[posicao] = novo

    nao_lidos: dict[str, int] = {}
    for bloco in blocos.values():
        if not bloco["lido"]:
            nao_lidos[bloco["motivo"]] = nao_lidos.get(bloco["motivo"], 0) + 1
    resumo: dict[str, Any] = {
        "tentados": len(blocos),
        "lidos": sum(bloco["lido"] for bloco in blocos.values()),
        "corrigidos": sum(bool(bloco.get("corrigido")) for bloco in blocos.values()),
        "fechados": sum(bloco.get("situacao") == "arrematado" for bloco in blocos.values()),
    }
    if nao_lidos:
        resumo["nao_lidos"] = dict(sorted(nao_lidos.items()))
    resumo["segundos"] = round(2.3 * len(blocos), 1)
    return resumo
