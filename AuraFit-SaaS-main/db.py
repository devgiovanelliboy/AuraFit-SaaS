import os
import sqlite3
import re
from flask import g

DATABASE = os.getenv('DATABASE_PATH', 'usuarios.db')

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def extrair_blocos_treino(texto_completo):
    treinos = {'A': '', 'B': '', 'C': '', 'D': '', 'E': '', 'F': ''}
    matches = re.findall(r"MARCADOR_TREINO_([A-F])\s*([\s\S]*?)(?=MARCADOR_TREINO_[A-F]|$)", texto_completo)
    if matches:
        for letra, conteudo in matches:
            treinos[letra] = conteudo.strip()
        return treinos
    matches_livres = re.findall(r"(?:TREINO|BLOCO|FICHA)\s*([A-F])[:\-\s\n]*([\s\S]*?)(?=(?:TREINO|BLOCO|FICHA)\s*[A-F]|$)", texto_completo, re.IGNORECASE)
    if matches_livres:
        for letra, conteudo in matches_livres:
            treinos[letra.upper()] = conteudo.strip()
        return treinos
    treinos['A'] = texto_completo.strip()
    return treinos

def determinar_status_imc(imc):
    if imc < 18.5:
        return "Abaixo do peso (Ideal: 18.5 a 24.9)"
    elif imc < 25:
        return "Peso normal (Parabéns!)"
    elif imc < 30:
        return "Sobrepeso (Ideal: 18.5 a 24.9)"
    else:
        return "Obesidade (Ideal: 18.5 a 24.9)"

# --- PLANOS DE ASSINATURA ---

PLANO_RECURSOS = {
    'start': ['imc'],
    'pro': ['imc'],
    'elite': ['imc', 'dieta'],
    'VIP': ['imc', 'dieta'],
}

PLANO_LIMITES_ALUNOS = {
    'start': 5,
    'pro': 20,
    'elite': 999999,
    'VIP': 999999,
}

PLANO_NOMES = {
    'start': 'Start',
    'pro': 'Pro',
    'elite': 'Elite',
    'VIP': 'VIP',
}

def get_plano_personal(email_personal):
    """Retorna o plano_assinatura de um personal trainer."""
    db = get_db()
    row = db.cursor().execute(
        "SELECT plano_assinatura FROM usuarios WHERE email = ? AND tipo = 'personal'",
        (email_personal,)
    ).fetchone()
    plano = row['plano_assinatura'] if row and row['plano_assinatura'] else 'start'
    # Migrate legacy 'basico' to 'start'
    if plano == 'basico':
        return 'start'
    return plano

def get_plano_do_aluno(email_aluno):
    """Retorna o plano do personal vinculado a um aluno."""
    db = get_db()
    aluno = db.cursor().execute(
        "SELECT personal_vinculado FROM usuarios WHERE email = ?",
        (email_aluno,)
    ).fetchone()
    if not aluno or not aluno['personal_vinculado']:
        return 'start'
    return get_plano_personal(aluno['personal_vinculado'])

def plano_inclui(plano, recurso):
    """Verifica se um plano inclui determinado recurso."""
    plano = 'start' if plano == 'basico' else plano
    return recurso in PLANO_RECURSOS.get(plano, [])

def plano_limite_alunos(plano):
    """Retorna o limite de alunos para um plano."""
    plano = 'start' if plano == 'basico' else plano
    return PLANO_LIMITES_ALUNOS.get(plano, 5)

def contar_alunos_do_personal(email_personal):
    """Conta quantos alunos ativos um personal tem vinculados."""
    db = get_db()
    row = db.cursor().execute(
        "SELECT COUNT(*) as c FROM usuarios WHERE personal_vinculado = ? AND tipo = 'aluno' AND ativo = 1",
        (email_personal,)
    ).fetchone()
    return row['c'] if row else 0
