import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createBindings } from './rattachements.mjs';

test('cycle de vie, idempotence et projet fixé côté serveur', async () => {
  const bindings = createBindings();
  const binding = { issuer: 'emetteur-test', account: 'sujet-test', project: 'projet-test', expires: 100 };
  bindings.create(binding);
  bindings.create(binding);
  assert.throws(() => bindings.create({ ...binding, project: 'autre-projet' }));
  let calls = 0;
  const run = (now, issuer = binding.issuer) => bindings.run({ issuer, account: binding.account, now,
    execute: async project => { assert.equal(project, binding.project); calls++; } });
  assert.equal(await run(100), false);
  assert.equal(await run(99, 'autre-emetteur'), false);
  assert.equal(calls, 0);
  assert.deepEqual(await Promise.all([run(99), run(99)]), [true, true]);
  assert.equal(calls, 1);
  bindings.revoke(binding);
  bindings.revoke(binding);
  bindings.create(binding);
  assert.equal(await run(99), false);
  assert.equal(calls, 1);
});
