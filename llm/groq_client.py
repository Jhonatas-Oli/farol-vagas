"""Cliente da Groq — provedor primário de LLM.

API compatível com o formato OpenAI. No plano gratuito, o modelo
`llama-3.3-70b-versatile` roda com limites de 30 req/min e 1.000 req/dia,
o que sobra para as ~10 vagas por execução deste pipeline.
"""
import logging

from core.http import requisitar
from llm.base import ClienteLLM
from sources.base import FalhaTecnica

log = logging.getLogger(__name__)

URL_GROQ = "https://api.groq.com/openai/v1/chat/completions"


class ClienteGroq(ClienteLLM):
    nome = "groq"

    def __init__(self, api_key: str | None, modelo: str, timeout: float = 60,
                 tentativas: int = 2, backoff: float = 2.0, temperatura: float = 0.3):
        self.api_key = api_key
        self.modelo = modelo
        self.timeout = timeout
        self.tentativas = tentativas
        self.backoff = backoff
        self.temperatura = temperatura

    def disponivel(self) -> bool:
        return bool(self.api_key)

    def completar(self, prompt: str, json_mode: bool = False) -> str:
        corpo = {
            "model": self.modelo,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperatura,
        }
        if json_mode:
            # Força saída JSON e reduz muito a chance de vir cercado em markdown.
            corpo["response_format"] = {"type": "json_object"}

        resposta = requisitar(
            "POST",
            URL_GROQ,
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json"},
            json=corpo,
            timeout=self.timeout,
            tentativas=self.tentativas,
            backoff=self.backoff,
        )

        try:
            escolhas = resposta.json()["choices"]
            return escolhas[0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as erro:
            raise FalhaTecnica(f"Resposta da Groq sem conteúdo utilizável: {erro}") from erro
