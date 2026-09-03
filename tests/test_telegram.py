"""Testes da notificacao no Telegram.

Dois riscos reais de producao guardados aqui: caractere de Markdown em nome
de empresa (derruba o parse da API) e mensagem acima de 4096 caracteres.
"""
import json

import pytest
import responses

from modelos import VagaAvaliada
from notify.telegram import URL_BASE_TELEGRAM, NotificadorTelegram, escapar_markdown
from sources.base import Vaga

URL_ENVIO = URL_BASE_TELEGRAM.format(token="token-teste") + "/sendMessage"


def vaga_avaliada(**ajustes):
    dados = {
        "job_id": "42",
        "title": "Desenvolvedor Backend Senior",
        "company": "ACME Digital",
        "location": "Remoto - Brasil",
        "url": "https://exemplo.com/vaga/42",
        "source": "apify",
        "score": 88,
        "pontos_fortes": ["Django avancado", "APIs REST"],
        "requisitos_faltantes": ["Kubernetes"],
        "resumo_vaga": "Portal de alto trafego buscando dev WP.",
        "carta": "Prezados, atuei com performance em portais de alto trafego...",
    }
    dados.update(ajustes)
    return VagaAvaliada(**dados)


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    """Neutraliza o backoff para a suite nao ficar lenta nos testes de falha."""
    monkeypatch.setattr("core.http.time.sleep", lambda _: None)


def corpo(chamada):
    """O corpo enviado chega serializado em JSON."""
    return json.loads(chamada.request.body)


def notificador(**ajustes):
    parametros = {"bot_token": "token-teste", "chat_id": "12345"}
    parametros.update(ajustes)
    return NotificadorTelegram(**parametros)


# --- Modelo de vaga avaliada ---


def test_vaga_avaliada_une_dados_da_vaga_com_resultado_da_ia():
    vaga = Vaga.criar(job_id="1", title="Dev WP", company="ACME", location="BR",
                      description="d", url="https://x/1", source="jsearch")
    avaliacao = {"score": 80, "pontos_fortes": ["PHP"],
                 "requisitos_faltantes": ["Terraform"], "resumo_vaga": "resumo"}

    resultado = VagaAvaliada.de(vaga, avaliacao)

    assert resultado.title == "Dev WP"
    assert resultado.source == "jsearch"
    assert resultado.score == 80
    assert resultado.pontos_fortes == ["PHP"]
    assert resultado.requisitos_faltantes == ["Terraform"]
    assert resultado.resumo_vaga == "resumo"
    assert resultado.carta == ""


# --- Escape de Markdown ---


def test_escapa_caracteres_que_quebram_o_markdown():
    assert escapar_markdown("A_B*C[D]`E") == r"A\_B\*C\[D\]\`E"


def test_escape_nao_altera_texto_comum():
    assert escapar_markdown("Desenvolvedor Backend Senior") == \
        "Desenvolvedor Backend Senior"


def test_escape_lida_com_texto_vazio():
    assert escapar_markdown("") == ""


# --- Montagem da mensagem ---


def test_mensagem_traz_todos_os_campos_da_vaga():
    mensagem = notificador().montar_mensagem(vaga_avaliada())

    assert "Desenvolvedor Backend Senior" in mensagem
    assert "ACME Digital" in mensagem
    assert "Remoto - Brasil" in mensagem
    assert "apify" in mensagem
    assert "88/100" in mensagem
    assert "Portal de alto trafego buscando dev WP." in mensagem


def test_mensagem_lista_pontos_fortes_e_lacunas():
    mensagem = notificador().montar_mensagem(vaga_avaliada())

    assert "Django avancado" in mensagem
    assert "APIs REST" in mensagem
    assert "Kubernetes" in mensagem


def test_mensagem_traz_a_carta_e_o_link_de_aplicacao():
    mensagem = notificador().montar_mensagem(vaga_avaliada())

    assert "Prezados, atuei com performance" in mensagem
    assert "[Abrir e aplicar](https://exemplo.com/vaga/42)" in mensagem


def test_nome_de_empresa_com_underline_e_escapado():
    """'ACME_Digital' sem escape derruba o parse do Telegram."""
    mensagem = notificador().montar_mensagem(vaga_avaliada(company="ACME_Digital"))

    assert r"ACME\_Digital" in mensagem


def test_url_nao_e_escapada():
    """Escapar a URL quebraria o link."""
    url = "https://exemplo.com/vaga/dev_backend"

    mensagem = notificador().montar_mensagem(vaga_avaliada(url=url))

    assert "(" + url + ")" in mensagem


def test_sem_pontos_fortes_mostra_aviso_em_vez_de_marcador_vazio():
    mensagem = notificador().montar_mensagem(vaga_avaliada(pontos_fortes=[]))

    assert "não informado" in mensagem.lower() or "nao informado" in mensagem.lower()


def test_sem_lacunas_mostra_mensagem_positiva():
    mensagem = notificador().montar_mensagem(vaga_avaliada(requisitos_faltantes=[]))

    assert "Nenhuma" in mensagem or "nenhuma" in mensagem


def test_sem_carta_mostra_aviso_em_vez_de_espaco_em_branco():
    mensagem = notificador().montar_mensagem(vaga_avaliada(carta=""))

    assert "gerar" in mensagem.lower()


def test_mensagem_muito_longa_e_truncada_no_limite_do_telegram():
    """Acima de 4096 caracteres a API recusa a mensagem inteira."""
    mensagem = notificador().montar_mensagem(vaga_avaliada(carta="x" * 6000))

    assert len(mensagem) <= 4096


def test_truncamento_preserva_o_link_de_aplicacao():
    """De nada adianta a notificacao chegar sem o link para aplicar."""
    mensagem = notificador().montar_mensagem(vaga_avaliada(carta="x" * 6000))

    assert "[Abrir e aplicar](https://exemplo.com/vaga/42)" in mensagem


# --- Envio ---


@responses.activate
def test_envia_a_vaga_para_o_chat_configurado():
    responses.add(responses.POST, URL_ENVIO, json={"ok": True}, status=200)

    assert notificador().enviar_vaga(vaga_avaliada()) is True

    enviado = corpo(responses.calls[0])
    assert enviado["chat_id"] == "12345"
    assert enviado["parse_mode"] == "Markdown"
    assert "ACME Digital" in enviado["text"]


@responses.activate
def test_erro_de_parse_reenvia_a_mensagem_sem_markdown():
    """Nunca perder a vaga por causa de formatacao."""
    responses.add(responses.POST, URL_ENVIO, status=400,
                  json={"ok": False, "description": "Bad Request: can't parse entities"})
    responses.add(responses.POST, URL_ENVIO, json={"ok": True}, status=200)

    assert notificador().enviar_vaga(vaga_avaliada()) is True

    assert len(responses.calls) == 2
    assert "parse_mode" not in corpo(responses.calls[1])
    assert "Desenvolvedor Backend Senior" in corpo(responses.calls[1])["text"]


@responses.activate
def test_falha_de_envio_devolve_false_sem_derrubar_a_execucao():
    """Uma vaga que nao enviou nao pode abortar as outras nove."""
    responses.add(responses.POST, URL_ENVIO, json={"error": "boom"}, status=500)
    responses.add(responses.POST, URL_ENVIO, json={"error": "boom"}, status=500)

    assert notificador().enviar_vaga(vaga_avaliada()) is False


@responses.activate
def test_envia_alerta_de_erro():
    responses.add(responses.POST, URL_ENVIO, json={"ok": True}, status=200)

    assert notificador().enviar_erro("Nenhuma fonte respondeu") is True

    assert "Nenhuma fonte respondeu" in corpo(responses.calls[0])["text"]


@responses.activate
def test_modo_dry_run_nao_chama_a_api():
    """Permite testar o pipeline com chaves reais sem poluir o chat."""
    resultado = notificador(dry_run=True).enviar_vaga(vaga_avaliada())

    assert resultado is True
    assert len(responses.calls) == 0


def test_sem_token_ou_chat_id_o_notificador_fica_indisponivel():
    assert notificador(bot_token="").disponivel() is False
    assert notificador(chat_id="").disponivel() is False
    assert notificador().disponivel() is True


@responses.activate
def test_notificador_indisponivel_nao_tenta_enviar():
    assert notificador(bot_token="").enviar_vaga(vaga_avaliada()) is False
    assert len(responses.calls) == 0


@responses.activate
def test_desativa_preview_de_link_para_a_mensagem_ficar_compacta():
    responses.add(responses.POST, URL_ENVIO, json={"ok": True}, status=200)

    notificador().enviar_vaga(vaga_avaliada())

    assert corpo(responses.calls[0])["disable_web_page_preview"] is True
