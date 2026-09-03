"""Testes do modelo de vaga e do contrato comum das fontes."""
import pytest

from sources.base import CotaEsgotada, FalhaTecnica, FonteDeVagas, Vaga


def test_vaga_expoe_os_sete_campos_do_modelo_unico():
    vaga = Vaga(
        job_id="123",
        title="Desenvolvedor Backend",
        company="ACME",
        location="Remoto",
        description="Descrição da vaga",
        url="https://exemplo.com/vaga/123",
        source="apify",
    )

    assert vaga.job_id == "123"
    assert vaga.title == "Desenvolvedor Backend"
    assert vaga.company == "ACME"
    assert vaga.location == "Remoto"
    assert vaga.description == "Descrição da vaga"
    assert vaga.url == "https://exemplo.com/vaga/123"
    assert vaga.source == "apify"


def test_vaga_e_imutavel():
    vaga = Vaga("1", "t", "c", "l", "d", "u", "s")

    with pytest.raises(Exception):
        vaga.title = "outro"


def test_criar_converte_none_em_string_vazia():
    """Campo ausente na API não pode virar None e explodir no formatador do Telegram."""
    vaga = Vaga.criar(job_id=None, title="Dev", company=None,
                      location=None, description=None, url=None, source="jsearch")

    assert vaga.job_id == ""
    assert vaga.company == ""
    assert vaga.location == ""
    assert vaga.description == ""
    assert vaga.url == ""
    assert vaga.title == "Dev"


def test_criar_converte_valores_nao_textuais_em_string():
    """Algumas APIs devolvem job_id numérico."""
    vaga = Vaga.criar(job_id=987654, title="Dev", company="ACME",
                      location="BR", description="d", url="https://x", source="apify")

    assert vaga.job_id == "987654"


def test_criar_remove_espacos_nas_bordas():
    vaga = Vaga.criar(job_id=" 1 ", title="  Dev Backend  ", company=" ACME ",
                      location=" BR ", description=" desc ", url=" https://x ", source="apify")

    assert vaga.job_id == "1"
    assert vaga.title == "Dev Backend"
    assert vaga.url == "https://x"


def test_identificador_usa_job_id_quando_existe():
    """A deduplicação precisa de uma chave estável por vaga."""
    vaga = Vaga.criar(job_id="abc", title="Dev", company="ACME",
                      location="BR", description="d", url="https://x/1", source="apify")

    assert vaga.identificador() == "abc"


def test_identificador_cai_para_url_quando_nao_ha_job_id():
    vaga = Vaga.criar(job_id="", title="Dev", company="ACME",
                      location="BR", description="d", url="https://x/1", source="jobspy")

    assert vaga.identificador() == "https://x/1"


def test_fonte_de_vagas_nao_pode_ser_instanciada_sem_implementar_buscar():
    with pytest.raises(TypeError):
        FonteDeVagas()


def test_fonte_concreta_e_disponivel_por_padrao():
    """Só quem depende de lib externa (jobspy) precisa sobrescrever disponivel()."""

    class FonteFalsa(FonteDeVagas):
        nome = "falsa"

        def buscar(self, keywords, location, limite):
            return []

    assert FonteFalsa().disponivel() is True
    assert FonteFalsa().nome == "falsa"


def test_excecoes_de_fonte_sao_distinguiveis():
    """O orquestrador trata cota e falha técnica de formas diferentes."""
    assert issubclass(CotaEsgotada, Exception)
    assert issubclass(FalhaTecnica, Exception)
    assert not issubclass(CotaEsgotada, FalhaTecnica)
    assert not issubclass(FalhaTecnica, CotaEsgotada)


def test_criar_normaliza_link_interno_do_linkedin():
    """Toda vaga passa por aqui, entao a correcao vale para as 3 fontes."""
    vaga = Vaga.criar(
        job_id="4460612861", title="Dev Backend", company="ACME", location="BR",
        description="d",
        url="https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4460612861",
        source="apify",
    )

    assert vaga.url == "https://www.linkedin.com/jobs/view/4460612861"


def test_criar_nao_altera_url_de_outras_fontes():
    vaga = Vaga.criar(job_id="1", title="Dev", company="ACME", location="BR",
                      description="d", url="https://initech.example.com/jobs/1",
                      source="jsearch")

    assert vaga.url == "https://initech.example.com/jobs/1"
