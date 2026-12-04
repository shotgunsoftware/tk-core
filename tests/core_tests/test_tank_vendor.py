# Copyright (c) 2025 Shotgun Software Inc.
#
# CONFIDENTIAL AND PROPRIETARY
#
# This work is provided "AS IS" and subject to the Shotgun Pipeline Toolkit
# Source Code License included in this distribution package. See LICENSE.
# By accessing, using, copying or modifying this work you indicate your
# agreement to the Shotgun Pipeline Toolkit Source Code License. All rights
# not expressly granted therein are reserved by Shotgun Software Inc.

import importlib
import os
import pathlib
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

import tank
from tank_test.tank_test_base import (
    ShotgunTestBase,
    setUpModule,  # noqa
)

# Configuration: Add or remove packages here to test different third-party libraries
# Packages from pkgs.zip are always tested. Packages from requirements/any/
# are version-gated below.
PACKAGES_TO_TEST = [
    {
        "name": "yaml",
        "attributes": ["safe_load", "safe_dump"],  # Expected attributes
        "description": "YAML parser (ruamel.yaml)",
    },
    {
        "name": "shotgun_api3",
        "attributes": ["Shotgun", "__version__"],
        "description": "Shotgun API",
    },
    {
        "name": "packaging",
        "attributes": ["version", "__version__"],
        "description": "Package version handling",
    },
    {
        "name": "distro",
        "attributes": ["id", "name"],
        "description": "Linux distribution detection",
    },
]

# Flow Data SDK uses types.UnionType and typing.TypeAlias, both 3.10+ only.
# On 3.7/3.9 the shared loader will warn-and-continue; do not assert it here.
if sys.version_info >= (3, 10):
    PACKAGES_TO_TEST.append(
        {
            "name": "flow_data_sdk",
            "attributes": [
                "GQLClient",
                "WorkflowContext",
                "SDK_VERSION",
                "DEFAULT_ENDPOINT",
                "DEFAULT_AUTH_BASE_URL",
                "GQLAPIError",
            ],
            "description": "Autodesk Flow Data SDK (beta)",
        }
    )


class TestTankVendorImports(ShotgunTestBase):
    """Test importing third-party packages via tank_vendor namespace."""

    def test_direct_imports(self):
        """Test that all configured packages can be imported directly from tank_vendor."""
        for package_config in PACKAGES_TO_TEST:
            package_name = package_config["name"]
            expected_attrs = package_config["attributes"]

            with self.subTest(
                package=package_name, description=package_config["description"]
            ):
                # Import from tank_vendor namespace
                module = importlib.import_module(f"tank_vendor.{package_name}")

                # Verify module is not None
                self.assertIsNotNone(
                    module, f"Failed to import tank_vendor.{package_name}"
                )

                # Verify expected attributes exist
                for attr in expected_attrs:
                    self.assertTrue(
                        hasattr(module, attr),
                        f"tank_vendor.{package_name} missing attribute '{attr}'",
                    )

    def test_namespace_aliases(self):
        """Test that tank_vendor.* packages are aliased to direct imports."""
        for package_config in PACKAGES_TO_TEST:
            package_name = package_config["name"]

            with self.subTest(
                package=package_name, description=package_config["description"]
            ):
                # Import from both namespaces
                vendor_module = importlib.import_module(f"tank_vendor.{package_name}")
                direct_module = importlib.import_module(package_name)

                # Both imports should reference the same module object
                self.assertIs(
                    vendor_module,
                    direct_module,
                    f"tank_vendor.{package_name} is not aliased to {package_name}",
                )

    def test_submodule_import(self):
        """
        Test lazy import of submodules through tank_vendor namespace.

        This test verifies that the _TankVendorMetaFinder correctly handles
        nested/deep imports, not just top-level packages. For example:

        - Top-level: from tank_vendor import shotgun_api3  (handled by Step 2)
        - Nested: from tank_vendor.shotgun_api3.lib import httplib2  (handled by MetaFinder)

        The MetaFinder intercepts imports starting with "tank_vendor." and:
        1. Strips the "tank_vendor." prefix to get the real module name
        2. Imports the real module (e.g., "shotgun_api3.lib.httplib2")
        3. Creates an alias so both "shotgun_api3.lib.httplib2" and
           "tank_vendor.shotgun_api3.lib.httplib2" work

        This is called "lazy loading" because submodules aren't imported until
        they're actually needed, avoiding issues with incompatible code in
        packages that might not be used.
        """
        # Import a deeply nested submodule through tank_vendor namespace
        from tank_vendor.shotgun_api3.lib import httplib2

        # Should be importable and not None
        self.assertIsNotNone(httplib2)

        # Verify the module is actually usable (has expected functionality)
        self.assertTrue(hasattr(httplib2, "Http") or hasattr(httplib2, "__name__"))

    def test_sys_modules_registration(self):
        """Test that tank_vendor imports register in sys.modules correctly."""
        for package_config in PACKAGES_TO_TEST:
            package_name = package_config["name"]

            with self.subTest(
                package=package_name, description=package_config["description"]
            ):
                # Ensure module is imported
                importlib.import_module(f"tank_vendor.{package_name}")

                # Both names should exist in sys.modules
                self.assertIn(
                    package_name,
                    sys.modules,
                    f"{package_name} not found in sys.modules",
                )
                self.assertIn(
                    f"tank_vendor.{package_name}",
                    sys.modules,
                    f"tank_vendor.{package_name} not found in sys.modules",
                )

                # They should point to the same module
                self.assertIs(
                    sys.modules[package_name],
                    sys.modules[f"tank_vendor.{package_name}"],
                    f"sys.modules entries for {package_name} don't match",
                )

    def test_mock_patch_compatibility(self):
        """Test that mock.patch works with tank_vendor namespace."""
        # This is important for testing code that uses tank_vendor imports
        with mock.patch("tank_vendor.shotgun_api3.Shotgun") as mock_shotgun:
            from tank_vendor.shotgun_api3 import Shotgun

            # Should be the mocked class
            self.assertIs(Shotgun, mock_shotgun)


class TestTankVendorMetaFinder(ShotgunTestBase):
    """Test the _TankVendorMetaFinder import hook functionality."""

    def test_meta_finder_installed(self):
        """Test that the meta finder is installed in sys.meta_path."""
        import tank_vendor  # noqa: F401

        # Meta finder should be installed
        self.assertTrue(hasattr(sys, "_tank_vendor_meta_finder"))
        self.assertIn(sys._tank_vendor_meta_finder, sys.meta_path)

    def test_meta_finder_redirects_imports(self):
        """Test that the meta finder correctly redirects tank_vendor.* imports."""
        # Import a package through tank_vendor namespace
        # Import the same package directly
        from shotgun_api3 import Shotgun as DirectShotgun
        from tank_vendor.shotgun_api3 import Shotgun as VendorShotgun

        # They should be the exact same class
        self.assertIs(VendorShotgun, DirectShotgun)

    def test_meta_finder_handles_nonexistent_module(self):
        """Test that the meta finder handles nonexistent modules gracefully."""
        # Attempting to import a nonexistent module should raise ImportError
        with self.assertRaises(ImportError):
            from tank_vendor import nonexistent_module_xyz123  # noqa


class TestTankVendorMetaFinderAfterCoreSwap(ShotgunTestBase):
    """
    Test the finder once a CoreImportHandler is installed (SG-43592).

    Each test reproduces the order an older plugin core leaves behind: its
    CoreImportHandler is installed first, then this core installs the finder.
    """

    _PACKAGE = "tk_sg43592_dependency"

    def setUp(self):
        super().setUp()
        from tank.bootstrap.import_handler import CoreImportHandler
        from tank_vendor import _install_import_hook

        self._original_meta_path = sys.meta_path[:]
        self._original_finder = sys._tank_vendor_meta_finder
        self._original_sys_path = sys.path[:]

        core_python = os.path.dirname(os.path.dirname(tank.__file__))
        sys.meta_path.remove(self._original_finder)
        sys.meta_path.insert(0, CoreImportHandler(core_python))
        del sys._tank_vendor_meta_finder
        _install_import_hook()

        # A dependency installed in a regular folder, like a pip install.
        self._tmp_dir = tempfile.mkdtemp()
        package_dir = os.path.join(self._tmp_dir, self._PACKAGE)
        os.makedirs(package_dir)
        with open(os.path.join(package_dir, "__init__.py"), "w") as f:
            f.write("")
        with open(os.path.join(package_dir, "errors.py"), "w") as f:
            f.write("class DependencyError(Exception):\n    pass\n")
        sys.path.insert(0, self._tmp_dir)

    def tearDown(self):
        sys.meta_path[:] = self._original_meta_path
        sys._tank_vendor_meta_finder = self._original_finder
        sys.path[:] = self._original_sys_path
        for name in list(sys.modules):
            if name.split(".")[0] == self._PACKAGE or name.startswith(
                f"tank_vendor.{self._PACKAGE}"
            ):
                del sys.modules[name]
        vars(sys.modules["tank_vendor"]).pop(self._PACKAGE, None)
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
        super().tearDown()

    def test_dependency_in_folder_is_aliased_once(self):
        """Submodules of a folder dependency are aliased, not loaded twice."""
        vendor_errors = importlib.import_module(f"tank_vendor.{self._PACKAGE}.errors")
        real_errors = importlib.import_module(f"{self._PACKAGE}.errors")

        self.assertIs(vendor_errors, real_errors)
        self.assertIs(vendor_errors.DependencyError, real_errors.DependencyError)

    def test_defers_package_vendored_on_disk(self):
        """
        A package shipped in the current tank_vendor folder is left to the
        regular import, even when another core left a module with that name.
        """
        sys.modules["shotgun_authentication"] = types.ModuleType(
            "shotgun_authentication"
        )
        try:
            spec = sys._tank_vendor_meta_finder.find_spec(
                "tank_vendor.shotgun_authentication", None
            )
        finally:
            del sys.modules["shotgun_authentication"]

        self.assertIsNone(spec)


class TestUnloadVendorModules(ShotgunTestBase):
    """
    Test unloading another core's vendor zip packages on a core swap (SG-43592).
    """

    def setUp(self):
        super().setUp()
        import tank_vendor

        self._tank_vendor = tank_vendor
        self._original_meta_path = sys.meta_path[:]
        self._original_finder = sys._tank_vendor_meta_finder
        self._original_sys_path = sys.path[:]
        self._added_modules = []

        # The vendor zips of the core under test, which must stay loaded.
        self._own_zips = {
            zip_path
            for zip_path in map(
                tank_vendor._module_vendor_zip, list(sys.modules.values())
            )
            if zip_path
        }

        self._tmp_dir = tempfile.mkdtemp()
        self._other_zip = os.path.join(
            self._tmp_dir, "other_core", "requirements", "3.11", "pkgs.zip"
        )

    def tearDown(self):
        sys.meta_path[:] = self._original_meta_path
        sys._tank_vendor_meta_finder = self._original_finder
        sys.path[:] = self._original_sys_path
        for name in self._added_modules:
            sys.modules.pop(name, None)
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
        super().tearDown()

    def _add_module(self, name, *location):
        module = types.ModuleType(name)
        module.__file__ = os.path.join(*location)
        sys.modules[name] = module
        self._added_modules.append(name)
        return module

    def test_as_vendor_zip(self):
        """Only zips in a core's requirements or vendor_any folder are vendor zips."""
        vendor_any_zip = os.path.join(
            self._tmp_dir, "tank_vendor", "vendor_any", "shared.zip"
        )
        other_zip = os.path.join(self._tmp_dir, "lib", "python311.zip")

        self.assertEqual(
            self._tank_vendor._as_vendor_zip(self._other_zip),
            os.path.normcase(os.path.realpath(self._other_zip)),
        )
        self.assertEqual(
            self._tank_vendor._as_vendor_zip(
                os.path.join(self._other_zip, "yaml", "__init__.py")
            ),
            os.path.normcase(os.path.realpath(self._other_zip)),
        )
        self.assertEqual(
            self._tank_vendor._as_vendor_zip(vendor_any_zip),
            os.path.normcase(os.path.realpath(vendor_any_zip)),
        )
        self.assertIsNone(self._tank_vendor._as_vendor_zip(other_zip))
        self.assertIsNone(
            self._tank_vendor._as_vendor_zip(os.path.join(self._tmp_dir, "yaml.py"))
        )
        self.assertIsNone(self._tank_vendor._as_vendor_zip(None))

    def test_unloads_other_core_packages_only(self):
        """
        Packages from another core's vendor zip are unloaded, but the zip stays
        in sys.path. Host packages and stashed modules are kept.
        """
        self._add_module("tk_other_core_dep", self._other_zip, "tk_other_core_dep.py")
        self._add_module(
            "tank_vendor.tk_other_core_dep",
            self._other_zip,
            "tk_other_core_dep.py",
        )
        self._add_module(
            "core_swap_0_tank_vendor.tk_other_core_dep",
            self._other_zip,
            "tk_other_core_dep.py",
        )
        self._add_module("tk_host_dep", self._tmp_dir, "tk_host_dep.py")
        sys.path.insert(0, self._other_zip)

        self._tank_vendor._unload_vendor_modules(self._own_zips)

        self.assertNotIn("tk_other_core_dep", sys.modules)
        self.assertNotIn("tank_vendor.tk_other_core_dep", sys.modules)
        self.assertIn("core_swap_0_tank_vendor.tk_other_core_dep", sys.modules)
        self.assertIn("tk_host_dep", sys.modules)
        self.assertIn(self._other_zip, sys.path)
        self.assertIn("shotgun_api3", sys.modules)

    def test_keeps_packages_from_kept_zips(self):
        """Packages from the zips to keep stay loaded."""
        self._add_module("tk_other_core_dep", self._other_zip, "tk_other_core_dep.py")

        self._tank_vendor._unload_vendor_modules(
            self._own_zips | {self._tank_vendor._as_vendor_zip(self._other_zip)}
        )

        self.assertIn("tk_other_core_dep", sys.modules)

    def test_unloads_given_package_names_only(self):
        """
        Only the given packages are unloaded, like the ones a loading core ships.
        """
        self._add_module("tk_other_core_dep", self._other_zip, "tk_other_core_dep.py")
        self._add_module(
            "tk_other_core_shipped.lib",
            self._other_zip,
            "tk_other_core_shipped",
            "lib.py",
        )

        self._tank_vendor._unload_vendor_modules(
            self._own_zips, package_names={"tk_other_core_shipped"}
        )

        self.assertIn("tk_other_core_dep", sys.modules)
        self.assertNotIn("tk_other_core_shipped.lib", sys.modules)

    def test_disabled_by_environment_variable(self):
        """SHOTGUN_DISABLE_VENDOR_UNLOAD=1 keeps everything loaded."""
        self._add_module("tk_other_core_dep", self._other_zip, "tk_other_core_dep.py")

        with mock.patch.dict(os.environ, {"SHOTGUN_DISABLE_VENDOR_UNLOAD": "1"}):
            self._tank_vendor._unload_vendor_modules(self._own_zips)

        self.assertIn("tk_other_core_dep", sys.modules)

    def test_finder_unloads_when_tank_vendor_is_imported_again(self):
        """tank_vendor is only imported again after a core swap."""
        with mock.patch.object(
            self._tank_vendor, "_unload_vendor_modules"
        ) as unload_vendor_modules:
            spec = sys._tank_vendor_meta_finder.find_spec("tank_vendor", None)

        self.assertIsNone(spec)
        unload_vendor_modules.assert_called_once_with()

    def test_replaces_finder_from_older_core(self):
        """
        A finder installed by an older core, which does not unload vendored
        packages, is replaced by this core's finder.
        """

        class OlderFinder:
            def find_spec(self, fullname, path, target=None):
                return None

        older_finder = OlderFinder()
        sys.meta_path.remove(self._original_finder)
        sys.meta_path.insert(0, older_finder)
        sys._tank_vendor_meta_finder = older_finder

        self._tank_vendor._install_import_hook()

        self.assertNotIn(older_finder, sys.meta_path)
        self.assertIs(sys.meta_path[0], sys._tank_vendor_meta_finder)
        self.assertTrue(hasattr(sys._tank_vendor_meta_finder, "unload_vendor_modules"))

    def test_keeps_finder_that_unloads(self):
        """A finder that already unloads vendored packages is kept."""
        self._tank_vendor._install_import_hook()

        self.assertIs(sys._tank_vendor_meta_finder, self._original_finder)
        self.assertEqual(sys.meta_path, self._original_meta_path)


class TestTankVendorPackageLoading(ShotgunTestBase):
    """Test package loading and validation from pkgs.zip."""

    def test_packages_available(self):
        """Test that all configured packages are available from tank_vendor."""
        for package_config in PACKAGES_TO_TEST:
            package_name = package_config["name"]

            with self.subTest(
                package=package_name, description=package_config["description"]
            ):
                # Should be able to import from tank_vendor
                module = importlib.import_module(f"tank_vendor.{package_name}")
                self.assertIsNotNone(
                    module, f"Failed to import tank_vendor.{package_name}"
                )

    def test_package_attributes_accessible(self):
        """Test that imported packages have their expected attributes accessible."""
        for package_config in PACKAGES_TO_TEST:
            package_name = package_config["name"]
            expected_attrs = package_config["attributes"]

            with self.subTest(
                package=package_name, description=package_config["description"]
            ):
                module = importlib.import_module(f"tank_vendor.{package_name}")

                # Verify all expected attributes are accessible
                for attr in expected_attrs:
                    self.assertTrue(
                        hasattr(module, attr),
                        f"tank_vendor.{package_name} missing expected attribute '{attr}'",
                    )


class TestShotgunAPI3CertPatch(ShotgunTestBase):
    """Test the shotgun_api3 certificate patching functionality."""

    def test_cert_patch_applied(self):
        """Test that certificate path patching is applied to shotgun_api3."""
        import shotgun_api3

        # The _get_certs_file method should exist
        self.assertTrue(hasattr(shotgun_api3.Shotgun, "_get_certs_file"))

        # Method should be callable
        self.assertTrue(callable(shotgun_api3.Shotgun._get_certs_file))

    def test_cert_file_returns_path(self):
        """Test that _get_certs_file returns a valid path."""
        import shotgun_api3

        # Call the method to get certificate path
        cert_path = shotgun_api3.Shotgun._get_certs_file()

        # Should return a string path
        self.assertIsInstance(cert_path, str)
        self.assertTrue(len(cert_path) > 0)


class TestShotgunAPI3CertPatchPrecedence(ShotgunTestBase):
    """
    Test SHOTGUN_API_CACERTS precedence in the shotgun_api3 certs patch (SG-44256).

    Prior to this fix, _patch_shotgun_api3_certs() unconditionally returned the
    Core-extracted cacert.pem whenever ca_certs wasn't explicitly passed, silently
    ignoring the documented SHOTGUN_API_CACERTS environment variable. When the
    extracted cert lives on a slow network share, this made every cold ShotGrid
    connection pay a large one-time filesystem cost that a local cert copy avoids.

    These tests call _patch_shotgun_api3_certs() directly against a throwaway
    fake "pkgs.zip" layout so they can control both the extracted cert file and
    the environment variable without depending on the real build-time layout.
    """

    def setUp(self):
        super().setUp()

        import shotgun_api3
        from tank_vendor import _patch_shotgun_api3_certs

        self._shotgun_api3 = shotgun_api3
        self._patch_shotgun_api3_certs = _patch_shotgun_api3_certs

        # Snapshot the raw descriptor currently installed (already patched
        # once at module import time) so we can restore it after each test.
        # Reading via __dict__ (not attribute access) preserves the
        # staticmethod wrapper itself, rather than the plain function it
        # unwraps to -- restoring the unwrapped function directly would
        # turn _get_certs_file into a bound instance method for every
        # Shotgun() call afterward, breaking unrelated tests with a
        # "takes 0 to 1 positional arguments but 2 were given" TypeError.
        self._original_get_certs_file = shotgun_api3.Shotgun.__dict__["_get_certs_file"]

        # Build a fake pkgs.zip layout with an extracted cert file beside it:
        #   <tmp_dir>/pkgs.zip
        #   <tmp_dir>/certs/shotgun_api3/lib/certifi/cacert.pem
        self._tmp_dir = tempfile.mkdtemp()
        cert_dir = (
            pathlib.Path(self._tmp_dir) / "certs" / "shotgun_api3" / "lib" / "certifi"
        )
        cert_dir.mkdir(parents=True)
        self._extracted_cert_file = cert_dir / "cacert.pem"
        self._extracted_cert_file.write_text("fake extracted core cert")
        self._fake_zip_path = pathlib.Path(self._tmp_dir) / "pkgs.zip"

        self._env_patcher = mock.patch.dict(os.environ, {}, clear=False)
        self._env_patcher.start()
        os.environ.pop("SHOTGUN_API_CACERTS", None)

    def tearDown(self):
        self._env_patcher.stop()
        self._shotgun_api3.Shotgun._get_certs_file = self._original_get_certs_file
        shutil.rmtree(self._tmp_dir, ignore_errors=True)
        super().tearDown()

    def test_environment_override_takes_precedence_over_extracted_cert(self):
        """SHOTGUN_API_CACERTS should win over the Core-extracted cert."""
        local_cert = os.path.join(self._tmp_dir, "local-cacert.pem")
        os.environ["SHOTGUN_API_CACERTS"] = local_cert

        self._patch_shotgun_api3_certs(self._fake_zip_path)

        self.assertEqual(
            self._shotgun_api3.Shotgun._get_certs_file(),
            local_cert,
        )

    def test_falls_back_to_extracted_cert_when_env_var_unset(self):
        """With no override set, behavior is unchanged: use the extracted cert."""
        self.assertNotIn("SHOTGUN_API_CACERTS", os.environ)

        self._patch_shotgun_api3_certs(self._fake_zip_path)

        self.assertEqual(
            self._shotgun_api3.Shotgun._get_certs_file(),
            str(self._extracted_cert_file),
        )

    def test_falls_back_to_extracted_cert_when_env_var_empty(self):
        """An empty SHOTGUN_API_CACERTS is treated the same as unset."""
        os.environ["SHOTGUN_API_CACERTS"] = ""

        self._patch_shotgun_api3_certs(self._fake_zip_path)

        self.assertEqual(
            self._shotgun_api3.Shotgun._get_certs_file(),
            str(self._extracted_cert_file),
        )

    def test_explicit_ca_certs_argument_still_takes_top_precedence(self):
        """An explicit ca_certs argument outranks both the env var and the extracted cert."""
        os.environ["SHOTGUN_API_CACERTS"] = os.path.join(
            self._tmp_dir, "local-cacert.pem"
        )

        self._patch_shotgun_api3_certs(self._fake_zip_path)

        explicit_cert = "/some/explicit/cert.pem"
        self.assertEqual(
            self._shotgun_api3.Shotgun._get_certs_file(explicit_cert),
            explicit_cert,
        )


@unittest.skipIf(
    sys.version_info < (3, 10),
    "Flow Data SDK requires Python 3.10+ (uses types.UnionType / typing.TypeAlias)",
)
class TestFlowDataSDK(ShotgunTestBase):
    """Test the Flow Data SDK loaded from requirements/any/."""

    def test_submodule_import(self):
        """Lazy meta-finder resolves nested imports inside the shared zip."""
        from tank_vendor.flow_data_sdk.base import client
        from tank_vendor.flow_data_sdk.base.exceptions import GQLAPIError

        self.assertTrue(hasattr(client, "BaseGQLClient"))
        self.assertIsNotNone(GQLAPIError)

    def test_sdk_version_resolved_from_dist_info(self):
        """
        Canary: SDK_VERSION must NOT fall back to 'local_dev'.

        flow_data_sdk/base/_version.py resolves SDK_VERSION via
        importlib.metadata, which only succeeds when the SDK's .dist-info
        directory was preserved in the shared zip. If this fails, the shared
        zip in requirements/any/ is missing its .dist-info.
        """
        from tank_vendor import flow_data_sdk

        self.assertNotEqual(
            flow_data_sdk.SDK_VERSION,
            "local_dev",
            "SDK_VERSION fell back to 'local_dev' — the shared zip is "
            "missing .dist-info.",
        )
        self.assertRegex(
            flow_data_sdk.SDK_VERSION,
            r"^\d+\.\d+",
            "SDK_VERSION is not a PEP 440 version",
        )

    def test_dist_info_via_importlib_metadata(self):
        """importlib.metadata sees the same version as the SDK reports."""
        from importlib.metadata import version

        from tank_vendor import flow_data_sdk

        self.assertEqual(version("flow-data-sdk"), flow_data_sdk.SDK_VERSION)


if __name__ == "__main__":
    unittest.main()
