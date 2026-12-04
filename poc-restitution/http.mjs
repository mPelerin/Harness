import { createServer } from 'node:http';
import { parseArgs } from 'node:util';
import { declencheurReel, fauxHermes, hermesReel } from './hermes.mjs';
import { chargerCible, createDispatcher } from './server.mjs';

const { values } = parseArgs({
  options: { cible: { type: 'string' }, cle: { type: 'string' }, faux: { type: 'boolean' } },
});
const port = Number(process.env.PASEO_POC_PORT || 18762);
if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error('Port de test invalide.');
if (Boolean(values.faux) === Boolean(values.cle)) {
  throw new Error('Mode explicite requis : --faux ou --cle <fichier de clé>.');
}
if (values.faux && port === 18761) throw new Error('Le port 18761 est réservé à l\'unité dédiée : pas de faux Hermès dessus.');

const trace = (entry) => process.stderr.write(JSON.stringify(entry) + '\n');
const allowedOrigins = new Set(['https://chatgpt.com', 'https://platform.openai.com']);
const hermes = values.faux ? fauxHermes({ delaiMs: 3000 }) : hermesReel({ cheminCle: values.cle });
const dispatch = createDispatcher({
  cible: chargerCible(values.cible),
  hermes,
  declencheur: values.faux ? hermes : declencheurReel({ cheminCle: values.cle }),
  trace,
});

function json(response, status, value) {
  response.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  response.end(JSON.stringify(value));
}

const server = createServer(async (request, response) => {
  if (request.headers.origin && !allowedOrigins.has(request.headers.origin)) {
    response.writeHead(403).end();
    return;
  }
  if (request.url === '/health' && request.method === 'GET') {
    json(response, 200, { status: 'ok' });
    return;
  }
  if (request.url !== '/mcp') {
    response.writeHead(404).end();
    return;
  }
  if (request.method !== 'POST') {
    response.writeHead(405, { Allow: 'POST' }).end();
    return;
  }
  if (request.headers['content-type']?.split(';')[0].trim() !== 'application/json') {
    response.writeHead(415).end();
    return;
  }

  const chunks = [];
  let size = 0;
  try {
    for await (const chunk of request) {
      size += chunk.length;
      if (size > 64 * 1024) {
        response.writeHead(413).end();
        return;
      }
      chunks.push(chunk);
    }
    const message = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    if (!message || typeof message !== 'object' || message.jsonrpc !== '2.0'
        || typeof message.method !== 'string') {
      json(response, 400, { jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Requête invalide.' } });
      return;
    }
    const reply = await dispatch(message);
    if (reply) json(response, 200, reply);
    else response.writeHead(202).end();
  } catch {
    json(response, 400, { jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Requête illisible.' } });
  }
});

server.listen(port, '127.0.0.1', () => {
  const { address, port: ouvert } = server.address();
  trace({ evenement: 'ecoute', hote: address, port: ouvert, hermes: values.faux ? 'faux' : 'reel' });
});
