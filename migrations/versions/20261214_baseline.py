"""Baseline de controle do schema ZyTerra.

A base existente foi criada anteriormente por SQLAlchemy create_all.
Esta revisão é intencionalmente vazia: ela registra um ponto de partida
para migrações futuras, mas NÃO cria, altera ou remove tabelas existentes.

Antes de marcar esta revisão como aplicada em uma base existente, faça backup
e confirme que as tabelas atuais correspondem aos modelos versionados.
"""
from typing import Sequence, Union

revision: str = "20261214_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    # Baseline não deve remover o schema legado.
    pass
