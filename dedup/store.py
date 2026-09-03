"""Persistência das vagas já notificadas.

O pipeline roda todo dia sobre praticamente o mesmo conjunto de anúncios.
Sem esta camada, o Telegram receberia a mesma vaga diariamente. O arquivo
é commitado de volta pelo próprio GitHub Action, então sobrevive entre
execuções sem precisar de banco de dados.
"""
import json
import logging
from pathlib import Path

from sources.base import Vaga

log = logging.getLogger(__name__)

# Teto de ids guardados. Sem isso o arquivo cresceria para sempre e
# engordaria o repositório a cada commit diário do Action.
LIMITE_PADRAO = 2000


def carregar_vistos(caminho: str | Path) -> set[str]:
    """Lê os identificadores já notificados.

    Qualquer problema (arquivo ausente, JSON quebrado por um commit
    interrompido, formato inesperado) devolve conjunto vazio: no pior caso
    algumas vagas são reenviadas, o que é bem melhor que abortar a execução.
    """
    caminho = Path(caminho)
    if not caminho.exists():
        return set()

    try:
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))
    except (ValueError, OSError) as erro:
        log.warning("Arquivo de vagas vistas ilegível (%s) — recomeçando vazio", erro)
        return set()

    if not isinstance(conteudo, list):
        log.warning("Arquivo de vagas vistas com formato inesperado — recomeçando vazio")
        return set()

    return {str(item) for item in conteudo}


def registrar_vistos(
    caminho: str | Path, identificadores: list[str], limite: int = LIMITE_PADRAO
) -> None:
    """Acrescenta novos identificadores ao arquivo, preservando os antigos.

    A ordem é mantida (mais antigos primeiro) para que, ao atingir o
    `limite`, os registros mais velhos sejam os descartados.
    """
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    try:
        existentes = json.loads(caminho.read_text(encoding="utf-8"))
        if not isinstance(existentes, list):
            existentes = []
    except (ValueError, OSError):
        existentes = []

    conhecidos = {str(item) for item in existentes}
    atualizados = [str(item) for item in existentes]

    for identificador in identificadores:
        if identificador and identificador not in conhecidos:
            atualizados.append(identificador)
            conhecidos.add(identificador)

    atualizados = atualizados[-limite:]

    # indent=1 deixa um id por linha: o diff do commit diário fica legível.
    caminho.write_text(
        json.dumps(atualizados, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    log.info("Deduplicação: %d vagas registradas no histórico", len(atualizados))


def filtrar_nao_vistos(vagas: list[Vaga], vistos: set[str]) -> list[Vaga]:
    """Mantém apenas as vagas que ainda não foram notificadas."""
    novas = [vaga for vaga in vagas if vaga.identificador() not in vistos]
    log.info("Deduplicação: %d de %d vagas são novas", len(novas), len(vagas))
    return novas
