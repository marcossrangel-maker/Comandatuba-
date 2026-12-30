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
from .enriquecer import TRECHO_MAX
from .modelo import BRT, MODALIDADES, OCUPACAO, RAMOS, SINAIS, STATUS, TIPOS, de_iso
from .texto import tem_documento_pessoal

SUCESSO, FALHA, USO = 0, 1, 2

ARQUIVOS_DE_DADOS = ("imoveis.json", "meta.json", "mudancas.json", "feed.json")
LIMITE_FEED_BYTES = 400 * 1024
DIAS_PADRAO_RELATORIO = 7

_RE_ID = re.compile(r"[a-z0-9-]+")
_RE_TRIBUNAL = re.compile(r"TJ[A-Z]{2}|TJDFT|TRT\d{1,2}|TRF\d")
_RE_DATA_SIMPLES = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIPOS_DE_DOC = ("edital", "matricula", "laudo", "certidao", "processo", "outro")
_TIPOS_DE_MUDANCA = ("novo", "preco", "data", "status", "removido", "voltou")
_CODIGO_MODALIDADE = {"judicial": "j", "extrajudicial": "e", "venda_direta": "v",
                      "licitacao": "l", "outro": "o"}
_TIPOS_DE_ENTRADA_DD = ("edital", "matricula", "laudo", "certidao", "processo", "ccir", "car", "outro")
MAX_DOCUMENTOS_DD = 12
MAX_BYTES_DOCUMENTO_DD = 40 * 1024 * 1024
_MOTIVOS_DE_DOWNLOAD = {
    "conexao": "sem conexão", "tempo_esgotado": "tempo esgotado", "http": "o servidor respondeu com erro",
    "bloqueio_antibot": "o site bloqueou o acesso automatizado", "resposta_grande": "arquivo grande demais",
    "url_invalida": "endereço inválido",
}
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


def _capas_publicadas(caminho: Optional[str]) -> set[str]:
    """Nomes das capas já publicadas, para ``--capas-publicadas``."""
    if caminho is None:
        return set()
    from .capas import nomes_publicados

    try:
        return nomes_publicados(_ler_json(Path(caminho)))
    except ValueError as erro:
        raise ErroDeUso(f"{caminho}: {erro}") from None


def _baixar_capas(imoveis: list, cliente: Any, dados: Path, publicadas: set[str]) -> None:
    """Miniaturas locais dos anúncios. É acessório: qualquer falha vira apenas aviso."""
    try:
        from .capas import baixar_capas

        contagem = baixar_capas(imoveis, cliente, dados, publicadas=publicadas)
        print(f"Capas: {contagem['novas']} novas, {contagem['existentes']} já existentes, "
              f"{contagem['falhas']} com falha.")
    except Exception as erro:  # capas nunca podem derrubar a coleta
        _avisar(f"capas não baixadas ({type(erro).__name__}: {erro})")


def _limpar_capas_orfas(dados: Path) -> None:
    """Apaga as capas locais que nenhum imóvel da base usa. Falha vira apenas aviso."""
    try:
        from .capas import limpar_orfas
        from .repositorio import carregar_imoveis

        imoveis = carregar_imoveis(dados)
        # O nome da capa pode não ser o id atual do imóvel (o id antigo é preservado na fusão).
        vivas = {i.id for i in imoveis}
        vivas |= {Path(f).stem for i in imoveis for f in i.fotos if not f.startswith("https://")}
        apagadas = limpar_orfas(dados, vivas)
        if apagadas:
            print(f"Capas sem imóvel apagadas: {apagadas}.")
    except Exception as erro:
        _avisar(f"capas antigas não apagadas ({type(erro).__name__}: {erro})")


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
    from .repositorio import carregar_imoveis, consolidar, executar_coleta

    fontes = _escolher_fontes(_carregar_fontes(), args.fontes)
    if not fontes:
        raise ErroDeUso("nenhuma fonte para coletar")
    publicadas = _capas_publicadas(args.capas_publicadas)  # erro de uso antes de ir à rede
    cliente = Cliente(cache_dir=Path(args.cache)) if args.cache else Cliente()

    anteriores = carregar_imoveis(dados)  # base corrompida é erro antes de ir à rede
    principais = {i.id for i in anteriores}
    resultado = executar_coleta(fontes, cliente, agora, principais=principais)
    if args.paginas_oficiais:
        _conferir_paginas_oficiais(resultado, anteriores, agora, args.oficial_segundos)
    dados.mkdir(parents=True, exist_ok=True)
    if (_meta_da_pasta(dados) or {}).get("exemplo") is True:
        _avisar("a pasta tinha dados fictícios de demonstração, que serão substituídos")
    if not args.sem_capas:
        _baixar_capas(resultado.imoveis, cliente, dados, publicadas)
    resumo = consolidar(dados, resultado, agora)
    _limpar_capas_orfas(dados)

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


def _conferir_paginas_oficiais(resultado: Any, anteriores: list, agora: datetime, segundos: float) -> None:
    """Lê a página do lote no site de cada leiloeiro. Qualquer falha deixa a coleta como veio das fontes."""
    try:
        from .oficial import erros_de_carga
        from .oficial.etapa import complementar, frase_do_resumo

        imoveis, resumo = complementar(resultado.imoveis, agora, anteriores={i.id: i for i in anteriores},
                                       segundos=segundos)
        for nome, erro in sorted(erros_de_carga().items()):
            _avisar(f"leitor de página oficial indisponível ({nome}): {erro}")
    except Exception as erro:  # noqa: BLE001
        _avisar(f"a conferência nas páginas oficiais falhou e foi pulada: {type(erro).__name__}: {erro}")
        return
    resultado.imoveis, resultado.oficial = imoveis, resumo
    print(frase_do_resumo(resumo))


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
    from .exemplos import FONTES_EXEMPLO, acrescentar_conferencias, acrescentar_divergencias, gerar_exemplos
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
    # conferência na página do leiloeiro: alguns imóveis com o bloco "oficial" e o resumo no meta
    conferencia = acrescentar_conferencias(imoveis, agora)
    acrescentar_divergencias(imoveis, agora)
    dados.mkdir(parents=True, exist_ok=True)
    for nome in ARQUIVOS_DE_DADOS:  # demonstração não acumula histórico de uma geração anterior
        (dados / nome).unlink(missing_ok=True)
    consolidar(dados, ResultadoColeta(imoveis=imoveis, saude=saude, oficial=conferencia), agora, exemplo=True)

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

    # nenhum documento pessoal (CPF, CNPJ, RG) fica guardado com os dígitos à mostra
    textos = [(campo, d.get(campo)) for campo in ("titulo", "descricao", "endereco", "construcao_trecho")]
    if isinstance(d.get("sinais_trechos"), dict):
        textos += [(f"sinais_trechos.{sinal}", trecho) for sinal, trecho in d["sinais_trechos"].items()]
    for campo, valor in textos:
        if tem_documento_pessoal(valor):
            problemas.append(f"{campo} traz documento pessoal (CPF, CNPJ ou RG) sem os dígitos apagados")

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
    problemas += _validar_apurados(d, sinais if isinstance(sinais, list) else [])
    problemas += _validar_oficial(d.get("oficial"), d.get("pracas", []))
    return problemas


_SITUACOES_OFICIAIS = ("aberto", "em_breve", "encerrado", "arrematado", "sem_lance", "suspenso", "cancelado")
_MOTIVOS_OFICIAIS = ("bloqueio", "robots", "nao_encontrada", "rede", "layout", "tempo")
_CAMPOS_CORRIGIDOS = ("data", "lance_min", "avaliacao", "status")


def _validar_oficial(bloco: Any, pracas: Any) -> list[str]:
    """Bloco ``oficial`` (conferência na página do leiloeiro): opcional, mas coerente quando existe."""
    if bloco is None:
        return []
    if not isinstance(bloco, dict):
        return ["oficial precisa ser um objeto"]
    problemas = []
    if not _data_valida(bloco.get("em")):
        problemas.append(f"oficial.em não é data ISO válida: {bloco.get('em')!r}")
    if not isinstance(bloco.get("site"), str) or not bloco["site"].strip():
        problemas.append("oficial.site obrigatório")
    if "fonte_ate" in bloco and _iso_com_fuso(bloco["fonte_ate"]) is None:
        problemas.append(f"oficial.fonte_ate fora do padrão ISO com -03:00: {bloco['fonte_ate']!r}")
    lido = bloco.get("lido")
    if not isinstance(lido, bool):
        problemas.append("oficial.lido precisa ser verdadeiro ou falso")
    if lido is False and bloco.get("motivo") not in _MOTIVOS_OFICIAIS:
        problemas.append(f"oficial.motivo desconhecido: {bloco.get('motivo')!r}")
    if lido is True and "motivo" in bloco:
        problemas.append("oficial.motivo só cabe quando a página não foi lida")
    if "metodo" in bloco and bloco["metodo"] != "presenca":
        problemas.append(f"oficial.metodo desconhecido: {bloco['metodo']!r}")
    if "situacao" in bloco and bloco["situacao"] not in _SITUACOES_OFICIAIS:
        problemas.append(f"oficial.situacao desconhecida: {bloco['situacao']!r}")
    compre = bloco.get("compre_ja")
    if compre is not None and (isinstance(compre, bool) or not isinstance(compre, (int, float)) or compre <= 0):
        problemas.append(f"oficial.compre_ja precisa ser número positivo: {compre!r}")
    corrigido = bloco.get("corrigido", [])
    if not isinstance(corrigido, list) or any(
        not isinstance(c, dict) or c.get("campo") not in _CAMPOS_CORRIGIDOS or "para" not in c or "de" not in c
        for c in corrigido
    ):
        problemas.append("oficial.corrigido com item fora do padrão {campo, de, para}")
    rotulos = bloco.get("rotulos")
    if rotulos is not None and (
        not isinstance(rotulos, list) or any(not isinstance(r, str) for r in rotulos)
        or len(rotulos) != (len(pracas) if isinstance(pracas, list) else -1)
    ):
        problemas.append("oficial.rotulos precisa ter um texto por praça, na mesma ordem")
    avisos = bloco.get("avisos", [])
    if not isinstance(avisos, list) or any(not isinstance(a, str) or not a.strip() for a in avisos):
        problemas.append("oficial.avisos precisa ser lista de textos")
    notas = bloco.get("notas", [])
    if (not isinstance(notas, list) or len(notas) > 3
            or any(not isinstance(n, str) or not n.strip() or len(n) > 160 for n in notas)):
        problemas.append("oficial.notas precisa ser lista de até 3 textos de até 160 caracteres")
    return problemas


def _validar_apurados(d: dict, sinais: list) -> list[str]:
    """Campos apurados pelo coletor: construção, justiça, origem dos sinais, data e lance divergentes."""
    problemas = []
    if d.get("tem_construcao") not in (None, True, False):
        problemas.append(f"tem_construcao precisa ser true, false ou null: {d['tem_construcao']!r}")
    trecho = d.get("construcao_trecho")
    if trecho is not None and not (
        isinstance(trecho, str) and 0 < len(trecho) <= TRECHO_MAX and d.get("tem_construcao") is True
    ):
        problemas.append(f"construcao_trecho precisa ser um texto de até {TRECHO_MAX} caracteres, com tem_construcao true")
    ramo, tribunal = d.get("ramo"), d.get("tribunal")
    if ramo is not None and ramo not in RAMOS:
        problemas.append(f"ramo inválido: {ramo!r}")
    if tribunal is not None and not (isinstance(tribunal, str) and _RE_TRIBUNAL.fullmatch(tribunal)):
        problemas.append(f"tribunal inválido: {tribunal!r}")
    if (ramo or tribunal) and d.get("modalidade") != "judicial":
        problemas.append("ramo e tribunal só valem para leilão judicial")

    trechos = d.get("sinais_trechos", {})
    if not isinstance(trechos, dict) or any(
        s not in sinais or not isinstance(t, str) or not 0 < len(t) <= TRECHO_MAX for s, t in trechos.items()
    ):
        problemas.append(f"sinais_trechos precisa ter, por sinal presente, um texto de até {TRECHO_MAX} caracteres")

    divergente = d.get("data_divergente")
    if divergente is not None and not (
        isinstance(divergente, dict)
        and _iso_com_fuso(divergente.get("data")) is not None
        and isinstance(divergente.get("fonte"), str) and divergente["fonte"]
        and str(divergente.get("url")).startswith(("https://", "http://"))
        and (divergente.get("lance_min") is None
             or _eh_numero(divergente["lance_min"]) and divergente["lance_min"] > 0)
    ):
        problemas.append(f"data_divergente fora do formato {{data, fonte, url, lance_min}}: {divergente!r}")
    lance = d.get("lance_divergente")
    if lance is not None and not (
        isinstance(lance, dict)
        and _eh_numero(lance.get("lance_min")) and lance["lance_min"] > 0
        and isinstance(lance.get("fonte"), str) and lance["fonte"]
        and str(lance.get("url")).startswith(("https://", "http://"))
        and (lance.get("data") is None or _iso_com_fuso(lance["data"]) is not None)
    ):
        problemas.append(f"lance_divergente fora do formato {{lance_min, fonte, url, data}}: {lance!r}")
    elif lance is not None and not (_eh_numero(d.get("lance_min")) and lance["lance_min"] < d["lance_min"]):
        problemas.append("lance_divergente precisa ser menor que o lance_min do registro")
    return problemas + _validar_outras_fontes(d.get("outras_fontes", []))


def _validar_outras_fontes(outras: Any) -> list[str]:
    if not isinstance(outras, list) or not all(isinstance(o, dict) for o in outras):
        return ["outras_fontes precisa ser uma lista de objetos"]
    problemas = []
    for o in outras:
        if not str(o.get("url")).startswith(("https://", "http://")):
            problemas.append(f"outras_fontes com url inválida: {o.get('url')!r}")
        if o.get("lance_min") is not None and not (_eh_numero(o["lance_min"]) and o["lance_min"] > 0):
            problemas.append(f"outras_fontes com lance_min que não é número positivo: {o['lance_min']!r}")
        if o.get("proxima_data") is not None and _iso_com_fuso(o["proxima_data"]) is None:
            problemas.append(f"outras_fontes com proxima_data fora do padrão ISO com -03:00: {o['proxima_data']!r}")
        if o.get("processo") is not None and modelo.formatar_cnj(str(o["processo"])) != o["processo"]:
            problemas.append(f"outras_fontes com processo fora do padrão CNJ: {o['processo']!r}")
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
# dd (due diligence)


def _documento_de_bytes(dados: bytes, nome_termina_em_pdf: bool):
    """Interpreta o conteúdo de um arquivo: PDF ou texto. Nunca lança por causa do conteúdo."""
    from .dd.pdf import DocumentoLido, ler_pdf, ler_texto

    if b"%PDF" in dados[:1024] or nome_termina_em_pdf:
        return ler_pdf(dados)
    if b"\x00" in dados[:4096]:
        return DocumentoLido(erro="formato não reconhecido (esperava PDF ou texto)")
    try:
        texto = dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = dados.decode("cp1252", errors="replace")
    if texto.lstrip()[:1] == "<":
        return DocumentoLido(erro="o conteúdo é uma página da internet, não um PDF nem texto")
    return ler_texto(texto)


def _pedido_de_documento(valor: str) -> tuple[str, str]:
    """``tipo=caminho_ou_url`` de ``--doc``."""
    from .texto import sem_acento

    tipo, igual, origem = valor.partition("=")
    tipo = sem_acento(tipo.strip())
    if not igual or not origem.strip() or tipo not in _TIPOS_DE_ENTRADA_DD:
        raise ErroDeUso(f"--doc precisa ser tipo=caminho_ou_url, com tipo entre "
                        f"{', '.join(_TIPOS_DE_ENTRADA_DD)}: {valor!r}")
    return tipo, origem.strip()


def _eh_url(origem: str) -> bool:
    return origem.lower().startswith(("https://", "http://"))


def _documento_local(tipo: str, origem: str) -> dict:
    caminho = Path(origem)
    if not caminho.is_file():
        raise ErroDeUso(f"documento não encontrado: {origem}")
    if caminho.stat().st_size > MAX_BYTES_DOCUMENTO_DD:
        return {"tipo": tipo, "lido": None, "obs": "arquivo grande demais para a leitura automática"}
    lido = _documento_de_bytes(caminho.read_bytes(), caminho.suffix.lower() == ".pdf")
    return {"tipo": tipo, "lido": lido, "obs": ""}


_MOTIVOS_DO_PORTEIRO = {
    "robots": "o site não permite que robôs baixem este arquivo",
    "bloqueio": "o site bloqueou o acesso automatizado",
    "rede": "sem conexão",
}


def _documento_remoto(tipo: str, url: str, cliente: Any, porteiro: Any = None) -> dict:
    """``cliente`` é ``None`` sem rede. Falha de download vira documento não lido, com o motivo.

    ``porteiro`` (:class:`garimpo.oficial.robos.Porteiro`) aplica o ``robots.txt`` do site que guarda
    o arquivo: o que o site veda a robôs não é baixado, e a pessoa recebe o link para anexar.
    """
    from .dd.motor import motivo_de_download

    entrada = {"tipo": tipo, "url": url, "lido": None, "obs": ""}
    if cliente is None:
        entrada["obs"] = motivo_de_download("sem acesso à internet")
        return entrada
    from .rede import ErroDeRede

    if porteiro is not None:
        try:
            vedado = porteiro.motivo(url)
        except Exception:  # noqa: BLE001  (sem conseguir ler as regras do site, não se baixa)
            vedado = "rede"
        if vedado:
            entrada["obs"] = motivo_de_download(_MOTIVOS_DO_PORTEIRO.get(vedado, "falha de rede"))
            return entrada
    try:
        dados = cliente.get_bytes(url)
    except ErroDeRede as erro:
        motivo = _MOTIVOS_DE_DOWNLOAD.get(erro.motivo, "falha de rede")
        status = f", HTTP {erro.status}" if erro.status is not None else ""
        entrada["obs"] = motivo_de_download(f"{motivo}{status}")
        return entrada
    entrada["lido"] = _documento_de_bytes(dados, False)
    return entrada


def _documentos_da_analise(imovel: dict, pedidos: list[tuple[str, str]], cliente: Any,
                           porteiro: Any = None) -> list[dict]:
    """Os de ``--doc`` ou, sem eles, os do registro do imóvel (edital, matrícula e laudo primeiro)."""
    if pedidos:
        return [_documento_remoto(t, o, cliente, porteiro) if _eh_url(o) else _documento_local(t, o)
                for t, o in pedidos]
    ordem = {"edital": 0, "matricula": 1, "laudo": 2}
    registrados, vistos = [], set()
    for doc in imovel.get("docs") or []:
        url = doc.get("url") if isinstance(doc, dict) else None
        if not isinstance(url, str) or not _eh_url(url) or url in vistos:
            continue
        vistos.add(url)
        tipo = doc.get("tipo") if doc.get("tipo") in _TIPOS_DE_ENTRADA_DD else "outro"
        registrados.append((tipo, url))
    registrados.sort(key=lambda d: ordem.get(d[0], 3))
    entradas = [_documento_remoto(t, u, cliente, porteiro) for t, u in registrados[:MAX_DOCUMENTOS_DD]]
    entradas += [{"tipo": t, "url": u, "lido": None, "obs": "limite de documentos por análise atingido"}
                 for t, u in registrados[MAX_DOCUMENTOS_DD:]]
    return entradas


BASE_DA_PAGINA_OFICIAL = "Página do lote no site do leiloeiro"
_SITUACAO_NO_SITE = {
    "aberto": "aberto para lances", "em_breve": "ainda não aberto para lances", "encerrado": "encerrado",
    "arrematado": "arrematado", "sem_lance": "encerrado sem lance", "suspenso": "suspenso", "cancelado": "cancelado",
}
_MOTIVOS_DA_PAGINA = {
    "robots": "o site não permite a leitura automática desta página",
    "bloqueio": "o site bloqueou o acesso automatizado",
    "rede": "sem conexão com o site",
    "nao_encontrada": "a página do lote não foi encontrada no site",
    "layout": "a página não pôde ser interpretada",
    "sem_leitor": "ainda não há leitura automática para este site",
    "sem_rede": "sem acesso à internet desta vez",
}


def _pagina_oficial_da_analise(imovel: dict, cliente: Any, porteiro: Any,
                               agora: datetime) -> tuple[dict, Optional[dict], list[str]]:
    """Relê a página do lote no site do leiloeiro para a análise.

    Devolve ``(imóvel para a análise, entrada de "consultas", frases para "limites")``. Com a página
    lida, o imóvel da análise leva a descrição inteira (a guardada na base é cortada), os documentos
    que a página oferece e as datas e valores do site, pelas mesmas regras da conferência diária.
    Em qualquer falha o imóvel volta como está, e a consulta diz por que não foi feita.
    """
    url = imovel.get("url")
    if not isinstance(url, str) or not url.lower().startswith("https://"):
        return imovel, None, []

    def nao_feita(motivo: str) -> tuple[dict, dict, list[str]]:
        return imovel, {"base": BASE_DA_PAGINA_OFICIAL, "feita": False, "quando": None, "resultado": "",
                        "motivo": _MOTIVOS_DA_PAGINA[motivo], "url": url}, []

    if cliente is None:
        return nao_feita("sem_rede")
    from .enriquecer import enriquecer, recalcular_derivados
    from .oficial import leitor_para
    from .oficial.aplicar import STATUS_POR_SITUACAO, aplicar
    from .oficial.base import PaginaIlegivel
    from .oficial.etapa import refazer
    from .rede import ErroDeRede

    leitor = leitor_para(url)
    if leitor is None:
        return nao_feita("sem_leitor")
    try:
        vedado = porteiro.motivo(url) if porteiro is not None else None
    except Exception:  # noqa: BLE001
        vedado = "rede"
    if vedado:
        return nao_feita(vedado if vedado in _MOTIVOS_DA_PAGINA else "rede")
    try:
        pagina = leitor.ler(cliente.get_texto(url), url)
        registro = modelo.Imovel.de_dict(imovel)
        candidato = aplicar(registro, pagina, agora)
        inteira = candidato.descricao
        lido = refazer(candidato, registro, agora, enriquecer, recalcular_derivados)
        if (lido.descricao or "") != (registro.descricao or ""):
            lido.descricao = inteira  # a base guarda o texto cortado; a análise lê o texto inteiro
    except ErroDeRede as erro:
        if erro.status in (404, 410):
            return nao_feita("nao_encontrada")
        return nao_feita("bloqueio" if erro.status in (401, 403, 429, 451) else "rede")
    except PaginaIlegivel:
        return nao_feita("layout")
    except Exception:  # noqa: BLE001  (um leitor com defeito não derruba a análise)
        return nao_feita("layout")

    from .relatorio import _data_curta, _reais

    bloco = lido.oficial or {}
    partes, limites = [], []
    situacao = bloco.get("situacao")
    if situacao in _SITUACAO_NO_SITE:
        partes.append(f"Situação no site: {_SITUACAO_NO_SITE[situacao]}")
    futuras = [p for p in lido.pracas if p.data and de_iso(p.data) >= agora]
    if futuras and lido.status == "aberto":
        proxima = min(futuras, key=lambda p: de_iso(p.data))
        valor = f", lance mínimo {_reais(proxima.lance_min)}" if proxima.lance_min else ""
        partes.append(f"Próxima data no site: {_data_curta(proxima.data)}{valor}")
    tipos = []
    for doc in pagina.documentos:
        if doc.tipo not in tipos:
            tipos.append(doc.tipo)
    if tipos:
        nomes = {"edital": "edital", "matricula": "matrícula", "laudo": "laudo de avaliação", "certidao": "certidão",
                 "processo": "peças do processo", "outro": "outros documentos"}
        partes.append("Documentos oferecidos na página: " + ", ".join(nomes.get(t, t) for t in tipos))
    if len(lido.descricao or "") > len(imovel.get("descricao") or ""):
        partes.append("A descrição completa do anúncio foi usada na análise")
    if situacao in STATUS_POR_SITUACAO:
        limites.append(f"No site do leiloeiro, o lote aparece como {_SITUACAO_NO_SITE[situacao]} (consulta de "
                       f"{agora.astimezone(BRT):%d/%m/%Y}). Confirme a situação antes de se programar.")
    # avisos (leitura em dúvida) e notas (documento que pede cadastro, lance em outro sistema) da página
    limites += [a for a in [*(bloco.get("avisos") or []), *(bloco.get("notas") or [])]
                if isinstance(a, str) and a.strip()]
    consulta = {"base": BASE_DA_PAGINA_OFICIAL, "feita": True, "quando": modelo.iso(agora),
                "resultado": ". ".join(partes) + ("." if partes else ""), "motivo": "", "url": url}
    return lido.para_dict(), consulta, limites


def _clientes_dd() -> tuple[Any, Any]:
    """``(para os documentos, para o DataJud)``: o DataJud é lento e não se insiste nele."""
    from .oficial.robos import AGENTE
    from .rede import Cliente

    return (Cliente(tentativas=2, max_bytes=MAX_BYTES_DOCUMENTO_DD, intervalo_por_host=2.0, agente_usuario=AGENTE),
            Cliente(tentativas=1, timeout=35, intervalo_por_host=2.0, agente_usuario="GarimpoRural/1.0"))


def _dd(args: argparse.Namespace) -> int:
    agora = _quando(args.agora)
    dados = Path(args.dados)
    if not _RE_ID.fullmatch(args.id):
        raise ErroDeUso(f"id fora do padrão [a-z0-9-]: {args.id!r}")
    imoveis = _lista_de_objetos(dados / "imoveis.json", obrigatorio=True)
    # O anúncio pode ter sido reunido a outro do mesmo imóvel depois do pedido: vale o registro que ficou.
    imovel = next((i for i in imoveis if i.get("id") == args.id), None) or next(
        (i for i in imoveis if any(isinstance(o, dict) and o.get("id") == args.id
                                   for o in i.get("outras_fontes") or [])), None)
    if imovel is None:
        raise ErroDeUso(f"imóvel {args.id!r} não encontrado em {dados / 'imoveis.json'}")
    pedidos = [_pedido_de_documento(v) for v in args.doc or []]
    pedido = None
    if args.pedido:
        pedido = _ler_json(Path(args.pedido))
        if not isinstance(pedido, dict):
            raise ErroDeUso(f"{args.pedido}: esperava um objeto JSON")
        if pedido.get("id") not in (None, args.id):
            raise ErroDeUso(f"{args.pedido}: o pedido é de outro imóvel")

    saida = Path(args.saida) if args.saida else dados / "dd" / f"{args.id}.json"
    entradas_do_comando = [o for _, o in pedidos if not _eh_url(o)] + ([args.pedido] if args.pedido else [])
    protegidos = [dados / nome for nome in ARQUIVOS_DE_DADOS] + [Path(c) for c in entradas_do_comando]
    if saida.is_dir() or saida.resolve() in {p.resolve() for p in protegidos}:
        raise ErroDeUso(f"--saida não pode ser uma pasta nem um arquivo de entrada ou da base: {saida}")

    from .dd.catalogo import carregar_catalogo
    from .dd.datajud import consultar_processo, nao_consultada
    from .dd.motor import analisar, numero_do_processo

    catalogo = carregar_catalogo()
    cliente, cliente_datajud = (None, None) if args.sem_rede else _clientes_dd()
    porteiro = None
    if cliente is not None:
        from .oficial.robos import Porteiro

        porteiro = Porteiro(cliente)
    imovel, da_pagina, limites_da_pagina = _pagina_oficial_da_analise(imovel, cliente, porteiro, agora)
    documentos = _documentos_da_analise(imovel, pedidos, cliente, porteiro)
    numero = numero_do_processo(imovel, documentos, pedido)
    if args.sem_rede:
        motivo = "sem acesso à internet desta vez" if numero else "sem número de processo para consultar"
        consulta = nao_consultada(motivo, numero)
    else:
        consulta = consultar_processo(numero, cliente_datajud, agora=agora)
    resultado = analisar(imovel, documentos, catalogo=catalogo, agora=agora, consulta=consulta, pedido=pedido)
    resultado["id"] = args.id  # o documento é do pedido: guarda o id pedido, ainda que o registro seja outro
    if da_pagina:
        resultado["consultas"].append(da_pagina)
    resultado["limites"] += [frase for frase in limites_da_pagina if frase not in resultado["limites"]]

    saida.parent.mkdir(parents=True, exist_ok=True)
    temporario = saida.with_name(saida.name + ".tmp")
    temporario.write_text(json.dumps(resultado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    temporario.replace(saida)

    gravidades = [a["gravidade"] for a in resultado["achados"]]
    contagem = ", ".join(
        f"{gravidades.count(g)} {rotulo}" for g, rotulo in (
            ("critico", "crítico(s)"), ("atencao", "de atenção"), ("info", "informativo(s)"),
            ("favoravel", "favorável(is)")))
    lidos = sum(d["lido"] for d in resultado["documentos"])
    print(f"Semáforo: {resultado['parecer']['semaforo']}. Achados: {contagem}. "
          f"Documentos lidos: {lidos} de {len(resultado['documentos'])}. Arquivo: {saida.resolve()}")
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
    sub.add_argument("--capas-publicadas", metavar="ARQUIVO",
                     help="capas já publicadas (lista de nomes em JSON ou data/manifesto.json): "
                          "não são baixadas de novo")
    sub.add_argument("--paginas-oficiais", action="store_true",
                     help="confere cada anúncio aberto na página do lote, no site do leiloeiro "
                          "(datas, lance, situação, documentos); sem acesso aos sites, nada muda")
    sub.add_argument("--oficial-segundos", type=float, default=180.0, metavar="N",
                     help="teto de duração da conferência nas páginas oficiais (padrão: 180)")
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

    sub = comando("dd", _dd, "faz a due diligence automática de um imóvel (o resultado é privado)")
    sub.add_argument("id", metavar="ID", help="id do imóvel em imoveis.json")
    pasta_de_dados(sub, obrigatoria=True)
    sub.add_argument("--doc", action="append", metavar="TIPO=ORIGEM",
                     help="documento a ler (edital, matricula, laudo, outro...), arquivo ou URL; pode "
                          "repetir. Sem ele, usa os documentos do registro do imóvel")
    sub.add_argument("--pedido", metavar="ARQUIVO", help="JSON do pedido (dd_pedidos/<id>)")
    sub.add_argument("--saida", metavar="ARQUIVO", help="arquivo do resultado (padrão: PASTA/dd/ID.json)")
    sub.add_argument("--sem-rede", action="store_true",
                     help="não baixa documentos nem consulta o DataJud")
    momento(sub)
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
