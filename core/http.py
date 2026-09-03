"""Política HTTP única do projeto: timeout, retry com backoff e classificação
de erro.

Todas as chamadas externas (3 fontes de vagas + 2 provedores de LLM + Telegram)
passam por aqui. Assim a regra de "isso é cota estourada" ou "isso é falha
transitória" existe em um lugar só, é testada em um lugar só, e o resto do
código apenas captura `CotaEsgotada` / `FalhaTecnica`.
"""
import logging
import re
import time

import requests

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sources.base import CotaEsgotada, FalhaTecnica

log = logging.getLogger(__name__)

# Status que significam "acabou sua cota" — insistir não resolve.
STATUS_DE_COTA = (402, 403, 429)

# Marcadores de cota procurados APENAS em campos de erro estruturados.
# Buscar no corpo inteiro daria falso positivo: uma descrição de vaga pode
# conter a palavra "quota" e o pipeline descartaria resultados válidos.
MARCADORES_DE_COTA = re.compile(
    r"quota|limit exceeded|exceeded the .*limit|rate limit|too many requests"
    r"|insufficient (credit|balance)|usage limit",
    re.IGNORECASE,
)


# Parâmetros de query que carregam credencial. A Apify, por exemplo,
# autentica por `?token=...`: sem redação, o token apareceria no log do
# GitHub Actions, que é público em repositório aberto.
PARAMETROS_SENSIVEIS = ("token", "api_key", "apikey", "key", "access_token",
                        "secret", "password", "auth")


# Nem toda API põe a credencial na query: o Telegram autentica pelo CAMINHO,
# em /bot<token>/sendMessage. Um simples erro 400 imprimia o token inteiro.
TOKEN_NO_CAMINHO = re.compile(r"/bot\d+:[A-Za-z0-9_\-]+", re.IGNORECASE)


def _url_segura(url: str) -> str:
    """Troca credenciais por *** , preservando o resto da URL.

    Cobre os dois lugares onde elas aparecem: a query string (Apify usa
    `?token=`) e o caminho (Telegram usa `/bot<token>/`). O endpoint e os
    demais parâmetros continuam legíveis: sem eles, o log não serviria para
    diagnosticar nada.
    """
    url = TOKEN_NO_CAMINHO.sub("/bot***", str(url))

    partes = urlsplit(url)
    if not partes.query:
        return url

    redigidos = [
        (nome, "***" if nome.lower() in PARAMETROS_SENSIVEIS else valor)
        for nome, valor in parse_qsl(partes.query, keep_blank_values=True)
    ]
    # safe="*" evita que a máscara vire %2A%2A%2A e fique ilegível no log.
    return urlunsplit(partes._replace(query=urlencode(redigidos, safe="*")))


def _mensagem_de_erro(resposta: requests.Response) -> str:
    """Extrai o texto de erro de uma resposta 2xx, se houver um campo de erro.

    Aceita os formatos mais comuns: {"error": "texto"},
    {"error": {"message": "texto"}} e {"message": "texto"}.
    """
    try:
        corpo = resposta.json()
    except ValueError:
        return ""
    if not isinstance(corpo, dict):
        return ""

    erro = corpo.get("error") or corpo.get("errors") or corpo.get("message")
    if isinstance(erro, dict):
        return str(erro.get("message") or erro.get("detail") or erro)
    if erro is None:
        return ""
    return str(erro)


def _classificar(resposta: requests.Response) -> None:
    """Traduz a resposta em exceção do domínio, ou retorna se estiver tudo bem."""
    status = resposta.status_code

    if status in STATUS_DE_COTA:
        raise CotaEsgotada(f"HTTP {status} em {_url_segura(resposta.url)}: cota/limite atingido")

    if status >= 500:
        raise FalhaTecnica(f"HTTP {status} em {_url_segura(resposta.url)}: erro do servidor")

    if status >= 400:
        # 400/404/422: erro permanente de requisição. Retry só gastaria tempo.
        erro = FalhaTecnica(f"HTTP {status} em {_url_segura(resposta.url)}: {resposta.text[:200]}")
        erro.permanente = True
        raise erro

    # 2xx: ainda pode carregar um erro de cota no corpo (JSearch/Gemini fazem isso).
    mensagem = _mensagem_de_erro(resposta)
    if mensagem and MARCADORES_DE_COTA.search(mensagem):
        raise CotaEsgotada(f"Erro de cota no corpo da resposta: {mensagem[:200]}")


def requisitar(
    metodo: str,
    url: str,
    *,
    timeout: float = 30,
    tentativas: int = 2,
    backoff: float = 2.0,
    **kwargs,
) -> requests.Response:
    """Faz uma chamada HTTP com timeout, retry e erros já classificados.

    Args:
        metodo: "GET", "POST", ...
        url: endereço completo.
        timeout: segundos até desistir de uma tentativa.
        tentativas: total de tentativas (2 = 1 chamada + 1 retry).
        backoff: segundos da primeira espera; dobra a cada nova tentativa.
        **kwargs: repassado ao requests (headers, params, json, data...).

    Returns:
        A `requests.Response` bem-sucedida.

    Raises:
        CotaEsgotada: cota/limite do plano gratuito atingido — pule a fonte.
        FalhaTecnica: timeout, 5xx ou erro permanente — fonte indisponível agora.
    """
    ultimo_erro: Exception | None = None

    for tentativa in range(1, tentativas + 1):
        try:
            resposta = requests.request(metodo, url, timeout=timeout, **kwargs)
            _classificar(resposta)
            return resposta

        except CotaEsgotada:
            # Cota não se resolve com retry: propaga na hora.
            raise

        except (FalhaTecnica, requests.exceptions.RequestException) as erro:
            ultimo_erro = erro
            if getattr(erro, "permanente", False):
                raise
            log.warning("Tentativa %d/%d falhou em %s: %s",
                        tentativa, tentativas, _url_segura(url), erro)
            if tentativa < tentativas:
                espera = backoff * (2 ** (tentativa - 1))
                time.sleep(espera)

    raise FalhaTecnica(f"Falhou após {tentativas} tentativas em {_url_segura(url)}: {ultimo_erro}")
