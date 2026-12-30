"""Execução das coletas e base de dados em arquivos (fusão com o histórico).

Princípio: a ausência de um imóvel só vira "removido" quando há evidência de que a fonte dele
foi lida. Falha, fonte não executada, zero registros ou erro ao processar o anúncio mantêm o
registro anterior. Uma lista muito menor que a anterior (ver :func:`_fontes_truncadas`) também
não prova nada: as remoções daquela fonte são adiadas.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Collection, Optional

from .deduplicar import (chave_matricula, deduplicar, fundir_campos, ligar_relacionados,
                         normalizar_url)
from .enriquecer import recalcular_derivados
from .feed import esta_aberto, montar_feed, proxima_praca, serializar
from .fontes.base import Fonte
from .modelo import BRT, VERSAO_ESQUEMA, Imovel, Mudanca, SaudeFonte, de_iso, iso
from .rede import Cliente

AVISO_VAZIO = "0 itens: o layout da fonte pode ter mudado"
DIAS_ATE_EXPURGO = 45
DIAS_DE_HISTORICO = 120
# Só se desconfia de lista truncada quando a fonte tinha pelo menos este número de abertos.
MINIMO_PARA_DESCONFIAR = 10
AVISO_TRUNCADA = "lista muito menor que a anterior ({} de {}): remoções adiadas"

Enriquecedor = Callable[[Imovel, datetime], Optional[Imovel]]


@dataclass
class ResultadoColeta:
    imoveis: list[Imovel]
    saude: list[SaudeFonte]
    # Ids vistos na fonte mas não aproveitados (erro ou descarte): o registro anterior fica.
    preservar: set[str] = field(default_factory=set)
    # Resumo da leitura das páginas oficiais (garimpo.oficial.etapa), quando a etapa rodou.
    oficial: Optional[dict] = None


def executar_coleta(fontes: list[Fonte], cliente: Cliente, agora: datetime, *,
                    enriquecedor: Optional[Enriquecedor] = None,
                    principais: Collection[str] = ()) -> ResultadoColeta:
    """Roda cada fonte isoladamente, enriquece os candidatos e deduplica entre fontes.

    ``principais`` são os ids da base: num grupo de anúncios repetidos, o que já dava nome ao
    registro continua dando (ver :func:`~garimpo.deduplicar.deduplicar`).
    """
    recalcular = None
    if enriquecedor is None:
        from .enriquecer import enriquecer as enriquecedor
        recalcular = recalcular_derivados

    todos: list[Imovel] = []
    saude: list[SaudeFonte] = []
    preservar: set[str] = set()
    for fonte in fontes:
        inicio = time.monotonic()
        aceitos: dict[str, Imovel] = {}
        brutos = 0
        falhas: list[str] = []
        erro = None
        try:
            for candidato in fonte.coletar(cliente):
                brutos += 1
                identificador = candidato.id
                try:
                    imovel = enriquecedor(candidato, agora)
                except Exception as e:  # um anúncio estranho não derruba a fonte
                    falhas.append(f"{identificador}: {type(e).__name__}")
                    preservar.add(identificador)
                    continue
                if imovel is None:
                    preservar.add(identificador)
                else:
                    aceitos.setdefault(imovel.id, imovel)
        except Exception as e:  # uma fonte com defeito não derruba as demais
            erro = f"{type(e).__name__}: {e}"[:300]

        avisos: list[str] = []
        if erro is None and brutos == 0:
            avisos.append(AVISO_VAZIO)  # precisa vir primeiro: consolidar confere o começo do texto
        elif falhas:
            avisos.append(f"{len(falhas)} registro(s) com erro de processamento, ex.: {falhas[0]}")
        # Aviso do próprio adaptador (base parada, registros descartados...).
        do_adaptador = getattr(fonte, "aviso", None)
        if do_adaptador:
            avisos.append(str(do_adaptador))
        aviso = "; ".join(avisos) or None
        todos.extend(aceitos.values())
        saude.append(SaudeFonte(
            id=fonte.id, nome=fonte.nome, ok=erro is None, itens=len(aceitos), brutos=brutos,
            erro=erro, coletado_em=iso(agora),
            duracao_s=round(time.monotonic() - inicio, 2), aviso=aviso))

    imoveis = deduplicar(todos, {f.id: f.prioridade for f in fontes}, principais)
    if recalcular is not None:
        # Depois da fusão o registro tem dados que o anúncio principal não tinha (área,
        # avaliação, matrícula, alertas): a nota e os derivados são refeitos sobre o conjunto.
        for k, imovel in enumerate(imoveis):
            if imovel.outras_fontes:
                refeito = recalcular(imovel, agora)
                refeito.relacionados = imovel.relacionados
                imoveis[k] = refeito
    return ResultadoColeta(imoveis, saude, preservar)


# ----- leitura e escrita ------------------------------------------------------

def _ler_json(caminho: Path, padrao):
    """Arquivo ausente devolve ``padrao``; arquivo corrompido é erro (para não perder histórico)."""
    try:
        texto = caminho.read_text("utf-8")
    except FileNotFoundError:
        return padrao
    try:
        return json.loads(texto)
    except ValueError as erro:
        raise ValueError(f"Arquivo de dados corrompido: {caminho} ({erro})") from erro


def carregar_imoveis(dir_dados: Path) -> list[Imovel]:
    return [Imovel.de_dict(d) for d in _ler_json(Path(dir_dados) / "imoveis.json", [])]


def _compacto(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _lista_por_linha(registros: list[dict]) -> str:
    if not registros:
        return "[]\n"
    return "[\n" + ",\n".join(_compacto(r) for r in registros) + "\n]\n"


def _gravar(caminho: Path, texto: str) -> None:
    descritor, temporario = tempfile.mkstemp(dir=caminho.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(descritor, "w", encoding="utf-8", newline="\n") as arquivo:
            arquivo.write(texto)
        os.chmod(temporario, 0o644)
        os.replace(temporario, caminho)
    except BaseException:
        Path(temporario).unlink(missing_ok=True)
        raise


# ----- datas e derivados ------------------------------------------------------

def _pracas_passadas(imovel: Imovel, agora: datetime) -> bool:
    return bool(imovel.pracas) and proxima_praca(imovel.pracas, agora) is None


def _ultima_praca(imovel: Imovel) -> Optional[date]:
    datas = [p.quando().astimezone(BRT).date() for p in imovel.pracas if p.data]
    return max(datas) if datas else None


def _derivar(imovel: Imovel, agora: datetime) -> None:
    """Refaz o que depende do relógio (seção 1 do contrato), inclusive sinais derivados e nota.

    O ``status`` não é alterado aqui: quem decide é a fusão com o histórico.
    """
    novo = recalcular_derivados(imovel, agora)
    for campo in ("titulo", "descricao", "endereco", "cartorio", "proxima_data", "lance_min", "desagio_pct",
                  "preco_ha", "sinais", "sinais_trechos", "tem_construcao", "construcao_trecho", "ramo", "tribunal",
                  "data_divergente", "lance_divergente", "nota", "nota_fatores"):
        setattr(imovel, campo, getattr(novo, campo))


def _expurgavel(imovel: Imovel, hoje: date) -> bool:
    if imovel.status == "aberto":
        return False
    datas = [d for d in (_ultima_praca(imovel),
                         date.fromisoformat(imovel.visto_em) if imovel.visto_em else None) if d]
    return bool(datas) and (hoje - max(datas)).days > DIAS_ATE_EXPURGO


def _velho_demais(imovel: Imovel, hoje: date) -> bool:
    """Anúncio inédito de leilão encerrado há muito tempo: nem entra na base."""
    ultima = _ultima_praca(imovel)
    return (imovel.status != "aberto" and ultima is not None
            and (hoje - ultima).days > DIAS_ATE_EXPURGO)


# ----- correspondência com a base anterior ------------------------------------

def _ids(imovel: Imovel) -> set[str]:
    return {imovel.id} | {o["id"] for o in imovel.outras_fontes if o.get("id")}


def _urls(imovel: Imovel) -> set[str]:
    urls = {imovel.url} | {o.get("url") for o in imovel.outras_fontes}
    return {normalizar_url(u) for u in urls} - {""}


def _fontes_de(imovel: Imovel) -> set[str]:
    return {imovel.fonte} | {o["fonte"] for o in imovel.outras_fontes if o.get("fonte")}


def _mesma_matricula_ou_ausente(a: Imovel, b: Imovel) -> bool:
    x, y = chave_matricula(a.matricula), chave_matricula(b.matricula)
    return x is None or y is None or x == y


def _casar(novos: list[Imovel], anteriores: dict[str, Imovel]) -> tuple[dict, set]:
    """Liga cada registro novo a um anterior, preservando o id mesmo se o principal mudou.

    Devolve ``{id novo: registro anterior}`` e os ids anteriores absorvidos por uma fusão.
    """
    pares: dict[str, Imovel] = {}
    usados: set[str] = set()
    for novo in novos:
        if novo.id in anteriores:
            pares[novo.id] = anteriores[novo.id]
            usados.add(novo.id)

    por_id: dict[str, set[str]] = {}
    por_url: dict[str, set[str]] = {}
    por_url_principal: dict[str, set[str]] = {}
    for antigo in anteriores.values():
        por_url_principal.setdefault(normalizar_url(antigo.url), set()).add(antigo.id)
        for i in _ids(antigo):
            por_id.setdefault(i, set()).add(antigo.id)
        for u in _urls(antigo):
            por_url.setdefault(u, set()).add(antigo.id)

    def ordem(antigo: Imovel):
        return (antigo.primeira_vez or "", antigo.id)

    def escolher(novo: Imovel, candidatos: set[str]) -> Optional[Imovel]:
        livres = [anteriores[c] for c in candidatos - usados
                  if _mesma_matricula_ou_ausente(novo, anteriores[c])]
        return min(livres, key=ordem) if livres else None

    absorvidos: set[str] = set()
    for novo in novos:
        # Anteriores que o registro novo declara conter (pelo id ou pela URL principal).
        contidos = {i for i in _ids(novo) if i in anteriores}
        for url in _urls(novo):
            contidos |= por_url_principal.get(url, set())
        if novo.id not in pares:
            antigo = escolher(novo, contidos)
            if antigo is None:
                # O principal anterior lembra deste anúncio como fonte secundária.
                antigo = escolher(novo, por_id.get(novo.id, set())
                                  | por_url.get(normalizar_url(novo.url), set()))
            if antigo is not None:
                pares[novo.id] = antigo
                usados.add(antigo.id)
        for candidato in sorted(contidos - usados):
            if _mesma_matricula_ou_ausente(novo, anteriores[candidato]):
                absorvidos.add(candidato)
                usados.add(candidato)
    return pares, absorvidos


# ----- lista truncada ---------------------------------------------------------

def _fontes_truncadas(saude: list[SaudeFonte], anteriores: list[Imovel], preservar: set[str],
                      agora: datetime) -> dict[str, tuple[int, int]]:
    """Fontes que devolveram menos da metade do que tinham aberto: ``{id: (N, M)}``.

    ``M`` conta os anúncios da fonte (como principal ou secundária) nos imóveis da base anterior
    que ainda estariam abertos hoje: o que já venceu pela data não é sinal de lista cortada.
    ``N`` são os anúncios aproveitados agora, mais os já conhecidos que vieram mas não puderam
    ser processados.
    """
    abertos: dict[str, set[str]] = {}
    for imovel in anteriores:
        if imovel.status != "aberto" or _pracas_passadas(imovel, agora):
            continue
        anuncios = [(imovel.fonte, imovel.id)]
        anuncios += [(o.get("fonte"), o.get("id")) for o in imovel.outras_fontes]
        for fonte, ident in anuncios:
            if fonte and ident:
                abertos.setdefault(fonte, set()).add(ident)

    truncadas = {}
    for s in saude:
        conhecidos = abertos.get(s.id, set())
        devolvidos = s.itens + len(conhecidos & preservar)
        if len(conhecidos) >= MINIMO_PARA_DESCONFIAR and 2 * devolvidos < len(conhecidos):
            truncadas[s.id] = (devolvidos, len(conhecidos))
    return truncadas


# ----- consolidação -----------------------------------------------------------

def _evento(agora: datetime, imovel: Imovel, tipo: str, de=None, para=None) -> Mudanca:
    return Mudanca(quando=iso(agora), id=imovel.id, tipo=tipo, titulo=imovel.titulo,
                   municipio=imovel.municipio, de=de, para=para)


def _lido_no_site(imovel: Imovel) -> bool:
    """As praças e os valores do registro vêm da página do leiloeiro (e não da base de terceiros)?"""
    bloco = imovel.oficial
    return isinstance(bloco, dict) and bloco.get("lido") is True and bloco.get("metodo") != "presenca"


def _comparar(antes: Imovel, depois: Imovel, agora: datetime) -> list[Mudanca]:
    eventos: list[Mudanca] = []
    if antes.status == "removido" and depois.status != "removido":
        eventos.append(_evento(agora, depois, "voltou", antes.status, depois.status))
    elif antes.status != depois.status:
        eventos.append(_evento(agora, depois, "status", antes.status, depois.status))

    # Quando a origem dos dados troca (base de terceiros x página do leiloeiro), a diferença de valor
    # ou de data é correção do que já se sabia, não novidade do leilão.
    if _lido_no_site(antes) != _lido_no_site(depois):
        return eventos

    de, para = antes.lance_min, depois.lance_min
    if para is not None and (de is None or round(de, 2) != round(para, 2)):
        eventos.append(_evento(agora, depois, "preco", de, para))

    datas_antes = {p.quando() for p in antes.pracas if p.data}
    datas_depois = {p.quando() for p in depois.pracas if p.data}
    sairam = sorted(datas_antes - datas_depois)
    entraram = sorted(datas_depois - datas_antes)
    # A fonte deixar de listar (ou passar a listar) uma praça que já passou não é mudança de data.
    futuras = [d for d in entraram if d >= agora]
    if futuras or any(d >= agora for d in sairam):
        eventos.append(_evento(agora, depois, "data",
                               iso(sairam[0]) if sairam else None,
                               iso(futuras[0]) if futuras else None))
    return eventos


def _manter(antigo: Imovel, agora: datetime) -> tuple[Imovel, list[Mudanca]]:
    """Registro sem informação nova: só os efeitos da passagem do tempo."""
    atual = copy.deepcopy(antigo)
    _derivar(atual, agora)
    eventos: list[Mudanca] = []
    if atual.status == "aberto" and _pracas_passadas(atual, agora):
        atual.status = "encerrado"
        eventos.append(_evento(agora, atual, "status", "aberto", "encerrado"))
    elif atual.status == "aberto":
        de, para = antigo.lance_min, atual.lance_min
        if para is not None and de is not None and round(de, 2) != round(para, 2):
            eventos.append(_evento(agora, atual, "preco", de, para))
    if eventos:
        atual.atualizado_em = agora.date().isoformat()
    return atual, eventos


def _ausente(antigo: Imovel, agora: datetime) -> tuple[Imovel, list[Mudanca]]:
    """A fonte foi lida e o imóvel não está mais lá."""
    atual = copy.deepcopy(antigo)
    _derivar(atual, agora)
    eventos: list[Mudanca] = []
    if atual.status in ("aberto", "suspenso"):
        if _pracas_passadas(atual, agora):
            atual.status = "encerrado"
            eventos.append(_evento(agora, atual, "status", antigo.status, "encerrado"))
        else:
            atual.status = "removido"
            eventos.append(_evento(agora, atual, "removido", antigo.status, "removido"))
        atual.atualizado_em = agora.date().isoformat()
    return atual, eventos


def _atualizar(novo: Imovel, antigo: Imovel, indisponiveis: Callable[[str], bool],
               agora: datetime) -> tuple[Imovel, list[Mudanca]]:
    """Imóvel conhecido que voltou a aparecer."""
    hoje = agora.date().isoformat()
    primeira = min(d for d in (antigo.primeira_vez, hoje) if d)

    if novo.fonte != antigo.fonte and indisponiveis(antigo.fonte):
        # Só uma fonte secundária respondeu: os dados da principal continuam valendo.
        atual, eventos = _manter(antigo, agora)
        atual.visto_em, atual.primeira_vez = hoje, primeira
        return atual, eventos

    atual = copy.deepcopy(novo)
    atual.id = antigo.id
    atual.primeira_vez = primeira
    atual.visto_em = hoje

    if any(indisponiveis(f) for f in _fontes_de(antigo)):
        fundir_campos(atual, [antigo])
        conhecidas = {(o.get("fonte"), o.get("id")) for o in atual.outras_fontes}
        atual.outras_fontes += [
            dict(o) for o in antigo.outras_fontes
            if indisponiveis(o.get("fonte") or "") and (o.get("fonte"), o.get("id")) not in conhecidas]
        atual.outras_fontes.sort(key=lambda o: (o.get("fonte") or "", o.get("id") or ""))
        _derivar(atual, agora)

    # A capa local já baixada não se perde porque esta coleta não a trouxe.
    if not any(not f.startswith("https://") for f in atual.fotos):
        atual.fotos = [f for f in antigo.fotos if not f.startswith("https://")] + atual.fotos

    eventos = _comparar(antigo, atual, agora)
    atual.atualizado_em = hoje if eventos else antigo.atualizado_em
    return atual, eventos


def _apagar_capas(dir_dados: Path, expurgados: list[Imovel], mantidos: list[Imovel]) -> None:
    pasta = (dir_dados / "fotos").resolve()
    em_uso = {(dir_dados / f).resolve() for i in mantidos for f in i.fotos
              if not f.startswith("https://")}
    for imovel in expurgados:
        locais = [f for f in imovel.fotos if not f.startswith("https://")]
        for relativo in [f"fotos/{imovel.id}.webp", *locais]:
            caminho = (dir_dados / relativo).resolve()
            if caminho.parent == pasta and caminho not in em_uso and caminho.is_file():
                caminho.unlink()


def consolidar(dir_dados: Path, resultado: ResultadoColeta, agora: datetime,
               exemplo: bool = False) -> dict:
    """Funde a coleta com a base anterior e grava os quatro arquivos publicados.

    Dados de demonstração nunca se misturam com dados reais: uma coleta real descarta a base
    de demonstração, e gravar demonstração sobre uma base real é erro.
    """
    dir_dados = Path(dir_dados)
    dir_dados.mkdir(parents=True, exist_ok=True)
    hoje = agora.date()

    lista_anterior = carregar_imoveis(dir_dados)
    historico = _ler_json(dir_dados / "mudancas.json", [])
    meta_anterior = _ler_json(dir_dados / "meta.json", {})
    if "exemplo" in meta_anterior and bool(meta_anterior["exemplo"]) != exemplo:
        if exemplo and lista_anterior:
            raise ValueError(
                f"{dir_dados} tem dados reais; grave a demonstração em outra pasta")
        lista_anterior, historico = [], []
    anteriores = {i.id: i for i in lista_anterior}

    # Fonte que falhou, não rodou ou não devolveu nada não prova que um imóvel saiu do ar.
    lidas = {s.id for s in resultado.saude
             if s.ok and not (s.aviso or "").startswith(AVISO_VAZIO)}
    # Nem a que devolveu muito menos que antes. O aviso fica na saúde (meta.json e tabela).
    truncadas = _fontes_truncadas(
        [s for s in resultado.saude if s.id in lidas], lista_anterior, resultado.preservar, agora)
    for s in resultado.saude:
        if s.id in truncadas:
            aviso = AVISO_TRUNCADA.format(*truncadas[s.id])
            if aviso not in (s.aviso or ""):
                s.aviso = f"{s.aviso}; {aviso}" if s.aviso else aviso
    lidas -= set(truncadas)

    def indisponivel(fonte: str) -> bool:
        return fonte not in lidas

    novos = sorted(resultado.imoveis, key=lambda i: i.id)
    pares, absorvidos = _casar(novos, anteriores)
    # Anúncios que a base já conhecia dentro de outro registro: se voltam a ser um registro próprio
    # (a data de um deles mudou, por exemplo), não são novidade.
    ja_vistos: dict[str, Imovel] = {}
    for antigo in lista_anterior:
        for ident in _ids(antigo) - {antigo.id}:
            ja_vistos.setdefault(ident, antigo)

    finais: dict[str, Imovel] = {}
    eventos: list[Mudanca] = []
    for novo in novos:
        antigo = pares.get(novo.id)
        if antigo is None:
            atual = copy.deepcopy(novo)
            # A demonstração traz um histórico inventado, que é respeitado.
            historico_pronto = exemplo and bool(atual.primeira_vez)
            if historico_pronto:
                atual.visto_em = atual.visto_em or hoje.isoformat()
                atual.atualizado_em = atual.atualizado_em or atual.primeira_vez
            else:
                atual.primeira_vez = atual.visto_em = atual.atualizado_em = hoje.isoformat()
            if _velho_demais(atual, hoje):
                continue
            finais[atual.id] = atual
            if novo.id in ja_vistos and not historico_pronto:
                atual.primeira_vez = ja_vistos[novo.id].primeira_vez or atual.primeira_vez
                continue
            evento = _evento(agora, atual, "novo")
            if historico_pronto:
                dia = date.fromisoformat(atual.primeira_vez)
                evento.quando = iso(agora.replace(year=dia.year, month=dia.month, day=dia.day))
            eventos.append(evento)
        else:
            atual, do_imovel = _atualizar(novo, antigo, indisponivel, agora)
            finais[atual.id] = atual
            eventos.extend(do_imovel)

    casados = {antigo.id for antigo in pares.values()}
    for antigo in lista_anterior:
        if antigo.id in casados or antigo.id in absorvidos or antigo.id in finais:
            continue
        sem_evidencia = (any(indisponivel(f) for f in _fontes_de(antigo))
                         or bool(_ids(antigo) & resultado.preservar))
        atual, do_imovel = (_manter if sem_evidencia else _ausente)(antigo, agora)
        finais[atual.id] = atual
        eventos.extend(do_imovel)

    expurgados = [i for i in finais.values() if _expurgavel(i, hoje)]
    fora = {i.id for i in expurgados}
    mantidos = sorted(
        (i for i in finais.values() if i.id not in fora),
        key=lambda i: (i.proxima_data is None,
                       de_iso(i.proxima_data) if i.proxima_data else agora, i.id))
    eventos = [e for e in eventos if e.id not in fora]

    limite = agora - timedelta(days=DIAS_DE_HISTORICO)
    todos_eventos = [{k: v for k, v in asdict(e).items() if v is not None} for e in eventos]
    todos_eventos += historico
    todos_eventos = sorted(
        (e for e in todos_eventos if de_iso(e["quando"]) >= limite),
        key=lambda e: de_iso(e["quando"]), reverse=True)

    ligar_relacionados(mantidos)
    abertos = sum(esta_aberto(i, agora) for i in mantidos)
    # De onde vem o total: o app explica por que lidos, imóveis e abertos diferem.
    desta_coleta = {(pares[n.id].id if n.id in pares else n.id) for n in novos} & {i.id for i in mantidos}
    contagem = {
        "lidos": sum(s.itens for s in resultado.saude),
        "unicos": len(novos),
        "fora": len(novos) - len(desta_coleta),
        "anteriores": len(mantidos) - len(desta_coleta),
    }
    # Primeira coleta desta base: tudo o que veio nela é o ponto de partida, não novidade.
    base_em = meta_anterior.get("base_em") if lista_anterior else None
    if not isinstance(base_em, str) or not base_em:
        base_em = (meta_anterior.get("gerado_em") if lista_anterior else None) or iso(agora)
    meta = {
        "versao_esquema": VERSAO_ESQUEMA,
        "gerado_em": iso(agora),
        "base_em": base_em,
        "total": len(mantidos),
        "abertos": abertos,
        "contagem": contagem,
        "fontes": [{k: v for k, v in asdict(s).items() if v is not None} for s in resultado.saude],
        "exemplo": bool(exemplo),
    }
    if resultado.oficial:
        meta["oficial"] = resultado.oficial
    textos = {
        "imoveis.json": _lista_por_linha([i.para_dict() for i in mantidos]),
        "mudancas.json": _lista_por_linha(todos_eventos),
        "meta.json": json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
        "feed.json": serializar(montar_feed(mantidos, agora, exemplo)),
    }
    for nome, texto in textos.items():
        _gravar(dir_dados / nome, texto)
    _apagar_capas(dir_dados, expurgados, mantidos)

    encerrados = {e.id for e in eventos if e.tipo == "status" and e.para == "encerrado"}
    return {
        "novos": sum(e.tipo == "novo" for e in eventos),
        "alterados": len({e.id for e in eventos if e.tipo in ("preco", "data", "status", "voltou")}
                         - encerrados),
        "removidos": sum(e.tipo == "removido" for e in eventos),
        "encerrados": len(encerrados),
        "total": len(mantidos),
        "abertos": abertos,
    }
