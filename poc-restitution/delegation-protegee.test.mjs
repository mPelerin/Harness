import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { test } from 'node:test';
import { createTestDelegation } from './delegation-protegee.mjs';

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
  const handle = createTestDelegation({
    issuer, audience, scope,
    publicKey: publicKey.export({ type: 'spki', format: 'pem' }),
    bindings: [{ account, thread, project }],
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

test('le compte authentifié délègue uniquement au projet enregistré pour ce fil', async () => {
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

test('la portée et chaque paire compte-fil doivent être autorisées', async () => {
  const { call, calls } = fixture();
  assert.equal((await call(token({ scope: 'pont:lecture' }))).status, 403);
  assert.equal((await call(token({ sub: 'autre-compte-fictif' }))).status, 403);
  assert.equal((await call(token(), { 'openai/session': 'fil-non-enregistre' })).status, 403);
  assert.equal((await call(token(), { 'openai/session': 'fil-non-enregistre' })).status, 403);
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
