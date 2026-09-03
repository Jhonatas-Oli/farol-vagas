"""Testes dos clientes de LLM (Groq primário, Gemini fallback).

Nenhum teste toca a rede: `responses` intercepta as chamadas HTTP.
"""
import pytest
import responses

from llm.gemini_client import URL_BASE_GEMINI, ClienteGemini
from llm.groq_client import URL_GROQ, ClienteGroq
from sources.base import CotaEsgotada, FalhaTecnica

URL_GEMINI = URL_BASE_GEMINI.format(modelo="gemini-2.5-flash") + ":generateContent"


def resposta_groq(texto):
    return {"choices": [{"message": {"role": "assistant", "content": texto}}]}


def resposta_gemini(texto):
    return {"candidates": [{"content": {"parts": [{"text": texto}]}}]}


# --- Groq ---


@responses.activate
def test_groq_devolve_o_conteudo_da_resposta():
    responses.add(responses.POST, URL_GROQ, json=resposta_groq('{"score": 90}'), status=200)

    conteudo = ClienteGroq(api_key="chave", modelo="llama-3.3-70b-versatile").completar("oi")

    assert conteudo == '{"score": 90}'


@responses.activate
def test_groq_envia_autenticacao_modelo_e_prompt():
    responses.add(responses.POST, URL_GROQ, json=resposta_groq("ok"), status=200)

    ClienteGroq(api_key="chave-secreta", modelo="llama-3.3-70b-versatile").completar("meu prompt")

    requisicao = responses.calls[0].request
    corpo = responses.calls[0].request.body.decode()
    assert requisicao.headers["Authorization"] == "Bearer chave-secreta"
    assert "llama-3.3-70b-versatile" in corpo
    assert "meu prompt" in corpo


@responses.activate
def test_groq_pede_json_estruturado_quando_solicitado():
    """Reduz a chance de vir cercado em markdown na etapa de scoring."""
    responses.add(responses.POST, URL_GROQ, json=resposta_groq("{}"), status=200)

    ClienteGroq(api_key="c", modelo="m").completar("p", json_mode=True)

    assert "json_object" in responses.calls[0].request.body.decode()


@responses.activate
def test_groq_nao_pede_json_na_geracao_de_carta():
    responses.add(responses.POST, URL_GROQ, json=resposta_groq("texto"), status=200)

    ClienteGroq(api_key="c", modelo="m").completar("p", json_mode=False)

    assert "json_object" not in responses.calls[0].request.body.decode()


@responses.activate
def test_groq_com_rate_limit_levanta_cota_esgotada():
    responses.add(responses.POST, URL_GROQ, json={"error": "rate limit"}, status=429)

    with pytest.raises(CotaEsgotada):
        ClienteGroq(api_key="c", modelo="m").completar("p")


@responses.activate
def test_groq_sem_choices_levanta_falha_tecnica():
    responses.add(responses.POST, URL_GROQ, json={"choices": []}, status=200)

    with pytest.raises(FalhaTecnica):
        ClienteGroq(api_key="c", modelo="m").completar("p")


def test_groq_sem_chave_fica_indisponivel():
    assert ClienteGroq(api_key="", modelo="m").disponivel() is False
    assert ClienteGroq(api_key=None, modelo="m").disponivel() is False


def test_groq_com_chave_fica_disponivel():
    assert ClienteGroq(api_key="c", modelo="m").disponivel() is True


def test_groq_se_identifica_pelo_nome():
    assert ClienteGroq(api_key="c", modelo="m").nome == "groq"


# --- Gemini ---


@responses.activate
def test_gemini_devolve_o_texto_da_resposta():
    responses.add(responses.POST, URL_GEMINI, json=resposta_gemini("carta gerada"), status=200)

    conteudo = ClienteGemini(api_key="chave", modelo="gemini-2.5-flash").completar("oi")

    assert conteudo == "carta gerada"


@responses.activate
def test_gemini_envia_a_chave_no_header_e_o_prompt_no_corpo():
    responses.add(responses.POST, URL_GEMINI, json=resposta_gemini("ok"), status=200)

    ClienteGemini(api_key="chave-google", modelo="gemini-2.5-flash").completar("meu prompt")

    requisicao = responses.calls[0].request
    assert requisicao.headers["x-goog-api-key"] == "chave-google"
    assert "meu prompt" in requisicao.body.decode()


@responses.activate
def test_gemini_pede_resposta_json_quando_solicitado():
    responses.add(responses.POST, URL_GEMINI, json=resposta_gemini("{}"), status=200)

    ClienteGemini(api_key="c", modelo="gemini-2.5-flash").completar("p", json_mode=True)

    assert "application/json" in responses.calls[0].request.body.decode()


@responses.activate
def test_gemini_junta_multiplas_partes_da_resposta():
    """A API pode fatiar o texto em varias parts."""
    responses.add(responses.POST, URL_GEMINI, status=200, json={
        "candidates": [{"content": {"parts": [{"text": "parte 1 "}, {"text": "parte 2"}]}}]
    })

    conteudo = ClienteGemini(api_key="c", modelo="gemini-2.5-flash").completar("p")

    assert conteudo == "parte 1 parte 2"


@responses.activate
def test_gemini_com_cota_estourada_levanta_cota_esgotada():
    responses.add(responses.POST, URL_GEMINI, json={"error": "quota"}, status=429)

    with pytest.raises(CotaEsgotada):
        ClienteGemini(api_key="c", modelo="gemini-2.5-flash").completar("p")


@responses.activate
def test_gemini_sem_candidates_levanta_falha_tecnica():
    """Acontece quando o filtro de seguranca bloqueia a resposta."""
    responses.add(responses.POST, URL_GEMINI, json={"candidates": []}, status=200)

    with pytest.raises(FalhaTecnica):
        ClienteGemini(api_key="c", modelo="gemini-2.5-flash").completar("p")


def test_gemini_sem_chave_fica_indisponivel():
    assert ClienteGemini(api_key="", modelo="gemini-2.5-flash").disponivel() is False


def test_gemini_se_identifica_pelo_nome():
    assert ClienteGemini(api_key="c", modelo="m").nome == "gemini"


@responses.activate
def test_gemini_usa_o_modelo_configurado_na_url():
    url = URL_BASE_GEMINI.format(modelo="gemini-2.5-flash-lite") + ":generateContent"
    responses.add(responses.POST, url, json=resposta_gemini("ok"), status=200)

    ClienteGemini(api_key="c", modelo="gemini-2.5-flash-lite").completar("p")

    assert "gemini-2.5-flash-lite" in responses.calls[0].request.url
