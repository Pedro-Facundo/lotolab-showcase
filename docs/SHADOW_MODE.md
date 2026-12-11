# Shadow Mode

## Objetivo

Criar uma trilha prospectiva real de previsões feitas antes dos sorteios, sem dinheiro envolvido, para medir se a LotoLab encontra sinal acima do acaso fora do ambiente de desenvolvimento.

## Regra principal

Uma previsão só tem valor prospectivo se for registrada antes do resultado do concurso alvo e permanecer imutável depois de congelada.

## Ciclo por concurso

```text
novo concurso alvo identificado
-> confirmar base disponível
-> executar Champion e Challengers
-> congelar previsões
-> registrar integridade
-> aguardar resultado oficial
-> coletar e validar resultado
-> avaliar acertos e métricas
-> atualizar placar prospectivo
-> atualizar carteira virtual
```

## Previsão oficial

O Champion produz uma única previsão oficial para cada concurso alvo.

Challengers podem produzir previsões paralelas para pesquisa, mas não substituem retroativamente o Champion depois que o resultado é conhecido.

## Campos mínimos

### Identidade da previsão

- `prediction_id`;
- concurso alvo;
- modalidade;
- `created_at`;
- `locked_at`;
- cutoff da base;
- último concurso conhecido;
- status.

### Modelo

- nome;
- versão;
- commit ou identificador reproduzível quando aplicável;
- parâmetros;
- seed de aleatoriedade quando aplicável;
- papel: Champion ou Challenger.

### Seleção

Para cada dezena:

- ranking;
- score total;
- componentes do score;
- selecionada ou não selecionada.

### Integridade

A previsão deve ter hash calculado a partir de um payload canônico contendo os elementos necessários para provar que a seleção e a versão do modelo não foram modificadas depois.

## Avaliação

Depois de validar o resultado oficial:

- quantidade de acertos;
- distribuição das dezenas previstas versus observadas;
- posição dos números sorteados no ranking completo;
- score dos acertos e erros;
- desempenho contra baseline aleatório;
- posição do resultado dentro de uma distribuição Monte Carlo;
- custo virtual;
- prêmio virtual;
- resultado líquido;
- ROI acumulado.

## Aprendizado sem vazamento

O resultado de um concurso pode influenciar modelos futuros somente depois de encerrada a avaliação daquele concurso.

A LotoLab não deve aumentar automaticamente o peso de uma dezena apenas porque ela acabou de gerar um bom resultado. O aprendizado deve ocorrer sobre a utilidade dos sinais e modelos, não pela perseguição direta aos últimos números sorteados.

Exemplo de pergunta válida:

> Quando `pair_score` estava alto antes dos concursos, ele ajudou a antecipar dezenas futuras de forma consistente?

Exemplo de regra que deve ser evitada:

> O número 17 acertou no último concurso, então aumente seu peso no próximo.

## Champion

A troca de Champion deve ser um evento versionado.

Registrar:

- Champion anterior;
- novo Champion;
- data da troca;
- concurso a partir do qual vale;
- evidência usada na decisão;
- métricas fora da amostra;
- métricas prospectivas disponíveis.

## Placar

O dashboard futuro deve apresentar pelo menos:

- total de previsões prospectivas;
- média de acertos;
- distribuição de acertos;
- últimos 25, 50, 100 e total;
- baseline aleatório equivalente;
- intervalo de confiança;
- percentil Monte Carlo;
- desempenho por versão do Champion;
- desempenho dos Challengers;
- ROI virtual;
- estado atual: `RESEARCH`, `SHADOW_VALIDATION` ou `ELIGIBLE_FOR_REAL_MONEY_PILOT`.

## Proteção

O histórico do Shadow Mode é dado crítico da LotoLab.

O histórico oficial pode ser baixado novamente. Uma previsão prospectiva congelada antes de um concurso não pode ser recriada depois sem perder sua força de evidência. Por isso previsões, hashes, versões de modelo e avaliações devem ter prioridade alta na política de backup.
