# Poder estatístico e MDE

## Objetivo

A LotoLab separa duas perguntas que frequentemente são confundidas:

1. **o efeito observado é estatisticamente compatível com vantagem?**
2. **a amostra era grande o bastante para detectar uma vantagem de determinada magnitude?**

Um resultado não significativo não prova automaticamente que não existe efeito. A amostra pode simplesmente não ter poder suficiente para detectar um efeito pequeno.

## Baseline matemático

Para uma aposta simples fixa de 15 dezenas contra um sorteio uniforme de 15 dezenas entre 25, o número de acertos possui distribuição hipergeométrica com:

```text
média = 9 acertos
variância = 1,5
```

Esses valores são exatos sob o nulo de sorteio uniforme.

## Planejamento implementado

O módulo `lotolab.evaluation.power` usa uma aproximação Normal para planejar testes unilaterais de superioridade da média de acertos.

O cálculo utiliza:

- média nula exata de 9;
- variância nula exata de 1,5;
- alpha explícito;
- poder desejado explícito;
- quantidade de comparações explícita;
- uplift alvo em acertos médios por bilhete.

A aproximação serve para **planejamento de amostra**. Ela não afirma que a distribuição alternativa real terá a mesma variância do nulo e não transforma score em probabilidade física de sorteio.

## MDE

MDE é o menor efeito médio detectável para um tamanho de amostra, alpha e poder definidos.

Para uma única estratégia, `alpha = 0,05` unilateral e poder de `80%`:

| Concursos | MDE aproximado em acertos médios |
| ---: | ---: |
| 50 | 0,431 |
| 100 | 0,305 |
| 150 | 0,249 |
| 200 | 0,215 |
| 300 | 0,176 |
| 500 | 0,136 |
| 1000 | 0,096 |

Portanto, o checkpoint prospectivo de 100 concursos continua útil para uma primeira revisão, mas não é prova universal de que efeitos menores não existam.

## Tamanho de amostra por efeito alvo

Com uma única estratégia, `alpha = 0,05` unilateral e poder de `80%`:

| Uplift médio alvo | Concursos aproximados |
| ---: | ---: |
| +0,10 | 928 |
| +0,20 | 232 |
| +0,25 | 149 |
| +0,50 | 38 |

Esses números são uma ferramenta de planejamento, não uma promessa de desempenho.

## Famílias de estratégias

A análise final das Benchmark Suites continua usando Holm-Bonferroni.

Para planejamento anterior aos resultados, a LotoLab usa de forma conservadora:

```text
alpha_efetivo = alpha / número_de_comparações
```

Isso corresponde ao limiar mais estrito que pode aparecer no Holm e evita planejar uma amostra artificialmente pequena antes de conhecer a ordenação dos p-values.

Exemplo para 20 estratégias, `alpha = 0,05` e poder de `80%`:

```text
alpha efetivo = 0,0025
MDE em n=100 ≈ +0,447 acerto médio
n para detectar +0,20 ≈ 500 concursos
n para detectar +0,25 ≈ 320 concursos
```

Para 21 estratégias, detectar +0,20 sobe para aproximadamente 504 concursos.

## CLI

Planejamento padrão:

```bash
lotolab-power
```

Planejamento conservador para uma família de 20 estratégias:

```bash
lotolab-power --comparisons 20
```

Escolhendo efeitos e tamanhos de amostra específicos:

```bash
lotolab-power \
  --comparisons 20 \
  --uplift 0.20 \
  --uplift 0.25 \
  --sample-size 100 \
  --sample-size 200
```

A saída é JSON e pode ser consumida pelo dashboard ou por relatórios futuros.

## API read-only

```text
GET /api/v1/theory/power
```

Parâmetros disponíveis:

```text
comparisons
alpha
desired_power
```

O endpoint não depende do banco operacional e não executa modelos.

## Relação com o Scientific Gate

O Gate já usa intervalos de confiança para impedir promoção prematura, mas intervalo de confiança e poder não são sinônimos.

Nesta versão, o planejamento de poder fica explícito e separado do Gate para evitar criar um limiar arbitrário de efeito mínimo sem justificativa econômica/científica.

Uma futura política pode definir um **efeito mínimo relevante pré-registrado** e então incorporar o planejamento diretamente ao Gate. Essa decisão deve ser feita antes de olhar resultados que poderiam torná-la conveniente.

## Interpretação correta

A LotoLab deve distinguir:

```text
NO_SIGNAL
```

quando a evidência aponta contra vantagem relevante nas regras pré-definidas, de:

```text
INSUFFICIENT_POWER
```

quando a amostra ainda é incapaz de distinguir com confiança um efeito pequeno do ruído.

Nenhum dos dois estados implica certeza sobre sorteios futuros.
