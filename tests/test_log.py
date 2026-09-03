"""Testes da configuracao de log.

Bug real encontrado no primeiro `python main.py --dry-run`: o console do
Windows usa cp1252, e a mensagem do Telegram (cheia de emoji e acento)
fazia o logging cuspir um UnicodeEncodeError no lugar do texto.
"""
import logging

from core.log import configurar_log


def test_emoji_e_acento_saem_legiveis_mesmo_em_console_cp1252(tmp_path):
    """Sem isso, rodar local no Windows enche a tela de UnicodeEncodeError."""
    caminho = tmp_path / "saida.log"
    stream = open(caminho, "w", encoding="cp1252")

    try:
        configurar_log(stream=stream)
        logging.getLogger("teste").info("🚨 execução concluída")
    finally:
        logging.shutdown()
        stream.close()

    conteudo = caminho.read_text(encoding="utf-8")
    assert "🚨" in conteudo
    assert "execução" in conteudo


def test_stream_sem_suporte_a_reconfigure_nao_derruba_a_configuracao():
    """Nem todo stream e um TextIOWrapper (pytest troca o stdout, por exemplo)."""

    class StreamSimples:
        def __init__(self):
            self.escrito = []

        def write(self, texto):
            self.escrito.append(texto)

        def flush(self):
            pass

    stream = StreamSimples()
    configurar_log(stream=stream)
    logging.getLogger("teste").info("mensagem")

    assert any("mensagem" in linha for linha in stream.escrito)


def test_log_do_urllib3_fica_silencioso(tmp_path):
    """O log de conexao do urllib3 poluiria a saida do Actions sem agregar nada."""
    configurar_log()

    assert logging.getLogger("urllib3").level == logging.WARNING
