# mic.o — app do celular (Android)

Envia o microfone do celular, pelo Wi-Fi, para o **mic.o** no PC (aba **App**). Sem depuração USB, sem `adb`, sem `scrcpy`.

## Como instalar (sem Android Studio)

1. Suba este repositório no GitHub (com a pasta `mobile/` e `.github/`).
2. No GitHub: **Actions → Build Android APK → Run workflow**. Leva uns 5–10 minutos.
3. Ao terminar, abra a execução e baixe **mic-o-apk** (em *Artifacts*). Extraia o zip: dentro está o `mic-o.apk`.
   - Se você criar uma tag (`git tag v1.0.0 && git push --tags`), o APK também aparece em **Releases**.
4. Mande o `mic-o.apk` para o celular, toque nele e permita **instalar de fontes desconhecidas** quando o Android pedir.

## Como usar

1. No PC: abra o mic.o → aba **App** → **Ativar receptor**. Ele mostra o **endereço** (IP:porta) e o **PIN**.
2. No celular (mesma rede Wi-Fi): abra o app, digite o endereço, a porta e o PIN, e toque em **Conectar**. Aceite a permissão do microfone.
3. No Discord/OBS/Zoom, escolha a entrada **Microfone_Celular**.

Se não conectar, abra no navegador do celular `http://IP:8765`: deve aparecer “mic.o: receptor ativo”. Se não aparecer, libere a porta no firewall do PC (`sudo ufw allow 8765/tcp`).

## Limites desta versão

- Mantenha o app aberto e a tela ligada (o app impede a tela de apagar). Uso em segundo plano fica para a próxima versão.
- O áudio vai **sem criptografia** pela rede local; o PIN impede conexões não autorizadas, mas use só em Wi-Fi de confiança.
- É preciso digitar o IP. Descoberta automática e QR code ficam para depois.

## Desenvolvimento

```bash
cd mobile
npm install --legacy-peer-deps && npx expo install --fix
npm test                       # testes dos utilitários (node)
npx expo prebuild --platform android
cd android && ./gradlew assembleRelease   # precisa de JDK 17 e Android SDK
```

O app usa um módulo nativo de áudio (`react-native-live-audio-stream`), por isso **não roda no Expo Go**: é preciso gerar o APK.
