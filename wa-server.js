/**
 * wa-server.js — Microservico WhatsApp Web v2.0
 * Sistema de Monitoramento de Vigilantes JOTA
 *
 * Fluxo:
 *   1. Inicializa Puppeteer + whatsapp-web.js (headless)
 *   2. Se nao houver sessao salva → gera QR no terminal + endpoint /qr
 *   3. Apos autenticacao → esta pronto para enviar/receber
 *   4. Busca contatos por nome OU envia diretamente pelo numero
 *   5. Registra todos os disparos com metadados completos
 *   6. Detecta respostas em tempo real via evento 'message'
 *
 * Endpoints:
 *   GET  /status                 → estado da conexao + numero conectado + qr_base64
 *   GET  /qr                     → QR base64 (quando qr_pendente)
 *   GET  /contacts               → lista todos os contatos salvos
 *   GET  /search-contact?nome=X  → busca contato pelo nome (retorna numero)
 *   POST /send                   → { numero, mensagem, nome?, func_id?, etapa? }
 *   POST /call                   → { numero, nome?, func_id? }
 *   GET  /messages               → fila de msgs recebidas (aceita ?numero=XX)
 *   GET  /disparos               → historico de todos os disparos com metadados
 *   GET  /disparos/:func_id      → disparos de um funcionario especifico
 *   POST /disconnect             → encerra sessao (para troca de numero)
 */

const { Client, LocalAuth } = require('whatsapp-web.js');
const express = require('express');
const qrcode  = require('qrcode');
const fs      = require('fs');
const path    = require('path');

const app  = express();
const PORT = parseInt(process.env.PORT || '3000', 10);
app.use(express.json());

// ── Estado global ────────────────────────────────────────────────
let client          = null;
let estadoWA        = 'desconectado';  // 'desconectado' | 'inicializando' | 'qr_pendente' | 'autenticando' | 'conectado'
let qrBase64        = null;
let qrTexto         = null;            // QR em texto para exibir no terminal
let numeroConectado = null;
let nomeConectado   = null;
const filaMensagens = [];              // { de, numero_limpo, nome_contato, texto, hora }

// ── Ultima resposta recebida por numero (NAO e drenada — persiste para Monitor) ─
// Chave: numero limpo (so digitos). Valor: { texto, nome_contato, hora, lida: false }
// Resolvido o race condition entre ciclo_disparo e monitor_respostas_wa.
const ultimasRespostas = {};

// ── Historico de disparos (em memoria, complementa o SQLite do Python) ───────
// { id, func_id, nome_func, numero, etapa, mensagem, hora_envio, status }
const historicoDisparos = [];
let _disparo_id = 1;

// ── Pasta de sessao (suporta múltiplas instâncias via SESSION_DIR) ────────────
const SESSION_DIR = process.env.SESSION_DIR || path.join(__dirname, '.wwebjs_auth');

// ── Configuracoes de Chamada ──────────────────────────────────────
const CALL_DURATION_MS = 20000; // 20 segundos (aprox. 4-5 bipes)


// ── Formatar numero para ID do WA ────────────────────────────
function formatarNumero(numero) {
    let n = String(numero).replace(/\D/g, '');
    if (!n.startsWith('55')) n = '55' + n;
    return n + '@c.us';
}

// ── Resolver o chatId correto (lida com LID de contas novas) ──
// Novos numeros WA usam LID em vez de numero@c.us.
// Esta funcao tenta varias estrategias para achar o ID certo.
async function resolverChatId(numero) {
    const numLimpo = String(numero).replace(/\D/g, '');
    // Variantes: com 55, sem 55, com 9 extra, sem 9 extra
    const variantes = new Set();
    let base = numLimpo;
    if (!base.startsWith('55')) base = '55' + base;
    variantes.add(base + '@c.us');
    // tenta sem o 9 (numeros antigos de 8 digitos)
    if (base.length === 13) { // 55 + DDD(2) + 9(1) + numero(8)
        variantes.add(base.slice(0, 4) + base.slice(5) + '@c.us'); // remove o 9
    }
    // tenta com o 9 adicionado
    if (base.length === 12) { // 55 + DDD(2) + numero(8)
        variantes.add(base.slice(0, 4) + '9' + base.slice(4) + '@c.us'); // adiciona 9
    }

    // Estrategia 1: verifica se o numero ja tem um chat aberto
    for (const chatId of variantes) {
        try {
            const chat = await client.getChatById(chatId);
            if (chat) {
                console.log(`[WA] chatId resolvido via getChatById: ${chatId}`);
                return chatId;
            }
        } catch { /* continua tentando */ }
    }

    // Estrategia 2: busca nos contatos pelo numero (resolve LID)
    try {
        const contacts = await client.getContacts();
        for (const variante of variantes) {
            const numVariante = variante.replace('@c.us', '');
            const contato = contacts.find(c =>
                c.number && (
                    c.number === numVariante ||
                    c.id._serialized === variante ||
                    c.id.user === numVariante
                )
            );
            if (contato) {
                const resolvedId = contato.id._serialized;
                console.log(`[WA] chatId resolvido via contatos: ${resolvedId}`);
                return resolvedId;
            }
        }
    } catch (e) {
        console.warn('[WA] Aviso ao buscar contatos para LID:', e.message);
    }

    // Fallback: usa o formato padrao (pode falhar para contas novas)
    const fallback = base + '@c.us';
    console.warn(`[WA] Nao foi possivel resolver LID para ${numLimpo}, usando fallback: ${fallback}`);
    return fallback;
}

function normalizarNumero(numero) {
    return String(numero).replace(/\D/g, '');
}

function nomeSimilar(a, b) {
    // Compara nomes de forma flexivel (case insensitive, ignora acentos)
    const norm = s => s.toLowerCase()
        .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
        .trim();
    const na = norm(a), nb = norm(b);
    return na === nb || na.includes(nb) || nb.includes(na);
}

// ── Criar e inicializar cliente ───────────────────────────────────
function criarCliente() {
    console.log('[WA] Iniciando cliente whatsapp-web.js...');
    estadoWA = 'inicializando';
    qrBase64 = null;
    qrTexto  = null;

    const c = new Client({
        authStrategy: new LocalAuth({ dataPath: SESSION_DIR }),
        puppeteer: {
            headless: true,
            args: [
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu',
                '--no-first-run',
                '--disable-background-networking',
                '--disable-extensions',
                '--disable-default-apps'
            ]
        }
    });

    // ── Eventos ───────────────────────────────────────────────────
    c.on('qr', async (qr) => {
        estadoWA = 'qr_pendente';
        qrBase64 = await qrcode.toDataURL(qr);
        qrTexto  = qr;
        // Exibe QR legivel no terminal para o operador escanear
        try {
            const qrcode_terminal = require('qrcode-terminal');
            console.log('\n[WA] +===================================+');
            console.log('[WA] | ESCANEIE O QR CODE ABAIXO         |');
            console.log('[WA] | WhatsApp > Aparelhos > Conectar   |');
            console.log('[WA] +===================================+\n');
            qrcode_terminal.generate(qr, { small: true });
        } catch {
            console.log('[WA] QR gerado — acesse GET /qr para obter a imagem base64');
        }
    });

    c.on('loading_screen', (percent, message) => {
        estadoWA = 'autenticando';
        console.log(`[WA] Carregando... ${percent}% — ${message}`);
    });

    c.on('authenticated', () => {
        estadoWA = 'autenticando';
        console.log('[WA] Autenticado com sucesso. Carregando chats...');
    });

    c.on('ready', async () => {
        estadoWA = 'conectado';
        qrBase64 = null;
        qrTexto  = null;
        try {
            const info = c.info;
            numeroConectado = info && info.wid ? info.wid.user : null;
            nomeConectado   = info ? info.pushname : null;
        } catch { numeroConectado = null; nomeConectado = null; }
        console.log(`\n[WA] ✓ CONECTADO!`);
        console.log(`[WA] Numero : ${numeroConectado || '?'}`);
        console.log(`[WA] Nome   : ${nomeConectado || '?'}`);
        console.log('[WA] Sistema pronto para enviar mensagens.\n');
    });

    c.on('auth_failure', (msg) => {
        estadoWA = 'desconectado';
        console.error('[WA] Falha de autenticacao:', msg);
        // Auto-reiniciar apos 10s
        setTimeout(() => { client = criarCliente(); }, 10000);
    });

    c.on('disconnected', (reason) => {
        estadoWA = 'desconectado';
        numeroConectado = null;
        nomeConectado   = null;
        qrBase64 = null;
        console.warn('[WA] Desconectado:', reason);
        // Auto-reconectar apos 5s (exceto se foi desconexao intencional)
        if (reason !== 'INTENTIONAL') {
            console.log('[WA] Tentando reconectar em 5s...');
            setTimeout(() => { client = criarCliente(); }, 5000);
        }
    });

    // ── Mensagem recebida ─────────────────────────────────────────
    c.on('message', async (msg) => {
        if (msg.fromMe) return;
        const de        = msg.from;
        // Remove qualquer sufixo @... (inclui @c.us, @s.whatsapp.net, @g.us, @lid, etc.)
        const numLimpo  = de.replace(/@[\w.]+$/i, '');
        let nomeContato = '';
        let numContato  = null; // numero real do contato (diferente do chatId)
        try {
            const contact = await msg.getContact();
            nomeContato   = contact.pushname || contact.name || '';
            // contact.number e o numero real do remetente (ignora chatId de grupo/LID)
            if (contact.number) numContato = String(contact.number).replace(/\D/g, '');
        } catch { nomeContato = ''; }

        const hora = new Date().toISOString();
        const entrada = {
            de,
            numero_limpo: numContato || numLimpo,
            nome_contato: nomeContato,
            texto: msg.body,
            hora
        };
        filaMensagens.push(entrada);

        const dadosResposta = {
            texto: msg.body,
            nome_contato: nomeContato,
            hora,
            lida: false
        };

        // Indexa pelo chatId limpo (fallback)
        ultimasRespostas[numLimpo] = dadosResposta;

        // Indexa pelo numero REAL do contato (resolve o bug de @g.us / LID / WABA)
        if (numContato && numContato !== numLimpo) {
            ultimasRespostas[numContato] = dadosResposta;
            console.log(`[WA] [DEBUG] Indexando resposta: chatId=${numLimpo} | contact.number=${numContato}`);
        }

        // Gera variantes sem/com 9 para todos os numeros indexados
        const _indexarVariantes = (num) => {
            if (!num || !/^\d+$/.test(num)) return;
            let base = num;
            if (!base.startsWith('55')) base = '55' + base;
            ultimasRespostas[base] = dadosResposta;
            if (base.length === 13) {
                // com 9 → sem 9
                const s9 = base.slice(0, 4) + base.slice(5);
                ultimasRespostas[s9] = dadosResposta;
            }
            if (base.length === 12) {
                // sem 9 → com 9
                const c9 = base.slice(0, 4) + '9' + base.slice(4);
                ultimasRespostas[c9] = dadosResposta;
            }
        };
        _indexarVariantes(numLimpo);
        if (numContato) _indexarVariantes(numContato);

        console.log(`[WA] ← Resposta de ${nomeContato || numLimpo}: "${msg.body}"`);
    });

    c.initialize().catch(err => {
        console.error('[WA] Erro ao inicializar:', err.message);
        estadoWA = 'desconectado';
        setTimeout(() => { client = criarCliente(); }, 10000);
    });

    return c;
}

// ── Registrar disparo no historico ───────────────────────────────
function registrarDisparo({ func_id, nome_func, numero, etapa, mensagem, status = 'enviado' }) {
    const reg = {
        id: _disparo_id++,
        func_id: func_id || null,
        nome_func: nome_func || '',
        numero: normalizarNumero(numero),
        etapa: etapa || 1,
        mensagem: mensagem || '',
        hora_envio: new Date().toISOString(),
        status
    };
    historicoDisparos.push(reg);
    console.log(`[DISPARO] func_id=${reg.func_id} | etapa=${reg.etapa} | ${reg.nome_func} → ${reg.numero}`);
    return reg;
}

// ── Inicializar ───────────────────────────────────────────────────
client = criarCliente();

// ═════════════════════════════════════════════════════════════════
// ENDPOINTS
// ═════════════════════════════════════════════════════════════════

// Status geral do sistema
app.get('/status', (req, res) => {
    res.json({
        estado: estadoWA,
        numero: numeroConectado,
        nome: nomeConectado,
        qr_pendente: estadoWA === 'qr_pendente',
        qr_base64: estadoWA === 'qr_pendente' ? qrBase64 : null,
        msgs_na_fila: filaMensagens.length,
        total_disparos: historicoDisparos.length
    });
});

// QR code base64 (para exibir como imagem na UI)
app.get('/qr', (req, res) => {
    if (!qrBase64) {
        return res.status(404).json({
            erro: `QR nao disponivel. Estado atual: ${estadoWA}`,
            estado: estadoWA
        });
    }
    res.json({ qr_base64: qrBase64, estado: estadoWA });
});

// Lista todos os contatos salvos
app.get('/contacts', async (req, res) => {
    if (estadoWA !== 'conectado' || !client) {
        return res.status(503).json({ erro: 'WA nao conectado', estado: estadoWA });
    }
    try {
        const contacts = await client.getContacts();
        const lista = contacts
            .filter(c => c.isMyContact && c.number)
            .map(c => ({
                nome: c.pushname || c.name || '',
                numero: c.number,
                id: c.id._serialized
            }));
        res.json(lista);
    } catch (err) {
        res.status(500).json({ erro: err.message });
    }
});

// Busca contato pelo nome (retorna numero + id)
app.get('/search-contact', async (req, res) => {
    const { nome } = req.query;
    if (!nome) return res.status(400).json({ erro: 'Parametro nome obrigatorio' });
    if (estadoWA !== 'conectado' || !client) {
        return res.status(503).json({ erro: 'WA nao conectado', estado: estadoWA });
    }
    try {
        const contacts = await client.getContacts();
        const encontrado = contacts.find(c =>
            (c.pushname || c.name || '') && nomeSimilar(c.pushname || c.name || '', nome)
        );
        if (encontrado) {
            res.json({
                encontrado: true,
                nome: encontrado.pushname || encontrado.name,
                numero: encontrado.number,
                id: encontrado.id._serialized
            });
        } else {
            res.json({ encontrado: false, nome, numero: null });
        }
    } catch (err) {
        res.status(500).json({ erro: err.message });
    }
});

// Enviar mensagem
// Body: { numero, mensagem, nome?, func_id?, etapa? }
app.post('/send', async (req, res) => {
    const { numero, mensagem, nome, func_id, etapa } = req.body;

    if (!numero || !mensagem) {
        return res.status(400).json({ ok: false, erro: 'numero e mensagem sao obrigatorios' });
    }
    if (estadoWA !== 'conectado' || !client) {
        return res.status(503).json({ ok: false, erro: 'WA nao conectado. Estado: ' + estadoWA });
    }

    try {
        // Resolve o chatId correto (trata LID de contas novas do WA)
        const chatId = await resolverChatId(numero);
        await client.sendMessage(chatId, mensagem);

        const reg = registrarDisparo({
            func_id, nome_func: nome || '', numero, etapa, mensagem
        });

        console.log(`[WA] → Enviado | ${nome || numero} | Etapa ${etapa || 1} | chatId: ${chatId}`);
        res.json({ ok: true, disparo_id: reg.id, etapa: etapa || 1 });
    } catch (err) {
        console.error('[WA] Erro ao enviar:', err.message);
        registrarDisparo({ func_id, nome_func: nome || '', numero, etapa, mensagem, status: 'erro' });
        res.status(500).json({ ok: false, erro: err.message });
    }
});

// Ligacao WhatsApp (3 bipes / 5s / encerra automaticamente)
// Body: { numero, nome?, func_id? }
app.post('/call', async (req, res) => {
    const { numero, nome, func_id } = req.body;
    console.log(`[HTTP-DEBUG] Recebida solicitacao de chamada: ${nome} (${numero})`);
    if (!numero) return res.status(400).json({ ok: false, erro: 'numero obrigatorio' });
    if (estadoWA !== 'conectado' || !client) {
        return res.status(503).json({ ok: false, erro: 'WA nao conectado' });
    }
    try {
        const chatId = await resolverChatId(numero);

        // ── Tenta ligacao de voz real via API interna do WhatsApp Web ──────────
        // Estrategia: inicia chamada → aguarda 20s (≈ 4-5 bipes) → encerra
        let chamadaRealFeita = false;
        let motivoFalha     = null;
        try {
            const result = await client.pupPage.evaluate(async (cid) => {
                const Store = window.Store || {};
                const CallMgr = Store.Call || Store.Calls || null;
                if (CallMgr && typeof CallMgr.sendOffer === 'function') {
                    const wid = { _serialized: cid, server: 'c.us', user: cid.replace('@c.us', '') };
                    await CallMgr.sendOffer(wid, 'audio');
                    return { ok: true };
                } else if (Store.Cmd && typeof Store.Cmd.call === 'function') {
                    Store.Cmd.call(cid, 'audio');
                    return { ok: true };
                } else {
                    return { ok: false, motivo: 'API_CALL_NOT_FOUND' };
                }
            }, chatId);

            if (result.ok) {
                chamadaRealFeita = true;
                console.log(`[WA] → Chamada iniciada para ${nome || numero} — aguardando ${CALL_DURATION_MS/1000}s...`);
                await new Promise(r => setTimeout(r, CALL_DURATION_MS));

                // Encerra a chamada automaticamente
                await client.pupPage.evaluate(() => {
                    const Store = window.Store || {};
                    const CallMgr = Store.Call || Store.Calls || null;
                    if (CallMgr) {
                        const calls = Object.values(
                            CallMgr.models || CallMgr._models || (CallMgr.getModelsArray ? { _: CallMgr.getModelsArray() } : {})
                        );
                        const list = Array.isArray(calls[0]) ? calls[0] : calls;
                        if (list.length > 0) {
                            const c = list[0];
                            if (c && c.sendReject) c.sendReject();
                            else if (c && c.reject) c.reject();
                        }
                    } else if (Store.Cmd && typeof Store.Cmd.endCall === 'function') {
                        Store.Cmd.endCall();
                    }
                });
                console.log(`[WA] → Chamada encerrada automaticamente (${CALL_DURATION_MS/1000}s)`);
            } else {
                motivoFalha = result.motivo;
            }

        } catch (callErr) {
            motivoFalha = 'EXECUTION_ERROR';
            console.warn('[WA] Chamada de voz real falhou — usando aviso de texto:', callErr.message);
        }

        // ── Mensagem de encerramento final (enviada sempre) ────────────────────
        const aviso = chamadaRealFeita
            ? '📵 Ligação encerrada — Você não atendeu. Ausência registrada no sistema. Ponto decrementado.'
            : '📞 ⚠️ AVISO FINAL — Sem resposta registrada. Ponto decrementado.';
        await client.sendMessage(chatId, aviso);

        registrarDisparo({ func_id, nome_func: nome || '', numero, etapa: 4, mensagem: '[LIGACAO-3-BIPES]', status: 'enviado' });
        console.log(`[WA] → Etapa 4 concluida | ${nome || numero} | chamada_real=${chamadaRealFeita} | motivo=${motivoFalha || 'sucesso'}`);
        res.json({ ok: true, chamada_real: chamadaRealFeita, duracao_s: CALL_DURATION_MS / 1000, motivo: motivoFalha });

    } catch (err) {
        console.error('[WA] Erro ao ligar:', err.message);
        res.status(500).json({ ok: false, erro: err.message });
    }
});

// Fila de mensagens recebidas
// ?numero=XX filtra por numero especifico
// ?nome=Joao filtra por nome do contato
app.get('/messages', (req, res) => {
    const filtroNumero = req.query.numero ? normalizarNumero(req.query.numero) : null;
    const filtroNome   = req.query.nome   ? req.query.nome.toLowerCase() : null;

    if (!filtroNumero && !filtroNome) {
        // Retorna tudo e limpa fila
        return res.json(filaMensagens.splice(0));
    }

    const idxs = [];
    const resultado = filaMensagens.filter((m, i) => {
        let match = false;
        if (filtroNumero) {
            match = m.numero_limpo.includes(filtroNumero) ||
                    filtroNumero.includes(m.numero_limpo);
        }
        if (!match && filtroNome && m.nome_contato) {
            match = nomeSimilar(m.nome_contato, filtroNome);
        }
        if (match) idxs.push(i);
        return match;
    });

    // Remove encontrados da fila (de tras pra frente)
    for (let i = idxs.length - 1; i >= 0; i--) {
        filaMensagens.splice(idxs[i], 1);
    }
    res.json(resultado);
});

// Verifica se ha resposta recebida de um numero (sem drenar a fila)
// ?numero=XX  obrigatorio
// ?from_ts=ISO_TIMESTAMP  opcional — so retorna resp mais recente que este timestamp
app.get('/check-response', (req, res) => {
    const filtroNumero = req.query.numero ? normalizarNumero(req.query.numero) : null;
    const fromTs = req.query.from_ts ? new Date(req.query.from_ts) : null;

    if (!filtroNumero) {
        return res.status(400).json({ respondeu: false, erro: 'numero obrigatorio' });
    }

    // Gera variantes do numero para busca robusta
    const variantes = new Set([filtroNumero]);
    let base = filtroNumero;
    if (!base.startsWith('55')) base = '55' + base;
    variantes.add(base);
    if (base.length === 13) variantes.add(base.slice(0, 4) + base.slice(5)); // sem 9
    if (base.length === 12) variantes.add(base.slice(0, 4) + '9' + base.slice(4)); // com 9

    // 1) Busca direta por variante
    let resp = null;
    for (const v of variantes) {
        if (ultimasRespostas[v]) { resp = ultimasRespostas[v]; break; }
    }

    // 2) Busca ampla: chave contem filtro ou vice-versa
    if (!resp) {
        for (const [chave, entry] of Object.entries(ultimasRespostas)) {
            if (chave.includes(filtroNumero) || filtroNumero.includes(chave)) {
                resp = entry; break;
            }
        }
    }

    const chavesAtuais = Object.keys(ultimasRespostas);
    console.log(`[CHECK-RESP] filtro=${filtroNumero} variantes=${[...variantes].join('|')} chaves=${chavesAtuais.join('|')||'vazio'} achou=${!!resp}`);

    if (!resp) return res.json({ respondeu: false });

    if (fromTs && new Date(resp.hora) <= fromTs) {
        return res.json({ respondeu: false, motivo: 'resposta anterior ao disparo' });
    }

    res.json({ respondeu: true, texto: resp.texto, nome_contato: resp.nome_contato, hora: resp.hora });
});


// Limpa ultima resposta de um numero (chamar apos confirmar que respondeu)
// DELETE /clear-response?numero=XX
app.delete('/clear-response', (req, res) => {
    const filtroNumero = req.query.numero ? normalizarNumero(req.query.numero) : null;
    if (filtroNumero) {
        // Remove todas as variantes
        const variantes = new Set([filtroNumero]);
        let base = filtroNumero;
        if (!base.startsWith('55')) base = '55' + base;
        variantes.add(base);
        if (base.length === 13) variantes.add(base.slice(0, 4) + base.slice(5));
        if (base.length === 12) variantes.add(base.slice(0, 4) + '9' + base.slice(4));
        for (const v of variantes) delete ultimasRespostas[v];
        // Limpeza ampla: remove chaves que contem o filtro
        for (const chave of Object.keys(ultimasRespostas)) {
            if (chave.includes(filtroNumero) || filtroNumero.includes(chave)) {
                delete ultimasRespostas[chave];
            }
        }
    }
    res.json({ ok: true });
});




// Debug: estado interno do servidor (para diagnostico via check_msgs.py)
app.get('/debug-state', (req, res) => {
    res.json({
        estadoWA,
        numeroConectado,
        nomeConectado,
        msgs_na_fila: filaMensagens.length,
        fila: filaMensagens,
        ultimasRespostas,
        total_disparos: historicoDisparos.length
    });
});

// Historico de disparos (todos)
app.get('/disparos', (req, res) => {
    const { func_id, etapa, status, limit } = req.query;
    let lista = [...historicoDisparos];
    if (func_id)  lista = lista.filter(d => String(d.func_id) === String(func_id));
    if (etapa)    lista = lista.filter(d => String(d.etapa)    === String(etapa));
    if (status)   lista = lista.filter(d => d.status           === status);
    if (limit)    lista = lista.slice(-parseInt(limit));
    res.json(lista);
});

// Disparos de um funcionario especifico
app.get('/disparos/:func_id', (req, res) => {
    const fid = req.params.func_id;
    res.json(historicoDisparos.filter(d => String(d.func_id) === fid));
});

// Atualizar status de um disparo (respondeu, nao_respondeu, etc.)
app.patch('/disparos/:id/status', (req, res) => {
    const id     = parseInt(req.params.id);
    const { status } = req.body;
    const disparo = historicoDisparos.find(d => d.id === id);
    if (!disparo) return res.status(404).json({ erro: 'Disparo nao encontrado' });
    disparo.status = status;
    disparo.hora_resposta = status === 'respondeu' ? new Date().toISOString() : null;
    res.json(disparo);
});

// Desconectar sessao (para troca de numero)
app.post('/disconnect', async (req, res) => {
    console.log('[WA] Desconectando sessao atual (intencional)...');
    try {
        if (client) {
            // Sinaliza desconexao intencional para evitar auto-reconexao
            client.removeAllListeners('disconnected');
            await client.destroy();
            client = null;
        }
        if (fs.existsSync(SESSION_DIR)) {
            fs.rmSync(SESSION_DIR, { recursive: true, force: true });
            console.log('[WA] Dados de sessao removidos.');
        }
        estadoWA = 'desconectado';
        qrBase64 = null;
        numeroConectado = null;
        nomeConectado   = null;

        // Reinicia para gerar novo QR
        setTimeout(() => { client = criarCliente(); }, 1500);
        res.json({ ok: true, mensagem: 'Sessao encerrada. Novo QR sera gerado em instantes.' });
    } catch (err) {
        console.error('[WA] Erro ao desconectar:', err.message);
        res.status(500).json({ ok: false, erro: err.message });
    }
});

// ── INICIAR SERVIDOR ───────────────────────────────────────────────
app.listen(PORT, '127.0.0.1', () => {
    console.log('');
    console.log('╔══════════════════════════════════════════╗');
    console.log('║  JOTA WA-Server v2.0 — Porta ' + PORT + '       ║');
    console.log('╚══════════════════════════════════════════╝');
    console.log('[WA] Aguardando autenticacao WhatsApp...');
    console.log('[WA] Se for a primeira vez, um QR aparecera abaixo.\n');
});
