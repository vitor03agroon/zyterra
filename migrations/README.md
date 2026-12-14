# Migrações do banco ZyTerra

O projeto passa a usar Alembic para versionar alterações do PostgreSQL.

## Regra de segurança

- Não executar `alembic upgrade head` automaticamente durante a inicialização da aplicação.
- Fazer backup antes de qualquer migração em produção.
- Revisar o SQL gerado e validar em uma base de teste.
- A revisão `20261214_baseline` é vazia e serve somente como marco de versionamento.
- Em uma base existente, **não executar `alembic stamp` antes de comparar o schema real com os modelos**. A marcação não cria nem valida tabelas.
- Não usar downgrade destrutivo em produção.

## Comandos operacionais

Gerar uma revisão após alterar modelos:

```bash
alembic revision --autogenerate -m "descricao_da_alteracao"
```

Revisar o arquivo gerado e o SQL:

```bash
alembic upgrade head --sql
```

Aplicar somente depois de backup e validação:

```bash
alembic upgrade head
```

Consultar versão:

```bash
alembic current
alembic history
```

A aplicação continua iniciando sem executar migrações automaticamente. O uso de Alembic será habilitado de forma controlada após a conferência do schema legado.
