"""Carregamento de configuração e segredos.

Regra de ouro: parâmetros de comportamento vêm do `config.yaml` (versionado);
credenciais vêm SEMPRE de variáveis de ambiente — `.env` no ambiente local
(fora do Git) e GitHub Secrets no CI. Nenhum segredo entra neste repositório.
"""
import logging
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

log = logging.getLogger(__name__)

# Todas as credenciais usadas pelo projeto. É esta lista que o .env.example
# documenta — um teste garante que as duas nunca saiam de sincronia.
CHAVES_DE_SEGREDO = (
    "APIFY_TOKEN",
    "JSEARCH_API_KEY",
    "GROQ_API_KEY",
    "GEMINI_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)

SECOES_OBRIGATORIAS = ("candidato", "busca", "fontes", "filtro", "llm")

PADROES = {
    "http": {"timeout": 30, "tentativas": 2, "backoff": 2.0},
    "dedup": {"arquivo": "dedup/seen_jobs.json", "limite_historico": 2000},
    "score_minimo": 70,
}


class ConfigInvalida(Exception):
    """Configuração ausente, ilegível ou incompleta."""


def _aplicar_padroes(config: dict) -> dict:
    """Completa seções opcionais sem sobrescrever o que o usuário definiu."""
    for chave, padrao in PADROES.items():
        if not isinstance(padrao, dict):
            config.setdefault(chave, padrao)
            continue

        secao = config.get(chave) or {}
        config[chave] = {**padrao, **secao}

    # Toda fonte listada na ordem precisa ter um bloco, ainda que vazio.
    for nome in config["fontes"].get("ordem", []):
        config["fontes"].setdefault(nome, {})

    config["llm"].setdefault("temperatura", 0.3)
    return config


def carregar_config(caminho: str | Path = "config.yaml") -> dict:
    """Lê e valida o config.yaml.

    Raises:
        ConfigInvalida: arquivo ausente, YAML quebrado ou seção obrigatória
            faltando. Falhar aqui é barato; falhar depois de gastar cota não.
    """
    caminho = Path(caminho)
    if not caminho.exists():
        raise ConfigInvalida(f"Arquivo de configuração não encontrado: {caminho}")

    try:
        config = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    except yaml.YAMLError as erro:
        raise ConfigInvalida(f"YAML inválido em {caminho}: {erro}") from erro

    if not isinstance(config, dict):
        raise ConfigInvalida(f"Configuração vazia ou malformada em {caminho}")

    faltando = [secao for secao in SECOES_OBRIGATORIAS if secao not in config]
    if faltando:
        raise ConfigInvalida(
            f"Seções obrigatórias ausentes em {caminho}: {', '.join(faltando)}"
        )

    return _aplicar_padroes(config)


def carregar_segredos() -> dict[str, str]:
    """Lê as credenciais do ambiente (com apoio do .env quando existir).

    Segredo ausente vira string vazia, e não None: assim a fonte ou o
    provedor correspondente apenas se declara indisponível, e a cascata de
    fallback segue funcionando.
    """
    load_dotenv()
    return {chave: os.getenv(chave, "") or "" for chave in CHAVES_DE_SEGREDO}
