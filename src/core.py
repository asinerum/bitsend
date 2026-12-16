"""
Target:
  build, sign and broadcast native-coin transfers for
  BTC, BCH, LTC, DOGE, DASH (UTXO/P2PKH family) and XRP (account based)
Dependencies:
  pip install requests coincurve
  pip install xrpl-py ## only needed for XRP
"""

from __future__ import annotations

import struct
import logging
import requests

from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Tuple

from cryptowall import xrp_wallet_from_secret

from . import crypto as cry

from .network import KIND_ESPLORA, KIND_BLOCKCYPHER, KIND_RPCNODE
from .network import bit_req, bit_try, bit_units, bit_get_json, bit_kind
from .server import BTC_PUBLIC_SERVERS, XRP_PUBLIC_SERVERS, BCH_PUBLIC_SERVERS
from .server import LTC_PUBLIC_SERVERS, DOGE_PUBLIC_SERVERS, DASH_PUBLIC_SERVERS
from .server import Ripple, BitcoinBlockcypher, BitcoinRpcnode

log = logging.getLogger("Bitcoin")

_COINS: Dict[str, Dict[str, Any]] = {
  "BTC":  dict(p2pkh=0x00, p2sh=(0x05,), wif=0x80, hrp="bc", dust=546, min_rate=1, chain="bitcoin"),
  "BCH":  dict(p2pkh=0x00, p2sh=(0x05,), wif=0x80, hrp=None, dust=546, min_rate=1, chain="bitcoin-cash", forkid=True, cash="bitcoincash"),
  "LTC":  dict(p2pkh=0x30, p2sh=(0x32, 0x05), wif=0xB0, hrp="ltc", dust=5460, min_rate=1, chain="litecoin"),
  "DOGE": dict(p2pkh=0x1E, p2sh=(0x16,), wif=0x9E, hrp=None, dust=1_000_000, min_rate=1000, chain="dogecoin"),
  "DASH": dict(p2pkh=0x4C, p2sh=(0x10,), wif=0xCC, hrp=None, dust=546, min_rate=1, chain="dash"),
}

_SUPPORTED = list(_COINS) + ["XRP"]

class Bitcoin:
  def __init__(
    self,
    sender_private_key: str,
    recipient_address: str,
    amount: float,
    coin: Optional[str] = "BTC",
    rpc: Optional[str] = None,
    **kwargs,
  ):
    """
    Optional kwargs:
    - network ("main" or "test" for Blockcypher),
    - fee_rate (sat/byte override, UTXO coins),
    - memo <=> destination_tag (XRP only),
    Any change-address kwarg is rejected on purpose
    """
    self.coin = (coin or "BTC").upper()
    if self.coin not in _SUPPORTED:
      raise ValueError(f"Coin must be one of {_SUPPORTED}")
    for bad in ("change_address", "change", "change_addr"):
      if bad in kwargs:
        raise ValueError("Setting a change address is not allowed; change goes to the sender")
    self.rpc_server = rpc
    self.amount = float(amount)
    if self.amount <= 0:
      raise ValueError("Amount must be greater than 0")
    self.recipient = recipient_address.strip()
    self.fee_rate_override = kwargs.get("fee_rate")
    self.memo = kwargs.get("memo") or kwargs.get("destination_tag")
    self.netmain = kwargs.get("netmain", "mainnet")
    self.network = kwargs.get("network", "main")
    self.kwargs = kwargs
    if self.coin == "XRP":
      wallet = xrp_wallet_from_secret(sender_private_key.strip())
      self.sender_address = wallet.classic_address
      self.ripple = Ripple(wallet, self.sender_address, self.recipient, self.amount, self.memo)
    else:
      self.ripple = None
      self.p = _COINS[self.coin]
      ut = cry._load_utxo_key(sender_private_key.strip(), self.p, self.coin)
      self._key = ut["_key"]
      self._pub = ut["_pub"]
      self._compressed = ut["_compressed"]
      self._sender_script = ut["_sender_script"]
      self.sender_address = ut["sender_address"]
  def __repr__(self) -> str: ## never leak key material
    return f"<Bitcoin {self.coin} sender={self.sender_address} -> {self.recipient} amount={self.amount}>"
  def dict_servers(self) -> dict:
    return {
      "BTC": BTC_PUBLIC_SERVERS,
      "XRP": XRP_PUBLIC_SERVERS,
      "BCH": BCH_PUBLIC_SERVERS,
      "LTC": LTC_PUBLIC_SERVERS,
      "DOGE": DOGE_PUBLIC_SERVERS,
      "DASH": DASH_PUBLIC_SERVERS,
    }
  def servers(self) -> list:
    return self.dict_servers()[self.coin]
  def _candidates(self, url: Optional[str] = None) -> List[str]:
    if url:
      return [url.rstrip("/")]
    if self.rpc_server:
      return [self.rpc_server.rstrip("/")]
    return list(self.servers())
  def _utxos(self, server: str) -> List[dict]:
    a = self.sender_address
    if bit_kind(server) == KIND_ESPLORA:
      data = bit_get_json(f"{server}/address/{a}/utxo")
      return [dict(txid=u["txid"], vout=int(u["vout"]), value=int(u["value"]))
        for u in data if u.get("status", {}).get("confirmed", True)]
    elif bit_kind(server) == KIND_BLOCKCYPHER:
      return BitcoinBlockcypher(a, self.coin, network=self.network)._utxos()
    elif bit_kind(server) == KIND_RPCNODE:
      return BitcoinRpcnode(a, self.coin, network=self.netmain)._utxos()
  def _fee_rate(self, server: str) -> float:
    rate = None
    if self.fee_rate_override:
      rate = float(self.fee_rate_override)
    elif bit_kind(server) == KIND_ESPLORA:
      est = bit_get_json(f"{server}/fee-estimates")
      for k in ("3", "2", "6", "1"):
        if k in est:
          rate = float(est[k])
          break
    elif bit_kind(server) == KIND_BLOCKCYPHER:
      rate = BitcoinBlockcypher(None, self.coin, network=self.network)._fee_rate()
    elif bit_kind(server) == KIND_RPCNODE:
      return BitcoinRpcnode(None, self.coin, network=self.netmain)._fee_rate()
    return max(rate or 0.0, float(self.p["min_rate"]))
  def _est_size(self, n_in: int, n_out: int) -> int:
    return 10 + (148 if self._compressed else 180) * n_in + 34 * n_out
  def check(self, rpc_server_url: str = None) -> dict:
    ## balance, fee and other data needed for sending: uses the first working server
    servers = self._candidates(rpc_server_url)
    if self.coin == "XRP":
      s, info = bit_try(servers, self.ripple.xrp_info)
      return dict(sender=self.sender_address, coin="XRP", server=s,
        bit_balance=info["balance"], basic_fee_bit=info["fee_drops"] / 1e6,
        spendable=info["spendable"], sequence=info["sequence"],
        reserve_base=info["reserve_base"], reserve_inc=info["reserve_inc"],
        owner_count=info["owner_count"], ledger_current_index=info["ledger"],
        can_send=info["spendable"] >= self.amount + info["fee_drops"] / 1e6)
    def fetch(s):
      return self._utxos(s), self._fee_rate(s)
    s, (utxos, rate) = bit_try(servers, fetch)
    total = sum(u["value"] for u in utxos)
    size = self._est_size(1, 2)
    fee = int(size * rate)
    need = bit_units(self.amount, 8) + fee
    return dict(sender=self.sender_address, coin=self.coin, server=s,
      bit_balance=total / 1e8, basic_fee_bit=fee / 1e8,
      fee_rate_sat_per_byte=rate, estimated_tx_size_bytes=size,
      utxo_count=len(utxos), dust_limit_sat=self.p["dust"],
      can_send=total >= need)
  def _script_for(self, addr: str) -> bytes:
    p = self.p
    if p["hrp"] and addr.lower().startswith(p["hrp"] + "1"):
      return cry._bech32_script(addr, p["hrp"])
    try:
      raw = cry._b58chk_dec(addr)
      ver, h = raw[0], raw[1:]
      if len(h) == 20:
        if ver == p["p2pkh"]:
          return b"\x76\xa9\x14" + h + b"\x88\xac"
        if ver in p["p2sh"]:
          return b"\xa9\x14" + h + b"\x87"
      raise ValueError(f"Not a valid {self.coin} address")
    except ValueError:
      if p.get("cash"):
        return cry._cashaddr_script(addr, p["cash"])
      raise
  def _build_utxo(self, utxos: List[dict], rate: float) -> str:
    amount = bit_units(self.amount, 8)
    dust = self.p["dust"]
    if amount < dust:
      raise ValueError(f"Amount below dust limit ({dust} base units)")
    out_script = self._script_for(self.recipient)
    sel, total, fee = [], 0, 0
    for u in sorted(utxos, key=lambda x: -x["value"]):
      sel.append(u)
      total += u["value"]
      fee = int(self._est_size(len(sel), 2) * rate) + 1
      if total >= amount + fee:
        break
    else:
      raise RuntimeError(f"Insufficient funds: have {total}, need > {amount + fee} base units")
    outputs = [(amount, out_script)]
    change = total - amount - fee
    if change >= dust:
      outputs.append((change, self._sender_script)) ## change ALWAYS back to sender
    return self._sign(sel, outputs)
  def _sign(self, sel: List[dict], outputs: List[Tuple[int, bytes]]) -> str:
    version, lock, seq = struct.pack("<I", 1), b"\0" * 4, b"\xff\xff\xff\xff"
    sc = self._sender_script
    forkid = self.p.get("forkid", False)
    outpoints = [bytes.fromhex(u["txid"])[::-1] + struct.pack("<I", u["vout"]) for u in sel]
    outs = b"".join(struct.pack("<Q", v) + cry._varint(len(s)) + s for v, s in outputs)
    script_sigs = []
    for i, u in enumerate(sel):
      if forkid: ## BCH: BIP143-style digest, SIGHASH_ALL|FORKID
        ht = 0x41
        pre = (version + cry._dsha(b"".join(outpoints)) + cry._dsha(seq * len(sel)) + outpoints[i]
          + cry._varint(len(sc)) + sc + struct.pack("<Q", u["value"]) + seq
          + cry._dsha(outs) + lock + struct.pack("<I", ht))
      else: ## legacy digest, SIGHASH_ALL
        ht = 1
        body = b"".join(outpoints[j] + (cry._varint(len(sc)) + sc if j == i else b"\x00") + seq for j in range(len(sel)))
        pre = (version + cry._varint(len(sel)) + body + cry._varint(len(outputs)) + outs + lock + struct.pack("<I", ht))
      sig = self._key.sign(cry._dsha(pre), hasher=None) + bytes([ht]) ## DER, low-S, RFC6979
      script_sigs.append(bytes([len(sig)]) + sig + bytes([len(self._pub)]) + self._pub)
    ins = b"".join(outpoints[i] + cry._varint(len(script_sigs[i])) + script_sigs[i] + seq for i in range(len(sel)))
    return (version + cry._varint(len(sel)) + ins + cry._varint(len(outputs)) + outs + lock).hex()
  def _build(self, servers: List[str]) -> str:
    if self.coin == "XRP": return self.ripple.build_xrp(servers)
    _, (utxos, rate) = bit_try(servers, lambda s: (self._utxos(s), self._fee_rate(s)))
    return self._build_utxo(utxos, rate)
  def transaction(self) -> str:
    ## signed raw transaction hex (XRP: signed tx blob) paying self.amount to the recipient
    return self._build(self._candidates())
  def _push(self, server: str, raw: str) -> bool:
    if self.coin == "XRP":
      res = self.ripple.xrpl(server, "submit", {"tx_blob": raw})
      ok = res.get("engine_result") in ("tesSUCCESS", "terQUEUED")
      if not ok: log.error("XRP submit rejected: %s", res.get("engine_result_message"))
      return ok
    if bit_kind(server) == KIND_ESPLORA:
      r = bit_req("POST", f"{server}/tx", data=raw)
      if r.status_code == 200 and len(r.text.strip()) == 64: return True
      log.error("Broadcast rejected by %s: %s", server, r.text[:300])
      return False
    elif bit_kind(server) == KIND_BLOCKCYPHER:
      ok, hash = BitcoinBlockcypher(None, self.coin, network=self.network)._push(raw)
      if not ok: log.error("Broadcast rejected: %s", hash)
      return ok
    elif bit_kind(server) == KIND_RPCNODE:
      ok, result = BitcoinRpcnode(None, self.coin, network=self.netmain)._push(raw)
      if not ok: log.error("Broadcast rejected: %s", result)
      return ok
  def send(self, rpc_server_url: str = None) -> bool:
    ## build, sign and broadcast: change always returns to self.sender_address
    servers = self._candidates(rpc_server_url)
    try:
      raw = self._build(servers)
    except Exception as e: ## noqa: BLE001
      log.error("Could not build transaction: %s", e)
      return False
    for s in servers:
      try:
        if self._push(s, raw):
          return True
      except Exception as e: ## noqa: BLE001
        log.warning("Push failed on %s: %s", s, e)
    return False
