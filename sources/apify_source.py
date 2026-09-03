"""Fonte primária: Apify.

Chama um actor de scraping de vagas do LinkedIn pela API HTTP e recebe os
resultados de forma síncrona. O id do actor e os filtros extras vêm do
`config.yaml`, nunca hardcoded: actors da Apify mudam de nome, de dono e de
formato de saída com frequência.
"""
import logging

from core.http import requisitar
from sources.base import FalhaTecnica, FonteDeVagas, Vaga

log = logging.getLogger(__name__)

URL_APIFY = "https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items"

# Cada actor nomeia os campos do seu jeito; tentamos os nomes mais comuns
# em ordem de preferência. Sem isso, trocar de actor quebraria a fonte.
CAMPOS = {
    "job_id": ("id", "jobId", "job_id", "jobPostingId"),
    "title": ("title", "positionName", "jobTitle"),
    "company": ("companyName", "company", "employer", "companyTitle"),
    "location": ("location", "jobLocation", "formattedLocation", "place"),
    "description": ("description", "descriptionText", "jobDescription", "descriptionHtml"),
    "url": ("jobUrl", "url", "link", "applyUrl", "jobPostingUrl"),
}


# Nomes dos campos de ENTRADA do actor. Tambem variam de actor para actor:
# o `bebity` espera title/rows, o `shahidirfan` espera keyword/results_wanted.
# Deixar isso no config evita ter que mexer no codigo quando um actor vira
# pago e precisa ser trocado.
INPUT_PADRAO = {"keywords": "title", "location": "location", "limite": "rows"}


def _primeiro_valor(item: dict, chaves: tuple[str, ...]):
    """Devolve o primeiro campo presente e não vazio entre as chaves aceitas."""
    for chave in chaves:
        valor = item.get(chave)
        if valor:
            return valor
    return ""


class FonteApify(FonteDeVagas):
    nome = "apify"

    def __init__(self, token: str | None, actor_id: str, input_extra: dict | None = None,
                 input_map: dict | None = None,
                 timeout: float = 120, tentativas: int = 2, backoff: float = 2.0):
        self.token = token
        self.actor_id = actor_id
        # Filtros específicos do actor (nível de experiência, janela de datas...).
        self.input_extra = input_extra or {}
        # Renomeia os campos de entrada conforme o actor escolhido.
        self.input_map = {**INPUT_PADRAO, **(input_map or {})}
        self.timeout = timeout
        self.tentativas = tentativas
        self.backoff = backoff

    def disponivel(self) -> bool:
        return bool(self.token)

    def buscar(self, keywords: str, location: str, limite: int) -> list[Vaga]:
        # Os padrões vêm primeiro para que `input_extra` possa sobrescrevê-los.
        corpo = {
            self.input_map["keywords"]: keywords,
            self.input_map["location"]: location,
            self.input_map["limite"]: limite,
        }
        corpo.update(self.input_extra)

        resposta = requisitar(
            "POST",
            URL_APIFY.format(actor_id=self.actor_id),
            params={"token": self.token},
            json=corpo,
            timeout=self.timeout,
            tentativas=self.tentativas,
            backoff=self.backoff,
        )

        try:
            itens = resposta.json()
        except ValueError as erro:
            raise FalhaTecnica(f"Apify devolveu resposta ilegível: {erro}") from erro

        if not isinstance(itens, list):
            raise FalhaTecnica(f"Apify devolveu formato inesperado: {type(itens).__name__}")

        log.info("Apify devolveu %d itens brutos", len(itens))
        return [self._normalizar(item) for item in itens if isinstance(item, dict)]

    def _normalizar(self, item: dict) -> Vaga:
        return Vaga.criar(
            job_id=_primeiro_valor(item, CAMPOS["job_id"]),
            title=_primeiro_valor(item, CAMPOS["title"]),
            company=_primeiro_valor(item, CAMPOS["company"]),
            location=_primeiro_valor(item, CAMPOS["location"]),
            description=_primeiro_valor(item, CAMPOS["description"]),
            url=_primeiro_valor(item, CAMPOS["url"]),
            source=self.nome,
        )
