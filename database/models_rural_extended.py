from datetime import datetime
from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from database.database import Base

class ItemEstoqueRural(Base):
    __tablename__ = "itens_estoque_rural"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    nome = Column(String(160), nullable=False)
    categoria = Column(String(60), nullable=False)
    unidade = Column(String(30), nullable=False)
    saldo_atual = Column(Numeric(14,3), nullable=False, default=0)
    estoque_minimo = Column(Numeric(14,3), nullable=False, default=0)
    consumo_medio_diario = Column(Numeric(14,4), nullable=False, default=0)
    ativo = Column(Boolean, nullable=False, default=True)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("fazenda_id", "nome", "unidade", name="uq_estoque_item_unidade"),)

class MovimentoEstoqueRural(Base):
    __tablename__ = "movimentos_estoque_rural"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    item_id = Column(Integer, ForeignKey("itens_estoque_rural.id"), nullable=False, index=True)
    tipo = Column(String(20), nullable=False)
    quantidade = Column(Numeric(14,3), nullable=False)
    data_movimento = Column(Date, nullable=False, index=True)
    documento = Column(String(120))
    observacao = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class CotacaoComparativa(Base):
    __tablename__ = "cotacoes_comparativas"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    grupo = Column(String(100), nullable=False, index=True)
    item = Column(String(160), nullable=False)
    fornecedor = Column(String(180), nullable=False)
    quantidade_comercial = Column(Numeric(14,3), nullable=False)
    unidade_comercial = Column(String(30), nullable=False)
    unidade_util = Column(String(40), nullable=False)
    fator_unidade_util = Column(Numeric(14,6), nullable=False, default=1)
    preco_total = Column(Numeric(14,2), nullable=False)
    frete = Column(Numeric(14,2), nullable=False, default=0)
    prazo_entrega_dias = Column(Integer, nullable=False, default=0)
    prazo_pagamento_dias = Column(Integer, nullable=False, default=0)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)

class ReferenciaReposicao(Base):
    __tablename__ = "referencias_reposicao"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    categoria = Column(String(60), nullable=False)
    valor_referencia = Column(Numeric(14,2), nullable=False)
    data_referencia = Column(Date, nullable=False)
    fonte = Column(String(180), nullable=False)
    observacao = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)

class ProtocoloSanitario(Base):
    __tablename__ = "protocolos_sanitarios"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    nome = Column(String(160), nullable=False)
    diagnostico_alvo = Column(String(180), nullable=False)
    orientacao = Column(Text, nullable=False)
    responsavel_tecnico = Column(String(160), nullable=False)
    ativo = Column(Boolean, nullable=False, default=True)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class AnexoOcorrenciaCampo(Base):
    __tablename__ = "anexos_ocorrencias_campo"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    ocorrencia_id = Column(Integer, ForeignKey("ocorrencias_campo.id"), nullable=False, index=True)
    url = Column(String(1000), nullable=False)
    descricao = Column(String(240))
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class TurnoEquipeVinculado(Base):
    __tablename__ = "turnos_equipe_vinculados"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    funcao = Column(String(80), nullable=False)
    data_turno = Column(Date, nullable=False, index=True)
    inicio = Column(String(5), nullable=False)
    fim = Column(String(5), nullable=False)
    status = Column(String(20), nullable=False, default="planejado")
    horas_extras = Column(Numeric(8,2), nullable=False, default=0)
    volume_litros = Column(Numeric(12,2), nullable=False, default=0)
    checklist_json = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class LancamentoBancoHoras(Base):
    __tablename__ = "lancamentos_banco_horas"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    data_lancamento = Column(Date, nullable=False, index=True)
    tipo = Column(String(10), nullable=False)
    horas = Column(Numeric(8,2), nullable=False)
    motivo = Column(String(240), nullable=False)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class ImportacaoDadosTeste(Base):
    __tablename__ = "importacoes_dados_teste"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    chave = Column(String(120), nullable=False)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    resumo_json = Column(Text, nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("fazenda_id", "chave", name="uq_importacao_teste_fazenda_chave"),)
