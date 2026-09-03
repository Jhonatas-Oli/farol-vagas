"""Contrato comum dos provedores de LLM.

Mesma ideia das fontes de vagas: o orquestrador de LLM só conhece esta
interface, então trocar Groq por qualquer outro provedor não muda o
pipeline.
"""
from abc import ABC, abstractmethod


class ClienteLLM(ABC):
    """Provedor de LLM capaz de completar um prompt de texto."""

    nome: str = "desconhecido"

    def disponivel(self) -> bool:
        """Tem credencial configurada? Sem chave, o provedor é pulado."""
        return True

    @abstractmethod
    def completar(self, prompt: str, json_mode: bool = False) -> str:
        """Envia o prompt e devolve o texto da resposta.

        Args:
            prompt: texto completo enviado ao modelo.
            json_mode: pede resposta estruturada em JSON (etapa de scoring).

        Raises:
            CotaEsgotada: limite do plano gratuito atingido.
            FalhaTecnica: timeout, 5xx ou resposta sem conteúdo.
        """
        raise NotImplementedError
