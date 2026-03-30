# 📋 Documentação Técnica — JOTA Sistema de Disparos v1.6

## Visão Geral

O JOTA - Ronda virtual é um sistema desktop para monitoramento de vigilantes via WhatsApp. Dispara mensagens em etapas de escalada, detecta respostas em tempo real e registra o histórico. Suporta múltiplas instâncias WhatsApp simultâneas, cada uma com banco de dados e servidor Node.js isolados.

---

## Arquitetura Geral

```
┌─────────────────────────────────────────────────────┐
│                  disparo.py (Python)                │
│  ┌──────────┐  ┌──────────┐  ┌────────────────────┐ │
│  │ Tkinter  │  │ SQLite   │  │  Threads:          │ │
│  │   UI     │  │  DB      │  │  - motor_agenda    │ │
│  │ (App)    │  │ (por     │  │  - monitor_wa      │ │
│  │          │  │  inst.)  │  │  - _tail_log       │ │
│  └────┬─────┘  └────┬─────┘  └────────┬───────────┘ │
└───────┼─────────────┼─────────────────┼─────────────┘
        │             │  HTTP           │ Log file
        │        ┌────▼─────────────────▼──────────┐
        │        │        wa-server.js (Node.js)    │
        └───────►│  Express + whatsapp-web.js       │
                 │  Porta 3000 (ou 3001, 3002...)   │
                 └──────────────────────────────────┘
```

---

## Banco de Dados

### Banco raiz: `sistema_envio.db` (na raiz do projeto)

Gerencia as instâncias.

```sql
CREATE TABLE instancias (
    id          INTEGER PRIMARY KEY,
    nome        TEXT NOT NULL,
    porta       INTEGER NOT NULL,
    db_path     TEXT NOT NULL,
    session_dir TEXT NOT NULL,
    log_path    TEXT NOT NULL,
    numero      TEXT DEFAULT ''
);
```

### Banco por instância: `sistema_envio.db` (em cada pasta)

A instância Principal usa o banco na raiz. Instâncias adicionais usam `instance_N/sistema_envio.db`.

```sql
CREATE TABLE funcionarios (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    nome           TEXT NOT NULL,
    numero         TEXT NOT NULL,
    dia_ronda      TEXT DEFAULT 'Todos os dias',
    horario_ronda  TEXT DEFAULT '08:00',
    pontos         INTEGER DEFAULT 30,
    ativo          INTEGER DEFAULT 1,
    hora_msg2      TEXT DEFAULT '',
    hora_msg3      TEXT DEFAULT '',
    hora_ligacao   TEXT DEFAULT '',
    dias_ativos    TEXT DEFAULT ''
);

CREATE TABLE mensagens (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    texto TEXT NOT NULL,
    tipo  TEXT NOT NULL   -- 'inicial' | 'segundo_aviso' | 'ultimo_aviso'
);

CREATE TABLE disparos (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    funcionario_id   INTEGER,
    data_hora        TEXT,
    status           TEXT DEFAULT 'aguardando',
    mensagem_enviada TEXT,
    etapa            INTEGER DEFAULT 1,
    resposta         TEXT DEFAULT ''   -- texto da resposta recebida (vazio se não respondeu)
);

CREATE TABLE respostas (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    data_hora TEXT NOT NULL,
    numero    TEXT NOT NULL DEFAULT '',
    nome      TEXT NOT NULL DEFAULT '',
    texto     TEXT NOT NULL,
    instancia TEXT NOT NULL DEFAULT 'Principal'
    -- Limite: 1000 registros por instância (trim automático no INSERT)
);
```

---

## Múltiplas Instâncias

### Globals relevantes

```python
_instancia_ativa: dict   # {id, nome, porta, db_path, session_dir, log_path}
_wa_processos: dict      # {porta: subprocess.Popen}
```

### Fluxo de ativação

1. `_carregar_instancias()` → lê tabela `instancias` do banco raiz
2. `_ativar_instancia(inst)` → atualiza `_instancia_ativa`, inicia `wa-server.js` na porta da instância, recarrega todas as abas da UI
3. `conectar()` → usa `_instancia_ativa["db_path"]` para abrir o banco correto
4. `_wa_url()` → retorna `http://127.0.0.1:{porta}` da instância ativa

### Porta por instância

| Instância | Porta padrão |
|---|---|
| Principal (#0) | 3000 |
| Instância #1 | 3001 |
| Instância #2 | 3002 |
| ... | ... |

---

## Motor de Escalada (`motor_agendamento`)

Thread daemon que roda a cada **60 segundos**.

### Motor de Agendamento Fixo (`motor_agendamento`)
Thread daemon que roda a cada **10 segundos** verificando horários cravados gerados no momento de cadastro do funcionário. Não é o principal método de automação noturna.

### Motor do Turno Noturno (`motor_turno_noturno` / Automação)
Thread daemon que orquestra a "Automação" da madrugada. 
Acionado pelo botão **▶ Iniciar Automação** / **Iniciar Turno**, ele opera estritamente com as seguintes **Regras de Negócio**:

1. **Janela Restrita:** Os bloqueios de ativação de horário ocorrem estritamente entre **00:00 e 05:00**. O sistema não disparam mensagens fora dessa janela, mesmo se ativado antes.
2. **Repetições Múltiplas:** Cada funcionário sofre de **2 a 3 abordagens (ciclos)** por madrugada. A quantidade é escolhida de forma aleatória pelo sistema diâriamente.
3. **Escalonamento Espaçado (30 minutos):** Na hora sorteada para o ciclo bater (Etapa 1), o tempo para as próximas etapas (Etapa 2, Etapa 3 e Ligação) é dividido **aleatoriamente em um intervalo de até 30 minutos**. Isso simula uma progressão mais humana e escalonada.
4. **Execução Contínua:** Os ciclos devem continuar para a mesma noite. Mesmo que o funcionário responda em algum momento inicial (seja na 1ª, 2ª, 3ª etapa ou ligação), os próximos alarmes sorteados da mesma noite **não são cancelados** e continuarão acontecendo conforme planilhado.

### Fluxo por funcionário (Ciclo Único)

```
Para cada momento sorteado na madrugada (2 a 3 vezes por funcionário ativo):
  1. Hora H1 (sorteada)        → envia Etapa 1
  2. Hora H2 (aleatória: 5-12m)→ envia Etapa 2 (se sem resposta)
  3. Hora H3 (aleatória: 5-10m)→ envia Etapa 3 (se sem resposta)
  4. Hora Hlig (aleatória: 5-8m)→ envia Aviso Ligação/WhatsApp (se sem resposta)
  5. Após ligação sem resposta:
       - decrementa ponto
       - muda status para 'nao_respondeu' na UI
```

### Dias Ativos

Armazenados em `dias_ativos` como string JSON: `["Segunda","Quarta","Sexta"]`

---

## Detecção de Respostas (`_tail_log`)

Thread daemon que lê `wa-server.log` em tempo real (modo `tail`).

### Padrões detectados no log

```
[WA] ← Resposta de <nome>: "<texto>"
[WA] [DEBUG] Indexando resposta: chatId=<id> | contact.number=<numero>
```

### Ao detectar resposta

1. Extrai `nome_resp`, `num_resp`, `texto_resp` do log
2. Compara com cada `funcionario_id` no `estado_funcionarios`:
   - Match por nome (fuzzy, 5+ chars) **ou** número (8 dígitos finais)
3. Atualiza `estado_funcionarios[fid]["status"] = "respondeu"`
4. Chama `salvar_resposta()` → tabela `respostas` (trim a 1000)
5. Chama `registrar_resposta_disparo(fid, texto)` → atualiza coluna `resposta` no último disparo do funcionário
6. Agenda `atualizar_status_painel()` e `_refresh_respostas()` via `root.after()`

> **Filtro anti-duplicata**: respostas com `chatId=status` (stories do WhatsApp) e textos vazios `""` são ignorados pelo `wa-server.js` antes de escrever no log. Caso apareçam no log com texto vazio, o `_tail_log` em Python também descarta textos em branco.

---

## API wa-server.js

| Endpoint | Método | Descrição |
|---|---|---|
| `/status` | GET | Estado da conexão e número conectado |
| `/send` | POST | Envia mensagem (JSON: `{numero, mensagem}`) |
| `/qr` | GET | QR code em base64 (se desconectado) |
| `/desconectar` | POST | Encerra sessão atual |

### Variáveis de ambiente do processo

| Variável | Valor |
|---|---|
| `PORT` | Porta do servidor (3000, 3001...) |
| `SESSION_DIR` | Caminho absoluto da pasta de sessão |
| `LOG_FILE` | Caminho absoluto do arquivo de log |

---

## Interface (Tkinter)

### Classe principal: `App`

```
App.__init__()
  └─ _build_layout()
       ├─ _build_sidebar()      # Navegação lateral + label instância ativa
       ├─ _build_painel()       # Dashboard de status
       ├─ _build_historico()    # Disparos enviados + Respostas recebidas
       ├─ _build_ranking()      # Cards de pontos
       ├─ _build_funcionarios() # CRUD de funcionários
       ├─ _build_mensagens()    # Edit de mensagens-padrão
       ├─ _build_wa_config()    # QR e status da conexão
       └─ _build_instancias()   # Cards de múltiplas instâncias
```

### Atributos relevantes

| Atributo | Tipo | Descrição |
|---|---|---|
| `self.tree_hist` | `ttk.Treeview` | Tabela de disparos (6 colunas) |
| `self.tree_resp` | `ttk.Treeview` | Tabela de respostas recebidas |
| `self.tree_painel` | `ttk.Treeview` | Painel de status em tempo real |
| `self.tree_funcs` | `ttk.Treeview` | Lista de funcionários |
| `self._lbl_inst_ativa` | `tk.Label` | Label da instância ativa na sidebar |
| `self._inst_grid` | `tk.Frame` | Grade de cards de instâncias |
| `self._nav_btns` | `dict` | Botões de navegação da sidebar |

---

## Ranking e Pontos

- Cada funcionário começa com **30 pontos**
- **-1 ponto** por ciclo sem resposta (mínimo: 0)
- Badge visual: `Excelente` (≥21), `Regular` (≥11), `Crítico` (<11)
- Pontos são persistidos na coluna `pontos` da tabela `funcionarios`

---

## Ciclo de Atualização da UI

```
motor_agendamento (60s)
  └─ dispara mensagem → registrar_disparo()
       └─ atualizar_disparo() → status = 'enviado'
            └─ root.after(0, atualizar_status_painel)

_tail_log (real-time)
  └─ detecta resposta
       ├─ salvar_resposta()          → tabela respostas
       ├─ registrar_resposta_disparo() → UPDATE disparos SET resposta=?
       ├─ root.after(0, atualizar_status_painel)
       └─ root.after(200, _refresh_respostas)

monitor_respostas_wa (10s)
  └─ GET /status em cada instância ativa
       └─ atualiza _wa_processos e status de conexão
```

---

## Dependências

### Python (`requirements.txt`)
```
requests
Pillow
```

### Node.js (`package.json`)
```json
"whatsapp-web.js": "^1.x",
"express": "^4.x",
"qrcode": "^1.x"
```

---

## Segurança e Limitações

- Sessões WhatsApp são armazenadas localmente (sem nuvem)
- Dados de funcionários e histórico ficam em SQLite local
- O sistema não deve ser exposto à internet sem autenticação
- Limite de **1 000 respostas** por instância na tabela `respostas` (trim automático)
- Histórico de disparos: **200 registros mais recentes** exibidos na UI

---

## Configuração de nova instância (passo a passo técnico)

```
1. _nova_instancia()
   ├─ Cria pasta instance_N/
   ├─ INSERT INTO instancias (nome, porta, db_path, session_dir, log_path)
   └─ _ativar_instancia(nova_inst)

2. _ativar_instancia(inst)
   ├─ _instancia_ativa.update(inst)
   ├─ iniciar_wa_server(porta, session_dir, log_path) → subprocess
   ├─ criar_tabelas()  # no banco da nova instância
   ├─ _refresh_funcs() / _refresh_msgs() / etc.
   └─ _lbl_inst_ativa.config(text="⚡ <nome>")

3. QR Code
   ├─ _abrir_qr_instancia(inst) → Toplevel
   ├─ GET http://127.0.0.1:{porta}/qr
   └─ Exibe base64 como tk.PhotoImage
```
