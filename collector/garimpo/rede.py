"""Cliente de rede do coletor: intervalo por site, novas tentativas, limite de tamanho e cache.

Toda a E/S de rede passa por um :class:`Cliente`, o que permite testar os adaptadores com
:class:`ClienteFalso`, sem acesso à internet.

Política do projeto: bloqueios anti-robô são respeitados. Quando um site responde com uma
página de verificação, o cliente levanta ``ErroDeRede(motivo="bloqueio_antibot")`` sem
insistir e sem tentar contornar.
"""
from __future__ import annotations

import copy
import hashlib
import inspect
import json as _json
import os
import random
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Optional
from urllib.parse import urlencode, urlsplit

import requests

AGENTE_PADRAO = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)
CABECALHOS_PADRAO = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.6",
}
STATUS_REPETIVEIS = frozenset({429, 500, 502, 503, 504})
ESPERA_MAXIMA_RETRY_AFTER = 60.0

_MARCAS_ANTIBOT = (b"just a moment...", b"attention required", b"captcha")
# Em respostas 200 só o título conta: muitas páginas legítimas carregam scripts de captcha.
_RE_TITULO_ANTIBOT = re.compile(
    rb"<title>\s*(?:just a moment\.\.\.|attention required! \| cloudflare)\s*</title>"
)
_RE_CHARSET = re.compile(r"charset\s*=\s*[\"']?([A-Za-z0-9_.:-]+)", re.IGNORECASE)
_RE_META_CHARSET = re.compile(rb"<meta[^>]+charset\s*=\s*[\"']?([A-Za-z0-9_.:-]+)", re.IGNORECASE)


class ErroDeRede(Exception):
    """Falha ao obter um recurso.

    ``motivo`` é um código curto: ``http``, ``bloqueio_antibot``, ``tempo_esgotado``,
    ``conexao``, ``resposta_grande``, ``json_invalido``, ``url_invalida`` ou ``requisicao``.
    """

    def __init__(self, url: str = "", status: Optional[int] = None, motivo: str = "http",
                 detalhe: str = "", amostra: bytes = b""):
        self.url = url
        self.status = status
        self.motivo = motivo
        self.detalhe = detalhe
        self.amostra = amostra  # começo do corpo da resposta de erro: diz que tipo de recusa foi
        partes = [f"Falha de rede ({motivo})"]
        if status is not None:
            partes.append(f"HTTP {status}")
        if url:
            partes.append(f"em {url}")
        texto = " ".join(partes)
        if detalhe:
            texto += f": {detalhe}"
        super().__init__(texto)


@dataclass
class _Resposta:
    url: str
    conteudo: bytes
    tipo_conteudo: str = ""
    chave_cache: Optional[str] = None


def _url_completa(url: str, params: Any = None) -> str:
    if not params:
        return url
    if isinstance(params, Mapping):
        params = {k: v for k, v in params.items() if v is not None}
    consulta = urlencode(params, doseq=True)
    if not consulta:
        return url
    base, cerquilha, fragmento = url.partition("#")
    separador = "&" if "?" in base else "?"
    return f"{base}{separador}{consulta}{cerquilha}{fragmento}"


def _codificacao_valida(nome: str) -> Optional[str]:
    nome = nome.strip().lower()
    if nome in ("iso-8859-1", "latin-1", "latin1", "iso8859-1"):
        return "cp1252"  # superconjunto usado na prática por páginas que declaram Latin-1
    if nome in ("utf-8", "utf8"):
        return "utf-8-sig"
    try:
        "".encode(nome)
    except LookupError:
        return None
    return nome


def decodificar(conteudo: bytes, tipo_conteudo: str = "", codificacao: Optional[str] = None) -> str:
    """Converte bytes em texto: codificação pedida, depois a declarada, depois UTF-8 ou cp1252."""
    if codificacao:
        return conteudo.decode(codificacao, errors="replace")
    declarada = None
    m = _RE_CHARSET.search(tipo_conteudo or "")
    if m:
        declarada = _codificacao_valida(m.group(1))
    if not declarada:
        meta = _RE_META_CHARSET.search(conteudo[:4096])
        if meta:
            declarada = _codificacao_valida(meta.group(1).decode("ascii", errors="ignore"))
    if declarada:
        return conteudo.decode(declarada, errors="replace")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


def _eh_antibot(status: int, cabecalhos: Mapping[str, str], corpo: bytes) -> bool:
    if cabecalhos.get("cf-mitigated"):
        return True
    if status in (403, 429, 503):
        amostra = corpo[:200_000].lower()
        return any(marca in amostra for marca in _MARCAS_ANTIBOT)
    if status == 200:
        return bool(_RE_TITULO_ANTIBOT.search(corpo[:20_000].lower()))
    return False


def _ler_retry_after(valor: Optional[str]) -> Optional[float]:
    if not valor:
        return None
    valor = valor.strip()
    if valor.isdigit():
        segundos = float(valor)
    else:
        try:
            quando = parsedate_to_datetime(valor)
        except (TypeError, ValueError):
            return None
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=timezone.utc)
        segundos = (quando - datetime.now(timezone.utc)).total_seconds()
    return min(max(segundos, 0.0), ESPERA_MAXIMA_RETRY_AFTER)


def _gravar_atomico(caminho: Path, conteudo: bytes) -> None:
    descritor, temporario = tempfile.mkstemp(dir=caminho.parent, prefix=".tmp-")
    try:
        with os.fdopen(descritor, "wb") as arquivo:
            arquivo.write(conteudo)
        os.replace(temporario, caminho)
    except BaseException:
        Path(temporario).unlink(missing_ok=True)
        raise


class Cliente:
    """Cliente HTTP educado, com uma única ``requests.Session``."""

    def __init__(
        self,
        *,
        intervalo_por_host: float = 1.5,
        tentativas: int = 3,
        timeout: float = 40,
        cache_dir: Optional[Path] = None,
        sessao: Any = None,
        agente_usuario: Optional[str] = None,
        max_bytes: int = 25_000_000,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
        aleatorio: Callable[[], float] = random.random,
    ):
        self.intervalo_por_host = max(float(intervalo_por_host), 0.0)
        self.tentativas = max(int(tentativas), 1)
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.sessao = sessao if sessao is not None else requests.Session()
        self.cabecalhos = {**CABECALHOS_PADRAO, "User-Agent": agente_usuario or AGENTE_PADRAO}
        if hasattr(self.sessao, "headers"):
            self.sessao.headers.update(self.cabecalhos)
        self.requisicoes: list[dict] = []
        self._relogio = relogio
        self._dormir = dormir
        self._aleatorio = aleatorio
        self._ultimo_por_host: dict[str, float] = {}

    # ----- API pública ------------------------------------------------------

    def get_texto(self, url: str, *, params: Any = None, headers: Optional[dict] = None,
                  codificacao: Optional[str] = None) -> str:
        resposta = self._obter("GET", url, params=params, headers=headers)
        return decodificar(resposta.conteudo, resposta.tipo_conteudo, codificacao)

    def get_json(self, url: str, *, params: Any = None, headers: Optional[dict] = None) -> Any:
        headers = {"Accept": "application/json, text/plain, */*", **(headers or {})}
        return self._como_json(self._obter("GET", url, params=params, headers=headers))

    def post_json(self, url: str, *, json: Any = None, headers: Optional[dict] = None) -> Any:
        headers = {"Accept": "application/json, text/plain, */*", **(headers or {})}
        return self._como_json(self._obter("POST", url, corpo=json, headers=headers))

    def get_bytes(self, url: str, *, params: Any = None, headers: Optional[dict] = None) -> bytes:
        return self._obter("GET", url, params=params, headers=headers).conteudo

    # ----- interno ----------------------------------------------------------

    def _como_json(self, resposta: _Resposta) -> Any:
        try:
            try:
                return _json.loads(resposta.conteudo)
            except UnicodeDecodeError:
                return _json.loads(decodificar(resposta.conteudo, resposta.tipo_conteudo))
        except ValueError as erro:
            self._descartar_cache(resposta.chave_cache)
            raise ErroDeRede(resposta.url, 200, "json_invalido", str(erro)) from erro

    def _registrar(self, url: str, status: Optional[int], tamanho: int, duracao: float,
                   do_cache: bool) -> None:
        self.requisicoes.append({
            "url": url,
            "status": status,
            "bytes": tamanho,
            "duracao_s": round(duracao, 3),
            "do_cache": do_cache,
        })

    def _esperar_vez(self, host: str) -> None:
        ultimo = self._ultimo_por_host.get(host)
        if ultimo is None:
            return
        falta = self.intervalo_por_host - (self._relogio() - ultimo)
        if falta > 0:
            self._dormir(falta)

    def _chave_cache(self, metodo: str, url: str, params: Any, corpo: Any) -> Optional[str]:
        if self.cache_dir is None:
            return None
        resumo_corpo = hashlib.sha256(
            _json.dumps(corpo, sort_keys=True, default=str).encode()).hexdigest()
        material = _json.dumps([metodo, url, params, resumo_corpo], sort_keys=True, default=str)
        return hashlib.sha256(material.encode()).hexdigest()

    def _ler_cache(self, chave: str) -> Optional[_Resposta]:
        try:
            meta = _json.loads((self.cache_dir / f"{chave}.json").read_text("utf-8"))
            conteudo = (self.cache_dir / f"{chave}.bin").read_bytes()
            if len(conteudo) != meta["bytes"]:
                return None
            return _Resposta(meta["url"], conteudo, meta["tipo_conteudo"], chave)
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _gravar_cache(self, chave: str, resposta: _Resposta) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        meta = {"url": resposta.url, "tipo_conteudo": resposta.tipo_conteudo,
                "bytes": len(resposta.conteudo)}
        _gravar_atomico(self.cache_dir / f"{chave}.bin", resposta.conteudo)
        _gravar_atomico(self.cache_dir / f"{chave}.json", _json.dumps(meta).encode())

    def _descartar_cache(self, chave: Optional[str]) -> None:
        if chave and self.cache_dir:
            for sufixo in ("json", "bin"):
                (self.cache_dir / f"{chave}.{sufixo}").unlink(missing_ok=True)

    def _ler_corpo(self, resposta: Any, url: str) -> bytes:
        grande = ErroDeRede(url, resposta.status_code, "resposta_grande",
                            f"resposta maior que {self.max_bytes} bytes")
        declarado = str(resposta.headers.get("Content-Length") or "")
        if declarado.isdigit() and int(declarado) > self.max_bytes:
            raise grande
        partes: list[bytes] = []
        total = 0
        for parte in resposta.iter_content(65536):
            total += len(parte)
            if total > self.max_bytes:
                raise grande
            partes.append(parte)
        return b"".join(partes)

    def _obter(self, metodo: str, url: str, *, params: Any = None, corpo: Any = None,
               headers: Optional[dict] = None) -> _Resposta:
        partes = urlsplit(url)
        if partes.scheme not in ("http", "https") or not partes.netloc:
            raise ErroDeRede(url, None, "url_invalida", "a URL precisa começar com http ou https")
        completa = _url_completa(url, params)
        host = partes.netloc.lower()

        chave = self._chave_cache(metodo, url, params, corpo)
        if chave:
            guardada = self._ler_cache(chave)
            if guardada is not None:
                self._registrar(completa, 200, len(guardada.conteudo), 0.0, True)
                return guardada

        for tentativa in range(1, self.tentativas + 1):
            self._esperar_vez(host)
            inicio = self._relogio()
            status: Optional[int] = None
            retry_after: Optional[float] = None
            try:
                resposta = self.sessao.request(
                    metodo, url, params=params, json=corpo, headers=headers,
                    timeout=self.timeout, stream=True)
                try:
                    status = resposta.status_code
                    cabecalhos = {str(k).lower(): v for k, v in resposta.headers.items()}
                    conteudo = self._ler_corpo(resposta, completa)
                finally:
                    resposta.close()
            except ErroDeRede:
                self._registrar(completa, status, 0, self._relogio() - inicio, False)
                raise
            except (requests.Timeout, requests.ConnectionError,
                    requests.exceptions.ChunkedEncodingError) as erro:
                motivo = "tempo_esgotado" if isinstance(erro, requests.Timeout) else "conexao"
                self._registrar(completa, status, 0, self._relogio() - inicio, False)
                falha = ErroDeRede(completa, status, motivo, type(erro).__name__)
            except requests.RequestException as erro:
                self._registrar(completa, status, 0, self._relogio() - inicio, False)
                raise ErroDeRede(completa, status, "requisicao", type(erro).__name__) from erro
            else:
                self._registrar(completa, status, len(conteudo), self._relogio() - inicio, False)
                if _eh_antibot(status, cabecalhos, conteudo):
                    raise ErroDeRede(completa, status, "bloqueio_antibot",
                                     "o site bloqueou o acesso automatizado")
                if 200 <= status < 300:
                    obtida = _Resposta(completa, conteudo,
                                       cabecalhos.get("content-type", ""), chave)
                    if chave:
                        self._gravar_cache(chave, obtida)
                    return obtida
                falha = ErroDeRede(completa, status, "http", amostra=conteudo[:400])
                if status not in STATUS_REPETIVEIS:
                    raise falha
                retry_after = _ler_retry_after(cabecalhos.get("retry-after"))
            finally:
                self._ultimo_por_host[host] = self._relogio()

            if tentativa >= self.tentativas:
                raise falha
            if retry_after is None:
                base = float(2 ** (tentativa - 1))
                retry_after = base + self._aleatorio() * base * 0.5
            self._dormir(retry_after)
        raise AssertionError("inalcançável")  # pragma: no cover


def _chave_literal(chave: str) -> bool:
    """Uma URL sem metacaracteres de expressão regular (além de ``.`` e ``?``) é literal."""
    return chave.startswith(("http://", "https://")) and not re.search(r"[*+\[\]()|\\^${}]", chave)


class ClienteFalso(Cliente):
    """Cliente sem rede para testes.

    ``respostas`` é um dicionário ``{url_ou_regex: valor}``:

    - chave literal (URL ``http...`` sem ``* + [ ] ( ) | \\ ^ $ { }``): precisa ser igual à URL
      completa, já com os parâmetros na consulta;
    - qualquer outra chave (ou ``re.Pattern``): expressão regular aplicada com ``search``;
    - valor ``str``, ``bytes``, ``dict``/``list`` (JSON), exceção (levantada) ou função.
      A função recebe a URL completa e, se os declarar, ``params``, ``json`` e ``headers``;
      devolve qualquer um dos valores acima. Uma chave literal sem consulta cujo valor é uma
      função também atende a mesma URL com parâmetros.

    URL desconhecida levanta ``ErroDeRede(status=404)``. As chamadas ficam em ``chamadas``.
    """

    def __init__(self, respostas: Optional[dict] = None, **kwargs: Any):
        kwargs.setdefault("intervalo_por_host", 0)
        kwargs.setdefault("sessao", object())
        super().__init__(**kwargs)
        self.respostas = dict(respostas or {})
        self.chamadas: list[dict] = []

    def _achar(self, url: str, completa: str) -> tuple[bool, Any]:
        if completa in self.respostas:
            return True, self.respostas[completa]
        if callable(self.respostas.get(url)):
            return True, self.respostas[url]
        for chave, valor in self.respostas.items():
            if isinstance(chave, re.Pattern):
                if chave.search(completa):
                    return True, valor
            elif not _chave_literal(chave) and re.search(chave, completa):
                return True, valor
        return False, None

    @staticmethod
    def _chamar(funcao: Callable, url: str, extras: dict) -> Any:
        try:
            parametros = inspect.signature(funcao).parameters.values()
        except (TypeError, ValueError):
            return funcao(url)
        if not any(p.kind == p.VAR_KEYWORD for p in parametros):
            nomes = {p.name for p in parametros}
            extras = {k: v for k, v in extras.items() if k in nomes}
        return funcao(url, **extras)

    def _obter(self, metodo: str, url: str, *, params: Any = None, corpo: Any = None,
               headers: Optional[dict] = None) -> _Resposta:
        completa = _url_completa(url, params)
        self.chamadas.append({"metodo": metodo, "url": completa, "params": copy.deepcopy(params),
                              "json": copy.deepcopy(corpo), "headers": dict(headers or {})})
        achou, valor = self._achar(url, completa)
        if not achou:
            self._registrar(completa, 404, 0, 0.0, False)
            raise ErroDeRede(completa, 404, "http")
        if callable(valor) and not isinstance(valor, type):
            valor = self._chamar(valor, completa,
                                 {"params": params, "json": corpo, "headers": headers})
        if isinstance(valor, BaseException) or (
                isinstance(valor, type) and issubclass(valor, BaseException)):
            self._registrar(completa, getattr(valor, "status", None), 0, 0.0, False)
            raise valor
        tipo_conteudo = ""
        if isinstance(valor, bytes):
            conteudo = valor
        elif isinstance(valor, str):
            conteudo, tipo_conteudo = valor.encode("utf-8"), "text/html; charset=utf-8"
        else:
            conteudo = _json.dumps(valor, ensure_ascii=False).encode("utf-8")
            tipo_conteudo = "application/json; charset=utf-8"
        self._registrar(completa, 200, len(conteudo), 0.0, False)
        return _Resposta(completa, conteudo, tipo_conteudo)
