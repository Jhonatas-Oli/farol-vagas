"""Fonte terciária: python-jobspy (último recurso).

Faz scraping direto dos sites de vaga, sem chave de API. É a rede de
segurança para quando Apify e JSearch estourarem cota — e é o último da fila
justamente por raspar direto, o que é mais sensível frente aos termos de uso
das plataformas.

O import é **preguiçoso** de propósito: o jobspy fixa `NUMPY==1.26.3`, que
não tem wheel para Python 3.14. Sem a biblioteca, a fonte se declara
indisponível e o orquestrador segue para as outras sem quebrar nada.
"""
import logging

from sources.base import FalhaTecnica, FonteDeVagas, Vaga

log = logging.getLogger(__name__)


def _limpar(valor):
    """Converte célula de DataFrame em texto.

    Pandas usa NaN (um float) para célula vazia; sem este tratamento a
    string "nan" apareceria no nome da empresa dentro do Telegram.
    """
    if valor is None:
        return ""
    if isinstance(valor, float) and valor != valor:  # NaN nunca é igual a si mesmo
        return ""
    return valor


class FonteJobspy(FonteDeVagas):
    nome = "jobspy"

    def __init__(self, sites: list[str], hours_old: int = 72, pais: str = "brazil"):
        self.sites = sites
        self.hours_old = hours_old
        self.pais = pais

    def _obter_scrape_jobs(self):
        """Importa a função do jobspy só quando é realmente necessária."""
        from jobspy import scrape_jobs

        return scrape_jobs

    def disponivel(self) -> bool:
        try:
            self._obter_scrape_jobs()
            return True
        except Exception as erro:
            log.info("jobspy indisponível neste ambiente (%s)", erro)
            return False

    def buscar(self, keywords: str, location: str, limite: int) -> list[Vaga]:
        try:
            scrape_jobs = self._obter_scrape_jobs()
        except Exception as erro:
            raise FalhaTecnica(f"jobspy não está instalado: {erro}") from erro

        try:
            resultado = scrape_jobs(
                site_name=self.sites,
                search_term=keywords,
                location=location,
                results_wanted=limite,
                hours_old=self.hours_old,
                country_indeed=self.pais,
            )
        except Exception as erro:
            # Scraping direto falha por muitos motivos (bloqueio, captcha, layout).
            raise FalhaTecnica(f"jobspy falhou na coleta: {erro}") from erro

        registros = resultado.to_dict("records") if hasattr(resultado, "to_dict") else resultado

        if not registros:
            raise FalhaTecnica("jobspy não retornou nenhuma vaga (possível bloqueio)")

        log.info("jobspy devolveu %d itens brutos", len(registros))
        return [self._normalizar(registro) for registro in registros]

    def _normalizar(self, registro: dict) -> Vaga:
        return Vaga.criar(
            job_id=_limpar(registro.get("id")),
            title=_limpar(registro.get("title")),
            company=_limpar(registro.get("company")),
            location=_limpar(registro.get("location")),
            description=_limpar(registro.get("description")),
            url=_limpar(registro.get("job_url")),
            source=self.nome,
        )
