import sqlite3
db = sqlite3.connect('usuarios.db')
cur = db.cursor()

cur.execute("SELECT email, nome, tipo FROM usuarios WHERE tipo = 'personal'")
print('Personais cadastrados:')
for r in cur.fetchall():
    print(f'  {r[0]} - {r[1]}')

cur.execute("SELECT email, personal_vinculado FROM usuarios WHERE email = 'pedro@gmail.com'")
r = cur.fetchone()
print(f'\nPedro: email={r[0]}, personal_vinculado="{r[1]}"')
print(f'Length of personal_vinculado: {len(r[1])}')
print(f'Expected: lukas.atademos@gmail.com ({len("lukas.atademos@gmail.com")} chars)')
print(f'Match: {r[1] == "lukas.atademos@gmail.com"}')

db.close()
