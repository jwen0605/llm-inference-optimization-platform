"""Start a local LMCache MP server. Remote storage requires explicit opt-in."""
import argparse
import json
import os
from pathlib import Path
import re


def required(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing {name}")
    return value


def adapter():
    endpoint = required("CACHE_ENDPOINT")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+\.cache\.amazonaws\.com", endpoint):
        raise ValueError("Use the ElastiCache configuration hostname without port")
    prefix = required("CACHE_NAMESPACE")
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,100}", prefix):
        raise ValueError("Invalid cache namespace")
    return dict(type="valkey", transport="blob-tcp", cluster_mode=True,
                startup_nodes=endpoint + ":6379", tls_enable=True,
                key_prefix=prefix, max_capacity_gb=0, ttl_seconds=1800, num_workers=4)


def arguments(mode):
    args = ["server", "--host", "127.0.0.1", "--port", "5555",
            "--l1-size-gb", "4", "--no-l1-use-lazy", "--eviction-policy", "LRU",
            "--chunk-size", "256", "--hash-algorithm", "sha256_cbor",
            "--supported-transfer-mode", "auto", "--api-key-file", required("LMCACHE_API_KEY_FILE")]
    if mode == "shared":
        path = Path(required("CACHE_DIR"))
        if not path.is_absolute() or not path.is_dir() or not os.access(path, os.R_OK | os.W_OK | os.X_OK):
            raise ValueError("CACHE_DIR must be an existing writable absolute directory")
        args.extend(["--l2-adapter", json.dumps(dict(type="fs", base_path=str(path),
                                                     use_odirect=False, checksum="crc32"))])
    elif mode == "elasticache":
        args.extend(["--l2-adapter", json.dumps(adapter())])
    return args


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backend", choices=["local", "shared", "elasticache"], default="local")
    p.add_argument("--start", action="store_true", help="Without this flag, only check settings")
    args = p.parse_args()
    try:
        cmd = arguments(args.backend)
        if args.backend == "elasticache":
            user, secret, region = map(required, ("CACHE_USER", "CACHE_SECRET_ID", "AWS_REGION"))
    except ValueError as e:
        p.error(str(e))
    if not args.start:
        print(f"Configuration only | {args.backend} | no network calls or credential reads")
        return
    path = Path(required("LMCACHE_API_KEY_FILE"))
    if not path.is_file() or path.stat().st_mode & 0o077 or path.stat().st_size < 32:
        p.error("Provide a private API key file (mode 0600, at least 32 bytes)")
    if os.getenv("PYTHONHASHSEED") != "0":
        p.error("Start the process with PYTHONHASHSEED=0")
    from lmcache.cli.main import main as launch
    if args.backend == "elasticache":
        import boto3
        client = boto3.client("secretsmanager", region_name=region)
        password = client.get_secret_value(SecretId=secret)["SecretString"]
        if not password:
            p.error("Empty Valkey password")
        # LMCache Valkey adapter reads these in-process. Never put them in argv.
        os.environ["LMCACHE_VALKEY_USERNAME"] = user
        os.environ["LMCACHE_VALKEY_PASSWORD"] = password
    return launch(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
