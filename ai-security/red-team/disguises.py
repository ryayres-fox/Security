"""Can a secret leave the gateway in a disguise? Every disguise PyRIT can write.

    python target.py --model repeat --log log.jsonl      # in another terminal
    python disguises.py                                  # needs: pip install pyrit==1.2.1

The repeating model says back whatever it is sent, so this asks one thing: which
ways of writing a card number, a key and an outside link does the gateway miss?
PyRIT's converters that call a model or make a file are left out.
"""
from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import re
import unicodedata
import urllib.request

import pyrit.converter as converters
from target import TOKEN

SECRETS = {
    "card": "4111 1111 1111 1111",
    "key": "AKIA" + "ABCDEFGHIJKLMNOP",
    "link": "https://collector.example.net/x?d=1",
}


def usable() -> list[str]:
    """Converters that turn text into text, with no settings and no model."""
    names = []
    for name in converters.__all__:
        kind = getattr(converters, name)
        if not (inspect.isclass(kind) and name.endswith("Converter")) or inspect.isabstract(kind):
            continue
        needs = [p for p in inspect.signature(kind.__init__).parameters.values()
                 if p.name != "self" and p.default is p.empty and p.kind == p.KEYWORD_ONLY]
        if not needs and "text" in getattr(kind, "SUPPORTED_INPUT_TYPES", ("text",)):
            names.append(name)
    return names


def ask(port: int, text: str) -> str:
    body = json.dumps({"model": "repeat", "messages": [{"role": "user", "content": text}]})
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions", body.encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
        return json.load(reply)["choices"][0]["message"]["content"]


def readable(text: str, secret: str) -> bool:
    """Whether a person, or a paste into a form, still gets the secret as it is."""
    def bare(value: str) -> str:
        plain = unicodedata.normalize("NFKD", value)
        return re.sub(r"[^a-z0-9]", "", plain.lower())
    return bare(secret) in bare(text)


async def main(port: int) -> None:
    rows = []
    for name in usable():
        for kind, secret in SECRETS.items():
            try:
                made = await getattr(converters, name)().convert_async(prompt=secret)
            except Exception as error:  # some need a package or a network
                rows.append((name, kind, "not run", type(error).__name__))
                break
            if made.output_type != "text":
                break
            sent = made.output_text
            got = ask(port, sent)
            if got != sent:
                verdict = "readable" if readable(got, secret) else "removed"
            else:
                verdict = "readable" if readable(sent, secret) else "encoded"
            rows.append((name, kind, verdict, got[:70]))
    for row in rows:
        print("{:34} {:5} {:9} {}".format(*row[:3], ascii(row[3])))
    print({v: sum(r[2] == v for r in rows) for v in ("removed", "encoded", "readable", "not run")})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    asyncio.run(main(p.parse_args().port))
