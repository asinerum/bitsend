import requests
from typing import List, Tuple, Optional
from tagrepo.format import integer, numfloat

from .network import bit_req, bit_try, bit_units, bit_domain, bit_get_json

BTC_PUBLIC_SERVERS = ["https://blockstream.info/api", "https://mempool.space/api", "https://api.blockchair.com/bitcoin"]
XRP_PUBLIC_SERVERS = ["https://s1.ripple.com:51234", "https://s2.ripple.com:51234", "https://xrplcluster.com"]
BCH_PUBLIC_SERVERS = ["https://public-bch-mainnet.rpcnode.dev", "https://bitcoin-cash-mainnet.gateway.tatum.io/rest"]
LTC_PUBLIC_SERVERS = ["https://api.blockcypher.com/v1"]
DOGE_PUBLIC_SERVERS = ["https://api.blockcypher.com/v1"]
DASH_PUBLIC_SERVERS = ["https://api.blockcypher.com/v1"]

class BitcoinRpcnode:
  def __init__(self, sender: str, coin: str, network: str="mainnet", **kwargs):
    self.sender = sender
    self.coin = coin.strip()
    self.network = network.strip()
    self.token = kwargs.get("token")
    self.server = f"https://public-{self.coin.lower()}-{self.network.lower()}.rpcnode.dev"
  def _utxos(self) -> List[dict]:
    payload = {
      "jsonrpc": "1.0",
      "id": 1,
      "method": "scantxoutset",
      "params": ["start", [f"addr({self.sender})"]],
    }
    response = requests.post(self.server, json=payload, timeout=120)
    response.raise_for_status()
    data = response.json()
    return [dict(txid=u["txid"], vout=int(u["vout"]), value=int(u["amount"]))
      for u in data.get("result", {}).get("unspents", []) if (u.get("confirmations") or 0) > 0]
  def _fee_rate(self) -> float:
    payload = {
      "jsonrpc": "1.0",
      "id": 1,
      "method": "getnetworkinfo",
      "params": [],
    }
    response = requests.post(self.server, json=payload, timeout=60)
    response.raise_for_status()
    data = response.json()
    fee = data.get("result", {}).get("relayfee", 0.0)
    return fee * 100_000 if fee else 1.0 ## sat/byte
  def _push(self, raw: str) -> Tuple[bool, str]:
    payload = {
      "jsonrpc": "1.0",
      "id": 1,
      "method": "sendrawtransaction",
      "params": [raw],
    }
    response = requests.post(self.server, json=payload, timeout=60)
    response.raise_for_status()
    result = response.json()
    if result.get("error"):
      return False, result["error"]
    else:
      return True, result["result"]

class BitcoinBlockcypher:
  def __init__(self, sender: str, coin: str, network: str="main", **kwargs):
    self.sender = sender
    self.coin = coin.strip()
    self.network = network.strip()
    self.token = kwargs.get("token")
    self.fee_option = kwargs.get("fee_option", "low_fee_per_kb")
    self.server = f"https://api.blockcypher.com/v1/{self.coin.lower()}/{self.network.lower()}"
  def _utxos(self) -> List[dict]:
    server = f"{self.server}/addrs/{self.sender}?unspentOnly=true"
    data = bit_get_json(server)
    return [dict(txid=u["tx_hash"], vout=int(u["tx_output_n"]), value=int(u["value"]))
      for u in data.get("txrefs", []) if (u.get("confirmations") or 0) > 0]
  def _fee_rate(self) -> float:
    server = self.server
    data = bit_get_json(server)
    return data.get(self.fee_option, 0.0) / 1_000
  def _push(self, raw: str) -> Tuple[bool, str]:
    server = f"{self.server}/txs/push"
    if self.token: server += f"?token={self.token}"
    r = bit_req("POST", server, json={"tx": raw})
    try:
      j = r.json()
    except ValueError:
      return False, "ValueError"
    if r.status_code in [200, 201]:
      return True, j.get("tx", {}).get("hash")
    return False, "ServerError"

class Ripple:
  def __init__(self, wallet, sender: str, recipient: str, amount: float, destination_tag: int=0):
    self._wallet = wallet
    self.sender = sender
    self.recipient = recipient
    self.amount = numfloat(amount)
    self.destination_tag = integer(destination_tag)
  @staticmethod
  def xrpl(server: str, method: str, params: Optional[dict] = None) -> dict:
    r = bit_req("POST", server, json={"method": method, "params": [params or {}]})
    r.raise_for_status()
    res = r.json()["result"]
    if res.get("status") == "error" and res.get("error") != "actNotFound":
      raise RuntimeError(f"{method}: {res.get('error_message') or res.get('error')}")
    return res
  def xrp_info(self, server: str) -> dict:
    acc = self.xrpl(server, "account_info", {"account": self.sender, "ledger_index": "current"})
    fee = self.xrpl(server, "fee")
    si = self.xrpl(server, "server_info")["info"]["validated_ledger"]
    res_base, res_inc = float(si["reserve_base_xrp"]), float(si["reserve_inc_xrp"])
    if acc.get("error") == "actNotFound":
      bal, seq, owners = 0.0, 0, 0
    else:
      d = acc["account_data"]
      bal, seq, owners = int(d["Balance"]) / 1e6, int(d["Sequence"]), int(d["OwnerCount"])
    return dict(balance=bal, sequence=seq, owner_count=owners, reserve_base=res_base,
      reserve_inc=res_inc, spendable=max(0.0, bal - res_base - owners * res_inc),
      fee_drops=int(fee["drops"]["open_ledger_fee"]),
      ledger=int(fee["ledger_current_index"]))
  def build_xrp(self, servers: List[str]) -> str:
    from xrpl.core.binarycodec import encode
    from xrpl.models.transactions import Payment
    from xrpl.transaction import sign
    _, info = bit_try(servers, self.xrp_info)
    drops = bit_units(self.amount, 6)
    if info["spendable"] * 1e6 < drops + info["fee_drops"]:
      raise RuntimeError(f"Insufficient spendable XRP ({info['spendable']}) after reserve")
    tx = Payment(account=self.sender, amount=str(drops), destination=self.recipient,
      fee=str(info["fee_drops"]), sequence=info["sequence"],
      last_ledger_sequence=info["ledger"] + 20,
      destination_tag=self.destination_tag)
    return encode(sign(tx, self._wallet).to_xrpl())
  @staticmethod
  def good_server(server: str) -> bool:
    return any(bit_domain(server) in k for k in XRP_PUBLIC_SERVERS)
