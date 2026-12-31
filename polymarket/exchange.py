# SPDX-License-Identifier: Apache-2.0
"""Compile the exchange from its public source with solc alone, and fill in what the constructor writes into the code."""
import json, os, re, subprocess, sys
from pathlib import Path


def there(name, what):
    return Path(os.environ.get(name) or sys.exit(f"{name} has to name {what}")).resolve()


SRC = there("EXCHANGE", "a copy of github.com/Polymarket/ctf-exchange-v2") / "src"
SOLADY = there("SOLADY", "a copy of github.com/Vectorized/solady") / "src"
SOLC = Path(os.environ.get("SOLC_0_8_34") or Path.home() / ".svm/0.8.34/solc-0.8.34")
MAIN = "src/exchange/CTFExchange.sol"
def sources(change=None):
    """The files that the exchange imports, by the names that the verified settings give them."""
    out, todo = {}, [MAIN]
    while todo:
        n = todo.pop()
        if n in out: continue
        path = SRC / n[4:] if n.startswith("src/") else SOLADY / n.removeprefix("lib/solady/src/")
        text = path.read_text()
        if change: text = change(n, text)
        out[n] = text
        for x in re.findall(r'^\s*import\s[^;]*?"([^"]+)";', text, re.M | re.S):
            if x.startswith("@solady/"): todo.append("lib/solady/" + x[len("@solady/"):])
            elif x.startswith("@ctf-exchange-v2/src/"): todo.append("src/" + x[len("@ctf-exchange-v2/src/"):])
            else:
                parts = n.split("/")[:-1]
                for y in x.split("/"):
                    if y == "..": parts.pop()
                    elif y != ".": parts.append(y)
                todo.append("/".join(parts))
    return out
def compiled(change=None):
    files = sources(change)
    settings = {"viaIR": False, "metadata": {"appendCBOR": True, "bytecodeHash": "ipfs", "useLiteralContent": False}, "optimizer": {"runs": 1000000, "enabled": True}, "evmVersion": "prague",
        "remappings": ["@solady/=lib/solady/", "@forge-std/=lib/forge-std/", "@ctf-exchange-v2/src/=src/", "forge-std/=lib/forge-std/src/", "solady/=lib/solady/src/"],
        "outputSelection": {"*": {"*": ["abi", "evm.deployedBytecode", "storageLayout"]}}}
    made = subprocess.run([str(SOLC), "--standard-json"], input=json.dumps({"language": "Solidity", "sources": {k: {"content": v} for k, v in files.items()}, "settings": settings}), capture_output=True, text=True)
    d = json.loads(made.stdout)
    if bad := [e["formattedMessage"] for e in d.get("errors", []) if e["severity"] == "error"]: raise ValueError("\n".join(bad)[:3000])
    return d["contracts"][MAIN]["CTFExchange"]
def like(code, made):
    """The compiled code with the deployed one's numbers where the constructor writes some."""
    c = bytearray.fromhex(re.sub("[^0-9a-f]", "0", made["evm"]["deployedBytecode"]["object"]))
    for places in made["evm"]["deployedBytecode"]["immutableReferences"].values():
        for p in places: c[p["start"]:p["start"] + p["length"]] = code[p["start"]:p["start"] + p["length"]]
    return bytes(c)
