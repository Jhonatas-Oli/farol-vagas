"""Testes do parsing resiliente da resposta da LLM.

Modelos gratuitos ignoram "responda só JSON" com frequência: cercam em
markdown, escrevem um "Claro!" antes, ou devolvem lixo. Nenhum desses casos
pode derrubar a execução do dia — no pior cenário a vaga recebe score 0 e
o pipeline segue.
"""
from llm.parsing import RESULTADO_VAZIO, parse_json_resiliente


def test_json_puro_e_parseado():
    texto = '{"score": 85, "pontos_fortes": ["Backend"], "requisitos_faltantes": [], "resumo_vaga": "ok"}'

    resultado = parse_json_resiliente(texto)

    assert resultado["score"] == 85
    assert resultado["pontos_fortes"] == ["Backend"]


def test_remove_cerca_markdown_com_linguagem():
    texto = '```json\n{"score": 70, "resumo_vaga": "vaga boa"}\n```'

    resultado = parse_json_resiliente(texto)

    assert resultado["score"] == 70
    assert resultado["resumo_vaga"] == "vaga boa"


def test_remove_cerca_markdown_sem_linguagem():
    texto = '```\n{"score": 60}\n```'

    assert parse_json_resiliente(texto)["score"] == 60


def test_extrai_json_com_texto_conversacional_em_volta():
    texto = 'Claro! Segue a analise:\n{"score": 90}\nEspero ter ajudado.'

    assert parse_json_resiliente(texto)["score"] == 90


def test_lida_com_chaves_aninhadas_ao_extrair():
    texto = 'Analise: {"score": 80, "detalhe": {"nivel": "senior"}} pronto.'

    resultado = parse_json_resiliente(texto)

    assert resultado["score"] == 80
    assert resultado["detalhe"]["nivel"] == "senior"


def test_texto_sem_json_devolve_resultado_vazio_com_score_zero():
    """Vaga com resposta ilegivel nao pode passar no corte de score."""
    resultado = parse_json_resiliente("Desculpe, nao consigo ajudar com isso.")

    assert resultado["score"] == 0
    assert resultado["pontos_fortes"] == []
    assert resultado["requisitos_faltantes"] == []
    assert isinstance(resultado["resumo_vaga"], str)


def test_string_vazia_devolve_resultado_vazio():
    assert parse_json_resiliente("")["score"] == 0


def test_none_devolve_resultado_vazio():
    assert parse_json_resiliente(None)["score"] == 0


def test_json_malformado_devolve_resultado_vazio():
    assert parse_json_resiliente('{"score": 85, "pontos_fortes": [')["score"] == 0


def test_json_que_nao_e_objeto_devolve_resultado_vazio():
    """Uma lista no topo nao serve para o pipeline."""
    assert parse_json_resiliente('[1, 2, 3]')["score"] == 0


def test_resultado_vazio_nao_e_compartilhado_entre_chamadas():
    """Devolver o mesmo dicionario duas vezes deixaria uma vaga contaminar a outra."""
    primeiro = parse_json_resiliente("lixo")
    primeiro["pontos_fortes"].append("contaminado")

    segundo = parse_json_resiliente("outro lixo")

    assert segundo["pontos_fortes"] == []
    assert RESULTADO_VAZIO["pontos_fortes"] == []


def test_completa_campos_ausentes_com_valores_seguros():
    """A LLM pode devolver so o score; o formatador do Telegram espera todos."""
    resultado = parse_json_resiliente('{"score": 75}')

    assert resultado["score"] == 75
    assert resultado["pontos_fortes"] == []
    assert resultado["requisitos_faltantes"] == []
    assert resultado["resumo_vaga"] == ""


def test_score_textual_e_convertido_para_numero():
    """Alguns modelos devolvem "85" como string."""
    assert parse_json_resiliente('{"score": "85"}')["score"] == 85


def test_score_invalido_vira_zero():
    assert parse_json_resiliente('{"score": "muito bom"}')["score"] == 0


def test_score_fora_da_faixa_e_limitado():
    assert parse_json_resiliente('{"score": 150}')["score"] == 100
    assert parse_json_resiliente('{"score": -10}')["score"] == 0


def test_listas_recebidas_como_texto_viram_lista():
    """Modelo pode mandar uma string em vez de array."""
    resultado = parse_json_resiliente('{"score": 80, "pontos_fortes": "Backend"}')

    assert resultado["pontos_fortes"] == ["Backend"]


# --- Sinalizacao de ingles avancado obrigatorio ---
# O candidato le/escreve ingles tecnico, mas nao e fluente em conversacao.
# Vaga que exige C1 falado nao deve chegar ao Telegram.


def test_le_o_sinalizador_de_ingles_avancado():
    resultado = parse_json_resiliente('{"score": 80, "exige_ingles_avancado": true}')

    assert resultado["exige_ingles_avancado"] is True


def test_ausencia_do_sinalizador_assume_que_nao_exige():
    """Nao inventar exigencia: sem sinal explicito, a vaga segue no fluxo."""
    resultado = parse_json_resiliente('{"score": 80}')

    assert resultado["exige_ingles_avancado"] is False


def test_sinalizador_como_texto_e_convertido_para_booleano():
    """Modelos gratuitos devolvem "true"/"sim" em vez de booleano JSON."""
    for valor in ['"true"', '"True"', '"sim"', '"yes"', "1"]:
        resultado = parse_json_resiliente('{"score": 80, "exige_ingles_avancado": %s}' % valor)
        assert resultado["exige_ingles_avancado"] is True, valor


def test_sinalizador_negativo_em_texto_vira_falso():
    for valor in ['"false"', '"nao"', '"não"', '"no"', "0", "null"]:
        resultado = parse_json_resiliente('{"score": 80, "exige_ingles_avancado": %s}' % valor)
        assert resultado["exige_ingles_avancado"] is False, valor


def test_resposta_ilegivel_nao_marca_exigencia_de_ingles():
    """Score 0 ja descarta a vaga; nao inventar motivo adicional."""
    assert parse_json_resiliente("lixo")["exige_ingles_avancado"] is False
