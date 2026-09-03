"""Normalização das URLs de vaga.

Cada fonte devolve o link no formato que bem entende, e nem todo formato é
navegável. O caso concreto que motivou este módulo: o actor da Apify entrega
`linkedin.com/jobs-guest/jobs/api/jobPosting/<id>`, um endpoint interno da
API guest do LinkedIn. Ele responde 200, mas com um **fragmento** de HTML
solto — sem `<!DOCTYPE>`, sem CSS —, então abrir o link no celular mostra a
página completamente quebrada.

A página navegável de verdade é `linkedin.com/jobs/view/<id>`.
"""
import re

# Captura o id numérico no caminho da API guest do LinkedIn.
# O host é validado à parte, para não pegar domínios que só *contêm*
# "linkedin" no nome.
LINK_GUEST_LINKEDIN = re.compile(
    r"^(?P<esquema>https?)://(?P<host>[\w.-]*\.?linkedin\.com)"
    r"/jobs-guest/jobs/api/jobPosting/(?P<id>\d+)/?(?:\?.*)?$",
    re.IGNORECASE,
)


def normalizar_url_de_vaga(url: str | None) -> str:
    """Converte links internos em links que abrem de verdade no navegador.

    URLs que já são navegáveis, ou que vêm de outros sites (Indeed,
    Glassdoor, carreiras próprias), passam intactas.
    """
    if not url:
        return ""

    url = str(url).strip()

    encontrado = LINK_GUEST_LINKEDIN.match(url)
    if encontrado:
        # Os parâmetros de rastreamento (refId, trackingId) são descartados:
        # não servem para nada fora da sessão que os gerou.
        return "{esquema}://{host}/jobs/view/{id}".format(**encontrado.groupdict())

    return url
