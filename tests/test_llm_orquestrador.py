"""Testes do fallback de LLM (Groq -> Gemini) e do avaliador de vagas.

Regra de ouro desta camada: um erro de LLM numa vaga não pode derrubar o
lote inteiro do dia. No pior caso a vaga recebe score 0 e é descartada.
"""
import logging

import pytest

from llm.avaliador import Avaliador
from llm.base import ClienteLLM
from llm.orquestrador import OrquestradorDeLLM, TodasLLMsFalharam
from sources.base import CotaEsgotada, FalhaTecnica, Vaga


class LLMFalsa(ClienteLLM):
    """Cliente de LLM dublê: devolve respostas roteirizadas e registra chamadas."""

    def __init__(self, nome, respostas=None, erro=None, disponivel=True):
        self.nome = nome
        self._respostas = list(respostas) if respostas else []
        self._erro = erro
        self._disponivel = disponivel
        self.chamadas = []

    def disponivel(self):
        return self._disponivel

    def completar(self, prompt, json_mode=False):
        self.chamadas.append({"prompt": prompt, "json_mode": json_mode})
        if self._erro is not None:
            raise self._erro
        return self._respostas.pop(0) if self._respostas else "resposta padrao"


PERFIL = "- Funcao: Pessoa Desenvolvedora Backend\n- Stacks: Python, Django"


def vaga_exemplo():
    return Vaga.criar(
        job_id="1", title="Desenvolvedor Backend", company="ACME",
        location="Remoto", description="Python e Django", url="https://x/1", source="apify",
    )


# --- Cascata de provedores ---


def test_usa_o_primeiro_provedor_e_nao_chama_o_segundo():
    groq = LLMFalsa("groq", respostas=["resposta da groq"])
    gemini = LLMFalsa("gemini", respostas=["resposta do gemini"])

    resultado = OrquestradorDeLLM([groq, gemini]).completar("prompt")

    assert resultado == "resposta da groq"
    assert gemini.chamadas == []


def test_cota_da_groq_estourada_cai_para_o_gemini():
    groq = LLMFalsa("groq", erro=CotaEsgotada("HTTP 429"))
    gemini = LLMFalsa("gemini", respostas=["resposta do gemini"])

    resultado = OrquestradorDeLLM([groq, gemini]).completar("prompt")

    assert resultado == "resposta do gemini"


def test_falha_tecnica_da_groq_cai_para_o_gemini():
    groq = LLMFalsa("groq", erro=FalhaTecnica("timeout"))
    gemini = LLMFalsa("gemini", respostas=["ok"])

    assert OrquestradorDeLLM([groq, gemini]).completar("prompt") == "ok"


def test_provedor_sem_chave_e_pulado_sem_ser_chamado():
    groq = LLMFalsa("groq", disponivel=False)
    gemini = LLMFalsa("gemini", respostas=["ok"])

    assert OrquestradorDeLLM([groq, gemini]).completar("prompt") == "ok"
    assert groq.chamadas == []


def test_todos_os_provedores_falhando_levanta_erro_explicito():
    provedores = [LLMFalsa("groq", erro=CotaEsgotada("429")),
                  LLMFalsa("gemini", erro=FalhaTecnica("500"))]

    with pytest.raises(TodasLLMsFalharam) as erro:
        OrquestradorDeLLM(provedores).completar("prompt")

    assert "groq" in str(erro.value)
    assert "gemini" in str(erro.value)


def test_repassa_json_mode_para_o_provedor():
    groq = LLMFalsa("groq", respostas=["{}"])

    OrquestradorDeLLM([groq]).completar("prompt", json_mode=True)

    assert groq.chamadas[0]["json_mode"] is True


def test_provedor_sem_cota_nao_e_tentado_de_novo_na_proxima_vaga():
    """Com 10 vagas por execucao, reinsistir custaria 10 chamadas mortas."""
    groq = LLMFalsa("groq", erro=CotaEsgotada("429"))
    gemini = LLMFalsa("gemini", respostas=["a", "b", "c"])
    orquestrador = OrquestradorDeLLM([groq, gemini])

    orquestrador.completar("p1")
    orquestrador.completar("p2")
    orquestrador.completar("p3")

    assert len(groq.chamadas) == 1
    assert len(gemini.chamadas) == 3


def test_falha_tecnica_pontual_nao_mata_o_provedor_para_sempre():
    groq = LLMFalsa("groq", erro=FalhaTecnica("timeout"))
    gemini = LLMFalsa("gemini", respostas=["a", "b"])
    orquestrador = OrquestradorDeLLM([groq, gemini])

    orquestrador.completar("p1")
    orquestrador.completar("p2")

    assert len(groq.chamadas) == 2, "falha transitoria merece nova tentativa"


# --- Avaliador: etapa 3 (score) ---


def test_pontuar_vaga_devolve_o_resultado_parseado():
    llm = LLMFalsa("groq", respostas=[
        '{"score": 88, "pontos_fortes": ["Django"], '
        '"requisitos_faltantes": ["Kubernetes"], "resumo_vaga": "Boa vaga"}'
    ])

    resultado = Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).pontuar(vaga_exemplo())

    assert resultado["score"] == 88
    assert resultado["pontos_fortes"] == ["Django"]
    assert resultado["requisitos_faltantes"] == ["Kubernetes"]
    assert resultado["resumo_vaga"] == "Boa vaga"


def test_pontuar_vaga_pede_json_ao_provedor():
    llm = LLMFalsa("groq", respostas=['{"score": 80}'])

    Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).pontuar(vaga_exemplo())

    assert llm.chamadas[0]["json_mode"] is True


def test_pontuar_vaga_envia_os_dados_da_vaga_no_prompt():
    llm = LLMFalsa("groq", respostas=['{"score": 80}'])

    Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).pontuar(vaga_exemplo())

    prompt = llm.chamadas[0]["prompt"]
    assert "Desenvolvedor Backend" in prompt
    assert "ACME" in prompt
    assert "Django" in prompt, "o perfil configurado precisa ir junto"


def test_pontuar_vaga_com_todas_as_llms_mortas_devolve_score_zero():
    """Uma vaga problematica nao pode derrubar o lote do dia."""
    provedores = [LLMFalsa("groq", erro=CotaEsgotada("429")),
                  LLMFalsa("gemini", erro=CotaEsgotada("429"))]

    resultado = Avaliador(OrquestradorDeLLM(provedores), perfil=PERFIL).pontuar(vaga_exemplo())

    assert resultado["score"] == 0


def test_pontuar_vaga_com_resposta_ilegivel_devolve_score_zero():
    llm = LLMFalsa("groq", respostas=["nao consigo responder isso"])

    resultado = Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).pontuar(vaga_exemplo())

    assert resultado["score"] == 0


# --- Avaliador: etapa 6 (carta) ---


def test_gerar_carta_devolve_o_texto_da_llm():
    llm = LLMFalsa("groq", respostas=["Prezados, tenho experiencia com Python..."])

    carta = Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).gerar_carta(
        vaga_exemplo(), resumo_vaga="Vaga boa", pontos_fortes=["Django"],
        nome="Fulano", link="https://linkedin.com/in/fulano",
    )

    assert carta == "Prezados, tenho experiencia com Python..."


def test_gerar_carta_nao_pede_json():
    llm = LLMFalsa("groq", respostas=["carta"])

    Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).gerar_carta(
        vaga_exemplo(), resumo_vaga="r", pontos_fortes=[], nome="F", link="https://x")

    assert llm.chamadas[0]["json_mode"] is False


def test_gerar_carta_inclui_nome_e_link_no_prompt():
    llm = LLMFalsa("groq", respostas=["carta"])

    Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).gerar_carta(
        vaga_exemplo(), resumo_vaga="r", pontos_fortes=["React"],
        nome="Fulano de Tal", link="https://linkedin.com/in/fulano")

    prompt = llm.chamadas[0]["prompt"]
    assert "Fulano de Tal" in prompt
    assert "https://linkedin.com/in/fulano" in prompt
    assert "React" in prompt


def test_gerar_carta_com_llm_morta_devolve_texto_vazio_sem_quebrar(caplog):
    """A vaga ainda vale a notificacao mesmo sem a carta."""
    caplog.set_level(logging.WARNING)
    provedores = [LLMFalsa("groq", erro=CotaEsgotada("429"))]

    carta = Avaliador(OrquestradorDeLLM(provedores), perfil=PERFIL).gerar_carta(
        vaga_exemplo(), resumo_vaga="r", pontos_fortes=[], nome="F", link="https://x")

    assert carta == ""


def test_gerar_carta_remove_espacos_das_bordas():
    llm = LLMFalsa("groq", respostas=["\n\n  Prezados...  \n"])

    carta = Avaliador(OrquestradorDeLLM([llm]), perfil=PERFIL).gerar_carta(
        vaga_exemplo(), resumo_vaga="r", pontos_fortes=[], nome="F", link="https://x")

    assert carta == "Prezados..."
