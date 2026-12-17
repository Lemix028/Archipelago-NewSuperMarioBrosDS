"""Keep Core's YAML file while avoiding repeated serialization of its caches.

Installed only in the dedicated NSMBDS process. The synchronous store contract
is retained: a successful return still means the journal has been written.
"""

from __future__ import annotations

import hashlib
import os
import pickle
import tempfile
import threading
from pathlib import Path

import yaml


class CachedPersistentStore:
    """Serialize changed entries, then replace the same complete YAML file."""

    def __init__(self, utils):
        self._utils = utils
        self._path = Path(utils.user_path("_persistent_storage.yaml"))
        self._lock = threading.RLock()
        self._root = None
        self._fragments = {}
        self._headers = {}
        self._dirty = not self._path.is_file()
        # Prepare the expensive, unchanged entries before the client connects.
        self._document(utils.persistent_load())
        self._dirty = not self._path.is_file()

    @staticmethod
    def _fingerprint(value):
        try:
            # This is an in-memory change detector, never a saved pickle.
            # It also detects nested edits made through persistent_load().
            return hashlib.sha256(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)).digest()
        except Exception:
            return None  # Unusual YAML-supported values simply bypass caching.

    def _dump(self, value, identity):
        rendered = self._utils.dump(value, Dumper=self._utils.Dumper)
        if "&" not in rendered and "*" not in rendered:
            return rendered
        prefix = "entry_" + hashlib.sha256(repr(identity).encode()).hexdigest() + "_"
        # Independent fragments must not reuse YAML's default anchor names.
        # CDumper doesn't expose generate_anchor. Conservatively re-render
        # fragments with possible anchors using a scoped Python serializer.
        # Literal '&'/'*' characters may take this path too, without changing
        # their values. Ordinary entries retain Core's fast C serializer.
        class EntryDumper(yaml.Dumper):
            yaml_representers = self._utils.Dumper.yaml_representers.copy()
            yaml_multi_representers = self._utils.Dumper.yaml_multi_representers.copy()

            def generate_anchor(self, node):
                self.last_anchor_id += 1
                return prefix + str(self.last_anchor_id)

        return self._utils.dump(value, Dumper=EntryDumper)

    def _fragment(self, identity, value, mapping, *, indent=False):
        fingerprint = self._fingerprint(value)
        previous = self._fragments.get(identity)
        if previous is not None and fingerprint is not None and previous[0] == fingerprint:
            return previous[1]
        rendered = self._dump(mapping, identity)
        if indent:
            rendered = "".join("  " + line for line in rendered.splitlines(keepends=True))
        self._fragments[identity] = (fingerprint, rendered)
        self._dirty = True
        return rendered

    def _document(self, storage):
        if storage is not self._root:
            self._root = storage
            self._fragments.clear()
            self._headers.clear()
        active = set()
        sections = []
        for category, entries in storage.items():
            if not isinstance(entries, dict) or not entries:
                identity = (category,)
                active.add(identity)
                sections.append(self._fragment(identity, entries, {category: entries}))
                continue
            if category not in self._headers:
                empty = self._dump({category: {}}, (category, "header"))
                if not empty.endswith(" {}\n"):
                    raise ValueError("Unsupported persistent-storage category")
                self._headers[category] = empty[:-4] + "\n"
            sections.append(self._headers[category])
            for key, value in entries.items():
                identity = (category, key)
                active.add(identity)
                sections.append(self._fragment(identity, value, {key: value}, indent=True))
        removed = self._fragments.keys() - active
        if removed:
            self._dirty = True
            for identity in removed:
                del self._fragments[identity]
        return "".join(sections)

    def _replace(self, document):
        descriptor, name = tempfile.mkstemp(prefix=".persistent-", suffix=".tmp", dir=self._path.parent)
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(document)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self._path)
        finally:
            temporary.unlink(missing_ok=True)

    def __call__(self, category, key, value, force_store=False):
        # All dedicated-client callers, including Core's cache updates, share
        # this writer. There are no background writes racing item journals.
        with self._lock:
            storage = self._utils.persistent_load()
            storage.setdefault(category, {})[key] = value
            try:
                document = self._document(storage)
                if not self._dirty and not force_store:
                    return
                self._dirty = True
                self._replace(document)
            except BaseException:
                # Core mutates its memory cache before I/O. An identical retry
                # after failure must still reach the disk.
                self._dirty = True
                raise
            self._dirty = False


def launch_with_client_persistence(launch, *args):
    """Use the optimized writer for this launch and restore Core afterward."""
    import Utils

    original = Utils.persistent_store
    writer = CachedPersistentStore(Utils)
    Utils.persistent_store = writer
    try:
        return launch(*args)
    finally:
        Utils.persistent_store = original
