"""Testes do filtro de título e do preparo das vagas antes da LLM.

Esta etapa é Python puro de propósito: cada vaga que passa daqui custa
tokens da cota gratuita, então o corte grosso precisa ser barato e correto.
"""
from filtros import aplicar_filtros, cortar_descricao, filtrar_por_titulo
from sources.base import Vaga

FOCO = ["backend", "api", "python", "react", "desenvolvedor web"]
DESCARTE = ["lead", "gerente", "java ", "junior", "júnior", "devops"]


def vaga(title, description="descricao curta", job_id="1"):
    return Vaga.criar(
        job_id=job_id,
        title=title,
        company="ACME",
        location="Remoto",
        description=description,
        url="https://x/" + job_id,
        source="apify",
    )


# --- Termos de foco ---


def test_mantem_vaga_cujo_titulo_tem_termo_de_foco():
    vagas = [vaga("Desenvolvedor Backend Senior")]

    assert len(filtrar_por_titulo(vagas, FOCO, DESCARTE)) == 1


def test_descarta_vaga_sem_nenhum_termo_de_foco():
    vagas = [vaga("Analista de Marketing Digital")]

    assert filtrar_por_titulo(vagas, FOCO, DESCARTE) == []


def test_comparacao_de_foco_ignora_maiusculas():
    vagas = [vaga("DESENVOLVEDOR BACKEND"), vaga("react engineer", job_id="2")]

    assert len(filtrar_por_titulo(vagas, FOCO, DESCARTE)) == 2


def test_termo_de_foco_no_meio_do_titulo_conta():
    vagas = [vaga("Vaga para Programador Python Pleno")]

    assert len(filtrar_por_titulo(vagas, FOCO, DESCARTE)) == 1


# --- Termos de descarte ---


def test_descarta_titulo_com_termo_de_descarte_mesmo_tendo_termo_de_foco():
    """O descarte manda: 'Tech Lead Backend' nao interessa."""
    vagas = [vaga("Tech Lead Backend")]

    assert filtrar_por_titulo(vagas, FOCO, DESCARTE) == []


def test_descarta_vaga_junior_mesmo_sendo_de_backend():
    vagas = [vaga("Desenvolvedor Backend Junior")]

    assert filtrar_por_titulo(vagas, FOCO, DESCARTE) == []


def test_descarte_ignora_maiusculas():
    vagas = [vaga("GERENTE de Projetos de Software")]

    assert filtrar_por_titulo(vagas, FOCO, DESCARTE) == []


def test_java_com_espaco_nao_descarta_javascript():
    """O termo e 'java ' justamente para nao matar vagas de JavaScript."""
    vagas = [vaga("Desenvolvedor JavaScript e React")]

    resultado = filtrar_por_titulo(vagas, FOCO, DESCARTE)

    assert len(resultado) == 1
    assert resultado[0].title == "Desenvolvedor JavaScript e React"


def test_java_com_espaco_ainda_descarta_vaga_de_java():
    vagas = [vaga("Desenvolvedor Java e Python")]

    assert filtrar_por_titulo(vagas, FOCO, DESCARTE) == []


def test_java_no_fim_do_titulo_tambem_e_descartado():
    """Sem tratamento, 'php / java' escaparia por nao ter espaco depois."""
    vagas = [vaga("Desenvolvedor Python / Java")]

    assert filtrar_por_titulo(vagas, FOCO, DESCARTE) == []


def test_titulo_vazio_e_descartado_sem_quebrar():
    vagas = [vaga("")]

    assert filtrar_por_titulo(vagas, FOCO, DESCARTE) == []


def test_preserva_a_ordem_original_das_vagas_aprovadas():
    vagas = [vaga("Dev Backend", job_id="1"),
             vaga("Gerente", job_id="2"),
             vaga("Dev Python", job_id="3")]

    resultado = filtrar_por_titulo(vagas, FOCO, DESCARTE)

    assert [v.job_id for v in resultado] == ["1", "3"]


# --- Corte da descricao (economia de tokens) ---


def test_corta_descricao_longa_no_limite_configurado():
    longa = "a" * 3000

    resultado = cortar_descricao(vaga("Dev Backend", description=longa), 1500)

    assert len(resultado.description) == 1500


def test_corte_preserva_os_demais_campos_da_vaga():
    original = vaga("Dev Backend", description="b" * 2000, job_id="99")

    resultado = cortar_descricao(original, 1500)

    assert resultado.job_id == "99"
    assert resultado.title == "Dev Backend"
    assert resultado.company == "ACME"
    assert resultado.url == original.url
    assert resultado.source == "apify"


def test_descricao_menor_que_o_limite_nao_e_alterada():
    original = vaga("Dev Backend", description="curta")

    assert cortar_descricao(original, 1500).description == "curta"


# --- Pipeline completo de filtro ---


def test_aplicar_filtros_corta_descricao_e_limita_quantidade():
    vagas = [vaga("Dev Backend " + str(i), description="c" * 2000, job_id=str(i))
             for i in range(20)]
    config = {
        "titulos_foco": FOCO,
        "termos_descarte": DESCARTE,
        "max_chars_descricao": 1500,
        "max_vagas": 10,
    }

    resultado = aplicar_filtros(vagas, config)

    assert len(resultado) == 10, "max_vagas protege a cota da LLM"
    assert all(len(v.description) == 1500 for v in resultado)


def test_aplicar_filtros_descarta_antes_de_limitar():
    """O limite nao pode ser gasto com vagas que seriam descartadas."""
    vagas = [vaga("Gerente de TI", job_id="1"),
             vaga("Gerente de Vendas", job_id="2"),
             vaga("Dev Backend", job_id="3")]
    config = {"titulos_foco": FOCO, "termos_descarte": DESCARTE,
              "max_chars_descricao": 1500, "max_vagas": 2}

    resultado = aplicar_filtros(vagas, config)

    assert [v.job_id for v in resultado] == ["3"]


def test_aplicar_filtros_em_lista_vazia_devolve_lista_vazia():
    config = {"titulos_foco": FOCO, "termos_descarte": DESCARTE,
              "max_chars_descricao": 1500, "max_vagas": 10}

    assert aplicar_filtros([], config) == []


# --- Efeito colateral conhecido de descartar "pleno" ---


def test_pleno_descarta_a_vaga_como_esperado():
    descarte = DESCARTE + ["pleno"]
    vagas = [vaga("Desenvolvedor Backend Pleno")]

    assert filtrar_por_titulo(vagas, FOCO, descarte) == []


def test_pleno_tambem_derruba_vagas_pleno_barra_senior():
    """Consequencia documentada: 'Pleno/Senior' contem 'pleno' e sai junto.

    Se isso incomodar, remova "pleno" de termos_descarte e confie no
    score_minimo para separar — a LLM ja penaliza vaga abaixo da senioridade.
    """
    descarte = DESCARTE + ["pleno"]
    vagas = [vaga("Desenvolvedor Python Pleno/Senior")]

    assert filtrar_por_titulo(vagas, FOCO, descarte) == []


def test_senior_puro_continua_passando_com_pleno_no_descarte():
    descarte = DESCARTE + ["pleno"]
    vagas = [vaga("Desenvolvedor Backend Senior")]

    assert len(filtrar_por_titulo(vagas, FOCO, descarte)) == 1


# --- Descarte de vagas escritas em ingles (internacionais) ---

EN = """We are looking for a Senior Backend Developer to join our team.
You will be responsible for building custom themes and plugins, and you
should have strong experience with PHP and modern development workflows."""

PT = """Buscamos pessoa desenvolvedora Backend para atuar com PHP, temas e
plugins. E necessario ter experiencia com performance e SEO tecnico. A
contratacao e PJ e o trabalho e remoto para todo o Brasil."""


def config_base(**ajustes):
    config = {"titulos_foco": FOCO, "termos_descarte": DESCARTE,
              "max_chars_descricao": 1500, "max_vagas": 10}
    config.update(ajustes)
    return config


def test_vaga_com_descricao_em_ingles_e_descartada():
    vagas = [vaga("Dev Backend", description=EN)]

    assert aplicar_filtros(vagas, config_base()) == []


def test_vaga_com_descricao_em_portugues_passa():
    vagas = [vaga("Dev Backend", description=PT)]

    assert len(aplicar_filtros(vagas, config_base())) == 1


def test_descarte_por_idioma_pode_ser_desligado_no_config():
    vagas = [vaga("Dev Backend", description=EN)]

    resultado = aplicar_filtros(vagas, config_base(descartar_vagas_em_ingles=False))

    assert len(resultado) == 1


def test_descarte_por_idioma_roda_antes_do_limite_de_vagas():
    """O max_vagas nao pode ser gasto com vagas que seriam descartadas."""
    vagas = ([vaga("Dev Backend " + str(i), description=EN, job_id=str(i))
              for i in range(5)]
             + [vaga("Dev Backend BR", description=PT, job_id="br")])

    resultado = aplicar_filtros(vagas, config_base(max_vagas=3))

    assert [v.job_id for v in resultado] == ["br"]


def test_descarte_por_idioma_roda_depois_do_filtro_de_titulo():
    """Vaga fora do foco sai antes, sem nem precisar checar idioma."""
    vagas = [vaga("Gerente Comercial", description=PT)]

    assert aplicar_filtros(vagas, config_base()) == []


def test_vaga_de_designer_e_descartada_pelo_titulo():
    """Caso real: 'Product Designer (Figma)' chegava no Telegram."""
    descarte = DESCARTE + ["designer", "design"]
    vagas = [vaga("Product Designer (Figma)"),
             vaga("UI Designer de Produto", job_id="2"),
             vaga("Desenvolvedor Backend Senior", job_id="3")]

    resultado = filtrar_por_titulo(vagas, FOCO, descarte)

    assert [v.job_id for v in resultado] == ["3"]
