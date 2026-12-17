"""The dedicated client retains Core's file format and synchronous commits."""

import importlib.util
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

import yaml


spec = importlib.util.spec_from_file_location(
    "nsmbds_persistence", Path(__file__).parents[1] / "client" / "persistence.py"
)
persistence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(persistence)


class TestClientPersistence(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="nsmbds-persistence-test-")
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "_persistent_storage.yaml"
        self.data = {
            "groups_by_checksum": {"old-checksum": {"locations": ["Block 1", "Block 2"]}},
            "nsmbds": {"received_items_seed": {"cursor": 1, "pending_transaction": None}},
        }
        self.path.write_text(yaml.dump(self.data))
        self.utils = SimpleNamespace(
            user_path=lambda *_: str(self.path), persistent_load=lambda: self.data,
            dump=Mock(wraps=yaml.dump), Dumper=yaml.Dumper,
            persistent_store=Mock(),
        )
        self.writer = persistence.CachedPersistentStore(self.utils)
        self.utils.dump.reset_mock()

    def read(self):
        return yaml.load(self.path.read_text(encoding="utf-8"), Loader=yaml.UnsafeLoader)

    def test_changed_item_does_not_serialize_global_caches_again(self):
        self.writer("nsmbds", "received_items_seed", {"cursor": 2, "pending_transaction": None})
        self.assertEqual(self.read(), self.data)
        self.utils.dump.assert_called_once()
        self.assertEqual(self.utils.dump.call_args.args[0], {
            "received_items_seed": {"cursor": 2, "pending_transaction": None},
        })
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_warmup_and_identical_store_do_not_write(self):
        previous = self.path.read_bytes()
        with patch.object(self.writer, "_replace") as replace:
            self.writer("nsmbds", "received_items_seed", self.data["nsmbds"]["received_items_seed"])
        replace.assert_not_called()
        self.assertEqual(self.path.read_bytes(), previous)

    def test_force_store_keeps_its_commit_contract(self):
        with patch.object(self.writer, "_replace", wraps=self.writer._replace) as replace:
            self.writer("nsmbds", "received_items_seed", self.data["nsmbds"]["received_items_seed"],
                        force_store=True)
        replace.assert_called_once()
        self.assertEqual(self.read(), self.data)

    def test_core_cache_updates_preserve_item_journal(self):
        self.writer("nsmbds", "received_items_seed", {"cursor": 2, "pending_transaction": {"token": "saved"}})
        self.writer("groups_by_checksum", "new-checksum", {"locations": ["Block 3"]})
        self.writer("client", "last_server_address", "localhost:38281")
        self.assertEqual(self.read(), self.data)

    def test_nested_edits_through_core_cache_are_detected(self):
        self.data["groups_by_checksum"]["old-checksum"]["locations"].append("Block 3")
        self.writer("nsmbds", "received_items_seed", self.data["nsmbds"]["received_items_seed"])
        self.assertEqual(self.read(), self.data)

    def test_deleted_entries_and_categories_are_not_resurrected(self):
        del self.data["groups_by_checksum"]
        self.data["nsmbds"]["obsolete"] = 1
        self.writer("nsmbds", "received_items_seed", {"cursor": 2})
        del self.data["nsmbds"]["obsolete"]
        self.writer("nsmbds", "received_items_seed", {"cursor": 3})
        self.assertEqual(self.read(), self.data)

    def test_replaced_core_cache_invalidates_serialized_entries(self):
        self.data = {"nsmbds": {"received_items_seed": {"cursor": 10}}}
        self.writer("nsmbds", "received_items_seed", {"cursor": 11})
        self.assertEqual(self.read(), self.data)

    def test_yaml_anchors_are_unique_across_entries(self):
        for category in ("nsmbds", "another_game"):
            for key in ("first", "second"):
                shared = [1, 2]
                self.writer(category, key, {"a": shared, "b": shared})
        loaded = self.read()
        self.assertEqual(loaded, self.data)
        for category in ("nsmbds", "another_game"):
            for key in ("first", "second"):
                self.assertIs(loaded[category][key]["a"], loaded[category][key]["b"])

    def test_shared_values_edited_in_place_refresh_every_affected_entry(self):
        shared = [1]
        self.writer("nsmbds", "first", shared)
        self.writer("another_game", "second", shared)
        shared.append(2)
        self.writer("nsmbds", "received_items_seed", {"cursor": 2})
        self.assertEqual(self.read(), self.data)

    def test_core_python_yaml_values_remain_readable(self):
        self.writer("another_game", "preferences", {
            "bytes": b"\x00\xff", "tuple": (1, "text"), "set": {1, 2},
            "lines": "first line\nsecond line\n", "unicode": "Münze",
        })
        self.assertEqual(self.read(), self.data)

    def test_literal_anchor_characters_are_preserved(self):
        self.writer("nsmbds", "text", {"a": "plain &id001 text", "b": "*id001", "c": "&example"})
        self.assertEqual(self.read(), self.data)

    def test_c_dumper_anchors_are_also_scoped(self):
        if not hasattr(yaml, "CDumper"):
            self.skipTest("LibYAML is not available")
        self.utils.Dumper = yaml.CDumper
        for key in ("first", "second"):
            shared = [1, 2]
            self.writer("nsmbds", key, {"a": shared, "b": shared})
        self.assertEqual(self.read(), self.data)

    def test_values_with_a_yaml_representer_need_not_support_pickle(self):
        class YamlOnly:
            def __reduce_ex__(self, protocol):
                raise ValueError("This value deliberately does not support pickle")

        class CustomDumper(yaml.Dumper):
            pass

        CustomDumper.add_representer(YamlOnly, lambda dumper, value: dumper.represent_str("custom value"))
        self.utils.Dumper = CustomDumper
        self.writer("another_game", "special", YamlOnly())
        self.assertEqual(self.read()["another_game"]["special"], "custom value")

    def test_serialization_failure_keeps_file_and_identical_retry_writes(self):
        previous = self.path.read_bytes()
        self.utils.dump.side_effect = OSError("injected serialization failure")
        with self.assertRaises(OSError):
            self.writer("nsmbds", "received_items_seed", {"cursor": 2})
        self.assertEqual(self.path.read_bytes(), previous)
        self.utils.dump.side_effect = None
        self.writer("nsmbds", "received_items_seed", {"cursor": 2})
        self.assertEqual(self.read(), self.data)

    def test_replace_failure_keeps_file_and_identical_retry_writes(self):
        previous = self.path.read_bytes()
        with patch.object(persistence.os, "replace", side_effect=OSError("injected replace failure")):
            with self.assertRaises(OSError):
                self.writer("nsmbds", "received_items_seed", {"cursor": 2})
        self.assertEqual(self.path.read_bytes(), previous)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.writer("nsmbds", "received_items_seed", {"cursor": 2})
        self.assertEqual(self.read(), self.data)

    def test_writes_from_different_threads_cannot_overtake(self):
        entered = threading.Event()
        release = threading.Event()
        second_done = threading.Event()
        errors = []
        original = self.writer._replace

        def replace(document):
            if threading.current_thread().name == "older-save":
                entered.set()
                if not release.wait(5):
                    raise AssertionError("Timed out waiting for test release")
            original(document)

        def store(value, done=None):
            try:
                self.writer("nsmbds", "received_items_seed", {"cursor": value})
            except BaseException as exc:
                errors.append(exc)
            finally:
                if done is not None:
                    done.set()

        self.writer._replace = replace
        older = threading.Thread(target=store, args=(2,), name="older-save")
        newer = threading.Thread(target=store, args=(3, second_done), name="newer-save")
        older.start()
        try:
            self.assertTrue(entered.wait(5))
            newer.start()
            self.assertFalse(second_done.wait(0.05))
        finally:
            release.set()
            older.join(5)
            if newer.ident is not None:
                newer.join(5)
        self.assertFalse(older.is_alive() or newer.is_alive())
        self.assertFalse(errors)
        self.assertEqual(self.read()["nsmbds"]["received_items_seed"]["cursor"], 3)

    def test_launcher_only_patches_dedicated_launch_and_restores_on_error(self):
        original = self.utils.persistent_store

        def launch(*args):
            self.assertEqual(args, ("seed.apnsmbds",))
            self.assertIsInstance(self.utils.persistent_store, persistence.CachedPersistentStore)
            self.utils.persistent_store("nsmbds", "received_items_seed", {"cursor": 2})
            raise RuntimeError("injected launch failure")

        with patch.dict(sys.modules, {"Utils": self.utils}):
            with self.assertRaisesRegex(RuntimeError, "launch failure"):
                persistence.launch_with_client_persistence(launch, "seed.apnsmbds")
        self.assertIs(self.utils.persistent_store, original)
        self.assertEqual(self.read(), self.data)


if __name__ == "__main__":
    main()
