# Raspberry Pi YouTube TV — Gamepad Kiosk

Abre o **youtube.com/tv** em kiosk mode no Raspberry Pi OS Lite (Bookworm, 64-bit) e permite navegar com controle físico (DualShock, Xbox, Switch Pro, genéricos).

**Stack:** Cage (Wayland) · Chromium · pygame/SDL2 · python-evdev · uinput

---

## Por que só o YouTube funciona assim

O YouTube tem o `youtube.com/tv` — uma URL pública mantida pelo Google que entrega a interface Leanback, a mesma usada no Google TV, Chromecast e Smart TVs. Basta acessar essa URL com o user-agent correto (Samsung Tizen) que a interface de TV vem do servidor.

Netflix, Disney+ e HBO **não têm equivalente**. A interface TV deles é um app nativo (Android TV, Fire TV) e nunca foi exposta como webapp público. Rodar Waydroid no Pi para Android emulado é teoricamente possível, mas a certificação Widevine em ambiente não certificado bloqueia Netflix especificamente.

---

## Como funciona

O `youtube.com/tv` não implementa Gamepad API — ele navega exclusivamente por teclas de teclado, exatamente como no Android TV e PlayStation. No Pi com Linux, o controle chega como gamepad puro e o YouTube não o reconhece.

A solução é um daemon Python que intercepta o controle via pygame/SDL2 e reemite os inputs como teclas de teclado via uinput diretamente no kernel, tornando a tradução transparente para o Chromium.

```
Controle físico
  → pygame / SDL2  (gamecontrollerdb.txt identifica o controle)
    → gamepad_mapper.py  (traduz botões/eixos → keycodes)
      → uinput  (injeta eventos sintéticos no kernel)
        → Cage  (Wayland compositor roteia para o Chromium em foco)
          → youtube.com/tv  (responde como se fosse teclado)
```

**Por que `SDL_VIDEODRIVER=dummy`:** O mapper roda headless (sem display). O SDL2 precisa dessa variável para não tentar abrir uma janela. Deve ser definida *antes* do `import pygame`.

**Por que Cage:** Cage é um compositor Wayland minimal que aceita um único processo fullscreen. Não precisa de desktop environment, ideal para Pi OS Lite.

**Por que o user-agent Samsung Tizen:** O YouTube detecta o cliente pelo user-agent para decidir qual interface entregar. Com user-agent de desktop Linux, entrega o YouTube normal. Com Tizen, entrega o `youtube.com/tv` sem redirecionar.

---

## Mapeamento de botões

| Botão (SDL2)        | Tecla emitida | Ação no YouTube TV           |
|---------------------|---------------|------------------------------|
| D-pad ↑↓←→          | Setas         | Navegar / seek ±5s no player |
| Analógico esquerdo  | Setas         | Igual ao D-pad (threshold)   |
| A / Cruz            | Enter         | Selecionar                   |
| B / Círculo         | Backspace     | Voltar                       |
| X / Quadrado        | Space         | Play / Pause                 |
| Y / Triângulo       | F             | Fullscreen                   |
| LB / L1             | J             | Seek −10 segundos            |
| RB / R1             | L             | Seek +10 segundos            |
| L3 (click stick)    | M             | Mute / Unmute                |
| R3 (click stick)    | S             | Abrir busca                  |
| **SELECT + START**  | —             | Mata o Chromium e encerra    |

Hold em qualquer seta ativa repeat automático (delay 0.4 s, rate 0.08 s).

---

## Estrutura do projeto

```
raspiberry-youtube-player/
├── gamepad_mapper.py     # daemon principal (gamepad → uinput)
├── gamecontrollerdb.txt  # banco de mapeamentos SDL2 (community sourced)
├── youtube.sh            # script de lançamento (cage + chromium + daemon)
└── install.sh            # instalador automatizado
```

Após instalar, os arquivos ficam em `~/scripts/` (o repo não é executado in-place).

---

## Requisitos

- Raspberry Pi OS **Bookworm 64-bit Lite**
- Raspberry Pi 4 ou 5
- **Cage** instalado (`sudo apt install cage`) — não incluído no `install.sh`
- Controle USB ou Bluetooth compatível com SDL2

---

## Instalação

```bash
# Clone o repositório
git clone https://github.com/douglasdans/raspiberry-youtube-player
cd raspiberry-youtube-player

# Instala dependências, configura udev e copia scripts para ~/scripts/
bash install.sh

# Necessário para o grupo 'input' ter efeito
logout
```

O `install.sh` faz:
1. Instala `python3-pygame`, `python3-evdev`, `chromium`
2. Cria udev rule para `/dev/uinput` (grupo `input`, modo `0660`)
3. Adiciona o usuário atual ao grupo `input`
4. Copia scripts para `~/scripts/`
5. Smoke test de detecção de controle

---

## Uso

```bash
bash ~/scripts/youtube.sh
```

Para testar o mapper isolado (sem Chromium):

```bash
python3 ~/scripts/gamepad_mapper.py
```

---

## Configuração

As variáveis de tuning ficam no topo do `gamepad_mapper.py`:

| Variável          | Padrão | Descrição                              |
|-------------------|--------|----------------------------------------|
| `AXIS_THRESHOLD`  | `0.5`  | Sensibilidade do analógico (0.0–1.0)   |
| `REPEAT_DELAY`    | `0.4`  | Segundos até o repeat iniciar          |
| `REPEAT_RATE`     | `0.08` | Segundos entre repetições              |
| `BUTTON_TO_KEY`   | dict   | Mapeamento botão → keycode evdev       |

---

## Melhorias conhecidas pendentes

Confirmadas por pesquisa, ainda não implementadas:

- **`--autoplay-policy=no-user-gesture-required`** faltando no `youtube.sh` — sem essa flag, o Chromium bloqueia autoplay e o primeiro vídeo não toca em kiosk sem interação do usuário.
- **Espera de rede** faltando no `youtube.sh` — se chamado logo após o boot, o Chromium pode abrir antes da rede subir. Um loop de ping é mais robusto que `sleep` fixo.
- **User-agent desatualizado** — atualmente usa `Tizen 6.0 / SamsungBrowser/3.1`. Para 2025, `Tizen 9.0` com `Chrome/120` é mais confiável para o YouTube reconhecer como TV browser.
- **Flag VA-API faltando** — `--enable-features=VaapiVideoDecoder` ativa decodificação por hardware em Pi 4 com Bookworm. No Pi 5, VA-API suporta apenas HEVC (sem efeito no Chromium stock).

---

## Troubleshooting

**Controle não detectado**
```bash
python3 ~/scripts/gamepad_mapper.py
```
Se aparecer `WARNING: No controllers detected`, conecte o controle antes de rodar. O SDL2 usa o `gamecontrollerdb.txt` para identificar o modelo.

**Erro de permissão no uinput**
```bash
ls -la /dev/uinput   # deve mostrar GROUP=input, MODE=0660
groups $USER         # deve incluir 'input'
```
Se `input` não aparecer no `groups`, faça logout e login novamente.

**Botão B (Backspace) não volta no YouTube TV**
O `youtube.com/tv` usa `Escape` como "voltar" em alguns contextos. Se Backspace não funcionar, edite `gamepad_mapper.py` e troque `e.KEY_BACKSPACE` por `e.KEY_ESC` no `BUTTON_TO_KEY`.

**SELECT+START não mata o Chromium**
O botão Select pode ter mapeamento diferente no seu controle. Rode o mapper standalone e observe os logs para identificar qual `BUTTON_*` é emitido ao pressionar Select.

**YouTube entrega interface de desktop em vez de TV**
Verifique se o user-agent no `youtube.sh` está correto. O `youtube.com/tv` redireciona para o YouTube normal se detectar user-agent de desktop.
