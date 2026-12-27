import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


def tool(name):
    path = Path(__file__).resolve().parents[1] / "tools" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DiscoveryTests(unittest.TestCase):
    def test_lists_workspaces_and_projects_but_ignores_nested_and_generated(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("Client.xcworkspace", "App/Phone.xcodeproj/project.xcworkspace",
                         "Pods/Library.xcodeproj", "artifacts/Copied.xcodeproj"):
                (root / name).mkdir(parents=True)
            self.assertEqual(tool("discover").containers(root), ["App/Phone.xcodeproj", "Client.xcworkspace"])


class ReservationTests(unittest.TestCase):
    def test_lost_reply_and_completed_retry(self):
        reserve = tool("reserve").reserve
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "receipt.json"
            args = ("https://beta.example", "a" * 40, path, "dummy")
            keys = []

            def send(origin, key, token):
                keys.append(key)
                if len(keys) == 1:
                    raise TimeoutError("response lost")
                return 38

            with self.assertRaises(TimeoutError):
                reserve(*args, send=send)
            self.assertEqual(reserve(*args, send=send), 38)
            self.assertEqual(reserve(*args, send=send), 38)
            self.assertEqual(keys, [keys[0], keys[0]])
            self.assertNotIn("dummy", path.read_text())
            with self.assertRaises(ValueError):
                reserve(args[0], "b" * 40, path, args[3], send=send)
