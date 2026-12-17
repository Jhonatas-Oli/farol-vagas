"""Farol de Vagas — orquestrador do pipeline diário.

As 7 etapas, na ordem:

1. Busca nas fontes com fallback em cascata (Apify -> JSearch -> jobspy)
2. Filtro por título em Python puro + corte da descrição
3. (dedup)  remove vagas já notificadas — roda ANTES da LLM de propósito,
            porque reavaliar todo dia a mesma vaga queimaria a cota gratuita
4. Score de aderência com LLM (Groq -> Gemini)
5. Estrutura os dados em VagaAvaliada
6. Corte por score mínimo
7. Carta de apresentação (só para as aprovadas) e envio no Telegram

Rode local com `python main.py`, ou `python main.py --dry-run` para ver as
mensagens no terminal sem mandar nada para o chat.
"""
import argparse
import logging
import sys

from core.config import ConfigInvalida, carregar_config, carregar_segredos
from core.log import configurar_log
from dedup.store import carregar_vistos, filtrar_nao_vistos, registrar_vistos
from filtros import aplicar_filtros
from llm.avaliador import Avaliador
from llm.gemini_client import ClienteGemini
from llm.groq_client import ClienteGroq
from llm.orquestrador import OrquestradorDeLLM
from modelos import VagaAvaliada
from notify.telegram import NotificadorTelegram
from sources.apify_source import FonteApify
from sources.jobspy_source import FonteJobspy
from sources.gupy_source import FonteGupy
from sources.publicas import FontePublica
from sources.jsearch_source import FonteJSearch
from sources.orquestrador import OrquestradorDeFontes, TodasFontesFalharam

log = logging.getLogger("farol")


# --- Montagem dos componentes a partir do config + segredos ---


def montar_fontes(config: dict, segredos: dict) -> list:
    """Instancia as fontes na ordem definida em `fontes.ordem`."""
    http = config["http"]
    opcoes_http = {"timeout": http["timeout"], "tentativas": http["tentativas"],
                   "backoff": http["backoff"]}
    fontes_config = config["fontes"]

    construtores = {
        "apify": lambda opcoes: FonteApify(
            token=segredos["APIFY_TOKEN"],
            actor_id=opcoes.get("actor_id", ""),
            input_extra=opcoes.get("input_extra", {}),
            input_map=opcoes.get("input_map"),
            # Um run de actor demora: timeout maior que o padrão.
            timeout=max(opcoes_http["timeout"], 120),
            tentativas=opcoes_http["tentativas"],
            backoff=opcoes_http["backoff"],
        ),
        "jsearch": lambda opcoes: FonteJSearch(
            api_key=segredos["JSEARCH_API_KEY"],
            date_posted=opcoes.get("date_posted", "week"),
            num_pages=opcoes.get("num_pages", 1),
            **opcoes_http,
        ),
        "empregare": lambda opcoes: FontePublica("empregare"),
        "joonow": lambda opcoes: FontePublica("joonow"),
        "gupy": lambda opcoes: FonteGupy(),
        "jobspy": lambda opcoes: FonteJobspy(
            sites=opcoes.get("sites", ["linkedin", "indeed"]),
            hours_old=opcoes.get("hours_old", 72),
            pais=opcoes.get("pais", "brazil"),
        ),
    }

    fontes = []
    for nome in fontes_config["ordem"]:
        construtor = construtores.get(nome)
        if construtor is None:
            log.warning("Fonte desconhecida no config: '%s' — ignorando", nome)
            continue
        fontes.append(construtor(fontes_config.get(nome, {})))

    return fontes


def montar_llm(config: dict, segredos: dict) -> OrquestradorDeLLM:
    """Instancia os provedores de LLM na ordem definida em `llm.ordem`."""
    http = config["http"]
    comuns = {"tentativas": http["tentativas"], "backoff": http["backoff"],
              "temperatura": config["llm"].get("temperatura", 0.3),
              # Geração de texto é mais lenta que uma chamada REST comum.
              "timeout": max(http["timeout"], 60)}

    construtores = {
        "groq": lambda opcoes: ClienteGroq(
            api_key=segredos["GROQ_API_KEY"],
            modelo=opcoes.get("modelo", "llama-3.3-70b-versatile"), **comuns),
        "gemini": lambda opcoes: ClienteGemini(
            api_key=segredos["GEMINI_API_KEY"],
            modelo=opcoes.get("modelo", "gemini-2.5-flash"), **comuns),
    }

    provedores = []
    for nome in config["llm"]["ordem"]:
        construtor = construtores.get(nome)
        if construtor is None:
            log.warning("Provedor de LLM desconhecido no config: '%s' — ignorando", nome)
            continue
        provedores.append(construtor(config["llm"].get(nome, {})))

    return OrquestradorDeLLM(provedores)


# --- Pipeline ---


def rodar_pipeline(*, config: dict, buscar, avaliador, notificador) -> dict:
    """Executa as 7 etapas e devolve as estatísticas da execução.

    Args:
        config: configuração já validada.
        buscar: função sem argumentos que devolve `(vagas, fontes_usadas)`.
            Recebida por injeção para permitir testar o pipeline sem rede.
        avaliador: objeto com `pontuar()` e `gerar_carta()`.
        notificador: objeto com `enviar_vaga()` e `enviar_erro()`.
    """
    estatisticas = {"encontradas": 0, "filtradas": 0, "novas": 0,
                    "aprovadas": 0, "enviadas": 0, "descartadas_por_ingles": 0,
                    "fontes": []}

    # Etapa 1 — busca com fallback em cascata.
    try:
        vagas, fontes_usadas = buscar()
    except TodasFontesFalharam as erro:
        # Nunca falhar em silêncio: o usuário precisa saber que a busca morreu.
        log.error("Busca falhou em todas as fontes: %s", erro)
        notificador.enviar_erro(
            f"Nenhuma fonte de vagas respondeu nesta execução.\n\n`{erro}`"
        )
        return estatisticas

    estatisticas["encontradas"] = len(vagas)
    estatisticas["fontes"] = fontes_usadas

    # Etapa 2 — filtro de título e corte da descrição (Python puro, sem IA).
    vagas = aplicar_filtros(vagas, {**config["filtro"], "max_vagas": len(vagas)})
    estatisticas["filtradas"] = len(vagas)

    # Etapa 3 — deduplicação. Vem antes da LLM porque reavaliar todo dia as
    # mesmas vagas queimaria a cota gratuita à toa.
    caminho_dedup = config["dedup"]["arquivo"]
    vistos = carregar_vistos(caminho_dedup)
    vagas = filtrar_nao_vistos(vagas, vistos)[:config["filtro"]["max_vagas"]]
    estatisticas["novas"] = len(vagas)

    if not vagas:
        log.info("Nenhuma vaga nova para avaliar nesta execução")
        return estatisticas

    # Etapas 4 a 7, vaga a vaga.
    candidato = config["candidato"]
    score_minimo = config["score_minimo"]
    descartar_ingles = config.get("descartar_ingles_avancado", True)
    novos_no_historico = []

    for vaga in vagas:
        avaliacao = avaliador.pontuar(vaga)
        avaliada = VagaAvaliada.de(vaga, avaliacao)
        log.info("Vaga '%s' (%s): score %d", avaliada.title, avaliada.company,
                 avaliada.score)

        if avaliada.score == 0:
            # Score 0 significa "a IA não conseguiu avaliar" — fica de fora do
            # histórico para ganhar uma nova chance na execução de amanhã.
            log.warning("Vaga '%s' não pôde ser avaliada — será tentada de novo",
                        avaliada.title)
            continue

        if avaliada.score < score_minimo:
            log.info("Vaga '%s' abaixo do corte (%d < %d) — sem carta e sem envio",
                     avaliada.title, avaliada.score, score_minimo)
            # Entra no histórico: já foi avaliada, não precisa repontuar amanhã.
            novos_no_historico.append(avaliada.identificador())
            continue

        # Inglês avançado FALADO obrigatório: o candidato lê e escreve inglês
        # técnico, mas não é fluente em conversação. Nem adianta gerar carta.
        if descartar_ingles and avaliada.exige_ingles_avancado:
            log.info("Vaga '%s' exige inglês avançado falado — descartada",
                     avaliada.title)
            estatisticas["descartadas_por_ingles"] += 1
            novos_no_historico.append(avaliada.identificador())
            continue

        estatisticas["aprovadas"] += 1

        # Etapa 6 — carta só para aprovadas, para economizar tokens.
        avaliada.carta = avaliador.gerar_carta(
            vaga,
            resumo_vaga=avaliada.resumo_vaga,
            pontos_fortes=avaliada.pontos_fortes,
            nome=candidato["nome"],
            link=candidato["link"],
        )

        # Etapa 7 — envio.
        if notificador.enviar_vaga(avaliada):
            estatisticas["enviadas"] += 1
            novos_no_historico.append(avaliada.identificador())
        else:
            # Telegram fora do ar não pode fazer a vaga sumir para sempre.
            log.error("Falha ao enviar '%s' — ficará pendente para a próxima execução",
                      avaliada.title)

    if novos_no_historico:
        registrar_vistos(caminho_dedup, novos_no_historico,
                         limite=config["dedup"]["limite_historico"])

    log.info(
        "Resumo: %d encontradas | %d após filtro | %d novas | %d aprovadas | "
        "%d enviadas | %d cortadas por inglês | fontes: %s",
        estatisticas["encontradas"], estatisticas["filtradas"], estatisticas["novas"],
        estatisticas["aprovadas"], estatisticas["enviadas"],
        estatisticas["descartadas_por_ingles"],
        ", ".join(estatisticas["fontes"]) or "nenhuma",
    )
    return estatisticas


def executar(dry_run: bool = False, caminho_config: str = "config.yaml") -> dict:
    """Monta todos os componentes a partir do config/segredos e roda o pipeline."""
    config = carregar_config(caminho_config)
    segredos = carregar_segredos()

    orquestrador = OrquestradorDeFontes(montar_fontes(config, segredos))
    busca = config["busca"]

    notificador = NotificadorTelegram(
        bot_token=segredos["TELEGRAM_BOT_TOKEN"],
        chat_id=segredos["TELEGRAM_CHAT_ID"],
        dry_run=dry_run,
        timeout=config["http"]["timeout"],
        tentativas=config["http"]["tentativas"],
        backoff=config["http"]["backoff"],
    )

    return rodar_pipeline(
        config=config,
        buscar=lambda: orquestrador.buscar(
            keywords=busca["keywords"],
            location=busca["location"],
            limite=busca["limite_por_fonte"],
        ),
        avaliador=Avaliador(montar_llm(config, segredos),
                            perfil=config["candidato"]["perfil"]),
        notificador=notificador,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Farol de Vagas — busca diária de vagas")
    parser.add_argument("--dry-run", action="store_true",
                        help="roda tudo mas imprime as mensagens em vez de enviar ao Telegram")
    parser.add_argument("--config", default="config.yaml", help="caminho do config.yaml")
    argumentos = parser.parse_args()

    configurar_log()

    try:
        executar(dry_run=argumentos.dry_run, caminho_config=argumentos.config)
    except ConfigInvalida as erro:
        log.error("Configuração inválida: %s", erro)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
