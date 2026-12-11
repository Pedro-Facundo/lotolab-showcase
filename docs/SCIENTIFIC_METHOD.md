# Método científico da LotoLab

## Princípio central

A LotoLab deve tentar refutar seus próprios sinais antes de confiar neles.

Um padrão histórico não é tratado como vantagem preditiva até sobreviver a validações temporais, comparação com acaso e teste prospectivo.

## Regras contra autoengano

1. nunca usar informação posterior ao concurso alvo;
2. nunca selecionar retroativamente o modelo vencedor depois de conhecer o resultado;
3. manter baseline aleatório obrigatório;
4. separar dados de desenvolvimento, validação e teste;
5. preferir walk-forward a divisões aleatórias quando a ordem temporal importa;
6. registrar todos os experimentos relevantes, inclusive os que falham;
7. corrigir múltiplos testes quando muitas hipóteses forem avaliadas;
8. medir efeito e incerteza, não apenas `p-value`;
9. exigir estabilidade em diferentes períodos;
10. permitir conclusão nula quando nenhum sinal superar o acaso de forma defensável.

## Famílias de análise previstas

### Frequência e recência

- frequência histórica;
- janelas móveis;
- médias móveis;
- ponderação exponencial;
- tendência e aceleração.

### Desvios do esperado

- Z-score;
- teste binomial;
- intervalos de confiança;
- qui-quadrado quando aplicável;
- resíduos padronizados.

### Intervalos e atraso

- tempo desde última ocorrência;
- distribuição de intervalos;
- percentis de atraso;
- hazard empírico;
- comparação do estado atual com a própria distribuição histórica.

Atraso nunca deve ser interpretado como obrigação de um número aparecer.

### Associação

- pares;
- trincas;
- support;
- confidence;
- lift;
- odds ratio;
- mutual information;
- redes e comunidades de coocorrência.

### Estrutura do jogo

- pares e ímpares;
- soma;
- amplitude;
- consecutivos;
- faixas numéricas;
- primos e outras classificações quando justificadas;
- quantidade de dezenas repetidas do concurso anterior;
- distância entre dezenas.

### Temporalidade e aleatoriedade

- autocorrelação;
- runs tests;
- entropia;
- estabilidade por períodos;
- change-point detection;
- análise de possíveis mudanças de regime.

### Modelagem

- Bayes;
- regressão;
- árvores e boosting;
- outros modelos de machine learning somente com validação temporal adequada;
- ensemble baseado em desempenho fora da amostra.

## Baselines

O baseline mínimo é a seleção aleatória com as mesmas restrições do modelo avaliado.

Também podem existir baselines simples:

- frequência histórica pura;
- frequência recente;
- repetição parcial do concurso anterior;
- heurísticas simples que ajudem a medir quanto valor um modelo complexo realmente adiciona.

## Walk-forward

Para cada concurso alvo `N`:

```text
usar somente concursos < N
-> calcular features
-> treinar ou calibrar
-> prever N
-> armazenar previsão
-> revelar resultado N
-> avaliar
```

Nenhuma estatística recalculada com o concurso `N` pode fazer parte da previsão de `N`.

## Monte Carlo

A LotoLab deve simular universos aleatórios suficientes para responder perguntas como:

- com que frequência um modelo aleatório alcançaria média de acertos igual ou superior?;
- quantas sequências de 12, 13 ou mais acertos surgem naturalmente por acaso?;
- o padrão observado em pares e trincas é raro depois de considerar todas as combinações pesquisadas?;

As seeds devem ser registradas quando a reprodutibilidade for importante.

## Champion x Challengers

Um único modelo é designado Champion antes do concurso.

Challengers podem produzir previsões paralelas, mas o resultado posterior não pode ser usado para redefinir retroativamente qual era a previsão oficial.

Trocas de Champion precisam ser justificadas por evidência acumulada e registradas com versão e data.

## Gate A: evidência preditiva

Para avançar além do Shadow Mode, o Champion deve apresentar um conjunto de evidências, não apenas um resultado excepcional.

Critérios a acompanhar:

- desempenho positivo no walk-forward;
- desempenho positivo fora da amostra;
- desempenho prospectivo no Shadow Mode;
- vantagem contra baseline aleatório;
- estabilidade em mais de uma janela temporal;
- resultado não dependente de um único concurso raro;
- incerteza e significância compatíveis com o efeito alegado;
- sobrevivência a correção de múltiplos testes quando aplicável;
- comportamento reprodutível após atualização da base.

O número mínimo exato de previsões prospectivas deve ser definido com base em poder estatístico e tamanho de efeito observado. Como regra operacional inicial, 100 previsões prospectivas representam apenas um primeiro ponto de revisão, não aprovação automática.

## Gate B: evidência econômica

Melhor média de acertos não implica retorno financeiro positivo.

A carteira virtual deve registrar:

- custo da aposta equivalente;
- faixa de acerto;
- prêmio oficial correspondente quando aplicável;
- retorno bruto;
- resultado líquido;
- ROI;
- drawdown virtual;
- comparação com estratégia aleatória equivalente.

A decisão de um eventual piloto real precisa considerar Gate A e Gate B.

## Estados

### RESEARCH

Modelos em desenvolvimento e validação histórica. Nenhum sinal está aprovado para dinheiro real.

### SHADOW_VALIDATION

Champion definido e previsões futuras sendo congeladas antes dos sorteios.

### ELIGIBLE_FOR_REAL_MONEY_PILOT

Estado futuro que apenas indica que os critérios científicos e econômicos mínimos foram atingidos. Não significa garantia de lucro ou certeza de resultado.

Qualquer piloto real deve começar com valor fixo pequeno e sem estratégias de recuperação de perdas.
