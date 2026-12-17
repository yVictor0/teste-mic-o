import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  KeyboardAvoidingView,
  PermissionsAndroid,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
  useColorScheme,
} from 'react-native';
import { StatusBar } from 'expo-status-bar';
import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake';
import AsyncStorage from '@react-native-async-storage/async-storage';
import LiveAudioStream from 'react-native-live-audio-stream';

import { b64ToBytes, friendlyError, levelOf, splitHostPort, validateTarget } from './src/audio';

const GREEN = '#22c55e';
const RED = '#ef4444';
const BLUE = '#3b82f6';
const DARK = { bg: '#0f1215', card: '#181c21', border: '#262c33', text: '#e8eaed', muted: '#8b929c', input: '#101419' };
const LIGHT = { bg: '#f3f5f7', card: '#ffffff', border: '#e1e5ea', text: '#16191d', muted: '#6a737d', input: '#f3f5f7' };

const STORE_KEY = 'mic-o-settings-v1';
const DEVICE = (Platform.constants && Platform.constants.Model) || 'Android';
const KEEP_AWAKE_TAG = 'mic-o';

export default function App() {
  const scheme = useColorScheme();
  const c = scheme === 'light' ? LIGHT : DARK;
  const s = makeStyles(c);

  const [host, setHost] = useState('');
  const [port, setPort] = useState('8765');
  const [pin, setPin] = useState('');
  const [denoise, setDenoise] = useState(false);
  const [muted, setMuted] = useState(false);
  const [status, setStatus] = useState('idle'); // idle | connecting | live
  const [msg, setMsg] = useState('');
  const [level, setLevel] = useState(0);
  const [loaded, setLoaded] = useState(false);

  const wsRef = useRef(null);
  const wantRef = useRef(false);
  const retryRef = useRef(null);
  const liveRef = useRef(false);
  const micOnRef = useRef(false);
  const mutedRef = useRef(false);
  const lastLevelAt = useRef(0);
  const cfgRef = useRef({});
  cfgRef.current = { host, port, pin, denoise };
  mutedRef.current = muted;

  // ---- configurações salvas -------------------------------------------------
  useEffect(() => {
    (async () => {
      try {
        const raw = await AsyncStorage.getItem(STORE_KEY);
        if (raw) {
          const v = JSON.parse(raw);
          if (v.host) setHost(v.host);
          if (v.port) setPort(String(v.port));
          if (v.pin) setPin(v.pin);
          if (typeof v.denoise === 'boolean') setDenoise(v.denoise);
        }
      } catch (e) {
        // sem configuração salva: tudo bem
      }
      setLoaded(true);
    })();
  }, []);

  useEffect(() => {
    if (!loaded) return;
    AsyncStorage.setItem(STORE_KEY, JSON.stringify({ host, port, pin, denoise })).catch(() => {});
  }, [loaded, host, port, pin, denoise]);

  // ---- microfone -------------------------------------------------------------
  useEffect(() => {
    // registra o ouvinte uma única vez; só envia enquanto a conexão está "live"
    const sub = LiveAudioStream.on('data', (b64) => {
      const ws = wsRef.current;
      if (!liveRef.current || !ws || ws.readyState !== 1) return;
      const bytes = b64ToBytes(b64);
      const now = Date.now();
      if (now - lastLevelAt.current > 100) {
        lastLevelAt.current = now;
        setLevel(mutedRef.current ? 0 : levelOf(bytes));
      }
      if (mutedRef.current) bytes.fill(0); // mudo = silêncio (mantém o fluxo vivo)
      ws.send(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
    });
    return () => {
      try {
        if (sub && sub.remove) sub.remove();
      } catch (e) {
        // ignore
      }
    };
  }, []);

  const startMic = useCallback(() => {
    if (micOnRef.current) return;
    LiveAudioStream.init({
      sampleRate: 16000,
      channels: 1,
      bitsPerSample: 16,
      audioSource: cfgRef.current.denoise ? 7 : 6, // 7 = comunicação (cancela ruído/eco), 6 = voz crua
      bufferSize: 2048,
    });
    LiveAudioStream.start();
    micOnRef.current = true;
    activateKeepAwakeAsync(KEEP_AWAKE_TAG).catch(() => {});
  }, []);

  const stopMic = useCallback(() => {
    if (!micOnRef.current) return;
    try {
      LiveAudioStream.stop();
    } catch (e) {
      // ignore
    }
    micOnRef.current = false;
    deactivateKeepAwake(KEEP_AWAKE_TAG);
    setLevel(0);
  }, []);

  // ---- conexão ---------------------------------------------------------------
  const connect = useCallback(() => {
    const { host: h, port: p, pin: pn } = cfgRef.current;
    clearTimeout(retryRef.current);
    setStatus('connecting');
    let ws;
    try {
      ws = new WebSocket(`ws://${h.trim()}:${p.trim()}`);
    } catch (e) {
      wantRef.current = false;
      setStatus('idle');
      setMsg('Endereço inválido.');
      return;
    }
    ws.binaryType = 'arraybuffer';
    wsRef.current = ws;
    let fatal = false;

    ws.onopen = () => {
      ws.send(JSON.stringify({ type: 'hello', pin: pn.trim(), rate: 16000, channels: 1, name: DEVICE }));
    };
    ws.onmessage = (e) => {
      if (typeof e.data !== 'string') return;
      let m;
      try {
        m = JSON.parse(e.data);
      } catch (err) {
        return;
      }
      if (m.type === 'ok') {
        liveRef.current = true;
        setMsg('');
        setStatus('live');
        startMic();
      } else if (m.type === 'error') {
        fatal = true;
        wantRef.current = false;
        setMsg(friendlyError(m.reason));
      }
    };
    ws.onerror = () => {
      if (!fatal) setMsg('Não consegui falar com o PC. Confira o endereço, o Wi-Fi e o firewall.');
    };
    ws.onclose = () => {
      if (wsRef.current === ws) wsRef.current = null;
      liveRef.current = false;
      stopMic();
      if (wantRef.current && !fatal) {
        setStatus('connecting');
        retryRef.current = setTimeout(connect, 2000);
      } else {
        setStatus('idle');
      }
    };
  }, [startMic, stopMic]);

  const disconnect = useCallback(() => {
    wantRef.current = false;
    clearTimeout(retryRef.current);
    liveRef.current = false;
    const ws = wsRef.current;
    wsRef.current = null;
    if (ws) {
      try {
        ws.close();
      } catch (e) {
        // ignore
      }
    }
    stopMic();
    setStatus('idle');
    setMsg('');
  }, [stopMic]);

  useEffect(() => () => disconnect(), [disconnect]);

  const ensureMicPermission = async () => {
    if (Platform.OS !== 'android') return true;
    const res = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO, {
      title: 'Microfone',
      message: 'O mic.o precisa do microfone para enviar sua voz ao PC.',
      buttonPositive: 'Permitir',
      buttonNegative: 'Negar',
    });
    return res === PermissionsAndroid.RESULTS.GRANTED;
  };

  const onPress = async () => {
    if (wantRef.current) {
      disconnect();
      return;
    }
    const err = validateTarget(host, port, pin);
    if (err) {
      setMsg(err);
      return;
    }
    if (!(await ensureMicPermission())) {
      setMsg('Sem permissão do microfone. Libere em Configurações → Apps → mic.o.');
      return;
    }
    setMsg('');
    wantRef.current = true;
    connect();
  };

  const onHostChange = (t) => {
    const hp = splitHostPort(t); // aceita colar "192.168.0.12:8765"
    if (hp) {
      setHost(hp.host);
      setPort(hp.port);
    } else {
      setHost(t);
    }
  };

  const active = status !== 'idle';
  const statusText =
    status === 'live' ? (muted ? 'Conectado — mudo' : 'Transmitindo para o PC') : status === 'connecting' ? 'Conectando…' : 'Desconectado';
  const statusColor = status === 'live' ? (muted ? BLUE : GREEN) : status === 'connecting' ? '#f59e0b' : c.muted;

  return (
    <KeyboardAvoidingView style={s.root} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <StatusBar style={scheme === 'light' ? 'dark' : 'light'} />
      <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
        <View style={s.header}>
          <View style={s.logo}>
            <Text style={s.logoText}>🎙</Text>
          </View>
          <View>
            <Text style={s.title}>mic.o</Text>
            <Text style={s.muted}>Seu celular como microfone do PC</Text>
          </View>
        </View>

        <View style={s.card}>
          <Text style={s.cardTitle}>CONEXÃO</Text>
          <Text style={s.label}>Endereço do PC</Text>
          <TextInput
            style={s.input}
            value={host}
            onChangeText={onHostChange}
            placeholder="192.168.0.12"
            placeholderTextColor={c.muted}
            keyboardType="numbers-and-punctuation"
            autoCapitalize="none"
            autoCorrect={false}
            editable={!active}
          />
          <View style={s.row}>
            <View style={{ flex: 1 }}>
              <Text style={s.label}>Porta</Text>
              <TextInput
                style={s.input}
                value={port}
                onChangeText={setPort}
                keyboardType="number-pad"
                maxLength={5}
                placeholderTextColor={c.muted}
                editable={!active}
              />
            </View>
            <View style={{ width: 12 }} />
            <View style={{ flex: 1 }}>
              <Text style={s.label}>PIN</Text>
              <TextInput
                style={s.input}
                value={pin}
                onChangeText={(t) => setPin(t.replace(/\D/g, ''))}
                keyboardType="number-pad"
                maxLength={6}
                placeholder="000000"
                placeholderTextColor={c.muted}
                editable={!active}
              />
            </View>
          </View>
          <Text style={s.hint}>No PC: abra o mic.o → aba App → “Ativar receptor”.</Text>
        </View>

        <View style={s.card}>
          <Text style={s.cardTitle}>ESTADO</Text>
          <View style={s.statusRow}>
            <View style={[s.dot, { backgroundColor: statusColor }]} />
            <Text style={s.status}>{statusText}</Text>
          </View>
          <View style={s.meter}>
            <View style={[s.meterFill, { width: `${Math.round(level * 100)}%`, backgroundColor: GREEN }]} />
          </View>
          {!!msg && <Text style={s.error}>{msg}</Text>}

          <Pressable
            onPress={onPress}
            style={({ pressed }) => [s.button, { backgroundColor: active ? RED : GREEN, opacity: pressed ? 0.85 : 1 }]}
          >
            <Text style={s.buttonText}>{active ? 'Desconectar' : 'Conectar'}</Text>
          </Pressable>

          <View style={s.switchRow}>
            <Text style={s.switchLabel}>Mudo</Text>
            <Switch value={muted} onValueChange={setMuted} trackColor={{ true: BLUE }} />
          </View>
          <View style={s.switchRow}>
            <View style={{ flex: 1, paddingRight: 12 }}>
              <Text style={s.switchLabel}>Reduzir ruído</Text>
              <Text style={s.hint}>Vale na próxima conexão.</Text>
            </View>
            <Switch value={denoise} onValueChange={setDenoise} trackColor={{ true: GREEN }} disabled={active} />
          </View>
        </View>

        <Text style={[s.hint, { textAlign: 'center', marginTop: 4 }]}>
          Mantenha o app aberto e a tela ligada enquanto estiver usando o microfone.
        </Text>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

function makeStyles(c) {
  return StyleSheet.create({
    root: { flex: 1, backgroundColor: c.bg },
    scroll: { padding: 18, paddingTop: 54, gap: 14 },
    header: { flexDirection: 'row', alignItems: 'center', gap: 14, marginBottom: 4 },
    logo: { width: 52, height: 52, borderRadius: 14, backgroundColor: '#1bb851', alignItems: 'center', justifyContent: 'center' },
    logoText: { fontSize: 26 },
    title: { fontSize: 26, fontWeight: '800', color: c.text },
    muted: { color: c.muted, fontSize: 13 },
    card: { backgroundColor: c.card, borderColor: c.border, borderWidth: 1, borderRadius: 18, padding: 18, gap: 8 },
    cardTitle: { color: c.muted, fontSize: 12, fontWeight: '700', letterSpacing: 0.8, marginBottom: 2 },
    label: { color: c.muted, fontSize: 13, marginTop: 4 },
    input: {
      backgroundColor: c.input,
      borderColor: c.border,
      borderWidth: 1,
      borderRadius: 12,
      paddingHorizontal: 14,
      paddingVertical: 12,
      fontSize: 17,
      color: c.text,
    },
    row: { flexDirection: 'row' },
    hint: { color: c.muted, fontSize: 12.5, marginTop: 2 },
    statusRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
    dot: { width: 12, height: 12, borderRadius: 6 },
    status: { color: c.text, fontSize: 19, fontWeight: '700' },
    meter: { height: 8, borderRadius: 4, backgroundColor: c.input, overflow: 'hidden', marginTop: 4 },
    meterFill: { height: 8, borderRadius: 4 },
    error: { color: RED, fontSize: 14, marginTop: 2 },
    button: { borderRadius: 14, paddingVertical: 16, alignItems: 'center', marginTop: 10 },
    buttonText: { color: '#fff', fontSize: 18, fontWeight: '800' },
    switchRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginTop: 8 },
    switchLabel: { color: c.text, fontSize: 16 },
  });
}
