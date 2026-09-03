"""Testes dos prompts enviados à LLM.

O perfil do candidato NÃO vive no código: ele vem do `config.yaml`, para que
qualquer pessoa use o projeto com a sua própria stack sem editar Python.
Estes testes garantem que o perfil configurado chega inteiro à IA — se ele
for truncado ou ignorado, o score vira ruído.
"""
import pytest

from llm.prompts import montar_prompt_carta, montar_prompt_scoring
from sources.base import Vaga

PERFIL_EXEMPLO = """- Função: Pessoa Desenvolvedora Backend
- Senioridade: Sênior
- Stacks principais: Python, Django, PostgreSQL
- Especialidades: APIs REST, otimização de consultas

LACUNAS (tratar como requisito faltante, não inventar):
- Kubernetes não está confirmado na experiência."""


def vaga_exemplo(description="Buscamos pessoa dev com experiencia em servicos."):
    return Vaga.criar(
        job_id="1",
        title="Pessoa Desenvolvedora Senior",
        company="ACME Digital",
        location="Remoto - Brasil",
        description=description,
        url="https://x/1",
        source="apify",
    )


# --- O perfil vem de fora, não do código ---


def test_prompt_de_scoring_inclui_o_perfil_configurado_na_integra():
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    assert PERFIL_EXEMPLO in prompt


def test_perfis_diferentes_geram_prompts_diferentes():
    """Prova que o perfil e usado de verdade, e nao ignorado."""
    outro = "- Função: Pessoa Desenvolvedora Mobile\n- Stacks: Kotlin, Swift"

    a = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)
    b = montar_prompt_scoring(vaga_exemplo(), perfil=outro)

    assert a != b
    assert "Kotlin" in b and "Kotlin" not in a


def test_prompt_de_scoring_nao_traz_stack_hardcoded():
    """Nenhuma tecnologia pode estar fixa no codigo: o projeto serve a
    qualquer stack, e um vies escondido no prompt distorce todo score."""
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil="")

    # Com perfil vazio, o que sobra alem dos dados da vaga e so o template.
    for tecnologia in ["WordPress", "PHP", "React", "Angular", "Vue", "Laravel",
                       "Python", "Django", "Java", "Kotlin", "Node"]:
        assert tecnologia not in prompt, f"'{tecnologia}' hardcoded no template"


def test_perfil_vazio_nao_quebra_a_montagem():
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil="")

    assert "ACME Digital" in prompt


def test_montar_prompt_scoring_exige_o_perfil():
    """Esquecer de passar o perfil geraria score sem base — falhe alto."""
    with pytest.raises(TypeError):
        montar_prompt_scoring(vaga_exemplo())


# --- Dados da vaga ---


def test_prompt_de_scoring_inclui_os_dados_da_vaga():
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    assert "Pessoa Desenvolvedora Senior" in prompt
    assert "ACME Digital" in prompt
    assert "Remoto - Brasil" in prompt
    assert "Buscamos pessoa dev com experiencia em servicos." in prompt


def test_prompt_de_scoring_usa_a_descricao_como_recebida():
    """O corte de caracteres ja aconteceu no filtro; o prompt nao corta de novo."""
    descricao = "x" * 1500

    prompt = montar_prompt_scoring(vaga_exemplo(description=descricao),
                                   perfil=PERFIL_EXEMPLO)

    assert descricao in prompt


# --- Contrato da resposta ---


def test_prompt_de_scoring_exige_json_puro():
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    assert "JSON" in prompt
    assert "sem markdown" in prompt
    for campo in ["score", "pontos_fortes", "requisitos_faltantes", "resumo_vaga"]:
        assert campo in prompt


def test_prompt_de_scoring_manda_penalizar_requisitos_ausentes():
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    assert "Penalize" in prompt


def test_prompt_lista_faixas_de_score_objetivas():
    """Sem ancoragem numerica a IA concentra tudo entre 55 e 70."""
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    for faixa in ["85", "70", "50", "25"]:
        assert faixa in prompt


def test_prompt_define_hierarquia_de_peso_da_stack():
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    assert "NÚCLEO" in prompt or "núcleo" in prompt


# --- Sinalizador de idioma exigido ---


def test_prompt_de_scoring_pede_o_sinalizador_de_ingles():
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    assert "exige_ingles_avancado" in prompt


def test_prompt_distingue_ingles_falado_obrigatorio_de_ingles_tecnico():
    """Sem essa distincao a IA marcaria toda vaga que cita 'English', e o
    filtro descartaria vagas perfeitamente viaveis."""
    prompt = montar_prompt_scoring(vaga_exemplo(), perfil=PERFIL_EXEMPLO)

    texto = prompt.lower()
    assert "falado" in texto or "conversa" in texto
    assert "leitura" in texto or "técnico" in texto
    assert "diferencial" in texto or "desejável" in texto


# --- Prompt de carta ---


def test_prompt_de_carta_inclui_nome_e_link_do_candidato():
    prompt = montar_prompt_carta(
        vaga_exemplo(), resumo_vaga="Vaga de Python", pontos_fortes=["Django"],
        nome="Fulano de Tal", link="https://linkedin.com/in/fulano",
    )

    assert "Fulano de Tal" in prompt
    assert "https://linkedin.com/in/fulano" in prompt


def test_prompt_de_carta_inclui_vaga_empresa_resumo_e_pontos_fortes():
    prompt = montar_prompt_carta(
        vaga_exemplo(), resumo_vaga="Time de plataforma",
        pontos_fortes=["APIs REST", "PostgreSQL"], nome="Fulano", link="https://x",
    )

    assert "Pessoa Desenvolvedora Senior" in prompt
    assert "ACME Digital" in prompt
    assert "Time de plataforma" in prompt
    assert "APIs REST" in prompt


def test_prompt_de_carta_pede_texto_curto_em_portugues_e_assinado():
    prompt = montar_prompt_carta(vaga_exemplo(), resumo_vaga="r",
                                 pontos_fortes=["a"], nome="Fulano", link="https://x")

    assert "português" in prompt
    assert "120" in prompt
    assert "Assine" in prompt or "assine" in prompt


def test_prompt_de_carta_proibe_inventar_experiencia():
    prompt = montar_prompt_carta(vaga_exemplo(), resumo_vaga="r",
                                 pontos_fortes=["a"], nome="Fulano", link="https://x")

    assert "não invente" in prompt or "nao invente" in prompt


def test_prompt_de_carta_proibe_markdown_e_links():
    r"""A IA inseria link markdown na carta, e o escape do Telegram o
    transformava no ilegivel '\[url\](url)' na mensagem."""
    prompt = montar_prompt_carta(vaga_exemplo(), resumo_vaga="r", pontos_fortes=["a"],
                                 nome="Fulano", link="https://x")

    texto = prompt.lower()
    assert "markdown" in texto
    assert "texto puro" in texto or "texto simples" in texto


def test_prompt_de_carta_sem_pontos_fortes_nao_quebra():
    prompt = montar_prompt_carta(vaga_exemplo(), resumo_vaga="r", pontos_fortes=[],
                                 nome="Fulano", link="https://x")

    assert "Fulano" in prompt
