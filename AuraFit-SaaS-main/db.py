import sqlite3
import re
from flask import g

DATABASE = 'usuarios.db'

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
