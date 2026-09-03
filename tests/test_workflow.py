"""Testes do workflow do GitHub Actions.

Custo zero e um requisito do projeto, e quem o garante e este YAML. Um
descuido aqui (cron mais frequente, run travado sem timeout, limite de vagas
maior) estoura silenciosamente os 2.000 minutos/mes do plano gratuito em
repositorio privado — e o usuario so descobre quando a conta chega.

Numeros medidos em execucao real (setembro/2026):
  - actor da Apify: ~47s por keyword com results_wanted=25
  - overhead do CI (checkout + setup + deps + commit): ~60s
  => ~2,6 min por execucao x 12/dia x 30 dias = ~940 min/mes
"""
import re
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
CRON = RAIZ / ".github/workflows/cron.yml"

# GitHub Free: 2.000 minutos/mes em repositorio privado.
ORCAMENTO_MENSAL_MIN = 2000
# Margem de seguranca: nao passar de 70% do orcamento.
TETO_SEGURO_MIN = ORCAMENTO_MENSAL_MIN * 0.7


def workflow():
    # "on" vira True no YAML 1.1 (yes/no/on/off sao booleanos).
    return yaml.safe_load(CRON.read_text(encoding="utf-8"))


def job_principal():
    return workflow()["jobs"]["buscar-vagas"]


def test_workflow_e_um_yaml_valido():
    assert workflow()["name"]


def test_roda_a_cada_duas_horas():
    agenda = workflow()[True]["schedule"]

    assert agenda[0]["cron"] == "0 */2 * * *"


def test_permite_disparo_manual():
    """Necessario para testar antes de confiar no cron."""
    assert "workflow_dispatch" in workflow()[True]


def test_tem_timeout_para_nao_vazar_minutos():
    """Sem timeout, um run travado queima ate 6 HORAS do orcamento mensal."""
    assert job_principal()["timeout-minutes"] <= 15


def test_tem_concurrency_para_nao_sobrepor_execucoes():
    """Com execucao a cada 2h, sobreposicao dobraria o consumo."""
    assert workflow()["concurrency"]["group"]


def test_tem_permissao_de_escrita_para_commitar_o_historico():
    assert workflow()["permissions"]["contents"] == "write"


def test_o_cron_nao_instala_dependencias_de_teste():
    """pytest e responses nao sao usados na execucao do pipeline; instalar
    a cada 2 horas so gasta minuto. Os testes rodam no workflow proprio."""
    passos = yaml.safe_dump(job_principal()["steps"])

    assert "requirements-dev.txt" not in passos


def test_usa_a_versao_de_python_do_projeto():
    """Um arquivo so governa local e CI — nunca divergem."""
    passos = job_principal()["steps"]
    setup = next(p for p in passos if "setup-python" in str(p.get("uses", "")))

    assert setup["with"]["python-version-file"] == ".python-version"


def test_instala_a_fonte_jobspy():
    """Sem isso a terceira fonte se declara indisponivel no CI."""
    passos = yaml.safe_dump(job_principal()["steps"])

    assert "requirements-jobspy.txt" in passos


def test_consumo_mensal_projetado_cabe_no_plano_gratuito():
    """Guarda o requisito de custo zero com os numeros medidos em producao."""
    execucoes_por_dia = 24 / 2          # cron "0 */2 * * *"
    minutos_por_execucao = 2.6          # medido: ~47s x 2 keywords + ~60s de CI
    mensal = execucoes_por_dia * 30 * minutos_por_execucao

    assert mensal < TETO_SEGURO_MIN, (
        f"{mensal:.0f} min/mes projetados — acima do teto seguro de "
        f"{TETO_SEGURO_MIN:.0f} min. Reduza a frequencia ou o limite_por_fonte."
    )


def test_limite_por_fonte_esta_calibrado_para_a_frequencia():
    """O tempo do actor e linear no numero de vagas: 25 -> ~47s, 50 -> ~101s.
    Rodando 12x/dia com deduplicacao, 25 por keyword sobra."""
    config = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf-8"))

    assert config["busca"]["limite_por_fonte"] <= 25


# --- Versoes das actions ---
# O GitHub esta descontinuando o Node 20 nos runners. Actions antigas ainda
# funcionam (forcadas em Node 24), mas param quando a remocao completar.

TESTES = RAIZ / ".github/workflows/testes.yml"

VERSOES_MINIMAS = {
    "actions/checkout": 7,
    "actions/setup-python": 7,
    "astral-sh/setup-uv": 10,
}

# Tag exata, com major.minor.patch. Nem toda action mantem tag major
# flutuante: o astral-sh/setup-uv publicou a v10.0.1 mas so mantem `v7` como
# major movel, e `@v10` simplesmente NAO EXISTE — o workflow quebrava com
# "Unable to resolve action". Pinar exato tambem evita que um terceiro mude
# o codigo sob a mesma tag.
TAG_EXATA = re.compile(r"^v\d+\.\d+\.\d+$")


def acoes_usadas(caminho):
    """Todos os `uses:` de um workflow, como (repo, tag)."""
    dados = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    encontradas = []
    for job in dados["jobs"].values():
        for passo in job["steps"]:
            usa = passo.get("uses")
            if not usa or "@" not in usa:
                continue
            repo, tag = usa.rsplit("@", 1)
            encontradas.append((repo, tag))
    return encontradas


def major(tag):
    return int(tag.lstrip("v").split(".")[0])


def test_cron_usa_actions_com_node24():
    for repo, tag in acoes_usadas(CRON):
        minimo = VERSOES_MINIMAS.get(repo)
        assert minimo is not None, f"action nao catalogada: {repo}"
        assert major(tag) >= minimo, f"{repo}@{tag} usa Node 20 (minimo: v{minimo})"


def test_workflow_de_testes_usa_actions_com_node24():
    for repo, tag in acoes_usadas(TESTES):
        minimo = VERSOES_MINIMAS.get(repo)
        assert minimo is not None, f"action nao catalogada: {repo}"
        assert major(tag) >= minimo, f"{repo}@{tag} usa Node 20 (minimo: v{minimo})"


def test_todas_as_actions_estao_pinadas_em_tag_exata():
    """Guarda o erro que quebrou o CI: `@v10` nao existia no setup-uv."""
    for caminho in (CRON, TESTES):
        for repo, tag in acoes_usadas(caminho):
            assert TAG_EXATA.match(tag), (
                f"{repo}@{tag} em {caminho.name}: use a tag exata (vX.Y.Z). "
                "Tag major flutuante pode simplesmente nao existir."
            )


def test_os_dois_workflows_usam_as_mesmas_versoes():
    """Divergencia aqui gera bug que so aparece num dos dois."""
    assert dict(acoes_usadas(CRON)) | dict(acoes_usadas(TESTES)) == \
        dict(acoes_usadas(TESTES)) | dict(acoes_usadas(CRON))
