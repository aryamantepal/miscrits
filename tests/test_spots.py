from io import BytesIO

from PIL import Image, ImageDraw

from screenbridge.targets.miscrits import spots


def test_objects_finds_rocks_flowers_and_glows_but_not_paths_or_buttons():
    im = Image.new("RGB", (1356, 848), (70, 165, 85))  # grass
    draw = ImageDraw.Draw(im)
    for box, colour in (
        ((300, 300, 360, 340), (150, 155, 160)),  # rock
        ((900, 500, 930, 530), (230, 130, 170)),  # flower
        ((1100, 360, 1140, 400), (140, 240, 190)),  # blighted glow
        ((400, 600, 1000, 640), (200, 155, 110)),  # path: too long
        ((930, 10, 1000, 40), (200, 200, 210)),  # currency buttons
    ):
        draw.rectangle(box, fill=colour)
    out = BytesIO()
    im.save(out, "PNG")
    found = spots.objects(out.getvalue(), (691, 381))
    assert sorted((round(x / 50), round(y / 50)) for x, y in found) == [(7, 6), (18, 10), (22, 8)]
