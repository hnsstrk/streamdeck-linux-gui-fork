from fractions import Fraction
from typing import Callable, Optional, Tuple

from PIL import Image, ImageDraw

from streamdeck_ui.display.filter import Filter

OUTLINE = "#0b1020"
SCALE = 4
"Drawn larger and scaled down, for smooth edges"


class MarkFilter(Filter):
    """Draws a colored bar at the left edge, between the upper corner and the text"""

    image: Optional[Image.Image]

    def __init__(self, color: str):
        super(MarkFilter, self).__init__()
        self.color = color
        self.image = None
        self.hashcode = hash((self.__class__, color))

    def initialize(self, size: Tuple[int, int]):
        width, height = (side * SCALE for side in size)
        image = Image.new("RGBA", (width, height))
        box = (width * 0.015, height * 0.365, width * 0.095, height * 0.76)
        ImageDraw.Draw(image).rounded_rectangle(
            box, width * 0.04, fill=self.color, outline=OUTLINE, width=round(width * 0.016)
        )
        self.image = image.resize(size, Image.Resampling.LANCZOS)

    def transform(
        self,
        get_input: Callable[[], Image.Image],
        get_output: Callable[[int], Optional[Image.Image]],
        input_changed: bool,
        time: Fraction,
    ) -> Tuple[Optional[Image.Image], int]:
        if not input_changed or self.image is None:
            return None, self.hashcode
        image = get_output(self.hashcode)
        if image is None:
            image = get_input()
            image.paste(self.image, self.image)
        return image, self.hashcode
