# Experiment Ledger

## Problema

Um backtest reproduzível precisa registrar mais do que a média final de acertos. Sem um ledger, é fácil executar várias combinações de janela/parâmetros e lembrar apenas das que deram resultado melhor.

A LotoLab deve preservar também os experimentos que falharam.

## Objetivo

Criar uma trilha append-only para experimentos históricos e comparações de modelos.

Cada execução registrada deve conter pelo menos:

- identificador e versão do modelo;
- tipo de experimento;
- parâmetros serializados de forma canônica;
- seed quando aplicável;
- concurso/cutoff inicial e final;
- fingerprint SHA-256 do histórico usado;
- quantidade de observações;
- métricas principais;
- distribuição de acertos;
- pontos individuais do walk-forward;
- baseline esperado;
- versão do código/commit quando disponível;
- horário de criação;
- payload canônico e SHA-256.

## Três hashes distintos

### `experiment_key`

Identifica semanticamente o benchmark:

```text
experimento
+ modelo/versão
+ parâmetros/seed
+ fingerprint do histórico
+ revisão do código
```

O timestamp não participa dessa chave.

Executar o mesmo benchmark meia hora depois deve continuar sendo o mesmo experimento.

### `result_hash`

Hash das métricas e dos pontos individuais produzidos.

Se a mesma `experiment_key` produzir outro `result_hash`, a LotoLab trata isso como erro de não-determinismo ou mudança não versionada.

### `payload_hash`

Hash do registro completo, incluindo timestamp. Serve para auditoria do objeto persistido.

## Fingerprint histórico

O dataset é identificado por um SHA-256 canônico sobre:

```text
contest_number:source_hash
```

para todos os concursos da faixa usada.

Se a CAIXA corrigir um concurso e o estado atual mudar, novos experimentos recebem outro fingerprint sem invalidar os registros antigos.

## Regras

- `UPDATE` e `DELETE` são bloqueados por trigger;
- repetição da mesma `experiment_key` + mesmo `result_hash` é idempotente;
- mesma `experiment_key` + resultado diferente é erro;
- uma configuração diferente gera nova chave de experimento;
- resultados negativos e `NO_SIGNAL` são dados válidos;
- promoção de modelo deve referenciar experimentos existentes, não números copiados manualmente;
- o ledger não substitui o Shadow Mode: backtest continua sendo evidência histórica e Shadow continua sendo evidência prospectiva.

## Backtests formais

`run_recorded_backtest(...)` executa walk-forward, calcula o fingerprint histórico, cria o registro canônico e persiste no ledger.

Explorações ad hoc podem continuar existindo sem gravação. Comparações usadas para decisão de Champion devem preferencialmente usar o serviço registrado e informar a revisão de código.

## API

`GET /api/v1/experiments` fornece reporting somente leitura do ledger.

A API não cria nem altera experimentos.

## Comparações

O reporting deve conseguir responder:

- qual versão teve melhor desempenho fora da amostra;
- quantos experimentos foram tentados antes de encontrar um resultado;
- estabilidade por janela temporal;
- comparação com baseline de 9 acertos;
- efeito observado e incerteza;
- qual fingerprint histórico foi usado;
- se uma promoção de Champion foi apoiada por evidência registrada antes da mudança.
