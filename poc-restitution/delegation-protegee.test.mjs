import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { test } from 'node:test';
import { createTestDelegation } from './delegation-protegee.mjs';
import { createBindings } from './rattachements.mjs';

const { privateKey, publicKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const issuer = 'https://oauth.pont.example.test';
const audience = 'urn:exemple:pont-test';
const scope = 'pont:test';
const account = 'compte-fictif';
const thread = 'fil-enregistre-fictif';
const project = 'projet-fictif';
const now = 2_000_000_000;

function token(claims = {}, signingKey = privateKey) {
  const encode = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
  const message = [
    encode({ alg: 'RS256', typ: 'at+jwt' }),
    encode({ iss: issuer, aud: audience, sub: account, exp: now + 60, scope, ...claims }),
  ].join('.');
  return message + '.' + sign('sha256', Buffer.from(message), signingKey).toString('base64url');
}

function fixture() {
  const calls = [];
  const bindings = createBindings();
  bindings.create({ issuer, account, project, expires: now + 60 });
  const handle = createTestDelegation({
    issuer, audience, scope,
    publicKey: publicKey.export({ type: 'spki', format: 'pem' }),
    bindings,
    clock: () => now,
    execute: async (call) => { calls.push(call); },
  });
  const call = (accessToken, body = { 'openai/session': thread }) => handle(new Request(
    'http://localhost/test/delegation',
    {
      method: 'POST',
      headers: accessToken ? { authorization: `Bearer ${accessToken}` } : {},
      body: JSON.stringify(body),
    },
  ));
  return { calls, call };
}

test('le compte authentifié délègue au projet enregistré côté serveur', async () => {
  const { call, calls } = fixture();
  const response = await call(token());
  assert.equal(response.status, 204);
  assert.deepEqual(calls, [{ project, operation: 'simulation' }]);
});

test('le service exige un jeton valide pour cet émetteur, cette audience et cette période', async () => {
  const { call, calls } = fixture();
  const otherKey = generateKeyPairSync('rsa', { modulusLength: 2048 }).privateKey;
  for (const [label, accessToken] of [
    ['absent', undefined],
    ['non signé', 'jeton-fictif-non-signe'],
    ['signature non reconnue', token({}, otherKey)],
    ['émetteur différent', token({ iss: 'https://autre.example.test' })],
    ['audience différente', token({ aud: ['urn:exemple:autre-service'] })],
    ['expiration atteinte', token({ exp: now })],
    ['expiration absente', token({ exp: undefined })],
    ['pas encore valide', token({ nbf: now + 60 })],
    ['compte absent', token({ sub: undefined })],
  ]) {
    assert.equal((await call(accessToken)).status, 401, label);
  }
  assert.deepEqual(calls, []);
});

test('la portée et le compte doivent être autorisés', async () => {
  const { call, calls } = fixture();
  assert.equal((await call(token({ scope: 'pont:lecture' }))).status, 403);
  assert.equal((await call(token({ sub: 'autre-compte-fictif' }))).status, 403);
  assert.deepEqual(calls, []);
});

test('la requête accepte seulement la référence de corrélation du fil', async () => {
  const { call, calls } = fixture();
  for (const body of [
    {},
    { 'openai/session': '' },
    { 'openai/session': thread, 'openai/subject': account },
    { 'openai/session': thread, project },
    { 'openai/session': thread, operation: 'simulation' },
  ]) {
    assert.equal((await call(token(), body)).status, 400);
  }
  assert.deepEqual(calls, []);
});

test('LAB : rattachement vivant, refus et déduplication simultanée', async () => {
  const { createBindings } = await import('./rattachements.mjs');
  const bindings = createBindings();
  bindings.create({ issuer, account, project, expires: now + 10 });
  let count = 0;
  const handle = createTestDelegation({ issuer, audience, scope, publicKey: publicKey.export({ type: 'spki', format: 'pem' }), bindings,
    clock: () => now, execute: async () => { count++; await Promise.resolve(); } });
  const call = (t = token(), body = { 'openai/session': thread }) => handle(new Request(
    'http://localhost/test/delegation', { method: 'POST', headers: { authorization: `Bearer ${t}` }, body: JSON.stringify(body) }));
  assert.deepEqual((await Promise.all([call(), call()])).map(r => r.status), [204, 204]);
  assert.equal((await call(token(), { 'openai/session': 'autre-fil' })).status, 204);
  assert.equal(count, 1);
  assert.equal((await call(token({ scope: 'autre' }))).status, 403);
  assert.equal((await call(token({ sub: 'autre' }))).status, 403);
  assert.equal((await call(token(), {})).status, 400);
  assert.equal((await call(token(), { 'openai/session': thread, project: 'autre' })).status, 400);
  bindings.revoke({ issuer, account });
  assert.equal((await call()).status, 403);
  assert.equal(count, 1);
});
