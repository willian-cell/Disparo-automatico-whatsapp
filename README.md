# 📲 Ronda Virtual

Sistema de disparo automático de mensagens WhatsApp com escalada em etapas, multiple instâncias simultâneas e painel de controle completo.

---

## ⚙️ Requisitos

| Componente | Versão mínima |
|---|---|
| Python | 3.9+ |
| Node.js | 18+ |

```bash
# Dependências Python
pip install -r requirements.txt

# Dependências Node.js
npm install
```

---

## 🚀 Iniciando o sistema

```bash
python disparo.py
```

Na primeira execução:
1. O servidor WhatsApp (`wa-server.js`) sobe automaticamente na porta **3000**
2. Acesse **Config WhatsApp → Atualizar QR** e escaneie com o celular
3. Após conectar, o sistema está pronto

> A sessão é salva em `.wwebjs_auth/` — reinicializações futuras não precisam de QR.

---

## 🖥️ Painel de controle

### Seção GERAL (sidebar)

| Aba | Função |
|---|---|
| **⚡ Instâncias** | Gerencia múltiplos números WhatsApp conectados |
| **■ Dashboard** | Status em tempo real de todos os funcionários |
| **≡ Logs do Sistema** | Histórico de disparos + respostas recebidas |
| **★ Ranking** | Classificação por pontos de atividade |

### Seção CONFIGURAÇÕES (sidebar)

| Aba | Função |
|---|---|
| **◈ Funcionários** | Cadastro e edição dos funcionários monitorados |
| **◉ Mensagens** | Textos de cada etapa da escalada |
| **⚙ Config WhatsApp** | Status da conexão e QR Code |

---

## ⚡ Múltiplas instâncias

Cada instância é um número de WhatsApp independente com:
- Banco de dados próprio (`instance_N/sistema_envio.db`)
- Servidor Node.js próprio (porta distinta)
- Funcionários, mensagens e histórico isolados

### Gerenciando instâncias

1. Acesse **Instâncias** no menu
2. **+ Nova Instância** → define nome → QR Code é gerado para escanear
3. **Abrir** → ativa aquela instância (o painel completo muda para ela)
4. **✏️** → renomeia a instância
5. **QR** → abre a tela de escanear QR para reconectar
6. **✕** → exclui a instância (não disponível para a Principal)

A instância ativa é exibida na sidebar com **⚡ Nome**.

---

## 👷 Cadastrando funcionários

1. Vá em **Funcionários → Novo Funcionário**
2. Preencha:
   - **Nome** e **Número** (com DDD, ex: `61999998888`)
   - **Horário da Ronda** — hora da 1ª mensagem (ex: `06:00`)
   - **Etapa 2**, **Etapa 3**, **Ligação** — horários das etapas seguintes
   - **Dias Ativos** — dias da semana em que trabalha
3. Clique em **Salvar**

---

## 📨 Fluxo de escalada (por funcionário/dia)

```
Horário da Ronda
       │
       ▼
 [Etapa 1] 1ª Mensagem enviada
       │  sem resposta até Etapa 2
       ▼
 [Etapa 2] 2º Aviso enviado
       │  sem resposta até Etapa 3
       ▼
 [Etapa 3] Último Aviso enviado
       │  sem resposta até Ligação
       ▼
 [Etapa 4] Aviso de ligação enviado
       │
       ▼
 Sem resposta → ponto decrementado + alerta no painel
```

Se o funcionário **responder em qualquer etapa**, o ciclo para automaticamente e a resposta é registrada no histórico.

---

## 📊 Logs do Sistema

A aba **Logs do Sistema** possui duas seções:

### 📤 Disparos Enviados
Tabela com todos os disparos: data/hora, funcionário, etapa, status e mensagem enviada.  
A coluna **Resposta** mostra o texto recebido quando o funcionário respondeu (em **verde**).

### 📥 Respostas Recebidas
Lista as últimas **1 000 respostas** recebidas por instância, com contato, número, texto e instância de origem.

---

## ✏️ Personalizando mensagens

- Vá em **Mensagens** e edite os textos de cada tipo:
  - `inicial` — 1ª mensagem
  - `segundo_aviso` — 2º aviso
  - `ultimo_aviso` — aviso final
- Use `{nome}` para inserir o nome do funcionário automaticamente

---

## 🔧 Estrutura de arquivos

```
disparo pra whatsap 1.6/
├── disparo.py              # Aplicativo principal (Python + Tkinter)
├── wa-server.js            # Servidor WhatsApp Web (Node.js/Express)
├── package.json            # Dependências Node.js
├── requirements.txt        # Dependências Python
├── sistema_envio.db        # Banco principal (instância Principal)
├── instance_N/
│   └── sistema_envio.db    # Banco da instância N
├── .wwebjs_auth/           # Sessão WhatsApp (Principal)
├── .wwebjs_auth_N/         # Sessão WhatsApp (instância N)
├── wa-server.log           # Log do servidor WhatsApp
└── README.md
```

---

## ❗ Problemas comuns

| Problema | Solução |
|---|---|
| QR não aparece no painel | Aguarde 30–60s após iniciar; vá em Config WhatsApp → Atualizar QR |
| "WA não conectado" | Config WhatsApp → Atualizar Status |
| Mensagem não enviada | Verifique se o número está correto (com DDD, sem `+`) |
| Sistema não dispara | Confirme que o funcionário está **Ativo** e o horário correto |
| Porta em uso | `Get-Process node | Stop-Process -Force` no PowerShell |
| Instância não conecta | Clique **QR** no card para reconectar |

---

## 🛑 Encerrando

Feche a janela do painel. O(s) servidor(es) WhatsApp são encerrados automaticamente.


### Inicialização doprojeto em nova maquina :

comece instalando 

npm install
pip install -r requirements.txt

cd c:\Users\jejco\Desktop\roda_virtual
pip install -r requirements.txt


cd c:\Users\jejco\Desktop\roda_virtual
npm install

python disparo.py

## Na pasta do projeto rode: 
npx puppeteer browsers install chrome
