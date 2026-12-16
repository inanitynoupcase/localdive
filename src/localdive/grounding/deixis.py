from typing import Any

POINT = {
    "properties": {
        "x": {
            "description": "X coordinate as integer in [0, 1000]",
            "maximum": 1000,
            "minimum": 0,
            "title": "X",
            "type": "integer",
        },
        "y": {
            "description": "Y coordinate as integer in [0, 1000]",
            "maximum": 1000,
            "minimum": 0,
            "title": "Y",
            "type": "integer",
        },
    },
    "required": ["x", "y"],
    "title": "VisualLocalizerOutput",
    "type": "object",
}
BOX = {
    "properties": {
        "box": {
            "description": "Bounding box [x1, y1, x2, y2] as integers in [0, 1000]",
            "items": {"maximum": 1000, "minimum": 0, "type": "integer"},
            "maxItems": 4,
            "minItems": 4,
            "title": "Box",
            "type": "array",
        }
    },
    "required": ["box"],
    "title": "VisualBoxOutput",
    "type": "object",
}
DRAG = {
    "properties": {"start": {**POINT, "title": "Start"}, "end": {**POINT, "title": "End"}},
    "required": ["start", "end"],
    "title": "VisualDragOutput",
    "type": "object",
}
NOT_FOUND = {
    "properties": {"not_found": {"const": True, "title": "Not Found", "type": "boolean"}},
    "required": ["not_found"],
    "title": "NotFound",
    "type": "object",
}
SCHEMAS = {"click": POINT, "box": BOX, "drag": DRAG}
LEADS = {
    "click": "output a click position.",
    "box": "output its bounding box.",
    "drag": "output the drag start and end positions.",
}


def schema_for(task: str, refusal: bool = True) -> dict[str, Any]:
    return {"anyOf": [SCHEMAS[task], NOT_FOUND]} if refusal else SCHEMAS[task]


def build_deixis_prompt(target: str, task: str = "click", refusal: bool = True) -> str:
    line = (
        ' * If the target is not visible on the screen, output {"not_found": true} instead.\n'
        if refusal
        else ""
    )
    return (
        "Localize an element on the GUI image according to the provided target and "
        + LEADS[task]
        + "\n"
        f" * You must output a valid JSON following the format: {schema_for(task, refusal)}\n"
        f"{line}"
        f" Your target is:\n{target}"
    )

