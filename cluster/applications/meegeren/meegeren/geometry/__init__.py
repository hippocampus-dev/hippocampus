import abc

import numpy
import PIL.Image


class Geometry(abc.ABC):
    @abc.abstractmethod
    def estimate(
        self, image: PIL.Image.Image
    ) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
        # The (height, width, 3) point in meters each pixel shows, in camera coordinates with x right, y down and z forward
        # The (height, width) pixels whose point is estimated
        # The 3x3 intrinsics in pixels, with the top-left corner of image at (0, 0)
        raise NotImplementedError
