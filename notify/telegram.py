"""Envio de vagas aprovadas no Telegram."""
import logging
from urllib.parse import quote
from core.http import requisitar
from modelos import VagaAvaliada

log = logging.getLogger(__name__)
URL_BASE_TELEGRAM = "https://api.telegram.org/bot{token}"
LIMITE_TELEGRAM = 4096
CARACTERES_MARKDOWN = ["_", "*", "[", "]", "\x60"]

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

    def montar_mensagem(self, vaga: VagaAvaliada) -> str:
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
            url=vaga.url,
        )
        return self._truncar(mensagem, vaga.url)

    def _truncar(self, mensagem: str, url: str) -> str:
        if len(mensagem) <= LIMITE_TELEGRAM:
            return mensagem
        rodape = f"\n\n🔗 [Abrir e aplicar]({url})"
        corte = LIMITE_TELEGRAM - len(rodape) - 3
        log.warning("Mensagem acima do limite do Telegram")
        return mensagem[:corte] + "..." + rodape

    def enviar_vaga(self, vaga: VagaAvaliada) -> bool:
        texto = f"Vaga: {vaga.title}\nEmpresa: {vaga.company}\nLocal: {vaga.location}\nAderência: {vaga.score}/100\nCandidatura: {vaga.url}"
        botoes = {"inline_keyboard": [[{"text": "Abrir e aplicar", "url": vaga.url}],
                    [{"text": "Compartilhar no WhatsApp", "url": "https://wa.me/?text=" + quote(texto, safe="")}]]}
        return self._enviar(self.montar_mensagem(vaga), reply_markup=botoes)

    def enviar_erro(self, texto: str) -> bool:
        return self._enviar(f"🚨 *Farol de Vagas: falha na execução*\n\n{texto}")

    def _enviar(self, texto: str, com_markdown: bool = True, reply_markup: dict | None = None) -> bool:
        if self.dry_run:
            log.info("[dry-run] Mensagem que seria enviada:\n%s", texto)
            return True
        if not self.disponivel():
            log.error("Telegram sem credenciais configuradas")
            return False
        corpo = {
            "chat_id": self.chat_id,
            "text": texto,
            "disable_web_page_preview": True,
        }
        if reply_markup:
            corpo["reply_markup"] = reply_markup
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
            if com_markdown and "parse entities" in str(erro):
                log.warning("Telegram recusou o Markdown; reenviando em texto puro")
                return self._enviar(texto, com_markdown=False, reply_markup=reply_markup)
            if reply_markup and "button" in str(erro).lower():
                return self._enviar(texto, com_markdown=com_markdown)
            log.error("Falha ao enviar mensagem no Telegram: %s", erro)
            return False
