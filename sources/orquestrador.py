"""Orquestrador das fontes de vagas — a cascata de fallback.

Percorre todas as fontes disponíveis na ordem configurada e reúne os resultados. Não conhece nenhum detalhe de Apify/JSearch/jobspy: fala
apenas com a interface `FonteDeVagas`.
"""
import logging

from sources.base import CotaEsgotada, FonteDeVagas, Vaga

log = logging.getLogger(__name__)


class TodasFontesFalharam(Exception):
    """Nenhuma das fontes conseguiu responder nesta execução.

    O `main.py` traduz isso num alerta no Telegram — o pipeline nunca
    termina em silêncio quando a busca inteira falha.
    """


class OrquestradorDeFontes:
    """Executa a busca com fallback em cascata entre as fontes.

    Guarda memória, dentro de uma mesma execução, de quais fontes já
    estouraram cota: como a cota não volta no meio do caminho, insistir
    nelas nas keywords seguintes só queimaria tempo do job.
    """

    def __init__(self, fontes: list[FonteDeVagas]):
        self.fontes = fontes
        self._esgotadas: set[str] = set()

    def buscar(
        self, keywords: list[str], location: str, limite: int
    ) -> tuple[list[Vaga], list[str]]:
        """Roda uma busca por keyword e devolve as vagas únicas encontradas.

        Args:
            keywords: termos de busca; cada um vira uma rodada.
            location: localidade repassada à fonte.
            limite: máximo de vagas pedido por rodada.

        Returns:
            (vagas sem repetição, nomes das fontes efetivamente usadas).

        Raises:
            TodasFontesFalharam: se nenhuma keyword conseguiu nenhuma fonte.
        """
        vagas_por_id: dict[str, Vaga] = {}
        fontes_usadas: list[str] = []
        problemas: list[str] = []

        for keyword in keywords:
            resultado = self._buscar_uma_keyword(keyword, location, limite, problemas)
            if resultado is None:
                continue

            vagas, nomes_das_fontes = resultado
            for nome_da_fonte in nomes_das_fontes:
                if nome_da_fonte not in fontes_usadas:
                    fontes_usadas.append(nome_da_fonte)

            for vaga in vagas:
                # Duas keywords podem trazer a mesma vaga: fica só a primeira.
                vagas_por_id.setdefault(vaga.identificador(), vaga)

        if not fontes_usadas:
            # dict.fromkeys remove repetições preservando a ordem: sem isso a
            # mesma falha apareceria uma vez por keyword no alerta do Telegram.
            raise TodasFontesFalharam(" | ".join(dict.fromkeys(problemas)))

        log.info(
            "Busca concluída: %d vagas únicas via %s",
            len(vagas_por_id),
            ", ".join(fontes_usadas),
        )
        return list(vagas_por_id.values()), fontes_usadas

    def _buscar_uma_keyword(
        self, keyword: str, location: str, limite: int, problemas: list[str]
    ) -> tuple[list[Vaga], list[str]] | None:
        """Tenta as fontes em ordem para uma keyword. None = todas falharam."""
        coletadas = []
        usadas = []
        for fonte in self.fontes:
            if fonte.nome in self._esgotadas:
                log.info("Fonte '%s' já esgotou a cota nesta execução — pulando", fonte.nome)
                continue

            if not fonte.disponivel():
                # Ex.: jobspy sem a biblioteca instalada (Python 3.14).
                log.info("Fonte '%s' indisponível — pulando", fonte.nome)
                problemas.append(f"{fonte.nome}: indisponível")
                continue

            try:
                log.info("Tentando fonte '%s' para '%s'...", fonte.nome, keyword)
                vagas = fonte.buscar(keyword, location, limite)

                if not vagas:
                    # 200 com zero vagas normalmente indica fonte quebrada,
                    # não ausência real de vagas. Melhor confirmar com a próxima.
                    raise ValueError("resposta vazia inesperada")

                log.info("Fonte '%s' respondeu com %d vagas para '%s'",
                         fonte.nome, len(vagas), keyword)
                coletadas.extend(vagas)
                usadas.append(fonte.nome)

            except CotaEsgotada as erro:
                log.warning("Fonte '%s' sem cota (%s) — caindo para a próxima", fonte.nome, erro)
                self._esgotadas.add(fonte.nome)
                problemas.append(f"{fonte.nome}: cota esgotada")

            except Exception as erro:
                # Falha técnica ou quebra inesperada (payload mudou, por exemplo).
                # Não marca a fonte como morta: pode voltar na próxima keyword.
                log.warning("Fonte '%s' falhou (%s) — caindo para a próxima", fonte.nome, erro)
                problemas.append(f"{fonte.nome}: {erro}")

        if usadas:
            return coletadas, usadas
        log.error("Nenhuma fonte respondeu para a keyword '%s'", keyword)
        return None
