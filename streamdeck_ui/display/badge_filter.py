from fractions import Fraction
from typing import Callable, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from streamdeck_ui.config import DEFAULT_FONT_FALLBACK_PATH
from streamdeck_ui.display.filter import Filter

BACKGROUND = "#ffd23f"
FOREGROUND = "#101010"


class BadgeFilter(Filter):
    """Draws a short text on a small label in the upper right corner"""

    image: Optional[Image.Image]

    def __init__(self, text: str):
        super(BadgeFilter, self).__init__()
        self.text = text
        self.image = None
        self.hashcode = hash((self.__class__, text))

    def initialize(self, size: Tuple[int, int]):
        width, height = size
        self.image = Image.new("RGBA", size)
        draw = ImageDraw.Draw(self.image)
        font_size = height // 4
        while True:
            font = ImageFont.truetype(DEFAULT_FONT_FALLBACK_PATH, font_size)
            left, top, right, bottom = draw.textbbox((0, 0), self.text, font=font, anchor="lt")
            padding = max(font_size // 3, 2)
            label_height = font_size + padding
            label_width = max(right - left + 2 * padding, label_height)
            if label_width <= width or font_size <= 8:
                break
            font_size -= 1
        box = (width - label_width, 0, width - 1, label_height)
        draw.rounded_rectangle(box, label_height // 2, fill=BACKGROUND, outline=FOREGROUND, width=2)
        draw.text((width - label_width / 2, label_height / 2), self.text, font=font, fill=FOREGROUND, anchor="mm")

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
