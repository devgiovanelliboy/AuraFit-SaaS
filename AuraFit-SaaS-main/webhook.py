import os
import json
import hashlib
import hmac
from datetime import datetime

from flask import Blueprint, request, jsonify, current_app

from db import get_db

webhook_bp = Blueprint('webhook', __name__, url_prefix='/pagar')

def verificar_assinatura_webhook(dados, assinatura):
    webhook_secret = os.getenv('WEBHOOK_SECRET', 'webhook_secreto_troque_em_producao')
    expected = hmac.new(
        webhook_secret.encode('utf-8'),
        json.dumps(dados, separators=(',', ':')).encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, assinatura)

@webhook_bp.route('/webhook', methods=['POST'])
def pagamento_webhook():
    assinatura = request.headers.get('X-Webhook-Signature', '')
    dados = request.get_json(silent=True)

    if not dados:
        return jsonify({"erro": "Payload inválido"}), 400

    if not verificar_assinatura_webhook(dados, assinatura):
        return jsonify({"erro": "Assinatura inválida"}), 401

    evento = dados.get('evento', dados.get('tipo', ''))
    email = dados.get('email', '').strip().lower()
    plano = dados.get('plano', '').strip().lower()

    if not email or not plano:
        return jsonify({"erro": "email e plano são obrigatórios"}), 400

    db = get_db()

    if evento in ['payment_approved', 'assinatura_confirmada', 'checkout_aprovado']:
        db.cursor().execute(
            "UPDATE usuarios SET plano_assinatura = ?, ativo = 1 WHERE email = ? AND tipo = 'personal'",
            (plano, email)
        )
        db.commit()
        current_app.logger.info(f"Plano {plano} ativado para {email} via webhook")
        return jsonify({"status": "ok", "mensagem": f"Plano {plano} ativado para {email}"}), 200

    elif evento in ['payment_cancelled', 'assinatura_cancelada', 'chargeback']:
        db.cursor().execute(
            "UPDATE usuarios SET plano_assinatura = 'start', ativo = 1 WHERE email = ? AND tipo = 'personal'",
            (email,)
        )
        db.commit()
        current_app.logger.info(f"Plano revertido para start para {email} via webhook (evento: {evento})")
        return jsonify({"status": "ok", "mensagem": f"Plano revertido para start"}), 200

    return jsonify({"status": "ignorado", "evento": evento}), 200


@webhook_bp.route('/webhook/testar', methods=['GET'])
def testar_webhook():
    return jsonify({
        "status": "ativo",
        "mensagem": "Endpoint de webhook de pagamento operacional.",
        "instrucoes": "Configure sua plataforma de pagamento para enviar POST para /pagar/webhook com headers X-Webhook-Signature e body JSON contendo evento, email e plano."
    }), 200
