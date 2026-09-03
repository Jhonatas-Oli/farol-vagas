"""Testes do pipeline completo (main.py), com fontes, LLM e Telegram dublados.

O que estes testes protegem: a ordem e as condicionais das 7 etapas. Em
especial o corte de score, que existe para NAO gastar cota gerando carta de
vaga reprovada, e a deduplicacao, que roda antes da LLM pelo mesmo motivo.
"""
import json

import pytest

from main import rodar_pipeline
from sources.base import CotaEsgotada, FalhaTecnica, Vaga


class AvaliadorFalso:
    """Dubla o Avaliador: devolve scores roteirizados e registra as chamadas."""

    def __init__(self, scores_por_titulo=None, score_padrao=80, carta="Carta gerada."):
        self.scores_por_titulo = scores_por_titulo or {}
        self.score_padrao = score_padrao
        self.carta = carta
        self.pontuadas = []
        self.cartas_pedidas = []

    def pontuar(self, vaga):
        self.pontuadas.append(vaga.title)
        score = self.scores_por_titulo.get(vaga.title, self.score_padrao)
        return {
            "score": score,
            "pontos_fortes": ["Backend"],
            "requisitos_faltantes": ["Terraform"],
            "resumo_vaga": "Resumo da " + vaga.title,
        }

    def gerar_carta(self, vaga, *, resumo_vaga, pontos_fortes, nome, link):
        self.cartas_pedidas.append(vaga.title)
        return self.carta


class NotificadorFalso:
    def __init__(self, falhar=False):
        self.falhar = falhar
        self.vagas_enviadas = []
        self.erros_enviados = []

    def enviar_vaga(self, vaga):
        self.vagas_enviadas.append(vaga)
        return not self.falhar

    def enviar_erro(self, texto):
        self.erros_enviados.append(texto)
        return True


def config_teste(tmp_path, **ajustes):
    config = {
        "candidato": {"nome": "Fulano", "link": "https://linkedin.com/in/fulano"},
        "busca": {"keywords": ["Backend"], "location": "Brazil", "limite_por_fonte": 50},
        "filtro": {
            "titulos_foco": ["backend", "python"],
            "termos_descarte": ["lead", "junior"],
            "max_chars_descricao": 1500,
            "max_vagas": 10,
        },
        "score_minimo": 70,
        "dedup": {"arquivo": str(tmp_path / "seen.json"), "limite_historico": 2000},
    }
    config.update(ajustes)
    return config


def vaga(title, job_id):
    return Vaga.criar(job_id=job_id, title=title, company="ACME", location="Remoto",
                      description="d", url="https://x/" + job_id, source="apify")


def rodar(tmp_path, vagas, avaliador, notificador, **ajustes_config):
    return rodar_pipeline(
        config=config_teste(tmp_path, **ajustes_config),
        buscar=lambda: (vagas, ["apify"]),
        avaliador=avaliador,
        notificador=notificador,
    )


# --- Caminho feliz ---


def test_vaga_aprovada_gera_carta_e_e_enviada(tmp_path):
    avaliador = AvaliadorFalso(score_padrao=88)
    notificador = NotificadorFalso()

    estatisticas = rodar(tmp_path, [vaga("Dev Backend", "1")], avaliador, notificador)

    assert avaliador.cartas_pedidas == ["Dev Backend"]
    assert len(notificador.vagas_enviadas) == 1
    enviada = notificador.vagas_enviadas[0]
    assert enviada.score == 88
    assert enviada.carta == "Carta gerada."
    assert enviada.title == "Dev Backend"
    assert estatisticas["enviadas"] == 1


def test_mensagem_leva_resumo_pontos_fortes_e_lacunas_da_ia(tmp_path):
    notificador = NotificadorFalso()

    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(), notificador)

    enviada = notificador.vagas_enviadas[0]
    assert enviada.resumo_vaga == "Resumo da Dev Backend"
    assert enviada.pontos_fortes == ["Backend"]
    assert enviada.requisitos_faltantes == ["Terraform"]


def test_carta_recebe_o_nome_e_o_link_do_config(tmp_path):
    """Assinatura da carta vem do config.yaml, nunca hardcoded."""
    recebidos = {}

    class AvaliadorEspiao(AvaliadorFalso):
        def gerar_carta(self, vaga, *, resumo_vaga, pontos_fortes, nome, link):
            recebidos.update({"nome": nome, "link": link})
            return "carta"

    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorEspiao(), NotificadorFalso())

    assert recebidos == {"nome": "Fulano", "link": "https://linkedin.com/in/fulano"}


# --- Etapa 5: corte de score ---


def test_vaga_abaixo_do_score_minimo_nao_gera_carta_nem_envio(tmp_path):
    """Gerar carta de vaga reprovada seria desperdicio de cota da LLM."""
    avaliador = AvaliadorFalso(score_padrao=65)
    notificador = NotificadorFalso()

    estatisticas = rodar(tmp_path, [vaga("Dev Backend", "1")], avaliador, notificador)

    assert avaliador.pontuadas == ["Dev Backend"], "a vaga foi pontuada"
    assert avaliador.cartas_pedidas == [], "mas nao gastou tokens com a carta"
    assert notificador.vagas_enviadas == []
    assert estatisticas["aprovadas"] == 0


def test_score_exatamente_no_minimo_e_aprovado(tmp_path):
    notificador = NotificadorFalso()

    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(score_padrao=70),
          notificador)

    assert len(notificador.vagas_enviadas) == 1


def test_apenas_as_vagas_acima_do_corte_sao_enviadas(tmp_path):
    avaliador = AvaliadorFalso(scores_por_titulo={
        "Dev Backend A": 90, "Dev Backend B": 40, "Dev Python C": 75})
    notificador = NotificadorFalso()

    rodar(tmp_path, [vaga("Dev Backend A", "1"), vaga("Dev Backend B", "2"),
                     vaga("Dev Python C", "3")], avaliador, notificador)

    assert sorted(v.title for v in notificador.vagas_enviadas) == \
        ["Dev Backend A", "Dev Python C"]


def test_score_minimo_do_config_e_respeitado(tmp_path):
    notificador = NotificadorFalso()

    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(score_padrao=60),
          notificador, score_minimo=50)

    assert len(notificador.vagas_enviadas) == 1


# --- Etapa 2: filtro de titulo ---


def test_vaga_com_termo_de_descarte_nao_chega_na_llm(tmp_path):
    """O filtro barato roda antes da IA, justamente para nao gastar tokens."""
    avaliador = AvaliadorFalso()

    rodar(tmp_path, [vaga("Tech Lead Backend", "1")], avaliador, NotificadorFalso())

    assert avaliador.pontuadas == []


def test_vaga_fora_do_foco_nao_chega_na_llm(tmp_path):
    avaliador = AvaliadorFalso()

    rodar(tmp_path, [vaga("Analista de Marketing", "1")], avaliador, NotificadorFalso())

    assert avaliador.pontuadas == []


def test_nenhuma_vaga_apos_o_filtro_nao_envia_nada(tmp_path):
    notificador = NotificadorFalso()

    estatisticas = rodar(tmp_path, [vaga("Gerente de Vendas", "1")],
                         AvaliadorFalso(), notificador)

    assert notificador.vagas_enviadas == []
    assert notificador.erros_enviados == [], "ausencia de vaga nao e erro"
    assert estatisticas["filtradas"] == 0


# --- Etapa 8: deduplicacao ---


def test_vaga_ja_notificada_nao_e_reenviada(tmp_path):
    notificador = NotificadorFalso()
    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(), notificador)

    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(), notificador)

    assert len(notificador.vagas_enviadas) == 1, "a segunda execucao nao repete a vaga"


def test_vaga_ja_vista_nao_e_reavaliada_pela_llm(tmp_path):
    """A dedup roda ANTES do scoring: reavaliar todo dia queimaria a cota."""
    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(), NotificadorFalso())

    avaliador = AvaliadorFalso()
    rodar(tmp_path, [vaga("Dev Backend", "1")], avaliador, NotificadorFalso())

    assert avaliador.pontuadas == []


def test_vaga_reprovada_no_score_tambem_entra_no_historico(tmp_path):
    """Sem isso, a mesma vaga reprovada seria repontuada todo santo dia."""
    avaliador = AvaliadorFalso(score_padrao=40)
    rodar(tmp_path, [vaga("Dev Backend", "1")], avaliador, NotificadorFalso())

    segundo = AvaliadorFalso(score_padrao=40)
    rodar(tmp_path, [vaga("Dev Backend", "1")], segundo, NotificadorFalso())

    assert segundo.pontuadas == []


def test_vaga_com_score_zero_por_falha_da_llm_nao_entra_no_historico(tmp_path):
    """Score 0 significa 'nao consegui avaliar' — merece nova chance amanha."""
    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(score_padrao=0),
          NotificadorFalso())

    avaliador = AvaliadorFalso(score_padrao=85)
    notificador = NotificadorFalso()
    rodar(tmp_path, [vaga("Dev Backend", "1")], avaliador, notificador)

    assert avaliador.pontuadas == ["Dev Backend"]
    assert len(notificador.vagas_enviadas) == 1


def test_vaga_que_falhou_no_envio_nao_entra_no_historico(tmp_path):
    """Telegram fora do ar nao pode fazer a vaga sumir para sempre."""
    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(),
          NotificadorFalso(falhar=True))

    notificador = NotificadorFalso()
    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(), notificador)

    assert len(notificador.vagas_enviadas) == 1


def test_historico_e_gravado_no_arquivo_configurado(tmp_path):
    arquivo = tmp_path / "seen.json"

    rodar(tmp_path, [vaga("Dev Backend", "1")], AvaliadorFalso(), NotificadorFalso())

    assert json.loads(arquivo.read_text(encoding="utf-8")) == ["1"]


# --- Falhas ---


def test_todas_as_fontes_falhando_dispara_alerta_no_telegram(tmp_path):
    """Nunca falhar em silencio: o usuario precisa saber que a busca morreu."""
    from sources.orquestrador import TodasFontesFalharam

    def buscar():
        raise TodasFontesFalharam("apify: cota | jsearch: 500 | jobspy: indisponivel")

    notificador = NotificadorFalso()
    estatisticas = rodar_pipeline(
        config=config_teste(tmp_path), buscar=buscar,
        avaliador=AvaliadorFalso(), notificador=notificador,
    )

    assert len(notificador.erros_enviados) == 1
    assert "apify" in notificador.erros_enviados[0]
    assert estatisticas["enviadas"] == 0


def test_falha_ao_enviar_uma_vaga_nao_impede_as_demais(tmp_path):
    class NotificadorInstavel(NotificadorFalso):
        def enviar_vaga(self, vaga):
            self.vagas_enviadas.append(vaga)
            return vaga.job_id != "1"

    notificador = NotificadorInstavel()

    estatisticas = rodar(tmp_path, [vaga("Dev Backend A", "1"), vaga("Dev Backend B", "2")],
                         AvaliadorFalso(), notificador)

    assert len(notificador.vagas_enviadas) == 2, "tentou as duas"
    assert estatisticas["enviadas"] == 1, "apenas uma teve sucesso"


def test_estatisticas_reportam_cada_etapa(tmp_path):
    avaliador = AvaliadorFalso(scores_por_titulo={"Dev Backend A": 90,
                                                  "Dev Backend B": 20})

    estatisticas = rodar(tmp_path, [vaga("Dev Backend A", "1"),
                                    vaga("Dev Backend B", "2"),
                                    vaga("Gerente Comercial", "3")],
                         avaliador, NotificadorFalso())

    assert estatisticas["encontradas"] == 3
    assert estatisticas["filtradas"] == 2
    assert estatisticas["novas"] == 2
    assert estatisticas["aprovadas"] == 1
    assert estatisticas["enviadas"] == 1
    assert estatisticas["fontes"] == ["apify"]


# --- Corte por exigencia de ingles avancado ---
# O candidato le/escreve ingles tecnico mas nao e fluente em conversacao:
# vaga que exige C1 falado nao deve nem gerar carta.


class AvaliadorComIngles(AvaliadorFalso):
    """Avaliador que marca a exigencia de ingles nas vagas escolhidas."""

    def __init__(self, exigem_ingles=(), **kwargs):
        super().__init__(**kwargs)
        self.exigem_ingles = set(exigem_ingles)

    def pontuar(self, vaga):
        resultado = super().pontuar(vaga)
        resultado["exige_ingles_avancado"] = vaga.title in self.exigem_ingles
        return resultado


def test_vaga_que_exige_ingles_avancado_nao_gera_carta_nem_envio(tmp_path):
    avaliador = AvaliadorComIngles(exigem_ingles=["Dev Backend"], score_padrao=95)
    notificador = NotificadorFalso()

    estatisticas = rodar(tmp_path, [vaga("Dev Backend", "1")], avaliador, notificador)

    assert avaliador.cartas_pedidas == [], "nao gasta tokens com vaga inviavel"
    assert notificador.vagas_enviadas == []
    assert estatisticas["aprovadas"] == 0


def test_vaga_com_score_alto_sem_exigencia_de_ingles_continua_passando(tmp_path):
    """O filtro nao pode derrubar quem so cita ingles tecnico."""
    notificador = NotificadorFalso()

    rodar(tmp_path, [vaga("Dev Backend", "1")],
          AvaliadorComIngles(exigem_ingles=[], score_padrao=95), notificador)

    assert len(notificador.vagas_enviadas) == 1


def test_apenas_a_vaga_com_ingles_obrigatorio_e_descartada(tmp_path):
    avaliador = AvaliadorComIngles(exigem_ingles=["Dev Backend B"], score_padrao=90)
    notificador = NotificadorFalso()

    rodar(tmp_path, [vaga("Dev Backend A", "1"), vaga("Dev Backend B", "2")],
          avaliador, notificador)

    assert [v.title for v in notificador.vagas_enviadas] == ["Dev Backend A"]


def test_vaga_descartada_por_ingles_entra_no_historico(tmp_path):
    """Ja foi avaliada: repontuar amanha so queimaria cota."""
    rodar(tmp_path, [vaga("Dev Backend", "1")],
          AvaliadorComIngles(exigem_ingles=["Dev Backend"], score_padrao=90),
          NotificadorFalso())

    segundo = AvaliadorComIngles(exigem_ingles=["Dev Backend"], score_padrao=90)
    rodar(tmp_path, [vaga("Dev Backend", "1")], segundo, NotificadorFalso())

    assert segundo.pontuadas == []


def test_estatisticas_contam_as_descartadas_por_ingles(tmp_path):
    avaliador = AvaliadorComIngles(exigem_ingles=["Dev Backend B"], score_padrao=90)

    estatisticas = rodar(tmp_path, [vaga("Dev Backend A", "1"), vaga("Dev Backend B", "2")],
                         avaliador, NotificadorFalso())

    assert estatisticas["descartadas_por_ingles"] == 1


def test_filtro_de_ingles_pode_ser_desligado_no_config(tmp_path):
    """Se o usuario melhorar o ingles, basta virar a chave no config.yaml."""
    avaliador = AvaliadorComIngles(exigem_ingles=["Dev Backend"], score_padrao=90)
    notificador = NotificadorFalso()

    rodar(tmp_path, [vaga("Dev Backend", "1")], avaliador, notificador,
          descartar_ingles_avancado=False)

    assert len(notificador.vagas_enviadas) == 1
