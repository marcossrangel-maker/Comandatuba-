#!/usr/bin/env python3
"""Rodada automática do Garimpo Rural em dois comandos, para a tarefa agendada (docs/operacao.md).

  preparar  recria a base a partir do banco do app, coleta, confere e monta as folhas de capas novas
  fechar    prepara tudo o que vai para o banco: a coleta, o resumo do widget, o relatório (segundas
            e quintas), a due diligence pedida no app e a ficha da rotina

Quem roda (uma sessão agendada) só faz o que o script não pode fazer: ler as coleções do banco para
arquivos (db_list com as_file), olhar e enviar as folhas de capas (upload_asset), gravar os documentos
(db_write_files, db_write) e avisar o usuário. Cada comando termina imprimindo um JSON com o que fazer
a seguir; o que os passos intermediários dizem vai para a saída de erro.

Nada aqui vai para o repositório: a pasta de trabalho guarda anúncios de terceiros e o estado privado.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
sys.path.insert(0, str(RAIZ / "collector"))

import dados_widget  # noqa: E402
import plano_banco as banco  # noqa: E402

BRT = banco.BRT
COLECOES = ("dados", "buscas", "catalogo", "config", "pedidos", "dd", "relatorios")
DIAS_DE_RELATORIO = {0: "segunda", 3: "quinta"}
AGENDA = "todo dia de manhã; relatório às segundas e quintas"
MAX_DD = 5                  # pedidos novos de due diligence atendidos por rodada
MAX_RODADAS_APROFUNDADA = 3  # vezes em que um pedido aprofundado é entregue à sessão antes de fechar com o parecer automático
CARENCIA_APROFUNDADA = dt.timedelta(hours=2)  # tempo da sessão que pegou a análise antes de o pedido ir para outra
MAX_RELATORIOS = 30         # relatórios guardados no banco
LIMITE_DOC = 240_000        # bytes; o banco aceita 256 KiB por documento
RE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
RE_GATILHO = re.compile(r"^trig_[A-Za-z0-9]+$")
RE_ANEXO = re.compile(r"^([^:=]+):([a-z_]+)=(.+)$")


class Erro(Exception):
    """Falha que interrompe a rodada sem gravar nada."""


def _agora(texto: str | None) -> dt.datetime:
    if texto:
        valor = dt.datetime.fromisoformat(texto)
        return valor if valor.tzinfo else valor.replace(tzinfo=BRT)
    return dt.datetime.now(tz=BRT).replace(microsecond=0)


def _instante(valor: Any) -> dt.datetime | None:
    try:
        quando = dt.datetime.fromisoformat(str(valor))
    except ValueError:
        return None
    return quando if quando.tzinfo else quando.replace(tzinfo=BRT)


def _iso(quando: dt.datetime) -> str:
    return quando.astimezone(BRT).isoformat(timespec="seconds")


def _ler(caminho: Path) -> Any:
    return json.loads(caminho.read_text("utf-8"))


def _gravar(caminho: Path, valor: Any) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(valor, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return caminho


def _docs(caminho: str | None) -> dict[str, dict]:
    """{id: {"data", "version"}} de um arquivo que db_list gravou; vazio quando não há arquivo."""
    return banco.ler_despejos([Path(caminho)]) if caminho else {}


def _lista(docs: dict[str, dict]) -> list[dict]:
    return [{**d["data"], "id": d["data"].get("id") or ident}
            for ident, d in sorted(docs.items()) if isinstance(d.get("data"), dict)]


def _garimpo(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "garimpo", *args], cwd=RAIZ / "collector",
                          capture_output=True, text=True, timeout=1500)


def _exigir(r: subprocess.CompletedProcess, o_que: str) -> None:
    sys.stderr.write(r.stdout + r.stderr)
    if r.returncode != 0:
        raise Erro(f"{o_que} (código {r.returncode}): {(r.stderr or r.stdout).strip()[-400:]}")


def _abertos(dados: Path) -> int:
    arquivo = dados / "imoveis.json"
    if not arquivo.exists():
        return 0
    return sum(1 for i in _ler(arquivo) if isinstance(i, dict) and i.get("status") == "aberto")


def _rodadas(p: dict) -> int:
    """Quantas vezes o pedido aprofundado já foi entregue a uma sessão. Valor estranho no banco conta como zero."""
    valor = p.get("aprofundada_rodadas")
    certo = isinstance(valor, (int, float)) and not isinstance(valor, bool) and 0 < valor < 1000
    return int(valor) if certo else 0


def _espera_a_vez(p: dict, agora: dt.datetime) -> bool:
    """Pedido aprofundado ``em_andamento`` que pode ser entregue à sessão desta rodada.

    Quem ficou atrás de outro numa rodada anterior (``aprofundada_na_fila``) pode entrar logo. Quem já foi entregue a
    uma sessão só volta depois da carência: o app dispara uma rodada a cada pedido, e a rodada disparada minutos
    depois não pode refazer a análise que outra sessão ainda está fazendo. Sem data legível, entra: é melhor
    refazer do que deixar o pedido parado.
    """
    if p.get("status") != "em_andamento" or p.get("nivel") != "aprofundada":
        return False
    if p.get("aprofundada_na_fila") is True:
        return True
    entregue = _instante(p.get("aprofundada_vez_em") or p.get("atualizado_em"))
    return entregue is None or agora - entregue >= CARENCIA_APROFUNDADA


def _aprofundada_deste_pedido(feita: dict, p: dict) -> bool:
    """A análise aprofundada gravada em ``dd/<id>`` é a deste pedido, e não a de um pedido anterior, depois refeito?"""
    if feita.get("nivel") != "aprofundada" or not feita.get("memorando_md"):
        return False
    pedido_em, gerado_em = _instante(p.get("pedido_em")), _instante(feita.get("gerado_em"))
    return pedido_em is None or (gerado_em is not None and gerado_em >= pedido_em)


def _fila_de_dd(pedidos: dict[str, dict], agora: dt.datetime) -> list[tuple[str, dict]]:
    """Pedidos de due diligence a atender nesta rodada, na ordem de atendimento.

    A sessão que conduz a rodada só faz UMA análise aprofundada por rodada. Por isso entram: o pedido aprofundado
    mais antigo que espera a vez (``_espera_a_vez``), se houver, e depois os pedidos novos (``pendente``), do mais
    antigo para o mais novo, até ``MAX_DD``. Os outros aprofundados em espera não são tocados nesta rodada.
    """
    esperam, novos = [], []
    for ident, d in pedidos.items():
        p = d.get("data")
        if not isinstance(p, dict) or not RE_ID.match(ident):
            continue
        item = ((str(p.get("pedido_em") or ""), ident), ident, d)
        if p.get("status") == "pendente":
            novos.append(item)
        elif _espera_a_vez(p, agora):
            esperam.append(item)
    esperam.sort(key=lambda x: x[0])
    novos.sort(key=lambda x: x[0])
    return [(ident, d) for _, ident, d in esperam[:1] + novos[:MAX_DD]]


def _op(op: str, caminho_doc: str, arquivo: Path, antigo: dict | None) -> dict:
    item = {"op": op, "path": caminho_doc, "file_path": str(arquivo.resolve())}
    if antigo and antigo.get("version"):
        item["ifVersion"] = int(antigo["version"])
    return item


# ----------------------------------------------------------------------------- preparar

def preparar(a: argparse.Namespace) -> dict:
    trabalho = a.trabalho.resolve()
    dados, saida = trabalho / "data", trabalho / "banco"
    agora = _agora(a.agora)
    despejos = {nome: str(Path(getattr(a, nome)).resolve()) for nome in COLECOES if getattr(a, nome)}
    dump = [Path(despejos["dados"])] if "dados" in despejos else []
    dados.mkdir(parents=True, exist_ok=True)

    primeira = True
    with contextlib.redirect_stdout(sys.stderr):
        if dump:
            primeira = banco.restaurar(dump, dados) == 3
    antes = _abertos(dados)

    coleta = ["coletar", "--dados", str(dados), "--agora", _iso(agora)]
    if (dados / "capas-publicadas.json").exists():
        coleta += ["--capas-publicadas", str(dados / "capas-publicadas.json")]
    if a.fontes:
        coleta += ["--fontes", a.fontes]
    if not a.sem_paginas_oficiais:
        # confere data, valor e situação na página de cada leiloeiro; sem acesso aos sites, nada muda
        coleta += ["--paginas-oficiais", "--oficial-segundos", str(a.oficial_segundos)]
    _exigir(_garimpo(*coleta), "a coleta falhou")
    _exigir(_garimpo("validar", "--dados", str(dados)), "a base coletada não passou na conferência")

    meta = _ler(dados / "meta.json")
    depois = _abertos(dados)
    com_erro = [f.get("id") for f in meta.get("fontes") or [] if not f.get("ok", True)]
    if antes >= 20 and depois < antes * 0.5 and not a.forcar:
        raise Erro(f"coleta suspeita: os anúncios abertos caíram de {antes} para {depois}. Nada foi gravado")

    with contextlib.redirect_stdout(sys.stderr):
        banco.folhas(dados, saida, dump, agora)
    registro = _ler(saida / "folhas.json") if (saida / "folhas.json").exists() else {}
    folhas = [{"id": ident, "arquivo": f["arquivo"], "capas": len(f["ids"])} for ident, f in sorted(registro.items())]

    pedidos = []
    for ident, d in _fila_de_dd(_docs(despejos.get("pedidos")), agora):
        p = d["data"]
        pedidos.append({"imovel": ident, "nivel": p.get("nivel") or "automatica",
                        "anexos": [x for x in p.get("anexos") or [] if isinstance(x, dict)]})

    _gravar(trabalho / "rotina.json", {"despejos": despejos, "agora": _iso(agora), "primeira": primeira})
    return {
        "etapa": "preparar", "ok": True,
        "coleta": {"imoveis": meta.get("total"), "abertos": depois, "abertos_antes": antes,
                   "primeira_coleta": primeira, "fontes_com_erro": com_erro,
                   "paginas_oficiais": meta.get("oficial")},
        "folhas": folhas,
        "pedidos_de_dd": pedidos,
        "proximo": ("Olhe cada folha com Read e envie com upload_asset; depois rode fechar com um "
                    "--folha ID=ASSET para cada uma." if folhas else "Sem capas novas: rode fechar."),
    }


# ----------------------------------------------------------------------------- fechar

def reunidos(imoveis: list[dict]) -> dict[str, str]:
    """{id absorvido: id do registro que ficou}, dos anúncios que a coleta juntou por serem do mesmo imóvel."""
    ids = {str(i.get("id")) for i in imoveis}
    return {str(o["id"]): str(i["id"]) for i in imoveis if i.get("id") for o in i.get("outras_fontes") or []
            if isinstance(o, dict) and o.get("id") and str(o["id"]) not in ids}


def contar_novos(imoveis: list[dict], buscas: list[dict], catalogo: list[dict],
                 desde: dt.datetime, agora: dt.datetime) -> int:
    """Anúncios abertos vistos pela primeira vez depois de ``desde`` que passam em alguma busca que notifica.

    É a regra do selo "Novo" do app (por instante, não por dia). Sem busca salva vale a busca padrão.
    """
    from garimpo.filtros import filtro_padrao, passa
    from garimpo.relatorio import _aberto

    ativas = [b for b in buscas if b.get("ativo", True)]
    notificam = [b for b in ativas if b.get("notificar", True)] if ativas else [filtro_padrao()]
    descartados = {str(c.get("id")) for c in catalogo if c.get("etapa") == "descartado"}
    seguidos = {str(c.get("id")) for c in catalogo} - descartados
    descartados |= {atual for antigo, atual in reunidos(imoveis).items() if antigo in descartados and atual not in seguidos}
    total = 0
    for d in imoveis:
        quando = _instante(d.get("primeira_vez")) if isinstance(d, dict) else None
        if quando is None or quando <= desde or str(d.get("id")) in descartados or not _aberto(d, agora):
            continue
        total += any(passa(dict(d), b, agora) for b in notificam)
    return total


def _relatorio(dados: Path, estado: Path, desde: dt.datetime, agora: dt.datetime, saida: Path) -> dict:
    _exigir(_garimpo("relatorio", "--dados", str(dados), "--buscas", str(estado / "buscas.json"),
                     "--catalogo", str(estado / "catalogo.json"), "--desde", _iso(desde),
                     "--saida", str(saida), "--agora", _iso(agora)), "o relatório falhou")
    return _ler(saida / "relatorio.json")


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def aviso_do_relatorio(rel: dict, dia: str) -> dict:
    r = rel.get("resumo") or {}
    # Sem busca salva ativa vale o filtro padrão: o aviso não fala em "suas buscas" que não existem
    onde = "nas suas buscas" if r.get("buscas_ativas") else "no filtro padrão"
    if r.get("carga_inicial"):
        abre = (f"Primeira coleta: {_plural(r.get('abertos', 0), 'anúncio aberto', 'anúncios abertos')}, "
                f"{r.get('novos_nas_buscas', 0)} {onde}")
    else:
        abre = _plural(r.get("novos_para_notificar", 0), f"achado novo {onde}", f"achados novos {onde}")
    partes = [abre, _plural(r.get("leiloes_14d", 0), "leilão nos próximos 14 dias", "leilões nos próximos 14 dias")]
    if r.get("acompanhados"):
        partes.append(_plural(r.get("acompanhados_com_leilao_7d", 0), "imóvel que você acompanha com leilão em 7 dias",
                              "imóveis que você acompanha com leilão em 7 dias"))
    if r.get("fontes_com_erro"):
        partes.append(_plural(len(r["fontes_com_erro"]), "fonte com falha na coleta", "fontes com falha na coleta"))
    return {"titulo": f"Garimpo Rural: relatório de {dia}", "texto": "; ".join(partes) + ". O relatório está no app."}


def aviso_de_leilao(rel: dict) -> dict | None:
    perto = [p for p in rel.get("proximos") or [] if p.get("acompanhado") and isinstance(p.get("dias"), int) and p["dias"] <= 3]
    if not perto:
        return None
    nomes = []
    for p in perto[:3]:
        quando = "hoje" if p["dias"] <= 0 else "amanhã" if p["dias"] == 1 else f"em {p['dias']} dias"
        if p.get("data_divergente"):  # a data que aciona o aviso é a do outro anúncio
            quando += ", data de outro anúncio do mesmo imóvel"
        nomes.append(f"{p.get('municipio') or 'imóvel'} ({quando})")
    resto = f" e mais {len(perto) - 3}" if len(perto) > 3 else ""
    confira = (" Há data diferente entre os anúncios: confira no site do leiloeiro."
               if any(p.get("data_divergente") for p in perto) else "")
    return {"titulo": "Garimpo Rural: leilão próximo",
            "texto": _plural(len(perto), "imóvel que você acompanha tem", "imóveis que você acompanha têm")
            + " leilão em até 3 dias: " + ", ".join(nomes) + resto + "." + confira}


_NOME_DA_MUDANCA = {"preco": "preço", "data": "data", "status": "situação", "removido": "saiu do site",
                    "voltou": "voltou ao site"}
JANELA_DE_MUDANCA = dt.timedelta(hours=30)  # desde a rodada do dia anterior, com folga


def aviso_de_mudanca(rel: dict, agora: dt.datetime) -> dict | None:
    """Mudança recente (preço, data, situação, saída do site) em imóvel acompanhado."""
    recentes = [e for e in rel.get("mudancas_acompanhados") or []
                if (q := _instante(e.get("quando"))) is not None and agora - JANELA_DE_MUDANCA <= q <= agora]
    if not recentes:
        return None
    nomes = [f"{e.get('municipio') or 'imóvel'} ({_NOME_DA_MUDANCA.get(e.get('tipo'), 'mudança')})" for e in recentes[:3]]
    resto = f" e mais {len(recentes) - 3}" if len(recentes) > 3 else ""
    return {"titulo": "Garimpo Rural: mudança em imóvel que você acompanha",
            "texto": _plural(len(recentes), "mudança", "mudanças") + " nos imóveis que você acompanha: "
            + ", ".join(nomes) + resto + ". Veja em Novidades."}


def aviso_do_dia(rel: dict, agora: dt.datetime) -> dict | None:
    """Aviso dos dias sem relatório: leilão em até 3 dias e mudança nos acompanhados, juntos se houver os dois."""
    leilao, mudanca = aviso_de_leilao(rel), aviso_de_mudanca(rel, agora)
    if leilao and mudanca:
        return {"titulo": leilao["titulo"], "texto": leilao["texto"] + " " + mudanca["texto"]}
    return leilao or mudanca


def fechar(a: argparse.Namespace) -> dict:
    trabalho = a.trabalho.resolve()
    dados, saida, estado = trabalho / "data", trabalho / "banco", trabalho / "estado"
    ficha = _ler(trabalho / "rotina.json")
    despejos = ficha["despejos"]
    agora = _agora(a.agora or ficha.get("agora"))
    dump = [Path(despejos["dados"])] if "dados" in despejos else []
    enviadas = {}
    for item in a.folha:
        if "=" not in item:
            raise Erro(f"--folha espera FOLHA=ASSET, veio: {item}")
        chave, valor = item.split("=", 1)
        enviadas[chave.strip()] = valor.strip()

    with contextlib.redirect_stdout(sys.stderr):
        banco.plano(dados, saida, dump, enviadas, agora)
    plano = _ler(saida / "plano.json")
    chamadas: list[list[dict]] = list(plano["gravar"])
    apagar: list[dict] = list(plano["apagar"])

    docs_dados = banco.ler_despejos(dump) if dump else {}
    buscas, catalogo = _lista(_docs(despejos.get("buscas"))), _lista(_docs(despejos.get("catalogo")))
    config = _docs(despejos.get("config"))
    _gravar(estado / "buscas.json", buscas)
    _gravar(estado / "catalogo.json", catalogo)
    imoveis = [i for i in _ler(dados / "imoveis.json") if isinstance(i, dict)]
    meta = _ler(dados / "meta.json")
    base = _instante(meta.get("base_em"))
    visto = _instante(((config.get("app") or {}).get("data") or {}).get("visto_ate"))
    extras: list[dict] = []

    # resumo do widget: novos = o que surgiu depois do que o usuário já viu (ou da base inicial)
    marcos = [m for m in (base, visto) if m is not None and m <= agora]
    desde = max(marcos) if marcos else agora - dt.timedelta(days=7)
    rel_dia = _relatorio(dados, estado, desde, agora, trabalho / "rel-dia")
    novos = contar_novos(imoveis, buscas, catalogo, desde, agora) if marcos else 0
    hosts = set(_ler(RAIZ / "widget" / "widget.json").get("hosts") or [])
    widget = dados_widget.montar(rel_dia, hosts, agora, novos=novos)
    extras.append(_op("set", "dados/widget", _gravar(saida / "doc-widget.json", {"versao": widget["coleta"], "widget": widget}),
                      docs_dados.get("widget")))

    # relatório de segunda e de quinta
    relatorios = _docs(despejos.get("relatorios"))
    hoje = agora.astimezone(BRT).date()
    dia = DIAS_DE_RELATORIO.get(hoje.weekday())
    fazer = a.relatorio == "sim" or (a.relatorio == "auto" and dia is not None and hoje.isoformat() not in relatorios)
    notificar = None
    if fazer:
        feitos = sorted(q for q in (_instante((d.get("data") or {}).get("gerado_em")) for d in relatorios.values()
                                    if isinstance(d.get("data"), dict)) if q is not None and q < agora)
        limite = agora - dt.timedelta(days=10)
        inicio = (feitos[-1] if feitos and feitos[-1] >= limite
                  else base if base is not None and limite <= base <= agora else agora - dt.timedelta(days=4))
        rel = _relatorio(dados, estado, inicio, agora, trabalho / "rel-periodo")
        while len(json.dumps(rel, ensure_ascii=False).encode("utf-8")) > LIMITE_DOC and rel.get("mudancas"):
            rel["mudancas"] = rel["mudancas"][: len(rel["mudancas"]) // 2]
        extras.append(_op("set", f"relatorios/{hoje.isoformat()}", _gravar(saida / "doc-relatorio.json", rel),
                          relatorios.get(hoje.isoformat())))
        notificar = aviso_do_relatorio(rel, dia or "hoje")
        sobra = len(set(relatorios) | {hoje.isoformat()}) - MAX_RELATORIOS
        velhos = sorted(i for i in relatorios if i != hoje.isoformat())[: max(0, sobra)]
        apagar += [{"op": "delete", "path": f"relatorios/{i}", "ifVersion": int(relatorios[i]["version"])}
                   for i in velhos if relatorios[i].get("version")]
    do_dia = aviso_do_dia(rel_dia, agora)
    if notificar and do_dia:  # dia de relatório com algo urgente: o urgente vai junto
        notificar = {"titulo": notificar["titulo"], "texto": do_dia["texto"] + " " + notificar["texto"]}
    notificar = notificar or do_dia

    # due diligence pedida no app
    anexos: dict[str, list[str]] = {}
    for item in a.anexo:
        m = RE_ANEXO.match(item)
        if not m:
            raise Erro(f"--anexo espera IMOVEL:TIPO=ARQUIVO, veio: {item}")
        anexos.setdefault(m.group(1), []).append(f"{m.group(2)}={m.group(3)}")
    pedidos, feitas = _docs(despejos.get("pedidos")), _docs(despejos.get("dd"))
    # O pedido pode ser de um anúncio que a coleta juntou a outro depois: `garimpo dd` acha o registro que ficou.
    ids = {str(i.get("id")) for i in imoveis} | set(reunidos(imoveis))
    mesclas: list[dict] = []
    aprofundadas: list[str] = []
    atendidos = 0
    for ident, d in _fila_de_dd(pedidos, agora):
        p = d["data"]
        atendidos += 1
        situacao = {"status": "concluida", "atualizado_em": _iso(agora)}
        resultado = trabalho / "dd" / f"{ident}.json"
        esperando = p.get("status") == "em_andamento"  # aprofundado que esperava a vez
        feita = (feitas.get(ident) or {}).get("data")
        if esperando and isinstance(feita, dict) and _aprofundada_deste_pedido(feita, p):
            pass  # a análise aprofundada deste pedido já está gravada e só faltou fechar o pedido: fecha agora
        elif ident not in ids:
            situacao.update(status="erro", erro_msg="O imóvel não está mais na base coletada.")
        else:
            pedido = _gravar(trabalho / "dd" / f"{ident}.pedido.json", p)
            args = ["dd", ident, "--dados", str(dados), "--pedido", str(pedido), "--saida", str(resultado), "--agora", _iso(agora)]
            for doc in anexos.get(ident, []):
                args += ["--doc", doc]
            r = _garimpo(*args, *(["--sem-rede"] if a.sem_rede else []))
            sys.stderr.write(r.stdout + r.stderr)
            if r.returncode != 0 or not resultado.exists():
                situacao.update(status="erro", erro_msg="A análise automática falhou; o pedido pode ser refeito no app.")
            else:
                rodadas = _rodadas(p) if esperando else 0
                if p.get("nivel") == "aprofundada" and rodadas >= MAX_RODADAS_APROFUNDADA:
                    # já foi entregue vezes demais sem conclusão: fecha com o parecer automático; dá para pedir de novo
                    parecer = _ler(resultado)
                    limites = parecer.get("limites") if isinstance(parecer.get("limites"), list) else []
                    parecer["limites"] = limites + [
                        f"A análise aprofundada não pôde ser concluída em {rodadas} tentativas: este é o parecer "
                        "automático. O pedido pode ser refeito no app."]
                    _gravar(resultado, parecer)
                elif p.get("nivel") == "aprofundada" and not aprofundadas:
                    # a primeira aprofundada da rodada é a que a sessão faz agora
                    situacao.update(status="em_andamento", aprofundada_rodadas=rodadas + 1, aprofundada_na_fila=False,
                                    aprofundada_vez_em=_iso(agora))
                    aprofundadas.append(ident)
                elif p.get("nivel") == "aprofundada":
                    # as outras ficam com o parecer automático e esperam a vez numa próxima rodada
                    situacao.update(status="em_andamento", aprofundada_rodadas=rodadas, aprofundada_na_fila=True)
                extras.append(_op("set", f"dd/{ident}", resultado, feitas.get(ident)))
        mesclas.append(_op("merge", f"dd_pedidos/{ident}", _gravar(saida / f"mescla-pedido-{ident}.json", situacao), d))

    # ficha da rotina, que o app lê para oferecer "rodar agora"
    if a.gatilho:
        if not RE_GATILHO.match(a.gatilho):
            raise Erro("--gatilho espera o id da tarefa agendada (trig_...)")
        antiga = (config.get("rotina") or {}).get("data") or {}
        nova = {"coleta": a.gatilho, "dd": a.gatilho, "agenda": AGENDA}
        if {k: antiga.get(k) for k in nova} != nova:
            extras.append(_op("set", "config/rotina", _gravar(saida / "doc-rotina.json", {**nova, "atualizado_em": _iso(agora)}),
                              config.get("rotina")))

    chamadas += [c for c in (extras, mesclas) if c]
    r = rel_dia.get("resumo") or {}
    return {
        "etapa": "fechar", "ok": True,
        "gravar": chamadas, "apagar": apagar, "notificar": notificar,
        "dd_aprofundadas": aprofundadas,
        "resumo": (f"Coleta de {_iso(agora)}: {r.get('abertos', 0)} anúncios abertos, {novos} novos nas buscas, "
                   f"{r.get('leiloes_14d', 0)} leilões em 14 dias; {sum(len(c) for c in chamadas)} documentos a gravar"
                   + (", relatório do período incluído" if fazer else "") + (f", {atendidos} due diligence" if atendidos else "") + "."),
    }


# ----------------------------------------------------------------------------- linha de comando

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="rodada automática do Garimpo Rural")
    sub = ap.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("preparar", help="restaura, coleta, confere e monta as folhas de capas")
    p.add_argument("--trabalho", type=Path, required=True, help="pasta de trabalho (fora do repositório)")
    for nome in COLECOES:
        p.add_argument(f"--{nome}", help=f"arquivo que db_list gravou da coleção "
                       f"{'dd_pedidos' if nome == 'pedidos' else nome}")
    p.add_argument("--fontes", help="ids das fontes, separados por vírgula (padrão: as não experimentais)")
    p.add_argument("--forcar", action="store_true", help="aceita queda grande no número de anúncios abertos")
    p.add_argument("--sem-paginas-oficiais", action="store_true",
                   help="não confere data, valor e situação nas páginas dos leiloeiros")
    p.add_argument("--oficial-segundos", type=float, default=240.0,
                   help="tempo máximo da conferência nas páginas dos leiloeiros (padrão: 240)")
    p.add_argument("--agora")
    f = sub.add_parser("fechar", help="prepara os documentos e diz o que gravar e avisar")
    f.add_argument("--trabalho", type=Path, required=True)
    f.add_argument("--folha", action="append", default=[], metavar="FOLHA=ASSET")
    f.add_argument("--anexo", action="append", default=[], metavar="IMOVEL:TIPO=ARQUIVO",
                   help="documento enviado pelo usuário para a due diligence, já salvo em arquivo")
    f.add_argument("--gatilho", help="id desta tarefa agendada (trig_...), para o app oferecer 'rodar agora'")
    f.add_argument("--relatorio", choices=("auto", "sim", "nao"), default="auto")
    f.add_argument("--sem-rede", action="store_true", help="a due diligence não baixa documentos nem consulta o DataJud")
    f.add_argument("--agora")
    a = ap.parse_args(argv)
    try:
        resultado = preparar(a) if a.comando == "preparar" else fechar(a)
    except (Erro, banco.Erro, dados_widget.Erro, OSError, ValueError, subprocess.TimeoutExpired) as erro:
        resultado = {"etapa": a.comando, "ok": False, "erro": str(erro),
                     "proximo": "Não grave nada no banco. Avise o usuário da falha e encerre."}
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    return 0 if resultado["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
