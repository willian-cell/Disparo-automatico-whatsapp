# -*- coding: utf-8 -*-
"""
Sistema de Disparo WhatsApp — Estilo JOTA v3.0
UI modernizada com sidebar, cards e detecção automática de respostas
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
from typing import Any, Dict
import sqlite3
import threading
import time
import random
import webbrowser
from datetime import datetime, timedelta
import urllib.parse
import os
import json

try:
    import requests as _requests
    REQUESTS_OK = True
except ImportError:
    REQUESTS_OK = False
    print("[AVISO] requests nao instalado. pip install requests")

try:
    from twilio.rest import Client as _TwilioClient
    TWILIO_OK = True
except ImportError:
    TWILIO_OK = False
    print("[AVISO] twilio nao instalado. pip install twilio")

import subprocess as _subprocess

# ─── PALETA MODERNA v4 — inspirada em dashboards premium ──────
BG_MAIN    = "#0d1117"   # fundo principal: preto-azul
BG_SIDEBAR = "#0d1117"   # sidebar mesma cor (linha separa)
BG_CARD    = "#161b22"   # cards: azul chumbo
BG_CARD2   = "#1c2333"   # card secundario / hover / zebra
BG_NAV_ACT = "#1c2333"   # nav item ativo
BG_INPUT   = "#21262d"   # inputs
BORDER     = "#30363d"   # bordas sutis
BORDER2    = "#21262d"   # borda interna
FG_WHITE   = "#e6edf3"   # texto principal
FG_GRAY    = "#8b949e"   # texto secundario
FG_DIM     = "#484f58"   # texto apagado / labels CAPS
C_GREEN    = "#3fb950"   # verde GitHub
C_AMBER    = "#d29922"   # amarelo aviso
C_RED      = "#f85149"   # vermelho
C_BLUE     = "#58a6ff"   # azul principal (links, accent)
C_BLUE2    = "#388bfd"   # azul secundario
C_PURPLE   = "#bc8cff"   # roxo suave
C_TEAL     = "#39d353"   # teal
C_ORANGE   = "#f97316"   # laranja
ACCENT     = "#58a6ff"   # accent global = azul
SIDEBAR_W  = 220

# ─── SISTEMA DE INSTÂNCIAS ────────────────────────────────────────────────────
import sys as _sys

# Resolve o diretório base corretamente tanto como .py quanto como .exe (PyInstaller)
if getattr(_sys, "frozen", False):
    # Executando como .exe gerado pelo PyInstaller (onedir mode)
    _BASE_DIR = os.path.dirname(_sys.executable)
else:
    _BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_INSTANCES_FILE = os.path.join(_BASE_DIR, "instances.json")

_INSTANCIA_PADRAO = {
    "id": 0,
    "nome": "Principal",
    "porta": 3000,
    "db_path": "sistema_envio.db",
    "session_dir": ".wwebjs_auth",
    "log_path": "wa-server.log",
    "numero": None
}

# Instância atualmente ativa no painel
_instancia_ativa: dict = dict(_INSTANCIA_PADRAO)

# Processos Node.js em execução: {inst_id: subprocess}
_wa_processos: dict = {}

# Motores de agendamento por instância: {inst_id: bool}
_motores_ativos: set = set()


# ─── BANCO RAIZ (guarda tabela de instâncias) ─────────────────────────────
_MAIN_DB = os.path.join(_BASE_DIR, "sistema_envio.db")

def conectar_raiz() -> sqlite3.Connection:
    """Conecta sempre ao banco principal (instância 0 / raiz)."""
    return sqlite3.connect(_MAIN_DB)


def _criar_tabela_instancias():
    """Cria/migra a tabela instancias no banco raiz."""
    conn = conectar_raiz()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS instancias (
            id           INTEGER PRIMARY KEY,
            nome         TEXT    NOT NULL DEFAULT 'Principal',
            porta        INTEGER NOT NULL DEFAULT 3000,
            db_path      TEXT    NOT NULL DEFAULT 'sistema_envio.db',
            session_dir  TEXT    NOT NULL DEFAULT '.wwebjs_auth',
            log_path     TEXT    NOT NULL DEFAULT 'wa-server.log',
            numero       TEXT
        )
    """)
    # Garante que a instância 0 (Principal) sempre existe
    c.execute("SELECT COUNT(*) FROM instancias WHERE id=0")
    if c.fetchone()[0] == 0:
        c.execute("""
            INSERT INTO instancias (id, nome, porta, db_path, session_dir, log_path, numero)
            VALUES (0, 'Principal', 3000, 'sistema_envio.db', '.wwebjs_auth', 'wa-server.log', NULL)
        """)
    conn.commit()
    conn.close()

    # Migração única: importa instances.json se ainda existir
    if os.path.exists(_INSTANCES_FILE):
        try:
            with open(_INSTANCES_FILE, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if dados:
                conn2 = conectar_raiz(); c2 = conn2.cursor()
                for inst in dados:
                    c2.execute("""
                        INSERT OR REPLACE INTO instancias
                            (id, nome, porta, db_path, session_dir, log_path, numero)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        inst.get("id", 0),
                        inst.get("nome", "Principal"),
                        inst.get("porta", 3000),
                        inst.get("db_path", "sistema_envio.db"),
                        inst.get("session_dir", ".wwebjs_auth"),
                        inst.get("log_path", "wa-server.log"),
                        inst.get("numero")
                    ))
                conn2.commit(); conn2.close()
            os.rename(_INSTANCES_FILE,
                      _INSTANCES_FILE + ".migrated")
            print("[INST] instances.json migrado para o banco de dados.")
        except Exception as e:
            print(f"[INST] Aviso na migração de instances.json: {e}")


def _carregar_instancias() -> list:
    """Carrega a lista de instâncias do banco de dados raiz."""
    _criar_tabela_instancias()
    try:
        conn = conectar_raiz()
        c = conn.cursor()
        c.execute("SELECT id, nome, porta, db_path, session_dir, log_path, numero"
                  " FROM instancias ORDER BY id")
        rows = c.fetchall()
        conn.close()
        return [
            {"id": r[0], "nome": r[1], "porta": r[2], "db_path": r[3],
             "session_dir": r[4], "log_path": r[5], "numero": r[6]}
            for r in rows
        ] or [dict(_INSTANCIA_PADRAO)]
    except Exception as e:
        print(f"[INST] Erro ao carregar instâncias do DB: {e}")
        return [dict(_INSTANCIA_PADRAO)]


def _salvar_instancias(instancias: list):
    """Persiste a lista de instâncias no banco de dados raiz."""
    try:
        conn = conectar_raiz(); c = conn.cursor()
        for inst in instancias:
            c.execute("""
                INSERT OR REPLACE INTO instancias
                    (id, nome, porta, db_path, session_dir, log_path, numero)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                inst.get("id", 0),
                inst.get("nome", "Principal"),
                inst.get("porta", 3000),
                inst.get("db_path", "sistema_envio.db"),
                inst.get("session_dir", ".wwebjs_auth"),
                inst.get("log_path", "wa-server.log"),
                inst.get("numero")
            ))
        conn.commit(); conn.close()
    except Exception as e:
        print(f"[INST] Erro ao salvar instâncias no DB: {e}")


def _excluir_instancia_db(inst_id: int):
    """Remove uma instância do banco de dados raiz."""
    try:
        conn = conectar_raiz(); c = conn.cursor()
        c.execute("DELETE FROM instancias WHERE id=?", (inst_id,))
        conn.commit(); conn.close()
    except Exception as e:
        print(f"[INST] Erro ao excluir instância do DB: {e}")



def _get_inst_path(inst: dict, path_rel: str) -> str:
    """Retorna o caminho absoluto de um arquivo relativo à base do projeto."""
    return os.path.join(_BASE_DIR, path_rel)


def _ativar_instancia_global(inst: dict):
    """Ativa uma instância globalmente (altera DB e porta WA)."""
    global _instancia_ativa
    _instancia_ativa = dict(inst)
    print(f"[INST] Instância ativa: #{inst['id']} — {inst['nome']} (porta {inst['porta']})")
    # Cria diretório de dados se necessário
    db_path_abs = _get_inst_path(inst, inst["db_path"])
    db_dir = os.path.dirname(db_path_abs)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    criar_tabelas()  # garante tabelas no banco da nova instância


DB = "sistema_envio.db"  # mantido por compatibilidade
DIAS_SEMANA = ["Todos os dias","Segunda","Terça","Quarta","Quinta","Sexta","Sábado","Domingo"]
DIAS_MAP = {"Segunda":0,"Terça":1,"Quarta":2,"Quinta":3,"Sexta":4,"Sábado":5,"Domingo":6}

# ─── ESTADO GLOBAL ────────────────────────────────────────────────
# estado_funcionarios: {func_id: {"status": str, "nome": str, "numero": str, "resposta_texto"?: str}}
# _ciclos_cancelados: set de func_ids cujos ciclos foram cancelados pelo usuario
# _motores_pausados: set de inst_ids cujo motor esta pausado pelo usuario
estado_funcionarios: Dict[int, Any] = {}
_ciclos_cancelados: set = set()
_motores_pausados: set = set()

# _app_ref_global: referencia ao app Tkinter para notificar o painel
# atualizado quando o app e criado
_app_ref_global: Any = None

# ─── CONFIGURAÇÃO TWILIO ─────────────────────────────────────────────────────
# Preencha via UI (Config WhatsApp → Ligação Real) ou diretamente aqui.
_TWILIO_CFG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "twilio_config.json")

def _carregar_twilio_cfg() -> dict:
    """Carrega credenciais Twilio do arquivo de config."""
    try:
        if os.path.exists(_TWILIO_CFG_FILE):
            with open(_TWILIO_CFG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {"account_sid": "", "auth_token": "", "from_number": "", "ring_timeout": 20}

def _salvar_twilio_cfg(cfg: dict):
    """Persiste credenciais Twilio no arquivo de config."""
    try:
        with open(_TWILIO_CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"[TWILIO] Erro ao salvar config: {e}")

def twilio_configurado() -> bool:
    """True se as credenciais Twilio estao preenchidas."""
    cfg = _carregar_twilio_cfg()
    has_main = bool(cfg.get("account_sid") and cfg.get("auth_token"))
    has_api = bool(cfg.get("account_sid") and cfg.get("api_key") and cfg.get("api_secret"))
    return bool(TWILIO_OK and cfg.get("from_number") and (has_main or has_api))

def ligar_real(numero: str, nome_func: str = "", func_id=None) -> str:
    """
    Faz uma ligacao telefonica real via Twilio.
    - Toca por até 3 toques (~15s). Se atendida, desliga imediatamente.
    - Retorna: "atendeu" | "nao_atendeu" | "erro"
    """
    cfg = _carregar_twilio_cfg()
    if not TWILIO_OK:
        print("[TWILIO] Biblioteca twilio nao instalada. pip install twilio")
        return "erro"
    has_main = bool(cfg.get("account_sid") and cfg.get("auth_token"))
    has_api = bool(cfg.get("account_sid") and cfg.get("api_key") and cfg.get("api_secret"))
    if not (cfg.get("from_number") and (has_main or has_api)):
        print("[TWILIO] Credenciais incompletas. Configure no arquivo twilio_config.json.")
        return "erro"

    num_destino = formatar_numero(numero)
    num_e164 = "+" + num_destino
    # 3 toques ≈ 15 segundos. ring_timeout do config é usado como fallback máximo.
    ring_timeout = int(cfg.get("ring_timeout", 20))
    TRES_TOQUES_SEG = 25  # ~5-6 toques de telefone (mais longo conforme pedido)

    try:
        if cfg.get("api_key") and cfg.get("api_secret"):
            tw = _TwilioClient(username=cfg["api_key"], password=cfg["api_secret"], account_sid=cfg["account_sid"])
        else:
            tw = _TwilioClient(cfg["account_sid"], cfg["auth_token"])
        # TwiML: pausa curta — se atendida, apenas silêncio e depois encerra
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Pause length="2"/>
</Response>"""
        call = tw.calls.create(
            to=num_e164,
            from_=cfg["from_number"],
            twiml=twiml,
            timeout=TRES_TOQUES_SEG
        )
        sid = call.sid
        print(f"[TWILIO] Ligacao iniciada → {nome_func or num_e164} | SID: {sid}")

        # ── Polling de status ────────────────────────────────────────────
        inicio = time.time()
        max_espera = TRES_TOQUES_SEG + 10  # tolerância após 3 toques
        resultado = "nao_atendeu"

        while time.time() - inicio < max_espera:
            time.sleep(2)
            try:
                call_info = tw.calls(sid).fetch()
                status = call_info.status  # queued|ringing|in-progress|no-answer|completed|canceled|failed
                print(f"[TWILIO] Status da ligacao ({nome_func}): {status}")

                if status == "in-progress":
                    # Atendida! Derruba a chamada imediatamente
                    tw.calls(sid).update(status="completed")
                    print(f"[TWILIO] ✅ {nome_func} ATENDEU — chamada encerrada.")
                    resultado = "atendeu"
                    break

                if status in ("completed", "no-answer", "canceled", "failed", "busy"):
                    # Encerrou sem ser atendida (ou falhou)
                    if status == "no-answer":
                        resultado = "nao_atendeu"
                    elif status in ("failed", "busy", "canceled"):
                        resultado = "erro"
                    else:
                        resultado = "nao_atendeu"
                    print(f"[TWILIO] Chamada encerrada com status: {status}")
                    break
            except Exception as e_poll:
                print(f"[TWILIO] Erro ao consultar status: {e_poll}")
                break

        return resultado

    except Exception as e:
        print(f"[TWILIO] Erro ao ligar para {nome_func or num_e164}: {e}")
        return "erro"


# ─── BANCO DE DADOS ────────────────────────────────────────────
def conectar():
    """Conecta ao banco da instância ativa."""
    db_rel = _instancia_ativa.get("db_path", DB)
    db_abs = _get_inst_path(_instancia_ativa, db_rel)
    return sqlite3.connect(db_abs)

def criar_tabelas():
    conn = conectar(); c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS funcionarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL, numero TEXT NOT NULL,
        dia_ronda TEXT DEFAULT 'Todos os dias',
        horario_ronda TEXT DEFAULT '08:00',
        pontos INTEGER DEFAULT 30, ativo INTEGER DEFAULT 1)""")
    c.execute("""CREATE TABLE IF NOT EXISTS mensagens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        texto TEXT NOT NULL, tipo TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS disparos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        funcionario_id INTEGER, data_hora TEXT,
        status TEXT DEFAULT 'aguardando',
        mensagem_enviada TEXT, etapa INTEGER DEFAULT 1)""")
    c.execute("""CREATE TABLE IF NOT EXISTS respostas (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        data_hora  TEXT NOT NULL,
        numero     TEXT NOT NULL DEFAULT '',
        nome       TEXT NOT NULL DEFAULT '',
        texto      TEXT NOT NULL,
        instancia  TEXT NOT NULL DEFAULT 'Principal'
    )""")

    # Migrações seguras
    for tbl, col, defn in [
        ("funcionarios","dia_ronda","TEXT DEFAULT 'Todos os dias'"),
        ("funcionarios","horario_ronda","TEXT DEFAULT '08:00'"),
        ("funcionarios","pontos","INTEGER DEFAULT 30"),
        ("funcionarios","ativo","INTEGER DEFAULT 1"),
        ("funcionarios","hora_msg2","TEXT DEFAULT ''"),
        ("funcionarios","hora_msg3","TEXT DEFAULT ''"),
        ("funcionarios","hora_ligacao","TEXT DEFAULT ''"),
        ("funcionarios","dias_ativos","TEXT DEFAULT ''"),
        ("mensagens","tipo","TEXT NOT NULL DEFAULT 'inicial'"),
        ("disparos","etapa","INTEGER DEFAULT 1"),
        ("disparos","resposta","TEXT DEFAULT ''"),
    ]:
        c.execute(f"PRAGMA table_info({tbl})")
        cols = [r[1] for r in c.fetchall()]
        if col not in cols:
            c.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {defn}")

    # Mensagens padrão
    defaults = {
        "inicial": [
            "Olá {nome}! Tudo bem? Só passando pra confirmar que você está no posto. 👍",
            "Oi {nome}, bom dia! Pode me dar um retorno quando puder? ✅",
        ],
        "segundo_aviso": [
            "⚠️ {nome}, ainda não recebi seu retorno. Está tudo bem?",
            "⚠️ {nome}, preciso de uma confirmação. Consegue responder?",
        ],
        "ultimo_aviso": [
            "🚨 {nome}, ÚLTIMO AVISO! Preciso saber se está tudo bem. Responda agora!",
            "🚨 {nome}, não consigo sua confirmação. Algo aconteceu? Me responda urgente!",
        ],
    }
    for tipo, msgs in defaults.items():
        c.execute("SELECT COUNT(*) FROM mensagens WHERE tipo=?", (tipo,))
        if c.fetchone()[0] == 0:
            for m in msgs:
                c.execute("INSERT INTO mensagens (texto,tipo) VALUES (?,?)", (m, tipo))
    conn.commit(); conn.close()

def get_funcionarios():
    conn = conectar(); c = conn.cursor()
    c.execute("""SELECT id,nome,numero,dia_ronda,horario_ronda,pontos,ativo,
               hora_msg2,hora_msg3,hora_ligacao,dias_ativos
               FROM funcionarios ORDER BY pontos DESC""")
    rows = c.fetchall(); conn.close(); return rows

def get_mensagens_por_tipo(tipo):
    conn = conectar(); c = conn.cursor()
    c.execute("SELECT id,texto FROM mensagens WHERE tipo=?", (tipo,))
    rows = c.fetchall(); conn.close(); return rows

def get_all_mensagens():
    conn = conectar(); c = conn.cursor()
    c.execute("SELECT id,texto,tipo FROM mensagens ORDER BY tipo")
    rows = c.fetchall(); conn.close(); return rows

_LIMITE_RESPOSTAS = 1000

def salvar_resposta(numero: str, nome: str, texto: str):
    """Salva uma resposta recebida no banco e mantém no máximo 1000 registros."""
    try:
        inst_nome = _instancia_ativa.get("nome", "Principal")
        data_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = conectar(); c = conn.cursor()
        c.execute("""INSERT INTO respostas (data_hora, numero, nome, texto, instancia)
                     VALUES (?, ?, ?, ?, ?)""",
                  (data_hora, numero, nome, texto, inst_nome))
        # Trim: mantém apenas os 1000 mais recentes
        c.execute("""DELETE FROM respostas WHERE id NOT IN (
                        SELECT id FROM respostas ORDER BY id DESC LIMIT ?
                     )""", (_LIMITE_RESPOSTAS,))
        conn.commit(); conn.close()
    except Exception as e:
        print(f"[RESP] Erro ao salvar resposta: {e}")

def get_respostas(limite: int = _LIMITE_RESPOSTAS):
    """Retorna as respostas recebidas mais recentes desta instância."""
    try:
        conn = conectar(); c = conn.cursor()
        c.execute("""SELECT data_hora, nome, numero, texto, instancia
                     FROM respostas ORDER BY id DESC LIMIT ?""", (limite,))
        rows = c.fetchall(); conn.close(); return rows
    except Exception:
        return []


def salvar_funcionario(nome, numero, dia, horario, func_id=None,
                       hora_msg2='', hora_msg3='', hora_ligacao='', dias_ativos=''):
    conn = conectar(); c = conn.cursor()
    if func_id:
        c.execute("""UPDATE funcionarios SET nome=?,numero=?,dia_ronda=?,horario_ronda=?,
                   hora_msg2=?,hora_msg3=?,hora_ligacao=?,dias_ativos=? WHERE id=?""",
                  (nome, numero, dia, horario, hora_msg2, hora_msg3, hora_ligacao, dias_ativos, func_id))
    else:
        c.execute("""INSERT INTO funcionarios
                   (nome,numero,dia_ronda,horario_ronda,hora_msg2,hora_msg3,hora_ligacao,dias_ativos)
                   VALUES (?,?,?,?,?,?,?,?)""",
                  (nome, numero, dia, horario, hora_msg2, hora_msg3, hora_ligacao, dias_ativos))
    conn.commit(); conn.close()

def excluir_funcionario(func_id):
    conn = conectar(); c = conn.cursor()
    c.execute("DELETE FROM funcionarios WHERE id=?", (func_id,)); conn.commit(); conn.close()

def salvar_mensagem(texto, tipo, msg_id=None):
    conn = conectar(); c = conn.cursor()
    if msg_id:
        c.execute("UPDATE mensagens SET texto=?,tipo=? WHERE id=?", (texto, tipo, msg_id))
    else:
        c.execute("INSERT INTO mensagens (texto,tipo) VALUES (?,?)", (texto, tipo))
    conn.commit(); conn.close()

def excluir_mensagem(msg_id):
    conn = conectar(); c = conn.cursor()
    c.execute("DELETE FROM mensagens WHERE id=?", (msg_id,)); conn.commit(); conn.close()

def decrementar_pontos(func_id):
    conn = conectar(); c = conn.cursor()
    c.execute("UPDATE funcionarios SET pontos=MAX(0,pontos-1) WHERE id=?", (func_id,))
    conn.commit(); conn.close()

def registrar_disparo(func_id, mensagem, etapa=1):
    conn = conectar(); c = conn.cursor()
    agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("INSERT INTO disparos (funcionario_id,data_hora,status,mensagem_enviada,etapa) VALUES (?,?,?,?,?)",
              (func_id, agora, 'aguardando', mensagem, etapa))
    disp_id = c.lastrowid; conn.commit(); conn.close(); return disp_id

def atualizar_disparo(disp_id, status):
    conn = conectar(); c = conn.cursor()
    c.execute("UPDATE disparos SET status=? WHERE id=?", (status, disp_id)); conn.commit(); conn.close()

def registrar_resposta_disparo(func_id: int, texto_resposta: str):
    """Salva o texto de resposta no disparo mais recente do funcionário."""
    try:
        conn = conectar(); c = conn.cursor()
        c.execute("""
            UPDATE disparos SET resposta=?, status='respondeu'
            WHERE id = (
                SELECT id FROM disparos
                WHERE funcionario_id=?
                ORDER BY data_hora DESC LIMIT 1
            )
        """, (texto_resposta[:500], func_id))
        conn.commit(); conn.close()
    except Exception as e:
        print(f"[RESP] Erro ao registrar resposta no disparo: {e}")

def get_historico():
    conn = conectar(); c = conn.cursor()
    c.execute("""SELECT d.data_hora, f.nome, d.etapa, d.status,
                        d.mensagem_enviada, COALESCE(d.resposta, '')
        FROM disparos d JOIN funcionarios f ON d.funcionario_id=f.id
        ORDER BY d.data_hora DESC LIMIT 200""")
    rows = c.fetchall(); conn.close(); return rows

def restaurar_estado_do_banco():
    """
    Ao reiniciar o sistema, popula estado_funcionarios com o último
    disparo de cada funcionário feito HOJE, evitando painel em branco.
    """
    try:
        hoje = datetime.now().strftime("%Y-%m-%d")
        conn = conectar(); c = conn.cursor()
        # Pega o último disparo de hoje por funcionário
        c.execute("""
            SELECT d.funcionario_id, f.nome, f.numero, d.status
            FROM disparos d
            JOIN funcionarios f ON d.funcionario_id = f.id
            WHERE d.data_hora LIKE ?
            GROUP BY d.funcionario_id
            HAVING MAX(d.data_hora)
        """, (f"{hoje}%",))
        rows = c.fetchall(); conn.close()

        # Mapeia status do banco para status do estado_funcionarios
        STATUS_MAP = {
            "aguardando":          "aguardando_1",
            "aguardando_1":        "aguardando_1",
            "sem_resposta_etapa1": "aguardando_2",
            "aguardando_2":        "aguardando_2",
            "sem_resposta_etapa2": "ultimo_aviso",
            "ultimo_aviso":        "ultimo_aviso",
            "sem_resposta_etapa3": "ligando",
            "ligando":             "ligando",
            "respondeu":           "respondeu",
            "nao_respondeu":       "nao_respondeu",
            "nao_atendeu":         "nao_respondeu",
        }
        for fid, nome, numero, status_db in rows:
            status_ui = STATUS_MAP.get(status_db, "aguardando_1")
            estado_funcionarios[fid] = {
                "status": status_ui,
                "nome": nome,
                "numero": numero,
            }
        if rows:
            print(f"[RESTART] Estado restaurado para {len(rows)} funcionário(s) com base nos disparos de hoje")
    except Exception as e:
        print(f"[RESTART] Erro ao restaurar estado: {e}")

# ─── CLIENTE WhatsApp Web (wa-server.js local) ────────────────

# ─── TURNO NOTURNO ─────────────────────────────────────────────────────────────
# Set de inst_ids com turno noturno ativo
_turno_noturno_ativo: set = set()

# {inst_id: {func_id: datetime}}  — hora sorteada de disparo para cada funcionário
_turno_escalas: dict = {}

# {inst_id: set(func_id)}  — funcionários já disparados no turno atual
_turno_disparados: dict = {}

# {inst_id: str}  — dia (YYYY-MM-DD) em que as escalas foram geradas
_turno_data_geracao: dict = {}

# {inst_id: (str_inicio, str_fim)}  — janela editável pelo usuario (padrão 20:00/07:00)
_turno_janela: dict = {}


WA_TIMEOUT = 10   # segundos
_wa_process = None  # subprocess do wa-server.js (instância principal, retrocompatibilidade)


def _wa_url() -> str:
    """Retorna a URL base do wa-server da instância ativa."""
    porta = _instancia_ativa.get("porta", 3000)
    return f"http://127.0.0.1:{porta}"


def _wa_get(endpoint, params=None, porta=None):
    """GET request ao wa-server.js. Retorna dict/list ou None se falhar."""
    base = f"http://127.0.0.1:{porta}" if porta else _wa_url()
    try:
        r = _requests.get(f"{base}{endpoint}", params=params, timeout=WA_TIMEOUT)
        return r.json() if r.ok else None
    except Exception as e:
        print(f"[WA] GET {endpoint} falhou: {e}")
        return None


def _wa_post(endpoint, data=None, porta=None):
    """POST request ao wa-server.js. Retorna dict ou None se falhar."""
    base = f"http://127.0.0.1:{porta}" if porta else _wa_url()
    try:
        r = _requests.post(f"{base}{endpoint}", json=data or {}, timeout=WA_TIMEOUT)
        return r.json() if r.ok else None
    except Exception as e:
        print(f"[WA] POST {endpoint} falhou: {e}")
        return None


def wa_status():
    """Retorna dict com estado, numero conectado e qr_base64 (se pendente)."""
    return _wa_get("/status") or {"estado": "desconectado", "numero": None, "qr_pendente": False}


def wa_conectado():
    """True se o wa-server esta conectado e pronto para enviar."""
    return wa_status().get("estado") == "conectado"


def formatar_numero(numero):
    n = numero.replace("+","").replace(" ","").replace("-","").replace("(","").replace(")","")
    if not n.startswith("55"):
        n = "55" + n
    return n


def wa_buscar_contato(nome):
    """
    Busca um contato pelo nome no WhatsApp.
    Retorna dict { encontrado, nome, numero } ou None se WA offline.
    """
    return _wa_get("/search-contact", params={"nome": nome})


def wa_enviar(numero, mensagem, func_id=None, nome_func=None, etapa=1):
    """Envia mensagem WhatsApp via wa-server.js. Retorna True se OK."""
    num  = formatar_numero(numero)
    payload = {
        "numero":   num,
        "mensagem": mensagem,
        "func_id":  func_id,
        "nome":     nome_func or "",
        "etapa":    etapa
    }
    resp = _wa_post("/send", payload)
    if resp and resp.get("ok"):
        print(f"[WA] → Etapa {etapa} enviada → {nome_func or num}")
        return True
    print(f"[WA] Falha ao enviar → {nome_func or num}: {resp}")
    return False


def wa_ligar(numero, func_id=None, nome_func=None):
    """Envia aviso de ligacao via wa-server.js. Retorna True se OK."""
    num  = formatar_numero(numero)
    resp = _wa_post("/call", {"numero": num, "func_id": func_id, "nome": nome_func or ""})
    if resp and resp.get("ok"):
        print(f"[WA] → Aviso ligacao enviado → {nome_func or num}")
        return True
    print(f"[WA] Falha ao ligar → {nome_func or num}: {resp}")
    return False


def wa_checar_resposta(numero, nome=None, from_ts=None):
    """
    Verifica se houve resposta do numero via /check-response (nao drena fila).
    O endpoint ultimasRespostas e persistente — nao sofre race condition.
    from_ts: ISO string do momento do disparo; ignora respostas anteriores.
    Retorna True se encontrou resposta nova; False caso contrario.
    """
    num_limpo = formatar_numero(numero)  # ex: "5561995898432"
    params = {"numero": num_limpo}
    if from_ts:
        params["from_ts"] = from_ts
    resp = _wa_get("/check-response", params=params)
    if resp and resp.get("respondeu"):
        nc = resp.get("nome_contato") or num_limpo
        tx = resp.get("texto", "")
        print(f"[WA] ✓ Resposta confirmada de {nc}: {tx}")
        # Limpa a entrada apos confirmar (nao processar de novo)
        try:
            _requests.delete(f"{_wa_url()}/clear-response",
                             params={"numero": num_limpo}, timeout=5)
        except Exception:
            pass
        return True
    return False




def wa_desconectar():
    """Desconecta sessao atual (para trocar o numero de envio)."""
    return _wa_post("/disconnect")


def iniciar_wa_server(porta=3000, session_dir=None, log_path=None):
    """
    Inicia o wa-server.js como subprocesso em background para uma instância.
    porta: porta HTTP onde o servidor vai escutar
    session_dir: diretório de sessão whatsapp-web.js (padrão: .wwebjs_auth)
    log_path: arquivo de log (padrão: wa-server.log)
    """
    import re as _re
    base_dir    = _BASE_DIR
    server_path = os.path.join(base_dir, "wa-server.js")

    if session_dir is None:
        session_dir = os.path.join(base_dir, ".wwebjs_auth")
    else:
        session_dir = os.path.join(base_dir, session_dir)

    if log_path is None:
        log_path = os.path.join(base_dir, "wa-server.log")
    else:
        log_path = os.path.join(base_dir, log_path)

    # Garante que o diretório de sessão existe
    os.makedirs(session_dir, exist_ok=True)
    log_dir = os.path.dirname(log_path)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)

    # Verifica se já há servidor rodando nessa porta
    try:
        test = _requests.get(f"http://127.0.0.1:{porta}/status", timeout=3)
        if test.ok:
            print(f"[WA:{porta}] Servidor já rodando — reutilizando.")
            return None
    except Exception:
        pass

    if not os.path.exists(server_path):
        print("[WA] ERRO: wa-server.js não encontrado em:", server_path)
        return None

    # ── Detecta Node.js: bundled primeiro, depois PATH do sistema ──
    # O instalador coloca node.exe em <app_dir>/node/node.exe
    _node_bundled = os.path.join(base_dir, "node", "node.exe")
    _node_cmd = _node_bundled if os.path.exists(_node_bundled) else "node"

    try:
        r = _subprocess.run([_node_cmd, "--version"],
                            capture_output=True, text=True, timeout=5)
        origem = "bundled" if os.path.exists(_node_bundled) else "sistema"
        print(f"[WA] Node.js ({origem}): {r.stdout.strip()}")
    except FileNotFoundError:
        print("[WA] ERRO: 'node' não encontrado. Instale em https://nodejs.org/")
        return None
    except Exception as e:
        print(f"[WA] Aviso ao verificar node: {e}")

    print(f"[WA:{porta}] Iniciando wa-server.js | session={session_dir} | log={log_path}")

    log_file = open(log_path, "w", encoding="utf-8", buffering=1)

    env = os.environ.copy()
    env["PORT"] = str(porta)
    env["SESSION_DIR"] = session_dir

    proc = _subprocess.Popen(
        ["node", server_path],
        cwd=base_dir,
        stdout=log_file,
        stderr=log_file,
        env=env,
    )

    # Registra o processo no dicionário global
    _wa_processos[porta] = proc

    # Thread que le o log e detecta respostas em tempo real
    # Aceita: [WA] ← Resposta de NOME: "TEXTO"  ou  [WA] Resposta de NOME: "TEXTO"
    _PAD_RESPOSTA = _re.compile(
        r'\[WA\]\s+.*?Resposta de (.+?):\s*["\u201c](.+?)["\u201d]', _re.IGNORECASE
    )
    STATUSES_ATIVOS = {"aguardando_1", "aguardando_2", "ultimo_aviso", "ligando"}

    def _tail_log(proc_ref=proc, log=log_path, porta_ref=porta):
        try:
            with open(log, "r", encoding="utf-8", errors="replace") as f:
                f.seek(0)
                while proc_ref and proc_ref.poll() is None:
                    line = f.readline()
                    if line:
                        txt = line.rstrip()
                        if txt:
                            print(f"[NODE:{porta_ref}] {txt}")
                            m = _PAD_RESPOSTA.search(txt)
                            if m and porta_ref == _instancia_ativa.get("porta", 3000):
                                nome_resp  = m.group(1).strip()
                                texto_resp = m.group(2).strip()
                                for fid, est in list(estado_funcionarios.items()):
                                    if est.get("status") not in STATUSES_ATIVOS:
                                        continue
                                    nome_func = est.get("nome", "")
                                    num_func  = est.get("numero", "")
                                    nome_f_low    = nome_func.lower().strip() if nome_func else ""
                                    nome_r_low    = nome_resp.lower().strip()
                                    _nome_f_1word = nome_f_low.split()[0] if nome_f_low else ""
                                    nome_match = bool(
                                        nome_f_low and (
                                            nome_f_low in nome_r_low or
                                            nome_r_low in nome_f_low or
                                            _nome_f_1word in nome_r_low or
                                            (len(_nome_f_1word) >= 5 and nome_r_low.startswith(_nome_f_1word[:5]))
                                        )
                                    )
                                    num_limpo = "".join(c for c in str(num_func) if c.isdigit())
                                    num_match = bool(num_limpo and (
                                        num_limpo in txt or num_limpo[-8:] in txt
                                    ))
                                    if nome_match or num_match:
                                        estado_funcionarios[fid] = {
                                            "status": "respondeu",
                                            "nome": nome_func,
                                            "numero": num_func,
                                            "resposta_texto": texto_resp
                                        }
                                        # Persiste a resposta no banco (máx 1000)
                                        try:
                                            salvar_resposta(
                                                numero=str(num_func),
                                                nome=nome_func,
                                                texto=texto_resp
                                            )
                                        except Exception:
                                            pass
                                        # Registra resposta no disparo correspondente
                                        try:
                                            registrar_resposta_disparo(fid, texto_resp)
                                        except Exception:
                                            pass
                                        print(f"[RESP-LIVE:{porta_ref}] ✓ {nome_func}: {texto_resp[:80]}")
                                        try:
                                            if _app_ref_global and hasattr(_app_ref_global, "root"):
                                                _app_ref_global.root.after(0, _app_ref_global.atualizar_status_painel)
                                                # Atualiza seção de respostas no historico
                                                if hasattr(_app_ref_global, "_refresh_respostas"):
                                                    _app_ref_global.root.after(200, _app_ref_global._refresh_respostas)
                                        except Exception:
                                            pass
                    else:
                        time.sleep(0.1)
        except Exception:
            pass

    threading.Thread(target=_tail_log, daemon=True).start()

    for _ in range(10):
        time.sleep(0.5)
        if proc.poll() is not None:
            print(f"[WA:{porta}] ERRO: wa-server.js encerrou (codigo {proc.returncode})")
            return None

    print(f"[WA:{porta}] wa-server.js rodando (PID {proc.pid})")
    return proc


def wa_aguardar_conexao(timeout=90, intervalo=4):
    """
    Bloqueia ate o WA conectar ou timeout expirar.
    Retorna True se conectou, False se timeout.
    """
    print(f"[WA] Aguardando conexao (max {timeout}s)...")
    inicio = time.time()
    while time.time() - inicio < timeout:
        s = wa_status()
        estado = s.get("estado", "desconectado")
        if estado == "conectado":
            print(f"[WA] Conectado! Numero: {s.get('numero')}")
            return True
        if estado == "qr_pendente":
            print("[WA] QR disponivel — escaneie no terminal ou na aba Config WhatsApp")
        time.sleep(intervalo)
    print("[WA] Timeout aguardando conexao.")
    return False


def monitor_respostas_wa(app_ref):
    """
    Loop global daemon. A cada 10s verifica o estado dos funcionarios.
    IMPORTANTE: este monitor NAO chama wa_checar_resposta() pois isso apagaria
    a resposta do servidor antes que o ciclo_disparo possa vê-la.
    A deteccao de respostas e feita exclusivamente pelo _tail_log (tempo real)
    que ja atualiza estado_funcionarios diretamente.
    Este monitor apenas sincroniza o painel com o estado atual e loga.
    """
    INTERVALO       = 10
    STATUSES_ATIVOS = {"aguardando_1", "aguardando_2", "ultimo_aviso", "ligando"}
    print("[MONITOR WA] Iniciado — ciclo de 10s (modo sync-painel)")

    while True:
        time.sleep(INTERVALO)
        em_andamento = {
            fid: est
            for fid, est in estado_funcionarios.items()
            if est.get("status") in STATUSES_ATIVOS
        }
        if not em_andamento:
            continue
        # Apenas loga — nao faz polling do WA (evita apagar resposta)
        nomes_ativos = ", ".join(est.get("nome","?") for est in em_andamento.values())
        print(f"[MONITOR WA] {len(em_andamento)} em andamento: {nomes_ativos}")
        # Atualiza painel (pode ter mudado via _tail_log)
        if app_ref:
            try:
                app_ref.root.after(0, app_ref.atualizar_status_painel)
            except:
                pass




def msg_aleatorio(tipo, nome):
    msgs = get_mensagens_por_tipo(tipo)
    primeiro_nome = nome.split()[0]  # Usa apenas o primeiro nome na conversa
    if not msgs:
        return f"[{tipo.upper()}] Olá {primeiro_nome}, tudo bem?"
    _, texto = random.choice(msgs)
    # Substitui {nome} e variantes com typos comuns para maior robustez
    for variante in ("{nome}", "{nome)", "{nome]", "(nome}"):
        texto = texto.replace(variante, primeiro_nome)
    return texto


import json as _json

# Siglas dos dias (ordem igual a weekday())
_SIGLAS_DIAS = ["Seg","Ter","Qua","Qui","Sex","Sab","Dom"]

def hoje_eh_dia_ronda(dia_ronda, dias_ativos='', base_date=None):
    """Verifica se hoje e dia de disparo para este funcionario."""
    hoje_dt = base_date if base_date else datetime.now()
    hoje_data = hoje_dt.date()
    # Prioridade: dias_ativos (JSON) sobrepos dia_ronda (legado)
    if dias_ativos:
        try:
            dados = _json.loads(dias_ativos)
            if isinstance(dados, dict):
                tipo = dados.get("tipo", "semanal")
                if tipo == "semanal":
                    lista = dados.get("dias", [])
                    if lista:
                        hoje_sigla = _SIGLAS_DIAS[hoje_dt.weekday()]
                        return hoje_sigla in lista
                    return False
                elif tipo in ("escala_12x36", "escala_6x1", "escala_5x2"):
                    data_base_str = dados.get("data_base", "")
                    if data_base_str:
                        try:
                            # Tenta DD/MM/YYYY (novo padrão BR) ou YYYY-MM-DD
                            fmt = "%d/%m/%Y" if "/" in data_base_str else "%Y-%m-%d"
                            data_base_escala = datetime.strptime(data_base_str, fmt).date()
                        except ValueError:
                            data_base_escala = datetime.strptime(data_base_str, "%d/%m/%Y").date()
                        diff = (hoje_data - data_base_escala).days
                        
                        if tipo == "escala_12x36":
                            return diff % 2 == 0
                        elif tipo == "escala_6x1":
                            return (diff % 7) <= 5  # Trabalha do 0 ao 5, folga no 6
                        elif tipo == "escala_5x2":
                            return (diff % 7) <= 4  # Trabalha do 0 ao 4, folga no 5 e 6
                    return False
            elif isinstance(dados, list):
                if dados:  # lista nao vazia define os dias
                    hoje_sigla = _SIGLAS_DIAS[hoje_dt.weekday()]
                    return hoje_sigla in dados
                return False
        except Exception as e:
            print(f"[DIAS] Erro ao processar dias_ativos: {e}")
    # Fallback legado
    if dia_ronda == "Todos os dias" or not dia_ronda:
        return True
    return DIAS_MAP.get(dia_ronda, -1) == hoje_dt.weekday()

def _esperar_ate_horario(hora_str, respondeu_fn=None, intervalo=5, fallback_seg=1500):
    """
    Bloqueia ate o HH:MM chegue (no mesmo dia). Sai cedo se respondeu.
    Se o horario ja passou, usa fallback_seg como espera padrao (evita
    envio imediato das etapas seguintes).
    """
    if not hora_str or ':' not in hora_str:
        return
    try:
        h, m = hora_str.strip().split(':')
        agora = datetime.now()
        alvo = agora.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
        
        # Ajuste para virada da meia-noite
        diff_segundos = (agora - alvo).total_seconds()
        if diff_segundos > 12 * 3600:
            alvo += timedelta(days=1)
        elif diff_segundos < -12 * 3600:
            alvo -= timedelta(days=1)
            
        if alvo <= agora:
            # Horario ja passou: usa fallback para nao enviar tudo de uma vez
            print(f"[CICLO] Horario {hora_str} ja passou — usando espera padrao de {fallback_seg}s")
            for _ in range(fallback_seg // intervalo):
                if respondeu_fn and respondeu_fn():
                    return
                time.sleep(intervalo)
            return
        while datetime.now() < alvo:
            if respondeu_fn and respondeu_fn():
                return
            time.sleep(intervalo)
    except Exception as e:
        print(f"[ESPERA] Erro na contagem de tempo: {e}")

# ─── CICLO DE ESCALADA ─────────────────────────────────────────────────────
def ciclo_disparo(func_id, nome, numero, app_ref,
                  hora_msg2='', hora_msg3='', hora_ligacao=''):
    # Timestamp do início do ciclo — usado para ignorar respostas antigas
    ts_disparo = datetime.now().isoformat()

    def ui(status, forcar=False):
        # BUG #2+#3 FIX: nao sobrescrever se ja foi marcado como respondeu
        atual = estado_funcionarios.get(func_id, {}).get("status", "")
        if not forcar and atual in ("respondeu", "atendeu_ligacao"):
            print(f"[CICLO] ui({status}) ignorado — {nome} ja respondeu")
            return
        estado_funcionarios[func_id] = {"status": status, "nome": nome, "numero": numero}
        if app_ref:
            try: app_ref.root.after(0, app_ref.atualizar_status_painel)
            except: pass

    def cancelado():
        return func_id in _ciclos_cancelados

    def _registrar_resposta_detectada(texto_resp):
        """Persiste a resposta detectada via API e atualiza o estado."""
        estado_funcionarios[func_id] = {
            "status": "respondeu", "nome": nome, "numero": numero,
            "resposta_texto": texto_resp
        }
        try:
            salvar_resposta(numero, nome, texto_resp)
        except Exception:
            pass
        try:
            registrar_resposta_disparo(func_id, texto_resp)
        except Exception:
            pass
        if app_ref:
            try:
                app_ref.root.after(0, app_ref.atualizar_status_painel)
                txt_curto = texto_resp[:60] + ("..." if len(texto_resp) > 60 else "")
                app_ref.root.after(0, lambda t=txt_curto: app_ref._log(
                    f"[{nome.split()[0]}] ✅ Respondeu: {t}"))
                if hasattr(app_ref, "_refresh_historico"):
                    app_ref.root.after(500, app_ref._refresh_historico)
                if hasattr(app_ref, "_refresh_respostas"):
                    app_ref.root.after(700, app_ref._refresh_respostas)
            except Exception:
                pass
        print(f"[CHECK-API] ✓ {nome} respondeu via API: {texto_resp[:80]}")

    def respondeu():
        """Verifica resposta em 2 camadas: estado local + polling da API /check-response."""
        # Camada 1: estado local (atualizado pelo _tail_log em tempo real)
        st = estado_funcionarios.get(func_id, {}).get("status")
        if st in ("respondeu", "atendeu_ligacao") or cancelado():
            return True
        # Camada 2: polling direto ao wa-server (fonte de verdade confiável)
        try:
            num_limpo = formatar_numero(numero)
            resp = _wa_get("/check-response", params={
                "numero": num_limpo,
                "from_ts": ts_disparo
            })
            if resp and resp.get("respondeu"):
                texto_resp = resp.get("texto", "")
                _registrar_resposta_detectada(texto_resp or "(sem texto)")
                # Limpa entrada no wa-server para evitar reprocessamento
                try:
                    _requests.delete(f"{_wa_url()}/clear-response",
                                     params={"numero": num_limpo}, timeout=5)
                except Exception:
                    pass
                return True
        except Exception as e_api:
            print(f"[CHECK-API] Erro ao verificar resposta: {e_api}")
        return False

    # Verifica se WA esta conectado antes de comecar
    if not wa_conectado():
        print(f"[CICLO] WA nao conectado — aguardando para {nome}...")
        wa_aguardar_conexao(timeout=60)
        if not wa_conectado():
            print(f"[CICLO] WA offline — ciclo abortado para {nome}")
            estado_funcionarios[func_id] = {"status": "nao_respondeu", "nome": nome, "numero": numero}
            if app_ref:
                try: app_ref.root.after(0, app_ref.atualizar_status_painel)
                except: pass
            return

    print(f"[CICLO] Iniciando ciclo para {nome} ({numero})")
    print(f"[CICLO] Horarios: msg2={hora_msg2 or 'fallback 25min'} | msg3={hora_msg3 or 'fallback 5min'} | lig={hora_ligacao or 'fallback 3min'}")

    # ETAPA 1 — msg inicial
    t1  = msg_aleatorio('inicial', nome)
    ok1 = wa_enviar(numero, t1, func_id=func_id, nome_func=nome, etapa=1)
    d1  = registrar_disparo(func_id, t1 if ok1 else '[FALHA ENVIO] ' + t1, 1)
    ui("aguardando_1", forcar=True)
    if cancelado():
        print(f"[CICLO] {nome} — ciclo cancelado após etapa 1")
        return
    if app_ref:
        try: app_ref.root.after(0, lambda: app_ref._log(f"[{nome.split()[0]}] Etapa 1 enviada"))
        except: pass

    # Aguarda horario da etapa 2, ou 25 min como fallback
    if hora_msg2:
        _esperar_ate_horario(hora_msg2, respondeu, fallback_seg=1500)
    else:
        for _ in range(300):  # 25 min
            time.sleep(5)
            if respondeu(): break

    if respondeu():
        atualizar_disparo(d1, "respondeu")
        print(f"[CICLO] {nome} respondeu na Etapa 1 — ciclo encerrado")
        return

    # ETAPA 2 — 2o aviso
    t2  = msg_aleatorio('segundo_aviso', nome)
    ok2 = wa_enviar(numero, t2, func_id=func_id, nome_func=nome, etapa=2)
    d2  = registrar_disparo(func_id, t2 if ok2 else '[FALHA ENVIO] ' + t2, 2)
    atualizar_disparo(d1, "sem_resposta_etapa1")
    ui("aguardando_2")  # ui DEPOIS de atualizar_disparo; ui ja protege contra sobrescrever respondeu
    if app_ref:
        try: app_ref.root.after(0, lambda: app_ref._log(f"[{nome.split()[0]}] Etapa 2 enviada"))
        except: pass

    # Aguarda horario da etapa 3, ou 5 min como fallback
    if hora_msg3:
        _esperar_ate_horario(hora_msg3, respondeu, fallback_seg=300)
    else:
        for _ in range(60):  # 5 min
            time.sleep(5)
            if respondeu(): break

    if respondeu():
        atualizar_disparo(d2, "respondeu")
        print(f"[CICLO] {nome} respondeu na Etapa 2 — ciclo encerrado")
        return

    # ETAPA 3 — ultimo aviso
    t3  = msg_aleatorio('ultimo_aviso', nome)
    ok3 = wa_enviar(numero, t3, func_id=func_id, nome_func=nome, etapa=3)
    d3  = registrar_disparo(func_id, t3 if ok3 else '[FALHA ENVIO] ' + t3, 3)
    atualizar_disparo(d2, "sem_resposta_etapa2")
    ui("ultimo_aviso")
    if app_ref:
        try: app_ref.root.after(0, lambda: app_ref._log(f"[{nome.split()[0]}] Etapa 3 (ultimo aviso)"))
        except: pass

    # Aguarda horario da ligacao, ou 3 min como fallback
    if hora_ligacao:
        _esperar_ate_horario(hora_ligacao, respondeu, fallback_seg=180)
    else:
        for _ in range(36):  # 3 min
            time.sleep(5)
            if respondeu(): break

    if respondeu():
        atualizar_disparo(d3, "respondeu")
        print(f"[CICLO] {nome} respondeu na Etapa 3 — ciclo encerrado")
        return

    # ETAPA 4 — ligacao telefonica real (Twilio) ou WhatsApp como fallback
    ui("ligando")
    d4 = registrar_disparo(func_id, "[LIGACAO]", 4)

    usar_twilio = twilio_configurado()
    if app_ref:
        try:
            metodo = "Twilio (ligacao real)" if usar_twilio else "WhatsApp"
            app_ref.root.after(0, lambda m=metodo: app_ref._log(
                f"[{nome.split()[0]}] Etapa 4 — Ligando via {m}..."))
        except Exception:
            pass

    resultado_lig = "nao_atendeu"
    if usar_twilio:
        resultado_lig = ligar_real(numero, nome_func=nome, func_id=func_id)
        # ligar_real já espera internamente até o fim da chamada (polling)
    else:
        # Pelo WhatsApp, não conseguimos saber se atendeu via API com facilidade
        wa_ligar(numero, func_id=func_id, nome_func=nome)
        resultado_lig = "enviado_whatsapp" # Novo status para evitar erro logico
        time.sleep(25) # Espera maior conforme pedido (25s)

    # ── Processa resultado da ligação ─────────────────────────────────────
    atualizar_disparo(d3, "sem_resposta_etapa3")

    if resultado_lig == "atendeu":
        # Funcionário ATENDEU a ligação — marca como atendido e encerra o ciclo
        atualizar_disparo(d4, "atendeu")
        estado_funcionarios[func_id] = {"status": "atendeu_ligacao", "nome": nome, "numero": numero}
        if app_ref:
            try:
                app_ref.root.after(0, app_ref.atualizar_status_painel)
                app_ref.root.after(0, lambda: app_ref._log(
                    f"[{nome.split()[0]}] ✅ Ligacao ATENDIDA — ciclo encerrado."))
            except Exception:
                pass
        print(f"[CICLO] {nome} — Ligacao ATENDIDA via Twilio.")

    elif resultado_lig == "enviado_whatsapp":
        # Ligação via WhatsApp: marcar como aguardando confirmação manual ou apenas logar
        atualizar_disparo(d4, "ligacao_whatsapp_enviada")
        estado_funcionarios[func_id] = {"status": "nao_respondeu", "nome": nome, "numero": numero}
        if app_ref:
            try:
                app_ref.root.after(0, app_ref.atualizar_status_painel)
                app_ref.root.after(0, lambda: app_ref._log(
                    f"[{nome.split()[0]}] 📞 Ligacao WhatsApp enviada (confirmacao manual necessaria)."))
            except Exception:
                pass
        print(f"[CICLO] {nome} — Ligacao WhatsApp enviada. Sem suporte a deteccao automatica.")

    else:
        # Não atendeu (ou erro) — decrementa pontos e emite alerta
        atualizar_disparo(d4, "nao_atendeu")
        decrementar_pontos(func_id)
        estado_funcionarios[func_id] = {"status": "nao_respondeu", "nome": nome, "numero": numero}
        if app_ref:
            try:
                app_ref.root.after(0, app_ref.atualizar_status_painel)
                app_ref.root.after(0, lambda: app_ref._log(
                    f"[{nome.split()[0]}] ❌ Ligacao NAO atendida — ponto decrementado."))
                app_ref.root.after(500, lambda: app_ref.alertar_sem_resposta(nome))
            except Exception:
                pass
        print(f"[CICLO] {nome} — Ligacao NAO atendida (resultado={resultado_lig}). Ponto decrementado.")

def disparar_agora(func_id, nome, numero, app_ref, hora_msg2='', hora_msg3='', hora_ligacao=''):
    threading.Thread(
        target=ciclo_disparo,
        args=(func_id, nome, numero, app_ref, hora_msg2, hora_msg3, hora_ligacao),
        daemon=True
    ).start()


# ─── TURNO NOTURNO — funções auxiliares ───────────────────────────────────────

def _parse_hhmm(s: str, default_h: int = 20, default_m: int = 0):
    """Converte 'HH:MM' em (hora, minuto). Usa default em caso de erro."""
    try:
        h, m = s.strip().split(":")
        return int(h) % 24, int(m) % 60
    except Exception:
        return default_h, default_m


def _em_janela_turno(inst_id: int = 0) -> bool:
    """True se agora está dentro da janela de turno configurada para inst_id."""
    # Hardcoded business rule: 22:00 to 07:00 irrespective of old UI settings (unless explicitly wanted, but overriding here)
    ini_s, fim_s = "22:00", "07:00"
    ih, im = 22, 0
    fh, fm = 7, 0
    agora = datetime.now()
    t = agora.hour * 60 + agora.minute
    ini_t = ih * 60 + im
    fim_t = fh * 60 + fm
    if ini_t > fim_t:   # janela cruza meia-noite (ex: 20:00 → 07:00)
        return t >= ini_t or t < fim_t
    else:               # janela dentro do mesmo dia
        return ini_t <= t < fim_t


def _fim_janela_turno(inst_id: int = 0) -> datetime:
    """Retorna o datetime do fim da janela do turno (próxima ocorrência)."""
    ini_s, fim_s = "22:00", "07:00"
    ih, im = 22, 0
    fh, fm = 7, 0
    agora = datetime.now()
    ini_t = ih * 60 + im
    fim_t = fh * 60 + fm
    fim_dt = agora.replace(hour=fh, minute=fm, second=0, microsecond=0)
    if ini_t > fim_t:   # janela cruza meia-noite → fim é amanhã se ainda não passou
        t = agora.hour * 60 + agora.minute
        if t >= ini_t:  # estamos depois do início → fim é amanhã
            fim_dt += timedelta(days=1)
    return fim_dt


def _obter_dia_base_turno() -> datetime:
    """Retorna o dia lógico do turno noturno.
    Se estamos entre 00:00 e 07:00, o turno pertence à noite do dia anterior."""
    agora = datetime.now()
    t = agora.hour * 60 + agora.minute
    if t < (7 * 60):  # antes das 07:00
        return agora - timedelta(days=1)
    return agora


def _gerar_escalas_turno(inst_id: int, app_ref=None):
    """Para cada funcionário ativo:
    1. Sorteia hora aleatória dentro da janela (= 1ª msg / horario_ronda)
    2. Gera h2 → h3 → hlig com intervalos aleatórios de 5-15 min cada
    3. Salva os 4 horários no banco de dados (UPDATE)
    Não sobrescreve funcionários que já têm horário sorteado neste turno."""
    import random as _rnd
    agora = datetime.now()
    fim_dt = _fim_janela_turno(inst_id)
    ini_s, _ = "22:00", "07:00"
    ih, im = 22, 0
    
    dia_base = _obter_dia_base_turno()
    ini_dt = dia_base.replace(hour=ih, minute=im, second=0, microsecond=0)

    # Se o início do turno já passou hoje, usa "agora + 2 min" como piso
    piso = max(ini_dt, agora + timedelta(minutes=2))
    
    # Reduz teto para dar tempo de rodar todas as mensagens (30-40 min)
    teto = fim_dt - timedelta(minutes=40)

    janela_seg = max(0, int((teto - piso).total_seconds()))
    if janela_seg <= 0:
        return  # janela esgotada

    escalas = _turno_escalas.setdefault(inst_id, {})
    log_linhas = []

    # UPDATE batch no banco
    try:
        conn = conectar()
        cur  = conn.cursor()
    except Exception:
        conn = None
        cur  = None

    for func in get_funcionarios():
        fid, nome, numero, dia, _, _, ativo, h2_db, h3_db, hlig_db, dias_ativos_db = func
        # LOGICA FIX: no turno noturno, não gerar se não for dia de ronda
        if not ativo or not hoje_eh_dia_ronda(dia, dias_ativos_db, dia_base):
            continue
        if fid in escalas:
            continue  # já tem horário sorteado
            
        qtd_ciclos = _rnd.randint(2, 3)
        lista_alvos = []
        for _ in range(qtd_ciclos):
            alvo = piso + timedelta(seconds=_rnd.randint(0, janela_seg))
            alvo = alvo.replace(second=0, microsecond=0)
            
            i1 = _rnd.randint(5, 12)
            i2 = _rnd.randint(5, 10)
            i3 = _rnd.randint(5, 8)
            
            h2_t = (alvo + timedelta(minutes=i1)).strftime("%H:%M")
            h3_t = (alvo + timedelta(minutes=i1+i2)).strftime("%H:%M")
            hlig_t = (alvo + timedelta(minutes=i1+i2+i3)).strftime("%H:%M")
            lista_alvos.append((alvo, h2_t, h3_t, hlig_t))
            
        lista_alvos.sort(key=lambda x: x[0])
        escalas[fid] = lista_alvos

    if app_ref:
        try:
            linhas = ""
            for func in get_funcionarios():
                fid = func[0]
                if fid in escalas:
                    tx_h = ", ".join([e[0].strftime('%H:%M') for e in escalas[fid]])
                    linhas += f"  • {func[1]}: {tx_h}\n"
            app_ref.root.after(0, lambda l=linhas: app_ref._log(
                f"[🌙 TURNO] Horários sorteados:\n{l}"
            ))
        except Exception:
            pass


def motor_turno_noturno(app_ref, inst_id: int = 0):
    """Thread daemon que monitora a janela de turno e dispara funcionários
    nas horas sorteadas. Não interfere com outras instâncias."""
    import random as _rnd  # noqa: F811
    while True:
        time.sleep(20)
        # LOGICA FIX: O turno noturno agora obedece o botão principal de automação único.
        if inst_id in _motores_pausados:
            continue

        agora = datetime.now()

        # Fora da janela de turno → zera escalas do próximo turno ao entrar
        if not _em_janela_turno(inst_id):
            # Limpa disparados ao sair da janela (prepara para o próximo turno)
            if inst_id in _turno_disparados:
                _turno_disparados.pop(inst_id, None)
                _turno_escalas.pop(inst_id, None)
                _turno_data_geracao.pop(inst_id, None)
            continue

        # Dentro da janela — gera escalas se necessário
        dia_base = _obter_dia_base_turno()
        chave_dia = dia_base.strftime("%Y-%m-%d")  # Uma chave fixa por turno, evitando gerar escalas a cada hora
        if _turno_data_geracao.get(inst_id) != chave_dia:
            _gerar_escalas_turno(inst_id, app_ref)
            _turno_data_geracao[inst_id] = chave_dia
            _turno_disparados.setdefault(inst_id, {})

        # Verifica cada funcionário agendado
        escalas = _turno_escalas.get(inst_id, {})
        disparados = _turno_disparados.get(inst_id, {})

        for func in get_funcionarios():
            fid, nome, numero, dia_ronda_db, _, _, ativo, h2, h3, hlig, dias_ativos_db = func
            # LOGICA FIX: no turno noturno, ignorar se não for dia de trabalho
            if not ativo or not hoje_eh_dia_ronda(dia_ronda_db, dias_ativos_db, dia_base):
                continue
                
            lista_ciclos = escalas.get(fid)
            if not lista_ciclos:
                continue
                
            disparados_set = disparados.get(fid, set())
            
            for idx, entrada in enumerate(lista_ciclos):
                if idx in disparados_set:
                    continue
                
                h1_dt, h2_t, h3_t, hlig_t = entrada
                if agora >= h1_dt:
                    disparados_set.add(idx)
                    disparados[fid] = disparados_set
                    _turno_disparados[inst_id] = disparados
                    try:
                        app_ref.root.after(0, lambda n=nome, dt=h1_dt, i=idx+1, q=len(lista_ciclos): app_ref._log(
                            f"[🌙 TURNO] Disparando {n} (Ciclo {i}/{q}) — horário {dt.strftime('%H:%M')}"
                        ))
                    except Exception:
                        pass
                    disparar_agora(fid, nome, numero, app_ref, h2_t, h3_t, hlig_t)
                    break # Apenas abre 1 ciclo por funcionario em cada iteração do motor




def motor_agendamento(app_ref, inst_id=0):
    """Motor de agendamento por instância. inst_id identifica a instância
    para que o botão Parar/Iniciar Automação afete apenas ela."""
    disparados_hoje = set()
    while True:
        # Se esta instância está pausada, dorme e aguarda reativação
        if inst_id in _motores_pausados:
            time.sleep(10)
            continue
        agora = datetime.now()
        chave_dia = agora.strftime("%Y-%m-%d")
        for func in get_funcionarios():
            fid, nome, numero, dia_ronda, horario_ronda, pontos, ativo, \
                hora_msg2, hora_msg3, hora_ligacao, dias_ativos = func
            if not ativo or not hoje_eh_dia_ronda(dia_ronda, dias_ativos):
                continue
            chave = f"{fid}_{chave_dia}"
            if chave in disparados_hoje:
                continue
            try:
                h, m = horario_ronda.split(":")
                hora_prog = agora.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
                diff = (agora - hora_prog).total_seconds()
                if 0 <= diff <= 120:
                    disparados_hoje.add(chave)
                    disparar_agora(fid, nome, numero, app_ref,
                                   hora_msg2, hora_msg3, hora_ligacao)
            except:
                pass
        for ch in list(disparados_hoje):
            if chave_dia not in ch:
                disparados_hoje.discard(ch)
        time.sleep(10)


def mk_btn(parent, text, cmd, bg=C_BLUE, fg=FG_WHITE, w=None, pad_x=16, pad_y=8):
    """Botao moderno com hover suave."""
    kw = dict(text=text, command=cmd, bg=bg, fg=fg,
              font=("Segoe UI", 9, "bold"), relief="flat", bd=0,
              padx=pad_x, pady=pad_y, cursor="hand2",
              activebackground=_lighten(bg), activeforeground=fg)
    if w:
        kw["width"] = w
    btn = tk.Button(parent, **kw)
    def on_enter(e): btn.config(bg=_lighten(bg))
    def on_leave(e): btn.config(bg=bg)
    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)
    return btn

def _lighten(hex_color, amt=20):
    """Clareia levemente uma cor hex para hover."""
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2],16), int(h[2:4],16), int(h[4:6],16)
        r = min(255, r+amt); g = min(255, g+amt); b = min(255, b+amt)
        return f"#{r:02x}{g:02x}{b:02x}"
    except:
        return hex_color

def dot(parent, color, size=9):
    """Indicador circular colorido."""
    bg = BG_CARD
    try: bg = parent.cget("bg")
    except: pass
    c = tk.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0)
    c.create_oval(1, 1, size-1, size-1, fill=color, outline="")
    return c

def sep(parent, color=BORDER, h=1):
    return tk.Frame(parent, bg=color, height=h)

def card(parent, padx=16, pady=12, **pack_kw):
    """Card com borda sutil — padrao JOTA v4."""
    outer = tk.Frame(parent, bg=BORDER)
    outer.pack(**pack_kw)
    inner = tk.Frame(outer, bg=BG_CARD, padx=padx, pady=pady)
    inner.pack(fill="both", expand=True, padx=1, pady=1)
    return inner

def lbl_caps(parent, text, **kw):
    """Label em uppercase pequeno — etiqueta de secao."""
    defaults = dict(font=("Segoe UI", 7, "bold"), bg=BG_CARD, fg=FG_DIM)
    defaults.update(kw)
    return tk.Label(parent, text=text.upper(), **defaults)

def lbl_val(parent, text, color=FG_WHITE, size=26, **kw):
    """Label de valor grande para metric cards."""
    defaults = dict(font=("Segoe UI", size, "bold"), bg=BG_CARD, fg=color)
    defaults.update(kw)
    return tk.Label(parent, text=text, **defaults)


class App:
    def __init__(self, root: Any) -> None:
        self.root: Any = root
        self.root.title("Disparo WhatsApp")
        self.root.geometry("1200x740")
        self.root.configure(bg=BG_MAIN)
        self.root.resizable(True, True)

        # Atributos de controle
        self._func_edit_id: Any = None
        self._msg_edit_id:  Any = None
        self._pagina_atual: Any = None

        # Atributos de layout (preenchidos por _build_layout)
        self.sidebar:       Any = None
        self.content:       Any = None
        self._frames:       Dict[str, Any] = {}
        self._nav_btns:     Dict[str, Any] = {}
        self._metric_cards: Dict[str, Any] = {}

        # Painel
        self.tree_painel:   Any = None
        self.log_alertas:   Any = None

        # Historico
        self.tree_hist:     Any = None
        self.tree_resp:     Any = None

        # Ranking
        self._rank_frame:   Any = None

        # Funcionarios
        self.entry_nome:         Any = None
        self.entry_numero:       Any = None
        self.entry_horario:      Any = None
        self.entry_hora_msg2:    Any = None
        self.entry_hora_msg3:    Any = None
        self.entry_hora_ligacao: Any = None
        self._dias_btns:         Dict[str, Any] = {}
        self._dias_vars:         Dict[str, Any] = {}
        
        self.cb_tipo_escala:     Any = None
        self.fr_opcoes_escala:   Any = None
        self.fr_semanal:         Any = None
        self.fr_12x36:           Any = None
        self.entry_data_base:    Any = None

        # WA Config
        self._lbl_wa_status:  Any = None
        self._lbl_wa_numero:  Any = None
        self._lbl_qr:         Any = None

        # Mensagens
        self.tree_msgs:    Any = None
        self.cb_tipo_msg:  Any = None
        self.txt_msg:      Any = None

        # Histórico — tooltip e cache de resposta completa
        self._tooltip_hist: Any = None
        self._resp_full:    dict = {}

        # Relógio ao vivo
        self._lbl_relogio: Any = None

        self._build_layout()
        self._mostrar("painel")
        self._auto_refresh()
        # Inicia relógio ao vivo e auto-refresh do painel
        self._tick_relogio()
        self._auto_refresh_painel()


    # ── LAYOUT PRINCIPAL ──────────────────────────────────────────
    def _build_layout(self):
        # Sidebar escura sem borda accent no topo — linha vertical direita separa
        self.sidebar = tk.Frame(self.root, bg=BG_SIDEBAR, width=SIDEBAR_W)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        # ── Logo ──────────────────────────────────────────────
        logo_f = tk.Frame(self.sidebar, bg=BG_SIDEBAR, pady=24)
        logo_f.pack(fill="x")
        logo_row = tk.Frame(logo_f, bg=BG_SIDEBAR)
        logo_row.pack(anchor="w", padx=20)
        ic = tk.Canvas(logo_row, width=20, height=24, bg=BG_SIDEBAR, highlightthickness=0)
        ic.create_polygon(11,1, 4,13, 10,13, 7,23, 18,9, 11,9, 15,1, fill=ACCENT, outline="")
        ic.pack(side="left", padx=(0,6))
        tk.Label(logo_row, text="Ronda Virtual", font=("Segoe UI", 14, "bold"),
                 bg=BG_SIDEBAR, fg=FG_WHITE).pack(side="left")
        tk.Label(logo_f, text="Sistema de Monitoramento",
                 font=("Segoe UI", 7), bg=BG_SIDEBAR, fg=FG_DIM).pack(padx=20, anchor="w")

        # Label da instância ativa — atualizado ao trocar
        self._lbl_inst_ativa = tk.Label(
            logo_f,
            text=f"⚡ {_instancia_ativa.get('nome', 'Principal')}",
            font=("Segoe UI", 7, "bold"),
            bg=BG_SIDEBAR, fg=ACCENT
        )
        self._lbl_inst_ativa.pack(padx=20, anchor="w", pady=(1, 0))

        # Relógio ao vivo — sincronizado com o clock do SO
        self._lbl_relogio = tk.Label(
            logo_f, text="",
            font=("Segoe UI", 8, "bold"),
            bg=BG_SIDEBAR, fg=FG_DIM
        )
        self._lbl_relogio.pack(padx=20, anchor="w", pady=(2, 0))

        sep(self.sidebar, BORDER).pack(fill="x", pady=(16,4))

        # ── Nav ───────────────────────────────────────────────
        self._nav_btns = {}

        nav_sections = [
            ("GERAL", [
                ("instancias",   "Instâncias",    "⚡"),
                ("painel",    "Dashboard",    "■"),
                ("historico", "Logs do Sistema", "≡"),
                ("ranking",   "Ranking",      "★"),
            ]),
            ("CONFIGURACOES", [
                ("funcionarios", "Funcionarios", "◈"),
                ("mensagens",    "Mensagens",    "◉"),
                ("wa_config",    "Config WhatsApp", "⚙"),
            ]),
        ]

        for sec_label, items in nav_sections:
            tk.Label(self.sidebar, text=sec_label,
                     font=("Segoe UI", 7, "bold"),
                     bg=BG_SIDEBAR, fg=FG_DIM).pack(anchor="w", padx=20, pady=(14,3))
            for key, label, icon in items:
                row_outer = tk.Frame(self.sidebar, bg=BG_SIDEBAR)
                row_outer.pack(fill="x", pady=1)
                # Linha accent esquerda
                indicator = tk.Frame(row_outer, bg=BG_SIDEBAR, width=3)
                indicator.pack(side="left", fill="y")
                # Conteudo do item
                row = tk.Frame(row_outer, bg=BG_SIDEBAR, cursor="hand2")
                row.pack(side="left", fill="x", expand=True)
                tk.Label(row, text=f" {icon}  {label}",
                         font=("Segoe UI", 9), bg=BG_SIDEBAR, fg=FG_GRAY,
                         anchor="w", padx=10, pady=9).pack(fill="x")
                self._nav_btns[key] = (row_outer, indicator, row)
                for w in (row_outer, row) + tuple(row.winfo_children()):
                    try:
                        w.bind("<Button-1>", lambda e, k=key: self._mostrar(k))
                        w.bind("<Enter>",    lambda e, r=row, ro=row_outer:
                               (r.config(bg=BG_CARD2),
                                ro.config(bg=BG_CARD2),
                                [c.config(bg=BG_CARD2) for c in r.winfo_children()]))
                        w.bind("<Leave>",    lambda e, k2=key:
                               self._nav_hover_reset(k2))
                    except:
                        pass

            if sec_label != "CONFIGURACOES":
                sep(self.sidebar, BORDER).pack(fill="x", pady=(10,0))

        # ── Status bot ────────────────────────────────────────
        sep(self.sidebar, BORDER).pack(side="bottom", fill="x")
        bot_f = tk.Frame(self.sidebar, bg=BG_SIDEBAR, pady=10)
        bot_f.pack(side="bottom", fill="x")
        row_bot = tk.Frame(bot_f, bg=BG_SIDEBAR)
        row_bot.pack(padx=16)
        d = dot(row_bot, C_GREEN, 8); d.pack(side="left", pady=2)
        tk.Label(row_bot, text=" Auto-Detect ON", font=("Segoe UI", 8),
                 bg=BG_SIDEBAR, fg=FG_GRAY).pack(side="left")
        tk.Label(bot_f, text="v4.0  Willian B. Oliveira",
                 font=("Segoe UI", 7), bg=BG_SIDEBAR, fg=FG_DIM).pack(pady=(2,0))

        # Linha divisora vertical
        tk.Frame(self.root, bg=BORDER, width=1).pack(side="left", fill="y")

        # ── Area de conteudo ──────────────────────────────────
        self.content = tk.Frame(self.root, bg=BG_MAIN)
        self.content.pack(side="left", fill="both", expand=True)

        self._frames = {}
        for pg in ("painel","historico","ranking","funcionarios","mensagens","wa_config","instancias"):
            f = tk.Frame(self.content, bg=BG_MAIN)
            self._frames[pg] = f

        self._build_painel()
        self._build_historico()
        self._build_ranking()
        self._build_funcionarios()
        self._build_mensagens()
        self._build_wa_config()
        self._build_instancias()

    def _nav_hover_reset(self, key):
        """Restaura cor do nav item se nao for o ativo."""
        ativo = self._pagina_atual == key
        bg = BG_CARD2 if ativo else BG_SIDEBAR
        if key not in self._nav_btns:
            return
        row_outer, indicator, row = self._nav_btns[key]
        row_outer.config(bg=bg)
        row.config(bg=bg)
        for w in row.winfo_children():
            try: w.config(bg=bg)
            except: pass

    def _mostrar(self, pagina):
        for pg, f in self._frames.items():
            f.pack_forget()
        self._frames[pagina].pack(fill="both", expand=True)
        self._pagina_atual = pagina

        # Redesenha indicadores nav
        for k, (row_outer, indicator, row) in self._nav_btns.items():
            ativo = k == pagina
            bg     = BG_CARD2 if ativo else BG_SIDEBAR
            acc    = ACCENT   if ativo else BG_SIDEBAR
            fg_lbl = FG_WHITE if ativo else FG_GRAY
            row_outer.config(bg=bg)
            indicator.config(bg=acc)
            row.config(bg=bg)
            for w in row.winfo_children():
                try:
                    w.config(bg=bg, fg=fg_lbl)
                except:
                    pass

        if pagina == "painel":
            self.atualizar_status_painel()
        elif pagina == "ranking":
            self._refresh_ranking()
        elif pagina == "historico":
            self._refresh_historico()

    # ── HEADER POR PAGINA ────────────────────────────────────────
    def _header(self, parent, title, subtitle=""):
        h = tk.Frame(parent, bg=BG_MAIN, pady=24)
        h.pack(fill="x", padx=32)
        tk.Label(h, text=title, font=("Segoe UI", 18, "bold"),
                 bg=BG_MAIN, fg=FG_WHITE).pack(anchor="w")
        if subtitle:
            tk.Label(h, text=subtitle, font=("Segoe UI", 9),
                     bg=BG_MAIN, fg=FG_GRAY).pack(anchor="w", pady=(2,0))
        sep(parent, BORDER).pack(fill="x")
        return h

    def _card(self, parent, **pack_kw):
        f = tk.Frame(parent, bg=BG_CARD, bd=1, relief="solid")
        f.pack(**pack_kw)
        return f

    # ── PAINEL PRINCIPAL ──────────────────────────────────────────
    def _build_painel(self):
        pg = self._frames["painel"]

        # Header limpo — sem accent-bar (a sidebar ja tem a linha azul)
        hdr = self._header(pg, "Painel de Controle",
                     "Visao geral do sistema JOTA em tempo real.")

        # ── Botão Toggle: Parar / Iniciar Automação (somente instância ativa) ──
        self._btn_toggle_motor = tk.Button(
            hdr,
            text="⏹ Parar Automação",
            bg="#dc2626", fg=FG_WHITE,
            font=("Segoe UI", 9, "bold"), relief="flat", bd=0,
            padx=12, pady=8, cursor="hand2",
            activebackground="#b91c1c", activeforeground=FG_WHITE,
            command=self._toggle_automacao
        )
        self._btn_toggle_motor.pack(side="right", pady=4)

        # ── Card Turno Noturno (abaixo do header) ─────────────────────────
        pg2 = self._frames["painel"]
        turno_card = tk.Frame(pg2, bg=BG_CARD, padx=18, pady=10)
        turno_card.pack(fill="x", padx=32, pady=(0, 4))

        # Linha superior: ícone + título + botão toggle
        t_top = tk.Frame(turno_card, bg=BG_CARD)
        t_top.pack(fill="x")

        tk.Label(t_top, text="🌙 TURNO NOTURNO",
                 font=("Segoe UI", 8, "bold"), bg=BG_CARD, fg=FG_DIM).pack(side="left")

        self._lbl_turno_status = tk.Label(
            t_top, text="Controlado pela Automação Principal",
            font=("Segoe UI", 8), bg=BG_CARD, fg=C_GREEN
        )
        self._lbl_turno_status.pack(side="right", padx=8)

        # Linha inferior: campos de horário editáveis
        t_bot = tk.Frame(turno_card, bg=BG_CARD)
        t_bot.pack(fill="x", pady=(6, 0))

        tk.Label(t_bot, text="Início:", font=("Segoe UI", 8),
                 bg=BG_CARD, fg=FG_GRAY).pack(side="left")
        self._entry_turno_ini = tk.Entry(
            t_bot, width=6, bg=BG_INPUT, fg=FG_WHITE,
            font=("Segoe UI", 9, "bold"), relief="flat",
            insertbackground=FG_WHITE, justify="center"
        )
        self._entry_turno_ini.insert(0, "20:00")
        self._entry_turno_ini.pack(side="left", padx=(4, 12), ipady=3)

        tk.Label(t_bot, text="Fim:", font=("Segoe UI", 8),
                 bg=BG_CARD, fg=FG_GRAY).pack(side="left")
        self._entry_turno_fim = tk.Entry(
            t_bot, width=6, bg=BG_INPUT, fg=FG_WHITE,
            font=("Segoe UI", 9, "bold"), relief="flat",
            insertbackground=FG_WHITE, justify="center"
        )
        self._entry_turno_fim.insert(0, "07:00")
        self._entry_turno_fim.pack(side="left", padx=(4, 16), ipady=3)

        self._lbl_turno_proximos = tk.Label(
            t_bot, text="",
            font=("Segoe UI", 7, "italic"), bg=BG_CARD, fg=FG_DIM
        )
        self._lbl_turno_proximos.pack(side="left")

        # ── Metric cards ───────────────────────────────────────
        metrics_outer = tk.Frame(pg, bg=BG_MAIN)
        metrics_outer.pack(fill="x", padx=32, pady=20)
        self._metric_cards = {}
        metrics_defs = [
            ("total",       "FUNCIONARIOS",  "0", C_BLUE,   "usuarios cadastrados"),
            ("ativos",      "EM ANDAMENTO",  "0", C_ORANGE, "ciclos ativos"),
            ("responderam", "RESPONDERAM",   "0", C_GREEN,  "confirmados hoje"),
            ("sem_resp",    "SEM RESPOSTA",  "0", C_RED,    "sem retorno"),
        ]
        for key, label, val, cor, sub in metrics_defs:
            # Card com borda esquerda colorida (4px) e borda geral BORDER
            wrapper = tk.Frame(metrics_outer, bg=BORDER)
            wrapper.pack(side="left", expand=True, fill="both", padx=(0,12))
            # Linha esquerda accent
            tk.Frame(wrapper, bg=cor, width=4).pack(side="left", fill="y")
            inner = tk.Frame(wrapper, bg=BG_CARD, padx=18, pady=16)
            inner.pack(side="left", fill="both", expand=True)
            tk.Label(inner, text=label, font=("Segoe UI", 7, "bold"),
                     bg=BG_CARD, fg=FG_DIM).pack(anchor="w")
            v = tk.Label(inner, text=val, font=("Segoe UI", 30, "bold"),
                         bg=BG_CARD, fg=cor)
            v.pack(anchor="w", pady=(4,0))
            tk.Label(inner, text=sub, font=("Segoe UI", 7),
                     bg=BG_CARD, fg=FG_GRAY).pack(anchor="w")
            self._metric_cards[key] = v

        sep(pg, BORDER).pack(fill="x", padx=32, pady=(0,4))

        # ── Legenda de status ───────────────────────────────────
        leg = tk.Frame(pg, bg=BG_MAIN)
        leg.pack(fill="x", padx=32, pady=(0,10))
        tk.Label(leg, text="STATUS:", font=("Segoe UI", 7, "bold"),
                 bg=BG_MAIN, fg=FG_DIM).pack(side="left", padx=(0,8))
        for txt, cor in [("Respondeu", C_GREEN), ("Aguardando", C_AMBER),
                          ("Sem Resposta", C_RED), ("Ligando", C_BLUE)]:
            pill = tk.Frame(leg, bg=_lighten(BG_CARD2, 5))
            pill.pack(side="left", padx=3)
            d2 = dot(pill, cor, 7); d2.pack(side="left", padx=(6,3), pady=5)
            tk.Label(pill, text=txt, font=("Segoe UI", 7),
                     bg=_lighten(BG_CARD2, 5), fg=FG_GRAY).pack(side="left", padx=(0,7))

        # ── Tabela ─────────────────────────────────────────────
        cols = ("nome","numero","dias","horario","status","pontos","acao")
        fr = tk.Frame(pg, bg=BG_MAIN)
        fr.pack(fill="both", expand=True, padx=32, pady=(0,8))

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("P.Treeview",
                        background=BG_CARD, foreground=FG_WHITE,
                        fieldbackground=BG_CARD, rowheight=38,
                        font=("Segoe UI", 9), borderwidth=0)
        style.configure("P.Treeview.Heading",
                        background=BG_CARD2, foreground=FG_DIM,
                        font=("Segoe UI", 7, "bold"), relief="flat")
        style.map("P.Treeview",
                  background=[("selected", "#264f78")],
                  foreground=[("selected", FG_WHITE)])

        self.tree_painel = ttk.Treeview(fr, columns=cols, show="headings",
                                         style="P.Treeview")
        cfg = {
            "nome":    ("NOME",     170), "numero":  ("NUMERO",  130),
            "dias":    ("DIAS",      95), "horario": ("HORARIO",  72),
            "status":  ("STATUS",   190), "pontos":  ("PTS",      52),
            "acao":    ("ACAO",     110)
        }
        for col,(lbl,w) in cfg.items():
            self.tree_painel.heading(col, text=lbl)
            self.tree_painel.column(col, width=w, anchor="center")

        self.tree_painel.tag_configure("respondeu",    foreground=C_GREEN,  background="#0a1f13")
        self.tree_painel.tag_configure("aguardando",   foreground=C_AMBER,  background="#1a1600")
        self.tree_painel.tag_configure("sem_resposta", foreground=C_RED,    background="#1a0708")
        self.tree_painel.tag_configure("ligando",      foreground=C_BLUE,   background="#0a1020")
        self.tree_painel.tag_configure("ocioso",       foreground=FG_GRAY,  background=BG_CARD)
        self.tree_painel.tag_configure("row_odd",      background=BG_CARD)
        self.tree_painel.tag_configure("row_even",     background=BG_CARD2)

        sb = ttk.Scrollbar(fr, orient="vertical", command=self.tree_painel.yview)
        self.tree_painel.configure(yscrollcommand=sb.set)
        self.tree_painel.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree_painel.bind("<Double-Button-1>", self._acao_painel_click)

        # ── Log auto-detect ────────────────────────────────────
        log_hdr = tk.Frame(pg, bg=BG_MAIN, pady=4)
        log_hdr.pack(fill="x", padx=32)
        tk.Label(log_hdr, text="AUTO-DETECT", font=("Segoe UI",7,"bold"),
                 bg=BG_MAIN, fg=ACCENT).pack(side="left")
        tk.Label(log_hdr, text=" | Alertas do sistema", font=("Segoe UI",8),
                 bg=BG_MAIN, fg=FG_DIM).pack(side="left")
        self.log_alertas = scrolledtext.ScrolledText(
            pg, height=4, bg=BG_CARD, fg=C_AMBER,
            font=("Consolas", 8), state="disabled", relief="flat", bd=0,
            insertbackground=FG_WHITE)
        self.log_alertas.pack(fill="x", padx=24, pady=(0,12))

    STATUS_LABELS = {
        "aguardando_1":  ("Aguardando 1a msg",   C_AMBER),
        "aguardando_2":  ("Aguardando 2o aviso",  "#f97316"),
        "ultimo_aviso":  ("Ultimo Aviso",          C_RED),
        "ligando":       ("Ligando...",            C_BLUE),
        "respondeu":     ("Respondeu",             C_GREEN),
        "atendeu_ligacao":("Atendeu Ligacao",      C_GREEN),
        "nao_respondeu": ("Nao Respondeu",         C_RED),
        "ocioso":        ("Aguardando horario",    FG_GRAY),
    }

    def atualizar_status_painel(self):
        for i in self.tree_painel.get_children():
            self.tree_painel.delete(i)

        funcs = get_funcionarios()
        ct = {"total":len(funcs),"ativos":0,"responderam":0,"sem_resp":0}

        for idx, func in enumerate(funcs):
            fid, nome, numero, dia, horario, pontos, ativo, h2, h3, hlig, dias_ativos = func
            est = estado_funcionarios.get(fid, {})
            sk = est.get("status", "ocioso")
            label, cor = self.STATUS_LABELS.get(sk, ("  Ocioso", FG_GRAY))

            if sk in ("aguardando_1","aguardando_2","ultimo_aviso","ligando"):
                ct["ativos"] += 1
            elif sk in ("respondeu","atendeu_ligacao"):
                ct["responderam"] += 1
            elif sk == "nao_respondeu":
                ct["sem_resp"] += 1

            tag = f"s_{fid}"
            self.tree_painel.insert("","end", iid=str(fid),
                values=(nome, numero, dia, horario, label, pontos, "Dbl-clique → Ação"),
                tags=(tag,))
            self.tree_painel.tag_configure(tag, foreground=cor)

        for k, v in ct.items():
            if k in self._metric_cards:
                self._metric_cards[k].config(text=str(v))

    def _tick_relogio(self):
        """Atualiza o relógio na sidebar a cada segundo e agenda auto-refresh do painel."""
        agora = datetime.now()
        try:
            self._lbl_relogio.config(
                text=agora.strftime("⏰ %H:%M:%S  •  %d/%m/%Y")
            )
        except Exception:
            pass
        # Agenda próximo tick (1s)
        try:
            self.root.after(1000, self._tick_relogio)
        except Exception:
            pass

    def _auto_refresh_painel(self):
        """Atualiza o painel a cada 5s garantindo dados em tempo real."""
        try:
            if self._pagina_atual == "painel":
                self.atualizar_status_painel()
        except Exception:
            pass
        try:
            self.root.after(5000, self._auto_refresh_painel)
        except Exception:
            pass

    def _acao_painel_click(self, event):
        sel = self.tree_painel.selection()
        if not sel: return
        fid = int(sel[0])
        funcs = {f[0]: f for f in get_funcionarios()}
        f = funcs.get(fid)
        if not f: return
        fid, nome, numero, *_ = f

        win = tk.Toplevel(self.root)
        win.title(f"Ação — {nome}")
        win.configure(bg=BG_CARD)
        win.geometry("320x380")
        win.resizable(False, False)

        tk.Label(win, text=f"👷 {nome}", font=("Segoe UI", 12, "bold"),
                 bg=BG_CARD, fg=FG_WHITE).pack(pady=(18,2))
        tk.Label(win, text=f"📱 {numero}", font=("Segoe UI", 9),
                 bg=BG_CARD, fg=FG_GRAY).pack()
        est = estado_funcionarios.get(fid, {})
        status = est.get("status","ocioso")
        tk.Label(win, text=f"Status: {status}", font=("Segoe UI", 9,"italic"),
                 bg=BG_CARD, fg=C_AMBER).pack(pady=4)

        bf = tk.Frame(win, bg=BG_CARD)
        bf.pack(pady=8)

        def mk(txt, cmd, cor):
            mk_btn(bf, txt, cmd, bg=cor, w=22, pad_y=8).pack(fill="x", padx=20, pady=3)

        mk("Respondeu", lambda: (
            estado_funcionarios.update({fid:{"status":"respondeu","nome":nome}}),
            self.atualizar_status_painel(),
            self._log(f"{nome} marcado como RESPONDEU."),
            win.destroy()), C_GREEN)
        mk("Atendeu Ligacao", lambda: (
            estado_funcionarios.update({fid:{"status":"atendeu_ligacao","nome":nome}}),
            self.atualizar_status_painel(),
            self._log(f"{nome} marcou ATENDEU a ligacao."),
            win.destroy()), C_BLUE)
        def _disparar_manual(fid=fid, nome=nome, numero=numero, win=win):
            agora = datetime.now()
            # Calcula horários com intervalo de 1 minuto entre cada etapa
            def _hm(delta_min):
                from datetime import timedelta as _td
                t = agora + _td(minutes=delta_min)
                return t.strftime("%H:%M")
            h2m = _hm(1)
            h3m = _hm(2)
            hlm = _hm(3)
            
            # Remove cancelamento anterior e reseta estado
            _ciclos_cancelados.discard(fid)
            estado_funcionarios.update({fid: {"status": "ocioso", "nome": nome, "numero": numero}})
            
            # Executa o disparo manual (teste) sem gravar no banco para não sujar a automação principal
            disparar_agora(fid, nome, numero, self, h2m, h3m, hlm)
            self._log(f"Disparo TESTE - {nome} | etapas: agora, +1min ({h2m}), +2min ({h3m}), +3min ({hlm})")
            self.atualizar_status_painel()
            win.destroy()

        def _parar_ciclo(fid=fid, nome=nome, win=win):
            _ciclos_cancelados.add(fid)
            estado_funcionarios.update({fid: {"status": "ocioso", "nome": nome, "numero": numero}})
            self.atualizar_status_painel()
            self._log(f"[PARAR] Ciclo de {nome} interrompido pelo usuário")
            win.destroy()

        def _ligar_teste(num=numero, fid=fid, nome=nome):
            def _thread_call():
                try:
                    usar_twilio = twilio_configurado()
                    metodo = "Twilio" if usar_twilio else "WhatsApp"
                    msg = f"Teste de Ligação ({metodo}): Iniciando chamada para {nome}..."
                    print(f"[UI-DEBUG] {msg}")
                    self._log(msg)
                    if usar_twilio:
                        res = ligar_real(num, nome_func=nome, func_id=fid)
                        print(f"[UI-DEBUG] Chamada Twilio finalizada com status: {res}")
                        self._log(f"Teste Twilio concluído: {res}")
                    else:
                        ok = wa_ligar(num, func_id=fid, nome_func=nome)
                        if ok:
                            print(f"[UI-DEBUG] Chamada WhatsApp acionada com sucesso")
                        else:
                            print(f"[UI-DEBUG] FALHA ao acionar chamada WhatsApp")
                except Exception as e_ui:
                    print(f"[UI-DEBUG] ERRO ao testar ligação: {e_ui}")
                    self._log(f"Erro no teste de ligação: {e_ui}")
            import threading
            threading.Thread(target=_thread_call, daemon=True).start()

        mk("Disparar Ciclo (Teste)", _disparar_manual, C_AMBER)
        mk("Ligar (Teste)", _ligar_teste, C_BLUE)
        # Mostra "Parar Ciclo" apenas se houver ciclo em andamento
        sk_atual = estado_funcionarios.get(fid, {}).get("status", "ocioso")
        if sk_atual in ("aguardando_1", "aguardando_2", "ultimo_aviso", "ligando"):
            mk_btn(bf, "⏹ Parar Ciclo", _parar_ciclo,
                   bg="#dc2626", w=22, pad_y=8).pack(fill="x", padx=20, pady=3)
        mk("Fechar", win.destroy, BG_CARD2)

    def alertar_sem_resposta(self, nome):
        self._log(f"{nome} NAO RESPONDEU. Ponto decrementado!")
        messagebox.showwarning("Sem Resposta",
            f"{nome} nao respondeu a nenhum chamado.\nPonto decrementado do ranking!")
        self.atualizar_status_painel()
        self._refresh_ranking()

    def _log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_alertas.configure(state="normal")
        self.log_alertas.insert("end", f"[{ts}] {msg}\n")
        self.log_alertas.see("end")
        self.log_alertas.configure(state="disabled")

    # ── HISTÓRICO ──────────────────────────────────────────────
    def _build_historico(self):
        pg = self._frames["historico"]
        hdr = self._header(pg, "Historico de Disparos", "Registro completo de envios e resultados.")
        mk_btn(hdr, "↻ Atualizar", self._refresh_historico, bg=BG_CARD2, pad_x=12).pack(side="right", pady=4)

        # ── Seção 1: Disparos enviados ────────────────────────────
        fr_disp = tk.Frame(pg, bg=BG_MAIN)
        fr_disp.pack(fill="both", expand=True, padx=28, pady=(14, 0))

        row_h1 = tk.Frame(fr_disp, bg=BG_MAIN)
        row_h1.pack(fill="x", pady=(0, 4))
        tk.Label(row_h1, text="📤  DISPAROS ENVIADOS", font=("Segoe UI", 9, "bold"),
                 bg=BG_MAIN, fg=ACCENT).pack(side="left")

        style = ttk.Style()
        style.configure("H.Treeview", background=BG_CARD, foreground=FG_WHITE,
                        fieldbackground=BG_CARD, font=("Segoe UI",9), rowheight=34)
        style.configure("H.Treeview.Heading", background=BG_CARD2, foreground=FG_GRAY,
                        font=("Segoe UI",8,"bold"), relief="flat")
        style.map("H.Treeview",
                  background=[("selected","#264f78")],
                  foreground=[("selected",FG_WHITE)])

        cols = ("data","func","etapa","status","msg","resposta")
        self.tree_hist = ttk.Treeview(fr_disp, columns=cols, show="headings",
                                      style="H.Treeview", height=8)
        cfg = {
            "data":  ("Data/Hora",         130, "center"),
            "func":  ("Funcionário",         130, "w"),
            "etapa": ("Etapa",               65,  "center"),
            "status":("Status",              100, "center"),
            "msg":   ("Mensagem Enviada",    180, "w"),
            "resposta":("Resposta Recebida 💬",240, "w"),
        }
        for col,(lbl,w,anc) in cfg.items():
            self.tree_hist.heading(col, text=lbl, anchor=anc)
            self.tree_hist.column(col, width=w, anchor=anc)
        sb1 = ttk.Scrollbar(fr_disp, orient="vertical", command=self.tree_hist.yview)
        self.tree_hist.configure(yscrollcommand=sb1.set)
        self.tree_hist.pack(side="left", fill="both", expand=True)
        sb1.pack(side="right", fill="y")

        # Tooltip de resposta completa ao passar o mouse
        self._tooltip_hist: Any = None
        def _on_hist_motion(event):
            row_id = self.tree_hist.identify_row(event.y)
            col_id = self.tree_hist.identify_column(event.x)
            if row_id and col_id == "#6":  # coluna resposta
                vals = self.tree_hist.item(row_id, "values")
                resp = vals[5] if len(vals) > 5 else ""
                resp_full = getattr(self, "_resp_full", {}).get(row_id, "")
                texto = resp_full or resp
                if texto and texto != "":
                    if self._tooltip_hist:
                        self._tooltip_hist.destroy()
                    tw = tk.Toplevel(self.root)
                    tw.wm_overrideredirect(True)
                    tw.wm_geometry(f"+{event.x_root+12}+{event.y_root+12}")
                    tk.Label(tw, text=texto, justify="left", background="#fffde7",
                             foreground="#1a1a1a", relief="solid", bd=1,
                             font=("Segoe UI",9), wraplength=420, padx=8, pady=6
                    ).pack()
                    self._tooltip_hist = tw
            else:
                if self._tooltip_hist:
                    self._tooltip_hist.destroy()
                    self._tooltip_hist = None
        def _on_hist_leave(event):
            if self._tooltip_hist:
                self._tooltip_hist.destroy()
                self._tooltip_hist = None
        self.tree_hist.bind("<Motion>", _on_hist_motion)
        self.tree_hist.bind("<Leave>", _on_hist_leave)

        # ── Separador ──────────────────────────────────
        sep(pg, BORDER).pack(fill="x", padx=28, pady=(10, 0))

        # ── Seção 2: Respostas recebidas ─────────────────────
        fr_resp = tk.Frame(pg, bg=BG_MAIN)
        fr_resp.pack(fill="both", expand=True, padx=28, pady=(8, 14))

        row_h2 = tk.Frame(fr_resp, bg=BG_MAIN)
        row_h2.pack(fill="x", pady=(0, 4))
        tk.Label(row_h2, text="📥  RESPOSTAS RECEBIDAS", font=("Segoe UI", 9, "bold"),
                 bg=BG_MAIN, fg=C_GREEN).pack(side="left")
        tk.Label(row_h2, text="  — últimas 1 000 por instância", font=("Segoe UI", 7),
                 bg=BG_MAIN, fg=FG_DIM).pack(side="left")

        style.configure("R.Treeview", background=BG_CARD, foreground=FG_WHITE,
                        fieldbackground=BG_CARD, font=("Segoe UI",9), rowheight=30)
        style.configure("R.Treeview.Heading", background=BG_CARD2, foreground=FG_GRAY,
                        font=("Segoe UI",8,"bold"), relief="flat")
        style.map("R.Treeview",
                  background=[("selected", "#0a1f13")],
                  foreground=[("selected", C_GREEN)])

        cols_r = ("data","nome","numero","texto","instancia")
        self.tree_resp = ttk.Treeview(fr_resp, columns=cols_r, show="headings",
                                      style="R.Treeview", height=8)
        cfg_r = {
            "data":("Data/Hora", 140), "nome":("Contato", 140),
            "numero":("Número", 120), "texto":("Mensagem Recebida", 350),
            "instancia":("Instância", 90)
        }
        for col,(lbl,w) in cfg_r.items():
            self.tree_resp.heading(col, text=lbl)
            self.tree_resp.column(col, width=w)
        sb2 = ttk.Scrollbar(fr_resp, orient="vertical", command=self.tree_resp.yview)
        self.tree_resp.configure(yscrollcommand=sb2.set)
        self.tree_resp.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")

        self._refresh_historico()
        self._refresh_respostas()

    def _refresh_historico(self):
        for i in self.tree_hist.get_children():
            self.tree_hist.delete(i)
        ETAPAS = {1:"1ª Msg",2:"2º Aviso",3:"Último Aviso",4:"Ligação"}
        # Cache de resposta completa para tooltip
        if not hasattr(self, "_resp_full"):
            self._resp_full: dict = {}
        else:
            self._resp_full.clear()
        for row in get_historico():
            data, nome, etapa, status, msg, resposta = row
            if resposta:
                # Preview: até 80 chars com reticencias
                resp_curta = ("\U0001f4ac " + resposta[:80] + ("..." if len(resposta) > 80 else ""))
                tag = ("respondeu",)
            elif status == "atendeu":
                resp_curta = "✅ ok"
                tag = ("respondeu",)
            else:
                resp_curta = "sem resposta"
                tag = ("sem_resposta",)
            iid = self.tree_hist.insert("","end",
                values=(data, nome, ETAPAS.get(etapa,etapa), status,
                        (msg or "")[:50], resp_curta),
                tags=tag)
            if resposta:
                self._resp_full[iid] = resposta
        self.tree_hist.tag_configure("respondeu", foreground=C_GREEN)
        self.tree_hist.tag_configure("sem_resposta", foreground=C_RED)

    def _refresh_respostas(self):
        """Recarrega a tabela de respostas recebidas."""
        for i in self.tree_resp.get_children():
            self.tree_resp.delete(i)
        for row in get_respostas():
            data, nome, numero, texto, instancia = row
            self.tree_resp.insert("", "end",
                values=(data, nome or "?", numero or "",
                        (texto or "")[:120], instancia),
                tags=("resp",))
        self.tree_resp.tag_configure("resp", foreground=C_GREEN)
    # ── RANKING ────────────────────────────────────────────────
    def _build_ranking(self):
        pg = self._frames["ranking"]
        hdr = self._header(pg, "Ranking de Atividade",
                           "Cada ausencia sem resposta desconta 1 ponto (max: 30).")
        mk_btn(hdr, "↻ Atualizar", self._refresh_ranking, bg=BG_CARD2, pad_x=12).pack(side="right", pady=4)

        canvas = tk.Canvas(pg, bg=BG_MAIN, highlightthickness=0)
        sb = ttk.Scrollbar(pg, orient="vertical", command=canvas.yview)
        self._rank_frame = tk.Frame(canvas, bg=BG_MAIN)

        self._rank_frame.bind("<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0,0), window=self._rank_frame, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True, padx=28, pady=14)
        sb.pack(side="right", fill="y")

        self._refresh_ranking()

    def _refresh_ranking(self):
        for w in self._rank_frame.winfo_children():
            w.destroy()
        funcs = get_funcionarios()
        for idx, func in enumerate(funcs):
            fid, nome, numero, dia, horario, pontos, ativo, h2, h3, hlig, dias_ativos = func
            cor = C_GREEN if pontos>=21 else (C_AMBER if pontos>=11 else C_RED)
            badge = "Excelente" if pontos>=21 else ("Regular" if pontos>=11 else "Crítico")

            card = tk.Frame(self._rank_frame, bg=BG_CARD, pady=10, padx=14)
            card.pack(fill="x", pady=4, padx=4)

            tk.Label(card, text=f"#{idx+1}", font=("Segoe UI",13,"bold"),
                     bg=BG_CARD, fg=FG_DIM, width=4).pack(side="left")

            info = tk.Frame(card, bg=BG_CARD)
            info.pack(side="left", fill="x", expand=True, padx=8)
            tk.Label(info, text=nome, font=("Segoe UI",10,"bold"),
                     bg=BG_CARD, fg=FG_WHITE, anchor="w").pack(fill="x")
            # Barra de progresso
            bar_bg = tk.Frame(info, bg=BORDER, height=6)
            bar_bg.pack(fill="x", pady=3)
            pct = pontos / 30
            bar_fill = tk.Frame(bar_bg, bg=cor, height=6)
            bar_fill.place(x=0, y=0, relheight=1, relwidth=pct)

            right = tk.Frame(card, bg=BG_CARD)
            right.pack(side="right")
            d = dot(right, cor, 10)
            d.pack(side="left", padx=4)
            tk.Label(right, text=f"{badge}  ", font=("Segoe UI",8), bg=BG_CARD, fg=cor).pack(side="left")
            tk.Label(right, text=f"{pontos}/30", font=("Segoe UI",14,"bold"),
                     bg=BG_CARD, fg=cor).pack(side="left", padx=8)

    # ── FUNCIONARIOS ──────────────────────────────────────────────────
    def _build_funcionarios(self):
        pg = self._frames["funcionarios"]
        self._header(pg, "Funcionarios", "Cadastro e gestao de funcionarios monitorados.")

        main = tk.Frame(pg, bg=BG_MAIN)
        main.pack(fill="both", expand=True, padx=28, pady=14)

        # ── FORMULARIO ────────────────────────────────────────
        form = tk.Frame(main, bg=BG_CARD, padx=18, pady=14)
        form.pack(fill="x", pady=(0,12))
        tk.Label(form, text="Cadastro / Edicao", font=("Segoe UI",9,"bold"),
                 bg=BG_CARD, fg=FG_GRAY).pack(anchor="w", pady=(0,8))

        # Linha 1: Nome + Numero
        r1 = tk.Frame(form, bg=BG_CARD)
        r1.pack(fill="x", pady=(0,6))
        for lbl, attr, w in [("Nome:","entry_nome",28),("Numero (+5511...):","entry_numero",22)]:
            tk.Label(r1, text=lbl, font=("Segoe UI",8), bg=BG_CARD, fg=FG_GRAY).pack(side="left")
            e = tk.Entry(r1, bg=BG_INPUT, fg=FG_WHITE, insertbackground=FG_WHITE,
                         font=("Segoe UI",9), relief="flat", width=w)
            e.pack(side="left", padx=(4,18))
            setattr(self, attr, e)

        # Linha 2.5: Tipo de Escala
        r_tipo = tk.Frame(form, bg=BG_CARD)
        r_tipo.pack(fill="x", pady=(4,2))
        tk.Label(r_tipo, text="Tipo de Escala:", font=("Segoe UI",8), bg=BG_CARD, fg=FG_GRAY).pack(side="left")
        
        self.cb_tipo_escala = ttk.Combobox(r_tipo, values=[
            "Semanal Fixa", 
            "Escala 12x36 (Dia sim/Não)",
            "Escala 6x1 (6 Trabalha / 1 Folga)",
            "Escala 5x2 (5 Trabalha / 2 Folgas)"
        ], state="readonly", width=34)
        self.cb_tipo_escala.set("Semanal Fixa")
        self.cb_tipo_escala.pack(side="left", padx=(4,10))

        # Container para as opções
        self.fr_opcoes_escala = tk.Frame(form, bg=BG_CARD)
        self.fr_opcoes_escala.pack(fill="x", pady=(2,6))

        # --- Opção 1: Semanal Fixa
        self.fr_semanal = tk.Frame(self.fr_opcoes_escala, bg=BG_CARD)
        tk.Label(self.fr_semanal, text="Dias ativos:", font=("Segoe UI",8), bg=BG_CARD, fg=FG_GRAY).pack(side="left")

        self._dias_btns = {}
        self._dias_vars = {}

        def _toggle_dia(sigla):
            ativo = not self._dias_vars.get(sigla, False)
            self._dias_vars[sigla] = ativo
            self._dias_btns[sigla].config(bg=C_BLUE if ativo else BG_CARD2, fg=FG_WHITE)

        def _todos_dias():
            algum = any(self._dias_vars.values())
            for sig in _SIGLAS_DIAS:
                self._dias_vars[sig] = not algum
                self._dias_btns[sig].config(bg=C_BLUE if not algum else BG_CARD2, fg=FG_WHITE)

        frame_dias = tk.Frame(self.fr_semanal, bg=BG_CARD)
        frame_dias.pack(side="left", padx=8)
        for sigla in _SIGLAS_DIAS:
            self._dias_vars[sigla] = False
            btn = tk.Button(
                frame_dias, text=sigla, font=("Segoe UI",8,"bold"),
                bg=BG_CARD2, fg=FG_GRAY, relief="flat", bd=0,
                padx=8, pady=4, cursor="hand2",
                command=lambda s=sigla: _toggle_dia(s)
            )
            btn.pack(side="left", padx=2)
            self._dias_btns[sigla] = btn

        tk.Button(frame_dias, text="Todos", font=("Segoe UI",7), relief="flat",
                  bg=BG_CARD2, fg=FG_GRAY, padx=6, pady=4, cursor="hand2",
                  command=_todos_dias).pack(side="left", padx=(8,0))

        # --- Opção 2: Escalas Rotativas
        self.fr_12x36 = tk.Frame(self.fr_opcoes_escala, bg=BG_CARD)
        tk.Label(self.fr_12x36, text="Data Padrão (Dia Ciclo 1):", font=("Segoe UI",8), bg=BG_CARD, fg=FG_GRAY).pack(side="left")
        self.entry_data_base = tk.Entry(self.fr_12x36, bg=BG_INPUT, fg=FG_WHITE, insertbackground=FG_WHITE,
                                        font=("Segoe UI",9), relief="flat", width=12, justify="center")
        self.entry_data_base.pack(side="left", padx=(4,8), ipady=3)
        tk.Label(self.fr_12x36, text="Ex: DD/MM/AAAA", font=("Segoe UI",7), bg=BG_CARD, fg=FG_DIM).pack(side="left")

        def _on_tipo_change(event=None):
            tipo = self.cb_tipo_escala.get()
            self.fr_semanal.pack_forget()
            self.fr_12x36.pack_forget()
            if "Escala" in tipo:
                self.fr_12x36.pack(fill="x", anchor="w")
                if not self.entry_data_base.get():
                    self.entry_data_base.insert(0, datetime.now().strftime("%d/%m/%Y"))
            else:
                self.fr_semanal.pack(fill="x", anchor="w")

        self.cb_tipo_escala.bind("<<ComboboxSelected>>", _on_tipo_change)
        _on_tipo_change()

        # Botoes Salvar / Excluir / Novo
        btns = tk.Frame(form, bg=BG_CARD)
        btns.pack(anchor="w", pady=(4,0))
        mk_btn(btns, "Salvar",         self._salvar_func,              bg=C_BLUE).pack(side="left", padx=4)
        mk_btn(btns, "Excluir",        self._excluir_func,             bg=C_RED).pack(side="left", padx=4)
        mk_btn(btns, "Novo",           self._limpar_form_func,         bg=BG_CARD2).pack(side="left", padx=4)

        # ── LISTA ──────────────────────────────────────────────
        fr = tk.Frame(main, bg=BG_MAIN)
        fr.pack(fill="both", expand=True)
        style = ttk.Style()
        style.configure("F.Treeview", background=BG_CARD, foreground=FG_WHITE,
                        fieldbackground=BG_CARD, font=("Segoe UI",9), rowheight=30)
        style.configure("F.Treeview.Heading", background=BG_CARD2, foreground=FG_GRAY,
                        font=("Segoe UI",8,"bold"), relief="flat")

        cols = ("id","nome","numero","dia","pontos")
        self.tree_funcs = ttk.Treeview(fr, columns=cols, show="headings", style="F.Treeview")
        cfg = {"id":("#",36),"nome":("Nome",150),"numero":("Número",130),
               "dia":("Dias",90),"pontos":("Pts",48)}
        for col,(lbl,w) in cfg.items():
            self.tree_funcs.heading(col,text=lbl)
            self.tree_funcs.column(col,width=w,anchor="center")
        sb = ttk.Scrollbar(fr, orient="vertical", command=self.tree_funcs.yview)
        self.tree_funcs.configure(yscrollcommand=sb.set)
        self.tree_funcs.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree_funcs.bind("<<TreeviewSelect>>", self._carregar_func_form)
        self._refresh_funcs()

    def _gerar_horarios_aleatorios(self):
        """Gera horarios aleatorios para 2a, 3a msg e ligacao com base na 1a msg."""
        from datetime import datetime, timedelta
        h1 = self.entry_horario.get().strip()
        if not h1 or ':' not in h1:
            messagebox.showwarning("Atencao", "Preencha o horario da 1a msg primeiro!")
            return
        try:
            base = datetime.strptime(h1, "%H:%M")
        except ValueError:
            messagebox.showwarning("Atencao", "Formato invalido! Use HH:MM")
            return

        h2 = base + timedelta(minutes=random.randint(25, 40))
        h3 = h2  + timedelta(minutes=random.randint(15, 25))
        hl = h3  + timedelta(minutes=random.randint(10, 20))

        for entry, val in [
            (self.entry_hora_msg2,    h2.strftime("%H:%M")),
            (self.entry_hora_msg3,    h3.strftime("%H:%M")),
            (self.entry_hora_ligacao, hl.strftime("%H:%M")),
        ]:
            entry.delete(0, "end")
            entry.insert(0, val)

    def _dias_para_json(self):
        """Retorna JSON string dos dias ativos selecionados ou config da escala."""
        tipo = self.cb_tipo_escala.get()
        dt = self.entry_data_base.get().strip()
        if "12x36" in tipo:
            return json.dumps({"tipo": "escala_12x36", "data_base": dt})
        elif "6x1" in tipo:
            return json.dumps({"tipo": "escala_6x1", "data_base": dt})
        elif "5x2" in tipo:
            return json.dumps({"tipo": "escala_5x2", "data_base": dt})
        else:
            selecionados = [s for s in _SIGLAS_DIAS if self._dias_vars.get(s)]
            return json.dumps({"tipo": "semanal", "dias": selecionados}) if selecionados else ''

    def _json_para_dias(self, dias_ativos):
        """Carrega JSON de dias nos botoes toggle e inputs."""
        for s in _SIGLAS_DIAS:
            self._dias_vars[s] = False
            self._dias_btns[s].config(bg=BG_CARD2, fg=FG_GRAY)
        self.entry_data_base.delete(0, "end")
        self.cb_tipo_escala.set("Semanal Fixa")

        if dias_ativos:
            try:
                dados = json.loads(dias_ativos)
                if isinstance(dados, dict):
                    tipo = dados.get("tipo", "semanal")
                    if tipo in ("escala_12x36", "escala_6x1", "escala_5x2"):
                        if tipo == "escala_12x36": val = "Escala 12x36 (Dia sim/Não)"
                        elif tipo == "escala_6x1": val = "Escala 6x1 (6 Trabalha / 1 Folga)"
                        else: val = "Escala 5x2 (5 Trabalha / 2 Folgas)"
                        self.cb_tipo_escala.set(val)
                        self.entry_data_base.insert(0, dados.get("data_base", ""))
                    else:
                        for s in dados.get("dias", []):
                            key = str(s)
                            if key in self._dias_btns:
                                self._dias_vars[key] = True
                                self._dias_btns[key].config(bg=C_BLUE, fg=FG_WHITE)
                elif isinstance(dados, list):
                    for s in dados:
                        key = str(s)
                        if key in self._dias_btns:
                            self._dias_vars[key] = True
                            self._dias_btns[key].config(bg=C_BLUE, fg=FG_WHITE)
            except:
                pass
        self.cb_tipo_escala.event_generate("<<ComboboxSelected>>")

    def _desc_dias(self, dias_ativos):
        """Texto resumido dos dias ativos para exibir na lista."""
        if not dias_ativos:
            return "Todos"
        try:
            dados = json.loads(dias_ativos)
            if isinstance(dados, dict):
                tipo = dados.get("tipo", "semanal")
                if tipo in ("escala_12x36", "escala_6x1", "escala_5x2"):
                    dt = dados.get("data_base", "")
                    if "-" in dt:
                        dt = "/".join(dt.split("-")[::-1][:2])
                    elif "/" in dt:
                        dt = "/".join(dt.split("/")[:2])
                    
                    if tipo == "escala_12x36": t_str = "12x36"
                    elif tipo == "escala_6x1": t_str = "6x1"
                    else: t_str = "5x2"
                    return f"{t_str} ({dt})"
                else:
                    lst = dados.get("dias", [])
                    return "/".join(lst) if lst else "Todos"
            elif isinstance(dados, list):
                return "/".join(dados) if dados else "Todos"
        except:
            return "?"
        return "?"

    def _refresh_funcs(self):
        for i in self.tree_funcs.get_children(): self.tree_funcs.delete(i)
        for f in get_funcionarios():
            fid,nome,numero,dia,horario,pontos,ativo,h2,h3,hlig,dias_ativos = f
            desc_dias = self._desc_dias(dias_ativos)
            self.tree_funcs.insert("","end",iid=str(fid),
                values=(fid, nome, numero, desc_dias, pontos))

    def _carregar_func_form(self, event):
        sel = self.tree_funcs.selection()
        if not sel: return
        fid = int(sel[0])
        # Vai buscar direto do banco para ter todos os campos novos
        conn = conectar(); cur = conn.cursor()
        cur.execute("""SELECT nome,numero,dia_ronda,horario_ronda,
                      hora_msg2,hora_msg3,hora_ligacao,dias_ativos
                      FROM funcionarios WHERE id=?""", (fid,))
        row = cur.fetchone(); conn.close()
        if not row: return
        nome,numero,dia,horario,h2,h3,hlig,dias_ativos = row
        self._func_edit_id = fid
        self.entry_nome.delete(0,"end");         self.entry_nome.insert(0, nome)
        self.entry_numero.delete(0,"end");       self.entry_numero.insert(0, numero)
        self._json_para_dias(dias_ativos or '')

    def _salvar_func(self):
        nome    = self.entry_nome.get().strip()
        numero  = self.entry_numero.get().strip()
        dias_j  = self._dias_para_json()
        if not nome or not numero:
            messagebox.showwarning("Atencao", "Preencha Nome e Numero!"); return
        salvar_funcionario(nome, numero, 'Todos os dias', '',
                           self._func_edit_id, '', '', '', dias_j)
        self._limpar_form_func()
        self._refresh_funcs()
        self.atualizar_status_painel()
        messagebox.showinfo("OK", "Funcionario salvo!")

    def _excluir_func(self):
        sel = self.tree_funcs.selection()
        if not sel: return
        if messagebox.askyesno("Confirmar", "Excluir este funcionario?"):
            excluir_funcionario(int(sel[0]))
            self._limpar_form_func()
            self._refresh_funcs()
            self.atualizar_status_painel()

    def _limpar_form_func(self):
        self._func_edit_id = None
        for e in (self.entry_nome, self.entry_numero):
            e.delete(0, "end")
        # Desmarca todos os dias
        for sig in _SIGLAS_DIAS:
            self._dias_vars[sig] = False
            self._dias_btns[sig].config(bg=BG_CARD2, fg=FG_GRAY)

    # ── MENSAGENS ──────────────────────────────────────────────
    def _build_mensagens(self):
        pg = self._frames["mensagens"]
        self._header(pg, "Mensagens", "Edite os textos enviados em cada etapa da escalada.")

        main = tk.Frame(pg, bg=BG_MAIN)
        main.pack(fill="both", expand=True, padx=28, pady=14)

        form = tk.Frame(main, bg=BG_CARD, padx=18, pady=14)
        form.pack(fill="x", pady=(0,12))

        r1 = tk.Frame(form, bg=BG_CARD)
        r1.pack(fill="x", pady=(0,6))
        tk.Label(r1, text="Tipo:", font=("Segoe UI",8), bg=BG_CARD, fg=FG_GRAY).pack(side="left")
        self.cb_tipo_msg = ttk.Combobox(r1, values=["inicial","segundo_aviso","ultimo_aviso"],
                                         state="readonly", width=22)
        self.cb_tipo_msg.set("inicial")
        self.cb_tipo_msg.pack(side="left", padx=8)

        tk.Label(form, text="Use {nome} para inserir o nome do funcionário:",
                 font=("Segoe UI",8), bg=BG_CARD, fg=FG_GRAY).pack(anchor="w", pady=(0,4))
        self.txt_msg = scrolledtext.ScrolledText(
            form, height=5, bg=BG_INPUT, fg=FG_WHITE,
            insertbackground=FG_WHITE, font=("Segoe UI",9), relief="flat")
        self.txt_msg.pack(fill="x")

        btns = tk.Frame(form, bg=BG_CARD)
        btns.pack(anchor="w", pady=(8,0))
        mk_btn(btns, "Salvar",  self._salvar_msg,     bg=C_BLUE).pack(side="left", padx=4)
        mk_btn(btns, "Excluir", self._excluir_msg,    bg=C_RED).pack(side="left", padx=4)
        mk_btn(btns, "Nova",    self._limpar_form_msg, bg=BG_CARD2).pack(side="left", padx=4)

        fr = tk.Frame(main, bg=BG_MAIN)
        fr.pack(fill="both", expand=True)
        style = ttk.Style()
        style.configure("M.Treeview", background=BG_CARD, foreground=FG_WHITE,
                        fieldbackground=BG_CARD, font=("Segoe UI",9), rowheight=30)
        style.configure("M.Treeview.Heading", background=BG_CARD2, foreground=FG_GRAY,
                        font=("Segoe UI",8,"bold"), relief="flat")

        cols = ("id","tipo","texto")
        self.tree_msgs = ttk.Treeview(fr, columns=cols, show="headings", style="M.Treeview")
        cfg = {"id":("#",40),"tipo":("Tipo",130),"texto":("Texto",520)}
        for col,(lbl,w) in cfg.items():
            self.tree_msgs.heading(col,text=lbl)
            self.tree_msgs.column(col,width=w)
        sb = ttk.Scrollbar(fr, orient="vertical", command=self.tree_msgs.yview)
        self.tree_msgs.configure(yscrollcommand=sb.set)
        self.tree_msgs.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree_msgs.bind("<<TreeviewSelect>>", self._carregar_msg_form)
        self._refresh_msgs()

    def _refresh_msgs(self):
        for i in self.tree_msgs.get_children(): self.tree_msgs.delete(i)
        cor_map = {"inicial":C_GREEN,"segundo_aviso":C_AMBER,"ultimo_aviso":C_RED}
        for mid,texto,tipo in get_all_mensagens():
            self.tree_msgs.insert("","end",iid=str(mid),
                values=(mid,tipo,texto[:90]+("…" if len(texto)>90 else "")),
                tags=(f"t{mid}",))
            self.tree_msgs.tag_configure(f"t{mid}", foreground=cor_map.get(tipo,FG_WHITE))

    def _carregar_msg_form(self, event):
        sel = self.tree_msgs.selection()
        if not sel: return
        mid = int(sel[0])
        conn = conectar(); c = conn.cursor()
        c.execute("SELECT texto,tipo FROM mensagens WHERE id=?", (mid,))
        row = c.fetchone(); conn.close()
        if row:
            self._msg_edit_id = mid
            self.txt_msg.delete("1.0","end")
            self.txt_msg.insert("1.0", row[0])
            self.cb_tipo_msg.set(row[1])

    def _salvar_msg(self):
        texto = self.txt_msg.get("1.0","end").strip()
        tipo  = self.cb_tipo_msg.get()
        if not texto:
            messagebox.showwarning("Atenção","Digite o texto!"); return
        salvar_mensagem(texto, tipo, self._msg_edit_id)
        self._limpar_form_msg()
        self._refresh_msgs()
        messagebox.showinfo("OK", "Mensagem salva!")

    def _excluir_msg(self):
        sel = self.tree_msgs.selection()
        if not sel: return
        if messagebox.askyesno("Confirmar","Excluir esta mensagem?"):
            excluir_mensagem(int(sel[0]))
            self._limpar_form_msg()
            self._refresh_msgs()

    def _limpar_form_msg(self):
        self._msg_edit_id = None
        self.txt_msg.delete("1.0","end")
        self.cb_tipo_msg.set("inicial")

    # ── CONFIG WHATSAPP ────────────────────────────────────────────────────
    def _build_wa_config(self):
        pg = self._frames["wa_config"]
        self._header(pg, "Config WhatsApp",
                     "Gerencie o numero de envio e a conexao com o WhatsApp Web.")

        main = tk.Frame(pg, bg=BG_MAIN)
        main.pack(fill="both", expand=True, padx=28, pady=14)

        # ── Card de status ───────────────────────────────────────────
        card_s = tk.Frame(main, bg=BG_CARD, padx=20, pady=16)
        card_s.pack(fill="x", pady=(0,12))
        tk.Label(card_s, text="STATUS DA CONEXAO", font=("Segoe UI",7,"bold"),
                 bg=BG_CARD, fg=FG_DIM).pack(anchor="w")

        row_st = tk.Frame(card_s, bg=BG_CARD)
        row_st.pack(anchor="w", pady=(8,0))
        self._lbl_wa_status = tk.Label(row_st, text="Verificando...",
                                       font=("Segoe UI",13,"bold"),
                                       bg=BG_CARD, fg=C_AMBER)
        self._lbl_wa_status.pack(side="left")

        row_num = tk.Frame(card_s, bg=BG_CARD)
        row_num.pack(anchor="w", pady=(4,0))
        tk.Label(row_num, text="Numero conectado: ", font=("Segoe UI",9),
                 bg=BG_CARD, fg=FG_GRAY).pack(side="left")
        self._lbl_wa_numero = tk.Label(row_num, text="-",
                                       font=("Segoe UI",9,"bold"),
                                       bg=BG_CARD, fg=FG_WHITE)
        self._lbl_wa_numero.pack(side="left")

        btn_row = tk.Frame(card_s, bg=BG_CARD)
        btn_row.pack(anchor="w", pady=(12,0))
        mk_btn(btn_row, "↻ Atualizar Status",
               self._wa_refresh_status, bg=BG_CARD2, pad_x=12).pack(side="left", padx=(0,8))
        mk_btn(btn_row, "Trocar Numero / Desconectar",
               self._wa_trocar_numero, bg=C_RED, pad_x=12).pack(side="left")

        # ── QR Code ────────────────────────────────────────────────
        card_qr = tk.Frame(main, bg=BG_CARD, padx=20, pady=16)
        card_qr.pack(fill="x", pady=(0,12))
        tk.Label(card_qr, text="QR CODE", font=("Segoe UI",7,"bold"),
                 bg=BG_CARD, fg=FG_DIM).pack(anchor="w")
        tk.Label(card_qr,
                 text="Quando o status for 'Aguardando QR', escaneie o codigo abaixo com o\n"
                      "WhatsApp do numero que deseja usar para os envios.",
                 font=("Segoe UI",8), bg=BG_CARD, fg=FG_GRAY,
                 justify="left").pack(anchor="w", pady=(4,8))
        self._lbl_qr = tk.Label(card_qr, text="[ QR aparecera aqui ]",
                                  font=("Consolas",9), bg=BG_CARD, fg=FG_DIM)
        self._lbl_qr.pack(anchor="w")
        mk_btn(card_qr, "↻ Atualizar QR",
               self._wa_refresh_qr, bg=BG_CARD2, pad_x=10).pack(anchor="w", pady=(8,0))

        # ── Card Ligação Real (Twilio) ─────────────────────────────────
        card_tw = tk.Frame(main, bg=BG_CARD, padx=20, pady=16)
        card_tw.pack(fill="x", pady=(0,12))

        # Cabeçalho
        tw_hdr = tk.Frame(card_tw, bg=BG_CARD)
        tw_hdr.pack(fill="x")
        tk.Label(tw_hdr, text="📞 LIGAÇÃO REAL (TWILIO)",
                 font=("Segoe UI", 7, "bold"), bg=BG_CARD, fg=FG_DIM).pack(side="left")
        self._lbl_twilio_status = tk.Label(
            tw_hdr,
            text="✅ Configurado" if twilio_configurado() else "⚠ Não configurado",
            font=("Segoe UI", 7, "bold"), bg=BG_CARD,
            fg=C_GREEN if twilio_configurado() else C_AMBER
        )
        self._lbl_twilio_status.pack(side="right")

        tk.Label(card_tw,
                 text="Quando configurado, a Etapa 4 fará uma ligação telefônica real via Twilio\n"
                      "em vez de usar o WhatsApp. Crie uma conta em twilio.com (gratuito para testes).",
                 font=("Segoe UI", 8), bg=BG_CARD, fg=FG_GRAY,
                 justify="left").pack(anchor="w", pady=(6, 10))

        # Campos — busca valores salvos
        _cfg_tw = _carregar_twilio_cfg()
        fields_tw = [
            ("Account SID:",   "_tw_sid",     _cfg_tw.get("account_sid", ""),    40),
            ("Auth Token:",     "_tw_token",   _cfg_tw.get("auth_token", ""),     40),
            ("Número Origem:",  "_tw_from",    _cfg_tw.get("from_number", ""),    20),
            ("Timeout (seg):",  "_tw_timeout", str(_cfg_tw.get("ring_timeout", 20)), 8),
        ]
        for lbl_txt, attr, val_ini, w_entry in fields_tw:
            row = tk.Frame(card_tw, bg=BG_CARD)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=lbl_txt, font=("Segoe UI", 8),
                     bg=BG_CARD, fg=FG_GRAY, width=14, anchor="w").pack(side="left")
            e = tk.Entry(row, bg=BG_INPUT, fg=FG_WHITE, insertbackground=FG_WHITE,
                         font=("Segoe UI", 9), relief="flat", width=w_entry,
                         show="*" if "token" in attr.lower() or "sid" in attr.lower() else "")
            e.insert(0, val_ini)
            e.pack(side="left", padx=(4, 0), ipady=3)
            setattr(self, attr, e)

        tk.Label(card_tw,
                 text="  Ex. número: +12125551234  |  Timeout: cada 5s ≈ 1 toque",
                 font=("Segoe UI", 7), bg=BG_CARD, fg=FG_DIM).pack(anchor="w", pady=(2, 6))

        def _salvar_twilio():
            cfg = {
                "account_sid":  self._tw_sid.get().strip(),
                "auth_token":   self._tw_token.get().strip(),
                "from_number":  self._tw_from.get().strip(),
                "ring_timeout": int(self._tw_timeout.get().strip() or "20"),
            }
            _salvar_twilio_cfg(cfg)
            ok = twilio_configurado()
            try:
                self._lbl_twilio_status.config(
                    text="✅ Configurado" if ok else "⚠ Não configurado",
                    fg=C_GREEN if ok else C_AMBER
                )
            except Exception:
                pass
            messagebox.showinfo("Twilio", "Configuração salva!" if ok
                                else "Salvo, mas credenciais incompletas.")

        mk_btn(card_tw, "💾 Salvar Configuração Twilio", _salvar_twilio,
               bg=C_BLUE, pad_x=14, pad_y=7).pack(anchor="w")

        # Auto-refresh ao abrir a pagina
        self._wa_refresh_status()

    def _wa_refresh_status(self):
        """Consulta status do wa-server e atualiza labels."""
        def _fetch():
            s = wa_status()
            estado  = s.get("estado", "desconectado")
            numero  = s.get("numero") or "-"
            if estado == "conectado":
                cor, txt = C_GREEN, "✅ Conectado"
            elif estado == "qr_pendente":
                cor, txt = C_AMBER, "⏳ Aguardando QR Code"
            else:
                cor, txt = C_RED, "❌ Desconectado"
            self.root.after(0, lambda: [
                self._lbl_wa_status.config(text=txt, fg=cor),
                self._lbl_wa_numero.config(text=numero)
            ])
        threading.Thread(target=_fetch, daemon=True).start()

    def _wa_refresh_qr(self):
        """Busca QR code do wa-server e exibe como imagem na tela."""
        def _fetch():
            # Tenta /qr primeiro, fallback para /status
            resp = _wa_get("/qr")
            if not resp:
                resp = wa_status()

            estado = resp.get("estado", "desconectado")
            b64_url = resp.get("qr_base64")

            if estado == "conectado":
                self.root.after(0, lambda: self._lbl_qr.config(
                    image="", text="✅ WhatsApp já conectado!"))
                return

            if b64_url:
                try:
                    # Extrai só o base64 puro (remove 'data:image/png;base64,')
                    b64_puro = b64_url.split(",", 1)[-1].strip()
                    img = tk.PhotoImage(data=b64_puro)
                    # Guarda referência para evitar GC
                    self._qr_photo = img
                    def _apply_qr(photo=img):
                        self._lbl_qr.config(image=photo, text="")
                        self._lbl_qr.image = photo  # type: ignore — evita GC
                    self.root.after(0, _apply_qr)
                except Exception as e:
                    self.root.after(0, lambda: self._lbl_qr.config(
                        image="", text=f"QR gerado! Escaneie com o WhatsApp > Aparelhos > Conectar\n({e})"))
            else:
                msg = "QR não disponível ainda. Aguarde o servidor inicializar..."
                self.root.after(0, lambda: self._lbl_qr.config(image="", text=msg))

        threading.Thread(target=_fetch, daemon=True).start()

    def _wa_trocar_numero(self):
        """Desconecta sessao atual para trocar o numero de envio."""
        ok = messagebox.askyesno(
            "Trocar Numero",
            "Isso vai DESCONECTAR o numero atual e apagar a sessao salva.\n"
            "Um novo QR Code sera gerado para voce escanear com o novo numero.\n\n"
            "Deseja continuar?"
        )
        if not ok:
            return
        def _do():
            resp = wa_desconectar()
            if resp and resp.get("ok"):
                self.root.after(0, lambda: [
                    self._log("[WA] Sessao desconectada. Novo QR em instantes..."),
                    self._lbl_wa_status.config(text="⏳ Aguardando QR Code", fg=C_AMBER),
                    self._lbl_wa_numero.config(text="-"),
                    messagebox.showinfo("OK", "Sessao encerrada!\nAcesse a aba Config WhatsApp "
                                             "e clique em 'Atualizar QR' para escanear o novo numero.")
                ])
            else:
                self.root.after(0, lambda: messagebox.showerror(
                    "Erro", "Nao foi possivel desconectar. O wa-server.js esta rodando?"))
        threading.Thread(target=_do, daemon=True).start()

    # ── INSTÂNCIAS ─────────────────────────────────────────────────────────────
    def _build_instancias(self):
        pg = self._frames["instancias"]
        hdr = self._header(pg, "Instâncias WhatsApp",
                           "Gerencie múltiplos números conectados. Cada instância é independente.")
        mk_btn(hdr, "+ Nova Instância", self._nova_instancia,
               bg=C_GREEN, pad_x=14).pack(side="right", pady=4)
        mk_btn(hdr, "↻ Atualizar", self._refresh_instancias,
               bg=BG_CARD2, pad_x=12).pack(side="right", pady=4, padx=(0,6))

        # Canvas scrollável para os cards
        self._inst_canvas = tk.Canvas(pg, bg=BG_MAIN, highlightthickness=0)
        sb_inst = ttk.Scrollbar(pg, orient="vertical", command=self._inst_canvas.yview)
        self._inst_grid = tk.Frame(self._inst_canvas, bg=BG_MAIN)
        self._inst_grid.bind(
            "<Configure>",
            lambda e: self._inst_canvas.configure(scrollregion=self._inst_canvas.bbox("all"))
        )
        self._inst_canvas.create_window((0, 0), window=self._inst_grid, anchor="nw")
        self._inst_canvas.configure(yscrollcommand=sb_inst.set)
        self._inst_canvas.pack(side="left", fill="both", expand=True, padx=28, pady=16)
        sb_inst.pack(side="right", fill="y")

        self._refresh_instancias()

    def _refresh_instancias(self):
        """Redesenha os cards de instâncias com status em tempo real."""
        for w in self._inst_grid.winfo_children():
            w.destroy()

        instancias = _carregar_instancias()
        ativa_id   = _instancia_ativa.get("id", 0)

        # Atualiza números conectados de forma assíncrona
        def _fetch_e_desenhar():
            statuses = {}
            for inst in instancias:
                try:
                    r = _requests.get(
                        f"http://127.0.0.1:{inst['porta']}/status", timeout=2)
                    if r.ok:
                        data = r.json()
                        statuses[inst["id"]] = data
                        # Atualiza número salvo se conectado
                        if data.get("estado") == "conectado" and data.get("numero"):
                            inst["numero"] = data["numero"]
                except Exception:
                    statuses[inst["id"]] = {"estado": "desconectado"}

            # Salva números atualizados
            _salvar_instancias(instancias)
            # Redesenha na thread principal
            try:
                self.root.after(0, lambda: self._desenhar_cards(instancias, statuses, ativa_id))
            except Exception:
                pass

        threading.Thread(target=_fetch_e_desenhar, daemon=True).start()
        # Desenha imediatamente com dados salvos (será atualizado quando _fetch terminar)
        statuses_cache = {}
        for inst in instancias:
            p = _wa_processos.get(inst["porta"])
            rodando = (p is not None and p.poll() is None)
            statuses_cache[inst["id"]] = {"estado": "rodando" if rodando else "desconectado"}
        self._desenhar_cards(instancias, statuses_cache, ativa_id)

    def _desenhar_cards(self, instancias, statuses, ativa_id):
        """Cria os cards visuais de cada instância no grid."""
        for w in self._inst_grid.winfo_children():
            w.destroy()

        cols = 3
        for idx, inst in enumerate(instancias):
            row_n = idx // cols
            col_n = idx % cols

            st = statuses.get(inst["id"], {})
            estado = st.get("estado", "desconectado")
            numero = st.get("numero") or inst.get("numero") or "—"
            nome_inst = inst.get("nome", f"Instância {inst['id']}")
            is_ativa = (inst["id"] == ativa_id)

            # Cor de status
            if estado == "conectado":
                cor_st = C_GREEN; txt_st = "● Conectado"; nome_num = numero
            elif estado in ("inicializando", "autenticando", "qr_pendente"):
                cor_st = C_AMBER; txt_st = "⏳ Aguardando QR"; nome_num = "—"
            else:
                cor_st = FG_DIM; txt_st = "○ Desconectado"; nome_num = inst.get("numero") or "—"

            # Card externo — borda accent se ativa
            borda_cor = ACCENT if is_ativa else BORDER
            card_outer = tk.Frame(self._inst_grid, bg=borda_cor)
            card_outer.grid(row=row_n, column=col_n, padx=10, pady=10, sticky="nsew")
            card_inner = tk.Frame(card_outer, bg=BG_CARD, padx=18, pady=16)
            card_inner.pack(fill="both", expand=True, padx=2 if is_ativa else 1,
                            pady=2 if is_ativa else 1)

            # Badge "ATIVA"
            if is_ativa:
                badge_f = tk.Frame(card_inner, bg=ACCENT)
                badge_f.pack(anchor="e")
                tk.Label(badge_f, text=" ATIVA ", font=("Segoe UI", 6, "bold"),
                         bg=ACCENT, fg=FG_WHITE, padx=4, pady=1).pack()

            # Ícone + Nome
            top_row = tk.Frame(card_inner, bg=BG_CARD)
            top_row.pack(fill="x", pady=(4, 2))
            ic = tk.Canvas(top_row, width=18, height=22, bg=BG_CARD, highlightthickness=0)
            ic.create_polygon(10,1, 4,12, 9,12, 6,21, 16,8, 10,8, 14,1,
                              fill=cor_st, outline="")
            ic.pack(side="left", padx=(0, 6))
            tk.Label(top_row, text=nome_inst, font=("Segoe UI", 11, "bold"),
                     bg=BG_CARD, fg=FG_WHITE).pack(side="left")

            # Número
            tk.Label(card_inner, text=nome_num, font=("Segoe UI", 9),
                     bg=BG_CARD, fg=FG_GRAY).pack(anchor="w", pady=(0, 4))

            # Status
            st_row = tk.Frame(card_inner, bg=BG_CARD)
            st_row.pack(anchor="w", pady=(0, 12))
            tk.Label(st_row, text=txt_st, font=("Segoe UI", 8, "bold"),
                     bg=BG_CARD, fg=cor_st).pack(side="left")
            tk.Label(st_row, text=f"  :{inst['porta']}", font=("Segoe UI", 7),
                     bg=BG_CARD, fg=FG_DIM).pack(side="left")

            # Botões
            btn_row = tk.Frame(card_inner, bg=BG_CARD)
            btn_row.pack(fill="x")

            if not is_ativa:
                mk_btn(btn_row, "Abrir",
                       lambda i=dict(inst): self._ativar_instancia(i),
                       bg=C_BLUE, pad_x=10, pad_y=6).pack(side="left", padx=(0, 4))

            mk_btn(btn_row, "QR",
                   lambda i=dict(inst): self._abrir_qr_instancia(i),
                   bg=BG_CARD2, pad_x=10, pad_y=6).pack(side="left", padx=(0, 4))

            mk_btn(btn_row, "✏",
                   lambda i=dict(inst): self._renomear_instancia(i),
                   bg=BG_CARD2, pad_x=8, pad_y=6).pack(side="left", padx=(0, 4))

            if inst["id"] != 0:  # não permite excluir instância principal
                mk_btn(btn_row, "✕",
                       lambda i=dict(inst): self._excluir_instancia(i),
                       bg=C_RED, pad_x=8, pad_y=6).pack(side="left")

        # Botão "+ Nova Instância" como último card
        row_n = len(instancias) // cols
        col_n = len(instancias) % cols
        add_card = tk.Frame(self._inst_grid, bg=BORDER)
        add_card.grid(row=row_n, column=col_n, padx=10, pady=10, sticky="nsew")
        add_inner = tk.Frame(add_card, bg=BG_CARD2, padx=18, pady=24, cursor="hand2")
        add_inner.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(add_inner, text="+", font=("Segoe UI", 28, "bold"),
                 bg=BG_CARD2, fg=FG_DIM).pack()
        tk.Label(add_inner, text="Nova Instância", font=("Segoe UI", 9),
                 bg=BG_CARD2, fg=FG_DIM).pack()
        add_inner.bind("<Button-1>", lambda e: self._nova_instancia())
        for w in add_inner.winfo_children():
            w.bind("<Button-1>", lambda e: self._nova_instancia())

        # Configura colunas para crescimento igual
        for c in range(cols):
            self._inst_grid.grid_columnconfigure(c, weight=1, minsize=240)

    def _renomear_instancia(self, inst: dict):
        """Abre dialog para editar o nome da instância."""
        win = tk.Toplevel(self.root)
        win.title("Renomear Instância")
        win.configure(bg=BG_CARD)
        win.geometry("340x160")
        win.resizable(False, False)
        win.grab_set()

        tk.Label(win, text=f"✏  Renomear instância #{inst['id']}",
                 font=("Segoe UI", 10, "bold"), bg=BG_CARD, fg=FG_WHITE).pack(pady=(18, 6))
        tk.Label(win, text="Novo nome:", font=("Segoe UI", 8),
                 bg=BG_CARD, fg=FG_GRAY).pack()

        entry = tk.Entry(win, font=("Segoe UI", 11), bg=BG_INPUT, fg=FG_WHITE,
                         insertbackground=FG_WHITE, relief="flat", width=28)
        entry.insert(0, inst.get("nome", ""))
        entry.select_range(0, "end")
        entry.pack(pady=6, ipady=5)
        entry.focus_set()

        def _salvar(ev=None):
            novo_nome = entry.get().strip()
            if not novo_nome:
                messagebox.showwarning("Atenção", "O nome não pode ser vazio!", parent=win)
                return
            # Atualiza no banco
            try:
                conn = conectar_raiz(); c = conn.cursor()
                c.execute("UPDATE instancias SET nome=? WHERE id=?",
                          (novo_nome, inst["id"]))
                conn.commit(); conn.close()
            except Exception as e:
                messagebox.showerror("Erro", f"Não foi possível salvar: {e}", parent=win)
                return
            # Se for a instância ativa, atualiza o label da sidebar
            if inst["id"] == _instancia_ativa.get("id"):
                try: self._lbl_inst_ativa.config(text=f"⚡ {novo_nome}")
                except Exception: pass
                _instancia_ativa["nome"] = novo_nome
            win.destroy()
            self._refresh_instancias()
            self._log(f"[INST] Instância #{inst['id']} renomeada para '{novo_nome}'")

        bf = tk.Frame(win, bg=BG_CARD)
        bf.pack(pady=4)
        mk_btn(bf, "Salvar", _salvar, bg=C_BLUE, pad_x=18, pad_y=6).pack(side="left", padx=6)
        mk_btn(bf, "Cancelar", win.destroy, bg=BG_CARD2, pad_x=12, pad_y=6).pack(side="left")
        win.bind("<Return>", _salvar)
        win.bind("<Escape>", lambda e: win.destroy())

    def _nova_instancia(self):
        """Diálogo para criar nova instância."""
        win = tk.Toplevel(self.root)
        win.title("Nova Instância WhatsApp")
        win.configure(bg=BG_CARD)
        win.geometry("380x200")
        win.resizable(False, False)

        tk.Label(win, text="⚡ Nova Instância", font=("Segoe UI", 13, "bold"),
                 bg=BG_CARD, fg=FG_WHITE).pack(pady=(18, 4))
        tk.Label(win, text="Dê um apelido para identificar esta instância:",
                 font=("Segoe UI", 9), bg=BG_CARD, fg=FG_GRAY).pack()

        entry = tk.Entry(win, bg=BG_INPUT, fg=FG_WHITE, insertbackground=FG_WHITE,
                         font=("Segoe UI", 11), relief="flat", width=26)
        entry.pack(pady=12, ipady=6)
        entry.insert(0, "Secundário")
        entry.focus_set()

        def _criar():
            nome = entry.get().strip() or "Instância"
            instancias = _carregar_instancias()
            novo_id    = max(i["id"] for i in instancias) + 1
            nova_porta = 3000 + novo_id
            nova = {
                "id": novo_id,
                "nome": nome,
                "porta": nova_porta,
                "db_path": f"instance_{novo_id}/sistema_envio.db",
                "session_dir": f"instance_{novo_id}/.wwebjs_auth",
                "log_path": f"instance_{novo_id}/wa-server.log",
                "numero": None
            }
            # Cria diretório de dados
            dir_inst = os.path.join(_BASE_DIR, f"instance_{novo_id}")
            os.makedirs(dir_inst, exist_ok=True)
            instancias.append(nova)
            _salvar_instancias(instancias)
            win.destroy()
            self._refresh_instancias()
            messagebox.showinfo("Instância Criada",
                f"Instância '{nome}' criada!\n\n"
                "Clique em 'QR' no card para conectar o número via QR Code.")

        mk_btn(win, "Criar Instância", _criar, bg=C_GREEN, pad_y=10).pack(pady=4)
        win.bind("<Return>", lambda e: _criar())

    def _ativar_instancia(self, inst: dict):
        """Ativa uma instância: inicia Node.js se necessário e recarrega todo o painel."""
        def _do():
            porta = inst["porta"]
            # Inicia Node.js se não estiver rodando
            proc = _wa_processos.get(porta)
            if proc is None or proc.poll() is not None:
                iniciar_wa_server(
                    porta=porta,
                    session_dir=inst.get("session_dir"),
                    log_path=inst.get("log_path")
                )
            # Ativa instância globalmente → DB muda aqui
            _ativar_instancia_global(inst)
            # Limpa estado em memória da sessão anterior
            estado_funcionarios.clear()

            def _reload_ui():
                # 1. Atualiza label da instância ativa na sidebar
                try:
                    self._lbl_inst_ativa.config(
                        text=f"⚡ {inst['nome']}"
                    )
                except Exception:
                    pass
                # 2. Recarrega todas as abas com dados do novo DB
                try: self._refresh_funcs()
                except Exception: pass
                try: self._refresh_msgs()
                except Exception: pass
                try: self.atualizar_status_painel()
                except Exception: pass
                try: self._wa_refresh_status()
                except Exception: pass
                # 3. Navega para o painel e atualiza instâncias
                self._mostrar("painel")
                self._refresh_instancias()
                self._log(f"[INST] Instância '{inst['nome']}' ativada (porta {porta})")

            try:
                self.root.after(0, _reload_ui)
            except Exception:
                pass

        threading.Thread(target=_do, daemon=True).start()

    def _abrir_qr_instancia(self, inst: dict):
        """Abre janela com QR code para conectar a instância.
        
        - Exibe QR como imagem (tkinter.PhotoImage nativo, sem PIL)
        - Polling controlado: uma única thread por janela, para ao fechar
        - Não gera QR novo no servidor — apenas lê o que já existe
        """
        import threading as _th
        porta = inst["porta"]

        win = tk.Toplevel(self.root)
        win.title(f"QR Code \u2014 {inst['nome']}")
        win.configure(bg=BG_CARD)
        win.geometry("480x560")
        win.resizable(False, False)

        # Flag de controle: quando False o polling para
        ativo = {"v": True}

        tk.Label(win, text=f"⚡ {inst['nome']}", font=("Segoe UI", 13, "bold"),
                 bg=BG_CARD, fg=FG_WHITE).pack(pady=(16, 0))
        tk.Label(win, text=f":\u202f{porta}", font=("Segoe UI", 8),
                 bg=BG_CARD, fg=FG_DIM).pack()

        lbl_status = tk.Label(win, text="\u23f3 Verificando...", font=("Segoe UI", 10),
                              bg=BG_CARD, fg=C_AMBER)
        lbl_status.pack(pady=6)

        # Label central p/ imagem ou texto do QR
        lbl_qr = tk.Label(win, text="[ Aguardando QR... ]",
                          font=("Consolas", 8), bg=BG_CARD, fg=FG_DIM,
                          wraplength=440, justify="center")
        lbl_qr.pack(expand=True, fill="both", padx=20, pady=(0, 6))

        # Referência para evitar GC da imagem PhotoImage
        _img_ref = {"img": None}

        def _mostrar_qr(b64_url):
            """Renderiza PNG do QR usando tkinter.PhotoImage (sem PIL)."""
            try:
                b64_puro = b64_url.split(",", 1)[-1].strip()
                foto = tk.PhotoImage(data=b64_puro)
                _img_ref["img"] = foto          # evita GC
                lbl_qr.config(image=foto, text="")
                lbl_qr.image = foto             # type: ignore
            except Exception as ex:
                lbl_qr.config(image="",
                              text=f"QR disponível!\nEscaneie com WhatsApp > Aparelhos > Conectar\n\nErro ao renderizar: {ex}")

        def _ciclo_poll():
            """Consulta o servidor a cada 5s até conectar ou janela fechar."""
            # Inicia o servidor se necessário (apenas uma vez — verifica primeiro)
            proc = _wa_processos.get(porta)
            if proc is None or proc.poll() is not None:
                iniciar_wa_server(
                    porta=porta,
                    session_dir=inst.get("session_dir"),
                    log_path=inst.get("log_path")
                )
                time.sleep(4)  # aguarda o servidor subir antes do 1º poll

            while ativo["v"]:
                try:
                    s = _requests.get(f"http://127.0.0.1:{porta}/status", timeout=4).json()
                    estado = s.get("estado", "desconectado")
                    b64    = s.get("qr_base64")

                    if estado == "conectado":
                        num = s.get("numero", "?")
                        win.after(0, lambda n=num: [
                            lbl_status.config(text=f"✅ Conectado \u2014 {n}", fg=C_GREEN),
                            lbl_qr.config(image="", text=f"Número {n} conectado com sucesso!\n\nVocê pode fechar esta janela.")
                        ])
                        ativo["v"] = False  # para o polling
                        break

                    elif estado == "qr_pendente" and b64:
                        win.after(0, lambda b=b64: [
                            lbl_status.config(text="📷 Escaneie com o WhatsApp", fg=C_AMBER),
                            _mostrar_qr(b)
                        ])
                    elif estado in ("inicializando", "autenticando"):
                        win.after(0, lambda e=estado: lbl_status.config(
                            text=f"🔄 {e.capitalize()}...", fg=C_AMBER))
                    else:
                        win.after(0, lambda: lbl_status.config(
                            text="⏳ Aguardando servidor...", fg=FG_DIM))

                except Exception:
                    win.after(0, lambda: lbl_status.config(
                        text="⌛ Servidor iniciando...", fg=FG_DIM))

                # Espera 5s verificando a flag frequentemente (resposta rápida ao fechar)
                for _ in range(50):
                    if not ativo["v"]:
                        break
                    time.sleep(0.1)

        # Inicia UMA única thread de polling
        _th.Thread(target=_ciclo_poll, daemon=True).start()

        # Garante que o polling para quando a janela é fechada
        def _ao_fechar():
            ativo["v"] = False
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", _ao_fechar)

        btn_row = tk.Frame(win, bg=BG_CARD)
        btn_row.pack(pady=10)
        mk_btn(btn_row, "Fechar", _ao_fechar, bg=BG_CARD2, pad_x=14).pack()

    def _excluir_instancia(self, inst: dict):
        """Remove uma instância (ID > 0) após confirmação."""
        if not messagebox.askyesno("Excluir Instância",
                f"Excluir a instância '{inst['nome']}'?\n\n"
                "Os dados e a sessão WhatsApp desta instância serão mantidos\n"
                "nos arquivos — apenas o registro será removido."):
            return
        # Remove do banco de dados raiz
        _excluir_instancia_db(inst["id"])
        # Para o processo se estiver rodando
        proc = _wa_processos.pop(inst["porta"], None)
        if proc and proc.poll() is None:
            try: proc.terminate()
            except Exception: pass
        self._refresh_instancias()

    # ── TOGGLE AUTOMAÇÃO (apenas instância ativa) ──────────────────
    def _toggle_automacao(self):
        """Para ou retoma o motor de agendamento apenas da instância ativa.
        Não afeta outras instâncias que estejam em execução."""
        inst_id = _instancia_ativa.get("id", 0)
        if inst_id in _motores_pausados:
            # ▶ RETOMAR
            _motores_pausados.discard(inst_id)
            _ciclos_cancelados.clear()
            try:
                self._btn_toggle_motor.config(
                    text="⏹ Parar Automação",
                    bg="#dc2626",
                    activebackground="#b91c1c"
                )
            except Exception:
                pass
            self._log(f"[▶ INICIAR] Automação retomada — '{_instancia_ativa.get('nome', '?')}'")
        else:
            # ⏹ PAUSAR
            _motores_pausados.add(inst_id)
            fids_ativos = [
                fid for fid, est in estado_funcionarios.items()
                if est.get("status") in ("aguardando_1", "aguardando_2", "ultimo_aviso", "ligando")
            ]
            for fid in fids_ativos:
                _ciclos_cancelados.add(fid)
                estado_funcionarios[fid]["status"] = "ocioso"
            try:
                self._btn_toggle_motor.config(
                    text="▶ Iniciar Automação",
                    bg=C_GREEN,
                    activebackground=_lighten(C_GREEN)
                )
            except Exception:
                pass
            self.atualizar_status_painel()
            self._log(
                f"[⏹ PAUSAR] Automação pausada — '{_instancia_ativa.get('nome', '?')}'"
                f" | {len(fids_ativos)} ciclo(s) interrompido(s)"
            )

    # ── TOGGLE TURNO NOTURNO ────────────────────────────────────────
    def _toggle_turno_noturno(self):
        """Ativa ou desativa o Turno Noturno para a instância ativa.
        Lê os campos de horário editáveis para configurar a janela."""
        inst_id = _instancia_ativa.get("id", 0)

        # Lê e valida os campos de horário
        try:
            ini_s = self._entry_turno_ini.get().strip() or "20:00"
            fim_s = self._entry_turno_fim.get().strip() or "07:00"
            _parse_hhmm(ini_s)   # valida formato
            _parse_hhmm(fim_s)
        except Exception:
            ini_s, fim_s = "20:00", "07:00"

        _turno_janela[inst_id] = (ini_s, fim_s)

        if inst_id in _turno_noturno_ativo:
            # ── DESATIVAR ──────────────────────────────────────────
            _turno_noturno_ativo.discard(inst_id)
            _turno_escalas.pop(inst_id, None)
            _turno_disparados.pop(inst_id, None)
            _turno_data_geracao.pop(inst_id, None)
            try:
                self._btn_toggle_turno.config(
                    text="▶ Iniciar Turno", bg="#1e3a5f", activebackground="#1a3050")
                self._lbl_turno_status.config(text="Desativado", fg=FG_DIM)
                self._lbl_turno_proximos.config(text="")
            except Exception:
                pass
            self._log(f"[🌙 TURNO] Desativado para '{_instancia_ativa.get('nome', '?')}'")
        else:
            # ── ATIVAR ─────────────────────────────────────────────
            _turno_noturno_ativo.add(inst_id)
            # Gera escalas se já estamos dentro da janela
            if _em_janela_turno(inst_id):
                _gerar_escalas_turno(inst_id, self)
                _turno_data_geracao[inst_id] = datetime.now().strftime("%Y-%m-%d_%H")
                _turno_disparados.setdefault(inst_id, set())
                # Monta preview dos próximos disparos
                escalas = _turno_escalas.get(inst_id, {})
                funcs_nomes = {f[0]: f[1] for f in get_funcionarios()}
                preview = "  |  ".join(
                    f"🌙 {funcs_nomes.get(fid, '?')} → {dt.strftime('%H:%M')}"
                    for fid, dt in sorted(escalas.items(), key=lambda x: x[1])
                )
                try:
                    self._lbl_turno_proximos.config(text=preview)
                except Exception:
                    pass
            else:
                try:
                    self._lbl_turno_proximos.config(
                        text=f"Aguardando {ini_s} para sortear horários...")
                except Exception:
                    pass

            try:
                self._btn_toggle_turno.config(
                    text="⏹ Parar Turno", bg=C_GREEN, activebackground="#15803d")
                self._lbl_turno_status.config(
                    text=f"Ativo  {ini_s} → {fim_s}", fg=C_GREEN)
            except Exception:
                pass
            self._log(
                f"[🌙 TURNO] Ativado — '{_instancia_ativa.get('nome', '?')}'"
                f"  janela {ini_s} → {fim_s}"
            )

    # ── AUTO REFRESH ───────────────────────────────────────────────
    def _auto_refresh(self):
        if self._pagina_atual == "painel":
            self.atualizar_status_painel()
        elif self._pagina_atual == "wa_config":
            self._wa_refresh_status()
        elif self._pagina_atual == "instancias":
            self._refresh_instancias()
        self.root.after(15000, self._auto_refresh)


# ─── MAIN ─────────────────────────────────────────────────────
if __name__ == "__main__":
    # Carrega instâncias e ativa a primeira
    _insts = _carregar_instancias()
    _ativar_instancia_global(_insts[0])

    # Inicia wa-server.js da instância principal
    iniciar_wa_server(
        porta=_instancia_ativa["porta"],
        session_dir=_instancia_ativa.get("session_dir"),
        log_path=_instancia_ativa.get("log_path"),
    )
    time.sleep(2)   # aguarda servidor subir

    root = tk.Tk()
    app = App(root)
    # Disponibiliza o app globalmente para que _tail_log notifique o painel em tempo real
    import sys as _sys
    _sys.modules[__name__].__dict__['_app_ref_global'] = app
    globals()['_app_ref_global'] = app

    # Restaura o estado dos disparos de hoje para o painel não ficar em branco ao reiniciar
    restaurar_estado_do_banco()
    app.atualizar_status_painel()

    threading.Thread(
        target=motor_agendamento,
        args=(app, _instancia_ativa.get("id", 0)),
        daemon=True
    ).start()
    threading.Thread(target=monitor_respostas_wa, args=(app,), daemon=True).start()
    threading.Thread(
        target=motor_turno_noturno,
        args=(app, _instancia_ativa.get("id", 0)),
        daemon=True
    ).start()
    root.mainloop()


