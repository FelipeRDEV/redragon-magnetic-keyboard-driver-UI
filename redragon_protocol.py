"""
redragon_protocol.py — protocolo HID do "Redragon Driver" (teclados magnéticos / Hall-effect)
reconstruído por engenharia reversa de "Redragon Driver.exe" v1.0.0.3.

Resumo do protocolo (confirmado no binário):

  * Comunicação por HID output report (WriteFile) de 65 bytes e input report (ReadFile).
  * Pacote de envio (65 bytes):
        [0]   = 0x00  report ID
        [1]   = 0x55  magic
        [2]   = comando
        [3]   = 0x00
        [4]   = checksum = soma(bytes[5..64]) & 0xFF
        [5]   = tamanho (para comandos de leitura/escrita de memória)
        [6:8] = endereço (little-endian, 16 bits)
        [8]   = 0x00
        [9:]  = dados (até 56 bytes por pacote)   <- CONFIRMADO no K729RGB-M
  * Resposta (64 bytes):
        [0]   = 0xAA  ack
        [1]   = comando ecoado
        [3]   = checksum
        [4]   = tamanho, [5:7] = endereço, [7] = 0, [8:] = dados
    (a resposta é o pacote enviado sem o report-ID, com 0xAA no lugar do 0x55)

  Comandos vistos no driver:
        0x01  início de transação (sempre antes de um bloco de escritas)
        0x02  fim de transação / aplicar
        0x04  status: dados[0] = perfil atual (0..3)
        0x05  ler bloco de configuração geral   (endereço = perfil*64, 32 bytes)
        0x06  escrever bloco de configuração geral
        0x07  ler keymap padrão (512 bytes)
        0x09  escrever keymap (endereço = perfil*0x200, 128 teclas x 4 bytes)
        0x0A  ler   RGB por tecla (endereço = perfil*0x200, 128 x 3 bytes)
        0x0B  escrever RGB por tecla
        0x0D  escrever macros
        0xA0  LER  performance por tecla   (endereço = perfil*0x400, 128 teclas x 8 bytes)
        0xA1  ESCREVER performance por tecla
        0xA3 / 0xA5 / 0xA7  DKS / MT / TGL (teclas avançadas)
        0xA8 / 0xA9  liga/desliga modo de "demonstração"/calibração
        0xDD / 0xDE  escrever / ler RGB por LED (light_index)
        0xEE  reset de fábrica (driver espera 6 s depois)

  Registro de performance por tecla (8 bytes, cmd 0xA0/0xA1):
        b0      bits0-4 = tipo de switch; bits 5-7 = flags preservadas (0xA0 em firmwares novos)
        b1      modo da tecla (0 = ponto fixo, 1 = Rapid Trigger)   [ver KEY_MODE_*]
        b2,b3   (actuation-1)  9 bits
        b4,b5   (rt_press-1)   9 bits  |  bits1-5 de b5 = dead zone de pressionar (top)
        b6,b7   (rt_release-1) 9 bits  |  bits1-5 de b7 = dead zone de soltar (bottom)
    Unidade de curso: 0.01 mm (ex.: 100 = 1.00 mm; 20 = 0.20 mm). Curso total do switch: 3.40 mm (340).

  Bloco geral (cmd 0x05/0x06, 32 bytes lidos em perfil*64):
        dados[0..3] = 50 00 AA BB (assinatura; dados[1] = 04 no perfil 1)
        dados[4]  bits0-3 = índice da taxa de report, bits4-7 = tick rate
        dados[5]  dead zone global (0/1)
        dados[6]  bit0 = WIN mask, bit1 = ALT+TAB mask, bit2 = ALT+F4 mask
        dados[7]  bit0 = tachyon, bit1 = bottom rapid trigger, bit2 = sempre 1, bit3 = actuation check, bits5-7 = debounce
        dados[8..16] iluminação (modo, brilho, 4-velocidade, direção, colorful, índice de cor, RGB)
"""
from __future__ import annotations

import time
from dataclasses import dataclass, asdict
from typing import List, Optional, Sequence

try:
    import hid  # pip install hidapi
except ImportError:  # pragma: no cover
    hid = None

VENDOR_ID = 0x19F5
KNOWN_PIDS = {0xFB3A, 0xAF08, 0xFB52, 0xAF28}

REPORT_LEN = 65
DATA_PER_PACKET = 56
HDR = 9  # bytes de cabeçalho antes dos dados no pacote de envio
RSP_HDR = 8  # idem na resposta

CMD_BEGIN = 0x01
CMD_END = 0x02
CMD_STATUS = 0x04
CMD_READ_CFG = 0x05
CMD_WRITE_CFG = 0x06
CMD_READ_PERF = 0xA0
CMD_WRITE_PERF = 0xA1
CMD_WRITE_RGB = 0xDD
CMD_READ_RGB = 0xDE
CMD_FACTORY_RESET = 0xEE

PERF_PROFILE_STRIDE = 0x400   # 128 teclas * 8 bytes
PERF_RECORD = 8
NUM_KEYS = 128

STEP_MM = 0.01               # unidade de curso (confirmado: 100 = 1,00 mm no K729RGB-M)
DEFAULT_TRAVEL_UNITS = 340   # 3.40 mm

KEY_MODE_NORMAL = 0
KEY_MODE_RAPID_TRIGGER = 1


class ProtocolError(RuntimeError):
    pass


@dataclass
class KeyPerf:
    switch_type: int = 0
    mode: int = KEY_MODE_NORMAL
    actuation: int = 100      # unidades de 0.01 mm (1.00 mm)
    rt_press: int = 20        # sensibilidade RT ao pressionar (0.20 mm)
    rt_release: int = 20      # sensibilidade RT ao soltar
    press_deadzone: int = 0   # dead zone superior (0..31)
    release_deadzone: int = 0 # dead zone inferior (0..31)
    flags: int = 0xA0         # bits altos de b0 (0xA0 no firmware do K729), preservados

    # ---- (de)serialização do registro de 8 bytes ----
    @classmethod
    def from_bytes(cls, b: Sequence[int]) -> "KeyPerf":
        return cls(
            switch_type=b[0] & 0x1F,
            flags=b[0] & 0xE0,
            mode=b[1],
            actuation=((b[3] << 8 | b[2]) & 0x1FF) + 1,
            rt_press=((b[5] << 8 | b[4]) & 0x1FF) + 1,
            press_deadzone=(b[5] >> 1) & 0x1F,
            rt_release=((b[7] << 8 | b[6]) & 0x1FF) + 1,
            release_deadzone=(b[7] >> 1) & 0x1F,
        )

    def to_bytes(self) -> bytes:
        act = max(1, min(self.actuation, 512)) - 1
        rp = max(1, min(self.rt_press, 512)) - 1
        rr = max(1, min(self.rt_release, 512)) - 1
        pdz = max(0, min(self.press_deadzone, 31))
        rdz = max(0, min(self.release_deadzone, 31))
        return bytes([
            (self.flags & 0xE0) | (self.switch_type & 0x1F),
            self.mode & 0xFF,
            act & 0xFF, (act >> 8) & 0x01,
            rp & 0xFF, ((rp >> 8) & 0x01) | (pdz << 1),
            rr & 0xFF, ((rr >> 8) & 0x01) | (rdz << 1),
        ])

    def as_dict(self):
        return asdict(self)


def checksum(buf: Sequence[int]) -> int:
    return sum(buf[5:65]) & 0xFF


def build_packet(cmd: int, length: int = 0, addr: int = 0, data: bytes = b"") -> bytes:
    if len(data) > DATA_PER_PACKET:
        raise ValueError("máximo de 56 bytes de dados por pacote")
    buf = bytearray(REPORT_LEN)
    buf[0] = 0x00
    buf[1] = 0x55
    buf[2] = cmd & 0xFF
    buf[3] = 0x00
    buf[5] = length & 0xFF
    buf[6] = addr & 0xFF
    buf[7] = (addr >> 8) & 0xFF
    buf[HDR:HDR + len(data)] = data
    buf[4] = checksum(buf)
    return bytes(buf)


def find_devices():
    """Lista interfaces HID candidatas (VID 0x19F5)."""
    if hid is None:
        raise ProtocolError("módulo 'hid' não instalado: pip install hidapi")
    out = []
    for d in hid.enumerate(VENDOR_ID, 0):
        out.append(d)
    return out


def pick_interface(devs) -> Optional[dict]:
    """Escolhe a interface vendor-specific (a que aceita output reports de 64 bytes).
    Preferência: usage_page >= 0xFF00; depois interface_number == 1 (MI_01)."""
    if not devs:
        return None
    vendor = [d for d in devs if (d.get("usage_page") or 0) >= 0xFF00]
    if vendor:
        return vendor[0]
    mi1 = [d for d in devs if d.get("interface_number") == 1]
    if mi1:
        return mi1[0]
    return devs[0]


class RedragonKeyboard:
    def __init__(self, path: Optional[bytes] = None, timeout_ms: int = 300, log=None):
        if hid is None:
            raise ProtocolError("módulo 'hid' não instalado: pip install hidapi")
        self.dev = hid.device()
        if path is None:
            info = pick_interface(find_devices())
            if info is None:
                raise ProtocolError("nenhum teclado Redragon (VID 19F5) encontrado")
            path = info["path"]
        self.path = path
        self.dev.open_path(path)
        self.dev.set_nonblocking(False)
        self.timeout_ms = timeout_ms
        self.log = log or (lambda *a: None)

    # ---------------- camada de transporte ----------------
    def close(self):
        try:
            self.dev.close()
        except Exception:
            pass

    def _write(self, pkt: bytes):
        self.log("TX", pkt.hex())
        n = self.dev.write(pkt)
        if n < 0:
            raise ProtocolError("falha no WriteFile: " + str(self.dev.error()))

    def _read(self) -> Optional[bytes]:
        r = self.dev.read(65, self.timeout_ms)
        if not r:
            return None
        r = bytes(r)
        if r[0] == 0x00 and len(r) > 1:   # Windows prefixa report-ID 0
            r = r[1:]
        self.log("RX", r.hex())
        return r

    def send(self, cmd: int, length: int = 0, addr: int = 0, data: bytes = b"",
             expect_ack: bool = True, retries: int = 3) -> Optional[bytes]:
        """Envia um pacote e espera o ACK (0xAA). Retorna a resposta (64 bytes) ou None."""
        pkt = build_packet(cmd, length, addr, data)
        last = None
        for attempt in range(retries):
            self._write(pkt)
            if not expect_ack:
                return None
            # o driver original tenta até 20 leituras curtas
            for _ in range(20):
                r = self._read()
                if r is None:
                    continue
                last = r
                if r[0] == 0xAA and r[1] == (cmd & 0xFF):
                    return r
            time.sleep(0.1)
        raise ProtocolError(f"sem ACK para o comando 0x{cmd:02X} (última resposta: {last.hex() if last else None})")

    def read_block(self, cmd: int, addr: int, length: int) -> bytes:
        """Lê `length` bytes em pedaços de 56 usando um comando de leitura."""
        out = bytearray()
        off = 0
        while off < length:
            n = min(DATA_PER_PACKET, length - off)
            r = self.send(cmd, n, addr + off)
            # resposta: [0]=AA [1]=cmd [2]=0 [3]=chk [4]=len [5:7]=addr [7]=0 [8:]=dados
            if r[4] != n or (r[6] << 8 | r[5]) != (addr + off):
                raise ProtocolError("resposta de leitura não confere com o pedido")
            out += r[RSP_HDR:RSP_HDR + n]
            off += n
        return bytes(out)

    def write_block(self, cmd: int, addr: int, data: bytes, delay: float = 0.0):
        off = 0
        while off < len(data):
            chunk = data[off:off + DATA_PER_PACKET]
            self.send(cmd, len(chunk), addr + off, chunk)
            off += len(chunk)
            if delay:
                time.sleep(delay)

    def begin(self):
        self.send(CMD_BEGIN)

    def end(self):
        self.send(CMD_END)

    # ---------------- comandos de alto nível ----------------
    def current_profile(self) -> int:
        r = self.send(CMD_STATUS, 16, 0)
        # no K729 a resposta traz VID/PID/firmware (f5 19 52 fb 07 01 ...); o driver só aceita < 4
        p = r[RSP_HDR]
        return p if p < 4 else 0

    def device_info(self) -> dict:
        r = self.send(CMD_STATUS, 16, 0)
        d = r[RSP_HDR:RSP_HDR + 16]
        return {"vid": d[1] << 8 | d[0], "pid": d[3] << 8 | d[2], "fw": d[5] << 8 | d[4], "raw": d.hex(" ")}

    def read_config_block(self, profile: int) -> bytes:
        return self.read_block(CMD_READ_CFG, profile * 64, 32)

    def write_config_block(self, profile: int, data32: bytes):
        assert len(data32) == 32
        self.write_block(CMD_WRITE_CFG, profile * 64, data32)

    def read_perf_raw(self, profile: int) -> bytes:
        return self.read_block(CMD_READ_PERF, profile * PERF_PROFILE_STRIDE, NUM_KEYS * PERF_RECORD)

    def read_perf(self, profile: int) -> List[KeyPerf]:
        raw = self.read_perf_raw(profile)
        return [KeyPerf.from_bytes(raw[i * 8:(i + 1) * 8]) for i in range(NUM_KEYS)]

    def write_perf(self, profile: int, records: Sequence[KeyPerf], transaction: bool = True):
        assert len(records) == NUM_KEYS
        raw = b"".join(r.to_bytes() for r in records)
        if transaction:
            self.begin()
        self.write_block(CMD_WRITE_PERF, profile * PERF_PROFILE_STRIDE, raw)
        if transaction:
            self.end()

    def read_rgb(self, profile: int) -> bytes:
        return self.read_block(CMD_READ_RGB, profile * 0x200, NUM_KEYS * 3)

    def write_rgb(self, profile: int, rgb384: bytes):
        assert len(rgb384) == NUM_KEYS * 3
        self.begin()
        self.write_block(CMD_WRITE_RGB, profile * 0x200, rgb384)
        self.end()

    def factory_reset(self):
        self.send(CMD_FACTORY_RESET)
        time.sleep(6)


def mm(units: int) -> float:
    return round(units * STEP_MM, 2)


def units(mm_value: float) -> int:
    return int(round(mm_value / STEP_MM))
