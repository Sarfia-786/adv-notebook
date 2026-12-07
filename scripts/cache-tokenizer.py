"""Cache the tokenizer with its upstream checksum, using npm as a mirror fallback."""

import hashlib
import io
import json
import os
import tarfile
from pathlib import Path

import requests

ENCODING_URL = (
    "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
)
# Published by tiktoken_ext.openai_public.o200k_base in the locked tiktoken package.
EXPECTED_SHA256 = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
MIRROR_URL = "https://registry.npmjs.org/js-tiktoken/-/js-tiktoken-1.0.21.tgz"


def main():
    cache = Path(os.environ.get("TIKTOKEN_CACHE_DIR", "data/tiktoken-cache"))
    destination = cache / hashlib.sha1(ENCODING_URL.encode()).hexdigest()
    if destination.exists():
        if hashlib.sha256(destination.read_bytes()).hexdigest() == EXPECTED_SHA256:
            print("Tokenizer cache verified")
            return
    try:
        response = requests.get(ENCODING_URL, timeout=20)
        response.raise_for_status()
        data = response.content
    except requests.RequestException:
        # js-tiktoken bundles the same public encoding in a compact text form.
        response = requests.get(MIRROR_URL, timeout=30)
        response.raise_for_status()
        with tarfile.open(fileobj=io.BytesIO(response.content), mode="r:gz") as archive:
            member = archive.extractfile("package/dist/ranks/o200k_base.js")
            if member is None:
                raise RuntimeError("Tokenizer mirror has no o200k_base data")
            source = member.read().decode().removeprefix("export default ")
        ranks: list[tuple[int, str]] = []
        for line in json.loads(source.strip().removesuffix(";"))[
            "bpe_ranks"
        ].splitlines():
            _, offset, *tokens = line.split(" ")
            ranks.extend(
                (int(offset) + index, token) for index, token in enumerate(tokens)
            )
        data = "".join(f"{token} {rank}\n" for rank, token in sorted(ranks)).encode()
    if hashlib.sha256(data).hexdigest() != EXPECTED_SHA256:
        raise RuntimeError("Tokenizer checksum mismatch")
    cache.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(f".tmp-{os.getpid()}")
    temporary.write_bytes(data)
    temporary.replace(destination)
    print("Tokenizer cache populated and checksum verified")


if __name__ == "__main__":
    main()
