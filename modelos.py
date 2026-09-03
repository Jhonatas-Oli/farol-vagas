"""Modelo da vaga já avaliada pela IA (etapa 4 do pipeline).

Une os dados originais da vaga com o resultado do scoring num objeto limpo,
que é o que o notificador do Telegram consome. A descrição bruta fica de
fora de propósito: depois do scoring ela não serve mais para nada e só
ocuparia memória.
"""
from dataclasses import dataclass, field

from sources.base import Vaga


@dataclass
class VagaAvaliada:
    job_id: str
    title: str
    company: str
    location: str
    url: str
    source: str
    score: int
    pontos_fortes: list[str] = field(default_factory=list)
    requisitos_faltantes: list[str] = field(default_factory=list)
    resumo_vaga: str = ""
    # Vaga exige inglês avançado FALADO como requisito obrigatório.
    exige_ingles_avancado: bool = False
    carta: str = ""

    @classmethod
    def de(cls, vaga: Vaga, avaliacao: dict) -> "VagaAvaliada":
        """Combina a vaga original com o JSON devolvido pela LLM."""
        return cls(
            job_id=vaga.job_id,
            title=vaga.title,
            company=vaga.company,
            location=vaga.location,
            url=vaga.url,
            source=vaga.source,
            score=avaliacao.get("score", 0),
            pontos_fortes=avaliacao.get("pontos_fortes", []),
            requisitos_faltantes=avaliacao.get("requisitos_faltantes", []),
            resumo_vaga=avaliacao.get("resumo_vaga", ""),
            exige_ingles_avancado=avaliacao.get("exige_ingles_avancado", False),
        )

    def identificador(self) -> str:
        """Mesma chave usada pela deduplicação."""
        return self.job_id or self.url
