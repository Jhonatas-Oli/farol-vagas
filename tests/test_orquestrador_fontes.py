"""Testes da cascata de fallback entre fontes — o requisito central do projeto.

A regra: tenta as fontes na ordem configurada e só passa para a próxima
quando a atual falha ou estoura cota. Se todas falharem, ninguém engole o
erro em silêncio.
"""
import logging

import pytest

from sources.base import CotaEsgotada, FalhaTecnica
from sources.orquestrador import OrquestradorDeFontes, TodasFontesFalharam

BUSCA = {"keywords": ["Desenvolvedor Backend"], "location": "Brazil", "limite": 50}


def buscar(fontes, **kwargs):
    parametros = {**BUSCA, **kwargs}
    return OrquestradorDeFontes(fontes).buscar(**parametros)


def test_usa_a_primeira_fonte_e_nao_chama_as_seguintes(fonte_falsa):
    primeira = fonte_falsa("apify", vagas=[{"job_id": "1"}])
    segunda = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    vagas, fontes_usadas = buscar([primeira, segunda])

    assert [v.job_id for v in vagas] == ["1"]
    assert fontes_usadas == ["apify"]
    assert len(primeira.chamadas) == 1
    assert segunda.chamadas == [], "a 2a fonte nao deve ser tocada se a 1a respondeu"


def test_repassa_keyword_location_e_limite_para_a_fonte(fonte_falsa):
    primeira = fonte_falsa("apify", vagas=[{"job_id": "1"}])

    buscar([primeira], keywords=["Backend Python"], location="Remote", limite=25)

    assert primeira.chamadas[0] == {
        "keywords": "Backend Python",
        "location": "Remote",
        "limite": 25,
    }


def test_cota_esgotada_na_primeira_cai_para_a_segunda(fonte_falsa):
    primeira = fonte_falsa("apify", erro=CotaEsgotada("HTTP 429"))
    segunda = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    vagas, fontes_usadas = buscar([primeira, segunda])

    assert [v.job_id for v in vagas] == ["2"]
    assert fontes_usadas == ["jsearch"]
    assert len(segunda.chamadas) == 1


def test_falha_tecnica_na_primeira_cai_para_a_segunda(fonte_falsa):
    primeira = fonte_falsa("apify", erro=FalhaTecnica("timeout"))
    segunda = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    vagas, fontes_usadas = buscar([primeira, segunda])

    assert [v.job_id for v in vagas] == ["2"]
    assert fontes_usadas == ["jsearch"]


def test_resposta_vazia_inesperada_e_tratada_como_falha_e_cai_para_a_proxima(fonte_falsa):
    """Fonte que responde 200 com zero vagas provavelmente esta quebrada."""
    primeira = fonte_falsa("apify", vagas=[])
    segunda = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    vagas, fontes_usadas = buscar([primeira, segunda])

    assert [v.job_id for v in vagas] == ["2"]
    assert fontes_usadas == ["jsearch"]


def test_fonte_indisponivel_e_pulada_sem_ser_chamada(fonte_falsa):
    """E o caso do jobspy sem a lib instalada (Python 3.14)."""
    primeira = fonte_falsa("jobspy", disponivel=False)
    segunda = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    vagas, fontes_usadas = buscar([primeira, segunda])

    assert [v.job_id for v in vagas] == ["2"]
    assert primeira.chamadas == [], "fonte indisponivel nao deve ser chamada"


def test_erro_inesperado_na_fonte_nao_derruba_o_pipeline(fonte_falsa):
    """Uma fonte pode quebrar de um jeito nao previsto (mudanca de payload)."""
    primeira = fonte_falsa("apify", erro=ValueError("payload mudou"))
    segunda = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    vagas, _ = buscar([primeira, segunda])

    assert [v.job_id for v in vagas] == ["2"]


def test_cai_ate_a_terceira_fonte_quando_as_duas_primeiras_falham(fonte_falsa):
    primeira = fonte_falsa("apify", erro=CotaEsgotada("429"))
    segunda = fonte_falsa("jsearch", erro=CotaEsgotada("402"))
    terceira = fonte_falsa("jobspy", vagas=[{"job_id": "3"}])

    vagas, fontes_usadas = buscar([primeira, segunda, terceira])

    assert [v.job_id for v in vagas] == ["3"]
    assert fontes_usadas == ["jobspy"]


def test_todas_as_fontes_falhando_levanta_erro_explicito(fonte_falsa):
    """Nada de falhar em silencio: o main converte isso em alerta no Telegram."""
    fontes = [
        fonte_falsa("apify", erro=CotaEsgotada("429")),
        fonte_falsa("jsearch", erro=FalhaTecnica("500")),
        fonte_falsa("jobspy", erro=FalhaTecnica("timeout")),
    ]

    with pytest.raises(TodasFontesFalharam) as erro:
        buscar(fontes)

    assert "apify" in str(erro.value)
    assert "jsearch" in str(erro.value)
    assert "jobspy" in str(erro.value)


def test_nenhuma_fonte_disponivel_tambem_levanta_erro_explicito(fonte_falsa):
    fontes = [fonte_falsa("apify", disponivel=False), fonte_falsa("jobspy", disponivel=False)]

    with pytest.raises(TodasFontesFalharam):
        buscar(fontes)


def test_a_ordem_da_lista_de_fontes_e_respeitada(fonte_falsa):
    """Inverter a ordem no config muda quem e chamado primeiro."""
    apify = fonte_falsa("apify", vagas=[{"job_id": "1"}])
    jsearch = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    _, fontes_usadas = buscar([jsearch, apify])

    assert fontes_usadas == ["jsearch"]
    assert apify.chamadas == []


def test_cada_vaga_carrega_o_nome_da_fonte_que_a_trouxe(fonte_falsa):
    fontes = [
        fonte_falsa("apify", erro=CotaEsgotada("429")),
        fonte_falsa("jsearch", vagas=[{"job_id": "2"}, {"job_id": "3"}]),
    ]

    vagas, _ = buscar(fontes)

    assert {v.source for v in vagas} == {"jsearch"}


# --- Memoria entre as rodadas de keywords ---


def test_roda_uma_busca_por_keyword_e_junta_os_resultados(fonte_falsa):
    apify = fonte_falsa("apify", vagas=[{"job_id": "1"}])

    buscar([apify], keywords=["Desenvolvedor Backend", "Backend Python"])

    assert len(apify.chamadas) == 2
    assert [c["keywords"] for c in apify.chamadas] == [
        "Desenvolvedor Backend",
        "Backend Python",
    ]


def test_vagas_repetidas_entre_keywords_aparecem_uma_vez_so(fonte_falsa):
    """As duas rodadas de busca trazem a mesma vaga; ela nao pode duplicar."""
    apify = fonte_falsa("apify", vagas=[{"job_id": "1"}, {"job_id": "2"}])

    vagas, _ = buscar([apify], keywords=["Desenvolvedor Backend", "Backend Python"])

    assert [v.job_id for v in vagas] == ["1", "2"]


def test_fonte_com_cota_esgotada_nao_e_tentada_de_novo_na_proxima_keyword(fonte_falsa):
    """Cota nao volta no meio da execucao — insistir so queima tempo."""
    apify = fonte_falsa("apify", erro=CotaEsgotada("429"))
    jsearch = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    buscar([apify, jsearch], keywords=["Desenvolvedor Backend", "Backend Python"])

    assert len(apify.chamadas) == 1, "nao deve reinsistir numa fonte sem cota"
    assert len(jsearch.chamadas) == 2


def test_falha_tecnica_pontual_nao_marca_a_fonte_como_morta(fonte_falsa):
    """Falha transitoria: vale tentar de novo na keyword seguinte."""
    apify = fonte_falsa(
        "apify", vagas=[{"job_id": "1"}], erros_por_chamada=[FalhaTecnica("timeout"), None]
    )
    jsearch = fonte_falsa("jsearch", vagas=[{"job_id": "2"}])

    vagas, fontes_usadas = buscar(
        [apify, jsearch], keywords=["Desenvolvedor Backend", "Backend Python"]
    )

    assert len(apify.chamadas) == 2
    assert sorted(fontes_usadas) == ["apify", "jsearch"]
    assert {v.job_id for v in vagas} == {"1", "2"}


def test_registra_em_log_qual_fonte_foi_usada(fonte_falsa, caplog):
    caplog.set_level(logging.INFO)

    buscar(
        [
            fonte_falsa("apify", erro=CotaEsgotada("429")),
            fonte_falsa("jsearch", vagas=[{"job_id": "2"}]),
        ]
    )

    registro = caplog.text
    assert "jsearch" in registro
    assert "apify" in registro


def test_mensagem_de_erro_nao_repete_a_mesma_falha_a_cada_keyword(fonte_falsa):
    """Com 2 keywords, a lista saia com cada fonte duas vezes no alerta."""
    fontes = [fonte_falsa("apify", erro=CotaEsgotada("429")),
              fonte_falsa("jsearch", erro=FalhaTecnica("500"))]

    with pytest.raises(TodasFontesFalharam) as erro:
        buscar(fontes, keywords=["Desenvolvedor Backend", "Backend Python"])

    mensagem = str(erro.value)
    assert mensagem.count("apify") == 1
    assert mensagem.count("jsearch") == 1
