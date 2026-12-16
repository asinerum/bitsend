"""
Dependencies:
  pip install pycryptodome ## only needed if OpenSSL has no RIPEMD160
"""

import struct
import hashlib
from typing import Dict, List, Tuple

from cryptowall.crypto import B58, BECH, polymod as _cash_polymod

def _sha256(b: bytes) -> bytes:
  return hashlib.sha256(b).digest()

def _dsha(b: bytes) -> bytes:
  return _sha256(_sha256(b))

def _ripemd160(b: bytes) -> bytes:
  try:
    h = hashlib.new("ripemd160")
    h.update(b)
    return h.digest()
  except (ValueError, TypeError):
    from Crypto.Hash import RIPEMD160 ## pycryptodome fallback
    return RIPEMD160.new(b).digest()

def _hash160(b: bytes) -> bytes:
  return _ripemd160(_sha256(b))

def _b58enc(b: bytes) -> str:
  n = int.from_bytes(b, "big")
  s = ""
  while n:
    n, r = divmod(n, 58)
    s = B58[r] + s
  return "1" * (len(b) - len(b.lstrip(b"\0"))) + s

def _b58dec(s: str) -> bytes:
  n = 0
  for c in s:
    i = B58.find(c)
    if i < 0:
      raise ValueError("Invalid base58 character")
    n = n * 58 + i
  raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
  return b"\0" * (len(s) - len(s.lstrip("1"))) + raw

def _b58chk_enc(b: bytes) -> str:
  return _b58enc(b + _dsha(b)[:4])

def _b58chk_dec(s: str) -> bytes:
  raw = _b58dec(s)
  if len(raw) < 5 or _dsha(raw[:-4])[:4] != raw[-4:]:
    raise ValueError("Bad base58 checksum")
  return raw[:-4]

def _varint(n: int) -> bytes:
  if n < 0xFD:
    return bytes([n])
  if n <= 0xFFFF:
    return b"\xfd" + struct.pack("<H", n)
  return b"\xfe" + struct.pack("<I", n)

def _convertbits(data, frombits: int, tobits: int, pad: bool) -> List[int]:
  acc, bits, ret, maxv = 0, 0, [], (1 << tobits) - 1
  for v in data:
    acc = (acc << frombits) | v
    bits += frombits
    while bits >= tobits:
      bits -= tobits
      ret.append((acc >> bits) & maxv)
  if pad and bits:
    ret.append((acc << (tobits - bits)) & maxv)
  elif not pad and (bits >= frombits or ((acc << (tobits - bits)) & maxv)):
    raise ValueError("Invalid padding")
  return ret

def _bech_polymod(values) -> int:
  gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
  chk = 1
  for v in values:
    top = chk >> 25
    chk = ((chk & 0x1FFFFFF) << 5) ^ v
    for i in range(5):
      if (top >> i) & 1:
        chk ^= gen[i]
  return chk

def _bech32_script(addr: str, hrp: str) -> bytes:
  addr = addr.lower()
  pos = addr.rfind("1")
  if pos < 1 or addr[:pos] != hrp:
    raise ValueError("Wrong bech32 prefix")
  data = [BECH.find(c) for c in addr[pos + 1:]]
  if min(data) < 0 or len(data) < 7:
    raise ValueError("Invalid bech32")
  const = _bech_polymod([ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp] + data)
  ver = data[0]
  if (ver == 0 and const != 1) or (ver > 0 and const != 0x2BC830A3):
    raise ValueError("Bad bech32 checksum")
  prog = bytes(_convertbits(data[1:-6], 5, 8, False))
  if ver > 16 or not 2 <= len(prog) <= 40 or (ver == 0 and len(prog) not in (20, 32)):
    raise ValueError("Invalid witness program")
  return bytes([ver + 0x50 if ver else 0, len(prog)]) + prog

## BCH cashaddr
def _cashaddr_script(addr: str, prefix: str) -> bytes:
  addr = addr.lower()
  if ":" in addr:
    prefix, addr = addr.split(":", 1)
  payload = [BECH.find(c) for c in addr]
  if min(payload) < 0 or _cash_polymod([ord(x) & 31 for x in prefix] + [0] + payload) != 0:
    raise ValueError("Bad cashaddr")
  raw = bytes(_convertbits(payload[:-8], 5, 8, False))
  kind, h = (raw[0] >> 3) & 0x0F, raw[1:]
  if len(h) != 20:
    raise ValueError("Unsupported cashaddr hash size")
  if kind == 0:
    return b"\x76\xa9\x14" + h + b"\x88\xac"
  if kind == 1:
    return b"\xa9\x14" + h + b"\x87"
  raise ValueError("Unknown cashaddr type")

def _load_utxo_key(k: str, p: dict, coin: str) -> dict:
  from coincurve import PrivateKey
  if len(k) == 64 and all(c in "0123456789abcdefABCDEF" for c in k):
    priv, compressed = bytes.fromhex(k), True
  else:
    raw = _b58chk_dec(k)
    if raw[0] != p["wif"]:
      raise ValueError(f"WIF version byte does not match {coin}")
    body = raw[1:]
    if len(body) == 33 and body[-1] == 1:
      priv, compressed = body[:32], True
    elif len(body) == 32:
      priv, compressed = body, False
    else:
      raise ValueError("Invalid WIF length")
  key = PrivateKey(priv)
  pub = key.public_key.format(compressed=compressed)
  h160 = _hash160(pub)
  return dict(
    _key=key,
    _pub=pub,
    _compressed=compressed,
    _sender_script=b"\x76\xa9\x14" + h160 + b"\x88\xac",
    sender_address=_b58chk_enc(bytes([p["p2pkh"]]) + h160))
