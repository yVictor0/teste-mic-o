const test = require('node:test');
const assert = require('node:assert');
const { b64ToBytes, levelOf, validateTarget, splitHostPort, friendlyError } = require('../src/audio');

test('b64ToBytes decodes like Buffer for many lengths', () => {
  for (let n = 0; n < 200; n++) {
    const buf = Buffer.from(Array.from({ length: n }, (_, i) => (i * 37 + n) & 255));
    const got = b64ToBytes(buf.toString('base64'));
    assert.deepStrictEqual(Buffer.from(got), buf, `length ${n}`);
  }
});

test('b64ToBytes ignores newlines and handles empty', () => {
  assert.strictEqual(b64ToBytes('').length, 0);
  const buf = Buffer.from('hello world, mic.o');
  const b64 = buf.toString('base64');
  assert.deepStrictEqual(Buffer.from(b64ToBytes(b64.slice(0, 8) + '\n' + b64.slice(8))), buf);
});

test('levelOf: silence is 0 and a loud tone is high', () => {
  assert.strictEqual(levelOf(new Uint8Array(4096)), 0);
  const tone = Buffer.alloc(4096);
  for (let i = 0; i < 2048; i++) tone.writeInt16LE(Math.round(16000 * Math.sin(i / 3)), i * 2);
  const lvl = levelOf(tone);
  assert.ok(lvl > 0.5 && lvl <= 1, `level ${lvl}`);
});

test('validateTarget', () => {
  assert.strictEqual(validateTarget('192.168.0.12', '8765', '123456'), null);
  assert.match(validateTarget('', '8765', '123456'), /endereço/i);
  assert.match(validateTarget('192.168.0.12 ; rm', '8765', '123456'), /inválido/i);
  assert.match(validateTarget('192.168.0.12', '99999', '123456'), /porta/i);
  assert.match(validateTarget('192.168.0.12', '8765', '12'), /PIN/);
});

test('splitHostPort', () => {
  assert.deepStrictEqual(splitHostPort('192.168.0.12:8765'), { host: '192.168.0.12', port: '8765' });
  assert.strictEqual(splitHostPort('192.168.0.12'), null);
});

test('friendlyError knows the server reasons', () => {
  for (const r of ['pin', 'locked', 'bad_hello', 'sink']) assert.ok(friendlyError(r).length > 10);
  assert.match(friendlyError('xyz'), /xyz/);
});
