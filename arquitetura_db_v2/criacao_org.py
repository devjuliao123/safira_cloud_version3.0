from flask import Flask, request, jsonify, render_template
import psycopg2
import re

app = Flask(__name__)

# Configurações do Banco de Dados
DB_NAME = "db_safira_softwares"
DB_CONFIG = {
    "host": "localhost",
    "port": "5432",
    "user": "postgres",
    "password": "xbala"
}

def conectar(db=DB_NAME):
    try:
        conn = psycopg2.connect(
            database=db,
            **DB_CONFIG
        )
        conn.autocommit = True
        return conn
    except Exception as e:
        print(f"Erro conexão: {e}")
        return None

def criar_database():
    conn = psycopg2.connect(
        database="postgres",
        **DB_CONFIG
    )
    conn.autocommit = True
    cur = conn.cursor()

    cur.execute(f"SELECT 1 FROM pg_database WHERE datname = '{DB_NAME}'")
    existe = cur.fetchone()

    if not existe:
        cur.execute(f"CREATE DATABASE {DB_NAME}")

    cur.close()
    conn.close()

def inicializar():
    criar_database()
    conn = conectar()
    if not conn: return
    
    cur = conn.cursor()
    # Mantemos a tabela apenas para registro de nomes, mas o controle de ID agora olha o Schema físico
    cur.execute("""
        CREATE TABLE IF NOT EXISTS public.tbl_organizacoes (
            numero INT PRIMARY KEY,
            nome TEXT NOT NULL,
            schema TEXT NOT NULL,
            criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    cur.close()
    conn.close()

def proximo_numero():
    """
    Busca diretamente no sistema do PostgreSQL todos os schemas físicos existentes
    que começam com 'org_', descobre o maior número e define o próximo sequencial.
    """
    conn = conectar()
    if not conn:
        return 1

    cur = conn.cursor()
    # Consulta o catálogo de schemas do PostgreSQL buscando padrões 'org_%'
    cur.execute("""
        SELECT nspname 
        FROM pg_catalog.pg_namespace 
        WHERE nspname LIKE 'org_%'
    """)
    schemas = cur.fetchall()
    cur.close()
    conn.close()

    maior_numero = 0

    # Varre os schemas encontrados e extrai a parte numérica
    for (nome_schema,) in schemas:
        try:
            # Extrai apenas os números após o 'org_'
            numero_extraido = int(re.sub(r'[^0-9]', '', nome_schema))
            if numero_extraido > maior_numero:
                maior_numero = numero_extraido
        except ValueError:
            continue

    # O próximo código sequencial será o maior encontrado + 1
    return maior_numero + 1

def carregar_sql():
    try:
        with open("schema/schema_base.sql", "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""

def executar_schema(conn, schema):
    cur = conn.cursor()
    sql = carregar_sql()
    if sql:
        cur.execute(f"SET search_path TO {schema}")
        cur.execute(sql)
    conn.commit()
    cur.close()

# --- ROTAS API ---

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/proximo-id")
def get_proximo_id():
    """Retorna o próximo código sequencial baseado nos schemas físicos do banco"""
    prox = proximo_numero()
    schema_formatado = f"org_{str(prox).zfill(4)}"
    return jsonify({"sucesso": True, "proximo": schema_formatado})

@app.route("/organizacoes")
def listar_orgs():
    conn = conectar()
    if not conn: return jsonify([])
    
    cur = conn.cursor()
    cur.execute("SELECT numero, nome, schema FROM public.tbl_organizacoes ORDER BY numero DESC")
    rows = cur.fetchall()
    cur.close()
    conn.close()
    
    lista = [{"numero": r[0], "nome": r[1], "schema": r[2]} for r in rows]
    return jsonify(lista)

@app.route("/criar-organizacao", methods=["POST"])
def criar_org():
    data = request.json
    nome = data.get("nome")

    if not nome:
        return jsonify({"status": "erro", "mensagem": "Nome é obrigatório"}), 400

    conn = conectar()
    if not conn:
        return jsonify({"status": "erro", "mensagem": "Erro de conexão com o banco"}), 500

    try:
        # 1. Identifica dinamicamente o próximo número lendo os SCHEMAS reais do banco
        numero = proximo_numero()
        schema = f"org_{str(numero).zfill(4)}"

        cur = conn.cursor()
        
        # 2. Registra na tabela pública com o número sequencial exato
        cur.execute("""
            INSERT INTO public.tbl_organizacoes (numero, nome, schema)
            VALUES (%s, %s, %s)
        """, (numero, nome, schema))

        # 3. Cria o Schema físico no PostgreSQL
        cur.execute(f"CREATE SCHEMA {schema}")
        
        # 4. Popula o novo schema
        executar_schema(conn, schema)

        conn.commit()
        cur.close()
        conn.close()

        return jsonify({"status": "ok", "schema": schema, "numero": numero})

    except Exception as e:
        if conn: conn.close()
        return jsonify({"status": "erro", "mensagem": str(e)}), 500

if __name__ == "__main__":
    inicializar()
    app.run(debug=True)