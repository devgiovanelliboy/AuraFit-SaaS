import sys
import os
from dotenv import load_dotenv

path = '/home/SEU_USUARIO_PYTHONANYWHERE/AuraFit-SaaS-main'
if path not in sys.path:
    sys.path.append(path)

load_dotenv(os.path.join(path, '.env'))

from app import app as application
