"""Load the team settings: who may sign in, and company naming."""
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent


def load():
    path = pathlib.Path(os.environ.get("OFFICE_TEAM", str(ROOT / "team.json")))
    if not path.exists():
        path = ROOT / "team.example.json"
    try:
        team = json.loads(path.read_text(encoding="utf-8"))
        for key in ("company", "id_prefix", "folder_root", "designer"):
            if not isinstance(team[key], str) or not team[key].strip():
                raise ValueError(key + " is empty")
        team["designer"] = team["designer"].strip().lower()
        for key in ("reviewers", "overview"):
            team[key] = [e.strip().lower() for e in team[key]]
        if not team["reviewers"]:
            raise ValueError("add at least one reviewer")
        everyone = [team["designer"]] + team["reviewers"] + team["overview"]
        if len(set(everyone)) != len(everyone):
            raise ValueError("the same email is listed twice")
        if not team["id_prefix"].isalnum() or not team["id_prefix"].isupper():
            raise ValueError("id_prefix must be capital letters")
        team["products"] = dict(team["products"])
        team["collections"] = list(team["collections"])
        team.setdefault("folder_labels", {})
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise SystemExit(f"Please fix {path.name}: {error}")
    return team
