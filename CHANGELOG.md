# Histórico de versões — ZyTerra

## 1.2.0 — Completude cadastral do rebanho

- Adicionado diagnóstico por propriedade para identificar fichas de animais com dados essenciais pendentes.
- Exibidos percentual de completude, quantidade de fichas completas e pendentes, e campos faltantes por animal.
- Incluído acesso direto à edição da ficha a partir da lista de pendências.
- Implementação somente de leitura no novo resumo: sem migração, alteração ou preenchimento automático de dados existentes.


## 1.0.1 — Estabilização do Dashboard

- Corrigido o indicador principal do Dashboard para exibir a quantidade de registros de produção, usando o campo já fornecido pela API.
- Removidas referências visuais ao antigo módulo de análises do indicador principal.
- Corrigida a busca global para direcionar termos financeiros à Análise Financeira, termos de pecuária à Pecuária e termos de simulador ao Simulador.
- Adicionados testes automatizados de contrato para o Dashboard.
- CI agora executa os testes com `unittest`, além das verificações de sintaxe existentes.

### Fora do escopo desta versão

- Migrações de banco de dados.
- Alterações de autenticação/JWT.
- Remoção do arquivo SQLite legado.
- Mudanças de plano, backup ou infraestrutura no Render.

## 1.1.0 — Integridade do calendário de produção

- Calendário diário e mensal mantêm os volumes individuais e coletivos separados.
- Removida a apresentação de total consolidado que poderia sugerir soma de volumes não conciliados.
