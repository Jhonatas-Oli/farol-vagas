"""Testes da deteccao de idioma da vaga.

Vaga escrita inteiramente em ingles e, na pratica, vaga internacional —
mesmo quando nao diz explicitamente que exige outro idioma. O candidato quer
so vagas em portugues, entao essas sao descartadas.

Este filtro e Python puro de proposito: roda ANTES da LLM e corta volume de
graca, o que importa ainda mais com o pipeline rodando a cada 2 horas.
"""
from idioma import parece_ingles

PT_REAL = """Buscamos Pessoa Desenvolvedora Backend Senior para atuar na
manutencao e evolucao dos nossos portais. Voce vai trabalhar com PHP, temas e
plugins customizados, alem de cuidar da performance e do SEO tecnico das
paginas. E necessario ter experiencia com Git e boas praticas de codigo.
Oferecemos contratacao PJ, trabalho remoto e horario flexivel."""

EN_REAL = """We are looking for a Senior Backend Developer to join our
distributed team. You will be responsible for building and maintaining custom
themes and plugins, improving site performance and working closely with our
design and marketing teams. The ideal candidate has strong experience with
PHP, JavaScript and modern development workflows."""

BILINGUE = """Vaga para Desenvolvedor Backend Senior, atuacao remota no
Brasil. Voce vai cuidar de APIs e integracoes, performance e SEO tecnico.
About the company: we are a fast growing startup and we believe in remote
first culture with flexible hours for all of our team members."""


# --- Casos principais ---


def test_descricao_em_portugues_nao_e_ingles():
    assert parece_ingles(PT_REAL) is False


def test_descricao_em_ingles_e_detectada():
    assert parece_ingles(EN_REAL) is True


def test_vaga_bilingue_com_portugues_relevante_nao_e_descartada():
    """Empresa brasileira que cola um paragrafo institucional em ingles."""
    assert parece_ingles(BILINGUE) is False


def test_portugues_com_muito_termo_tecnico_em_ingles_nao_e_confundido():
    """Descricao brasileira normal e cheia de palavra tecnica em ingles."""
    texto = """Atuar com Backend, React, TypeScript, Docker e CI/CD.
    Conhecimento em APIs REST, lazy loading, cache e CDN. Voce vai
    trabalhar junto com o time de produto para entregar as melhorias."""

    assert parece_ingles(texto) is False


def test_portugues_sem_acentuacao_ainda_e_reconhecido():
    """Muitos anuncios vem sem acento; nao pode virar falso positivo."""
    texto = """Estamos procurando uma pessoa desenvolvedora para atuar com
    Backend e PHP. E necessario ter experiencia com APIs e integracoes, alem
    de conhecimento de performance. O trabalho e remoto para todo o Brasil."""

    assert parece_ingles(texto) is False


# --- Conservador quando nao ha sinal suficiente ---


def test_texto_vazio_nao_e_considerado_ingles():
    """Na duvida, deixa passar: quem decide de verdade e a LLM."""
    assert parece_ingles("") is False


def test_none_nao_quebra():
    assert parece_ingles(None) is False


def test_texto_curto_demais_nao_e_classificado_como_ingles():
    """Poucas palavras nao dao confianca para descartar uma vaga."""
    assert parece_ingles("Senior Backend Developer") is False


def test_lista_de_tecnologias_sem_frase_nao_e_classificada():
    """Sem palavras funcionais nao da para inferir idioma nenhum."""
    texto = "Backend Python React Docker Git SCSS MySQL Redis Figma"

    assert parece_ingles(texto) is False


# --- Robustez ---


def test_ingles_em_caixa_alta_e_detectado():
    assert parece_ingles(EN_REAL.upper()) is True


def test_ingles_com_pontuacao_pesada_e_detectado():
    texto = ("We're looking for a developer. You'll be working with our team, "
              "and you will have the chance to build things that matter. "
              "The role is fully remote; we are a distributed company.")

    assert parece_ingles(texto) is True


def test_espanhol_nao_e_classificado_como_ingles():
    """Vaga em espanhol nao e o alvo deste filtro — a LLM decide."""
    texto = """Buscamos un desarrollador Backend senior para nuestro equipo.
    Necesitamos experiencia con PHP y plugins personalizados para el sitio."""

    assert parece_ingles(texto) is False
