import json
import os
import re
import math
from datetime import datetime, timedelta
from functools import wraps

import jwt
from flask import Blueprint, request, jsonify, g, current_app
from werkzeug.security import generate_password_hash, check_password_hash

from db import get_db, extrair_blocos_treino, determinar_status_imc

api_bp = Blueprint('api', __name__, url_prefix='/api')

SECRET_KEY = os.getenv('JWT_SECRET', 'chave_secreta_api_jwt_2024')

def token_obrigatorio(f):
    @wraps(f)
    def decorator(*args, **kwargs):
        token = request.headers.get('Authorization', '').replace('Bearer ', '')
        if not token:
            return jsonify({"erro": "Token não fornecido"}), 401
        try:
            dados = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
            g.usuario_email = dados['email']
            g.usuario_tipo = dados['tipo']
        except jwt.ExpiredSignatureError:
            return jsonify({"erro": "Token expirado"}), 401
        except jwt.InvalidTokenError:
            return jsonify({"erro": "Token inválido"}), 401
        return f(*args, **kwargs)
    return decorator

def verificar_acesso_api(email_aluno):
    """Verifica se o usuário autenticado via API pode acessar dados de um aluno."""
    if g.usuario_tipo == 'admin':
        return True
    if g.usuario_tipo == 'personal':
        db = get_db()
        aluno = db.cursor().execute(
            "SELECT personal_vinculado FROM usuarios WHERE email = ?",
            (email_aluno,)
        ).fetchone()
        return aluno and aluno['personal_vinculado'] == g.usuario_email
    if g.usuario_tipo == 'aluno':
        return g.usuario_email == email_aluno
    return False

def admin_required(f):
    @wraps(f)
    @token_obrigatorio
    def decorator(*args, **kwargs):
        if g.usuario_tipo != 'admin':
            return jsonify({"erro": "Acesso restrito a administradores"}), 403
        return f(*args, **kwargs)
    return decorator

def personal_required(f):
    @wraps(f)
    @token_obrigatorio
    def decorator(*args, **kwargs):
        if g.usuario_tipo not in ['personal', 'admin']:
            return jsonify({"erro": "Acesso restrito a personal trainers"}), 403
        return f(*args, **kwargs)
    return decorator

# --- AUTH ---

@api_bp.route('/auth/login', methods=['POST'])
def api_login():
    dados = request.get_json()
    if not dados or not dados.get('email') or not dados.get('senha'):
        return jsonify({"erro": "Email e senha obrigatórios"}), 400

    email = dados['email'].strip().lower()
    senha = dados['senha']

    db = get_db()
    usuario = db.cursor().execute(
        'SELECT * FROM usuarios WHERE email = ?',
        (email,)
    ).fetchone()

    if not usuario or not check_password_hash(usuario['senha'], senha):
        return jsonify({"erro": "Email ou senha incorretos"}), 401

    role = usuario['role'] if 'role' in [d[0] for d in db.cursor().execute("PRAGMA table_info(usuarios)").fetchall()] else usuario['tipo']
    payload = {
        "email": usuario['email'],
        "tipo": usuario['tipo'],
        "role": role,
        "exp": datetime.utcnow() + timedelta(days=30)
    }
    token = jwt.encode(payload, SECRET_KEY, algorithm='HS256')

    return jsonify({
        "token": token,
        "usuario": {
            "email": usuario['email'],
            "nome": usuario['nome'],
            "sobrenome": usuario['sobrenome'],
            "tipo": usuario['tipo'],
            "personal_vinculado": usuario['personal_vinculado'],
            "telefone": usuario['telefone'],
            "limitacoes": usuario['limitacoes']
        }
    })

@api_bp.route('/auth/cadastrar', methods=['POST'])
def api_cadastrar():
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Dados obrigatórios"}), 400

    campos = ['email', 'senha', 'nome', 'sobrenome', 'cpf', 'telefone', 'tipo']
    for c in campos:
        if not dados.get(c):
            return jsonify({"erro": f"Campo {c} é obrigatório"}), 400

    email = dados['email'].strip().lower()
    personal_vinculado = dados.get('personal_vinculado', '').strip().lower()

    # Check plan limit
    if dados['tipo'] == 'aluno' and personal_vinculado:
        from db import contar_alunos_do_personal, plano_limite_alunos
        from db import contar_alunos_do_personal, plano_limite_alunos, get_plano_personal
        plan = get_plano_personal(personal_vinculado)
        limite = plano_limite_alunos(plan)
        atual = contar_alunos_do_personal(personal_vinculado)
        if atual >= limite:
            return jsonify({"erro": f"Personal atingiu o limite de {limite} alunos no plano {plan.upper()}."}), 409

    db = get_db()
    try:
        senha_hash = generate_password_hash(dados['senha'])
        db.cursor().execute("""
            INSERT INTO usuarios (email, senha, nome, sobrenome, cpf, telefone, tipo, role, personal_vinculado)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            email, senha_hash, dados['nome'].strip(),
            dados['sobrenome'].strip(), dados['cpf'].strip(),
            dados['telefone'].strip(), dados['tipo'], dados['tipo'],
            personal_vinculado if dados['tipo'] == 'aluno' else None
        ))
        db.commit()
        return jsonify({"ok": True, "mensagem": "Cadastro realizado com sucesso!"}), 201
    except Exception as e:
        return jsonify({"erro": "Email ou CPF já cadastrados"}), 409

# --- USUARIO ---

@api_bp.route('/me', methods=['GET'])
@token_obrigatorio
def api_me():
    db = get_db()
    usuario = db.cursor().execute(
        'SELECT email, nome, sobrenome, tipo, personal_vinculado, telefone, limitacoes, cpf FROM usuarios WHERE email = ?',
        (g.usuario_email,)
    ).fetchone()
    if not usuario:
        return jsonify({"erro": "Usuário não encontrado"}), 404
    return jsonify(dict(usuario))

@api_bp.route('/me/atualizar', methods=['PUT'])
@token_obrigatorio
def api_atualizar_me():
    dados = request.get_json()
    db = get_db()
    if dados.get('limitacoes') is not None:
        db.cursor().execute("UPDATE usuarios SET limitacoes = ? WHERE email = ?",
                           (dados['limitacoes'], g.usuario_email))
        db.commit()
    if dados.get('telefone'):
        db.cursor().execute("UPDATE usuarios SET telefone = ? WHERE email = ?",
                           (dados['telefone'], g.usuario_email))
        db.commit()
    return jsonify({"ok": True})

# --- ALUNO: TREINOS ---

@api_bp.route('/treinos/ativo', methods=['GET'])
@token_obrigatorio
def api_treino_ativo():
    db = get_db()
    treino = db.cursor().execute(
        "SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'ativo' ORDER BY id DESC",
        (g.usuario_email,)
    ).fetchone()
    if not treino:
        return jsonify({"treino": None})
    
    blocos = extrair_blocos_treino(treino['treino_texto'])
    return jsonify({
        "treino": {
            "id": treino['id'],
            "data_criacao": treino['data_criacao'],
            "data_validade": treino['data_validade'],
            "nivel": treino['nivel'],
            "foco": treino['foco'],
            "objetivo": treino['objetivo'],
            "blocos": blocos
        }
    })

@api_bp.route('/treinos/pendente', methods=['GET'])
@token_obrigatorio
def api_treino_pendente():
    db = get_db()
    treino = db.cursor().execute(
        "SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'pendente' ORDER BY id DESC",
        (g.usuario_email,)
    ).fetchone()
    if not treino:
        return jsonify({"treino": None})
    return jsonify({
        "treino": {
            "id": treino['id'],
            "data_criacao": treino['data_criacao'],
            "nivel": treino['nivel'],
            "foco": treino['foco'],
            "objetivo": treino['objetivo']
        }
    })

@api_bp.route('/treinos/historico', methods=['GET'])
@token_obrigatorio
def api_treinos_historico():
    db = get_db()
    treinos = db.cursor().execute(
        "SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status IN ('arquivado', 'ativo') ORDER BY id DESC",
        (g.usuario_email,)
    ).fetchall()
    return jsonify({
        "treinos": [dict(t) for t in treinos]
    })

@api_bp.route('/treinos/iniciar', methods=['POST'])
@token_obrigatorio
def api_iniciar_treino():
    dados = request.get_json()
    if not dados or not dados.get('tipo_treino') or not dados.get('cargas'):
        return jsonify({"erro": "tipo_treino e cargas obrigatórios"}), 400

    db = get_db()
    db.cursor().execute(
        'INSERT INTO historico_treino (usuario_email, tipo_treino, cargas_anotadas, data_execucao) VALUES (?, ?, ?, ?)',
        (g.usuario_email, dados['tipo_treino'], dados['cargas'],
         datetime.now().strftime("%d/%m/%Y"))
    )
    db.commit()
    return jsonify({"ok": True})

# --- ALUNO: HISTÓRICO DE TREINO ---

@api_bp.route('/historico_treino', methods=['GET'])
@token_obrigatorio
def api_historico_treino():
    db = get_db()
    treino_filtro = request.args.get('treino_filtro', 'TREINO A').upper().strip()
    historico = db.cursor().execute(
        "SELECT * FROM historico_treino WHERE usuario_email = ? ORDER BY id DESC",
        (g.usuario_email,)
    ).fetchall()

    datas, cargas = [], []
    for h in historico:
        if h['tipo_treino'].upper().strip() == treino_filtro:
            match = re.search(r'Carga:\s*(\d+)', h['cargas_anotadas'], re.IGNORECASE)
            if not match:
                match = re.search(r'(\d+)', h['cargas_anotadas'])
            if match:
                datas.append(h['data_execucao'])
                cargas.append(float(match.group(1)))

    return jsonify({
        "historico": [dict(h) for h in historico],
        "grafico": {"datas": datas, "cargas": cargas},
        "treino_filtro": treino_filtro
    })

# --- PROGRESSO ---

@api_bp.route('/progresso', methods=['GET'])
@token_obrigatorio
def api_progresso():
    db = get_db()
    registros = db.cursor().execute(
        "SELECT * FROM historico_progresso WHERE usuario_email = ? ORDER BY id DESC",
        (g.usuario_email,)
    ).fetchall()
    return jsonify({"registros": [dict(r) for r in registros]})

@api_bp.route('/progresso/salvar', methods=['POST'])
@token_obrigatorio
def api_salvar_progresso():
    dados = request.get_json()
    if not dados or not dados.get('peso') or not dados.get('altura'):
        return jsonify({"erro": "peso e altura obrigatórios"}), 400

    peso = float(dados['peso'])
    altura = float(dados['altura'])
    imc = round(peso / (altura ** 2), 2)
    status_imc = determinar_status_imc(imc)

    sexo = dados.get('sexo', 'masculino')
    idade = int(dados.get('idade_avaliacao') or 25)

    d_torax = float(dados.get('dobra_torax') or 0)
    d_abdomen = float(dados.get('dobra_abdomen') or 0)
    d_coxa = float(dados.get('dobra_coxa') or 0)
    d_triceps = float(dados.get('dobra_triceps') or 0)
    d_suprailiaca = float(dados.get('dobra_suprailiaca') or 0)

    soma_dobras = 0
    densidade = 0

    if sexo == 'masculino':
        if d_torax > 0 and d_abdomen > 0:
            soma_dobras = d_torax + d_abdomen + d_coxa
        elif d_triceps > 0 and d_suprailiaca > 0:
            soma_dobras = d_triceps + d_suprailiaca + d_coxa
        else:
            soma_dobras = d_torax + d_abdomen + d_coxa
        if soma_dobras > 0:
            densidade = 1.10938 - (0.0008267 * soma_dobras) + (0.0000016 * (soma_dobras ** 2)) - (0.0002574 * idade)
    else:
        if d_triceps > 0 and d_suprailiaca > 0:
            soma_dobras = d_triceps + d_suprailiaca + d_coxa
        elif d_torax > 0 and d_abdomen > 0:
            soma_dobras = d_torax + d_abdomen + d_coxa
        else:
            soma_dobras = d_triceps + d_suprailiaca + d_coxa
        if soma_dobras > 0:
            densidade = 1.099492 - (0.0009929 * soma_dobras) + (0.0000023 * (soma_dobras ** 2)) - (0.0001392 * idade)

    pct_gordura = 0
    massa_magra = 0
    if soma_dobras > 0 and densidade > 0:
        pct_gordura = round(((4.95 / densidade) - 4.50) * 100, 1)
        massa_gorda = round((peso * pct_gordura) / 100, 2)
        massa_magra = round(peso - massa_gorda, 2)

    db = get_db()
    db.cursor().execute("""
        INSERT INTO historico_progresso (
            usuario_email, peso, altura, imc, status_imc,
            braco_esq, braco_dir, cintura, torax, quadril,
            dobra_torax, dobra_abdomen, dobra_coxa, dobra_triceps, dobra_suprailiaca,
            percentual_gordura, massa_magra, data_registro
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        g.usuario_email, peso, altura, imc, status_imc,
        dados.get('braco_esq'), dados.get('braco_dir'),
        dados.get('cintura'), dados.get('torax'), dados.get('quadril'),
        d_torax, d_abdomen, d_coxa, d_triceps, d_suprailiaca,
        pct_gordura, massa_magra, datetime.now().strftime("%d/%m/%Y")
    ))
    db.commit()

    return jsonify({
        "ok": True,
        "imc": imc,
        "status_imc": status_imc,
        "percentual_gordura": pct_gordura,
        "massa_magra": massa_magra
    })

# --- AGENDA ALUNO ---

@api_bp.route('/aluno/agenda', methods=['GET'])
@token_obrigatorio
def api_aluno_agenda():
    db = get_db()
    aluno = db.cursor().execute(
        "SELECT personal_vinculado FROM usuarios WHERE email = ?",
        (g.usuario_email,)
    ).fetchone()

    if not aluno or not aluno['personal_vinculado']:
        return jsonify({"disponiveis": [], "meus_agendamentos": []})

    personal_email = aluno['personal_vinculado']
    
    disponiveis = db.cursor().execute("""
        SELECT a.*, (a.vagas_totais - COUNT(c.id)) as vagas_restantes
        FROM agenda_disponivel a
        LEFT JOIN checkins_aulas c ON a.id = c.agenda_id
        WHERE a.personal_email = ? AND a.data >= date('now')
        GROUP BY a.id
        HAVING vagas_restantes > 0
        ORDER BY a.data ASC, a.horario ASC
    """, (personal_email,)).fetchall()

    meus_agendamentos = db.cursor().execute("""
        SELECT c.id as checkin_id, c.status, a.data, a.horario, u.nome as prof_nome
        FROM checkins_aulas c
        JOIN agenda_disponivel a ON c.agenda_id = a.id
        JOIN usuarios u ON a.personal_email = u.email
        WHERE c.aluno_email = ?
        ORDER BY a.data ASC, a.horario ASC
    """, (g.usuario_email,)).fetchall()

    return jsonify({
        "disponiveis": [dict(d) for d in disponiveis],
        "meus_agendamentos": [dict(m) for m in meus_agendamentos]
    })

@api_bp.route('/aluno/agenda/checkin', methods=['POST'])
@token_obrigatorio
def api_aluno_checkin():
    dados = request.get_json()
    if not dados or not dados.get('agenda_id'):
        return jsonify({"erro": "agenda_id obrigatório"}), 400

    db = get_db()
    try:
        db.cursor().execute(
            "INSERT INTO checkins_aulas (agenda_id, aluno_email) VALUES (?, ?)",
            (dados['agenda_id'], g.usuario_email)
        )
        db.commit()
        return jsonify({"ok": True}), 201
    except Exception as e:
        return jsonify({"erro": "Você já está agendado ou horário lotado"}), 409

@api_bp.route('/aluno/agenda/cancelar/<int:checkin_id>', methods=['DELETE'])
@token_obrigatorio
def api_aluno_cancelar(checkin_id):
    db = get_db()
    db.cursor().execute(
        "DELETE FROM checkins_aulas WHERE id = ? AND aluno_email = ?",
        (checkin_id, g.usuario_email)
    )
    db.commit()
    return jsonify({"ok": True})

# --- PERSONAL: ALUNOS ---

@api_bp.route('/personal/alunos', methods=['GET'])
@personal_required
def api_personal_alunos():
    db = get_db()
    alunos = db.cursor().execute("""
        SELECT u.*, t.data_validade, t.objetivo, t.foco, t.nivel
        FROM usuarios u
        LEFT JOIN treinos_gerados t ON u.email = t.usuario_email AND t.status = 'ativo'
        WHERE u.tipo = 'aluno' AND u.personal_vinculado = ?
        ORDER BY u.nome ASC
    """, (g.usuario_email,)).fetchall()

    pendentes = db.cursor().execute("""
        SELECT t.*, u.nome, u.sobrenome
        FROM treinos_gerados t
        JOIN usuarios u ON t.usuario_email = u.email
        WHERE t.status = 'pendente' AND u.personal_vinculado = ?
    """, (g.usuario_email,)).fetchall()

    return jsonify({
        "alunos": [dict(a) for a in alunos],
        "pendentes": [dict(p) for p in pendentes]
    })

@api_bp.route('/personal/aluno/<email_aluno>/treinos', methods=['GET'])
@personal_required
def api_personal_ver_treinos(email_aluno):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    db = get_db()
    treino = db.cursor().execute(
        "SELECT * FROM treinos_gerados WHERE usuario_email = ? AND status = 'ativo' ORDER BY id DESC",
        (email_aluno,)
    ).fetchone()

    return jsonify({
        "treino": dict(treino) if treino else None,
        "blocos": extrair_blocos_treino(treino['treino_texto']) if treino else {}
    })

@api_bp.route('/personal/aluno/<email_aluno>/criar_treino', methods=['POST'])
@personal_required
def api_personal_criar_treino(email_aluno):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    dados = request.get_json()
    if not dados:
        return jsonify({"erro": "Dados obrigatórios"}), 400

    db = get_db()
    objetivo = dados.get('objetivo', 'Hipertrofia')
    foco = dados.get('foco', 'Corpo Inteiro')
    nivel = dados.get('nivel', 'Intermediário')
    dias = dados.get('dias', '5')

    perfil = db.cursor().execute(
        "SELECT limitacoes FROM usuarios WHERE email = ?",
        (email_aluno,)
    ).fetchone()
    obs_medicas = perfil['limitacoes'] if perfil and perfil['limitacoes'] else "Nenhuma"

    try:
        from app import chamar_ia_groq
        treino_gerado = chamar_ia_groq(objetivo, foco, nivel, dias, obs_medicas)
        db.cursor().execute(
            "UPDATE treinos_gerados SET status = 'arquivado' WHERE usuario_email = ? AND status = 'pendente'",
            (email_aluno,)
        )
        cursor = db.cursor()
        cursor.execute("""
            INSERT INTO treinos_gerados (usuario_email, treino_texto, data_criacao, data_validade, status, nivel, foco, objetivo)
            VALUES (?, ?, ?, ?, 'pendente', ?, ?, ?)
        """, (
            email_aluno, treino_gerado,
            datetime.now().strftime("%d/%m/%Y"),
            (datetime.now() + timedelta(days=60)).strftime("%d/%m/%Y"),
            nivel, foco, objetivo
        ))
        id_novo = cursor.lastrowid
        db.commit()

        return jsonify({
            "ok": True,
            "id_treino": id_novo,
            "blocos": extrair_blocos_treino(treino_gerado)
        })
    except Exception as e:
        return jsonify({"erro": str(e)}), 500

@api_bp.route('/personal/aluno/<email_aluno>/aprovar_treino/<int:id_treino>', methods=['POST'])
@personal_required
def api_personal_aprovar_treino(email_aluno, id_treino):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    db = get_db()
    dados = request.get_json() or {}

    blocos_final = []
    for letra in ['A', 'B', 'C', 'D', 'E', 'F']:
        conteudo = dados.get(f'treino_{letra}', '').strip()
        if conteudo:
            blocos_final.append(f"MARCADOR_TREINO_{letra}\n{conteudo}")

    if blocos_final:
        db.cursor().execute(
            "UPDATE treinos_gerados SET status = 'arquivado' WHERE usuario_email = ? AND status = 'ativo'",
            (email_aluno,)
        )
        db.cursor().execute(
            "UPDATE treinos_gerados SET treino_texto = ?, status = 'ativo' WHERE id = ?",
            ("\n\n".join(blocos_final), id_treino)
        )
    else:
        db.cursor().execute(
            "UPDATE treinos_gerados SET status = 'ativo' WHERE id = ?",
            (id_treino,)
        )
    db.commit()
    return jsonify({"ok": True})

@api_bp.route('/personal/aluno/<email_aluno>/recusar_treino/<int:id_treino>', methods=['POST'])
@personal_required
def api_personal_recusar_treino(email_aluno, id_treino):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    db = get_db()
    db.cursor().execute(
        "UPDATE treinos_gerados SET status = 'rejeitado' WHERE id = ?",
        (id_treino,)
    )
    db.commit()
    return jsonify({"ok": True})

@api_bp.route('/personal/aluno/<email_aluno>/progresso', methods=['GET'])
@personal_required
def api_personal_progresso_aluno(email_aluno):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    db = get_db()
    registros = db.cursor().execute(
        "SELECT * FROM historico_progresso WHERE usuario_email = ? ORDER BY id DESC",
        (email_aluno,)
    ).fetchall()
    return jsonify({"registros": [dict(r) for r in registros]})

@api_bp.route('/personal/aluno/<email_aluno>/progresso/salvar', methods=['POST'])
@personal_required
def api_personal_salvar_progresso(email_aluno):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    dados = request.get_json()
    if not dados or not dados.get('peso') or not dados.get('altura'):
        return jsonify({"erro": "peso e altura obrigatórios"}), 400

    peso = float(dados['peso'])
    altura = float(dados['altura'])
    imc = round(peso / (altura ** 2), 2)
    status_imc = determinar_status_imc(imc)

    sexo = dados.get('sexo', 'masculino')
    idade = int(dados.get('idade_avaliacao') or 25)
    d_torax = float(dados.get('dobra_torax') or 0)
    d_abdomen = float(dados.get('dobra_abdomen') or 0)
    d_coxa = float(dados.get('dobra_coxa') or 0)
    d_triceps = float(dados.get('dobra_triceps') or 0)
    d_suprailiaca = float(dados.get('dobra_suprailiaca') or 0)

    soma_dobras = d_torax + d_abdomen + d_coxa
    pct_gordura = 0
    massa_magra = 0
    if soma_dobras > 0:
        if sexo == 'masculino':
            densidade = 1.10938 - (0.0008267 * soma_dobras) + (0.0000016 * (soma_dobras ** 2)) - (0.0002574 * idade)
        else:
            densidade = 1.099492 - (0.0009929 * soma_dobras) + (0.0000023 * (soma_dobras ** 2)) - (0.0001392 * idade)
        pct_gordura = round(((4.95 / densidade) - 4.50) * 100, 1)
        massa_gorda = round((peso * pct_gordura) / 100, 2)
        massa_magra = round(peso - massa_gorda, 2)

    db = get_db()
    db.cursor().execute("""
        INSERT INTO historico_progresso (
            usuario_email, peso, altura, imc, status_imc,
            braco_esq, braco_dir, cintura, torax, quadril,
            dobra_torax, dobra_abdomen, dobra_coxa, dobra_triceps, dobra_suprailiaca,
            percentual_gordura, massa_magra, data_registro
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        email_aluno, peso, altura, imc, status_imc,
        dados.get('braco_esq'), dados.get('braco_dir'),
        dados.get('cintura'), dados.get('torax'), dados.get('quadril'),
        d_torax, d_abdomen, d_coxa, d_triceps, d_suprailiaca,
        pct_gordura, massa_magra, datetime.now().strftime("%d/%m/%Y")
    ))
    db.commit()

    return jsonify({"ok": True, "imc": imc, "percentual_gordura": pct_gordura, "massa_magra": massa_magra})

@api_bp.route('/personal/aluno/<email_aluno>/historico', methods=['GET'])
@personal_required
def api_personal_historico_completo(email_aluno):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    db = get_db()
    aluno = db.cursor().execute("SELECT * FROM usuarios WHERE email = ?", (email_aluno,)).fetchone()
    if not aluno:
        return jsonify({"erro": "Aluno não encontrado"}), 404

    treinos = db.cursor().execute(
        "SELECT * FROM treinos_gerados WHERE usuario_email = ? ORDER BY id DESC",
        (email_aluno,)
    ).fetchall()
    historico_treinos = db.cursor().execute(
        "SELECT * FROM historico_treino WHERE usuario_email = ? ORDER BY id DESC",
        (email_aluno,)
    ).fetchall()
    progresso = db.cursor().execute(
        "SELECT * FROM historico_progresso WHERE usuario_email = ? ORDER BY id DESC",
        (email_aluno,)
    ).fetchall()

    return jsonify({
        "aluno": dict(aluno),
        "treinos": [dict(t) for t in treinos],
        "historico_treinos": [dict(h) for h in historico_treinos],
        "progresso": [dict(p) for p in progresso]
    })

@api_bp.route('/personal/aluno/<email_aluno>/alterar_senha', methods=['POST'])
@personal_required
def api_personal_alterar_senha(email_aluno):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    dados = request.get_json()
    if not dados or not dados.get('nova_senha'):
        return jsonify({"erro": "nova_senha obrigatória"}), 400

    db = get_db()
    db.cursor().execute(
        "UPDATE usuarios SET senha = ? WHERE email = ?",
        (generate_password_hash(dados['nova_senha']), email_aluno)
    )
    db.commit()
    return jsonify({"ok": True})

@api_bp.route('/personal/aluno/<email_aluno>/desvincular', methods=['POST'])
@personal_required
def api_personal_desvincular(email_aluno):
    if not verificar_acesso_api(email_aluno):
        return jsonify({"erro": "Acesso negado a este aluno"}), 403
    db = get_db()
    db.cursor().execute("UPDATE usuarios SET personal_vinculado = NULL WHERE email = ?", (email_aluno,))
    db.cursor().execute("UPDATE treinos_gerados SET status = 'arquivado' WHERE usuario_email = ?", (email_aluno,))
    db.commit()
    return jsonify({"ok": True})

# --- PERSONAL: AGENDA ---

@api_bp.route('/personal/agenda', methods=['GET'])
@personal_required
def api_personal_agenda():
    db = get_db()
    horarios = db.cursor().execute("""
        SELECT a.*, COUNT(c.id) as vagas_ocupadas
        FROM agenda_disponivel a
        LEFT JOIN checkins_aulas c ON a.id = c.agenda_id
        WHERE a.personal_email = ? AND a.data >= date('now')
        GROUP BY a.id
        ORDER BY a.data ASC, a.horario ASC
    """, (g.usuario_email,)).fetchall()

    resultado = []
    for h in horarios:
        alunos = db.cursor().execute("""
            SELECT c.id as checkin_id, c.status, u.nome, u.sobrenome, u.email
            FROM checkins_aulas c
            JOIN usuarios u ON c.aluno_email = u.email
            WHERE c.agenda_id = ?
        """, (h['id'],)).fetchall()
        resultado.append({
            "info": dict(h),
            "alunos": [dict(a) for a in alunos]
        })

    return jsonify({"agenda": resultado})

@api_bp.route('/personal/agenda', methods=['POST'])
@personal_required
def api_personal_criar_agenda():
    dados = request.get_json()
    if not dados or not dados.get('data') or not dados.get('horario'):
        return jsonify({"erro": "data e horario obrigatórios"}), 400

    db = get_db()
    db.cursor().execute(
        "INSERT INTO agenda_disponivel (personal_email, data, horario, vagas_totais) VALUES (?, ?, ?, ?)",
        (g.usuario_email, dados['data'], dados['horario'], dados.get('vagas', 1))
    )
    db.commit()
    return jsonify({"ok": True}), 201

@api_bp.route('/personal/agenda/<int:id_agenda>', methods=['DELETE'])
@personal_required
def api_personal_deletar_agenda(id_agenda):
    db = get_db()
    db.cursor().execute("DELETE FROM checkins_aulas WHERE agenda_id = ?", (id_agenda,))
    db.cursor().execute(
        "DELETE FROM agenda_disponivel WHERE id = ? AND personal_email = ?",
        (id_agenda, g.usuario_email)
    )
    db.commit()
    return jsonify({"ok": True})

@api_bp.route('/personal/agenda/chamada/<int:id_checkin>/<novo_status>', methods=['POST'])
@personal_required
def api_personal_chamada(id_checkin, novo_status):
    db = get_db()
    db.cursor().execute(
        "UPDATE checkins_aulas SET status = ? WHERE id = ?",
        (novo_status, id_checkin)
    )
    db.commit()
    return jsonify({"ok": True})

# --- CHAT ---

@api_bp.route('/mensagens/<email_outro>', methods=['GET'])
@token_obrigatorio
def api_mensagens(email_outro):
    db = get_db()
    db.cursor().execute(
        "UPDATE mensagens SET lida = 1 WHERE remetente_email = ? AND destinatario_email = ? AND lida = 0",
        (email_outro, g.usuario_email)
    )
    db.commit()

    mensagens = db.cursor().execute("""
        SELECT id, remetente_email, mensagem, data_envio
        FROM mensagens
        WHERE (remetente_email = ? AND destinatario_email = ?)
           OR (remetente_email = ? AND destinatario_email = ?)
        ORDER BY id ASC
    """, (g.usuario_email, email_outro, email_outro, g.usuario_email)).fetchall()

    return jsonify([dict(m) for m in mensagens])

@api_bp.route('/mensagens/enviar', methods=['POST'])
@token_obrigatorio
def api_enviar_mensagem():
    dados = request.get_json()
    if not dados or not dados.get('destinatario') or not dados.get('mensagem'):
        return jsonify({"erro": "destinatario e mensagem obrigatórios"}), 400

    db = get_db()
    db.cursor().execute(
        'INSERT INTO mensagens (remetente_email, destinatario_email, mensagem, data_envio, lida) VALUES (?, ?, ?, ?, 0)',
        (g.usuario_email, dados['destinatario'], dados['mensagem'].strip(),
         datetime.now().strftime("%d/%m/%Y %H:%M"))
    )
    db.commit()
    return jsonify({"ok": True})

@api_bp.route('/nao_lidas', methods=['GET'])
@token_obrigatorio
def api_nao_lidas():
    db = get_db()
    count = db.cursor().execute(
        "SELECT COUNT(*) as total FROM mensagens WHERE destinatario_email = ? AND lida = 0",
        (g.usuario_email,)
    ).fetchone()['total']
    return jsonify({"count": count})

@api_bp.route('/alertas/visto/<int:id_historico>', methods=['POST'])
@personal_required
def api_marcar_alerta_visto(id_historico):
    db = get_db()
    db.cursor().execute(
        "UPDATE historico_treino SET alerta_visto = 1 WHERE id = ?",
        (id_historico,)
    )
    db.commit()
    return jsonify({"ok": True})

# --- ADMIN ---

@api_bp.route('/admin/personais', methods=['GET'])
@admin_required
def api_admin_personais():
    db = get_db()
    personais = db.cursor().execute(
        'SELECT * FROM usuarios WHERE tipo = "personal" ORDER BY nome ASC'
    ).fetchall()

    resultado = []
    for p in personais:
        alunos = db.cursor().execute(
            'SELECT * FROM usuarios WHERE tipo = "aluno" AND personal_vinculado = ? ORDER BY nome ASC',
            (p['email'],)
        ).fetchall()
        resultado.append({
            "personal": dict(p),
            "alunos": [dict(a) for a in alunos]
        })

    orfaos = db.cursor().execute(
        'SELECT * FROM usuarios WHERE tipo = "aluno" AND (personal_vinculado IS NULL OR personal_vinculado = "") ORDER BY nome ASC'
    ).fetchall()

    return jsonify({
        "estrutura": resultado,
        "orfaos": [dict(o) for o in orfaos]
    })

@api_bp.route('/admin/vincular_aluno', methods=['POST'])
@admin_required
def api_admin_vincular_aluno():
    dados = request.get_json()
    if not dados or not dados.get('email_aluno') or not dados.get('email_personal'):
        return jsonify({"erro": "email_aluno e email_personal obrigatórios"}), 400

    db = get_db()
    db.cursor().execute(
        "UPDATE usuarios SET personal_vinculado = ? WHERE email = ?",
        (dados['email_personal'], dados['email_aluno'])
    )
    db.commit()
    return jsonify({"ok": True})
