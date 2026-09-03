"""Configuração do logging.

O log é a única janela para o que aconteceu numa execução do GitHub Actions:
qual fonte respondeu, quantas vagas sobraram em cada etapa, o que falhou.
"""
import logging
import sys


def configurar_log(nivel: int = logging.INFO, stream=None) -> None:
    """Formato com hora, nível e módulo, escrevendo no stdout do runner.

    O stream é forçado para UTF-8: o console padrão do Windows usa cp1252 e
    engasga com os emojis e acentos das mensagens do Telegram, trocando o
    texto do log por um UnicodeEncodeError.
    """
    stream = stream if stream is not None else sys.stdout

    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        # Streams que não são TextIOWrapper (o stdout capturado pelo pytest,
        # por exemplo) simplesmente seguem com o que tiverem.
        pass

    logging.basicConfig(
        level=nivel,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=stream,
        force=True,
    )
    # A verbosidade do urllib3 polui o log do Actions sem agregar nada.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
