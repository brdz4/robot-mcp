"""Regresiones de concurrencia, selección y reversión, sin Robot."""
import asyncio
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from robot_structural_mcp import robot_com as rc, writes


class RegressionTests(unittest.TestCase):
    def test_startup_exit(self):
        with (
            patch.object(rc, "launch_robot", return_value=7),
            patch.object(rc, "robot_starting", return_value=False),
            patch.object(rc, "robot_pids", return_value=set()),
            patch.object(rc, "create_application") as activate,
        ):
            with self.assertRaisesRegex(rc.ToolError, "se cerró"):
                rc.start_application(None)
            activate.assert_not_called()

    def test_startup_active_project(self):
        app = SimpleNamespace(Project=SimpleNamespace(IsActive=True))
        with (
            patch.object(rc, "launch_robot", return_value=7),
            patch.object(rc, "robot_starting", return_value=False),
            patch.object(rc, "robot_pids", return_value={7}),
            patch.object(rc, "create_application", return_value=app),
        ):
            with self.assertRaisesRegex(rc.ToolError, "proyecto activo"):
                rc.start_application(None)

    def test_selection(self):
        for text in ("1y5", "1o5", "1 y 5", "1to5foo2", ",", "1to3By0"):
            with self.assertRaises(rc.ToolError):
                rc.parse_selection(text)
        self.assertEqual(rc.parse_selection("1 A 5 CA 2"), [(1, 5, 2)])
        chosen = SimpleNamespace(Count=3, Get=lambda i: i)
        session = SimpleNamespace(select=lambda *_: chosen)
        resolve = lambda text: writes._resolve(session, None, text, "barras")
        self.assertEqual(resolve("1to3 3")[1:], (3, 0))
        self.assertEqual(resolve("1to4 3")[2], 1)
        with self.assertRaises(rc.ToolError):
            resolve("1 2 4")

    def test_timeout(self):
        async def probe():
            release = Event()
            events = []
            with patch.object(rc, "_run", lambda fn, _: fn(None)):
                running = asyncio.create_task(rc.on_robot(lambda _: release.wait(5), timeout=6))
                await asyncio.sleep(0)
                try:
                    with self.assertRaisesRegex(rc.ToolError, "no se inició"):
                        await rc.on_robot(lambda _: events.append("late"), timeout=.05)
                finally:
                    release.set()
                await running
                await rc.on_robot(lambda _: events.append("ok"))
                self.assertEqual(events, ["ok"])
        asyncio.run(probe())

    def test_lock(self):
        def enter():
            with rc._session_lock():
                return True
        with ThreadPoolExecutor(1) as pool:
            with rc._session_lock(), self.assertRaises(rc.ToolError):
                pool.submit(enter).result(5)
            self.assertTrue(pool.submit(enter).result(5))

    def test_rollback(self):
        original = SimpleNamespace(Description="previa")
        rows = [original]
        records = SimpleNamespace(Get=lambda i: rows[i-1], Delete=lambda i: rows.pop(i-1))
        def add(created):
            rows.append(SimpleNamespace(Description="nueva"))
            writes._track_load(records, len(rows), created)
        def fail(created):
            add(created)
            raise ValueError("SetValue")
        with self.assertRaisesRegex(rc.ToolError, "retiraron 2"):
            writes._apply_loads(records, [add, fail], lambda: len(rows), 1)
        self.assertEqual(rows, [original])
        writes._apply_loads(records, [add], lambda: len(rows), 1)
        self.assertEqual(rows.pop().Description, "nueva")

        def changed(created):
            add(created)
            rows.reverse()
            raise ValueError("orden")
        with self.assertRaisesRegex(rc.ToolError, "incompleta"):
            writes._apply_loads(records, [changed], lambda: len(rows), 1)
        self.assertIn(original, rows)


if __name__ == "__main__":
    unittest.main()
