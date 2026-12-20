from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

def data_atual_brasilia():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


import json
import os
import unicodedata

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from jose import JWTError, jwt
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from database.database import Base, engine, get_db
from database.models import (
    Usuario, Fazenda, VinculoFazenda, AdministradorPlataforma,
    AcessoSuporte, RegistroAuditoria, AnimalLeite, ProducaoLeite,
    LoteRebanho, AnimalLoteEvento, SituacaoAnimalEvento, FichaAnimalLeite,
    MovimentacaoFinanceiraLeite,
    EventoZootecnicoLeite, PrecoLeiteRecebido, OcorrenciaCampo,
)


# ============================================================
# APP
# ============================================================

app = FastAPI(title="ZyTerra")


# ============================================================
# BANCO DE DADOS
# ============================================================

Base.metadata.create_all(bind=engine)

class EventoZootecnicoDados(BaseModel):
    categoria: str
    evento: str
    data_evento: str
    animal_id: Optional[int] = None
    descricao: Optional[str] = None
    produto: Optional[str] = None
    quantidade: Optional[float] = None
    unidade: Optional[str] = None
    carencia_ate: Optional[str] = None


class MovimentacaoFinanceiraDados(BaseModel):
    tipo: str
    categoria: str
    descricao: str
    valor: float
    data_movimento: str
    status: str = "realizado"
    contraparte: Optional[str] = None

class PrecoLeiteRecebidoDados(BaseModel):
    competencia: str
    preco_litro: float
    comprador: Optional[str] = None
    volume_litros: Optional[float] = None
    observacao: Optional[str] = None



# ============================================================
# AUTENTICAÇÃO
# ============================================================

SECRET_KEY = os.getenv("JWT_SECRET_KEY")

if not SECRET_KEY:
    raise RuntimeError(
        "JWT_SECRET_KEY não configurada. "
        "Configure essa variável no ambiente do ZyTerra."
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7

password_hash = PasswordHash.recommended()
security = HTTPBearer()


# ============================================================
# CORS
# ============================================================

# Origens externas autorizadas. O acesso normal pela própria URL do ZyTerra
# não depende de CORS; outras origens devem ser cadastradas em CORS_ORIGINS.
CORS_ORIGINS = [
    origem.strip().rstrip("/")
    for origem in os.getenv(
        "CORS_ORIGINS",
        "https://zyterra-1.onrender.com"
    ).split(",")
    if origem.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)


@app.middleware("http")
async def cabecalhos_seguranca(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=()"
    )
    if request.url.scheme == "https":
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains"
        )
    return response


# ============================================================
# ARQUIVOS ESTÁTICOS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIR),
    name="static",
)


# ============================================================
# HELPERS
# ============================================================

def file_response(path: str):
    """
    Retorna arquivos existentes dentro de static/.
    """
    full = STATIC_DIR / path

    if not full.is_file():
        return None

    if full.suffix == ".html":
        return HTMLResponse(full.read_text(encoding="utf-8"))

    if full.suffix == ".json":
        with open(full, encoding="utf-8") as f:
            return JSONResponse(content=json.load(f))

    return FileResponse(full)


def json_response_from_static(path: str):
    full = STATIC_DIR / path

    if not full.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Arquivo de dados não encontrado: {path}",
        )

    try:
        with open(full, encoding="utf-8") as f:
            return JSONResponse(content=json.load(f))
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=500,
            detail=f"Arquivo JSON inválido: {path}",
        )


def normalizar(texto: str) -> str:
    texto = texto.lower()

    texto = unicodedata.normalize(
        "NFD",
        texto,
    )

    return "".join(
        c
        for c in texto
        if unicodedata.category(c) != "Mn"
    )


# ============================================================
# JWT
# ============================================================

def criar_token(usuario_id: int):
    agora = datetime.utcnow()

    expiracao = agora + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": str(usuario_id),
        "iat": agora,
        "exp": expiracao,
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def obter_usuario_atual(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
):
    token = credentials.credentials

    try:
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM],
        )

        usuario_id = payload.get("sub")

        if not usuario_id:
            raise HTTPException(
                status_code=401,
                detail="Token inválido",
            )

        usuario_id = int(usuario_id)

    except (JWTError, ValueError):
        raise HTTPException(
            status_code=401,
            detail="Token inválido ou expirado",
        )

    usuario = (
        db.query(Usuario)
        .filter(Usuario.id == usuario_id)
        .first()
    )

    if not usuario:
        raise HTTPException(
            status_code=401,
            detail="Usuário não encontrado",
        )

    return usuario


# ============================================================
# MODELOS
# ============================================================

class CadastroUsuario(BaseModel):
    nome: str
    email: str
    senha: str
    telefone: Optional[str] = None


class LoginUsuario(BaseModel):
    email: str
    senha: str


class AtualizarPerfil(BaseModel):
    nome: str
    telefone: Optional[str] = None


class PerguntaIA(BaseModel):
    pergunta: str


class CadastroInicialRebanho(BaseModel):
    quantidade: int

class NovoAnimalLeite(BaseModel):
    apelido: Optional[str] = None
    data_nascimento: Optional[str] = None
    situacao: str = "em_lactacao"

class OcorrenciaCampoDados(BaseModel):
    local: str
    categoria: str
    descricao: str
    severidade: str = "media"
    responsavel: Optional[str] = None


class RegistroProducaoLeite(BaseModel):
    animal_id: Optional[int] = None
    tipo_coleta: str = "individual"
    data_producao: str
    sessao: str
    litros: float
    observacao: Optional[str] = None

class CriarLoteRebanho(BaseModel):
    nome: str
    categoria: str = "geral"
    descricao: Optional[str] = None

class MovimentarAnimalLote(BaseModel):
    lote_id: int
    data: Optional[str] = None
    observacao: Optional[str] = None

class AtualizarSituacaoAnimal(BaseModel):
    situacao: str
    data_inicio: Optional[str] = None
    motivo: Optional[str] = None

class FichaAnimalDados(BaseModel):
    apelido: Optional[str] = None
    data_nascimento: Optional[str] = None
    situacao: str = "em_lactacao"
    sexo: Optional[str] = None
    raca: Optional[str] = None
    identificador_externo: Optional[str] = None
    tipo_identificador: Optional[str] = None
    origem: Optional[str] = None
    data_entrada: Optional[str] = None
    nome_pai: Optional[str] = None
    nome_mae: Optional[str] = None
    peso_kg: Optional[float] = None
    observacoes: Optional[str] = None



# ============================================================
# AUTENTICAÇÃO
# ============================================================

class RedefinirSenhaDados(BaseModel):
    email: str
    token: str
    nova_senha: str


@app.post("/api/auth/reset-password")
def redefinir_senha(dados: RedefinirSenhaDados, db: Session = Depends(get_db)):
    import hmac
    segredo = os.getenv("ZYTERRA_PASSWORD_RESET_TOKEN")
    if not segredo or not hmac.compare_digest(dados.token, segredo):
        raise HTTPException(status_code=403, detail="Código de recuperação inválido ou expirado.")
    email = dados.email.strip().lower()
    if len(dados.nova_senha) < 12:
        raise HTTPException(status_code=400, detail="A nova senha deve ter pelo menos 12 caracteres.")
    usuario = db.query(Usuario).filter(Usuario.email == email).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Conta não encontrada para este e-mail.")
    usuario.senha_hash = password_hash.hash(dados.nova_senha)
    db.add(usuario)
    db.commit()
    return {"ok": True, "mensagem": "Senha redefinida. Remova o código de recuperação das variáveis do Render."}


@app.post("/api/auth/register")
def registrar_usuario(dados: CadastroUsuario):
    raise HTTPException(
        status_code=403,
        detail="O cadastro é realizado pela administração da propriedade. Solicite um convite ao responsável."
    )


@app.post("/api/auth/login")
def login_usuario(
    dados: LoginUsuario,
    db: Session = Depends(get_db),
):
    email = dados.email.strip().lower()

    usuario = (
        db.query(Usuario)
        .filter(Usuario.email == email)
        .first()
    )

    if not usuario:
        raise HTTPException(
            status_code=401,
            detail="E-mail ou senha inválidos",
        )

    senha_valida = password_hash.verify(
        dados.senha,
        usuario.senha_hash,
    )

    if not senha_valida:
        raise HTTPException(
            status_code=401,
            detail="E-mail ou senha inválidos",
        )

    token = criar_token(usuario.id)

    return {
        "ok": True,
        "access_token": token,
        "token_type": "bearer",
        "is_platform_admin": db.query(AdministradorPlataforma).filter(
            AdministradorPlataforma.usuario_id == usuario.id,
            AdministradorPlataforma.ativo == 1
        ).first() is not None,
        "usuario": {
            "id": usuario.id,
            "nome": usuario.nome,
            "email": usuario.email,
            "telefone": usuario.telefone,
        },
    }


# ============================================================


class BootstrapAdmin(BaseModel):
    token: str
    nome: str
    email: str
    senha: str


class CriarUsuarioCliente(BaseModel):
    nome: str
    email: str
    senha: str
    fazenda_id: int
    papel: str = "funcionario"


@app.post("/api/admin/bootstrap")
def bootstrap_admin(dados: BootstrapAdmin, db: Session = Depends(get_db)):
    """
    Cria o primeiro administrador da plataforma uma única vez.
    Exige segredo configurado no Render e senha forte definida pelo operador.
    """
    import hmac
    segredo = os.getenv("ZYTERRA_BOOTSTRAP_TOKEN")
    if not segredo or not hmac.compare_digest(dados.token, segredo):
        raise HTTPException(status_code=403, detail="Autorização de configuração inválida.")
    if db.query(AdministradorPlataforma).count() > 0:
        raise HTTPException(status_code=409, detail="A configuração inicial já foi concluída.")
    nome, email = dados.nome.strip(), dados.email.strip().lower()
    if len(dados.senha) < 12:
        raise HTTPException(status_code=400, detail="A senha administrativa deve ter pelo menos 12 caracteres.")
    if not nome or not email or db.query(Usuario).filter(Usuario.email == email).first():
        raise HTTPException(status_code=409, detail="Dados inválidos ou e-mail já cadastrado.")
    usuario = Usuario(nome=nome, email=email, senha_hash=password_hash.hash(dados.senha))
    db.add(usuario)
    db.flush()
    db.add(AdministradorPlataforma(usuario_id=usuario.id, ativo=1))
    registrar_auditoria(db, usuario.id, "administrador_inicial_criado",
                        "administrador_plataforma", usuario.id)
    db.commit()
    return {"ok": True, "mensagem": "Administrador ZyTerra criado. Remova o segredo de configuração do Render após o uso."}


@app.post("/api/admin/usuarios")
def admin_criar_usuario(dados: CriarUsuarioCliente,
                        usuario: Usuario = Depends(obter_usuario_atual),
                        db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    nome, email = dados.nome.strip(), dados.email.strip().lower()
    if len(dados.senha) < 12:
        raise HTTPException(status_code=400, detail="A senha inicial deve ter pelo menos 12 caracteres.")
    if not nome or not email:
        raise HTTPException(status_code=400, detail="Nome e e-mail são obrigatórios.")
    if dados.papel not in {"proprietario", "administrador", "gerente", "tecnico", "funcionario", "leitura"}:
        raise HTTPException(status_code=400, detail="Papel de acesso inválido.")
    fazenda = db.query(Fazenda).filter(Fazenda.id == dados.fazenda_id).first()
    if not fazenda:
        raise HTTPException(status_code=404, detail="Propriedade não encontrada.")
    if db.query(Usuario).filter(Usuario.email == email).first():
        raise HTTPException(status_code=409, detail="E-mail já cadastrado.")
    novo = Usuario(nome=nome, email=email, senha_hash=password_hash.hash(dados.senha))
    db.add(novo)
    db.flush()
    db.add(VinculoFazenda(fazenda_id=fazenda.id, usuario_id=novo.id,
                          papel=dados.papel, ativo=1))
    registrar_auditoria(db, usuario.id, "usuario_criado_e_vinculado",
                        "usuario", novo.id, fazenda.id, "Papel: " + dados.papel)
    db.commit()
    return {"ok": True, "usuario": {"id": novo.id, "nome": novo.nome,
            "email": novo.email, "papel": dados.papel}}


# ============================================================
# MULTIEMPRESA E CENTRAL ADMINISTRATIVA
# ============================================================

class CriarFazenda(BaseModel):
    nome: str
    identificador: str


class VincularUsuario(BaseModel):
    usuario_id: int
    papel: str = "funcionario"


class SolicitarSuporte(BaseModel):
    fazenda_id: int
    motivo: str


def registrar_auditoria(db, ator_id, acao, entidade, entidade_id=None,
                        fazenda_id=None, detalhes=None):
    db.add(RegistroAuditoria(
        fazenda_id=fazenda_id, ator_usuario_id=ator_id, acao=acao,
        entidade=entidade,
        entidade_id=str(entidade_id) if entidade_id is not None else None,
        detalhes=detalhes,
    ))


def exigir_admin_plataforma(usuario, db):
    admin = db.query(AdministradorPlataforma).filter(
        AdministradorPlataforma.usuario_id == usuario.id,
        AdministradorPlataforma.ativo == 1,
    ).first()
    if not admin:
        raise HTTPException(status_code=403, detail="Acesso restrito à administração ZyTerra.")
    return admin


def exigir_vinculo_fazenda(usuario, fazenda_id, db, papeis=None):
    vinculo = db.query(VinculoFazenda).filter(
        VinculoFazenda.usuario_id == usuario.id,
        VinculoFazenda.fazenda_id == fazenda_id,
        VinculoFazenda.ativo == 1,
    ).first()
    if not vinculo or (papeis and vinculo.papel not in papeis):
        raise HTTPException(status_code=403, detail="Você não possui permissão nesta propriedade.")
    return vinculo


@app.get("/api/admin/resumo")
def admin_resumo(usuario: Usuario = Depends(obter_usuario_atual),
                 db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    return {
        "fazendas": db.query(Fazenda).count(),
        "usuarios": db.query(Usuario).count(),
        "vinculos_ativos": db.query(VinculoFazenda).filter(VinculoFazenda.ativo == 1).count(),
        "acessos_suporte_ativos": db.query(AcessoSuporte).filter(
            AcessoSuporte.status == "ativo",
            AcessoSuporte.expira_em > datetime.utcnow()
        ).count(),
    }


@app.get("/api/admin/diagnostico-banco")
def diagnostico_integridade_banco(
    usuario: Usuario = Depends(obter_usuario_atual),
    db: Session = Depends(get_db),
):
    """Retorna somente contagens agregadas para auditoria de integridade."""
    from sqlalchemy import func

    exigir_admin_plataforma(usuario, db)

    vinculos_duplicados = (
        db.query(VinculoFazenda.fazenda_id, VinculoFazenda.usuario_id)
        .group_by(VinculoFazenda.fazenda_id, VinculoFazenda.usuario_id)
        .having(func.count(VinculoFazenda.id) > 1)
        .count()
    )

    vinculos_sem_usuario = (
        db.query(VinculoFazenda)
        .outerjoin(Usuario, Usuario.id == VinculoFazenda.usuario_id)
        .filter(Usuario.id.is_(None))
        .count()
    )

    vinculos_sem_fazenda = (
        db.query(VinculoFazenda)
        .outerjoin(Fazenda, Fazenda.id == VinculoFazenda.fazenda_id)
        .filter(Fazenda.id.is_(None))
        .count()
    )

    usuarios_sem_vinculo_ativo_query = (
        db.query(Usuario)
        .outerjoin(
            VinculoFazenda,
            (VinculoFazenda.usuario_id == Usuario.id)
            & (VinculoFazenda.ativo == 1),
        )
        .filter(VinculoFazenda.id.is_(None))
    )
    usuarios_sem_vinculo_ativo = usuarios_sem_vinculo_ativo_query.count()

    # Administradores da plataforma podem legitimamente não possuir vínculo
    # com uma fazenda. Separamos esses casos dos usuários clientes.
    admins_plataforma_sem_vinculo = (
        usuarios_sem_vinculo_ativo_query
        .join(
            AdministradorPlataforma,
            AdministradorPlataforma.usuario_id == Usuario.id,
        )
        .filter(AdministradorPlataforma.ativo == 1)
        .count()
    )
    usuarios_comuns_sem_vinculo = (
        usuarios_sem_vinculo_ativo - admins_plataforma_sem_vinculo
    )

    usuarios_comuns_sem_vinculo_lista = (
        usuarios_sem_vinculo_ativo_query
        .filter(
            ~db.query(AdministradorPlataforma.id)
            .filter(
                AdministradorPlataforma.usuario_id == Usuario.id,
                AdministradorPlataforma.ativo == 1,
            )
            .exists()
        )
        .order_by(Usuario.nome.asc())
        .all()
    )

    fazendas_sem_responsavel_ativo = (
        db.query(Fazenda)
        .outerjoin(
            VinculoFazenda,
            (VinculoFazenda.fazenda_id == Fazenda.id)
            & (VinculoFazenda.ativo == 1)
            & (VinculoFazenda.papel.in_(["proprietario", "administrador"])),
        )
        .filter(Fazenda.status == "ativa", VinculoFazenda.id.is_(None))
        .count()
    )

    suportes_ativos_expirados = db.query(AcessoSuporte).filter(
        AcessoSuporte.status == "ativo",
        AcessoSuporte.expira_em <= datetime.utcnow(),
    ).count()

    return {
        "ok": True,
        "somente_leitura": True,
        "diagnostico": {
            "vinculos_duplicados_fazenda_usuario": vinculos_duplicados,
            "vinculos_sem_usuario": vinculos_sem_usuario,
            "vinculos_sem_fazenda": vinculos_sem_fazenda,
            "usuarios_sem_vinculo_ativo": usuarios_sem_vinculo_ativo,
            "usuarios_comuns_sem_vinculo_ativo": usuarios_comuns_sem_vinculo,
            "administradores_plataforma_sem_vinculo": admins_plataforma_sem_vinculo,
            "usuarios_comuns_sem_vinculo_lista": [
                {"id": u.id, "nome": u.nome, "email": u.email}
                for u in usuarios_comuns_sem_vinculo_lista
            ],
            "fazendas_ativas_sem_proprietario_ou_administrador": fazendas_sem_responsavel_ativo,
            "acessos_suporte_ativos_ja_expirados": suportes_ativos_expirados,
        },
    }


@app.get("/api/admin/fazendas")
def admin_listar_fazendas(usuario: Usuario = Depends(obter_usuario_atual),
                          db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    fazendas = db.query(Fazenda).order_by(Fazenda.nome.asc()).all()
    return {"fazendas": [{
        "id": f.id, "nome": f.nome, "identificador": f.identificador,
        "status": f.status, "criado_em": f.criado_em
    } for f in fazendas]}


@app.post("/api/admin/fazendas")
def admin_criar_fazenda(dados: CriarFazenda,
                        usuario: Usuario = Depends(obter_usuario_atual),
                        db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    nome, identificador = dados.nome.strip(), dados.identificador.strip().lower()
    if not nome or not identificador or len(identificador) > 80:
        raise HTTPException(status_code=400, detail="Informe nome e identificador válidos.")
    if db.query(Fazenda).filter(Fazenda.identificador == identificador).first():
        raise HTTPException(status_code=409, detail="Identificador já utilizado.")
    fazenda = Fazenda(nome=nome, identificador=identificador, criado_por=usuario.id)
    db.add(fazenda)
    db.flush()
    registrar_auditoria(db, usuario.id, "fazenda_criada", "fazenda", fazenda.id,
                        fazenda.id, "Propriedade criada pela Central Administrativa.")
    db.commit()
    db.refresh(fazenda)
    return {"ok": True, "fazenda": {"id": fazenda.id, "nome": fazenda.nome,
            "identificador": fazenda.identificador, "status": fazenda.status}}


@app.post("/api/admin/fazendas/{fazenda_id}/usuarios")
def admin_vincular_usuario(fazenda_id: int, dados: VincularUsuario,
                           usuario: Usuario = Depends(obter_usuario_atual),
                           db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    fazenda = db.query(Fazenda).filter(Fazenda.id == fazenda_id).first()
    alvo = db.query(Usuario).filter(Usuario.id == dados.usuario_id).first()
    if not fazenda or not alvo:
        raise HTTPException(status_code=404, detail="Fazenda ou usuário não encontrado.")
    papeis = {"proprietario", "administrador", "gerente", "tecnico", "funcionario", "leitura"}
    if dados.papel not in papeis:
        raise HTTPException(status_code=400, detail="Papel de acesso inválido.")
    vinculo = db.query(VinculoFazenda).filter(
        VinculoFazenda.fazenda_id == fazenda_id,
        VinculoFazenda.usuario_id == dados.usuario_id
    ).first()
    if vinculo:
        vinculo.papel, vinculo.ativo = dados.papel, 1
    else:
        db.add(VinculoFazenda(fazenda_id=fazenda_id, usuario_id=alvo.id,
                              papel=dados.papel, ativo=1))
    registrar_auditoria(db, usuario.id, "usuario_vinculado", "usuario", alvo.id,
                        fazenda_id, "Papel: " + dados.papel)
    db.commit()
    return {"ok": True, "mensagem": "Usuário vinculado à propriedade."}


@app.post("/api/suporte/solicitar")
def solicitar_acesso_suporte(dados: SolicitarSuporte,
                             usuario: Usuario = Depends(obter_usuario_atual),
                             db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    fazenda = db.query(Fazenda).filter(Fazenda.id == dados.fazenda_id).first()
    if not fazenda:
        raise HTTPException(status_code=404, detail="Propriedade não encontrada.")
    motivo = dados.motivo.strip()
    if len(motivo) < 10:
        raise HTTPException(status_code=400, detail="Descreva o motivo do suporte.")
    acesso = AcessoSuporte(
        fazenda_id=fazenda.id, solicitado_por=usuario.id, aprovado_por=0,
        motivo=motivo, status="aguardando_aprovacao",
        expira_em=datetime.utcnow() + timedelta(minutes=30)
    )
    db.add(acesso)
    db.flush()
    registrar_auditoria(db, usuario.id, "suporte_solicitado", "acesso_suporte",
                        acesso.id, fazenda.id, motivo)
    db.commit()
    return {"ok": True, "mensagem": "Solicitação registrada; aguarda aprovação do administrador da fazenda.",
            "acesso_id": acesso.id}


@app.post("/api/fazendas/{fazenda_id}/suporte/{acesso_id}/aprovar")
def aprovar_acesso_suporte(fazenda_id: int, acesso_id: int,
                           usuario: Usuario = Depends(obter_usuario_atual),
                           db: Session = Depends(get_db)):
    exigir_vinculo_fazenda(usuario, fazenda_id, db, {"proprietario", "administrador"})
    acesso = db.query(AcessoSuporte).filter(
        AcessoSuporte.id == acesso_id, AcessoSuporte.fazenda_id == fazenda_id,
        AcessoSuporte.status == "aguardando_aprovacao",
        AcessoSuporte.expira_em > datetime.utcnow()
    ).first()
    if not acesso:
        raise HTTPException(status_code=404, detail="Solicitação inexistente ou expirada.")
    acesso.aprovado_por = usuario.id
    acesso.status = "ativo"
    acesso.expira_em = datetime.utcnow() + timedelta(minutes=30)
    registrar_auditoria(db, usuario.id, "suporte_aprovado", "acesso_suporte",
                        acesso.id, fazenda_id, "Acesso assistido por 30 minutos.")
    db.commit()
    return {"ok": True, "mensagem": "Acesso de suporte autorizado por 30 minutos."}


@app.post("/api/fazendas/{fazenda_id}/suporte/{acesso_id}/encerrar")
def encerrar_acesso_suporte(fazenda_id: int, acesso_id: int,
                            usuario: Usuario = Depends(obter_usuario_atual),
                            db: Session = Depends(get_db)):
    exigir_vinculo_fazenda(usuario, fazenda_id, db, {"proprietario", "administrador"})
    acesso = db.query(AcessoSuporte).filter(
        AcessoSuporte.id == acesso_id, AcessoSuporte.fazenda_id == fazenda_id,
        AcessoSuporte.status == "ativo"
    ).first()
    if not acesso:
        raise HTTPException(status_code=404, detail="Acesso de suporte não encontrado.")
    acesso.status = "encerrado"
    acesso.encerrado_em = datetime.utcnow()
    registrar_auditoria(db, usuario.id, "suporte_encerrado", "acesso_suporte",
                        acesso.id, fazenda_id)
    db.commit()
    return {"ok": True, "mensagem": "Acesso de suporte encerrado."}


@app.get("/api/fazendas/{fazenda_id}/auditoria")
def consultar_auditoria_fazenda(fazenda_id: int,
                                usuario: Usuario = Depends(obter_usuario_atual),
                                db: Session = Depends(get_db)):
    admin = db.query(AdministradorPlataforma).filter(
        AdministradorPlataforma.usuario_id == usuario.id,
        AdministradorPlataforma.ativo == 1
    ).first()
    if not admin:
        exigir_vinculo_fazenda(usuario, fazenda_id, db,
                               {"proprietario", "administrador", "gerente", "tecnico"})
    registros = db.query(RegistroAuditoria).filter(
        RegistroAuditoria.fazenda_id == fazenda_id
    ).order_by(RegistroAuditoria.criado_em.desc()).limit(200).all()
    return {"registros": [{
        "id": r.id, "ator_usuario_id": r.ator_usuario_id, "acao": r.acao,
        "entidade": r.entidade, "entidade_id": r.entidade_id,
        "detalhes": r.detalhes, "criado_em": r.criado_em
    } for r in registros]}


# CONTEXTO DA PROPRIEDADE DO USUÁRIO
# ============================================================


@app.get("/api/dashboard/resumo")
def dashboard_resumo(usuario: Usuario = Depends(obter_usuario_atual),
                     db: Session = Depends(get_db)):
    """Consolida indicadores dos módulos usando somente propriedades vinculadas ao usuário."""
    from sqlalchemy import func
    fazenda_ids = [row[0] for row in db.query(VinculoFazenda.fazenda_id).join(
        Fazenda, Fazenda.id == VinculoFazenda.fazenda_id
    ).filter(VinculoFazenda.usuario_id == usuario.id,
             VinculoFazenda.ativo == 1, Fazenda.status == "ativa").all()]
    if not fazenda_ids:
        # Mantém o mesmo contrato de resposta do dashboard quando o usuário
        # ainda não possui uma propriedade ativa vinculada.
        return {"ok": True, "total_animais": 0, "em_lactacao": 0,
                "secas_apartadas": 0, "registros_producao": 0,
                "producao_hoje": 0.0, "producao_mes": 0.0,
                "producao_hoje_individual": 0.0,
                "producao_hoje_coletiva": 0.0,
                "producao_mes_individual": 0.0,
                "producao_mes_coletiva": 0.0,
                "receitas_realizadas_mes": 0.0,
                "despesas_realizadas_mes": 0.0,
                "saldo_realizado_mes": 0.0,
                "alertas_disponiveis": False,
                "serie_7_dias": [], "serie_30_dias": [],
                "serie_individual_30_dias": [],
                "serie_coletiva_30_dias": [],
                "registros_analises": None, "analises_integradas": False}
    from zoneinfo import ZoneInfo
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    total_animais = db.query(func.count(AnimalLeite.id)).filter(
        AnimalLeite.fazenda_id.in_(fazenda_ids), AnimalLeite.ativo == 1).scalar() or 0
    registros_producao = db.query(func.count(ProducaoLeite.id)).filter(
        ProducaoLeite.fazenda_id.in_(fazenda_ids)).scalar() or 0
    # Indicadores individuais e coletivos permanecem separados para evitar
    # consolidar volumes que podem representar a mesma produção.
    producao_hoje_individual = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id.in_(fazenda_ids),
        ProducaoLeite.data_producao == hoje,
        ProducaoLeite.tipo_coleta == "individual").scalar() or 0
    producao_hoje_coletiva = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id.in_(fazenda_ids),
        ProducaoLeite.data_producao == hoje,
        ProducaoLeite.tipo_coleta == "lote").scalar() or 0
    inicio_mes = hoje.replace(day=1)
    producao_mes_individual = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id.in_(fazenda_ids),
        ProducaoLeite.data_producao >= inicio_mes,
        ProducaoLeite.data_producao <= hoje,
        ProducaoLeite.tipo_coleta == "individual").scalar() or 0
    producao_mes_coletiva = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id.in_(fazenda_ids),
        ProducaoLeite.data_producao >= inicio_mes,
        ProducaoLeite.data_producao <= hoje,
        ProducaoLeite.tipo_coleta == "lote").scalar() or 0
    receitas_mes = db.query(func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor), 0)).filter(
        MovimentacaoFinanceiraLeite.fazenda_id.in_(fazenda_ids),
        MovimentacaoFinanceiraLeite.tipo == "receita",
        MovimentacaoFinanceiraLeite.status == "realizado",
        MovimentacaoFinanceiraLeite.data_movimento >= inicio_mes,
        MovimentacaoFinanceiraLeite.data_movimento <= hoje).scalar() or 0
    despesas_mes = db.query(func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor), 0)).filter(
        MovimentacaoFinanceiraLeite.fazenda_id.in_(fazenda_ids),
        MovimentacaoFinanceiraLeite.tipo == "despesa",
        MovimentacaoFinanceiraLeite.status == "realizado",
        MovimentacaoFinanceiraLeite.data_movimento >= inicio_mes,
        MovimentacaoFinanceiraLeite.data_movimento <= hoje).scalar() or 0
    em_lactacao = db.query(func.count(AnimalLeite.id)).filter(
        AnimalLeite.fazenda_id.in_(fazenda_ids), AnimalLeite.ativo == 1,
        AnimalLeite.situacao == "em_lactacao").scalar() or 0
    secas_apartadas = db.query(func.count(AnimalLeite.id)).filter(
        AnimalLeite.fazenda_id.in_(fazenda_ids), AnimalLeite.ativo == 1,
        AnimalLeite.situacao == "seca_apartada").scalar() or 0
    inicio_serie = hoje - timedelta(days=29)
    registros_serie = db.query(
        ProducaoLeite.data_producao,
        ProducaoLeite.tipo_coleta,
        func.coalesce(func.sum(ProducaoLeite.litros), 0).label("litros")
    ).filter(
        ProducaoLeite.fazenda_id.in_(fazenda_ids),
        ProducaoLeite.data_producao >= inicio_serie,
        ProducaoLeite.data_producao <= hoje,
        ProducaoLeite.tipo_coleta.in_(["individual", "lote"])
    ).group_by(
        ProducaoLeite.data_producao, ProducaoLeite.tipo_coleta
    ).all()
    mapas_serie = {"individual": {}, "coletiva": {}}
    for row in registros_serie:
        tipo = "individual" if row.tipo_coleta == "individual" else "coletiva"
        mapas_serie[tipo][row.data_producao] = float(row.litros or 0)
    serie_individual_30_dias = [
        {"data": (hoje - timedelta(days=offset)).isoformat(),
         "litros": mapas_serie["individual"].get(hoje - timedelta(days=offset), 0.0)}
        for offset in range(29, -1, -1)
    ]
    serie_coletiva_30_dias = [
        {"data": (hoje - timedelta(days=offset)).isoformat(),
         "litros": mapas_serie["coletiva"].get(hoje - timedelta(days=offset), 0.0)}
        for offset in range(29, -1, -1)
    ]
    serie_30_dias = serie_individual_30_dias
    serie_7_dias = serie_individual_30_dias[-7:]
    return {"ok": True, "total_animais": int(total_animais),
            "em_lactacao": int(em_lactacao), "secas_apartadas": int(secas_apartadas),
            "registros_producao": int(registros_producao),
            "producao_hoje": float(producao_hoje_individual), "producao_mes": float(producao_mes_individual),
            "producao_hoje_individual": float(producao_hoje_individual),
            "producao_hoje_coletiva": float(producao_hoje_coletiva),
            "producao_mes_individual": float(producao_mes_individual),
            "producao_mes_coletiva": float(producao_mes_coletiva),
            "receitas_realizadas_mes": float(receitas_mes),
            "despesas_realizadas_mes": float(despesas_mes),
            "saldo_realizado_mes": float(receitas_mes - despesas_mes),
            "alertas_disponiveis": False,
            "serie_7_dias": serie_7_dias, "serie_30_dias": serie_30_dias,
            "serie_individual_30_dias": serie_individual_30_dias,
            "serie_coletiva_30_dias": serie_coletiva_30_dias,
            "registros_analises": None, "analises_integradas": False}


@app.get("/api/contexto")
def obter_contexto(usuario: Usuario = Depends(obter_usuario_atual),
                   db: Session = Depends(get_db)):
    admin_plataforma = db.query(AdministradorPlataforma).filter(
        AdministradorPlataforma.usuario_id == usuario.id,
        AdministradorPlataforma.ativo == 1
    ).first() is not None

    vinculos = db.query(VinculoFazenda, Fazenda).join(
        Fazenda, Fazenda.id == VinculoFazenda.fazenda_id
    ).filter(
        VinculoFazenda.usuario_id == usuario.id,
        VinculoFazenda.ativo == 1,
        Fazenda.status == "ativa"
    ).order_by(Fazenda.nome.asc()).all()

    papeis = {
        "proprietario": "Proprietário",
        "administrador": "Administrador da propriedade",
        "gerente": "Gerente",
        "tecnico": "Técnico",
        "funcionario": "Funcionário",
        "leitura": "Somente leitura",
    }

    return {
        "is_platform_admin": admin_plataforma,
        "propriedades": [{
            "id": fazenda.id,
            "nome": fazenda.nome,
            "papel": vinculo.papel,
            "papel_label": papeis.get(vinculo.papel, "Usuário")
        } for vinculo, fazenda in vinculos]
    }


# PERFIL
# ============================================================

@app.get("/api/perfil")
def obter_perfil(
    usuario: Usuario = Depends(obter_usuario_atual),
):
    return {
        "ok": True,
        "usuario": {
            "id": usuario.id,
            "nome": usuario.nome,
            "email": usuario.email,
            "telefone": usuario.telefone,
            "criado_em": usuario.criado_em,
        },
    }


@app.put("/api/perfil")
def atualizar_perfil(
    dados: AtualizarPerfil,
    usuario: Usuario = Depends(obter_usuario_atual),
    db: Session = Depends(get_db),
):
    nome = dados.nome.strip()

    if not nome:
        raise HTTPException(
            status_code=400,
            detail="Nome é obrigatório",
        )

    usuario.nome = nome
    usuario.telefone = dados.telefone

    db.commit()
    db.refresh(usuario)

    return {
        "ok": True,
        "mensagem": "Perfil atualizado com sucesso",
        "usuario": {
            "id": usuario.id,
            "nome": usuario.nome,
            "email": usuario.email,
            "telefone": usuario.telefone,
        },
    }


# ============================================================
# ROTAS PRINCIPAIS
# ============================================================

@app.get("/", response_class=HTMLResponse)
def home():
    return file_response("login.html")


@app.get("/cadastro", response_class=HTMLResponse)
def cadastro():
    return file_response("cadastro.html")


@app.get("/admin-setup", response_class=HTMLResponse)
def admin_setup_page():
    return file_response("admin_setup.html")


@app.get("/admin", response_class=HTMLResponse)
def admin_painel():
    return file_response("admin.html")


@app.get("/painel", response_class=HTMLResponse)
def painel():
    return file_response("admin.html") if False else file_response("index.html")


@app.get("/perfil", response_class=HTMLResponse)
def perfil():
    return file_response("perfil.html")


# ============================================================
# CULTURAS
# ============================================================

@app.get("/culturas", response_class=HTMLResponse)
def culturas():
    return file_response("culturas.html")


@app.get("/cultura", response_class=HTMLResponse)
def cultura():
    return file_response("cultura_detalhe.html")


@app.get("/cultura-detalhe", response_class=HTMLResponse)
def cultura_detalhe():
    return file_response("cultura_detalhe.html")


# ============================================================
# ANÁLISES
# ============================================================

@app.get("/analises", response_class=HTMLResponse)
def analises():
    return file_response("financeiro_leite.html")


# ============================================================
# INSUMOS AGRÍCOLAS
# ============================================================

@app.get("/insumos", response_class=HTMLResponse)
def insumos():
    return file_response("insumos.html")


@app.get("/insumos/lista", response_class=HTMLResponse)
def insumos_lista_compatibilidade():
    return file_response("insumos_lista.html")


@app.get("/insumos-lista", response_class=HTMLResponse)
def insumos_lista():
    return file_response("insumos_lista.html")


@app.get("/insumo-detalhe", response_class=HTMLResponse)
def insumo_detalhe():
    return file_response("insumo_detalhe.html")


# ============================================================
# PECUÁRIA
# ============================================================

@app.get("/simulador", response_class=HTMLResponse)
def simulador():
    return file_response("simulador.html")


@app.get("/inteligencia-operacional", response_class=HTMLResponse)
def inteligencia_operacional():
    return file_response("inteligencia_operacional.html")


@app.get("/pecuaria", response_class=HTMLResponse)
def pecuaria():
    return file_response("pecuaria.html")


@app.get("/gestao-rebanho", response_class=HTMLResponse)
def gestao_rebanho():
    return file_response("gestao_rebanho.html")


@app.get("/animais", response_class=HTMLResponse)
def animais():
    return file_response("animais.html")


@app.get("/animal-lista", response_class=HTMLResponse)
def animal_lista():
    return file_response("animal_lista.html")


@app.get("/animal-detalhe", response_class=HTMLResponse)
def animal_detalhe():
    return file_response("animal_detalhe.html")


# ============================================================
# PLANTAS DANINHAS
# Integração futura dentro do módulo de Culturas
# ============================================================

@app.get("/plantas-daninhas", response_class=HTMLResponse)
def plantas_daninhas():
    return file_response("plantas_daninhas.html")


@app.get("/planta-detalhe", response_class=HTMLResponse)
def planta_detalhe():
    return file_response("planta_detalhe.html")




# ============================================================
# PRODUÇÃO LEITEIRA — PRIMEIRA ENTREGA FUNCIONAL
# ============================================================

def validar_acesso_leite(usuario, fazenda_id, db, escrita=False):
    vinculo = exigir_vinculo_fazenda(usuario, fazenda_id, db)
    if escrita and vinculo.papel == "leitura":
        raise HTTPException(status_code=403, detail="Seu perfil possui somente permissão de leitura.")
    return vinculo


@app.get("/api/pecuaria/leite/resumo")
def resumo_leite(fazenda_id: int, usuario: Usuario = Depends(obter_usuario_atual),
                 db: Session = Depends(get_db)):
    from sqlalchemy import func
    validar_acesso_leite(usuario, fazenda_id, db)
    from zoneinfo import ZoneInfo
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    animais = db.query(AnimalLeite).filter(AnimalLeite.fazenda_id == fazenda_id,
                                            AnimalLeite.ativo == 1).all()
    total_lactacao = sum(1 for a in animais if a.situacao == "em_lactacao")
    total_secas = sum(1 for a in animais if a.situacao == "seca_apartada")
    producao_hoje_individual = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id == fazenda_id, ProducaoLeite.data_producao == hoje,
        ProducaoLeite.tipo_coleta == "individual").scalar() or 0
    producao_hoje_coletiva = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id == fazenda_id, ProducaoLeite.data_producao == hoje,
        ProducaoLeite.tipo_coleta == "lote").scalar() or 0
    dias = []
    for i in range(6, -1, -1):
        dia = hoje - timedelta(days=i)
        individual = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
            ProducaoLeite.fazenda_id == fazenda_id, ProducaoLeite.data_producao == dia,
            ProducaoLeite.tipo_coleta == "individual").scalar() or 0
        coletiva = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
            ProducaoLeite.fazenda_id == fazenda_id, ProducaoLeite.data_producao == dia,
            ProducaoLeite.tipo_coleta == "lote").scalar() or 0
        dias.append({"data": dia.isoformat(), "litros": float(individual),
                     "litros_individual": float(individual), "litros_coletiva": float(coletiva)})
    individuais = db.query(ProducaoLeite.animal_id, func.sum(ProducaoLeite.litros)).filter(
        ProducaoLeite.fazenda_id == fazenda_id, ProducaoLeite.data_producao == hoje,
        ProducaoLeite.animal_id.isnot(None)).group_by(ProducaoLeite.animal_id).all()
    mapa = {int(aid): float(litros or 0) for aid, litros in individuais}
    lista = []
    for a in animais:
        lista.append({"id": a.id, "numero": a.numero, "apelido": a.apelido,
                      "situacao": a.situacao, "litros_hoje": mapa.get(a.id, 0),
                      "idade_dias": (hoje - a.data_nascimento).days if a.data_nascimento else None})
    return {"ok": True, "total_animais": len(animais), "em_lactacao": total_lactacao,
            "secas_apartadas": total_secas, "producao_hoje": float(producao_hoje_individual),
            "producao_hoje_individual": float(producao_hoje_individual),
            "producao_hoje_coletiva": float(producao_hoje_coletiva),
            "serie_7_dias": dias, "animais": lista}


@app.post("/api/pecuaria/leite/rebanho/inicial")
def cadastrar_rebanho_inicial(dados: CadastroInicialRebanho,
                              fazenda_id: int,
                              usuario: Usuario = Depends(obter_usuario_atual),
                              db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    if dados.quantidade < 1 or dados.quantidade > 5000:
        raise HTTPException(status_code=400, detail="Informe uma quantidade entre 1 e 5.000 animais.")
    existente = db.query(AnimalLeite).filter(AnimalLeite.fazenda_id == fazenda_id,
                                              AnimalLeite.ativo == 1).count()
    if existente:
        raise HTTPException(status_code=409, detail="O rebanho já possui animais cadastrados. Use a opção de adicionar animais.")
    for numero in range(1, dados.quantidade + 1):
        animal = AnimalLeite(fazenda_id=fazenda_id, numero=numero)
        db.add(animal)
        db.flush()
        db.add(FichaAnimalLeite(fazenda_id=fazenda_id, animal_id=animal.id))
    registrar_auditoria(db, usuario.id, "rebanho_leiteiro_inicializado", "animais_leite",
                        None, fazenda_id, f"Quantidade inicial: {dados.quantidade}")
    db.commit()
    return {"ok": True, "quantidade_criada": dados.quantidade}


@app.post("/api/pecuaria/leite/animais")
def adicionar_animal_leite(dados: NovoAnimalLeite, fazenda_id: int,
                           usuario: Usuario = Depends(obter_usuario_atual),
                           db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    situacoes = {"em_lactacao", "seca_apartada", "novilha", "bezerra", "outro"}
    if dados.situacao not in situacoes:
        raise HTTPException(status_code=400, detail="Situação produtiva inválida.")
    from datetime import date
    nascimento = None
    if dados.data_nascimento:
        try:
            nascimento = date.fromisoformat(dados.data_nascimento)
        except ValueError:
            raise HTTPException(status_code=400, detail="Data de nascimento inválida.")
        if nascimento > data_atual_brasilia():
            raise HTTPException(status_code=400, detail="A data de nascimento não pode estar no futuro.")
    ultimo = db.query(AnimalLeite).filter(AnimalLeite.fazenda_id == fazenda_id).order_by(
        AnimalLeite.numero.desc()).first()
    numero = (ultimo.numero if ultimo else 0) + 1
    animal = AnimalLeite(fazenda_id=fazenda_id, numero=numero,
                         apelido=(dados.apelido or "").strip() or None,
                         data_nascimento=nascimento, situacao=dados.situacao)
    db.add(animal)
    db.flush()
    db.add(FichaAnimalLeite(fazenda_id=fazenda_id, animal_id=animal.id))
    registrar_auditoria(db, usuario.id, "animal_leite_cadastrado", "animal_leite",
                        animal.id, fazenda_id, f"Número {numero}")
    db.commit()
    return {"ok": True, "animal": {"id": animal.id, "numero": animal.numero,
            "apelido": animal.apelido, "situacao": animal.situacao}}


@app.post("/api/operacional/ocorrencias")
def criar_ocorrencia_campo(dados: OcorrenciaCampoDados, fazenda_id: int,
        usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    local, categoria, descricao = dados.local.strip(), dados.categoria.strip(), dados.descricao.strip()
    if not local or not categoria or not descricao:
        raise HTTPException(status_code=400, detail="Local, categoria e descrição são obrigatórios.")
    if dados.severidade not in {"baixa", "media", "alta", "critica"}:
        raise HTTPException(status_code=400, detail="Severidade inválida.")
    item = OcorrenciaCampo(fazenda_id=fazenda_id, local=local[:180], categoria=categoria[:60],
        descricao=descricao[:2000], severidade=dados.severidade,
        responsavel=(dados.responsavel or "").strip()[:120] or None, registrado_por=usuario.id)
    db.add(item); db.flush()
    registrar_auditoria(db, usuario.id, "ocorrencia_campo_criada", "ocorrencia_campo", item.id, fazenda_id)
    db.commit()
    return {"ok": True, "id": item.id}


@app.get("/api/operacional/ocorrencias")
def listar_ocorrencias_campo(fazenda_id: int, status: str = "todas",
        usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db)
    q = db.query(OcorrenciaCampo).filter(OcorrenciaCampo.fazenda_id == fazenda_id)
    if status in {"aberta", "resolvida"}: q = q.filter(OcorrenciaCampo.status == status)
    itens = q.order_by(OcorrenciaCampo.criado_em.desc()).limit(200).all()
    return {"itens": [{"id": x.id, "local": x.local, "categoria": x.categoria,
        "descricao": x.descricao, "severidade": x.severidade, "responsavel": x.responsavel,
        "status": x.status, "criado_em": x.criado_em.isoformat()} for x in itens]}


@app.post("/api/operacional/ocorrencias/{ocorrencia_id}/resolver")
def resolver_ocorrencia_campo(ocorrencia_id: int, fazenda_id: int,
        usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    item = db.query(OcorrenciaCampo).filter(OcorrenciaCampo.id == ocorrencia_id,
        OcorrenciaCampo.fazenda_id == fazenda_id).first()
    if not item: raise HTTPException(status_code=404, detail="Ocorrência não encontrada.")
    item.status = "resolvida"; item.encerrado_em = datetime.utcnow()
    registrar_auditoria(db, usuario.id, "ocorrencia_campo_resolvida", "ocorrencia_campo", item.id, fazenda_id)
    db.commit()
    return {"ok": True}


@app.get("/api/pecuaria/leite/producao/sugestoes")
def sugerir_lancamento_producao(fazenda_id: int, data_producao: str, sessao: str,
        usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    from datetime import date
    validar_acesso_leite(usuario, fazenda_id, db)
    try: dia = date.fromisoformat(data_producao)
    except ValueError: raise HTTPException(status_code=400, detail="Data inválida.")
    if sessao not in {"manha", "tarde", "noite", "unica"}: raise HTTPException(status_code=400, detail="Sessão inválida.")
    animais = db.query(AnimalLeite).filter(AnimalLeite.fazenda_id == fazenda_id,
        AnimalLeite.ativo == 1, AnimalLeite.situacao == "em_lactacao").all()
    saida = []
    for animal in animais:
        anterior = db.query(ProducaoLeite).filter(ProducaoLeite.fazenda_id == fazenda_id,
            ProducaoLeite.animal_id == animal.id, ProducaoLeite.tipo_coleta == "individual",
            ProducaoLeite.sessao == sessao, ProducaoLeite.data_producao < dia).order_by(
            ProducaoLeite.data_producao.desc(), ProducaoLeite.id.desc()).first()
        atual = db.query(ProducaoLeite).filter(ProducaoLeite.fazenda_id == fazenda_id,
            ProducaoLeite.animal_id == animal.id, ProducaoLeite.tipo_coleta == "individual",
            ProducaoLeite.sessao == sessao, ProducaoLeite.data_producao == dia).first()
        base = float(anterior.litros) if anterior else None
        saida.append({"animal_id": animal.id, "numero": animal.numero, "apelido": animal.apelido,
            "litros_sugeridos": base, "ja_registrado": atual is not None,
            "litros_registrados": float(atual.litros) if atual else None,
            "data_referencia": anterior.data_producao.isoformat() if anterior else None})
    return {"itens": saida, "somente_sugestoes": True}


@app.post("/api/pecuaria/leite/producao")
def registrar_producao_leite(dados: RegistroProducaoLeite, fazenda_id: int,
                             usuario: Usuario = Depends(obter_usuario_atual),
                             db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    from datetime import date
    if dados.tipo_coleta not in {"individual", "lote"}:
        raise HTTPException(status_code=400, detail="Tipo de coleta inválido.")
    if dados.sessao not in {"manha", "tarde", "noite", "unica"}:
        raise HTTPException(status_code=400, detail="Sessão de ordenha inválida.")
    if dados.litros <= 0 or dados.litros > 10000:
        raise HTTPException(status_code=400, detail="Informe um volume válido em litros.")
    try:
        dia = date.fromisoformat(dados.data_producao)
    except ValueError:
        raise HTTPException(status_code=400, detail="Data de produção inválida.")
    animal_id = dados.animal_id
    if dados.tipo_coleta == "individual":
        animal = db.query(AnimalLeite).filter(AnimalLeite.id == animal_id,
                    AnimalLeite.fazenda_id == fazenda_id, AnimalLeite.ativo == 1).first()
        if not animal:
            raise HTTPException(status_code=404, detail="Animal não encontrado nesta propriedade.")
    elif animal_id is not None:
        raise HTTPException(status_code=400, detail="Registro coletivo não pode apontar para um animal.")
    registro = ProducaoLeite(fazenda_id=fazenda_id, animal_id=animal_id,
        tipo_coleta=dados.tipo_coleta, data_producao=dia, sessao=dados.sessao,
        litros=dados.litros, registrado_por=usuario.id,
        observacao=(dados.observacao or "").strip() or None)
    db.add(registro)
    db.flush()
    registrar_auditoria(db, usuario.id, "producao_leite_registrada", "producao_leite",
                        registro.id, fazenda_id, f"{dados.tipo_coleta}: {dados.litros} L")
    db.commit()
    return {"ok": True, "registro_id": registro.id}


@app.get("/api/pecuaria/leite/producao/consulta")
def consultar_producao_leite(fazenda_id: int, inicio: str, fim: str, tipo: str = "coletiva", animal_id: Optional[int] = None, usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    from datetime import date
    validar_acesso_leite(usuario, fazenda_id, db)
    try:
        di, df = date.fromisoformat(inicio), date.fromisoformat(fim)
    except ValueError:
        raise HTTPException(status_code=400, detail="Informe datas válidas.")
    if df < di or (df - di).days > 370:
        raise HTTPException(status_code=400, detail="Período inválido.")
    if tipo not in {"individual", "coletiva"}:
        raise HTTPException(status_code=400, detail="Tipo inválido.")
    q = db.query(ProducaoLeite).filter(ProducaoLeite.fazenda_id == fazenda_id, ProducaoLeite.data_producao >= di, ProducaoLeite.data_producao <= df)
    if tipo == "individual":
        q = q.filter(ProducaoLeite.tipo_coleta == "individual")
        if animal_id:
            animal = db.query(AnimalLeite).filter(AnimalLeite.id == animal_id, AnimalLeite.fazenda_id == fazenda_id).first()
            if not animal: raise HTTPException(status_code=404, detail="Animal não encontrado.")
            q = q.filter(ProducaoLeite.animal_id == animal_id)
    else:
        q = q.filter(ProducaoLeite.tipo_coleta == "lote", ProducaoLeite.animal_id.is_(None))
    registros = q.all()
    mapa = {}
    for reg in registros:
        k = reg.data_producao.isoformat(); mapa[k] = mapa.get(k, 0.0) + float(reg.litros or 0)
    serie = []
    for i in range((df - di).days + 1):
        dia = di + timedelta(days=i); serie.append({"data": dia.isoformat(), "litros": round(mapa.get(dia.isoformat(), 0.0), 2)})
    total = round(sum(mapa.values()), 2); dias = sum(1 for v in mapa.values() if v > 0)
    return {"tipo": tipo, "total_litros": total, "dias_com_registro": dias, "media_dia_com_registro": round(total / dias, 2) if dias else 0, "quantidade_registros": len(registros), "serie": serie}


@app.get("/api/pecuaria/leite/ranking")
def ranking_producao_leite(fazenda_id: int, inicio: str, fim: str, usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    from datetime import date
    from sqlalchemy import func
    validar_acesso_leite(usuario, fazenda_id, db)
    try:
        di, df = date.fromisoformat(inicio), date.fromisoformat(fim)
    except ValueError:
        raise HTTPException(status_code=400, detail="Informe datas válidas.")
    if df < di or (df - di).days > 370:
        raise HTTPException(status_code=400, detail="Período inválido.")
    rows = db.query(AnimalLeite.id, AnimalLeite.numero, AnimalLeite.apelido, func.coalesce(func.sum(ProducaoLeite.litros), 0).label("litros")).outerjoin(
        ProducaoLeite, (ProducaoLeite.animal_id == AnimalLeite.id) &
        (ProducaoLeite.fazenda_id == fazenda_id) &
        (ProducaoLeite.data_producao >= di) & (ProducaoLeite.data_producao <= df) &
        (ProducaoLeite.tipo_coleta == "individual")
    ).filter(AnimalLeite.fazenda_id == fazenda_id, AnimalLeite.ativo == 1).group_by(
        AnimalLeite.id, AnimalLeite.numero, AnimalLeite.apelido
    ).order_by(func.sum(ProducaoLeite.litros).desc()).all()
    ranking = [{"animal_id": x.id, "numero": x.numero, "apelido": x.apelido, "litros_periodo": float(x.litros or 0)} for x in rows]
    return {"inicio": di.isoformat(), "fim": df.isoformat(), "ranking": ranking}



# ============================================================
# REBANHO — LOTES, MOVIMENTAÇÕES E HISTÓRICO DE SITUAÇÃO
# ============================================================

SITUACOES_REBANHO = {"em_lactacao", "seca_apartada", "novilha", "bezerra", "outro"}
CATEGORIAS_LOTE = {"lactacao", "secas", "novilhas", "bezerras", "pre_parto", "geral"}

@app.get("/api/pecuaria/leite/lotes")
def listar_lotes_leite(fazenda_id: int, usuario: Usuario = Depends(obter_usuario_atual),
                       db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db)
    lotes = db.query(LoteRebanho).filter(
        LoteRebanho.fazenda_id == fazenda_id, LoteRebanho.ativo == 1
    ).order_by(LoteRebanho.nome.asc()).all()
    resultado = []
    for lote in lotes:
        quantidade = db.query(AnimalLoteEvento).filter(
            AnimalLoteEvento.fazenda_id == fazenda_id,
            AnimalLoteEvento.lote_id == lote.id,
            AnimalLoteEvento.data_saida.is_(None)
        ).count()
        resultado.append({"id": lote.id, "nome": lote.nome,
                          "categoria": lote.categoria, "descricao": lote.descricao,
                          "quantidade_animais": quantidade})
    return {"lotes": resultado}


@app.post("/api/pecuaria/leite/lotes")
def criar_lote_leite(dados: CriarLoteRebanho, fazenda_id: int,
                     usuario: Usuario = Depends(obter_usuario_atual),
                     db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    nome = dados.nome.strip()
    if not nome or len(nome) > 100:
        raise HTTPException(status_code=400, detail="Informe um nome de lote válido.")
    if dados.categoria not in CATEGORIAS_LOTE:
        raise HTTPException(status_code=400, detail="Categoria de lote inválida.")
    existente = db.query(LoteRebanho).filter(
        LoteRebanho.fazenda_id == fazenda_id,
        LoteRebanho.nome == nome
    ).first()
    if existente:
        raise HTTPException(status_code=409, detail="Já existe um lote com esse nome nesta propriedade.")
    lote = LoteRebanho(fazenda_id=fazenda_id, nome=nome,
                       categoria=dados.categoria,
                       descricao=(dados.descricao or "").strip() or None)
    db.add(lote)
    db.flush()
    registrar_auditoria(db, usuario.id, "lote_rebanho_criado", "lote_rebanho",
                        lote.id, fazenda_id, nome)
    db.commit()
    return {"ok": True, "lote": {"id": lote.id, "nome": lote.nome,
                                  "categoria": lote.categoria, "quantidade_animais": 0}}


@app.post("/api/pecuaria/leite/animais/{animal_id}/lote")
def movimentar_animal_lote(animal_id: int, dados: MovimentarAnimalLote,
                           fazenda_id: int, usuario: Usuario = Depends(obter_usuario_atual),
                           db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    from datetime import date
    animal = db.query(AnimalLeite).filter(
        AnimalLeite.id == animal_id, AnimalLeite.fazenda_id == fazenda_id,
        AnimalLeite.ativo == 1
    ).first()
    lote = db.query(LoteRebanho).filter(
        LoteRebanho.id == dados.lote_id, LoteRebanho.fazenda_id == fazenda_id,
        LoteRebanho.ativo == 1
    ).first()
    if not animal or not lote:
        raise HTTPException(status_code=404, detail="Animal ou lote não encontrado nesta propriedade.")
    try:
        data_evento = date.fromisoformat(dados.data) if dados.data else data_atual_brasilia()
    except ValueError:
        raise HTTPException(status_code=400, detail="Data de movimentação inválida.")
    atual = db.query(AnimalLoteEvento).filter(
        AnimalLoteEvento.fazenda_id == fazenda_id,
        AnimalLoteEvento.animal_id == animal_id,
        AnimalLoteEvento.data_saida.is_(None)
    ).order_by(AnimalLoteEvento.data_entrada.desc()).first()
    if atual and atual.lote_id == lote.id:
        raise HTTPException(status_code=409, detail="Este animal já está neste lote.")
    if atual:
        if data_evento < atual.data_entrada:
            raise HTTPException(status_code=400, detail="A data não pode ser anterior à entrada no lote atual.")
        atual.data_saida = data_evento
    evento = AnimalLoteEvento(
        fazenda_id=fazenda_id, animal_id=animal_id, lote_id=lote.id,
        data_entrada=data_evento, registrado_por=usuario.id,
        observacao=(dados.observacao or "").strip() or None
    )
    db.add(evento)
    registrar_auditoria(db, usuario.id, "animal_movimentado_lote", "animal_leite",
                        animal_id, fazenda_id, f"Lote: {lote.nome}; data: {data_evento.isoformat()}")
    db.commit()
    return {"ok": True, "mensagem": f"Animal movimentado para {lote.nome}."}


@app.post("/api/pecuaria/leite/animais/{animal_id}/situacao")
def atualizar_situacao_animal(animal_id: int, dados: AtualizarSituacaoAnimal,
                              fazenda_id: int, usuario: Usuario = Depends(obter_usuario_atual),
                              db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    from datetime import date
    if dados.situacao not in SITUACOES_REBANHO:
        raise HTTPException(status_code=400, detail="Situação produtiva inválida.")
    animal = db.query(AnimalLeite).filter(
        AnimalLeite.id == animal_id, AnimalLeite.fazenda_id == fazenda_id,
        AnimalLeite.ativo == 1
    ).first()
    if not animal:
        raise HTTPException(status_code=404, detail="Animal não encontrado nesta propriedade.")
    try:
        inicio = date.fromisoformat(dados.data_inicio) if dados.data_inicio else data_atual_brasilia()
    except ValueError:
        raise HTTPException(status_code=400, detail="Data de início inválida.")
    if inicio > data_atual_brasilia():
        raise HTTPException(status_code=400, detail="A data de início não pode estar no futuro.")
    anterior = animal.situacao
    if anterior == dados.situacao:
        raise HTTPException(status_code=409, detail="O animal já está nesta situação.")
    evento = SituacaoAnimalEvento(
        fazenda_id=fazenda_id, animal_id=animal_id,
        situacao_anterior=anterior, situacao_nova=dados.situacao,
        data_inicio=inicio, motivo=(dados.motivo or "").strip() or None,
        registrado_por=usuario.id
    )
    db.add(evento)
    animal.situacao = dados.situacao
    registrar_auditoria(db, usuario.id, "situacao_animal_alterada", "animal_leite",
                        animal_id, fazenda_id, f"{anterior} -> {dados.situacao}")
    db.commit()
    return {"ok": True, "situacao_anterior": anterior, "situacao_atual": animal.situacao}


@app.get("/api/pecuaria/leite/animais/{animal_id}/historico")
def historico_animal_leite(animal_id: int, fazenda_id: int,
                           usuario: Usuario = Depends(obter_usuario_atual),
                           db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db)
    animal = db.query(AnimalLeite).filter(
        AnimalLeite.id == animal_id, AnimalLeite.fazenda_id == fazenda_id
    ).first()
    if not animal:
        raise HTTPException(status_code=404, detail="Animal não encontrado nesta propriedade.")
    lotes = db.query(AnimalLoteEvento, LoteRebanho).join(
        LoteRebanho, LoteRebanho.id == AnimalLoteEvento.lote_id
    ).filter(AnimalLoteEvento.fazenda_id == fazenda_id,
             AnimalLoteEvento.animal_id == animal_id).order_by(
                 AnimalLoteEvento.data_entrada.desc()).all()
    situacoes = db.query(SituacaoAnimalEvento).filter(
        SituacaoAnimalEvento.fazenda_id == fazenda_id,
        SituacaoAnimalEvento.animal_id == animal_id
    ).order_by(SituacaoAnimalEvento.data_inicio.desc()).all()
    return {
        "animal": {"id": animal.id, "numero": animal.numero, "apelido": animal.apelido,
                   "situacao_atual": animal.situacao},
        "lotes": [{"nome": lote.nome, "entrada": evento.data_entrada.isoformat(),
                   "saida": evento.data_saida.isoformat() if evento.data_saida else None,
                   "observacao": evento.observacao} for evento, lote in lotes],
        "situacoes": [{"anterior": e.situacao_anterior, "nova": e.situacao_nova,
                       "data_inicio": e.data_inicio.isoformat(), "motivo": e.motivo}
                      for e in situacoes]
    }



# ============================================================
# FICHA COMPLETA DO ANIMAL — CADASTRO E CONSULTA INTEGRADOS
# ============================================================

def _parse_data_opcional(valor, campo):
    if not valor:
        return None
    from datetime import date
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Data inválida no campo {campo}.")


@app.get("/api/pecuaria/leite/animais/{animal_id}/ficha")
def obter_ficha_animal(animal_id: int, fazenda_id: int,
                       usuario: Usuario = Depends(obter_usuario_atual),
                       db: Session = Depends(get_db)):
    from sqlalchemy import func
    validar_acesso_leite(usuario, fazenda_id, db)
    animal = db.query(AnimalLeite).filter(
        AnimalLeite.id == animal_id, AnimalLeite.fazenda_id == fazenda_id
    ).first()
    if not animal:
        raise HTTPException(status_code=404, detail="Animal não encontrado nesta propriedade.")
    ficha = db.query(FichaAnimalLeite).filter(
        FichaAnimalLeite.animal_id == animal_id,
        FichaAnimalLeite.fazenda_id == fazenda_id
    ).first()
    lote_atual = db.query(AnimalLoteEvento, LoteRebanho).join(
        LoteRebanho, LoteRebanho.id == AnimalLoteEvento.lote_id
    ).filter(AnimalLoteEvento.animal_id == animal_id,
             AnimalLoteEvento.fazenda_id == fazenda_id,
             AnimalLoteEvento.data_saida.is_(None)).first()
    litros_total = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id == fazenda_id,
        ProducaoLeite.animal_id == animal_id
    ).scalar()
    litros_hoje = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id == fazenda_id,
        ProducaoLeite.animal_id == animal_id,
        ProducaoLeite.data_producao == data_atual_brasilia()
    ).scalar()
    nascimento = animal.data_nascimento
    idade_dias = (data_atual_brasilia() - nascimento).days if nascimento else None
    return {
        "animal": {
            "id": animal.id, "numero": animal.numero, "apelido": animal.apelido,
            "data_nascimento": nascimento.isoformat() if nascimento else None,
            "idade_dias": idade_dias, "situacao": animal.situacao, "ativo": bool(animal.ativo)
        },
        "ficha": {
            "sexo": ficha.sexo if ficha else None,
            "raca": ficha.raca if ficha else None,
            "identificador_externo": ficha.identificador_externo if ficha else None,
            "tipo_identificador": ficha.tipo_identificador if ficha else None,
            "origem": ficha.origem if ficha else None,
            "data_entrada": ficha.data_entrada.isoformat() if ficha and ficha.data_entrada else None,
            "nome_pai": ficha.nome_pai if ficha else None,
            "nome_mae": ficha.nome_mae if ficha else None,
            "peso_kg": ficha.peso_kg if ficha else None,
            "observacoes": ficha.observacoes if ficha else None,
            "completa": bool(ficha and ficha.sexo and ficha.raca)
        },
        "lote_atual": lote_atual[1].nome if lote_atual else None,
        "producao": {"litros_hoje": float(litros_hoje or 0),
                     "litros_acumulados_registrados": float(litros_total or 0)}
    }


@app.get("/api/pecuaria/leite/cadastro/completude")
def resumo_completude_cadastral(fazenda_id: int,
                                usuario: Usuario = Depends(obter_usuario_atual),
                                db: Session = Depends(get_db)):
    """Resume a completude das fichas sem alterar dados nem o esquema do banco."""
    validar_acesso_leite(usuario, fazenda_id, db)
    animais = db.query(AnimalLeite).filter(
        AnimalLeite.fazenda_id == fazenda_id,
        AnimalLeite.ativo == 1
    ).order_by(AnimalLeite.numero.asc()).all()
    fichas = db.query(FichaAnimalLeite).filter(
        FichaAnimalLeite.fazenda_id == fazenda_id
    ).all()
    por_animal = {f.animal_id: f for f in fichas}
    campos = (
        ("data_nascimento", "Data de nascimento"),
        ("sexo", "Sexo"),
        ("raca", "Raça"),
        ("identificador_externo", "Identificação externa"),
        ("origem", "Origem"),
    )
    pendentes = []
    completos = 0
    for animal in animais:
        ficha = por_animal.get(animal.id)
        faltantes = []
        if not animal.data_nascimento:
            faltantes.append("Data de nascimento")
        for atributo, rotulo in campos[1:]:
            if not ficha or not getattr(ficha, atributo, None):
                faltantes.append(rotulo)
        if faltantes:
            pendentes.append({
                "animal_id": animal.id,
                "numero": animal.numero,
                "apelido": animal.apelido,
                "faltantes": faltantes,
            })
        else:
            completos += 1
    total = len(animais)
    return {
        "fazenda_id": fazenda_id,
        "total_animais": total,
        "fichas_completas": completos,
        "fichas_pendentes": len(pendentes),
        "percentual_completo": round((completos / total) * 100, 1) if total else 0.0,
        "criterios": [rotulo for _, rotulo in campos],
        "pendencias": pendentes,
    }


@app.post("/api/pecuaria/leite/animais/{animal_id}/ficha")
def salvar_ficha_animal(animal_id: int, dados: FichaAnimalDados, fazenda_id: int,
                        usuario: Usuario = Depends(obter_usuario_atual),
                        db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    animal = db.query(AnimalLeite).filter(
        AnimalLeite.id == animal_id, AnimalLeite.fazenda_id == fazenda_id,
        AnimalLeite.ativo == 1
    ).first()
    if not animal:
        raise HTTPException(status_code=404, detail="Animal não encontrado nesta propriedade.")
    situacoes = {"em_lactacao", "seca_apartada", "novilha", "bezerra", "outro"}
    if dados.situacao not in situacoes:
        raise HTTPException(status_code=400, detail="Situação produtiva inválida.")
    nascimento = _parse_data_opcional(dados.data_nascimento, "data de nascimento")
    entrada = _parse_data_opcional(dados.data_entrada, "data de entrada")
    if nascimento and nascimento > data_atual_brasilia():
        raise HTTPException(status_code=400, detail="Nascimento não pode estar no futuro.")
    if entrada and entrada > data_atual_brasilia():
        raise HTTPException(status_code=400, detail="Data de entrada não pode estar no futuro.")
    if dados.peso_kg is not None and not (0 < dados.peso_kg <= 2000):
        raise HTTPException(status_code=400, detail="Informe um peso válido em kg.")
    if dados.sexo and dados.sexo not in {"femea", "macho", "nao_informado"}:
        raise HTTPException(status_code=400, detail="Sexo inválido.")
    if dados.origem and dados.origem not in {"nascimento", "compra", "transferencia", "outro"}:
        raise HTTPException(status_code=400, detail="Origem inválida.")
    if dados.tipo_identificador and dados.tipo_identificador not in {"brinco", "eletronico", "tatuagem", "outro"}:
        raise HTTPException(status_code=400, detail="Tipo de identificador inválido.")
    animal.apelido = (dados.apelido or "").strip() or None
    animal.data_nascimento = nascimento
    if animal.situacao != dados.situacao:
        db.add(SituacaoAnimalEvento(
            fazenda_id=fazenda_id, animal_id=animal_id,
            situacao_anterior=animal.situacao, situacao_nova=dados.situacao,
            data_inicio=data_atual_brasilia(), motivo="Atualização pela ficha cadastral",
            registrado_por=usuario.id
        ))
        animal.situacao = dados.situacao
    ficha = db.query(FichaAnimalLeite).filter(
        FichaAnimalLeite.animal_id == animal_id,
        FichaAnimalLeite.fazenda_id == fazenda_id
    ).first()
    if not ficha:
        ficha = FichaAnimalLeite(fazenda_id=fazenda_id, animal_id=animal_id)
        db.add(ficha)
    for campo in ("sexo", "raca", "identificador_externo", "tipo_identificador",
                  "origem", "nome_pai", "nome_mae", "observacoes"):
        valor = getattr(dados, campo)
        setattr(ficha, campo, (valor or "").strip() or None)
    ficha.data_entrada = entrada
    ficha.peso_kg = dados.peso_kg
    registrar_auditoria(db, usuario.id, "ficha_animal_atualizada", "animal_leite",
                        animal_id, fazenda_id, "Ficha zootécnica atualizada.")
    db.commit()
    return {"ok": True, "mensagem": "Ficha do animal salva e conectada ao rebanho."}


# ============================================================
# FINANCEIRO LEITEIRO — RECEITAS E DESPESAS
# ============================================================

@app.get("/api/financeiro/leite/movimentacoes")
def listar_movimentacoes_financeiras(fazenda_id: int, inicio: Optional[str] = None,
                                     fim: Optional[str] = None,
                                     usuario: Usuario = Depends(obter_usuario_atual),
                                     db: Session = Depends(get_db)):
    from datetime import date
    validar_acesso_leite(usuario, fazenda_id, db)
    query = db.query(MovimentacaoFinanceiraLeite).filter(
        MovimentacaoFinanceiraLeite.fazenda_id == fazenda_id)
    try:
        data_inicio = date.fromisoformat(inicio) if inicio else None
        data_fim = date.fromisoformat(fim) if fim else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Período informado inválido.")

    if data_inicio and data_fim:
        if data_fim < data_inicio:
            raise HTTPException(status_code=400, detail="A data final não pode ser anterior à data inicial.")
        if (data_fim - data_inicio).days > 731:
            raise HTTPException(status_code=400, detail="O período máximo para consulta é de 731 dias.")

    if data_inicio:
        query = query.filter(MovimentacaoFinanceiraLeite.data_movimento >= data_inicio)
    if data_fim:
        query = query.filter(MovimentacaoFinanceiraLeite.data_movimento <= data_fim)

    registros = query.order_by(MovimentacaoFinanceiraLeite.data_movimento.desc(),
                               MovimentacaoFinanceiraLeite.id.desc()).limit(500).all()
    return {"movimentacoes": [{
        "id": x.id, "tipo": x.tipo, "categoria": x.categoria,
        "descricao": x.descricao, "valor": x.valor,
        "data_movimento": x.data_movimento.isoformat(), "status": x.status,
        "contraparte": x.contraparte
    } for x in registros]}


@app.post("/api/financeiro/leite/movimentacoes")
def criar_movimentacao_financeira(dados: MovimentacaoFinanceiraDados,
                                  fazenda_id: int,
                                  usuario: Usuario = Depends(obter_usuario_atual),
                                  db: Session = Depends(get_db)):
    from datetime import date
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    tipo = dados.tipo.strip().lower()
    status = dados.status.strip().lower()
    categoria, descricao = dados.categoria.strip(), dados.descricao.strip()
    if tipo not in {"receita", "despesa"}:
        raise HTTPException(status_code=400, detail="Tipo deve ser receita ou despesa.")
    if status not in {"realizado", "previsto", "pendente"}:
        raise HTTPException(status_code=400, detail="Status financeiro inválido.")
    if not categoria or len(categoria) > 80 or not descricao or len(descricao) > 240:
        raise HTTPException(status_code=400, detail="Informe categoria e descrição válidas.")
    if not (0 < dados.valor <= 1000000000):
        raise HTTPException(status_code=400, detail="Informe um valor positivo válido.")
    try:
        data_movimento = date.fromisoformat(dados.data_movimento)
    except ValueError:
        raise HTTPException(status_code=400, detail="Data do lançamento inválida.")
    item = MovimentacaoFinanceiraLeite(
        fazenda_id=fazenda_id, tipo=tipo, categoria=categoria,
        descricao=descricao, valor=round(dados.valor, 2),
        data_movimento=data_movimento, status=status,
        contraparte=(dados.contraparte or "").strip() or None,
        registrado_por=usuario.id
    )
    db.add(item)
    db.flush()
    registrar_auditoria(db, usuario.id, "movimentacao_financeira_criada",
                        "movimentacao_financeira_leite", item.id, fazenda_id,
                        f"{tipo}: {descricao}; valor: {item.valor:.2f}")
    db.commit()
    return {"ok": True, "id": item.id, "mensagem": "Lançamento financeiro registrado."}


@app.put("/api/financeiro/leite/movimentacoes/{movimentacao_id}")
def atualizar_movimentacao_financeira(movimentacao_id: int, dados: MovimentacaoFinanceiraDados,
                                      fazenda_id: int,
                                      usuario: Usuario = Depends(obter_usuario_atual),
                                      db: Session = Depends(get_db)):
    from datetime import date
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    item = db.query(MovimentacaoFinanceiraLeite).filter(
        MovimentacaoFinanceiraLeite.id == movimentacao_id,
        MovimentacaoFinanceiraLeite.fazenda_id == fazenda_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado nesta propriedade.")
    tipo, status = dados.tipo.strip().lower(), dados.status.strip().lower()
    categoria, descricao = dados.categoria.strip(), dados.descricao.strip()
    if tipo not in {"receita", "despesa"}:
        raise HTTPException(status_code=400, detail="Tipo deve ser receita ou despesa.")
    if status not in {"realizado", "previsto", "pendente"}:
        raise HTTPException(status_code=400, detail="Status financeiro inválido.")
    if not categoria or len(categoria) > 80 or not descricao or len(descricao) > 240:
        raise HTTPException(status_code=400, detail="Informe categoria e descrição válidas.")
    if not (0 < dados.valor <= 1000000000):
        raise HTTPException(status_code=400, detail="Informe um valor positivo válido.")
    try:
        data_movimento = date.fromisoformat(dados.data_movimento)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Data do lançamento inválida.")
    item.tipo, item.status = tipo, status
    item.categoria, item.descricao = categoria, descricao
    item.valor, item.data_movimento = round(dados.valor, 2), data_movimento
    item.contraparte = (dados.contraparte or "").strip() or None
    registrar_auditoria(db, usuario.id, "movimentacao_financeira_atualizada",
        "movimentacao_financeira_leite", item.id, fazenda_id,
        f"{tipo}: {descricao}; valor: {item.valor:.2f}; status: {status}")
    db.commit()
    return {"ok": True, "id": item.id, "mensagem": "Lançamento financeiro atualizado."}


@app.delete("/api/financeiro/leite/movimentacoes/{movimentacao_id}")
def excluir_movimentacao_financeira(movimentacao_id: int, fazenda_id: int,
                                    usuario: Usuario = Depends(obter_usuario_atual),
                                    db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    item = db.query(MovimentacaoFinanceiraLeite).filter(
        MovimentacaoFinanceiraLeite.id == movimentacao_id,
        MovimentacaoFinanceiraLeite.fazenda_id == fazenda_id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado nesta propriedade.")
    registrar_auditoria(db, usuario.id, "movimentacao_financeira_excluida",
        "movimentacao_financeira_leite", item.id, fazenda_id,
        f"{item.tipo}: {item.descricao}; valor: {item.valor:.2f}; status: {item.status}")
    db.delete(item)
    db.commit()
    return {"ok": True, "mensagem": "Lançamento financeiro excluído."}


@app.get("/api/financeiro/leite/analise")
def analise_financeira_leite(fazenda_id: int, inicio: Optional[str] = None,
                             fim: Optional[str] = None,
                             usuario: Usuario = Depends(obter_usuario_atual),
                             db: Session = Depends(get_db)):
    from datetime import date
    from sqlalchemy import func
    validar_acesso_leite(usuario, fazenda_id, db)
    hoje = data_atual_brasilia()
    try:
        data_inicio = date.fromisoformat(inicio) if inicio else hoje.replace(day=1)
        data_fim = date.fromisoformat(fim) if fim else hoje
    except ValueError:
        raise HTTPException(status_code=400, detail="Período informado inválido.")
    if data_inicio > data_fim or (data_fim - data_inicio).days > 731:
        raise HTTPException(status_code=400, detail="Informe um período válido de até 2 anos.")
    base = db.query(MovimentacaoFinanceiraLeite).filter(
        MovimentacaoFinanceiraLeite.fazenda_id == fazenda_id,
        MovimentacaoFinanceiraLeite.data_movimento >= data_inicio,
        MovimentacaoFinanceiraLeite.data_movimento <= data_fim)
    totais = {}
    for status in ("realizado", "previsto", "pendente"):
        for tipo in ("receita", "despesa"):
            valor = base.filter(
                MovimentacaoFinanceiraLeite.status == status,
                MovimentacaoFinanceiraLeite.tipo == tipo).with_entities(
                func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor), 0)).scalar() or 0
            totais[f"{tipo}_{status}"] = float(valor)
    categorias = db.query(
        MovimentacaoFinanceiraLeite.tipo,
        MovimentacaoFinanceiraLeite.categoria,
        func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor), 0)
    ).filter(
        MovimentacaoFinanceiraLeite.fazenda_id == fazenda_id,
        MovimentacaoFinanceiraLeite.data_movimento >= data_inicio,
        MovimentacaoFinanceiraLeite.data_movimento <= data_fim,
        MovimentacaoFinanceiraLeite.status == "realizado"
    ).group_by(MovimentacaoFinanceiraLeite.tipo,
               MovimentacaoFinanceiraLeite.categoria).all()
    registros = base.filter(
        MovimentacaoFinanceiraLeite.status == "realizado"
    ).all()
    serie = {}
    for item in registros:
        mes = item.data_movimento.strftime("%Y-%m")
        serie.setdefault(mes, {"mes": mes, "receitas": 0.0, "despesas": 0.0})
        serie[mes]["receitas" if item.tipo == "receita" else "despesas"] += float(item.valor or 0)
    return {
        "inicio": data_inicio.isoformat(), "fim": data_fim.isoformat(),
        **totais,
        "saldo_realizado": totais["receita_realizado"] - totais["despesa_realizado"],
        "saldo_previsto": (totais["receita_previsto"] + totais["receita_pendente"]) - (totais["despesa_previsto"] + totais["despesa_pendente"]),
        "total_pendente": totais["receita_pendente"] + totais["despesa_pendente"],
        "categorias": [{"tipo": t, "categoria": c, "valor": float(v)} for t, c, v in categorias],
        "serie_mensal": [serie[k] for k in sorted(serie)]
    }


@app.get("/api/financeiro/leite/resumo")
def resumo_financeiro_leite(fazenda_id: int, inicio: Optional[str] = None,
                            fim: Optional[str] = None,
                            usuario: Usuario = Depends(obter_usuario_atual),
                            db: Session = Depends(get_db)):
    from datetime import date
    from sqlalchemy import func
    validar_acesso_leite(usuario, fazenda_id, db)
    hoje = data_atual_brasilia()
    data_inicio = date.fromisoformat(inicio) if inicio else hoje.replace(day=1)
    data_fim = date.fromisoformat(fim) if fim else hoje
    if data_inicio > data_fim or (data_fim - data_inicio).days > 731:
        raise HTTPException(status_code=400, detail="Informe um período válido de até 2 anos.")
    base = db.query(MovimentacaoFinanceiraLeite).filter(
        MovimentacaoFinanceiraLeite.fazenda_id == fazenda_id,
        MovimentacaoFinanceiraLeite.data_movimento >= data_inicio,
        MovimentacaoFinanceiraLeite.data_movimento <= data_fim,
        MovimentacaoFinanceiraLeite.status == "realizado")
    receita = base.filter(MovimentacaoFinanceiraLeite.tipo == "receita").with_entities(
        func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor), 0)).scalar() or 0
    despesa = base.filter(MovimentacaoFinanceiraLeite.tipo == "despesa").with_entities(
        func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor), 0)).scalar() or 0
    return {"inicio": data_inicio.isoformat(), "fim": data_fim.isoformat(),
            "receitas_realizadas": float(receita), "despesas_realizadas": float(despesa),
            "saldo_realizado": float(receita - despesa),
            "observacao": "O resumo considera somente lançamentos com status realizado."}


# ============================================================
# HISTÓRICO ZOOTÉCNICO — NUTRIÇÃO, SANIDADE E REPRODUÇÃO
# ============================================================

@app.get("/api/pecuaria/leite/eventos")
def listar_eventos_zootecnicos(fazenda_id: int, categoria: Optional[str] = None,
                               animal_id: Optional[int] = None,
                               usuario: Usuario = Depends(obter_usuario_atual),
                               db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db)
    query = db.query(EventoZootecnicoLeite).filter(
        EventoZootecnicoLeite.fazenda_id == fazenda_id)
    if categoria:
        query = query.filter(EventoZootecnicoLeite.categoria == categoria)
    if animal_id:
        query = query.filter(EventoZootecnicoLeite.animal_id == animal_id)
    registros = query.order_by(EventoZootecnicoLeite.data_evento.desc(),
                               EventoZootecnicoLeite.id.desc()).limit(300).all()
    return {"eventos": [{
        "id": x.id, "animal_id": x.animal_id, "categoria": x.categoria,
        "evento": x.evento, "descricao": x.descricao, "produto": x.produto,
        "quantidade": x.quantidade, "unidade": x.unidade,
        "data_evento": x.data_evento.isoformat(),
        "carencia_ate": x.carencia_ate.isoformat() if x.carencia_ate else None
    } for x in registros]}


@app.post("/api/pecuaria/leite/eventos")
def criar_evento_zootecnico(dados: EventoZootecnicoDados, fazenda_id: int,
                            usuario: Usuario = Depends(obter_usuario_atual),
                            db: Session = Depends(get_db)):
    from datetime import date
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    categoria = dados.categoria.strip().lower()
    if categoria not in {"nutricao", "sanidade", "reproducao", "manejo"}:
        raise HTTPException(status_code=400, detail="Categoria de evento inválida.")
    evento = dados.evento.strip()
    if not evento or len(evento) > 100:
        raise HTTPException(status_code=400, detail="Informe o tipo de evento.")
    try:
        data_evento = date.fromisoformat(dados.data_evento)
        carencia = date.fromisoformat(dados.carencia_ate) if dados.carencia_ate else None
    except ValueError:
        raise HTTPException(status_code=400, detail="Data do evento ou carência inválida.")
    if carencia and carencia < data_evento:
        raise HTTPException(status_code=400, detail="A carência não pode terminar antes do evento.")
    if dados.quantidade is not None and dados.quantidade < 0:
        raise HTTPException(status_code=400, detail="Quantidade não pode ser negativa.")
    if dados.animal_id is not None:
        animal = db.query(AnimalLeite).filter(
            AnimalLeite.id == dados.animal_id,
            AnimalLeite.fazenda_id == fazenda_id,
            AnimalLeite.ativo == 1).first()
        if not animal:
            raise HTTPException(status_code=404, detail="Animal não encontrado nesta propriedade.")
    item = EventoZootecnicoLeite(
        fazenda_id=fazenda_id, animal_id=dados.animal_id,
        categoria=categoria, evento=evento,
        descricao=(dados.descricao or "").strip() or None,
        produto=(dados.produto or "").strip() or None,
        quantidade=dados.quantidade,
        unidade=(dados.unidade or "").strip() or None,
        data_evento=data_evento, carencia_ate=carencia,
        registrado_por=usuario.id)
    db.add(item)
    db.flush()
    registrar_auditoria(db, usuario.id, "evento_zootecnico_criado",
                        "evento_zootecnico_leite", item.id, fazenda_id,
                        f"{categoria}: {evento}")
    db.commit()
    return {"ok": True, "id": item.id, "mensagem": "Evento zootécnico registrado."}


@app.get("/api/pecuaria/leite/inteligencia")
def inteligencia_leite(fazenda_id: int,
                       usuario: Usuario = Depends(obter_usuario_atual),
                       db: Session = Depends(get_db)):
    from sqlalchemy import func
    validar_acesso_leite(usuario, fazenda_id, db)
    hoje = data_atual_brasilia()
    inicio_atual = hoje - timedelta(days=6)
    inicio_anterior = hoje - timedelta(days=13)
    fim_anterior = hoje - timedelta(days=7)
    atual = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id == fazenda_id,
        ProducaoLeite.data_producao >= inicio_atual,
        ProducaoLeite.data_producao <= hoje).scalar() or 0
    anterior = db.query(func.coalesce(func.sum(ProducaoLeite.litros), 0)).filter(
        ProducaoLeite.fazenda_id == fazenda_id,
        ProducaoLeite.data_producao >= inicio_anterior,
        ProducaoLeite.data_producao <= fim_anterior).scalar() or 0
    eventos_carencia = db.query(EventoZootecnicoLeite).filter(
        EventoZootecnicoLeite.fazenda_id == fazenda_id,
        EventoZootecnicoLeite.categoria == "sanidade",
        EventoZootecnicoLeite.carencia_ate >= hoje).order_by(
            EventoZootecnicoLeite.carencia_ate.asc()).all()
    alertas = []
    if anterior > 0:
        variacao = (float(atual) - float(anterior)) / float(anterior) * 100
        if variacao <= -10:
            alertas.append({"tipo": "producao", "nivel": "atencao",
                "titulo": "Redução na produção semanal",
                "mensagem": f"A produção registrada nos últimos 7 dias caiu {abs(variacao):.1f}% em relação aos 7 dias anteriores.",
                "base": "Comparação dos litros registrados nos dois períodos; não identifica a causa."})
        elif variacao >= 10:
            alertas.append({"tipo": "producao", "nivel": "informativo",
                "titulo": "Aumento na produção semanal",
                "mensagem": f"A produção registrada aumentou {variacao:.1f}% em relação aos 7 dias anteriores.",
                "base": "Comparação dos litros registrados nos dois períodos; não atribui causalidade."})
    else:
        alertas.append({"tipo": "dados", "nivel": "informativo",
            "titulo": "Histórico insuficiente para comparação",
            "mensagem": "Registre a produção por mais dias para habilitar comparações semanais.",
            "base": "Não há volume anterior registrado para comparação."})
    for e in eventos_carencia:
        animal = db.query(AnimalLeite).filter(
            AnimalLeite.id == e.animal_id,
            AnimalLeite.fazenda_id == fazenda_id).first() if e.animal_id else None
        alertas.append({"tipo": "carencia", "nivel": "atencao",
            "titulo": "Período de carência registrado",
            "mensagem": f"{e.evento}: carência até {e.carencia_ate.isoformat()}.",
            "animal": f"Nº {animal.numero}" if animal else "Rebanho",
            "base": "Data informada no registro sanitário. Confirmar orientação do médico-veterinário e rótulo do produto antes de liberar leite."})
    return {"fazenda_id": fazenda_id,
            "periodo_atual": {"inicio": inicio_atual.isoformat(), "fim": hoje.isoformat(), "litros": float(atual)},
            "periodo_anterior": {"inicio": inicio_anterior.isoformat(), "fim": fim_anterior.isoformat(), "litros": float(anterior)},
            "alertas": alertas,
            "observacao": "Indicadores descritivos baseados nos registros da propriedade; não são diagnóstico nem previsão."}


# ============================================================
# APIs DE DADOS
# O frontend passa a consultar uma única fonte de dados.
# ============================================================

@app.get("/api/culturas")
def api_culturas():
    return json_response_from_static("data/culturas.json")


@app.get("/api/plantas-daninhas")
def api_plantas_daninhas():
    return json_response_from_static("data/plantas_daninhas.json")


@app.get("/api/insumos-agricolas")
def api_insumos_agricolas():
    return json_response_from_static("data/insumos_agricolas.json")


@app.get("/api/alvos/doencas")
def api_alvos_doencas():
    return json_response_from_static("data/alvos_doencas.json")


@app.get("/api/alvos/pragas")
def api_alvos_pragas():
    return json_response_from_static("data/alvos_pragas.json")


@app.get("/api/compatibilidade/culturas")
def api_compatibilidade_culturas():
    return json_response_from_static("data/compat_culturas.json")


@app.get("/api/referencia/hrac")
def api_hrac():
    return json_response_from_static("data/hrac.json")


@app.get("/api/referencia/frac")
def api_frac():
    return json_response_from_static("data/frac.json")


@app.get("/api/referencia/irac")
def api_irac():
    return json_response_from_static("data/irac.json")


# ============================================================
# STATUS
# ============================================================

@app.get("/status")
def status(db: Session = Depends(get_db)):
    """Health check real: confirma conectividade com o banco."""
    from sqlalchemy import text

    try:
        db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "app": "ZyTerra",
                "database": False,
            },
        )

    return {
        "ok": True,
        "app": "ZyTerra online",
        "database": True,
    }


# ============================================================
# IA PECUÁRIA
# Temporária: lógica educativa existente.
# A integração de IA conversacional será feita depois.
# ============================================================

@app.post("/api/ia/pecuaria")
def ia_pecuaria(
    data: PerguntaIA,
    usuario: Usuario = Depends(obter_usuario_atual),
    db: Session = Depends(get_db),
):
    # A orientação educativa também exige uma conta vinculada a uma propriedade ativa.
    vinculo_ativo = db.query(VinculoFazenda).filter(
        VinculoFazenda.usuario_id == usuario.id,
        VinculoFazenda.ativo == 1,
    ).first()
    if not vinculo_ativo:
        raise HTTPException(
            status_code=403,
            detail="Seu usuário não possui vínculo ativo com uma propriedade."
        )

    pergunta = normalizar(data.pergunta)

    categoria = "Orientação Geral"

    if (
        "calor" in pergunta
        or "estresse termico" in pergunta
    ):
        categoria = "Manejo / Ambiente"

        resposta_md = """
### Estresse térmico em bovinos

O estresse por calor pode prejudicar o desempenho do rebanho.

Pode causar:

- Redução do consumo alimentar
- Queda no ganho de peso
- Diminuição da produção de leite
- Alterações reprodutivas

**Boas práticas:**

- Sombreamento adequado
- Água limpa e fresca em abundância
- Manejo nos horários mais frescos do dia
"""

    elif any(
        p in pergunta
        for p in [
            "aliment",
            "racao",
            "nutri",
            "pasto",
            "pastagem",
            "suplement",
            "mineral",
        ]
    ):
        categoria = "Nutrição"

        resposta_md = """
### Nutrição na pecuária

Problemas nutricionais podem afetar diretamente o desempenho produtivo.

**Principais fatores:**

- Pastagens de baixa qualidade
- Suplementação inadequada
- Deficiência mineral

Uma dieta equilibrada contribui para o desempenho do rebanho.
"""

    elif any(
        p in pergunta
        for p in [
            "doenca",
            "verme",
            "vermin",
            "parasita",
            "febre",
            "diarreia",
        ]
    ):
        categoria = "Sanidade"

        resposta_md = """
### Sanidade animal

Problemas sanitários podem reduzir o desempenho e aumentar perdas produtivas.

**Medidas importantes:**

- Vermifugação estratégica
- Vacinação conforme calendário
- Monitoramento clínico do rebanho
"""

    elif any(
        p in pergunta
        for p in [
            "peso",
            "ganho",
            "perda",
            "queda",
            "emagrec",
            "engorda",
            "desempenho",
        ]
    ):
        categoria = "Desempenho Produtivo"

        resposta_md = """
### Desempenho produtivo do rebanho

Alterações no ganho ou perda de peso podem estar relacionadas a:

- Nutrição inadequada
- Parasitismo
- Doenças
- Estresse térmico
- Falhas de manejo

A avaliação integrada é importante para identificar a causa.
"""

    else:
        resposta_md = """
### Avaliação geral na pecuária

Problemas produtivos raramente possuem uma única causa.

Recomenda-se avaliar de forma integrada:

- Nutrição
- Sanidade
- Manejo
- Ambiente

Quando necessário, procure um profissional habilitado.
"""

    resposta_md += (
        "\n\n"
        "*As informações são educativas e não substituem "
        "a avaliação de um profissional habilitado.*"
    )

    return {
        "categoria": categoria,
        "resposta": resposta_md,
    }



# ============================================================
# INTELIGÊNCIA DE MERCADO — HISTÓRICO PRÓPRIO DA FAZENDA
# ============================================================

@app.get("/api/pecuaria/leite/precos-recebidos")
def listar_precos_leite_recebidos(fazenda_id: int,
                                  usuario: Usuario = Depends(obter_usuario_atual),
                                  db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db)
    registros = db.query(PrecoLeiteRecebido).filter(
        PrecoLeiteRecebido.fazenda_id == fazenda_id
    ).order_by(PrecoLeiteRecebido.competencia.desc(),
               PrecoLeiteRecebido.id.desc()).limit(36).all()
    return {"registros": [{
        "id": x.id,
        "competencia": x.competencia.strftime("%Y-%m"),
        "preco_litro": float(x.preco_litro),
        "comprador": x.comprador,
        "volume_litros": float(x.volume_litros) if x.volume_litros is not None else None,
        "observacao": x.observacao,
        "criado_em": x.criado_em.isoformat() if x.criado_em else None
    } for x in registros]}


@app.post("/api/pecuaria/leite/precos-recebidos")
def registrar_preco_leite_recebido(dados: PrecoLeiteRecebidoDados,
                                   fazenda_id: int,
                                   usuario: Usuario = Depends(obter_usuario_atual),
                                   db: Session = Depends(get_db)):
    from datetime import date
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    try:
        partes = dados.competencia.split("-")
        if len(partes) != 2:
            raise ValueError()
        competencia = date(int(partes[0]), int(partes[1]), 1)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Informe a competência no formato AAAA-MM.")
    if not 0.01 <= dados.preco_litro <= 1000:
        raise HTTPException(status_code=400, detail="Informe um preço por litro entre R$ 0,01 e R$ 1.000,00.")
    if dados.volume_litros is not None and not 0 < dados.volume_litros <= 100000000:
        raise HTTPException(status_code=400, detail="Informe um volume válido em litros.")
    comprador = (dados.comprador or "").strip() or None
    observacao = (dados.observacao or "").strip() or None
    if comprador and len(comprador) > 160:
        raise HTTPException(status_code=400, detail="O nome do comprador deve ter até 160 caracteres.")
    if observacao and len(observacao) > 1000:
        raise HTTPException(status_code=400, detail="A observação deve ter até 1.000 caracteres.")
    item = PrecoLeiteRecebido(
        fazenda_id=fazenda_id,
        competencia=competencia,
        preco_litro=float(dados.preco_litro),
        comprador=comprador,
        volume_litros=float(dados.volume_litros) if dados.volume_litros is not None else None,
        observacao=observacao,
        registrado_por=usuario.id
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"mensagem": "Preço recebido registrado no histórico da fazenda.",
            "id": item.id, "competencia": item.competencia.strftime("%Y-%m"),
            "preco_litro": float(item.preco_litro)}


# ============================================================
# FALLBACK
# Deve ficar por último.
# ============================================================

@app.get("/{path:path}")
def fallback(path: str):
    res = file_response(path)

    if res:
        return res

    return HTMLResponse(
        "<h3>404 - Página não encontrada</h3>",
        status_code=404,
    )
