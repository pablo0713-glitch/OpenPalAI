from importlib.util import find_spec
from unittest import TestCase, skipUnless

from scripts.check_memory_session import run


class SessionTests(TestCase):
    @skipUnless(find_spec("discord"), "Install the project's discord.py dependency for the interface matrix")
    def test_isolated_session_across_restarts(self):
        run()
