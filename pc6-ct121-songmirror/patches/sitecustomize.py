"""Homelab patch for SongMirror (pc6-ct121-songmirror).

Disables the Apple Music "Recently Added" chronology replay. When Apple is slow
to index the staged copies, SongMirror aborts the replay after staging and leaves
every staged copy in the playlist (playlists roughly doubled on 28.11.2026).
Without replay, new tracks are simply appended. Loaded via PYTHONPATH.
"""
import importlib.abc
import importlib.util
import sys

_TARGET = "songmirror.engine.targets.apple"


def _patch(module):
    cls = getattr(module, "AppleMusicTarget", None)
    if cls is not None:
        cls.replay_chronology = None
        print("sitecustomize: Apple chronology replay disabled", file=sys.stderr, flush=True)


class _AppleHook(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name != _TARGET:
            return None
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return spec
        original = spec.loader.exec_module

        def exec_module(module):
            original(module)
            _patch(module)

        spec.loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, _AppleHook())
