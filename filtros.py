"""Filtro barato de vagas — Python puro, sem IA.

Roda antes da LLM porque cada vaga que passa daqui custa tokens da cota
gratuita. O objetivo é chegar na etapa de scoring com poucas vagas e com
descrições já enxugadas.
"""
import logging

from idioma import parece_ingles
from sources.base import Vaga

log = logging.getLogger(__name__)


def _normalizar(titulo: str) -> str:
    """Prepara o título para comparação por substring.

    O espaço no fim é proposital: permite que termos escritos com espaço
    final — como `"java "`, usado para não descartar "JavaScript" — também
    peguem o caso em que a palavra encerra o título ("Dev Python / Java").
    """
    return titulo.lower() + " "


def _contem_algum(titulo_normalizado: str, termos: list[str]) -> bool:
    return any(termo.lower() in titulo_normalizado for termo in termos)


def filtrar_por_titulo(
    vagas: list[Vaga], titulos_foco: list[str], termos_descarte: list[str]
) -> list[Vaga]:
    """Mantém vagas com pelo menos um termo de foco e nenhum de descarte.

    O descarte tem precedência: "Tech Lead Backend" bate em `backend`
    (foco) mas também em `lead` (descarte), e sai.
    """
    aprovadas = []

    for vaga in vagas:
        titulo = _normalizar(vaga.title)

        if not _contem_algum(titulo, titulos_foco):
            continue
        if _contem_algum(titulo, termos_descarte):
            continue

        aprovadas.append(vaga)

    return aprovadas


def cortar_descricao(vaga: Vaga, max_chars: int) -> Vaga:
    """Devolve a vaga com a descrição truncada, economizando tokens da LLM."""
    if len(vaga.description) <= max_chars:
        return vaga

    return Vaga(
        job_id=vaga.job_id,
        title=vaga.title,
        company=vaga.company,
        location=vaga.location,
        description=vaga.description[:max_chars],
        url=vaga.url,
        source=vaga.source,
    )


def aplicar_filtros(vagas: list[Vaga], config: dict) -> list[Vaga]:
    """Executa a etapa 2 inteira: filtra, corta descrição e limita a quantidade.

    O limite (`max_vagas`) é aplicado por último, depois do descarte, para
    não gastar as vagas do orçamento com títulos que seriam rejeitados.
    """
    aprovadas = filtrar_por_titulo(
        vagas, config["titulos_foco"], config["termos_descarte"]
    )
    log.info("Filtro de título: %d de %d vagas aprovadas", len(aprovadas), len(vagas))

    # Descarte por idioma vem antes do limite: senão o orçamento de vagas
    # seria gasto com anúncios que sairiam de qualquer forma.
    if config.get("descartar_vagas_em_ingles", True):
        em_portugues = [v for v in aprovadas if not parece_ingles(v.description)]
        descartadas = len(aprovadas) - len(em_portugues)
        if descartadas:
            log.info("Filtro de idioma: %d vagas em inglês descartadas "
                     "(tratadas como internacionais)", descartadas)
        aprovadas = em_portugues

    limitadas = aprovadas[: config["max_vagas"]]
    if len(aprovadas) > len(limitadas):
        log.info("Limitando a %d vagas para proteger a cota da LLM", config["max_vagas"])

    return [cortar_descricao(v, config["max_chars_descricao"]) for v in limitadas]
