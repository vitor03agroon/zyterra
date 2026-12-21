# Histórico de versões — ZyTerra

## 1.4.0 — Diário Operacional e lançamento assistido

- Adiciona registro persistente de ocorrências por propriedade, com categoria, severidade, responsável e status de resolução.
- Adiciona sugestão de lançamento individual com base no último registro da mesma sessão; exige conferência e não grava automaticamente.
- Mantém isolamento por propriedade e permissões de escrita existentes.

## 1.3.2 — Inteligência Operacional na Área de Trabalho

- Move o acesso à Inteligência Operacional para a navegação principal da Área de Trabalho.
- Remove o atalho da página de Pecuária Leiteira, mantendo o módulo e suas páginas sem alterações.
- Atualiza a versão exibida no Dashboard.


## 1.3.1 — Organização da Inteligência Operacional

- Substituída a navegação por abas por uma página inicial com cartões de acesso a cada área.
- Criadas cinco páginas independentes, cada uma com seu próprio título, formulário e cálculo, além de retorno para a visão geral.
- Corrigida a leitura de números com vírgula decimal nos cálculos.
- Atualizada a versão exibida no Dashboard.


## 1.3.0 — Inteligência operacional inicial

- Adicionado módulo de Inteligência Operacional com calculadoras de eficiência alimentar/IOFC, dimensionamento matemático de rotação de piquetes, manutenção por horímetro, produtividade por hora-homem e prazo de contratos.
- Integrado acesso ao módulo na área de Produção Leiteira e na busca global do Dashboard.
- Ferramentas identificadas como planejamento local: não gravam dados no banco e não substituem validação técnica, manual do fabricante ou controle contratual oficial.
- Sem alteração de schema, migração ou escrita em dados existentes.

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
