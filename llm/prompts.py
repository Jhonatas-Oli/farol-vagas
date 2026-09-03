"""Prompts enviados à LLM.

O perfil do candidato **não vive aqui**: ele vem do `config.yaml`, para que
qualquer pessoa use o projeto com a sua própria stack sem precisar editar
código Python. Este módulo só sabe montar o pedido em volta do perfil.

Nenhuma tecnologia é citada nominalmente neste arquivo, de propósito: uma
menção fixa a qualquer stack viraria viés escondido no score de todo mundo.
"""
from sources.base import Vaga

TEMPLATE_SCORING = """Você é um recrutador técnico especialista. Analise a aderência desta vaga ao
perfil do candidato de forma criteriosa e honesta.

PERFIL DO CANDIDATO:
{perfil}

DADOS DA VAGA:
Vaga: {title}
Empresa: {company}
Local: {location}
Descrição: {description}

COMO PESAR A ADERÊNCIA (siga esta hierarquia, não invente outra):
- NÚCLEO: as tecnologias e responsabilidades que o perfil descreve como
  principais. Vaga cujo trabalho central está fora do núcleo do perfil não
  passa de 45, por melhor que a vaga pareça em si.
- FORTE: as especialidades e diferenciais que o perfil declara.
- APOIO: ferramentas de suporte citadas no perfil — somam pouco sozinhas.
- DISTANTE: tecnologias e funções que o perfil não menciona. Penalize, e
  quanto mais central for na vaga, maior a penalização.
- FORA: funções de outra carreira recebem score baixo mesmo quando citam as
  mesmas ferramentas do perfil.

FAIXAS DE SCORE (use a régua toda, não concentre tudo entre 55 e 70):
- 85 a 100: núcleo do perfil batendo em cheio, senioridade compatível e
  ainda com um ou mais diferenciais declarados no perfil.
- 70 a 84: núcleo batendo, boa aderência, com alguma ressalva.
- 50 a 69: adjacente — cobre só parte do que o perfil oferece.
- 25 a 49: stack distante, senioridade incompatível ou função de outra área.
- 0 a 24: sem relação real com o perfil.

INSTRUÇÕES:
- Penalize o score quando um requisito central da vaga não constar
  claramente no perfil — em especial os itens que o perfil declara como
  LACUNAS. Nunca presuma experiência que o perfil não afirma.
- Considere a senioridade e o modelo de trabalho declarados no perfil.
- Preencha "exige_ingles_avancado" com true APENAS se a vaga exigir, como
  requisito OBRIGATÓRIO, inglês avançado/fluente FALADO (conversação,
  reuniões, daily em inglês, "fluent English required", "English C1").
  Use false quando o inglês for apenas para leitura/escrita técnica, quando
  for listado como diferencial/desejável/"nice to have", ou quando a vaga
  não mencionar inglês. Na dúvida, use false.
- Responda EXCLUSIVAMENTE em JSON puro, sem markdown, sem texto fora do JSON:
{{
  "score": 85,
  "pontos_fortes": ["..."],
  "requisitos_faltantes": ["..."],
  "resumo_vaga": "...",
  "exige_ingles_avancado": false
}}"""


TEMPLATE_CARTA = """Você é um profissional sênior da área.
Escreva uma carta de apresentação em português, curta e direta (máx. ~120
palavras), para se candidatar à vaga. Tom profissional e focado em resolver
problemas. Baseie-se nos pontos fortes reais do candidato; não invente
experiência com ferramentas que ele não domina. Assine com o nome ao final.

Escreva em TEXTO PURO: nada de markdown, asteriscos, listas com marcadores
ou links no formato [texto](url). Se citar o portfólio, escreva a URL solta.
A carta vai para uma mensagem de Telegram e qualquer formatação vira ruído.

DADOS DO CANDIDATO:
- Nome: {nome}
- LinkedIn/Portfólio: {link}

DADOS DA VAGA:
Vaga: {title} na empresa {company}
Resumo da vaga: {resumo_vaga}
Meus pontos fortes para esta vaga: {pontos_fortes}"""


def montar_prompt_scoring(vaga: Vaga, *, perfil: str) -> str:
    """Monta o prompt da etapa 3 (score de aderência).

    Args:
        vaga: a vaga já normalizada.
        perfil: bloco de texto vindo de `candidato.perfil` no config.yaml.
            É obrigatório: pontuar sem perfil devolveria um número sem base.

    A descrição entra como veio: o corte de caracteres já aconteceu na etapa
    de filtro, para economizar tokens antes de chegar aqui.
    """
    return TEMPLATE_SCORING.format(
        perfil=perfil,
        title=vaga.title,
        company=vaga.company,
        location=vaga.location,
        description=vaga.description,
    )


def montar_prompt_carta(
    vaga: Vaga, *, resumo_vaga: str, pontos_fortes: list[str], nome: str, link: str
) -> str:
    """Monta o prompt da etapa 6 (carta de apresentação).

    Só é chamado para vagas que passaram no corte de score — gerar carta
    para vaga reprovada seria desperdício de cota.
    """
    return TEMPLATE_CARTA.format(
        nome=nome,
        link=link,
        title=vaga.title,
        company=vaga.company,
        resumo_vaga=resumo_vaga,
        pontos_fortes=", ".join(pontos_fortes) if pontos_fortes else "(não informados)",
    )
