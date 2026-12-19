"""Roaming on a made-up mountain: a corridor that leads up and left, like the real trail."""

import numpy as np

from conftest import blank_capture
from screenbridge.ocr import Line
from screenbridge.targets.miscrits import roam as R
from screenbridge.targets.miscrits import travel as T
from screenbridge.targets.miscrits.agent import Agent, Config
from screenbridge.targets.miscrits.state import State

HUD = [Line("Questboard", 8, 402, 84, 16), Line("Get Miscrits", 928, 772, 84, 17), Line("Clans", 34, 506, 38, 12)]


class Mountain(T.Atlas):
    """Knows where the player is without looking; grows like the real atlas."""

    def __init__(self, floor):
        super().__init__(R.FOLDER)
        self.floor, self.at = floor, (0, 0)
        self.clicks = []

    def locate(self, png):
        i = self.nearest(R.MOUNTAIN, *self.at)
        n = self.nodes[i]
        if np.hypot(n.x - self.at[0], n.y - self.at[1]) > T.NODE_PX:
            self.nodes.append(T.Node(R.MOUNTAIN, *self.at, n.view))
            self._join(self.last.node, len(self.nodes) - 1)
            i = len(self.nodes) - 1
        self.last = T.Where(R.MOUNTAIN, *self.at, i)
        return self.last

    # the bridge
    def screenshot(self):
        return blank_capture(*T.VIEW)

    def click(self, x, y, button="left", count=1):
        self.clicks.append((x, y))
        dx, dy = x - T.FEET[0], y - T.FEET[1]
        for part in np.linspace(1, 0, 11):  # as far as the floor goes
            to = (round(self.at[0] + dx * part), round(self.at[1] + dy * part))
            if self.floor(*to):
                self.at = to
                return


def trail(x, y):
    return (-520 <= x <= 420 and -200 <= y <= 130) or (-420 <= x <= -150 and -1700 <= y <= 0)


def floor_of(world):
    """What a view shows of the made-up floor."""
    def look(node):
        x, y = node.x // R.CELL, node.y // R.CELL
        return {(i, j): world.floor(i * R.CELL, j * R.CELL) for i in range(x - 22, x + 23) for j in range(y - 12, y + 13)}
    return look


def roamer(world, steps, **config):
    agent = Agent(
        world, Config(model="none", battles=99, max_steps=steps, scan=False, claim=False, capture=False, roam=15, **config),
        read=lambda png: HUD, sleep=lambda s: None, state=State(), say=lambda s: None, roam=R.Roam(world, floor_of(world)),
    )  # fmt: skip
    agent._search = lambda screen, shot: agent.wait("searching")
    return agent


def test_it_stays_for_15_wins_then_leaves_the_clearing_by_the_trail():
    world = Mountain(trail)
    agent = roamer(world, 5)
    agent.run()
    assert world.at == (0, 0)
    agent = roamer(world, 200)
    agent.mem.wins = 15
    agent.run()
    assert np.hypot(*world.at) >= R.FAR_PX and world.at[1] < -200
    assert agent.mem.roaming is None and agent.mem.roam_wins == 15


def test_each_roam_finds_another_patch_and_then_they_take_turns():
    world = Mountain(trail)
    agent = roamer(world, 900)
    places = []
    for _ in range(12):
        agent.mem.wins += 15
        for _ in range(120):
            agent.entry = {}
            if not agent._roam(world.screenshot()):
                break
        else:
            raise AssertionError("went back and forth")
        assert agent.mem.roam_hops < R.MAX_HOPS
        places.append(world.at)
    assert min(y for _, y in places) < -1000  # all the way up the trail
    assert all(np.hypot(a[0] - b[0], a[1] - b[1]) > 200 for a, b in zip(places, places[1:]))  # never the same twice


def test_low_hp_sends_it_back_along_known_ground():
    world = Mountain(trail)
    agent = roamer(world, 200)
    agent.mem.wins = 15
    agent.run()
    agent = roamer(world, 200)
    agent.mem.hp = (80, 194)
    agent.run()
    assert np.hypot(*world.at) < 450 and agent.mem.roaming is None


def test_it_never_walks_to_the_entrance():
    world = Mountain(lambda x, y: True)
    roam = R.Roam(world, floor_of(world))
    here = world.locate(None)
    roam._read(T.Node(R.MOUNTAIN, 0, 0, world.nodes[0].view))
    for x, y in roam.reach(here):
        assert np.hypot(x * R.CELL - R.ENTRANCE[0], y * R.CELL - R.ENTRANCE[1]) >= R.ENTRANCE_PX


def test_the_real_views_show_the_trail_and_not_the_cliffs():
    roam = R.Roam(T.Atlas(R.FOLDER))
    roam._read(roam.atlas.nodes[0])
    done = roam.reach(T.Where(R.MOUNTAIN, 0, 0, 0))
    assert R.cell(-330, -280) in done  # on the trail
    assert R.cell(-100, 200) not in done and R.cell(50, -330) not in done  # cliffs


def test_an_unknown_place_is_left_alone():
    world = Mountain(trail)
    world.locate = lambda png: None
    agent = roamer(world, 5)
    agent.mem.wins = 15
    agent.run()
    assert world.clicks == []


def test_the_shipped_mountain_map_is_joined_up():
    atlas = T.Atlas(R.FOLDER)
    assert all(atlas.path(0, i) for i in range(len(atlas.nodes)))
