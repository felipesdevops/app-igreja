import os
import io
import json
import shutil
import sqlite3
from datetime import datetime, date
from pathlib import Path

import pandas as pd
import streamlit as st
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas


APP_TITLE = "SECRETARIA MAANAIM - Sistema de Controle Patrimonial"
DEFAULT_USER = "Admin"
APP_DIR_NAME = "SecretariaMaanaim"
BASE_DIR = Path(__file__).resolve().parent


def resolve_data_dir():
    override = os.getenv("APP_IGREJA_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        root = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
        if root:
            return Path(root) / APP_DIR_NAME
        return Path.home() / "AppData" / "Local" / APP_DIR_NAME
    return BASE_DIR


DATA_DIR = resolve_data_dir()
DB_PATH = DATA_DIR / "patrimonio.db"
ANEXOS_DIR = DATA_DIR / "anexos"
EXPORT_PDF_DIR = DATA_DIR / "exports" / "pdf"
EXPORT_XLSX_DIR = DATA_DIR / "exports" / "excel"
TERMOS_DIR = DATA_DIR / "termos"

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "pdf", "doc", "docx", "xls", "xlsx"}
ORIGENS = ["Compra", "Doação", "Transferência"]
DESTINOS_BAIXA = ["Descarte", "Venda", "Doação"]
ESTADOS = ["Excelente", "Bom", "Regular", "Ruim", "Em manutenção", "Inservível"]
MOV_TYPES = ["entrada", "transferencia", "alteracao", "baixa"]


# -----------------------------
# Infra / banco
# -----------------------------

def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_dirs():
    for p in [DATA_DIR, ANEXOS_DIR, EXPORT_PDF_DIR, EXPORT_XLSX_DIR, TERMOS_DIR]:
        p.mkdir(parents=True, exist_ok=True)


def init_db():
    init_dirs()
    conn = get_conn()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS patrimonios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo_patrimonio TEXT UNIQUE NOT NULL,
            nome TEXT NOT NULL,
            descricao TEXT,
            categoria TEXT NOT NULL,
            setor TEXT NOT NULL,
            localizacao TEXT NOT NULL,
            responsavel TEXT NOT NULL,
            data_aquisicao TEXT,
            valor REAL DEFAULT 0,
            estado_conservacao TEXT NOT NULL,
            observacoes TEXT,
            marca TEXT,
            modelo TEXT,
            numero_serie TEXT,
            quantidade INTEGER DEFAULT 1,
            status TEXT DEFAULT 'ativo',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS anexos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patrimonio_id INTEGER NOT NULL,
            nome_arquivo TEXT NOT NULL,
            caminho_arquivo TEXT NOT NULL,
            tipo_arquivo TEXT NOT NULL,
            data_upload TEXT NOT NULL,
            FOREIGN KEY (patrimonio_id) REFERENCES patrimonios(id)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS movimentacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patrimonio_id INTEGER NOT NULL,
            tipo_movimentacao TEXT NOT NULL,
            data_movimentacao TEXT NOT NULL,
            usuario TEXT,
            observacao TEXT,
            dados_anteriores_json TEXT,
            dados_novos_json TEXT,
            FOREIGN KEY (patrimonio_id) REFERENCES patrimonios(id)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS entradas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patrimonio_id INTEGER NOT NULL,
            data_entrada TEXT NOT NULL,
            origem TEXT NOT NULL,
            valor REAL DEFAULT 0,
            documento_origem TEXT,
            FOREIGN KEY (patrimonio_id) REFERENCES patrimonios(id)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS transferencias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patrimonio_id INTEGER NOT NULL,
            setor_origem TEXT NOT NULL,
            setor_destino TEXT NOT NULL,
            responsavel_atual TEXT NOT NULL,
            novo_responsavel TEXT NOT NULL,
            data_transferencia TEXT NOT NULL,
            observacao TEXT,
            termo_pdf_path TEXT,
            FOREIGN KEY (patrimonio_id) REFERENCES patrimonios(id)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS baixas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patrimonio_id INTEGER NOT NULL,
            motivo TEXT NOT NULL,
            data_baixa TEXT NOT NULL,
            destino TEXT NOT NULL,
            responsavel_autorizacao TEXT NOT NULL,
            FOREIGN KEY (patrimonio_id) REFERENCES patrimonios(id)
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS configuracoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chave TEXT UNIQUE NOT NULL,
            valor TEXT NOT NULL
        )
        """
    )

    defaults = {
        "igreja_nome": "Secretaria Maanaim",
        "categorias": json.dumps(["Móveis", "Eletrônicos", "Som", "Imagem", "Instrumentos", "Informática"]),
        "setores": json.dumps(["Templo", "Sala dos Pastores", "Secretaria", "Mídia", "Infantil", "Cozinha"]),
        "responsaveis": json.dumps(["Secretaria", "Administração"]),
        "usuarios": json.dumps(["Admin"]),
    }

    for k, v in defaults.items():
        cur.execute("INSERT OR IGNORE INTO configuracoes (chave, valor) VALUES (?, ?)", (k, v))

    conn.commit()
    conn.close()


def get_config(chave, as_json=False):
    conn = get_conn()
    row = conn.execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,)).fetchone()
    conn.close()
    if not row:
        return [] if as_json else ""
    return json.loads(row["valor"]) if as_json else row["valor"]


def save_config(chave, valor, is_json=False):
    conn = get_conn()
    stored = json.dumps(valor, ensure_ascii=False) if is_json else str(valor)
    conn.execute(
        """
        INSERT INTO configuracoes (chave, valor) VALUES (?, ?)
        ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor
        """,
        (chave, stored),
    )
    conn.commit()
    conn.close()


def generate_codigo(conn):
    row = conn.execute("SELECT codigo_patrimonio FROM patrimonios ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        return "PAT-000001"
    try:
        last_num = int(row["codigo_patrimonio"].split("-")[-1])
    except Exception:
        last_num = conn.execute("SELECT COUNT(*) AS total FROM patrimonios").fetchone()["total"]
    return f"PAT-{last_num + 1:06d}"


def log_movimentacao(patrimonio_id, tipo, usuario, observacao, antes=None, depois=None):
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO movimentacoes (
            patrimonio_id, tipo_movimentacao, data_movimentacao, usuario, observacao,
            dados_anteriores_json, dados_novos_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            patrimonio_id,
            tipo,
            datetime.now().isoformat(timespec="seconds"),
            usuario,
            observacao,
            json.dumps(antes, ensure_ascii=False, default=str) if antes else None,
            json.dumps(depois, ensure_ascii=False, default=str) if depois else None,
        ),
    )
    conn.commit()
    conn.close()


def dict_from_row(row):
    return dict(row) if row else None


def save_anexos(patrimonio_id, codigo_patrimonio, files):
    if not files:
        return []
    target_dir = ANEXOS_DIR / codigo_patrimonio
    target_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    conn = get_conn()
    for file in files:
        ext = file.name.split(".")[-1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            continue
        safe_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{file.name}"
        full_path = target_dir / safe_name
        with open(full_path, "wb") as f:
            f.write(file.getbuffer())
        conn.execute(
            "INSERT INTO anexos (patrimonio_id, nome_arquivo, caminho_arquivo, tipo_arquivo, data_upload) VALUES (?, ?, ?, ?, ?)",
            (patrimonio_id, file.name, str(full_path), ext, datetime.now().isoformat(timespec="seconds")),
        )
        saved.append(str(full_path))
    conn.commit()
    conn.close()
    return saved


# -----------------------------
# Dados / consultas
# -----------------------------

def fetch_patrimonios(filters=None, order_by="nome"):
    filters = filters or {}
    conn = get_conn()
    query = "SELECT * FROM patrimonios WHERE 1=1"
    params = []

    if filters.get("busca"):
        query += " AND (codigo_patrimonio LIKE ? OR nome LIKE ? OR categoria LIKE ? OR setor LIKE ? OR responsavel LIKE ? OR localizacao LIKE ?)"
        term = f"%{filters['busca']}%"
        params.extend([term] * 6)
    for field in ["categoria", "setor", "responsavel", "localizacao", "estado_conservacao", "status"]:
        if filters.get(field):
            query += f" AND {field} = ?"
            params.append(filters[field])
    if filters.get("codigo_patrimonio"):
        query += " AND codigo_patrimonio = ?"
        params.append(filters["codigo_patrimonio"])
    if filters.get("data_ini"):
        query += " AND date(data_aquisicao) >= date(?)"
        params.append(str(filters["data_ini"]))
    if filters.get("data_fim"):
        query += " AND date(data_aquisicao) <= date(?)"
        params.append(str(filters["data_fim"]))

    allowed_order = {
        "nome": "nome COLLATE NOCASE",
        "codigo": "codigo_patrimonio",
        "categoria": "categoria COLLATE NOCASE",
        "setor": "setor COLLATE NOCASE",
        "data_aquisicao": "date(data_aquisicao)",
        "valor": "valor DESC",
    }
    query += f" ORDER BY {allowed_order.get(order_by, 'nome COLLATE NOCASE')}"
    df = pd.read_sql_query(query, conn, params=params)
    conn.close()
    return df


def get_patrimonio_by_id(pid):
    conn = get_conn()
    row = conn.execute("SELECT * FROM patrimonios WHERE id = ?", (pid,)).fetchone()
    conn.close()
    return dict_from_row(row)


def get_patrimonio_options(only_active=False):
    conn = get_conn()
    query = "SELECT id, codigo_patrimonio, nome, setor, responsavel, status FROM patrimonios"
    if only_active:
        query += " WHERE status = 'ativo'"
    query += " ORDER BY nome COLLATE NOCASE"
    rows = conn.execute(query).fetchall()
    conn.close()
    return rows


def get_anexos(patrimonio_id):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM anexos WHERE patrimonio_id = ? ORDER BY id DESC", (patrimonio_id,)).fetchall()
    conn.close()
    return rows


def get_historico(patrimonio_id):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM movimentacoes WHERE patrimonio_id = ? ORDER BY data_movimentacao DESC", (patrimonio_id,)
    ).fetchall()
    conn.close()
    return rows


def get_dashboard_data():
    conn = get_conn()
    total_bens = conn.execute("SELECT COUNT(*) AS total FROM patrimonios WHERE status != 'baixado'").fetchone()["total"]
    valor_total = conn.execute("SELECT COALESCE(SUM(valor), 0) AS total FROM patrimonios WHERE status != 'baixado'").fetchone()["total"]
    total_transferencias = conn.execute("SELECT COUNT(*) AS total FROM transferencias").fetchone()["total"]
    total_baixas = conn.execute("SELECT COUNT(*) AS total FROM baixas").fetchone()["total"]

    por_setor = pd.read_sql_query(
        "SELECT setor, COUNT(*) AS total, COALESCE(SUM(valor),0) AS valor_total FROM patrimonios WHERE status != 'baixado' GROUP BY setor ORDER BY total DESC",
        conn,
    )
    por_categoria = pd.read_sql_query(
        "SELECT categoria, COUNT(*) AS total FROM patrimonios WHERE status != 'baixado' GROUP BY categoria ORDER BY total DESC",
        conn,
    )
    por_estado = pd.read_sql_query(
        "SELECT estado_conservacao, COUNT(*) AS total FROM patrimonios WHERE status != 'baixado' GROUP BY estado_conservacao ORDER BY total DESC",
        conn,
    )
    por_ano = pd.read_sql_query(
        "SELECT substr(data_aquisicao,1,4) AS ano, COUNT(*) AS total FROM patrimonios WHERE data_aquisicao IS NOT NULL AND data_aquisicao != '' GROUP BY substr(data_aquisicao,1,4) ORDER BY ano",
        conn,
    )
    conn.close()
    return total_bens, valor_total, total_transferencias, total_baixas, por_setor, por_categoria, por_estado, por_ano


# -----------------------------
# Operações de negócio
# -----------------------------

def create_patrimonio(payload, usuario, anexos=None, registrar_entrada=False, origem=None, documento_origem=None):
    conn = get_conn()
    codigo = generate_codigo(conn)
    now = datetime.now().isoformat(timespec="seconds")
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO patrimonios (
            codigo_patrimonio, nome, descricao, categoria, setor, localizacao, responsavel,
            data_aquisicao, valor, estado_conservacao, observacoes, marca, modelo,
            numero_serie, quantidade, status, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            codigo,
            payload["nome"],
            payload.get("descricao"),
            payload["categoria"],
            payload["setor"],
            payload["localizacao"],
            payload["responsavel"],
            str(payload.get("data_aquisicao") or ""),
            float(payload.get("valor") or 0),
            payload["estado_conservacao"],
            payload.get("observacoes"),
            payload.get("marca"),
            payload.get("modelo"),
            payload.get("numero_serie"),
            int(payload.get("quantidade") or 1),
            "ativo",
            now,
            now,
        ),
    )
    patrimonio_id = cur.lastrowid
    conn.commit()
    conn.close()

    saved_anexos = save_anexos(patrimonio_id, codigo, anexos)

    if registrar_entrada:
        conn = get_conn()
        conn.execute(
            "INSERT INTO entradas (patrimonio_id, data_entrada, origem, valor, documento_origem) VALUES (?, ?, ?, ?, ?)",
            (
                patrimonio_id,
                datetime.now().date().isoformat(),
                origem,
                float(payload.get("valor") or 0),
                documento_origem,
            ),
        )
        conn.commit()
        conn.close()

    after = get_patrimonio_by_id(patrimonio_id)
    after["anexos"] = saved_anexos
    log_movimentacao(
        patrimonio_id,
        "entrada" if registrar_entrada else "alteracao",
        usuario,
        "Cadastro inicial do patrimônio" if not registrar_entrada else f"Entrada registrada - origem: {origem}",
        None,
        after,
    )
    return patrimonio_id, codigo


def update_patrimonio(pid, payload, usuario, anexos=None):
    before = get_patrimonio_by_id(pid)
    conn = get_conn()
    conn.execute(
        """
        UPDATE patrimonios SET
            nome=?, descricao=?, categoria=?, setor=?, localizacao=?, responsavel=?,
            data_aquisicao=?, valor=?, estado_conservacao=?, observacoes=?, marca=?, modelo=?,
            numero_serie=?, quantidade=?, updated_at=?
        WHERE id=?
        """,
        (
            payload["nome"], payload.get("descricao"), payload["categoria"], payload["setor"],
            payload["localizacao"], payload["responsavel"], str(payload.get("data_aquisicao") or ""),
            float(payload.get("valor") or 0), payload["estado_conservacao"], payload.get("observacoes"),
            payload.get("marca"), payload.get("modelo"), payload.get("numero_serie"), int(payload.get("quantidade") or 1),
            datetime.now().isoformat(timespec="seconds"), pid,
        ),
    )
    conn.commit()
    conn.close()

    after = get_patrimonio_by_id(pid)
    if anexos:
        save_anexos(pid, after["codigo_patrimonio"], anexos)
    log_movimentacao(pid, "alteracao", usuario, "Dados do patrimônio alterados", before, after)


def gerar_termo_pdf(patrimonio, payload):
    file_name = f"termo_{patrimonio['codigo_patrimonio']}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf"
    file_path = TERMOS_DIR / file_name

    c = canvas.Canvas(str(file_path), pagesize=A4)
    w, h = A4
    y = h - 2.2 * cm

    c.setFont("Helvetica-Bold", 14)
    c.drawString(2 * cm, y, "TERMO DE RESPONSABILIDADE PATRIMONIAL")
    y -= 1.2 * cm

    c.setFont("Helvetica", 11)
    linhas = [
        f"Código do bem: {patrimonio['codigo_patrimonio']}",
        f"Descrição: {patrimonio['nome']}",
        f"Setor de origem: {payload['setor_origem']}",
        f"Setor de destino: {payload['setor_destino']}",
        f"Responsável anterior: {payload['responsavel_atual']}",
        f"Novo responsável: {payload['novo_responsavel']}",
        f"Data da transferência: {payload['data_transferencia']}",
        f"Observação: {payload.get('observacao', '')}",
    ]
    for linha in linhas:
        c.drawString(2 * cm, y, linha)
        y -= 0.8 * cm

    y -= 1.5 * cm
    c.line(2 * cm, y, 8 * cm, y)
    c.line(10 * cm, y, 16 * cm, y)
    y -= 0.4 * cm
    c.drawString(2 * cm, y, "Assinatura responsável setor origem")
    c.drawString(10 * cm, y, "Assinatura responsável setor destino")

    y -= 2.5 * cm
    c.line(5.5 * cm, y, 14.5 * cm, y)
    y -= 0.4 * cm
    c.drawCentredString(10 * cm, y, "Assinatura secretaria/administração")
    c.save()
    return str(file_path)


def registrar_transferencia(pid, payload, usuario):
    before = get_patrimonio_by_id(pid)
    termo_path = gerar_termo_pdf(before, payload)
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO transferencias (
            patrimonio_id, setor_origem, setor_destino, responsavel_atual, novo_responsavel,
            data_transferencia, observacao, termo_pdf_path
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pid,
            payload["setor_origem"],
            payload["setor_destino"],
            payload["responsavel_atual"],
            payload["novo_responsavel"],
            payload["data_transferencia"],
            payload.get("observacao"),
            termo_path,
        ),
    )
    conn.execute(
        "UPDATE patrimonios SET setor=?, responsavel=?, updated_at=? WHERE id=?",
        (
            payload["setor_destino"],
            payload["novo_responsavel"],
            datetime.now().isoformat(timespec="seconds"),
            pid,
        ),
    )
    conn.commit()
    conn.close()

    after = get_patrimonio_by_id(pid)
    log_movimentacao(pid, "transferencia", usuario, "Transferência de patrimônio", before, after)
    return termo_path


def registrar_baixa(pid, payload, usuario):
    before = get_patrimonio_by_id(pid)
    conn = get_conn()
    conn.execute(
        "INSERT INTO baixas (patrimonio_id, motivo, data_baixa, destino, responsavel_autorizacao) VALUES (?, ?, ?, ?, ?)",
        (pid, payload["motivo"], payload["data_baixa"], payload["destino"], payload["responsavel_autorizacao"]),
    )
    conn.execute(
        "UPDATE patrimonios SET status='baixado', updated_at=? WHERE id=?",
        (datetime.now().isoformat(timespec="seconds"), pid),
    )
    conn.commit()
    conn.close()

    after = get_patrimonio_by_id(pid)
    log_movimentacao(pid, "baixa", usuario, f"Baixa registrada - destino: {payload['destino']}", before, after)


def import_from_spreadsheet(uploaded_file, usuario):
    df = pd.read_excel(uploaded_file)
    df.columns = [str(c).strip() for c in df.columns]
    created = 0
    for _, row in df.iterrows():
        nome = str(row.get("Item") or "").strip()
        if not nome:
            continue
        payload = {
            "nome": nome,
            "descricao": nome,
            "categoria": str(row.get("Categoria") or "Não informado").strip(),
            "setor": str(row.get("Departamento") or "Não informado").strip(),
            "localizacao": str(row.get("Local") or "Não informado").strip(),
            "responsavel": str(row.get("Pastor responsável") or "Não informado").strip(),
            "data_aquisicao": _excel_date_to_str(row.get("Data de Aquisição")),
            "valor": _to_float(row.get("Valor de Aquisição")),
            "estado_conservacao": str(row.get("Estado de Conservação") or "Bom").strip(),
            "observacoes": "Importado da planilha original.",
            "marca": str(row.get("Marca") or "").strip(),
            "modelo": str(row.get("Modelo") or "").strip(),
            "numero_serie": str(row.get("Nº de Série") or "").strip(),
            "quantidade": int(_to_float(row.get("Quantidades")) or 1),
        }
        create_patrimonio(payload, usuario, anexos=None, registrar_entrada=False)
        created += 1
    return created


def _to_float(value):
    if value is None or value == "" or pd.isna(value):
        return 0.0
    try:
        return float(value)
    except Exception:
        try:
            return float(str(value).replace("R$", "").replace(".", "").replace(",", ".").strip())
        except Exception:
            return 0.0


def _excel_date_to_str(value):
    if value is None or value == "" or pd.isna(value):
        return ""
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat()
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    txt = str(value).strip()
    if txt in {"00:00:00", "1904-12-30 00:00:00"}:
        return ""
    return txt[:10]


# -----------------------------
# Exportações
# -----------------------------

def export_excel(df, nome_base):
    path = EXPORT_XLSX_DIR / f"{nome_base}_{datetime.now().strftime('%Y%m%d%H%M%S')}.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Relatório")
    return path


def export_pdf_table(df, titulo, nome_base):
    path = EXPORT_PDF_DIR / f"{nome_base}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf"
    c = canvas.Canvas(str(path), pagesize=landscape(A4))
    w, h = landscape(A4)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(1.5 * cm, h - 1.5 * cm, titulo)
    c.setFont("Helvetica", 8)
    y = h - 2.5 * cm

    cols = list(df.columns)
    col_width = (w - 3 * cm) / max(len(cols), 1)

    for i, col in enumerate(cols):
        c.drawString(1.5 * cm + i * col_width, y, str(col)[:20])
    y -= 0.5 * cm
    c.line(1.5 * cm, y, w - 1.5 * cm, y)
    y -= 0.4 * cm

    for _, row in df.iterrows():
        for i, col in enumerate(cols):
            c.drawString(1.5 * cm + i * col_width, y, str(row[col])[:24])
        y -= 0.45 * cm
        if y < 1.5 * cm:
            c.showPage()
            c.setFont("Helvetica", 8)
            y = h - 1.5 * cm
    c.save()
    return path


# -----------------------------
# UI helpers
# -----------------------------

def card_metric(label, value):
    st.metric(label, value)


def patrimonio_form(prefix="novo", defaults=None):
    defaults = defaults or {}
    categorias = get_config("categorias", as_json=True)
    setores = get_config("setores", as_json=True)
    responsaveis = get_config("responsaveis", as_json=True)

    c1, c2 = st.columns(2)
    with c1:
        nome = st.text_input("Nome / descrição *", value=defaults.get("nome", ""), key=f"{prefix}_nome")
        categoria = st.selectbox(
            "Categoria *", categorias if categorias else ["Não informado"],
            index=_safe_index(categorias, defaults.get("categoria")) if categorias else 0,
            key=f"{prefix}_categoria"
        )
        setor = st.selectbox(
            "Setor *", setores if setores else ["Não informado"],
            index=_safe_index(setores, defaults.get("setor")) if setores else 0,
            key=f"{prefix}_setor"
        )
        localizacao = st.text_input("Localização *", value=defaults.get("localizacao", ""), key=f"{prefix}_localizacao")
        responsavel = st.selectbox(
            "Responsável *", responsaveis if responsaveis else ["Não informado"],
            index=_safe_index(responsaveis, defaults.get("responsavel")) if responsaveis else 0,
            key=f"{prefix}_responsavel"
        )
        data_aquisicao = st.date_input(
            "Data de aquisição *",
            value=_date_from_string(defaults.get("data_aquisicao")) if defaults.get("data_aquisicao") else date.today(),
            key=f"{prefix}_data"
        )
    with c2:
        valor = st.number_input("Valor", min_value=0.0, step=100.0, value=float(defaults.get("valor") or 0), key=f"{prefix}_valor")
        estado = st.selectbox(
            "Estado de conservação *", ESTADOS,
            index=_safe_index(ESTADOS, defaults.get("estado_conservacao") or "Bom"),
            key=f"{prefix}_estado"
        )
        marca = st.text_input("Marca", value=defaults.get("marca", ""), key=f"{prefix}_marca")
        modelo = st.text_input("Modelo", value=defaults.get("modelo", ""), key=f"{prefix}_modelo")
        numero_serie = st.text_input("Número de série", value=defaults.get("numero_serie", ""), key=f"{prefix}_serie")
        quantidade = st.number_input("Quantidade", min_value=1, step=1, value=int(defaults.get("quantidade") or 1), key=f"{prefix}_quantidade")

    descricao = st.text_area("Observações", value=defaults.get("observacoes", ""), key=f"{prefix}_obs")
    anexos = st.file_uploader(
        "Anexos (JPG, PNG, PDF, DOC, DOCX, XLS, XLSX)",
        accept_multiple_files=True,
        type=list(ALLOWED_EXTENSIONS),
        key=f"{prefix}_anexos",
    )

    payload = {
        "nome": nome,
        "descricao": nome,
        "categoria": categoria,
        "setor": setor,
        "localizacao": localizacao,
        "responsavel": responsavel,
        "data_aquisicao": data_aquisicao.isoformat() if data_aquisicao else "",
        "valor": valor,
        "estado_conservacao": estado,
        "observacoes": descricao,
        "marca": marca,
        "modelo": modelo,
        "numero_serie": numero_serie,
        "quantidade": quantidade,
    }
    return payload, anexos


def _safe_index(options, value):
    try:
        return options.index(value)
    except Exception:
        return 0


def _date_from_string(text):
    try:
        return datetime.fromisoformat(str(text)).date()
    except Exception:
        return date.today()


def styled_header():
    st.set_page_config(page_title=APP_TITLE, layout="wide")
    st.markdown(
        """
        <style>
        .main {background: linear-gradient(180deg, #f7f9fc 0%, #ffffff 100%);}
        .block-container {padding-top: 1.2rem;}
        h1, h2, h3 {color: #102542;}
        [data-testid="stSidebar"] {background: #102542;}
        [data-testid="stSidebar"] * {color: white !important;}
        .stMetric {background: white; padding: 12px; border-radius: 16px; box-shadow: 0 3px 12px rgba(0,0,0,0.08);}
        div[data-testid="stDataFrame"] {background: white; border-radius: 16px; padding: 6px;}
        .top-nav-label {
            margin: 0.2rem 0 0.35rem 0.1rem;
            color: #355070;
            font-size: 0.86rem;
            font-weight: 600;
            letter-spacing: 0.02em;
            text-transform: uppercase;
        }
        div[data-testid="stSegmentedControl"] {
            background: linear-gradient(180deg, #ffffff 0%, #f7faff 100%);
            border: 1px solid #dbe5f2;
            border-radius: 16px;
            padding: 0.45rem;
            box-shadow: 0 8px 24px rgba(16, 37, 66, 0.08);
            margin-bottom: 0.9rem;
        }
        div[data-testid="stSegmentedControl"] [role="radiogroup"] {
            gap: 0.35rem;
            flex-wrap: wrap;
        }
        div[data-testid="stSegmentedControl"] [role="radio"] {
            border-radius: 999px !important;
            border: 1px solid #d6e1f3 !important;
            background: #f3f7ff !important;
            color: #1f3a5a !important;
            font-weight: 600 !important;
            padding: 0.35rem 0.95rem !important;
            transition: all 0.2s ease;
        }
        div[data-testid="stSegmentedControl"] [role="radio"][aria-checked="true"] {
            background: linear-gradient(90deg, #1f4e79 0%, #2c6da4 100%) !important;
            border-color: #1f4e79 !important;
            color: #ffffff !important;
            box-shadow: 0 6px 14px rgba(31, 78, 121, 0.28);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title(APP_TITLE)


# -----------------------------
# Páginas
# -----------------------------

def page_dashboard():
    st.subheader("Dashboard Gerencial")
    total_bens, valor_total, total_transf, total_baixas, por_setor, por_categoria, por_estado, por_ano = get_dashboard_data()
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        card_metric("Total de bens", total_bens)
    with c2:
        card_metric("Valor total do patrimônio", f"R$ {valor_total:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    with c3:
        card_metric("Transferências", total_transf)
    with c4:
        card_metric("Baixas", total_baixas)

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("### Patrimônio por setor")
        if not por_setor.empty:
            st.bar_chart(por_setor.set_index("setor")["total"])
        else:
            st.info("Sem dados ainda.")
        st.markdown("### Estado de conservação")
        if not por_estado.empty:
            st.bar_chart(por_estado.set_index("estado_conservacao")["total"])
    with g2:
        st.markdown("### Patrimônio por categoria")
        if not por_categoria.empty:
            st.bar_chart(por_categoria.set_index("categoria")["total"])
        else:
            st.info("Sem dados ainda.")
        st.markdown("### Aquisições por ano")
        if not por_ano.empty:
            por_ano = por_ano[por_ano["ano"] != ""]
            st.line_chart(por_ano.set_index("ano")["total"])

    st.markdown("### Resumo por setor")
    if not por_setor.empty:
        st.dataframe(por_setor, use_container_width=True, hide_index=True)


def page_patrimonio(usuario):
    st.subheader("Patrimônio")
    tab1, tab2, tab3 = st.tabs(["Listagem", "Novo cadastro", "Editar / histórico"])

    with tab1:
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            busca = st.text_input("Busca rápida")
        with c2:
            categoria = st.selectbox("Categoria", [""] + get_config("categorias", as_json=True))
        with c3:
            setor = st.selectbox("Setor", [""] + get_config("setores", as_json=True))
        with c4:
            estado = st.selectbox("Estado", [""] + ESTADOS)

        c5, c6, c7 = st.columns(3)
        with c5:
            order = st.selectbox("Ordenar por", ["nome", "codigo", "categoria", "setor", "data_aquisicao", "valor"])
        with c6:
            status = st.selectbox("Status", ["", "ativo", "baixado"])
        with c7:
            codigo_exato = st.text_input("Código exato")

        filters = {
            "busca": busca,
            "categoria": categoria,
            "setor": setor,
            "estado_conservacao": estado,
            "status": status,
            "codigo_patrimonio": codigo_exato,
        }
        df = fetch_patrimonios(filters=filters, order_by=order)
        show_df = df[[c for c in ["codigo_patrimonio", "nome", "categoria", "setor", "responsavel", "valor", "estado_conservacao", "status"] if c in df.columns]]
        st.dataframe(show_df, use_container_width=True, hide_index=True)

    with tab2:
        with st.form("novo_patrimonio_form", clear_on_submit=True):
            payload, anexos = patrimonio_form("novo")
            submitted = st.form_submit_button("Salvar patrimônio")
            if submitted:
                required = [payload["nome"], payload["categoria"], payload["setor"], payload["localizacao"], payload["responsavel"], payload["estado_conservacao"]]
                if not all(required):
                    st.error("Preencha todos os campos obrigatórios.")
                else:
                    pid, codigo = create_patrimonio(payload, usuario, anexos=anexos, registrar_entrada=False)
                    st.success(f"Patrimônio cadastrado com sucesso: {codigo}")

    with tab3:
        options = get_patrimonio_options(only_active=False)
        if not options:
            st.info("Nenhum patrimônio cadastrado ainda.")
            return
        labels = {f"{r['codigo_patrimonio']} - {r['nome']}": r['id'] for r in options}
        selected_label = st.selectbox("Selecione o patrimônio", list(labels.keys()))
        pid = labels[selected_label]
        patrimonio = get_patrimonio_by_id(pid)

        st.markdown("#### Dados atuais")
        st.json(patrimonio)
        anexos_existentes = get_anexos(pid)
        if anexos_existentes:
            st.markdown("#### Anexos")
            for a in anexos_existentes:
                if os.path.exists(a["caminho_arquivo"]):
                    with open(a["caminho_arquivo"], "rb") as f:
                        st.download_button(f"Baixar {a['nome_arquivo']}", f.read(), file_name=a["nome_arquivo"], key=f"dl_{a['id']}")

        with st.form("edit_patrimonio_form"):
            payload, anexos = patrimonio_form("edit", defaults=patrimonio)
            submitted = st.form_submit_button("Salvar alterações")
            if submitted:
                update_patrimonio(pid, payload, usuario, anexos=anexos)
                st.success("Patrimônio atualizado com sucesso.")

        st.markdown("#### Histórico de movimentações")
        hist = get_historico(pid)
        if hist:
            hist_df = pd.DataFrame([dict(x) for x in hist])
            st.dataframe(hist_df[["data_movimentacao", "usuario", "tipo_movimentacao", "observacao"]], use_container_width=True, hide_index=True)
        else:
            st.info("Sem histórico ainda.")


def page_entrada(usuario):
    st.subheader("Entrada de Patrimônio")
    with st.form("entrada_form", clear_on_submit=True):
        payload, anexos = patrimonio_form("entrada")
        c1, c2 = st.columns(2)
        with c1:
            origem = st.selectbox("Origem *", ORIGENS)
        with c2:
            documento_origem = st.text_input("Documento de origem")
        submitted = st.form_submit_button("Registrar entrada")
        if submitted:
            pid, codigo = create_patrimonio(payload, usuario, anexos=anexos, registrar_entrada=True, origem=origem, documento_origem=documento_origem)
            st.success(f"Entrada registrada com sucesso. Código gerado: {codigo}")


def page_transferencia(usuario):
    st.subheader("Transferência de Patrimônio")
    options = get_patrimonio_options(only_active=True)
    if not options:
        st.info("Nenhum patrimônio ativo disponível para transferência.")
        return
    labels = {f"{r['codigo_patrimonio']} - {r['nome']} ({r['setor']})": r['id'] for r in options}
    selected = st.selectbox("Patrimônio", list(labels.keys()))
    pid = labels[selected]
    patrimonio = get_patrimonio_by_id(pid)

    with st.form("transferencia_form"):
        c1, c2 = st.columns(2)
        with c1:
            setor_origem = st.text_input("Setor de origem", value=patrimonio["setor"])
            responsavel_atual = st.text_input("Responsável atual", value=patrimonio["responsavel"])
            data_transferencia = st.date_input("Data da transferência", value=date.today())
        with c2:
            setores = get_config("setores", as_json=True)
            responsaveis = get_config("responsaveis", as_json=True)
            setor_destino = st.selectbox("Setor de destino", setores)
            novo_responsavel = st.selectbox("Novo responsável", responsaveis)
            observacao = st.text_area("Observação")
        submitted = st.form_submit_button("Registrar transferência e gerar termo PDF")
        if submitted:
            payload = {
                "setor_origem": setor_origem,
                "setor_destino": setor_destino,
                "responsavel_atual": responsavel_atual,
                "novo_responsavel": novo_responsavel,
                "data_transferencia": data_transferencia.isoformat(),
                "observacao": observacao,
            }
            termo = registrar_transferencia(pid, payload, usuario)
            st.success("Transferência registrada com sucesso.")
            if os.path.exists(termo):
                with open(termo, "rb") as f:
                    st.download_button("Baixar termo PDF", f.read(), file_name=os.path.basename(termo))


def page_baixa(usuario):
    st.subheader("Baixa de Patrimônio")
    options = get_patrimonio_options(only_active=True)
    if not options:
        st.info("Nenhum patrimônio ativo disponível para baixa.")
        return
    labels = {f"{r['codigo_patrimonio']} - {r['nome']}": r['id'] for r in options}
    selected = st.selectbox("Patrimônio", list(labels.keys()))
    pid = labels[selected]
    with st.form("baixa_form"):
        motivo = st.text_area("Motivo *")
        c1, c2 = st.columns(2)
        with c1:
            data_baixa = st.date_input("Data da baixa", value=date.today())
        with c2:
            destino = st.selectbox("Destino", DESTINOS_BAIXA)
        responsavel_autorizacao = st.text_input("Responsável pela autorização *")
        submitted = st.form_submit_button("Registrar baixa")
        if submitted:
            payload = {
                "motivo": motivo,
                "data_baixa": data_baixa.isoformat(),
                "destino": destino,
                "responsavel_autorizacao": responsavel_autorizacao,
            }
            registrar_baixa(pid, payload, usuario)
            st.success("Baixa registrada com sucesso.")


def page_relatorios():
    st.subheader("Relatórios")
    df = fetch_patrimonios()
    if df.empty:
        st.info("Sem dados para exportar.")
        return

    tipo = st.selectbox(
        "Escolha o relatório",
        [
            "Patrimônio geral",
            "Patrimônio por setor",
            "Patrimônio por responsável",
            "Patrimônio por categoria",
            "Transferências",
            "Baixas",
        ],
    )

    if tipo == "Patrimônio geral":
        rel_df = df.copy()
        base = "patrimonio_geral"
    elif tipo == "Patrimônio por setor":
        rel_df = df.groupby("setor", as_index=False).agg(total_bens=("id", "count"), valor_total=("valor", "sum"))
        base = "patrimonio_por_setor"
    elif tipo == "Patrimônio por responsável":
        rel_df = df.groupby("responsavel", as_index=False).agg(total_bens=("id", "count"), valor_total=("valor", "sum"))
        base = "patrimonio_por_responsavel"
    elif tipo == "Patrimônio por categoria":
        rel_df = df.groupby("categoria", as_index=False).agg(total_bens=("id", "count"), valor_total=("valor", "sum"))
        base = "patrimonio_por_categoria"
    elif tipo == "Transferências":
        conn = get_conn()
        rel_df = pd.read_sql_query("SELECT * FROM transferencias ORDER BY data_transferencia DESC", conn)
        conn.close()
        base = "transferencias"
    else:
        conn = get_conn()
        rel_df = pd.read_sql_query("SELECT * FROM baixas ORDER BY data_baixa DESC", conn)
        conn.close()
        base = "baixas"

    st.dataframe(rel_df, use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Exportar Excel"):
            path = export_excel(rel_df, base)
            with open(path, "rb") as f:
                st.download_button("Baixar Excel", f.read(), file_name=path.name)
    with c2:
        if st.button("Exportar PDF"):
            path = export_pdf_table(rel_df, tipo, base)
            with open(path, "rb") as f:
                st.download_button("Baixar PDF", f.read(), file_name=path.name)


def page_configuracoes(usuario):
    st.subheader("Configurações")
    tab1, tab2 = st.tabs(["Cadastros auxiliares", "Importação inicial"])

    with tab1:
        igreja_nome = st.text_input("Nome da instituição", value=get_config("igreja_nome"))
        categorias = st.text_area("Categorias (uma por linha)", value="\n".join(get_config("categorias", as_json=True)))
        setores = st.text_area("Setores (um por linha)", value="\n".join(get_config("setores", as_json=True)))
        responsaveis = st.text_area("Responsáveis (um por linha)", value="\n".join(get_config("responsaveis", as_json=True)))
        if st.button("Salvar configurações"):
            save_config("igreja_nome", igreja_nome)
            save_config("categorias", [x.strip() for x in categorias.splitlines() if x.strip()], is_json=True)
            save_config("setores", [x.strip() for x in setores.splitlines() if x.strip()], is_json=True)
            save_config("responsaveis", [x.strip() for x in responsaveis.splitlines() if x.strip()], is_json=True)
            st.success("Configurações salvas.")

    with tab2:
        st.markdown("### Importar planilha atual")
        st.caption("Use a planilha manual já existente para trazer os itens iniciais para o banco SQLite.")
        file = st.file_uploader("Selecione a planilha .xlsx", type=["xlsx"])
        if file and st.button("Importar planilha"):
            total = import_from_spreadsheet(file, usuario)
            st.success(f"Importação concluída. {total} patrimônios criados.")


def main():
    init_db()
    styled_header()
    usuario = DEFAULT_USER

    st.markdown('<div class="top-nav-label">Menu principal</div>', unsafe_allow_html=True)
    page = st.segmented_control(
        "Navegação",
        ["Dashboard", "Patrimônio", "Entrada", "Transferência", "Baixa", "Relatórios", "Configurações"],
        default="Dashboard",
        key="main_nav",
        label_visibility="collapsed",
    )

    if page == "Dashboard":
        page_dashboard()
    elif page == "Patrimônio":
        page_patrimonio(usuario)
    elif page == "Entrada":
        page_entrada(usuario)
    elif page == "Transferência":
        page_transferencia(usuario)
    elif page == "Baixa":
        page_baixa(usuario)
    elif page == "Relatórios":
        page_relatorios()
    elif page == "Configurações":
        page_configuracoes(usuario)


if __name__ == "__main__":
    main()
