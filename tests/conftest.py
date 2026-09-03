"""Fixtures e dublês compartilhados pela suíte."""
import pytest

from sources.base import FonteDeVagas, Vaga


class FonteFalsa(FonteDeVagas):
    """Fonte de mentira para testar o orquestrador sem tocar a rede.

    Registra cada chamada em `chamadas` para que os testes possam provar
    quem foi chamado, com quais argumentos e em que ordem.
    """

    def __init__(self, nome, vagas=None, erro=None, disponivel=True, erros_por_chamada=None):
        self.nome = nome
        self._vagas = vagas if vagas is not None else []
        self._erro = erro
        self._disponivel = disponivel
        # Permite roteiro por chamada: [erro, None] = falha na 1a, sucesso na 2a
        self._erros_por_chamada = list(erros_por_chamada) if erros_por_chamada else None
        self.chamadas = []

    def disponivel(self):
        return self._disponivel

    def buscar(self, keywords, location, limite):
        self.chamadas.append({"keywords": keywords, "location": location, "limite": limite})

        if self._erros_por_chamada:
            erro = self._erros_por_chamada.pop(0)
            if erro is not None:
                raise erro
        elif self._erro is not None:
            raise self._erro

        return [
            Vaga.criar(
                job_id=v["job_id"],
                title=v.get("title", "Dev Backend"),
                company=v.get("company", "ACME"),
                location=v.get("location", "Remoto"),
                description=v.get("description", "descricao"),
                url=v.get("url", "https://x/" + str(v["job_id"])),
                source=self.nome,
            )
            for v in self._vagas
        ]


@pytest.fixture
def fonte_falsa():
    return FonteFalsa


@pytest.fixture
def vaga_exemplo():
    return Vaga.criar(
        job_id="42",
        title="Desenvolvedor Backend Sênior",
        company="ACME Digital",
        location="Remoto - Brasil",
        description="Vaga para atuar com Python, Django e performance.",
        url="https://exemplo.com/vaga/42",
        source="apify",
    )
