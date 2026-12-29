"""Linha de comando do Garimpo Rural (``python -m garimpo``).

Códigos de saída: 0 = sucesso; 1 = a tarefa falhou (todas as fontes com erro, dados inválidos,
erro inesperado de arquivo); 2 = uso incorreto (parâmetro, arquivo ou pasta inadequados).

Os módulos de coleta só são importados dentro dos comandos que precisam deles.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional, Sequence

from . import modelo
from .modelo import BRT, MODALIDADES, OCUPACAO, SINAIS, STATUS, TIPOS, de_iso

SUCESSO, FALHA, USO = 0, 1, 2

ARQUIVOS_DE_DADOS = ("imoveis.json", "meta.json", "mudancas.json", "feed.json")
LIMITE_FEED_BYTES = 400 * 1024
DIAS_PADRAO_RELATORIO = 7

_RE_ID = re.compile(r"[a-z0-9-]+")
_RE_DATA_SIMPLES = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIPOS_DE_DOC = ("edital", "matricula", "laudo", "certidao", "processo", "outro")
_TIPOS_DE_MUDANCA = ("novo", "preco", "data", "status", "removido", "voltou")
_CODIGO_MODALIDADE = {"judicial": "j", "extrajudicial": "e", "venda_direta": "v",
                      "licitacao": "l", "outro": "o"}
_POSITIVOS = ("area_ha", "area_construida_m2", "avaliacao", "lance_min", "lance_atual", "preco_ha")


class ErroDeUso(Exception):
    """Parâmetro, arquivo ou pasta que impede o comando (sai com código 2)."""


def _avisar(mensagem: str) -> None:
    print(f"Aviso: {mensagem}", file=sys.stderr)


def _quando(texto: Optional[str]) -> datetime:
    if texto is None:
        return modelo.agora()
    try:
        dt = de_iso(texto)
    except ValueError:
        dt = None
    if dt is None:
        raise ErroDeUso(f"data inválida: {texto!r} (use ISO 8601, ex.: 2027-01-10T12:00:00-03:00)")
    return dt.astimezone(BRT).replace(microsecond=0)


def _ler_json(caminho: Path) -> Any:
    try:
        with caminho.open(encoding="utf-8-sig") as arquivo:
            return json.load(arquivo)
    except FileNotFoundError:
        raise ErroDeUso(f"arquivo não encontrado: {caminho}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
        raise ErroDeUso(f"não foi possível ler {caminho}: {erro}") from None


def _lista_de_objetos(caminho: Path, obrigatorio: bool = False) -> list[dict]:
    """Lê um JSON com uma lista de objetos. Arquivo opcional ausente vale como lista vazia."""
    if not obrigatorio and not caminho.exists():
        return []
    dados = _ler_json(caminho)
    if not isinstance(dados, list) or not all(isinstance(x, dict) for x in dados):
        raise ErroDeUso(f"{caminho}: esperava uma lista de objetos JSON")
    return dados


def _meta_da_pasta(dados: Path) -> Optional[dict]:
    """``meta.json`` da pasta; ``None`` se não existe ou não dá para interpretar."""
    try:
        meta = json.loads((dados / "meta.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return meta if isinstance(meta, dict) else None


# ---------------------------------------------------------------------------
# coletar e fontes


def _carregar_fontes() -> dict:
    from .fontes.base import carregar_todas, erros_de_carga, fontes_registradas

    carregar_todas()
    for modulo, erro in sorted(erros_de_carga().items()):
        _avisar(f"a fonte do módulo '{modulo}' não pôde ser carregada: {erro}")
    return fontes_registradas()


def _escolher_fontes(registradas: dict, pedido: Optional[str]) -> list:
    """Fontes pedidas em ``--fontes``; sem pedido, todas as que não são experimentais."""
    if pedido is None:
        return [f for _, f in sorted(registradas.items()) if not getattr(f, "experimental", False)]
    nomes = list(dict.fromkeys(n.strip() for n in pedido.split(",") if n.strip()))
    desconhecidas = [n for n in nomes if n not in registradas]
    if desconhecidas:
        disponiveis = ", ".join(sorted(registradas)) or "nenhuma"
        raise ErroDeUso(f"fonte desconhecida: {', '.join(desconhecidas)} (disponíveis: {disponiveis})")
    return [registradas[n] for n in nomes]


def _baixar_capas(imoveis: list, cliente: Any, dados: Path) -> None:
    """Miniaturas locais dos anúncios. É acessório: qualquer falha vira apenas aviso."""
    try:
        from .capas import baixar_capas

        contagem = baixar_capas(imoveis, cliente, dados)
        print(f"Capas: {contagem['novas']} novas, {contagem['existentes']} já existentes, "
              f"{contagem['falhas']} com falha.")
    except Exception as erro:  # capas nunca podem derrubar a coleta
        _avisar(f"capas não baixadas ({type(erro).__name__}: {erro})")


def _tabela_de_saude(saude: list) -> str:
    linhas = [f"{'fonte':<22} {'situação':<8} {'brutos':>7} {'itens':>6} {'duração':>8}"]
    for s in saude:
        duracao = "-" if s.duracao_s is None else f"{s.duracao_s:.1f} s"
        linhas.append(f"{s.id:<22} {'ok' if s.ok else 'erro':<8} {s.brutos:>7} {s.itens:>6} "
                      f"{duracao:>8}")
        for rotulo, texto in (("erro", s.erro), ("aviso", s.aviso)):
            if texto:
                linhas.append(f"    {rotulo}: {' '.join(str(texto).split())[:300]}")
    return "\n".join(linhas)


def _coletar(args: argparse.Namespace) -> int:
    agora = _quando(args.agora)
    dados = Path(args.dados)

    from .rede import Cliente
    from .repositorio import consolidar, executar_coleta

    fontes = _escolher_fontes(_carregar_fontes(), args.fontes)
    if not fontes:
        raise ErroDeUso("nenhuma fonte para coletar")
    cliente = Cliente(cache_dir=Path(args.cache)) if args.cache else Cliente()

    resultado = executar_coleta(fontes, cliente, agora)
    dados.mkdir(parents=True, exist_ok=True)
    if (_meta_da_pasta(dados) or {}).get("exemplo") is True:
        _avisar("a pasta tinha dados fictícios de demonstração, que serão substituídos")
    if not args.sem_capas:
        _baixar_capas(resultado.imoveis, cliente, dados)
    resumo = consolidar(dados, resultado, agora)

    print(_tabela_de_saude(resultado.saude))
    com_erro = sum(not s.ok for s in resultado.saude)
    print(f"\nColetados nesta rodada: {len(resultado.imoveis)}. "
          f"Novos: {resumo['novos']}, alterados: {resumo['alterados']}, "
          f"encerrados: {resumo['encerrados']}, removidos: {resumo['removidos']}.\n"
          f"Na base: {resumo['total']} imóveis, {resumo['abertos']} abertos. "
          f"Fontes com erro: {com_erro} de {len(resultado.saude)}.")
    print(f"Dados gravados em {dados.resolve()}")
    if resultado.saude and com_erro == len(resultado.saude):
        print("Erro: todas as fontes falharam.", file=sys.stderr)
        return FALHA
    return SUCESSO


def _fontes(args: argparse.Namespace) -> int:
    registradas = _carregar_fontes()
    if not registradas:
        print("Nenhuma fonte registrada.")
        return SUCESSO
    print(f"{'id':<22} {'prioridade':>10}  nome (endereço)")
    for ident, fonte in sorted(registradas.items()):
        extra = " [experimental: só com --fontes]" if getattr(fonte, "experimental", False) else ""
        print(f"{ident:<22} {getattr(fonte, 'prioridade', '-')!s:>10}  "
              f"{fonte.nome} ({fonte.url_base}){extra}")
    return SUCESSO


# ---------------------------------------------------------------------------
# exemplo


def _exemplo(args: argparse.Namespace) -> int:
    agora = _quando(args.agora)
    dados = Path(args.dados)
    if args.quantidade < 1:
        raise ErroDeUso("--quantidade precisa ser pelo menos 1")
    if dados.exists() and not dados.is_dir():
        raise ErroDeUso(f"{dados} não é uma pasta")
    ocupada = any((dados / nome).exists() for nome in ARQUIVOS_DE_DADOS)
    if ocupada and not args.forcar and (_meta_da_pasta(dados) or {}).get("exemplo") is not True:
        raise ErroDeUso(f"{dados} já contém dados que não são de demonstração; escolha uma pasta "
                        "vazia (ou use --forcar para apagá-los)")

    from .deduplicar import deduplicar
    from .exemplos import FONTES_EXEMPLO, gerar_exemplos
    from .repositorio import ResultadoColeta, consolidar

    imoveis = gerar_exemplos(agora, args.quantidade, args.semente)
    saude = []
    for ident, nome in FONTES_EXEMPLO.items():
        quantos = sum(i.fonte == ident for i in imoveis)
        saude.append(modelo.SaudeFonte(id=ident, nome=nome, ok=True, itens=quantos, brutos=quantos,
                                       coletado_em=modelo.iso(agora), duracao_s=0.0))

    # mesma fusão de anúncios repetidos que a coleta real faz
    imoveis = deduplicar(imoveis, {"exemplo-judicial": 10, "exemplo-leiloeiro": 20,
                                   "exemplo-banco": 30})
    dados.mkdir(parents=True, exist_ok=True)
    for nome in ARQUIVOS_DE_DADOS:  # demonstração não acumula histórico de uma geração anterior
        (dados / nome).unlink(missing_ok=True)
    consolidar(dados, ResultadoColeta(imoveis=imoveis, saude=saude), agora, exemplo=True)

    meta = _meta_da_pasta(dados) or {}
    print(f"Dados fictícios gravados em {dados.resolve()}: {meta.get('total', len(imoveis))} "
          f"imóveis, {meta.get('abertos', '?')} abertos.")
    return SUCESSO


# ---------------------------------------------------------------------------
# relatorio


def _relatorio(args: argparse.Namespace) -> int:
    from .relatorio import montar_relatorio, para_markdown, para_texto_curto

    agora = _quando(args.agora)
    if args.desde is not None:
        desde = _quando(args.desde)
    else:
        dias = DIAS_PADRAO_RELATORIO if args.dias is None else args.dias
        if dias < 0:
            raise ErroDeUso("--dias não pode ser negativo")
        desde = agora - timedelta(days=dias)
    if desde > agora:
        raise ErroDeUso("--desde é posterior ao momento do relatório")

    dados = Path(args.dados)
    imoveis = _lista_de_objetos(dados / "imoveis.json", obrigatorio=True)
    mudancas = _lista_de_objetos(dados / "mudancas.json")
    buscas = _lista_de_objetos(Path(args.buscas)) if args.buscas else []
    catalogo = _lista_de_objetos(Path(args.catalogo)) if args.catalogo else []
    for nome, arquivo in (("buscas", args.buscas), ("catálogo", args.catalogo)):
        if arquivo and not Path(arquivo).exists():
            _avisar(f"arquivo de {nome} não encontrado, considerado vazio: {arquivo}")
    meta = _meta_da_pasta(dados)
    if meta is None:
        _avisar("meta.json ausente ou ilegível; o relatório não informa a situação das fontes")

    rel = montar_relatorio(imoveis, mudancas, buscas, catalogo, desde, agora, meta)
    rel["texto"] = para_markdown(rel)

    saida = Path(args.saida) if args.saida else dados / "relatorios"
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "relatorio.json").write_text(
        json.dumps(rel, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (saida / "relatorio.md").write_text(rel["texto"], encoding="utf-8")
    print(para_texto_curto(rel))
    print(f"Relatório gravado em {saida.resolve()}")
    return SUCESSO


# ---------------------------------------------------------------------------
# validar


def _eh_numero(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _iso_com_fuso(valor: Any) -> Optional[datetime]:
    """Data e hora ISO 8601 com fuso ``-03:00``, ou ``None``."""
    if not isinstance(valor, str) or "T" not in valor or not valor.endswith("-03:00"):
        return None
    try:
        return datetime.fromisoformat(valor)
    except ValueError:
        return None


def _data_valida(valor: Any) -> bool:
    """``AAAA-MM-DD`` ou data e hora com fuso."""
    if isinstance(valor, str) and _RE_DATA_SIMPLES.fullmatch(valor):
        try:
            datetime.fromisoformat(valor)
        except ValueError:
            return False
        return True
    return _iso_com_fuso(valor) is not None


def _validar_pracas(pracas: Any) -> list[str]:
    if not isinstance(pracas, list) or not all(isinstance(p, dict) for p in pracas):
        return ["pracas precisa ser uma lista de objetos"]
    problemas = []
    numeros, datas = [], []
    for p in pracas:
        n = p.get("n")
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            problemas.append(f"praça com número inválido: {n!r}")
        else:
            numeros.append(n)
        if p.get("data") is not None:
            quando = _iso_com_fuso(p["data"])
            if quando is None:
                problemas.append(f"praça com data fora do padrão ISO com -03:00: {p['data']!r}")
            else:
                datas.append(quando)
        lance = p.get("lance_min")
        if lance is not None and not (_eh_numero(lance) and lance > 0):
            problemas.append(f"praça com lance_min que não é número positivo: {lance!r}")
    if numeros != sorted(set(numeros)):
        problemas.append("praças fora de ordem ou com número repetido")
    if datas != sorted(datas):
        problemas.append("datas das praças fora de ordem")
    return problemas


def _validar_imovel(d: dict, municipios_sp: dict[int, str]) -> list[str]:
    problemas = []
    ident = d.get("id")
    if not isinstance(ident, str) or not _RE_ID.fullmatch(ident):
        problemas.append(f"id fora do padrão [a-z0-9-]: {ident!r}")
    for campo in ("fonte", "titulo"):
        if not isinstance(d.get(campo), str) or not d[campo].strip():
            problemas.append(f"{campo} obrigatório")
    if not isinstance(d.get("url"), str) or not d["url"].startswith(("https://", "http://")):
        problemas.append(f"url inválida: {d.get('url')!r}")

    for campo, validos, obrigatorio in (
        ("tipo", TIPOS, True), ("modalidade", MODALIDADES, True), ("status", STATUS, True),
        ("ocupacao", OCUPACAO, False),
    ):
        valor = d.get(campo)
        if (obrigatorio or valor is not None) and valor not in validos:
            problemas.append(f"{campo} inválido: {valor!r}")
    if d.get("uf") != "SP":
        problemas.append(f"uf diferente de SP: {d.get('uf')!r}")

    ibge = d.get("ibge")
    if ibge is not None:
        if not isinstance(ibge, int) or ibge not in municipios_sp:
            problemas.append(f"ibge fora da tabela de municípios paulistas: {ibge!r}")
        elif d.get("municipio") != municipios_sp[ibge]:
            problemas.append(f"município {d.get('municipio')!r} não corresponde ao ibge {ibge}")

    for campo in _POSITIVOS:
        valor = d.get(campo)
        if valor is not None and not (_eh_numero(valor) and valor > 0):
            problemas.append(f"{campo} precisa ser número positivo: {valor!r}")
    for campo, minimo, maximo in (("dist_capital_km", 0, 2000), ("nota", 0, 100),
                                  ("confianca_rural", 0, 1)):
        valor = d.get(campo)
        if valor is not None and not (_eh_numero(valor) and minimo <= valor <= maximo):
            problemas.append(f"{campo} fora do intervalo {minimo} a {maximo}: {valor!r}")
    if d.get("desagio_pct") is not None and not _eh_numero(d["desagio_pct"]):
        problemas.append("desagio_pct não é número")

    if d.get("proxima_data") is not None and _iso_com_fuso(d["proxima_data"]) is None:
        problemas.append(f"proxima_data fora do padrão ISO com -03:00: {d['proxima_data']!r}")
    for campo in ("primeira_vez", "visto_em", "atualizado_em"):
        if d.get(campo) is not None and not _data_valida(d[campo]):
            problemas.append(f"{campo} não é data ISO válida: {d[campo]!r}")

    sinais = d.get("sinais", [])
    if not isinstance(sinais, list) or any(s not in SINAIS for s in sinais):
        problemas.append(f"sinais desconhecidos: {sinais!r}")
    fotos = d.get("fotos", [])
    if not isinstance(fotos, list) or any(
        not isinstance(f, str) or not (
            f.startswith("https://")
            or not (":" in f or f.startswith(("/", "\\")) or ".." in f))
        for f in fotos
    ):
        problemas.append("fotos só aceita endereços https:// ou caminhos relativos à pasta de dados")
    docs = d.get("docs", [])
    if not isinstance(docs, list) or any(
        not isinstance(x, dict) or x.get("tipo") not in _TIPOS_DE_DOC or not x.get("url")
        for x in docs
    ):
        problemas.append("docs com tipo desconhecido ou sem url")
    problemas += _validar_pracas(d.get("pracas", []))
    return problemas


def _validar_feed(caminho: Path, por_id: dict[str, dict], meta: dict) -> list[str]:
    try:
        bruto = caminho.read_bytes()
        feed = json.loads(bruto.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
        return [f"feed.json ilegível: {erro}"]
    problemas = []
    if len(bruto) > LIMITE_FEED_BYTES:
        problemas.append(f"feed.json tem {len(bruto) // 1024} KB e o limite é 400 KB")
    if not isinstance(feed, dict) or not isinstance(feed.get("itens"), list):
        return problemas + ["feed.json sem a lista 'itens'"]
    itens = feed["itens"]
    if _iso_com_fuso(feed.get("g")) is None:
        problemas.append("feed.json: 'g' precisa ser data e hora com -03:00")
    if not isinstance(feed.get("n"), int) or feed["n"] < len(itens):
        problemas.append(f"feed.json: 'n' ({feed.get('n')!r}) menor que o número de itens")
    elif feed["n"] != meta.get("abertos"):
        problemas.append(f"feed.json: 'n' ({feed['n']}) difere de meta.abertos")
    if feed.get("ex") is not meta.get("exemplo"):
        problemas.append("feed.json: 'ex' difere de meta.exemplo")

    datas = []
    for item in itens:
        if not isinstance(item, dict):
            problemas.append("feed.json: item que não é objeto")
            continue
        ident = item.get("i")
        d = por_id.get(ident) if isinstance(ident, str) else None
        if d is None:
            problemas.append(f"feed.json: {ident!r} não existe em imoveis.json")
            continue
        if d.get("status") != "aberto":
            problemas.append(f"feed.json: {ident} não está aberto")
        for chave, campo in (("t", "tipo"), ("m", "municipio"), ("k", "dist_capital_km"),
                             ("a", "area_ha"), ("v", "avaliacao"), ("s", "nota"),
                             ("x", "primeira_vez"), ("u", "url")):
            if item.get(chave) != d.get(campo):
                problemas.append(f"feed.json: {ident}: '{chave}' difere de {campo}")
        if item.get("o") != _CODIGO_MODALIDADE.get(d.get("modalidade")):
            problemas.append(f"feed.json: {ident}: 'o' difere da modalidade")
        pracas = [p for p in d.get("pracas", []) if isinstance(p, dict)]
        for chave, validos in (
            ("d", [p.get("data") for p in pracas]),
            ("p", [p.get("n") for p in pracas]),
            ("l", [p.get("lance_min") for p in pracas] + [d.get("lance_min")]),
        ):
            if item.get(chave) is not None and item[chave] not in validos:
                problemas.append(f"feed.json: {ident}: '{chave}' não vem das praças do imóvel")
        datas.append(item.get("d"))
    ordem = [(x is None, x if isinstance(x, str) else "") for x in datas]
    if ordem != sorted(ordem):
        problemas.append("feed.json fora de ordem (data crescente, sem data por último)")
    return problemas


def validar_pasta(dados: Path) -> list[str]:
    """Lista de problemas da pasta de dados em relação ao contrato (vazia se estiver correta)."""
    from .municipios import todos

    municipios_sp = {int(m["ibge"]): m["nome"] for m in todos()}
    problemas: list[str] = []

    def ler(nome: str, tipo: type) -> Any:
        try:
            conteudo = json.loads((dados / nome).read_text(encoding="utf-8"))
        except FileNotFoundError:
            problemas.append(f"{nome} não existe")
            return None
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as erro:
            problemas.append(f"{nome} ilegível: {erro}")
            return None
        if not isinstance(conteudo, tipo):
            problemas.append(f"{nome} com formato inesperado")
            return None
        return conteudo

    imoveis = ler("imoveis.json", list)
    meta = ler("meta.json", dict)
    mudancas = ler("mudancas.json", list)

    por_id: dict[str, dict] = {}
    for posicao, d in enumerate(imoveis or []):
        if not isinstance(d, dict):
            problemas.append(f"imoveis.json[{posicao}] não é objeto")
            continue
        ident = d.get("id") if isinstance(d.get("id"), str) else f"posição {posicao}"
        problemas += [f"{ident}: {p}" for p in _validar_imovel(d, municipios_sp)]
        if ident in por_id:
            problemas.append(f"{ident}: id repetido")
        por_id[ident] = d

    if meta is not None:
        if meta.get("versao_esquema") != modelo.VERSAO_ESQUEMA:
            problemas.append(f"meta.json: versao_esquema {meta.get('versao_esquema')!r}")
        if _iso_com_fuso(meta.get("gerado_em")) is None:
            problemas.append("meta.json: gerado_em precisa ser data e hora com -03:00")
        if not isinstance(meta.get("exemplo"), bool):
            problemas.append("meta.json: 'exemplo' precisa ser true ou false")
        fontes = meta.get("fontes")
        if not isinstance(fontes, list) or any(
            not isinstance(f, dict) or not f.get("id") or not isinstance(f.get("ok"), bool)
            for f in fontes
        ):
            problemas.append("meta.json: 'fontes' precisa listar objetos com id e ok")
        if imoveis is not None:
            if meta.get("total") != len(imoveis):
                problemas.append(f"meta.json: total {meta.get('total')!r}, mas há "
                                 f"{len(imoveis)} imóveis")
            gerado = _iso_com_fuso(meta.get("gerado_em"))
            abertos = sum(d.get("status") == "aberto" and _com_praca_por_vir(d, gerado)
                          for d in por_id.values()) if gerado else None
            if gerado and meta.get("abertos") != abertos:
                problemas.append(f"meta.json: abertos {meta.get('abertos')!r}, mas há {abertos} "
                                 "abertos (status aberto e praça por vir)")
        if meta.get("exemplo") is False and any(
            "exemplo.invalid" in str(d.get("url")) for d in por_id.values()
        ):
            problemas.append("há registros fictícios (exemplo.invalid) em base marcada como real")

    for posicao, m in enumerate(mudancas or []):
        if not (isinstance(m, dict) and m.get("tipo") in _TIPOS_DE_MUDANCA
                and _iso_com_fuso(m.get("quando")) and isinstance(m.get("id"), str)
                and _RE_ID.fullmatch(m["id"])):
            problemas.append(f"mudancas.json[{posicao}] inválida (quando, id ou tipo)")

    if not (dados / "feed.json").exists():
        problemas.append("feed.json não existe")
    elif meta is not None and imoveis is not None:
        problemas += _validar_feed(dados / "feed.json", por_id, meta)
    return problemas


def _com_praca_por_vir(d: dict, instante: datetime) -> bool:
    """Tem praça futura ou sem data (ou não tem praça cadastrada)."""
    pracas = [p for p in d.get("pracas", []) if isinstance(p, dict)]
    if not pracas:
        return True
    return any(p.get("data") is None
               or ((quando := _iso_com_fuso(p["data"])) is not None and quando >= instante)
               for p in pracas)


def _validar(args: argparse.Namespace) -> int:
    dados = Path(args.dados)
    if not dados.is_dir():
        raise ErroDeUso(f"pasta não encontrada: {dados}")
    problemas = validar_pasta(dados)
    for problema in problemas:
        print(problema)
    if problemas:
        print(f"{len(problemas)} problema(s) em {dados}", file=sys.stderr)
        return FALHA
    print(f"Dados de acordo com o contrato: {dados}")
    return SUCESSO


# ---------------------------------------------------------------------------
# argumentos


class _Ajuda(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, "uso: " if prefix is None else prefix)


class _Argumentos(argparse.ArgumentParser):
    """``argparse`` com os rótulos da ajuda em português."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("formatter_class", _Ajuda)
        kwargs["add_help"] = False
        super().__init__(*args, **kwargs)
        self._positionals.title = "comandos"
        self._optionals.title = "opções"
        self.add_argument("-h", "--help", action="help", help="mostra esta ajuda e sai")

    def error(self, message: str):
        self.print_usage(sys.stderr)
        self.exit(USO, f"{self.prog}: erro de uso: {message}\n")


def criar_parser() -> argparse.ArgumentParser:
    parser = _Argumentos(
        prog="python -m garimpo",
        description="Garimpo Rural: coleta e acompanha leilões de imóveis rurais em São Paulo.")
    comandos = parser.add_subparsers(dest="comando", required=True, parser_class=_Argumentos,
                                     metavar="comando")

    def comando(nome: str, funcao, ajuda: str) -> argparse.ArgumentParser:
        sub = comandos.add_parser(nome, help=ajuda, description=ajuda)
        sub.set_defaults(funcao=funcao)
        return sub

    def pasta_de_dados(sub: argparse.ArgumentParser, obrigatoria: bool = False) -> None:
        sub.add_argument("--dados", metavar="PASTA", required=obrigatoria,
                         default=None if obrigatoria else "data",
                         help="pasta de dados" + ("" if obrigatoria else " (padrão: data)"))

    def momento(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--agora", metavar="ISO", help="momento de referência (padrão: agora)")

    sub = comando("coletar", _coletar, "consulta as fontes e atualiza a base")
    sub.add_argument("--fontes", metavar="A,B",
                     help="ids separados por vírgula (padrão: todas as não experimentais)")
    pasta_de_dados(sub)
    sub.add_argument("--cache", metavar="PASTA", help="pasta de cache das respostas")
    sub.add_argument("--sem-capas", action="store_true", help="não baixa as miniaturas")
    momento(sub)

    comando("fontes", _fontes, "lista as fontes registradas")

    sub = comando("exemplo", _exemplo, "gera dados fictícios de demonstração")
    pasta_de_dados(sub)
    sub.add_argument("--quantidade", type=int, default=160, metavar="N",
                     help="total de registros (padrão: 160)")
    sub.add_argument("--semente", type=int, default=7, metavar="N",
                     help="semente do sorteio (padrão: 7)")
    sub.add_argument("--forcar", action="store_true",
                     help="apaga a base da pasta mesmo que não seja de demonstração")
    momento(sub)

    sub = comando("relatorio", _relatorio, "gera o relatório em JSON e Markdown")
    pasta_de_dados(sub, obrigatoria=True)
    sub.add_argument("--buscas", metavar="ARQUIVO", help="JSON com a lista de buscas salvas")
    sub.add_argument("--catalogo", metavar="ARQUIVO", help="JSON com a lista do catálogo")
    periodo = sub.add_mutually_exclusive_group()
    periodo.add_argument("--desde", metavar="ISO", help="início do período")
    periodo.add_argument("--dias", type=int, metavar="N",
                         help=f"período em dias (padrão: {DIAS_PADRAO_RELATORIO})")
    sub.add_argument("--saida", metavar="PASTA",
                     help="pasta do relatório (padrão: relatorios, dentro da pasta de dados)")
    momento(sub)

    sub = comando("validar", _validar, "confere a base contra o contrato de dados")
    pasta_de_dados(sub, obrigatoria=True)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = criar_parser().parse_args(argv)
    try:
        return args.funcao(args)
    except ErroDeUso as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return USO
    except ModuleNotFoundError as erro:
        print(f"Erro: módulo indisponível: {erro.name}", file=sys.stderr)
        return FALHA
    except (OSError, ValueError) as erro:
        print(f"Erro: {erro}", file=sys.stderr)
        return FALHA
