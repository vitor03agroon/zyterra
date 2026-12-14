from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String

from database.database import Base


class Usuario(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)

    nome = Column(
        String(150),
        nullable=False,
    )

    email = Column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )

    senha_hash = Column(
        String(255),
        nullable=False,
    )

    telefone = Column(
        String(30),
        nullable=True,
    )

    criado_em = Column(
        DateTime,
        default=datetime.utcnow,
        nullable=False,
    )


class Fazenda(Base):
    __tablename__ = "fazendas"
    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(180), nullable=False, index=True)
    identificador = Column(String(80), unique=True, nullable=False, index=True)
    status = Column(String(20), nullable=False, default="ativa")
    criado_por = Column(Integer, nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


class VinculoFazenda(Base):
    __tablename__ = "vinculos_fazenda"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, nullable=False, index=True)
    usuario_id = Column(Integer, nullable=False, index=True)
    papel = Column(String(30), nullable=False, default="funcionario")
    ativo = Column(Integer, nullable=False, default=1)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


class AdministradorPlataforma(Base):
    __tablename__ = "administradores_plataforma"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, unique=True, nullable=False, index=True)
    ativo = Column(Integer, nullable=False, default=1)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


class AcessoSuporte(Base):
    __tablename__ = "acessos_suporte"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, nullable=False, index=True)
    solicitado_por = Column(Integer, nullable=False)
    aprovado_por = Column(Integer, nullable=False)
    motivo = Column(String(500), nullable=False)
    status = Column(String(30), nullable=False, default="aguardando_aprovacao")
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    expira_em = Column(DateTime, nullable=False)
    encerrado_em = Column(DateTime, nullable=True)


class RegistroAuditoria(Base):
    __tablename__ = "registros_auditoria"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, nullable=True, index=True)
    ator_usuario_id = Column(Integer, nullable=True, index=True)
    acao = Column(String(80), nullable=False)
    entidade = Column(String(80), nullable=False)
    entidade_id = Column(String(80), nullable=True)
    detalhes = Column(String(2000), nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
