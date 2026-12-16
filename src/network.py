import logging, requests
from urllib.parse import urlparse

from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Tuple

from tagrepo.fio import read_yaml
from tagrepo.format import godeep
from tagrepo.format import numfloat

log = logging.getLogger("BitNetwork")

KIND_ESPLORA = "esplora"
KIND_RIPPLE = "ripple"
KIND_BLOCKCYPHER = "blockcypher"
KIND_BLOCKCHAIR = "blockchair"
KIND_RPCNODE = "rpcnode"
KIND_TATUM = "tatum"

RPCS_LIST = {
  KIND_ESPLORA: ["blockstream.info", "mempool.space", "litecoinspace.org"],
  KIND_RIPPLE: ["ripple.com", "xrplcluster.com"],
  KIND_BLOCKCYPHER: ["blockcypher.com"],
  KIND_BLOCKCHAIR: ["blockchair.com"],
  KIND_RPCNODE: ["rpcnode.dev"],
  KIND_TATUM: ["tatum.io"],
}

REQUEST_TIMEOUT = 20

def _ext_rpcs(file: str="rpc.yaml", rpcs_list: Dict[str, List[str]]=RPCS_LIST):
  ext_list = read_yaml(file) or {}
  for key, val in rpcs_list.items():
    rpcs_list[key] = list(set(val + ext_list.get(key, [])))

def bit_domain(server: str) -> str:
  return ".".join(urlparse(server).hostname.split(".")[-2:])

def bit_kind(server: str) -> str:
  domain = bit_domain(server)
  for kind, array in RPCS_LIST.items():
    if any(domain in k for k in array):
      return kind
  return None

def bit_try(servers: List[str], fn: Callable[[str], Any]) -> Tuple[str, Any]:
  errors = []
  for s in servers:
    try:
      return s, fn(s)
    except Exception as e: ## noqa: BLE001
      errors.append(f"{s}: {e}")
      log.warning("Server failed %s: %s", s, e)
  raise RuntimeError("All servers failed: " + " | ".join(errors))

def bit_req(method: str, url: str, timeout: int=REQUEST_TIMEOUT, **kw) -> requests.Response:
  return requests.request(method, url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"}, **kw)

def bit_get_json(url: str) -> Any:
  r = bit_req("GET", url)
  r.raise_for_status()
  return r.json()

def bit_units(x: float, decimals: int) -> int:
  return int((Decimal(str(x)) * (10 ** decimals)).to_integral_value())

def bit_get_fee_rate(url: str, jsonpath: str, units=1) -> float:
  ## if the fee (sat/byte) is for [kB] instead of [vB], units=1_000
  try:
    fees = bit_get_json(url)
  except:
    return 0.0
  fee = numfloat(godeep(fees, jsonpath))
  return fee / units

def bit_get_tx_cost(url: str, jsonpath: str, units=1, tx_vbytes: int=141) -> float:
  sats = tx_vbytes * bit_get_fee_rate(url, jsonpath, units)
  return sats / 100_000_000

_ext_rpcs()
