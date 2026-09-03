"""Fallback entre provedores de LLM (Groq primário -> Gemini secundário).

Mesma mecânica da cascata de fontes: tenta na ordem configurada e guarda
memória de quem já estourou cota. Como uma execução avalia até 10 vagas,
reinsistir num provedor sem cota custaria 10 chamadas inúteis.
"""
import logging

from llm.base import ClienteLLM
from sources.base import CotaEsgotada

log = logging.getLogger(__name__)


class TodasLLMsFalharam(Exception):
    """Nenhum provedor de LLM conseguiu responder."""


class OrquestradorDeLLM:
    def __init__(self, provedores: list[ClienteLLM]):
        self.provedores = provedores
        self._esgotados: set[str] = set()

    def completar(self, prompt: str, json_mode: bool = False) -> str:
        """Completa o prompt no primeiro provedor que responder.

        Raises:
            TodasLLMsFalharam: nenhum provedor disponível respondeu.
        """
        problemas: list[str] = []

        for provedor in self.provedores:
            if provedor.nome in self._esgotados:
                continue

            if not provedor.disponivel():
                log.info("Provedor de LLM '%s' sem chave — pulando", provedor.nome)
                problemas.append(f"{provedor.nome}: sem chave")
                continue

            try:
                return provedor.completar(prompt, json_mode=json_mode)

            except CotaEsgotada as erro:
                log.warning("LLM '%s' sem cota (%s) — caindo para a próxima",
                            provedor.nome, erro)
                self._esgotados.add(provedor.nome)
                problemas.append(f"{provedor.nome}: cota esgotada")

            except Exception as erro:
                # Falha transitória: o provedor continua elegível na próxima vaga.
                log.warning("LLM '%s' falhou (%s) — caindo para a próxima",
                            provedor.nome, erro)
                problemas.append(f"{provedor.nome}: {erro}")

        raise TodasLLMsFalharam(
            "Nenhum provedor de LLM respondeu. " + " | ".join(problemas)
        )
