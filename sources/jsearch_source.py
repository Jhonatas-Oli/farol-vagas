"""Fonte secundária: JSearch, via RapidAPI.

Agrega vagas de LinkedIn, Indeed, Glassdoor e outros. Entra quando a Apify
falha ou fica sem crédito. O plano gratuito do RapidAPI é pequeno (~200
requisições/mês), então o orquestrador só chega aqui quando precisa.
"""
import logging

from core.http import requisitar
from sources.base import FalhaTecnica, FonteDeVagas, Vaga

log = logging.getLogger(__name__)

HOST_JSEARCH = "jsearch.p.rapidapi.com"
# O endpoint /search foi descontinuado (devolve 404 "Endpoint does not
# exist"). A API atual e o /search-v2, que responde em data.jobs e pagina
# por cursor em vez de num_pages.
URL_JSEARCH = f"https://{HOST_JSEARCH}/search-v2"


class FonteJSearch(FonteDeVagas):
    nome = "jsearch"

    def __init__(self, api_key: str | None, date_posted: str = "week", num_pages: int = 1,
                 timeout: float = 30, tentativas: int = 2, backoff: float = 2.0):
        self.api_key = api_key
        self.date_posted = date_posted
        self.num_pages = num_pages
        self.timeout = timeout
        self.tentativas = tentativas
        self.backoff = backoff

    def disponivel(self) -> bool:
        return bool(self.api_key)

    def buscar(self, keywords: str, location: str, limite: int) -> list[Vaga]:
        # O JSearch tem um campo de busca único, no formato "cargo in local".
        consulta = f"{keywords} in {location}" if location else keywords

        resposta = requisitar(
            "GET",
            URL_JSEARCH,
            headers={"X-RapidAPI-Key": self.api_key, "X-RapidAPI-Host": HOST_JSEARCH},
            params={
                "query": consulta,
                "page": 1,
                "num_pages": self.num_pages,
                "date_posted": self.date_posted,
            },
            timeout=self.timeout,
            tentativas=self.tentativas,
            backoff=self.backoff,
        )

        try:
            dados = resposta.json()["data"]
            itens = dados["jobs"]
        except (KeyError, TypeError, ValueError) as erro:
            raise FalhaTecnica(f"JSearch devolveu resposta inesperada: {erro}") from erro

        if not isinstance(itens, list):
            raise FalhaTecnica("JSearch devolveu 'jobs' em formato inesperado")

        log.info("JSearch devolveu %d itens brutos", len(itens))
        return [self._normalizar(item) for item in itens[:limite] if isinstance(item, dict)]

    def _normalizar(self, item: dict) -> Vaga:
        return Vaga.criar(
            job_id=item.get("job_id"),
            title=item.get("job_title"),
            company=item.get("employer_name"),
            location=self._montar_local(item),
            description=item.get("job_description"),
            url=item.get("job_apply_link") or item.get("job_google_link"),
            source=self.nome,
        )

    @staticmethod
    def _montar_local(item: dict) -> str:
        """Junta cidade/país e marca vagas remotas.

        O flag de remoto importa: o perfil prioriza trabalho remoto, e a LLM
        usa essa informação para pontuar a aderência.
        """
        partes = [item.get("job_city"), item.get("job_state"), item.get("job_country")]
        local = ", ".join(parte for parte in partes if parte)

        if item.get("job_is_remote"):
            return f"{local} (Remoto)" if local else "Remoto"
        return local
