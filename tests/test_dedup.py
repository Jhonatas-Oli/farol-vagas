"""Testes da deduplicacao.

O pipeline roda todo dia sobre praticamente as mesmas vagas. Sem isto, o
Telegram viraria spam diario do mesmo anuncio.
"""
import json

from dedup.store import carregar_vistos, filtrar_nao_vistos, registrar_vistos
from sources.base import Vaga


def vaga(job_id, url=None):
    return Vaga.criar(
        job_id=job_id, title="Dev Backend", company="ACME", location="Remoto",
        description="d", url=url or ("https://x/" + str(job_id)), source="apify",
    )


# --- Leitura ---


def test_arquivo_inexistente_devolve_conjunto_vazio(tmp_path):
    """Primeira execucao do projeto: ainda nao ha nada visto."""
    assert carregar_vistos(tmp_path / "nao_existe.json") == set()


def test_le_os_ids_ja_notificados(tmp_path):
    arquivo = tmp_path / "seen.json"
    arquivo.write_text(json.dumps(["a", "b"]), encoding="utf-8")

    assert carregar_vistos(arquivo) == {"a", "b"}


def test_arquivo_corrompido_nao_derruba_a_execucao(tmp_path):
    """Um commit interrompido pode deixar JSON quebrado; melhor recomecar vazio."""
    arquivo = tmp_path / "seen.json"
    arquivo.write_text("{isso nao e json", encoding="utf-8")

    assert carregar_vistos(arquivo) == set()


def test_arquivo_vazio_devolve_conjunto_vazio(tmp_path):
    arquivo = tmp_path / "seen.json"
    arquivo.write_text("", encoding="utf-8")

    assert carregar_vistos(arquivo) == set()


def test_arquivo_com_formato_inesperado_devolve_conjunto_vazio(tmp_path):
    arquivo = tmp_path / "seen.json"
    arquivo.write_text(json.dumps({"seen": ["a"]}), encoding="utf-8")

    assert carregar_vistos(arquivo) == set()


# --- Escrita ---


def test_registrar_cria_o_arquivo_quando_nao_existe(tmp_path):
    arquivo = tmp_path / "sub" / "seen.json"

    registrar_vistos(arquivo, ["a", "b"])

    assert carregar_vistos(arquivo) == {"a", "b"}


def test_registrar_preserva_os_ids_anteriores(tmp_path):
    arquivo = tmp_path / "seen.json"
    registrar_vistos(arquivo, ["a"])

    registrar_vistos(arquivo, ["b"])

    assert carregar_vistos(arquivo) == {"a", "b"}


def test_registrar_nao_duplica_id_ja_existente(tmp_path):
    arquivo = tmp_path / "seen.json"
    registrar_vistos(arquivo, ["a", "b"])

    registrar_vistos(arquivo, ["a"])

    assert json.loads(arquivo.read_text(encoding="utf-8")) == ["a", "b"]


def test_registrar_lista_vazia_nao_quebra(tmp_path):
    arquivo = tmp_path / "seen.json"

    registrar_vistos(arquivo, [])

    assert carregar_vistos(arquivo) == set()


def test_arquivo_e_gravado_legivel_para_o_diff_do_git(tmp_path):
    """O arquivo e commitado pelo Action; um id por linha deixa o diff limpo."""
    arquivo = tmp_path / "seen.json"

    registrar_vistos(arquivo, ["a", "b"])

    assert "\n" in arquivo.read_text(encoding="utf-8")


def test_mantem_apenas_os_ids_mais_recentes_ate_o_limite(tmp_path):
    """Sem teto, o arquivo cresceria para sempre e engordaria o repo."""
    arquivo = tmp_path / "seen.json"
    registrar_vistos(arquivo, [str(i) for i in range(10)], limite=5)

    vistos = json.loads(arquivo.read_text(encoding="utf-8"))

    assert vistos == ["5", "6", "7", "8", "9"], "descarta os mais antigos"


def test_limite_descarta_os_antigos_entre_execucoes(tmp_path):
    arquivo = tmp_path / "seen.json"
    registrar_vistos(arquivo, ["a", "b", "c"], limite=3)

    registrar_vistos(arquivo, ["d"], limite=3)

    assert json.loads(arquivo.read_text(encoding="utf-8")) == ["b", "c", "d"]


# --- Filtro ---


def test_filtra_vagas_ja_notificadas():
    vagas = [vaga("1"), vaga("2"), vaga("3")]

    novas = filtrar_nao_vistos(vagas, {"2"})

    assert [v.job_id for v in novas] == ["1", "3"]


def test_sem_nada_visto_todas_as_vagas_passam():
    vagas = [vaga("1"), vaga("2")]

    assert len(filtrar_nao_vistos(vagas, set())) == 2


def test_vaga_sem_job_id_e_deduplicada_pela_url():
    """jobspy nem sempre traz job_id; a URL serve de identidade."""
    vagas = [vaga("", url="https://x/abc")]

    assert filtrar_nao_vistos(vagas, {"https://x/abc"}) == []


def test_todas_vistas_devolve_lista_vazia():
    vagas = [vaga("1"), vaga("2")]

    assert filtrar_nao_vistos(vagas, {"1", "2"}) == []
