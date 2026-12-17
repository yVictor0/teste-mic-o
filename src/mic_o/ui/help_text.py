"""Tutorial embutido (aba Ajuda)."""

HELP_HTML = """
<h2>Como usar o mic.o</h2>
<p>O app usa o <b>scrcpy</b> (somente áudio) para levar o som do celular ao PC.
Dois modos: <b>Microfone</b> (o celular vira o microfone virtual <code>Microfone_Celular</code>)
e <b>Saída de Áudio</b> (o som do celular toca no fone/caixa do PC).</p>
<p>Ao abrir, o mic.o <b>verifica se o microfone virtual já existe</b> e reaproveita se existir.
Se não existir, <b>na primeira vez ele pede a sua permissão</b> para criar (sua escolha fica salva).
Ao fechar o app, remove só o que ele mesmo criou.</p>

<h3>1. Instalar as dependências</h3>
<p>Programas necessários: <code>adb</code>, <code>scrcpy</code> (versão 2.0 ou maior; 3.0+ recomendada) e <code>pactl</code>.</p>
<p><b>Arch / CachyOS / Manjaro:</b></p>
<pre>sudo pacman -S --needed android-tools scrcpy libpulse pipewire-pulse</pre>
<p><b>Ubuntu / Debian / Mint:</b></p>
<pre>sudo apt install adb scrcpy pulseaudio-utils pipewire-pulse</pre>
<p><i>Atenção:</i> em Ubuntu/Debian mais antigos o pacote <code>scrcpy</code> é a versão 1.x, que <b>não tem áudio</b>.
Instale uma versão recente: <code>sudo snap install scrcpy</code> ou baixe o binário em
<a href="https://github.com/Genymobile/scrcpy/releases">github.com/Genymobile/scrcpy/releases</a>.</p>
<p><b>Fedora:</b></p>
<pre>sudo dnf install android-tools pulseaudio-utils pipewire-pulseaudio
sudo dnf copr enable zeno/scrcpy
sudo dnf install scrcpy</pre>
<p>Se usa PulseAudio puro, <code>pipewire-pulse</code> não é necessário.</p>

<h3>2. Preparar o celular (só uma vez)</h3>
<ol>
<li>Abra <b>Configurações → Sobre o telefone</b> e toque <b>7 vezes</b> em <b>Número da versão</b> (ou "Número da compilação"). Aparece "Você agora é um desenvolvedor".</li>
<li>Volte e abra <b>Configurações → Sistema → Opções do desenvolvedor</b> (o caminho varia conforme a marca).</li>
<li>Ative a <b>Depuração USB</b> (para cabo) e/ou a <b>Depuração sem fio</b> (para Wi-Fi).</li>
<li>O celular e o PC precisam estar na <b>mesma rede Wi-Fi</b>.</li>
</ol>

<h3>3A. Conectar por cabo USB (mais simples)</h3>
<ol>
<li>Plugue o cabo e, no celular, aceite o pop-up <b>"Permitir depuração USB?"</b>.</li>
<li>Em poucos segundos o aparelho aparece na lista <b>Celular</b> da aba Controle.</li>
</ol>

<h3>3B. Conectar por Wi-Fi</h3>
<p><b>Pareamento (só na primeira vez):</b></p>
<ol>
<li>Em <b>Depuração sem fio</b>, toque em <b>Parear dispositivo com código de pareamento</b>.</li>
<li>Aparecem um <b>IP:PORTA</b> e um <b>código de 6 dígitos</b>. Digite-os na aba <b>Conexão Wi-Fi → 1. Parear</b> e clique em <b>Parear</b>.</li>
</ol>
<p><b>Conexão:</b></p>
<ol>
<li>Feche o pop-up de pareamento. Na tela principal de <b>Depuração sem fio</b> veja o <b>IP e a porta principal</b> (é <u>outra porta</u>, diferente da do pareamento).</li>
<li>Digite em <b>2. Conectar</b> e clique em <b>Conectar</b>. O IP fica salvo para a próxima vez.</li>
</ol>
<p><b>Importante:</b> a porta principal <b>costuma mudar</b> sempre que você desliga e liga a Depuração sem fio (ou reinicia o celular). Se a conexão falhar, confira a porta atual na tela do celular. O pareamento normalmente não precisa ser refeito.</p>

<h3>4. Usar</h3>
<ul>
<li><b>Alavanca / botão grande:</b> clique para alternar entre Microfone e Saída de Áudio.</li>
<li><b>Ativar Microfone:</b> o áudio do celular vai só para o microfone virtual e <u>não toca</u> no seu fone/caixa.</li>
<li><b>Ativar Saída de Áudio:</b> o som do celular toca na saída atual do PC e <u>não vai</u> para o microfone virtual.</li>
<li><b>Desligar / Parar:</b> encerra o scrcpy.</li>
<li>O estado aparece na janela e no ícone da bandeja (clique com o botão do meio no ícone para alternar).</li>
</ul>

<h3>5. Usar o microfone no Discord e outros apps</h3>
<ol>
<li>Abra o mic.o: o microfone virtual <code>Microfone_Celular</code> é verificado na abertura (e criado, se você permitir).</li>
<li>Ative o modo <b>Microfone</b>.</li>
<li>No Discord: <b>Configurações de voz → Dispositivo de entrada</b> → escolha <b>Microfone_Celular</b>.</li>
<li>Em outros apps (OBS, Zoom, navegador), escolha a mesma entrada. Se não aparecer, reinicie o app.</li>
</ol>
<p><b>Aviso prático:</b> áudio de mídia/YouTube/música no celular funciona bem. Já <b>chamadas de voz</b> (ligação normal, WhatsApp, Meet…)
podem ser <b>bloqueadas ou isoladas pelo próprio Android</b>, que não permite capturar o áudio de chamadas. Alguns apps (ex.: com DRM) também ficam mudos.
O modo Microfone exige Android 11+; o "playback" exige Android 13+ e, se não houver suporte, o app usa automaticamente <code>output</code>.</p>

<h3>6. Linha de comando e atalhos</h3>
<pre>mic-o --toggle     # alterna Microfone ⇄ Saída
mic-o --mic        # ativa microfone
mic-o --playback   # ativa saída de áudio
mic-o --stop       # desliga
mic-o --minimized  # abre direto na bandeja</pre>
<p>Funciona com a janela aberta ou fechada. Associe esses comandos a atalhos de teclado do seu ambiente (KDE, GNOME, Hyprland, i3…).</p>

<h3>7. App do celular (sem depuração)</h3>
<p>Na aba <b>App</b> clique em <b>Ativar receptor</b>. Instale o app mic.o no celular (APK gerado pelo GitHub), digite o
<b>endereço</b> e o <b>PIN</b> mostrados e toque em Conectar. O áudio chega em <code>Microfone_Celular</code>.
Se não conectar, libere a porta no firewall: <code>sudo ufw allow 8765/tcp</code>.</p>

<h3>8. Diagnóstico</h3>
<p>Na aba <b>Diagnóstico</b> (ou no terminal com <code>mic-o --selftest</code>) o app confere programas, servidor de áudio,
cria/reaproveita o microfone virtual e <b>toca um tom para confirmar que o áudio chega nele</b>. Se algo falhar, ele diz o quê.</p>

<h3>9. Problemas comuns</h3>
<ul>
<li><b>"não autorizado":</b> olhe a tela do celular e aceite o pop-up (marque "Sempre permitir").</li>
<li><b>Sem som:</b> abra o <code>pavucontrol</code> e confira as abas Reprodução/Gravação (o scrcpy deve estar na saída certa).</li>
<li><b>Ícone da bandeja não aparece (GNOME):</b> instale a extensão "AppIndicator and KStatusNotifierItem Support".</li>
<li><b>Falha ao conectar por Wi-Fi:</b> confirme a mesma rede e a porta atual (ela muda).</li>
</ul>
"""
