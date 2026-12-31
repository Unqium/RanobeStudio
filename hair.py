"""Wind in the back locks, in the coordinates of the supplied painting."""

from math import sin

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QPainter, QPainterPath, QPixmap


def lock(frame, origin, scale, points, softness):
    # Feather only the seam, keeping the brushstrokes at native resolution.
    # This runs once per layout, never in the animation loop.
    path = QPainterPath(QPointF(*points[0]))
    for segment in points[1:]:
        path.cubicTo(*segment)
    path.closeSubpath()
    bounds = path.boundingRect().adjusted(
        -softness * 2, -softness * 2, softness * 2, softness * 2
    )
    dpr = frame.devicePixelRatioF()
    physical = QRectF(
        (origin + bounds.topLeft() * scale) * dpr, bounds.size() * (scale * dpr)
    ).toAlignedRect()
    physical = physical.intersected(frame.rect())
    if physical.isEmpty():
        return None
    start = QPointF(physical.topLeft()) / dpr
    brush = QPixmap(
        max(2, round(physical.width() / (softness * scale * dpr))),
        max(2, round(physical.height() / (softness * scale * dpr))),
    )
    brush.fill(Qt.GlobalColor.transparent)
    p = QPainter(brush)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(
        brush.width() * dpr / physical.width(), brush.height() * dpr / physical.height()
    )
    p.translate(origin - start)
    p.scale(scale, scale)
    p.fillPath(path, Qt.GlobalColor.white)
    p.end()

    patch = QPixmap(physical.size())
    patch.fill(Qt.GlobalColor.transparent)
    p = QPainter(patch)
    p.drawPixmap(patch.rect(), frame, physical)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    p.drawPixmap(patch.rect(), brush)
    p.end()
    patch.setDevicePixelRatio(dpr)
    return patch, start


class BackHair:
    def __init__(self, frame, origin, scale):
        # The top of the hair stays pinned behind the ear. The masks follow
        # the painted contours and stop short of the cheek, fingers and cuff.
        self.root = origin + QPointF(683, 391) * scale
        self.bend = origin + QPointF(817, 656) * scale
        self.wisp = origin + QPointF(655, 347) * scale
        self.area = QRectF(
            origin + QPointF(553, 302) * scale, origin + QPointF(974, 992) * scale
        ).toAlignedRect()
        self.cascade = lock(
            frame,
            origin,
            scale,
            [
                (633, 379),
                (663, 365, 696, 375, 708, 412),
                (736, 482, 782, 482, 831, 544),
                (875, 594, 909, 623, 917, 675),
                (924, 777, 878, 847, 808, 865),
                (778, 892, 745, 930, 685, 937),
                (650, 892, 681, 864, 701, 820),
                (741, 687, 614, 617, 599, 484),
                (597, 441, 606, 400, 633, 379),
            ],
            15,
        )
        self.ends = lock(
            frame,
            origin,
            scale,
            [
                (728, 639),
                (760, 611, 821, 642, 845, 686),
                (886, 763, 821, 887, 750, 920),
                (719, 943, 651, 950, 647, 896),
                (725, 831, 741, 753, 728, 639),
            ],
            13,
        )
        self.rim = lock(
            frame,
            origin,
            scale,
            [
                (769, 530),
                (822, 536, 883, 597, 905, 644),
                (945, 746, 872, 836, 813, 842),
                (868, 722, 822, 636, 769, 530),
            ],
            10,
        )
        self.loose = lock(
            frame,
            origin,
            scale,
            [
                (660, 328),
                (654, 367, 624, 393, 612, 433),
                (611, 446, 594, 447, 581, 437),
                (577, 406, 610, 368, 660, 328),
            ],
            6,
        )

    def paint(self, p, t):
        def draw(layer, pivot, angle):
            if layer is not None:
                patch, point = layer
                p.save()
                p.translate(pivot)
                p.rotate(angle)
                p.drawPixmap(point - pivot, patch)
                p.restore()

        wind = 1.19 * t
        # The heavy locks follow the fringe. The tips inherit that swing
        # and bend independently a little later, without detaching at the root.
        sway = 0.82 * sin(wind - 0.53) + 0.17 * sin(2.16 * t - 0.91)
        p.save()
        p.translate(self.root)
        p.rotate(sway)
        p.translate(-self.root)
        if self.cascade is not None:
            p.drawPixmap(self.cascade[1], self.cascade[0])
        draw(
            self.ends, self.bend, 1.18 * sin(wind - 1.42) + 0.36 * sin(2.04 * t - 1.74)
        )
        draw(
            self.rim, self.bend, -0.55 * sin(wind - 0.17) + 0.36 * sin(2.16 * t - 1.28)
        )
        p.restore()
        draw(
            self.loose, self.wisp, 1.68 * sin(wind - 0.31) + 0.53 * sin(2.42 * t - 0.63)
        )
