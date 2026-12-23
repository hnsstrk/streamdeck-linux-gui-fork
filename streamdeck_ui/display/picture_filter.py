from fractions import Fraction
from io import BytesIO
from typing import Callable, Optional, Tuple

from PIL import Image

from streamdeck_ui.display.filter import Filter


class PictureFilter(Filter):
    """Shows a finished picture that covers the whole button"""

    def __init__(self, data: bytes):
        super(PictureFilter, self).__init__()
        with Image.open(BytesIO(data)) as picture:
            self.picture = picture.convert("RGB")
        self.hashcode = hash((self.__class__, data))

    def initialize(self, size: Tuple[int, int]):
        if self.picture.size != size:
            self.picture = self.picture.resize(size, Image.Resampling.LANCZOS)

    def transform(
        self,
        get_input: Callable[[], Image.Image],
        get_output: Callable[[int], Optional[Image.Image]],
        input_changed: bool,
        time: Fraction,
    ) -> Tuple[Optional[Image.Image], int]:
        return (self.picture if input_changed else None), self.hashcode
