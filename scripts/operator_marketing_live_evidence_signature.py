#!/usr/bin/env python3
"""Ed25519 helpers for marketing live target evidence.

The module intentionally imports ``cryptography`` only inside signing and
verification functions. Dry-run/operator checks can still run with the system
Python; signature-required live proof must run in the Hermes runtime venv.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

try:
    import operator_marketing_path_safety as path_safety
except ModuleNotFoundError:  # imported as scripts.operator_marketing_live_evidence_signature in tests
    from scripts import operator_marketing_path_safety as path_safety  # type: ignore


PROJECT_HOME = Path(__file__).resolve().parents[1]
SIGNATURE_FIELD = "evidence_signature"
SCHEMA_VERSION = 1
ALGORITHM = "Ed25519"
CANONICALIZATION = "json-sort-keys-separators-v1"
DOMAIN = b"hermes-marketing-live-evidence-v1\n"
DEDICATED_PRIVATE_KEY_RELATIVE = Path("secrets/hermes/marketing-live-evidence-ed25519-signing-key.pem")
DEDICATED_PUBLIC_KEY_RELATIVE = Path("config/hermes/marketing-live-evidence-ed25519-public.pem")
PROTECTED_PATH_RE = re.compile(
    r"(^|/)(?:\.env|auth\.json|secrets?|token|tokens|private[-_]?key|attachments/raw|customer-data/raw)(?:/|$)",
    re.IGNORECASE,
)
ALLOWED_PRIVATE_KEY_NAMES = {
    "marketing-live-evidence-signing-key.pem",
    "marketing-live-evidence-ed25519-signing-key.pem",
}
ALLOWED_PUBLIC_KEY_NAMES = {
    "marketing-live-evidence-public.pem",
    "marketing-live-evidence-ed25519-public.pem",
}


class EvidenceSignatureError(RuntimeError):
    """Raised when evidence signing or verification cannot be completed."""


def _crypto() -> tuple[Any, Any, Any]:
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519
        from cryptography.exceptions import InvalidSignature
    except ModuleNotFoundError as exc:
        raise EvidenceSignatureError(
            "cryptography is required for signed live evidence; run this command with "
            "runtime/hermes/hermes-agent/.venv/bin/python or install cryptography"
        ) from exc
    return serialization, ed25519, InvalidSignature


def _protected_path(path: Path) -> bool:
    return bool(PROTECTED_PATH_RE.search(path.expanduser().as_posix()))


def _path_suffix(path: Path, *suffix: str) -> bool:
    parts = path.expanduser().parts
    return len(parts) >= len(suffix) and parts[-len(suffix) :] == suffix


def _symlink_component(path: Path) -> Path | None:
    return path_safety.symlink_component(path)


def _symlink_path_error(path: Path, label: str) -> str | None:
    symlink = _symlink_component(path)
    if symlink is None:
        return None
    if symlink == path.expanduser():
        return f"refusing symlink evidence {label} path: {path}"
    return f"refusing symlink evidence {label} path: {path} (symlink component: {symlink})"


def evidence_key_path_errors(
    *,
    private_key_path: Path | None = None,
    public_key_path: Path | None = None,
    require_dedicated_paths: bool = False,
    project_home: Path = PROJECT_HOME,
) -> list[str]:
    errors: list[str] = []
    private_key = private_key_path.expanduser() if private_key_path else None
    public_key = public_key_path.expanduser() if public_key_path else None
    project_home = project_home.expanduser()
    expected_private = (project_home / DEDICATED_PRIVATE_KEY_RELATIVE).resolve(strict=False)
    expected_public = (project_home / DEDICATED_PUBLIC_KEY_RELATIVE).resolve(strict=False)
    if private_key is not None:
        symlink_error = _symlink_path_error(private_key, "signing key")
        if symlink_error:
            errors.append(symlink_error)
        if require_dedicated_paths and private_key.resolve(strict=False) != expected_private:
            errors.append(f"evidence signing key path must be the dedicated path: {expected_private}")
        if private_key.name not in ALLOWED_PRIVATE_KEY_NAMES:
            errors.append(
                "evidence signing key path must use a dedicated marketing-live-evidence signing-key filename"
            )
        if _protected_path(private_key) and not (
            private_key.name in ALLOWED_PRIVATE_KEY_NAMES
            and _path_suffix(private_key, "secrets", "hermes", private_key.name)
        ):
            errors.append(f"refusing protected evidence signing key path: {private_key}")
    if public_key is not None:
        symlink_error = _symlink_path_error(public_key, "public key")
        if symlink_error:
            errors.append(symlink_error)
        if require_dedicated_paths and public_key.resolve(strict=False) != expected_public:
            errors.append(f"evidence public key path must be the dedicated path: {expected_public}")
        if public_key.name not in ALLOWED_PUBLIC_KEY_NAMES:
            errors.append("evidence public key path must use a dedicated marketing-live-evidence public-key filename")
        if _protected_path(public_key) and not (
            public_key.name in ALLOWED_PUBLIC_KEY_NAMES
            and _path_suffix(public_key, "config", "hermes", public_key.name)
        ):
            errors.append(f"refusing protected evidence public key path: {public_key}")
    if private_key is not None and public_key is not None and private_key == public_key:
        errors.append("evidence signing key and public key paths must be different")
    return errors


def canonical_unsigned_payload(payload: dict[str, Any]) -> bytes:
    unsigned = dict(payload)
    unsigned.pop(SIGNATURE_FIELD, None)
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def signed_payload_bytes(payload: dict[str, Any]) -> bytes:
    return DOMAIN + canonical_unsigned_payload(payload)


def payload_sha256(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_unsigned_payload(payload)).hexdigest()


def _load_private_key(path: Path) -> Any:
    serialization, ed25519, _invalid = _crypto()
    path_errors = evidence_key_path_errors(private_key_path=path)
    if path_errors:
        raise EvidenceSignatureError("; ".join(path_errors))
    try:
        key = serialization.load_pem_private_key(path.expanduser().read_bytes(), password=None)
    except OSError as exc:
        raise EvidenceSignatureError(f"cannot read evidence signing key: {path.expanduser()}") from exc
    except Exception as exc:
        raise EvidenceSignatureError("evidence signing key is not a readable unencrypted PEM private key") from exc
    if not isinstance(key, ed25519.Ed25519PrivateKey):
        raise EvidenceSignatureError("evidence signing key must be an Ed25519 private key")
    return key


def _load_public_key(path: Path) -> Any:
    serialization, ed25519, _invalid = _crypto()
    path_errors = evidence_key_path_errors(public_key_path=path)
    if path_errors:
        raise EvidenceSignatureError("; ".join(path_errors))
    try:
        key = serialization.load_pem_public_key(path.expanduser().read_bytes())
    except OSError as exc:
        raise EvidenceSignatureError(f"cannot read evidence public key: {path.expanduser()}") from exc
    except Exception as exc:
        raise EvidenceSignatureError("evidence public key is not a readable PEM public key") from exc
    if not isinstance(key, ed25519.Ed25519PublicKey):
        raise EvidenceSignatureError("evidence public key must be an Ed25519 public key")
    return key


def _public_key_raw(public_key: Any) -> bytes:
    serialization, _ed25519, _invalid = _crypto()
    return public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def public_key_sha256(public_key: Any) -> str:
    return hashlib.sha256(_public_key_raw(public_key)).hexdigest()


def public_key_sha256_from_file(path: Path) -> str:
    return public_key_sha256(_load_public_key(path))


def public_key_pem_from_private_key(path: Path) -> bytes:
    serialization, _ed25519, _invalid = _crypto()
    public_key = _load_private_key(path).public_key()
    return public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )


def ensure_public_key_for_private(private_key_path: Path, public_key_path: Path) -> dict[str, str]:
    private_key_path = private_key_path.expanduser()
    public_key_path = public_key_path.expanduser()
    path_errors = evidence_key_path_errors(
        private_key_path=private_key_path,
        public_key_path=public_key_path,
    )
    if path_errors:
        raise EvidenceSignatureError("; ".join(path_errors))
    private_key = _load_private_key(private_key_path)
    public_key = private_key.public_key()
    expected_fingerprint = public_key_sha256(public_key)
    if public_key_path.exists():
        actual_fingerprint = public_key_sha256_from_file(public_key_path)
        if actual_fingerprint != expected_fingerprint:
            raise EvidenceSignatureError("evidence public key does not match evidence signing key")
    else:
        serialization, _ed25519, _invalid = _crypto()
        public_key_path.parent.mkdir(parents=True, exist_ok=True)
        public_key_path.write_bytes(
            public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        try:
            os.chmod(public_key_path, 0o644)
        except OSError:
            pass
    return {"public_key_sha256": expected_fingerprint, "public_key_path": str(public_key_path)}


def sign_evidence_payload(payload: dict[str, Any], private_key_path: Path, *, key_id: str | None = None) -> dict[str, Any]:
    private_key = _load_private_key(private_key_path)
    public_fingerprint = public_key_sha256(private_key.public_key())
    unsigned_hash = payload_sha256(payload)
    signature = private_key.sign(signed_payload_bytes(payload))
    signed = dict(payload)
    signed[SIGNATURE_FIELD] = {
        "schema_version": SCHEMA_VERSION,
        "algorithm": ALGORITHM,
        "canonicalization": CANONICALIZATION,
        "domain": DOMAIN.decode("ascii").strip(),
        "key_id": key_id or public_fingerprint,
        "public_key_sha256": public_fingerprint,
        "signed_payload_sha256": unsigned_hash,
        "signature_b64": base64.b64encode(signature).decode("ascii"),
    }
    return signed


def verify_evidence_payload(
    payload: dict[str, Any],
    public_key_path: Path,
    *,
    expected_key_id: str | None = None,
) -> list[str]:
    problems: list[str] = []
    signature = payload.get(SIGNATURE_FIELD)
    if not isinstance(signature, dict):
        return ["evidence_signature is missing or not an object"]
    if signature.get("schema_version") != SCHEMA_VERSION:
        problems.append("evidence_signature schema_version is not supported")
    if signature.get("algorithm") != ALGORITHM:
        problems.append("evidence_signature algorithm must be Ed25519")
    if signature.get("canonicalization") != CANONICALIZATION:
        problems.append("evidence_signature canonicalization is not supported")
    if signature.get("domain") != DOMAIN.decode("ascii").strip():
        problems.append("evidence_signature domain is not supported")
    key_id = str(signature.get("key_id") or "")
    if expected_key_id and key_id != expected_key_id:
        problems.append("evidence_signature key_id does not match trusted key id")
    public_hash = str(signature.get("public_key_sha256") or "")
    signed_hash = str(signature.get("signed_payload_sha256") or "")
    expected_hash = payload_sha256(payload)
    if signed_hash != expected_hash:
        problems.append("evidence_signature signed_payload_sha256 does not match payload")
    try:
        public_key = _load_public_key(public_key_path)
        expected_public_hash = public_key_sha256(public_key)
    except EvidenceSignatureError as exc:
        return problems + [str(exc)]
    if public_hash != expected_public_hash:
        problems.append("evidence_signature public_key_sha256 does not match trusted public key")
    if key_id and key_id not in {public_hash, expected_public_hash} and not expected_key_id:
        problems.append("evidence_signature key_id is not the trusted public key fingerprint")
    raw_signature = str(signature.get("signature_b64") or "")
    try:
        signature_bytes = base64.b64decode(raw_signature.encode("ascii"), validate=True)
    except Exception:
        problems.append("evidence_signature signature_b64 is not valid base64")
        signature_bytes = b""
    if not problems and signature_bytes:
        _serialization, _ed25519, invalid_signature = _crypto()
        try:
            public_key.verify(signature_bytes, signed_payload_bytes(payload))
        except invalid_signature:
            problems.append("evidence_signature signature does not verify")
    return problems


def generate_keypair(
    private_key_path: Path,
    public_key_path: Path,
    *,
    overwrite: bool = False,
    require_dedicated_paths: bool = False,
    project_home: Path = PROJECT_HOME,
) -> dict[str, str]:
    serialization, ed25519, _invalid = _crypto()
    private_key_path = private_key_path.expanduser()
    public_key_path = public_key_path.expanduser()
    path_errors = evidence_key_path_errors(
        private_key_path=private_key_path,
        public_key_path=public_key_path,
        require_dedicated_paths=require_dedicated_paths,
        project_home=project_home,
    )
    if path_errors:
        raise EvidenceSignatureError("; ".join(path_errors))
    if not overwrite and (private_key_path.exists() or public_key_path.exists()):
        raise EvidenceSignatureError("refusing to overwrite existing evidence signing keypair")
    private_key = ed25519.Ed25519PrivateKey.generate()
    private_key_path.parent.mkdir(parents=True, exist_ok=True)
    public_key_path.parent.mkdir(parents=True, exist_ok=True)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    fd = os.open(private_key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(private_pem)
    public_key_path.write_bytes(public_pem)
    try:
        os.chmod(public_key_path, 0o644)
    except OSError:
        pass
    return {
        "private_key_path": str(private_key_path),
        "public_key_path": str(public_key_path),
        "public_key_sha256": public_key_sha256(private_key.public_key()),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--create-keypair", action="store_true")
    parser.add_argument("--private-key", type=Path, required=True)
    parser.add_argument("--public-key", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if not args.create_keypair:
            raise EvidenceSignatureError("only --create-keypair is supported")
        payload = {
            "status": "PASS",
            "data": generate_keypair(
                args.private_key,
                args.public_key,
                overwrite=bool(args.overwrite),
                require_dedicated_paths=True,
                project_home=PROJECT_HOME,
            ),
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "raw_customer_files_read": False,
                "token_printed": False,
                "private_key_material_printed": False,
                "evidence_signing_key_file_written": True,
            },
        }
    except EvidenceSignatureError as exc:
        payload = {
            "status": "BLOCKED",
            "errors": [str(exc)],
            "secret_policy": {
                "auth_files_read": False,
                "env_files_read": False,
                "raw_customer_files_read": False,
                "token_printed": False,
                "private_key_material_printed": False,
                "evidence_signing_key_file_written": False,
            },
        }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"status={payload['status']}")
        for error in payload.get("errors", []):
            print(f"BLOCKED {error}")
        data = payload.get("data", {}) if isinstance(payload.get("data"), dict) else {}
        if data:
            print(f"public_key_sha256={data.get('public_key_sha256', '')}")
            print(f"private_key_path={data.get('private_key_path', '')}")
            print(f"public_key_path={data.get('public_key_path', '')}")
    return 0 if payload.get("status") == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
