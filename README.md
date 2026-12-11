# LotoLab

[![tests](https://github.com/Pedro-Facundo/lotolab-showcase/actions/workflows/tests.yml/badge.svg)](https://github.com/Pedro-Facundo/lotolab-showcase/actions/workflows/tests.yml)

> **EN:** A quantitative research lab that tests lottery-prediction hypotheses against chance with scientific rigor — walk-forward backtesting without data leakage, statistical-power gates, Monte Carlo significance, and an auditable ledger of predictions frozen *before* each draw. This is a **public showcase** of the engineering and scientific framework; the proprietary predictive models are intentionally not included (see [What is not here](#o-que-não-está-aqui)).

LotoLab é um laboratório quantitativo de loterias. Ele mede sinais, testa hipóteses **contra o acaso** e mantém um histórico auditável de previsões feitas **antes** dos sorteios. A primeira modalidade estudada é a Lotofácil.

O objetivo nunca foi "gerar números da sorte". É responder, com método, a uma pergunta honesta: *existe algum sinal defensável no histórico, ou tudo é compatível com aleatoriedade?* O sistema é construído para poder responder **"não há sinal"** — e tratar isso como um resultado válido.

## Princípios

- ciência antes de aposta;
- nenhuma hipótese é aceita só porque "funciona" no histórico;
- toda estratégia é comparada com baseline aleatório e baseline de frequência;
- backtests respeitam o tempo e evitam vazamento de dados (walk-forward);
- previsões prospectivas são congeladas antes do concurso-alvo;
- score estatístico não é apresentado como probabilidade real sem justificativa;
- resultados nulos são válidos;
- desempenho preditivo e desempenho econômico são avaliados separadamente;
- nada de martingale ou recuperação automática de perdas.

## O que este repositório demonstra

- **Backtest walk-forward** sem vazamento temporal (`src/lotolab/backtest/walk_forward.py`).
- **Gates estatísticos** e **poder de teste** antes de aceitar qualquer estratégia (`src/lotolab/evaluation/`).
- **Simulação de Monte Carlo** para significância (`src/lotolab/simulation/monte_carlo.py`).
- **Testes de aleatoriedade** e associações (`src/lotolab/statistics/`).
- **Shadow mode**: previsões congeladas e comparadas às cegas (`src/lotolab/shadow/`).
- **Ledger de experimentos** reprodutível (`src/lotolab/experiments/`).
- **Interface de modelos** por plugin (`src/lotolab/models/base.py`) com dois **baselines** de exemplo: aleatório uniforme e ranking de frequência.
- **119 testes** cobrindo o arcabouço.

## O que *não* está aqui

Este é um recorte público, feito para avaliação. Os **modelos preditivos proprietários**, a **engenharia de features** e os **protocolos de pesquisa adaptativa** do LotoLab foram deliberadamente removidos e permanecem privados. No lugar deles ficam dois baselines simples que respeitam a mesma interface (`models/base.py`), o que permite rodar o pipeline de ponta a ponta sem expor a estratégia real.

Em dados aleatórios, os baselines **não** batem o acaso — e é exatamente isso que o arcabouço precisa ser capaz de mostrar.

## Como rodar

Requer Python 3.11+.

```bash
python -m venv .venv
. .venv/Scripts/activate        # Windows (PowerShell/Git Bash)
# source .venv/bin/activate     # Linux/macOS
pip install -e ".[dev,api]"
```

Rodar os testes:

```bash
python -m pytest -q
```

Explorar a CLI:

```bash
python -m lotolab.cli --help
```

Um backtest walk-forward com o baseline de frequência (precisa de um banco histórico; veja `docs/DATA_MODEL.md`):

```bash
python -m lotolab.cli backtest --model frequency_rank --window 50 --min-train 200
```

## Arquitetura

```text
fonte oficial
  -> coleta e validação
  -> banco histórico auditável
  -> modelos (interface por plugin)
  -> backtest walk-forward
  -> Monte Carlo e significância
  -> champion x challengers
  -> shadow mode (previsões congeladas)
  -> avaliação prospectiva
  -> gates de validação estatística
```

Detalhes em [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), e o método em [`docs/SCIENTIFIC_METHOD.md`](docs/SCIENTIFIC_METHOD.md), [`docs/SCIENTIFIC_GATE.md`](docs/SCIENTIFIC_GATE.md) e [`docs/STATISTICAL_POWER.md`](docs/STATISTICAL_POWER.md).

## Aviso

LotoLab é um projeto de **pesquisa estatística**. Loteria é um jogo de azar: nada aqui promete, prevê ou aumenta chance de ganho, e o projeto existe em boa parte para demonstrar, com método, quando **não** há sinal. Não jogue esperando retorno.

## Sobre o desenvolvimento

Arquitetura, decisões de projeto, método científico e revisão são meus. Parte da implementação foi feita com apoio de assistentes de IA, sob minha direção e revisão.

## Feedback

Sugestões, críticas e relatos são muito bem-vindos — veja [`CONTRIBUTING.md`](CONTRIBUTING.md). Abra uma *Issue* ou use as *Discussions*.

## Licença

Código-fonte disponível para **leitura e avaliação**. Não é software livre: cópia, reuso ou redistribuição não são permitidos. Veja [`LICENSE`](LICENSE).
