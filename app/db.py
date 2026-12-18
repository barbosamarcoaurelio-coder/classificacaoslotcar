import sqlite3
import json
import os
import re
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from app.auth import hash_password
from app.ranking import identify_ranking_category

SEED_FILE = os.environ.get("SEED_FILE", "dados-iniciais-slot-car.json")

def get_db_path() -> str:
    return os.environ.get("DB_PATH", "slotcar.db")

def get_database_url() -> Optional[str]:
    url = os.environ.get("DATABASE_URL")
    if url and url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url

def is_postgres() -> bool:
    return bool(get_database_url())

def adapt_query_for_pg(query: str) -> str:
    q = query.strip()
    
    # Adapt INSERT OR REPLACE INTO for Postgres
    m = re.match(
        r"^INSERT\s+OR\s+REPLACE\s+INTO\s+([a-zA-Z0-9_]+)\s*\(([^)]+)\)\s*VALUES\s*\(([^)]+)\)",
        q,
        re.IGNORECASE | re.DOTALL
    )
    if m:
        table = m.group(1).lower()
        cols = [c.strip() for c in m.group(2).split(",")]
        vals = m.group(3)
        conflict_col = "nome"
        update_cols = [c for c in cols if c != conflict_col]
        update_clause = ", ".join([f"{c} = EXCLUDED.{c}" for c in update_cols])
        cols_str = ", ".join(cols)
        q = f"INSERT INTO {table} ({cols_str}) VALUES ({vals}) ON CONFLICT ({conflict_col}) DO UPDATE SET {update_clause}"
        
    # Replace ? placeholders with %s
    q = q.replace("?", "%s")
    return q

class PgCursorWrapper:
    def __init__(self, raw_cursor):
        self._cur = raw_cursor
        self.lastrowid = None

    def execute(self, query: str, params=None):
        adapted = adapt_query_for_pg(query)
        is_insert = adapted.strip().upper().startswith("INSERT INTO")
        has_returning = "RETURNING" in adapted.upper()
        if is_insert and not has_returning:
            adapted += " RETURNING id"
            
        if params is not None:
            self._cur.execute(adapted, params)
        else:
            self._cur.execute(adapted)
            
        if is_insert and not has_returning:
            try:
                row = self._cur.fetchone()
                if row and "id" in row:
                    self.lastrowid = row["id"]
            except Exception:
                pass
        return self

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    def close(self):
        return self._cur.close()

    def __iter__(self):
        return iter(self._cur)

class PgConnectionWrapper:
    def __init__(self, raw_conn):
        self._conn = raw_conn
        
    def cursor(self):
        return PgCursorWrapper(self._conn.cursor())
        
    def commit(self):
        return self._conn.commit()
        
    def rollback(self):
        return self._conn.rollback()
        
    def close(self):
        return self._conn.close()

def get_db():
    if is_postgres():
        import psycopg2
        import psycopg2.extras
        db_url = get_database_url()
        raw_conn = psycopg2.connect(db_url, cursor_factory=psycopg2.extras.RealDictCursor)
        return PgConnectionWrapper(raw_conn)
    else:
        conn = sqlite3.connect(get_db_path())
        conn.row_factory = sqlite3.Row
        return conn

def init_db(admin_email: str = "alegt@gtracing.com.br", admin_password: str = "gtracing2026"):
    conn = get_db()
    c = conn.cursor()
    
    pk_def = "id SERIAL PRIMARY KEY" if is_postgres() else "id INTEGER PRIMARY KEY AUTOINCREMENT"
    
    c.execute(f"""
    CREATE TABLE IF NOT EXISTS users (
        {pk_def},
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        is_admin INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    )
    """)
    
    c.execute(f"""
    CREATE TABLE IF NOT EXISTS categories (
        {pk_def},
        nome TEXT UNIQUE NOT NULL,
        subdivisoes TEXT NOT NULL
    )
    """)
    
    c.execute(f"""
    CREATE TABLE IF NOT EXISTS scoring_tables (
        {pk_def},
        nome TEXT UNIQUE NOT NULL,
        pontos_por_posicao TEXT NOT NULL,
        regra_alem_da_tabela TEXT
    )
    """)
    
    c.execute(f"""
    CREATE TABLE IF NOT EXISTS pilots (
        {pk_def},
        nome TEXT UNIQUE NOT NULL,
        apelidos TEXT NOT NULL,
        provas TEXT NOT NULL
    )
    """)
    
    c.execute(f"""
    CREATE TABLE IF NOT EXISTS championships (
        {pk_def},
        nome TEXT UNIQUE NOT NULL,
        categoria TEXT NOT NULL,
        inicio TEXT NOT NULL,
        etapas INTEGER NOT NULL,
        descartes INTEGER NOT NULL,
        periodicidade TEXT NOT NULL,
        ultima_etapa_em_dobro INTEGER NOT NULL DEFAULT 1,
        tabela_pontuacao TEXT NOT NULL,
        datas_das_etapas TEXT NOT NULL,
        subdivisoes TEXT NOT NULL,
        resultados TEXT NOT NULL,
        fontes_blog TEXT NOT NULL,
        auditoria TEXT NOT NULL
    )
    """)
    
    if is_postgres():
        c.execute("ALTER TABLE championships ADD COLUMN IF NOT EXISTS ranking_categoria TEXT")
        c.execute(
            "ALTER TABLE championships ADD COLUMN IF NOT EXISTS regras_confirmadas "
            "INTEGER NOT NULL DEFAULT 1"
        )
        c.execute("ALTER TABLE championships ADD COLUMN IF NOT EXISTS situacao TEXT NOT NULL DEFAULT 'em_andamento'")
        c.execute("ALTER TABLE championships ADD COLUMN IF NOT EXISTS incluir_no_ranking INTEGER NOT NULL DEFAULT 1")
    else:
        c.execute("PRAGMA table_info(championships)")
        columns = {row["name"] for row in c.fetchall()}
        if "ranking_categoria" not in columns:
            c.execute("ALTER TABLE championships ADD COLUMN ranking_categoria TEXT")
        if "regras_confirmadas" not in columns:
            c.execute("ALTER TABLE championships ADD COLUMN regras_confirmadas INTEGER NOT NULL DEFAULT 1")
        if "situacao" not in columns:
            c.execute("ALTER TABLE championships ADD COLUMN situacao TEXT NOT NULL DEFAULT 'em_andamento'")
        if "incluir_no_ranking" not in columns:
            c.execute("ALTER TABLE championships ADD COLUMN incluir_no_ranking INTEGER NOT NULL DEFAULT 1")

    c.execute("SELECT id, categoria, inicio FROM championships WHERE ranking_categoria IS NULL")
    for row in c.fetchall():
        category = identify_ranking_category(dict(row))
        if category:
            c.execute(
                "UPDATE championships SET ranking_categoria = ? WHERE id = ?",
                (category, row["id"])
            )
    conn.commit()
    
    # Criar ou atualizar admin
    c.execute("SELECT id FROM users WHERE email = ?", (admin_email,))
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (email, password_hash, is_admin, created_at) VALUES (?, ?, 1, ?)",
            (admin_email, hash_password(admin_password), datetime.now().isoformat())
        )
        conn.commit()
        
    # Verificar se precisa rodar carga inicial (se categorias estiver vazio)
    c.execute("SELECT COUNT(*) as count FROM categories")
    if c.fetchone()["count"] == 0 and os.path.exists(SEED_FILE):
        seed_data(SEED_FILE, conn)

    apply_data_migrations(conn)
    conn.close()

MAGNETO_LIVRE_PLAYOFF = {
    "nome": "Magneto Livre Playoff 2026/27",
    "categoria": "Magneto Livre",
    "inicio": "2026-12-10",
    "etapas": 5,
    "descartes": 0,
    "periodicidade": "semanal",
    "ultima_etapa_em_dobro": False,
    "tabela_pontuacao": "Padrão GT Racing",
    # Corridas: 10/12/2026, 17/12/2026, 07/01/2027 e 14/01/2027; grande final (5ª etapa) em 21/01/2027.
    "datas_das_etapas": ["2026-12-10", "2026-12-17", "2027-01-07", "2027-01-14", "2027-01-21"],
    # GT1 (corte 6,0s) e GT2 (corte 6,2s). Os 6 primeiros de cada vão para a final.
    "subdivisoes": [
        {"subdivisao": "GT1", "tempo_de_corte": "6,0s", "sobem": 6, "rebaixados": 0},
        {"subdivisao": "GT2", "tempo_de_corte": "6,2s", "sobem": 6, "rebaixados": 0},
    ],
    "ranking_categoria": "magneto",
    "regras_confirmadas": True,
    "situacao": "em_andamento",
    # Extraoficial: não afeta classificação para os campeonatos oficiais.
    "incluir_no_ranking": False,
}

def _migration_done(c, nome: str) -> bool:
    c.execute("SELECT nome FROM data_migrations WHERE nome = ?", (nome,))
    return bool(c.fetchone())

def _mark_migration(c, nome: str):
    sql = "INSERT INTO data_migrations (nome, aplicada_em) VALUES (?, ?)"
    if is_postgres():
        sql += " RETURNING nome"  # a tabela não tem coluna id
    c.execute(sql, (nome, datetime.now().isoformat()))

def apply_data_migrations(conn):
    """Cargas de dados que rodam uma única vez, inclusive no banco de produção."""
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS data_migrations (nome TEXT PRIMARY KEY, aplicada_em TEXT NOT NULL)")
    conn.commit()

    _migrate_create_playoff(conn)
    _migrate_playoff_gt1_gt2(conn)
    _migrate_playoff_final_stage(conn)
    _migrate_formula_stage2_fix(conn)

# Em 18/12/2026 a 2ª etapa do Magneto Livre Playoff (17/12) foi importada por engano
# na 2ª etapa da V Fórmula Magneto 2026. Volta o resultado original (post de 17/11),
# conferido com a auditoria e com as imagens exportadas em 15/12/2026.
FORMULA_ETAPA2_ORIGINAL = {
    "GT1": ["Moch", "Gustavo", "Bruno", "Pezão", "Grego", "Anthero", "Marco Aurélio",
            "Tchelli", "Eder Martins", "Rafael Lopes", "Helo Martins", "Luli"],
    "GT2": ["Samuel", "Makalé", "Tony", "Pita", "Raul Marani", "Gerson Simionato", "Carioca",
            "Edson Pedro", "Bola", "Boné", "Fonseca", "Marcos Guiduce", "Cavalca"],
}
FORMULA_ETAPA2_ERRADA_GT1 = ["Gustavo", "Rafael Lopes", "Rhanan", "Samuel", "Luli", "Moch", "Pezão",
                             "Cordeiro", "Makalé", "Marco Aurélio", "Pita", "Grego", "Boné", "Tchelli",
                             "Raul Marani", "Bruno"]
# Pilotos que ganharam a categoria Fórmula Magneto só por causa da importação errada.
FORMULA_ETAPA2_PILOTOS_ADICIONADOS = ["Adilson Miranda", "Damus", "Eurico Seródio", "Felipe Dutra",
                                      "Felipinho", "Furlan", "Geraldo", "Marcelo Dutra", "Osmar", "Regis Bock"]

def _migrate_formula_stage2_fix(conn):
    c = conn.cursor()
    nome_migracao = "2026-12-v-formula-etapa2-desfaz-playoff"
    if _migration_done(c, nome_migracao):
        return

    c.execute("SELECT * FROM championships WHERE nome = ?", ("V Fórmula Magneto 2026",))
    camp = c.fetchone()
    resultados = json.loads(camp["resultados"]) if camp else {}
    atual_gt1 = next((r for r in resultados.get("GT1", []) if r["etapa"] == 2), None)
    # Só corrige se a etapa ainda estiver com o resultado do playoff.
    if camp and atual_gt1 and atual_gt1["ordem_de_chegada"] == FORMULA_ETAPA2_ERRADA_GT1:
        data = "2026-11-17"
        url = "https://gtautomodelismo.blogspot.com/2026/11/2-etapa-v-formula-magneto-2026.html"
        for sub, ordem in FORMULA_ETAPA2_ORIGINAL.items():
            resultados[sub] = [r for r in resultados.get(sub, []) if r["etapa"] != 2]
            resultados[sub].append({"etapa": 2, "data": data, "ordem_de_chegada": ordem, "origem": "blog"})
            resultados[sub].sort(key=lambda r: r["etapa"])

        datas = json.loads(camp["datas_das_etapas"])
        datas[1] = data
        fontes = json.loads(camp["fontes_blog"])
        fontes["2"] = url

        auditoria = json.loads(camp["auditoria"])
        anterior = auditoria.get("2") or {}
        historico = list(anterior.get("historico", []))
        if anterior:
            historico.append({k: v for k, v in anterior.items() if k != "historico"})
        auditoria["2"] = {
            "url": url,
            "origem": "correcao",
            "registrado_em": datetime.now().isoformat(),
            "usuario": "correção administrativa",
            "observacao": "Resultado do Magneto Livre Playoff (2ª etapa, 17/12/2026) importado por engano. "
                          "Restaurada a ordem original do post de 17/11/2026.",
            "ordem_de_chegada": FORMULA_ETAPA2_ORIGINAL,
            "pilotos_cadastrados": [],
            "decisoes_manuais": {},
            "resultados_manuais_conferidos": {},
            "editado_manualmente": False,
            "por_subdivisao": {},
            "historico": historico,
        }
        c.execute(
            "UPDATE championships SET resultados = ?, datas_das_etapas = ?, fontes_blog = ?, auditoria = ? WHERE id = ?",
            (json.dumps(resultados, ensure_ascii=False), json.dumps(datas), json.dumps(fontes, ensure_ascii=False),
             json.dumps(auditoria, ensure_ascii=False), camp["id"]),
        )

        # Tira a Fórmula Magneto de quem só ganhou a categoria pela importação errada.
        c.execute("SELECT resultados FROM championships WHERE categoria = ?", ("Fórmula Magneto",))
        correram = {
            nome
            for row in c.fetchall()
            for etapas in json.loads(row["resultados"]).values()
            for r in etapas
            for nome in r.get("ordem_de_chegada", [])
        }
        for nome in FORMULA_ETAPA2_PILOTOS_ADICIONADOS:
            if nome in correram:
                continue
            c.execute("SELECT id, provas FROM pilots WHERE nome = ?", (nome,))
            row = c.fetchone()
            if not row:
                continue
            provas = json.loads(row["provas"])
            novas = [p for p in provas if p.get("categoria") != "Fórmula Magneto"]
            if novas != provas:
                c.execute("UPDATE pilots SET provas = ? WHERE id = ?", (json.dumps(novas, ensure_ascii=False), row["id"]))

    _mark_migration(c, nome_migracao)
    conn.commit()

def _migrate_playoff_final_stage(conn):
    """A grande final de 21/01/2027 vira a 5ª etapa do playoff e soma pontos."""
    c = conn.cursor()
    nome_migracao = "2027-01-magneto-livre-playoff-final"
    if _migration_done(c, nome_migracao):
        return
    camp = MAGNETO_LIVRE_PLAYOFF
    c.execute(
        "UPDATE championships SET etapas = ?, datas_das_etapas = ? WHERE nome = ?",
        (camp["etapas"], json.dumps(camp["datas_das_etapas"]), camp["nome"]),
    )
    _mark_migration(c, nome_migracao)
    conn.commit()

def _playoff_subdivision_for(provas: List[Dict[str, Any]]) -> Optional[str]:
    """GT1 do Gran Turismo (ou da Fórmula, se não corre o GT) vai para GT1; os demais para GT2."""
    for categoria in ("Gran Turismo", "Fórmula Magneto"):
        prova = next((p for p in provas if p.get("categoria") == categoria), None)
        if prova:
            return "GT1" if prova.get("subdivisao") == "GT1" else "GT2"
    return None

def _migrate_playoff_gt1_gt2(conn):
    """Playoff passa de categoria única para GT1 (corte 6,0s) e GT2 (corte 6,2s)."""
    c = conn.cursor()
    nome_migracao = "2026-12-magneto-livre-playoff-gt1-gt2"
    if _migration_done(c, nome_migracao):
        return

    camp = MAGNETO_LIVRE_PLAYOFF
    c.execute("UPDATE categories SET subdivisoes = ? WHERE nome = ?", (json.dumps(["GT1", "GT2"]), camp["categoria"]))
    c.execute(
        "UPDATE championships SET subdivisoes = ?, datas_das_etapas = ?, inicio = ? WHERE nome = ?",
        (
            json.dumps(camp["subdivisoes"], ensure_ascii=False),
            json.dumps(camp["datas_das_etapas"]),
            camp["inicio"],
            camp["nome"],
        ),
    )

    # Cada piloto do playoff vai para GT1 ou GT2 conforme a subdivisão que já tem nos campeonatos magneto.
    c.execute("SELECT id, provas FROM pilots")
    for row in c.fetchall():
        provas = json.loads(row["provas"])
        prova = next((p for p in provas if p.get("categoria") == camp["categoria"]), None)
        nova = _playoff_subdivision_for(provas)
        if prova and nova and prova.get("subdivisao") != nova:
            prova["subdivisao"] = nova
            c.execute("UPDATE pilots SET provas = ? WHERE id = ?", (json.dumps(provas, ensure_ascii=False), row["id"]))

    _mark_migration(c, nome_migracao)
    conn.commit()

def _migrate_create_playoff(conn):
    c = conn.cursor()
    nome_migracao = "2026-12-magneto-livre-playoff"
    if _migration_done(c, nome_migracao):
        return

    camp = MAGNETO_LIVRE_PLAYOFF
    c.execute("SELECT id FROM categories WHERE nome = ?", (camp["categoria"],))
    if not c.fetchone():
        c.execute("INSERT INTO categories (nome, subdivisoes) VALUES (?, ?)", (camp["categoria"], json.dumps(["GT1", "GT2"])))

    c.execute("SELECT id FROM championships WHERE nome = ?", (camp["nome"],))
    if not c.fetchone():
        c.execute("""
            INSERT INTO championships (
                nome, categoria, inicio, etapas, descartes, periodicidade,
                ultima_etapa_em_dobro, tabela_pontuacao, datas_das_etapas,
                subdivisoes, resultados, fontes_blog, auditoria, ranking_categoria, regras_confirmadas,
                situacao, incluir_no_ranking
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            camp["nome"], camp["categoria"], camp["inicio"], camp["etapas"], camp["descartes"],
            camp["periodicidade"], 1 if camp["ultima_etapa_em_dobro"] else 0, camp["tabela_pontuacao"],
            json.dumps(camp["datas_das_etapas"]), json.dumps(camp["subdivisoes"], ensure_ascii=False),
            "{}", "{}", "{}", camp["ranking_categoria"], 1 if camp["regras_confirmadas"] else 0,
            camp["situacao"], 1 if camp["incluir_no_ranking"] else 0,
        ))

    # Pilotos dos campeonatos magneto já aparecem no lançamento manual do playoff.
    c.execute("SELECT id, provas FROM pilots")
    for row in c.fetchall():
        provas = json.loads(row["provas"])
        magneto = any(p.get("categoria") in ("Gran Turismo", "Fórmula Magneto") for p in provas)
        if magneto and not any(p.get("categoria") == camp["categoria"] for p in provas):
            provas.append({"categoria": camp["categoria"], "subdivisao": _playoff_subdivision_for(provas)})
            c.execute("UPDATE pilots SET provas = ? WHERE id = ?", (json.dumps(provas, ensure_ascii=False), row["id"]))

    _mark_migration(c, nome_migracao)
    conn.commit()

def seed_data(filepath: str, conn: Optional[Any] = None):
    should_close = False
    if conn is None:
        conn = get_db()
        should_close = True
        
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    c = conn.cursor()
    
    # Categorias
    for cat in data.get("categorias", []):
        c.execute(
            "INSERT OR REPLACE INTO categories (nome, subdivisoes) VALUES (?, ?)",
            (cat["nome"], json.dumps(cat.get("subdivisoes", ["GT1", "GT2", "GT3"]), ensure_ascii=False))
        )
        
    # Tabelas de pontuação
    for tab in data.get("tabelas_de_pontuacao", []):
        c.execute(
            "INSERT OR REPLACE INTO scoring_tables (nome, pontos_por_posicao, regra_alem_da_tabela) VALUES (?, ?, ?)",
            (tab["nome"], json.dumps(tab.get("pontos_por_posicao", []), ensure_ascii=False), tab.get("regra_alem_da_tabela", ""))
        )
        
    # Pilotos
    for pil in data.get("pilotos", []):
        c.execute(
            "INSERT OR REPLACE INTO pilots (nome, apelidos, provas) VALUES (?, ?, ?)",
            (pil["nome"], json.dumps(pil.get("apelidos_no_blog", []), ensure_ascii=False), json.dumps(pil.get("provas", []), ensure_ascii=False))
        )
        
    # Campeonatos
    for camp in data.get("campeonatos", []):
        c.execute("""
            INSERT OR REPLACE INTO championships (
                nome, categoria, inicio, etapas, descartes, periodicidade,
                ultima_etapa_em_dobro, tabela_pontuacao, datas_das_etapas,
                subdivisoes, resultados, fontes_blog, auditoria, ranking_categoria, regras_confirmadas,
                situacao, incluir_no_ranking
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            camp["nome"],
            camp["categoria"],
            camp.get("inicio", ""),
            camp.get("etapas", 6),
            camp.get("descartes", 1),
            camp.get("periodicidade", "semanal"),
            1 if camp.get("ultima_etapa_em_dobro", True) else 0,
            camp.get("tabela_pontuacao", "Padrão GT Racing"),
            json.dumps(camp.get("datas_das_etapas", []), ensure_ascii=False),
            json.dumps(camp.get("subdivisoes", []), ensure_ascii=False),
            json.dumps(camp.get("resultados", {}), ensure_ascii=False),
            json.dumps(camp.get("fontes_blog", {}), ensure_ascii=False),
            json.dumps(camp.get("auditoria", {}), ensure_ascii=False),
            identify_ranking_category(camp),
            1 if camp.get("regras_confirmadas", True) else 0,
            camp.get("situacao", "em_andamento"),
            1 if camp.get("incluir_no_ranking", True) else 0,
        ))
        
    conn.commit()
    if should_close:
        conn.close()

def generate_calendar(inicio_str: str, etapas: int, periodicidade: str) -> List[str]:
    try:
        dt = datetime.strptime(inicio_str, "%Y-%m-%d")
    except Exception:
        dt = datetime.now()
        
    deltas = {
        "diaria": timedelta(days=1),
        "semanal": timedelta(days=7),
        "quinzenal": timedelta(days=14),
        "mensal": timedelta(days=30)
    }
    step = deltas.get(periodicidade.lower(), timedelta(days=7))
    
    datas = []
    curr = dt
    for _ in range(etapas):
        datas.append(curr.strftime("%Y-%m-%d"))
        curr += step
    return datas

def export_backup_json() -> Dict[str, Any]:
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM categories ORDER BY id ASC")
    cats = []
    for r in c.fetchall():
        cats.append({
            "nome": r["nome"],
            "subdivisoes": json.loads(r["subdivisoes"])
        })
        
    c.execute("SELECT * FROM scoring_tables ORDER BY id ASC")
    tabs = []
    for r in c.fetchall():
        tabs.append({
            "nome": r["nome"],
            "pontos_por_posicao": json.loads(r["pontos_por_posicao"]),
            "regra_alem_da_tabela": r["regra_alem_da_tabela"]
        })
        
    c.execute("SELECT * FROM pilots ORDER BY nome ASC")
    pils = []
    for r in c.fetchall():
        pils.append({
            "nome": r["nome"],
            "apelidos_no_blog": json.loads(r["apelidos"]),
            "provas": json.loads(r["provas"])
        })
        
    c.execute("SELECT * FROM championships ORDER BY id ASC")
    camps = []
    for r in c.fetchall():
        camps.append({
            "nome": r["nome"],
            "categoria": r["categoria"],
            "ranking_categoria": r["ranking_categoria"],
            "regras_confirmadas": bool(r["regras_confirmadas"]),
            "situacao": r["situacao"],
            "incluir_no_ranking": bool(r["incluir_no_ranking"]),
            "inicio": r["inicio"],
            "etapas": r["etapas"],
            "descartes": r["descartes"],
            "periodicidade": r["periodicidade"],
            "ultima_etapa_em_dobro": bool(r["ultima_etapa_em_dobro"]),
            "tabela_pontuacao": r["tabela_pontuacao"],
            "datas_das_etapas": json.loads(r["datas_das_etapas"]),
            "subdivisoes": json.loads(r["subdivisoes"]),
            "resultados": json.loads(r["resultados"]),
            "fontes_blog": json.loads(r["fontes_blog"]),
            "auditoria": json.loads(r["auditoria"])
        })
        
    conn.close()
    
    return {
        "gerado_em": datetime.now().strftime("%Y-%m-%d"),
        "observacoes": [
            "Backup oficial gerado pelo sistema Classificação Geral · GT Racing Slot Car."
        ],
        "categorias": cats,
        "tabelas_de_pontuacao": tabs,
        "pilotos": pils,
        "campeonatos": camps
    }

def restore_backup_json(data: Dict[str, Any]):
    conn = get_db()
    c = conn.cursor()
    
    # Limpar e recarregar
    if is_postgres():
        c.execute("TRUNCATE TABLE championships, pilots, scoring_tables, categories RESTART IDENTITY CASCADE")
    else:
        c.execute("DELETE FROM categories")
        c.execute("DELETE FROM scoring_tables")
        c.execute("DELETE FROM pilots")
        c.execute("DELETE FROM championships")
        try:
            c.execute("DELETE FROM sqlite_sequence")
        except Exception:
            pass
    
    # Categorias
    for cat in data.get("categorias", []):
        c.execute(
            "INSERT INTO categories (nome, subdivisoes) VALUES (?, ?)",
            (cat["nome"], json.dumps(cat.get("subdivisoes", ["GT1", "GT2", "GT3"]), ensure_ascii=False))
        )
        
    # Tabelas
    for tab in data.get("tabelas_de_pontuacao", []):
        c.execute(
            "INSERT INTO scoring_tables (nome, pontos_por_posicao, regra_alem_da_tabela) VALUES (?, ?, ?)",
            (tab["nome"], json.dumps(tab.get("pontos_por_posicao", []), ensure_ascii=False), tab.get("regra_alem_da_tabela", ""))
        )
        
    # Pilotos
    for pil in data.get("pilotos", []):
        c.execute(
            "INSERT INTO pilots (nome, apelidos, provas) VALUES (?, ?, ?)",
            (pil["nome"], json.dumps(pil.get("apelidos_no_blog", []), ensure_ascii=False), json.dumps(pil.get("provas", []), ensure_ascii=False))
        )
        
    # Campeonatos
    for camp in data.get("campeonatos", []):
        c.execute("""
            INSERT INTO championships (
                nome, categoria, inicio, etapas, descartes, periodicidade,
                ultima_etapa_em_dobro, tabela_pontuacao, datas_das_etapas,
                subdivisoes, resultados, fontes_blog, auditoria, ranking_categoria, regras_confirmadas,
                situacao, incluir_no_ranking
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            camp["nome"],
            camp["categoria"],
            camp.get("inicio", ""),
            camp.get("etapas", 6),
            camp.get("descartes", 1),
            camp.get("periodicidade", "semanal"),
            1 if camp.get("ultima_etapa_em_dobro", True) else 0,
            camp.get("tabela_pontuacao", "Padrão GT Racing"),
            json.dumps(camp.get("datas_das_etapas", []), ensure_ascii=False),
            json.dumps(camp.get("subdivisoes", []), ensure_ascii=False),
            json.dumps(camp.get("resultados", {}), ensure_ascii=False),
            json.dumps(camp.get("fontes_blog", {}), ensure_ascii=False),
            json.dumps(camp.get("auditoria", {}), ensure_ascii=False),
            identify_ranking_category(camp),
            1 if camp.get("regras_confirmadas", True) else 0,
            camp.get("situacao", "em_andamento"),
            1 if camp.get("incluir_no_ranking", True) else 0,
        ))
        
    conn.commit()
    conn.close()
