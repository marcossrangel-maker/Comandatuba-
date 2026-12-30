"""Leva para o registro do imóvel o que a página oficial do lote afirma.

A página do leiloeiro é a origem: quando um leitor a lê, as praças, a avaliação, a situação e os
documentos dela valem mais que os da base de terceiros. O que mudou fica anotado em ``oficial``
(``corrigido``), para o app mostrar.

Travas, para a leitura nunca piorar a base:

- data ou valor fora do plausível, ou lance dez vezes diferente do que a fonte dizia: as praças lidas
  não são usadas;
- página que só mostra datas passadas sem dizer que o lote foi encerrado: as praças da fonte ficam
  (um lote não some das oportunidades por uma leitura duvidosa);
- praça que a página mostra sem valor herda o lance mínimo que a fonte dava para a mesma data.

Em todos esses casos o registro ganha um aviso para a pessoa conferir no site.
"""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Optional

from ..modelo import BRT, Documento, Imovel, Praca, de_iso, iso
from ..texto import cnj_valido, limpar
from .base import SITUACOES, PaginaOficial, texto_visivel

# Por que uma página não foi lida. "tempo": a rodada tem um teto de duração e este lote ficou para a próxima.
MOTIVOS = ("bloqueio", "robots", "nao_encontrada", "rede", "layout", "tempo")
STATUS_POR_SITUACAO = {"encerrado": "encerrado", "arrematado": "arrematado", "sem_lance": "sem_lance",
                       "suspenso": "suspenso", "cancelado": "cancelado"}
# Situações em que o lote não volta sozinho: valem até uma nova leitura dizer outra coisa.
SITUACOES_FINAIS = ("encerrado", "arrematado", "sem_lance", "cancelado")
MAX_DOCS = 8
MAX_NOTAS = 3
VALIDADE_DO_REAPROVEITAMENTO = timedelta(hours=72)
AVISO_VALORES_SUSPEITOS = "As datas ou os valores lidos na página do leiloeiro parecem errados e não foram usados."
AVISO_LANCE_DIFERENTE = ("O lance mínimo lido na página do leiloeiro difere demais do informado pela fonte "
                         "e não foi usado.")
AVISO_SO_DATAS_PASSADAS = ("A página do leiloeiro só mostra datas que já passaram e não diz se o lote foi "
                           "encerrado. Confira no site se ele ainda está à venda.")
_RE_ROTULO_COMUM = re.compile(r"^\d[ªºa-z]*\.?\s*(?:pra[çc]a|leil[ãa]o)$", re.I)


def _copia(imovel: Imovel) -> Imovel:
    return replace(
        imovel,
        pracas=[replace(p) for p in imovel.pracas],
        docs=[replace(d) for d in imovel.docs],
        fotos=list(imovel.fotos),
        outras_fontes=[dict(o) for o in imovel.outras_fontes],
        relacionados=list(imovel.relacionados),
        sinais=list(imovel.sinais),
        sinais_trechos=dict(imovel.sinais_trechos),
        nota_fatores=[dict(f) for f in imovel.nota_fatores],
        oficial=dict(imovel.oficial) if isinstance(imovel.oficial, dict) else None,
    )


def nao_lida(imovel: Imovel, site: str, motivo: str, agora: datetime) -> Imovel:
    """O mesmo registro, com a anotação de que a página oficial não foi lida nesta rodada."""
    novo = _copia(imovel)
    novo.oficial = {"em": iso(agora), "site": site, "lido": False,
                    "motivo": motivo if motivo in MOTIVOS else "rede"}
    return novo


def _proxima(pracas: list[Praca], agora: datetime) -> Optional[Praca]:
    """A próxima praça, pela regra do contrato de dados: a futura mais próxima; sem ela, a sem data."""
    futuras = [p for p in pracas if p.data and de_iso(p.data) >= agora]
    if futuras:
        return min(futuras, key=lambda p: (de_iso(p.data), p.n))
    sem_data = [p for p in pracas if not p.data]
    return min(sem_data, key=lambda p: p.n) if sem_data else None


def _mesma_data(a: Optional[str], b: Optional[str]) -> bool:
    return bool(a) and bool(b) and abs((de_iso(a) - de_iso(b)).total_seconds()) < 60


def _dia(data: str):
    return de_iso(data).astimezone(BRT).date()


def _pracas_da_pagina(pagina: PaginaOficial, base: list[Praca],
                      agora: datetime) -> tuple[Optional[list[Praca]], list[str]]:
    """``(praças, rótulos)`` da página; ``(None, [])`` se não houver ou se algo parecer leitura errada.

    Saem em ordem de data, sem repetição, com a numeração do site quando ela é crescente (senão
    1, 2, 3...). A praça sem valor herda o lance que a fonte dava para a mesma data.
    """
    lidas: list[tuple[Praca, str]] = []
    vistas: set[tuple] = set()
    for p in pagina.pracas:
        if p.data is None and p.lance_min is None:
            continue
        if p.data is not None and not agora - timedelta(days=730) <= p.data <= agora + timedelta(days=1460):
            return None, []
        if p.lance_min is not None and not 100 <= p.lance_min <= 5_000_000_000:
            return None, []
        praca = Praca(n=max(int(p.n), 0), data=iso(p.data) if p.data else None,
                      lance_min=round(float(p.lance_min), 2) if p.lance_min is not None else None)
        chave = (praca.data, praca.lance_min)
        if chave in vistas:
            continue
        vistas.add(chave)
        lidas.append((praca, limpar(p.rotulo, 40)))
    if not lidas:
        return None, []
    lidas.sort(key=lambda par: (par[0].data is None, de_iso(par[0].data) if par[0].data else agora, par[0].n))

    pracas = [par[0] for par in lidas]
    for indice, praca in enumerate(pracas):
        if praca.lance_min is not None:
            continue
        gemea = next((b for b in base if b.lance_min and _mesma_data(b.data, praca.data)), None)
        if gemea is None and praca.data:  # a fonte às vezes difere em minutos: vale a única praça do mesmo dia
            do_dia = [b for b in base if b.lance_min and b.data and _dia(b.data) == _dia(praca.data)]
            gemea = do_dia[0] if len(do_dia) == 1 else None
        if gemea is None and len(base) == len(pracas) and praca.data and not base[indice].data:
            gemea = base[indice] if base[indice].lance_min else None
        if gemea is not None:
            praca.lance_min = gemea.lance_min
    numeros = [p.n for p in pracas]
    if numeros != sorted(set(numeros)) or (0 in numeros and len(numeros) > 1):
        for indice, praca in enumerate(pracas, start=1):
            praca.n = indice
    return pracas, [par[1] for par in lidas]


def _muito_diferente(a: Optional[float], b: Optional[float]) -> bool:
    return bool(a and b and not 0.1 <= a / b <= 10)


def _mudou_valor(a: Optional[float], b: Optional[float]) -> bool:
    if a is None or b is None:
        return a is not b
    return abs(a - b) >= 1.0


def _mudou_data(a: Optional[str], b: Optional[str]) -> bool:
    if not a or not b:
        return bool(a) != bool(b)
    return not _mesma_data(a, b)


def aplicar(imovel: Imovel, pagina: PaginaOficial, agora: datetime) -> Imovel:
    """Cópia do registro com os dados da página oficial e o bloco ``oficial`` preenchido."""
    novo = _copia(imovel)
    bloco: dict[str, Any] = {"em": iso(agora), "site": pagina.site, "lido": True}
    corrigido: list[dict] = []
    avisos = [limpar(a, 160) for a in pagina.avisos if a and limpar(a, 160)][:2]

    situacao = pagina.situacao if pagina.situacao in SITUACOES else None
    if situacao:
        bloco["situacao"] = situacao
        if limpar(pagina.situacao_texto, 60):
            bloco["situacao_texto"] = limpar(pagina.situacao_texto, 60)
    if limpar(pagina.modalidade_texto, 40):
        bloco["modalidade"] = limpar(pagina.modalidade_texto, 40)

    # A data mais distante que a fonte trazia nesta leitura: serve para notar, mais tarde, um leilão novo.
    datas_da_fonte = [p.data for p in novo.pracas if p.data]
    if datas_da_fonte:
        bloco["fonte_ate"] = max(datas_da_fonte, key=de_iso)

    # praças: valem as da página, salvo leitura suspeita
    antes = _proxima(novo.pracas, agora)
    pracas, rotulos = _pracas_da_pagina(pagina, novo.pracas, agora)
    if pracas is None and any(p.data is not None or p.lance_min is not None for p in pagina.pracas):
        avisos.append(AVISO_VALORES_SUSPEITOS)
    if pracas is not None:
        depois = _proxima(pracas, agora)
        if depois is None and situacao not in STATUS_POR_SITUACAO:
            avisos.append(AVISO_SO_DATAS_PASSADAS)
        elif antes and depois and _muito_diferente(antes.lance_min, depois.lance_min):
            avisos.append(AVISO_LANCE_DIFERENTE)
        else:
            data_antes, data_depois = (antes.data if antes else None), (depois.data if depois else None)
            lance_antes, lance_depois = (antes.lance_min if antes else None), (depois.lance_min if depois else None)
            if situacao not in STATUS_POR_SITUACAO:  # em lote fechado, a "próxima data" não é notícia
                if _mudou_data(data_antes, data_depois):
                    corrigido.append({"campo": "data", "de": data_antes, "para": data_depois})
                if lance_depois is not None and _mudou_valor(lance_antes, lance_depois):
                    corrigido.append({"campo": "lance_min", "de": lance_antes, "para": lance_depois})
            novo.pracas = pracas
            if any(r and not _RE_ROTULO_COMUM.match(r) for r in rotulos):
                bloco["rotulos"] = rotulos

    if pagina.avaliacao and 100 <= pagina.avaliacao <= 5_000_000_000:
        oficial = round(float(pagina.avaliacao), 2)
        if novo.avaliacao is None:
            novo.avaliacao = oficial
        elif not _muito_diferente(novo.avaliacao, oficial) and abs(novo.avaliacao - oficial) >= max(1.0, 0.005 * oficial):
            corrigido.append({"campo": "avaliacao", "de": novo.avaliacao, "para": oficial})
            novo.avaliacao = oficial
    if pagina.lance_atual and pagina.lance_atual > 0:
        novo.lance_atual = round(float(pagina.lance_atual), 2)
    if pagina.compre_ja and pagina.compre_ja > 0:
        referencia = _proxima(novo.pracas, agora)
        if referencia is None or referencia.lance_min is None or abs(referencia.lance_min - pagina.compre_ja) >= 1.0:
            bloco["compre_ja"] = round(float(pagina.compre_ja), 2)
    if not novo.processo and pagina.processo and cnj_valido(pagina.processo):
        novo.processo = pagina.processo

    # documentos: os da base e, depois, os que só a página traz
    conhecidos = {d.url for d in novo.docs}
    for d in pagina.documentos:
        if len(novo.docs) >= MAX_DOCS:
            break
        if d.url not in conhecidos and d.url.startswith("https://"):
            conhecidos.add(d.url)
            novo.docs.append(Documento(tipo=d.tipo, url=d.url, titulo=limpar(d.titulo, 80) or None))

    # descrição: a da página, quando é mais completa (os sinais são relidos do texto inteiro)
    descricao = limpar(texto_visivel(pagina.descricao) if "<" in pagina.descricao else pagina.descricao)
    if len(descricao) >= 80 and len(descricao) > len(novo.descricao or ""):
        novo.descricao = descricao

    # situação: fechado no site fecha aqui; aberto no site reabre o que a fonte dava por fechado
    if situacao in STATUS_POR_SITUACAO:
        if novo.status != STATUS_POR_SITUACAO[situacao]:
            corrigido.append({"campo": "status", "de": novo.status, "para": STATUS_POR_SITUACAO[situacao]})
        novo.status = STATUS_POR_SITUACAO[situacao]
    elif situacao and novo.status != "aberto":
        corrigido.append({"campo": "status", "de": novo.status, "para": "aberto"})
        novo.status = "aberto"

    if corrigido:
        bloco["corrigido"] = corrigido[:6]
    if avisos:
        bloco["avisos"] = list(dict.fromkeys(avisos))[:3]
    # notas da página (documentos que pedem cadastro, lance em outro sistema): informam, não põem a leitura em dúvida
    notas = [n for n in dict.fromkeys(limpar(n, 160) for n in pagina.notas if n) if n and n not in avisos][:MAX_NOTAS]
    if notas:
        bloco["notas"] = notas
    novo.oficial = bloco
    return novo


def presenca(imovel: Imovel, texto: str, site: str, agora: datetime) -> Imovel:
    """Site sem leitor próprio: só verifica se a data e o valor do registro aparecem no texto da página."""
    if len(texto) < 400:
        return nao_lida(imovel, site, "layout", agora)
    novo = _copia(imovel)
    bloco: dict[str, Any] = {"em": iso(agora), "site": site, "lido": True, "metodo": "presenca"}
    alvo = _proxima(novo.pracas, agora)
    if alvo and (alvo.data or alvo.lance_min):
        achou = True
        if alvo.data:
            quando = de_iso(alvo.data)
            achou = quando.strftime("%d/%m/%Y") in texto or re.search(
                re.escape(quando.strftime("%d/%m/%y")) + r"(?!\d)", texto) is not None
        if achou and alvo.lance_min:
            inteiro = f"{int(alvo.lance_min):,}".replace(",", ".")
            centavos = f"{round(alvo.lance_min % 1 * 100):02d}"
            achou = re.search(r"(?<![\d.])" + re.escape(inteiro) + r"(?:," + centavos + r")?(?![\d.])", texto) is not None
        if achou:  # não achar não prova divergência: a página pode montar os dados por script
            bloco["confere"] = True
    novo.oficial = bloco
    return novo


def ajustar_rotulos(imovel: Imovel) -> None:
    """Os nomes que o site dá às datas só valem se continuarem um para cada praça."""
    bloco = imovel.oficial
    if isinstance(bloco, dict) and "rotulos" in bloco and len(bloco["rotulos"]) != len(imovel.pracas):
        del bloco["rotulos"]


# --------------------------------------------------------------------------- #
# Leitura anterior, quando a de hoje falha
# --------------------------------------------------------------------------- #

def _lida_de_verdade(imovel: Optional[Imovel]) -> Optional[dict]:
    bloco = imovel.oficial if imovel is not None else None
    if isinstance(bloco, dict) and bloco.get("lido") is True and bloco.get("metodo") != "presenca":
        return bloco
    return None


def lida_em(antigo: Optional[Imovel]) -> str:
    """Quando a página deste anúncio foi lida pela última vez (ISO), ou ``""`` se nunca foi."""
    bloco = antigo.oficial if antigo is not None else None
    if isinstance(bloco, dict) and bloco.get("lido") is True and isinstance(bloco.get("em"), str):
        return bloco["em"]
    return ""


def reaproveitavel(antigo: Optional[Imovel], novo: Imovel, agora: datetime, *, sumiu: bool = False) -> bool:
    """A leitura oficial anterior ainda serve quando a de hoje falhou?

    Serve por 72 horas. Lote que o site deu por arrematado, encerrado ou cancelado continua assim
    depois disso, até uma nova leitura, a menos que a fonte traga uma data posterior à leitura e a
    todas as que o site e a fonte mostravam então (pode ser um leilão novo do mesmo bem). Com
    ``sumiu`` (a página deixou de existir), só vale essa segunda regra.
    """
    bloco = _lida_de_verdade(antigo)
    if bloco is None:
        return False
    try:
        lida_em = de_iso(bloco.get("em"))
    except (TypeError, ValueError):
        return False
    if not sumiu and agora - lida_em <= VALIDADE_DO_REAPROVEITAMENTO:
        return True
    if bloco.get("situacao") in SITUACOES_FINAIS and antigo.status != "aberto":
        conhecidas = [lida_em, *(de_iso(p.data) for p in antigo.pracas if p.data)]
        try:
            conhecidas.append(de_iso(bloco["fonte_ate"]))
        except (KeyError, TypeError, ValueError):
            pass
        ultima = max(conhecidas) + timedelta(minutes=1)
        return not any(p.data and de_iso(p.data) > ultima for p in novo.pracas)
    return False


def reaproveitar(novo: Imovel, antigo: Imovel) -> Imovel:
    """O registro de hoje com o que a leitura oficial anterior tinha fixado (a data da leitura continua a antiga)."""
    r = _copia(novo)
    r.pracas = [replace(p) for p in antigo.pracas]
    r.avaliacao = antigo.avaliacao or r.avaliacao
    r.lance_atual = antigo.lance_atual
    r.processo = antigo.processo or r.processo
    r.status = antigo.status
    if len(antigo.descricao or "") > len(r.descricao or ""):
        r.descricao = antigo.descricao
    conhecidos = {d.url for d in r.docs}
    r.docs += [replace(d) for d in antigo.docs if d.url not in conhecidos][:max(0, MAX_DOCS - len(r.docs))]
    r.sinais = list(dict.fromkeys([*r.sinais, *antigo.sinais]))
    r.sinais_trechos = {**antigo.sinais_trechos, **r.sinais_trechos}
    r.oficial = dict(antigo.oficial or {})
    return r
