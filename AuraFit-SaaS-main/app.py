import eventlet
eventlet.monkey_patch()

from flask import Flask, render_template, request, redirect, url_for, session, g, jsonify, flash
from flask_cors import CORS
from functools import wraps
import sqlite3
from groq import Groq
from datetime import datetime, timedelta
import re
import json
import math
import os
import random
from dotenv import load_dotenv
from flask_socketio import SocketIO, emit, join_room, leave_room
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

from db import get_db, close_connection, extrair_blocos_treino, determinar_status_imc, get_plano_do_aluno, get_plano_personal, plano_inclui

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'chave_secreta_super_segura')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
CORS(app)

socketio = SocketIO(app, cors_allowed_origins="*")

# Online users tracking
usuarios_online = set()

# Upload config
UPLOAD_FOLDER = os.path.join('static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def salvar_arquivo(arquivo, subpasta):
    """Salva arquivo de upload e retorna o caminho relativo."""
    if arquivo and arquivo.filename and allowed_file(arquivo.filename):
        ext = arquivo.filename.rsplit('.', 1)[1].lower()
        nome_unico = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{os.urandom(4).hex()}.{ext}"
        caminho = os.path.join(UPLOAD_FOLDER, subpasta, nome_unico)
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        arquivo.save(caminho)
        return '/' + os.path.join('static', 'uploads', subpasta, nome_unico).replace('\\', '/')
    return ''

from api import api_bp
app.register_blueprint(api_bp)

from webhook import webhook_bp
app.register_blueprint(webhook_bp)

DATABASE = os.getenv('DATABASE_PATH', 'usuarios.db')

# --- DECORADORES DE SEGURANÇA (RBAC) ---

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'usuario_logado' not in session:
            flash('Faça login para acessar o sistema.', 'erro')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'usuario_logado' not in session:
            flash('Faça login para acessar o sistema.', 'erro')
            return redirect(url_for('login'))
        if session.get('usuario_tipo') != 'admin':
            flash('Acesso negado. Área restrita a administradores.', 'erro')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def personal_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'usuario_logado' not in session:
            flash('Faça login para acessar o sistema.', 'erro')
            return redirect(url_for('login'))
        if session.get('usuario_tipo') not in ['personal', 'admin']:
            flash('Acesso negado. Área restrita a personal trainers.', 'erro')
            if session.get('usuario_tipo') == 'aluno':
                return redirect(url_for('meus_treinos'))
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def verificar_acesso_aluno(email_aluno):
    """Verifica se o usuário logado pode acessar dados de um aluno específico."""
    if 'usuario_logado' not in session:
        return False
    if session.get('usuario_tipo') == 'admin':
        return True
    if session.get('usuario_tipo') == 'personal':
        db = get_db()
        aluno = db.cursor().execute(
            "SELECT personal_vinculado FROM usuarios WHERE email = ?",
            (email_aluno,)
        ).fetchone()
        return aluno and aluno['personal_vinculado'] == session['usuario_logado']
    if session.get('usuario_tipo') == 'aluno':
        return session['usuario_logado'] == email_aluno
    return False

def verificar_plano_e_redirecionar(email_aluno, recurso):
    """Verifica se o plano do personal do aluno inclui o recurso.
    Redireciona com flash se não tiver acesso. Retorna True se ok."""
    if session.get('usuario_tipo') == 'admin':
        return True
    tem_acesso = False
    if session.get('usuario_tipo') == 'personal':
        tem_acesso = plano_inclui(session.get('plano_assinatura', 'start'), recurso)
    else:
        tem_acesso = plano_inclui(get_plano_do_aluno(email_aluno), recurso)
    if not tem_acesso:
        flash('Faça o upgrade do seu plano para acessar este recurso.', 'erro')
        return False
    return True

@app.context_processor
def injetar_usuario():
    if 'usuario_logado' in session:
        db = get_db()
        user = db.cursor().execute("SELECT foto_perfil FROM usuarios WHERE email=?", (session['usuario_logado'],)).fetchone()
        return {
            'current_user': {
                'email': session.get('usuario_logado'),
                'role': session.get('usuario_tipo'),
                'nome': session.get('usuario_nome', ''),
                'sobrenome': session.get('usuario_sobrenome', ''),
                'id': session.get('usuario_id'),
                'plano_assinatura': session.get('plano_assinatura', 'start'),
                'foto_perfil': user['foto_perfil'] if user else None,
            }
        }
    return {'current_user': None}

@app.teardown_appcontext
def close_connection(exception):
    close_db = getattr(g, '_database', None)
    if close_db is not None:
        close_db.close()

def init_db():
    db = sqlite3.connect(DATABASE)
    cursor = db.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            senha TEXT NOT NULL,
            nome TEXT NOT NULL,
            sobrenome TEXT NOT NULL,
            cpf TEXT UNIQUE NOT NULL,
            telefone TEXT NOT NULL,
            tipo TEXT NOT NULL,
            role TEXT DEFAULT 'aluno',
            personal_vinculado TEXT,
            limitacoes TEXT,
            plano_assinatura TEXT DEFAULT 'start',
            ativo INTEGER DEFAULT 1
        )
    """)
    
    try:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN ativo INTEGER DEFAULT 1")
    except sqlite3.OperationalError:
        pass
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS treinos_gerados (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_email TEXT NOT NULL,
            treino_texto TEXT NOT NULL,
            data_criacao TEXT NOT NULL,
            data_validade TEXT NOT NULL,
            status TEXT DEFAULT 'pendente',
            nivel TEXT,
            foco TEXT,
            objetivo TEXT,
            FOREIGN KEY(usuario_email) REFERENCES usuarios(email)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS historico_treino (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_email TEXT NOT NULL,
            tipo_treino TEXT NOT NULL,
            cargas_anotadas TEXT NOT NULL,
            data_execucao TEXT NOT NULL,
            FOREIGN KEY(usuario_email) REFERENCES usuarios(email)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agenda_disponivel (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            personal_email TEXT NOT NULL,
            data TEXT NOT NULL,        
            horario TEXT NOT NULL,     
            vagas_totais INTEGER NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS checkins_aulas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agenda_id INTEGER NOT NULL,
            aluno_email TEXT NOT NULL,
            status TEXT DEFAULT 'Pendente', 
            FOREIGN KEY(agenda_id) REFERENCES agenda_disponivel(id),
            FOREIGN KEY(aluno_email) REFERENCES usuarios(email)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS agenda_eventos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            personal_email TEXT NOT NULL,
            titulo TEXT NOT NULL,
            aluno_email TEXT DEFAULT '',
            inicio TEXT NOT NULL,
            fim TEXT NOT NULL,
            categoria TEXT DEFAULT 'treino',
            cor TEXT DEFAULT '#3B82F6',
            local_academia TEXT DEFAULT '',
            FOREIGN KEY(personal_email) REFERENCES usuarios(email)
        )
    """)
    try:
        cursor.execute("ALTER TABLE agenda_eventos ADD COLUMN aluno_email TEXT DEFAULT ''")
    except sqlite3.OperationalError: pass
    try:
        cursor.execute("ALTER TABLE agenda_eventos ADD COLUMN local_academia TEXT DEFAULT ''")
    except sqlite3.OperationalError: pass

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS historico_progresso (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_email TEXT NOT NULL,
            peso REAL NOT NULL,
            altura REAL NOT NULL,
            imc REAL NOT NULL,
            status_imc TEXT NOT NULL,
            braco_esq REAL,
            braco_dir REAL,
            cintura REAL,
            torax REAL,
            quadril REAL,
            dobra_torax REAL DEFAULT 0,
            dobra_abdomen REAL DEFAULT 0,
            dobra_coxa REAL DEFAULT 0,
            dobra_triceps REAL DEFAULT 0,
            dobra_suprailiaca REAL DEFAULT 0,
            percentual_gordura REAL DEFAULT 0,
            massa_magra REAL DEFAULT 0,
            data_registro TEXT NOT NULL,
            FOREIGN KEY(usuario_email) REFERENCES usuarios(email)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS mensagens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            remetente_email TEXT NOT NULL,
            destinatario_email TEXT NOT NULL,
            mensagem TEXT NOT NULL,
            data_envio TEXT NOT NULL,
            lida INTEGER DEFAULT 0,
            FOREIGN KEY(remetente_email) REFERENCES usuarios(email),
            FOREIGN KEY(destinatario_email) REFERENCES usuarios(email)
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS mensagens_chat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            remetente_id TEXT NOT NULL,
            destinatario_id TEXT NOT NULL,
            conteudo TEXT NOT NULL,
            data_envio TEXT NOT NULL,
            mensagem TEXT,
            timestamp TEXT,
            lida INTEGER DEFAULT 0
        )
    """)
    
    try:
        cursor.execute("ALTER TABLE mensagens_chat ADD COLUMN conteudo TEXT")
    except sqlite3.OperationalError: pass
    try:
        cursor.execute("UPDATE mensagens_chat SET conteudo = mensagem WHERE conteudo IS NULL")
    except: pass
    try:
        cursor.execute("ALTER TABLE mensagens_chat ADD COLUMN data_envio TEXT")
    except sqlite3.OperationalError: pass
    try:
        cursor.execute("UPDATE mensagens_chat SET data_envio = timestamp WHERE data_envio IS NULL")
    except: pass
    
    try:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN limitacoes TEXT")
    except sqlite3.OperationalError: pass

    try:
        cursor.execute("ALTER TABLE historico_treino ADD COLUMN alerta_visto INTEGER DEFAULT 0")
    except sqlite3.OperationalError: pass

    try:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN role TEXT")
    except sqlite3.OperationalError: pass

    try:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN plano_assinatura TEXT DEFAULT 'basico'")
    except sqlite3.OperationalError: pass

    for col in ['foto_perfil', 'foto_capa', 'bio', 'instagram', 'twitter', 'facebook']:
        try:
            cursor.execute(f"ALTER TABLE usuarios ADD COLUMN {col} TEXT DEFAULT ''")
        except sqlite3.OperationalError: pass

    try:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN data_cadastro TEXT DEFAULT ''")
    except sqlite3.OperationalError: pass

    for col in ['objetivo', 'restricoes', 'calorias_alvo', 'dados_json']:
        try:
            cursor.execute(f"ALTER TABLE dietas ADD COLUMN {col} TEXT DEFAULT ''")
        except sqlite3.OperationalError: pass
    try:
        cursor.execute("ALTER TABLE dietas ADD COLUMN calorias_alvo INTEGER DEFAULT 0")
    except sqlite3.OperationalError: pass
    try:
        cursor.execute("ALTER TABLE dietas ADD COLUMN status TEXT DEFAULT 'pendente'")
    except sqlite3.OperationalError: pass
    try:
        cursor.execute("ALTER TABLE dietas ADD COLUMN nivel_atividade TEXT DEFAULT ''")
    except sqlite3.OperationalError: pass
    try:
        cursor.execute("ALTER TABLE dietas ADD COLUMN peso TEXT DEFAULT ''")
    except sqlite3.OperationalError: pass

    cursor.execute("UPDATE usuarios SET role = tipo WHERE role IS NULL OR role = '' OR role != tipo")

    # Migrate legacy 'basico' plan to 'start'
    cursor.execute("UPDATE usuarios SET plano_assinatura = 'start' WHERE plano_assinatura = 'basico'")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS feed_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            personal_id TEXT NOT NULL,
            conteudo TEXT NOT NULL,
            imagem_post TEXT DEFAULT '',
            data_criacao TEXT NOT NULL,
            FOREIGN KEY(personal_id) REFERENCES usuarios(email)
        )
    """)
    try:
        cursor.execute("ALTER TABLE feed_posts ADD COLUMN imagem_post TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS post_reacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            usuario_id TEXT NOT NULL,
            emoji TEXT NOT NULL,
            FOREIGN KEY(post_id) REFERENCES feed_posts(id),
            FOREIGN KEY(usuario_id) REFERENCES usuarios(email),
            UNIQUE(post_id, usuario_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS post_comentarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            usuario_id TEXT NOT NULL,
            texto TEXT NOT NULL,
            data_criacao TEXT NOT NULL,
            FOREIGN KEY(post_id) REFERENCES feed_posts(id),
            FOREIGN KEY(usuario_id) REFERENCES usuarios(email)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dietas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            aluno_email TEXT NOT NULL,
            personal_email TEXT NOT NULL,
            data_criacao TEXT NOT NULL,
            data_atualizacao TEXT NOT NULL,
            objetivo TEXT DEFAULT '',
            restricoes TEXT DEFAULT '',
            calorias_alvo INTEGER DEFAULT 0,
            dados_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'pendente',
            nivel_atividade TEXT DEFAULT '',
            peso TEXT DEFAULT '',
            FOREIGN KEY(aluno_email) REFERENCES usuarios(email),
            FOREIGN KEY(personal_email) REFERENCES usuarios(email)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dieta_refeicoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dieta_id INTEGER NOT NULL,
            nome TEXT NOT NULL,
            horario TEXT NOT NULL,
            FOREIGN KEY(dieta_id) REFERENCES dietas(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS dieta_alimentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            refeicao_id INTEGER NOT NULL,
            alimento TEXT NOT NULL,
            quantidade TEXT NOT NULL,
            observacao TEXT,
            FOREIGN KEY(refeicao_id) REFERENCES dieta_refeicoes(id) ON DELETE CASCADE
        )
    """)

    try:
        cursor.execute("""
            INSERT INTO usuarios (email, senha, nome, sobrenome, cpf, telefone, tipo, role)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, ('admin@admin.com', generate_password_hash('admin123'), 'Administrador', 'Master', '000.000.000-00', '000000000', 'admin', 'admin'))
    except sqlite3.IntegrityError: pass

    try:
        cursor.execute("""
            INSERT INTO usuarios (email, senha, nome, sobrenome, cpf, telefone, tipo, role, plano_assinatura)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('lukas.atademos@gmail.com', generate_password_hash('123'), 'Lukas', 'Atademos', '111.111.111-11', '999999999', 'personal', 'personal', 'elite'))
    except sqlite3.IntegrityError: pass
    cursor.execute("UPDATE usuarios SET plano_assinatura = 'elite' WHERE email = 'lukas.atademos@gmail.com'")

    try:
        cursor.execute("""
            INSERT INTO usuarios (email, senha, nome, sobrenome, cpf, telefone, tipo, role, personal_vinculado)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, ('giovanelli.contato7@gmail.com', generate_password_hash('123'), 'Giovanelli', 'Contato', '222.222.222-22', '888888888', 'aluno', 'aluno', 'lukas.atademos@gmail.com'))
    except sqlite3.IntegrityError: pass
    
    db.commit()
    db.close()

def chamar_ia_nutricao_groq(objetivo, calorias_alvo, peso, restricoes):
    prompt = (
        f"Você é um nutricionista de elite. Crie um plano alimentar para: "
        f"Objetivo: {objetivo}, Peso do Aluno: {peso}kg, Calorias: {calorias_alvo}kcal, Restrições: {restricoes}. "
        f"REGRAS ESTRITAS DE CÁLCULO:\n"
        f"1. A quantidade de proteína deve ser calculada estritamente com base no peso do aluno ({peso}kg), "
        f"utilizando a meta de 1.8g a 2.0g de proteína por quilo corporal (g/kg). "
        f"2. Ajuste os carboidratos e gorduras para baixo para que o total de calorias não ultrapasse {calorias_alvo}kcal.\n"
        f"3. Você DEVE validar a matemática antes de responder. Lembre-se que: "
        f"(Proteína * 4) + (Carboidrato * 4) + (Gordura * 9) DEVE ser igual a {calorias_alvo}. "
        f"Não entregue valores arredondados ou discrepantes.\n"
        f"REGRA DE EXCLUSÃO ABSOLUTA: Você deve ler atentamente o campo Restrições Alimentares ({restricoes}). "
        f"Se houver qualquer ingrediente listado ali, é terminantemente PROIBIDO incluí-lo ou qualquer derivado dele na dieta. "
        f"Por exemplo, se constar 'Não como peixe', você NÃO pode incluir salmão, atum, frutos do mar ou frutos da pesca "
        f"em nenhuma refeição. Substitua por outras fontes de proteína equivalentes (como frango, carne bovina magra, ovos "
        f"ou porco). Revise o JSON final antes de enviar para garantir que nenhum alimento proibido passou despercebido.\n"
        f"REGRAS DE SUPLEMENTAÇÃO: Você está autorizado e incentivado a incluir suplementos básicos e eficientes "
        f"na rotina do aluno, como Whey Protein (como fonte de proteína prática), Creatina (3g a 5g diárias), "
        f"e Vitaminas (Complexo B, Vitamina D, Multivitamínicos no café da manhã), integrando-os nas refeições "
        f"adequadas (ex: pós-treino ou café da manhã) ou criando um bloco de refeição específico para Suplementação "
        f"se preferir.\n"
        f"REGRAS DE SUBSTITUTOS: Para CADA alimento principal de uma refeição, você DEVE obrigatoriamente fornecer "
        f"3 opções de alimentos substitutos na mesma categoria (carboidrato por carboidrato, proteína por proteína). "
        f"Calcule a quantidade equivalente em gramas para que os macronutrientes do substituto sejam o mais próximo "
        f"possível do alimento principal.\n"
        f"REGRA ESTRITA: Retorne APENAS um objeto JSON válido. "
        f"Estrutura obrigatória: "
        f'{{ "macros_totais": {{ "calorias": {calorias_alvo}, "proteinas_g": 175, "carboidratos_g": 175, "gorduras_g": 67 }}, '
        f'"refeicoes": [ {{ "nome": "Almoço", "horario": "13:00", "alimentos": [ '
        f'{{ "item_principal": "Arroz integral cozido", "quantidade_principal": "120g", "observacao": "pesado cozido", '
        f'"substitutos": [ '
        f'{{ "item": "Macarrão integral cozido", "quantidade": "60g" }}, '
        f'{{ "item": "Batata doce assada", "quantidade": "110g" }}, '
        f'{{ "item": "Mandioca cozida", "quantidade": "90g" }} '
        f"] }} ] }} ] }}"
    )
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        temperature=0.7,
        messages=[{"role": "user", "content": prompt}]
    )
    return response.choices[0].message.content

def filtrar_restricoes(dados_dieta, restricoes):
    """Remove alimentos que contenham ingredientes proibidos."""
    if not restricoes or not dados_dieta:
        return dados_dieta
    palavras_proibidas = [p.strip().lower() for p in restricoes.replace(',', ' ').split()]
    for ref in dados_dieta.get('refeicoes', []):
        ref['alimentos'] = [
            a for a in ref['alimentos']
            if not any(p in a.get('alimento', '').lower() for p in palavras_proibidas)
        ]
    return dados_dieta

SUBSTITUTOS_PADRAO = {
    'arroz': [{"item": "Macarrão integral cozido", "quantidade": "60g"}, {"item": "Batata doce assada", "quantidade": "110g"}, {"item": "Mandioca cozida", "quantidade": "90g"}],
    'batata': [{"item": "Arroz integral cozido", "quantidade": "80g"}, {"item": "Macarrão integral cozido", "quantidade": "70g"}, {"item": "Inhame cozido", "quantidade": "100g"}],
    'frango': [{"item": "Carne bovina magra grelhada", "quantidade": "120g"}, {"item": "Lombo suíno grelhado", "quantidade": "120g"}, {"item": "Peito de peru", "quantidade": "130g"}],
    'carne': [{"item": "Peito de frango grelhado", "quantidade": "130g"}, {"item": "Filé de peixe grelhado", "quantidade": "150g"}, {"item": "Ovos inteiros", "quantidade": "4 unidades"}],
    'ovo': [{"item": "Claras de ovo", "quantidade": "6 unidades"}, {"item": "Whey protein", "quantidade": "30g"}, {"item": "Peito de frango desfiado", "quantidade": "80g"}],
    'pão': [{"item": "Torrada integral", "quantidade": "2 fatias"}, {"item": "Tapioca", "quantidade": "60g"}, {"item": "Aveia em flocos", "quantidade": "40g"}],
    'macarrão': [{"item": "Arroz integral cozido", "quantidade": "100g"}, {"item": "Batata doce assada", "quantidade": "120g"}, {"item": "Quinoa em grãos cozida", "quantidade": "80g"}],
    'whey': [{"item": "Claras de ovo pasteurizadas", "quantidade": "200ml"}, {"item": "Iogurte grego natural", "quantidade": "200g"}, {"item": "Peito de frango desfiado", "quantidade": "80g"}],
    'banana': [{"item": "Maçã com casca", "quantidade": "1 unidade"}, {"item": "Pêra", "quantidade": "1 unidade"}, {"item": "Mamão papaia", "quantidade": "1/2 unidade"}],
    'feijão': [{"item": "Lentilha cozida", "quantidade": "80g"}, {"item": "Grão-de-bico cozido", "quantidade": "80g"}, {"item": "Ervilha seca cozida", "quantidade": "70g"}],
    'iogurte': [{"item": "Leite desnatado", "quantidade": "250ml"}, {"item": "Kefir natural", "quantidade": "200ml"}, {"item": "Queijo cottage", "quantidade": "100g"}],
}

def adicionar_substitutos_padrao(dados_dieta):
    """Adiciona substitutos padrão para alimentos que ainda não os possuem."""
    if not dados_dieta:
        return dados_dieta
    for ref in dados_dieta.get('refeicoes', []):
        for a in ref.get('alimentos', []):
            if not a.get('substitutos'):
                nome = a.get('alimento', '').lower()
                subs = []
                for palavra, subs_lista in SUBSTITUTOS_PADRAO.items():
                    if palavra in nome:
                        subs = subs_lista
                        break
                a['substitutos'] = subs
    return dados_dieta

def chamar_ia_groq(objetivo, foco, nivel, frequencia_dias, limitacoes="Nenhuma"):
    if str(frequencia_dias) == '5':
        letras_exigidas = "TREINO A, TREINO B, TREINO C, TREINO D e TREINO E"
        instrucao_marcadores = "MARCADOR_TREINO_A, MARCADOR_TREINO_B, MARCADOR_TREINO_C, MARCADOR_TREINO_D e MARCADOR_TREINO_E"
    elif str(frequencia_dias) == '4':
        letras_exigidas = "TREINO A, TREINO B, TREINO C e TREINO D"
        instrucao_marcadores = "MARCADOR_TREINO_A, MARCADOR_TREINO_B, MARCADOR_TREINO_C e MARCADOR_TREINO_D"
    elif str(frequencia_dias) == '3':
        letras_exigidas = "TREINO A, TREINO B e TREINO C"
        instrucao_marcadores = "MARCADOR_TREINO_A, MARCADOR_TREINO_B e MARCADOR_TREINO_C"
    elif str(frequencia_dias) == '2':
        letras_exigidas = "TREINO A e TREINO B"
        instrucao_marcadores = "MARCADOR_TREINO_A e MARCADOR_TREINO_B"
    else:
        letras_exigidas = "TREINO A"
        instrucao_marcadores = "MARCADOR_TREINO_A"

    prompt = (
        f"Você é um Personal Trainer Sênior com 20 anos de experiência. Monte uma ficha de treino personalizada.\n\n"
        f"DADOS DO ALUNO:\n"
        f"- Nível: {nivel.upper()}\n"
        f"- Objetivo: {objetivo}\n"
        f"- Foco: {foco}\n"
        f"- Frequência: {frequencia_dias} dias/semana\n"
        f"- Limitações: {limitacoes}\n\n"
        f"ANÁLISE DAS LIMITAÇÕES:\n"
        f"Analise como fisioterapeuta. Se houver dores/lesões, substitua exercícios contraindicados:\n"
        f"- Joelho (menisco, LCA): evitar agachamento profundo, leg press pesado. Substituir por cadeira extensora, agachamento parcial, stiff unilateral.\n"
        f"- Ombro (bursite, manguito): evitar desenvolvimento atrás, crucifixo pesado. Substituir por desenvolvimento frontal, elevação lateral leve.\n"
        f"- Coluna (hérnia, lombalgia): evitar terra, agachamento com barra. Substituir por agachamento goblet, stiff unilateral, hiperextensão.\n"
        f"- Punho: evitar rosca direta com barra. Substituir por rosca alternada neutra, rosca polia com corda.\n"
        f"Condições de saúde:\n"
        f"- Pressão alta: evitar isometria máxima, apneia. Pausas de 60-90s.\n"
        f"- Diabetes: manter ritmo contínuo, pouca pausa.\n"
        f"- Asma: evitar séries acima de 20 reps, pausas completas.\n"
        f"- Cardiopatia: carga moderada, 12-15 reps, pausas de 60-90s.\n"
        f"Sem limitações → treino normal.\n\n"
        f"DIVISÃO DOS GRUPOS MUSCULARES POR DIA:\n"
        f"Sempre seguir esta tabela. NUNCA misturar grupos de dias diferentes.\n"
        f"1 dia: TREINO A = Corpo Inteiro.\n"
        f"2 dias: TREINO A = Peito, Tríceps, Ombro, Abdômen | TREINO B = Costas, Bíceps, Pernas.\n"
        f"3 dias: TREINO A = Peito, Tríceps, Ombro | TREINO B = Costas, Bíceps, Abdômen | TREINO C = Pernas.\n"
        f"4 dias: TREINO A = Peito, Tríceps | TREINO B = Costas, Bíceps | TREINO C = Pernas | TREINO D = Ombros, Abdômen.\n"
        f"5 dias: TREINO A = Peito, Tríceps | TREINO B = Costas, Bíceps | TREINO C = Pernas | TREINO D = Ombros, Trapézio | TREINO E = Abdômen.\n\n"
        f"FOCO MUSCULAR → distribua mais exercícios para: {foco}\n"
        f"OBJETIVO → adapte séries/reps:\n"
        f"- Emagrecimento: 3-4x12-15, descanso 30-45s\n"
        f"- Hipertrofia: 3-5x8-12, descanso 60s\n"
        f"- Força: 4-5x4-8, descanso 90-120s\n"
        f"- Resistência: 3x15-20, descanso 30s\n\n"
        f"REGRAS DE FORMATAÇÃO:\n"
        f"1. Proibido termos como 'IA', 'inteligência artificial', 'modelo de linguagem', 'Groq'.\n"
        f"2. NADA de textos, saudações ou observações antes/depois. Vá direto aos blocos.\n"
        f"3. Use os marcadores EXATAMENTE nesta ordem: {instrucao_marcadores}\n"
        f"4. Formato: MARCADOR_TREINO_X na linha, depois 8 exercícios numerados (4 de cada grupo).\n"
        f"5. Ao final de CADA bloco, adicione: CARDIO: 20 min - Esteira/Bike (alternar dias).\n\n"
        f"EXEMPLO DE SAÍDA CORRETA PARA 5 DIAS:\n"
        f"MARCADOR_TREINO_A\n"
        f"1. Supino Reto - 4x12\n"
        f"2. Supino Inclinado - 4x12\n"
        f"3. Crucifixo Máquina - 4x12\n"
        f"4. Cross Over - 3x15\n"
        f"5. Tríceps Polia - 4x12\n"
        f"6. Tríceps Francês - 3x12\n"
        f"7. Tríceps Testa - 3x12\n"
        f"8. Tríceps Coice - 3x12\n"
        f"CARDIO: 20 min - Corrida leve na esteira\n"
        f"MARCADOR_TREINO_B\n"
        f"1. Puxada Alta - 4x12\n"
        f"2. Remada Curvada - 4x12\n"
        f"3. Remada Unilateral - 4x12\n"
        f"4. Pulldown - 4x12\n"
        f"5. Rosca Direta - 4x12\n"
        f"6. Rosca Martelo - 3x12\n"
        f"7. Rosca Scott - 3x12\n"
        f"8. Rosca Concentrada - 3x12\n"
        f"CARDIO: 20 min - Bicicleta\n"
        f"MARCADOR_TREINO_C\n"
        f"1. Agachamento - 4x12\n"
        f"2. Leg Press - 4x12\n"
        f"3. Cadeira Extensora - 4x12\n"
        f"4. Agachamento Bulgaro - 4x12\n"
        f"5. Mesa Flexora - 4x12\n"
        f"6. Stiff - 4x12\n"
        f"7. Panturrilha em Pé - 4x15\n"
        f"8. Panturrilha Sentado - 4x15\n"
        f"CARDIO: 20 min - Esteira inclinada\n"
        f"MARCADOR_TREINO_D\n"
        f"1. Desenvolvimento Máquina - 4x12\n"
        f"2. Elevação Lateral - 4x15\n"
        f"3. Elevação Frontal - 3x12\n"
        f"4. Crucifixo Inverso - 3x15\n"
        f"5. Encolhimento com Halteres - 4x15\n"
        f"6. Encolhimento na Barra - 4x15\n"
        f"7. Desenvolvimento Arnold - 3x12\n"
        f"8. Elevação Lateral Curvada - 3x15\n"
        f"CARDIO: 20 min - Bicicleta\n"
        f"MARCADOR_TREINO_E\n"
        f"1. Abdominal Supra - 4x20\n"
        f"2. Abdominal Infra - 4x15\n"
        f"3. Prancha - 4x30s\n"
        f"4. Abdominal Canivete - 3x15\n"
        f"5. Elevação de Pernas - 3x15\n"
        f"6. Abdominal Oblíquo - 3x15\n"
        f"7. Prancha Lateral - 3x30s\n"
        f"8. Abdominal Reverse Crunch - 3x15\n"
        f"CARDIO: 20 min - Corrida leve na esteira\n\n"
        f"REGRAS CRÍTICAS — NÃO DESCUMPRIR:\n"
        f"- TREINO A tem SÓ peito e tríceps. SEM ombro, costas, bíceps, pernas ou abdômen.\n"
        f"- TREINO B tem SÓ costas e bíceps. SEM peito, ombro, tríceps, pernas ou abdômen.\n"
        f"- TREINO C tem SÓ pernas. SEM peito, costas, braços, ombros ou abdômen.\n"
        f"- TREINO D tem SÓ ombros (e trapézio se 5 dias). SEM peito, costas, braços ou pernas.\n"
        f"- TREINO E tem SÓ abdômen (se 5 dias). SEM musculação de outros grupos.\n"
        f"- Para 4 dias: não existe TREINO E.\n"
        f"- Para 3 dias: não existe TREINO D e E.\n"
        f"- Para 2 dias: não existe TREINO C, D e E.\n"
        f"- Para 1 dia: só TREINO A.\n"
        f"- Cada bloco: 8 exercícios no total, divididos em 4 de cada grupo muscular do dia.\n"
        f"  Ex: TREINO A = 4 de peito + 4 de tríceps | TREINO B = 4 de costas + 4 de bíceps | TREINO C = 8 de pernas | TREINO D = 8 de ombros/trapézio | TREINO E = 8 de abdômen."
    )
    
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        temperature=0.7,
        messages=[{"role": "user", "content": prompt}]
    )
    return response.choices[0].message.content



# --- ROTAS DE AUTENTICAÇÃO ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    erro = None
    sucesso = None
    if request.method == 'POST':
        acao = request.form.get('acao')
        email = request.form.get('email').strip().lower()
        senha = request.form.get('senha')
        
        if acao == 'cadastrar':
            nome = request.form.get('nome').strip()
            sobrenome = request.form.get('sobrenome').strip()
            cpf = request.form.get('cpf').strip()
            telefone = request.form.get('telefone').strip()
            tipo = request.form.get('tipo') 
            personal_vinculado = request.form.get('personal_vinculado', '').strip().lower()
            
            # Check plan limit
            limit_ok = True
            if tipo == 'aluno' and personal_vinculado:
                from db import contar_alunos_do_personal, plano_limite_alunos
                plan = get_plano_personal(personal_vinculado)
                limite = plano_limite_alunos(plan)
                atual = contar_alunos_do_personal(personal_vinculado)
                if atual >= limite:
                    erro = f"Este personal atingiu o limite de {limite} alunos no plano {plan.upper()}."
                    limit_ok = False
            
            if limit_ok:
                try:
                    db = get_db()
                    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    senha_hash = generate_password_hash(senha)
                    db.cursor().execute("""
                        INSERT INTO usuarios (email, senha, nome, sobrenome, cpf, telefone, tipo, role, personal_vinculado, data_cadastro)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (email, senha_hash, nome, sobrenome, cpf, telefone, tipo, tipo, personal_vinculado if tipo == 'aluno' else None, agora))
                    db.commit()
                    sucesso = "Cadastro realizado com sucesso! Faça o login."
                except sqlite3.IntegrityError:
                    erro = "E-mail ou CPF já cadastrados!"
                
        elif acao == 'login':
            db = get_db()
            usuario = db.cursor().execute('SELECT * FROM usuarios WHERE email = ?', (email,)).fetchone()
            if usuario and check_password_hash(usuario['senha'], senha):
                session['usuario_logado'] = usuario['email']
                session['usuario_tipo'] = usuario['tipo']
                session['usuario_nome'] = usuario['nome']
                session['usuario_sobrenome'] = usuario['sobrenome']
                session['usuario_id'] = usuario['id']
                session['plano_assinatura'] = usuario['plano_assinatura'] if usuario['plano_assinatura'] else 'start'
                if usuario['tipo'] == 'admin': return redirect(url_for('painel_admin'))
                elif usuario['tipo'] == 'personal': return redirect(url_for('painel_personal'))
                else: return redirect(url_for('meus_treinos'))
            else: erro = "E-mail ou Senha incorretos!"
    return render_template('login.html', erro=erro, sucesso=sucesso)

# --- ROTA DE CADASTRO SEPARADA ---

@app.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    erro = None
    sucesso = None
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        senha = request.form.get('senha')
        nome = request.form.get('nome', '').strip()
        sobrenome = request.form.get('sobrenome', '').strip()
        tipo = request.form.get('tipo', 'aluno')
        telefone = request.form.get('telefone', '').strip()
        cpf = request.form.get('cpf', '').strip()
        personal_vinculado = request.form.get('personal_vinculado', '').strip().lower()
        if not email or not senha or not nome or not sobrenome or not telefone:
            erro = "Preencha todos os campos obrigatórios."
        elif tipo == 'aluno' and not cpf:
            erro = "CPF é obrigatório para alunos."
        elif tipo == 'aluno' and len(cpf.replace('.','').replace('-','').strip()) != 11:
            erro = "CPF inválido."
        else:
            if tipo == 'aluno' and personal_vinculado:
                from db import contar_alunos_do_personal, plano_limite_alunos
                plan = get_plano_personal(personal_vinculado)
                limite = plano_limite_alunos(plan)
                atual = contar_alunos_do_personal(personal_vinculado)
                if atual >= limite:
                    erro = f"Este personal atingiu o limite de {limite} alunos no plano {plan.upper()}."
            if not erro:
                try:
                    db = get_db()
                    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    senha_hash = generate_password_hash(senha)
                    db.cursor().execute("""
                        INSERT INTO usuarios (email, senha, nome, sobrenome, cpf, telefone, tipo, role, personal_vinculado, data_cadastro)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (email, senha_hash, nome, sobrenome, cpf, telefone, tipo, tipo, personal_vinculado if tipo == 'aluno' else None, agora))
                    db.commit()
                    sucesso = "Conta criada com sucesso! Faça o login."
                except sqlite3.IntegrityError:
                    erro = "E-mail ou CPF já cadastrados!"
    return render_template('cadastro.html', erro=erro, sucesso=sucesso)

# --- RECUPERAÇÃO DE SENHA (FLUXO SIMULADO) ---

@app.route('/esqueceu_senha', methods=['GET', 'POST'])
def esqueceu_senha():
    erro = None
    sucesso = None
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        db = get_db()
        usuario = db.cursor().execute("SELECT email FROM usuarios WHERE email=?", (email,)).fetchone()
        if usuario:
            codigo = str(random.randint(1000, 9999))
            session['recovery_email'] = email
            session['recovery_code'] = codigo
            flash(f'Código de verificação: {codigo}', 'sucesso')
            return redirect(url_for('email_enviado', email=email))
        else:
            erro = "E-mail não encontrado."
    return render_template('esqueceu_senha.html', erro=erro, sucesso=sucesso)

@app.route('/email_enviado')
def email_enviado():
    email = request.args.get('email', session.get('recovery_email', ''))
    return render_template('email_enviado.html', email=email)

@app.route('/verificar_codigo', methods=['GET', 'POST'])
def verificar_codigo():
    erro = None
    if request.method == 'POST':
        d1 = request.form.get('d1', '')
        d2 = request.form.get('d2', '')
        d3 = request.form.get('d3', '')
        d4 = request.form.get('d4', '')
        codigo_digitado = d1 + d2 + d3 + d4
        codigo_real = session.get('recovery_code', '')
        if codigo_digitado == codigo_real and codigo_real:
            return redirect(url_for('reset_senha'))
        else:
            erro = "Código inválido. Tente novamente."
    return render_template('verificar_codigo.html', erro=erro)

@app.route('/reset_senha', methods=['GET', 'POST'])
def reset_senha():
    erro = None
    email = session.get('recovery_email')
    if not email:
        return redirect(url_for('login'))
    if request.method == 'POST':
        senha = request.form.get('senha', '')
        confirmar = request.form.get('confirmar_senha', '')
        if not senha or len(senha) < 4:
            erro = "A senha deve ter pelo menos 4 caracteres."
        elif senha != confirmar:
            erro = "As senhas não conferem."
        else:
            db = get_db()
            senha_hash = generate_password_hash(senha)
            db.cursor().execute("UPDATE usuarios SET senha=? WHERE email=?", (senha_hash, email))
            db.commit()
            session.pop('recovery_email', None)
            session.pop('recovery_code', None)
            flash('Senha redefinida com sucesso! Faça o login.', 'sucesso')
            return redirect(url_for('login'))
    return render_template('reset_senha.html', erro=erro)

# --- ROTAS DE VÍNCULO E ACESSO DO PERSONAL ---

@app.route('/compartilhado/desvincular/<string:email_aluno>')
@personal_required
def desvincular_aluno(email_aluno):
    if not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado. Este aluno não está vinculado a você.', 'erro')
        return redirect(url_for('painel_personal'))
    db = get_db()
    db.cursor().execute("UPDATE usuarios SET personal_vinculado = NULL WHERE email = ?", (email_aluno,))
    db.cursor().execute("UPDATE treinos_gerados SET status = 'arquivado' WHERE usuario_email = ?", (email_aluno,))
    db.commit()
    if session['usuario_tipo'] == 'admin': return redirect(url_for('painel_admin'))
    return redirect(url_for('painel_personal'))

@app.route('/personal/alterar_senha_aluno', methods=['POST'])
@personal_required
def personal_alterar_senha_aluno():
    db = get_db()
    email_aluno = request.form.get('email_aluno')
    if email_aluno and not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado. Este aluno não está vinculado a você.', 'erro')
        return redirect(url_for('painel_personal'))
    nova_senha = request.form.get('nova_senha', '').strip()
    if email_aluno and nova_senha:
        db.cursor().execute("UPDATE usuarios SET senha = ? WHERE email = ?", (generate_password_hash(nova_senha), email_aluno))
        db.commit()
    return redirect(url_for('painel_personal'))

@app.route('/personal/editar_aluno', methods=['POST'])
@personal_required
def personal_editar_aluno():
    db = get_db()
    email_aluno = request.form.get('email_aluno', '')
    if not email_aluno or not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado.', 'erro')
        return redirect(url_for('painel_personal'))

    nome = request.form.get('nome', '').strip()
    sobrenome = request.form.get('sobrenome', '').strip()
    novo_email = request.form.get('email', '').strip().lower()
    telefone = request.form.get('telefone', '').strip()
    nivel = request.form.get('nivel', '').strip()
    nova_senha = request.form.get('senha', '').strip()

    updates = []
    params = []
    if nome and sobrenome:
        updates.append("nome=?")
        params.append(nome)
        updates.append("sobrenome=?")
        params.append(sobrenome)
    if novo_email:
        updates.append("email=?")
        params.append(novo_email)
    if telefone:
        updates.append("telefone=?")
        params.append(telefone)
    if nivel:
        updates.append("nivel=?")
        params.append(nivel)
    if nova_senha:
        updates.append("senha=?")
        params.append(generate_password_hash(nova_senha))

    if updates:
        params.append(email_aluno)
        sql = "UPDATE usuarios SET " + ", ".join(updates) + " WHERE email=?"
        db.cursor().execute(sql, params)
        db.commit()
        flash(f'Dados de {nome or "aluno"} atualizados com sucesso!', 'sucesso')
    else:
        flash('Nenhum dado para atualizar.', 'erro')

    return redirect(url_for('painel_personal'))

# --- FEED DA CONSULTORIA ---

@app.route('/personal/feed')
@personal_required
def personal_feed():
    email = session['usuario_logado']
    db = get_db()
    posts = db.cursor().execute("""
        SELECT id, conteudo, imagem_post, data_criacao
        FROM feed_posts
        WHERE personal_id = ?
        ORDER BY id DESC
    """, (email,)).fetchall()
    qtd_alunos = db.cursor().execute(
        "SELECT COUNT(*) as c FROM usuarios WHERE tipo='aluno' AND personal_vinculado=? AND ativo=1",
        (email,)
    ).fetchone()['c']
    return render_template('personal_feed.html', posts=posts, qtd_alunos=qtd_alunos)

@app.route('/personal/criar_post', methods=['POST'])
@personal_required
def criar_post():
    email = session['usuario_logado']
    conteudo = request.form.get('conteudo', '').strip()
    if not conteudo:
        flash('O post não pode estar vazio.', 'erro')
        return redirect(url_for('personal_feed'))
    imagem = salvar_arquivo(request.files.get('imagem_post'), 'posts')
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    db = get_db()
    cursor = db.cursor()
    cursor.execute(
        "INSERT INTO feed_posts (personal_id, conteudo, imagem_post, data_criacao) VALUES (?, ?, ?, ?)",
        (email, conteudo, imagem, agora)
    )
    post_id = cursor.lastrowid
    db.commit()

    # Notificação em tempo real para alunos vinculados
    cursor.execute("SELECT nome, sobrenome, foto_perfil FROM usuarios WHERE email=?", (email,))
    personal = cursor.fetchone()
    nome_personal = f"{personal['nome']} {personal['sobrenome']}" if personal else 'Personal'
    fp = personal['foto_perfil'] if personal else ''
    try:
        socketio.emit('nova_notificacao', {
            'post_id': post_id,
            'personal_nome': nome_personal,
            'personal_foto': fp,
            'conteudo': conteudo[:80],
            'imagem_post': imagem
        }, room=email, namespace='/')
    except Exception:
        pass

    flash('Post publicado com sucesso!', 'sucesso')
    return redirect(url_for('personal_feed'))

@app.route('/personal/excluir_post/<int:post_id>', methods=['POST'])
@personal_required
def excluir_post(post_id):
    email = session['usuario_logado']
    db = get_db()
    post = db.cursor().execute(
        "SELECT id, imagem_post FROM feed_posts WHERE id=? AND personal_id=?",
        (post_id, email)
    ).fetchone()
    if post:
        if post['imagem_post']:
            caminho = os.path.join('static', 'uploads', 'posts', os.path.basename(post['imagem_post']))
            if os.path.exists(caminho):
                os.remove(caminho)
        db.cursor().execute("DELETE FROM feed_posts WHERE id=?", (post_id,))
        db.commit()
        flash('Post excluído.', 'sucesso')
    else:
        flash('Post não encontrado.', 'erro')
    return redirect(url_for('personal_feed'))

@app.route('/feed')
@login_required
def ver_feed():
    email = session['usuario_logado']
    db = get_db()
    if session['usuario_tipo'] == 'personal':
        return redirect(url_for('personal_feed'))
    aluno = db.cursor().execute(
        "SELECT personal_vinculado FROM usuarios WHERE email=?", (email,)
    ).fetchone()
    if not aluno or not aluno['personal_vinculado']:
        flash('Você não está vinculado a um personal.', 'erro')
        return redirect(url_for('meus_treinos'))
    personal_email = aluno['personal_vinculado']
    personal = db.cursor().execute(
        "SELECT nome, sobrenome, foto_perfil FROM usuarios WHERE email=?", (personal_email,)
    ).fetchone()
    if not personal:
        flash('Personal não encontrado.', 'erro')
        return redirect(url_for('meus_treinos'))

    posts_raw = db.cursor().execute("""
        SELECT id, conteudo, imagem_post, data_criacao
        FROM feed_posts
        WHERE personal_id = ?
        ORDER BY id DESC
    """, (personal_email,)).fetchall()

    # Buscar reações e comentários de uma vez
    post_ids = [p['id'] for p in posts_raw]

    reacoes = {}
    if post_ids:
        placeholders = ','.join(['?'] * len(post_ids))
        rows = db.cursor().execute(f"""
            SELECT post_id, emoji, COUNT(*) as total
            FROM post_reacoes
            WHERE post_id IN ({placeholders})
            GROUP BY post_id, emoji
        """, post_ids).fetchall()
        for r in rows:
            pid = r['post_id']
            if pid not in reacoes:
                reacoes[pid] = {}
            reacoes[pid][r['emoji']] = r['total']

    # Reação do usuário logado
    user_reacao = {}
    if post_ids:
        rows = db.cursor().execute(f"""
            SELECT post_id, emoji
            FROM post_reacoes
            WHERE post_id IN ({placeholders}) AND usuario_id=?
        """, (*post_ids, email)).fetchall()
        for r in rows:
            user_reacao[r['post_id']] = r['emoji']

    # Contagem de comentários por post
    comentarios_count = {}
    if post_ids:
        rows = db.cursor().execute(f"""
            SELECT post_id, COUNT(*) as total
            FROM post_comentarios
            WHERE post_id IN ({placeholders})
            GROUP BY post_id
        """, post_ids).fetchall()
        for r in rows:
            comentarios_count[r['post_id']] = r['total']

    posts = []
    for p in posts_raw:
        d = dict(p)
        d['reacoes'] = reacoes.get(p['id'], {})
        d['user_reacao'] = user_reacao.get(p['id'])
        d['comentarios_count'] = comentarios_count.get(p['id'], 0)
        posts.append(d)

    return render_template('aluno_feed.html',
        posts=posts,
        personal=dict(personal),
        personal_email=personal_email)

# --- API REAÇÕES E COMENTÁRIOS ---

@app.route('/api/reagir/<int:post_id>', methods=['POST'])
@login_required
def reagir_post(post_id):
    email = session['usuario_logado']
    dados = request.get_json(silent=True) or {}
    emoji = dados.get('emoji', '').strip()
    emojis_validos = {'🔥', '💪', '🚀', '👏'}
    if emoji not in emojis_validos:
        return {'erro': 'Emoji inválido'}, 400

    db = get_db()
    cursor = db.cursor()
    cursor.execute("""
        SELECT id, emoji FROM post_reacoes WHERE post_id=? AND usuario_id=?
    """, (post_id, email))
    existente = cursor.fetchone()

    if existente:
        if existente['emoji'] == emoji:
            cursor.execute("DELETE FROM post_reacoes WHERE id=?", (existente['id'],))
            db.commit()
            return {'status': 'removida', 'emoji': emoji}
        else:
            cursor.execute("UPDATE post_reacoes SET emoji=? WHERE id=?", (emoji, existente['id']))
            db.commit()
            return {'status': 'atualizada', 'emoji': emoji}
    else:
        cursor.execute("""
            INSERT INTO post_reacoes (post_id, usuario_id, emoji) VALUES (?, ?, ?)
        """, (post_id, email, emoji))
        db.commit()
        return {'status': 'adicionada', 'emoji': emoji}

@app.route('/api/reacoes/<int:post_id>')
@login_required
def get_reacoes(post_id):
    db = get_db()
    rows = db.cursor().execute("""
        SELECT emoji, COUNT(*) as total
        FROM post_reacoes
        WHERE post_id=?
        GROUP BY emoji
    """, (post_id,)).fetchall()
    reacoes = {r['emoji']: r['total'] for r in rows}
    return {'reacoes': reacoes}

@app.route('/api/comentar/<int:post_id>', methods=['POST'])
@login_required
def comentar_post(post_id):
    email = session['usuario_logado']
    dados = request.get_json(silent=True) or {}
    texto = dados.get('texto', '').strip()
    if not texto or len(texto) > 500:
        return {'erro': 'Comentário inválido (max 500 caracteres)'}, 400
    db = get_db()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor = db.cursor()
    cursor.execute(
        "INSERT INTO post_comentarios (post_id, usuario_id, texto, data_criacao) VALUES (?, ?, ?, ?)",
        (post_id, email, texto, agora)
    )
    db.commit()
    # Buscar dados do usuário para retornar
    usuario = db.cursor().execute(
        "SELECT nome, sobrenome, foto_perfil FROM usuarios WHERE email=?", (email,)
    ).fetchone()
    return {
        'status': 'ok',
        'comentario': {
            'id': cursor.lastrowid,
            'usuario_id': email,
            'nome': f"{usuario['nome']} {usuario['sobrenome']}",
            'foto_perfil': usuario['foto_perfil'],
            'texto': texto,
            'data_criacao': agora
        }
    }

@app.route('/api/comentarios/<int:post_id>')
@login_required
def listar_comentarios(post_id):
    db = get_db()
    rows = db.cursor().execute("""
        SELECT c.id, c.usuario_id, c.texto, c.data_criacao,
               u.nome, u.sobrenome, u.foto_perfil
        FROM post_comentarios c
        JOIN usuarios u ON u.email = c.usuario_id
        WHERE c.post_id = ?
        ORDER BY c.id ASC
    """, (post_id,)).fetchall()
    comentarios = [{
        'id': r['id'],
        'usuario_id': r['usuario_id'],
        'nome': f"{r['nome']} {r['sobrenome']}",
        'foto_perfil': r['foto_perfil'],
        'texto': r['texto'],
        'data_criacao': r['data_criacao']
    } for r in rows]
    return {'comentarios': comentarios}

@app.route('/personal/criar_treino_manual/<string:email_aluno>', methods=['POST'])
@personal_required
def criar_treino_manual(email_aluno):
    if not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado. Este aluno não está vinculado a você.', 'erro')
        return redirect(url_for('painel_personal'))
    db = get_db()
    
    objetivo = request.form.get('objetivo')
    foco = request.form.get('foco')
    nivel = request.form.get('nivel')
    dias = request.form.get('dias', '5')
    
    perfil_aluno = db.cursor().execute("SELECT limitacoes FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()
    obs_medicas = perfil_aluno['limitacoes'] if perfil_aluno and perfil_aluno['limitacoes'] else "Nenhuma"
    
    try:
        treino_gerado = chamar_ia_groq(objetivo, foco, nivel, dias, obs_medicas)
        db.cursor().execute("UPDATE treinos_gerados SET status = 'arquivado' WHERE usuario_email = ? AND status = 'pendente'", (email_aluno,))
        
        cursor = db.cursor()
        cursor.execute("""
            INSERT INTO treinos_gerados (usuario_email, treino_texto, data_criacao, data_validade, status, nivel, foco, objetivo)
            VALUES (?, ?, ?, ?, 'pendente', ?, ?, ?)
        """, (email_aluno, treino_gerado, datetime.now().strftime("%d/%m/%Y"), (datetime.now() + timedelta(days=60)).strftime("%d/%m/%Y"), nivel, foco, objetivo))
        
        id_novo_treino = cursor.lastrowid
        db.commit()
        return redirect(url_for('personal_revisar_treino', id_treino=id_novo_treino))
    except Exception as e: return f"Erro na renovação técnica: {e}"

# --- PAINÉIS DE GERENCIAMENTO ---

@app.route('/admin')
@admin_required
def painel_admin():
    db = get_db()
    personais = db.cursor().execute('SELECT * FROM usuarios WHERE tipo = "personal" ORDER BY nome ASC').fetchall()
    estrutura_SaaS = {p['email']: [dict(a) for a in db.cursor().execute('SELECT * FROM usuarios WHERE tipo = "aluno" AND personal_vinculado = ? ORDER BY nome ASC', (p['email'],)).fetchall()] for p in personais}
    alunos_orfaos = db.cursor().execute('SELECT * FROM usuarios WHERE tipo = "aluno" AND (personal_vinculado IS NULL OR personal_vinculado = "") ORDER BY nome ASC').fetchall()
    total_personais = len(personais)
    total_alunos = db.cursor().execute('SELECT COUNT(*) as c FROM usuarios WHERE tipo = "aluno"').fetchone()['c']
    planos_elite = db.cursor().execute('SELECT COUNT(*) as c FROM usuarios WHERE tipo = "personal" AND (plano_assinatura = "elite" OR plano_assinatura = "VIP")').fetchone()['c']
    total_dietas = db.cursor().execute('SELECT COUNT(*) as c FROM dietas').fetchone()['c']
    total_treinos_ia = db.cursor().execute('SELECT COUNT(*) as c FROM treinos_gerados').fetchone()['c']
    uso_ia = total_dietas + total_treinos_ia
    personais = [dict(p) for p in personais]
    return render_template('painel_admin.html',
        estrutura=estrutura_SaaS,
        personais=personais,
        orfaos=alunos_orfaos,
        total_personais=total_personais, total_alunos=total_alunos,
        planos_elite=planos_elite, uso_ia=uso_ia)


@app.route('/admin/alterar_plano', methods=['POST'])
@admin_required
def admin_alterar_plano():
    email = request.form.get('email')
    plano = request.form.get('plano')
    if email and plano in ['start', 'pro', 'elite', 'VIP']:
        db = get_db()
        db.cursor().execute("UPDATE usuarios SET plano_assinatura = ? WHERE email = ? AND tipo = 'personal'", (plano, email))
        db.commit()
        flash(f'Plano de {email} alterado para {plano.upper()}.', 'sucesso')
    else:
        flash(f'Erro: plano inválido ou email não informado.', 'erro')
    return redirect(url_for('painel_admin'))


@app.route('/admin/suspender/<email>')
@admin_required
def admin_suspender(email):
    db = get_db()
    db.cursor().execute("UPDATE usuarios SET ativo = 0 WHERE email = ?", (email,))
    db.commit()
    flash(f'Conta de {email} suspensa.', 'erro')
    return redirect(url_for('painel_admin'))

@app.route('/admin/editar/<email>', methods=['GET', 'POST'])
@admin_required
def admin_editar(email):
    db = get_db()
    usuario = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()
    if not usuario:
        flash('Usuário não encontrado.', 'erro')
        return redirect(url_for('painel_admin'))

    if request.method == 'POST':
        nome = request.form.get('nome', '').strip()
        sobrenome = request.form.get('sobrenome', '').strip()
        novo_email = request.form.get('email', '').strip().lower()
        senha = request.form.get('senha', '').strip()
        cpf = request.form.get('cpf', '').strip()
        telefone = request.form.get('telefone', '').strip()
        plano = request.form.get('plano_assinatura', 'start')

        if nome and novo_email:
            senha_final = generate_password_hash(senha) if senha else usuario['senha']
            db.cursor().execute("""
                UPDATE usuarios SET nome=?, sobrenome=?, email=?, senha=?, cpf=?, telefone=?, plano_assinatura=?
                WHERE email=?
            """, (nome, sobrenome, novo_email, senha_final, cpf, telefone, plano, email))
            db.commit()
            flash(f'Dados de {nome} atualizados com sucesso!', 'sucesso')
        return redirect(url_for('painel_admin'))

    return render_template('admin_editar.html', usuario=dict(usuario))

# --- DASHBOARD FINANCEIRO ADMIN ---

PRECOS_PLANOS = {'start': 29.90, 'pro': 59.90, 'elite': 99.90, 'VIP': 0}

@app.route('/admin/financeiro')
@admin_required
def admin_financeiro():
    db = get_db()
    cursor = db.cursor()

    # 1. Faturamento Total
    usuarios = cursor.execute(
        "SELECT plano_assinatura FROM usuarios WHERE ativo=1"
    ).fetchall()
    faturamento_total = sum(PRECOS_PLANOS.get(u['plano_assinatura'], 0) for u in usuarios)

    # 2. Total Assinaturas Ativas (planos pagos: pro, elite, VIP)
    total_assinaturas = sum(1 for u in usuarios if u['plano_assinatura'] in ('pro', 'elite', 'VIP'))

    # 3. Faturamento do mês atual
    mes_atual = datetime.now().strftime("%Y-%m")
    usuarios_mes = [u for u in usuarios]  # estimativa simples: planos ativos
    # Para uma estimativa mais realista, pegamos todos os usuários ativos no mês
    faturamento_mes_atual = faturamento_total  # mensal = soma de todos os planos ativos

    # 4. Projeção de receita (12 meses)
    total_mensal = faturamento_total
    projecao_anual = total_mensal * 12

    # 5. Desempenho dos planos
    planos = {}
    for u in usuarios:
        p = u['plano_assinatura']
        planos.setdefault(p, {'count': 0, 'receita': 0})
        planos[p]['count'] += 1
        planos[p]['receita'] += PRECOS_PLANOS.get(p, 0)
    total_usuarios = len(usuarios) or 1
    planos_data = {}
    for p in ['start', 'pro', 'elite', 'VIP']:
        info = planos.get(p, {'count': 0, 'receita': 0})
        planos_data[p] = {
            'count': info['count'],
            'receita': info['receita'],
            'pct': round(info['count'] / total_usuarios * 100, 1)
        }

    # 6. Gráfico mensal (Stacked Bar - receita por plano por mês)
    ano_atual = datetime.now().year
    meses_nomes = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']
    # Para cada mês, calcular receita gerada por planos de contas criadas naquele mês
    # (como aproximação, já que não temos histórico de pagamentos)
    usuarios_com_data = cursor.execute(
        "SELECT plano_assinatura, data_cadastro FROM usuarios WHERE ativo=1 AND data_cadastro != ''"
    ).fetchall()

    monthly_pro = [0]*12
    monthly_elite = [0]*12
    monthly_vip = [0]*12

    for u in usuarios_com_data:
        try:
            dt = datetime.strptime(u['data_cadastro'][:7], "%Y-%m")
            if dt.year == ano_atual:
                mes_idx = dt.month - 1
                preco = PRECOS_PLANOS.get(u['plano_assinatura'], 0)
                if u['plano_assinatura'] == 'pro':
                    monthly_pro[mes_idx] += preco
                elif u['plano_assinatura'] == 'elite':
                    monthly_elite[mes_idx] += preco
                elif u['plano_assinatura'] == 'VIP':
                    monthly_vip[mes_idx] += preco
        except (ValueError, IndexError):
            pass

    chart_data = {
        'labels': meses_nomes,
        'pro': monthly_pro,
        'elite': monthly_elite,
        'vip': monthly_vip
    }

    return render_template('admin_financeiro.html',
        faturamento_total=faturamento_total,
        total_assinaturas=total_assinaturas,
        faturamento_mes_atual=total_mensal,
        projecao_anual=projecao_anual,
        planos=planos_data,
        chart_data=chart_data,
        current_user=cursor.execute(
            "SELECT nome, sobrenome, role FROM usuarios WHERE email=?",
            (session['usuario_logado'],)
        ).fetchone()
    )

@app.route('/personal')
def painel_personal():
    if 'usuario_logado' not in session or session['usuario_tipo'] != 'personal':
        flash('Acesso negado. Área restrita a personal trainers.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    
    # Atualiza sessão com dados atuais do DB
    dados_personal = db.cursor().execute(
        "SELECT plano_assinatura, nome, sobrenome FROM usuarios WHERE email = ?",
        (session['usuario_logado'],)
    ).fetchone()
    if dados_personal:
        session['plano_assinatura'] = dados_personal['plano_assinatura'] or 'start'
    
    alunos = db.cursor().execute("""
        SELECT u.*, t.data_validade, t.objetivo, t.foco, t.nivel 
        FROM usuarios u 
        LEFT JOIN treinos_gerados t ON u.email = t.usuario_email AND t.status = 'ativo'
        WHERE u.tipo = 'aluno' AND u.personal_vinculado = ? 
        ORDER BY u.nome ASC
    """, (session['usuario_logado'],)).fetchall()
    
    pendentes = db.cursor().execute("SELECT t.*, u.nome, u.sobrenome FROM treinos_gerados t JOIN usuarios u ON t.usuario_email = u.email WHERE t.status = 'pendente' AND u.personal_vinculado = ?", (session['usuario_logado'],)).fetchall()

    pedidos_dieta = db.cursor().execute("""
        SELECT d.id, d.aluno_email, d.objetivo, d.restricoes, d.calorias_alvo, d.peso, d.nivel_atividade, d.data_criacao,
               u.nome, u.sobrenome
        FROM dietas d
        JOIN usuarios u ON d.aluno_email = u.email
        WHERE d.status = 'pendente' AND u.personal_vinculado = ?
        ORDER BY d.data_criacao DESC
    """, (session['usuario_logado'],)).fetchall()
    
    notificacoes = db.cursor().execute("""
        SELECT h.*, u.nome, u.sobrenome
        FROM historico_treino h
        JOIN usuarios u ON h.usuario_email = u.email
        WHERE u.personal_vinculado = ? AND (h.alerta_visto IS NULL OR h.alerta_visto = 0)
        ORDER BY h.id DESC LIMIT 20
    """, (session['usuario_logado'],)).fetchall()
    alertas = []
    palavras_alerta = ['dor', 'dorme', 'dificuldade', 'lesão', 'lesao', 'estralo', 'estralou', 'não consegui', 'nao consegui', 'desconforto', 'queimação', 'queimacao', 'cansado extremo', 'não aguentei', 'nao aguentei', 'passar mal', 'tontura', 'vertigem']
    for n in notificacoes:
        texto = n['cargas_anotadas'].lower()
        if any(p in texto for p in palavras_alerta):
            alertas.append(n)
    
    total_planos = len(alunos)
    count_elite = sum(1 for a in alunos if (a['plano_assinatura'] or 'start').lower() in ['elite', 'vip'])
    count_pro = sum(1 for a in alunos if (a['plano_assinatura'] or '').lower() == 'pro')
    count_start = sum(1 for a in alunos if (a['plano_assinatura'] or 'start').lower() in ['start', 'basico'])
    planos_data = {
        'total': total_planos,
        'elite': {'count': count_elite, 'dominance': round(count_elite / total_planos * 100, 1) if total_planos else 0},
        'pro': {'count': count_pro, 'dominance': round(count_pro / total_planos * 100, 1) if total_planos else 0},
        'start': {'count': count_start, 'dominance': round(count_start / total_planos * 100, 1) if total_planos else 0},
    }

    return render_template('painel_personal.html', alunos=alunos, pendentes=pendentes, alertas=alertas, pedidos_dieta=pedidos_dieta, planos_data=planos_data)

@app.route('/personal/api/ver_ficha/<email_aluno>')
@personal_required
def api_ver_ficha(email_aluno):
    if not verificar_acesso_aluno(email_aluno):
        return jsonify({"erro": "Acesso negado"}), 403
    db = get_db()
    treino = db.cursor().execute("SELECT treino_texto FROM treinos_gerados WHERE usuario_email = ? AND status = 'ativo' ORDER BY id DESC", (email_aluno,)).fetchone()
    if treino:
        texto_limpo = treino['treino_texto'].replace("MARCADOR_TREINO_", "\n💪 TREINO ")
        return jsonify({"treino": texto_limpo.strip()})
    return jsonify({"treino": None})

@app.route('/compartilhado/ver_treino/<email_aluno>')
@login_required
def ver_treino_compartilhado(email_aluno):
    if not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado. Você não tem permissão para ver os dados deste aluno.', 'erro')
        if session.get('usuario_tipo') == 'aluno':
            return redirect(url_for('meus_treinos'))
        return redirect(url_for('login'))
    db = get_db()
    aluno = db.cursor().execute('SELECT * FROM usuarios WHERE email = ?', (email_aluno,)).fetchone()
    if not aluno: return "Ficha não localizada.", 404
    
    treino_filtro = request.args.get('treino_filtro', 'TREINO A').upper().strip()
    historico_treinos = db.cursor().execute('SELECT * FROM historico_treino WHERE usuario_email = ? ORDER BY id ASC', (email_aluno,)).fetchall()
    datas_carga, valores_carga = [], []
    for linha in historico_treinos:
        if linha['tipo_treino'].upper().strip() == treino_filtro:
            match_peso = re.search(r'Carga:\s*(\d+)', linha['cargas_anotadas'], re.IGNORECASE)
            if not match_peso: match_peso = re.search(r'(\d+)', linha['cargas_anotadas'])
            if match_peso:
                datas_carga.append(linha['data_execucao'])
                valores_carga.append(float(match_peso.group(1)))
                
    if not datas_carga: datas_carga, valores_carga = ["Sem registros"], [0]
    treino_salvo = db.cursor().execute("SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'ativo' ORDER BY id DESC", (email_aluno,)).fetchone()
    return render_template('evolucao_aluno.html', aluno=aluno, historico=list(historico_treinos)[::-1], datas_linha=json.dumps(datas_carga), cargas_linha=json.dumps(valores_carga), treino_atual=treino_filtro, treinos=extrair_blocos_treino(treino_salvo['treino_texto']) if treino_salvo else {'A':''})

# --- ROTAS DA BIOIMPEDÂNCIA / AVALIAÇÃO FÍSICA ---

@app.route('/progresso', methods=['GET', 'POST'])
@login_required
def progresso():
    db = get_db()
    email_alvo = session['usuario_logado']
    aluno_info = db.cursor().execute("SELECT nome, sobrenome, email FROM usuarios WHERE email = ?", (email_alvo,)).fetchone()
    historico_dados = db.cursor().execute("SELECT * FROM historico_progresso WHERE usuario_email = ? ORDER BY id DESC", (email_alvo,)).fetchall()
    if session.get('usuario_tipo') == 'aluno':
        if not plano_inclui(get_plano_do_aluno(email_alvo), 'imc'):
            flash('Este recurso não está disponível no plano atual do seu treinador.', 'erro')
            return redirect(url_for('meus_treinos'))
        plano_tem_imc = True
        dados_aluno = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email = ?", (email_alvo,)).fetchone()
        personal_email = dados_aluno['personal_vinculado'] if dados_aluno and dados_aluno['personal_vinculado'] else ''
    else:
        plano_tem_imc = plano_inclui(session.get('plano_assinatura', 'basico'), 'imc')
        personal_email = ''
    return render_template('progresso.html', historico=historico_dados, aluno=aluno_info, modo_visualizacao=False, plano_tem_imc=plano_tem_imc, personal_email=personal_email)

@app.route('/progresso/<string:email_aluno>', methods=['GET', 'POST'])
def progresso_aluno(email_aluno):
    if 'usuario_logado' not in session or session['usuario_tipo'] not in ['personal', 'admin']:
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))
    if not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado. Este aluno não está vinculado a você.', 'erro')
        return redirect(url_for('painel_personal'))
    db = get_db()
    aluno_info = db.cursor().execute("SELECT nome, sobrenome, email FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()

    if request.method == 'POST':
        peso = float(request.form.get('peso'))
        altura = float(request.form.get('altura'))
        imc = round(peso / (altura ** 2), 2)
        status_imc = determinar_status_imc(imc)
        
        sexo = request.form.get('sexo', 'masculino')
        idade_informada = int(request.form.get('idade_avaliacao') or 25)
        d_torax = float(request.form.get('dobra_torax') or 0)
        d_abdomen = float(request.form.get('dobra_abdomen') or 0)
        d_coxa = float(request.form.get('dobra_coxa') or 0)
        d_triceps = float(request.form.get('dobra_triceps') or 0)
        d_suprailiaca = float(request.form.get('dobra_suprailiaca') or 0)

        soma_dobras = 0
        pct_gordura = 0
        densidade = 0

        if sexo == 'masculino':
            if d_torax > 0 and d_abdomen > 0:
                soma_dobras = d_torax + d_abdomen + d_coxa
            elif d_triceps > 0 and d_suprailiaca > 0:
                soma_dobras = d_triceps + d_suprailiaca + d_coxa
            else:
                soma_dobras = d_torax + d_abdomen + d_coxa
            if soma_dobras > 0:
                densidade = 1.10938 - (0.0008267 * soma_dobras) + (0.0000016 * (soma_dobras ** 2)) - (0.0002574 * idade_informada)
        else:
            if d_triceps > 0 and d_suprailiaca > 0:
                soma_dobras = d_triceps + d_suprailiaca + d_coxa
            elif d_torax > 0 and d_abdomen > 0:
                soma_dobras = d_torax + d_abdomen + d_coxa
            else:
                soma_dobras = d_triceps + d_suprailiaca + d_coxa
            if soma_dobras > 0:
                densidade = 1.099492 - (0.0009929 * soma_dobras) + (0.0000023 * (soma_dobras ** 2)) - (0.0001392 * idade_informada)

        if soma_dobras > 0 and densidade > 0:
            pct_gordura = round(((4.95 / densidade) - 4.50) * 100, 1)
        else:
            pct_gordura = 0
        
        massa_gorda = round((peso * pct_gordura) / 100, 2)
        massa_magra = round(peso - massa_gorda, 2)

        db.cursor().execute("""
            INSERT INTO historico_progresso (
                usuario_email, peso, altura, imc, status_imc, braco_esq, braco_dir, cintura, torax, quadril,
                dobra_torax, dobra_abdomen, dobra_coxa, dobra_triceps, dobra_suprailiaca, percentual_gordura, massa_magra, data_registro
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (email_aluno, peso, altura, imc, status_imc, request.form.get('braco_esq'), request.form.get('braco_dir'), 
              request.form.get('cintura'), request.form.get('torax'), request.form.get('quadril'),
              d_torax, d_abdomen, d_coxa, d_triceps, d_suprailiaca, pct_gordura, massa_magra, datetime.now().strftime("%d/%m/%Y")))
        db.commit()
        return redirect(url_for('progresso_aluno', email_aluno=email_aluno))
        
    historico_dados = db.cursor().execute("SELECT * FROM historico_progresso WHERE usuario_email = ? ORDER BY id DESC", (email_aluno,)).fetchall()
    plano_tem_imc = plano_inclui(session.get('plano_assinatura', 'basico'), 'imc')
    return render_template('progresso.html', historico=historico_dados, aluno=aluno_info, modo_visualizacao=True, plano_tem_imc=plano_tem_imc)

@app.route('/aluno/historico_completo/<email_aluno>')
def historico_completo_aluno(email_aluno):
    if 'usuario_logado' not in session or session['usuario_tipo'] not in ['personal', 'admin']:
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))
    if not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado. Este aluno não está vinculado a você.', 'erro')
        return redirect(url_for('painel_personal'))
    db = get_db()
    aluno = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()
    if not aluno: return "Aluno não encontrado.", 404

    treinos = db.cursor().execute("SELECT * FROM treinos_gerados WHERE usuario_email = ? ORDER BY id DESC", (email_aluno,)).fetchall()
    historico_treinos = db.cursor().execute("SELECT * FROM historico_treino WHERE usuario_email = ? ORDER BY id DESC", (email_aluno,)).fetchall()
    progresso = db.cursor().execute("SELECT * FROM historico_progresso WHERE usuario_email = ? ORDER BY id DESC", (email_aluno,)).fetchall()

    return render_template('historico_completo.html', aluno=aluno, treinos=treinos, historico_treinos=historico_treinos, progresso=progresso)

# --- MÓDULO DE DIETA (PLANO ELITE) ---

def parse_dieta_json(dieta):
    """Converte dados_json + refeicoes relacionais em dict estruturado."""
    if not dieta:
        return None
    dieta = dict(dieta)  # sqlite3.Row -> dict
    try:
        dados = json.loads(dieta.get('dados_json', '{}')) if dieta.get('dados_json') and dieta['dados_json'] != '{}' else {}
    except (json.JSONDecodeError, TypeError):
        dados = {}
    macros = dados.get('macros', {
        'kcal': dieta.get('calorias_alvo', 0),
        'proteina': 0, 'carboidrato': 0, 'gordura': 0
    })
    refeicoes_data = dados.get('refeicoes', [])
    # Se não tem no JSON mas tem nas tabelas relacionais, converte
    if not refeicoes_data and dieta:
        rows = get_db().cursor().execute(
            "SELECT * FROM dieta_refeicoes WHERE dieta_id = ? ORDER BY horario ASC",
            (dieta['id'],)
        ).fetchall()
        for r in rows:
            alimentos = get_db().cursor().execute(
                "SELECT * FROM dieta_alimentos WHERE refeicao_id = ?",
                (r['id'],)
            ).fetchall()
            refeicoes_data.append({
                'nome': r['nome'],
                'horario': r['horario'],
                'alimentos': [{'alimento': a['alimento'], 'quantidade': a['quantidade'], 'observacao': a['observacao'] or ''} for a in alimentos]
            })
    return {
        'objetivo': dieta.get('objetivo', '') or dados.get('objetivo', ''),
        'restricoes': dieta.get('restricoes', '') or dados.get('restricoes', ''),
        'calorias_alvo': dieta.get('calorias_alvo', 0) or dados.get('calorias_alvo', 0),
        'macros': macros,
        'refeicoes': refeicoes_data,
    }

def salvar_dieta_json(dieta_id, dados_dict):
    """Serializa dict e salva no campo dados_json + atualiza data."""
    from datetime import datetime
    db = get_db()
    db.cursor().execute(
        "UPDATE dietas SET dados_json = ?, objetivo = ?, restricoes = ?, calorias_alvo = ?, data_atualizacao = ? WHERE id = ?",
        (json.dumps(dados_dict, ensure_ascii=False),
         dados_dict.get('objetivo', ''),
         dados_dict.get('restricoes', ''),
         dados_dict.get('calorias_alvo', 0),
         datetime.now().strftime("%d/%m/%Y %H:%M"),
         dieta_id)
    )
    db.commit()

@app.route('/personal/dieta/<email_aluno>', methods=['GET', 'POST'])
@personal_required
def personal_dieta(email_aluno):
    if not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado. Este aluno não está vinculado a você.', 'erro')
        return redirect(url_for('painel_personal'))
    if not verificar_plano_e_redirecionar(email_aluno, 'dieta'):
        return redirect(url_for('painel_personal'))

    db = get_db()
    aluno = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()
    if not aluno:
        return "Aluno não encontrado.", 404

    dieta = db.cursor().execute(
        "SELECT * FROM dietas WHERE aluno_email = ? ORDER BY id DESC LIMIT 1",
        (email_aluno,)
    ).fetchone()
    if dieta:
        dieta = dict(dieta)

    if request.method == 'POST':
        acao = request.form.get('acao')

        if acao == 'criar_dieta':
            db.cursor().execute("""
                INSERT INTO dietas (aluno_email, personal_email, data_criacao, data_atualizacao)
                VALUES (?, ?, ?, ?)
            """, (email_aluno, session['usuario_logado'],
                  datetime.now().strftime("%d/%m/%Y"),
                  datetime.now().strftime("%d/%m/%Y")))
            db.commit()
            flash('Plano alimentar criado! Use "Gerar Base com IA" para montar as refeições.', 'sucesso')
            return redirect(url_for('personal_dieta', email_aluno=email_aluno))

        if acao == 'gerar_com_ia':
            objetivo = request.form.get('objetivo', 'Hipertrofia')
            restricoes = request.form.get('restricoes', '')
            calorias_alvo = int(request.form.get('calorias_alvo', 2500))
            peso = int(request.form.get('peso', 0))
            dados_dieta = gerar_base_dieta(objetivo, calorias_alvo, peso, restricoes)
            if dieta:
                salvar_dieta_json(dieta['id'], dados_dieta)
                db.cursor().execute("DELETE FROM dieta_refeicoes WHERE dieta_id = ?", (dieta['id'],))
                for ref in dados_dieta['refeicoes']:
                    cur = db.cursor()
                    cur.execute("INSERT INTO dieta_refeicoes (dieta_id, nome, horario) VALUES (?, ?, ?)", (dieta['id'], ref['nome'], ref['horario']))
                    rid = cur.lastrowid
                    for ali in ref['alimentos']:
                        db.cursor().execute("INSERT INTO dieta_alimentos (refeicao_id, alimento, quantidade, observacao) VALUES (?, ?, ?, ?)", (rid, ali['alimento'], ali['quantidade'], ali.get('observacao', '')))
                db.commit()
            else:
                cur = db.cursor()
                cur.execute("INSERT INTO dietas (aluno_email, personal_email, data_criacao, data_atualizacao, objetivo, restricoes, calorias_alvo, dados_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (email_aluno, session['usuario_logado'], datetime.now().strftime("%d/%m/%Y"), datetime.now().strftime("%d/%m/%Y %H:%M"), dados_dieta['objetivo'], dados_dieta['restricoes'], dados_dieta['calorias_alvo'], json.dumps(dados_dieta, ensure_ascii=False)))
                did = cur.lastrowid
                for ref in dados_dieta['refeicoes']:
                    cur2 = db.cursor()
                    cur2.execute("INSERT INTO dieta_refeicoes (dieta_id, nome, horario) VALUES (?, ?, ?)", (did, ref['nome'], ref['horario']))
                    rid = cur2.lastrowid
                    for ali in ref['alimentos']:
                        db.cursor().execute("INSERT INTO dieta_alimentos (refeicao_id, alimento, quantidade, observacao) VALUES (?, ?, ?, ?)", (rid, ali['alimento'], ali['quantidade'], ali.get('observacao', '')))
                db.commit()
            flash('Dieta gerada com sucesso!', 'sucesso')
            return redirect(url_for('personal_dieta', email_aluno=email_aluno))

    dados_dieta = None
    if dieta:
        dados_dieta = parse_dieta_json(dieta)
        # Fallback se não tem refeicoes OU se todas as refeicoes têm alimentos vazios
        tem_alimentos = any(
            len(ref.get('alimentos', [])) > 0
            for ref in (dados_dieta.get('refeicoes', []) if dados_dieta else [])
        )
        if not dados_dieta or not dados_dieta.get('refeicoes') or not tem_alimentos:
            print(f"[DIETA] FALLBACK: gerando mock (refs={len(dados_dieta.get('refeicoes',[])) if dados_dieta else 0}, tem_alimentos={tem_alimentos})", flush=True)
            dados_dieta = gerar_base_dieta('Hipertrofia', 2500, 0, '')
            dados_dieta['calorias_alvo'] = dieta.get('calorias_alvo', 0) or dados_dieta.get('calorias_alvo', 0)
            dados_dieta['objetivo'] = dieta.get('objetivo', '') or dados_dieta.get('objetivo', '')
            dados_dieta['restricoes'] = dieta.get('restricoes', '') or dados_dieta.get('restricoes', '')
    import sys as _sys
    print(f"[DIETA] dieta={dieta is not None}, dados_dieta={dados_dieta is not None}", flush=True)
    if dados_dieta:
        for i, ref in enumerate(dados_dieta.get('refeicoes', [])):
            print(f"[DIETA] ref {i}: {ref.get('nome')} alimentos={len(ref.get('alimentos', []))}", flush=True)
            for a in ref.get('alimentos', []):
                print(f"  - {a.get('alimento')}", flush=True)
    else:
        print(f"[DIETA] FORÇANDO MOCK", flush=True)
        dados_dieta = gerar_base_dieta('Hipertrofia', 2500, 0, '')
    return render_template('dieta_personal.html', aluno=aluno, dieta=dieta, dados_dieta=dados_dieta)

@app.route('/aluno/dieta')
@login_required
def aluno_dieta():
    if session['usuario_tipo'] != 'aluno':
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))

    email_aluno = session['usuario_logado']
    if not plano_inclui(get_plano_do_aluno(email_aluno), 'dieta'):
        flash('Este recurso não está disponível no plano atual do seu treinador.', 'erro')
        return redirect(url_for('meus_treinos'))

    db = get_db()
    aluno = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()
    dieta = db.cursor().execute(
        "SELECT * FROM dietas WHERE aluno_email = ? ORDER BY id DESC LIMIT 1",
        (email_aluno,)
    ).fetchone()

    personal_email = aluno['personal_vinculado'] if aluno and aluno['personal_vinculado'] else ''
    plano_tem_imc = plano_inclui(get_plano_do_aluno(email_aluno), 'imc')
    plano_tem_dieta = True

    # Se não tem dieta alguma, redireciona para solicitar
    if not dieta:
        return redirect(url_for('solicitar_dieta'))

    dados_dieta = parse_dieta_json(dieta) if dieta and dieta['status'] == 'aprovado' else None
    return render_template('dieta_aluno.html', aluno=aluno, dieta=dieta, dados_dieta=dados_dieta, personal_email=personal_email, plano_tem_imc=plano_tem_imc, plano_tem_dieta=plano_tem_dieta)

def gerar_base_dieta(objetivo, calorias_alvo, peso, restricoes):
    """Gera dados de dieta com alimentos simples, baratos e acessíveis (realidade brasileira)."""
    objetivo_norm = objetivo.lower() if objetivo else 'hipertrofia'
    if objetivo_norm == 'emagrecimento':
        kcal = calorias_alvo or 1800
        prot = round(kcal * 0.35 / 4)
        carb = round(kcal * 0.35 / 4)
        fat = round(kcal * 0.30 / 9)
        refeicoes = [
            {"nome": "Café da Manhã", "horario": "07:00", "alimentos": [
                {"alimento": "Ovos mexidos (ou 2 ovos inteiros cozidos)", "quantidade": "3 unidades", "observacao": "com café preto"},
                {"alimento": "Pão de forma comum (ou 2 torradas)", "quantidade": "2 fatias", "observacao": "preferir torrado"},
            ]},
            {"nome": "Lanche da Manhã", "horario": "10:00", "alimentos": [
                {"alimento": "Banana (ou 1 maçã)", "quantidade": "1 unidade", "observacao": ""},
            ]},
            {"nome": "Almoço", "horario": "12:00", "alimentos": [
                {"alimento": "Peito de frango grelhado (ou 120g de carne moída magra)", "quantidade": "150g", "observacao": "sem pele"},
                {"alimento": "Arroz branco cozido (ou 100g de batata doce assada)", "quantidade": "100g", "observacao": ""},
                {"alimento": "Feijão carioca (ou lentilha cozida)", "quantidade": "60g", "observacao": "sem caldo"},
                {"alimento": "Salada de alface e tomate (ou couve refogada)", "quantidade": "à vontade", "observacao": "temperar com limão"},
            ]},
            {"nome": "Lanche da Tarde", "horario": "16:00", "alimentos": [
                {"alimento": "Aveia em flocos (ou 2 torradas)", "quantidade": "30g", "observacao": "com água ou leite desnatado"},
            ]},
            {"nome": "Jantar", "horario": "19:00", "alimentos": [
                {"alimento": "Carne moída magra (patinho) (ou 150g de frango desfiado)", "quantidade": "120g", "observacao": "refogada com cebola"},
                {"alimento": "Batata inglesa cozida (ou 100g de batata doce)", "quantidade": "120g", "observacao": "temperada com salsinha"},
                {"alimento": "Salada de pepino e cenoura (ou repolho refogado)", "quantidade": "à vontade", "observacao": ""},
            ]},
        ]
    elif objetivo_norm == 'manutencao':
        kcal = calorias_alvo or 2200
        prot = round(kcal * 0.30 / 4)
        carb = round(kcal * 0.40 / 4)
        fat = round(kcal * 0.30 / 9)
        refeicoes = [
            {"nome": "Café da Manhã", "horario": "07:00", "alimentos": [
                {"alimento": "Ovos mexidos (ou 3 ovos inteiros cozidos)", "quantidade": "3 unidades", "observacao": "com café preto"},
                {"alimento": "Pão de forma comum (ou 30g de aveia em flocos)", "quantidade": "3 fatias", "observacao": ""},
                {"alimento": "Banana (ou 1 maçã picada)", "quantidade": "1 unidade", "observacao": ""},
            ]},
            {"nome": "Lanche da Manhã", "horario": "09:30", "alimentos": [
                {"alimento": "Aveia em flocos (ou 1 pão de forma com ovo)", "quantidade": "40g", "observacao": "com leite"},
            ]},
            {"nome": "Almoço", "horario": "12:30", "alimentos": [
                {"alimento": "Peito de frango grelhado (ou 130g de carne moída)", "quantidade": "150g", "observacao": ""},
                {"alimento": "Arroz branco cozido (ou 140g de batata doce assada)", "quantidade": "150g", "observacao": ""},
                {"alimento": "Feijão preto (ou grão-de-bico cozido)", "quantidade": "80g", "observacao": ""},
                {"alimento": "Couve refogada (ou brócolis no vapor)", "quantidade": "100g", "observacao": ""},
            ]},
            {"nome": "Lanche da Tarde", "horario": "16:00", "alimentos": [
                {"alimento": "Pão de forma comum (ou 60g de aveia em flocos)", "quantidade": "3 fatias", "observacao": "com ovo mexido"},
                {"alimento": "Maçã (ou 1 banana)", "quantidade": "1 unidade", "observacao": ""},
            ]},
            {"nome": "Jantar", "horario": "19:30", "alimentos": [
                {"alimento": "Carne moída magra (patinho) (ou 150g de frango)", "quantidade": "130g", "observacao": "refogada com alho"},
                {"alimento": "Arroz integral (ou 140g de batata inglesa)", "quantidade": "120g", "observacao": ""},
                {"alimento": "Salada de alface, rúcula e tomate (ou abobrinha grelhada)", "quantidade": "à vontade", "observacao": "temperar com limão e azeite"},
            ]},
        ]
    else:  # Hipertrofia (padrão)
        kcal = calorias_alvo or 3000
        prot = round(kcal * 0.35 / 4)
        carb = round(kcal * 0.40 / 4)
        fat = round(kcal * 0.25 / 9)
        refeicoes = [
            {"nome": "Café da Manhã", "horario": "07:00", "alimentos": [
                {"alimento": "Ovos inteiros mexidos (ou omelete de 5 claras)", "quantidade": "5 unidades", "observacao": "com café preto"},
                {"alimento": "Pão de forma comum (ou 70g de aveia em flocos)", "quantidade": "4 fatias", "observacao": ""},
                {"alimento": "Banana amassada (ou 2 maçãs picadas)", "quantidade": "2 unidades", "observacao": "misturada na aveia"},
            ]},
            {"nome": "Lanche da Manhã", "horario": "10:00", "alimentos": [
                {"alimento": "Pão de forma comum (ou 40g de aveia em flocos)", "quantidade": "2 fatias", "observacao": ""},
                {"alimento": "Banana (ou 1 maçã grande)", "quantidade": "1 unidade", "observacao": ""},
            ]},
            {"nome": "Almoço", "horario": "13:00", "alimentos": [
                {"alimento": "Peito de frango grelhado (ou 200g de carne moída magra)", "quantidade": "200g", "observacao": ""},
                {"alimento": "Arroz branco cozido (ou 200g de batata doce assada)", "quantidade": "200g", "observacao": ""},
                {"alimento": "Feijão carioca (ou lentilha cozida)", "quantidade": "100g", "observacao": ""},
                {"alimento": "Batata inglesa cozida (ou 150g de mandioca cozida)", "quantidade": "150g", "observacao": "temperada com salsinha"},
                {"alimento": "Salada de alface, tomate e cebola (ou couve refogada)", "quantidade": "à vontade", "observacao": ""},
            ]},
            {"nome": "Lanche da Tarde", "horario": "16:00", "alimentos": [
                {"alimento": "Pão de forma comum (ou 40g de aveia em flocos)", "quantidade": "2 fatias", "observacao": ""},
                {"alimento": "Banana (ou 1 maçã grande)", "quantidade": "1 unidade", "observacao": ""},
            ]},
            {"nome": "Jantar", "horario": "20:00", "alimentos": [
                {"alimento": "Carne moída magra (patinho) (ou 220g de frango grelhado)", "quantidade": "200g", "observacao": "refogada com alho e cebola"},
                {"alimento": "Arroz branco cozido (ou 180g de batata doce)", "quantidade": "180g", "observacao": ""},
                {"alimento": "Feijão preto (ou grão-de-bico)", "quantidade": "80g", "observacao": ""},
                {"alimento": "Legumes cozidos (abobrinha, cenoura, chuchu) (ou salada de folhas)", "quantidade": "150g", "observacao": "temperar com limão"},
            ]},
            {"nome": "Ceia", "horario": "22:30", "alimentos": [
                {"alimento": "Aveia em flocos (ou 2 fatias de pão de forma)", "quantidade": "50g", "observacao": "com leite aquecido"},
                {"alimento": "Claras de ovo cozidas (ou 1 scoop de whey concentrado)", "quantidade": "6 unidades", "observacao": "opção noturna de proteína de baixo custo"},
            ]},
        ]

    if restricoes:
        palavras_proibidas = [p.strip().lower() for p in restricoes.replace(',', ' ').split()]
        for ref in refeicoes:
            ref['alimentos'] = [a for a in ref['alimentos']
                                if not any(p in a['alimento'].lower() for p in palavras_proibidas)]

    return {
        'objetivo': objetivo,
        'restricoes': restricoes,
        'calorias_alvo': kcal,
        'macros': {'kcal': kcal, 'proteina': prot, 'carboidrato': carb, 'gordura': fat},
        'refeicoes': refeicoes,
    }

@app.route('/gerar_dieta_ia/<email_aluno>', methods=['POST'])
@personal_required
def gerar_dieta_ia(email_aluno):
    """Gera uma base de dieta e salva no DB."""
    if not verificar_acesso_aluno(email_aluno):
        return jsonify({"erro": "Acesso negado"}), 403
    if not verificar_plano_e_redirecionar(email_aluno, 'dieta'):
        return jsonify({"erro": "Plano não inclui dieta"}), 403

    dados = request.get_json() or {}
    objetivo = dados.get('objetivo', 'Hipertrofia')
    restricoes = dados.get('restricoes', '')
    calorias_alvo = int(dados.get('calorias_alvo', 2500))
    peso = int(dados.get('peso', 0))

    dados_dieta = gerar_base_dieta(objetivo, calorias_alvo, peso, restricoes)

    # Salvar no DB
    from datetime import datetime
    db = get_db()
    dieta = db.cursor().execute(
        "SELECT id FROM dietas WHERE aluno_email = ? ORDER BY id DESC LIMIT 1",
        (email_aluno,)
    ).fetchone()

    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    if dieta:
        salvar_dieta_json(dieta['id'], dados_dieta)
        db.cursor().execute("DELETE FROM dieta_refeicoes WHERE dieta_id = ?", (dieta['id'],))
        ref_id_ = None
        for ref in dados_dieta['refeicoes']:
            cur = db.cursor()
            cur.execute("INSERT INTO dieta_refeicoes (dieta_id, nome, horario) VALUES (?, ?, ?)", (dieta['id'], ref['nome'], ref['horario']))
            ref_id_ = cur.lastrowid
            for ali in ref['alimentos']:
                db.cursor().execute("INSERT INTO dieta_alimentos (refeicao_id, alimento, quantidade, observacao) VALUES (?, ?, ?, ?)", (ref_id_, ali['alimento'], ali['quantidade'], ali.get('observacao', '')))
        db.commit()
    else:
        cur = db.cursor()
        cur.execute("INSERT INTO dietas (aluno_email, personal_email, data_criacao, data_atualizacao, objetivo, restricoes, calorias_alvo, dados_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (email_aluno, session['usuario_logado'], datetime.now().strftime("%d/%m/%Y"), agora, dados_dieta['objetivo'], dados_dieta['restricoes'], dados_dieta['calorias_alvo'], json.dumps(dados_dieta, ensure_ascii=False)))
        dieta_id = cur.lastrowid
        ref_id_ = None
        for ref in dados_dieta['refeicoes']:
            cur2 = db.cursor()
            cur2.execute("INSERT INTO dieta_refeicoes (dieta_id, nome, horario) VALUES (?, ?, ?)", (dieta_id, ref['nome'], ref['horario']))
            ref_id_ = cur2.lastrowid
            for ali in ref['alimentos']:
                db.cursor().execute("INSERT INTO dieta_alimentos (refeicao_id, alimento, quantidade, observacao) VALUES (?, ?, ?, ?)", (ref_id_, ali['alimento'], ali['quantidade'], ali.get('observacao', '')))
        db.commit()

    return jsonify(dados_dieta)

@app.route('/gerar_dieta_ia_form/<email_aluno>', methods=['POST'])
@personal_required
def gerar_dieta_ia_form(email_aluno):
    """Gera dieta via POST de formulário e redireciona."""
    if not verificar_acesso_aluno(email_aluno):
        flash('Acesso negado.', 'erro')
        return redirect(url_for('painel_personal'))
    if not verificar_plano_e_redirecionar(email_aluno, 'dieta'):
        return redirect(url_for('painel_personal'))

    objetivo = request.form.get('objetivo', 'Hipertrofia')
    restricoes = request.form.get('restricoes', '')
    calorias_alvo = int(request.form.get('calorias_alvo', 2500))
    peso = int(request.form.get('peso', 0))

    dados_dieta = gerar_base_dieta(objetivo, calorias_alvo, peso, restricoes)

    from datetime import datetime
    db = get_db()
    dieta = db.cursor().execute(
        "SELECT id FROM dietas WHERE aluno_email = ? ORDER BY id DESC LIMIT 1",
        (email_aluno,)
    ).fetchone()
    print(f"[DIETA FORM] dieta encontrada: {dieta['id'] if dieta else 'NENHUMA'}, refeicoes={len(dados_dieta['refeicoes'])}")

    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    if dieta:
        salvar_dieta_json(dieta['id'], dados_dieta)
        db.cursor().execute("DELETE FROM dieta_refeicoes WHERE dieta_id = ?", (dieta['id'],))
        for ref in dados_dieta['refeicoes']:
            cur = db.cursor()
            cur.execute("INSERT INTO dieta_refeicoes (dieta_id, nome, horario) VALUES (?, ?, ?)", (dieta['id'], ref['nome'], ref['horario']))
            ref_id = cur.lastrowid
            for ali in ref['alimentos']:
                db.cursor().execute("INSERT INTO dieta_alimentos (refeicao_id, alimento, quantidade, observacao) VALUES (?, ?, ?, ?)", (ref_id, ali['alimento'], ali['quantidade'], ali.get('observacao', '')))
        db.commit()
        flash('Dieta gerada com sucesso!', 'sucesso')
    else:
        cur = db.cursor()
        cur.execute("INSERT INTO dietas (aluno_email, personal_email, data_criacao, data_atualizacao, objetivo, restricoes, calorias_alvo, dados_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (email_aluno, session['usuario_logado'], datetime.now().strftime("%d/%m/%Y"), agora, dados_dieta['objetivo'], dados_dieta['restricoes'], dados_dieta['calorias_alvo'], json.dumps(dados_dieta, ensure_ascii=False)))
        dieta_id = cur.lastrowid
        for ref in dados_dieta['refeicoes']:
            cur2 = db.cursor()
            cur2.execute("INSERT INTO dieta_refeicoes (dieta_id, nome, horario) VALUES (?, ?, ?)", (dieta_id, ref['nome'], ref['horario']))
            ref_id = cur2.lastrowid
            for ali in ref['alimentos']:
                db.cursor().execute("INSERT INTO dieta_alimentos (refeicao_id, alimento, quantidade, observacao) VALUES (?, ?, ?, ?)", (ref_id, ali['alimento'], ali['quantidade'], ali.get('observacao', '')))
        db.commit()
        flash('Dieta gerada com sucesso!', 'sucesso')

    return redirect(url_for('personal_dieta', email_aluno=email_aluno))

@app.route('/api/salvar_dieta/<email_aluno>', methods=['POST'])
@personal_required
def api_salvar_dieta(email_aluno):
    """Salva edições feitas na dieta via AJAX (edit-in-place)."""
    if not verificar_acesso_aluno(email_aluno):
        return jsonify({"erro": "Acesso negado"}), 403

    db = get_db()
    dieta = db.cursor().execute(
        "SELECT id FROM dietas WHERE aluno_email = ? ORDER BY id DESC LIMIT 1",
        (email_aluno,)
    ).fetchone()
    if not dieta:
        return jsonify({"erro": "Nenhuma dieta encontrada"}), 404

    data = request.get_json() or {}
    if 'dados_completos' in data:
        salvar_dieta_json(dieta['id'], data['dados_completos'])
        # Atualizar relacionais
        db.cursor().execute("DELETE FROM dieta_refeicoes WHERE dieta_id = ?", (dieta['id'],))
        refs = data['dados_completos'].get('refeicoes', [])
        for ref in refs:
            cur = db.cursor()
            cur.execute(
                "INSERT INTO dieta_refeicoes (dieta_id, nome, horario) VALUES (?, ?, ?)",
                (dieta['id'], ref['nome'], ref['horario'])
            )
            ref_id = cur.lastrowid
            for ali in ref.get('alimentos', []):
                db.cursor().execute(
                    "INSERT INTO dieta_alimentos (refeicao_id, alimento, quantidade, observacao) VALUES (?, ?, ?, ?)",
                    (ref_id, ali['alimento'], ali['quantidade'], ali.get('observacao', ''))
                )
        db.commit()
        return jsonify({"ok": True})

    return jsonify({"erro": "Campo dados_completos obrigatório"}), 400

# --- ROTAS DE PLANO/ASSINATURA ---

@app.route('/meu_plano')
@personal_required
def meu_plano():
    email = session['usuario_logado']
    db = get_db()
    usuario = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()
    plano_atual = usuario['plano_assinatura'] if usuario else 'start'
    if plano_atual == 'basico':
        plano_atual = 'start'
    session['plano_assinatura'] = plano_atual
    alunos_count = db.cursor().execute(
        "SELECT COUNT(*) as c FROM usuarios WHERE personal_vinculado = ? AND tipo = 'aluno' AND ativo = 1",
        (email,)
    ).fetchone()['c']
    from db import PLANO_LIMITES_ALUNOS
    limite = PLANO_LIMITES_ALUNOS.get(plano_atual, 5)
    return render_template('meu_plano.html', plano_atual=plano_atual, alunos_count=alunos_count, limite_alunos=limite)

@app.route('/simular_pagamento/<novo_plano>')
@personal_required
def simular_pagamento(novo_plano):
    if novo_plano not in ('start', 'pro', 'elite'):
        flash('Plano inválido.', 'erro')
        return redirect(url_for('meu_plano'))
    email = session['usuario_logado']
    db = get_db()
    db.cursor().execute("UPDATE usuarios SET plano_assinatura = ? WHERE email = ?", (novo_plano, email))
    db.commit()
    session['plano_assinatura'] = novo_plano
    from db import PLANO_NOMES
    flash(f'Parabéns! Seu plano foi atualizado para {PLANO_NOMES.get(novo_plano, novo_plano)} com sucesso! 🎉', 'sucesso')
    return redirect(url_for('meu_plano'))

# --- ROTAS DE SOLICITAÇÃO E APROVAÇÃO DE DIETA ---

@app.route('/solicitar_dieta', methods=['GET', 'POST'])
@login_required
def solicitar_dieta():
    if session['usuario_tipo'] != 'aluno':
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))

    email_aluno = session['usuario_logado']
    if not plano_inclui(get_plano_do_aluno(email_aluno), 'dieta'):
        flash('Este recurso não está disponível no plano atual do seu treinador.', 'erro')
        return redirect(url_for('meus_treinos'))

    db = get_db()
    aluno = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()

    personal_email = aluno['personal_vinculado'] if aluno and aluno['personal_vinculado'] else ''
    plano_tem_imc = plano_inclui(get_plano_do_aluno(email_aluno), 'imc')
    plano_tem_dieta = True

    # Se já tem dieta pendente ou aprovada, redireciona
    dieta_existente = db.cursor().execute(
        "SELECT * FROM dietas WHERE aluno_email = ? ORDER BY id DESC LIMIT 1",
        (email_aluno,)
    ).fetchone()
    if dieta_existente:
        return redirect(url_for('aluno_dieta'))

    if request.method == 'GET':
        return render_template('solicitar_dieta.html', aluno=aluno, personal_email=personal_email, plano_tem_imc=plano_tem_imc, plano_tem_dieta=plano_tem_dieta)

    # POST
    if not aluno or not aluno['personal_vinculado']:
        flash('Você não está vinculado a um personal trainer.', 'erro')
        return redirect(url_for('solicitar_dieta'))

    objetivo = request.form.get('objetivo', 'Hipertrofia')
    peso = request.form.get('peso', '0')
    restricoes = request.form.get('restricoes', '')
    nivel_atividade = request.form.get('nivel_atividade', '')
    calorias_alvo = int(request.form.get('calorias_alvo', 0) or 0)

    db.cursor().execute("""
        INSERT INTO dietas (aluno_email, personal_email, data_criacao, data_atualizacao, objetivo, restricoes, calorias_alvo, nivel_atividade, peso, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pendente')
    """, (email_aluno, aluno['personal_vinculado'],
          datetime.now().strftime("%d/%m/%Y"),
          datetime.now().strftime("%d/%m/%Y %H:%M"),
          objetivo, restricoes, calorias_alvo, nivel_atividade, peso))
    db.commit()
    flash('Solicitação enviada! Aguarde a aprovação do seu personal trainer.', 'sucesso')
    return redirect(url_for('aluno_dieta'))

@app.route('/aprovar_dieta/<int:dieta_id>')
@personal_required
def aprovar_dieta(dieta_id):
    db = get_db()
    dieta = db.cursor().execute("SELECT d.*, u.personal_vinculado FROM dietas d JOIN usuarios u ON d.aluno_email = u.email WHERE d.id = ?", (dieta_id,)).fetchone()
    if not dieta:
        flash('Dieta não encontrada.', 'erro')
        return redirect(url_for('painel_personal'))
    if dieta['personal_vinculado'] != session['usuario_logado']:
        flash('Acesso negado.', 'erro')
        return redirect(url_for('painel_personal'))
    db.cursor().execute("UPDATE dietas SET status = 'aprovado', data_atualizacao = ? WHERE id = ?",
                        (datetime.now().strftime("%d/%m/%Y %H:%M"), dieta_id))
    db.commit()
    flash(f'Dieta de {dieta["aluno_email"]} aprovada! Agora o aluno pode visualizar.', 'sucesso')
    return redirect(url_for('painel_personal'))

# --- ROTAS DE AGENDA E CHECK-IN ---

@app.route('/personal/agenda', methods=['GET', 'POST'])
def personal_agenda():
    if 'usuario_logado' not in session or session['usuario_tipo'] != 'personal':
        flash('Acesso negado. Área restrita a personal trainers.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    email_personal = session['usuario_logado']
    if request.method == 'POST':
        data = request.form.get('data')
        horario = request.form.get('horario')
        vagas = request.form.get('vagas')
        db.cursor().execute("INSERT INTO agenda_disponivel (personal_email, data, horario, vagas_totais) VALUES (?, ?, ?, ?)", (email_personal, data, horario, vagas))
        db.commit()
    horarios = db.cursor().execute("SELECT a.*, COUNT(c.id) as vagas_ocupadas FROM agenda_disponivel a LEFT JOIN checkins_aulas c ON a.id = c.agenda_id WHERE a.personal_email = ? AND a.data >= date('now') GROUP BY a.id ORDER BY a.data ASC, a.horario ASC", (email_personal,)).fetchall()
    return render_template('personal_agenda.html', agenda=[{'info': h, 'alunos': db.cursor().execute("SELECT c.id as checkin_id, c.status, u.nome, u.sobrenome, u.email FROM checkins_aulas c JOIN usuarios u ON c.aluno_email = u.email WHERE c.agenda_id = ?", (h['id'],)).fetchall()} for h in horarios])

# --- API AGENDA DE EVENTOS (FullCalendar v6) ---

@app.route('/api/personal/eventos')
@personal_required
def api_listar_eventos():
    email = session['usuario_logado']
    db = get_db()
    rows = db.cursor().execute("""
        SELECT e.*, u.nome, u.sobrenome
        FROM agenda_eventos e
        LEFT JOIN usuarios u ON u.email = e.aluno_email
        WHERE e.personal_email = ?
        ORDER BY e.inicio ASC
    """, (email,)).fetchall()
    eventos = []
    for r in rows:
        local = (r['local_academia'] or '').strip()
        title = r['titulo']
        if local:
            title = f"{title} \U0001F4CD {local}"
        eventos.append({
            'id': r['id'],
            'title': title,
            'start': r['inicio'],
            'end': r['fim'],
            'color': r['cor'],
            'extendedProps': {
                'categoria': r['categoria'],
                'aluno_email': r['aluno_email'],
                'aluno_nome': f"{r['nome'] or ''} {r['sobrenome'] or ''}".strip(),
                'local_academia': r['local_academia'] or ''
            }
        })
    return jsonify(eventos)

@app.route('/api/personal/eventos', methods=['POST'])
@personal_required
def api_criar_evento():
    email = session['usuario_logado']
    dados = request.get_json(silent=True) or {}
    titulo = dados.get('titulo', '').strip()
    aluno_email = dados.get('aluno_email', '').strip()
    inicio = dados.get('inicio', '').strip()
    fim = dados.get('fim', '').strip()
    categoria = dados.get('categoria', 'treino').strip()
    local_academia = dados.get('local_academia', '').strip()
    if not titulo or not inicio or not fim:
        return jsonify({'erro': 'Campos obrigatórios faltando'}), 400
    cores = {'treino': '#3B82F6', 'avaliacao': '#10B981', 'consulta': '#F59E0B', 'evento': '#8B5CF6'}
    cor = cores.get(categoria, '#3B82F6')
    db = get_db()
    cursor = db.cursor()
    cursor.execute("""
        INSERT INTO agenda_eventos (personal_email, titulo, aluno_email, inicio, fim, categoria, cor, local_academia)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (email, titulo, aluno_email, inicio, fim, categoria, cor, local_academia))
    db.commit()
    return jsonify({'status': 'ok', 'id': cursor.lastrowid})

@app.route('/api/personal/eventos/<int:evento_id>', methods=['DELETE'])
@personal_required
def api_deletar_evento(evento_id):
    email = session['usuario_logado']
    db = get_db()
    db.cursor().execute(
        "DELETE FROM agenda_eventos WHERE id=? AND personal_email=?",
        (evento_id, email)
    )
    db.commit()
    return jsonify({'status': 'ok'})

@app.route('/api/personal/alunos')
@personal_required
def api_listar_alunos_personal():
    email = session['usuario_logado']
    db = get_db()
    alunos = db.cursor().execute(
        "SELECT email, nome, sobrenome FROM usuarios WHERE tipo='aluno' AND personal_vinculado=? AND ativo=1 ORDER BY nome ASC",
        (email,)
    ).fetchall()
    return jsonify([dict(a) for a in alunos])

@app.route('/personal/agenda/chamada/<int:id_checkin>/<string:novo_status>')
def personal_marcar_chamada(id_checkin, novo_status):
    if 'usuario_logado' not in session or session['usuario_tipo'] != 'personal':
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    db.cursor().execute("UPDATE checkins_aulas SET status = ? WHERE id = ?", (novo_status, id_checkin))
    db.commit()
    return redirect(url_for('personal_agenda'))

@app.route('/personal/agenda/deletar/<int:id_agenda>')
def personal_deletar_agenda(id_agenda):
    if 'usuario_logado' not in session or session['usuario_tipo'] != 'personal':
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    db.cursor().execute("DELETE FROM checkins_aulas WHERE agenda_id = ?", (id_agenda,))
    db.cursor().execute("DELETE FROM agenda_disponivel WHERE id = ? AND personal_email = ?", (id_agenda, session['usuario_logado']))
    db.commit()
    return redirect(url_for('personal_agenda'))

@app.route('/aluno/agenda', methods=['GET', 'POST'])
@login_required
def aluno_agenda():
    if session['usuario_tipo'] != 'aluno':
        flash('Acesso negado. Área restrita a alunos.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    email_aluno = session['usuario_logado']
    aluno = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()
    if not aluno['personal_vinculado']: return "Vincule um Personal primeiro.", 400
    if request.method == 'POST' and request.form.get('acao') == 'agendar':
        db.cursor().execute("INSERT INTO checkins_aulas (agenda_id, aluno_email) VALUES (?, ?)", (request.form.get('id_agenda'), email_aluno))
        db.commit()
    return render_template('aluno_agenda.html', disponiveis=db.cursor().execute("SELECT a.*, (a.vagas_totais - COUNT(c.id)) as vagas_restantes FROM agenda_disponivel a LEFT JOIN checkins_aulas c ON a.id = c.agenda_id WHERE a.personal_email = ? AND a.data >= date('now') GROUP BY a.id HAVING vagas_restantes > 0 ORDER BY a.data ASC, a.horario ASC", (aluno['personal_vinculado'],)).fetchall(), meus_agendamentos=[{'checkin_id': ag['checkin_id'], 'data': datetime.strptime(ag['data'], "%Y-%m-%d").strftime("%d/%m/%Y"), 'horario': ag['horario'], 'prof_nome': ag['prof_nome'], 'status': ag['status'], 'pode_desmarcar': True} for ag in db.cursor().execute("SELECT c.id as checkin_id, c.status, a.data, a.horario, u.nome as prof_nome FROM checkins_aulas c JOIN agenda_disponivel a ON c.agenda_id = a.id JOIN usuarios u ON a.personal_email = u.email WHERE c.aluno_email = ? ORDER BY a.data ASC, a.horario ASC", (email_aluno,)).fetchall()])

@app.route('/aluno/agenda-professor')
@login_required
def aluno_agenda_professor():
    if session['usuario_tipo'] != 'aluno':
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))
    return render_template('aluno_agenda_professor.html')

@app.route('/api/aluno/agenda-professor')
@login_required
def api_aluno_agenda_professor():
    email_aluno = session['usuario_logado']
    db = get_db()
    aluno = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email=?", (email_aluno,)).fetchone()
    if not aluno or not aluno['personal_vinculado']:
        return jsonify([])
    personal_email = aluno['personal_vinculado']
    rows = db.cursor().execute("""
        SELECT e.*, u.nome, u.sobrenome
        FROM agenda_eventos e
        LEFT JOIN usuarios u ON u.email = e.aluno_email
        WHERE e.personal_email = ?
        ORDER BY e.inicio ASC
    """, (personal_email,)).fetchall()
    eventos = []
    for r in rows:
        local = (r['local_academia'] or '').strip()
        title = r['titulo']
        if local:
            title = f"{title} \U0001F4CD {local}"
        eventos.append({
            'id': r['id'],
            'title': title,
            'start': r['inicio'],
            'end': r['fim'],
            'color': r['cor']
        })
    return jsonify(eventos)

# --- REVISÃO E CRIAÇÃO DE TREINOS ---

@app.route('/personal/revisar/<int:id_treino>', methods=['GET', 'POST'])
def personal_revisar_treino(id_treino):
    if 'usuario_logado' not in session or session['usuario_tipo'] != 'personal':
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    treino = db.cursor().execute("SELECT t.*, u.nome, u.sobrenome, u.personal_vinculado FROM treinos_gerados t JOIN usuarios u ON t.usuario_email = u.email WHERE t.id = ?", (id_treino,)).fetchone()
    if not treino:
        flash('Treino não encontrado.', 'erro')
        return redirect(url_for('painel_personal'))
    if treino['personal_vinculado'] != session['usuario_logado'] and session['usuario_tipo'] != 'admin':
        flash('Acesso negado. Este treino não pertence a um aluno seu.', 'erro')
        return redirect(url_for('painel_personal'))
    if request.method == 'POST':
        blocos_final = [f"MARCADOR_TREINO_{letra}\n{request.form.get(f'treino_{letra}', '').strip()}" for letra in ['A', 'B', 'C', 'D', 'E', 'F'] if request.form.get(f'treino_{letra}', '').strip()]
        db.cursor().execute("UPDATE treinos_gerados SET status = 'arquivado' WHERE usuario_email = ? AND status = 'ativo'", (treino['usuario_email'],))
        db.cursor().execute("UPDATE treinos_gerados SET treino_texto = ?, status = 'ativo' WHERE id = ?", ("\n\n".join(blocos_final), id_treino))
        db.commit()
        return redirect(url_for('painel_personal'))
    return render_template('revisar_treino.html', treino=treino, blocos=extrair_blocos_treino(treino['treino_texto']))

@app.route('/personal/recusar/<int:id_treino>')
def personal_recusar_treino(id_treino):
    if 'usuario_logado' not in session or session['usuario_tipo'] != 'personal':
        flash('Acesso negado.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    treino = db.cursor().execute("SELECT t.*, u.personal_vinculado FROM treinos_gerados t JOIN usuarios u ON t.usuario_email = u.email WHERE t.id = ?", (id_treino,)).fetchone()
    if not treino or treino['personal_vinculado'] != session['usuario_logado']:
        flash('Acesso negado.', 'erro')
        return redirect(url_for('painel_personal'))
    db.cursor().execute("UPDATE treinos_gerados SET status = 'rejeitado' WHERE id = ?", (id_treino,))
    db.commit()
    return redirect(url_for('painel_personal'))

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/vincular', methods=['GET', 'POST'])
@login_required
def vincular():
    if session['usuario_tipo'] != 'aluno':
        flash('Acesso negado. Apenas alunos podem vincular a um personal.', 'erro')
        return redirect(url_for('login'))
    db = get_db()
    email_aluno = session['usuario_logado']
    aluno_status = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()
    treino_analise = db.cursor().execute("SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'pendente'", (email_aluno,)).fetchone()
    if treino_analise: return redirect(url_for('meus_treinos'))
    
    erro_vinculo = None
    if request.method == 'POST':
        novo_personal_email = request.form.get('novo_personal_email', '').strip().lower()
        limita = request.form.get('limitacoes', '').strip()
        
        if not aluno_status['personal_vinculado']:
            if not novo_personal_email:
                erro_vinculo = "Você deve informar o e-mail do seu professor!"
                return render_template('index.html', aluno_sem_professor=True, erro_vinculo=erro_vinculo)
            validar_prof = db.cursor().execute("SELECT email FROM usuarios WHERE email = ? AND tipo = 'personal'", (novo_personal_email,)).fetchone()
            if not validar_prof:
                erro_vinculo = "Este e-mail de professor não foi localizado no sistema!"
                return render_template('index.html', aluno_sem_professor=True, erro_vinculo=erro_vinculo)
            db.cursor().execute("UPDATE usuarios SET personal_vinculado = ?, limitacoes = ? WHERE email = ?", (novo_personal_email, limita, email_aluno))
        else:
            db.cursor().execute("UPDATE usuarios SET limitacoes = ? WHERE email = ?", (limita, email_aluno))
            
        db.commit()
        dias = request.form.get('idade', '5').strip()
        obj, fc = request.form.get('objetivo'), request.form.get('foco')
        
        try:
            treino_gerado = chamar_ia_groq(obj, fc, 'Intermediário', dias, limita)
            db.cursor().execute('INSERT INTO treinos_gerados (usuario_email, treino_texto, data_criacao, data_validade, status, nivel, foco, objetivo) VALUES (?, ?, ?, ?, "pendente", "Intermediário", ?, ?)', (email_aluno, treino_gerado, datetime.now().strftime("%d/%m/%Y"), (datetime.now() + timedelta(days=60)).strftime("%d/%m/%Y"), fc, obj))
            db.commit()
            return redirect(url_for('meus_treinos'))
        except Exception as e: return f"Erro: {e}", 500
        
    sem_professor = True if not aluno_status['personal_vinculado'] else False
    return render_template('index.html', aluno_sem_professor=sem_professor, erro_vinculo=erro_vinculo)

# --- ROTAS DE INTERAÇÃO DO ALUNO ---

@app.route('/meus_treinos')
@login_required
def meus_treinos():
    db = get_db()
    dados_aluno = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email = ?", (session['usuario_logado'],)).fetchone()
    personal_email = dados_aluno['personal_vinculado'] if dados_aluno and dados_aluno['personal_vinculado'] else ''
    plano_tem_dieta = plano_inclui(get_plano_do_aluno(session['usuario_logado']), 'dieta') if personal_email else False
    plano_tem_imc = plano_inclui(get_plano_do_aluno(session['usuario_logado']), 'imc') if personal_email else False
    return render_template('meus_treinos.html', ativo=db.cursor().execute("SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'ativo' ORDER BY id DESC", (session['usuario_logado'],)).fetchone(), pendente=db.cursor().execute("SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'pendente' ORDER BY id DESC", (session['usuario_logado'],)).fetchone(), antigos=db.cursor().execute("SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'arquivado' ORDER BY id DESC", (session['usuario_logado'],)).fetchall(), personal_email=personal_email, plano_tem_dieta=plano_tem_dieta, plano_tem_imc=plano_tem_imc)

@app.route('/iniciar_treino', methods=['GET', 'POST'])
@login_required
def iniciar_treino():
    db = get_db()
    if request.method == 'POST':
        db.cursor().execute('INSERT INTO historico_treino (usuario_email, tipo_treino, cargas_anotadas, data_execucao) VALUES (?, ?, ?, ?)', (session['usuario_logado'], request.form.get('tipo_treino'), request.form.get('cargas'), datetime.now().strftime("%d/%m/%Y")))
        db.commit()
        return redirect(url_for('historico'))
    treino_salvo = db.cursor().execute("SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'ativo' ORDER BY id DESC", (session['usuario_logado'],)).fetchone()
    dados_aluno = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email = ?", (session['usuario_logado'],)).fetchone()
    personal_email = dados_aluno['personal_vinculado'] if dados_aluno and dados_aluno['personal_vinculado'] else ''
    return render_template('iniciar_treino.html', treinos=extrair_blocos_treino(treino_salvo['treino_texto']) if treino_salvo else {'A':''}, personal_email=personal_email)

@app.route('/historico')
@login_required
def historico():
    db = get_db()
    treino_filtro = request.args.get('treino_filtro', 'TREINO A').upper().strip()
    historico_dados = db.cursor().execute("SELECT * FROM historico_treino WHERE usuario_email = ? ORDER BY id ASC", (session['usuario_logado'],)).fetchall()
    datas_linha, cargas_linha = [], []
    for line in historico_dados:
        if line['tipo_treino'].upper().strip() == treino_filtro:
            match_peso = re.search(r'Carga:\s*(\d+)', line['cargas_anotadas'], re.IGNORECASE)
            if not match_peso: match_peso = re.search(r'(\d+)', line['cargas_anotadas'])
            if match_peso: datas_linha.append(line['data_execucao']); cargas_linha.append(int(match_peso.group(1)))
    if not datas_linha: datas_linha, cargas_linha = ["Sem dados"], [0]
    return render_template('historico.html', historico=list(historico_dados)[::-1], datas_linha=json.dumps(datas_linha), cargas_linha=json.dumps(cargas_linha), treino_atual=treino_filtro)

# --- CHAT (REAL-TIME com SocketIO) ---

@app.route('/chat', strict_slashes=False)
@login_required
def chat_index():
    """Redireciona para o primeiro contato disponível."""
    email_eu = session['usuario_logado']
    db = get_db()
    if session['usuario_tipo'] == 'personal':
        primeiro = db.cursor().execute(
            "SELECT email FROM usuarios WHERE tipo='aluno' AND personal_vinculado=? ORDER BY nome LIMIT 1",
            (email_eu,)
        ).fetchone()
        if primeiro:
            return redirect(url_for('chat', email_outro=primeiro['email']))
    elif session['usuario_tipo'] == 'aluno':
        aluno = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email=?", (email_eu,)).fetchone()
        if aluno and aluno['personal_vinculado']:
            return redirect(url_for('chat', email_outro=aluno['personal_vinculado']))
    flash('Nenhum contato disponível.', 'erro')
    return redirect(url_for('home'))

@app.route('/chat/<email_outro>')
@login_required
def chat(email_outro):
    db = get_db()
    outro = db.cursor().execute('SELECT * FROM usuarios WHERE email = ?', (email_outro,)).fetchone()
    if not outro:
        return "Usuário não encontrado.", 404

    email_eu = session['usuario_logado']
    contatos = []

    if session['usuario_tipo'] == 'personal':
        rows = db.cursor().execute(
            "SELECT email, nome, sobrenome FROM usuarios WHERE tipo='aluno' AND personal_vinculado=? ORDER BY nome",
            (email_eu,)
        ).fetchall()
        contatos = [dict(r) for r in rows]
    elif session['usuario_tipo'] == 'aluno':
        aluno = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email=?", (email_eu,)).fetchone()
        if aluno and aluno['personal_vinculado']:
            rows = db.cursor().execute(
                "SELECT email, nome, sobrenome FROM usuarios WHERE email=?",
                (aluno['personal_vinculado'],)
            ).fetchall()
            contatos = [dict(r) for r in rows]
    elif session['usuario_tipo'] == 'admin':
        rows = db.cursor().execute(
            "SELECT email, nome, sobrenome FROM usuarios WHERE tipo IN ('personal','aluno') ORDER BY tipo, nome"
        ).fetchall()
        contatos = [dict(r) for r in rows]

    mensagens_historico = db.cursor().execute("""
        SELECT m.id, m.remetente_id AS remetente_email,
               COALESCE(m.conteudo, m.mensagem) AS conteudo,
               COALESCE(m.data_envio, m.timestamp) AS data_envio,
               u.foto_perfil
        FROM mensagens_chat m
        LEFT JOIN usuarios u ON m.remetente_id = u.email
        WHERE (m.remetente_id=? AND m.destinatario_id=?)
           OR (m.remetente_id=? AND m.destinatario_id=?)
        ORDER BY m.id ASC
    """, (email_eu, email_outro, email_outro, email_eu)).fetchall()

    return render_template('chat.html', outro=dict(outro), contatos=contatos, online_users=usuarios_online, mensagens_historico=[dict(m) for m in mensagens_historico])

@app.route('/api/mensagens_chat/<email_outro>')
@login_required
def api_mensagens_chat(email_outro):
    email_eu = session['usuario_logado']
    db = get_db()
    db.cursor().execute(
        "UPDATE mensagens_chat SET lida=1 WHERE remetente_id=? AND destinatario_id=? AND lida=0",
        (email_outro, email_eu)
    )
    db.commit()
    mensagens = db.cursor().execute("""
        SELECT m.id, m.remetente_id AS remetente_email,
               COALESCE(m.conteudo, m.mensagem) AS conteudo,
               COALESCE(m.data_envio, m.timestamp) AS data_envio,
               u.foto_perfil
        FROM mensagens_chat m
        LEFT JOIN usuarios u ON m.remetente_id = u.email
        WHERE (m.remetente_id=? AND m.destinatario_id=?)
           OR (m.remetente_id=? AND m.destinatario_id=?)
        ORDER BY m.id ASC
    """, (email_eu, email_outro, email_outro, email_eu)).fetchall()
    return jsonify([dict(m) for m in mensagens])

@app.route('/api/mensagens/<email_outro>')
@login_required
def api_mensagens(email_outro):
    db = get_db()
    email_eu = session['usuario_logado']
    db.cursor().execute("UPDATE mensagens SET lida = 1 WHERE remetente_email = ? AND destinatario_email = ? AND lida = 0", (email_outro, email_eu))
    db.commit()
    mensagens = db.cursor().execute("""
        SELECT id, remetente_email, mensagem, data_envio
        FROM mensagens
        WHERE (remetente_email = ? AND destinatario_email = ?)
           OR (remetente_email = ? AND destinatario_email = ?)
        ORDER BY id ASC
    """, (email_eu, email_outro, email_outro, email_eu)).fetchall()
    return jsonify([dict(m) for m in mensagens])

@app.route('/api/enviar_mensagem', methods=['POST'])
@login_required
def api_enviar_mensagem():
    dados = request.get_json()
    if not dados or not dados.get('destinatario') or not dados.get('mensagem'):
        return jsonify({"erro": "Dados incompletos"}), 400
    db = get_db()
    db.cursor().execute(
        'INSERT INTO mensagens (remetente_email, destinatario_email, mensagem, data_envio, lida) VALUES (?, ?, ?, ?, 0)',
        (session['usuario_logado'], dados['destinatario'], dados['mensagem'].strip(), datetime.now().strftime("%d/%m/%Y %H:%M"))
    )
    db.commit()
    return jsonify({"ok": True})

@app.route('/api/marcar_alerta_visto/<int:id_historico>', methods=['POST'])
def marcar_alerta_visto(id_historico):
    if 'usuario_logado' not in session or session['usuario_tipo'] != 'personal':
        return jsonify({"erro": "Acesso negado"}), 403
    db = get_db()
    db.cursor().execute("UPDATE historico_treino SET alerta_visto = 1 WHERE id = ?", (id_historico,))
    db.commit()
    return jsonify({"ok": True})

@app.route('/api/nao_lidas')
def api_nao_lidas():
    if 'usuario_logado' not in session:
        return jsonify({"count": 0})
    db = get_db()
    count_old = db.cursor().execute(
        "SELECT COUNT(*) as total FROM mensagens WHERE destinatario_email = ? AND lida = 0",
        (session['usuario_logado'],)
    ).fetchone()['total']
    count_new = db.cursor().execute(
        "SELECT COUNT(*) as total FROM mensagens_chat WHERE destinatario_id = ? AND lida = 0",
        (session['usuario_logado'],)
    ).fetchone()['total']
    return jsonify({"count": count_old + count_new})

# --- PERFIL DO ALUNO ---

@app.route('/perfil/<email>')
@login_required
def ver_perfil(email):
    db = get_db()
    perfil = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()
    if not perfil:
        flash('Usuário não encontrado.', 'erro')
        return redirect(url_for('home'))

    # Verificar permissão: só o próprio usuário, seu personal ou admin
    email_eu = session['usuario_logado']
    if email_eu != email and session['usuario_tipo'] != 'admin':
        if session['usuario_tipo'] == 'personal':
            if perfil['personal_vinculado'] != email_eu:
                flash('Acesso negado.', 'erro')
                return redirect(url_for('painel_personal'))
        elif session['usuario_tipo'] == 'aluno':
            aluno = db.cursor().execute("SELECT personal_vinculado FROM usuarios WHERE email=?", (email_eu,)).fetchone()
            if not aluno or aluno['personal_vinculado'] != email:
                flash('Acesso negado.', 'erro')
                return redirect(url_for('meus_treinos'))
        else:
            flash('Acesso negado.', 'erro')
            return redirect(url_for('login'))

    # Histórico de atividades
    atividades = []

    if perfil['tipo'] == 'personal':
        # Personal: mostra feed de atividades dos seus alunos
        alunos = db.cursor().execute(
            "SELECT nome, sobrenome, email FROM usuarios WHERE personal_vinculado=? AND tipo='aluno'",
            (email,)
        ).fetchall()
        for a in alunos:
            emails_aluno = a['email']
            # Treinos do aluno
            ts = db.cursor().execute(
                "SELECT treino_texto, data_criacao, status FROM treinos_gerados WHERE usuario_email=? ORDER BY id DESC LIMIT 3",
                (emails_aluno,)
            ).fetchall()
            for t in ts:
                atividades.append({
                    'tipo': 'treino',
                    'texto': f"{'🏋️'} {a['nome']} {a['sobrenome']} — Treino {t['status']} — {t['data_criacao']}",
                    'data': t['data_criacao'],
                    'icone': '🏋️'
                })
            # Progresso do aluno
            ps = db.cursor().execute(
                "SELECT data_registro, peso FROM historico_progresso WHERE usuario_email=? ORDER BY id DESC LIMIT 2",
                (emails_aluno,)
            ).fetchall()
            for p in ps:
                atividades.append({
                    'tipo': 'progresso',
                    'texto': f"{'📊'} {a['nome']} {a['sobrenome']} — Avaliação {p['peso']}kg em {p['data_registro']}",
                    'data': p['data_registro'],
                    'icone': '📊'
                })
    else:
        # Aluno ou admin: mostra feed próprio
        treinos = db.cursor().execute(
            "SELECT treino_texto, data_criacao, status FROM treinos_gerados WHERE usuario_email=? ORDER BY id DESC LIMIT 10",
            (email,)
        ).fetchall()
        for t in treinos:
            atividades.append({
                'tipo': 'treino',
                'texto': f"Treino {t['status']} — {t['data_criacao']}",
                'data': t['data_criacao'],
                'icone': '🏋️'
            })

        dietas = db.cursor().execute(
            "SELECT status, data_criacao FROM dietas WHERE aluno_email=? ORDER BY id DESC LIMIT 10",
            (email,)
        ).fetchall()
        for d in dietas:
            atividades.append({
                'tipo': 'dieta',
                'texto': f"Dieta {d['status']} — {d['data_criacao']}",
                'data': d['data_criacao'],
                'icone': '🍽️'
            })

        progressos = db.cursor().execute(
            "SELECT data_registro, peso FROM historico_progresso WHERE usuario_email=? ORDER BY id DESC LIMIT 10",
            (email,)
        ).fetchall()
        for p in progressos:
            atividades.append({
                'tipo': 'progresso',
                'texto': f"Avaliação física — {p['peso']}kg em {p['data_registro']}",
                'data': p['data_registro'],
                'icone': '📊'
            })

    atividades.sort(key=lambda x: str(x.get('data', '')), reverse=True)

    perfil_dict = dict(perfil)
    is_online = perfil['email'] in usuarios_online
    pode_editar = (email_eu == email)

    return render_template('perfil_aluno.html',
        perfil=perfil_dict,
        atividades=atividades[:20],
        is_online=is_online,
        pode_editar=pode_editar)

@app.route('/perfil/editar', methods=['GET', 'POST'])
@login_required
def editar_perfil():
    email_eu = session['usuario_logado']
    db = get_db()

    if request.method == 'POST':
        nome = request.form.get('nome', '').strip()
        sobrenome = request.form.get('sobrenome', '').strip()
        telefone = request.form.get('telefone', '').strip()
        bio = request.form.get('bio', '').strip()
        instagram = request.form.get('instagram', '').strip()
        twitter = request.form.get('twitter', '').strip()
        facebook = request.form.get('facebook', '').strip()

        foto_perfil = salvar_arquivo(request.files.get('foto_perfil'), 'perfil')
        foto_capa = salvar_arquivo(request.files.get('foto_capa'), 'capa')

        if nome and sobrenome:
            sql = "UPDATE usuarios SET nome=?, sobrenome=?, telefone=?, bio=?, instagram=?, twitter=?, facebook=?"
            params = [nome, sobrenome, telefone, bio, instagram, twitter, facebook]
            if foto_perfil:
                sql += ", foto_perfil=?"
                params.append(foto_perfil)
            if foto_capa:
                sql += ", foto_capa=?"
                params.append(foto_capa)
            sql += " WHERE email=?"
            params.append(email_eu)
            db.cursor().execute(sql, params)
            db.commit()

            # Atualizar sessão
            session['usuario_nome'] = nome
            session['usuario_sobrenome'] = sobrenome

            flash('Perfil atualizado com sucesso!', 'sucesso')
        else:
            flash('Nome e sobrenome são obrigatórios.', 'erro')

        return redirect(url_for('ver_perfil', email=email_eu))

    usuario = db.cursor().execute("SELECT * FROM usuarios WHERE email=?", (email_eu,)).fetchone()
    return render_template('perfil_aluno.html',
        perfil=dict(usuario),
        atividades=[],
        editando=True,
        is_online=email_eu in usuarios_online,
        pode_editar=True)

# --- SOCKET.IO EVENTOS (REAL-TIME CHAT & STATUS) ---

@socketio.on('connect')
def handle_connect():
    email = session.get('usuario_logado')
    if email:
        usuarios_online.add(email)
        join_room(email)
        emit('user_online', {'email': email}, broadcast=True, include_self=False)
        # Aluno entra na sala do seu personal para receber notificações
        conn = sqlite3.connect(DATABASE)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.cursor().execute(
                "SELECT personal_vinculado FROM usuarios WHERE email=?", (email,)
            ).fetchone()
            if row and row['personal_vinculado']:
                join_room(row['personal_vinculado'])
        finally:
            conn.close()

@socketio.on('disconnect')
def handle_disconnect():
    email = session.get('usuario_logado')
    if email:
        usuarios_online.discard(email)
        leave_room(email)
        emit('user_offline', {'email': email}, broadcast=True)

@socketio.on('send_message')
def handle_send_message(data):
    email = session.get('usuario_logado')
    if not email:
        emit('message_error', {'erro': 'Não autenticado'})
        return
    destinatario = data.get('destinatario')
    mensagem = data.get('mensagem', '').strip()
    if not destinatario or not mensagem:
        emit('message_error', {'erro': 'Dados incompletos'})
        return

    agora = datetime.now()
    timestamp_str = agora.strftime("%Y-%m-%d %H:%M:%S")
    hora_str = agora.strftime("%H:%M")

    # Salvar no banco
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    foto_perfil = None
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO mensagens_chat (remetente_id, destinatario_id, conteudo, data_envio, mensagem, timestamp, lida) VALUES (?, ?, ?, ?, ?, ?, 0)",
            (email, destinatario, mensagem, timestamp_str, mensagem, timestamp_str)
        )
        msg_id = cur.lastrowid
        # Buscar foto do remetente
        cur.execute("SELECT foto_perfil FROM usuarios WHERE email=?", (email,))
        row = cur.fetchone()
        if row:
            foto_perfil = row['foto_perfil']
        conn.commit()
    finally:
        conn.close()

    msg_payload = {
        'id': msg_id,
        'remetente_email': email,
        'conteudo': mensagem,
        'data_envio': timestamp_str,
        'foto_perfil': foto_perfil
    }

    # Enviar para o destinatário se estiver online
    if destinatario in usuarios_online:
        emit('new_message', msg_payload, to=destinatario)

    # Enviar de volta para o remetente também (para ver a própria mensagem em tempo real)
    emit('new_message', msg_payload, to=email)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

if __name__ == '__main__':
    init_db()
    if os.getenv('FLASK_ENV') == 'production':
        import eventlet
        eventlet.monkey_patch()
        socketio.run(app, host='0.0.0.0', port=int(os.getenv('FLASK_PORT', 5000)), debug=False)
    else:
        socketio.run(app, host='0.0.0.0', port=int(os.getenv('FLASK_PORT', 5000)), debug=True, allow_unsafe_werkzeug=True)
