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
from sqlalchemy import text
from sqlalchemy.orm import Session

from database.database import Base, engine, get_db
from database.models import (
    Usuario, Fazenda, VinculoFazenda, AdministradorPlataforma,
    AcessoSuporte, RegistroAuditoria, AnimalLeite, ProducaoLeite,
    LoteRebanho, AnimalLoteEvento, SituacaoAnimalEvento, FichaAnimalLeite,
    MovimentacaoFinanceiraLeite,
    EventoZootecnicoLeite, PrecoLeiteRecebido, OcorrenciaCampo,
)

# Registra modelos adicionais antes de Base.metadata.create_all.
from database.models_rural import Piquete, AtivoRural, ContratoRural, TurnoEquipe
from database.models_rural_extended import (
    ItemEstoqueRural, MovimentoEstoqueRural, CotacaoComparativa,
    ReferenciaReposicao, ProtocoloSanitario, AnexoOcorrenciaCampo, TurnoEquipeVinculado,
    LancamentoBancoHoras, ImportacaoDadosTeste,
)



# ============================================================
# APP
# ============================================================

APP_VERSION = "2.1.0"
app = FastAPI(title="ZyTerra", version=APP_VERSION)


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




# ============================================================
# CENTRAL DE IMPORTAÇÃO INTELIGENTE — arquivos e pré-validação
# ============================================================
import csv
import io
import re
import uuid
from datetime import date
from fastapi import UploadFile, File, Form

def _normalizar_cabecalho(valor):
    texto = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", texto).strip("_")

def _extrair_arquivo_importacao(nome, conteudo):
    ext = Path(nome).suffix.lower()
    if len(conteudo) > 12 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Arquivo acima do limite de 12 MB.")
    if ext == ".csv":
        texto = conteudo.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(texto[:4096], delimiters=",;\\t")
        except csv.Error:
            dialect = csv.excel
        linhas = list(csv.DictReader(io.StringIO(texto), dialect=dialect))
        return texto[:100000], linhas
    if ext in (".xlsx", ".xlsm"):
        import pandas as pd
        quadro = pd.read_excel(io.BytesIO(conteudo), dtype=object).fillna("")
        linhas = quadro.to_dict(orient="records")
        return quadro.to_string(index=False)[:100000], linhas
    if ext == ".docx":
        from docx import Document
        doc = Document(io.BytesIO(conteudo))
        partes = [p.text for p in doc.paragraphs if p.text.strip()]
        linhas = []
        for tabela in doc.tables:
            if len(tabela.rows) > 1:
                cab = [c.text.strip() for c in tabela.rows[0].cells]
                for row in tabela.rows[1:]:
                    linhas.append({cab[i]: row.cells[i].text.strip() for i in range(min(len(cab), len(row.cells)))})
        return "\\n".join(partes + [" | ".join(map(str, x.values())) for x in linhas])[:100000], linhas
    if ext == ".pdf":
        from pypdf import PdfReader
        pdf = PdfReader(io.BytesIO(conteudo))
        texto = "\\n".join(p.extract_text() or "" for p in pdf.pages)
        if not texto.strip():
            raise HTTPException(status_code=422, detail="Não foi possível extrair texto deste PDF. O arquivo pode ser uma digitalização/imagem; envie uma versão pesquisável.")
        linhas = []
        # PDFs com tabelas: preserva cabeçalhos e cada linha como registro importável.
        try:
            import pdfplumber
            with pdfplumber.open(io.BytesIO(conteudo)) as documento:
                for pagina in documento.pages:
                    for tabela in (pagina.extract_tables() or []):
                        tabela = [linha for linha in tabela if linha and any(str(c or "").strip() for c in linha)]
                        if len(tabela) < 2:
                            continue
                        cabecalhos = []
                        for i, valor in enumerate(tabela[0]):
                            nome_coluna = str(valor or "").strip() or f"coluna_{i+1}"
                            cabecalhos.append(nome_coluna)
                        for valores in tabela[1:]:
                            registro = {cabecalhos[i]: str(valores[i] or "").strip()
                                        for i in range(min(len(cabecalhos), len(valores)))}
                            if any(registro.values()):
                                linhas.append(registro)
        except Exception:
            # A extração de texto continua disponível; não mascara o conteúdo do PDF.
            linhas = []
        # Fallback para relatórios textuais com campos "Rótulo: valor".
        if not linhas:
            campos = {}
            for linha in texto.splitlines():
                partes = re.split(r"\\s*[:：]\\s*", linha.strip(), maxsplit=1)
                if len(partes) == 2 and partes[0] and partes[1]:
                    campos[partes[0]] = partes[1]
            if len(campos) >= 2:
                linhas = [campos]
        return texto[:100000], linhas
    if ext == ".txt":
        texto = conteudo.decode("utf-8-sig", errors="replace")
        return texto[:100000], []
    raise HTTPException(status_code=415, detail="Formato não suportado. Envie PDF, DOCX, XLSX, CSV ou TXT.")

def _classificar_linha_importacao(linha):
    """Classifica cada linha por assinatura de campos; evita classificar o PDF inteiro por palavras genéricas."""
    chaves = {_normalizar_cabecalho(k) for k in linha.keys()}
    assinaturas = {
        "financeiro": {"tipo", "valor", "valor_mensal", "valor_condicao", "data", "data_movimento", "categoria", "historico", "descricao"},
        "estoque": {"item", "produto", "quantidade", "saldo", "saldo_atual", "unidade", "estoque_minimo", "status"},
        "pastagens": {"piquete", "nome", "area", "area_ha", "forrageira", "capim", "condicao", "status_lotacao"},
        "equipamentos": {"equipamento", "especificacao", "horimetro", "patrimonio", "status_atual", "codigo"},
        "contratos": {"contraparte", "fornecedor", "fornecedor_parceiro", "objeto_do_contrato", "valor_condicao", "status_vencimento", "vigencia", "fim", "data_fim"},
        "rebanho": {"brinco", "numero", "raca", "categoria_status", "data_nascimento", "nome_pai", "nome_mae", "lote"},
        "producao": {"litros", "producao_dia", "producao_litros", "data_producao", "sessao", "ordenha", "volume_litros"},
    }
    pontuacao = {}
    for modulo, campos in assinaturas.items():
        pontuacao[modulo] = sum(2 if campo in chaves else 0 for campo in campos)
    # O conteúdo dos valores serve apenas como desempate, nunca como evidência única.
    valores = " ".join(str(v or "") for v in linha.values()).lower()
    if any(x in valores for x in ("receita", "despesa")): pontuacao["financeiro"] += 2
    if "l-" in valores and any(x in chaves for x in ("brinco", "nome", "raca")): pontuacao["rebanho"] += 2
    melhor = max(pontuacao, key=pontuacao.get)
    ordenadas = sorted(pontuacao.values(), reverse=True)
    if pontuacao[melhor] < 4 or (len(ordenadas) > 1 and ordenadas[0] == ordenadas[1]):
        return "revisao", pontuacao
    return melhor, pontuacao


def _analisar_importacao(texto, linhas):
    classificadas = []
    contagem = {}
    pendentes = 0
    for indice, linha in enumerate(linhas, start=1):
        modulo, pontos = _classificar_linha_importacao(linha)
        item = dict(linha)
        item["__modulo_zyterra"] = modulo
        classificadas.append(item)
        if modulo == "revisao": pendentes += 1
        else: contagem[modulo] = contagem.get(modulo, 0) + 1
    modulos = sorted(contagem, key=lambda x: (-contagem[x], x))
    principal = modulos[0] if modulos else _classificar_importacao(texto, linhas)
    avisos = []
    if pendentes: avisos.append(f"{pendentes} linha(s) precisam de revisão manual por falta de campos identificadores.")
    if len(modulos) > 1: avisos.append("Documento misto: os registros foram separados por módulo; confira cada grupo antes de confirmar.")
    if not linhas: avisos.append("Nenhuma tabela estruturada foi extraída. Não será permitida gravação automática.")
    return principal, classificadas, contagem, avisos


def _classificar_importacao(texto, linhas):
    amostra = " ".join([texto[:12000]] + [str(k) for row in linhas[:5] for k in row.keys()]).lower()
    termos = {
        "financeiro": ("financeiro", "despesa", "receita", "pagamento", "data_movimento"),
        "estoque": ("estoque", "saldo", "quantidade", "unidade", "produto", "insumo"),
        "pastagens": ("piquete", "pastagem", "forrageira", "area_ha", "hectare"),
        "equipamentos": ("equipamento", "maquina", "trator", "horimetro", "patrimonio"),
        "contratos": ("contrato", "contraparte", "vigencia", "comprador"),
        "rebanho": ("animal", "brinco", "matricula", "raca", "lote", "peso"),
        "producao": ("producao", "litros", "leite", "ordenha", "sessao"),
    }
    pontuacao = {mod: sum(1 for termo in palavras if termo in amostra) for mod, palavras in termos.items()}
    melhor = max(pontuacao, key=pontuacao.get)
    return melhor if pontuacao[melhor] else "revisao"

def _numero_importacao(valor):
    if isinstance(valor, (int, float)): return float(valor)
    s = str(valor or "").strip().replace("R$", "").replace(" ", "")
    # Aceita valores com unidade (ex.: "1.800 kg", "125,0 L") sem confundir milhar e decimal.
    achado = re.search(r"[-+]?\d[\d.,]*", s)
    if not achado:
        raise ValueError("valor numérico ausente ou inválido")
    numero = achado.group(0)
    if "," in numero and "." in numero:
        if numero.rfind(",") > numero.rfind("."):
            numero = numero.replace(".", "").replace(",", ".")
        else:
            numero = numero.replace(",", "")
    elif "," in numero:
        numero = numero.replace(".", "").replace(",", ".")
    elif numero.count(".") > 1:
        numero = numero.replace(".", "")
    elif "." in numero and len(numero.rsplit(".", 1)[-1]) == 3:
        numero = numero.replace(".", "")
    return float(numero)

def _data_importacao(valor):
    if isinstance(valor, datetime): return valor.date()
    if isinstance(valor, date): return valor
    s = str(valor or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try: return datetime.strptime(s[:10], fmt).date()
        except ValueError: pass
    raise ValueError("data inválida")

@app.get("/api/version")
def obter_versao_api():
    return {"nome":"ZyTerra","versao":APP_VERSION,"importador":"classificacao_por_linha_multimodulo"}


@app.post("/api/admin/importacoes/arquivo/preview")
async def preview_importacao_arquivo(
    fazenda_id: int = Form(...),
    arquivo: UploadFile = File(...),
    usuario: Usuario = Depends(obter_usuario_atual),
    db: Session = Depends(get_db),
):
    exigir_admin_plataforma(usuario, db)
    fazenda = db.query(Fazenda).filter(Fazenda.id == fazenda_id).first()
    if not fazenda: raise HTTPException(status_code=404, detail="Propriedade não encontrada.")
    nome = Path(arquivo.filename or "arquivo").name
    conteudo = await arquivo.read()
    texto, linhas = _extrair_arquivo_importacao(nome, conteudo)
    modulo, linhas_classificadas, resumo_modulos, avisos = _analisar_importacao(texto, linhas)
    token = str(uuid.uuid4())
    resumo = {"status":"pendente","arquivo":nome,"modulo_sugerido":modulo,"texto":texto,
              "linhas":linhas[:1000],"linhas_classificadas":linhas_classificadas[:1000],
              "resumo_modulos":resumo_modulos,"avisos":avisos,"total_linhas":len(linhas)}
    db.add(ImportacaoDadosTeste(fazenda_id=fazenda_id,chave="arquivo:"+token,registrado_por=usuario.id,resumo_json=json.dumps(resumo,ensure_ascii=False,default=str)))
    registrar_auditoria(db, usuario.id, "preview_importacao", "arquivo", token, fazenda_id,
                        json.dumps({"arquivo":nome,"modulos":resumo_modulos,"linhas":len(linhas)},ensure_ascii=False))
    db.commit()
    return {"importacao_id":token,"arquivo":nome,"fazenda_id":fazenda_id,"modulo_sugerido":modulo,
            "modulos_detectados":resumo_modulos,"avisos":avisos,"total_linhas":len(linhas),
            "amostra":linhas_classificadas[:30],"texto_extraido":texto[:6000],
            "status":"aguardando_conferencia","versao_importador":APP_VERSION}

@app.post("/api/admin/importacoes/arquivo/{importacao_id}/confirmar")
def confirmar_importacao_arquivo(
    importacao_id: str,
    usuario: Usuario = Depends(obter_usuario_atual),
    db: Session = Depends(get_db),
):
    exigir_admin_plataforma(usuario, db)
    registro = db.query(ImportacaoDadosTeste).filter(ImportacaoDadosTeste.chave=="arquivo:"+importacao_id).with_for_update().first()
    if not registro: raise HTTPException(status_code=404, detail="Prévia não encontrada.")
    pacote = json.loads(registro.resumo_json)
    if pacote.get("status") != "pendente": raise HTTPException(status_code=409, detail="Esta importação já foi processada.")
    modulo = pacote["modulo_sugerido"]

    # A importação genérica nunca injeta datasets fictícios por nome de arquivo.
    # Todos os registros passam pela classificação e validação abaixo.
    modulos_permitidos = {"financeiro","estoque","pastagens","equipamentos","contratos","rebanho","producao"}
    if not pacote.get("linhas_classificadas"):
        raise HTTPException(status_code=422, detail="Nenhum registro estruturado foi identificado com segurança. Nenhum dado foi alterado.")
    linhas_classificadas = pacote["linhas_classificadas"]
    pendentes = sum(1 for x in linhas_classificadas if x.get("__modulo_zyterra") == "revisao")
    if pendentes:
        raise HTTPException(status_code=422, detail={"mensagem":"Importação bloqueada: existem linhas sem classificação segura. Revise o arquivo e envie uma versão estruturada.","linhas_para_revisao":pendentes})
    modulos_detectados = sorted({x.get("__modulo_zyterra") for x in linhas_classificadas})
    invalidos = set(modulos_detectados) - modulos_permitidos
    if invalidos:
        raise HTTPException(status_code=422, detail="Módulo sem mapeamento seguro: "+", ".join(sorted(invalidos)))
    inseridos, erros = 0, []
    try:
        for indice, original in enumerate(linhas_classificadas, start=2):
            modulo_linha = original.get("__modulo_zyterra")
            row = {_normalizar_cabecalho(k): v for k,v in original.items() if k != "__modulo_zyterra"}
            try:
                if modulo_linha == "financeiro":
                    tipo = str(row.get("tipo","")).lower()
                    if tipo not in ("receita","despesa","entrada","saida"): raise ValueError("tipo deve ser receita/despesa")
                    tipo = "receita" if tipo in ("receita","entrada") else "despesa"
                    db.add(MovimentacaoFinanceiraLeite(fazenda_id=registro.fazenda_id,tipo=tipo,categoria=str(row.get("categoria") or "Importado")[:80],descricao=str(row.get("descricao") or row.get("historico") or row.get("item") or "Lançamento importado")[:240],valor=_numero_importacao(row.get("valor") or row.get("valor_mensal") or row.get("valor_condicao")),data_movimento=_data_importacao(row.get("data") or row.get("data_movimento")),status="realizado",contraparte=str(row.get("contraparte") or row.get("fornecedor") or "")[:160] or None,registrado_por=usuario.id))
                elif modulo_linha == "estoque":
                    nome = str(row.get("nome") or row.get("produto") or row.get("item") or "").strip()
                    unidade = str(row.get("unidade") or "un").strip()
                    saldo = _numero_importacao(row.get("saldo_atual") or row.get("quantidade") or row.get("saldo"))
                    if not nome: raise ValueError("nome/produto ausente")
                    item_existente = db.query(ItemEstoqueRural).filter_by(fazenda_id=registro.fazenda_id,nome=nome,unidade=unidade).first()
                    minimo = _numero_importacao(row.get("estoque_minimo") or 0)
                    categoria = str(row.get("categoria") or "").strip()
                    if item_existente:
                        item_existente.saldo_atual = saldo
                        if categoria: item_existente.categoria = categoria[:60]
                        item_existente.estoque_minimo = minimo
                    else:
                        db.add(ItemEstoqueRural(fazenda_id=registro.fazenda_id,nome=nome[:160],categoria=categoria[:60] or "geral",unidade=unidade[:30],saldo_atual=saldo,estoque_minimo=minimo))
                elif modulo_linha == "pastagens":
                    nome = str(row.get("nome") or row.get("piquete") or "").strip()
                    if not nome: raise ValueError("nome do piquete ausente")
                    piquete_existente = db.query(Piquete).filter_by(fazenda_id=registro.fazenda_id,nome=nome).first()
                    area = _numero_importacao(row.get("area_ha") or row.get("area"))
                    forrageira = str(row.get("forrageira") or row.get("capim") or "").strip()
                    if piquete_existente:
                        if area is not None: piquete_existente.area_ha = area
                        if forrageira: piquete_existente.forrageira = forrageira[:120]
                    else:
                        db.add(Piquete(fazenda_id=registro.fazenda_id,nome=nome[:120],area_ha=area,forrageira=forrageira[:120] or "Não informado"))
                elif modulo_linha == "equipamentos":
                    nome = str(row.get("nome") or row.get("equipamento") or "").strip()
                    if not nome: raise ValueError("nome do equipamento ausente")
                    identificacao = str(row.get("identificacao") or row.get("codigo") or "").strip()[:100] or None
                    ativo_existente = (db.query(AtivoRural).filter_by(fazenda_id=registro.fazenda_id,identificacao=identificacao).first() if identificacao else db.query(AtivoRural).filter_by(fazenda_id=registro.fazenda_id,nome=nome).first())
                    if ativo_existente:
                        ativo_existente.nome = nome[:160]
                        ativo_existente.categoria = str(row.get("categoria") or ativo_existente.categoria or "geral")[:50]
                        if identificacao: ativo_existente.identificacao = identificacao
                        ativo_existente.horimetro_atual = _numero_importacao(row.get("horimetro") or ativo_existente.horimetro_atual or 0)
                    else:
                        db.add(AtivoRural(fazenda_id=registro.fazenda_id,nome=nome[:160],categoria=str(row.get("categoria") or "geral")[:50],identificacao=identificacao,horimetro_atual=_numero_importacao(row.get("horimetro") or 0)))
                elif modulo_linha == "contratos":
                    db.add(ContratoRural(fazenda_id=registro.fazenda_id,tipo=str(row.get("tipo") or "geral")[:50],contraparte=str(row.get("contraparte") or row.get("fornecedor") or "")[:180],objeto=str(row.get("objeto") or row.get("descricao") or "Contrato importado"),inicio=_data_importacao(row.get("inicio") or row.get("data_inicio")),fim=_data_importacao(row.get("fim") or row.get("data_fim")),valor_referencia=_numero_importacao(row.get("valor") or 0),registrado_por=usuario.id))
                elif modulo_linha == "rebanho":
                    numero = int(_numero_importacao(row.get("numero") or row.get("brinco") or row.get("identificador") or row.get("matricula")))
                    nascimento = row.get("data_nascimento") or row.get("nascimento")
                    animal = db.query(AnimalLeite).filter_by(fazenda_id=registro.fazenda_id,numero=numero).first()
                    if animal:
                        # Atualiza somente os campos presentes no arquivo; preserva os demais dados existentes.
                        nome_animal = str(row.get("apelido") or row.get("nome") or "").strip()
                        if nome_animal: animal.apelido = nome_animal[:100]
                        if nascimento: animal.data_nascimento = _data_importacao(nascimento)
                        situacao = str(row.get("situacao") or "").strip()
                        if situacao: animal.situacao = situacao[:30]
                        animal.ativo = 1
                    else:
                        animal = AnimalLeite(fazenda_id=registro.fazenda_id,numero=numero,
                            apelido=str(row.get("apelido") or row.get("nome") or "")[:100] or None,
                            data_nascimento=_data_importacao(nascimento) if nascimento else None,
                            situacao=str(row.get("situacao") or "em_lactacao")[:30],ativo=1)
                        db.add(animal)
                        db.flush()
                    if any(row.get(k) for k in ("raca","sexo","peso_kg","identificador_externo","origem","observacoes")):
                        ficha = db.query(FichaAnimalLeite).filter_by(fazenda_id=registro.fazenda_id,animal_id=animal.id).first()
                        if not ficha:
                            ficha = FichaAnimalLeite(fazenda_id=registro.fazenda_id,animal_id=animal.id)
                            db.add(ficha)
                        sexo = str(row.get("sexo") or "").strip()
                        raca = str(row.get("raca") or "").strip()
                        identificador = str(row.get("identificador_externo") or row.get("brinco") or "").strip()
                        origem = str(row.get("origem") or "").strip()
                        observacoes = str(row.get("observacoes") or "").strip()
                        if sexo: ficha.sexo = sexo[:20]
                        if raca: ficha.raca = raca[:100]
                        if identificador: ficha.identificador_externo = identificador[:100]
                        tipo_identificador = str(row.get("tipo_identificador") or "").strip()
                        if tipo_identificador: ficha.tipo_identificador = tipo_identificador[:30]
                        if origem: ficha.origem = origem[:30]
                        peso = row.get("peso_kg") or row.get("peso")
                        if peso: ficha.peso_kg = _numero_importacao(peso)
                        if observacoes: ficha.observacoes = observacoes[:2000]
                elif modulo_linha == "producao":
                    data_producao = _data_importacao(row.get("data_producao") or row.get("data"))
                    animal_id = None
                    numero_animal = row.get("numero_animal") or row.get("brinco") or row.get("animal")
                    if numero_animal:
                        animal = db.query(AnimalLeite).filter_by(fazenda_id=registro.fazenda_id,numero=int(_numero_importacao(numero_animal))).first()
                        if not animal:
                            raise ValueError("animal indicado não encontrado na fazenda")
                        animal_id = animal.id
                    db.add(ProducaoLeite(fazenda_id=registro.fazenda_id,animal_id=animal_id,
                        tipo_coleta="individual" if animal_id else "lote",
                        data_producao=data_producao,
                        sessao=str(row.get("sessao") or row.get("ordenha") or "total")[:20],
                        litros=_numero_importacao(row.get("litros") or row.get("producao_litros")),
                        registrado_por=usuario.id,
                        observacao=str(row.get("observacao") or "")[:2000] or None))
                inseridos += 1
            except Exception as exc:
                erros.append({"linha":indice,"erro":str(exc)})
        if erros:
            db.rollback()
            raise HTTPException(status_code=422, detail={"mensagem":"Importação cancelada integralmente; corrija as linhas indicadas e envie novamente.","erros":erros[:50],"total_erros":len(erros)})
        pacote["status"]="importado"
        pacote["registros_importados"]=inseridos
        registro.resumo_json=json.dumps(pacote,ensure_ascii=False,default=str)
        registrar_auditoria(db,usuario.id,"confirmar_importacao","arquivo",importacao_id,registro.fazenda_id,json.dumps({"modulos":modulos_detectados,"registros":inseridos},ensure_ascii=False))
        db.commit()
        return {"status":"importado","modulo":modulos_detectados[0] if len(modulos_detectados)==1 else "multimodulo",
                "modulos_importados":modulos_detectados,"registros_importados":inseridos}
    except HTTPException:
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500,detail="Falha ao gravar importação; nenhuma alteração foi mantida.")

@app.post("/api/admin/importacoes/fazenda-ouro-prata")
def importar_fazenda_ouro_prata_teste(
    usuario: Usuario = Depends(obter_usuario_atual),
    db: Session = Depends(get_db),
):
    """Importação única e auditada do conjunto fictício Fazenda Ouro e Prata."""
    exigir_admin_plataforma(usuario, db)

    chave = "fazenda-ouro-prata-dados-teste-v1"
    fazenda = db.query(Fazenda).filter(
        Fazenda.id == 2,
        Fazenda.nome == "Fazenda Ouro e Prata",
    ).first()
    if not fazenda:
        raise HTTPException(
            status_code=404,
            detail="A propriedade Fazenda Ouro e Prata esperada não foi encontrada.",
        )

    if db.query(ImportacaoDadosTeste).filter(
        ImportacaoDadosTeste.fazenda_id == fazenda.id,
        ImportacaoDadosTeste.chave == chave,
    ).first():
        raise HTTPException(status_code=409, detail="Este conjunto de teste já foi importado.")

    # Não mescla nem sobrescreve cadastros. Se houver dados prévios, interrompe.
    tabelas = [
        ("animais", AnimalLeite),
        ("lotes", LoteRebanho),
        ("piquetes", Piquete),
        ("equipamentos", AtivoRural),
        ("estoque", ItemEstoqueRural),
        ("contratos", ContratoRural),
        ("financeiro", MovimentacaoFinanceiraLeite),
        ("turnos_equipe", TurnoEquipe),
        ("producao", ProducaoLeite),
    ]
    existentes = {
        nome: db.query(modelo).filter(modelo.fazenda_id == fazenda.id).count()
        for nome, modelo in tabelas
    }
    if any(existentes.values()):
        raise HTTPException(
            status_code=409,
            detail={"mensagem": "A importação foi cancelada para proteger dados existentes.",
                    "registros_existentes": existentes},
        )

    lotes = [
        ("L-01 Alta produção", "lactacao", "Lote de alta produção; dados fictícios."),
        ("L-02 Média produção", "lactacao", "Lote de média produção; dados fictícios."),
        ("L-03 Baixa produção", "lactacao", "Final de lactação; dados fictícios."),
        ("L-04 Enfermaria", "geral", "Animais em recuperação/observação; não registrar tratamentos reais."),
        ("L-05 Secas e pré-parto", "secas", "Animais secos e em pré-parto; dados fictícios."),
    ]
    lotes_db = {}
    for nome, categoria, descricao in lotes:
        registro = LoteRebanho(
            fazenda_id=fazenda.id, nome=nome, categoria=categoria,
            descricao=descricao, ativo=1,
        )
        db.add(registro)
        db.flush()
        lotes_db[nome.split()[0]] = registro

    animais = [
        ("0101","Rainha","Holandesa PO","em_lactacao","L-01",125.0,"Pico de lactação"),
        ("0102","Diamante","Holandesa","em_lactacao","L-01",98.5,""),
        ("0103","Esmeralda","Girolando 3/4","em_lactacao","L-01",82.0,"Prenha"),
        ("0104","Pérola","Holandesa","em_lactacao","L-01",74.5,""),
        ("0201","Safira","Girolando 1/2","em_lactacao","L-02",48.0,""),
        ("0202","Rubi","Girolando 3/4","em_lactacao","L-02",42.0,""),
        ("0203","Topázio","Jersey","em_lactacao","L-02",36.5,""),
        ("0204","Ágata","Girolando 1/2","em_lactacao","L-02",29.0,""),
        ("0301","Opalina","Girolando 1/2","em_lactacao","L-03",18.0,"Final de lactação"),
        ("0302","Prata","Pardo-Suíço","em_lactacao","L-03",14.5,"Final de lactação"),
        ("0303","Ouro","Jersey","em_lactacao","L-03",11.0,"Final de lactação"),
        ("0304","Cristal","Girolando","em_lactacao","L-03",8.5,"Final de lactação"),
        ("0401","Nuvem","Holandesa","outro","L-04",0.0,"Mastite; carência informada até 25/12, ano não especificado. Leite descartado. Não é prescrição."),
        ("0402","Estrela","Girolando","enfermaria","L-04",0.0,"Problema de casco; leite descartado."),
        ("0403","Lua","Holandesa","enfermaria","L-04",0.0,"Recuperação pós-parto; leite descartado."),
        ("0404","Brisa","Jersey","enfermaria","L-04",0.0,"Retenção de placenta; leite descartado."),
        ("0501","Aurora","Girolando 3/4","seca_apartada","L-05",0.0,""),
        ("0502","Serena","Holandesa","seca_apartada","L-05",0.0,"Pré-parto informado: 15 dias; data-base não fornecida."),
        ("0503","Vitória","Girolando 1/2","seca","L-05",0.0,""),
        ("0504","Esperança","Jersey","pre_parto","L-05",0.0,"Pré-parto informado: 8 dias; data-base não fornecida."),
    ]
    for numero_txt, apelido, raca, situacao, lote_ref, litros, observacao in animais:
        animal = AnimalLeite(
            fazenda_id=fazenda.id, numero=int(numero_txt), apelido=apelido,
            situacao=situacao, ativo=1,
        )
        db.add(animal)
        db.flush()
        complemento = (
            f"Identificação de origem: {numero_txt}. Lote de origem: {lote_ref}. "
            f"Produção diária informada no conjunto fictício: {litros:.1f} L. "
            f"Observação: {observacao or 'Nenhuma.'} "
            "Cadastro importado como dado fictício de teste; não representa registro zootécnico real."
        )
        db.add(FichaAnimalLeite(
            fazenda_id=fazenda.id, animal_id=animal.id, sexo="femea",
            raca=raca, identificador_externo=numero_txt,
            tipo_identificador="codigo_teste", origem="dados_ficticios_teste",
            observacoes=complemento,
        ))
        db.add(AnimalLoteEvento(
            fazenda_id=fazenda.id, animal_id=animal.id,
            lote_id=lotes_db[lote_ref].id, data_entrada=data_atual_brasilia(),
            registrado_por=usuario.id,
            observacao="Vínculo de lote fictício criado para teste da plataforma.",
        ))

    piquetes = [
        ("PQ-01 Sede Norte",5.0,"Tifton 85","L-01","Bom"),
        ("PQ-02 Cocho Velho",5.0,"Tifton 85","Descanso 12 dias","Bom"),
        ("PQ-03 Baixada Alta",6.0,"Mombaça","L-02","Regular"),
        ("PQ-04 Corredor do Sol",5.0,"Mombaça","Descanso 20 dias","Bom"),
        ("PQ-05 Represa",4.5,"Brachiaria Brizantha","L-03","Degradado; plantas invasoras"),
        ("PQ-06 Morro do Vento",5.5,"Brachiaria Marandu","L-05","Regular"),
        ("PQ-07 Enfermaria",2.0,"Tifton 85","L-04","Bom; sombra e água"),
        ("PQ-08 Fundo da Mata",6.0,"Mombaça","Fechado para reforma","Ruim; solo descoberto"),
        ("PQ-09 Divisa Leste",5.5,"Brachiaria","Em descanso","Regular"),
        ("PQ-10 Reserva Piquete",5.5,"Tifton 85","Maternidade","Excelente"),
    ]
    for nome, area, forrageira, ocupacao, condicao in piquetes:
        db.add(Piquete(
            fazenda_id=fazenda.id, nome=nome, area_ha=area,
            forrageira=forrageira, ativo=True,
        ))

    equipamentos = [
        ("TR-01 Massey Ferguson 4275","trator","75 cv; ativo; consumo elevado; revisão necessária."),
        ("ORD-01 Ordenhadeira canalizada 2x4","ordenha","8 conjuntos; operacional; insufladores com prazo vencido."),
        ("TNQ-01 Tanque resfriador","resfriamento","Capacidade 2.000 L; operacional."),
        ("VAG-01 Vagão misturador","alimentacao","Capacidade 4 m³; manutenção pendente por peça quebrada."),
        ("ENS-01 JF-C120 ensiladeira","implemento","De arrasto; parada/fora de uso."),
        ("GER-01 Gerador diesel","energia","15 kVA; ativo como reserva."),
        ("BOM-01 Bomba de irrigação","irrigacao","10 cv; vazamento informado."),
    ]
    for nome, categoria, descricao in equipamentos:
        db.add(AtivoRural(
            fazenda_id=fazenda.id, nome=nome, categoria=categoria,
            identificacao="DADO DE TESTE — " + descricao,
            ativo=True,
        ))

    estoque = [
        ("Concentrado 22% PB","alimentacao","kg",1800, "Crítico; estimativa informada de 6 dias."),
        ("Silagem de milho — Silo 1","alimentacao","tonelada",45, "Estoque informado como normal."),
        ("Sal mineral lactação","nutricao","saco 30 kg",12, "Estoque informado como normal."),
        ("Diesel S10","combustivel","litro",320, "Estoque informado como baixo."),
        ("Antibiótico intramamário (mastite)","medicamento","tubo",4, "Estoque informado como crítico; não registrar aplicação."),
        ("Flunixin anti-inflamatório","medicamento","frasco 50 ml",3, "Estoque informado como baixo; não registrar aplicação."),
        ("Ocitocina injetável","medicamento","frasco",2, "Estoque informado como normal; não registrar aplicação."),
        ("Controle carrapato/mosca pour-on","medicamento","litro",5, "Estoque informado como normal; não registrar aplicação."),
        ("Vacina febre aftosa/brucelose","vacina","dose",0, "Documento informa zero doses/validade vencida; verificar calendário oficial e orientação técnica."),
        ("Iodo pós-dipping","higiene ordenha","litro",18, "Estoque informado como normal."),
    ]
    for nome, categoria, unidade, saldo, observacao in estoque:
        db.add(ItemEstoqueRural(
            fazenda_id=fazenda.id, nome=nome, categoria=categoria,
            unidade=unidade, saldo_atual=saldo, estoque_minimo=0,
            consumo_medio_diario=0, ativo=True,
        ))


    # Funcionários: o produto ainda não tem entidade própria de cadastro.
    # Criamos turnos de demonstração com a ficha salarial no checklist JSON.
    funcionarios = [
        ("Roberto Almeida","Gerente geral",4500,"07:00","17:00","integral ativo"),
        ("Fernanda Souza","Veterinária",3800,"08:00","12:00","terça, quinta e sexta; meio período"),
        ("Carlos Henrique","Ordenhador chefe",2600,"05:00","15:00","manhã e tarde"),
        ("Marcos Paulo","Auxiliar de ordenha",2000,"05:00","15:00","manhã e tarde"),
        ("José Aparecido","Tratador e silagem",2100,"07:00","17:00","integral ativo"),
        ("Antônio Lima","Tratorista",2400,"07:00","17:00","integral ativo"),
        ("Luciano Ferreira","Manutenção e cercas",1900,"07:00","17:00","integral ativo"),
        ("Cláudia Ribeiro","Assistente administrativa",2200,"08:00","17:00","comercial"),
        ("Rafael Gomes","Auxiliar serviços gerais",1650,"07:00","17:00","férias; retorno fictício em 02/01/2027"),
        ("Pedro Santos","Caseiro e vigia",1850,"19:00","07:00","noturno"),
    ]
    for nome, funcao, salario, inicio, fim, situacao in funcionarios:
        db.add(TurnoEquipe(
            fazenda_id=fazenda.id, colaborador=nome, funcao=funcao,
            data_turno=data_atual_brasilia(), inicio=inicio, fim=fim,
            status="planejado",
            checklist_json=json.dumps({
                "origem": "dados fictícios de teste",
                "salario_mensal_teste": salario,
                "situacao": situacao,
            }, ensure_ascii=False),
            registrado_por=usuario.id,
        ))

    # Competência sintética: dezembro/2026. São valores de demonstração,
    # não comprovantes, pagamentos ou compromissos reais.
    competencia = datetime(2026, 12, 1).date()
    movimentos = [
        ("receita","venda_leite","Venda de leite — 17.625 L x R$ 2,35",41418.75,"Laticínio Goiás Branco"),
        ("receita","subprodutos","Esterco e subprodutos",1200.00,""),
        ("despesa","salarios","Folha salarial fictícia",25000.00,"Equipe da fazenda"),
        ("despesa","encargos","Encargos trabalhistas estimados (20%)",5000.00,""),
        ("despesa","alimentacao","Concentrado, ração e núcleo",11800.00,"AgroNutri Cerrado"),
        ("despesa","sanidade","Medicamentos e veterinário",3450.00,"VetCampo Distribuidora"),
        ("despesa","energia_combustivel","Energia elétrica e combustível",4100.00,""),
        ("despesa","manutencao","Manutenção de máquinas e instalações",2800.00,"Mecânica & Peças Aliança"),
        ("despesa","impostos_taxas","Impostos e taxas",1350.00,""),
    ]
    for tipo, categoria, descricao, valor, contraparte in movimentos:
        db.add(MovimentacaoFinanceiraLeite(
            fazenda_id=fazenda.id, tipo=tipo, categoria=categoria,
            descricao="[TESTE FICTÍCIO] " + descricao, valor=valor,
            data_movimento=competencia, status="realizado",
            contraparte=contraparte or None, registrado_por=usuario.id,
        ))

    # Produção individual sintética em 20/12/2026, somando 587,5 L/dia.
    # A data é assumida apenas para exercitar os relatórios de produção.
    for numero_txt, apelido, raca, situacao, lote_ref, litros, observacao in animais:
        if litros <= 0:
            continue
        animal = db.query(AnimalLeite).filter(
            AnimalLeite.fazenda_id == fazenda.id,
            AnimalLeite.numero == int(numero_txt),
        ).first()
        db.add(ProducaoLeite(
            fazenda_id=fazenda.id, animal_id=animal.id,
            tipo_coleta="individual", data_producao=data_atual_brasilia(),
            sessao="unica", litros=litros, registrado_por=usuario.id,
            observacao="[TESTE FICTÍCIO] Produção diária simulada; não é coleta real.",
        ))

    # Datas de vigência assumidas exclusivamente para exercitar o módulo.
    contratos = [
        ("compra_leite","Laticínio Goiás Branco","Compra e coleta de leite a cada 48 horas; R$ 2,35/L mais bônus.",datetime(2026,1,1).date(),datetime(2027,6,30).date(),2.35,"Coleta a cada 48h; renovação de teste em 06/2027."),
        ("fornecimento","AgroNutri Cerrado","Fornecimento de ração e sal mineral.",datetime(2026,12,1).date(),datetime(2027,11,30).date(),11800.00,"Prazo de pagamento de teste: 30 dias; saldo vencido informado R$ 4.200."),
        ("fornecimento","VetCampo Distribuidora","Fornecimento sob demanda de medicamentos e itens de ordenha.",datetime(2026,12,1).date(),datetime(2027,11,30).date(),0.00,"Contrato de demonstração; compras sob demanda."),
        ("servico","Mecânica & Peças Aliança","Manutenção de trator e vagão misturador; orçamento aberto para VAG-01.",datetime(2026,12,1).date(),datetime(2027,5,31).date(),2800.00,"Valor de referência; pagamento de teste em duas parcelas."),
        ("credito","Banco Cooperativo Agro","Crédito de custeio pecuário.",datetime(2026,1,10).date(),datetime(2027,12,10).date(),2950.00,"Parcela mensal fictícia; vencimento dia 10."),
    ]
    for tipo, contraparte, objeto, inicio, fim, valor, obrigacoes in contratos:
        db.add(ContratoRural(
            fazenda_id=fazenda.id, tipo=tipo, contraparte=contraparte,
            objeto="[TESTE FICTÍCIO] " + objeto, inicio=inicio, fim=fim,
            valor_referencia=valor, obrigacoes=obrigacoes,
            status="ativo", registrado_por=usuario.id,
        ))

    resumo = {
        "origem": "Fazenda_Ouro_e_Prata_Dados_Teste.docx",
        "natureza": "dados ficticios de teste",
        "competencia_financeira_teste": "2026-12",
        "datas_contratuais": "Datas fictícias assumidas apenas para testar o módulo.",
        "registros": {"lotes": 5, "animais": 20, "fichas_zootecnicas": 20,
                      "piquetes": 10, "ativos_rurais": 7, "itens_estoque": 10,
                      "turnos_equipe_com_ficha_salarial": 10, "movimentacoes_financeiras": 9,
                      "registros_producao_individual": 12, "contratos": 5},
        "observacoes": {
            "funcionarios": "Representados como turnos de demonstração com salário e situação no checklist; não são cadastros funcionais completos.",
            "financeiro": "Movimentos sintéticos de dezembro/2026, marcados como teste fictício.",
            "contratos": "Vigências assumidas para permitir testar filtros, vencimentos e obrigações.",
            "producao_leite": "12 registros individuais em 20/12/2026, totalizando 587,5 L/dia.",
            "tratamentos": "Nenhuma aplicação sanitária foi criada; não transformar observações em prescrição.",
        },
    }
    db.add(ImportacaoDadosTeste(
        fazenda_id=fazenda.id, chave=chave, registrado_por=usuario.id,
        resumo_json=json.dumps(resumo, ensure_ascii=False),
    ))
    registrar_auditoria(
        db, usuario.id, "importacao_dados_ficticios",
        "fazenda", fazenda.id, fazenda.id,
        "Fazenda Ouro e Prata: 5 lotes, 20 animais, 10 piquetes, 7 ativos, 10 itens de estoque, 10 turnos, 9 movimentos financeiros, 1 produção agregada e 5 contratos fictícios.",
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Falha ao importar; a transação foi revertida.")
    return {"ok": True, "fazenda": fazenda.nome, "natureza": "dados fictícios de teste",
            "resumo": resumo}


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
                "alertas_disponiveis": False, "ocorrencias_abertas": 0,
                "serie_7_dias": [], "serie_30_dias": [],
                "serie_individual_30_dias": [],
                "serie_coletiva_30_dias": [],
                "serie_reconciliacao_30_dias": [],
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
    ocorrencias_abertas = db.query(func.count(OcorrenciaCampo.id)).filter(
        OcorrenciaCampo.fazenda_id.in_(fazenda_ids), OcorrenciaCampo.status == "aberta").scalar() or 0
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
    serie_reconciliacao_30_dias = []
    for individual,coletiva in zip(serie_individual_30_dias,serie_coletiva_30_dias):
        ambos=individual["litros"]>0 and coletiva["litros"]>0
        serie_reconciliacao_30_dias.append({"data":individual["data"],"individual_litros":individual["litros"],"coletiva_litros":coletiva["litros"],"diferenca_litros":round(individual["litros"]-coletiva["litros"],2) if ambos else None,"ambos_registrados":ambos})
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
            "alertas_disponiveis": bool(ocorrencias_abertas), "ocorrencias_abertas": int(ocorrencias_abertas),
            "serie_7_dias": serie_7_dias, "serie_30_dias": serie_30_dias,
            "serie_individual_30_dias": serie_individual_30_dias,
            "serie_coletiva_30_dias": serie_coletiva_30_dias,
            "serie_reconciliacao_30_dias": serie_reconciliacao_30_dias,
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
        "status": x.status, "criado_em": x.criado_em.isoformat(),
        "anexos": [{"id": a.id, "url": a.url, "descricao": a.descricao}
            for a in db.query(AnexoOcorrenciaCampo).filter(
                AnexoOcorrenciaCampo.fazenda_id == fazenda_id,
                AnexoOcorrenciaCampo.ocorrencia_id == x.id).all()]} for x in itens]}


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
    if dia > data_atual_brasilia():
        raise HTTPException(status_code=400, detail="Não é permitido registrar produção em data futura.")
    animal_id = dados.animal_id
    if dados.tipo_coleta == "individual":
        animal = db.query(AnimalLeite).filter(AnimalLeite.id == animal_id,
                    AnimalLeite.fazenda_id == fazenda_id, AnimalLeite.ativo == 1).first()
        if not animal:
            raise HTTPException(status_code=404, detail="Animal não encontrado nesta propriedade.")
    elif animal_id is not None:
        raise HTTPException(status_code=400, detail="Registro coletivo não pode apontar para um animal.")
    leite_descartado = False
    carencia_ativa_ate = None
    if dados.tipo_coleta == "individual":
        carencia = db.query(AplicacaoSanitaria).filter(
            AplicacaoSanitaria.fazenda_id == fazenda_id,
            AplicacaoSanitaria.animal_id == animal_id,
            AplicacaoSanitaria.data_aplicacao <= dia,
            AplicacaoSanitaria.carencia_ate >= dia
        ).order_by(AplicacaoSanitaria.carencia_ate.desc()).first()
        if carencia:
            leite_descartado = True
            carencia_ativa_ate = carencia.carencia_ate
    observacao = (dados.observacao or "").strip()
    if leite_descartado:
        aviso_carencia = f"LEITE DESCARTADO — carência sanitária até {carencia_ativa_ate.isoformat()}."
        observacao = f"{observacao} | {aviso_carencia}" if observacao else aviso_carencia
    registro = ProducaoLeite(fazenda_id=fazenda_id, animal_id=animal_id,
        tipo_coleta=dados.tipo_coleta, data_producao=dia, sessao=dados.sessao,
        litros=dados.litros, registrado_por=usuario.id,
        observacao=observacao or None)
    db.add(registro)
    db.flush()
    registrar_auditoria(db, usuario.id, "producao_leite_registrada", "producao_leite",
                        registro.id, fazenda_id, f"{dados.tipo_coleta}: {dados.litros} L")
    db.commit()
    return {"ok": True, "registro_id": registro.id,
            "leite_descartado": leite_descartado,
            "carencia_ate": carencia_ativa_ate.isoformat() if carencia_ativa_ate else None}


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
        chaves_pendentes = []
        if not animal.data_nascimento:
            faltantes.append("Data de nascimento")
            chaves_pendentes.append("data_nascimento")
        for atributo, rotulo in campos[1:]:
            if not ficha or not getattr(ficha, atributo, None):
                faltantes.append(rotulo)
                chaves_pendentes.append(atributo)
        if faltantes:
            pendentes.append({
                "animal_id": animal.id,
                "numero": animal.numero,
                "apelido": animal.apelido,
                "faltantes": faltantes,
                "campos_pendentes": chaves_pendentes,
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
    exigir_competencia_aberta(db, fazenda_id, data_movimento)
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
    exigir_competencia_aberta(db, fazenda_id, data_movimento)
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
    exigir_competencia_aberta(db, fazenda_id, item.data_movimento)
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
# ============================================================
def exigir_competencia_aberta(db, fazenda_id, data_movimento):
    competencia = data_movimento.strftime("%Y-%m")
    fechado = db.query(FechamentoFinanceiro).filter(
        FechamentoFinanceiro.fazenda_id == fazenda_id,
        FechamentoFinanceiro.competencia == competencia,
        FechamentoFinanceiro.status == "fechado"
    ).first()
    if fechado:
        raise HTTPException(status_code=423, detail="Competência financeira fechada. Somente proprietário/administrador pode reabrir com justificativa.")

# PACOTE DE GESTÃO RURAL 1.5.0 — APIs persistentes e integradas
# ============================================================
from database.models_rural import (
    DietaLote, Piquete, ManejoPiquete, AtivoRural, ManutencaoAtivo,
    TurnoEquipe, ContratoRural, MedicamentoLote, AplicacaoSanitaria,
    CotacaoCompra, CustoRecria, RegraRecorrenciaFinanceira,
    FechamentoFinanceiro, ConciliacaoFinanceira, RecorrenciaFinanceiraExecucao,
)
from pydantic import Field
from sqlalchemy import func
from decimal import Decimal
from calendar import monthrange

class DietaLoteIn(BaseModel):
    lote_id: int
    ingrediente: str
    quantidade_kg_dia: float = Field(gt=0)
    custo_kg: float = Field(ge=0)
    animais: int = Field(gt=0)
    sobra_kg_dia: float = Field(default=0, ge=0)
    vigencia_inicio: str
    vigencia_fim: Optional[str] = None

class PiqueteIn(BaseModel):
    nome: str
    area_ha: float = Field(gt=0)
    forrageira: str
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    altura_entrada_cm: Optional[float] = None
    altura_saida_cm: Optional[float] = None

class ManejoPiqueteIn(BaseModel):
    tipo: str
    lote_id: Optional[int] = None
    data_entrada: Optional[str] = None
    data_saida: Optional[str] = None
    altura_entrada_cm: Optional[float] = None
    altura_saida_cm: Optional[float] = None
    descricao: Optional[str] = None

class AtivoRuralIn(BaseModel):
    nome: str
    categoria: str
    identificacao: Optional[str] = None
    horimetro_atual: float = Field(default=0, ge=0)
    intervalo_revisao_horas: Optional[float] = Field(default=None, gt=0)

class ManutencaoIn(BaseModel):
    tipo: str
    horimetro: float = Field(ge=0)
    data_manutencao: str
    custo: float = Field(default=0, ge=0)
    indisponibilidade_horas: float = Field(default=0, ge=0)
    descricao: Optional[str] = None

class TurnoIn(BaseModel):
    colaborador: str
    funcao: str
    data_turno: str
    inicio: str
    fim: str
    status: str = "planejado"
    horas_extras: float = Field(default=0, ge=0)
    checklist: Optional[dict] = None

class ContratoIn(BaseModel):
    tipo: str
    contraparte: str
    objeto: str
    inicio: str
    fim: str
    reajuste_regra: Optional[str] = None
    valor_referencia: Optional[float] = Field(default=None, ge=0)
    obrigacoes: Optional[str] = None
    documento_url: Optional[str] = None

class MedicamentoLoteIn(BaseModel):
    produto: str
    fabricante: Optional[str] = None
    lote_fabricante: str
    validade: str
    carencia_dias: Optional[int] = Field(default=None, ge=0)
    quantidade: float = Field(gt=0)
    unidade: str

class AplicacaoSanitariaIn(BaseModel):
    animal_id: Optional[int] = None
    medicamento_lote_id: int
    diagnostico: str
    protocolo: Optional[str] = None
    dose: float = Field(gt=0)
    unidade: str
    via: str
    data_aplicacao: str
    responsavel_tecnico: Optional[str] = None

class CotacaoIn(BaseModel):
    grupo_cotacao: str
    item: str
    fornecedor: str
    quantidade: float = Field(gt=0)
    unidade: str
    preco_total: float = Field(ge=0)
    frete: float = Field(default=0, ge=0)
    prazo_entrega_dias: int = Field(default=0, ge=0)
    prazo_pagamento_dias: int = Field(default=0, ge=0)
    observacao: Optional[str] = None

class CustoRecriaIn(BaseModel):
    animal_id: int
    fase: str
    categoria_custo: str
    descricao: str
    valor: float = Field(ge=0)
    data_custo: str

class RecorrenciaIn(BaseModel):
    tipo: str
    categoria: str
    descricao: str
    valor: float = Field(gt=0)
    periodicidade: str
    proxima_data: str
    contraparte: Optional[str] = None

def _date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Data inválida. Use AAAA-MM-DD.")

def _farm_item(db, model, item_id, fazenda_id):
    item = db.query(model).filter(model.id == item_id, model.fazenda_id == fazenda_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Registro não encontrado nesta propriedade.")
    return item

@app.post("/api/gestao/dietas")
def criar_dieta_lote(d: DietaLoteIn, fazenda_id: int, usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    validar_acesso_leite(usuario, fazenda_id, db, escrita=True)
    if not db.query(LoteRebanho).filter(LoteRebanho.id == d.lote_id, LoteRebanho.fazenda_id == fazenda_id, LoteRebanho.ativo == 1).first():
        raise HTTPException(404, "Lote não encontrado nesta propriedade.")
    ini, fim = _date(d.vigencia_inicio), _date(d.vigencia_fim) if d.vigencia_fim else None
    if fim and fim < ini: raise HTTPException(400, "Fim da vigência anterior ao início.")
    if d.sobra_kg_dia > d.quantidade_kg_dia:
        raise HTTPException(400, "Sobra estimada não pode superar a quantidade fornecida.")
    x=DietaLote(fazenda_id=fazenda_id,lote_id=d.lote_id,ingrediente=d.ingrediente.strip(),quantidade_kg_dia=d.quantidade_kg_dia,custo_kg=d.custo_kg,animais=d.animais,sobra_kg_dia=d.sobra_kg_dia,vigencia_inicio=ini,vigencia_fim=fim,registrado_por=usuario.id)
    db.add(x); db.commit(); db.refresh(x)
    return {"ok":True,"id":x.id}

@app.get("/api/gestao/iofc")
def diagnostico_iofc(fazenda_id: int, inicio: str, fim: str, usuario: Usuario = Depends(obter_usuario_atual), db: Session = Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    di,df=_date(inicio),_date(fim)
    if df<di or (df-di).days>366: raise HTTPException(400,"Período inválido (máximo de 367 dias).")
    dietas=db.query(DietaLote).filter(DietaLote.fazenda_id==fazenda_id,DietaLote.vigencia_inicio<=df).filter((DietaLote.vigencia_fim.is_(None))|(DietaLote.vigencia_fim>=di)).all()
    resultado=[]
    for lote in db.query(LoteRebanho).filter(LoteRebanho.fazenda_id==fazenda_id,LoteRebanho.ativo==1).all():
        ds=[d for d in dietas if d.lote_id==lote.id]
        if not ds: continue
        dias=(df-di).days+1
        custo_total=0.0
        for dieta in ds:
            sobreposicao_inicio=max(di,dieta.vigencia_inicio)
            sobreposicao_fim=min(df,dieta.vigencia_fim or df)
            dias_vigentes=max(0,(sobreposicao_fim-sobreposicao_inicio).days+1)
            custo_diario=max(0.0,float(dieta.quantidade_kg_dia-dieta.sobra_kg_dia))*float(dieta.custo_kg)
            custo_total += custo_diario*dias_vigentes
        animais=max(d.animais for d in ds)
        animais_no_lote=db.query(AnimalLoteEvento.animal_id).filter(
            AnimalLoteEvento.fazenda_id==fazenda_id,
            AnimalLoteEvento.lote_id==lote.id,
            AnimalLoteEvento.data_entrada<=ProducaoLeite.data_producao
        ).filter(
            (AnimalLoteEvento.data_saida.is_(None)) |
            (AnimalLoteEvento.data_saida>=ProducaoLeite.data_producao)
        )
        litros=db.query(func.coalesce(func.sum(ProducaoLeite.litros),0)).filter(
            ProducaoLeite.fazenda_id==fazenda_id,
            ProducaoLeite.tipo_coleta=="individual",
            ProducaoLeite.animal_id.in_(animais_no_lote),
            ProducaoLeite.data_producao>=di,
            ProducaoLeite.data_producao<=df
        ).scalar() or 0
        precos=db.query(PrecoLeiteRecebido).filter(PrecoLeiteRecebido.fazenda_id==fazenda_id,PrecoLeiteRecebido.competencia>=di.replace(day=1),PrecoLeiteRecebido.competencia<=df.replace(day=1)).all()
        precos_validos=[p for p in precos if p.preco_litro is not None and float(p.preco_litro)>0]
        preco_medio=(sum(float(p.preco_litro)*(float(p.volume_litros) if p.volume_litros else 1) for p in precos_validos)/sum((float(p.volume_litros) if p.volume_litros else 1) for p in precos_validos)) if precos_validos else None
        receita_estimada=float(litros)*preco_medio if preco_medio is not None else None
        iofc=(receita_estimada-custo_total) if receita_estimada is not None else None
        resultado.append({"lote_id":lote.id,"lote":lote.nome,"dias":dias,"animais_informados":animais,"custo_dieta_estimado":round(custo_total,2),"litros_individuais_registrados":round(float(litros),2),"custo_dieta_por_litro":round(custo_total/float(litros),4) if litros else None,"preco_medio_leite_fazenda":round(preco_medio,4) if preco_medio is not None else None,"receita_leite_estimada":round(receita_estimada,2) if receita_estimada is not None else None,"iofc_estimado":round(iofc,2) if iofc is not None else None,"observacao":"IOFC estimado usa preço médio do leite da propriedade no período e produção individual atribuída ao lote. Sem preço registrado, IOFC fica indisponível; custos não informados não são presumidos."})
    return {"periodo":{"inicio":di.isoformat(),"fim":df.isoformat()},"lotes":resultado}

@app.post("/api/gestao/piquetes")
def criar_piquete(d:PiqueteIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    if (d.latitude is None) != (d.longitude is None): raise HTTPException(400,"Informe latitude e longitude juntas.")
    x=Piquete(fazenda_id=fazenda_id,nome=d.nome.strip(),area_ha=d.area_ha,forrageira=d.forrageira.strip(),latitude=d.latitude,longitude=d.longitude,altura_entrada_cm=d.altura_entrada_cm,altura_saida_cm=d.altura_saida_cm)
    db.add(x)
    try: db.commit()
    except Exception: db.rollback(); raise HTTPException(409,"Nome de piquete já cadastrado ou dados inválidos.")
    db.refresh(x); return {"ok":True,"id":x.id}

@app.get("/api/gestao/piquetes")
def listar_piquetes(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    itens=db.query(Piquete).filter(Piquete.fazenda_id==fazenda_id,Piquete.ativo==True).order_by(Piquete.nome).all()
    hoje=data_atual_brasilia()
    saida=[]
    for p in itens:
        ultimo=db.query(ManejoPiquete).filter(ManejoPiquete.fazenda_id==fazenda_id,ManejoPiquete.piquete_id==p.id,ManejoPiquete.tipo=="pastejo").order_by(ManejoPiquete.data_saida.desc()).first()
        descanso=(hoje-ultimo.data_saida).days if ultimo and ultimo.data_saida else None
        saida.append({"id":p.id,"nome":p.nome,"area_ha":float(p.area_ha),"forrageira":p.forrageira,"latitude":float(p.latitude) if p.latitude is not None else None,"longitude":float(p.longitude) if p.longitude is not None else None,"ultimo_pastejo_fim":ultimo.data_saida.isoformat() if ultimo and ultimo.data_saida else None,"dias_descanso":descanso})
    return {"piquetes":saida}

@app.post("/api/gestao/piquetes/{piquete_id}/manejos")
def registrar_manejo_piquete(piquete_id:int,d:ManejoPiqueteIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True); p=_farm_item(db,Piquete,piquete_id,fazenda_id)
    if d.tipo not in {"pastejo","adubacao","calagem","rocada","irrigacao","outro"}: raise HTTPException(400,"Tipo de manejo inválido.")
    en=_date(d.data_entrada) if d.data_entrada else None; sa=_date(d.data_saida) if d.data_saida else None
    if en and sa and sa<en: raise HTTPException(400,"Saída anterior à entrada.")
    if d.lote_id and not db.query(LoteRebanho).filter(LoteRebanho.id==d.lote_id,LoteRebanho.fazenda_id==fazenda_id).first(): raise HTTPException(404,"Lote não encontrado.")
    x=ManejoPiquete(fazenda_id=fazenda_id,piquete_id=p.id,lote_id=d.lote_id,tipo=d.tipo,data_entrada=en,data_saida=sa,altura_entrada_cm=d.altura_entrada_cm,altura_saida_cm=d.altura_saida_cm,descricao=d.descricao,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.post("/api/gestao/ativos")
def criar_ativo(d:AtivoRuralIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    x=AtivoRural(fazenda_id=fazenda_id,nome=d.nome.strip(),categoria=d.categoria.strip(),identificacao=d.identificacao,horimetro_atual=d.horimetro_atual,intervalo_revisao_horas=d.intervalo_revisao_horas,proxima_revisao_horimetro=(d.horimetro_atual+d.intervalo_revisao_horas) if d.intervalo_revisao_horas else None)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.get("/api/gestao/animais")
def listar_animais_gestao(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    rows=db.query(AnimalLeite).filter(
        AnimalLeite.fazenda_id==fazenda_id,
        AnimalLeite.ativo==1
    ).order_by(AnimalLeite.numero.asc()).all()
    return {"animais":[{"id":x.id,"numero":x.numero,"apelido":x.apelido,"situacao":x.situacao} for x in rows]}


@app.get("/api/gestao/ativos")
def listar_ativos(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    rows=db.query(AtivoRural).filter(AtivoRural.fazenda_id==fazenda_id,AtivoRural.ativo==True).all()
    return {"ativos":[{"id":x.id,"nome":x.nome,"categoria":x.categoria,"horimetro_atual":float(x.horimetro_atual),"proxima_revisao_horimetro":float(x.proxima_revisao_horimetro) if x.proxima_revisao_horimetro is not None else None,"revisao_pendente":x.proxima_revisao_horimetro is not None and float(x.horimetro_atual)>=float(x.proxima_revisao_horimetro)} for x in rows]}

@app.post("/api/gestao/ativos/{ativo_id}/manutencoes")
def registrar_manutencao(ativo_id:int,d:ManutencaoIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True);a=_farm_item(db,AtivoRural,ativo_id,fazenda_id)
    if d.horimetro<float(a.horimetro_atual): raise HTTPException(400,"Horímetro não pode regredir.")
    x=ManutencaoAtivo(fazenda_id=fazenda_id,ativo_id=a.id,tipo=d.tipo,horimetro=d.horimetro,data_manutencao=_date(d.data_manutencao),custo=d.custo,indisponibilidade_horas=d.indisponibilidade_horas,descricao=d.descricao,registrado_por=usuario.id)
    a.horimetro_atual=d.horimetro
    if a.intervalo_revisao_horas: a.proxima_revisao_horimetro=d.horimetro+a.intervalo_revisao_horas
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id,"proxima_revisao_horimetro":float(a.proxima_revisao_horimetro) if a.proxima_revisao_horimetro else None}

@app.post("/api/gestao/turnos")
def criar_turno(d:TurnoIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    dia=_date(d.data_turno)
    if not d.colaborador.strip() or not d.funcao.strip():
        raise HTTPException(400,"Informe colaborador e função.")
    for h in (d.inicio,d.fim):
        try:
            datetime.strptime(h,"%H:%M")
        except ValueError:
            raise HTTPException(400,"Horários devem usar HH:MM.")
    if d.inicio==d.fim:
        raise HTTPException(400,"Turno não pode ter duração zero.")
    if d.status not in {"planejado","realizado","falta","folga"}:
        raise HTTPException(400,"Status de turno inválido.")
    x=TurnoEquipe(
        fazenda_id=fazenda_id,
        colaborador=d.colaborador.strip(),
        funcao=d.funcao.strip(),
        data_turno=dia,
        inicio=d.inicio,
        fim=d.fim,
        status=d.status,
        horas_extras=d.horas_extras,
        checklist_json=json.dumps(d.checklist,ensure_ascii=False) if d.checklist else None,
        registrado_por=usuario.id
    )
    db.add(x)
    db.commit()
    db.refresh(x)
    return {"ok":True,"id":x.id}

@app.get("/api/gestao/turnos")
def listar_turnos(fazenda_id:int,inicio:str,fim:str,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db);di,df=_date(inicio),_date(fim)
    if df<di or (df-di).days>92: raise HTTPException(400,"Período inválido.")
    rows=db.query(TurnoEquipe).filter(TurnoEquipe.fazenda_id==fazenda_id,TurnoEquipe.data_turno>=di,TurnoEquipe.data_turno<=df).order_by(TurnoEquipe.data_turno,TurnoEquipe.inicio).all()
    return {"turnos":[{"id":x.id,"colaborador":x.colaborador,"funcao":x.funcao,"data":x.data_turno.isoformat(),"inicio":x.inicio,"fim":x.fim,"status":x.status,"horas_extras":float(x.horas_extras)} for x in rows]}

@app.post("/api/gestao/contratos")
def criar_contrato(d:ContratoIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True);ini,fim=_date(d.inicio),_date(d.fim)
    if fim<ini: raise HTTPException(400,"Vigência final anterior à inicial.")
    if d.documento_url and not d.documento_url.startswith("https://"): raise HTTPException(400,"Documento deve usar endereço HTTPS.")
    x=ContratoRural(fazenda_id=fazenda_id,tipo=d.tipo,contraparte=d.contraparte.strip(),objeto=d.objeto.strip(),inicio=ini,fim=fim,reajuste_regra=d.reajuste_regra,valor_referencia=d.valor_referencia,obrigacoes=d.obrigacoes,documento_url=d.documento_url,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.get("/api/gestao/contratos")
def listar_contratos(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db);hoje=data_atual_brasilia()
    rows=db.query(ContratoRural).filter(ContratoRural.fazenda_id==fazenda_id).order_by(ContratoRural.fim).all()
    return {"contratos":[{"id":x.id,"tipo":x.tipo,"contraparte":x.contraparte,"objeto":x.objeto,"inicio":x.inicio.isoformat(),"fim":x.fim.isoformat(),"dias_para_vencer":(x.fim-hoje).days,"status":x.status,"valor_referencia":float(x.valor_referencia) if x.valor_referencia is not None else None} for x in rows]}

@app.post("/api/gestao/sanidade/medicamentos")
def criar_lote_medicamento(d:MedicamentoLoteIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True);validade=_date(d.validade)
    if validade<data_atual_brasilia(): raise HTTPException(400,"Não é permitido cadastrar lote já vencido como estoque disponível.")
    x=MedicamentoLote(fazenda_id=fazenda_id,produto=d.produto.strip(),fabricante=d.fabricante,lote_fabricante=d.lote_fabricante.strip(),validade=validade,carencia_dias=d.carencia_dias,quantidade=d.quantidade,unidade=d.unidade.strip())
    db.add(x)
    try: db.commit()
    except Exception: db.rollback();raise HTTPException(409,"Lote de fabricante já cadastrado para este produto.")
    db.refresh(x);return {"ok":True,"id":x.id}

@app.post("/api/gestao/sanidade/aplicacoes")
def registrar_aplicacao_sanitaria(d:AplicacaoSanitariaIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    l=db.query(MedicamentoLote).filter(
        MedicamentoLote.id==d.medicamento_lote_id,
        MedicamentoLote.fazenda_id==fazenda_id
    ).with_for_update().first()
    if not l: raise HTTPException(404,"Lote de medicamento não encontrado nesta propriedade.")
    data=_date(d.data_aplicacao)
    if data>data_atual_brasilia(): raise HTTPException(400,"Não é permitido registrar aplicação sanitária em data futura.")
    if l.validade<data: raise HTTPException(400,"Medicamento vencido na data da aplicação.")
    if l.unidade.strip().casefold()!=d.unidade.strip().casefold():
        raise HTTPException(400,"A unidade da dose deve ser igual à unidade cadastrada no estoque.")
    if float(l.quantidade)<d.dose: raise HTTPException(409,"Estoque insuficiente para a dose informada.")
    if d.animal_id and not db.query(AnimalLeite).filter(AnimalLeite.id==d.animal_id,AnimalLeite.fazenda_id==fazenda_id).first(): raise HTTPException(404,"Animal não encontrado nesta propriedade.")
    carencia=(data+timedelta(days=l.carencia_dias)) if l.carencia_dias is not None else None
    l.quantidade=float(l.quantidade)-d.dose
    x=AplicacaoSanitaria(fazenda_id=fazenda_id,animal_id=d.animal_id,medicamento_lote_id=l.id,diagnostico=d.diagnostico,protocolo=d.protocolo,dose=d.dose,unidade=d.unidade,via=d.via,data_aplicacao=data,carencia_ate=carencia,responsavel_tecnico=d.responsavel_tecnico,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id,"carencia_ate":carencia.isoformat() if carencia else None,"estoque_restante":float(l.quantidade)}

@app.get("/api/gestao/sanidade/medicamentos")
def listar_medicamentos_gestao(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    hoje=data_atual_brasilia()
    rows=db.query(MedicamentoLote).filter(
        MedicamentoLote.fazenda_id==fazenda_id,
        MedicamentoLote.quantidade>0
    ).order_by(MedicamentoLote.validade.asc(),MedicamentoLote.produto.asc()).all()
    return {"medicamentos":[{"id":x.id,"produto":x.produto,"lote":x.lote_fabricante,"quantidade":float(x.quantidade),"unidade":x.unidade,"validade":x.validade.isoformat(),"carencia_dias":x.carencia_dias,"vencido":x.validade<hoje} for x in rows]}


@app.get("/api/gestao/sanidade/alertas")
def alertas_sanidade(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db);hoje=data_atual_brasilia()
    lots=db.query(MedicamentoLote).filter(MedicamentoLote.fazenda_id==fazenda_id,MedicamentoLote.validade<=hoje+timedelta(days=60)).all()
    apps=db.query(AplicacaoSanitaria).filter(AplicacaoSanitaria.fazenda_id==fazenda_id,AplicacaoSanitaria.carencia_ate>=hoje).all()
    return {"lotes_proximos_validade":[{"id":x.id,"produto":x.produto,"lote":x.lote_fabricante,"validade":x.validade.isoformat(),"quantidade":float(x.quantidade)} for x in lots],"carencias_ativas":[{"id":x.id,"animal_id":x.animal_id,"diagnostico":x.diagnostico,"carencia_ate":x.carencia_ate.isoformat()} for x in apps]}

@app.post("/api/gestao/compras/cotacoes")
def criar_cotacao(d:CotacaoIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    x=CotacaoCompra(fazenda_id=fazenda_id,grupo_cotacao=d.grupo_cotacao.strip(),item=d.item.strip(),fornecedor=d.fornecedor.strip(),quantidade=d.quantidade,unidade=d.unidade,preco_total=d.preco_total,frete=d.frete,prazo_entrega_dias=d.prazo_entrega_dias,prazo_pagamento_dias=d.prazo_pagamento_dias,observacao=d.observacao,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id,"custo_unitario_entregue":round((d.preco_total+d.frete)/d.quantidade,4)}

@app.get("/api/gestao/compras/cotacoes/{grupo_cotacao}")
def comparar_cotacoes(grupo_cotacao:str,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db);rows=db.query(CotacaoCompra).filter(CotacaoCompra.fazenda_id==fazenda_id,CotacaoCompra.grupo_cotacao==grupo_cotacao).all()
    return {"grupo":grupo_cotacao,"cotacoes":sorted([{"id":x.id,"item":x.item,"fornecedor":x.fornecedor,"quantidade":float(x.quantidade),"unidade":x.unidade,"preco_total":float(x.preco_total),"frete":float(x.frete),"custo_unitario_entregue":round((float(x.preco_total)+float(x.frete))/float(x.quantidade),4),"prazo_entrega_dias":x.prazo_entrega_dias,"prazo_pagamento_dias":x.prazo_pagamento_dias} for x in rows],key=lambda x:x["custo_unitario_entregue"])}

@app.post("/api/gestao/recria/custos")
def criar_custo_recria(d:CustoRecriaIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    if not db.query(AnimalLeite).filter(AnimalLeite.id==d.animal_id,AnimalLeite.fazenda_id==fazenda_id).first(): raise HTTPException(404,"Animal não encontrado.")
    x=CustoRecria(fazenda_id=fazenda_id,animal_id=d.animal_id,fase=d.fase,categoria_custo=d.categoria_custo,descricao=d.descricao,valor=d.valor,data_custo=_date(d.data_custo),registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.get("/api/gestao/recria/resumo")
def resumo_recria(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    rows=db.query(CustoRecria).filter(CustoRecria.fazenda_id==fazenda_id).all();por={}
    for x in rows:
        k=str(x.animal_id);v=por.setdefault(k,{"animal_id":x.animal_id,"custo_acumulado":0.0,"quantidade_lancamentos":0,"fases":{}})
        v["custo_acumulado"]+=float(x.valor);v["quantidade_lancamentos"]+=1;v["fases"][x.fase]=v["fases"].get(x.fase,0)+float(x.valor)
    return {"animais":list(por.values()),"total_registrado":round(sum(v["custo_acumulado"] for v in por.values()),2),"observacao":"Custo acumulado considera apenas os custos lançados; não estima custos ausentes nem preço de mercado."}

@app.post("/api/financeiro/leite/recorrencias")
def criar_recorrencia(d:RecorrenciaIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    if d.tipo not in {"receita","despesa"} or d.periodicidade not in {"mensal","semanal","anual"}: raise HTTPException(400,"Tipo ou periodicidade inválidos.")
    x=RegraRecorrenciaFinanceira(fazenda_id=fazenda_id,tipo=d.tipo,categoria=d.categoria,descricao=d.descricao,valor=d.valor,periodicidade=d.periodicidade,proxima_data=_date(d.proxima_data),contraparte=d.contraparte,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.post("/api/financeiro/leite/recorrencias/{regra_id}/gerar")
def gerar_recorrencia(regra_id:int,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    r=db.query(RegraRecorrenciaFinanceira).filter(
        RegraRecorrenciaFinanceira.id==regra_id,
        RegraRecorrenciaFinanceira.fazenda_id==fazenda_id
    ).with_for_update().first()
    if not r: raise HTTPException(404,"Recorrência não encontrada nesta propriedade.")
    if not r.ativa: raise HTTPException(409,"Recorrência inativa.")
    if db.query(RecorrenciaFinanceiraExecucao).filter(
        RecorrenciaFinanceiraExecucao.regra_id==r.id,
        RecorrenciaFinanceiraExecucao.data_ocorrencia==r.proxima_data
    ).first():
        raise HTTPException(409,"Esta ocorrência da recorrência já foi gerada.")
    hoje=data_atual_brasilia()
    if r.proxima_data>hoje: raise HTTPException(409,"A próxima ocorrência ainda não venceu.")
    fechamento=db.query(FechamentoFinanceiro).filter(FechamentoFinanceiro.fazenda_id==fazenda_id,FechamentoFinanceiro.competencia==r.proxima_data.strftime("%Y-%m"),FechamentoFinanceiro.status=="fechado").first()
    if fechamento: raise HTTPException(423,"Competência fechada; reabra-a com autorização antes de lançar.")
    x=MovimentacaoFinanceiraLeite(fazenda_id=fazenda_id,tipo=r.tipo,categoria=r.categoria,descricao=r.descricao,valor=float(r.valor),data_movimento=r.proxima_data,status="previsto",contraparte=r.contraparte,registrado_por=usuario.id)
    if r.periodicidade=="semanal": r.proxima_data+=timedelta(days=7)
    elif r.periodicidade=="mensal":
        y,m=r.proxima_data.year,r.proxima_data.month+1
        if m==13:y,m=y+1,1
        r.proxima_data=r.proxima_data.replace(year=y,month=m,day=min(r.proxima_data.day,monthrange(y,m)[1]))
    else:r.proxima_data=r.proxima_data.replace(year=r.proxima_data.year+1)
    db.add(x)
    db.flush()
    db.add(RecorrenciaFinanceiraExecucao(
        fazenda_id=fazenda_id,
        regra_id=r.id,
        data_ocorrencia=x.data_movimento,
        movimentacao_id=x.id,
        registrado_por=usuario.id
    ))
    from sqlalchemy.exc import IntegrityError
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"A ocorrência já foi processada por outra sessão; atualize a recorrência.")
    db.refresh(x)
    return {"ok":True,"movimentacao_id":x.id,"proxima_data":r.proxima_data.isoformat()}

@app.post("/api/financeiro/leite/fechamentos/{competencia}")
def fechar_competencia(competencia:str,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    vinc=validar_acesso_leite(usuario,fazenda_id,db,True)
    if vinc.papel not in {"proprietario","administrador"}: raise HTTPException(403,"Somente proprietário ou administrador fecha competência.")
    try: datetime.strptime(competencia,"%Y-%m")
    except ValueError: raise HTTPException(400,"Competência deve estar em AAAA-MM.")
    x=db.query(FechamentoFinanceiro).filter(FechamentoFinanceiro.fazenda_id==fazenda_id,FechamentoFinanceiro.competencia==competencia).first()
    if x and x.status=="fechado": raise HTTPException(409,"Competência já está fechada.")
    if x:x.status="fechado";x.fechado_por=usuario.id;x.fechado_em=datetime.utcnow()
    else:x=FechamentoFinanceiro(fazenda_id=fazenda_id,competencia=competencia,status="fechado",fechado_por=usuario.id);db.add(x)
    db.add(RegistroAuditoria(fazenda_id=fazenda_id,ator_usuario_id=usuario.id,acao="competencia_fechada",entidade="fechamento_financeiro",detalhes=competencia))
    db.commit();return {"ok":True,"competencia":competencia,"status":"fechado"}

@app.post("/api/financeiro/leite/fechamentos/{competencia}/reabrir")
def reabrir_competencia(competencia:str,motivo:str,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    vinc=validar_acesso_leite(usuario,fazenda_id,db,True)
    if vinc.papel not in {"proprietario","administrador"}: raise HTTPException(403,"Somente proprietário ou administrador pode reabrir.")
    x=db.query(FechamentoFinanceiro).filter(FechamentoFinanceiro.fazenda_id==fazenda_id,FechamentoFinanceiro.competencia==competencia,FechamentoFinanceiro.status=="fechado").first()
    if not x: raise HTTPException(404,"Fechamento não encontrado.")
    if len(motivo.strip())<10: raise HTTPException(400,"Justificativa de reabertura deve ter pelo menos 10 caracteres.")
    x.status="reaberto";x.reaberto_por=usuario.id;x.reaberto_em=datetime.utcnow();x.motivo_reabertura=motivo.strip()
    db.add(RegistroAuditoria(fazenda_id=fazenda_id,ator_usuario_id=usuario.id,acao="competencia_reaberta",entidade="fechamento_financeiro",entidade_id=str(x.id),detalhes=motivo.strip()))
    db.commit();return {"ok":True,"competencia":competencia,"status":"reaberto"}

@app.get("/api/financeiro/leite/conciliacoes/pendentes")
def listar_movimentacoes_pendentes_conciliacao(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    conciliadas=db.query(ConciliacaoFinanceira.movimentacao_id).filter(
        ConciliacaoFinanceira.fazenda_id==fazenda_id
    )
    rows=db.query(MovimentacaoFinanceiraLeite).filter(
        MovimentacaoFinanceiraLeite.fazenda_id==fazenda_id,
        MovimentacaoFinanceiraLeite.status=="realizado",
        ~MovimentacaoFinanceiraLeite.id.in_(conciliadas)
    ).order_by(MovimentacaoFinanceiraLeite.data_movimento.desc()).limit(100).all()
    return {"movimentacoes":[{"id":x.id,"data":x.data_movimento.isoformat(),"tipo":x.tipo,"categoria":x.categoria,"descricao":x.descricao,"valor":float(x.valor),"contraparte":x.contraparte} for x in rows]}


@app.post("/api/financeiro/leite/conciliacoes")
def conciliar_movimentacao(movimentacao_id:int,data_extrato:str,valor_extrato:float,referencia_extrato:Optional[str]=None,fazenda_id:int=0,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    from math import isfinite
    if not isfinite(valor_extrato): raise HTTPException(400,"Valor do extrato deve ser um número finito.")
    m=db.query(MovimentacaoFinanceiraLeite).filter(
        MovimentacaoFinanceiraLeite.id==movimentacao_id,
        MovimentacaoFinanceiraLeite.fazenda_id==fazenda_id
    ).with_for_update().first()
    if not m: raise HTTPException(404,"Movimentação não encontrada nesta propriedade.")
    if m.status!="realizado": raise HTTPException(409,"Somente movimentações realizadas podem ser conciliadas.")
    exigir_competencia_aberta(db,fazenda_id,m.data_movimento)
    if abs(abs(float(m.valor))-abs(valor_extrato))>0.01: raise HTTPException(409,"Valor do extrato diverge do lançamento; confira antes de conciliar.")
    if db.query(ConciliacaoFinanceira).filter(ConciliacaoFinanceira.movimentacao_id==m.id).first(): raise HTTPException(409,"Movimentação já conciliada.")
    x=ConciliacaoFinanceira(fazenda_id=fazenda_id,movimentacao_id=m.id,data_extrato=_date(data_extrato),valor_extrato=valor_extrato,referencia_extrato=referencia_extrato,conciliado_por=usuario.id)
    db.add(x)
    from sqlalchemy.exc import IntegrityError
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Movimentação já conciliada por outra sessão.")
    return {"ok":True,"movimentacao_id":m.id,"conciliado":True}

@app.get("/api/pecuaria/leite/ranking-inteligente")
def ranking_inteligente(fazenda_id:int,criterio:str="volume",inicio:Optional[str]=None,fim:Optional[str]=None,lote_id:Optional[int]=None,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    criterios={"volume","media_dia","persistencia","sanidade","dias_lactacao","receita","margem"}
    if criterio not in criterios: raise HTTPException(400,"Critério de ranking inválido.")
    di=_date(inicio) if inicio else data_atual_brasilia()-timedelta(days=29);df=_date(fim) if fim else data_atual_brasilia()
    if df<di or (df-di).days>366: raise HTTPException(400,"Período inválido.")
    if lote_id and not db.query(LoteRebanho).filter(LoteRebanho.id==lote_id,LoteRebanho.fazenda_id==fazenda_id).first():raise HTTPException(404,"Lote não encontrado.")
    precos=db.query(PrecoLeiteRecebido).filter(PrecoLeiteRecebido.fazenda_id==fazenda_id,PrecoLeiteRecebido.competencia>=di.replace(day=1),PrecoLeiteRecebido.competencia<=df.replace(day=1)).all()
    den=sum(float(p.volume_litros) if p.volume_litros else 1 for p in precos)
    preco_medio=sum(float(p.preco_litro)*(float(p.volume_litros) if p.volume_litros else 1) for p in precos)/den if den else None
    animais=db.query(AnimalLeite).filter(AnimalLeite.fazenda_id==fazenda_id,AnimalLeite.ativo==1).all();out=[]
    for a in animais:
        lotes=db.query(AnimalLoteEvento).filter(AnimalLoteEvento.fazenda_id==fazenda_id,AnimalLoteEvento.animal_id==a.id,AnimalLoteEvento.data_entrada<=df).filter((AnimalLoteEvento.data_saida.is_(None))|(AnimalLoteEvento.data_saida>=di)).all()
        if lote_id and not any(x.lote_id==lote_id for x in lotes):continue
        vals=db.query(func.coalesce(func.sum(ProducaoLeite.litros),0),func.count(func.distinct(ProducaoLeite.data_producao))).filter(ProducaoLeite.fazenda_id==fazenda_id,ProducaoLeite.animal_id==a.id,ProducaoLeite.tipo_coleta=="individual",ProducaoLeite.data_producao>=di,ProducaoLeite.data_producao<=df).first()
        ev=db.query(func.count(EventoZootecnicoLeite.id)).filter(EventoZootecnicoLeite.fazenda_id==fazenda_id,EventoZootecnicoLeite.animal_id==a.id,EventoZootecnicoLeite.categoria=="sanidade",EventoZootecnicoLeite.data_evento>=di,EventoZootecnicoLeite.data_evento<=df).scalar() or 0
        parto=db.query(EventoZootecnicoLeite).filter(EventoZootecnicoLeite.fazenda_id==fazenda_id,EventoZootecnicoLeite.animal_id==a.id,EventoZootecnicoLeite.categoria=="reproducao",EventoZootecnicoLeite.data_evento<=df,func.lower(EventoZootecnicoLeite.evento).like("%parto%")).order_by(EventoZootecnicoLeite.data_evento.desc()).first()
        dias_lactacao=(df-parto.data_evento).days if parto else None
        custo_dieta=0.0;tem_dieta=False
        for vinculo in lotes:
            for dieta in db.query(DietaLote).filter(DietaLote.fazenda_id==fazenda_id,DietaLote.lote_id==vinculo.lote_id,DietaLote.vigencia_inicio<=df).filter((DietaLote.vigencia_fim.is_(None))|(DietaLote.vigencia_fim>=di)).all():
                ini=max(di,vinculo.data_entrada,dieta.vigencia_inicio);fim_v=min(df,vinculo.data_saida or df,dieta.vigencia_fim or df)
                dias=max(0,(fim_v-ini).days+1)
                if dias:
                    custo_dieta += max(0,float(dieta.quantidade_kg_dia-dieta.sobra_kg_dia))*float(dieta.custo_kg)/max(1,dieta.animais)*dias
                    tem_dieta=True
        total=float(vals[0] or 0);n=int(vals[1] or 0)
        receita=total*preco_medio if preco_medio is not None else None
        margem=receita-custo_dieta if receita is not None and tem_dieta else None
        out.append({"animal_id":a.id,"numero":a.numero,"apelido":a.apelido,"litros":round(total,2),"dias_com_registro":n,"media_por_dia_registrado":round(total/n,2) if n else None,"dias_em_lactacao":dias_lactacao,"eventos_sanitarios":ev,"preco_medio_leite":round(preco_medio,4) if preco_medio is not None else None,"receita_estimada":round(receita,2) if receita is not None else None,"custo_dieta_estimado":round(custo_dieta,2) if tem_dieta else None,"margem_apos_dieta_estimada":round(margem,2) if margem is not None else None})
    key={"volume":lambda x:x["litros"],"media_dia":lambda x:x["media_por_dia_registrado"] or -1,"persistencia":lambda x:x["dias_com_registro"],"sanidade":lambda x:-x["eventos_sanitarios"],"dias_lactacao":lambda x:x["dias_em_lactacao"] if x["dias_em_lactacao"] is not None else -1,"receita":lambda x:x["receita_estimada"] if x["receita_estimada"] is not None else -1,"margem":lambda x:x["margem_apos_dieta_estimada"] if x["margem_apos_dieta_estimada"] is not None else -1}[criterio]
    out.sort(key=key,reverse=True)
    return {"criterio":criterio,"lote_id":lote_id,"ranking":out,"observacao":"Receita usa preço médio registrado da propriedade. Margem após dieta só aparece quando há preço e dieta vigente atribuível ao lote. Persistência continua representada por dias com registro, não por curva de lactação; eventos sanitários são contagem, não gravidade."}

@app.get("/api/dashboard/variacoes")
def dashboard_variacoes(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    hoje=data_atual_brasilia();inicio=hoje-timedelta(days=6);ant_ini=hoje-timedelta(days=13);ant_fim=hoje-timedelta(days=7)
    def soma(model,field,di,df,**filters):
        q=db.query(func.coalesce(func.sum(field),0)).filter(model.fazenda_id==fazenda_id,model.data_producao>=di,model.data_producao<=df) if model is ProducaoLeite else db.query(func.coalesce(func.sum(field),0)).filter(model.fazenda_id==fazenda_id,model.data_movimento>=di,model.data_movimento<=df)
        for k,v in filters.items():q=q.filter(getattr(model,k)==v)
        return float(q.scalar() or 0)
    atual=soma(ProducaoLeite,ProducaoLeite.litros,inicio,hoje,tipo_coleta="individual");anterior=soma(ProducaoLeite,ProducaoLeite.litros,ant_ini,ant_fim,tipo_coleta="individual")
    rec=soma(MovimentacaoFinanceiraLeite,MovimentacaoFinanceiraLeite.valor,inicio,hoje,tipo="receita",status="realizado");des=soma(MovimentacaoFinanceiraLeite,MovimentacaoFinanceiraLeite.valor,inicio,hoje,tipo="despesa",status="realizado")
    def pct(a,b):return round((a-b)/b*100,2) if b else None
    return {"periodo_atual":{"inicio":inicio.isoformat(),"fim":hoje.isoformat()},"periodo_anterior":{"inicio":ant_ini.isoformat(),"fim":ant_fim.isoformat()},"producao_individual":{"atual":atual,"anterior":anterior,"variacao_percentual":pct(atual,anterior)},"financeiro":{"receitas_realizadas":rec,"despesas_realizadas":des,"saldo":round(rec-des,2)},"avisos":["Variações são descritivas; não atribuem causalidade.","Produção coletiva não é somada à individual para evitar dupla contagem."]}



# ============================================================
# SIMULADOR — COMPARAÇÃO OPERACIONAL E METAS REVERSAS
# ============================================================
class MetaReversaDados(BaseModel):
    meta_mensal: float = Field(gt=0)
    dias_operacao: int = Field(gt=0, le=31)
    vacas_lactacao: int = Field(gt=0)
    preco_litro: float = Field(gt=0)
    custo_fixo_mensal: float = Field(ge=0)
    custo_variavel_litro: float = Field(ge=0)
    producao_atual_litros_dia: float = Field(ge=0)

class CenarioOperacionalDados(BaseModel):
    nome: str
    litros_dia: float = Field(ge=0)
    preco_litro: float = Field(ge=0)
    custo_variavel_litro: float = Field(ge=0)
    custo_fixo_mensal: float = Field(ge=0)
    outros_custos_mensais: float = Field(default=0, ge=0)

@app.post("/api/simulador/meta-reversa")
def simulador_meta_reversa(d:MetaReversaDados,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    if d.preco_litro<=d.custo_variavel_litro:
        litros_necessarios=None
        aviso="Preço por litro precisa superar o custo variável por litro para existir ponto de cobertura finito."
    else:
        margem_litro=d.preco_litro-d.custo_variavel_litro
        litros_necessarios=(d.meta_mensal+d.custo_fixo_mensal)/(margem_litro*d.dias_operacao)
        aviso="Cálculo simplificado: não inclui depreciação, impostos, custo financeiro ou custos não informados."
    atual_resultado=(d.producao_atual_litros_dia*(d.preco_litro-d.custo_variavel_litro)*d.dias_operacao)-d.custo_fixo_mensal
    return {"meta_mensal":d.meta_mensal,"litros_dia_necessarios":round(litros_necessarios,2) if litros_necessarios is not None else None,"litros_dia_por_vaca":round(litros_necessarios/d.vacas_lactacao,2) if litros_necessarios is not None else None,"producao_atual_litros_dia":d.producao_atual_litros_dia,"diferenca_litros_dia":round(litros_necessarios-d.producao_atual_litros_dia,2) if litros_necessarios is not None else None,"resultado_mensal_estimado_atual":round(atual_resultado,2),"aviso":aviso}

@app.post("/api/simulador/comparar-cenarios")
def simulador_comparar_cenarios(cenarios:list[CenarioOperacionalDados],dias_operacao:int=30,fazenda_id:int=0,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    if not 2<=len(cenarios)<=5 or not 1<=dias_operacao<=31:
        raise HTTPException(400,"Informe de 2 a 5 cenários e de 1 a 31 dias.")
    resultados=[]
    for c in cenarios:
        receita=c.litros_dia*c.preco_litro*dias_operacao
        custo_variavel=c.litros_dia*c.custo_variavel_litro*dias_operacao
        resultado=receita-custo_variavel-c.custo_fixo_mensal-c.outros_custos_mensais
        resultados.append({"nome":c.nome,"receita_mensal":round(receita,2),"custo_variavel":round(custo_variavel,2),"custos_fixos_e_outros":round(c.custo_fixo_mensal+c.outros_custos_mensais,2),"resultado_estimado":round(resultado,2)})
    return {"dias_operacao":dias_operacao,"cenarios":resultados,"melhor_resultado":max(resultados,key=lambda x:x["resultado_estimado"])["nome"],"aviso":"Cenários matemáticos baseados exclusivamente nos parâmetros informados; não representam recomendação automática de descarte, compra ou troca de lote."}

@app.get("/api/gestao/contratos/alertas")
def alertas_contratos(fazenda_id:int,janela_dias:int=90,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    if not 1<=janela_dias<=365: raise HTTPException(400,"Janela deve estar entre 1 e 365 dias.")
    hoje=data_atual_brasilia()
    rows=db.query(ContratoRural).filter(ContratoRural.fazenda_id==fazenda_id,ContratoRural.status=="ativo",ContratoRural.fim<=hoje+timedelta(days=janela_dias)).order_by(ContratoRural.fim).all()
    return {"alertas":[{"id":x.id,"contraparte":x.contraparte,"tipo":x.tipo,"vencimento":x.fim.isoformat(),"dias_restantes":(x.fim-hoje).days} for x in rows]}

@app.get("/api/gestao/piquetes/alertas")
def alertas_piquetes(fazenda_id:int,descanso_minimo_dias:int=21,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    if not 1<=descanso_minimo_dias<=180: raise HTTPException(400,"Descanso mínimo deve estar entre 1 e 180 dias.")
    hoje=data_atual_brasilia();out=[]
    for p in db.query(Piquete).filter(Piquete.fazenda_id==fazenda_id,Piquete.ativo==True).all():
        ultimo=db.query(ManejoPiquete).filter(ManejoPiquete.fazenda_id==fazenda_id,ManejoPiquete.piquete_id==p.id,ManejoPiquete.tipo=="pastejo").order_by(ManejoPiquete.data_saida.desc()).first()
        if ultimo and ultimo.data_saida:
            descanso=(hoje-ultimo.data_saida).days
            out.append({"piquete_id":p.id,"piquete":p.nome,"dias_descanso":descanso,"referencia_descanso_dias":descanso_minimo_dias,"status":"janela_de_reentrada_atingida" if descanso>=descanso_minimo_dias else "em_descanso"})
    return {"piquetes":out,"aviso":"O descanso mínimo é parâmetro gerencial informado; o ponto real de entrada depende da espécie forrageira, clima, altura e avaliação técnica."}




@app.get("/api/pecuaria/leite/producao/sugestoes-assistidas")
def sugestoes_assistidas(fazenda_id:int,data_producao:str,sessao:str,tolerancia_pct:float=25,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    dia=_date(data_producao)
    if sessao not in {"manha","tarde","noite","unica"}: raise HTTPException(400,"Sessão inválida.")
    if not 5<=tolerancia_pct<=100: raise HTTPException(400,"Tolerância deve estar entre 5% e 100%.")
    animais=db.query(AnimalLeite).filter(AnimalLeite.fazenda_id==fazenda_id,AnimalLeite.ativo==1,AnimalLeite.situacao=="em_lactacao").order_by(AnimalLeite.numero).all()
    itens=[]
    for a in animais:
        historico=db.query(ProducaoLeite).filter(ProducaoLeite.fazenda_id==fazenda_id,ProducaoLeite.animal_id==a.id,ProducaoLeite.tipo_coleta=="individual",ProducaoLeite.sessao==sessao,ProducaoLeite.data_producao<dia).order_by(ProducaoLeite.data_producao.desc()).limit(7).all()
        atual=db.query(ProducaoLeite).filter(ProducaoLeite.fazenda_id==fazenda_id,ProducaoLeite.animal_id==a.id,ProducaoLeite.tipo_coleta=="individual",ProducaoLeite.sessao==sessao,ProducaoLeite.data_producao==dia).first()
        media=sum(float(x.litros) for x in historico)/len(historico) if historico else None
        atual_litros=float(atual.litros) if atual else None
        desvio=((atual_litros-media)/media*100) if atual_litros is not None and media else None
        desvio_relevante=desvio is not None and abs(desvio)>tolerancia_pct
        status="ja_lancado" if atual else "sem_historico" if media is None else "aguardando_conferencia"
        eventos=db.query(EventoZootecnicoLeite).filter(EventoZootecnicoLeite.fazenda_id==fazenda_id,EventoZootecnicoLeite.animal_id==a.id,EventoZootecnicoLeite.data_evento>=dia-timedelta(days=14),EventoZootecnicoLeite.data_evento<=dia).order_by(EventoZootecnicoLeite.data_evento.desc()).limit(5).all()
        itens.append({"animal_id":a.id,"numero":a.numero,"apelido":a.apelido,"media_referencia":round(media,2) if media is not None else None,"amostras_historico":len(historico),"litros_registrados":atual_litros,"desvio_percentual":round(desvio,1) if desvio is not None else None,"desvio_relevante":desvio_relevante,"status":status,"eventos_recentes":[{"categoria":e.categoria,"evento":e.evento,"data":e.data_evento.isoformat()} for e in eventos]})
    return {"data":dia.isoformat(),"sessao":sessao,"tolerancia_pct":tolerancia_pct,"itens":itens,"somente_previa":True,"aviso":"Sugestões são referências históricas. Confirmação humana é obrigatória; ausência de registro não é tratada como produção zero."}



class TurnoVinculadoIn(BaseModel):
    usuario_id: int
    funcao: str
    data_turno: str
    inicio: str
    fim: str
    status: str = "planejado"
    horas_extras: float = Field(default=0, ge=0)
    volume_litros: float = Field(default=0, ge=0)
    checklist: Optional[dict] = None

class BancoHorasIn(BaseModel):
    usuario_id: int
    data_lancamento: str
    tipo: str
    horas: float = Field(gt=0, le=24)
    motivo: str

@app.get("/api/gestao/equipe/colaboradores")
def listar_colaboradores_fazenda(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    rows=db.query(Usuario,VinculoFazenda).join(VinculoFazenda,VinculoFazenda.usuario_id==Usuario.id).filter(VinculoFazenda.fazenda_id==fazenda_id,VinculoFazenda.ativo==1).order_by(Usuario.nome).all()
    return {"colaboradores":[{"usuario_id":u.id,"nome":u.nome,"papel":v.papel} for u,v in rows]}

def turnos_se_sobrepoem(data_novo,inicio_novo,fim_novo,data_existente,inicio_existente,fim_existente):
    def minutos(hora):
        return int(hora[:2])*60+int(hora[3:])
    inicio_a,fim_a=minutos(inicio_novo),minutos(fim_novo)
    if fim_a<=inicio_a:fim_a+=1440
    deslocamento=(data_existente-data_novo).days*1440
    inicio_b,fim_b=deslocamento+minutos(inicio_existente),deslocamento+minutos(fim_existente)
    if fim_b<=inicio_b:fim_b+=1440
    return max(inicio_a,inicio_b)<min(fim_a,fim_b)


@app.post("/api/gestao/equipe/turnos-vinculados")
def criar_turno_vinculado(d:TurnoVinculadoIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    vinc=db.query(VinculoFazenda).filter(VinculoFazenda.fazenda_id==fazenda_id,VinculoFazenda.usuario_id==d.usuario_id,VinculoFazenda.ativo==1).first()
    if not vinc:raise HTTPException(404,"Colaborador não possui vínculo ativo com esta propriedade.")
    if not d.funcao.strip():raise HTTPException(400,"Informe a função do colaborador.")
    for h in (d.inicio,d.fim):
        try:datetime.strptime(h,"%H:%M")
        except ValueError:raise HTTPException(400,"Horários devem usar HH:MM.")
    if d.inicio==d.fim:raise HTTPException(400,"Turno não pode ter duração zero.")
    if d.status not in {"planejado","realizado","falta","folga"}:raise HTTPException(400,"Status de turno inválido.")
    if d.volume_litros>0 and d.status!="realizado":raise HTTPException(400,"Volume produzido só pode ser informado em turno realizado.")
    dia=_date(d.data_turno)
    dias_consulta=[dia-timedelta(days=1),dia,dia+timedelta(days=1)]
    existentes=db.query(TurnoEquipeVinculado).filter(
        TurnoEquipeVinculado.fazenda_id==fazenda_id,
        TurnoEquipeVinculado.usuario_id==d.usuario_id,
        TurnoEquipeVinculado.data_turno.in_(dias_consulta),
        TurnoEquipeVinculado.status!="folga"
    ).all()
    for anterior in existentes:
        if turnos_se_sobrepoem(dia,d.inicio,d.fim,anterior.data_turno,anterior.inicio,anterior.fim):
            raise HTTPException(409,"Turno sobreposto para este colaborador.")
    x=TurnoEquipeVinculado(fazenda_id=fazenda_id,usuario_id=d.usuario_id,funcao=d.funcao.strip(),data_turno=dia,inicio=d.inicio,fim=d.fim,status=d.status,horas_extras=d.horas_extras,volume_litros=d.volume_litros,checklist_json=json.dumps(d.checklist,ensure_ascii=False) if d.checklist else None,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.post("/api/gestao/equipe/banco-horas")
def registrar_banco_horas(d:BancoHorasIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    if d.tipo not in {"credito","debito"}:
        raise HTTPException(400,"Tipo deve ser crédito ou débito.")
    if len(d.motivo.strip())<3:
        raise HTTPException(400,"Informe o motivo do lançamento.")
    vinc=db.query(VinculoFazenda).filter(
        VinculoFazenda.fazenda_id==fazenda_id,
        VinculoFazenda.usuario_id==d.usuario_id,
        VinculoFazenda.ativo==1
    ).first()
    if not vinc:
        raise HTTPException(404,"Colaborador não possui vínculo ativo com esta propriedade.")
    x=LancamentoBancoHoras(
        fazenda_id=fazenda_id,
        usuario_id=d.usuario_id,
        data_lancamento=_date(d.data_lancamento),
        tipo=d.tipo,
        horas=d.horas,
        motivo=d.motivo.strip(),
        registrado_por=usuario.id
    )
    db.add(x)
    db.commit()
    db.refresh(x)
    return {"ok":True,"id":x.id}

@app.get("/api/gestao/equipe/banco-horas")
def consultar_banco_horas(fazenda_id:int,inicio:str,fim:str,usuario_id:Optional[int]=None,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    di,df=_date(inicio),_date(fim)
    if df<di or (df-di).days>366:
        raise HTTPException(400,"Período inválido.")
    q=db.query(LancamentoBancoHoras,Usuario).join(
        Usuario,Usuario.id==LancamentoBancoHoras.usuario_id
    ).filter(
        LancamentoBancoHoras.fazenda_id==fazenda_id,
        LancamentoBancoHoras.data_lancamento>=di,
        LancamentoBancoHoras.data_lancamento<=df
    )
    if usuario_id is not None:
        q=q.filter(LancamentoBancoHoras.usuario_id==usuario_id)
    rows=q.order_by(LancamentoBancoHoras.data_lancamento.desc(),Usuario.nome).all()
    saldos={}
    lancamentos=[]
    for x,u in rows:
        item=saldos.setdefault(u.id,{"usuario_id":u.id,"colaborador":u.nome,"creditos":0.0,"debitos":0.0,"saldo_horas":0.0})
        horas=float(x.horas)
        item["creditos" if x.tipo=="credito" else "debitos"]+=horas
        item["saldo_horas"]+=horas if x.tipo=="credito" else -horas
        lancamentos.append({"id":x.id,"usuario_id":u.id,"colaborador":u.nome,"data":x.data_lancamento.isoformat(),"tipo":x.tipo,"horas":horas,"motivo":x.motivo})
    for item in saldos.values():
        for campo in ("creditos","debitos","saldo_horas"):
            item[campo]=round(item[campo],2)
    return {"periodo":{"inicio":di.isoformat(),"fim":df.isoformat()},"saldos":list(saldos.values()),"lancamentos":lancamentos}

@app.get("/api/gestao/equipe/turnos-vinculados")
def listar_turnos_vinculados(fazenda_id:int,inicio:str,fim:str,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db);di,df=_date(inicio),_date(fim)
    rows=db.query(TurnoEquipeVinculado,Usuario).join(Usuario,Usuario.id==TurnoEquipeVinculado.usuario_id).filter(TurnoEquipeVinculado.fazenda_id==fazenda_id,TurnoEquipeVinculado.data_turno>=di,TurnoEquipeVinculado.data_turno<=df).order_by(TurnoEquipeVinculado.data_turno,TurnoEquipeVinculado.inicio).all()
    turnos=[]
    for x,u in rows:
        hi=datetime.strptime(x.inicio,"%H:%M");hf=datetime.strptime(x.fim,"%H:%M")
        duracao=(hf-hi).total_seconds()/3600
        if duracao<=0:duracao+=24
        litros=float(x.volume_litros or 0)
        turnos.append({"id":x.id,"usuario_id":u.id,"colaborador":u.nome,"funcao":x.funcao,"data":x.data_turno.isoformat(),"inicio":x.inicio,"fim":x.fim,"status":x.status,"horas_turno":round(duracao,2),"horas_extras":float(x.horas_extras),"volume_litros":litros,"litros_por_hora":round(litros/duracao,2) if litros else None,"checklist":json.loads(x.checklist_json) if x.checklist_json else None})
    return {"turnos":turnos}


# ============================================================
# CICLO 2 — ESTOQUE, COMPRAS NORMALIZADAS, RECRIA E GOVERNANÇA
# ============================================================
class EstoqueItemIn(BaseModel):
    nome: str
    categoria: str
    unidade: str
    saldo_inicial: float = Field(default=0, ge=0)
    estoque_minimo: float = Field(default=0, ge=0)
    consumo_medio_diario: float = Field(default=0, ge=0)

class EstoqueMovimentoIn(BaseModel):
    tipo: str
    quantidade: float = Field(ge=0)
    data_movimento: str
    documento: Optional[str] = None
    observacao: Optional[str] = None

class CotacaoComparativaIn(BaseModel):
    grupo: str
    item: str
    fornecedor: str
    quantidade_comercial: float = Field(gt=0)
    unidade_comercial: str
    unidade_util: str
    fator_unidade_util: float = Field(gt=0)
    preco_total: float = Field(ge=0)
    frete: float = Field(default=0, ge=0)
    prazo_entrega_dias: int = Field(default=0, ge=0)
    prazo_pagamento_dias: int = Field(default=0, ge=0)

class ReferenciaReposicaoIn(BaseModel):
    categoria: str
    valor_referencia: float = Field(gt=0)
    data_referencia: str
    fonte: str
    observacao: Optional[str] = None

class ProtocoloIn(BaseModel):
    nome: str
    diagnostico_alvo: str
    orientacao: str
    responsavel_tecnico: str

class AnexoOcorrenciaIn(BaseModel):
    url: str
    descricao: Optional[str] = None

class FichaLoteItem(BaseModel):
    animal_id: int
    campos: dict

class FichasLoteIn(BaseModel):
    itens: list[FichaLoteItem] = Field(min_length=1, max_length=100)

class SimulacaoManterSubstituirIn(BaseModel):
    litros_dia_atual: float = Field(ge=0)
    preco_litro: float = Field(gt=0)
    custo_variavel_litro: float = Field(ge=0)
    custo_fixo_mensal_atual: float = Field(ge=0)
    manutencao_mensal_atual: float = Field(default=0, ge=0)
    litros_dia_substituto: float = Field(ge=0)
    custo_variavel_litro_substituto: float = Field(ge=0)
    custo_aquisicao: float = Field(ge=0)
    valor_residual_atual: float = Field(default=0, ge=0)
    custo_mensal_adicional_substituto: float = Field(default=0, ge=0)
    horizonte_meses: int = Field(default=12, ge=1, le=60)

@app.post("/api/gestao/estoque/itens")
def criar_item_estoque(d:EstoqueItemIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    x=ItemEstoqueRural(fazenda_id=fazenda_id,nome=d.nome.strip(),categoria=d.categoria.strip(),unidade=d.unidade.strip(),saldo_atual=d.saldo_inicial,estoque_minimo=d.estoque_minimo,consumo_medio_diario=d.consumo_medio_diario)
    from sqlalchemy.exc import IntegrityError
    db.add(x)
    try:
        db.flush()
        if d.saldo_inicial>0:
            db.add(MovimentoEstoqueRural(fazenda_id=fazenda_id,item_id=x.id,tipo="entrada",quantidade=d.saldo_inicial,data_movimento=data_atual_brasilia(),registrado_por=usuario.id,observacao="Saldo inicial"))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,"Item já cadastrado com esta unidade.")
    db.refresh(x)
    return {"ok":True,"id":x.id}

@app.get("/api/gestao/estoque")
def listar_estoque(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    rows=db.query(ItemEstoqueRural).filter(ItemEstoqueRural.fazenda_id==fazenda_id,ItemEstoqueRural.ativo==True).order_by(ItemEstoqueRural.nome).all()
    saida=[]
    for x in rows:
        saldo=float(x.saldo_atual);consumo=float(x.consumo_medio_diario)
        dias=saldo/consumo if consumo>0 else None
        saida.append({"id":x.id,"nome":x.nome,"categoria":x.categoria,"unidade":x.unidade,"saldo":saldo,"estoque_minimo":float(x.estoque_minimo),"consumo_medio_diario":consumo,"dias_cobertura":round(dias,1) if dias is not None else None,"alerta_reposicao":saldo<=float(x.estoque_minimo) or (dias is not None and dias<=14)})
    return {"itens":saida}

@app.post("/api/gestao/estoque/{item_id}/movimentos")
def movimentar_estoque(item_id:int,d:EstoqueMovimentoIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,escrita=True)
    x=db.query(ItemEstoqueRural).filter(
        ItemEstoqueRural.id==item_id,
        ItemEstoqueRural.fazenda_id==fazenda_id,
        ItemEstoqueRural.ativo==True
    ).with_for_update().first()
    if not x: raise HTTPException(404,"Item de estoque não encontrado nesta propriedade.")
    if d.tipo not in {"entrada","saida","ajuste"}: raise HTTPException(400,"Tipo deve ser entrada, saída ou ajuste.")
    if d.tipo!="ajuste" and d.quantidade<=0: raise HTTPException(400,"Entrada e saída exigem quantidade maior que zero.")
    data=_date(d.data_movimento);saldo=float(x.saldo_atual)
    novo=saldo+d.quantidade if d.tipo=="entrada" else saldo-d.quantidade if d.tipo=="saida" else d.quantidade
    if novo<0: raise HTTPException(409,"Movimento deixaria o estoque negativo.")
    x.saldo_atual=novo
    m=MovimentoEstoqueRural(fazenda_id=fazenda_id,item_id=x.id,tipo=d.tipo,quantidade=d.quantidade,data_movimento=data,documento=d.documento,observacao=d.observacao,registrado_por=usuario.id)
    db.add(m);db.add(RegistroAuditoria(fazenda_id=fazenda_id,ator_usuario_id=usuario.id,acao="estoque_movimentado",entidade="item_estoque",entidade_id=str(x.id),detalhes=f"{d.tipo}:{d.quantidade} {x.unidade}"));db.commit()
    return {"ok":True,"saldo_atual":novo}

@app.post("/api/gestao/compras/cotacoes-normalizadas")
def criar_cotacao_normalizada(d:CotacaoComparativaIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    x=CotacaoComparativa(fazenda_id=fazenda_id,grupo=d.grupo.strip(),item=d.item.strip(),fornecedor=d.fornecedor.strip(),quantidade_comercial=d.quantidade_comercial,unidade_comercial=d.unidade_comercial.strip(),unidade_util=d.unidade_util.strip(),fator_unidade_util=d.fator_unidade_util,preco_total=d.preco_total,frete=d.frete,prazo_entrega_dias=d.prazo_entrega_dias,prazo_pagamento_dias=d.prazo_pagamento_dias,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x)
    return {"ok":True,"id":x.id,"unidades_uteis":round(d.quantidade_comercial*d.fator_unidade_util,6),"custo_por_unidade_util":round((d.preco_total+d.frete)/(d.quantidade_comercial*d.fator_unidade_util),6)}

@app.get("/api/gestao/compras/cotacoes-normalizadas/{grupo}")
def comparar_cotacoes_normalizadas(grupo:str,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    rows=db.query(CotacaoComparativa).filter(CotacaoComparativa.fazenda_id==fazenda_id,CotacaoComparativa.grupo==grupo).all()
    out=[]
    if len({(x.item.strip().casefold(),x.unidade_util.strip().casefold()) for x in rows})>1:
        raise HTTPException(409,"O grupo contém itens ou unidades úteis diferentes. Separe as comparações por item e unidade útil.")
    for x in rows:
        unidades=float(x.quantidade_comercial)*float(x.fator_unidade_util)
        out.append({"id":x.id,"fornecedor":x.fornecedor,"item":x.item,"unidades_uteis":round(unidades,6),"unidade_comercial":x.unidade_comercial,"unidade_util":x.unidade_util,"custo_por_unidade_util":round((float(x.preco_total)+float(x.frete))/unidades,6),"prazo_entrega_dias":x.prazo_entrega_dias,"prazo_pagamento_dias":x.prazo_pagamento_dias})
    out.sort(key=lambda x:x["custo_por_unidade_util"])
    itens=db.query(ItemEstoqueRural).filter(ItemEstoqueRural.fazenda_id==fazenda_id,ItemEstoqueRural.ativo==True).all()
    alertas=[]
    for i in itens:
        if i.consumo_medio_diario and float(i.consumo_medio_diario)>0:
            dias=float(i.saldo_atual)/float(i.consumo_medio_diario)
            relacionadas=[x for x in out if x["item"].strip().casefold()==i.nome.strip().casefold()]
            risco=[x for x in relacionadas if dias<=x["prazo_entrega_dias"]]
            if risco:
                alertas.append({"item":i.nome,"dias_cobertura":round(dias,1),"fornecedores_com_risco":[x["fornecedor"] for x in risco],"alerta":"Estoque pode acabar antes do prazo de entrega de uma ou mais cotações."})
    return {"grupo":grupo,"cotacoes":out,"alertas_estoque":alertas,"observacao":"A comparação só é válida se o fator de unidade útil representar a mesma base física/nutricional entre fornecedores."}

@app.post("/api/gestao/recria/referencia-reposicao")
def salvar_referencia_reposicao(d:ReferenciaReposicaoIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    x=ReferenciaReposicao(fazenda_id=fazenda_id,categoria=d.categoria.strip(),valor_referencia=d.valor_referencia,data_referencia=_date(d.data_referencia),fonte=d.fonte.strip(),observacao=d.observacao,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.get("/api/gestao/recria/comparativo")
def comparar_recria_com_reposicao(fazenda_id:int,categoria:str="Novilha",usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    refs=db.query(ReferenciaReposicao).filter(ReferenciaReposicao.fazenda_id==fazenda_id,ReferenciaReposicao.categoria==categoria).order_by(ReferenciaReposicao.data_referencia.desc()).all()
    ref=refs[0] if refs else None
    rows=db.query(CustoRecria).filter(CustoRecria.fazenda_id==fazenda_id).order_by(CustoRecria.data_custo.asc(),CustoRecria.id.asc()).all()
    por={}
    for x in rows:
        item=por.setdefault(x.animal_id,{"animal_id":x.animal_id,"custo_acumulado":0.0,"fases":{},"fase_atual":None,"ultima_data_custo":None})
        item["custo_acumulado"]+=float(x.valor)
        item["fases"][x.fase]=item["fases"].get(x.fase,0)+float(x.valor)
        item["fase_atual"]=x.fase
        item["ultima_data_custo"]=x.data_custo.isoformat()
    elegiveis=[item for item in por.values() if (item["fase_atual"] or "").strip().casefold()==categoria.strip().casefold()]
    for item in elegiveis:
        item["diferenca_vs_reposicao"]=round(float(ref.valor_referencia)-item["custo_acumulado"],2) if ref else None
        item["referencia_data"]=ref.data_referencia.isoformat() if ref else None
        item["referencia_fonte"]=ref.fonte if ref else None
    return {"categoria_referencia":categoria,"referencia_reposicao":float(ref.valor_referencia) if ref else None,"animais":elegiveis,"animais_com_custos_registrados":len(por),"animais_na_fase_comparada":len(elegiveis),"aviso":"Somente animais cuja última fase registrada corresponde à categoria selecionada são comparados. Comparação nominal; não representa valor patrimonial contábil. Custos indiretos, mortalidade, custo de oportunidade e estado sanitário precisam ser considerados à parte."}

@app.post("/api/gestao/sanidade/protocolos")
def criar_protocolo(d:ProtocoloIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    if len(d.orientacao.strip())<20: raise HTTPException(400,"Descreva o protocolo com informações suficientes.")
    x=ProtocoloSanitario(fazenda_id=fazenda_id,nome=d.nome.strip(),diagnostico_alvo=d.diagnostico_alvo.strip(),orientacao=d.orientacao.strip(),responsavel_tecnico=d.responsavel_tecnico.strip())
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.get("/api/gestao/sanidade/protocolos")
def listar_protocolos(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    rows=db.query(ProtocoloSanitario).filter(ProtocoloSanitario.fazenda_id==fazenda_id,ProtocoloSanitario.ativo==True).order_by(ProtocoloSanitario.nome).all()
    return {"protocolos":[{"id":x.id,"nome":x.nome,"diagnostico_alvo":x.diagnostico_alvo,"orientacao":x.orientacao,"responsavel_tecnico":x.responsavel_tecnico} for x in rows]}

@app.post("/api/operacional/ocorrencias/{ocorrencia_id}/anexos")
def anexar_evidencia_ocorrencia(ocorrencia_id:int,d:AnexoOcorrenciaIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True);_farm_item(db,OcorrenciaCampo,ocorrencia_id,fazenda_id)
    if not d.url.startswith("https://"): raise HTTPException(400,"A evidência deve estar em endereço HTTPS.")
    x=AnexoOcorrenciaCampo(fazenda_id=fazenda_id,ocorrencia_id=ocorrencia_id,url=d.url,descricao=d.descricao,registrado_por=usuario.id)
    db.add(x);db.commit();db.refresh(x);return {"ok":True,"id":x.id}

@app.get("/api/operacional/ocorrencias/{ocorrencia_id}/anexos")
def listar_anexos_ocorrencia(ocorrencia_id:int,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db);_farm_item(db,OcorrenciaCampo,ocorrencia_id,fazenda_id)
    rows=db.query(AnexoOcorrenciaCampo).filter(AnexoOcorrenciaCampo.fazenda_id==fazenda_id,AnexoOcorrenciaCampo.ocorrencia_id==ocorrencia_id).all()
    return {"anexos":[{"id":x.id,"url":x.url,"descricao":x.descricao} for x in rows]}

@app.post("/api/pecuaria/leite/animais/fichas/lote")
def atualizar_fichas_em_lote(d:FichasLoteIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    ids=[x.animal_id for x in d.itens]
    if len(ids)!=len(set(ids)): raise HTTPException(400,"Animal repetido no lote de atualização.")
    animais=db.query(AnimalLeite).filter(AnimalLeite.fazenda_id==fazenda_id,AnimalLeite.ativo==1,AnimalLeite.id.in_(ids)).all()
    if len(animais)!=len(ids): raise HTTPException(404,"Um ou mais animais não pertencem à propriedade.")
    permitidos={"apelido","data_nascimento","situacao","sexo","raca","identificador_externo","tipo_identificador","origem","data_entrada","nome_pai","nome_mae","peso_kg","observacoes"}
    for item in d.itens:
        if not item.campos or set(item.campos)-permitidos: raise HTTPException(400,"Campo vazio ou não permitido na atualização em lote.")
        a=next(x for x in animais if x.id==item.animal_id);v=item.campos
        if "data_nascimento" in v:
            nascimento=_parse_data_opcional(v["data_nascimento"],"data de nascimento")
            if nascimento and nascimento>data_atual_brasilia(): raise HTTPException(400,"Nascimento no futuro.")
            a.data_nascimento=nascimento
        if "apelido" in v:a.apelido=(v["apelido"] or "").strip() or None
        if "situacao" in v:
            if v["situacao"] not in {"em_lactacao","seca_apartada","novilha","bezerra","outro"}: raise HTTPException(400,"Situação inválida.")
            if a.situacao!=v["situacao"]:
                db.add(SituacaoAnimalEvento(fazenda_id=fazenda_id,animal_id=a.id,situacao_anterior=a.situacao,situacao_nova=v["situacao"],data_inicio=data_atual_brasilia(),motivo="Atualização cadastral em lote",registrado_por=usuario.id));a.situacao=v["situacao"]
        ficha=db.query(FichaAnimalLeite).filter(FichaAnimalLeite.fazenda_id==fazenda_id,FichaAnimalLeite.animal_id==a.id).first()
        campos_ficha={"sexo","raca","identificador_externo","tipo_identificador","origem","data_entrada","nome_pai","nome_mae","peso_kg","observacoes"}
        if set(v)&campos_ficha and not ficha:ficha=FichaAnimalLeite(fazenda_id=fazenda_id,animal_id=a.id);db.add(ficha)
        if ficha:
            for campo in campos_ficha & set(v):
                valor=v[campo]
                if campo=="data_entrada":
                    valor=_parse_data_opcional(valor,"data de entrada")
                    if valor and valor>data_atual_brasilia(): raise HTTPException(400,"Data de entrada no futuro.")
                elif campo=="peso_kg":
                    valor=float(valor) if valor not in (None,"") else None
                    if valor is not None and not 0<valor<=2000: raise HTTPException(400,"Peso inválido.")
                else: valor=(valor or "").strip() or None
                setattr(ficha,campo,valor)
    db.add(RegistroAuditoria(fazenda_id=fazenda_id,ator_usuario_id=usuario.id,acao="fichas_atualizadas_em_lote",entidade="ficha_animal_leite",detalhes="Animais: "+",".join(map(str,ids))))
    db.commit();return {"ok":True,"atualizados":len(ids),"animal_ids":ids}

@app.post("/api/simulador/manter-vs-substituir")
def simulador_manter_vs_substituir(d:SimulacaoManterSubstituirIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    margem_atual=d.litros_dia_atual*(d.preco_litro-d.custo_variavel_litro)
    margem_novo=d.litros_dia_substituto*(d.preco_litro-d.custo_variavel_litro_substituto)
    manter_mensal=margem_atual*30-d.custo_fixo_mensal_atual-d.manutencao_mensal_atual
    substituir_mensal=margem_novo*30-d.custo_fixo_mensal_atual-d.custo_mensal_adicional_substituto
    linhas=[]
    for meses in sorted(set([d.horizonte_meses,12,24,36])):
        meses=min(meses,60)
        manter=manter_mensal*meses
        substituir=substituir_mensal*meses-d.custo_aquisicao+d.valor_residual_atual
        linhas.append({"meses":meses,"resultado_operacional_manter":round(manter,2),"resultado_liquido_substituir":round(substituir,2),"vantagem_substituir":round(substituir-manter,2)})
    return {"cenarios":linhas,"resultado_mensal_manter":round(manter_mensal,2),"resultado_mensal_substituir":round(substituir_mensal,2),"aviso":"Modelo simplificado. Confirme vida útil, financiamento, impostos, valor residual, custos de transação e riscos zootécnicos antes de decidir."}

@app.get("/api/dashboard/variacoes-executivas")
def dashboard_variacoes_executivas(fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    hoje=data_atual_brasilia()
    def bloco(dias):
        inicio=hoje-timedelta(days=dias-1);ant_fim=inicio-timedelta(days=1);ant_ini=ant_fim-timedelta(days=dias-1)
        def prod(di,df,tipo):
            return float(db.query(func.coalesce(func.sum(ProducaoLeite.litros),0)).filter(ProducaoLeite.fazenda_id==fazenda_id,ProducaoLeite.tipo_coleta==tipo,ProducaoLeite.data_producao>=di,ProducaoLeite.data_producao<=df).scalar() or 0)
        atual_i,anterior_i=prod(inicio,hoje,"individual"),prod(ant_ini,ant_fim,"individual")
        atual_c,anterior_c=prod(inicio,hoje,"lote"),prod(ant_ini,ant_fim,"lote")
        def fin(di,df,tipo):
            return float(db.query(func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor),0)).filter(MovimentacaoFinanceiraLeite.fazenda_id==fazenda_id,MovimentacaoFinanceiraLeite.tipo==tipo,MovimentacaoFinanceiraLeite.status=="realizado",MovimentacaoFinanceiraLeite.data_movimento>=di,MovimentacaoFinanceiraLeite.data_movimento<=df).scalar() or 0)
        receita,receita_ant=fin(inicio,hoje,"receita"),fin(ant_ini,ant_fim,"receita")
        despesa,despesa_ant=fin(inicio,hoje,"despesa"),fin(ant_ini,ant_fim,"despesa")
        def categorias(di,df):
            return db.query(MovimentacaoFinanceiraLeite.categoria,func.coalesce(func.sum(MovimentacaoFinanceiraLeite.valor),0).label("total")).filter(
                MovimentacaoFinanceiraLeite.fazenda_id==fazenda_id,
                MovimentacaoFinanceiraLeite.tipo=="despesa",
                MovimentacaoFinanceiraLeite.status=="realizado",
                MovimentacaoFinanceiraLeite.data_movimento>=di,
                MovimentacaoFinanceiraLeite.data_movimento<=df
            ).group_by(MovimentacaoFinanceiraLeite.categoria).order_by(func.sum(MovimentacaoFinanceiraLeite.valor).desc()).limit(5).all()
        cat_atual={x.categoria:float(x.total or 0) for x in categorias(inicio,hoje)}
        cat_ant={x.categoria:float(x.total or 0) for x in categorias(ant_ini,ant_fim)}
        categorias_top=[{"categoria":k,"atual":v,"anterior":cat_ant.get(k,0.0),"participacao_pct":round(v/despesa*100,2) if despesa else 0,"variacao_pct":round((v-cat_ant.get(k,0.0))/cat_ant[k]*100,2) if cat_ant.get(k,0.0)>0 else None} for k,v in cat_atual.items()]
        precos=db.query(PrecoLeiteRecebido).filter(PrecoLeiteRecebido.fazenda_id==fazenda_id,PrecoLeiteRecebido.competencia>=inicio.replace(day=1),PrecoLeiteRecebido.competencia<=hoje.replace(day=1)).all()
        precos_ant=db.query(PrecoLeiteRecebido).filter(PrecoLeiteRecebido.fazenda_id==fazenda_id,PrecoLeiteRecebido.competencia>=ant_ini.replace(day=1),PrecoLeiteRecebido.competencia<=ant_fim.replace(day=1)).all()
        def pm(ps):
            den=sum(float(x.volume_litros) if x.volume_litros else 1 for x in ps)
            return sum(float(x.preco_litro)*(float(x.volume_litros) if x.volume_litros else 1) for x in ps)/den if den else None
        pi,pa=pm(precos),pm(precos_ant)
        def pct(a,b):return round((a-b)/b*100,2) if b else None
        meses_atual={x.competencia for x in precos}
        meses_ant={x.competencia for x in precos_ant}
        preco_comparavel=bool(pi is not None and pa is not None and not (meses_atual & meses_ant))
        if atual_c or anterior_c:
            volume_atual,volume_ant,base_volume=atual_c,anterior_c,"coletiva"
        else:
            volume_atual,volume_ant,base_volume=atual_i,anterior_i,"individual"
        preco_referencia=pa if pa is not None else pi
        volume_factor=(volume_atual-volume_ant)*preco_referencia if preco_referencia is not None else None
        price_factor=volume_atual*(pi-pa) if preco_comparavel else None
        avisos=[
            "Individual e coletiva são apresentados separadamente e não somados.",
            "A decomposição usa somente uma base de produção por vez (coletiva quando disponível; caso contrário, individual).",
            "A decomposição é estimativa com preço médio cadastrado; não substitui conciliação de notas."
        ]
        if pi is None or pa is None:
            avisos.append("Preço recebido ausente em uma das janelas; efeito de preço indisponível.")
        elif meses_atual & meses_ant:
            avisos.append("Preço recebido é registrado por competência mensal e as janelas compartilham competência; não há base para separar o efeito de preço.")
        elif len(precos)<2 or len(precos_ant)<2:
            avisos.append("Amostra de preço pequena; efeito calculado com os registros disponíveis e deve ser interpretado com cautela.")
        else:
            avisos.append("Preço comparado com registros suficientes e competências distintas.")
        return {"dias":dias,"periodo_atual":{"inicio":inicio.isoformat(),"fim":hoje.isoformat()},"periodo_anterior":{"inicio":ant_ini.isoformat(),"fim":ant_fim.isoformat()},"producao":{"individual":{"atual":atual_i,"anterior":anterior_i,"variacao_pct":pct(atual_i,anterior_i)},"coletiva":{"atual":atual_c,"anterior":anterior_c,"variacao_pct":pct(atual_c,anterior_c)}},"financeiro":{"receitas_realizadas":{"atual":receita,"anterior":receita_ant,"variacao_pct":pct(receita,receita_ant)},"despesas_realizadas":{"atual":despesa,"anterior":despesa_ant,"variacao_pct":pct(despesa,despesa_ant)},"despesas_por_categoria":categorias_top,"saldo_atual":round(receita-despesa,2)},"preco_leite":{"atual":pi,"anterior":pa,"amostras_atual":len(precos),"amostras_anterior":len(precos_ant),"comparavel":preco_comparavel,"variacao_pct":pct(pi,pa) if preco_comparavel else None},"decomposicao_receita_leite_estimada":{"base_volume":base_volume,"efeito_volume":round(volume_factor,2) if volume_factor is not None else None,"efeito_preco":round(price_factor,2) if price_factor is not None else None},"avisos":avisos}
    return {"7_dias":bloco(7),"30_dias":bloco(30)}




class PrevisaoCompraIn(BaseModel):
    data_prevista: str
    categoria_financeira: str = "Compras de insumos"

@app.post("/api/gestao/compras/cotacoes-normalizadas/{cotacao_id}/previsao-financeira")
def gerar_previsao_compra(cotacao_id:int,d:PrevisaoCompraIn,fazenda_id:int,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db,True)
    q=_farm_item(db,CotacaoComparativa,cotacao_id,fazenda_id)
    data=_date(d.data_prevista)
    if data<q.criado_em.date(): raise HTTPException(400,"Data prevista não pode anteceder a cotação.")
    valor=float(q.preco_total)+float(q.frete)
    x=MovimentacaoFinanceiraLeite(fazenda_id=fazenda_id,tipo="despesa",categoria=d.categoria_financeira,descricao="Compra prevista: "+q.item+" — "+q.fornecedor,valor=valor,data_movimento=data,status="previsto",contraparte=q.fornecedor,registrado_por=usuario.id)
    exigir_competencia_aberta(db,fazenda_id,data)
    db.add(x);db.commit();db.refresh(x)
    return {"ok":True,"movimentacao_id":x.id,"valor_previsto":valor,"data_prevista":data.isoformat()}



@app.post("/api/simulador/cenarios-automaticos")
def simulador_cenarios_automaticos(base:CenarioOperacionalDados,fazenda_id:int,dias_operacao:int=30,volume_conservador_pct:float=10,preco_conservador_pct:float=5,custo_conservador_pct:float=8,volume_otimista_pct:float=10,preco_otimista_pct:float=3,custo_otimista_pct:float=5,usuario:Usuario=Depends(obter_usuario_atual),db:Session=Depends(get_db)):
    validar_acesso_leite(usuario,fazenda_id,db)
    if not 1<=dias_operacao<=31:raise HTTPException(400,"Dias de operação inválidos.")
    variacoes=[volume_conservador_pct,preco_conservador_pct,custo_conservador_pct,volume_otimista_pct,preco_otimista_pct,custo_otimista_pct]
    if any(x<0 or x>50 for x in variacoes):raise HTTPException(400,"Variações percentuais devem ficar entre 0 e 50.")
    specs=[
        ("Conservador",1-volume_conservador_pct/100,1-preco_conservador_pct/100,1+custo_conservador_pct/100),
        ("Base",1,1,1),
        ("Otimista",1+volume_otimista_pct/100,1+preco_otimista_pct/100,1-custo_otimista_pct/100)
    ]
    rows=[]
    for nome,fv,fp,fc in specs:
        litros=base.litros_dia*fv;preco=base.preco_litro*fp;custo=base.custo_variavel_litro*fc
        receita=litros*preco*dias_operacao;variavel=litros*custo*dias_operacao
        resultado=receita-variavel-base.custo_fixo_mensal-base.outros_custos_mensais
        rows.append({"cenario":nome,"litros_dia":round(litros,2),"preco_litro":round(preco,4),"custo_variavel_litro":round(custo,4),"receita":round(receita,2),"custos_variaveis":round(variavel,2),"custos_fixos_outros":round(base.custo_fixo_mensal+base.outros_custos_mensais,2),"resultado_estimado":round(resultado,2)})
    return {"dias_operacao":dias_operacao,"cenarios":rows,"premissas":{"conservador":{"volume_menos_pct":volume_conservador_pct,"preco_menos_pct":preco_conservador_pct,"custo_variavel_mais_pct":custo_conservador_pct},"otimista":{"volume_mais_pct":volume_otimista_pct,"preco_mais_pct":preco_otimista_pct,"custo_variavel_menos_pct":custo_otimista_pct}},"aviso":"As variações são hipóteses explícitas de sensibilidade, não previsões nem recomendação de manejo."}



# ============================================================
# LIMPEZA ADMINISTRATIVA TOTAL — preserva contas de administrador
# ============================================================

class ConfirmarLimpezaPlataforma(BaseModel):
    confirmacao: str


FRASE_CONFIRMACAO_LIMPEZA = "EXCLUIR TODAS AS FAZENDAS E CONTAS"


def _tabelas_fazenda_ordem_exclusao():
    # A ordem reversa das tabelas ordenadas pelo SQLAlchemy exclui filhos
    # antes dos pais, respeitando as chaves estrangeiras declaradas.
    tabelas = []
    for tabela in reversed(Base.metadata.sorted_tables):
        if tabela.name != "fazendas" and "fazenda_id" in tabela.c:
            tabelas.append(tabela)
    return tabelas


def _resumo_limpeza_plataforma(db, usuario_admin):
    fazendas = db.query(Fazenda).count()
    admins = db.query(AdministradorPlataforma.usuario_id).all()
    ids_admin = {int(x[0]) for x in admins}
    usuarios = db.query(Usuario).filter(~Usuario.id.in_(ids_admin)).count() if ids_admin else db.query(Usuario).count()
    registros = 0
    detalhes = {}
    preparador = engine.dialect.identifier_preparer
    for tabela in _tabelas_fazenda_ordem_exclusao():
        nome = preparador.quote(tabela.name)
        quantidade = int(db.execute(text(f"SELECT COUNT(*) FROM {nome}")).scalar() or 0)
        if quantidade:
            detalhes[tabela.name] = quantidade
            registros += quantidade
    return {
        "fazendas": fazendas,
        "contas_usuarios": usuarios,
        "registros_operacionais": registros,
        "detalhes_registros": detalhes,
        "contas_administradoras_preservadas": len(ids_admin),
        "frase_confirmacao": FRASE_CONFIRMACAO_LIMPEZA,
    }


@app.get("/api/admin/limpeza/preview")
def admin_preview_limpeza(usuario: Usuario = Depends(obter_usuario_atual),
                          db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    return _resumo_limpeza_plataforma(db, usuario)


@app.post("/api/admin/limpeza/executar")
def admin_executar_limpeza(dados: ConfirmarLimpezaPlataforma,
                           usuario: Usuario = Depends(obter_usuario_atual),
                           db: Session = Depends(get_db)):
    exigir_admin_plataforma(usuario, db)
    if dados.confirmacao != FRASE_CONFIRMACAO_LIMPEZA:
        raise HTTPException(status_code=400, detail="Confirmação não corresponde à frase exigida.")

    try:
        # Trava o conjunto de contas administrativas e nunca inclui o operador.
        ids_admin = {
            int(x[0]) for x in db.query(AdministradorPlataforma.usuario_id)
            .filter(AdministradorPlataforma.ativo == 1).all()
        }
        ids_admin.add(int(usuario.id))

        resumo_antes = _resumo_limpeza_plataforma(db, usuario)
        preparador = engine.dialect.identifier_preparer

        # Exclui todas as linhas pertencentes às fazendas, dos filhos aos pais.
        for tabela in _tabelas_fazenda_ordem_exclusao():
            nome = preparador.quote(tabela.name)
            db.execute(text(f"DELETE FROM {nome}"))

        # Vínculos e solicitações de suporte não possuem FK declarada.
        for nome_tabela in ("vinculos_fazenda", "acessos_suporte"):
            if nome_tabela in Base.metadata.tables:
                nome = preparador.quote(nome_tabela)
                db.execute(text(f"DELETE FROM {nome}"))

        # Exclui as fazendas depois de seus registros dependentes.
        if "fazendas" in Base.metadata.tables:
            nome = preparador.quote("fazendas")
            db.execute(text(f"DELETE FROM {nome}"))

        # Mantém todas as contas administrativas intactas; remove os demais usuários.
        if ids_admin:
            ids_sql = ",".join(str(int(x)) for x in sorted(ids_admin))
            db.execute(text(f"DELETE FROM usuarios WHERE id NOT IN ({ids_sql})"))
        else:
            db.execute(text("DELETE FROM usuarios"))

        registrar_auditoria(
            db, usuario.id, "limpeza_total_executada",
            "plataforma", None, None,
            json.dumps(resumo_antes, ensure_ascii=False)
        )
        db.commit()
        return {
            "ok": True,
            "mensagem": "Limpeza concluída. Sua conta administrativa foi preservada.",
            "fazendas_excluidas": resumo_antes["fazendas"],
            "contas_excluidas": resumo_antes["contas_usuarios"],
            "registros_excluidos": resumo_antes["registros_operacionais"],
        }
    except Exception:
        db.rollback()
        raise


# FALLBACK
# Deve ficar por último.
# ============================================================

@app.get("/gestao-rural", response_class=HTMLResponse)
def pagina_gestao_rural():
    res = file_response("gestao-rural.html")
    if res:
        return res
    raise HTTPException(status_code=404, detail="Módulo de gestão rural não encontrado.")


@app.get("/{path:path}")
def fallback(path: str):
    res = file_response(path)

    if res:
        return res

    return HTMLResponse(
        "<h3>404 - Página não encontrada</h3>",
        status_code=404,
    )
