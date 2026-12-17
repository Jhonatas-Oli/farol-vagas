"""Busca no portal público Gupy, sem credenciais."""
import requests
from sources.base import FonteDeVagas, Vaga, FalhaTecnica

class FonteGupy(FonteDeVagas):
    nome = "gupy"

    def buscar(self, keywords, location, limite):
        try:
            r = requests.get("https://portal.api.gupy.io/api/job", params={
                "jobName": keywords, "state": "São Paulo", "limit": min(limite, 50),
                "offset": 0}, timeout=25)
            r.raise_for_status()
            itens = r.json()["data"]
            if not isinstance(itens, list):
                raise ValueError("Formato inesperado")
        except (requests.RequestException, ValueError, KeyError, TypeError) as erro:
            raise FalhaTecnica(f"Gupy indisponível: {erro}") from erro
        vagas = []
        for item in itens:
            url = item.get("jobUrl")
            if not url or not item.get("name"):
                continue
            cidade = item.get("city") or ""
            estado = item.get("state") or ""
            local = ", ".join(x for x in (cidade, estado) if x)
            if item.get("isRemoteWork"):
                local += " (Remoto)"
            vagas.append(Vaga.criar(job_id="gupy:" + str(item.get("id") or url),
                title=item["name"], company=item.get("careerPageName") or item.get("companyName"),
                location=local, description=item.get("description"), url=url, source=self.nome))
        return vagas
