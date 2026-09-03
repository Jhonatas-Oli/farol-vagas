# 🔦 Farol de Vagas

[![Testes](https://github.com/lucasvpm/farol-vagas/actions/workflows/testes.yml/badge.svg)](https://github.com/lucasvpm/farol-vagas/actions/workflows/testes.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![Licença MIT](https://img.shields.io/badge/licença-MIT-green.svg)](LICENSE)
[![Custo](https://img.shields.io/badge/custo-R$%200%2Fmês-brightgreen.svg)](#por-que-cabe-no-plano-gratuito)

Busca vagas de emprego sozinho, pontua a aderência ao **seu** perfil com uma LLM gratuita,
escreve um rascunho de carta de apresentação e manda tudo no seu Telegram — uma mensagem
por vaga, com o link para aplicar.

Roda no GitHub Actions via cron. **Custo: R$ 0** — só tiers gratuitos, sem cartão de
crédito, sem servidor, sem mensalidade.

---

## Créditos e por que este projeto existe

A ideia é da **[Rafaella Ballerini](https://github.com/rafaballerini)**, que montou essa
automação com **n8n** e compartilhou tudo publicamente:
👉 **[rafaballerini/CodigosBuscaDeEmpregoN8N](https://github.com/rafaballerini/CodigosBuscaDeEmpregoN8N)**

As 7 etapas do pipeline (buscar → filtrar → pontuar com IA → estruturar → cortar por score
→ gerar carta → notificar) vêm direto do fluxo que ela desenhou. Se você prefere trabalhar
visualmente, com nós e arrastar caixinhas, **vá pelo n8n — o material dela é excelente e
mais didático que este repositório.**

**Este projeto é uma alternativa para quem não quer pagar mensalidade nem hospedar nada.**

O n8n é ótimo, mas para deixá-lo rodando 24/7 você precisa de uma das duas coisas:

- **n8n Cloud** — a partir de ~€ 20/mês, e o plano gratuito é só teste; ou
- **auto-hospedagem** — VPS, Docker, atualizações, backup, domínio, monitorar se caiu.

Aqui a execução acontece dentro do **GitHub Actions**, que já é gratuito. Não há servidor
para manter, nada roda na sua máquina, e o custo mensal fica em **R$ 0** de verdade.

O que muda na prática:

| | n8n | Este projeto |
|---|---|---|
| Custo mensal | ~€ 20 (cloud) ou VPS | **R$ 0** |
| Infraestrutura | servidor/container | nenhuma — roda no Actions |
| Como você edita | interface visual | um arquivo `config.yaml` |
| Se a fonte de vagas cai | o fluxo para | **cai para a próxima fonte automaticamente** |
| Testes | manual | 337 testes automatizados |

Se um dia o n8n fizer mais sentido para você, o repositório da Rafa continua sendo o
melhor ponto de partida. Este aqui é para quem quer a mesma ideia rodando de graça.

---

## Como funciona

```
1. Busca ──────► Apify ──falhou/sem cota──► JSearch ──falhou/sem cota──► jobspy
                   │                           │                           │
                   └───────────────────────────┴───────────────────────────┘
                                        │
2. Filtro de título (Python puro) · descarta vagas em inglês · corta descrição
                                        │
3. Deduplicação — descarta o que já foi notificado (antes da IA, p/ poupar cota)
                                        │
4. Score de aderência 0–100 ──► Groq ──sem cota──► Gemini
                                        │
5. Corte: score >= 70?  ──não──► fim (registra, não repontua amanhã)
                       └─sim──► exige inglês C1 falado? ──sim──► descarta
                                                        └─não──►
                                        │
6. Carta de apresentação (só para as aprovadas)
                                        │
7. Telegram — uma mensagem por vaga
```

**Três fontes em cascata.** APIs gratuitas de vagas têm cota baixa e caem. Se a Apify
acabar o crédito, o JSearch assume; se ele também falhar, o jobspy (scraping, sem chave)
entra como rede de segurança. O mesmo vale para a IA: Groq primeiro, Gemini de reserva.

Se **as três fontes** falharem, você recebe um alerta no Telegram. O pipeline nunca falha
em silêncio.

---

## Serve para a sua carreira, seja ela qual for

Não há nenhuma tecnologia fixa no código. Front-end, back-end, dados, mobile, design,
produto, QA, infra — você descreve seu perfil no `config.yaml` e a IA passa a julgar as
vagas com base nele. O exemplo que vem no arquivo é de uma pessoa desenvolvedora backend
Python; troque inteiro pelo seu.

---

## Passo a passo

### 1. Instalar

O projeto fixa a versão do Python em **`.python-version`** (`3.12`) — mesmo papel do
`.nvmrc` no Node. Quem lê esse arquivo é o [uv](https://docs.astral.sh/uv/), e o GitHub
Actions usa o mesmo arquivo: **local e CI rodam a mesma versão.**

```bash
git clone https://github.com/SEU-USUARIO/farol-vagas.git
cd farol-vagas

# Instale o uv uma vez (se ainda não tiver):
#   powershell -c "irm https://astral.sh/uv/install.ps1 | iex"     # Windows
#   curl -LsSf https://astral.sh/uv/install.sh | sh                # Linux/macOS

uv python install 3.12
uv venv
uv pip install -r requirements-dev.txt -r requirements-jobspy.txt
```

> **Por que 3.12 e não a mais nova?** O `python-jobspy` (terceira fonte) fixa
> `NUMPY==1.26.3`, que não tem wheel para 3.14 — a instalação quebra. Em 3.12 as três
> fontes funcionam. Se o jobspy não instalar no seu ambiente, nada quebra: a fonte se
> declara indisponível e o fallback segue.

### 2. Criar o bot do Telegram

1. No Telegram, procure **@BotFather** e mande `/newbot`.
2. Escolha um nome e um username (precisa terminar em `bot`).
3. Ele devolve o token — é o seu `TELEGRAM_BOT_TOKEN`.

### 3. Descobrir o seu `TELEGRAM_CHAT_ID`

> ⚠️ **O passo 1 é o que mais gera erro.** Sem ele todo envio falha com
> `Bad Request: chat not found`, e o `getUpdates` volta vazio. O Telegram proíbe bots de
> iniciar conversa — **você** precisa falar primeiro.

1. Abra a conversa com o bot que você criou e mande **`/start`**.
2. Abra no navegador: `https://api.telegram.org/bot<SEU_TOKEN>/getUpdates`
3. Procure `"chat":{"id":123456789` — esse número é o seu `TELEGRAM_CHAT_ID`.
   Em conversa privada tem ~10 dígitos e é positivo; em grupo é negativo e começa com `-100`.

### 4. Pegar as chaves das APIs

| Chave | Onde pegar | Plano gratuito |
|---|---|---|
| `APIFY_TOKEN` | [console.apify.com](https://console.apify.com/settings/integrations) | crédito mensal (US$ 5), sem cartão |
| `JSEARCH_API_KEY` | [RapidAPI → JSearch](https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch) → plano **Basic** | ~200 requisições/mês |
| `GROQ_API_KEY` | [console.groq.com/keys](https://console.groq.com/keys) | 30 req/min, 1.000 req/dia |
| `GEMINI_API_KEY` | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | ~250 req/dia |

A terceira fonte (jobspy) faz scraping direto e **não precisa de chave**.

> Nenhuma chave é obrigatória. Sem `APIFY_TOKEN`, por exemplo, a fonte se declara
> indisponível e a cascata pula para a próxima. O mínimo útil é: **uma fonte + uma IA +
> o Telegram**.

### 5. Configurar

```bash
cp .env.example .env    # COPIE, não renomeie — o .env.example precisa continuar existindo
```

Preencha o `.env` com as chaves. Ele está no `.gitignore` — **nunca comite credenciais**.

Depois abra o **`config.yaml`** e preencha três coisas:

```yaml
candidato:
  nome: "Seu Nome Completo"
  link: "https://linkedin.com/in/seu-perfil"
  perfil: |
    - Função: ...
    - Senioridade: ...
    - Stacks principais: ...
    ...
    LACUNAS (a IA deve tratar como requisito faltante):
    - ...
```

> **O bloco `perfil` é o que separa um resultado bom de um inútil.** Seja concreto:
> descreva o que você realmente faz, não o que gostaria de fazer.
>
> E não pule as **LACUNAS** — liste o que aparece muito em vagas da sua área mas você
> não domina. Sem isso a IA infla o score e escreve cartas prometendo o que você não
> sabe fazer. É a parte mais valiosa e a mais esquecida.

Ajuste também `busca.keywords`, `filtro.titulos_foco` e `filtro.termos_descarte` para a
sua área — tudo comentado dentro do arquivo.

### 6. Primeiro teste local

```bash
pytest -q                 # 337 testes, offline, sem precisar de chave nenhuma
python main.py --dry-run  # pipeline completo, mensagens no terminal, sem enviar nada
python main.py            # valendo — deve chegar mensagem no seu Telegram
python main.py            # de novo: NÃO deve chegar nada (prova a deduplicação)
```

No log você acompanha cada etapa:

```
[INFO] sources.orquestrador: Fonte 'apify' respondeu com 25 vagas
[INFO] filtros: Filtro de título: 18 de 44 vagas aprovadas
[INFO] filtros: Filtro de idioma: 6 vagas em inglês descartadas
[INFO] dedup.store: Deduplicação: 1 de 10 vagas são novas
[INFO] farol: Vaga 'Pessoa Desenvolvedora Backend' (ACME): score 82
[INFO] farol: Resumo: 44 encontradas | 10 após filtro | 1 novas | 1 aprovadas | 1 enviadas
```

### 7. Ligar o agendamento

1. Suba o repositório no GitHub (pode ser **privado** — cabe no plano gratuito).
2. **Settings → Secrets and variables → Actions → New repository secret** e cadastre:
   `APIFY_TOKEN`, `JSEARCH_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`,
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
3. **Settings → Actions → General → Workflow permissions** → marque
   **Read and write permissions** (o job precisa comitar o histórico de vagas enviadas).
4. **Actions → Farol de Vagas → Run workflow** para disparar manualmente e conferir o log
   antes de confiar no cron.

O cron está em `0 */2 * * *` — **a cada 2 horas**. Para mudar, edite
`.github/workflows/cron.yml` (o GitHub usa **sempre UTC**).

> **Neste repositório o cron está desativado de propósito** — ele é a vitrine, não tem
> secrets configurados e rodaria de duas em duas horas sem fazer nada. No **seu** fork ele
> vem ativo; se aparecer desativado, é só clicar em "Enable workflow" na aba Actions.
>
> O agendador do GitHub **atrasa**: o cron entra numa fila global e pode rodar de 5 a 30
> minutos depois do horário. É normal. Ele também hiberna após 60 dias sem atividade no
> repositório — o commit automático do histórico costuma bastar para manter ativo.

---

## Por que cabe no plano gratuito

Números **medidos em execução real**, não estimados.

**Minutos do GitHub Actions** (2.000/mês grátis em repo privado; ilimitado em público):

| | |
|---|---|
| Tempo por execução | **~110 s** |
| Consumo mensal (12x/dia) | **~660 min** — 33% do limite |

**Crédito da Apify** (US$ 5,00/mês grátis): com `limite_por_fonte: 25`, cada busca custa
~US$ 0,0025. São 2 buscas por execução, 12 execuções por dia: **~US$ 1,80/mês**.

| Frequência | Apify/mês | Cabe nos US$ 5? |
|---|---|---|
| a cada 6h | US$ 0,60 | sim |
| **a cada 2h** | **US$ 1,80** | **sim** |
| a cada 1h | US$ 3,60 | sim, mas sem folga |

As demais cotas sobram: Groq 1.000 req/dia (uso real ~130), Gemini como fallback, e a
deduplicação faz a maioria das execuções não chamar a IA nenhuma vez.

> `tests/test_workflow.py` guarda esse orçamento: se alguém aumentar a frequência do
> cron, subir o `limite_por_fonte` ou remover o `timeout-minutes`, **a suíte quebra antes
> de a conta chegar**.

---

## Ajustes que você provavelmente vai querer fazer

Tudo em `config.yaml`, sem tocar em código:

| O quê | Onde | Observação |
|---|---|---|
| Seu perfil para a IA | `candidato.perfil` | o que mais afeta a qualidade do score |
| Termos de busca | `busca.keywords` | cada termo vira uma rodada |
| Nota de corte | `score_minimo` | comece em 70 e ajuste |
| Teto de vagas por execução | `filtro.max_vagas` | protege a cota da IA |
| Palavras que aprovam/reprovam o título | `filtro.titulos_foco` / `termos_descarte` | ⚠️ o `"java "` tem espaço no fim de propósito: é o que impede descartar **JavaScript** |
| Descartar vagas em inglês | `filtro.descartar_vagas_em_ingles` | vaga só em inglês é tratada como internacional |
| Descartar vagas que exigem inglês C1 | `descartar_ingles_avancado` | a IA distingue inglês falado obrigatório de inglês técnico |
| Ordem do fallback | `fontes.ordem` | reordene e a cascata muda |
| Modelo da IA | `llm.groq.modelo` / `llm.gemini.modelo` | ver aviso abaixo |
| Actor da Apify | `fontes.apify.actor_id` + `input_map` | ver aviso abaixo |

> **Os dois pontos que mais quebram com o tempo:**
>
> **Modelo da Groq.** Eles descontinuam modelos sem aviso. Se vier `404 model_not_found`:
> ```bash
> curl -s https://api.groq.com/openai/v1/models -H "Authorization: Bearer $GROQ_API_KEY" | grep '"id"'
> ```
>
> **Actor da Apify.** Actors viram pagos e respondem `403 actor-is-not-rented`. Escolha um
> com `pricingModel: FREE` na [store](https://apify.com/store?search=jobs) e ajuste o
> `input_map` — cada actor nomeia os campos de entrada do seu jeito
> (`keyword` vs `title`, `results_wanted` vs `rows`).

---

## Estrutura

```
main.py                  orquestrador das 7 etapas
config.yaml              tudo que é editável, incluindo o seu perfil
core/                    config, logging e a política HTTP (timeout/retry/cota)
filtros.py               filtro de título e corte de descrição
idioma.py                detecta vaga escrita em inglês (heurística, sem IA)
sources/                 base.py (contrato) + os 3 adapters + a cascata de fallback
llm/                     prompts, parsing resiliente, clientes Groq/Gemini, avaliador
notify/telegram.py       formatação e envio das mensagens
dedup/                   histórico do que já foi notificado
tests/                   337 testes, rodam offline e sem chaves
```

```bash
pytest -q                                      # tudo
pytest tests/test_orquestrador_fontes.py -v    # só a cascata de fallback
```

Nenhum teste toca a rede: as chamadas HTTP são interceptadas pelo `responses`, e o disco
usa diretórios temporários.

---

## ⚠️ Nota sobre termos de uso

Automatizar coleta de vagas do LinkedIn é zona cinzenta frente aos ToS da plataforma. A
ordem do fallback foi escolhida com isso em mente: **agregadores primeiro** (Apify e
JSearch, que operam a coleta por conta própria), e o **jobspy por último**, justamente
porque ele raspa direto. Nenhuma etapa usa a sua conta pessoal do LinkedIn ou pede login.

Use por sua conta e risco, com bom senso e sem volume abusivo.

---

## Licença

MIT — use, modifique e compartilhe à vontade.

Se este projeto te ajudar, considere dar uma estrela também no
**[repositório original da Rafaella Ballerini](https://github.com/rafaballerini/CodigosBuscaDeEmpregoN8N)**,
que teve a ideia primeiro.
