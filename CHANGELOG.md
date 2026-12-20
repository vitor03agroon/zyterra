# Histórico de versões — ZyTerra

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
