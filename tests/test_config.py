"""Testes do carregamento de configuracao.

Erro de config precisa aparecer na hora, com mensagem clara — descobrir que
`score_minimo` sumiu depois de gastar a cota da LLM seria caro.
"""
from pathlib import Path

import pytest
import yaml

from core.config import ConfigInvalida, carregar_config, carregar_segredos

RAIZ = Path(__file__).resolve().parent.parent


def escrever(tmp_path, dados):
    arquivo = tmp_path / "config.yaml"
    arquivo.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
    return arquivo


def config_minima():
    return {
        "candidato": {"nome": "Fulano", "link": "https://x"},
        "busca": {"keywords": ["Backend"], "location": "Brazil", "limite_por_fonte": 50},
        "fontes": {"ordem": ["apify"], "apify": {"actor_id": "a~b", "input_extra": {}}},
        "filtro": {"titulos_foco": ["backend"], "termos_descarte": ["lead"],
                   "max_chars_descricao": 1500, "max_vagas": 10},
        "score_minimo": 70,
        "llm": {"ordem": ["groq"], "groq": {"modelo": "m"}},
    }


# --- O config.yaml versionado precisa ser valido ---


def test_o_config_do_projeto_carrega_sem_erro():
    config = carregar_config(RAIZ / "config.yaml")

    assert config["score_minimo"] == 70
    assert config["filtro"]["titulos_foco"], "precisa ter ao menos um termo de foco"


def test_o_config_do_projeto_mantem_java_com_espaco_no_descarte():
    """Se alguem 'arrumar' esse espaco, vagas de JavaScript somem silenciosamente."""
    config = carregar_config(RAIZ / "config.yaml")

    assert "java " in config["filtro"]["termos_descarte"]


def test_o_config_do_projeto_declara_as_tres_fontes_na_ordem_certa():
    config = carregar_config(RAIZ / "config.yaml")

    assert config["fontes"]["ordem"] == ["apify", "jsearch", "jobspy"]


# --- Validacao ---


def test_arquivo_inexistente_da_erro_claro(tmp_path):
    with pytest.raises(ConfigInvalida) as erro:
        carregar_config(tmp_path / "nao_existe.yaml")

    assert "não encontrado" in str(erro.value)


def test_secao_obrigatoria_ausente_da_erro_claro(tmp_path):
    dados = config_minima()
    del dados["filtro"]

    with pytest.raises(ConfigInvalida) as erro:
        carregar_config(escrever(tmp_path, dados))

    assert "filtro" in str(erro.value)


def test_yaml_invalido_da_erro_claro(tmp_path):
    arquivo = tmp_path / "config.yaml"
    arquivo.write_text("isso: [nao\n  fecha", encoding="utf-8")

    with pytest.raises(ConfigInvalida):
        carregar_config(arquivo)


def test_arquivo_vazio_da_erro_claro(tmp_path):
    arquivo = tmp_path / "config.yaml"
    arquivo.write_text("", encoding="utf-8")

    with pytest.raises(ConfigInvalida):
        carregar_config(arquivo)


# --- Defaults ---


def test_secoes_opcionais_ganham_valores_padrao(tmp_path):
    config = carregar_config(escrever(tmp_path, config_minima()))

    assert config["http"]["timeout"] == 30
    assert config["http"]["tentativas"] == 2
    assert config["dedup"]["arquivo"] == "dedup/seen_jobs.json"


def test_valores_informados_vencem_os_padroes(tmp_path):
    dados = config_minima()
    dados["http"] = {"timeout": 90}

    config = carregar_config(escrever(tmp_path, dados))

    assert config["http"]["timeout"] == 90
    assert config["http"]["tentativas"] == 2, "os demais padroes continuam valendo"


def test_fonte_sem_bloco_proprio_recebe_dicionario_vazio(tmp_path):
    """Permite listar uma fonte na ordem sem precisar declarar opcoes dela."""
    dados = config_minima()
    dados["fontes"]["ordem"] = ["apify", "jobspy"]

    config = carregar_config(escrever(tmp_path, dados))

    assert config["fontes"]["jobspy"] == {}


# --- Segredos ---


def test_segredos_vem_do_ambiente(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "tok-apify")
    monkeypatch.setenv("GROQ_API_KEY", "tok-groq")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok-tg")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")

    segredos = carregar_segredos()

    assert segredos["APIFY_TOKEN"] == "tok-apify"
    assert segredos["GROQ_API_KEY"] == "tok-groq"
    assert segredos["TELEGRAM_CHAT_ID"] == "123"


def test_segredo_ausente_vira_string_vazia_e_nao_none(monkeypatch):
    """A fonte correspondente se declara indisponivel em vez de quebrar."""
    # Neutraliza a leitura do .env: o load_dotenv() localiza o arquivo real do
    # projeto pelo caminho do modulo (nao pelo cwd), o que tornaria o cenario
    # "chave ausente" inalcancavel na maquina de quem ja configurou o projeto.
    monkeypatch.setattr("core.config.load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("JSEARCH_API_KEY", raising=False)

    assert carregar_segredos()["JSEARCH_API_KEY"] == ""


def test_todas_as_chaves_documentadas_aparecem_nos_segredos(monkeypatch):
    esperadas = {"APIFY_TOKEN", "JSEARCH_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY",
                 "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"}

    assert esperadas <= set(carregar_segredos())


def test_env_example_documenta_exatamente_as_chaves_usadas():
    """Evita o classico: adicionar um segredo e esquecer de documentar."""
    texto = (RAIZ / ".env.example").read_text(encoding="utf-8")

    for chave in carregar_segredos():
        assert chave in texto, f"{chave} nao esta documentada no .env.example"


# --- Filtros pedidos pelo usuario ---


def test_config_descarta_vagas_plenas():
    config = carregar_config(RAIZ / "config.yaml")

    assert "pleno" in config["filtro"]["termos_descarte"]
    assert "plena" in config["filtro"]["termos_descarte"]


def test_config_liga_o_descarte_de_vagas_com_ingles_avancado():
    config = carregar_config(RAIZ / "config.yaml")

    assert config["descartar_ingles_avancado"] is True


def test_config_descarta_outras_carreiras_por_padrao():
    """O LinkedIn mistura muito funcao tecnica com funcao de outra area."""
    descarte = carregar_config(RAIZ / "config.yaml")["filtro"]["termos_descarte"]

    for termo in ["designer", "ux", "marketing", "recrutador"]:
        assert termo in descarte


def test_config_liga_o_descarte_de_vagas_em_ingles():
    config = carregar_config(RAIZ / "config.yaml")

    assert config["filtro"]["descartar_vagas_em_ingles"] is True


def test_config_traz_um_perfil_de_exemplo_preenchido():
    """Quem clona o projeto precisa de um exemplo concreto para adaptar."""
    perfil = carregar_config(RAIZ / "config.yaml")["candidato"]["perfil"]

    assert len(perfil) > 200, "o perfil de exemplo esta curto demais para orientar"
    assert "LACUNAS" in perfil, "o exemplo precisa mostrar a secao de lacunas"


def test_config_deixa_nome_e_link_como_placeholder():
    """Nada de dado pessoal de ninguem no repositorio publico."""
    candidato = carregar_config(RAIZ / "config.yaml")["candidato"]

    assert "PREENCHER" in candidato["nome"]
    assert "PREENCHER" in candidato["link"]
