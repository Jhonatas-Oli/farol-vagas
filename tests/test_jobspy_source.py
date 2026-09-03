"""Testes do adapter do jobspy (fonte terciaria, ultimo recurso).

O jobspy fixa NUMPY==1.26.3 e nao instala em Python 3.14. Por isso o import
e preguicoso: sem a biblioteca, a fonte apenas se declara indisponivel e o
orquestrador segue para as outras — nada quebra.
"""
import pytest

from sources.base import FalhaTecnica
from sources.jobspy_source import FonteJobspy


class DataFrameFalso:
    """Imita o retorno do jobspy sem exigir pandas instalado nos testes."""

    def __init__(self, registros):
        self._registros = registros

    def to_dict(self, orient):
        assert orient == "records"
        return self._registros

    def __len__(self):
        return len(self._registros)


REGISTROS = [
    {
        "id": "li-123",
        "title": "Desenvolvedor Backend",
        "company": "ACME",
        "location": "São Paulo, BR",
        "description": "Python e Django",
        "job_url": "https://linkedin.com/jobs/view/123",
        "site": "linkedin",
    },
    {
        "id": "in-456",
        "title": "PHP Developer",
        "company": "Globex",
        "location": "Remote",
        "description": "Laravel",
        "job_url": "https://indeed.com/viewjob?jk=456",
        "site": "indeed",
    },
]


def fonte(scrape=None, **ajustes):
    parametros = {"sites": ["linkedin", "indeed"], "hours_old": 72, "pais": "brazil"}
    parametros.update(ajustes)
    instancia = FonteJobspy(**parametros)
    if scrape is not None:
        instancia._obter_scrape_jobs = lambda: scrape
    return instancia


def test_normaliza_o_dataframe_para_o_modelo_unico():
    vagas = fonte(scrape=lambda **kw: DataFrameFalso(REGISTROS)).buscar(
        "Desenvolvedor Backend", "Brazil", 10)

    assert len(vagas) == 2
    primeira = vagas[0]
    assert primeira.job_id == "li-123"
    assert primeira.title == "Desenvolvedor Backend"
    assert primeira.company == "ACME"
    assert primeira.location == "São Paulo, BR"
    assert primeira.description == "Python e Django"
    assert primeira.url == "https://linkedin.com/jobs/view/123"
    assert primeira.source == "jobspy"


def test_repassa_os_parametros_de_busca_para_a_biblioteca():
    recebidos = {}

    def scrape(**kwargs):
        recebidos.update(kwargs)
        return DataFrameFalso(REGISTROS)

    fonte(scrape=scrape).buscar("Desenvolvedor Backend", "Brazil", 25)

    assert recebidos["site_name"] == ["linkedin", "indeed"]
    assert recebidos["search_term"] == "Desenvolvedor Backend"
    assert recebidos["location"] == "Brazil"
    assert recebidos["results_wanted"] == 25
    assert recebidos["hours_old"] == 72


def test_campo_ausente_do_pandas_nao_vira_a_string_nan():
    """Celula vazia no DataFrame chega como float NaN; 'nan' no Telegram e feio."""
    registros = [{"id": "1", "title": "Dev WP", "company": float("nan"),
                  "location": None, "description": float("nan"),
                  "job_url": "https://x/1"}]

    vaga = fonte(scrape=lambda **kw: DataFrameFalso(registros)).buscar("WP", "BR", 10)[0]

    assert vaga.company == ""
    assert vaga.location == ""
    assert vaga.description == ""


def test_aceita_lista_de_dicionarios_alem_de_dataframe():
    vagas = fonte(scrape=lambda **kw: REGISTROS).buscar("Backend", "Brazil", 10)

    assert len(vagas) == 2


def test_resultado_vazio_levanta_falha_tecnica():
    """Deixa o orquestrador decidir; scraping vazio costuma ser bloqueio."""
    with pytest.raises(FalhaTecnica):
        fonte(scrape=lambda **kw: DataFrameFalso([])).buscar("Backend", "Brazil", 10)


def test_erro_da_biblioteca_vira_falha_tecnica():
    def scrape(**kwargs):
        raise RuntimeError("bloqueado pelo site")

    with pytest.raises(FalhaTecnica):
        fonte(scrape=scrape).buscar("Backend", "Brazil", 10)


def test_sem_a_biblioteca_instalada_a_fonte_fica_indisponivel(monkeypatch):
    """Cenario do Python 3.14: jobspy nao instala por causa do numpy fixado."""
    instancia = FonteJobspy(sites=["linkedin"], hours_old=72, pais="brazil")

    def falhar():
        raise ImportError("No module named 'jobspy'")

    monkeypatch.setattr(instancia, "_obter_scrape_jobs", falhar)

    assert instancia.disponivel() is False


def test_com_a_biblioteca_disponivel_a_fonte_fica_disponivel():
    assert fonte(scrape=lambda **kw: DataFrameFalso(REGISTROS)).disponivel() is True


def test_buscar_sem_a_biblioteca_levanta_falha_tecnica(monkeypatch):
    instancia = FonteJobspy(sites=["linkedin"], hours_old=72, pais="brazil")

    def falhar():
        raise ImportError("No module named 'jobspy'")

    monkeypatch.setattr(instancia, "_obter_scrape_jobs", falhar)

    with pytest.raises(FalhaTecnica):
        instancia.buscar("Backend", "Brazil", 10)


def test_a_fonte_se_identifica_pelo_nome():
    assert FonteJobspy(sites=[], hours_old=72, pais="brazil").nome == "jobspy"


# --- Formatos de URL reais observados numa coleta ao vivo (Python 3.12) ---


def test_url_do_indeed_ja_e_navegavel_e_passa_intacta():
    """Confirmado ao vivo: o jobspy devolve br.indeed.com/viewjob?jk=<id>,
    que abre normalmente. Nao existe um equivalente ao 'jobs-guest' quebrado
    do LinkedIn — por isso o Indeed nao precisa de normalizacao."""
    registros = [{"id": "in-1", "title": "Analista de Infraestrutura",
                  "company": "BatchData", "location": "Brazil",
                  "description": "Backend", "site": "indeed",
                  "job_url": "https://br.indeed.com/viewjob?jk=aea2ebc6e2974eb7"}]

    vaga = fonte(scrape=lambda **kw: DataFrameFalso(registros)).buscar("api", "BR", 10)[0]

    assert vaga.url == "https://br.indeed.com/viewjob?jk=aea2ebc6e2974eb7"


def test_url_do_linkedin_via_jobspy_ja_vem_no_formato_navegavel():
    """Diferente do actor da Apify, o jobspy nao usa o endpoint jobs-guest."""
    registros = [{"id": "li-1", "title": "SEO Automation Engineer",
                  "company": "Search Atlas", "location": "Brazil",
                  "description": "SEO", "site": "linkedin",
                  "job_url": "https://www.linkedin.com/jobs/view/4459854227"}]

    vaga = fonte(scrape=lambda **kw: DataFrameFalso(registros)).buscar("api", "BR", 10)[0]

    assert vaga.url == "https://www.linkedin.com/jobs/view/4459854227"
