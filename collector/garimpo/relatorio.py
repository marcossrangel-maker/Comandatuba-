"""Relatório periódico: o que é novo, o que está para ir a leilão e o que mudou.

:func:`montar_relatorio` devolve um dicionário serializável em JSON; :func:`para_markdown` e
:func:`para_texto_curto` o transformam em texto. Datas, lances e deságio são sempre
recalculados com o relógio informado (regra da próxima praça, em ``garimpo.filtros``).

Escolhas de interpretação:
- "novo no período" é o imóvel cuja ``primeira_vez`` (uma data, sem hora) cai entre o dia de
  ``desde`` e o dia de ``agora``, inclusive. Na dúvida, repete-se em vez de omitir.
- A primeira coleta (``meta.base_em``) não é novidade: tudo o que ela trouxe forma a base
  inicial. O relatório cujo período contém esse momento mostra os destaques dessa base e avisa
  que se trata da primeira coleta (``resumo.carga_inicial``); os relatórios seguintes só contam
  como novo o que surgiu depois.
- A data que manda nas listas, nos alertas e nas contagens é a mais próxima entre a próxima praça
  do registro principal e ``data_divergente.data`` (outro anúncio do mesmo imóvel com leilão antes).
  Quando é a divergente, o texto diz isso. ``proxima_data`` segue sendo a do registro principal.
- Quem acompanha um anúncio que depois foi reunido a outro do mesmo imóvel (o id dele está em
  ``outras_fontes``) continua acompanhando o imóvel, pelo registro que ficou.
- Imóveis acompanhados na etapa ``descartado`` não aparecem. Na etapa ``arrematado`` continuam
  contados, mas não geram alerta nem entram nos próximos leilões.
- Sem nenhuma busca salva ativa, vale o filtro padrão com o nome "Todos os rurais".
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping, Optional

from .modelo import BRT, MODALIDADE_ROTULO, de_iso, iso

NOME_SEM_BUSCA = "Todos os rurais"
TOPO_NOVOS = 15
JANELA_PROXIMOS_DIAS = 14
ALERTA_LEILAO_DIAS = 3
DADOS_VELHOS = timedelta(hours=48)
LIMITE_TEXTO_CURTO = 180
MAXIMO_PROXIMOS_NO_TEXTO = 20

_EVENTOS_ACOMPANHADOS = ("preco", "data", "status", "removido", "voltou")

SINAL_ROTULO = {
    "fracao_ideal": "fração ideal",
    "direitos_possessorios": "direitos possessórios",
    "nua_propriedade": "nua-propriedade",
    "ocupado": "ocupado",
    "arrendamento": "arrendamento",
    "area_abaixo_fmp": "área abaixo da fração mínima de parcelamento",
    "sem_matricula": "matrícula não informada",
    "debitos_arrematante": "débitos por conta do arrematante",
    "passivo_ambiental": "possível passivo ambiental",
    "sem_georreferenciamento": "sem georreferenciamento",
    "maior_area": "parte de área maior",
    "indisponibilidade": "indisponibilidade de bens",
    "penhoras_multiplas": "várias penhoras, hipoteca ou outros credores",
    "recurso_pendente": "recurso ou ação pendente",
    "preco_vil_risco": "lance abaixo de 50% da avaliação",
    "condominio_rural": "condomínio ou loteamento rural",
}
STATUS_ROTULO = {
    "aberto": "aberto",
    "suspenso": "suspenso",
    "encerrado": "encerrado",
    "arrematado": "arrematado",
    "sem_lance": "encerrado sem lance",
    "cancelado": "cancelado",
    "removido": "retirado do site da fonte",
}
_DIAS_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")


# ---------------------------------------------------------------------------
# utilitários


def _instante(valor: Any) -> Optional[datetime]:
    """ISO 8601 para ``datetime`` em horário de Brasília; inválido ou vazio vira ``None``."""
    if not isinstance(valor, str):
        return None
    try:
        dt = de_iso(valor)
    except ValueError:
        return None
    return dt.astimezone(BRT) if dt else None


def _dia(valor: Any) -> Optional[date]:
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        return None


def _numero(valor: Any) -> Optional[float]:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return valor


def _como_dict(imovel: Any) -> Mapping[str, Any]:
    return imovel if isinstance(imovel, Mapping) else imovel.para_dict()


def _aberto(d: Mapping[str, Any], agora: datetime) -> bool:
    from .filtros import proxima_praca

    if d.get("status", "aberto") != "aberto":
        return False
    return not d.get("pracas") or proxima_praca(dict(d), agora) is not None


def _lance_divergente(d: Mapping[str, Any], vigente: Any, agora: datetime) -> Optional[dict]:
    """O campo ``lance_divergente`` do registro, se ainda vale: menor que o vigente e sem data passada."""
    outro = d.get("lance_divergente")
    if not isinstance(outro, Mapping):
        return None
    lance, vigente = _numero(outro.get("lance_min")), _numero(vigente)
    if lance is None or vigente is None or not 0 < lance < vigente:
        return None
    if outro.get("data") is not None:
        quando = _instante(outro["data"])
        if quando is None or quando < agora:
            return None
    return dict(outro)


def _item(d: Mapping[str, Any], agora: datetime) -> dict:
    from .filtros import data_divergente, desagio_pct, lance_vigente, proxima_praca

    bruto = dict(d)
    praca = proxima_praca(bruto, agora) or {}
    divergente, lance = data_divergente(bruto, agora), lance_vigente(bruto, agora)
    return {
        "id": d.get("id"),
        "titulo": d.get("titulo"),
        "tipo": d.get("tipo"),
        "municipio": d.get("municipio"),
        "dist_capital_km": d.get("dist_capital_km"),
        "area_ha": d.get("area_ha"),
        "lance_min": lance,
        "avaliacao": d.get("avaliacao"),
        "desagio_pct": desagio_pct(bruto, agora),
        "proxima_data": praca.get("data"),
        "praca": praca.get("n"),
        "data_divergente": divergente,
        "data_alerta": divergente["data"] if divergente else praca.get("data"),
        "lance_divergente": _lance_divergente(d, lance, agora),
        "modalidade": d.get("modalidade"),
        "sinais": list(d.get("sinais") or []),
        "nota": d.get("nota"),
        "url": d.get("url"),
        "status": d.get("status", "aberto"),
    }


def _ate(quando: Optional[str], agora: datetime, dias: float) -> bool:
    """A data está entre ``agora`` e ``agora + dias`` (fração de dia conta)."""
    dt = _instante(quando)
    return dt is not None and timedelta(0) <= dt - agora <= timedelta(days=dias)


def _dias_corridos(quando: datetime, agora: datetime) -> int:
    return (quando.astimezone(BRT).date() - agora.astimezone(BRT).date()).days


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _enumerar(itens: list[str]) -> str:
    """``a``, ``a e b`` ou ``a, b e c``."""
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


# ---------------------------------------------------------------------------
# formatação


def _limpo(texto: Any) -> str:
    """Texto de terceiros em uma linha, sem marcação que quebre o Markdown."""
    s = " ".join(str(texto or "").split())
    s = s.replace("\u2014", "-").replace("\u2013", "-")
    s = s.replace("[", "(").replace("]", ")").replace("<", "(").replace(">", ")")
    return re.sub(r"[*`|]", "", s)


def _reais(valor: Any) -> Optional[str]:
    v = _numero(valor)
    if v is None:
        return None
    casas = 0 if abs(v - round(v)) < 0.005 else 2
    texto = f"{v:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {texto}"


def _area(valor: Any) -> Optional[str]:
    v = _numero(valor)
    if v is None or v <= 0:
        return None
    casas = 1 if v >= 1 else 2
    texto = f"{v:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if "," in texto:
        texto = texto.rstrip("0").rstrip(",")
    return f"{texto} ha"


def _data_curta(quando: Any, com_hora: bool = True) -> Optional[str]:
    """"seg, 15/01 14h". Às 23h59 (data sem hora na fonte) mostra só o dia."""
    dt = quando if isinstance(quando, datetime) else _instante(quando)
    if dt is None:
        return None
    dt = dt.astimezone(BRT)
    texto = f"{_DIAS_SEMANA[dt.weekday()]}, {dt:%d/%m}"
    if com_hora and (dt.hour, dt.minute) != (23, 59):
        texto += f" {_hora(dt)}"
    return texto


def _hora(dt: datetime) -> str:
    return f"{dt.hour}h" + (f"{dt.minute:02d}" if dt.minute else "")


def _periodo(desde: datetime, agora: datetime) -> str:
    """"de ter, 29/12/2026, 17h09 a 18h57"; em dias diferentes, as duas datas com o ano."""
    de, ate = desde.astimezone(BRT), agora.astimezone(BRT)
    dia = lambda dt: f"{_DIAS_SEMANA[dt.weekday()]}, {dt:%d/%m/%Y}, "
    return f"de {dia(de)}{_hora(de)} a {'' if de.date() == ate.date() else dia(ate)}{_hora(ate)}"


def _contagem(quando: datetime, agora: datetime) -> str:
    dias = _dias_corridos(quando, agora)
    if dias == 0:
        return "hoje"
    if dias == 1:
        return "amanhã"
    return f"em {dias} dias"


def frase_data_divergente(item: Mapping[str, Any], com_link: bool = False) -> Optional[str]:
    """O aviso de que outro anúncio do mesmo imóvel marca o leilão antes, ou ``None``."""
    div = item.get("data_divergente")
    antes = _instante(div.get("data")) if isinstance(div, Mapping) else None
    principal = _instante(item.get("proxima_data"))
    if antes is None or principal is None:
        return None
    fonte = _limpo(div.get("fonte")) or "outro site"
    if com_link and str(div.get("url") or "").startswith(("https://", "http://")):
        fonte = _link(fonte, div["url"])
    return (f"outro anúncio do mesmo imóvel ({fonte}) indica leilão em {antes:%d/%m}, antes da data "
            f"principal de {principal:%d/%m}: confira no site do leiloeiro")


def frase_lance_divergente(item: Mapping[str, Any]) -> Optional[str]:
    """O aviso de que outro anúncio do mesmo imóvel tem lance mínimo menor, ou ``None``."""
    div = item.get("lance_divergente")
    if not isinstance(div, Mapping) or _reais(div.get("lance_min")) is None:
        return None
    fonte = _limpo(div.get("fonte"))
    onde = f" ({_link(fonte, div.get('url'))})" if fonte else ""
    return f"outro anúncio do mesmo imóvel com lance mínimo menor: {_reais(div['lance_min'])}{onde}"


def _nome_praca(n: Any) -> str:
    if n == 0:
        return "encerramento"
    return f"{n}ª praça" if n else "praça"


def _link(titulo: Any, url: Any) -> str:
    nome = _limpo(titulo) or "Imóvel sem título"
    if isinstance(url, str) and url.startswith(("https://", "http://")):
        destino = url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
        return f"[{nome}]({destino})"
    return nome


# ---------------------------------------------------------------------------
# montagem


def _local(titulo: str, municipio: Any) -> str:
    """" (Município)", só quando o título ainda não o diz."""
    nome = _limpo(municipio)
    return f" ({nome})" if nome and nome.lower() not in titulo.lower() else ""


def _catalogo_por_id(catalogo: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {
        str(c["id"]): c
        for c in catalogo
        if c.get("id") and c.get("etapa") != "descartado"
    }


def _pelo_registro_atual(
    seguidos: Mapping[str, Mapping[str, Any]], atuais: Mapping[str, str]
) -> dict[str, Mapping[str, Any]]:
    """Troca o id de um anúncio reunido a outro pelo do registro que ficou; o acompanhado direto prevalece."""
    saida = {ident: entrada for ident, entrada in seguidos.items() if ident not in atuais}
    for ident, entrada in sorted(seguidos.items()):
        if ident in atuais:
            saida.setdefault(atuais[ident], entrada)
    return saida


def _alertas_do_catalogo(
    seguidos: Mapping[str, Mapping[str, Any]],
    por_id: Mapping[str, Mapping[str, Any]],
    agora: datetime,
) -> list[str]:
    urgentes: list[tuple[datetime, str]] = []
    outros: list[str] = []
    for ident, entrada in sorted(seguidos.items()):
        if entrada.get("etapa") == "arrematado":
            continue
        d = por_id.get(ident)
        if d is None:
            resumo = entrada.get("resumo") if isinstance(entrada.get("resumo"), Mapping) else {}
            frase = (f"O imóvel \"{_limpo(resumo.get('titulo') or ident)}\", que você acompanha, não aparece "
                     "nos dados atuais. Confira o anúncio na fonte.")
            quando = _instante(resumo.get("proxima_data"))
            if quando and quando >= agora:
                frase += f" Data registrada no catálogo: {_data_curta(quando)}."
            outros.append(frase)
            continue
        titulo = _limpo(d.get("titulo")) or ident
        local = _local(titulo, d.get("municipio"))
        status = d.get("status", "aberto")
        if status == "removido":
            outros.append(f"O anúncio de um imóvel que você acompanha saiu do site da fonte: {titulo}{local}. "
                          "Confirme a situação com o leiloeiro ou o vendedor.")
            continue
        if status != "aberto":
            outros.append(f"Um imóvel que você acompanha está {STATUS_ROTULO.get(status, _limpo(status))}: "
                          f"{titulo}{local}.")
            continue
        if not _aberto(d, agora):
            outros.append(f"As praças de um imóvel que você acompanha já passaram: {titulo}{local}. "
                          "Verifique o resultado na fonte.")
            continue
        item = _item(d, agora)
        quando = _instante(item["data_alerta"])
        if quando and _ate(item["data_alerta"], agora, ALERTA_LEILAO_DIAS):
            divergencia = frase_data_divergente(item)
            if divergencia:
                frase = f"Leilão pode ser {_contagem(quando, agora)}: {titulo}{local}: {divergencia}"
            else:
                frase = (f"Leilão {_contagem(quando, agora)}: {titulo}{local}, "
                         f"{_nome_praca(item['praca'])} em {_data_curta(quando)}")
                if item["lance_min"] is not None:
                    frase += f", lance mínimo {_reais(item['lance_min'])}"
            urgentes.append((quando, frase + "."))
        menor = frase_lance_divergente(item)
        if menor:
            outros.append(f"{titulo}{local}: {menor}. No anúncio principal, {_reais(item['lance_min'])}.")
        teto, lance = _numero(entrada.get("lance_max")), item["lance_min"]
        if teto and lance is not None and lance > teto:
            outros.append(f"O lance mínimo de {titulo}{local} ({_reais(lance)}) está acima do "
                          f"seu teto ({_reais(teto)}).")
        outros += _alertas_da_pagina_oficial(d, f"{titulo}{local}")
    return [frase for _, frase in sorted(urgentes)] + outros


def _alertas_da_pagina_oficial(d: Mapping[str, Any], nome: str) -> list[str]:
    """O que a conferência no site do leiloeiro pede que a pessoa veja, em um imóvel que ela acompanha."""
    bloco = d.get("oficial")
    if not isinstance(bloco, Mapping):
        return []
    if bloco.get("lido") is False and bloco.get("motivo") == "nao_encontrada":
        return [f"A página do lote não foi encontrada no site do leiloeiro: {nome}. O anúncio pode ter sido "
                "retirado. Confira antes de se programar."]
    avisos = bloco.get("avisos") if isinstance(bloco.get("avisos"), list) else []
    return [f"{nome}: {_limpo(a)[:200]}" for a in avisos if isinstance(a, str) and a.strip()]


def _conferencia_oficial(meta: Mapping[str, Any]) -> tuple[Optional[dict], list[str]]:
    """``(resumo para o relatório, alertas)`` da leitura das páginas dos leiloeiros na última coleta."""
    oficial = meta.get("oficial")
    if not isinstance(oficial, Mapping) or not _numero(oficial.get("tentados")):
        return None, []
    resumo = {"tentados": int(oficial["tentados"]), "lidos": int(_numero(oficial.get("lidos")) or 0),
              "corrigidos": int(_numero(oficial.get("corrigidos")) or 0),
              "fechados": int(_numero(oficial.get("fechados")) or 0),
              "sem_acesso": bool(oficial.get("sem_acesso"))}
    interrompidos = oficial.get("interrompidos") if isinstance(oficial.get("interrompidos"), Mapping) else {}
    sites = sorted({_limpo(site)[:60] for site in interrompidos if isinstance(site, str) and _limpo(site)})
    if sites:
        resumo["interrompidos"] = sites[:6]
    alertas = []
    suspeitos = oficial.get("suspeitos") if isinstance(oficial.get("suspeitos"), Mapping) else {}
    for site, quantos in sorted(suspeitos.items()):
        alertas.append(
            f"A leitura automática das páginas de {_limpo(site)} pareceu incorreta em "
            f"{_plural(int(_numero(quantos) or 0), 'anúncio', 'anúncios')} e não foi usada: o site pode ter mudado. "
            "Nesses, valem os dados da fonte. Confira datas e valores no site.")
    return resumo, alertas


def _mudancas(
    mudancas: Iterable[Mapping[str, Any]],
    seguidos: Mapping[str, Mapping[str, Any]],
    por_id: Mapping[str, Mapping[str, Any]],
    desde: datetime,
    agora: datetime,
    atuais: Mapping[str, str],
) -> list[dict]:
    saida = []
    for m in mudancas:
        ident = atuais.get(m.get("id"), m.get("id"))
        quando = _instante(m.get("quando"))
        if ident not in seguidos or m.get("tipo") not in _EVENTOS_ACOMPANHADOS:
            continue
        if quando is None or not desde <= quando <= agora:
            continue
        resumo = seguidos[ident].get("resumo")
        d = por_id.get(ident) or (resumo if isinstance(resumo, Mapping) else {})
        saida.append({
            "quando": m.get("quando"),
            "id": ident,
            "tipo": m.get("tipo"),
            "titulo": m.get("titulo") or d.get("titulo"),
            "municipio": m.get("municipio") or d.get("municipio"),
            "de": m.get("de"),
            "para": m.get("para"),
            "url": d.get("url"),
        })
    saida.sort(key=lambda e: (_instante(e["quando"]), e["id"]), reverse=True)
    return saida


def montar_relatorio(
    imoveis: list[dict],
    mudancas: list[dict],
    buscas: list[dict],
    catalogo: list[dict],
    desde: datetime,
    agora: datetime,
    meta: Optional[dict] = None,
) -> dict:
    """Monta o relatório do período ``desde``..``agora`` (dicionário pronto para JSON)."""
    from .filtros import filtro_padrao, ordenar, passa

    agora = agora if agora.tzinfo else agora.replace(tzinfo=BRT)
    desde = desde if desde.tzinfo else desde.replace(tzinfo=BRT)
    if desde > agora:
        raise ValueError("o início do período é posterior ao fim")
    meta = meta or {}

    dados = [_como_dict(i) for i in imoveis]
    por_id = {d["id"]: d for d in dados if d.get("id")}
    # id de anúncio reunido a outro -> id do registro em que ele está
    atuais = {str(o["id"]): d["id"] for d in dados if d.get("id") for o in d.get("outras_fontes") or []
              if isinstance(o, Mapping) and o.get("id") and str(o["id"]) not in por_id}
    seguidos = _pelo_registro_atual(_catalogo_por_id(catalogo), atuais)
    descartados = {str(c.get("id")) for c in catalogo if c.get("etapa") == "descartado"}
    descartados |= {atuais[i] for i in descartados if i in atuais and atuais[i] not in seguidos}
    abertos = [d for d in dados if _aberto(d, agora)]

    dia_inicial, dia_final = desde.astimezone(BRT).date(), agora.astimezone(BRT).date()
    base = _instante(meta.get("base_em"))
    dia_base = base.astimezone(BRT).date() if base else None
    periodo_com_a_base = base is not None and desde <= base <= agora
    novos = [d for d in abertos
             if (dia := _dia(d.get("primeira_vez"))) is not None and dia_inicial <= dia <= dia_final
             and (periodo_com_a_base or dia != dia_base)]
    carga_inicial = (sum(1 for d in novos if _dia(d.get("primeira_vez")) == dia_base)
                     if periodo_com_a_base else 0)

    ativas = [b for b in buscas if b.get("ativo", True)]
    sem_buscas = not ativas
    if sem_buscas:
        ativas = [{**filtro_padrao(), "id": None, "nome": NOME_SEM_BUSCA}]

    blocos_novos: list[dict] = []
    ids_novos: set = set()
    ids_notificar: set = set()
    buscas_do_imovel: dict[str, list[str]] = {}
    for busca in ativas:
        nome = busca.get("nome") or "Busca sem nome"
        for d in dados:
            if d.get("id") not in descartados and passa(dict(d), busca, agora):
                buscas_do_imovel.setdefault(d.get("id"), []).append(nome)
        achados = [dict(d) for d in novos
                   if d.get("id") not in descartados and passa(dict(d), busca, agora)]
        ids_novos.update(d.get("id") for d in achados)
        if busca.get("notificar", True):
            ids_notificar.update(d.get("id") for d in achados)
        blocos_novos.append({
            "id": busca.get("id"),
            "nome": nome,
            "total": len(achados),
            "itens": [_item(d, agora) for d in ordenar(achados, "relevancia", agora)[:TOPO_NOVOS]],
        })

    proximos: list[dict] = []
    leiloes_7d = leiloes_14d = 0
    for d in abertos:
        item = _item(d, agora)
        if not _ate(item["data_alerta"], agora, JANELA_PROXIMOS_DIAS):
            continue
        leiloes_14d += 1
        leiloes_7d += _ate(item["data_alerta"], agora, 7)
        ident = item["id"]
        entrada = seguidos.get(ident)
        acompanhado = entrada is not None and entrada.get("etapa") != "arrematado"
        if not acompanhado and (ident not in buscas_do_imovel or ident in seguidos):
            continue
        item["acompanhado"] = acompanhado
        item["buscas"] = buscas_do_imovel.get(ident, [])
        item["dias"] = _dias_corridos(_instante(item["data_alerta"]), agora)
        proximos.append(item)
    proximos.sort(key=lambda i: (not i["acompanhado"], _instante(i["data_alerta"]), str(i["id"])))

    fontes = meta.get("fontes") or []
    com_erro = [{"id": f.get("id"), "nome": f.get("nome") or f.get("id"), "erro": f.get("erro")}
                for f in fontes if not f.get("ok", True)]

    alertas: list[str] = []
    exemplo = bool(meta.get("exemplo"))
    if exemplo:
        alertas.append("Atenção: estes dados são fictícios, apenas para demonstração.")
    alertas += _alertas_do_catalogo(seguidos, por_id, agora)
    for f in com_erro:
        motivo = f" ({_limpo(f['erro'])[:160]})" if f["erro"] else ""
        alertas.append(f"Falha na coleta da fonte {_limpo(f['nome'])}{motivo}. Os anúncios dela "
                       "podem estar desatualizados.")
    for f in fontes:
        if f.get("ok", True) and f.get("aviso"):
            alertas.append(f"Aviso da fonte {_limpo(f.get('nome') or f.get('id'))}: "
                           f"{_limpo(f['aviso'])[:160].rstrip('.')}.")
    oficial, alertas_oficiais = _conferencia_oficial(meta)
    alertas += alertas_oficiais
    gerado = _instante(meta.get("gerado_em"))
    if gerado and agora - gerado > DADOS_VELHOS:
        alertas.append(f"Os dados são de {_data_curta(gerado)}. Confira datas e valores na fonte.")

    eventos = _mudancas(mudancas, seguidos, por_id, desde, agora, atuais)
    com_leilao = [i for i in proximos if i["acompanhado"]]
    return {
        "gerado_em": iso(agora),
        "periodo": {"de": iso(desde), "ate": iso(agora)},
        "exemplo": exemplo,
        "resumo": {
            "abertos": len(abertos),
            "novos_no_periodo": len(novos),
            "carga_inicial": carga_inicial,
            "novos_nas_buscas": len(ids_novos),
            "novos_para_notificar": len(ids_notificar),
            "buscas_ativas": 0 if sem_buscas else len(ativas),
            "leiloes_7d": leiloes_7d,
            "leiloes_14d": leiloes_14d,
            "acompanhados": len(seguidos),
            "acompanhados_com_leilao_3d": sum(
                _ate(i["data_alerta"], agora, ALERTA_LEILAO_DIAS) for i in com_leilao),
            "acompanhados_com_leilao_7d": sum(_ate(i["data_alerta"], agora, 7) for i in com_leilao),
            "acompanhados_com_leilao_14d": len(com_leilao),
            "fontes_com_erro": com_erro,
            **({"oficial": oficial} if oficial else {}),
        },
        "novos": blocos_novos,
        "proximos": proximos,
        "mudancas_acompanhados": eventos,
        "mudancas": eventos,  # nome usado no documento "relatorios/<data>" do app
        "alertas": alertas,
    }


# ---------------------------------------------------------------------------
# saídas em texto


def _linha_da_conferencia_oficial(oficial: Any) -> list[str]:
    if not isinstance(oficial, Mapping) or not oficial.get("tentados"):
        return []
    if oficial.get("sem_acesso"):
        return ["- As páginas dos leiloeiros não puderam ser lidas nesta atualização: datas e valores são os "
                "das fontes"]
    linha = (f"- Páginas dos leiloeiros: {oficial.get('lidos', 0)} de {oficial['tentados']} conferidas na "
             "última atualização")
    extras = []
    if oficial.get("corrigidos"):
        extras.append(_plural(oficial["corrigidos"], "anúncio com dado corrigido", "anúncios com dado corrigido"))
    if oficial.get("fechados"):
        extras.append(_plural(oficial["fechados"], "fechado no site", "fechados no site"))
    linha += f" ({', '.join(extras)})" if extras else ""
    sites = [s for s in oficial.get("interrompidos") or [] if isinstance(s, str)] \
        if isinstance(oficial.get("interrompidos"), list) else []
    if sites:
        linha += f"; a leitura de {_enumerar(sites)} parou no meio e continua na próxima atualização"
    return [linha]


def _linha_item(item: Mapping[str, Any], agora: datetime, prefixo: str = "") -> str:
    partes = []
    if item.get("municipio"):
        km = item.get("dist_capital_km")
        partes.append(_limpo(item["municipio"]) + (f" ({km} km da capital)" if km is not None else ""))
    partes.append(_area(item.get("area_ha")) or "área não informada")
    lance = _reais(item.get("lance_min"))
    texto_lance = f"lance {lance}" if lance else "lance não informado"
    desagio, avaliacao = item.get("desagio_pct"), _reais(item.get("avaliacao"))
    if desagio == 0 and avaliacao:
        texto_lance += f" (igual à avaliação de {avaliacao})"
    elif desagio is not None and avaliacao:
        relacao = "abaixo" if desagio >= 0 else "acima"
        texto_lance += f" ({abs(round(desagio))}% {relacao} da avaliação de {avaliacao})"
    elif avaliacao:
        texto_lance += f" (avaliação {avaliacao})"
    partes.append(texto_lance)
    quando = _instante(item.get("proxima_data"))
    if quando:
        partes.append(f"{_nome_praca(item.get('praca'))} {_data_curta(quando)} "
                      f"({_contagem(quando, agora)})")
    else:
        partes.append("data não informada")
    if item.get("modalidade") in MODALIDADE_ROTULO:
        partes.append(MODALIDADE_ROTULO[item["modalidade"]].lower())
    if item.get("nota") is not None:
        partes.append(f"nota {item['nota']}")
    linha = f"- {prefixo}{_link(item.get('titulo'), item.get('url'))}: {', '.join(partes)}."
    if item.get("sinais"):
        linha += " Atenção: " + ", ".join(
            SINAL_ROTULO.get(s, _limpo(s)) for s in item["sinais"]) + "."
    divergencia = frase_data_divergente(item, com_link=True)
    if divergencia:
        linha += f" Atenção à data: {divergencia}."
    return linha


def _valor_do_evento(tipo: str, valor: Any) -> str:
    if valor in (None, "", []):
        return "não informado"
    if tipo == "preco" and _numero(valor) is not None:
        return _reais(valor)
    if tipo == "data" and _instante(valor):
        return _data_curta(valor)
    if tipo in ("status", "voltou", "removido") and valor in STATUS_ROTULO:
        return STATUS_ROTULO[valor]
    return _limpo(valor)


def _linha_mudanca(e: Mapping[str, Any]) -> str:
    tipo = e.get("tipo")
    de, para = (_valor_do_evento(tipo, e.get(c)) for c in ("de", "para"))
    if tipo == "preco":
        texto = f"lance mínimo mudou de {de} para {para}"
    elif tipo == "data":
        texto = f"data mudou de {de} para {para}"
    elif tipo == "status":
        texto = f"situação mudou de {de} para {para}"
    elif tipo == "removido":
        texto = "anúncio retirado do site da fonte"
    else:
        texto = "anúncio voltou ao site da fonte"
    quando = _data_curta(e.get("quando"), com_hora=False)
    return f"- {quando}: {_link(e.get('titulo') or e.get('id'), e.get('url'))}, {texto}."


def para_markdown(rel: dict) -> str:
    """Relatório em Markdown, em português."""
    agora = _instante(rel["periodo"]["ate"])
    desde = _instante(rel["periodo"]["de"])
    r = rel["resumo"]
    carga = r.get("carga_inicial", 0)
    onde = "nas buscas" if r.get("buscas_ativas") else "no filtro padrão"
    linhas = [
        "# Relatório Garimpo Rural",
        "",
        f"Período: {_periodo(desde, agora)}.",
        "",
        "## Resumo",
        "",
        f"- {_plural(r['abertos'], 'anúncio aberto', 'anúncios abertos')}",
        (f"- Primeira coleta: {_plural(carga, 'anúncio encontrado', 'anúncios encontrados')}, "
         f"{r['novos_nas_buscas']} {onde}. Daqui em diante só conta como novo o que surgir depois"
         if carga else
         f"- {_plural(r['novos_no_periodo'], 'novo', 'novos')} no período, "
         f"{r['novos_nas_buscas']} {onde}"),
        f"- {_plural(r['leiloes_7d'], 'leilão', 'leilões')} em 7 dias, {r['leiloes_14d']} em 14 dias",
        f"- {_plural(r['acompanhados'], 'imóvel que você acompanha', 'imóveis que você acompanha')}, "
        f"{r['acompanhados_com_leilao_14d']} com leilão em 14 dias",
    ]
    if not r.get("buscas_ativas"):
        linhas.append(f'- Nenhuma busca salva ativa: vale o filtro padrão "{NOME_SEM_BUSCA}". '
                      "Salve uma busca no app para o relatório seguir os seus critérios")
    if r["fontes_com_erro"]:
        linhas.append("- Fontes com erro: "
                      + ", ".join(_limpo(f["nome"]) for f in r["fontes_com_erro"]))
    linhas += _linha_da_conferencia_oficial(r.get("oficial"))

    linhas += ["", "## Alertas", ""]
    linhas += [f"- {a}" for a in rel["alertas"]] or ["Nenhum alerta no período."]

    if not r.get("buscas_ativas"):
        linhas += ["", "## Destaques da primeira coleta" if carga else "## Novos no filtro padrão", ""]
    else:
        linhas += ["", "## Destaques da primeira coleta nas buscas" if carga else "## Novos nas buscas", ""]
    if not any(b["total"] for b in rel["novos"]):
        linhas.append("Nenhum imóvel novo no período atende às buscas.")
    else:
        for bloco in rel["novos"]:
            linhas += [f"### {_limpo(bloco['nome'])} ({bloco['total']})", ""]
            if not bloco["itens"]:
                linhas.append("Nada nesta busca." if carga else "Nada novo nesta busca.")
            linhas += [_linha_item(i, agora) for i in bloco["itens"]]
            resto = bloco["total"] - len(bloco["itens"])
            if resto > 0:
                linhas.append(f"- Mais {_plural(resto, 'imóvel', 'imóveis')} nesta busca no app.")
            linhas.append("")

    if linhas[-1] != "":
        linhas.append("")
    linhas += [f"## Próximos leilões ({JANELA_PROXIMOS_DIAS} dias)", ""]
    if not rel["proximos"]:
        linhas.append("Nenhum leilão acompanhado ou das buscas nos próximos 14 dias.")
    else:
        seguidos = [i for i in rel["proximos"] if i["acompanhado"]]
        demais = [i for i in rel["proximos"] if not i["acompanhado"]]
        linhas += [_linha_item(i, agora, "Acompanhado: ") for i in seguidos]
        linhas += [_linha_item(i, agora) for i in demais[:MAXIMO_PROXIMOS_NO_TEXTO]]
        resto = len(demais) - MAXIMO_PROXIMOS_NO_TEXTO
        if resto > 0:
            linhas.append(f"- Mais {_plural(resto, 'leilão', 'leilões')} das buscas no app.")

    linhas += ["", "## Mudanças nos acompanhados", ""]
    linhas += [_linha_mudanca(e) for e in rel["mudancas_acompanhados"]] or [
        "Nenhuma mudança nos imóveis que você acompanha."]

    linhas += ["", "Confira datas, valores e condições no edital e no site da fonte antes de "
                   "qualquer decisão.",
               "", f'Contagens de dias ("hoje", "amanhã", "em N dias") feitas a partir de {agora:%d/%m/%Y}. '
                   "O app conta a partir do dia em que é aberto.", ""]
    return "\n".join(linhas)


def para_texto_curto(rel: dict) -> str:
    """Até 180 caracteres para a notificação, começando pelo que é mais urgente."""
    r = rel["resumo"]
    partes = []
    urgentes = r.get("acompanhados_com_leilao_3d", 0)
    if urgentes:
        partes.append(_plural(urgentes, "leilão acompanhado", "leilões acompanhados")
                      + f" em até {ALERTA_LEILAO_DIAS} dias")
    novos = r.get("novos_para_notificar", r.get("novos_nas_buscas", 0))
    if novos and r.get("carga_inicial"):
        onde = " nas suas buscas" if r.get("buscas_ativas") else " abertos"
        partes.append("primeira coleta: " + _plural(novos, "imóvel", "imóveis") + onde)
    elif novos:
        onde = " nas suas buscas" if r.get("buscas_ativas") else " no período"
        partes.append(_plural(novos, "novo", "novos") + onde)
    na_semana = r.get("acompanhados_com_leilao_7d", 0)
    if na_semana > urgentes:
        partes.append(_plural(na_semana, "leilão acompanhado", "leilões acompanhados")
                      + " nos próximos 7 dias")
    mudancas = len(rel.get("mudancas_acompanhados") or [])
    if mudancas:
        partes.append(_plural(mudancas, "mudança", "mudanças") + " nos acompanhados")
    erros = len(r.get("fontes_com_erro") or [])
    if erros:
        partes.append(_plural(erros, "fonte com erro", "fontes com erro"))
    if not partes:
        partes.append("Sem novidades nas buscas e nos acompanhados")
        if r.get("leiloes_7d"):
            partes.append(_plural(r["leiloes_7d"], "leilão", "leilões") + " nos próximos 7 dias")

    texto = "Exemplo: " if rel.get("exemplo") else ""
    primeiro = True
    for parte in partes:
        candidato = texto + ("" if primeiro else "; ") + parte
        if len(candidato) > LIMITE_TEXTO_CURTO:
            break
        texto, primeiro = candidato, False
    return texto[:LIMITE_TEXTO_CURTO]
