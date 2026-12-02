# Copyright (c) 2025 Autodesk.
#
# CONFIDENTIAL AND PROPRIETARY
#
# This work is provided "AS IS" and subject to the ShotGrid Pipeline Toolkit
# Source Code License included in this distribution package. See LICENSE.
# By accessing, using, copying or modifying this work you indicate your
# agreement to the ShotGrid Pipeline Toolkit Source Code License. All rights
# not expressly granted therein are reserved by Autodesk.

import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

import tank
from tank.bootstrap import import_handler
from tank.bootstrap.import_handler import CoreImportHandler
from tank_test.tank_test_base import (
    ShotgunTestBase,
    setUpModule,  # noqa
)

# creates a unique object instance that can never collide with any real value.
_SENTINEL = object()


class TestCoreImportHandlerFindSpec(ShotgunTestBase):
    """Tests for CoreImportHandler.find_spec to ensure correct module resolution."""

    def setUp(self):
        super().setUp()

        self.core_root = tempfile.mkdtemp(prefix="tk_core_test_")

        # Build a minimal fake core layout:
        #
        #   <core_root>/
        #     tank/
        #       __init__.py
        #       platform/
        #         __init__.py
        #         qt5/
        #           __init__.py          (empty, like the real qt5 module)
        #         engine.py
        self._make_package("tank")
        self._make_package("tank", "platform")
        self._make_package("tank", "platform", "qt5")
        self._make_module("tank", "platform", "engine")

        self.handler = CoreImportHandler(self.core_root)

    def tearDown(self):
        # Clean up any modules we injected during tests
        to_remove = [
            k for k in sys.modules if k.startswith("tank._test_import_handler_")
        ]
        for k in to_remove:
            del sys.modules[k]
        shutil.rmtree(self.core_root, ignore_errors=True)
        super().tearDown()

    def _make_package(self, *parts):
        pkg_dir = os.path.join(self.core_root, *parts)
        os.makedirs(pkg_dir, exist_ok=True)
        init_file = os.path.join(pkg_dir, "__init__.py")
        if not os.path.exists(init_file):
            with open(init_file, "w") as f:
                f.write("")

    def _make_module(self, *parts):
        parent_dir = os.path.join(self.core_root, *parts[:-1])
        os.makedirs(parent_dir, exist_ok=True)
        module_file = os.path.join(parent_dir, parts[-1] + ".py")
        with open(module_file, "w") as f:
            f.write("")

    def test_find_spec_returns_none_for_untracked_namespace(self):
        """find_spec should return None for modules outside NAMESPACES_TO_TRACK."""
        result = self.handler.find_spec("some_other_package.foo")
        self.assertIsNone(result)

    def test_find_spec_returns_spec_for_existing_package(self):
        """find_spec should return a ModuleSpec for an existing package directory."""
        spec = self.handler.find_spec("tank")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.name, "tank")

    def test_find_spec_returns_spec_for_existing_module(self):
        """find_spec should return a ModuleSpec for an existing .py module."""
        # First, register the parent packages so find_spec can resolve the path
        self._register_parent_packages("tank", "tank.platform")

        spec = self.handler.find_spec("tank.platform.engine")
        self.assertIsNotNone(spec)
        self.assertEqual(spec.name, "tank.platform.engine")

    def test_find_spec_returns_none_for_nonexistent_module(self):
        """find_spec must return None (not a broken spec) for a module that doesn't exist.

        This is the core regression test for the imp->importlib migration.
        Previously, SourceFileLoader would be created for a non-existent file,
        leading to FileNotFoundError later instead of ImportError.
        """
        self._register_parent_packages("tank", "tank.platform", "tank.platform.qt5")

        result = self.handler.find_spec("tank.platform.qt5.QtPrintSupport")
        self.assertIsNone(result)

    def test_find_spec_returns_none_for_nonexistent_subpackage(self):
        """find_spec must return None for a non-existent sub-package."""
        self._register_parent_packages("tank", "tank.platform")

        result = self.handler.find_spec("tank.platform.nonexistent_package")
        self.assertIsNone(result)

    def test_find_spec_returns_none_for_nonexistent_top_level_module(self):
        """find_spec must return None for a non-existent top-level tracked module."""
        result = self.handler.find_spec("tank.this_module_does_not_exist")
        self.assertIsNone(result)

    def _register_parent_packages(self, *dotted_names):
        """Register fake parent packages in sys.modules so find_spec can resolve paths."""
        for name in dotted_names:
            if name not in sys.modules:
                parts = name.split(".")
                mod = types.ModuleType(name)
                mod.__path__ = [os.path.join(self.core_root, *parts)]
                mod.__package__ = name
                # Use a test-specific prefix to avoid colliding with real tank modules
                stash_key = "tank._test_import_handler_" + name
                sys.modules[name] = mod
                sys.modules[stash_key] = mod


class TestCoreImportHandlerLoadModule(ShotgunTestBase):
    """Tests for CoreImportHandler.load_module error handling."""

    def setUp(self):
        super().setUp()
        self.core_root = tempfile.mkdtemp(prefix="tk_core_test_")
        self.handler = CoreImportHandler(self.core_root)

    def tearDown(self):
        shutil.rmtree(self.core_root, ignore_errors=True)
        super().tearDown()

    def test_load_module_converts_file_not_found_to_import_error(self):
        """load_module must raise ImportError (not FileNotFoundError) for missing files.

        This acts as a safety net: even if find_spec somehow returned a spec
        pointing to a file that no longer exists, load_module should convert
        the resulting FileNotFoundError into an ImportError.
        """
        import importlib.machinery
        import importlib.util

        nonexistent_path = os.path.join(self.core_root, "ghost_module.py")
        loader = importlib.machinery.SourceFileLoader(
            "tank.ghost_module", nonexistent_path
        )
        spec = importlib.util.spec_from_loader(loader.name, loader)
        self.handler._module_info["tank.ghost_module"] = spec

        with self.assertRaises(ImportError) as ctx:
            self.handler.load_module("tank.ghost_module")

        self.assertIn("tank.ghost_module", str(ctx.exception))
        self.assertIsInstance(ctx.exception.__cause__, FileNotFoundError)


class TestImportErrorNotFileNotFoundError(ShotgunTestBase):
    """Integration-style test verifying the full import path raises ImportError.

    Simulates the real scenario: importing a non-existent submodule from a
    tracked namespace package should raise ImportError, not FileNotFoundError.
    """

    def setUp(self):
        super().setUp()
        self.core_root = tempfile.mkdtemp(prefix="tk_core_test_")

        # Create a package with an __init__.py (like qt5)
        qt5_dir = os.path.join(self.core_root, "tank", "platform", "qt5")
        os.makedirs(qt5_dir)
        with open(os.path.join(self.core_root, "tank", "__init__.py"), "w") as f:
            f.write("")
        with open(
            os.path.join(self.core_root, "tank", "platform", "__init__.py"), "w"
        ) as f:
            f.write("")
        with open(os.path.join(qt5_dir, "__init__.py"), "w") as f:
            f.write("")

        self.handler = CoreImportHandler(self.core_root)
        self._injected_handler = False
        self._stashed_modules = {}

    def tearDown(self):
        if self._injected_handler and self.handler in sys.meta_path:
            sys.meta_path.remove(self.handler)

        for key, mod in self._stashed_modules.items():
            if mod is _SENTINEL:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = mod
        self._stashed_modules.clear()

        shutil.rmtree(self.core_root, ignore_errors=True)
        super().tearDown()

    def _inject_handler_and_modules(self):
        """Set up handler in sys.meta_path and fake parent modules."""
        sys.meta_path.insert(0, self.handler)
        self._injected_handler = True

        for name in ["tank.platform.qt5"]:
            parts = name.split(".")
            if name in sys.modules:
                self._stashed_modules[name] = sys.modules[name]
            else:
                self._stashed_modules[name] = _SENTINEL
            mod = types.ModuleType(name)
            mod.__path__ = [os.path.join(self.core_root, *parts)]
            mod.__package__ = name
            sys.modules[name] = mod

    def test_nonexistent_submodule_raises_import_error_not_file_not_found(self):
        """Importing a non-existent module from a tracked package must raise ImportError.

        This reproduces the customer-reported issue where:
            from sgtk.platform.qt5 import QtPrintSupport
        raised FileNotFoundError instead of ImportError after the imp->importlib migration.
        """
        self._inject_handler_and_modules()

        spec = self.handler.find_spec("tank.platform.qt5.QtPrintSupport")
        self.assertIsNone(
            spec,
            "find_spec should return None for non-existent module QtPrintSupport, "
            "not a spec pointing to a missing file",
        )


_REPO_PYTHON = os.path.dirname(os.path.dirname(tank.__file__))
_PKGS_ZIP = os.path.join(
    os.path.dirname(_REPO_PYTHON),
    "requirements",
    f"{sys.version_info.major}.{sys.version_info.minor}",
    "pkgs.zip",
)

# Run in a separate process: core swaps replace tank, sgtk and tank_vendor for
# the whole interpreter.
_DOUBLE_SWAP_SCRIPT = """
import sys

sys.path.insert(0, plugin_core)
from tank.bootstrap.import_handler import CoreImportHandler

CoreImportHandler.swap_core(site_core)
assert "shotgun_api3" in sys.modules, "site core did not load its pkgs.zip"

CoreImportHandler.swap_core(project_core)
import tank_vendor.shotgun_api3

print(tank_vendor.shotgun_api3.__file__)
"""


@unittest.skipUnless(
    os.path.isfile(_PKGS_ZIP), "Needs this core's pkgs.zip for this Python version"
)
class TestDoubleSwapFromOlderPluginCore(ShotgunTestBase):
    """
    Reproduce the Flame double bootstrap from SG-43592 with fake cores.

    The plugin core loaded first owns the CoreImportHandler but never loads a
    pkgs.zip, like the core bundled with Flame 2025 (v0.21.0). It swaps to this
    core (the site config), then to a project core that vendors shotgun_api3
    in its own tank_vendor folder, like cores before v0.23.7. The project core
    must get its own shotgun_api3, not the one from this core's pkgs.zip.
    """

    def setUp(self):
        super().setUp()
        self.root = tempfile.mkdtemp(prefix="tk_core_double_swap_")

        self.plugin_core = os.path.join(self.root, "plugin_core")
        self._write(
            self.plugin_core, "tank", "__init__.py", "from .log import LogManager\n"
        )
        self._write(
            self.plugin_core,
            "tank",
            "log.py",
            "import logging\n"
            "\n"
            "\n"
            "class LogManager:\n"
            "    get_logger = staticmethod(logging.getLogger)\n"
            "\n"
            "    def uninitialize_base_file_handler(self):\n"
            "        return None\n",
        )
        self._write(self.plugin_core, "tank", "bootstrap", "__init__.py", "")
        shutil.copy(
            import_handler.__file__,
            os.path.join(self.plugin_core, "tank", "bootstrap", "import_handler.py"),
        )

        self.project_core = os.path.join(self.root, "project_core")
        self._write(self.project_core, "tank", "__init__.py", "")
        self._write(self.project_core, "tank_vendor", "__init__.py", "")
        self._write(self.project_core, "tank_vendor", "shotgun_api3", "__init__.py", "")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        super().tearDown()

    def _write(self, *parts_and_contents):
        *parts, contents = parts_and_contents
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(contents)

    def test_project_core_gets_its_own_vendored_package(self):
        """tank_vendor.shotgun_api3 resolves to the project core's copy."""
        script = (
            f"plugin_core = {self.plugin_core!r}\n"
            f"site_core = {_REPO_PYTHON!r}\n"
            f"project_core = {self.project_core!r}\n"
            f"{_DOUBLE_SWAP_SCRIPT}"
        )

        result = subprocess.run(
            [sys.executable, "-I", "-c", script],
            capture_output=True,
            text=True,
            timeout=120,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            os.path.realpath(result.stdout.strip()),
            os.path.realpath(
                os.path.join(
                    self.project_core, "tank_vendor", "shotgun_api3", "__init__.py"
                )
            ),
        )
