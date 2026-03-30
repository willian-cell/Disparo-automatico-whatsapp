import json
from datetime import datetime, timedelta

def hoje_eh_dia_ronda(dias_ativos, data_atual):
    dados = json.loads(dias_ativos)
    if isinstance(dados, dict):
        tipo = dados.get("tipo", "semanal")
        if tipo in ("escala_12x36", "escala_6x1", "escala_5x2"):
            data_base_str = dados.get("data_base", "")
            if data_base_str:
                try:
                    fmt = "%d/%m/%Y" if "/" in data_base_str else "%Y-%m-%d"
                    data_base = datetime.strptime(data_base_str, fmt).date()
                except ValueError:
                    data_base = datetime.strptime(data_base_str, "%d/%m/%Y").date()
                
                diff = (data_atual.date() - data_base).days
                
                if tipo == "escala_12x36":
                    return diff % 2 == 0
                elif tipo == "escala_6x1":
                    return (diff % 7) <= 5
                elif tipo == "escala_5x2":
                    return (diff % 7) <= 4
    return False

# Base: 25/03/2026. Em 6x1, folga no dia 31/03.
dias_ativos = '{"tipo": "escala_6x1", "data_base": "25/03/2026"}'
print("Teste 6x1 (Base 25/03):")
for i in range(8):
    dt = datetime(2026, 3, 25) + timedelta(days=i)
    res = hoje_eh_dia_ronda(dias_ativos, dt)
    print(f"{dt.strftime('%d/%m/%Y')} -> Trabalha? {res}")

dias_ativos_5x2 = '{"tipo": "escala_5x2", "data_base": "25/03/2026"}'
print("\nTeste 5x2 (Base 25/03):")
for i in range(8):
    dt = datetime(2026, 3, 25) + timedelta(days=i)
    res = hoje_eh_dia_ronda(dias_ativos_5x2, dt)
    print(f"{dt.strftime('%d/%m/%Y')} -> Trabalha? {res}")
