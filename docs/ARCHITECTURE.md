# Arquitetura

LotoLab é organizado em camadas independentes, ligadas por contratos simples. O princípio central é **separar a geração de uma previsão da sua avaliação**, de modo que nenhuma etapa possa "trapacear" olhando o futuro.

## Camadas

### Ingestão (`src/lotolab/ingestion/`)
Cliente isolado da fonte oficial, com validação rígida (15 dezenas únicas de 1 a 25, ordem do sorteio, SHA-256 do payload). A fonte é tratada como um contrato (`source_contract.py`), não como um detalhe espalhado pelo código.

### Armazenamento (`src/lotolab/storage/`)
Banco histórico auditável em SQLite, com migrações versionadas (`migrations.py`, `schema.py`). O histórico é a única fonte de verdade para backtests.

### Modelos (`src/lotolab/models/`)
Uma interface por plugin (`base.py`): todo modelo recebe apenas o histórico **anterior** ao alvo e devolve uma `Prediction` validada. Isso torna impossível, por construção, um modelo enxergar o resultado que tenta prever.

Nesta versão pública há dois baselines (`baselines.py`): aleatório uniforme e ranking de frequência. Eles existem para dar um piso de comparação — uma estratégia só interessa se vencer o acaso **e** os baselines.

### Backtest (`src/lotolab/backtest/`)
Validação *walk-forward*: treina em uma janela passada, prevê o próximo concurso, avança no tempo. Nunca há vazamento de dados futuros para o passado.

### Simulação e estatística (`src/lotolab/simulation/`, `src/lotolab/statistics/`)
Monte Carlo para significância, testes de aleatoriedade e associações. Servem para responder "esse resultado é distinguível de sorte?".

### Avaliação (`src/lotolab/evaluation/`)
Portões de validação (`gate.py`), poder estatístico (`power.py`) e o mecanismo genérico de promoção campeão/desafiante (`promotion.py`). Desempenho preditivo e econômico (`wallet.py`) são medidos separadamente.

### Shadow mode (`src/lotolab/shadow/`)
Previsões são **congeladas** (com hash e versão de modelo) antes do concurso-alvo e só então comparadas ao resultado real. Uma previsão prospectiva não pode ser recriada depois sem perder valor como evidência.

### Experimentos (`src/lotolab/experiments/`)
Um ledger reprodutível de experimentos e suítes, para que qualquer conclusão possa ser reexecutada.

### Portfólio (`src/lotolab/portfolio/`)
Comparação de estratégias contra baselines e combinação sob restrições.

## Fluxo

```text
fonte oficial
  -> ingestão + validação
  -> storage (histórico auditável)
  -> modelos (interface por plugin)
  -> backtest walk-forward
  -> Monte Carlo + estatística
  -> avaliação (gates, poder, promoção)
  -> shadow mode (previsões congeladas)
  -> ledger de experimentos
```

## O que fica fora desta versão pública

Os modelos preditivos reais, a engenharia de features e os protocolos de pesquisa adaptativa são privados. A interface (`models/base.py`) e os gates de avaliação são suficientes para entender **como** o projeto decide o que é sinal e o que é ruído, sem expor **qual** é a estratégia.
