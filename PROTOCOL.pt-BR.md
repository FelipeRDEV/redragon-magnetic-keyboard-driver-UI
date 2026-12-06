# Protocolo do Redragon Driver (engenharia reversa)

Fonte: `Redragon Driver.exe` v1.0.0.3 (PE32, MFC + mui.dll + SQLite embutido). Análise estática com radare2 + angr.

## Transporte
- Enumeração via SetupAPI (classe HIDClass), VID `0x19F5`. PIDs na tabela do binário: `FB3A`, `AF08`, `FB52`, `AF28`
  (strings `VID_19F5&PID_FB52&MI_01`, `VID_19F5&PID_FB3A&MI_01`, `HID#VID_19F5&PID_AF08`, `HID#VID_19F5&PID_AF28`).
- `HidD_SetFeature` é resolvido mas **nunca usado**: a comunicação é `WriteFile` (output report, 65 bytes) e
  `ReadFile` (input report, overlapped, timeout 30–50 ms, até 20 tentativas). O primeiro byte 0x00 da resposta
  (report-ID) é descartado pelo driver (`fcn.0046b270`).
- Envio + ACK: `fcn.00468680` (escrita, 65 bytes) e `fcn.00468890` (leitura, 64 bytes, confere eco de cmd/len/addr).

## Pacote
```
off  0    1    2    3    4     5    6    7    8..63
     00   55   cmd  00   chk   len  aLo  aHi  dados (<=56 bytes)
chk = soma(bytes[5..64]) & 0xFF
```
Resposta (64 bytes): `AA cmd 00 chk len aLo aHi dados…` — igual ao pedido deslocado 1 byte.

## Comandos (`mov word [buf+1], 0xNN55`)
| cmd | função | função no exe |
|-----|--------|---------------|
| 01 / 02 | begin / end de transação | em todas as escritas |
| 04 | status (len 16): dados[0] = perfil atual | `fcn.00435000` |
| 05 / 06 | ler / escrever bloco geral, addr = perfil*64, 32 bytes | `fcn.0042d950`, `fcn.0042dcf0`, `fcn.0042cd50` |
| 07 | ler keymap padrão (512 B) | `fcn.0042bab0` |
| 09 | escrever keymap, addr = perfil*0x200, 128×4 B | `fcn.0042bab0` |
| 0A / 0B | ler / escrever RGB por key_index, addr = perfil*0x200, 128×3 B | `fcn.0042b460`, `fcn.0042d540` |
| 0D | macros, 4 regiões de 0x800 | `fcn.0042c3f0` |
| A0 / A1 | ler / escrever performance por tecla, addr = perfil*0x400, 128×8 B (19 pacotes: 18×56 + 16) | `fcn.00436670`, `fcn.00430750` |
| A3 / A5 / A7 | DKS / MT / TGL | `fcn.0042ea90` |
| A8 / A9 | modo demonstração on/off | `fcn.0042e230` |
| DD / DE | escrever / ler RGB por light_index, 7 pacotes (6×56 + 48) | `fcn.0042e730`, `fcn.0042d260` |
| EE | reset de fábrica (Sleep 6 s depois) | `fcn.0044c9f0` |

## Registro de performance (8 bytes) — `fcn.00430750` (encode) / `fcn.00436670` (decode)
```
b0 = switch_type & 0x1F  | (0xA0 se firmware >= 0x103 — campo this+0x8fc)
b1 = key_mode             (0 normal, 1 rapid trigger, 2 rapid trigger contínuo — KeyboardCtrl::SetKeyRapidTrigger)
b2,b3 = (actuation-1) & 0x1FF
b4    = (rt_press-1) & 0xFF ; b5 = ((rt_press-1)>>8 & 1) | press_deadzone<<1
b6    = (rt_release-1) & 0xFF; b7 = ((rt_release-1)>>8 & 1) | release_deadzone<<1
```
Unidade: `this+0x8e0 = 2` → mm = 2/100 × valor = **0,02 mm**. Curso dos switches na tabela `g_586e74` = 340 (3,40 mm).
Presets do driver: actuation 75 (1,50 mm) / RT 5 (0,10 mm); "gamer" 10 / 5 / 5; 10 / 2 / 2.

## Bloco geral (32 bytes lidos em perfil*64) — `fcn.0042dcf0`
```
dados[5] = reporte_rate (bits 0-3) | tick_rate << 4
dados[6] = dead_zone (0/1)
dados[7] = WIN_MASK (bit0) | ALT_TAB_MASK (bit1) | ALT_F4_MASK (bit2)
dados[8] = perf_tachyon_mode (bit0) | perf_bottomrapidtrigger_mode (bit1) | 1<<2 | actuation_check (bit3) | debounce_level << 5
dados[9..17] = iluminação: mode, brightness, 4-speed, direction, colorful, colorindex, RGB (3 bytes)
```

## Banco local do driver (SQLite)
Tabelas `t_key_perf_data(profile, key_code, switch_type, key_mode, key_actuation, rt_press, rt_release,
deadzone_state, press_deadzone, release_deadzone)`, `t_config_data(key,value)` com chaves
`global_key_actuation`, `global_rt1_pos`, `global_rt2_pos`, `global_sensitivity_pos`, `perf_rapidtrigger_mode`,
`perf_continuerapidtrigger_mode`, `perf_bottomrapidtrigger_mode`, `perf_tachyon_mode`, `actuation_check`,
`reporte_rate`, `tick_rate`, `debounce_level`, `switch_type`, `dead_zone`, `dead_zone_topvalue`, `dead_zone_bottomvalue`.

## Índice de tecla
`layouts/*.xml` do driver traz `key_index` (performance/remap) e `light_index` (LEDs). Padrão observado: `key_index = 16*linha + coluna`
(matriz 6×16, linha 1 = fileira superior do K729). O XML do driver tem entradas duplicadas/incoerentes, por isso a GUI permite editar o mapa.
