from solsend.environ import *

APP_PORT = 20700
APP_DESC = "BTC-like and XRP Native Coin Sending Tool"

ACTIVE_COIN = "BTC"
ACTIVE_NETWORK = "Bitcoin" ## class name
USABLE_KEY_FORMAT = "hex" ## plain 32byte key

BALFIELD = "bit_balance"
FEEFIELD = "basic_fee_bit"

TX_CHECK_RESULT = {
  "sender": "",
  BALFIELD: 0.0,
  FEEFIELD: 0.0,
}
