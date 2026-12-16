from solsend.do import action as _action
from solsend.do import *

from .core import *
from .legacy import *
from .environ import *

_tx_wrapper = globals().get(ACTIVE_NETWORK)

def action(action: str, data: dict, dargs: dict,
  coin: str=ACTIVE_COIN, ## this is default
  format: str=USABLE_KEY_FORMAT, ## eth_hex
  tx_wrapper=_tx_wrapper, ## Bitcoin/Solana
  tx_result=TX_CHECK_RESULT,
  ):
  if dargs.get(COIN): coin = dargs[COIN].upper()
  _action(**locals())
