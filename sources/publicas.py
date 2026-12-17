"""Fontes públicas documentadas, sem credenciais."""
import requests
from sources.base import FonteDeVagas, Vaga, FalhaTecnica

class FontePublica(FonteDeVagas):
    def __init__(self, nome):
        self.nome = nome

    def buscar(self, keywords, location, limite):
        try:
            if self.nome == "empregare":
                r = requests.get("https://pdv.empregare.com/api/pt-br/vagas/buscar-novo",
                    params={"Query": keywords, "DataPublicacao": 2}, timeout=25)
                r.raise_for_status()
                itens = r.json()["model"]["dados"]
                vagas = [Vaga.criar(job_id="empregare:"+str(i["id"]), title=i.get("titulo"),
                    company=i.get("empresa"), location=", ".join(i.get("cidades") or []),
                    description=i.get("chamada"), url="https://www.empregare.com/v"+str(i["id"]),
                    source=self.nome) for i in itens[:limite]]
            else:
                r = requests.get("https://www.joonow.com/api/v1/jobs",
                    params={"q": keywords, "l": "São Paulo", "limit": min(limite, 25)}, timeout=25)
                r.raise_for_status()
                vagas = []
                for i in r.json()["data"][:limite]:
                    local = i.get("location") or {}
                    empresa = i.get("company") or {}
                    vagas.append(Vaga.criar(job_id="joonow:"+str(i["id"]), title=i.get("title"),
                        company=empresa.get("name"), location=", ".join(str(x) for x in
                        (local.get("city"), local.get("region"), i.get("workModel")) if x),
                        description=i.get("description") or "", url=i.get("url"), source=self.nome))
            return [v for v in vagas if v.title and v.url]
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as erro:
            raise FalhaTecnica(f"{self.nome}: {erro}") from erro
