"""A stand-in for the server."""

from unittest.mock import MagicMock


def fake_mass() -> MagicMock:
    """Return a server on which a queue has the id of its player."""
    mass = MagicMock()
    mass.player_queues.queue_id_for.side_effect = lambda player_id: player_id
    mass.player_queues.player_id_for.side_effect = lambda queue_id: queue_id
    return mass
