"""Testes da política HTTP compartilhada: timeout, retry com backoff e
classificação de erro (cota esgotada vs falha técnica).

Este módulo é o único que fala `requests`, então a regra testada aqui vale
para as 3 fontes e os 2 clientes de LLM.
"""
import pytest
import requests
import responses

from core.http import requisitar
from sources.base import CotaEsgotada, FalhaTecnica

URL = "https://api.exemplo.com/vagas"


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    """Neutraliza o backoff para os testes rodarem rápido, registrando as esperas."""
    esperas = []
    monkeypatch.setattr("core.http.time.sleep", lambda s: esperas.append(s))
    return esperas


@responses.activate
def test_devolve_a_resposta_quando_da_certo():
    responses.add(responses.GET, URL, json={"data": [1, 2]}, status=200)

    resposta = requisitar("GET", URL)

    assert resposta.status_code == 200
    assert resposta.json() == {"data": [1, 2]}
    assert len(responses.calls) == 1


@responses.activate
def test_repassa_headers_params_e_json_para_a_chamada():
    responses.add(responses.POST, URL, json={"ok": True}, status=200)

    requisitar("POST", URL, headers={"X-Chave": "abc"},
               params={"q": "backend"}, json={"limite": 5})

    chamada = responses.calls[0].request
    assert chamada.headers["X-Chave"] == "abc"
    assert "q=backend" in chamada.url
    assert b'"limite": 5' in chamada.body or b'"limite":5' in chamada.body


@responses.activate
def test_aplica_timeout_configurado():
    responses.add(responses.GET, URL, json={}, status=200)

    requisitar("GET", URL, timeout=7)

    assert responses.calls[0].request.req_kwargs["timeout"] == 7


# --- Cota esgotada: não adianta insistir, cai para a próxima fonte ---

@pytest.mark.parametrize("status", [402, 403, 429])
@responses.activate
def test_status_de_cota_levanta_cota_esgotada_sem_retry(status):
    responses.add(responses.GET, URL, json={"erro": "limite"}, status=status)

    with pytest.raises(CotaEsgotada):
        requisitar("GET", URL)

    assert len(responses.calls) == 1, "cota estourada não deve ser repetida"


@responses.activate
def test_mensagem_de_quota_em_erro_estruturado_com_http_200_conta_como_cota():
    """Algumas APIs devolvem 200 com o erro no corpo."""
    responses.add(responses.GET, URL,
                  json={"error": {"message": "Monthly quota exceeded"}}, status=200)

    with pytest.raises(CotaEsgotada):
        requisitar("GET", URL)


@responses.activate
def test_mensagem_de_rate_limit_no_corpo_de_erro_conta_como_cota():
    responses.add(responses.GET, URL,
                  json={"error": "You have exceeded the rate limit"}, status=200)

    with pytest.raises(CotaEsgotada):
        requisitar("GET", URL)


@responses.activate
def test_a_palavra_quota_dentro_de_uma_vaga_valida_nao_e_confundida_com_cota():
    """Uma descrição de vaga pode citar 'quota' — isso não é erro de cota.

    Só um campo de erro estruturado, ou um status de cota, marca a fonte
    como esgotada. Sem isso o pipeline descartaria resultados legítimos.
    """
    responses.add(responses.GET, URL, status=200, json={"data": [
        {"title": "Vendedor", "description": "Bater a quota exceeded do mês"}
    ]})

    resposta = requisitar("GET", URL)

    assert resposta.status_code == 200


# --- Falha técnica: 1 retry com backoff, depois desiste ---

@responses.activate
def test_erro_5xx_persistente_tenta_duas_vezes_e_levanta_falha_tecnica(sem_espera):
    responses.add(responses.GET, URL, json={"erro": "boom"}, status=500)
    responses.add(responses.GET, URL, json={"erro": "boom"}, status=500)

    with pytest.raises(FalhaTecnica):
        requisitar("GET", URL, tentativas=2)

    assert len(responses.calls) == 2
    assert sem_espera == [2.0], "deve esperar o backoff entre as tentativas"


@responses.activate
def test_erro_5xx_seguido_de_sucesso_devolve_a_segunda_resposta():
    responses.add(responses.GET, URL, json={"erro": "boom"}, status=503)
    responses.add(responses.GET, URL, json={"data": ["vaga"]}, status=200)

    resposta = requisitar("GET", URL, tentativas=2)

    assert resposta.json() == {"data": ["vaga"]}
    assert len(responses.calls) == 2


@responses.activate
def test_timeout_faz_retry_e_depois_levanta_falha_tecnica():
    responses.add(responses.GET, URL, body=requests.exceptions.ReadTimeout())
    responses.add(responses.GET, URL, body=requests.exceptions.ReadTimeout())

    with pytest.raises(FalhaTecnica):
        requisitar("GET", URL, tentativas=2)

    assert len(responses.calls) == 2


@responses.activate
def test_erro_de_conexao_faz_retry_e_depois_levanta_falha_tecnica():
    responses.add(responses.GET, URL, body=requests.exceptions.ConnectionError())
    responses.add(responses.GET, URL, body=requests.exceptions.ConnectionError())

    with pytest.raises(FalhaTecnica):
        requisitar("GET", URL, tentativas=2)

    assert len(responses.calls) == 2


@responses.activate
def test_backoff_cresce_a_cada_tentativa(sem_espera):
    for _ in range(3):
        responses.add(responses.GET, URL, json={}, status=500)

    with pytest.raises(FalhaTecnica):
        requisitar("GET", URL, tentativas=3, backoff=2.0)

    assert sem_espera == [2.0, 4.0]


@responses.activate
def test_erro_4xx_comum_nao_faz_retry(sem_espera):
    """400/404 são permanentes: repetir só gasta tempo da execução."""
    responses.add(responses.GET, URL, json={"erro": "payload inválido"}, status=400)

    with pytest.raises(FalhaTecnica):
        requisitar("GET", URL, tentativas=2)

    assert len(responses.calls) == 1
    assert sem_espera == []


@responses.activate
def test_json_invalido_no_corpo_nao_derruba_a_classificacao():
    """Corpo não-JSON com status 200 é entregue normalmente ao chamador."""
    responses.add(responses.GET, URL, body="isso não é json", status=200)

    resposta = requisitar("GET", URL)

    assert resposta.text == "isso não é json"


# --- Credenciais nao podem vazar nas mensagens de erro ---
# A Apify autentica por query string (?token=...). Sem redacao, o token
# aparecia no log do GitHub Actions, que e visivel.


@responses.activate
def test_erro_de_cota_nao_expoe_token_da_query_string():
    url_com_token = URL + "?token=apify_api_SEGREDO123"
    responses.add(responses.GET, URL, json={"erro": "sem credito"}, status=403)

    with pytest.raises(CotaEsgotada) as erro:
        requisitar("GET", url_com_token)

    assert "apify_api_SEGREDO123" not in str(erro.value)
    assert "token=***" in str(erro.value)


@responses.activate
def test_erro_tecnico_nao_expoe_token_da_query_string():
    responses.add(responses.GET, URL, json={"erro": "boom"}, status=500)
    responses.add(responses.GET, URL, json={"erro": "boom"}, status=500)

    with pytest.raises(FalhaTecnica) as erro:
        requisitar("GET", URL + "?token=apify_api_SEGREDO123", tentativas=2)

    assert "apify_api_SEGREDO123" not in str(erro.value)


@responses.activate
def test_erro_permanente_nao_expoe_token_da_query_string():
    responses.add(responses.GET, URL, json={"erro": "payload"}, status=400)

    with pytest.raises(FalhaTecnica) as erro:
        requisitar("GET", URL + "?token=apify_api_SEGREDO123")

    assert "apify_api_SEGREDO123" not in str(erro.value)


@responses.activate
def test_redige_outros_nomes_comuns_de_credencial():
    responses.add(responses.GET, URL, json={}, status=403)

    for parametro in ["api_key", "apikey", "key", "access_token"]:
        with pytest.raises(CotaEsgotada) as erro:
            requisitar("GET", f"{URL}?{parametro}=VALOR_SECRETO")
        assert "VALOR_SECRETO" not in str(erro.value), parametro


@responses.activate
def test_redacao_preserva_o_resto_da_url_para_diagnostico():
    """Redigir nao pode cegar o diagnostico: o endpoint precisa continuar legivel."""
    responses.add(responses.GET, URL, json={}, status=403)

    with pytest.raises(CotaEsgotada) as erro:
        requisitar("GET", URL + "?token=SEGREDO&query=backend")

    mensagem = str(erro.value)
    assert "api.exemplo.com/vagas" in mensagem
    assert "query=backend" in mensagem


@responses.activate
def test_nao_expoe_token_do_telegram_que_vive_no_caminho_da_url():
    """O Telegram autentica pelo PATH (/bot<token>/sendMessage), nao pela query.

    Visto em producao: um erro 400 'chat not found' imprimiu o token inteiro
    do bot no log.
    """
    url_telegram = "https://api.telegram.org/bot8936569050:AAEwRGsegredodobot/sendMessage"
    responses.add(responses.POST, url_telegram,
                  json={"ok": False, "description": "chat not found"}, status=400)

    with pytest.raises(FalhaTecnica) as erro:
        requisitar("POST", url_telegram)

    mensagem = str(erro.value)
    assert "AAEwRGsegredodobot" not in mensagem
    assert "8936569050" not in mensagem
    assert "api.telegram.org" in mensagem, "o endpoint continua legivel"
    assert "sendMessage" in mensagem, "a operacao continua legivel"
