# ZyTerra — Arquitetura do Sistema Inteligente de Produção de Leite

**Status:** especificação funcional e técnica inicial  
**Decisões confirmadas:** coleta individual e por lote; operação manual e integração automática.  
**Escopo:** módulo de produção leiteira dentro de Pecuária, com isolamento por propriedade.

## 1. Objetivo

Centralizar os dados da atividade leiteira e transformá-los em indicadores, alertas e apoio à decisão. O sistema deve funcionar em propriedades que registram a produção manualmente, em propriedades com equipamentos integrados e em operações híbridas.

O módulo não deve exigir ordenhadeira conectada para funcionar. A integração automática complementa o registro manual; não o substitui como requisito.

## 2. Princípios de arquitetura

1. **Multi-propriedade:** todo dado operacional pertence a uma propriedade (fazenda_id). A API valida o vínculo e o papel do usuário em cada operação.
2. **Coleta híbrida:** eventos de produção podem vir de lançamento manual, importação de arquivo ou integração com equipamento.
3. **Rastreabilidade:** cada registro guarda origem, autor ou equipamento, horário de ocorrência, horário de recebimento e histórico de correções.
4. **Sem duplicidade:** eventos externos usam identificador do equipamento/provedor e chave de idempotência.
5. **Dados observados separados de calculados:** litros medidos não se confundem com médias, projeções ou estimativas.
6. **Integração desacoplada:** cada fabricante/provedor entra por um adaptador; o núcleo do sistema não depende de uma marca específica.
7. **Operação resiliente:** falhas de conexão não podem apagar a coleta; integrações devem permitir reprocessamento controlado.

## 3. Áreas funcionais

### 3.1 Cadastro e ciclo produtivo
- Rebanho, animais, identificação visual/eletrônica e situação.
- Raça, sexo, nascimento, origem e lote atual.
- Eventos reprodutivos: cio observado, inseminação/cobertura, diagnóstico de gestação, secagem e parto.
- Lactações e períodos produtivos vinculados ao animal.
- Histórico de movimentação entre lotes.

### 3.2 Coleta de produção
**Individual por animal**
- Animal, data/hora, sessão de ordenha (por exemplo, manhã/tarde/noite), quantidade em litros.
- Identificação da origem: manual, importação ou equipamento.
- Responsável pelo lançamento ou dispositivo de origem.
- Observações e estado de validação.

**Coletiva por lote**
- Lote, data/hora, sessão, volume total, quantidade de animais ordenhados e responsável.
- Permite operação sem medição individual.
- O sistema não deve distribuir automaticamente o volume coletivo entre animais como se fosse medição real. Qualquer rateio futuro será explicitamente identificado como estimativa.

**Conciliação**
- Impedir duplicação do mesmo evento recebido mais de uma vez.
- Permitir correção com trilha de auditoria, sem sobrescrever silenciosamente o valor anterior.
- Sinalizar mistura de coleta individual e coletiva no mesmo período para evitar somas em dobro.
- Fechamento diário por propriedade, lote e sessão.

### 3.3 Qualidade do leite
- Resultados laboratoriais associados a amostra, tanque, lote ou propriedade, conforme a origem da medição.
- Parâmetros configuráveis, incluindo gordura, proteína, CCS e CBT quando informados.
- Laboratório, data da coleta, data do resultado, unidade e origem.
- Alertas baseados em limites configurados e vigentes; não presumir limites universais.

### 3.4 Saúde e manejo
- Ocorrências clínicas, suspeitas, diagnósticos e tratamentos registrados por profissional autorizado.
- Mastite e alterações observadas, com vínculo à vaca e à lactação quando aplicável.
- Medicamento, dose, via, responsável, período de carência e liberação do leite.
- Alertas de carência devem bloquear a inclusão do leite do animal no leite destinado à comercialização, conforme regra configurada e validada pelo responsável técnico.

### 3.5 Nutrição e lotes
- Lotes de manejo e composição dos lotes ao longo do tempo.
- Dietas, ingredientes, quantidade ofertada e período de vigência.
- Consumo real só quando medido; caso contrário, identificar como oferta ou estimativa.
- Indicadores relacionando alimentação e produção sem afirmar causalidade automática.

### 3.6 Tanques e expedição
- Tanques, capacidade nominal, volume medido, temperatura quando disponível e registros de coleta.
- Entradas no tanque, descartes, transferências e expedições.
- Conciliação entre produção registrada, volume no tanque e volume coletado pelo laticínio.
- Diferenças devem gerar alerta para conferência, não ajustes automáticos.

## 4. Modelo de domínio inicial

Todas as tabelas operacionais devem conter fazenda_id e índices apropriados. Chaves estrangeiras e restrições serão implantadas por migrações revisadas após auditoria do banco legado.

| Entidade | Finalidade |
|---|---|
| animais | Cadastro e identificação do animal |
| lotes_rebanho | Grupos de manejo |
| animal_lote_eventos | Histórico de entrada e saída de lotes |
| lactacoes | Ciclos produtivos por animal |
| eventos_reprodutivos | Eventos do ciclo reprodutivo |
| sessoes_ordenha | Período/sessão de coleta |
| registros_producao_individual | Medições por animal |
| registros_producao_lote | Medições coletivas |
| fontes_dados | Cadastro de origem manual, importação ou equipamento |
| integracoes_dispositivos | Equipamentos/provedores conectados e estado da integração |
| eventos_integracao | Payload normalizado, chave externa, recebimento e processamento |
| amostras_leite | Amostras e resultados de qualidade |
| ocorrencias_sanitarias | Saúde, diagnóstico e tratamento |
| dietas / dietas_itens | Formulações e ingredientes por período |
| tanques_leite | Estrutura de armazenamento |
| movimentos_tanque | Entradas, saídas, descartes e expedição |
| alertas_pecuaria | Alertas gerados, estado e reconhecimento |
| auditoria_leite | Trilha de alterações sensíveis |

A tabela de produção deve preservar o valor original, unidade, horário local da propriedade, horário de gravação no servidor e origem. A representação de datas deve ser consistente e armazenada em UTC, mantendo o fuso configurado da propriedade para exibição e fechamento diário.

## 5. Arquitetura lógica

Interface Web / Celular
        |
        v
API FastAPI — autenticação, papel e escopo fazenda_id
        |
        +--> Cadastro do rebanho e manejo
        +--> Coleta manual individual e por lote
        +--> Importação de planilhas/arquivos
        +--> API de integração de equipamentos
        |
        v
Camada de serviços de domínio
        |
        +--> validação e conciliação
        +--> idempotência e fila de reprocessamento
        +--> auditoria
        +--> regras de alertas
        |
        v
PostgreSQL — dados operacionais isolados por propriedade
        |
        +--> Indicadores e consultas agregadas
        +--> Painel de produção e relatórios
        +--> Exportação e compartilhamento autorizado

Os adaptadores de equipamentos devem converter os formatos externos para um contrato interno comum. Não se presume compatibilidade com uma marca até que o fabricante, protocolo, documentação e credenciais de integração sejam conhecidos.

## 6. Contrato normalizado de evento de produção

Campos mínimos conceituais:
- event_id: identificador interno.
- fazenda_id: propriedade validada pela API.
- tipo_coleta: individual ou lote.
- animal_id ou lote_id, conforme o tipo.
- sessao: identificador configurável da sessão.
- ocorrido_em: data/hora da medição.
- quantidade_litros: valor observado.
- origem: manual, importacao ou equipamento.
- source_system e external_event_id: quando houver origem externa.
- recebido_em, registrado_por e status_validacao.

Validações: valor não negativo; animal/lote pertencente à mesma propriedade; data coerente; sessão válida; origem identificada; evento externo idempotente. Alterações posteriores geram versão/auditoria.

## 7. Indicadores e inteligência

### Indicadores descritivos
- Litros por dia, sessão, animal, lote e propriedade.
- Média por vaca em lactação e distribuição da produção.
- Curva de lactação, persistência e comparação entre períodos equivalentes.
- Produção por área ou por grupo, quando houver dados confiáveis.
- Qualidade do leite por amostra e período.
- Diferença entre produção registrada, tanque e expedição.

### Alertas explicáveis
- Queda relevante frente à própria linha de base do animal/lote.
- Ausência inesperada de registro de ordenha.
- Resultado laboratorial fora do limite configurado.
- Animal em período de carência.
- Diferença não conciliada entre produção e tanque.
- Falha de sincronização ou equipamento sem comunicação.

Cada alerta deve informar motivo, dados usados, período de comparação, nível de confiança, data e ação sugerida. No início, regras transparentes e configuráveis são preferíveis a previsões opacas. Modelos preditivos só entram depois de existir histórico suficiente e validação técnica.

## 8. Papéis e segurança

- Proprietário/administrador: configura a propriedade, permissões, rebanho e integrações.
- Gerente: acompanha operação, valida fechamentos e relatórios.
- Técnico: registra e analisa manejo, reprodução, saúde e qualidade conforme autorização.
- Funcionário: registra ordenhas e ocorrências permitidas.
- Leitura: consulta sem alterar.

A API nunca confia em fazenda_id enviado pelo navegador sem conferir o vínculo ativo do usuário. Consultas e alterações devem filtrar por propriedade no servidor. Integrações usam credenciais próprias, rotacionáveis e vinculadas a uma propriedade. Segredos não ficam no código nem no navegador.

## 9. APIs propostas

- GET/POST /api/pecuaria/leite/animais
- GET/POST /api/pecuaria/leite/lotes
- POST /api/pecuaria/leite/producao/individual
- POST /api/pecuaria/leite/producao/lote
- GET /api/pecuaria/leite/producao/resumo
- POST /api/pecuaria/leite/importacoes
- POST /api/pecuaria/leite/integracoes/{integracao_id}/eventos
- GET /api/pecuaria/leite/qualidade
- GET/POST /api/pecuaria/leite/alertas
- GET /api/pecuaria/leite/tanques
- GET /api/pecuaria/leite/relatorios

As rotas são propostas, não implementadas. Cada endpoint precisa de validação de papel, escopo de propriedade, paginação, auditoria e testes de isolamento.

## 10. Plano de implementação

### Fase 1 — Fundação operacional
- Confirmar regras de propriedade, papéis e isolamento.
- Criar migrações revisadas e modelos do módulo leiteiro.
- Cadastro de animais, lotes e lactações.
- Registro manual individual e coletivo.
- Fechamento diário e painel básico.

### Fase 2 — Qualidade e manejo
- Amostras e qualidade do leite.
- Saúde, tratamentos e carência.
- Reprodução e calendário de eventos.
- Alertas configuráveis.

### Fase 3 — Integrações
- Importação padronizada por arquivo.
- Contrato de integração e adaptadores.
- Idempotência, fila de falhas, reprocessamento e monitoramento.
- Homologação por fabricante/equipamento escolhido.

### Fase 4 — Inteligência
- Indicadores históricos e comparativos.
- Detecção de anomalias com explicação.
- Previsões somente após avaliação de qualidade e volume dos dados.
- Relatórios compartilháveis com autorização da propriedade.

## 11. Critérios de aceite essenciais

1. Um funcionário registra produção individual sem acesso a dados de outra propriedade.
2. Um gerente registra produção coletiva por lote.
3. A mesma ordenha não é contada duas vezes quando o equipamento reenvia o evento.
4. Uma coleta coletiva não é somada com registros individuais duplicados do mesmo período sem aviso/conciliação.
5. Uma correção preserva o valor anterior e identifica o autor.
6. Falha de integração não perde eventos e permite reprocessamento.
7. Um animal não pode ser associado a lote de outra propriedade.
8. Relatórios e alertas respeitam o escopo de propriedade.
9. Volume estimado nunca é apresentado como medição real.
10. O fechamento diário informa dados ausentes e divergências.

## 12. Dependências que precisam ser definidas antes de homologar integrações

- Fabricantes e modelos de ordenhadeiras, medidores e sensores.
- Formatos disponíveis: API, webhook, arquivo ou protocolo local.
- Frequência de sincronização e disponibilidade de rede na propriedade.
- Se há medição por animal em todas as ordenhas ou apenas em parte delas.
- Regras de sessão e fechamento de cada propriedade.

**Decisão de produto:** iniciar com coleta manual individual e coletiva, já usando o mesmo modelo de eventos que receberá dados automáticos no futuro. Assim, a integração entra sem reconstruir o módulo.


## 13. Requisitos funcionais detalhados — experiência do produtor

### 13.1 Cadastro simples do rebanho
- No início da configuração, o produtor informa quantas vacas possui. Exemplo: 23.
- O sistema cria 23 fichas individuais, cada uma com número sequencial único dentro da propriedade.
- Apelido/nome é opcional; o número permanece como identificador principal e não pode ser reutilizado após baixa.
- Cada ficha pode receber brinco, código eletrônico ou outro identificador externo, sem perder o número ZyTerra.
- O produtor pode adicionar novos animais, registrar nascimento, compra, venda, morte ou transferência, mantendo histórico e total atual do rebanho.
- O total de vacas deve ser separado por situação: em lactação, seca/apartada, novilha, bezerra e outras categorias configuráveis. Não somar categorias incompatíveis como se fossem todas vacas em produção.

### 13.2 Ficha individual do animal
Cada animal terá uma tela com:
- Número e apelido opcional, raça, data de nascimento e idade calculada.
- Situação produtiva: em lactação, seca/apartada, pré-parto ou outra situação configurada.
- Data do último parto, lactação atual e histórico de lactações.
- Produção diária e histórico por sessão, com gráfico individual.
- Histórico de suplemento/dieta, capim, piquete e mudanças de manejo.
- Eventos sanitários e reprodutivos, quando habilitados.

A idade de bezerros será calculada pela data de nascimento, exibida em meses e anos conforme a faixa etária. A data de nascimento é dado de origem; a idade não deve ser digitada como valor fixo.

### 13.3 Registro de produção e gráficos
- Visão geral com produção total da fazenda no dia, semana e mês.
- Parcial do dia atual, indicando quais sessões já foram lançadas e quais estão pendentes.
- Gráfico de produção total por dia/semana/mês e comparação entre períodos selecionados.
- Ranking/lista individual por vaca: litros no dia, média móvel e tendência, sempre com período explícito.
- Filtros por lote, situação de lactação, piquete e intervalo de datas.
- Ao alternar entre coleta individual e coletiva, o painel deve mostrar claramente a origem dos dados e impedir dupla contagem.
- Indicadores devem distinguir produção observada, estimada e parcial. Não comparar um dia incompleto com um dia fechado sem sinalização.

### 13.4 Manejo de alimentação e pastagem
O produtor poderá registrar, com data de início e fim ou vigência:
- Suplemento oferecido, marca/produto, tipo, quantidade, unidade e categoria/lote/animais atendidos.
- Empresa/fornecedor onde comprou, data da compra, custo e observações, se informados.
- Capim/pastagem utilizada, espécie ou cultivar quando conhecida, área e condição observada.
- Piquete utilizado por lote ou animal, com datas de entrada e saída.
- Mudanças de suplemento, capim ou piquete associadas à linha do tempo de produção.

O histórico permitirá comparar períodos antes/depois de uma mudança e observar associação com produção. A interface deve dizer que a comparação é observacional: não afirmar que um suplemento ou capim causou aumento de leite sem análise adequada e controle de outros fatores.

### 13.5 Cotação regional do leite — assistente de inteligência
- O produtor informa a localização da fazenda (município/UF; coordenadas apenas se consentidas) e, se possível, o laticínio/comprador e o padrão de pagamento utilizado.
- O serviço apresenta atualização semanal com data de referência, região abrangida, unidade (por exemplo, R$/litro), fonte e link para consulta.
- Priorizar fontes públicas e reconhecidas, como levantamentos oficiais/setoriais disponíveis para a região. Quando não houver dado local confiável, ampliar a região explicitamente e informar que é uma referência regional, não uma cotação garantida da fazenda.
- Separar preço observado/publicado de estimativa ou projeção. Nunca inventar preço nem afirmar que a IA consultou uma fonte quando não houve consulta.
- A IA resume tendência, variação semanal e fatores publicados que ajudem a interpretar o mercado; deve citar fontes e data de coleta.
- A cotação não substitui proposta comercial nem contrato do laticínio. O preço efetivo pode variar por qualidade, volume, bonificações, frete e negociação.
- Guardar histórico semanal para gráfico de evolução e comparação com o valor efetivamente recebido pelo produtor, quando ele cadastrar esse valor.

### 13.6 Painel inicial sugerido
1. Total de animais cadastrados e distribuição por situação produtiva.
2. Litros produzidos hoje e parcial por sessão.
3. Produção acumulada da semana e do mês.
4. Gráfico geral da produção.
5. Lista das vacas em lactação com produção individual.
6. Vacas secas/apartadas e previsão de eventos cadastrados.
7. Últimas mudanças de suplemento, pastagem e piquete.
8. Cotação regional semanal, com fonte e data.
9. Alertas de dados pendentes, quedas de produção e sincronização.

## 14. Entidades adicionais e campos necessários

- **animais:** numero_interno, apelido, data_nascimento, sexo, raça, identificadores_externos, status_rebanho.
- **situacoes_produtivas / historico_situacao_animal:** situação, início, fim e motivo; permitir reconstruir o estado em qualquer data.
- **manejos_alimentares:** produto/suplemento, fornecedor, quantidade, unidade, custo opcional, lote/animal e vigência.
- **pastagens:** espécie/cultivar, identificação e observações.
- **piquetes:** identificação, área opcional e cadastro da propriedade.
- **movimentacoes_piquete:** animal/lote, piquete, entrada e saída.
- **cotacoes_leite:** região, preço, unidade, período de referência, fonte, URL, coletado_em, tipo (observado/estimado) e observações.
- **precos_recebidos_leite:** valor efetivamente recebido, comprador, competência, volume e componentes/bonificações quando informados.

## 15. Regras de produto prioritárias

- O número individual da vaca é obrigatório; apelido é opcional.
- O cadastro inicial pode ser feito em lote a partir da quantidade informada, mas o produtor deve completar os dados de cada animal para obter análises individuais confiáveis.
- A produção individual só aparece para animais com medições individuais. Registros coletivos aparecem no painel do lote/fazenda, sem atribuição fictícia a cada vaca.
- A situação “em lactação” ou “seca/apartada” deve ter histórico temporal, não ser apenas um campo que apaga a situação anterior.
- Toda alteração de suplemento, capim e piquete precisa de data de vigência para permitir comparações históricas.
- A cotação semanal precisa mostrar fonte, data e região; sem fonte adequada, mostrar indisponibilidade em vez de fabricar um número.


## 16. Fontes de referência para cotação do leite

Fontes indicadas para a primeira versão do painel de mercado:

1. **Notícias Agrícolas / Cepea-Esalq — Leite ao produtor (R$/litro):** https://www.noticiasagricolas.com.br/cotacoes/leite/leite-precos-ao-produtor-cepea-rs-litro  
   - Referência por estado e Brasil, com data de fechamento e variação.
   - Usar como série de referência do preço ao produtor; exibir a data de fechamento e a fonte Cepea/Esalq.
2. **Agrolink — Leite 1L em Goiás:** https://www.agrolink.com.br/cotacoes/leite-1l/go  
   - Exibe praças em Goiás, incluindo Catalão, Goiânia e Rio Verde, com preço, variação e datas de atualização.
   - Quando disponível, priorizar a praça mais próxima da fazenda; exibir cidade/praça e período.
3. **Scot Consultoria — Cotações do leite:** https://www.scotconsultoria.com.br/cotacoes/leite-cotacoes/  
   - Referência regional com faixas mínimas/máximas e médias; a página identifica mês de pagamento e mês de produção de referência.
   - Exibir região, padrão/qualidade, faixa ou média e período de referência. Não converter faixa em preço único sem explicitar o cálculo.
4. **Piracanjuba — Lei 12.669 e fatores de precificação:** https://www.piracanjuba.com.br/lei-de-precificacao-do-leite  
   - Referência explicativa de composição de preço: preço base, adicionais regionais, distância, escala, gordura, proteína, CBT, CCS e outros critérios.
   - Usar como exemplo de transparência na composição do preço; não generalizar a tabela de uma indústria como regra de todos os laticínios.

### 16.1 Regras para comparar fontes
- Não misturar cotação de mercado, preço de referência estatístico e preço efetivamente pago por um laticínio como se fossem a mesma medida.
- Toda observação deve guardar: fonte, URL, data/hora da coleta, data de publicação/fechamento, período de produção/pagamento, praça/região, unidade, valor ou faixa, padrão de qualidade e metodologia quando informados.
- Agrolink pode apresentar praças e atualização diária; Scot pode apresentar referência mensal/regional; Notícias Agrícolas reproduz série Cepea/Esalq com fechamento. Mostrar a periodicidade de cada fonte e não forçar comparação semanal quando a fonte não publica semanalmente.
- Exibir separadamente: **referência estadual**, **referência da praça**, **faixa regional** e **preço efetivo recebido pelo produtor**.
- A IA deve explicar diferenças de período, praça, qualidade e metodologia antes de comparar valores.
- O preço líquido estimado pelo produtor pode considerar volume/escala, qualidade (CBT, CCS, gordura e proteína), distância/frete e descontos informados, como FUNRURAL. Esses fatores devem ser campos separados, com fonte/origem do valor; não deduzir automaticamente taxas sem confirmação.
- O valor recebido deve ser cadastrado a partir do demonstrativo/nota do produtor, com competência, volume, preço base, bonificações, descontos e valor líquido, quando disponíveis.
- A primeira entrega pode exibir links e referências com atualização manual. Coleta automatizada só deve ser ativada após confirmar disponibilidade técnica, permissões/termos de uso e estabilidade de cada fonte; não presumir API pública nem raspar páginas indiscriminadamente.
