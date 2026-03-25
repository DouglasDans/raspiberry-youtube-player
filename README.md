# Raspberry Pi YouTube TV — Gamepad Kiosk

Abre o **youtube.com/tv** em kiosk mode no Raspberry Pi OS Lite (Bookworm, 64-bit) e permite navegar com controle físico (DualShock, Xbox, Switch Pro, genéricos).

**Stack:** Cage (Wayland) · Chromium · pygame/SDL2 · python-evdev · uinput

---

## Como funciona

O youtube.com/tv não implementa Gamepad API — ele navega exclusivamente por teclas de teclado, como acontece em Android TV e PlayStation. No Pi com Linux, o controle chega como gamepad puro e o YouTube não o reconhece.

A solução é um daemon Python que intercepta o controle via pygame/SDL2 e reemite os inputs como teclas de teclado via uinput diretamente no kernel, tornando a tradução transparente para o Chromium.

```
Controle físico
  → pygame / SDL2  (gamecontrollerdb identifica o controle)
    → gamepad_mapper.py  (traduz botões → teclas)
      → uinput  (injeta no kernel)
        → Cage  (roteia para o Chromium em foco)
          → youtube.com/tv  (responde normalmente)
```

---

## Mapeamento de botões

| Botão (SDL2)       | Tecla emitida | Ação no YouTube TV          |
|--------------------|---------------|-----------------------------|
| D-pad ↑↓←→         | Setas         | Navegar / seek ±5s no player |
| Analógico esquerdo | Setas         | Igual ao D-pad (threshold)  |
| A / Cruz           | Enter         | Selecionar                  |
| B / Círculo        | Backspace     | Voltar                      |
| X / Quadrado       | Space         | Play / Pause                |
| Y / Triângulo      | F             | Fullscreen                  |
| LB / L1            | J             | Seek −10 segundos           |
| RB / R1            | L             | Seek +10 segundos           |
| L3 (click stick)   | M             | Mute / Unmute               |
| R3 (click stick)   | S             | Abrir busca                 |
| **SELECT + START** | —             | Mata o Chromium e encerra   |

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

---

## Requisitos

- Raspberry Pi OS **Bookworm 64-bit Lite**
- Raspberry Pi 4 ou 5
- **Cage** já instalado (compositor Wayland minimal)
- Controle USB ou Bluetooth compatível com SDL2

---

## Instalação

Veja o [TUTORIAL.md](TUTORIAL.md) para o passo a passo completo.

Instalação rápida (após clonar o repositório):

```bash
bash install.sh
```

---

## Uso

Após instalar e reiniciar a sessão:

```bash
bash ~/scripts/youtube.sh
```

---

## Configuração

As variáveis de tuning ficam no topo do `gamepad_mapper.py`:

| Variável        | Padrão | Descrição                              |
|-----------------|--------|----------------------------------------|
| `AXIS_THRESHOLD` | `0.5`  | Sensibilidade do analógico (0.0–1.0)  |
| `REPEAT_DELAY`   | `0.4`  | Segundos até o repeat iniciar         |
| `REPEAT_RATE`    | `0.08` | Segundos entre repetições             |

---

## Troubleshooting

**Controle não detectado**
```bash
python3 ~/scripts/gamepad_mapper.py
```
Se aparecer `WARNING: No controllers detected`, o controle não tem entrada no gamecontrollerdb ou não está sendo reconhecido pelo SDL2. Conecte o controle antes de rodar o script.

**Erro de permissão no uinput**
```bash
ls -la /dev/uinput
# deve mostrar GROUP=input, MODE=0660
groups $USER
# deve incluir 'input'
```
Se o grupo `input` não aparecer, faça logout e login novamente.

**Botão B (Backspace) não volta no YouTube TV**
O youtube.com/tv usa `Escape` como "voltar" em alguns contextos. Se Backspace não funcionar, edite `gamepad_mapper.py` e troque:
```python
sdl2_ctrl.BUTTON_B: e.KEY_BACKSPACE,
# por:
sdl2_ctrl.BUTTON_B: e.KEY_ESC,
```

**SELECT+START não mata o Chromium**
O botão Select pode ter um mapeamento diferente no seu controle. Rode o mapper standalone e observe os logs para identificar qual `BUTTON_*` é emitido ao pressionar Select.
