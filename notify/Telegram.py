"""Envio das vagas aprovadas no Telegram (etapa 7).

Uma mensagem por vaga, em Markdown, com link direto para aplicar.

Dois cuidados que existem por causa de falhas reais de produção:

1. Nome de empresa ou resumo com `_`, `*`, `[` ou crase derruba o parser do
   Telegram e a API recusa a mensagem inteira. Os campos dinâmicos são
   escapados e, se ainda assim vier erro de parse, a mensagem é reenviada
   sem formatação — a vaga nunca se perde por causa de estética.
2. O limite de 4.096 caracteres por mensagem: carta + resumo estouram fácil,
   então a mensagem é truncada preservando o link de aplicação.
"""
import logging

from core.http import requisitar
from modelos import VagaAvaliada

log = logging.getLogger(__name__)

URL_BASE_TELEGRAM = "https://api.telegram.org/bot{token}"

LIMITE_TELEGRAM = 4096

# Caracteres com significado no Markdown "legacy" usado pelo Telegram.
CARACTERES_MARKDOWN = ["_", "*", "[", "]", "`"]

TEMPLATE = """🎯 *NOVA VAGA COMPATÍVEL!*
📌 *Vaga:* {title}
🏢 *Empresa:* {company}
📍 *Local:* {location}
🔎 *Fonte:* {source}
📊 *Aderência:* {score}/100

💡 *Resumo:* _{resumo_vaga}_

✅ *Pontos fortes:*
• {pontos_fortes}

⚠️ *Possíveis lacunas:*
• {requisitos_faltantes}

✉️ *Rascunho de carta:*
{carta}

🔗 [Abrir e aplicar]({url})"""


def escapar_markdown(texto: str) -> str:
    """Neutraliza os caracteres que quebram o parser do Telegram."""
    if not texto:
        return ""
    for caractere in CARACTERES_MARKDOWN:
        texto = texto.replace(caractere, "\\" + caractere)
    return texto


class NotificadorTelegram:
    def __init__(self, bot_token: str | None, chat_id: str | None,
                 dry_run: bool = False, timeout: float = 30,
                 tentativas: int = 2, backoff: float = 2.0):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.dry_run = dry_run
        self.timeout = timeout
        self.tentativas = tentativas
        self.backoff = backoff

    def disponivel(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    # --- Montagem ---

    def montar_mensagem(self, vaga: VagaAvaliada) -> str:
        """Monta a mensagem Markdown de uma vaga aprovada."""
        pontos = vaga.pontos_fortes or ["(não informado pela IA)"]
        lacunas = vaga.requisitos_faltantes or ["Nenhuma identificada"]
        carta = vaga.carta or "_(não foi possível gerar a carta nesta execução)_"

        mensagem = TEMPLATE.format(
            title=escapar_markdown(vaga.title),
            company=escapar_markdown(vaga.company),
            location=escapar_markdown(vaga.location),
            source=escapar_markdown(vaga.source),
            score=vaga.score,
            resumo_vaga=escapar_markdown(vaga.resumo_vaga),
            pontos_fortes="\n• ".join(escapar_markdown(p) for p in pontos),
            requisitos_faltantes="\n• ".join(escapar_markdown(r) for r in lacunas),
            carta=escapar_markdown(carta) if vaga.carta else carta,
            # A URL NÃO é escapada: escapar quebraria o link.
            url=vaga.url,
        )

        return self._truncar(mensagem, vaga.url)

    def _truncar(self, mensagem: str, url: str) -> str:
        """Corta a mensagem no limite do Telegram sem perder o link de aplicar."""
        if len(mensagem) <= LIMITE_TELEGRAM:
            return mensagem

        rodape = f"\n\n🔗 [Abrir e aplicar]({url})"
        corte = LIMITE_TELEGRAM - len(rodape) - 3
        log.warning("Mensagem acima de %d caracteres — truncando", LIMITE_TELEGRAM)
        return mensagem[:corte] + "..." + rodape

    # --- Envio ---

    def enviar_vaga(self, vaga: VagaAvaliada) -> bool:
        """Envia uma vaga aprovada. Devolve False em vez de levantar erro:
        uma vaga que não enviou não pode abortar as outras da execução."""
        return self._enviar(self.montar_mensagem(vaga))

    def enviar_erro(self, texto: str) -> bool:
        """Alerta de falha do pipeline (ex.: nenhuma fonte respondeu)."""
        return self._enviar(f"🚨 *Farol de Vagas — falha na execução*\n\n{texto}")

    def _enviar(self, texto: str, com_markdown: bool = True) -> bool:
        if self.dry_run:
            log.info("[dry-run] Mensagem que seria enviada:\n%s", texto)
            return True

        if not self.disponivel():
            log.error("Telegram sem TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID — envio cancelado")
            return False

        corpo = {
            "chat_id": self.chat_id,
            "text": texto,
            "disable_web_page_preview": True,
        }
        if com_markdown:
            corpo["parse_mode"] = "Markdown"

        try:
            requisitar(
                "POST",
                URL_BASE_TELEGRAM.format(token=self.bot_token) + "/sendMessage",
                json=corpo,
                timeout=self.timeout,
                tentativas=self.tentativas,
                backoff=self.backoff,
            )
            return True

        except Exception as erro:
            # Erro de formatação: reenvia sem Markdown para não perder a vaga.
            if com_markdown and "parse entities" in str(erro):
                log.warning("Telegram recusou o Markdown — reenviando em texto puro")
                return self._enviar(texto, com_markdown=False)

            log.error("Falha ao enviar mensagem no Telegram: %s", erro)
            return False
