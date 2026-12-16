from localdive.grounding.deixis import schema_for

SCHEMA = schema_for("click")


def build_generic_prompt(target: str) -> str:
    return (
        f"Find this element in the screenshot: {target}\n"
        "Answer with one JSON object and nothing else. "
        'Use {"x": <integer>, "y": <integer>} for the middle of the element, on a grid from 0 to '
        "1000 where x runs from the left edge to the right edge and y from the top to the bottom. "
        'Use {"not_found": true} when the element is not in the screenshot.'
    )
