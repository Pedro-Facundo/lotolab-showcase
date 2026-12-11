# Scientific Gate derivado

Versão inicial do serviço: evidência derivada dos ledgers auditados.

## Objetivo

O Scientific Gate define o estado científico atual da LotoLab sem depender de flags preenchidas manualmente.

A operação deve preferir:

```text
Experiment Ledger
        +
Benchmark Suite Evaluation
        +
Shadow Ledger
        +
Virtual Wallet
        ↓
Scientific Gate derivado
```

O dashboard apenas exibe esse resultado.

## Origem da identidade

A avaliação sempre começa pelo `Shadow Champion` congelado em um `CompetitionPlan`.

A configuração é definida por:

- `plan_id`;
- `model_id`;
- `model_version`;
- parâmetros efetivos presentes na previsão congelada.

O serviço não procura o melhor backtest do banco e depois tenta associá-lo ao Champion.

Primeiro identifica o Champion. Depois procura evidência histórica da mesma configuração.

## Evidência histórica

Um backtest só pode sustentar o Gate quando:

- é um `walk_forward` formal registrado;
- possui o mesmo `model_id` do Champion;
- possui a mesma `model_version`;
- possui os mesmos parâmetros efetivos;
- seu payload e hashes são semanticamente válidos.

Para o controle de múltiplos testes ser considerado satisfeito, esse experimento precisa aparecer em uma avaliação familiar de Benchmark Suite válida.

Para existir sinal histórico candidato, o case correspondente também precisa sobreviver ao Holm-Bonferroni da família.

A função pura do Gate exige ainda:

```text
mean_hits > 9
IC95%_low > 9
```

Um intervalo que ainda cruza 9 não é tratado como vantagem comprovada.

## Evidência prospectiva

O Shadow é calculado apenas com as previsões do Champion do plano avaliado.

O serviço exige:

- uma única configuração de Champion por plano;
- targets sem duplicidade;
- série contínua entre o primeiro e o último target;
- payloads Shadow íntegros;
- somente concursos já avaliados entram nas métricas de acertos.

Previsões pendentes permanecem visíveis na identidade, mas não contam como observação prospectiva concluída.

## Evidência econômica

A carteira econômica também é filtrada somente pelos hashes das previsões do Champion.

Entradas de Baseline ou Challengers não entram no ROI do Champion.

Além disso, o serviço não confia cegamente nos campos persistidos da carteira. Para cada lançamento ele confere:

- `prediction_hash` pertence ao Champion;
- `contest_number` corresponde ao concurso alvo da previsão;
- `hits` correspondem à avaliação Shadow;
- custo corresponde ao preço histórico conhecido da aposta simples;
- payout corresponde à faixa oficial persistida em `prize_tiers`;
- `net = payout - cost`.

Qualquer divergência faz o Gate falhar fechado.

## Estados

Os estados continuam:

```text
RESEARCH
SHADOW_VALIDATION
NO_SIGNAL
INSUFFICIENT_POWER
CANDIDATE_SIGNAL
ELIGIBLE_FOR_REAL_MONEY_PILOT
```

### `RESEARCH`

Controles metodológicos obrigatórios ainda não estão sustentados pelos ledgers ou o backtest formal é insuficiente.

### `NO_SIGNAL`

A configuração do Champion não sobreviveu ao controle familiar histórico ou sua média não supera o baseline.

### `INSUFFICIENT_POWER`

Existe direção favorável, mas o intervalo de confiança ainda não separa o resultado do baseline.

### `SHADOW_VALIDATION`

O histórico passou pelos gates mínimos, mas ainda não existem pelo menos 100 observações prospectivas concluídas do Champion.

### `CANDIDATE_SIGNAL`

Histórico e Shadow apresentam sinal candidato, mas a evidência econômica virtual ainda é insuficiente ou não possui ROI positivo.

### `ELIGIBLE_FOR_REAL_MONEY_PILOT`

Todos os gates mínimos configurados foram satisfeitos, incluindo evidência econômica virtual.

Esse estado não significa garantia, lucro seguro ou recomendação automática de aposta.

## Fingerprint

Cada leitura produz um `evidence_fingerprint` SHA-256 calculado sobre:

- identidade do Champion;
- fonte histórica usada;
- resumo do backtest;
- resumo prospectivo;
- evidência econômica;
- decisão do Gate;
- hashes das previsões do Champion.

O fingerprint permite identificar exatamente qual conjunto de evidências sustentava o status exibido naquele momento.

## Interfaces

CLI:

```bash
lotolab-gate --db data/lotolab.db
```

Plano explícito:

```bash
lotolab-gate \
  --db data/lotolab.db \
  --plan-id shadow-plan-v0.1
```

API read-only:

```text
GET /api/v1/gate
GET /api/v1/gate?plan_id=shadow-plan-v0.1
```

Nenhuma dessas interfaces grava no banco ou altera o `CompetitionPlan`.

## Regra de interpretação

A conclusão nula continua sendo válida.

Se os ledgers não sustentarem vantagem estatística e econômica, o resultado correto é permanecer em pesquisa ou reportar ausência de sinal. O papel do Gate é impedir que entusiasmo, interface ou conveniência operacional substituam evidência.
