"""Contrato comum das fontes de vagas.

Este módulo é o que permite o fallback em cascata: o orquestrador conhece
apenas `FonteDeVagas` e `Vaga`, nunca os detalhes de Apify, JSearch ou jobspy.
Trocar/adicionar fonte não muda uma linha do orquestrador.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from sources.urls import normalizar_url_de_vaga


class ErroDeFonte(Exception):
    """Raiz das falhas previstas de uma fonte de vagas."""


class CotaEsgotada(ErroDeFonte):
    """A fonte atingiu o limite do plano gratuito.

    Sinalizada por HTTP 402/403/429 ou por mensagem de "quota/limit exceeded"
    no corpo da resposta. Não adianta tentar de novo: o orquestrador marca a
    fonte como esgotada e cai direto para a próxima.
    """


class FalhaTecnica(ErroDeFonte):
    """Falha transitória: timeout, 5xx ou resposta vazia/inesperada.

    Vale um retry com backoff antes de desistir da fonte.
    """


@dataclass(frozen=True)
class Vaga:
    """Modelo único de vaga — saída normalizada de TODAS as fontes."""

    job_id: str
    title: str
    company: str
    location: str
    description: str
    url: str
    source: str

    @staticmethod
    def _texto(valor) -> str:
        """Converte qualquer valor vindo da API em texto limpo.

        APIs de vagas omitem campos, mandam `null` e às vezes números
        (job_id). Normalizar aqui evita `None` vazando até o formatador
        do Telegram, que quebraria o envio.
        """
        if valor is None:
            return ""
        return str(valor).strip()

    @classmethod
    def criar(cls, *, job_id, title, company, location, description, url, source) -> "Vaga":
        """Fábrica tolerante: aceita campos ausentes/nulos sem levantar erro."""
        return cls(
            job_id=cls._texto(job_id),
            title=cls._texto(title),
            company=cls._texto(company),
            location=cls._texto(location),
            description=cls._texto(description),
            # Converte links internos (a API guest do LinkedIn) na página
            # navegável — sem isso a vaga abre quebrada no celular.
            url=normalizar_url_de_vaga(cls._texto(url)),
            source=cls._texto(source),
        )

    def identificador(self) -> str:
        """Chave estável usada pela deduplicação.

        Prefere o job_id da fonte; se a fonte não fornecer um (acontece em
        scraping direto), a URL serve de identidade.
        """
        return self.job_id or self.url


class FonteDeVagas(ABC):
    """Interface que toda fonte precisa implementar."""

    nome: str = "desconhecida"

    def disponivel(self) -> bool:
        """A fonte tem tudo que precisa para rodar (credencial, biblioteca)?

        Padrão: sim. Só fontes com dependência opcional — jobspy, que não
        instala em Python 3.14 — precisam sobrescrever.
        """
        return True

    @abstractmethod
    def buscar(self, keywords: str, location: str, limite: int) -> list[Vaga]:
        """Busca vagas e devolve a lista já normalizada.

        Deve levantar `CotaEsgotada` ou `FalhaTecnica` em caso de problema —
        nunca devolver silenciosamente uma lista vazia por erro.
        """
        raise NotImplementedError
