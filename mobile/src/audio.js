// Utilidades puras (sem React Native): fáceis de testar com `node --test`.

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
const LUT = new Uint8Array(256).fill(255);
for (let i = 0; i < 64; i++) LUT[B64.charCodeAt(i)] = i;

/** base64 -> Uint8Array (ignora '=' e quebras de linha). */
function b64ToBytes(s) {
  const out = new Uint8Array(Math.floor((s.length * 3) / 4));
  let acc = 0;
  let bits = 0;
  let o = 0;
  for (let i = 0; i < s.length; i++) {
    const v = LUT[s.charCodeAt(i)];
    if (v === 255) continue;
    acc = (acc << 6) | v;
    bits += 6;
    if (bits >= 8) {
      bits -= 8;
      out[o++] = (acc >> bits) & 0xff;
      acc &= (1 << bits) - 1;
    }
  }
  return out.subarray(0, o);
}

/** Nível (0..1) de um bloco PCM s16le, para o medidor da tela. */
function levelOf(bytes) {
  const n = bytes.length >> 1;
  if (!n) return 0;
  let sum = 0;
  let count = 0;
  for (let i = 0; i < n; i += 4) {
    let v = bytes[2 * i] | (bytes[2 * i + 1] << 8);
    if (v >= 32768) v -= 65536;
    sum += v * v;
    count++;
  }
  const rms = Math.sqrt(sum / count) / 32768;
  return Math.min(1, Math.sqrt(rms) * 1.6);
}

const ERRORS = {
  pin: 'PIN incorreto. Confira o PIN na aba App do mic.o no PC.',
  locked: 'Muitas tentativas erradas. Aguarde 30 segundos.',
  bad_hello: 'O PC não entendeu a conexão. Atualize o mic.o no PC.',
  sink: 'O PC está sem o microfone virtual. Ative-o no mic.o.',
};

function friendlyError(reason) {
  return ERRORS[reason] || `Erro do PC: ${reason}`;
}

/** Valida IP/host e porta digitados. Retorna mensagem de erro ou null. */
function validateTarget(host, port, pin) {
  const h = (host || '').trim();
  if (!h) return 'Digite o endereço (IP) do PC.';
  if (!/^[A-Za-z0-9.\-]+$/.test(h)) return 'Endereço inválido. Use só o IP, por exemplo 192.168.0.12.';
  const p = Number((port || '').trim());
  if (!Number.isInteger(p) || p < 1 || p > 65535) return 'Porta inválida.';
  if (!/^\d{6}$/.test((pin || '').trim())) return 'O PIN tem 6 dígitos.';
  return null;
}

/** Se o usuário colar "192.168.0.12:8765", separa host e porta. */
function splitHostPort(text) {
  const m = /^\s*([A-Za-z0-9.\-]+):(\d{1,5})\s*$/.exec(text || '');
  return m ? { host: m[1], port: m[2] } : null;
}

module.exports = { b64ToBytes, levelOf, friendlyError, validateTarget, splitHostPort };
