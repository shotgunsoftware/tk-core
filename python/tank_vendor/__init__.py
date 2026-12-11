# Copyright (c) 2025 Shotgun Software Inc.
#
# CONFIDENTIAL AND PROPRIETARY
#
# This work is provided "AS IS" and subject to the Shotgun Pipeline Toolkit
# Source Code License included in this distribution package. See LICENSE.
# By accessing, using, copying or modifying this work you indicate your
# agreement to the Shotgun Pipeline Toolkit Source Code License. All rights
# not expressly granted therein are reserved by Shotgun Software Inc.

"""
tank_vendor module - Third-party dependency management for Shotgun Toolkit.

This module handles loading and importing third-party Python packages from
ZIP archives. It provides:

1. Auto-discovery of packages in two locations:
   - requirements/<major>.<minor>/pkgs.zip   (per-Python-version; present in
                                              source checkouts, absent when
                                              tk-core is pip-installed and
                                              dependencies come from the env)
   - requirements/any/*.zip                  (Python-version-independent, optional)
2. Lazy import hook for transparent tank_vendor.* namespace aliasing
3. Package-specific patches (e.g., SSL certificate handling for shotgun_api3)

Usage:
    # Direct imports work automatically:
    from tank_vendor import yaml
    from tank_vendor.shotgun_api3 import Shotgun
    from tank_vendor import flow_data_sdk

    # Submodule imports work via lazy loading:
    from tank_vendor.shotgun_api3.lib import httplib2
    from tank_vendor.flow_data_sdk.base import client

    # Mock.patch works seamlessly:
    mock.patch("tank_vendor.shotgun_api3.Shotgun.find")

Shared zips in requirements/any/ are loaded after pkgs.zip, so per-version
pinned packages take precedence over anything in the shared directory.
Packages whose top-level name is already registered are skipped with a
warning.

Supported Python versions: 3.9+
"""

from __future__ import annotations

import os
import pathlib
import sys
import types
import warnings
import zipfile
from collections.abc import Collection


def _is_vendored_on_disk(package_name: str) -> bool:
    """
    Check whether the current tank_vendor package ships a package as a plain
    file or folder rather than through a zip.

    The current tank_vendor is the one in sys.modules, which belongs to the
    last core swapped in, not necessarily to the core that installed the
    finder.

    Args:
        package_name: Top-level package name, e.g. "shotgun_api3".

    Returns:
        bool: True if found next to tank_vendor/__init__.py.
    """
    tank_vendor = sys.modules.get("tank_vendor")
    for folder in getattr(tank_vendor, "__path__", []):
        package_path = os.path.join(folder, package_name)
        if os.path.isdir(package_path) or os.path.isfile(package_path + ".py"):
            return True
    return False


def _as_vendor_zip(path: object) -> str | None:
    """
    Return the normalized path of a core's vendor zip, or None.

    Vendor zips are requirements/<python version>/pkgs.zip,
    requirements/any/*.zip and tank_vendor/vendor_any/*.zip, from any core.

    Args:
        path: A zip path, or a module location inside a zip.

    Returns:
        str: Normalized zip path, or None if the path is not in a vendor zip.
    """
    if not isinstance(path, str):
        return None
    if path.endswith(".zip"):
        zip_path = path
    else:
        index = path.find(".zip" + os.sep)
        if index == -1:
            return None
        zip_path = path[: index + len(".zip")]
    folder = os.path.dirname(zip_path)
    parent_name = os.path.basename(os.path.dirname(folder))
    if parent_name == "requirements" or (
        parent_name == "tank_vendor" and os.path.basename(folder) == "vendor_any"
    ):
        return os.path.normcase(os.path.realpath(zip_path))
    return None


def _module_vendor_zip(module: types.ModuleType) -> str | None:
    """
    Return the normalized path of the vendor zip a module was imported from.

    Args:
        module: Module object from sys.modules.

    Returns:
        str: Normalized zip path, or None if not imported from a vendor zip.
    """
    try:
        location = getattr(module, "__file__", None)
        if not location:
            location = next(iter(getattr(module, "__path__", None) or []), None)
    except Exception:
        return None
    return _as_vendor_zip(location)


def _unload_vendor_modules(
    keep_zips: Collection[str] = (),
    package_names: Collection[str] | None = None,
) -> None:
    """
    Unload packages imported from vendor zips, other than the given ones.

    Packages from vendor zips are imported as top-level modules, which a core
    swap leaves in sys.modules. Without this, the next core would reuse the
    previous core's packages instead of importing its own.

    Modules and objects already referencing these packages keep working.
    Packages that were not imported from a vendor zip, like the host
    application's own, are left alone. The zips stay in sys.path, as before,
    behind the zips of the next core, so a core that does not ship one of
    these packages can still import it again.

    Setting SHOTGUN_DISABLE_VENDOR_UNLOAD to "1" turns this off.

    Args:
        keep_zips: Normalized paths of vendor zips to keep.
        package_names: Top-level package names to unload, or None for all.
    """
    if os.environ.get("SHOTGUN_DISABLE_VENDOR_UNLOAD", "0") == "1":
        return
    for name, module in list(sys.modules.items()):
        # Keep the references a core swap stashes on purpose.
        if name.startswith("core_swap_"):
            continue
        real_name = name
        if name.startswith("tank_vendor."):
            real_name = name[len("tank_vendor.") :]
        if package_names is not None and real_name.split(".")[0] not in package_names:
            continue
        zip_path = _module_vendor_zip(module)
        if zip_path and zip_path not in keep_zips:
            sys.modules.pop(name, None)


class _TankVendorMetaFinder:
    """
    Meta path finder that redirects tank_vendor.* imports to real packages.

    Implements the modern importlib.abc.MetaPathFinder protocol (PEP 451)
    using find_spec, create_module, and exec_module methods for Python 3.4+.

    This finder is installed at the beginning of sys.meta_path, so it's
    consulted before Python's default import mechanisms.

    The finder stays in sys.meta_path after a core swap, so it defers packages
    that the current tank_vendor package ships as plain files or folders, like
    cores before pkgs.zip vendored shotgun_api3.

    tank_vendor itself is only imported again after a core swap, so the finder
    then unloads the previous core's vendor zip packages, for any version of
    the incoming core. The core swap also calls unload_vendor_modules(), for
    when the finder is behind CoreImportHandler in sys.meta_path.
    """

    def find_spec(self, fullname, path, target=None):
        """
        Locate a module spec for tank_vendor.* imports.

        Called by Python's import system to determine if this finder can
        handle the requested module import.

        Args:
            fullname: Full module name (e.g., "tank_vendor.shotgun_api3.lib")
            path: Parent package's __path__ attribute (or None for top-level)
            target: Module object being reloaded (optional, rarely used)

        Returns:
            ModuleSpec: If we can handle this import (starts with "tank_vendor.")
            None: If this import should be handled by another finder
        """
        if fullname == "tank_vendor":
            self.unload_vendor_modules()
            return None

        # Only handle tank_vendor.* imports
        if fullname.startswith("tank_vendor."):
            # Extract the real module name
            real_name = fullname[len("tank_vendor.") :]

            # Let the regular import load the current core's own copy instead
            # of aliasing it to a module left in sys.modules by another core.
            if _is_vendored_on_disk(real_name.split(".")[0]):
                return None

            # Check if the real module exists or can be imported
            if real_name in sys.modules:
                # Create a spec that redirects to the existing module
                real_module = sys.modules[real_name]
                is_package = hasattr(real_module, "__path__")
                from importlib.machinery import ModuleSpec

                spec = ModuleSpec(
                    fullname,
                    self,
                    is_package=is_package,
                )
                # For packages, copy the __path__ so Python knows where to find submodules
                if is_package:
                    spec.submodule_search_locations = list(real_module.__path__)
                return spec

            # Try to import the real module to see if it exists
            try:
                __import__(real_name)
                # Success - create spec for this module
                real_module = sys.modules[real_name]
                is_package = hasattr(real_module, "__path__")
                from importlib.machinery import ModuleSpec

                spec = ModuleSpec(
                    fullname,
                    self,
                    is_package=is_package,
                )
                # For packages, copy the __path__ so Python knows where to find submodules
                if is_package:
                    spec.submodule_search_locations = list(real_module.__path__)
                return spec
            except ImportError:
                # Module doesn't exist, let normal import handle it
                return None

        return None

    def exec_module(self, module):
        """
        Execute module initialization code.

        Called after create_module to run the module's code. In our case,
        the module is already fully initialized (it's an alias), so we
        don't need to do anything here.

        Args:
            module: The module object returned by create_module
        """
        # Module is already aliased and initialized in create_module
        pass

    def create_module(self, spec):
        """
        Create and return the module object for the given spec.

        Instead of creating a new module, we return the existing real module
        and register it under both names (real and tank_vendor alias) in
        sys.modules. This ensures both import paths work identically.

        Args:
            spec: ModuleSpec from find_spec containing module metadata

        Returns:
            module: The real module object (aliased)
            None: To use Python's default module creation (shouldn't happen)
        """
        # Extract real module name from the spec name
        fullname = spec.name
        if fullname.startswith("tank_vendor."):
            real_name = fullname[len("tank_vendor.") :]

            # Import the real module if not already imported
            if real_name not in sys.modules:
                __import__(real_name)

            # Return the real module (alias it)
            # sys.modules will be updated by the import machinery
            sys.modules[fullname] = sys.modules[real_name]
            return sys.modules[real_name]

        # Shouldn't get here, but return None to use default creation
        return None

    def unload_vendor_modules(self) -> None:
        """
        Unload the vendor zip packages of the core being swapped out.
        """
        _unload_vendor_modules()


def _patch_shotgun_api3_certs(zip_path):
    """
    Patch shotgun_api3 to use extracted SSL certificates instead of ZIP-embedded ones.

    When shotgun_api3 is loaded from pkgs.zip, its certificate file is also inside
    the ZIP. Since SSL cannot read from ZIP files, we extract the certificate during
    build to requirements/<version>/certs/ and patch the method to return that path.

    Args:
        zip_path: Path to the pkgs.zip file (used to locate extracted certs directory)
    """
    # Only patch if shotgun_api3 was successfully imported
    if "shotgun_api3" not in sys.modules:
        return

    shotgun_api3 = sys.modules["shotgun_api3"]

    # Path to extracted certificates directory
    certs_dir = zip_path.parent / "certs"
    cert_file = certs_dir / "shotgun_api3" / "lib" / "certifi" / "cacert.pem"

    if cert_file.exists():
        # Save original method
        _original_get_certs_file = shotgun_api3.Shotgun._get_certs_file

        # Create patched version - static method, only receives ca_certs parameter
        def _patched_get_certs_file(ca_certs=None):
            # If ca_certs explicitly provided, use original behavior
            if ca_certs is not None:
                return _original_get_certs_file(ca_certs)
            # Preserve shotgun_api3's documented SHOTGUN_API_CACERTS override.
            # Without this branch, a network-hosted extracted cert_file can be
            # dramatically slower to open than a local override (see SG-44256).
            environment_certs = os.environ.get("SHOTGUN_API_CACERTS")
            if environment_certs:
                return environment_certs
            # Otherwise return extracted certificate path instead of ZIP path
            return str(cert_file)

        # Apply patch
        shotgun_api3.Shotgun._get_certs_file = staticmethod(_patched_get_certs_file)


def _install_import_hook():
    """
    Install a lazy import hook that redirects tank_vendor.* imports to real packages.

    This enables transparent namespace aliasing, allowing code to use tank_vendor.package
    while the actual package is loaded from a ZIP without the tank_vendor prefix.

    Examples:
        from tank_vendor.shotgun_api3.lib import httplib2
        mock.patch("tank_vendor.shotgun_api3.lib.mockgun.Shotgun.upload")

    How it works:
        1. Intercepts imports starting with "tank_vendor."
        2. Strips the "tank_vendor." prefix to get the real module name
        3. Imports the real module (e.g., "shotgun_api3" → tank_vendor.shotgun_api3)
        4. Creates an alias in sys.modules so both names refer to the same module

    Why lazy loading:
        Avoids eagerly importing all submodules, which can fail with version-incompatible
        code (e.g., Python 3.7 can't parse newer typing syntax in some packages).
        Only imports what's actually needed, when it's needed.

    Implementation:
        Uses Python's importlib meta path finder API (PEP 302/451) with find_spec,
        create_module, and exec_module methods for Python 3.4+ compatibility.
    """
    # Only install once, but replace a finder from an older core that does not
    # unload its vendor zip packages on a core swap.
    finder = getattr(sys, "_tank_vendor_meta_finder", None)
    if hasattr(finder, "unload_vendor_modules"):
        return
    if finder in sys.meta_path:
        sys.meta_path.remove(finder)
    # Install the meta finder
    sys._tank_vendor_meta_finder = _TankVendorMetaFinder()
    sys.meta_path.insert(0, sys._tank_vendor_meta_finder)


def _discover_top_level_packages(zip_path):
    """
    Return the set of top-level importable package names inside a zip.

    Filters out:
        - .dist-info: Package metadata directories (still in zip for importlib.metadata,
          but not importable as packages)
        - __pycache__: Python bytecode cache
        - .pyd/.so/.dylib/.dll: Platform-specific binary extensions
        - _*: Private/internal modules (e.g., _ruamel_yaml.cp311-win_amd64.pyd)
    """
    with zipfile.ZipFile(zip_path, "r") as zf:
        top_level = set()
        for name in zf.namelist():
            parts = name.split("/")
            if parts[0] and not parts[0].endswith(".py"):
                top_level.add(parts[0])
            elif parts[0].endswith(".py") and parts[0] != "__pycache__":
                top_level.add(parts[0][:-3])

    return {
        pkg
        for pkg in top_level
        if not pkg.endswith(".dist-info")
        and pkg != "__pycache__"
        and not pkg.endswith(".py")
        and not pkg.endswith(".pyd")
        and not pkg.endswith(".so")
        and not pkg.endswith(".dylib")
        and not pkg.endswith(".dll")
        and not pkg.startswith("_")
    }


def _load_packages_from_zip(zip_path):
    """
    Validate a vendor zip, insert it at the front of sys.path, and register
    its top-level packages under the tank_vendor namespace.

    Missing or unreadable zips are tolerated (return False, with a warning
    for unreadable). A wholesale failure during package discovery/import
    raises RuntimeError after cleaning the zip path off sys.path. Individual
    package import failures inside the zip warn and are skipped.

    Each zip is always inserted at sys.path[0], so the LAST zip loaded ends
    up at the front of sys.path. Collisions are resolved by sys.modules
    (first-registered wins), independent of sys.path order — see callers
    for the intentional load order.

    Args:
        zip_path: pathlib.Path to the zip file.

    Returns:
        True if the zip was successfully loaded, False if it was missing
        or unreadable.
    """
    # Step 1: Validate the zip exists, is a file (not a directory of extracted
    # contents, as some CI environments produce), and can be opened as a ZIP.
    # Missing zips are silent (pip-installed setups have no pkgs.zip). Unreadable
    # zips warn so the failure mode is visible, but don't fail the import.
    if not zip_path.exists() or not zip_path.is_file():
        return False

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.namelist()
    except (zipfile.BadZipFile, OSError, IOError) as e:
        warnings.warn(
            f"Failed to load packages from {zip_path}: {e}. "
            "Any dependencies it would have provided will need to be resolved "
            "from the Python environment, or will fail at import time.",
            RuntimeWarning,
            stacklevel=2,
        )
        return False

    # Step 2: Put the zip on sys.path so Python can import directly from it.
    # Insertion ordering is load-bearing: importlib.metadata.version() resolves
    # dist-info inside a zip only after the zip is on sys.path.
    sys.path.insert(0, str(zip_path))

    try:
        import importlib

        # Step 3: Auto-discover all top-level packages in the zip.
        top_level_packages = _discover_top_level_packages(zip_path)

        # Step 4: Import and register each top-level package under the
        # tank_vendor namespace.
        for package_name in sorted(top_level_packages):
            # Collision check: an earlier zip already claimed this name.
            # Earlier zips win (pkgs.zip is loaded before requirements/any/).
            if f"tank_vendor.{package_name}" in sys.modules:
                warnings.warn(
                    f"Skipping {package_name} from {zip_path}: "
                    f"already registered under tank_vendor.{package_name} "
                    f"from an earlier zip.",
                    RuntimeWarning,
                )
                continue

            try:
                # Import the real module and alias it under tank_vendor.* in
                # sys.modules; also expose it as an attribute on this package
                # so `from tank_vendor import <name>` works without going
                # through the meta path finder.
                
                # Import the package
                mod = importlib.import_module(package_name)

                # Register in sys.modules under tank_vendor namespace
                sys.modules[f"tank_vendor.{package_name}"] = mod
                globals()[package_name] = mod
            except Exception as e:
                # Per-package import failures are tolerated. The catch is
                # intentionally broad: a future shared vendor using syntax
                # newer than the current Python (e.g. PEP 604 union syntax
                # `int | None`) would raise SyntaxError at parse time, not
                # ImportError. flow_data_sdk on Python 3.9 raises ImportError
                # for its references to types.UnionType / typing.TypeAlias,
                # which this catch also handles. Wholesale loader failures
                # are still handled by the outer try/except.
                warnings.warn(
                    f"Could not import {package_name} from {zip_path}: {e}",
                    RuntimeWarning,
                    stacklevel=2,
                )

    except Exception as e:
        # Clean up sys.path on a wholesale failure so we don't leave a
        # non-functional zip on the path interfering with other imports.
        try:
            sys.path.remove(str(zip_path))
        except ValueError:
            pass
        raise RuntimeError(
            f"Failed to import required modules from {zip_path}: {e}"
        ) from e

    return True


def _release_importlib_metadata_handles():
    """
    Release file handles that importlib.metadata holds on vendor zips.

    Windows-only workaround.

    importlib.metadata.FastPath.__new__ is @lru_cache'd, so the FastPath
    instance for any zip it probes is kept alive forever. Inside
    FastPath.zip_children(), the line `self.joinpath = zip_path.joinpath`
    binds the zipfile.Path (and its underlying open ZipFile) as an instance
    attribute on the cached FastPath — so the file handle stays open for
    the lifetime of the cache.

    This bites us on Windows / Python 3.13 when flow_data_sdk's _version.py
    runs importlib.metadata.version("flow-data-sdk") during import. The
    cached FastPath keeps our shared zip open, which then prevents the
    tank share_core command from moving install/core (WinError 32 sharing
    violation).

    Linux and macOS don't have Windows' sharing-violation semantics — moving
    or deleting files with open handles is allowed — so this cleanup is a
    no-op on those platforms (and was observed to break a Linux/3.13
    integration test, so we gate strictly on win32).

    invalidate_caches() calls FastPath.__new__.cache_clear() which drops
    the FastPath references. gc.collect() forces __del__ on the underlying
    ZipFile objects so the handles close immediately rather than at the
    next garbage collection cycle.
    """
    if sys.platform != "win32":
        return
    from importlib.metadata import MetadataPathFinder
    # invalidate_caches() is declared as `def invalidate_caches(cls)` without
    # @classmethod in some Python versions, so call it on an instance for
    # cross-version compatibility.
    MetadataPathFinder().invalidate_caches()
    import gc

    gc.collect()


# ============================================================================
# MAIN INITIALIZATION
# ============================================================================

_requirements_dir = pathlib.Path(__file__).resolve().parent.parent.parent / "requirements"

# Load order matters for two distinct reasons:
#
# 1. sys.modules registration: the FIRST zip to register a top-level package
#    wins (later zips' duplicates are skipped). So pkgs.zip is loaded first
#    to keep its version-pinned dependencies authoritative.
#
# 2. sys.path order: we insert each zip at sys.path[0], so the LAST zip
#    loaded ends up at the front. We want shared zips ahead of pkgs.zip on
#    sys.path so that importlib.metadata.version() lookups (e.g. flow_data_sdk's
#    _version.py querying its own dist-info) short-circuit on the shared zip
#    and never scan pkgs.zip. Scanning pkgs.zip via importlib.metadata caches
#    a FastPath instance that holds an open zipfile, which on Windows
#    prevents the tank share_core command from moving install/core.
#
# So: load pkgs.zip first (sys.modules), then shared zips (sys.path front).
_pkgs_zip_path = (
    _requirements_dir
    / f"{sys.version_info.major}.{sys.version_info.minor}"
    / "pkgs.zip"
)

# Shared zips (optional, Python-version-independent). Drop a *.zip into
# requirements/any/ and it will be loaded automatically. Shared vendors are
# expected to use the system trust store and not ship data files that would
# need extraction from inside the zip.
_shared_dir = _requirements_dir / "any"
if not _shared_dir.is_dir():
    # Fallback for pip-installed packages: setup.py's build_py copies
    # requirements/any/*.zip into tank_vendor/vendor_any/ in the wheel.
    _shared_dir = pathlib.Path(__file__).resolve().parent / "vendor_any"
_shared_zips = sorted(_shared_dir.glob("*.zip")) if _shared_dir.is_dir() else []

# Another core loaded earlier in this process, e.g. before a core swap by an
# older core, may have left its vendor zip packages in sys.modules. Only unload
# the packages this core ships, so it imports its own copies of them.
_own_zips = [_pkgs_zip_path] + _shared_zips
_own_package_names = set()
for _own_zip in _own_zips:
    try:
        _own_package_names |= _discover_top_level_packages(_own_zip)
    except (zipfile.BadZipFile, OSError):
        # Missing or unreadable zips are reported by _load_packages_from_zip.
        pass
_unload_vendor_modules(
    keep_zips={
        os.path.normcase(os.path.realpath(str(zip_path))) for zip_path in _own_zips
    },
    package_names=_own_package_names,
)

_pkgs_loaded = _load_packages_from_zip(_pkgs_zip_path)
if _pkgs_loaded and "shotgun_api3" in sys.modules:
    _patch_shotgun_api3_certs(_pkgs_zip_path)

for _shared_zip in _shared_zips:
    _load_packages_from_zip(_shared_zip)

# Install the lazy import hook for nested submodule access.
# Idempotent via the _tank_vendor_meta_finder guard, so calling it once
# after both load steps is safe and sufficient.
_install_import_hook()

# Windows-only cleanup: drop importlib.metadata's cached file handles on our
# vendor zips so the tank share_core command can move install/core without
# hitting WinError 32 sharing violations. No-op on Linux/macOS.
_release_importlib_metadata_handles()
