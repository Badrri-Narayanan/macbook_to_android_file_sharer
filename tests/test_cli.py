import socket
import unittest

from macbridge.cli import DEFAULT_PORT, PORTS_TO_TRY, choose_port, port_in_use


class ChoosePortTest(unittest.TestCase):
    def test_starts_at_the_default_port(self):
        self.assertEqual(choose_port(None, None, in_use=lambda port: False), DEFAULT_PORT)

    def test_reuses_the_port_from_last_time_so_the_phone_link_still_works(self):
        self.assertEqual(choose_port(None, 9100, in_use=lambda port: False), 9100)

    def test_moves_past_ports_other_programs_hold(self):
        taken = {DEFAULT_PORT, DEFAULT_PORT + 1}
        self.assertEqual(choose_port(None, None, in_use=taken.__contains__), DEFAULT_PORT + 2)

    def test_gives_up_after_a_range_of_busy_ports(self):
        self.assertIsNone(choose_port(None, None, in_use=lambda port: True))
        tried = []
        choose_port(None, None, in_use=lambda port: tried.append(port) or True)
        self.assertEqual(tried, list(range(DEFAULT_PORT, DEFAULT_PORT + PORTS_TO_TRY)))

    def test_explicit_port_is_used_as_given_or_refused(self):
        self.assertEqual(choose_port(9000, 9100, in_use=lambda port: False), 9000)
        self.assertIsNone(choose_port(9000, None, in_use=lambda port: port == 9000))


class PortInUseTest(unittest.TestCase):
    def test_sees_a_program_listening_on_loopback(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            port = other.getsockname()[1]
            self.assertTrue(port_in_use(port))

    def test_free_port_is_not_in_use(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.assertFalse(port_in_use(port))
