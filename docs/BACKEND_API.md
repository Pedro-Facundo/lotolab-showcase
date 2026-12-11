# Backend/API da LotoLab

## Papel

A API existe para consulta de resultados já persistidos/calculados pela LotoLab. Ela não sincroniza a CAIXA, não executa modelos, não congela previsões e não altera o Shadow Mode.

O princípio é simples:

```text
serviços locais mutáveis -> SQLite -> reporting read-only -> API -> dashboard
```

O dashboard nunca deve se tornar uma segunda implementação da ciência.

## Garantia read-only

As consultas usadas pela API abrem o SQLite com:

- URI `mode=ro`;
- `PRAGMA query_only = ON`;
- ausência de endpoints POST/PUT/PATCH/DELETE.

Os testes automatizados calculam SHA-256 do arquivo SQLite antes e depois de uma bateria de chamadas HTTP e exigem que o hash permaneça idêntico.

## Endpoints iniciais

- `GET /api/v1/health`
- `GET /api/v1/status`
- `GET /api/v1/theory`
- `GET /api/v1/analysis/numbers?window=50`
- `GET /api/v1/analysis/pairs?limit=20`
- `GET /api/v1/shadow/scoreboard`
- `GET /api/v1/gate`
- `GET /api/v1/gate?plan_id=shadow-plan-v0.1`
- `GET /api/v1/experiments?limit=50`
- `GET /api/v1/crowd/summary`

`/api/v1/experiments` expõe somente leitura do Experiment Ledger: tentativas formais, parâmetros efetivos, fingerprint histórico, revisão do código e métricas. Ele não executa benchmark pela API.

`/api/v1/gate` deriva o Scientific Gate diretamente dos ledgers auditados. O endpoint não aceita flags para aprovar leakage, múltiplos testes, Shadow ou economia manualmente. O plano pode ser especificado por `plan_id`; quando omitido, o serviço usa o CompetitionPlan oficial mais recente presente no Shadow Mode.

Nenhum endpoint desta fase produz recomendação de aposta real.

## Instalação opcional

A instalação científica mínima da LotoLab não depende do servidor web.

Para habilitar API:

```bash
pip install -e '.[api]'
```

Execução local futura:

```bash
LOTOLAB_DB=/home/phraven/lotolab/data/lotolab.db \
uvicorn lotolab.api.app:app --host 127.0.0.1 --port 8091
```


## Segurança

A primeira versão deve escutar apenas em loopback (`127.0.0.1`).

Não expor Uvicorn diretamente à internet ou à LAN. Se houver necessidade de acesso remoto/dashboard, usar um proxy reverso com autenticação à frente da aplicação.

A API é estritamente de leitura: não deve receber credenciais de escrita nem qualquer segredo de banco. Qualquer espelhamento de dados fica a cargo de um processo separado.

## Escritas futuras

Não adicionar operações mutáveis apenas para facilitar o frontend.

Se surgir necessidade real de operação remota, criar uma superfície separada com:

- autenticação;
- autorização explícita;
- auditoria;
- proteção contra replay;
- idempotência;
- escopo mínimo;
- testes independentes.

O Shadow Mode e o Experiment Ledger devem continuar protegidos contra alteração retroativa mesmo que no futuro exista uma interface administrativa.
