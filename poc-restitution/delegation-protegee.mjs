import { createPublicKey, verify } from 'node:crypto';

const text = (value) => typeof value === 'string' && value.trim().length > 0;
const bindingKey = (account, thread) => JSON.stringify([account, thread]);
const decode = (part) => JSON.parse(Buffer.from(part, 'base64url').toString('utf8'));

function authenticatedClaims(authorization, { key, issuer, audience, now }) {
  if (!authorization || authorization.length > 8192) return null;
  const match = /^Bearer ([\w-]+)\.([\w-]+)\.([\w-]+)$/i.exec(authorization);
  if (!match) return null;
  const [, header, payload, signature] = match;
  try {
    const { alg, typ, crit } = decode(header);
    if (alg !== 'RS256' || typ !== 'at+jwt' || crit !== undefined) return null;
    if (!verify('sha256', Buffer.from(header + '.' + payload), key, Buffer.from(signature, 'base64url'))) {
      return null;
    }
    const claims = decode(payload);
    const audiences = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
    if (claims.iss !== issuer || !audiences.every(text) || !audiences.includes(audience) ||
        !text(claims.sub) || !Number.isSafeInteger(claims.exp) || claims.exp <= now ||
        (claims.nbf !== undefined && (!Number.isSafeInteger(claims.nbf) || claims.nbf > now))) {
      return null;
    }
    return claims;
  } catch {
    return null;
  }
}

async function readThread(body) {
  try {
    const chunks = [];
    let size = 0;
    for await (const chunk of body) {
      size += chunk.byteLength;
      if (size > 4096) return null;
      chunks.push(chunk);
    }
    const data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    const thread = data['openai/session'];
    return Object.keys(data).length === 1 && text(thread) ? thread : null;
  } catch {
    return null;
  }
}

export function createTestDelegation({ issuer, audience, scope, publicKey, bindings, execute,
  clock = () => Math.floor(Date.now() / 1000) }) {
  const issuerUrl = new URL(issuer);
  if (issuerUrl.protocol !== 'https:' || issuerUrl.username || issuerUrl.password ||
      issuerUrl.search || issuerUrl.hash || !text(audience) || !text(scope) || /\s/.test(scope) ||
      typeof execute !== 'function' || typeof clock !== 'function' || !Array.isArray(bindings)) {
    throw new TypeError('Configuration de délégation invalide');
  }
  const key = createPublicKey(publicKey);
  if (key.asymmetricKeyType !== 'rsa' || key.asymmetricKeyDetails.modulusLength < 2048) {
    throw new TypeError('Clé publique RSA de 2048 bits minimum requise');
  }

  const projects = new Map();
  for (const { account, thread, project } of bindings) {
    const id = bindingKey(account, thread);
    if (![account, thread, project].every(text) || projects.has(id)) {
      throw new TypeError('Rattachement opérateur invalide ou en double');
    }
    projects.set(id, project);
  }

  return async function handle(request) {
    if (new URL(request.url).pathname !== '/test/delegation') return new Response(null, { status: 404 });
    if (request.method !== 'POST') return new Response(null, { status: 405, headers: { allow: 'POST' } });

    const now = clock();
    const claims = Number.isSafeInteger(now) && authenticatedClaims(request.headers.get('authorization'),
      { key, issuer, audience, now });
    if (!claims) return new Response(null, { status: 401, headers: { 'www-authenticate': 'Bearer' } });
    if (typeof claims.scope !== 'string' || !claims.scope.split(' ').includes(scope)) {
      return new Response(null, { status: 403 });
    }

    const thread = await readThread(request.body);
    if (thread === null) return new Response(null, { status: 400 });
    const project = projects.get(bindingKey(claims.sub, thread));
    if (project === undefined) return new Response(null, { status: 403 });

    try {
      await execute({ project, operation: 'simulation' });
      return new Response(null, { status: 204 });
    } catch {
      return new Response(null, { status: 503 });
    }
  };
}
