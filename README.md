<div align="center">

<img src="icon.ico" width="72" alt="Local Tatooine">

# Local Tatooine

**Monitoramento de posicionamento local no Google Maps — dashboard web + CLI, com sua própria chave de API.**

Acompanhe onde o negócio do seu cliente aparece para cada palavra-chave, compare com os concorrentes do entorno, veja a evolução histórica e gere relatórios — tudo rodando localmente, sem mensalidade de SaaS.

[Funcionalidades](#funcionalidades) ·
[Instalação](#instalação) ·
[Primeiro uso — sua chave de API](#-primeiro-uso--configurando-sua-chave-de-api) ·
[Interface web](#interface-web) ·
[Linha de comando](#linha-de-comando-cli) ·
[Sistema de pontuação](#sistema-de-pontuação-0100)

</div>

---

## O que é

O **Local Tatooine** automatiza uma pergunta que toda agência/consultoria de SEO local precisa responder toda semana: *"em que posição meu cliente aparece no Google Maps para cada palavra-chave, e como isso mudou desde a última vez?"*

Ele consulta o Google Maps (via [SerpApi](https://serpapi.com/)), calcula um **score de perfil (0–100)** para o negócio e seus concorrentes diretos, guarda o histórico de cada busca e organiza tudo em um dashboard — ou, se preferir, numa CLI para automatizar em cron/scripts.

<p align="center">
  <img src="docs/screenshot-configurar.png" width="820" alt="Local Tatooine — tela de primeiro uso, configuração da chave de API">
</p>

## Funcionalidades

- **Dashboard** com todos os clientes, keywords monitoradas e posição/score mais recentes
- **Cadastro guiado de cliente** — busca por nome ou colando a URL do Google Maps, com detecção automática de coordenadas
- **Múltiplas localizações por cliente** (ex.: filiais) e múltiplas keywords
- **Histórico de posicionamento** por keyword, com gráfico de evolução
- **Comparativo com concorrentes** (top 3 por keyword) e **share of voice**
- **Grade geográfica (geo-grid)** — simula buscas em pontos ao redor do endereço para visualizar o alcance real do ranqueamento
- **Sugestão de keywords**, análise de avaliações, velocidade de novas reviews
- **Checklist de otimização de perfil** por cliente
- **Exportação de relatório em HTML** pronto para enviar ao cliente
- Todo o histórico é salvo em CSV (`utf-8-sig`, separador `;`) — abre direto no Excel

## Instalação

Requer **Python 3.9+**.

```bash
git clone https://github.com/SaldanhaC3/local-tatooine.git
cd local-tatooine
pip install -r requirements.txt
```

### 🤖 Peça para a sua IA instalar isso

Se você usa um assistente de IA com acesso ao terminal (Claude Code, Cursor, Copilot Workspace, etc.), cole o prompt abaixo — ele clona, instala e sobe a aplicação sozinho.

```
Instale a aplicação "Local Tatooine" a partir de
https://github.com/SaldanhaC3/local-tatooine

Siga estes passos:
1. Clone o repositório para uma pasta apropriada (pergunte onde, se não for óbvio).
2. Rode `pip install -r requirements.txt` dentro da pasta clonada.
3. Inicie a aplicação com `python app.py` (ou, no Windows, `iniciar.bat`) e
   confirme que ela sobe em http://localhost:8000.
4. A aplicação precisa de uma chave própria da SerpApi para funcionar — na
   primeira execução, ela mesma vai me pedir para colar a chave numa tela de
   configuração dentro do navegador. NÃO tente obter, gerar ou adivinhar uma
   chave por conta própria: apenas me diga que preciso criar uma gratuita em
   https://serpapi.com/users/sign_up e copiá-la de
   https://serpapi.com/manage-api-key, e espere eu colar na tela do app.
5. Depois de eu configurar a chave, confirme que o dashboard carrega.

Não crie nem edite o arquivo .env manualmente — a interface já resolve isso
sozinha e salva a chave localmente em data/settings.json, fora do controle
de versão.
```

## 🔑 Primeiro uso — configurando sua chave de API

O Local Tatooine consulta o Google Maps através da **[SerpApi](https://serpapi.com/)** (não usa a Google Places API diretamente, para evitar a complexidade de faturamento do Google Cloud). Cada pessoa usa a própria chave, gratuita:

1. Crie uma conta em [serpapi.com/users/sign_up](https://serpapi.com/users/sign_up) — o plano gratuito já inclui buscas mensais suficientes para testar.
2. Copie sua chave em [serpapi.com/manage-api-key](https://serpapi.com/manage-api-key).
3. Rode a aplicação:

```bash
python app.py
# ou dê dois cliques em iniciar.bat (Windows)
```

Na primeira execução, a interface web pede a chave automaticamente e a salva localmente em `data/settings.json` — **não é preciso editar nenhum arquivo `.env` nem tocar em código**. Da próxima vez que abrir, ela já lembra. Para trocar a chave depois, use o item **"Chave da API"** no menu lateral.

> A chave nunca é enviada para nenhum lugar além da própria SerpApi durante as buscas, fica só no seu computador, e nunca vai para o repositório (está no `.gitignore`).

### Uso avançado (variável de ambiente)

Se preferir configurar por ambiente — por exemplo, para rodar em servidor ou CI — copie `.env.example` para `.env` e defina `SERPAPI_KEY`. Uma variável de ambiente sempre tem prioridade sobre a chave salva pela interface.

```bash
cp .env.example .env
# edite .env e defina SERPAPI_KEY=sua_chave
```

## Interface web

```bash
python app.py
```

Abre em `http://localhost:8000`. Navegue pelo **Dashboard** para ver todos os clientes, clique em **Novo Cliente** para cadastrar (busca por nome ou cola a URL do Google Maps), e entre em um cliente para rodar análises, ver histórico, concorrentes, grade geográfica e gerar o relatório em HTML.

## Linha de comando (CLI)

Para quem prefere automatizar (ex.: agendar via cron/Agendador de Tarefas):

```bash
# Cadastrar cliente (fluxo interativo)
python main.py add-client

# Listar clientes cadastrados
python main.py list-clients

# Rodar análise de um cliente
python main.py run --client clinica_silva

# Filtrar por uma keyword específica
python main.py run --client clinica_silva --keyword "clínica estética são paulo"

# Modo verboso (mostra todos os resultados, não só o resumo)
python main.py run --client clinica_silva --verbose

# Rodar para todos os clientes cadastrados
python main.py run --all

# Ver histórico de uma keyword
python main.py history --client clinica_silva --keyword "clínica estética são paulo"

# Comparativo do cliente vs. top 3 concorrentes por keyword
python main.py compare --client clinica_silva
```

Na primeira execução sem chave configurada, a CLI também oferece cadastrá-la interativamente (fica salva no mesmo `data/settings.json` usado pela interface web — as duas formas de uso compartilham a mesma configuração).

## Sistema de pontuação (0–100)

Cada perfil (seu cliente ou um concorrente) recebe um score calculado a partir dos dados públicos do Google Maps:

| Critério | Pontos |
|---|---|
| Volume de avaliações (200+) | até 25 |
| Nota média (rating) | até 20 |
| Website cadastrado | +8 |
| Horário de funcionamento preenchido | +8 |
| Fotos no perfil | +7 |
| Descrição/resumo editorial | +7 |
| Variedade de categorias (3+) | até 10 |
| Status operacional ativo | +15 |
| **Total máximo** | **100** |

O score existe para dar um número único e comparável entre concorrentes — útil para argumentar com o cliente por que ele está atrás (ou à frente) de um concorrente específico.

## Arquivos gerados

Tudo fica em `data/` (não versionado — são dados de negócio de cada instalação, não código):

| Pasta | Conteúdo |
|---|---|
| `data/settings.json` | Sua chave de API (gerada pela interface, nunca commitada) |
| `data/clients/` | Cadastro de clientes (`clients.csv`) |
| `data/snapshots/` | Resultado bruto de cada busca |
| `data/history/` | Série histórica de posição e score por keyword |
| `data/competitors/` | Dados detalhados dos concorrentes |
| `data/reports/` | Relatório consolidado por execução |
| `data/grid/` | Resultados da grade geográfica |
| `data/checklist/` | Checklist de otimização por cliente |

Todos os CSVs usam separador `;` e codificação `utf-8-sig` para compatibilidade com Excel no Windows.

## Custos e limites da SerpApi

A SerpApi tem um plano gratuito com cota mensal limitada de buscas (suficiente para testar e para poucos clientes). Planos pagos escalam por volume de buscas/mês — consulte os valores atuais em [serpapi.com/pricing](https://serpapi.com/pricing). O app mostra na interface quantas buscas já foram usadas no período, para você acompanhar sua cota.

## Arquitetura

```
local-tatooine/
├── app.py             # interface web (Flask) — dashboard, rotas de cliente, configuração
├── main.py            # interface de linha de comando (argparse)
├── config.py           # carregamento/persistência da chave de API e diretórios de dados
├── places_api.py       # integração com a SerpApi + normalização da resposta
├── maps_url.py          # resolve URLs do Google Maps (curtas e longas) para place_id
├── analyzer.py          # cálculo do score de perfil e comparação com concorrentes
├── data_manager.py      # leitura/escrita dos CSVs em data/
├── reporter.py          # geração do relatório HTML
├── templates/            # HTML (Jinja2) da interface web
└── static/               # CSS e JS da interface web
```

## Segurança e privacidade

- **A aplicação escuta apenas em `localhost`** (`127.0.0.1`). Ela guarda sua chave de API e os dados dos seus clientes, então não fica acessível a outras máquinas da rede — importante em Wi-Fi compartilhado (coworking, cafeteria). Para expor deliberadamente, defina `HOST=0.0.0.0`, sabendo do risco.
- **O debugger do Werkzeug fica desligado** por padrão, pois permite execução de código na máquina. Em desenvolvimento, ative conscientemente com `TATOOINE_DEBUG=1`.
- **Sua chave de API nunca sai do seu computador**, exceto nas chamadas à própria SerpApi. Fica em `data/settings.json`, que está no `.gitignore`.
- **Nomes e categorias vindos do Google Maps são tratados como conteúdo não confiável** e escapados antes de exibidos — qualquer pessoa pode cadastrar um negócio no Maps com um nome contendo HTML.
- Nenhum dado de clientes (`data/`) é versionado: cada instalação mantém os seus, localmente.

## Licença

[MIT](LICENSE) — use, modifique e distribua livremente.

---

<div align="center">
<sub>by <a href="https://www.linkedin.com/in/luizgabrielsaldanha/">Gabriel Saldanha</a></sub>
</div>
