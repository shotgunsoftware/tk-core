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
import zipfile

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
# the whole interpreter. The first core in `cores` is the plugin core, which
# loads its own tank_vendor if it has one, then swaps to each following core.
_SWAP_SCRIPT = """
import sys

sys.path.insert(0, cores[0])
from tank.bootstrap.import_handler import CoreImportHandler

try:
    import tank_vendor
except ImportError:
    pass

for core in cores[1:]:
    CoreImportHandler.swap_core(core)

import tank_vendor.shotgun_api3

print(tank_vendor.shotgun_api3.__file__)
"""

_LOG_STUB = """
import logging


class LogManager:
    get_logger = staticmethod(logging.getLogger)

    def uninitialize_base_file_handler(self):
        return None
"""

# Loader of cores v0.23.7 to v0.25.x: imports pkgs.zip packages as top-level
# modules, reusing any module of that name already in sys.modules, and installs
# a finder unless one is already installed.
_ZIP_CORE_TANK_VENDOR = """
import importlib
import os
import sys

_zip = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "requirements",
    "%d.%d" % sys.version_info[:2],
    "pkgs.zip",
)
sys.path.insert(0, _zip)
shotgun_api3 = importlib.import_module("shotgun_api3")
sys.modules["tank_vendor.shotgun_api3"] = shotgun_api3


class _TankVendorMetaFinder:
    def find_spec(self, fullname, path, target=None):
        return None


if not hasattr(sys, "_tank_vendor_meta_finder"):
    sys._tank_vendor_meta_finder = _TankVendorMetaFinder()
    sys.meta_path.insert(0, sys._tank_vendor_meta_finder)
"""


@unittest.skipUnless(
    os.path.isfile(_PKGS_ZIP), "Needs this core's pkgs.zip for this Python version"
)
class TestCoreSwapVendoredPackages(ShotgunTestBase):
    """
    Reproduce the Flame double bootstrap from SG-43592 with fake cores.

    Flame first imports the core bundled with its plugin, then swaps to the
    site config's core, then to the project config's core. Each core must get
    its own vendored packages, whatever the other cores' versions.
    """

    def setUp(self):
        super().setUp()
        self.root = tempfile.mkdtemp(prefix="tk_core_double_swap_")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        super().tearDown()

    def _write(self, *parts_and_contents):
        *parts, contents = parts_and_contents
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(contents)

    def _make_core(self, name, tank_init=""):
        """Create a core with a tank package that can be swapped from."""
        core = os.path.join(self.root, name, "python")
        self._write(core, "tank", "__init__.py", tank_init)
        self._write(core, "tank", "log.py", _LOG_STUB)
        return core

    def _make_older_plugin_core(self):
        """
        Create a plugin core that never loads a pkgs.zip and whose core swap
        does not unload vendored packages, like v0.21.0 bundled with Flame 2025.
        """
        core = self._make_core("plugin_core", "from .log import LogManager\n")
        with open(import_handler.__file__) as f:
            source = f.read()
        self._write(
            core,
            "tank",
            "bootstrap",
            "import_handler.py",
            source.replace("finder.unload_vendor_modules()", "pass"),
        )
        self._write(core, "tank", "bootstrap", "__init__.py", "")
        return core

    def _make_folder_core(self, name):
        """Create a core that ships shotgun_api3 in its tank_vendor folder."""
        core = self._make_core(name)
        self._write(core, "tank_vendor", "__init__.py", "")
        self._write(core, "tank_vendor", "shotgun_api3", "__init__.py", "")
        return core, os.path.join(core, "tank_vendor", "shotgun_api3", "__init__.py")

    def _make_zip_core(self, name):
        """Create a core v0.23.7 to v0.25.x that ships shotgun_api3 in pkgs.zip."""
        core = self._make_core(name, "import tank_vendor\n")
        self._write(core, "tank_vendor", "__init__.py", _ZIP_CORE_TANK_VENDOR)
        zip_path = os.path.join(
            os.path.dirname(core),
            "requirements",
            f"{sys.version_info.major}.{sys.version_info.minor}",
            "pkgs.zip",
        )
        os.makedirs(os.path.dirname(zip_path))
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("shotgun_api3/__init__.py", "")
        return core, os.path.join(zip_path, "shotgun_api3", "__init__.py")

    def _swap_in_new_process(self, *cores, env=None):
        """Return the tank_vendor.shotgun_api3 file the last core gets."""
        script = f"cores = {list(cores)!r}\n{_SWAP_SCRIPT}"

        result = subprocess.run(
            [sys.executable, "-I", "-c", script],
            capture_output=True,
            env=env,
            text=True,
            timeout=120,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        return os.path.realpath(result.stdout.strip())

    def test_folder_core_after_this_core(self):
        """A core before pkgs.zip does not get this core's shotgun_api3."""
        project_core, expected = self._make_folder_core("project_core")

        shotgun_api3_file = self._swap_in_new_process(
            self._make_older_plugin_core(), _REPO_PYTHON, project_core
        )

        self.assertEqual(shotgun_api3_file, os.path.realpath(expected))

    def test_zip_core_after_this_core(self):
        """A pkgs.zip core without this fix does not get this core's shotgun_api3."""
        project_core, expected = self._make_zip_core("project_core")

        shotgun_api3_file = self._swap_in_new_process(
            self._make_older_plugin_core(), _REPO_PYTHON, project_core
        )

        self.assertEqual(shotgun_api3_file, os.path.realpath(expected))

    def test_zip_core_after_this_core_with_unload_disabled(self):
        """
        With SHOTGUN_DISABLE_VENDOR_UNLOAD=1, a pkgs.zip core without this fix
        reuses this core's shotgun_api3, as before this fix.
        """
        project_core, _ = self._make_zip_core("project_core")

        shotgun_api3_file = self._swap_in_new_process(
            self._make_older_plugin_core(),
            _REPO_PYTHON,
            project_core,
            env=dict(os.environ, SHOTGUN_DISABLE_VENDOR_UNLOAD="1"),
        )

        self.assertEqual(
            shotgun_api3_file,
            os.path.realpath(os.path.join(_PKGS_ZIP, "shotgun_api3", "__init__.py")),
        )

    def test_this_core_after_zip_core(self):
        """This core does not get the shotgun_api3 of a pkgs.zip core before it."""
        site_core, _ = self._make_zip_core("site_core")

        shotgun_api3_file = self._swap_in_new_process(
            self._make_older_plugin_core(), site_core, _REPO_PYTHON
        )

        self.assertEqual(
            shotgun_api3_file,
            os.path.realpath(os.path.join(_PKGS_ZIP, "shotgun_api3", "__init__.py")),
        )

    def test_pip_core_after_this_core(self):
        """
        A pip installed core, which ships no vendor zips and relies on packages
        already importable, can still import this core's packages.
        """
        project_core = self._make_core(
            "project_core", "from tank_vendor import shotgun_api3\n"
        )
        with open(os.path.join(_REPO_PYTHON, "tank_vendor", "__init__.py")) as f:
            self._write(project_core, "tank_vendor", "__init__.py", f.read())

        shotgun_api3_file = self._swap_in_new_process(
            self._make_older_plugin_core(), _REPO_PYTHON, project_core
        )

        self.assertEqual(
            shotgun_api3_file,
            os.path.realpath(os.path.join(_PKGS_ZIP, "shotgun_api3", "__init__.py")),
        )

    def test_zip_cores_after_this_plugin_core(self):
        """
        With this core as the plugin core, pkgs.zip cores without this fix get
        their own shotgun_api3, although the finder is behind CoreImportHandler.
        """
        site_core, _ = self._make_zip_core("site_core")
        project_core, expected = self._make_zip_core("project_core")

        shotgun_api3_file = self._swap_in_new_process(
            _REPO_PYTHON, site_core, project_core
        )

        self.assertEqual(shotgun_api3_file, os.path.realpath(expected))
