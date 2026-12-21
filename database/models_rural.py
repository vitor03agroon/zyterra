from datetime import datetime
from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from database.database import Base

class DietaLote(Base):
    __tablename__ = "dietas_lote"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    lote_id = Column(Integer, ForeignKey("lotes_rebanho.id"), nullable=False, index=True)
    ingrediente = Column(String(140), nullable=False)
    quantidade_kg_dia = Column(Numeric(12,3), nullable=False)
    custo_kg = Column(Numeric(12,4), nullable=False)
    animais = Column(Integer, nullable=False)
    sobra_kg_dia = Column(Numeric(12,3), nullable=False, default=0)
    vigencia_inicio = Column(Date, nullable=False)
    vigencia_fim = Column(Date)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class Piquete(Base):
    __tablename__ = "piquetes"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    nome = Column(String(120), nullable=False)
    area_ha = Column(Numeric(12,3), nullable=False)
    forrageira = Column(String(120), nullable=False)
    latitude = Column(Numeric(10,7))
    longitude = Column(Numeric(10,7))
    altura_entrada_cm = Column(Numeric(8,2))
    altura_saida_cm = Column(Numeric(8,2))
    ativo = Column(Boolean, default=True, nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("fazenda_id", "nome", name="uq_piquete_fazenda_nome"),)

class ManejoPiquete(Base):
    __tablename__ = "manejos_piquete"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    piquete_id = Column(Integer, ForeignKey("piquetes.id"), nullable=False, index=True)
    lote_id = Column(Integer, ForeignKey("lotes_rebanho.id"))
    tipo = Column(String(30), nullable=False)
    data_entrada = Column(Date)
    data_saida = Column(Date)
    altura_entrada_cm = Column(Numeric(8,2))
    altura_saida_cm = Column(Numeric(8,2))
    descricao = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class AtivoRural(Base):
    __tablename__ = "ativos_rurais"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    nome = Column(String(160), nullable=False)
    categoria = Column(String(50), nullable=False)
    identificacao = Column(String(100))
    horimetro_atual = Column(Numeric(14,2), nullable=False, default=0)
    intervalo_revisao_horas = Column(Numeric(12,2))
    proxima_revisao_horimetro = Column(Numeric(14,2))
    ativo = Column(Boolean, default=True, nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class ManutencaoAtivo(Base):
    __tablename__ = "manutencoes_ativos"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    ativo_id = Column(Integer, ForeignKey("ativos_rurais.id"), nullable=False, index=True)
    tipo = Column(String(20), nullable=False)
    horimetro = Column(Numeric(14,2), nullable=False)
    data_manutencao = Column(Date, nullable=False)
    custo = Column(Numeric(14,2), nullable=False, default=0)
    indisponibilidade_horas = Column(Numeric(10,2), nullable=False, default=0)
    descricao = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class TurnoEquipe(Base):
    __tablename__ = "turnos_equipe"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    colaborador = Column(String(140), nullable=False)
    funcao = Column(String(80), nullable=False)
    data_turno = Column(Date, nullable=False, index=True)
    inicio = Column(String(5), nullable=False)
    fim = Column(String(5), nullable=False)
    status = Column(String(20), nullable=False, default="planejado")
    horas_extras = Column(Numeric(8,2), nullable=False, default=0)
    checklist_json = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class ContratoRural(Base):
    __tablename__ = "contratos_rurais"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    tipo = Column(String(50), nullable=False)
    contraparte = Column(String(180), nullable=False)
    objeto = Column(Text, nullable=False)
    inicio = Column(Date, nullable=False)
    fim = Column(Date, nullable=False, index=True)
    reajuste_regra = Column(String(160))
    valor_referencia = Column(Numeric(14,2))
    obrigacoes = Column(Text)
    documento_url = Column(String(1000))
    status = Column(String(20), nullable=False, default="ativo")
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class MedicamentoLote(Base):
    __tablename__ = "medicamentos_lotes"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    produto = Column(String(160), nullable=False)
    fabricante = Column(String(160))
    lote_fabricante = Column(String(100), nullable=False)
    validade = Column(Date, nullable=False, index=True)
    carencia_dias = Column(Integer)
    quantidade = Column(Numeric(12,3), nullable=False)
    unidade = Column(String(30), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("fazenda_id", "produto", "lote_fabricante", name="uq_medicamento_lote_fazenda"),)

class AplicacaoSanitaria(Base):
    __tablename__ = "aplicacoes_sanitarias"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    animal_id = Column(Integer, ForeignKey("animais_leite.id"), index=True)
    medicamento_lote_id = Column(Integer, ForeignKey("medicamentos_lotes.id"), nullable=False)
    diagnostico = Column(String(180), nullable=False)
    protocolo = Column(String(180))
    dose = Column(Numeric(12,3), nullable=False)
    unidade = Column(String(30), nullable=False)
    via = Column(String(50), nullable=False)
    data_aplicacao = Column(Date, nullable=False)
    carencia_ate = Column(Date)
    responsavel_tecnico = Column(String(160))
    desfecho = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class CotacaoCompra(Base):
    __tablename__ = "cotacoes_compra"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    grupo_cotacao = Column(String(80), nullable=False, index=True)
    item = Column(String(160), nullable=False)
    fornecedor = Column(String(180), nullable=False)
    quantidade = Column(Numeric(14,3), nullable=False)
    unidade = Column(String(30), nullable=False)
    preco_total = Column(Numeric(14,2), nullable=False)
    frete = Column(Numeric(14,2), nullable=False, default=0)
    prazo_entrega_dias = Column(Integer, nullable=False, default=0)
    prazo_pagamento_dias = Column(Integer, nullable=False, default=0)
    observacao = Column(Text)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class CustoRecria(Base):
    __tablename__ = "custos_recria"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    animal_id = Column(Integer, ForeignKey("animais_leite.id"), nullable=False, index=True)
    fase = Column(String(40), nullable=False)
    categoria_custo = Column(String(80), nullable=False)
    descricao = Column(String(240), nullable=False)
    valor = Column(Numeric(14,2), nullable=False)
    data_custo = Column(Date, nullable=False, index=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class RegraRecorrenciaFinanceira(Base):
    __tablename__ = "regras_recorrencia_financeira"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    tipo = Column(String(10), nullable=False)
    categoria = Column(String(80), nullable=False)
    descricao = Column(String(240), nullable=False)
    valor = Column(Numeric(14,2), nullable=False)
    periodicidade = Column(String(20), nullable=False)
    proxima_data = Column(Date, nullable=False, index=True)
    contraparte = Column(String(160))
    ativa = Column(Boolean, default=True, nullable=False)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)

class RecorrenciaFinanceiraExecucao(Base):
    __tablename__ = "recorrencias_financeiras_execucoes"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    regra_id = Column(Integer, ForeignKey("regras_recorrencia_financeira.id"), nullable=False, index=True)
    data_ocorrencia = Column(Date, nullable=False)
    movimentacao_id = Column(Integer, ForeignKey("movimentacoes_financeiras_leite.id"), nullable=False, unique=True)
    registrado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("regra_id", "data_ocorrencia", name="uq_recorrencia_execucao_data"),)


class FechamentoFinanceiro(Base):
    __tablename__ = "fechamentos_financeiros"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    competencia = Column(String(7), nullable=False)
    status = Column(String(20), nullable=False, default="fechado")
    fechado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    fechado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
    reaberto_por = Column(Integer, ForeignKey("usuarios.id"))
    reaberto_em = Column(DateTime)
    motivo_reabertura = Column(Text)
    __table_args__ = (UniqueConstraint("fazenda_id", "competencia", name="uq_fechamento_fazenda_competencia"),)

class ConciliacaoFinanceira(Base):
    __tablename__ = "conciliacoes_financeiras"
    id = Column(Integer, primary_key=True)
    fazenda_id = Column(Integer, ForeignKey("fazendas.id"), nullable=False, index=True)
    movimentacao_id = Column(Integer, ForeignKey("movimentacoes_financeiras_leite.id"), nullable=False, unique=True)
    data_extrato = Column(Date, nullable=False)
    valor_extrato = Column(Numeric(14,2), nullable=False)
    referencia_extrato = Column(String(180))
    conciliado_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    conciliado_em = Column(DateTime, default=datetime.utcnow, nullable=False)
