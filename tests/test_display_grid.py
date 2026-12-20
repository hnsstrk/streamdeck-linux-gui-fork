import threading

from StreamDeck.Transport.Transport import TransportError

from streamdeck_ui.display.display_grid import DisplayGrid
from tests.common import create_visual_deck


def _finishes(function, timeout=5.0) -> bool:
    thread = threading.Thread(target=function, daemon=True)
    thread.start()
    thread.join(timeout)
    return not thread.is_alive()


def test_synchronize_waits_for_the_display():
    deck = create_visual_deck()
    grid = DisplayGrid(threading.Lock(), deck, [0], lambda serial, cpu: None)
    grid.set_page(0)
    grid.start()
    try:
        deck.set_key_image.reset_mock()
        grid.replace(0, 1, [])
        grid.synchronize()
        assert [call.args[0] for call in deck.set_key_image.call_args_list] == [1]
    finally:
        grid.stop()


def test_synchronize_returns_when_the_deck_is_gone():
    """Commands and key presses synchronize in the main thread, so this would freeze the program"""
    deck = create_visual_deck()
    grid = DisplayGrid(threading.Lock(), deck, [0], lambda serial, cpu: None)
    grid.set_page(0)
    grid.start()
    deck.set_key_image.side_effect = TransportError("unplugged")
    grid.replace(0, 1, [])

    assert _finishes(grid.synchronize)


def test_synchronize_returns_when_not_started():
    grid = DisplayGrid(threading.Lock(), create_visual_deck(), [0], lambda serial, cpu: None)

    assert _finishes(grid.synchronize)
