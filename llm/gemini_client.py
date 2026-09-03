"""Cliente do Google Gemini — fallback de LLM.

Entra quando a Groq estoura cota ou rate-limit. No plano gratuito o
`gemini-2.5-flash` fica na casa de 10 req/min; o `gemini-2.5-flash-lite`
tem limite diário maior, e o modelo é configurável justamente porque o
Google mexe nessas cotas com frequência.
"""
import logging

from core.http import requisitar
from llm.base import ClienteLLM
from sources.base import FalhaTecnica

log = logging.getLogger(__name__)

URL_BASE_GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}"


class ClienteGemini(ClienteLLM):
    nome = "gemini"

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
        configuracao = {"temperature": self.temperatura}
        if json_mode:
            configuracao["responseMimeType"] = "application/json"

        url = URL_BASE_GEMINI.format(modelo=self.modelo) + ":generateContent"
        resposta = requisitar(
            "POST",
            url,
            headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": configuracao,
            },
            timeout=self.timeout,
            tentativas=self.tentativas,
            backoff=self.backoff,
        )

        try:
            partes = resposta.json()["candidates"][0]["content"]["parts"]
            # A API pode fatiar o texto em várias partes.
            texto = "".join(parte.get("text", "") for parte in partes)
        except (KeyError, IndexError, TypeError, ValueError) as erro:
            # Sem candidates costuma ser bloqueio do filtro de segurança.
            raise FalhaTecnica(f"Resposta do Gemini sem conteúdo utilizável: {erro}") from erro

        if not texto:
            raise FalhaTecnica("Resposta do Gemini veio vazia")
        return texto
