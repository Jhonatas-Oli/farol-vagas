"""Testes da normalizacao de URL de vaga.

Bug encontrado em producao: o actor da Apify devolve o link no formato
`linkedin.com/jobs-guest/jobs/api/jobPosting/<id>`, que e um endpoint
interno da API guest. Ele responde 200, mas com um FRAGMENTO de HTML solto
(sem <!DOCTYPE>, sem CSS) — abrir no celular mostra a pagina toda quebrada.

A pagina navegavel de verdade e `linkedin.com/jobs/view/<id>`.
"""
from sources.urls import normalizar_url_de_vaga


def test_converte_link_da_api_guest_para_a_pagina_navegavel():
    guest = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4460612861"

    assert normalizar_url_de_vaga(guest) == \
        "https://www.linkedin.com/jobs/view/4460612861"


def test_descarta_parametros_de_rastreamento_do_link_guest():
    guest = ("https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/"
             "4460612861?refId=abc123&trackingId=xyz")

    assert normalizar_url_de_vaga(guest) == \
        "https://www.linkedin.com/jobs/view/4460612861"


def test_preserva_o_subdominio_do_pais():
    guest = "https://br.linkedin.com/jobs-guest/jobs/api/jobPosting/4460612861"

    assert normalizar_url_de_vaga(guest) == \
        "https://br.linkedin.com/jobs/view/4460612861"


def test_aceita_barra_no_fim():
    guest = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4460612861/"

    assert normalizar_url_de_vaga(guest) == \
        "https://www.linkedin.com/jobs/view/4460612861"


def test_url_ja_navegavel_nao_e_alterada():
    boa = "https://www.linkedin.com/jobs/view/4460612861"

    assert normalizar_url_de_vaga(boa) == boa


def test_url_navegavel_com_slug_nao_e_alterada():
    """O LinkedIn tambem usa /jobs/view/titulo-da-vaga-at-empresa-<id>."""
    boa = "https://www.linkedin.com/jobs/view/backend-developer-at-acme-4460612861"

    assert normalizar_url_de_vaga(boa) == boa


def test_url_de_outro_site_nao_e_alterada():
    """JSearch e jobspy trazem Indeed, Glassdoor e sites proprios."""
    for url in ["https://initech.example.com/jobs/1",
                "https://br.indeed.com/viewjob?jk=456",
                "https://www.glassdoor.com/job-listing/dev-123"]:
        assert normalizar_url_de_vaga(url) == url


def test_url_vazia_continua_vazia():
    assert normalizar_url_de_vaga("") == ""


def test_url_none_vira_string_vazia():
    assert normalizar_url_de_vaga(None) == ""


def test_link_guest_sem_id_nao_quebra():
    """Payload malformado nao pode levantar excecao no meio do pipeline."""
    guest = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/"

    assert normalizar_url_de_vaga(guest) == guest


def test_id_nao_numerico_e_ignorado():
    guest = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/abc"

    assert normalizar_url_de_vaga(guest) == guest


def test_dominio_parecido_nao_e_confundido():
    """Nao mexer em host que apenas contem 'linkedin' no nome."""
    url = "https://naolinkedin.com.br/jobs-guest/jobs/api/jobPosting/123"

    assert normalizar_url_de_vaga(url) == url


def test_link_do_indeed_observado_ao_vivo_passa_intacto():
    """Formato real coletado pelo jobspy; abre normalmente no navegador."""
    url = "https://br.indeed.com/viewjob?jk=ce6e7f2a79fc4a4c"

    assert normalizar_url_de_vaga(url) == url
