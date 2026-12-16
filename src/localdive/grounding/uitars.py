import math

from localdive.grounding.answer import no_position, place, read_answer
from localdive.interfaces import Point, Shot

IMAGE_FACTOR = 28
MIN_PIXELS = 100 * 28 * 28
MAX_PIXELS = 16384 * 28 * 28
MAX_RATIO = 200


def build_uitars_prompt(target: str) -> str:
    return (
        "You are a GUI agent. You are given a task and your action history, with screenshots. "
        "You need to perform the next action to complete the task. \n\n"
        "## Output Format\n\nAction: ...\n\n\n"
        "## Action Space\nclick(point='<point>x1 y1</point>'')\n\n"
        f"## User Instruction\n{target}"
    )


def _round_by_factor(number: int, factor: int) -> int:
    return round(number / factor) * factor


def _ceil_by_factor(number: int, factor: int) -> int:
    return math.ceil(number / factor) * factor


def _floor_by_factor(number: int, factor: int) -> int:
    return math.floor(number / factor) * factor


def smart_resize(height: int, width: int) -> tuple[int, int]:
    if max(height, width) / min(height, width) > MAX_RATIO:
        raise ValueError("Image aspect ratio exceeds the UI-TARS limit")
    resized_height = max(IMAGE_FACTOR, _round_by_factor(height, IMAGE_FACTOR))
    resized_width = max(IMAGE_FACTOR, _round_by_factor(width, IMAGE_FACTOR))
    if resized_height * resized_width > MAX_PIXELS:
        beta = math.sqrt((height * width) / MAX_PIXELS)
        resized_height = _floor_by_factor(height / beta, IMAGE_FACTOR)
        resized_width = _floor_by_factor(width / beta, IMAGE_FACTOR)
    elif resized_height * resized_width < MIN_PIXELS:
        beta = math.sqrt((height * width) / MIN_PIXELS)
        resized_height = _ceil_by_factor(height / beta, IMAGE_FACTOR)
        resized_width = _ceil_by_factor(width / beta, IMAGE_FACTOR)
    return resized_height, resized_width


def parse_uitars(text: str, shot: Shot, model_size: tuple[int, int]) -> Point:
    """UI-TARS answers in pixels of the image after its own resizing."""
    values = read_answer(text)
    height, width = smart_resize(model_size[1], model_size[0])
    shares = [value / (height if index % 2 else width) for index, value in enumerate(values or [])]
    if not shares or min(shares) < 0 or max(shares) > 1:
        return no_position(text, shot)
    return place(shares, shot)
