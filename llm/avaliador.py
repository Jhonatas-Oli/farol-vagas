"""Etapas 3 e 6 do pipeline: score de aderência e carta de apresentação.

Contrato desta camada: **nunca propagar erro de LLM**. Uma vaga que a IA
não conseguiu avaliar recebe score 0 e é descartada no corte; uma carta que
não pôde ser gerada vira texto vazio e a notificação sai mesmo assim. O lote
do dia não pode cair por causa de uma vaga.
"""
import copy
import logging

from llm.orquestrador import OrquestradorDeLLM
from llm.parsing import RESULTADO_VAZIO, parse_json_resiliente
from llm.prompts import montar_prompt_carta, montar_prompt_scoring
from sources.base import Vaga

log = logging.getLogger(__name__)


class Avaliador:
    """Usa a LLM para pontuar vagas e escrever cartas."""

    def __init__(self, llm: OrquestradorDeLLM, perfil: str):
        self.llm = llm
        # Bloco de texto vindo de `candidato.perfil` no config.yaml. Fica
        # fora do código para o projeto servir a qualquer stack.
        self.perfil = perfil

    def pontuar(self, vaga: Vaga) -> dict:
        """Etapa 3: devolve score, pontos fortes, lacunas e resumo da vaga.

        Returns:
            Dicionário sempre padronizado. Score 0 quando a IA falhou ou
            respondeu algo ilegível.
        """
        try:
            resposta = self.llm.completar(montar_prompt_scoring(vaga, perfil=self.perfil), json_mode=True)
        except Exception as erro:
            log.error("Não foi possível pontuar '%s' (%s) — score 0", vaga.title, erro)
            return copy.deepcopy(RESULTADO_VAZIO)

        return parse_json_resiliente(resposta)

    def gerar_carta(
        self, vaga: Vaga, *, resumo_vaga: str, pontos_fortes: list[str],
        nome: str, link: str,
    ) -> str:
        """Etapa 6: rascunho de carta, só para vagas aprovadas no corte de score.

        Returns:
            Texto da carta, ou string vazia se a IA não respondeu — a vaga
            ainda vale a notificação sem ela.
        """
        prompt = montar_prompt_carta(
            vaga, resumo_vaga=resumo_vaga, pontos_fortes=pontos_fortes,
            nome=nome, link=link,
        )

        try:
            return self.llm.completar(prompt, json_mode=False).strip()
        except Exception as erro:
            log.warning("Não foi possível gerar carta para '%s': %s", vaga.title, erro)
            return ""
