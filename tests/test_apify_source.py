"""Testes do adapter da Apify (fonte primária).

O objetivo é provar a normalização: qualquer que seja o formato do actor,
o que sai daqui é sempre o modelo unico `Vaga` com os 7 campos.
"""
import json
from pathlib import Path

import pytest
import responses

from sources.apify_source import URL_APIFY, FonteApify
from sources.base import CotaEsgotada, FalhaTecnica

ACTOR = "bebity~linkedin-jobs-scraper"
URL = URL_APIFY.format(actor_id=ACTOR)
PAYLOAD = json.loads(Path(__file__).parent.joinpath("fixtures/apify.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    monkeypatch.setattr("core.http.time.sleep", lambda _: None)


def fonte(**ajustes):
    parametros = {"token": "token-apify", "actor_id": ACTOR, "input_extra": {}}
    parametros.update(ajustes)
    return FonteApify(**parametros)


@responses.activate
def test_normaliza_o_payload_do_actor_para_o_modelo_unico():
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    vagas = fonte().buscar("Desenvolvedor Backend", "Brazil", 10)

    assert len(vagas) == 2
    primeira = vagas[0]
    assert primeira.job_id == "3901234567"
    assert primeira.title == "Pessoa Desenvolvedora Backend Sênior"
    assert primeira.company == "ACME Digital"
    assert primeira.location == "São Paulo, Brazil (Remote)"
    assert "performance" in primeira.description
    assert primeira.url == "https://www.linkedin.com/jobs/view/3901234567"
    assert primeira.source == "apify"


@responses.activate
def test_aceita_nomes_alternativos_de_campo():
    """Cada actor da Apify nomeia os campos do seu jeito."""
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    segunda = fonte().buscar("Backend", "Brazil", 10)[1]

    assert segunda.job_id == "3907654321"
    assert segunda.title == "Desenvolvedor Fullstack Python"
    assert segunda.company == "Globex"
    assert segunda.location == "Remote - LATAM"
    assert "Django" in segunda.description
    assert segunda.url == "https://www.linkedin.com/jobs/view/3907654321"


@responses.activate
def test_item_sem_nenhum_campo_conhecido_nao_quebra_a_normalizacao():
    responses.add(responses.POST, URL, json=[{"algo": "inesperado"}], status=200)

    vagas = fonte().buscar("Backend", "Brazil", 10)

    assert len(vagas) == 1
    assert vagas[0].title == ""
    assert vagas[0].source == "apify"


@responses.activate
def test_envia_o_token_e_os_parametros_de_busca():
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    fonte().buscar("Desenvolvedor Backend", "Brazil", 25)

    requisicao = responses.calls[0].request
    corpo = json.loads(requisicao.body)
    assert "token=token-apify" in requisicao.url
    assert corpo["title"] == "Desenvolvedor Backend"
    assert corpo["location"] == "Brazil"
    assert corpo["rows"] == 25


@responses.activate
def test_input_extra_do_config_e_repassado_ao_actor():
    """Permite ajustar filtros do actor sem tocar no codigo."""
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    fonte(input_extra={"experienceLevel": "senior", "publishedAt": "r604800"}).buscar(
        "Backend", "Brazil", 10)

    corpo = json.loads(responses.calls[0].request.body)
    assert corpo["experienceLevel"] == "senior"
    assert corpo["publishedAt"] == "r604800"


@responses.activate
def test_input_extra_pode_sobrescrever_os_padroes():
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    fonte(input_extra={"rows": 99}).buscar("Backend", "Brazil", 10)

    assert json.loads(responses.calls[0].request.body)["rows"] == 99


@responses.activate
def test_usa_o_actor_configurado_na_url():
    """Actors da Apify mudam de dono e de nome; o id fica no config."""
    outro = "aligned_safe~linkedin-jobs-scraper-2026"
    responses.add(responses.POST, URL_APIFY.format(actor_id=outro), json=PAYLOAD, status=200)

    fonte(actor_id=outro).buscar("Backend", "Brazil", 10)

    assert outro.replace("~", "%7E") in responses.calls[0].request.url or \
        outro in responses.calls[0].request.url


@responses.activate
def test_cota_estourada_levanta_cota_esgotada():
    responses.add(responses.POST, URL, json={"error": "no credits"}, status=402)

    with pytest.raises(CotaEsgotada):
        fonte().buscar("Backend", "Brazil", 10)


@responses.activate
def test_erro_do_servidor_levanta_falha_tecnica():
    responses.add(responses.POST, URL, json={"error": "boom"}, status=500)
    responses.add(responses.POST, URL, json={"error": "boom"}, status=500)

    with pytest.raises(FalhaTecnica):
        fonte().buscar("Backend", "Brazil", 10)


@responses.activate
def test_timeout_tenta_de_novo_antes_de_desistir():
    """O retry com backoff vive no core.http e vale para todas as fontes."""
    import requests
    responses.add(responses.POST, URL, body=requests.exceptions.ReadTimeout())
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    vagas = fonte().buscar("Backend", "Brazil", 10)

    assert len(vagas) == 2
    assert len(responses.calls) == 2


@responses.activate
def test_resposta_em_formato_inesperado_levanta_falha_tecnica():
    responses.add(responses.POST, URL, json={"nao": "e uma lista"}, status=200)

    with pytest.raises(FalhaTecnica):
        fonte().buscar("Backend", "Brazil", 10)


def test_sem_token_a_fonte_fica_indisponivel():
    assert fonte(token="").disponivel() is False
    assert fonte(token=None).disponivel() is False


def test_com_token_a_fonte_fica_disponivel():
    assert fonte().disponivel() is True


def test_a_fonte_se_identifica_pelo_nome():
    assert fonte().nome == "apify"


# --- input_map: cada actor nomeia os campos de entrada do seu jeito ---
# Descoberto na pratica: o actor configurado virou pago, e o gratuito que o
# substituiu espera keyword/results_wanted em vez de title/rows.


@responses.activate
def test_input_map_renomeia_os_campos_de_entrada():
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    fonte(input_map={"keywords": "keyword", "limite": "results_wanted"}).buscar(
        "Desenvolvedor Backend", "Brazil", 25)

    corpo = json.loads(responses.calls[0].request.body)
    assert corpo["keyword"] == "Desenvolvedor Backend"
    assert corpo["results_wanted"] == 25
    assert corpo["location"] == "Brazil", "o que nao foi mapeado mantem o nome padrao"
    assert "title" not in corpo and "rows" not in corpo


@responses.activate
def test_sem_input_map_os_nomes_padrao_continuam_valendo():
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    fonte(input_map=None).buscar("Backend", "Brazil", 10)

    corpo = json.loads(responses.calls[0].request.body)
    assert corpo["title"] == "Backend"
    assert corpo["rows"] == 10


@responses.activate
def test_input_map_e_input_extra_convivem():
    responses.add(responses.POST, URL, json=PAYLOAD, status=200)

    fonte(input_map={"keywords": "keyword"},
          input_extra={"posted_date": "7d"}).buscar("Backend", "Brazil", 10)

    corpo = json.loads(responses.calls[0].request.body)
    assert corpo["keyword"] == "Backend"
    assert corpo["posted_date"] == "7d"


@responses.activate
def test_link_da_api_guest_do_linkedin_vira_pagina_navegavel():
    """Formato real devolvido pelo actor gratuito em producao.

    O `jobs-guest/jobs/api/jobPosting/<id>` responde 200 mas com um fragmento
    de HTML sem <!DOCTYPE> — a vaga abria toda quebrada no celular.
    """
    responses.add(responses.POST, URL, status=200, json=[{
        "jobId": "4460612861",
        "title": "Analista de Web Design",
        "company": "Rede Drops",
        "location": "Florianopolis, Brazil",
        "descriptionText": "Backend e PHP.",
        "jobUrl": "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4460612861",
    }])

    vaga = fonte().buscar("Backend", "Brazil", 10)[0]

    assert vaga.url == "https://www.linkedin.com/jobs/view/4460612861"
    assert vaga.job_id == "4460612861"
