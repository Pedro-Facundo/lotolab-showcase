# Modelo de dados inicial

Este documento descreve o modelo lógico v0.1. A implementação pode ajustar nomes e tipos desde que preserve rastreabilidade temporal e reprodutibilidade.

## draws

Um registro por concurso.

Campos mínimos:

- `id`;
- `game`;
- `contest_number`;
- `draw_date`;
- `source_url`;
- `source_retrieved_at`;
- `validated_at`;
- `raw_hash`;
- `created_at`;
- `updated_at`.

Restrições:

- modalidade + concurso únicos;
- data válida;
- concurso positivo;
- nenhuma atualização silenciosa de um resultado já validado sem trilha de auditoria.

## draw_numbers

Uma linha por dezena sorteada.

Campos:

- `draw_id`;
- `number`;
- `position` quando a fonte oficial fornecer ordem relevante.

Para Lotofácil:

- exatamente 15 dezenas por concurso;
- cada dezena entre 1 e 25;
- nenhuma duplicata dentro do concurso.

## model_versions

Representa uma configuração reproduzível de modelo.

Campos mínimos:

- `id`;
- `model_name`;
- `version`;
- `code_revision`;
- `parameters_json`;
- `created_at`;
- `retired_at`;
- `notes`.

## predictions

Uma previsão para um concurso alvo.

Campos mínimos:

- `id`;
- `game`;
- `target_contest_number`;
- `model_version_id`;
- `role`: Champion ou Challenger;
- `training_cutoff_contest`;
- `created_at`;
- `locked_at`;
- `payload_hash`;
- `status`.

Restrições:

- previsão não pode usar concurso igual ou posterior ao alvo;
- payload congelado não pode ser modificado em lugar;
- correções precisam gerar novo registro ou evento de auditoria.

## prediction_numbers

Ranking completo produzido pelo modelo.

Campos:

- `prediction_id`;
- `number`;
- `rank`;
- `selected`;
- `score_total`;
- `score_components_json`.

Guardar o ranking completo é preferível a guardar somente as dezenas selecionadas porque permite avaliar capacidade de ordenação posteriormente.

## prediction_results

Avaliação posterior da previsão.

Campos mínimos:

- `prediction_id`;
- `draw_id`;
- `hits`;
- `evaluated_at`;
- `random_baseline_mean`;
- `monte_carlo_percentile`;
- `p_value` quando aplicável;
- `metrics_json`.

## virtual_wallet

Representa a hipótese econômica de executar exatamente a previsão oficial.

Campos mínimos:

- `prediction_id`;
- `stake_virtual`;
- `prize_virtual`;
- `net_result`;
- `roi`;
- `official_prize_reference`;
- `calculated_at`.

## experiments

Registro de experimentos históricos e simulações.

Campos mínimos:

- `id`;
- `experiment_type`;
- `model_version_id`;
- `start_contest`;
- `end_contest`;
- `parameters_json`;
- `seed` quando aplicável;
- `started_at`;
- `finished_at`;
- `status`;
- `result_summary_json`.

## audit_events

Trilha para eventos que não devem desaparecer do histórico.

Exemplos:

- previsão congelada;
- Champion promovido;
- fonte oficial alterada;
- resultado oficial corrigido;
- migração de schema;
- restore executado.

Campos mínimos:

- `id`;
- `event_type`;
- `entity_type`;
- `entity_id`;
- `occurred_at`;
- `metadata_json`.

## Regras de retenção

Nunca apagar previsões prospectivas, hashes, avaliações ou eventos de auditoria apenas para reduzir tamanho do banco.

Dados temporários de simulação podem ter política própria de retenção desde que o experimento final continue reproduzível.
