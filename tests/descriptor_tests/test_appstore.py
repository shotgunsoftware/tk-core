# Copyright (c) 2016 Shotgun Software Inc.
#
# CONFIDENTIAL AND PROPRIETARY
#
# This work is provided "AS IS" and subject to the Shotgun Pipeline Toolkit
# Source Code License included in this distribution package. See LICENSE.
# By accessing, using, copying or modifying this work you indicate your
# agreement to the Shotgun Pipeline Toolkit Source Code License. All rights
# not expressly granted therein are reserved by Shotgun Software Inc.

"""
Unit tests tank updates.
"""

import json
import os

import sgtk
from sgtk.descriptor import Descriptor, create_descriptor
from tank_test.tank_test_base import (
    ShotgunTestBase,
    mock,
    setUpModule,  # noqa
)


class TestAppStoreLabels(ShotgunTestBase):
    """
    Tests the app store io descriptor
    """

    def setUp(self):
        """
        Clear cached appstore connection
        """
        super().setUp()

        # work around the app store connection lookup loops to just use std mockgun instance to mock the app store
        self._get_app_store_key_from_shotgun_mock = mock.patch(
            "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore._IODescriptorAppStore__create_sg_app_store_connection",
            return_value=(self.mockgun, None),
        )
        self._get_app_store_key_from_shotgun_mock.start()
        self.addCleanup(self._get_app_store_key_from_shotgun_mock.stop)

    @mock.patch("tank_vendor.shotgun_api3.lib.mockgun.Shotgun.find_one")
    @mock.patch("tank_vendor.shotgun_api3.lib.mockgun.Shotgun.find")
    def test_label_support(self, find_mock, find_one_mock):
        """
        Tests the label syntax and that it restricts versions correctly
        """

        def find_one_mock_impl(*args, **kwargs):
            """
            The app store implementation will call this once to resolve the main
            app as part of retrieving latest.
            Expected form:

            args: (
                'CustomNonProjectEntity13',
                [['sg_system_name', 'is', 'tk-framework-main']],
                ['id', 'sg_system_name', 'sg_status_list', 'sg_deprecation_message']
                )
            kwargs: {}
            """
            # ensure that input is what we expected
            self.assertEqual(kwargs, {})
            self.assertEqual(
                args,
                (
                    "CustomNonProjectEntity13",
                    [["sg_system_name", "is", "tk-framework-main"]],
                    [
                        "id",
                        "sg_system_name",
                        "sg_status_list",
                        "sg_deprecation_message",
                    ],
                ),
            )

            return {
                "type": "CustomNonProjectEntity13",
                "id": 1234,
                "sg_system_name": "tk-framework-main",
                "sg_status_list": "prod",
                "sg_deprecation_message": None,
            }

        def find_mock_impl(*args, **kwargs):
            """
            The find call to get app store versions will arrive here as a consequence
            of the find_latest_version call.
            Expected form:

            args: ('CustomNonProjectEntity09',)
            kwargs: {
                'fields': [
                    'id', 'code', 'sg_status_list', 'description', 'tags', 'sg_detailed_release_notes',
                    'sg_documentation', 'sg_payload'
                ],
                'limit': 1,
                'order': [{'direction': 'desc', 'field_name': 'created_at'}],
                'filters': [['sg_status_list', 'is_not', 'rev'], ['sg_status_list', 'is_not', 'bad'],
                            ['sg_tank_framework', 'is', {'sg_status_list': 'prod', 'type': 'CustomNonProjectEntity13', 'id': 1234,
               'sg_system_name': 'tk-framework-main',
               'sg_deprecation_message': None}]]
            }
            """
            self.assertEqual(args, ("CustomNonProjectEntity09",))

            # app store is trying to be smart about bandwidth depending on queries, so limit may vary.
            kwargs["limit"] = None

            self.assertEqual(
                kwargs,
                {
                    "fields": [
                        "id",
                        "code",
                        "sg_status_list",
                        "description",
                        "tags",
                        "sg_detailed_release_notes",
                        "sg_documentation",
                        "sg_payload",
                    ],
                    "limit": None,
                    "order": [{"direction": "desc", "field_name": "created_at"}],
                    "filters": [
                        ["sg_status_list", "is_not", "rev"],
                        ["sg_status_list", "is_not", "bad"],
                        [
                            "sg_tank_framework",
                            "is",
                            {
                                "sg_status_list": "prod",
                                "type": "CustomNonProjectEntity13",
                                "id": 1234,
                                "sg_system_name": "tk-framework-main",
                                "sg_deprecation_message": None,
                            },
                        ],
                    ],
                },
            )

            return_data = []

            return_data.append(
                {
                    "type": "CustomNonProjectEntity09",
                    "id": 1,
                    "code": "v1.0.1",
                    "tags": [
                        {"id": 1, "name": "2017.*", "type": "Tag"},
                        {"id": 2, "name": "2016.*", "type": "Tag"},
                    ],
                    "sg_status_list": "prod",
                    "description": "dummy",
                    "sg_detailed_release_notes": "dummy",
                    "sg_documentation": "dummy",
                    "sg_payload": {},
                }
            )

            return_data.append(
                {
                    "type": "CustomNonProjectEntity09",
                    "id": 2,
                    "code": "v2.0.1",
                    "tags": [{"id": 1, "name": "2017.*", "type": "Tag"}],
                    "sg_status_list": "prod",
                    "description": "dummy",
                    "sg_detailed_release_notes": "dummy",
                    "sg_documentation": "dummy",
                    "sg_payload": {},
                }
            )

            return_data.append(
                {
                    "type": "CustomNonProjectEntity09",
                    "id": 3,
                    "code": "v3.0.1",
                    "tags": [{"id": 3, "name": "2018.*", "type": "Tag"}],
                    "sg_status_list": "prod",
                    "description": "dummy",
                    "sg_detailed_release_notes": "dummy",
                    "sg_documentation": "dummy",
                    "sg_payload": {},
                }
            )

            # return it in desc/reverse order, e.g. higher versions last, as requested by the API call
            return return_data[::-1]

        find_mock.side_effect = find_mock_impl
        find_one_mock.side_effect = find_one_mock_impl

        # no label
        desc = create_descriptor(
            None,
            Descriptor.FRAMEWORK,
            {"name": "tk-framework-main", "version": "v1.0.0", "type": "app_store"},
        )
        self.assertEqual(
            desc.get_uri(),
            "sgtk:descriptor:app_store?name=tk-framework-main&version=v1.0.0",
        )
        desc2 = desc.find_latest_version()
        self.assertEqual(
            desc2.get_uri(),
            "sgtk:descriptor:app_store?name=tk-framework-main&version=v3.0.1",
        )

        # i am version 2016.3.45 so i am only getting 1.0.1
        desc = create_descriptor(
            None,
            Descriptor.FRAMEWORK,
            {
                "name": "tk-framework-main",
                "version": "v1.0.0",
                "type": "app_store",
                "label": "2016.3.45",
            },
        )
        self.assertEqual(
            desc.get_uri(),
            "sgtk:descriptor:app_store?label=2016.3.45&name=tk-framework-main&version=v1.0.0",
        )
        desc2 = desc.find_latest_version()
        self.assertEqual(
            desc2.get_uri(),
            "sgtk:descriptor:app_store?label=2016.3.45&name=tk-framework-main&version=v1.0.1",
        )

        # i am version 2017.3.45 so i am getting 2.0.1
        desc = create_descriptor(
            None,
            Descriptor.FRAMEWORK,
            {
                "name": "tk-framework-main",
                "version": "v1.0.0",
                "type": "app_store",
                "label": "2017.3.45",
            },
        )
        self.assertEqual(
            desc.get_uri(),
            "sgtk:descriptor:app_store?label=2017.3.45&name=tk-framework-main&version=v1.0.0",
        )
        desc2 = desc.find_latest_version()
        self.assertEqual(
            desc2.get_uri(),
            "sgtk:descriptor:app_store?label=2017.3.45&name=tk-framework-main&version=v2.0.1",
        )

        # i am version 2018.3.45 so i am getting 3.0.1
        desc = create_descriptor(
            None,
            Descriptor.FRAMEWORK,
            {
                "name": "tk-framework-main",
                "version": "v1.0.0",
                "type": "app_store",
                "label": "2018.3.45",
            },
        )
        self.assertEqual(
            desc.get_uri(),
            "sgtk:descriptor:app_store?label=2018.3.45&name=tk-framework-main&version=v1.0.0",
        )
        desc2 = desc.find_latest_version()
        self.assertEqual(
            desc2.get_uri(),
            "sgtk:descriptor:app_store?label=2018.3.45&name=tk-framework-main&version=v3.0.1",
        )


class TestAppStoreConnectivity(ShotgunTestBase):
    """
    Tests the app store io descriptor
    """

    def _create_test_descriptor(self):
        sg = self.mockgun
        root = os.path.join(self.project_root, "cache_root")

        return sgtk.descriptor.create_descriptor(
            sg,
            sgtk.descriptor.Descriptor.APP,
            {"type": "app_store", "version": "v1.1.1", "name": "tk-bundle"},
            bundle_cache_root_override=root,
        )

    def _helper_test_disabling_access_to_app_store(self, mock, expect_call):

        # Validate initial state
        self.assertEqual(mock.call_count, 0)

        # Create descriptor and check for remote access
        # which creates an app store connection
        d = self._create_test_descriptor()
        self.assertIsNotNone(d)
        d.has_remote_access()

        if expect_call:
            mock.assert_called()
        else:
            mock.assert_not_called()

        mock.reset_mock()
        self.assertEqual(mock.call_count, 0)

    @mock.patch("tank_vendor.shotgun_api3.Shotgun")
    @mock.patch("urllib.request.urlopen")
    def test_disabling_access_to_app_store(self, urlopen_mock, shotgun_mock):
        """
        Tests that we can prevent connection to the app store based on usage
        of the `SHOTGUN_DISABLE_APPSTORE_ACCESS` environment variable.
        """

        def urlopen_mock_impl(*args, **kwargs):
            """
            Necessary mock so we can pass beyond:
            - `
                - `appstore.IODescriptorAppStore.__create_sg_app_store_connection()`
                    - appstore.IODescriptorAppStore.__get_app_store_key_from_shotgun()`

            Otherwise the code would always cause an exception that is caught by the
            the `appstore.IODescriptorAppStore.has_remote_access()` except statement
            which causes the method to return False all of the time which then
            prevents execution of the code of interest.
            """

            class MockResponse:
                """
                Custom mocked response to allow successful execution of the
                `appstore.IODescriptorAppStore.__get_app_store_key_from_shotgun()` method.
                """

                def __init__(self, json_data, status_code):
                    self.json_data = json.JSONEncoder().encode(json_data)
                    self.status_code = status_code

                def read(self):
                    return str(self.json_data)

            uri = args[0]
            if uri == "http://unit_test_mock_sg/api3/sgtk_install_script":
                return MockResponse(
                    {
                        "script_name": "bogus_script_name",
                        "script_key": "bogus_script_key",
                    },
                    200,
                )

            return MockResponse(None, 404)

        def shotgun_mock_impl(*args, **kwargs):
            """
            Mocking up shotgun_api3.Shotgun() constructor.
            We're not really interested in mocking what it does as much as
            verifying whether or not an instance is created from calling the
            `appstore.IODescriptorAppStore.has_remote_access()` method.
            """
            pass

        shotgun_mock.side_effect = shotgun_mock_impl
        urlopen_mock.side_effect = urlopen_mock_impl

        # NOTE: We're not using the tank.descriptor.constants.DISABLE_APPSTORE_ACCESS_ENV_VAR
        # constant so we can independently tests that the name of the used environment
        # variable did not change.
        env_var_name = "SHOTGUN_DISABLE_APPSTORE_ACCESS"

        # Test without the environment variable being present
        # First we delete it from environ
        if env_var_name in os.environ:
            del os.environ[env_var_name]
        self._helper_test_disabling_access_to_app_store(shotgun_mock, True)

        # Test present inactive
        os.environ[env_var_name] = "0"
        self._helper_test_disabling_access_to_app_store(shotgun_mock, True)

        # Test present active
        os.environ[env_var_name] = "1"
        self._helper_test_disabling_access_to_app_store(shotgun_mock, False)

        # Test present inactive (again)
        os.environ[env_var_name] = "0"
        self._helper_test_disabling_access_to_app_store(shotgun_mock, True)


class TestAppStorePythonVersionCompatibility(ShotgunTestBase):
    """
    Tests the minimum_python_version compatibility checking in app store descriptors
    """

    def setUp(self):
        """
        Clear cached appstore connection and setup mocks
        """
        super().setUp()

        # Mock the app store connection
        self._get_app_store_key_from_shotgun_mock = mock.patch(
            "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore._IODescriptorAppStore__create_sg_app_store_connection",
            return_value=(self.mockgun, None),
        )
        self._get_app_store_key_from_shotgun_mock.start()
        self.addCleanup(self._get_app_store_key_from_shotgun_mock.stop)

    def _create_test_descriptor(self):
        """Helper to create a test descriptor"""
        return create_descriptor(
            None,
            Descriptor.APP,
            {"name": "tk-framework-testapp", "version": "v1.0.0", "type": "app_store"},
        )

    @mock.patch("sys.version_info", new=(3, 9, 0))
    def test_check_minimum_python_version_blocks_incompatible(self):
        """
        Test that _check_minimum_python_version correctly identifies incompatible versions
        """
        desc = self._create_test_descriptor()
        io_desc = desc._io_descriptor

        # Manifest requiring Python 3.10 should be incompatible with Python 3.9
        self.assertFalse(
            io_desc._check_minimum_python_version({"minimum_python_version": "3.10"})
        )

        # Manifest requiring Python 3.7 should be compatible with Python 3.9
        self.assertTrue(
            io_desc._check_minimum_python_version({"minimum_python_version": "3.7"})
        )

        # Manifest without requirement should be compatible
        self.assertTrue(io_desc._check_minimum_python_version({}))

    @mock.patch("sys.version_info", new=(3, 11, 0))
    def test_check_minimum_python_version_allows_compatible(self):
        """
        Test that _check_minimum_python_version correctly identifies compatible versions
        """
        desc = self._create_test_descriptor()
        io_desc = desc._io_descriptor

        # Manifest requiring Python 3.10 should be compatible with Python 3.11
        self.assertTrue(
            io_desc._check_minimum_python_version({"minimum_python_version": "3.10"})
        )

        # Manifest requiring Python 3.11 should be compatible with Python 3.11
        self.assertTrue(
            io_desc._check_minimum_python_version({"minimum_python_version": "3.11"})
        )

        # Manifest requiring Python 3.12 should NOT be compatible with Python 3.11
        self.assertFalse(
            io_desc._check_minimum_python_version({"minimum_python_version": "3.12"})
        )

    def test_check_minimum_python_version_handles_invalid_types(self):
        """
        Test that _check_minimum_python_version handles invalid minimum_python_version types gracefully
        """
        desc = self._create_test_descriptor()
        io_desc = desc._io_descriptor

        # Non-string types should be treated as compatible (defensive)
        self.assertTrue(
            io_desc._check_minimum_python_version({"minimum_python_version": 3.10})
        )

        # None should be compatible
        self.assertTrue(
            io_desc._check_minimum_python_version({"minimum_python_version": None})
        )

        # Empty string should be compatible
        self.assertTrue(
            io_desc._check_minimum_python_version({"minimum_python_version": ""})
        )

    @mock.patch("sys.version_info", new=(3, 10, 0))
    @mock.patch("tank_vendor.shotgun_api3.lib.mockgun.Shotgun.find_one")
    @mock.patch("tank_vendor.shotgun_api3.lib.mockgun.Shotgun.find")
    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.exists_local"
    )
    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.download_local"
    )
    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.get_manifest"
    )
    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore._find_compatible_cached_version"
    )
    def test_python_310_selects_version_requiring_39(
        self,
        mock_find_cached,
        mock_get_manifest,
        mock_download,
        mock_exists,
        find_mock,
        find_one_mock,
    ):
        """
        End-to-end test: Python 3.11 DOES select a component version requiring Python 3.9
        when calling find_latest_version(). This demonstrates the positive case where the
        current Python version meets the minimum requirement.
        """

        def find_one_mock_impl(*args, **kwargs):
            return {
                "type": "CustomNonProjectEntity13",
                "id": 1234,
                "sg_system_name": "tk-multi-testapp",
                "sg_status_list": "prod",
                "sg_deprecation_message": None,
            }

        def find_mock_impl(*args, **kwargs):
            # Return only v2.0.0 - simulating latest version from App Store
            # The Python version requirement is read from the manifest via get_manifest()
            return [
                {
                    "type": "CustomNonProjectEntity09",
                    "id": 2,
                    "code": "v2.0.0",
                    "tags": [],
                    "sg_status_list": "prod",
                    "description": "Version requiring Python 3.9",
                    "sg_detailed_release_notes": "Requires Python 3.9+",
                    "sg_documentation": "dummy",
                    "sg_payload": {},
                },
            ]

        find_mock.side_effect = find_mock_impl
        find_one_mock.side_effect = find_one_mock_impl

        # Mock that v2.0.0 exists locally (to read its manifest)
        mock_exists.return_value = True
        # No need to download
        mock_download.return_value = None
        # Mock manifest showing v2.0.0 requires Python 3.9
        mock_get_manifest.return_value = {"minimum_python_version": "3.9"}
        # Mock cache search returns None - no compatible version in cache
        mock_find_cached.return_value = None

        # Create descriptor
        desc = self._create_test_descriptor()

        # With Python 3.11, find_latest_version() should successfully return v2.0.0
        # because Python 3.11 >= Python 3.9 (minimum requirement)
        latest_desc = desc.find_latest_version()

        # Should select v2.0.0 since Python 3.11 meets the minimum requirement of 3.9
        self.assertEqual(latest_desc.get_version(), "v2.0.0")
        # Verify cache search was NOT called because Python 3.11 is compatible
        mock_find_cached.assert_not_called()


@mock.patch("sys.version_info", new=(3, 9, 0))
class TestAppStoreLatestCompatibleConfig(ShotgunTestBase):
    """
    SG-45301: when resolving the latest version of a configuration, only use a
    version compatible with the current Python, searching every App Store
    version and not only the cached ones.
    """

    def setUp(self):
        super().setUp()

        patcher = mock.patch(
            "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore."
            "_IODescriptorAppStore__create_sg_app_store_connection",
            return_value=(self.mockgun, None),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        patcher = mock.patch(
            "tank_vendor.shotgun_api3.lib.mockgun.Shotgun.find_one",
            return_value={
                "type": "CustomNonProjectEntity07",
                "id": 1234,
                "sg_system_name": "tk-config-testbasic",
                "sg_status_list": "prod",
                "sg_deprecation_message": None,
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        patcher = mock.patch("tank_vendor.shotgun_api3.lib.mockgun.Shotgun.find")
        self.find_mock = patcher.start()
        self.addCleanup(patcher.stop)

        # Manifest of each version, by version string. Versions missing from
        # this dictionary have no requirements.
        self.manifests = {}

        patcher = mock.patch(
            "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore."
            "_get_version_manifest",
            side_effect=lambda version: self.manifests.get(version, {}),
        )
        self._manifest_patcher = patcher
        self.get_manifest_mock = patcher.start()
        self.addCleanup(patcher.stop)

    def _set_app_store_versions(self, *versions):
        """
        Mock the App Store version records, newest first.
        """
        self.find_mock.return_value = [
            {
                "type": "CustomNonProjectEntity08",
                "id": index,
                "code": version,
                "tags": [],
                "sg_status_list": "prod",
                "description": "",
                "sg_detailed_release_notes": "",
                "sg_documentation": "",
                "sg_payload": {},
            }
            for index, version in enumerate(versions)
        ]

    def _resolve(self, descriptor_dict=None, constraint_pattern=None):
        """
        Resolve the test configuration like the bootstrap resolver does: the
        latest version is only resolved when the descriptor has no version.

        :returns: Version string of the resolved descriptor.
        """
        descriptor_dict = descriptor_dict or {
            "name": "tk-config-testbasic",
            "type": "app_store",
        }
        desc = create_descriptor(
            None,
            Descriptor.CONFIG,
            descriptor_dict,
            resolve_latest="version" not in descriptor_dict,
        )
        if constraint_pattern:
            desc = desc.find_latest_version(constraint_pattern)
        return desc.get_version()

    def test_latest_compatible_is_used(self):
        """
        The latest version is used when it is compatible, checking it only.
        """
        self._set_app_store_versions("v2.0.0", "v1.0.0")
        self.manifests["v2.0.0"] = {"minimum_python_version": "3.9"}

        self.assertEqual(self._resolve(), "v2.0.0")
        self.get_manifest_mock.assert_called_once_with("v2.0.0")

    def test_all_app_store_versions_are_requested(self):
        """
        Every App Store version is requested, not only the latest one.
        """
        self._set_app_store_versions("v2.0.0")

        self._resolve()

        self.assertEqual(self.find_mock.call_args.kwargs["limit"], 0)

    def test_latest_incompatible_falls_back_to_older_version(self):
        """
        The latest compatible version is used when newer ones require a newer
        Python, even if none of them is cached.
        """
        self._set_app_store_versions("v3.0.0", "v2.1.0", "v2.0.0", "v1.0.0")
        self.manifests["v3.0.0"] = {"minimum_python_version": "3.11"}
        self.manifests["v2.1.0"] = {"minimum_python_version": "3.10"}
        self.manifests["v2.0.0"] = {"minimum_python_version": "3.9"}

        self.assertEqual(self._resolve(), "v2.0.0")
        self.assertEqual(
            [c.args[0] for c in self.get_manifest_mock.call_args_list],
            ["v3.0.0", "v2.1.0", "v2.0.0"],
        )

    def test_fallback_skips_prereleases(self):
        """
        When falling back to an older version, prereleases are skipped even if
        they were created after the latest compatible release.
        """
        self._set_app_store_versions("v1.8.0", "v1.7.9-alpha1", "v1.7.8.1", "v1.7.8")
        self.manifests["v1.8.0"] = {"minimum_python_version": "3.10"}
        self.manifests["v1.7.8.1"] = {"minimum_python_version": "3.10"}

        self.assertEqual(self._resolve(), "v1.7.8")
        self.assertEqual(
            [c.args[0] for c in self.get_manifest_mock.call_args_list],
            ["v1.8.0", "v1.7.8.1", "v1.7.8"],
        )

    def test_latest_prerelease_is_used_when_compatible(self):
        """
        The latest record is used even if it is a prerelease, as before.
        """
        self._set_app_store_versions("v1.8.0-rc1", "v1.7.9")

        self.assertEqual(self._resolve(), "v1.8.0-rc1")

    def test_no_compatible_version_raises(self):
        """
        A clear error is raised when no version is compatible, instead of
        using an incompatible version.
        """
        self._set_app_store_versions("v2.0.0", "v1.0.0")
        self.manifests["v2.0.0"] = {"minimum_python_version": "3.11"}
        self.manifests["v1.0.0"] = {"minimum_python_version": "3.10"}

        with self.assertRaisesRegex(
            sgtk.descriptor.TankDescriptorError,
            r"compatible with Python 3\.9\.0.*latest version, v2\.0\.0, "
            r"requires Python 3\.11",
        ):
            self._resolve()

    def test_constraint_pattern_uses_latest_compatible_match(self):
        """
        With a version pattern, the best compatible version matching the
        pattern is used.
        """
        self._set_app_store_versions("v2.0.0", "v1.2.0", "v1.1.0", "v1.0.0")
        self.manifests["v1.2.0"] = {"minimum_python_version": "3.10"}

        version = self._resolve(
            descriptor_dict={
                "name": "tk-config-testbasic",
                "version": "v1.0.0",
                "type": "app_store",
            },
            constraint_pattern="v1.x.x",
        )

        self.assertEqual(version, "v1.1.0")
        self.assertEqual(
            [c.args[0] for c in self.get_manifest_mock.call_args_list],
            ["v1.2.0", "v1.1.0"],
        )

    def test_fork_pattern_falls_back_past_unforked_versions(self):
        """
        With a fork pattern, an unforked version left after removing an
        incompatible fork does not break the fallback.
        """
        self._set_app_store_versions("v1.3.1.1", "v1.3.1", "v1.2.0.1")
        self.manifests["v1.3.1.1"] = {"minimum_python_version": "3.10"}

        version = self._resolve(
            descriptor_dict={
                "name": "tk-config-testbasic",
                "version": "v1.0.0",
                "type": "app_store",
            },
            constraint_pattern="v1.x.x.x",
        )

        self.assertEqual(version, "v1.2.0.1")
        self.assertEqual(
            [c.args[0] for c in self.get_manifest_mock.call_args_list],
            ["v1.3.1.1", "v1.2.0.1"],
        )

    def test_constraint_pattern_without_compatible_match_raises(self):
        """
        The error names the pattern when no matching version is compatible.
        """
        self._set_app_store_versions("v2.0.0", "v1.0.0")
        self.manifests["v1.0.0"] = {"minimum_python_version": "3.10"}

        with self.assertRaisesRegex(
            sgtk.descriptor.TankDescriptorError,
            r"matching the pattern 'v1\.x\.x' compatible with Python",
        ):
            self._resolve(
                descriptor_dict={
                    "name": "tk-config-testbasic",
                    "version": "v1.0.0",
                    "type": "app_store",
                },
                constraint_pattern="v1.x.x",
            )

    def test_wildcard_pattern_ignores_prereleases_in_fallback(self):
        """
        With a pattern such as vx.x.x, a prerelease left after removing an
        incompatible release does not break the fallback: the clear error is
        raised.
        """
        self._set_app_store_versions("v2.0.0", "v2.0.0-alpha1")
        self.manifests["v2.0.0"] = {"minimum_python_version": "3.10"}

        with self.assertRaisesRegex(
            sgtk.descriptor.TankDescriptorError,
            r"matching the pattern 'vx\.x\.x' compatible with Python",
        ):
            self._resolve(
                descriptor_dict={
                    "name": "tk-config-testbasic",
                    "version": "v1.0.0",
                    "type": "app_store",
                },
                constraint_pattern="vx.x.x",
            )
        self.get_manifest_mock.assert_called_once_with("v2.0.0")

    def test_constraint_pattern_without_match_raises(self):
        """
        No version matching the pattern keeps the existing error.
        """
        self._set_app_store_versions("v2.0.0")

        with self.assertRaisesRegex(
            sgtk.descriptor.TankDescriptorError,
            r"does not have a version matching the pattern 'v1\.x\.x'",
        ):
            self._resolve(
                descriptor_dict={
                    "name": "tk-config-testbasic",
                    "version": "v1.0.0",
                    "type": "app_store",
                },
                constraint_pattern="v1.x.x",
            )

    def test_unreadable_manifest_uses_version(self):
        """
        If the requirements of a version can't be read, the version is used,
        as before this check existed.
        """
        self._set_app_store_versions("v2.0.0", "v1.0.0")
        self.get_manifest_mock.side_effect = sgtk.descriptor.TankDescriptorError(
            "download failed"
        )

        self.assertEqual(self._resolve(), "v2.0.0")

    def test_explicit_version_is_not_filtered(self):
        """
        A configuration with an explicit version is used as is.
        """
        self._set_app_store_versions("v2.0.0", "v1.0.0")
        self.manifests["v1.0.0"] = {"minimum_python_version": "3.11"}

        version = self._resolve(
            descriptor_dict={
                "name": "tk-config-testbasic",
                "version": "v1.0.0",
                "type": "app_store",
            }
        )

        self.assertEqual(version, "v1.0.0")
        self.find_mock.assert_not_called()
        self.get_manifest_mock.assert_not_called()

    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.get_manifest",
        return_value={"minimum_python_version": "3.9"},
    )
    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.download_local"
    )
    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.exists_local",
        return_value=False,
    )
    def test_get_version_manifest_downloads_missing_version(
        self, exists_mock, download_mock, manifest_mock
    ):
        """
        A version missing from the bundle cache is downloaded to read its
        manifest.
        """
        self._manifest_patcher.stop()
        desc = create_descriptor(
            None,
            Descriptor.CONFIG,
            {"name": "tk-config-testbasic", "version": "v1.0.0", "type": "app_store"},
        )

        manifest = desc._io_descriptor._get_version_manifest("v2.0.0")

        self.assertEqual(manifest, {"minimum_python_version": "3.9"})
        download_mock.assert_called_once_with()

    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.get_manifest",
        return_value={},
    )
    @mock.patch(
        "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore.exists_local",
        autospec=True,
        return_value=True,
    )
    def test_get_version_manifest_keeps_label(self, exists_mock, manifest_mock):
        """
        The version whose manifest is read keeps the label of the descriptor
        being resolved.
        """
        self._manifest_patcher.stop()
        desc = create_descriptor(
            None,
            Descriptor.CONFIG,
            {
                "name": "tk-config-testbasic",
                "version": "v1.0.0",
                "label": "v2024",
                "type": "app_store",
            },
        )

        desc._io_descriptor._get_version_manifest("v2.0.0")

        (version_desc,) = exists_mock.call_args.args
        self.assertEqual(version_desc.get_version(), "v2.0.0")
        self.assertEqual(version_desc._label, "v2024")


class TestAppStoreMetadataCache(ShotgunTestBase):
    """
    SG-46278 / PSIRT-3972: the app store metadata cache must be stored as
    data-only JSON (``.cached_metadata.json``) and never as a pickle, so a
    crafted cache file in a shared bundle cache cannot execute code when it is
    loaded.
    """

    def setUp(self):
        super().setUp()
        self._conn_mock = mock.patch(
            "tank.descriptor.io_descriptor.appstore.IODescriptorAppStore."
            "_IODescriptorAppStore__create_sg_app_store_connection",
            return_value=(self.mockgun, None),
        )
        self._conn_mock.start()
        self.addCleanup(self._conn_mock.stop)

    def _io_descriptor(self):
        desc = create_descriptor(
            None,
            Descriptor.FRAMEWORK,
            {"name": "tk-framework-main", "version": "v1.0.0", "type": "app_store"},
        )
        return desc._io_descriptor

    def _load(self, io_desc, path):
        # The method is name-mangled (double underscore); call it explicitly.
        return io_desc._IODescriptorAppStore__load_cached_app_store_metadata(path)

    def test_metadata_cache_is_json(self):
        """
        The cache is written as JSON and reads back unchanged.
        """
        io_desc = self._io_descriptor()
        path = os.path.join(self.tank_temp, "appstore_bundle")
        os.makedirs(path, exist_ok=True)

        bundle_data = {"id": 1234, "sg_system_name": "tk-framework-main"}
        version_data = {"id": 1, "code": "v1.0.0", "tags": []}

        # Write the cache via the pre-fetched-data path (no SG connection).
        io_desc._IODescriptorAppStore__refresh_metadata(
            path, sg_bundle_data=bundle_data, sg_version_data=version_data
        )

        cache_file = os.path.join(path, ".cached_metadata.json")
        self.assertTrue(os.path.exists(cache_file))
        with open(cache_file, "r", encoding="utf-8") as fh:
            on_disk = json.load(fh)
        self.assertEqual(on_disk["sg_bundle_data"], bundle_data)
        self.assertEqual(on_disk["sg_version_data"], version_data)

        loaded = self._load(io_desc, path)
        self.assertEqual(loaded["sg_version_data"], version_data)

    def test_legacy_pickle_metadata_is_ignored(self):
        """
        A leftover legacy ``.cached_metadata.pickle`` must never be read.
        """
        import pickle as _stdlib_pickle

        io_desc = self._io_descriptor()
        path = os.path.join(self.tank_temp, "appstore_bundle_legacy")
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, ".cached_metadata.pickle"), "wb") as fh:
            _stdlib_pickle.dump({"sg_version_data": {"evil": True}}, fh)

        self.assertEqual(self._load(io_desc, path), {})

    def test_corrupt_metadata_cache_is_ignored(self):
        """
        An unreadable JSON cache is treated as a miss, not an error.
        """
        io_desc = self._io_descriptor()
        path = os.path.join(self.tank_temp, "appstore_bundle_corrupt")
        os.makedirs(path, exist_ok=True)
        with open(
            os.path.join(path, ".cached_metadata.json"), "w", encoding="utf-8"
        ) as fh:
            fh.write("this is not valid json {{{")

        self.assertEqual(self._load(io_desc, path), {})

    def test_non_object_metadata_cache_is_ignored(self):
        """
        SG-46278: valid JSON that is not an object (null, a list, a scalar)
        must be treated as a miss so callers that call metadata.get() do not
        raise AttributeError.
        """
        io_desc = self._io_descriptor()
        path = os.path.join(self.tank_temp, "appstore_bundle_non_object")
        os.makedirs(path, exist_ok=True)
        cache_file = os.path.join(path, ".cached_metadata.json")

        for bad_payload in ("null", "[1, 2, 3]", '"a string"', "42"):
            with open(cache_file, "w", encoding="utf-8") as fh:
                fh.write(bad_payload)
            self.assertEqual(self._load(io_desc, path), {})

    def test_metadata_cache_write_failure_is_graceful(self):
        """
        Writing the metadata cache into a read-only bundle cache must fail
        gracefully (logged, not raised) and still return the metadata.
        """
        io_desc = self._io_descriptor()
        path = os.path.join(self.tank_temp, "appstore_bundle_readonly")
        os.makedirs(path, exist_ok=True)

        with mock.patch(
            "tank.descriptor.io_descriptor.appstore.json.dump",
            side_effect=OSError("read-only location"),
        ):
            metadata = io_desc._IODescriptorAppStore__refresh_metadata(
                path,
                sg_bundle_data={"id": 1},
                sg_version_data={"id": 2, "code": "v1.0.0"},
            )

        # The in-memory metadata is still returned despite the write failing.
        self.assertEqual(metadata["sg_version_data"], {"id": 2, "code": "v1.0.0"})
