#!/usr/bin/env python3
"""Hook PostToolUse : formate et corrige un fichier Python après chaque édition.

Entrée : charge utile JSON de Claude Code sur stdin.
Sortie :
- 0 si le fichier est propre ou n'est pas un fichier Python ;
- 2 si Ruff signale des erreurs non corrigeables automatiquement, afin que
  Claude Code transmette le détail à Claude pour correction.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_ruff(project_dir: Path) -> str | None:
    """Renvoie le chemin de Ruff : celui du venv du projet, sinon celui du PATH."""
    local = project_dir / ".venv" / "bin" / "ruff"
    if local.exists():
        return str(local)
    return shutil.which("ruff")


def main() -> int:
    # Une charge utile illisible ne doit pas bloquer l'édition.
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0

    file_path = payload.get("tool_input", {}).get("file_path")
    if not isinstance(file_path, str) or not file_path.endswith(".py"):
        return 0

    project_dir = Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")).resolve()
    target = Path(file_path).resolve()
    # Ne touche jamais un fichier situé hors du projet.
    if project_dir not in target.parents or not target.is_file():
        return 0

    ruff = find_ruff(project_dir)
    if ruff is None:
        print(
            "Ruff introuvable : formatage ignoré (installez les dépendances de dev).",
            file=sys.stderr,
        )
        return 0

    # Ordre : d'abord les corrections de lint (qui peuvent supprimer des lignes),
    # puis le formatage, pour que le résultat final soit bien formaté.
    lint = subprocess.run(
        [ruff, "check", "--fix", "--quiet", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    subprocess.run([ruff, "format", "--quiet", str(target)], check=False)
    if lint.returncode != 0:
        message = lint.stdout.strip() or lint.stderr.strip()
        print(f"Ruff a relevé des erreurs dans {target.name} :\n{message}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
