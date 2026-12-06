"""Idempotent sample imports; readiness is checked before mutations."""

import hashlib
import json
from pathlib import Path
import os
import socket
import subprocess
import time
from urllib.request import Request, urlopen


def wait(check):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            check()
            return
        except (OSError, ValueError):
            time.sleep(1)
    raise RuntimeError("Dependency readiness timed out")


def request(url, body=None, method=None, content="application/json"):
    req = Request(url, data=body, method=method, headers={"Content-Type": content})
    with urlopen(req, timeout=10) as response:
        return json.load(response)


def redis_command(*parts):
    from urllib.parse import urlparse, unquote

    uri = urlparse(os.environ["REDIS_URI"])
    if uri.scheme != "redis":
        raise ValueError("Sample bootstrap requires a redis:// URI")
    with socket.create_connection(
        (uri.hostname, uri.port or 6379), timeout=3
    ) as connection:
        stream = connection.makefile("rb")

        def command(values):
            payload = [f"*{len(values)}\r\n".encode()]
            for value in values:
                raw = str(value).encode()
                payload.extend([f"${len(raw)}\r\n".encode(), raw, b"\r\n"])
            connection.sendall(b"".join(payload))
            line = stream.readline()
            if line.startswith(b"+"):
                return line[1:-2].decode()
            if line.startswith(b"$"):
                length = int(line[1:-2])
                if length == -1:
                    return None
                value = stream.read(length)
                if len(value) != length or stream.read(2) != b"\r\n":
                    raise ValueError("Incomplete Redis response")
                return value.decode()
            raise ValueError("Redis command failed")

        if uri.password:
            credentials = [unquote(uri.password)]
            if uri.username:
                credentials.insert(0, unquote(uri.username))
            command(["AUTH", *credentials])
        if uri.path.strip("/"):
            command(["SELECT", uri.path.strip("/")])
        return command(parts)


def redis_ready():
    if redis_command("PING") != "PONG":
        raise ValueError("Redis not ready")


def snapshot_fingerprint(directory, index, collection):
    digest = hashlib.sha256(b"sample-bootstrap-v1\0")
    for path in sorted(Path(directory).glob("*.jsonl")):
        if not path.name.startswith("._"):
            digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    digest.update(index.encode() + b"\0" + collection.encode())
    return digest.hexdigest()


def initialize():
    wait(redis_ready)
    es = os.environ.get("ES_URL", "http://es:9200")
    milvus = os.environ.get("MILVUS_URL", "http://milvus:19530")
    wait(lambda: request(es + "/_cluster/health?wait_for_status=yellow&timeout=2s"))

    def milvus_ready():
        result = request(milvus + "/v2/vectordb/collections/list", b"{}")
        if result.get("code") != 0:
            raise ValueError("Milvus not ready")

    wait(milvus_ready)

    index = os.environ.get("ES_TAG_INDEX", "ml1m-movie-tags-v1")
    collection = os.environ.get("MILVUS_COLLECTION", "ml1m_movie_content_v1")
    fingerprint = snapshot_fingerprint("/data", index, collection)
    marker_key = "rs:bootstrap:sample:v1"
    if redis_command("GET", marker_key) == fingerprint:
        try:
            expected = sum(
                bool(line.strip())
                for line in Path("/data/movie_stats.jsonl").read_text().splitlines()
            )
            es_present = request(es + "/" + index + "/_count")["count"] == expected
            vectors = request(
                milvus + "/v2/vectordb/collections/has",
                json.dumps({"collectionName": collection}).encode(),
            )
            if (
                es_present
                and vectors.get("code") == 0
                and vectors.get("data", {}).get("has")
            ):
                print("Sample data already initialized; imports skipped")
                return
        except (OSError, ValueError, KeyError):
            pass

    subprocess.run(
        [
            "java",
            "-cp",
            "/app/feature.jar",
            "org.recsyscraft.feature.tools.LoadSampleData",
            "/data",
        ],
        check=True,
    )
    for tool, key in [("LoadPopularity", "popularity"), ("LoadSnippets", "snippets")]:
        subprocess.run(
            [
                "java",
                "-cp",
                "/app/feeder.jar",
                "org.recsyscraft.feeder.redis." + tool,
                "/data",
                os.environ["REDIS_URI"],
                "rs:ml1m:v1:" + key,
            ],
            check=True,
        )
    index = os.environ.get("ES_TAG_INDEX", "ml1m-movie-tags-v1")
    try:
        request(es + "/" + index)
    except Exception as error:
        from urllib.error import HTTPError

        if not isinstance(error, HTTPError) or error.code != 404:
            raise
        with open("/app/es/ml1m-movie-tags-v1.json", "rb") as schema:
            request(es + "/" + index, schema.read(), "PUT")
    bulk = subprocess.check_output(
        ["python3", "/app/es/build_bulk.py", "/data/movie_stats.jsonl", index]
    )
    result = request(
        es + "/_bulk?refresh=wait_for", bulk, "POST", "application/x-ndjson"
    )
    if result.get("errors"):
        raise RuntimeError("ES bulk import failed")
    subprocess.run(
        [
            "python3",
            "/app/milvus/load_movie_vectors.py",
            "/data/movie_stats.jsonl",
            "--url",
            milvus,
        ],
        check=True,
    )
    redis_command("SET", marker_key, fingerprint)
    print("Sample imports completed")


if __name__ == "__main__":
    initialize()
