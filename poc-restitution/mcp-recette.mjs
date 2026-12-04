import { createServer } from 'node:http';

const metadataPrefix = '/.well-known/oauth-protected-resource';
const localRoute = '/mcp';

function httpsUrl(value, label) {
  const url = typeof value === 'string' && URL.parse(value);
  if (!url || !value.startsWith('https://') || /[\s#"\\]/.test(value) ||
      url.username || url.password) {
    throw new TypeError(`${label} doit être une URL HTTPS sans identifiants ni fragment`);
  }
  return url;
}

export function startMcpRecette({ issuer, resource, port = 0 }) {
  if (!Number.isInteger(port) || port < 0 || port > 65535) {
    throw new RangeError('Port de recette invalide');
  }
  httpsUrl(issuer, 'Issuer');
  if (issuer.includes('?')) throw new TypeError('Issuer ne doit pas contenir de requête');
  const resourceUrl = httpsUrl(resource, 'Ressource');
  const metadataPath = resourceUrl.pathname === '/' ? metadataPrefix : metadataPrefix + resourceUrl.pathname;
  const metadataRoute = metadataPath + resourceUrl.search;
  const metadata = JSON.stringify({
    resource,
    authorization_servers: [issuer],
    bearer_methods_supported: ['header'],
  });
  const challenge = `Bearer resource_metadata="${resourceUrl.origin}${metadataRoute}"`;

  return createServer((request, response) => {
    response.setHeader('Cache-Control', 'no-store');
    if (request.headers.origin !== undefined) {
      response.writeHead(403).end();
      return;
    }
    if (request.url === metadataRoute || request.url === metadataPrefix + localRoute) {
      if (request.method !== 'GET') {
        response.writeHead(405, { Allow: 'GET' }).end();
        return;
      }
      response.writeHead(200, { 'Content-Type': 'application/json' }).end(metadata);
      return;
    }
    if (request.url === localRoute) {
      // Aucun vérificateur de jeton raccordé dans cette recette.
      response.writeHead(401, { 'WWW-Authenticate': challenge }).end();
      return;
    }
    response.writeHead(404).end();
  }).listen(port, '127.0.0.1');
}

if (import.meta.main) {
  const server = startMcpRecette({
    issuer: process.env.MCP_RECETTE_ISSUER,
    resource: process.env.MCP_RECETTE_RESOURCE,
    port: Number(process.env.MCP_RECETTE_PORT || '18861'),
  });
  server.once('listening', () => process.stdout.write(`127.0.0.1:${server.address().port}\n`));
}
