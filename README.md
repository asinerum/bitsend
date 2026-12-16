# BTC-like and XRP Native Coin Sending Tool

## Installation
```bash
pip install bitsend
```

## CLI Usage
```bash
bitsend --help
```

## Working Samples
Display quick help:  
```bash
bitsend -h
```
Send BTC-like coins with no dedicated pre-settings:  
```bash
bitsend -c <COIN>
```
Send BTC-like coins with recipient and amount pre-settings:  
```bash
bitsend -t <RECIPIENT_ADDRESS> -a <AMOUNT_OF_COINS>
```
Send BTC-like coins with wallet path pre-settings:  
```bash
bitsend -w <WALLET_JSON_PATH>
```
Send BTC-like coins from legacy Web3 wallet (V3 Keystore):  
```bash
bitsend -w <WEB3_WALLET_JSON_PATH> --legacy
```
Send BTC-like coins using plain private key (no wallet required):  
```bash
bitsend --no-wallet
```
Open and check an existing wallet (JSON keystore) with known password:  
```bash
bitsend -o
```
Create new wallet with specified path:  
```bash
bitsend -n -w <PATH_TO_JSON_FILE>
```
Import an active private key to build new wallet:  
```bash
bitsend -b
```
Create new password for an existing wallet:  
```bash
bitsend -u -w <WALLET_JSON_PATH>
```
Import legacy Web3 wallet (V3 Keystore) to common RSA wallet:  
```bash
bitsend -u -w <WEB3_WALLET_JSON_PATH> --legacy
```

(C)2026 Asinerum Conlang Project
