"""Etapa da coleta que lê a página oficial de cada anúncio aberto e leva os dados para o registro.

Entra depois da deduplicação (só o anúncio principal de cada imóvel é lido) e antes da consolidação.
É à prova de falha: sem acesso aos sites, com um site fora do ar ou com um leitor quebrado, os
registros ficam como vieram das fontes e a coleta segue. Um fio por site, um pedido por vez em cada
site, com intervalo; a etapa inteira tem teto de duração.

Conduta com o site: quando ele recusa, não responde ou deixa de devolver páginas de lote (três vezes
seguidas), a leitura daquele site para nesta rodada. A página de "não encontrado" só vira "lote
retirado" depois de uma releitura de controle mostrar que o site continua respondendo.
"""
from __future__ import annotations

import threading
import time
from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Callable, Mapping, Optional
from urllib.parse import urlsplit

from dataclasses import replace

from ..modelo import BRT, Imovel, de_iso
from ..rede import Cliente, ErroDeRede
from . import carregar_leitores, leitor_para
from .aplicar import (STATUS_POR_SITUACAO, ajustar_rotulos, aplicar, lida_em, nao_lida, presenca, reaproveitar,
                      reaproveitavel)
from .base import PaginaIlegivel, PaginaNaoEncontrada, PaginaOficial, texto_visivel
from .robos import AGENTE, Porteiro

SEGUNDOS_PADRAO = 240.0
INTERVALO_PADRAO = 3.0
FALHAS_SEGUIDAS = 3
# Páginas seguidas que vieram mas não são de lote, quando ainda não há um lote lido para servir de controle.
ESTRANHAS_SEM_CONTROLE = 5
# Leilão a até este prazo é conferido primeiro, em toda rodada; os mais distantes se revezam.
PERTO = timedelta(days=10)
# Leitor que, de repente, discorda da fonte em quase tudo provavelmente quebrou (o site mudou a página).
MINIMO_PARA_DESCONFIAR = 5
AVISO_SITUACAO_SUSPEITA = ("A situação lida na página do leiloeiro parece incorreta e não foi usada. "
                           "Confira no site.")
_MOTIVO_DE_REDE = {"bloqueio_antibot": "bloqueio", "tempo_esgotado": "rede", "conexao": "rede",
                   "resposta_grande": "layout", "url_invalida": "nao_encontrada"}


def cliente_padrao() -> Cliente:
    return Cliente(intervalo_por_host=INTERVALO_PADRAO, tentativas=2, timeout=25,
                   agente_usuario=AGENTE, max_bytes=6_000_000)


def _motivo(erro: ErroDeRede) -> str:
    if erro.status in (404, 410):
        return "nao_encontrada"
    if erro.status in (401, 403, 429, 451):
        return "bloqueio"
    return _MOTIVO_DE_REDE.get(erro.motivo, "rede")


def _site(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


class _Resultados:
    """O que cada fio apurou, por índice do imóvel (os fios escrevem ao mesmo tempo)."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._dados: dict[int, tuple[str, Any]] = {}
        self._interrompidos: dict[str, str] = {}

    def gravar(self, indice: int, estado: str, dado: Any = None) -> None:
        with self._trava:
            self._dados[indice] = (estado, dado)

    def copia(self) -> dict[int, tuple[str, Any]]:
        with self._trava:
            return dict(self._dados)

    def interromper(self, site: str, motivo: str) -> None:
        """Anota que a leitura de um site parou no meio (falhas seguidas)."""
        with self._trava:
            self._interrompidos[site] = motivo

    def interrompidos(self) -> dict[str, str]:
        with self._trava:
            return dict(self._interrompidos)


def _reler(cliente: Any, url: str) -> tuple[str, Optional[PaginaOficial]]:
    """Segunda consulta a um lote: ``("lida", página)``, ``("nao_encontrada", None)`` ou ``("layout", None)``."""
    try:
        leitor = leitor_para(url)
        if leitor is None:
            return "layout", None
        return "lida", leitor.ler(cliente.get_texto(url), url)
    except PaginaNaoEncontrada:
        return "nao_encontrada", None
    except Exception:  # noqa: BLE001  (qualquer outra falha quer dizer "não dá para afirmar")
        return "layout", None


def _ainda_responde(cliente: Any, url: str) -> bool:
    """Relê um lote que acabou de ser lido: o site continua devolvendo páginas de lote?"""
    return _reler(cliente, url)[0] == "lida"


def _ordem(imovel: Imovel, anterior: Optional[Imovel], agora: datetime) -> tuple:
    """A vez de cada lote no seu site.

    Primeiro os de leilão próximo (até :data:`PERTO`), do mais próximo para o mais distante: esses são
    conferidos em toda rodada. Depois os distantes, começando pelo que está há mais tempo sem leitura:
    se o site só atender às primeiras consultas, a cada rodada a vez é de outros lotes.
    """
    data = imovel.proxima_data
    if data:
        try:
            if de_iso(data) - agora <= PERTO:
                return (0, "", data, imovel.id)
        except (TypeError, ValueError):
            pass
    return (1 if data else 2, lida_em(anterior), data or "", imovel.id)


def _ler_site(itens: list[tuple[int, Imovel]], fabrica: Callable[[], Any], limite: float,
              relogio: Callable[[], float], saida: _Resultados) -> None:
    """Lê os lotes de um site, na ordem recebida (ver :func:`_ordem`)."""
    site = _site(itens[0][1].url) if itens else ""
    try:
        cliente = fabrica()
        porteiro = Porteiro(cliente)
    except Exception:  # noqa: BLE001
        for indice, _ in itens:
            saida.gravar(indice, "rede")
        return
    seguidas, estranhas, desistiu = 0, 0, ""
    boa = ""  # endereço do último lote lido com sucesso neste site: serve de controle
    recebeu = False  # o site devolveu alguma página nesta rodada
    # "Não encontrado" visto antes de haver um lote lido que servisse de controle: (índice, endereço).
    sem_controle: list[tuple[int, str]] = []

    def parar(motivo: str) -> str:
        if recebeu:  # site que nem chegou a responder não foi "interrompido": os motivos já dizem isso
            saida.interromper(site, motivo)
        return motivo

    for indice, imovel in itens:
        if desistiu:
            saida.gravar(indice, desistiu)
            continue
        if relogio() > limite:
            saida.gravar(indice, "tempo")
            continue
        try:
            vedado = porteiro.motivo(imovel.url)
            if vedado:
                saida.gravar(indice, vedado)
                if vedado != "robots":
                    desistiu = vedado
                continue
            pagina = cliente.get_texto(imovel.url)
        except ErroDeRede as erro:
            motivo = _motivo(erro)
            saida.gravar(indice, motivo)
            seguidas = seguidas + 1 if motivo in ("bloqueio", "rede") else 0
            if seguidas >= FALHAS_SEGUIDAS:
                desistiu = parar(motivo)
            continue
        except Exception:  # noqa: BLE001  (nada aqui pode derrubar a coleta)
            saida.gravar(indice, "rede")
            continue
        seguidas, recebeu = 0, True
        try:
            leitor = leitor_para(imovel.url)
            if leitor is None:
                saida.gravar(indice, "presenca", texto_visivel(pagina)[:400_000])
            else:
                saida.gravar(indice, "lida", leitor.ler(pagina, imovel.url))
                boa, estranhas = imovel.url, 0
                # Agora o site devolve lotes: os "não encontrados" de antes são consultados de novo, uma vez.
                # Quem continuar assim saiu mesmo do ar; quem vier (o site estava só recusando) é lido.
                for pendente, endereco in sem_controle:
                    if relogio() > limite:
                        break
                    saida.gravar(pendente, *_reler(cliente, endereco))
                sem_controle.clear()
            continue
        except PaginaNaoEncontrada:
            # Lote retirado, ou o site passou a responder "não encontrado" a tudo? Um lote já lido desempata.
            if boa and relogio() <= limite:
                if _ainda_responde(cliente, boa):
                    saida.gravar(indice, "nao_encontrada")
                    estranhas = 0
                else:
                    saida.gravar(indice, "layout")
                    desistiu = parar("layout")
                continue
            saida.gravar(indice, "layout")
            if not boa:
                sem_controle.append((indice, imovel.url))
        except PaginaIlegivel:
            saida.gravar(indice, "layout")
        except Exception:  # noqa: BLE001  (leitor com defeito: o registro fica como estava)
            saida.gravar(indice, "layout")
        # A página veio, mas não é de lote. Seguidas, são sinal de que o site mudou ou limitou as consultas.
        estranhas += 1
        if estranhas >= FALHAS_SEGUIDAS and boa and relogio() <= limite and _ainda_responde(cliente, boa):
            estranhas = 0  # o site continua respondendo: são lotes fora do padrão, um a um
        elif estranhas >= (FALHAS_SEGUIDAS if boa else ESTRANHAS_SEM_CONTROLE):
            desistiu = parar("layout")


def _sem_categoria(imovel: Imovel) -> Imovel:
    """Sem a categoria da fonte, o enriquecimento relê o texto mas mantém a classificação já feita."""
    imovel.categoria_fonte = None
    return imovel


def refazer(candidato: Imovel, original: Imovel, agora: datetime,
            enriquecedor: Callable[[Imovel, datetime], Optional[Imovel]],
            recalculador: Callable[[Imovel, datetime], Imovel]) -> Imovel:
    """Refaz o que depende dos dados que mudaram.

    Com texto novo (a descrição completa da página), o anúncio é relido: sinais, registro, construção.
    Sem texto novo, só se recalcula o que depende de praças, valores e situação, como a coleta faz
    com um registro que ela carrega de um dia para o outro.
    """
    bloco = candidato.oficial
    refeito: Optional[Imovel] = None
    if (candidato.descricao or "") != (original.descricao or ""):
        refeito = enriquecedor(_sem_categoria(candidato), agora)
        if refeito is None:  # com o texto completo o registro sairia do escopo: o texto da fonte fica
            candidato.descricao = original.descricao
            candidato.categoria_fonte = original.categoria_fonte
    if refeito is None:
        refeito = recalculador(candidato, agora)
    refeito.relacionados = list(original.relacionados)
    refeito.oficial = bloco
    ajustar_rotulos(refeito)
    return refeito


def _correcao_grande(candidato: Imovel) -> bool:
    """Outra data (outro dia) ou outro lance (2% ou mais) em relação ao que a fonte dizia."""
    for c in (candidato.oficial or {}).get("corrigido", []):
        de, para = c.get("de"), c.get("para")
        if de is None or para is None:
            continue
        if c.get("campo") == "data" and de_iso(de).astimezone(BRT).date() != de_iso(para).astimezone(BRT).date():
            return True
        if c.get("campo") == "lance_min" and abs(de - para) >= 0.02 * max(de, para):
            return True
    return False


def _fechado_com_data_futura(candidato: Imovel, agora: datetime) -> bool:
    return (candidato.status in STATUS_POR_SITUACAO.values()
            and any(p.data and de_iso(p.data) >= agora for p in candidato.pracas))


def _desconfiar(lidas: list[tuple[int, Imovel, PaginaOficial, Imovel]], agora: datetime) -> tuple[dict[int, Imovel], int]:
    """Confere o conjunto das leituras de um site; devolve os candidatos que mudam e quantos são.

    Um lote fechado antes da data, ou um valor corrigido, é normal. Quase metade dos lotes do site
    nessa condição na mesma rodada é sinal de leitor quebrado: nesses, a situação (ou a leitura
    inteira) não é usada, e o resumo da rodada acusa.
    """
    trocas: dict[int, Imovel] = {}
    if len(lidas) < MINIMO_PARA_DESCONFIAR:
        return trocas, 0
    fechados = [item for item in lidas if _fechado_com_data_futura(item[3], agora)]
    if len(fechados) >= max(4, 0.4 * len(lidas)):
        for indice, imovel, pagina, _ in fechados:
            sem_situacao = replace(pagina, situacao=None, situacao_texto="",
                                   avisos=[AVISO_SITUACAO_SUSPEITA, *pagina.avisos])
            trocas[indice] = aplicar(imovel, sem_situacao, agora)
    corrigidos = [item for item in lidas if _correcao_grande(trocas.get(item[0], item[3]))]
    if len(corrigidos) >= max(5, 0.5 * len(lidas)):
        for indice, imovel, pagina, _ in corrigidos:
            trocas[indice] = nao_lida(imovel, pagina.site, "layout", agora)
    return trocas, len(trocas)


def complementar(imoveis: list[Imovel], agora: datetime, *,
                 anteriores: Optional[Mapping[str, Imovel]] = None,
                 enriquecedor: Optional[Callable[[Imovel, datetime], Optional[Imovel]]] = None,
                 recalculador: Optional[Callable[[Imovel, datetime], Imovel]] = None,
                 fabrica: Callable[[], Any] = cliente_padrao,
                 segundos: float = SEGUNDOS_PADRAO, paralelo: bool = True,
                 relogio: Callable[[], float] = time.monotonic) -> tuple[list[Imovel], dict]:
    """``(imóveis com os dados oficiais, resumo para o meta.json)``.

    ``anteriores`` são os registros da base antes desta coleta (``{id: Imovel}``): quando a leitura de
    hoje falha, a anterior continua valendo por um tempo (ver :func:`garimpo.oficial.aplicar.reaproveitavel`).
    ``enriquecedor`` e ``recalculador`` refazem sinais, nota e derivados depois que os dados mudam
    (padrão: :func:`garimpo.enriquecer.enriquecer` e :func:`garimpo.enriquecer.recalcular_derivados`).
    """
    if enriquecedor is None or recalculador is None:
        from ..enriquecer import enriquecer, recalcular_derivados

        enriquecedor = enriquecedor or enriquecer
        recalculador = recalculador or recalcular_derivados
    anteriores = anteriores or {}
    carregar_leitores()  # antes dos fios: todos já encontram a lista de leitores completa
    inicio = relogio()
    limite = inicio + max(float(segundos), 0.0)

    por_site: dict[str, list[tuple[int, Imovel]]] = {}
    for indice, imovel in enumerate(imoveis):
        url = imovel.url or ""
        if imovel.status == "aberto" and url.startswith("https://") and urlsplit(url).netloc:
            por_site.setdefault(urlsplit(url).netloc.lower(), []).append((indice, imovel))
    for itens in por_site.values():
        itens.sort(key=lambda par: _ordem(par[1], anteriores.get(par[1].id), agora))

    resultados = _Resultados()
    if paralelo and len(por_site) > 1:
        fios = [threading.Thread(target=_ler_site, args=(itens, fabrica, limite, relogio, resultados), daemon=True)
                for itens in por_site.values()]
        for fio in fios:
            fio.start()
        for fio in fios:
            fio.join(timeout=max(limite - relogio(), 0.0) + 60.0)
    else:
        for itens in por_site.values():
            _ler_site(itens, fabrica, limite, relogio, resultados)
    saida = resultados.copia()  # o que um fio ainda vivo gravar depois daqui não entra nesta rodada
    interrompidos = resultados.interrompidos()

    tentados = sum(len(itens) for itens in por_site.values())
    lidos = sum(1 for estado, _ in saida.values() if estado in ("lida", "presenca"))
    resumo: dict[str, Any] = {"tentados": tentados, "lidos": lidos}
    sem_acesso = tentados > 0 and lidos == 0  # ambiente sem acesso aos sites, ou todos fora do ar

    novos = list(imoveis)
    motivos: Counter[str] = Counter()
    suspeitos: dict[str, int] = {}
    corrigidos = fechados = reaproveitados = aproveitados = 0
    for itens in por_site.values():
        # primeiro o conjunto das leituras do site: um leitor quebrado se denuncia pelo todo
        lidas, prontos = [], {}
        for indice, imovel in itens:
            estado, dado = saida.get(indice, ("tempo", None))
            if estado == "lida":
                try:
                    lidas.append((indice, imovel, dado, aplicar(imovel, dado, agora)))
                except Exception:  # noqa: BLE001
                    saida[indice] = ("layout", None)
        try:
            trocas, quantos = _desconfiar(lidas, agora)
        except Exception:  # noqa: BLE001
            trocas, quantos = {}, 0
        if quantos:
            suspeitos[_site(itens[0][1].url)] = quantos
        for indice, _, _, candidato in lidas:
            prontos[indice] = trocas.get(indice, candidato)

        for indice, imovel in itens:
            estado, dado = saida.get(indice, ("tempo", None))
            site = _site(imovel.url)
            antigo = anteriores.get(imovel.id)
            try:
                if estado == "lida":
                    candidato = prontos[indice]
                    if not candidato.oficial.get("lido"):
                        estado = "layout"
                        motivos["layout"] += 1
                elif estado == "presenca":
                    candidato = presenca(imovel, dado, site, agora)
                    if not candidato.oficial.get("lido"):
                        motivos["layout"] += 1
                else:
                    motivos[estado] += 1
                    if reaproveitavel(antigo, imovel, agora, sumiu=estado == "nao_encontrada"):
                        candidato = reaproveitar(imovel, antigo)
                        reaproveitados += 1
                    elif sem_acesso:
                        continue  # sem acesso a site nenhum, o registro fica exatamente como veio da fonte
                    else:
                        candidato = nao_lida(imovel, site, estado, agora)
                refeito = refazer(candidato, imovel, agora, enriquecedor, recalculador)
            except Exception:  # noqa: BLE001  (um registro estranho não interrompe os demais)
                motivos["layout"] += 1
                if sem_acesso:
                    continue
                refeito = nao_lida(imovel, site, "layout", agora)
            bloco = refeito.oficial or {}
            if estado in ("lida", "presenca") and bloco.get("lido") is True:
                aproveitados += 1
            if estado == "lida" and bloco.get("corrigido"):
                corrigidos += 1
            if estado == "lida" and refeito.status != "aberto":
                fechados += 1
            novos[indice] = refeito

    if sem_acesso:
        resumo["sem_acesso"] = True
    else:
        resumo.update({"lidos": aproveitados, "corrigidos": corrigidos, "fechados": fechados})
    if reaproveitados:
        resumo["reaproveitados"] = reaproveitados
    if suspeitos:
        resumo["suspeitos"] = dict(sorted(suspeitos.items()))
    if motivos and not sem_acesso:
        resumo["nao_lidos"] = dict(sorted(motivos.items()))
    if interrompidos and not sem_acesso:
        resumo["interrompidos"] = dict(sorted(interrompidos.items()))
    resumo["segundos"] = round(relogio() - inicio, 1)
    return novos, resumo


_NOMES_DOS_MOTIVOS = {"bloqueio": "o site não permite leitura automática", "robots": "endereço vedado a robôs pelo site",
                      "nao_encontrada": "página não encontrada", "rede": "sem resposta", "layout": "página fora do padrão esperado",
                      "tempo": "ficaram para a próxima rodada"}


def frase_do_resumo(resumo: Optional[dict]) -> str:
    """Uma linha para a saída da coleta."""
    if not resumo or not resumo.get("tentados"):
        return "Páginas oficiais: nenhum anúncio aberto para conferir."
    if resumo.get("sem_acesso"):
        return (f"Páginas oficiais: nenhuma das {resumo['tentados']} pôde ser lida "
                "(sem acesso aos sites dos leiloeiros neste ambiente). Os dados ficaram como vieram das fontes.")
    partes = [f"Páginas oficiais: {resumo['lidos']} lidas de {resumo['tentados']}"]
    nao = resumo.get("nao_lidos") or {}
    if nao:
        partes.append("não lidas: " + ", ".join(f"{n} ({_NOMES_DOS_MOTIVOS.get(m, m)})" for m, n in nao.items()))
    partes.append(f"{resumo.get('corrigidos', 0)} com dado corrigido, {resumo.get('fechados', 0)} fechada(s) no site")
    frase = "; ".join(partes) + f". Tempo: {resumo.get('segundos', 0)} s."
    if resumo.get("suspeitos"):
        frase += (" ATENÇÃO: leitura suspeita (não usada) em "
                  + ", ".join(f"{site} ({n})" for site, n in resumo["suspeitos"].items())
                  + ": o site pode ter mudado a página.")
    if resumo.get("interrompidos"):
        frase += (" Leitura interrompida no meio em "
                  + ", ".join(f"{site} ({_NOMES_DOS_MOTIVOS.get(m, m)})" for site, m in resumo["interrompidos"].items())
                  + ": o resto desse site fica para a próxima rodada.")
    return frase
