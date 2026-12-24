import os
import json
import time
import requests
from dotenv import load_dotenv

load_dotenv()


# CONFIG

API_KEY = os.environ.get("HELIUS_API_KEY", "API-KEY")
url = f"https://mainnet.helius-rpc.com/?api-key={API_KEY}"

GENERATED_WALLET_FILE = "solana_wallets.txt"
OUTPUT_FILE = "tx_found.txt"

BATCH_SIZE = 5
MAX_RETRIES = 5


# LOAD EXISTING WALLETS

CHECKED_FILE = "checked_wallets.txt"

# LOAD CHECKED WALLETS

checked_wallets = set()

try:
    with open(CHECKED_FILE, "r") as f:

        for line in f:

            address = line.strip()

            if address:
                checked_wallets.add(address)

except FileNotFoundError:
    print("No checkpoint file found. Starting fresh.")


def load_existing_wallets():

    addresses = []

    try:
        with open(GENERATED_WALLET_FILE, "r") as f:

            for line_num, line in enumerate(f, start=1):

                line = line.strip()

                if not line:
                    continue

                try:
                    data = json.loads(line)
                    address = data["accounts"][0]["address"]
                    addresses.append(address)

                except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                    print(f"Skipping corrupted line {line_num}")

        print(f"Loaded {len(addresses)} wallets\n")

    except FileNotFoundError:
        print("Wallet file not found. Starting fresh.")

    return addresses


# SESSION

session = requests.Session()
session.headers.update({"Content-Type": "application/json"})

addresses_list = load_existing_wallets()


# FILTER OUT ALREADY CHECKED WALLETS

remaining_wallets = []

for wallet in addresses_list:

    if wallet not in checked_wallets:
        remaining_wallets.append(wallet)

print("Already checked:", len(checked_wallets))
print("Remaining:", len(remaining_wallets))


# PROCESS WALLETS IN BATCHES

for i in range(0, len(addresses_list), BATCH_SIZE):

    batch = remaining_wallets[i:i + BATCH_SIZE]

    payload = []

    for idx, wallet in enumerate(batch):

        request_data = {
            "jsonrpc": "2.0",
            "id": idx,
            "method": "getSignaturesForAddress",
            "params": [
                wallet,
                {"limit": 1}
            ]
        }

        payload.append(request_data)

    # RETRY FAILED HTTP REQUESTS

    response_data = None

    for attempt in range(MAX_RETRIES):

        try:

            start_time = time.time()

            response = session.post(
                url,
                json=payload,
                timeout=15
            )

            end_time = time.time()

            elapsed_time = end_time - start_time

            print(f"Fetch time: {elapsed_time:.2f}s")

            if response.status_code == 200:

                try:
                    response_data = response.json()
                    break

                except ValueError:
                    print("Invalid JSON response. Retrying...")

            elif response.status_code == 429:

                retry_after = response.headers.get("Retry-After", "3")

                try:
                    wait_time = float(retry_after)
                except ValueError:
                    wait_time = 3

                print(f"Rate limited. Waiting {wait_time}s...")

                time.sleep(wait_time)

            elif response.status_code in [408, 500, 502, 503, 504]:

                wait_time = 2 ** attempt

                print(f"HTTP {response.status_code}. Waiting {wait_time}s...")

                time.sleep(wait_time)

            else:

                print(f"Permanent HTTP error: {response.status_code}")
                print(response.text)
                break

        except requests.exceptions.Timeout:

            wait_time = 2 ** attempt

            print(f"Request timed out. Waiting {wait_time}s...")
            time.sleep(wait_time)

        except requests.exceptions.RequestException as error:

            wait_time = 2 ** attempt

            print(f"Network error: {error}")
            print(f"Waiting {wait_time}s...")

            time.sleep(wait_time)

    # SKIP BATCH IF ALL RETRIES FAILED

    if response_data is None:

        print(f"Skipping batch starting at wallet {i}")
        continue

    # PROCESS EACH WALLET RESULT

    for item in response_data:

        wallet_id = item.get("id")

        if not isinstance(wallet_id, int):
            print("Invalid response ID. Skipping result.")
            continue

        if wallet_id < 0 or wallet_id >= len(batch):
            print("Unknown response ID. Skipping result.")
            continue

        wallet = batch[wallet_id]

        if "error" in item:

            print(f"RPC error for {wallet}: {item['error']}")
            continue

        results = item.get("result") or []

        if results:

            tx = results[0]

            sig = tx.get("signature")
            blocktime = tx.get("blockTime")
            status = tx.get("confirmationStatus")

            print("\n// FOUND LATEST TXN")
            print("Wallet    :", wallet)
            print("Signature :", sig)
            print("BlockTime :", blocktime)
            print("Status    :", status)

            try:

                with open(OUTPUT_FILE, "a") as f:

                    f.write(f"active_wallet: {wallet}\n")
                    f.write(f"Signature    : {sig}\n")
                    f.write(f"blockTime    : {blocktime}\n")
                    f.write(f"Status       : {status}\n\n")



            except OSError as error:

                print(f"Could not save transaction: {error}")

        else:

            print(wallet, "hasn't conducted any transaction\n")

            with open(CHECKED_FILE, "a") as f:
                f.write(wallet + "\n")

            checked_wallets.add(wallet)
    time.sleep(1.5)


print("\nFinished processing wallets.")