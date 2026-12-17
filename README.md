<p align="center">
  <img src="src/mic_o/assets/icons/mic-o.png" width="128" alt="mic.o">
</p>

<h1 align="center">mic.o</h1>

<p align="center">Use o celular Android como <b>microfone virtual</b> do Linux (e também ouça o áudio do celular no PC).</p>

O mic.o usa o [scrcpy](https://github.com/Genymobile/scrcpy) (só áudio) para levar o som do celular ao PC.

| Modo | O que faz |
|---|---|
| **Microfone** | O celular vira o microfone virtual `Microfone_Celular` (Discord, OBS, Zoom…) |
| **Saída de Áudio** | O som do celular toca no fone/caixa do PC |

**Ao abrir**, o app verifica se o microfone virtual existe e reaproveita se existir. Se não existir, **na primeira
abertura ele pede a sua permissão** antes de criar (a escolha fica salva; dá para mudar pelo botão
“Criar microfone virtual”). Ao fechar, descarrega só os dispositivos que ele mesmo criou.
A interface é em cards e segue o tema claro/escuro do sistema.

## Instalação

### 1. Dependências do sistema

| Distro | Comando |
|---|---|
| Arch / CachyOS / Manjaro | `sudo pacman -S --needed android-tools scrcpy libpulse pipewire-pulse python-pyside6` |
| Ubuntu / Debian / Mint | `sudo apt install adb scrcpy pulseaudio-utils pipewire-pulse python3-venv python3-pip` |
| Fedora | `sudo dnf install android-tools pulseaudio-utils pipewire-pulseaudio python3-pip` + scrcpy via [copr](https://copr.fedorainfracloud.org/coprs/zeno/scrcpy/) |

> Precisa de **scrcpy 2.0+** (3.0+ recomendado). O scrcpy 1.x do Ubuntu/Debian antigo não tem áudio — use `sudo snap install scrcpy` ou o [binário oficial](https://github.com/Genymobile/scrcpy/releases).

### 2. Instalar o mic.o

```bash
git clone https://github.com/SEU_USUARIO/mic-o.git
cd mic-o
./install.sh
```

O script cria um ambiente virtual em `~/.local/share/mic-o`, instala o comando `mic-o` em `~/.local/bin`
e cria o atalho **mic.o** (com ícone) no menu de aplicativos. Sem `sudo`.

Para remover: `./install.sh --uninstall`

<details>
<summary>Instalação manual (pipx / pip)</summary>

```bash
pipx install .          # ou: pip install --user .
mic-o --install-desktop # cria o atalho no menu
```
</details>

### 3. Preparar o celular (uma vez)

1. **Configurações → Sobre o telefone** → toque 7× em *Número da versão*.
2. **Opções do desenvolvedor** → ative **Depuração USB** (cabo) e/ou **Depuração sem fio** (Wi-Fi).
3. Cabo: conecte e aceite o pop-up. Wi-Fi: use a aba **Conexão Wi-Fi** do app (parear, depois conectar).

Requisitos do Android: modo Microfone 11+; "playback" 13+ (senão o app usa `output` automaticamente).

## Uso

Abra **mic.o** no menu, ou:

```bash
mic-o               # abre a janela
mic-o --toggle      # alterna Microfone ⇄ Saída
mic-o --mic         # ativa microfone
mic-o --playback    # ativa saída de áudio
mic-o --stop        # desliga
mic-o --minimized   # abre direto na bandeja
```

Os comandos funcionam com a janela aberta ou fechada — ótimos para atalhos de teclado (KDE, GNOME, Hyprland, i3…).

No Discord: *Configurações de voz → Dispositivo de entrada → **Microfone_Celular***.

> Chamadas de voz (ligação, WhatsApp, Meet) podem ser bloqueadas pelo próprio Android; mídia/música funcionam bem.

## App do celular (sem depuração USB/Wi-Fi)

Em vez do scrcpy, dá para usar o **app mic.o para Android** (pasta [`mobile/`](mobile/)): ele envia o microfone pelo Wi-Fi.
No PC, abra a aba **App** → **Ativar receptor**; no celular, digite o endereço e o PIN mostrados. O APK é gerado
pelo GitHub Actions — veja [`mobile/README.md`](mobile/README.md). Libere a porta no firewall se precisar:
`sudo ufw allow 8765/tcp`.

## Testar se está tudo funcionando

```bash
mic-o --selftest        # ou: aba "Diagnóstico" no app
```

Confere programas e versão do scrcpy, servidor de áudio (PulseAudio/PipeWire), cria/reaproveita o microfone virtual,
**toca um tom de 440 Hz e verifica se ele chega em `Microfone_Celular`**, lista os celulares (e a versão do Android)
testa também o **caminho do app** (receptor → microfone virtual) e limpa o que criou. Sai com código 1 se algo falhar.

## Arquitetura (camadas)

```
src/mic_o/
├── core/        # Python puro, sem Qt: constantes, modelos, parsers (adb/pactl), config em disco
├── services/    # regras de negócio: AudioService (mic virtual), AdbService, scrcpy (args), diagnostics (autoteste)
│                #   → recebem um "runner" injetado, por isso são testáveis sem Qt nem celular
├── infra/       # sistema operacional: QProcess, socket local (instância única), atalho .desktop
├── ui/          # widgets Qt: janela em cards, tema, diálogo de permissão, alavanca, bandeja, ícones, ajuda
├── controller.py  # orquestra services e expõe signals para a UI
├── (services/receiver.py + ws.py: receptor WebSocket do app, só stdlib)
mobile/          # app React Native (Expo) + .github/workflows/build-apk.yml
└── app.py       # CLI + inicialização
```

Dependências fluem em um só sentido: `ui → controller → services → core` (e `infra` serve a todos).

## Desenvolvimento

```bash
python3 -m venv --system-site-packages .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest                  # roda até sem PySide6
python -m mic_o
```

## Licença

MIT
