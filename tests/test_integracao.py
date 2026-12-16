"""Teste de integracao do pipeline inteiro com os componentes REAIS.

Os testes de test_pipeline.py usam dubles para isolar a logica das etapas.
Aqui e o oposto: config real, adapters reais, clientes de LLM reais e
formatador real — so o HTTP e interceptado. E o que prova que a fiacao de
`main.executar()` funciona, incluindo o config.yaml versionado.
"""
import json
from pathlib import Path

import pytest
import responses

import main
from llm.groq_client import URL_GROQ
from notify.telegram import URL_BASE_TELEGRAM
from sources.apify_source import URL_APIFY
from sources.jsearch_source import URL_JSEARCH

RAIZ = Path(__file__).resolve().parent.parent
APIFY_PAYLOAD = json.loads((RAIZ / "tests/fixtures/apify.json").read_text(encoding="utf-8"))
JSEARCH_PAYLOAD = json.loads((RAIZ / "tests/fixtures/jsearch.json").read_text(encoding="utf-8"))

URL_TELEGRAM = URL_BASE_TELEGRAM.format(token="tg-token") + "/sendMessage"

# Lido do config.yaml real: assim trocar de actor (o anterior virou pago)
# nao volta a quebrar estes testes.
import yaml as _yaml
ACTOR = _yaml.safe_load(
    (RAIZ / "config.yaml").read_text(encoding="utf-8")
)["fontes"]["apify"]["actor_id"]
URL_APIFY_ACTOR = URL_APIFY.format(actor_id=ACTOR)

SCORING = {
    "score": 85,
    "pontos_fortes": ["APIs REST", "Otimizacao de consultas"],
    "requisitos_faltantes": ["Kubernetes nao confirmado"],
    "resumo_vaga": "Time de plataforma buscando dev backend senior.",
}


def groq(texto):
    return {"choices": [{"message": {"content": texto}}]}


def registrar_groq_completo():
    """Responde scoring OU carta conforme o prompt, sem contar chamadas.

    O pipeline faz 2 chamadas por vaga aprovada (score + carta); registrar
    respostas fixas obrigaria a contar tudo na mao e quebraria a cada
    mudanca no fixture.
    """

    def responder(requisicao):
        pediu_json = json.loads(requisicao.body).get("response_format") is not None
        corpo = groq(json.dumps(SCORING) if pediu_json else "Prezados, ... Fulano")
        return (200, {}, json.dumps(corpo))

    responses.add_callback(responses.POST, URL_GROQ, callback=responder,
                           content_type="application/json")


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    """Config real do projeto, com dedup isolado e credenciais de mentira."""
    monkeypatch.setattr("core.http.time.sleep", lambda _: None)
    for chave in ("APIFY_TOKEN", "JSEARCH_API_KEY", "GROQ_API_KEY",
                  "GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN"):
        monkeypatch.setenv(chave, "tg-token" if chave == "TELEGRAM_BOT_TOKEN" else "chave")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "999")

    # Usa o config.yaml versionado, mudando só o que o teste precisa isolar.
    import yaml
    config = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))
    config["candidato"] = {
        "nome": "Fulano de Tal",
        "link": "https://linkedin.com/in/fulano",
        "perfil": "- Funcao: Pessoa Desenvolvedora Backend\n- Stacks: Python, Django",
    }
    config["busca"]["keywords"] = ["Desenvolvedor Backend"]
    # Os fixtures técnicos são sintéticos; isolamos seus filtros do perfil real.
    config["filtro"]["titulos_foco"] = ["backend"]
    config["filtro"]["termos_descarte"] = ["fullstack"]
    config["dedup"]["arquivo"] = str(tmp_path / "seen.json")

    caminho = tmp_path / "config.yaml"
    caminho.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    return str(caminho)


def mensagens_enviadas():
    return [json.loads(chamada.request.body)["text"]
            for chamada in responses.calls
            if "api.telegram.org" in chamada.request.url]


@responses.activate
def test_pipeline_completo_da_apify_ate_o_telegram(ambiente):
    responses.add(responses.POST, URL_APIFY_ACTOR,
                  json=APIFY_PAYLOAD, status=200)
    responses.add(responses.POST, URL_GROQ, json=groq(json.dumps(SCORING)), status=200)
    responses.add(responses.POST, URL_GROQ,
                  json=groq("Prezados, atuei com APIs de alto volume.\n\nFulano"),
                  status=200)
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    estatisticas = main.executar(caminho_config=ambiente)

    assert estatisticas["fontes"] == ["apify"]
    assert estatisticas["encontradas"] == 2
    assert estatisticas["enviadas"] >= 1

    mensagem = mensagens_enviadas()[0]
    assert "NOVA VAGA COMPATÍVEL" in mensagem
    assert "85/100" in mensagem
    assert "ACME Digital" in mensagem
    assert "apify" in mensagem
    assert "APIs REST" in mensagem
    assert "Kubernetes" in mensagem
    assert "Prezados, atuei com APIs de alto volume" in mensagem
    assert "[Abrir e aplicar](https://www.linkedin.com/jobs/view/3901234567)" in mensagem


@responses.activate
def test_apify_sem_cota_cai_para_o_jsearch_de_ponta_a_ponta(ambiente):
    """A cascata inteira exercitada com os adapters reais."""
    responses.add(responses.POST, URL_APIFY_ACTOR,
                  json={"error": "no credits"}, status=402)
    responses.add(responses.GET, URL_JSEARCH, json=JSEARCH_PAYLOAD, status=200)
    responses.add(responses.POST, URL_GROQ, json=groq(json.dumps(SCORING)), status=200)
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    estatisticas = main.executar(caminho_config=ambiente)

    assert estatisticas["fontes"] == ["jsearch"]
    assert "Initech" in mensagens_enviadas()[0]


@responses.activate
def test_groq_sem_cota_cai_para_o_gemini_de_ponta_a_ponta(ambiente):
    from llm.gemini_client import URL_BASE_GEMINI

    responses.add(responses.POST, URL_APIFY_ACTOR,
                  json=APIFY_PAYLOAD, status=200)
    responses.add(responses.POST, URL_GROQ, json={"error": "rate limit"}, status=429)
    responses.add(responses.POST,
                  URL_BASE_GEMINI.format(modelo="gemini-2.5-flash") + ":generateContent",
                  json={"candidates": [{"content": {"parts": [{"text": json.dumps(SCORING)}]}}]},
                  status=200)
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    estatisticas = main.executar(caminho_config=ambiente)

    assert estatisticas["enviadas"] >= 1
    assert "85/100" in mensagens_enviadas()[0]


@responses.activate
def test_vaga_de_score_baixo_nao_chega_no_telegram(ambiente):
    baixo = {**SCORING, "score": 45}
    responses.add(responses.POST, URL_APIFY_ACTOR,
                  json=APIFY_PAYLOAD, status=200)
    responses.add(responses.POST, URL_GROQ, json=groq(json.dumps(baixo)), status=200)

    estatisticas = main.executar(caminho_config=ambiente)

    assert estatisticas["aprovadas"] == 0
    assert mensagens_enviadas() == []


@responses.activate
def test_segunda_execucao_no_mesmo_dia_nao_repete_as_vagas(ambiente):
    for _ in range(2):
        responses.add(responses.POST, URL_APIFY_ACTOR, json=APIFY_PAYLOAD, status=200)
    registrar_groq_completo()
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    primeira = main.executar(caminho_config=ambiente)
    enviadas_na_primeira = len(mensagens_enviadas())
    segunda = main.executar(caminho_config=ambiente)

    assert primeira["enviadas"] >= 1
    assert segunda["novas"] == 0, "todas as vagas ja estavam no historico"
    assert len(mensagens_enviadas()) == enviadas_na_primeira


@responses.activate
def test_todas_as_fontes_mortas_avisa_no_telegram(ambiente):
    responses.add(responses.POST, URL_APIFY_ACTOR,
                  json={"error": "no credits"}, status=402)
    responses.add(responses.GET, URL_JSEARCH, json={"message": "quota"}, status=429)
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    estatisticas = main.executar(caminho_config=ambiente)

    assert estatisticas["enviadas"] == 0
    alerta = mensagens_enviadas()[0]
    assert "falha na execução" in alerta
    assert "apify" in alerta and "jsearch" in alerta


@responses.activate
def test_vaga_que_exige_ingles_avancado_nao_chega_no_telegram(ambiente):
    """Fluxo completo do corte por ingles, com os componentes reais."""
    com_ingles = {**SCORING, "exige_ingles_avancado": True}
    responses.add(responses.POST, URL_APIFY_ACTOR, json=APIFY_PAYLOAD, status=200)
    responses.add(responses.POST, URL_GROQ, json=groq(json.dumps(com_ingles)), status=200)
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    estatisticas = main.executar(caminho_config=ambiente)

    assert estatisticas["descartadas_por_ingles"] >= 1
    assert estatisticas["enviadas"] == 0
    assert mensagens_enviadas() == []


@responses.activate
def test_vaga_sem_exigencia_de_ingles_segue_ate_o_telegram(ambiente):
    """Controle: prova que o corte anterior veio do sinalizador, nao de outra coisa."""
    responses.add(responses.POST, URL_APIFY_ACTOR, json=APIFY_PAYLOAD, status=200)
    registrar_groq_completo()
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    estatisticas = main.executar(caminho_config=ambiente)

    assert estatisticas["descartadas_por_ingles"] == 0
    assert estatisticas["enviadas"] >= 1


@responses.activate
def test_link_enviado_no_telegram_abre_a_pagina_da_vaga(ambiente):
    """De ponta a ponta: o link que chega no celular precisa ser navegavel."""
    responses.add(responses.POST, URL_APIFY_ACTOR, status=200, json=[{
        "jobId": "4460612861",
        "title": "Desenvolvedor Backend Senior",
        "company": "ACME",
        "location": "Remoto - Brasil",
        "descriptionText": "Python, Django e performance.",
        "jobUrl": "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4460612861",
    }])
    registrar_groq_completo()
    responses.add(responses.POST, URL_TELEGRAM, json={"ok": True}, status=200)

    main.executar(caminho_config=ambiente)

    mensagem = mensagens_enviadas()[0]
    assert "[Abrir e aplicar](https://www.linkedin.com/jobs/view/4460612861)" in mensagem
    assert "jobs-guest" not in mensagem
