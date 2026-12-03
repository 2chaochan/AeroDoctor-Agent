"""Declarative Skill/profile registration; no diagnosis conclusions in routing code."""
import json


def load_scenarios(root):
    profiles={}
    for path in sorted((root/"config").glob("*.json")):
        profile=json.loads(path.read_text(encoding="utf-8"))
        if not {"scenario_id","skill_id","metric","channels"}<=profile.keys():continue
        name=profile["scenario_id"]
        if name in profiles:raise ValueError("Duplicate scenario: "+name)
        if not (root/"skills"/profile["skill_id"]/"SKILL.md").is_file():
            raise ValueError("Missing Skill: "+profile["skill_id"])
        profiles[name]=profile
    return profiles
