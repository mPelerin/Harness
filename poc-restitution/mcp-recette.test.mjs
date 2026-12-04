import assert from 'node:assert/strict';
import { once } from 'node:events';
import { test } from 'node:test';
import { startMcpRecette } from './mcp-recette.mjs';

const issuer = 'https://oauth.example.test/realms/recette';
const resource = 'https://pont.example.test/recette/mcp';
const metadataPath = '/.well-known/oauth-protected-resource/recette/mcp';

async function local(t, config = { issuer, resource }) {
  const server = startMcpRecette(config);
  t.after(() => new Promise((resolve, reject) => {
    server.close((error) => error ? reject(error) : resolve());
  }));
  await once(server, 'listening');
  const { address, port } = server.address();
  assert.equal(address, '127.0.0.1');
  return (path, options) => fetch(`http://${address}:${port}${path}`, options);
}

test('la découverte publique annonce la ressource et l’émetteur configurés', async (t) => {
  const request = await local(t);
  const response = await request(metadataPath);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get('content-type'), 'application/json');
  assert.deepEqual(await response.json(), {
    resource,
    authorization_servers: [issuer],
    bearer_methods_supported: ['header'],
  });
  assert.equal((await request(metadataPath, { method: 'POST' })).status, 405);
  assert.equal((await request('/autre')).status, 404);
});

test('la recette annonce la découverte et refuse toute initialisation ou demande d’outil', async (t) => {
  const request = await local(t);
  for (const [method, authorization] of [
    ['initialize', undefined],
    ['initialize', 'Bearer jeton-inerte-de-recette'],
    ['tools/list', 'Bearer jeton-inerte-de-recette'],
    ['tools/call', 'Bearer jeton-inerte-de-recette'],
  ]) {
    const headers = { 'content-type': 'application/json', accept: 'application/json, text/event-stream' };
    if (authorization) headers.authorization = authorization;
    const response = await request('/mcp', {
      method: 'POST',
      headers,
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params: { _meta: { 'openai/session': 'fictif' } } }),
    });
    assert.equal(response.status, 401, method);
    assert.equal(response.headers.get('www-authenticate'),
      `Bearer resource_metadata="https://pont.example.test${metadataPath}"`);
    assert.equal(await response.text(), '');
  }
});

test('le chemin local diffère du chemin OAuth public sans changer la découverte annoncée', async (t) => {
  const request = await local(t);
  const discovery = await request('/.well-known/oauth-protected-resource/mcp');
  assert.equal(discovery.status, 200);
  assert.deepEqual(await discovery.json(), await (await request(metadataPath)).json());
  assert.equal((await request('/recette/mcp', { method: 'POST' })).status, 404);
  const response = await request('/mcp', { method: 'POST' });
  assert.equal(response.status, 401);
  assert.equal(response.headers.get('www-authenticate'),
    `Bearer resource_metadata="https://pont.example.test${metadataPath}"`);
});

test('une origine de navigateur est refusée sur la boucle locale', async (t) => {
  const request = await local(t);
  const response = await request('/mcp', { headers: { origin: 'https://client.example.test' } });
  assert.equal(response.status, 403);
});

test('une configuration absente ou sans HTTPS ne démarre pas la recette', () => {
  assert.throws(() => startMcpRecette({ resource }), /Issuer/);
  assert.throws(() => startMcpRecette({ issuer, resource: 'http://pont.example.test/mcp' }), /Ressource/);
});
