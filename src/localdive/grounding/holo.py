from localdive.grounding.deixis import build_deixis_prompt


def build_holo_prompt(target: str, task: str = "click") -> str:
    return build_deixis_prompt(target, task=task, refusal=False)
