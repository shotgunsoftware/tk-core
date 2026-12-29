# Copyright (c) 2013 Shotgun Software Inc.
#
# CONFIDENTIAL AND PROPRIETARY
#
# This work is provided "AS IS" and subject to the Shotgun Pipeline Toolkit
# Source Code License included in this distribution package. See LICENSE.
# By accessing, using, copying or modifying this work you indicate your
# agreement to the Shotgun Pipeline Toolkit Source Code License. All rights
# not expressly granted therein are reserved by Shotgun Software Inc.

import json
import os
import stat
import sys
from unittest import skipIf

import sgtk
import tank
from sgtk.util import ShotgunPath
from tank.api import Tank
from tank.errors import TankInitError
from tank.util import is_windows
from tank_test.tank_test_base import (
    ShotgunTestBase,
    TankTestBase,
    mock,
    setUpModule,  # noqa
)
from tank_vendor import yaml


class TestTankFromPath(TankTestBase):
    """
    Tests basic tank from path behavior.
    """

    def setUp(self):
        super().setUp()
        self.setup_multi_root_fixtures()

    def test_primary_branch(self):
        """
        Test path from primary branch.
        """
        child_path = os.path.join(self.project_root, "child_dir")
        os.mkdir(os.path.join(self.project_root, "child_dir"))
        result = tank.tank_from_path(child_path)
        self.assertIsInstance(result, Tank)
        self.assertEqual(result.project_path, self.project_root)

    def test_alternate_branch(self):
        """
        Test path not from primary branch.
        """
        os.mkdir(os.path.join(self.alt_root_1, "child_dir"))
        child_path = os.path.join(self.alt_root_1, "child_dir")
        result = tank.tank_from_path(child_path)
        self.assertIsInstance(result, Tank)
        self.assertEqual(result.project_path, self.project_root)

    def test_bad_path(self):
        """
        Test path not in project tree.
        """
        bad_path = os.path.dirname(self.tank_temp)
        self.assertRaises(TankInitError, tank.tank_from_path, bad_path)

    def test_tank_temp(self):
        """
        Test passing in studio path.
        """
        self.assertRaises(TankInitError, tank.tank_from_path, self.tank_temp)


class TestArchivedProjects(TankTestBase):
    """
    Tests that archived projects are not visible
    """

    def setUp(self):
        super().setUp()
        self.setup_fixtures()

        # archive default project
        self.mockgun.update("Project", self.project["id"], {"archived": True})

    def test_archived(self):
        """
        Tests that archived projects are not visible
        """
        self.assertRaisesRegex(
            TankInitError,
            "No pipeline configurations associated with Project %s"
            % self.project["id"],
            sgtk.sgtk_from_entity,
            "Project",
            self.project["id"],
        )

        # now unarchive it
        self.mockgun.update("Project", self.project["id"], {"archived": False})

        result = tank.tank_from_entity("Project", self.project["id"])
        self.assertIsInstance(result, Tank)
        self.assertEqual(result.project_path, self.project_root)
        self.assertEqual(
            result.pipeline_configuration.get_shotgun_id(), self.sg_pc_entity["id"]
        )


class TestTankFromEntity(TankTestBase):
    """
    Tests basic tank from entity behavior.
    """

    def setUp(self):
        super().setUp()

        self.setup_fixtures()

        # in addition to the default project, set up another project
        # and shots linked to both
        self.shot = {
            "type": "Shot",
            "code": "shot_name",
            "id": 2,
            "project": self.project,
        }

        self.other_project = {
            "type": "Project",
            "name": "Project with no pipeline config",
            "id": 12346,
        }

        self.other_shot = {
            "type": "Shot",
            "code": "a shot with no pipeline config",
            "id": 12345,
            "project": self.other_project,
        }

        self.non_proj_entity = {"type": "HumanUser", "login": "foo.bar", "id": 999}

        self.add_to_sg_mock_db(
            [self.shot, self.other_project, self.other_shot, self.non_proj_entity]
        )

    def test_bad_project(self):
        """
        Test from project which does not have a pipeline configuration
        """
        self.assertRaisesRegex(
            TankInitError,
            "No pipeline configurations associated with Project 1791284",
            sgtk.sgtk_from_entity,
            "Project",
            1791284,
        )

    def test_bad_entity(self):
        """
        Test from project which does not have a pipeline configuration
        """
        self.assertRaisesRegex(
            TankInitError,
            ".* is not associated with a project",
            sgtk.sgtk_from_entity,
            self.non_proj_entity["type"],
            self.non_proj_entity["id"],
        )

    def test_from_project(self):
        """
        Test from project
        """
        result = tank.tank_from_entity("Project", self.project["id"])
        self.assertIsInstance(result, Tank)
        self.assertEqual(result.project_path, self.project_root)
        self.assertEqual(
            result.pipeline_configuration.get_shotgun_id(), self.sg_pc_entity["id"]
        )

    def test_from_shot(self):
        """
        Test from shot
        """
        result = tank.tank_from_entity("Shot", self.shot["id"])
        self.assertIsInstance(result, Tank)
        self.assertEqual(result.project_path, self.project_root)
        self.assertEqual(
            result.pipeline_configuration.get_shotgun_id(), self.sg_pc_entity["id"]
        )

    def test_from_project_with_no_pipeline_config(self):
        """
        Test from project which does not have a pipeline configuration
        """
        self.assertRaisesRegex(
            TankInitError,
            "No pipeline configurations associated with Project %s"
            % self.other_project["id"],
            sgtk.sgtk_from_entity,
            "Project",
            self.other_project["id"],
        )

    def test_from_shot_with_no_pipeline_config(self):
        """
        Test from shot which does not have a pipeline configuration
        """
        self.assertRaisesRegex(
            TankInitError,
            "No pipeline configurations associated with Shot %s"
            % self.other_shot["id"],
            sgtk.sgtk_from_entity,
            "Shot",
            self.other_shot["id"],
        )


class TestTankFromPathDuplicatePcPaths(TankTestBase):
    """
    Test behavior and error messages when multiple pipeline
    configurations are pointing at the same location
    """

    def setUp(self):
        super().setUp()

        # define an additional pipeline config with overlapping paths
        self.overlapping_pc = {
            "type": "PipelineConfiguration",
            "code": "Primary",
            "id": 123456,
            "project": self.project,
            ShotgunPath.get_shotgun_storage_key(): self.project_root,
        }

        self.add_to_sg_mock_db(self.overlapping_pc)

    def test_primary_duplicates_from_path(self):
        """
        Test primary dupes
        """
        self.assertRaisesRegex(
            TankInitError,
            ".* is associated with more than one centralized Primary pipeline configuration",
            sgtk.sgtk_from_path,
            self.project_root,
        )

    def test_primary_duplicates_from_entity(self):
        """
        Test primary dupes
        """
        self.assertRaisesRegex(
            TankInitError,
            ".* is associated with more than one centralized Primary pipeline configuration",
            sgtk.sgtk_from_entity,
            "Project",
            self.project["id"],
        )


class TestSharedCoreWithSiteWideConfigs(TankTestBase):
    def test_multiple_primaries(self):
        """
        Ensures that a site-level primary is not considered for a shared-core for a project.
        """
        self.mockgun.create(
            "PipelineConfiguration",
            {
                "code": "Primary",
                "mac_path": "/a/b/c",
                "windows_path": "C:\\b\\a",
                "linux_path": "/a/b/c",
            },
        )

        sgtk.sgtk_from_path(self.project_root)
        sgtk.sgtk_from_entity(self.project["type"], self.project["id"])

    def test_no_primary(self):
        """
        Ensures error is raised if there are no primary available.
        """
        self.mockgun.update(
            "PipelineConfiguration",
            self.pipeline_configuration.get_shotgun_id(),
            {"code": "Secondary"},
        )
        with self.assertRaisesRegex(
            TankInitError, "does not have a Primary pipeline configuration!"
        ):
            sgtk.sgtk_from_path(self.project_root)

    def test_no_path(self):
        """
        Ensures error is raised if the primary has no path set.
        """
        self.mockgun.update(
            "PipelineConfiguration",
            self.pipeline_configuration.get_shotgun_id(),
            {"windows_path": None, "linux_path": None, "mac_path": None},
        )
        # We do not support site-wide pipeline configurations from shared cores.
        with self.assertRaisesRegex(
            TankInitError,
            "cannot be instantiated because it is a distributed config. "
            "To launch this kind of configuration, use the Bootstrap API instead.",
        ):
            sgtk.sgtk_from_path(self.project_root)


class TestPipelineConfigurationEnumeration(ShotgunTestBase):
    """
    Tests pipeline configuration enumeration.
    """

    def setUp(self):
        super().setUp()

        # Clean Mockgun of existing project and pipeline configurations. We want a clean slate.
        self.mockgun.delete("PipelineConfiguration", self.sg_pc_entity["id"])
        self.mockgun.delete("Project", self.project["id"])

        # Create two projects with different tank names.
        self.project_with_tank_name = self.mockgun.create(
            "Project",
            {"name": "WithTankName", "tank_name": "with_tank_name", "archived": False},
        )
        self.project_with_another_tank_name = self.mockgun.create(
            "Project",
            {
                "name": "WithAnotherTankName",
                "tank_name": "with_another_tank_name",
                "archived": False,
            },
        )

        # Create four different kinds of pipeline configurations, 2 site wide ones and 2 project specific ones.
        self.site_wide_path = self.mockgun.create(
            "PipelineConfiguration",
            {
                "code": "SiteWidePath",
                "windows_path": os.path.join(self.tank_temp, "site_wide_path"),
                "linux_path": os.path.join(self.tank_temp, "site_wide_path"),
                "mac_path": os.path.join(self.tank_temp, "site_wide_path"),
                "project": None,
            },
        )

        self.site_wide_desc = self.mockgun.create(
            "PipelineConfiguration",
            {
                "code": "SiteWideDescriptor",
                "descriptor": "sgtk:descriptor:path?path="
                + os.path.join(self.tank_temp, "site_wide_descriptor"),
                "plugin_ids": "basic.*",
                "project": None,
                "windows_path": None,
                "linux_path": None,
                "mac_path": None,
            },
        )
        # Remove some values from the resulting dict, this will make validation easier in the tests.
        self.site_wide_desc = self._remove_items(
            self.site_wide_desc, ["plugin_ids", "descriptor"]
        )

        self.proj_spec_path = self.mockgun.create(
            "PipelineConfiguration",
            {
                "code": "ProjectSpecificPath",
                "windows_path": os.path.join(self.tank_temp, "site_wide_path"),
                "linux_path": os.path.join(self.tank_temp, "site_wide_path"),
                "mac_path": os.path.join(self.tank_temp, "site_wide_path"),
                "project": self.project_with_tank_name,
            },
        )

        self.proj_spec_desc = self.mockgun.create(
            "PipelineConfiguration",
            {
                "code": "ProjectSpecificDescriptor",
                "descriptor": "sgtk:descriptor:path?path="
                + os.path.join(self.tank_temp, "project_specific_descriptor"),
                "plugin_ids": "basic.*",
                "project": self.project_with_tank_name,
                "windows_path": None,
                "linux_path": None,
                "mac_path": None,
            },
        )
        # Remove some values from the resulting dict, this will make validation easier in the tests.
        self.proj_spec_desc = self._remove_items(
            self.proj_spec_desc, ["plugin_ids", "descriptor"]
        )

        self.project_with_tank_name = self._remove_items(
            self.project_with_tank_name, ["archived"]
        )
        self.project_with_another_tank_name = self._remove_items(
            self.project_with_another_tank_name, ["archived"]
        )

        # Retrieve all the pipeline configuration info.
        self._sg_data = sgtk.pipelineconfig_factory._get_pipeline_configs(True)

        self.maxDiff = None

    def test_get_pipeline_configs(self):
        """
        Make sure _get_pipeline_configs actually returns all pipeline configurations.
        """
        # projects are keyed by their id as a string so the lookup cache can
        # round-trip through JSON (JSON object keys are always strings). See
        # SG-46278.
        self.assertEqual(
            self._sg_data["projects"],
            dict(
                (str(proj["id"]), proj)
                for proj in [
                    self.project_with_tank_name,
                    self.project_with_another_tank_name,
                ]
            ),
        )
        self.assertEqual(
            self._sg_data["pipeline_configurations"],
            [
                self.site_wide_path,
                self.site_wide_desc,
                self.proj_spec_path,
                self.proj_spec_desc,
            ],
        )
        self.assertEqual(
            self._sg_data["local_storages"],
            [
                self._remove_items(
                    self.primary_storage, ["__retired", "created_at", "updated_at"]
                )
            ],
        )

    def test_get_pipeline_configs_from_path(self):
        """
        Makes sure _get_pipeline_configs_from_path can match a path to the right list of possible pipelines.
        """
        # The path is the same for all platforms.
        project_root = os.path.join(
            self.primary_storage["windows_path"], "with_tank_name"
        )

        # Get the pipelines matching the WithTankName project.
        pcs = sgtk.pipelineconfig_factory._get_pipeline_configs_for_path(
            project_root, self._sg_data
        )

        # Side wide pipeline and project specific pipelines should all match.
        self.assertEqual(
            pcs,
            [
                self.site_wide_path,
                self.site_wide_desc,
                self.proj_spec_path,
                self.proj_spec_desc,
            ],
        )

        # The path is the same for all platforms.
        project_root = os.path.join(
            self.primary_storage["windows_path"], "with_another_tank_name"
        )

        # Get the pipelines matching the WithTankName project.
        pcs = sgtk.pipelineconfig_factory._get_pipeline_configs_for_path(
            project_root, self._sg_data
        )

        # Only site-wide should match. project specific should not since they are for another project.
        self.assertEqual(pcs, [self.site_wide_path, self.site_wide_desc])

    def test_get_pipeline_configs_for_project(self):
        """
        Makes sure _get_pipeline_configs_for_project can match a path to the right list of possible pipelines.
        """
        pcs = sgtk.pipelineconfig_factory._get_pipeline_configs_for_project(
            self.project_with_tank_name["id"], self._sg_data
        )

        self.assertEqual(
            pcs,
            [
                self.site_wide_path,
                self.site_wide_desc,
                self.proj_spec_path,
                self.proj_spec_desc,
            ],
        )

        pcs = sgtk.pipelineconfig_factory._get_pipeline_configs_for_project(
            self.project_with_another_tank_name["id"], self._sg_data
        )

        self.assertEqual(pcs, [self.site_wide_path, self.site_wide_desc])

    def _remove_items(self, dictionary, keys_to_remove):
        """
        Creates a new dictionary with a given set of keys removed.

        :param dictionary: Dictionary to clean.
        :param keys_to_remove: List of keys to remove.

        :returns: A new dictionary without the keys specified.
        """
        return dict((k, v) for k, v in dictionary.items() if k not in keys_to_remove)


class TestLookupCache(ShotgunTestBase):
    def test_cache_lookup_for_pipeline_configs(self):
        """
        The cache's schema has changed, ensure it stays backwards compatible.
        """
        with mock.patch(
            "tank.util.shotgun.get_sg_connection", return_value=self.mockgun
        ) as mock1:
            # Force read from Shotgun, a connection must be made to Shotgun.
            mock1.reset_mock()
            sgtk.pipelineconfig_factory._get_pipeline_configs(True)
            self.assertTrue(mock1.called)

            # Do not force read from Shotgun, there should be a cache hit.
            mock1.reset_mock()
            sgtk.pipelineconfig_factory._get_pipeline_configs(False)
            self.assertFalse(mock1.called)

            cache_data = sgtk.pipelineconfig_factory._load_lookup_cache()
            # The new paths_v2 sections should be in there.
            self.assertIn("paths_v2", cache_data)

            # Remove the paths
            cache_data.pop("paths_v2")

            # The cache is stored as data-only JSON (SG-46278), never pickle.
            with open(
                sgtk.pipelineconfig_factory._get_cache_location(),
                "w",
                encoding="utf-8",
            ) as fh:
                json.dump(cache_data, fh)

            # Do not force read from Shotgun, but since the cache is not present
            # it should be loaded from Shotgun.
            mock1.reset_mock()
            sgtk.pipelineconfig_factory._get_pipeline_configs(False)
            self.assertTrue(mock1.called)

    def test_cache_is_json_and_not_world_writable(self):
        """
        SG-46278 / PSIRT-3972: the toolkit init lookup cache must be stored as
        data-only JSON (so it is never deserialized via pickle) and must never
        be writable by group or other users (CWE-732).
        """
        payload = {"hello": "world", "nested": [1, 2, 3]}
        sgtk.pipelineconfig_factory._add_to_lookup_cache("SG-46278_key", payload)

        cache_file = sgtk.pipelineconfig_factory._get_cache_location()
        self.assertTrue(os.path.exists(cache_file))

        # It must be valid JSON. json.load cannot execute code the way
        # pickle.load can, so even a hostile file is inert here.
        with open(cache_file, "r", encoding="utf-8") as fh:
            on_disk = json.load(fh)
        self.assertEqual(on_disk["SG-46278_key"], payload)

        # It must round-trip back through the loader unchanged.
        loaded = sgtk.pipelineconfig_factory._load_lookup_cache()
        self.assertEqual(loaded["SG-46278_key"], payload)

        # It must not be writable by group or others.
        if not is_windows():
            mode = stat.S_IMODE(os.stat(cache_file).st_mode)
            self.assertEqual(mode & (stat.S_IWGRP | stat.S_IWOTH), 0)

    def test_legacy_pickle_cache_is_ignored(self):
        """
        SG-46278: a cache file left behind by an older core (a pickle) must be
        treated as a cache miss and never deserialized.
        """
        import pickle as _stdlib_pickle

        cache_file = sgtk.pipelineconfig_factory._get_cache_location()
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        with open(cache_file, "wb") as fh:
            _stdlib_pickle.dump({"paths_v2": {"should": "not be read"}}, fh)

        # The loader must not raise and must not return the pickled content.
        loaded = sgtk.pipelineconfig_factory._load_lookup_cache()
        self.assertEqual(loaded, {})

    def test_non_object_json_cache_is_ignored(self):
        """
        SG-46278: valid JSON that is not an object (null, a list, a scalar),
        whether corrupt or tampered with, must be treated as a cache miss so
        it cannot break callers that expect a dict.
        """
        cache_file = sgtk.pipelineconfig_factory._get_cache_location()
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)

        for bad_payload in ("null", "[1, 2, 3]", '"a string"', "42"):
            with open(cache_file, "w", encoding="utf-8") as fh:
                fh.write(bad_payload)

            # The loader must return an empty dict, not the parsed value.
            loaded = sgtk.pipelineconfig_factory._load_lookup_cache()
            self.assertEqual(loaded, {})

            # Writing on top of a non-object cache must not raise either.
            sgtk.pipelineconfig_factory._add_to_lookup_cache("k", {"ok": True})
            self.assertEqual(
                sgtk.pipelineconfig_factory._load_lookup_cache()["k"],
                {"ok": True},
            )

    @skipIf(is_windows(), "POSIX file ownership and permissions")
    def test_cache_writable_by_others_is_ignored(self):
        """
        SG-47298: a cache file which the group or other users can modify must be
        treated as a cache miss.
        """
        sgtk.pipelineconfig_factory._add_to_lookup_cache("k", {"v": 1})
        cache_file = sgtk.pipelineconfig_factory._get_cache_location()

        for mode in (0o620, 0o602, 0o666):
            os.chmod(cache_file, mode)
            self.assertEqual(sgtk.pipelineconfig_factory._load_lookup_cache(), {})

        os.chmod(cache_file, 0o600)
        self.assertEqual(
            sgtk.pipelineconfig_factory._load_lookup_cache()["k"], {"v": 1}
        )

    @skipIf(is_windows(), "POSIX file ownership and permissions")
    def test_cache_owned_by_another_user_is_ignored(self):
        """
        SG-47298: a cache file owned by another user must be treated as a cache
        miss.
        """
        sgtk.pipelineconfig_factory._add_to_lookup_cache("k", {"v": 1})

        with mock.patch(
            "tank.pipelineconfig_factory.os.geteuid", return_value=os.geteuid() + 1
        ):
            self.assertEqual(sgtk.pipelineconfig_factory._load_lookup_cache(), {})

    def test_add_to_lookup_cache_handles_write_failure(self):
        """
        SG-46278: the cache is only an optimization, so a failure while writing
        it must be swallowed (never raised to the caller) and must not leave a
        stray temp file behind from the atomic write.
        """
        cache_file = sgtk.pipelineconfig_factory._get_cache_location()
        cache_folder = os.path.dirname(cache_file)
        os.makedirs(cache_folder, exist_ok=True)

        with mock.patch(
            "tank.pipelineconfig_factory.os.replace",
            side_effect=OSError("simulated write failure"),
        ):
            # Must not raise even though the atomic replace fails.
            sgtk.pipelineconfig_factory._add_to_lookup_cache("k", {"v": 1})

        # The failed atomic write must not leave a temp file behind.
        leftovers = [
            name
            for name in os.listdir(cache_folder)
            if name.startswith(".toolkit_init.")
        ]
        self.assertEqual(leftovers, [])

    def test_add_to_lookup_cache_ignores_temp_cleanup_failure(self):
        """
        SG-46278: if the atomic write fails and the temp file cannot be removed
        either, the cleanup error must be ignored and the operation must still
        fail silently rather than raising to the caller.
        """
        cache_file = sgtk.pipelineconfig_factory._get_cache_location()
        cache_folder = os.path.dirname(cache_file)
        os.makedirs(cache_folder, exist_ok=True)

        with (
            mock.patch(
                "tank.pipelineconfig_factory.os.replace",
                side_effect=OSError("write failure"),
            ),
            mock.patch(
                "tank.pipelineconfig_factory.os.remove",
                side_effect=OSError("cleanup failure"),
            ),
        ):
            # Must not raise despite both the write and the cleanup failing.
            sgtk.pipelineconfig_factory._add_to_lookup_cache("k", {"v": 1})

        # Remove the temp file the mocked cleanup could not (keep the dir tidy
        # for other tests).
        for name in os.listdir(cache_folder):
            if name.startswith(".toolkit_init."):
                os.remove(os.path.join(cache_folder, name))


class TestTankFromWithSiteConfig(TankTestBase):
    """
    Tests tank.tank_from_* with site configurations.
    """

    def setUp(self):
        super().setUp()
        # Turn the config into a site configuration.
        self.mockgun.update(
            "PipelineConfiguration",
            self.sg_pc_entity["id"],
            {
                "windows_path": None,
                "linux_path": None,
                "mac_path": None,
                "project": None,
            },
        )

        self.mockgun.create(
            "PipelineConfiguration", {"code": "NoPath", "project": self.project}
        )

    def test_from_path(self):
        """
        Ensures tank_from_path will resolve site wide configs.
        """
        os.environ["TANK_CURRENT_PC"] = self.pipeline_config_root
        try:
            result = tank.tank_from_path(self.project_root)
            self.assertEqual(result.project_path, self.project_root)
            self.assertEqual(
                result.pipeline_configuration.get_path(), self.pipeline_config_root
            )

            self._invalidate_pipeline_configuration_yml()
            with self.assertRaisesRegex(
                TankInitError,
                "however that is not associated with the pipeline configuration",
            ):
                tank.tank_from_path(self.project_root)
        finally:
            del os.environ["TANK_CURRENT_PC"]

    def test_from_entity(self):
        """
        Ensures tank_from_entity will resolve site wide configs.
        """
        os.environ["TANK_CURRENT_PC"] = self.pipeline_config_root
        try:
            result = tank.tank_from_entity("Project", self.project["id"])
            self.assertEqual(result.project_path, self.project_root)
            self.assertEqual(
                result.pipeline_configuration.get_path(), self.pipeline_config_root
            )

            self._invalidate_pipeline_configuration_yml()
            with self.assertRaisesRegex(
                TankInitError,
                "however that is not associated with the pipeline configuration",
            ):
                tank.tank_from_entity("Project", self.project["id"])
        finally:
            del os.environ["TANK_CURRENT_PC"]

    def _invalidate_pipeline_configuration_yml(self):
        """
        Updates pipeline_configuration.yml to point to a pipeline configuration id
        that doesn't match.
        """
        pc_yml = os.path.join(
            self.pipeline_config_root, "config", "core", "pipeline_configuration.yml"
        )
        pc_yml_data = (
            "{ project_name: %s, use_shotgun_path_cache: true, pc_id: %d, "
            "project_id: %d, pc_name: %s}\n\n"
            % (
                self.project["tank_name"],
                9595,
                self.project["id"],
                self.sg_pc_entity["code"],
            )
        )
        self.create_file(pc_yml, pc_yml_data)


class TestTankFromEntityWithMixedSlashes(TankTestBase):
    """
    Tests the case where a Windows local storage uses forward slashes.
    """

    def test_with_mixed_slashes(self):
        """
        Check that a sgtk init works for this path
        """
        # only run this test on windows
        if is_windows():
            self.sg_pc_entity["windows_path"] = self.pipeline_config_root.replace(
                "\\", "/"
            )
            self.add_to_sg_mock_db(self.sg_pc_entity)
            self.add_to_sg_mock_db(self.project)
            self.add_to_sg_mock_db({"type": "Shot", "id": 1, "project": self.project})

            os.environ["TANK_CURRENT_PC"] = self.pipeline_config_root
            try:
                sgtk.sgtk_from_entity("Shot", 1)
            finally:
                del os.environ["TANK_CURRENT_PC"]


class TestTankFromPathWindowsNoSlash(TankTestBase):
    """
    Tests the edge case where a Windows local storage is set to be 'C:'
    """

    PROJECT_NAME = "temp"
    STORAGE_ROOT = "C:"

    def setUp(self):

        # set up a project named temp, so that it will end up in c:\temp
        super().setUp(parameters={"project_tank_name": self.PROJECT_NAME})

        # set up std fixtures
        self.setup_fixtures()

        # patch primary local storage def
        self.primary_storage["windows_path"] = self.STORAGE_ROOT
        # re-add it
        self.add_to_sg_mock_db(self.primary_storage)

        # now re-write roots.yml
        roots = {"primary": {}}
        for os_name in ["windows_path", "linux_path", "mac_path"]:
            # TODO make os specific roots
            roots["primary"][os_name] = self.sg_pc_entity[os_name]
        roots_path = os.path.join(
            self.pipeline_config_root, "config", "core", "roots.yml"
        )
        roots_file = open(roots_path, "w")
        roots_file.write(yaml.dump(roots))
        roots_file.close()

        # need a new pipeline config object that is
        # using the new roots def file we just created
        self.pipeline_configuration = sgtk.pipelineconfig_factory.from_path(
            self.pipeline_config_root
        )
        # push this new pipeline config into the tk api
        self.tk._Tank__pipeline_config = self.pipeline_configuration
        # force reload templates
        self.tk.reload_templates()

    def test_project_path_lookup(self):
        """
        Check that a sgtk init works for this path
        """
        # only run this test on windows
        if is_windows():
            # probe a path inside of project
            test_path = "%s\\%s\\toolkit_test_path" % (
                self.STORAGE_ROOT,
                self.PROJECT_NAME,
            )
            if not os.path.exists(test_path):
                os.makedirs(test_path)
            self.assertIsInstance(sgtk.sgtk_from_path(test_path), Tank)


class TestTankFromPathOverlapStorage(TankTestBase):
    r"""
    Tests edge case with overlapping storages

    For example, imagine the following setup:
    Storages: f:\ and f:\foo
    Project names: foo and bar
    This means we have the following project roots:
    (1) f:\foo      (storage f:\, project foo)
    (2) f:\bar      (storage f:\, project bar)
    (3) f:\foo\foo  (storage f:\foo, project foo)
    (4) f:\foo\bar  (storage f:\foo, project bar)

    The path f:\foo\bar\hello_world.ma could either belong to
    project bar (matching 4) or project foo (matching 1).

    In this case, sgtk_from_path() should succeed in case you are using a local
    tank command or API and fail if you are using a studio level command.

    """

    def setUp(self):

        # set up two storages and two projects
        super().setUp(parameters={"project_tank_name": "foo"})

        # add second project
        self.project_2 = {
            "type": "Project",
            "id": 2345,
            "tank_name": "bar",
            "name": "project_name",
            "archived": False,
        }

        # define entity for pipeline configuration
        self.project_2_pc = {
            "type": "PipelineConfiguration",
            "code": "Primary",
            "id": 123456,
            "project": self.project_2,
            "windows_path": "F:\\temp\\bar_pc",
            "mac_path": "/tmp/bar_pc",
            "linux_path": "/tmp/bar_pc",
        }

        self.add_to_sg_mock_db(self.project_2)
        self.add_to_sg_mock_db(self.project_2_pc)

        # set up std fixtures
        self.setup_multi_root_fixtures()

        # patch storages
        self.alt_storage_1["windows_path"] = "C:\\temp"
        self.alt_storage_1["mac_path"] = "/tmp"
        self.alt_storage_1["linux_path"] = "/tmp"

        self.alt_storage_2["windows_path"] = "C:\\temp\\foo"
        self.alt_storage_2["mac_path"] = "/tmp/foo"
        self.alt_storage_2["linux_path"] = "/tmp/foo"

        self.add_to_sg_mock_db(self.alt_storage_1)
        self.add_to_sg_mock_db(self.alt_storage_2)

        # Write roots file
        roots = {"primary": {}, "alternate_1": {}, "alternate_2": {}}
        for os_name in ["windows_path", "linux_path", "mac_path"]:
            roots["primary"][os_name] = os.path.dirname(self.project_root)
            roots["alternate_1"][os_name] = self.alt_storage_1[os_name]
            roots["alternate_2"][os_name] = self.alt_storage_2[os_name]
        roots_path = os.path.join(
            self.pipeline_config_root, "config", "core", "roots.yml"
        )
        roots_file = open(roots_path, "w")
        roots_file.write(yaml.dump(roots))
        roots_file.close()

        # need a new pipeline config object that is using the new
        # roots def file we just created
        self.pipeline_configuration = sgtk.pipelineconfig_factory.from_path(
            self.pipeline_config_root
        )
        # push this new pipeline config into the tk api
        self.tk._Tank__pipeline_config = self.pipeline_configuration
        # force reload templates
        self.tk.reload_templates()

    def test_project_path_lookup_studio_mode(self):
        """
        When running this edge case from a studio install, we expect an error:

        TankInitError: The path '/tmp/foo/bar' is potentially associated with more than one primary
        pipeline configuration. This can happen if there is ambiguity in your project setup,
        where projects store their data in an overlapping fashion. In this case, try creating
        your API instance (or tank command) directly from the pipeline configuration rather
        than via the studio level API. This will explicitly call out which project you are
        intending to use in conjunction with he path. The pipeline configuration paths
        associated with this path are:
        ['/var/folders/fq/65bs7wwx3mz7jdsh4vxm34xc0000gn/T/tankTemporaryTestData_1422967258.765262/pipeline_configuration',
        '/tmp/bar_pc']

        """

        probe_path = {}
        probe_path["win32"] = "C:\\temp\\foo\\bar\\test.ma"
        probe_path["darwin"] = "/tmp/foo/bar/test.ma"
        probe_path["linux"] = "/tmp/foo/bar/test.ma"

        test_path = probe_path[sys.platform]
        test_path_dir = os.path.dirname(test_path)

        if not os.path.exists(test_path_dir):
            os.makedirs(test_path_dir)

        self.assertRaisesRegex(
            TankInitError,
            ".* is associated with more than one centralized Primary pipeline configuration",
            sgtk.sgtk_from_path,
            test_path,
        )

    def test_project_path_lookup_local_mode(self):
        """
        Check that a sgtk init works for this path
        """

        # By setting the TANK_CURRENT_PC, we emulate the behaviour
        # of a local API running. Push this variable
        old_tank_current_pc = None
        if "TANK_CURRENT_PC" in os.environ:
            old_tank_current_pc = os.environ["TANK_CURRENT_PC"]
        os.environ["TANK_CURRENT_PC"] = self.pipeline_config_root

        probe_path = {}
        probe_path["win32"] = "C:\\temp\\foo\\bar\\test.ma"
        probe_path["darwin"] = "/tmp/foo/bar/test.ma"
        probe_path["linux"] = "/tmp/foo/bar/test.ma"

        test_path = probe_path[sys.platform]
        test_path_dir = os.path.dirname(test_path)

        if not os.path.exists(test_path_dir):
            os.makedirs(test_path_dir)

        self.assertIsInstance(sgtk.sgtk_from_path(test_path), Tank)

        # and pop the modification
        if old_tank_current_pc is None:
            del os.environ["TANK_CURRENT_PC"]
        else:
            os.environ["TANK_CURRENT_PC"] = old_tank_current_pc


class TestTankFromPathPCWithProjectWithoutTankName(TankTestBase):
    """
    Tests edge case where getting path for centralized project and another
    project exists without a tank name.
    """

    def setUp(self):

        super().setUp()

        # a separate project record without the tank name set
        self.other_project = {
            "type": "Project",
            "name": "Project without tank_name set",
            "id": 77777,
            "archived": False,
            "tank_name": None,
        }

        # define an additional pipeline config linked to the other project
        self.other_pc = {
            "type": "PipelineConfiguration",
            "code": "Other",
            "id": 123456,
            "project": self.other_project,
            "windows_path": "/foobar",
            "mac_path": "/foobar",
            "linux_path": "/foobar",
        }

        self.add_to_sg_mock_db(self.other_project)
        self.add_to_sg_mock_db(self.other_pc)

    def test_sgtk_from_path_project_no_tank_name(self):
        """
        Ensure no errors and valid Tank instance returned when a project exists
        with no tank_name
        """

        path = os.path.join(self.project_root, "child_dir")

        # this will raise if an exception occurs. prior to the associated fix
        # (#46590), if there was a project defined for the site without a
        # tank_name set, this code would fail.
        sgtk.pipelineconfig_factory.from_path(path)
