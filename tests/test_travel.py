"""The healing trip, on the views recorded along its route on 2026-12-15."""

from dataclasses import replace
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from conftest import blank_capture
from screenbridge.ocr import Line
from screenbridge.targets.miscrits import travel as T
from screenbridge.targets.miscrits.agent import Agent, Config
from screenbridge.targets.miscrits.state import State

HUD = [Line("Questboard", 8, 402, 84, 16), Line("Get Miscrits", 928, 772, 84, 17), Line("Clans", 34, 506, 38, 12)]


def frame(view: np.ndarray) -> bytes:
    """A whole screen with this view in it."""
    im = Image.new("L", T.VIEW)
    im.paste(Image.fromarray(view.astype(np.uint8)).resize((T.BOX[2] - T.BOX[0], T.BOX[3] - T.BOX[1])), T.BOX[:2])
    buf = BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


class World:
    """The route: a click walks to the known position nearest to it, or through a door."""

    def __init__(self, node: int):
        self.atlas = T.Atlas()
        self.node, self.dialog, self.virtue, self.places = node, None, 100, []

    def screenshot(self):
        here = self.atlas.nodes[self.node]
        if not self.places or self.places[-1] != here.place:
            self.places.append(here.place)
        return replace(blank_capture(*T.VIEW), png=frame(here.view))

    def read(self, png):
        if self.dialog is None:
            return HUD
        text = [Line("Miscrit Healer", 868, 206, 136, 20)]
        if self.dialog == "offer":
            text += [Line("your Miscrit team for 10 Virtue.", 848, 296, 242, 16), Line("Heal My Miscrits", 856, 330, 120, 14)]
        return [*HUD, *text, Line("Leave", 856, 376, 46, 14)]

    def click(self, x, y, button="left", count=1):
        if self.dialog:
            if y < 350:
                self.virtue -= 10
                self.dialog = "done"
            else:
                self.dialog = None
            return
        here = self.atlas.nodes[self.node]
        at = (here.x + x - T.FEET[0], here.y + y - T.FEET[1])
        for (place, name), door in T.DOORS.items():
            if place == here.place and np.hypot(at[0] - door.at[0], at[1] - door.at[1]) < 25:
                if name == "the healer":
                    self.dialog = "offer"
                else:
                    self.node = {"to the kingdom": 4 if place == T.FOREST else 7, "to the chapel": 8, "to the forest": 0}[name]
                return
        self.node = self.atlas.nearest(here.place, *at)

    def move(self, x, y):
        pass

    def key(self, keys, interval_ms=80):
        pass


def traveller(world, **config):
    return Agent(
        world, Config(model="none", scan=False, claim=False, heal_at=50, **config), read=world.read,
        sleep=lambda s: None, clock=lambda: 100.0, say=lambda s: None, state=State(), atlas=T.Atlas(),
    )  # fmt: skip


def test_a_hurt_team_goes_to_the_healer_and_comes_back():
    world = World(node=3)
    agent = traveller(world, max_steps=40)
    agent._note_hp({"mine": "Afterburn", "my_hp": (90, 194)})
    assert agent.mem.hurt
    agent.run()
    assert world.places == [T.FOREST, T.KINGDOM, T.TEMPLE, T.KINGDOM, T.FOREST]
    assert world.virtue == 90 and agent.mem.heals == 1
    assert world.node == 3 and not agent.mem.trip and not agent.mem.hurt


def test_a_healthy_team_stays_and_a_fainted_fighter_counts_as_hurt():
    agent = traveller(World(node=3), max_steps=2)
    agent._note_hp({"mine": "Afterburn", "my_hp": (120, 194)})
    agent.run()
    assert not agent.mem.hurt and not agent.mem.trip
    agent._note_hp({"mine": "Wriggledon", "my_hp": (158, 158)})
    assert agent.mem.hurt


def test_a_changed_price_stops_the_run():
    world = World(node=8)
    world.dialog = "offer"
    agent = traveller(world, max_steps=3)
    agent.mem.hurt, agent.mem.trip = True, "to heal"
    agent.read = lambda png: [Line(ln.text.replace("10 Virtue", "5 Platinum"), ln.x, ln.y, ln.w, ln.h) for ln in world.read(png)]
    assert "price" in agent.run()["stopped"]
    assert world.virtue == 100


def test_a_shifted_view_is_measured_and_a_strange_one_is_not_placed():
    atlas = T.Atlas()
    where = atlas.locate(frame(atlas.nodes[2].view))
    assert (where.place, where.x, where.y) == (T.FOREST, 384, -8)
    noise = np.random.default_rng(0).integers(0, 255, (T.SIZE[1], T.SIZE[0]))
    assert atlas.locate(frame(noise)) is None


@pytest.mark.parametrize("place", [T.FOREST, T.KINGDOM, T.TEMPLE])
def test_every_known_position_of_a_place_is_joined(place):
    atlas = T.Atlas()
    nodes = [i for i, n in enumerate(atlas.nodes) if n.place == place]
    assert all(atlas.path(nodes[0], i) for i in nodes)
