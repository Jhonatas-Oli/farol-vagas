"""Detecção de idioma da descrição da vaga.

Vaga escrita inteiramente em inglês é, na prática, vaga internacional —
mesmo quando não diz explicitamente que exige outro idioma. Como o candidato
só quer vagas em português, elas são descartadas.

Roda em Python puro, antes da LLM: corta volume de graça, o que importa
ainda mais com o pipeline executando a cada 2 horas.

A heurística conta **palavras funcionais** (artigos, preposições, verbos
auxiliares) de cada idioma. Termo técnico não entra na conta — uma descrição
brasileira normal é cheia de "Backend", "cache", "deploy", e isso não pode
ser confundido com texto em inglês.
"""
import re

# Palavras funcionais frequentes e discriminativas. Escritas sem acento
# porque o texto é normalizado antes da comparação: muitos anúncios vêm sem
# acentuação nenhuma, e isso não pode virar falso positivo.
PALAVRAS_PT = {
    "de", "da", "do", "das", "dos", "para", "com", "que", "nao", "uma", "um",
    "em", "por", "voce", "sera", "nossa", "nosso", "ser", "ter", "mais",
    "como", "sua", "seu", "sao", "esta", "pelo", "pela", "quem", "onde",
    "atuar", "vaga", "experiencia", "conhecimento", "necessario", "desejavel",
    "trabalho", "equipe", "empresa", "area", "buscamos", "procuramos",
    "oferecemos", "responsavel", "atividades", "requisitos", "diferencial",
    "remoto", "contratacao", "desenvolvedor", "pessoa", "vai", "alem",
}

PALAVRAS_EN = {
    "the", "and", "of", "to", "in", "for", "with", "you", "we", "our", "your",
    "is", "are", "will", "have", "has", "this", "that", "be", "on", "at",
    "as", "from", "their", "they", "who", "what", "should", "would", "can",
    "looking", "join", "team", "role", "skills", "experience", "required",
    "responsibilities", "requirements", "candidate", "company", "work",
    "working", "ability", "strong", "years", "including", "about", "us",
}

# Palavras iguais nos dois idiomas ou ambíguas demais para pontuar.
NEUTRAS = {"a", "o", "e", "no", "na", "os", "as", "so", "or", "an", "it", "if"}

TOKEN = re.compile(r"[a-z']+")

ACENTOS = str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçñ", "aaaaaeeeeiiiiooooouuuucn")

# Mínimo de palavras funcionais para arriscar uma classificação. Abaixo
# disso o texto é curto ou é só uma lista de tecnologias — descartar seria
# chute, e chute aqui joga vaga boa fora.
MINIMO_DE_SINAIS = 5

# O inglês precisa dominar com folga. Um parágrafo institucional em inglês
# dentro de uma vaga brasileira não pode derrubá-la.
FATOR_DE_DOMINIO = 3


def _tokens(texto: str) -> list[str]:
    return TOKEN.findall(texto.lower().translate(ACENTOS))


def parece_ingles(texto: str | None) -> bool:
    """Diz se o texto está escrito majoritariamente em inglês.

    Conservador de propósito: na dúvida devolve False e deixa a vaga seguir
    para a LLM, que decide com muito mais contexto. Descartar por engano é
    pior do que gastar uma chamada a mais.
    """
    if not texto:
        return False

    palavras = [t for t in _tokens(str(texto)) if t not in NEUTRAS]

    pt = sum(1 for p in palavras if p in PALAVRAS_PT)
    en = sum(1 for p in palavras if p in PALAVRAS_EN)

    if en < MINIMO_DE_SINAIS:
        return False

    # Qualquer presença relevante de português já indica vaga brasileira.
    return en >= pt * FATOR_DE_DOMINIO
