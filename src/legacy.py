"""
## Sample Usage:
  >python
  from bitsend import *
  password = "YOUR_PASSWORD"
  upgrade_web3_keystore_wallet("btc", "myproject.json", password)
  get_wallet_private_key("myproject_wallet.json", password, coin="btc", format="eth_hex")
  get_wallet_private_key("myproject.json", password, coin="btc", format="eth_hex", legacy_keystore=1)
"""

from solsend.legacy import get_wallet_private_key as _private_key
from solsend.legacy import *

from .environ import ACTIVE_COIN, USABLE_KEY_FORMAT

def get_wallet_private_key(wallet_json: str, password: str, input_dir: str=".",
  coin: str=ACTIVE_COIN, format: str=USABLE_KEY_FORMAT, legacy_keystore=False):
  return _private_key(**locals())
