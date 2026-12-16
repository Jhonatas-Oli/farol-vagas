"""Notificações do Farol de Vagas no Telegram."""

import logging
from urllib.parse import quote

from core.http import requisitar
from modelos import VagaAvaliada

log = logging.getLogger(__name__)

URL_BASE_TELEGRAM = "https://api.telegram.org/bot{token}"
LIMITE_TELEGRAM = 4096

CARACTERES_MARKDOWN = ["_", "*", "[", "]", "`"]

TEMPLATE = """🎯 *NOVA VAGA COMPATÍVEL!*

📌 *Vaga:* {title}
🏢 *Empresa:* {company}
📍 *Local:* {location}
🔎 *Fonte:* {source}
📊 *Aderência:* {score}/100

💡 *Resumo:* {resumo_vaga}

✅ *Pontos fortes:*
• {pontos_fortes}

⚠️ *Possíveis lacunas:*
• {requisitos_faltantes}

✉️ *Rascunho de carta:*
{carta}

🔗 *Link para candidatura:*
{url}"""


def escapar_markdown(texto: str) -> str:
    if not texto:
        return ""

    for caractere in CARACTERES_MARKDOWN:
        texto = texto.replace(
            caractere, "\\" + caractere
        )

    return texto


class NotificadorTelegram:

    def __init__(
        self,
        bot_token: str | None,
        chat_id: str | None,
        dry_run: bool = False,
        timeout: float = 30,
        tentativas: int = 2,
        backoff: float = 2.0
    ):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.dry_run = dry_run
        self.timeout = timeout
        self.tentativas = tentativas
        self.backoff = backoff

    def disponivel(self) -> bool:
        return bool(
            self.bot_token and self.chat_id
        )

    def montar_mensagem(
        self, vaga: VagaAvaliada
    ) -> str:

        pontos = vaga.pontos_fortes or [
            "(não informado pela IA)"
        ]

        lacunas = vaga.requisitos_faltantes or [
            "Nenhuma identificada"
        ]

        carta = vaga.carta or (
            "(não foi possível gerar a carta "
            "nesta execução)"
        )

        mensagem = TEMPLATE.format(
            title=escapar_markdown(vaga.title),
            company=escapar_markdown(vaga.company),
            location=escapar_markdown(vaga.location),
            source=escapar_markdown(vaga.source),
            score=vaga.score,
            resumo_vaga=escapar_markdown(
                vaga.resumo_vaga
            ),
            pontos_fortes="\n• ".join(
                escapar_markdown(p)
                for p in pontos
            ),
            requisitos_faltantes="\n• ".join(
                escapar_markdown(r)
                for r in lacunas
            ),
            carta=escapar_markdown(carta),
            url=escapar_markdown(vaga.url),
        )

        return self._truncar(
            mensagem, vaga.url
        )

    def _truncar(
        self, mensagem: str, url: str
    ) -> str:

        if len(mensagem) <= LIMITE_TELEGRAM:
            return mensagem

        rodape = (
            "\n\n🔗 Link para candidatura:\n"
            + escapar_markdown(url)
        )

        corte = (
            LIMITE_TELEGRAM
            - len(rodape)
            - 3
        )

        log.warning(
            "Mensagem acima do limite do Telegram"
        )

        return mensagem[:corte] + "..." + rodape

    def montar_botoes(
        self, vaga: VagaAvaliada
    ) -> dict:

        resumo = (
            vaga.resumo_vaga or ""
        )[:350]

        texto_whatsapp = (
            "🎯 OPORTUNIDADE PROFISSIONAL\n\n"
            f"📌 Vaga: {vaga.title}\n"
            f"🏢 Empresa: {vaga.company}\n"
            f"📍 Local: {vaga.location}\n"
            f"📊 Aderência: {vaga.score}/100\n\n"
            f"💡 Resumo: {resumo}\n\n"
            f"🔗 Candidatura:\n{vaga.url}\n\n"
            "Encontrada pelo Farol de Vagas."
        )

        link_whatsapp = (
            "https://wa.me/?text="
            + quote(texto_whatsapp, safe="")
        )

        return {
            "inline_keyboard": [
                [
                    {
                        "text": "🔗 Abrir e aplicar",
                        "url": vaga.url
                    }
                ],
                [
                    {
                        "text": "📲 Compartilhar no WhatsApp",
                        "url": link_whatsapp
                    }
                ]
            ]
        }

    def enviar_vaga(
        self, vaga: VagaAvaliada
    ) -> bool:

        mensagem = self.montar_mensagem(vaga)
        botoes = self.montar_botoes(vaga)

        return self._enviar(
            mensagem,
            reply_markup=botoes
        )

    def enviar_erro(self, texto: str) -> bool:

        return self._enviar(
            "🚨 *Farol de Vagas: falha na execução*"
            "\n\n" + escapar_markdown(texto)
        )

    def _enviar(
        self,
        texto: str,
        com_markdown: bool = True,
        reply_markup: dict | None = None
    ) -> bool:

        if self.dry_run:
            log.info(
                "[dry-run] Mensagem:\n%s",
                texto
            )
            return True

        if not self.disponivel():
            log.error(
                "Telegram sem credenciais configuradas"
            )
            return False

        corpo = {
            "chat_id": self.chat_id,
            "text": texto,
            "disable_web_page_preview": True,
        }

        if com_markdown:
            corpo["parse_mode"] = "Markdown"

        if reply_markup:
            corpo["reply_markup"] = reply_markup

        try:
            requisitar(
                "POST",
                URL_BASE_TELEGRAM.format(
                    token=self.bot_token
                ) + "/sendMessage",
                json=corpo,
                timeout=self.timeout,
                tentativas=self.tentativas,
                backoff=self.backoff,
            )

            return True

        except Exception as erro:

            if (
                com_markdown
                and "parse entities" in str(erro)
            ):
                log.warning(
                    "Reenviando sem Markdown"
                )

                return self._enviar(
                    texto,
                    com_markdown=False,
                    reply_markup=reply_markup
                )

            if reply_markup:
                log.warning(
                    "Reenviando sem botões"
                )

                return self._enviar(
                    texto,
                    com_markdown=com_markdown,
                    reply_markup=None
                )

            log.error(
                "Falha ao enviar mensagem no Telegram: %s",
                erro
            )

            return False
