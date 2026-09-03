"""Parsing tolerante da resposta da LLM.

Modelos gratuitos costumam desobedecer "responda só JSON": cercam em
markdown, escrevem um preâmbulo, mandam o score como string. Aqui a
resposta é destrinchada em camadas e, se nada funcionar, a vaga recebe
score 0 e o pipeline segue — nunca uma execução inteira cai por causa de
uma resposta malformada.
"""
import copy
import json
import logging
import re

log = logging.getLogger(__name__)

# Forma final garantida ao resto do pipeline.
RESULTADO_VAZIO = {
    "score": 0,
    "pontos_fortes": [],
    "requisitos_faltantes": [],
    "resumo_vaga": "",
    # Inglês avançado FALADO como requisito obrigatório. O candidato lê e
    # escreve inglês técnico, mas não é fluente em conversação — vaga assim
    # é descartada antes do envio.
    "exige_ingles_avancado": False,
}

# Formas afirmativas que os modelos usam quando não devolvem booleano JSON.
AFIRMATIVOS = {"true", "sim", "yes", "1", "verdadeiro", "y", "s"}

CERCA_MARKDOWN = re.compile(r"^\s*```(?:json|JSON)?\s*|\s*```\s*$")


def _tentar_json(texto: str):
    try:
        return json.loads(texto)
    except (ValueError, TypeError):
        return None


def _normalizar_score(valor) -> int:
    """Aceita 85, "85" ou "85/100"; qualquer outra coisa vira 0."""
    try:
        numero = int(float(str(valor).strip().split("/")[0]))
    except (ValueError, TypeError, IndexError):
        return 0
    return max(0, min(100, numero))


def _normalizar_booleano(valor) -> bool:
    """Aceita true, "true", "sim", 1... Qualquer outra coisa é False.

    O default seguro é False: na dúvida a vaga segue no fluxo, em vez de
    ser descartada por uma resposta ambígua da IA.
    """
    if isinstance(valor, bool):
        return valor
    if valor is None:
        return False
    if isinstance(valor, (int, float)):
        return valor == 1
    return str(valor).strip().lower() in AFIRMATIVOS


def _normalizar_lista(valor) -> list[str]:
    """Garante lista de textos, mesmo quando o modelo manda uma string só."""
    if valor is None:
        return []
    if isinstance(valor, str):
        return [valor] if valor.strip() else []
    if isinstance(valor, list):
        return [str(item).strip() for item in valor if str(item).strip()]
    return [str(valor)]


def _padronizar(dados: dict) -> dict:
    """Completa campos ausentes e conserta tipos, para o Telegram nunca quebrar."""
    resultado = copy.deepcopy(RESULTADO_VAZIO)
    resultado["score"] = _normalizar_score(dados.get("score", 0))
    resultado["pontos_fortes"] = _normalizar_lista(dados.get("pontos_fortes"))
    resultado["requisitos_faltantes"] = _normalizar_lista(dados.get("requisitos_faltantes"))
    resultado["resumo_vaga"] = str(dados.get("resumo_vaga") or "").strip()
    resultado["exige_ingles_avancado"] = _normalizar_booleano(
        dados.get("exige_ingles_avancado")
    )

    # Preserva eventuais campos extras sem sobrescrever os padronizados.
    for chave, valor in dados.items():
        resultado.setdefault(chave, valor)

    return resultado


def parse_json_resiliente(texto: str | None) -> dict:
    """Extrai o JSON da resposta da LLM em três tentativas.

    1. `json.loads` direto;
    2. remove cercas markdown (```json ... ```) e tenta de novo;
    3. recorta do primeiro `{` ao último `}` e tenta de novo.

    Returns:
        Dicionário com, no mínimo, score/pontos_fortes/requisitos_faltantes/
        resumo_vaga. Se nada funcionar, devolve uma cópia de `RESULTADO_VAZIO`
        (score 0) — a vaga simplesmente não passa no corte.
    """
    if not texto or not isinstance(texto, str):
        return copy.deepcopy(RESULTADO_VAZIO)

    # 1ª tentativa: JSON puro, como pedido no prompt.
    dados = _tentar_json(texto.strip())

    # 2ª tentativa: sem as cercas de markdown.
    if not isinstance(dados, dict):
        dados = _tentar_json(CERCA_MARKDOWN.sub("", texto.strip()))

    # 3ª tentativa: recorta o trecho entre a primeira e a última chave.
    if not isinstance(dados, dict):
        inicio, fim = texto.find("{"), texto.rfind("}")
        if inicio != -1 and fim > inicio:
            dados = _tentar_json(texto[inicio : fim + 1])

    if not isinstance(dados, dict):
        log.warning("Resposta da LLM não pôde ser parseada como JSON: %r", texto[:200])
        return copy.deepcopy(RESULTADO_VAZIO)

    return _padronizar(dados)
