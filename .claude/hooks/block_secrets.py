#!/usr/bin/env python3
"""Hook PreToolUse : bloque l'écriture de secrets ou de fichiers sensibles.

Entrée : charge utile JSON de Claude Code sur stdin.
Sortie :
- 0 si l'écriture est autorisée ;
- 2 si elle est refusée : le motif est transmis à Claude sur stderr.

Ce hook est un filet de sécurité, pas une garantie : la revue humaine reste
obligatoire avant tout commit.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import PurePath
from typing import Any

# Noms de fichiers interdits en écriture (le modèle .env.example reste autorisé).
FORBIDDEN_NAMES = re.compile(
    r"^(\.env(\..+)?|.*\.(pem|key|p12|pfx)|id_(rsa|ed25519|ecdsa)|credentials\.json)$"
)
ALLOWED_NAMES = {".env.example"}

# Motifs de secrets courants.
SECRET_PATTERNS: dict[str, re.Pattern[str]] = {
    "clé API Anthropic": re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"),
    "clé AWS": re.compile(r"AKIA[0-9A-Z]{16}"),
    "jeton GitHub": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),
    "clé privée": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    "mot de passe ou clé en clair": re.compile(
        r"(?i)(api[_-]?key|secret|password|mot_de_passe)\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"
    ),
}


def collect_written_text(tool_input: dict[str, Any]) -> str:
    """Rassemble le texte que l'outil s'apprête à écrire."""
    chunks: list[str] = []
    for key in ("content", "new_string"):
        value = tool_input.get(key)
        if isinstance(value, str):
            chunks.append(value)
    for edit in tool_input.get("edits", []) or []:
        if isinstance(edit, dict) and isinstance(edit.get("new_string"), str):
            chunks.append(edit["new_string"])
    return "\n".join(chunks)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0

    tool_input = payload.get("tool_input", {})
    file_path = tool_input.get("file_path", "")
    name = PurePath(file_path).name

    if name not in ALLOWED_NAMES and FORBIDDEN_NAMES.match(name):
        print(
            f"Écriture refusée : « {name} » peut contenir des secrets. "
            "Utilisez un fichier .env.example sans valeurs réelles.",
            file=sys.stderr,
        )
        return 2

    text = collect_written_text(tool_input)
    for label, pattern in SECRET_PATTERNS.items():
        if pattern.search(text):
            print(
                f"Écriture refusée : détection d'un motif de {label}. "
                "Retirez la valeur et lisez-la depuis une variable d'environnement.",
                file=sys.stderr,
            )
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
