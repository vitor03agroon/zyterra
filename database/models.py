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


# ============================================================
# PECUÁRIA LEITEIRA — CADASTRO E PRODUÇÃO
# ============================================================
from sqlalchemy import Boolean, Date, Float, ForeignKey, Text, UniqueConstraint

class AnimalLeite(Base):
    __tablename__ = "animais_leite"
    __table_args__ = (UniqueConstraint("fazenda_id", "numero", name="uq_animal_leite_fazenda_numero"),)
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    numero = Column(Integer, nullable=False)
    apelido = Column(String(100), nullable=True)
    data_nascimento = Column(Date, nullable=True)
    situacao = Column(String(30), nullable=False, default="em_lactacao")
    ativo = Column(Integer, nullable=False, default=1)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class ProducaoLeite(Base):
    __tablename__ = "producao_leite"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    animal_id = Column(Integer, ForeignKey("animais_leite.id"), nullable=True, index=True)
    tipo_coleta = Column(String(20), nullable=False, default="individual")
    data_producao = Column(Date, nullable=False, index=True)
    sessao = Column(String(20), nullable=False)
    litros = Column(Float, nullable=False)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    observacao = Column(Text, nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


# ============================================================
# PECUÁRIA — LOTES E HISTÓRICO DO REBANHO
# ============================================================
class LoteRebanho(Base):
    __tablename__ = "lotes_rebanho"
    __table_args__ = (UniqueConstraint("fazenda_id", "nome", name="uq_lote_fazenda_nome"),)
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    nome = Column(String(100), nullable=False)
    categoria = Column(String(30), nullable=False, default="geral")
    descricao = Column(String(500), nullable=True)
    ativo = Column(Integer, nullable=False, default=1)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


class AnimalLoteEvento(Base):
    __tablename__ = "animal_lote_eventos"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    animal_id = Column(Integer, ForeignKey("animais_leite.id"), nullable=False, index=True)
    lote_id = Column(Integer, ForeignKey("lotes_rebanho.id"), nullable=False, index=True)
    data_entrada = Column(Date, nullable=False)
    data_saida = Column(Date, nullable=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    observacao = Column(String(500), nullable=True)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


class SituacaoAnimalEvento(Base):
    __tablename__ = "situacao_animal_eventos"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    animal_id = Column(Integer, ForeignKey("animais_leite.id"), nullable=False, index=True)
    situacao_anterior = Column(String(30), nullable=True)
    situacao_nova = Column(String(30), nullable=False)
    data_inicio = Column(Date, nullable=False)
    motivo = Column(String(500), nullable=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


# Ficha zootécnica complementar. Mantida em tabela própria para não alterar
# nem sobrescrever os cadastros de animais já existentes.
class FichaAnimalLeite(Base):
    __tablename__ = "fichas_animais_leite"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    animal_id = Column(Integer, ForeignKey("animais_leite.id"), nullable=False, unique=True, index=True)
    sexo = Column(String(20), nullable=True)
    raca = Column(String(100), nullable=True)
    identificador_externo = Column(String(100), nullable=True, index=True)
    tipo_identificador = Column(String(30), nullable=True)
    origem = Column(String(30), nullable=True)
    data_entrada = Column(Date, nullable=True)
    nome_pai = Column(String(120), nullable=True)
    nome_mae = Column(String(120), nullable=True)
    peso_kg = Column(Float, nullable=True)
    observacoes = Column(Text, nullable=True)
    atualizado_em = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


# ============================================================
# FINANCEIRO RURAL — LANÇAMENTOS POR PROPRIEDADE
# ============================================================
class MovimentacaoFinanceiraLeite(Base):
    __tablename__ = "movimentacoes_financeiras_leite"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    tipo = Column(String(10), nullable=False, index=True)
    categoria = Column(String(80), nullable=False)
    descricao = Column(String(240), nullable=False)
    valor = Column(Float, nullable=False)
    data_movimento = Column(Date, nullable=False, index=True)
    status = Column(String(20), nullable=False, default="realizado")
    contraparte = Column(String(160), nullable=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


# ============================================================
# EVENTOS ZOOTÉCNICOS — NUTRIÇÃO, SANIDADE E REPRODUÇÃO
# ============================================================
class EventoZootecnicoLeite(Base):
    __tablename__ = "eventos_zootecnicos_leite"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    animal_id = Column(Integer, ForeignKey("animais_leite.id"), nullable=True, index=True)
    categoria = Column(String(20), nullable=False, index=True)
    evento = Column(String(100), nullable=False)
    descricao = Column(Text, nullable=True)
    produto = Column(String(160), nullable=True)
    quantidade = Column(Float, nullable=True)
    unidade = Column(String(30), nullable=True)
    data_evento = Column(Date, nullable=False, index=True)
    carencia_ate = Column(Date, nullable=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


# HISTÓRICO DE PREÇO RECEBIDO PELO LEITE — DADOS DA PRÓPRIA FAZENDA
class PrecoLeiteRecebido(Base):
    __tablename__ = "precos_leite_recebidos"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    competencia = Column(Date, nullable=False, index=True)
    preco_litro = Column(Float, nullable=False)
    comprador = Column(String(160), nullable=True)
    volume_litros = Column(Float, nullable=True)
    observacao = Column(String(1000), nullable=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


# DIÁRIO OPERACIONAL — OCORRÊNCIAS DE CAMPO
class OcorrenciaCampo(Base):
    __tablename__ = "ocorrencias_campo"
    id = Column(Integer, primary_key=True, index=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    local = Column(String(180), nullable=False)
    categoria = Column(String(60), nullable=False)
    descricao = Column(Text, nullable=False)
    severidade = Column(String(20), nullable=False, default="media")
    responsavel = Column(String(120), nullable=True)
    status = Column(String(20), nullable=False, default="aberta", index=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    encerrado_em = Column(DateTime, nullable=True)
