// LAB uniquement : rattachements en mémoire, sans activation du pont réel.
const valid = value => typeof value === 'string' && value.trim().length > 0;
const key = (issuer, account) => JSON.stringify([issuer, account]);

export function createBindings() {
  const records = new Map();
  return Object.freeze({
    create({ issuer, account, project, expires }) {
      if (![issuer, account, project].every(valid) || !Number.isSafeInteger(expires)) throw new TypeError('Rattachement invalide');
      const id = key(issuer, account);
      const old = records.get(id);
      if (old) {
        if (old.project !== project || old.expires !== expires) throw new TypeError('Rattachement déjà défini');
        return;
      }
      records.set(id, { project, expires, revoked: false, effect: null });
    },
    revoke({ issuer, account }) {
      const record = records.get(key(issuer, account));
      if (record) record.revoked = true;
    },
    async run({ issuer, account, now, execute }) {
      const record = records.get(key(issuer, account));
      if (!record || record.revoked || record.expires <= now) return false;
      if (!record.effect) record.effect = Promise.resolve().then(() => execute(record.project));
      await record.effect;
      return true;
    },
  });
}
