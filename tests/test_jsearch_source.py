"""Testes do adapter do JSearch (fonte secundaria, via RapidAPI)."""
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from sources.base import CotaEsgotada, FalhaTecnica
from sources.jsearch_source import HOST_JSEARCH, URL_JSEARCH, FonteJSearch

PAYLOAD = json.loads(
    Path(__file__).parent.joinpath("fixtures/jsearch.json").read_text(encoding="utf-8")
)


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    monkeypatch.setattr("core.http.time.sleep", lambda _: None)


def fonte(**ajustes):
    parametros = {"api_key": "chave-rapidapi", "date_posted": "week", "num_pages": 1}
    parametros.update(ajustes)
    return FonteJSearch(**parametros)


def parametros_enviados():
    return parse_qs(urlparse(responses.calls[0].request.url).query)


@responses.activate
def test_normaliza_o_payload_para_o_modelo_unico():
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    vagas = fonte().buscar("Desenvolvedor Backend", "Brazil", 10)

    assert len(vagas) == 2
    primeira = vagas[0]
    assert primeira.job_id == "js-0001"
    assert primeira.title == "Desenvolvedor Backend Python"
    assert primeira.company == "Initech"
    assert "Rio de Janeiro" in primeira.location
    assert "Python" in primeira.description
    assert primeira.url == "https://initech.example.com/jobs/1"
    assert primeira.source == "jsearch"


@responses.activate
def test_vaga_remota_e_sinalizada_no_local():
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    primeira = fonte().buscar("Backend", "Brazil", 10)[0]

    assert "emoto" in primeira.location, "job_is_remote deve aparecer no local"


@responses.activate
def test_vaga_sem_cidade_nao_quebra_a_normalizacao():
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    segunda = fonte().buscar("Backend", "Brazil", 10)[1]

    assert segunda.job_id == "js-0002"
    assert isinstance(segunda.location, str)


@responses.activate
def test_envia_a_chave_e_o_host_do_rapidapi():
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    fonte().buscar("Backend", "Brazil", 10)

    cabecalhos = responses.calls[0].request.headers
    assert cabecalhos["X-RapidAPI-Key"] == "chave-rapidapi"
    assert cabecalhos["X-RapidAPI-Host"] == HOST_JSEARCH


@responses.activate
def test_combina_keyword_e_location_na_consulta():
    """O JSearch usa um campo de busca unico, no formato 'cargo in local'."""
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    fonte().buscar("Desenvolvedor Backend", "Brazil", 10)

    consulta = parametros_enviados()["query"][0]
    assert "Desenvolvedor Backend" in consulta
    assert "Brazil" in consulta


@responses.activate
def test_busca_sem_location_nao_adiciona_o_in_vazio():
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    fonte().buscar("Desenvolvedor Backend", "", 10)

    assert parametros_enviados()["query"][0].strip() == "Desenvolvedor Backend"


@responses.activate
def test_repassa_date_posted_e_num_pages_do_config():
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    fonte(date_posted="today", num_pages=2).buscar("Backend", "Brazil", 10)

    enviados = parametros_enviados()
    assert enviados["date_posted"] == ["today"]
    assert enviados["num_pages"] == ["2"]


@responses.activate
def test_respeita_o_limite_de_vagas_pedido():
    responses.add(responses.GET, URL_JSEARCH, json=PAYLOAD, status=200)

    vagas = fonte().buscar("Backend", "Brazil", 1)

    assert len(vagas) == 1


@responses.activate
def test_limite_de_requisicoes_levanta_cota_esgotada():
    responses.add(responses.GET, URL_JSEARCH, json={"message": "quota"}, status=429)

    with pytest.raises(CotaEsgotada):
        fonte().buscar("Backend", "Brazil", 10)


@responses.activate
def test_assinatura_do_rapidapi_expirada_levanta_cota_esgotada():
    """RapidAPI devolve 403 quando o plano gratuito acaba."""
    responses.add(responses.GET, URL_JSEARCH,
                  json={"message": "You are not subscribed to this API."}, status=403)

    with pytest.raises(CotaEsgotada):
        fonte().buscar("Backend", "Brazil", 10)


@responses.activate
def test_erro_do_servidor_levanta_falha_tecnica():
    responses.add(responses.GET, URL_JSEARCH, json={"erro": "boom"}, status=502)
    responses.add(responses.GET, URL_JSEARCH, json={"erro": "boom"}, status=502)

    with pytest.raises(FalhaTecnica):
        fonte().buscar("Backend", "Brazil", 10)


@responses.activate
def test_resposta_sem_a_chave_data_levanta_falha_tecnica():
    responses.add(responses.GET, URL_JSEARCH, json={"status": "OK"}, status=200)

    with pytest.raises(FalhaTecnica):
        fonte().buscar("Backend", "Brazil", 10)


def test_sem_chave_a_fonte_fica_indisponivel():
    assert fonte(api_key="").disponivel() is False


def test_a_fonte_se_identifica_pelo_nome():
    assert fonte().nome == "jsearch"


# --- O endpoint /search foi descontinuado; a API atual e /search-v2 ---


def test_usa_o_endpoint_search_v2():
    """O /search antigo devolve 404 'Endpoint does not exist' desde 2026."""
    assert URL_JSEARCH.endswith("/search-v2")


@responses.activate
def test_resposta_com_data_como_lista_do_formato_antigo_levanta_falha_tecnica():
    """Formato v1 (data = lista) nao existe mais; nao deve ser aceito calado."""
    responses.add(responses.GET, URL_JSEARCH, json={"data": [{"job_id": "x"}]}, status=200)

    with pytest.raises(FalhaTecnica):
        fonte().buscar("Backend", "Brazil", 10)


@responses.activate
def test_resposta_sem_a_chave_jobs_levanta_falha_tecnica():
    responses.add(responses.GET, URL_JSEARCH, json={"data": {"cursor": None}}, status=200)

    with pytest.raises(FalhaTecnica):
        fonte().buscar("Backend", "Brazil", 10)
