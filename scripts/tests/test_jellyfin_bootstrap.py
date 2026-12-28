"""Tests for Jellyfin bootstrap helpers."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from bootstrap.jellyfin import (  # noqa: E402
    LDAP_AUTH_PROVIDER,
    LDAP_CONFIG_NAME,
    LDAP_TMPL,
    add_virtual_folder,
    ensure_encoding_segment_cleanup,
    ensure_libraries,
    find_package,
    is_ldap_provider,
    merge_plugin_repositories,
    package_index,
    policy_with_ldap_provider,
    render_ldap_config,
    remember_secret,
    upsert_env_key,
)
from minyaml import load as minyaml_load, loads as minyaml_loads  # noqa: E402


class JellyfinBootstrapTests(unittest.TestCase):
    def test_bootstrap_yaml_loads(self) -> None:
        # Prefer the template: rendered bootstrap.yml is gitignored and may lag.
        bootstrap = ROOT / "jellyfin" / "bootstrap.yml.tmpl"
        if not bootstrap.is_file():
            bootstrap = ROOT / "jellyfin" / "bootstrap.yml"
        spec = minyaml_loads(bootstrap.read_text())
        self.assertIn("repositories", spec)
        self.assertIn("plugins", spec)
        self.assertIn("ldap", spec)
        self.assertIn("taylor", spec["ldap"]["provider_users"])
        self.assertEqual(spec["ldap"]["local_admin"], "admin")
        guids = {p["guid"] for p in spec["plugins"]}
        self.assertIn("958aad66-3784-4d2a-b89a-a7b6fab6e25c", guids)
        libraries = spec.get("libraries") or []
        self.assertTrue(libraries)
        anime = next((lib for lib in libraries if lib.get("name") == "Anime"), None)
        self.assertIsNotNone(anime)
        assert anime is not None
        self.assertEqual(anime.get("collection_type"), "mixed")
        self.assertIn("/mnt/media/media/anime", anime.get("paths") or [])

    def test_ensure_encoding_segment_cleanup_enables_throttle_and_deletion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            encoding_xml = Path(tmp) / "encoding.xml"
            encoding_xml.write_text(
                """<?xml version="1.0" encoding="utf-8"?>
<EncodingOptions>
  <EnableThrottling>false</EnableThrottling>
  <ThrottleDelaySeconds>180</ThrottleDelaySeconds>
  <EnableSegmentDeletion>false</EnableSegmentDeletion>
  <SegmentKeepSeconds>720</SegmentKeepSeconds>
  <HardwareAccelerationType>vaapi</HardwareAccelerationType>
  <EnableHardwareEncoding>true</EnableHardwareEncoding>
</EncodingOptions>
"""
            )
            changed = ensure_encoding_segment_cleanup(encoding_xml)
            self.assertTrue(changed)
            text = encoding_xml.read_text()
            self.assertIn("<EnableThrottling>true</EnableThrottling>", text)
            self.assertIn("<EnableSegmentDeletion>true</EnableSegmentDeletion>", text)
            self.assertIn("<HardwareAccelerationType>vaapi</HardwareAccelerationType>", text)
            self.assertIn("<EnableHardwareEncoding>true</EnableHardwareEncoding>", text)
            self.assertFalse(ensure_encoding_segment_cleanup(encoding_xml))

    def test_merge_plugin_repositories_adds_new_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            system_xml = Path(tmp) / "system.xml"
            system_xml.write_text(
                """<?xml version="1.0" encoding="utf-8"?>
<ServerConfiguration>
  <PluginRepositories>
    <RepositoryInfo>
      <Name>Jellyfin Stable</Name>
      <Url>https://repo.jellyfin.org/files/plugin/manifest.json</Url>
      <Enabled>true</Enabled>
    </RepositoryInfo>
  </PluginRepositories>
</ServerConfiguration>
"""
            )
            changed = merge_plugin_repositories(
                system_xml,
                [{"name": "Intro Skipper", "url": "https://intro-skipper.org/manifest.json"}],
            )
            self.assertTrue(changed)
            text = system_xml.read_text()
            self.assertIn("intro-skipper.org", text)

    def test_render_ldap_config_writes_xml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp)
            (config / "data" / "plugins" / "configurations").mkdir(parents=True)
            env = {"JELLYFIN_CONFIG_DIR": str(config), "LDAP_JELLYFIN_BIND_TOKEN": "test-token"}
            identity_env = {}
            bootstrap = ROOT / "jellyfin" / "bootstrap.yml"
            if not bootstrap.is_file():
                bootstrap = ROOT / "jellyfin" / "bootstrap.yml.tmpl"
            spec = minyaml_loads(bootstrap.read_text())
            render_ldap_config(env, identity_env, spec)
            out = config / "data" / "plugins" / "configurations" / LDAP_CONFIG_NAME
            self.assertTrue(out.is_file())
            body = out.read_text()
            self.assertIn(str(spec["ldap"]["server"]), body)
            self.assertIn("test-token", body)
            self.assertIn("jellyfin_users", body)
            self.assertIn("homelab-recovery-flow", body)

    def test_ldap_template_exists(self) -> None:
        self.assertTrue(LDAP_TMPL.is_file())

    def test_find_package_matches_ldap_by_name(self) -> None:
        packages = [
            {
                "guid": "958aad6637844d2ab89aa7b6fab6e25c",
                "name": "LDAP Authentication",
                "versions": [{"version": "5.0.0.0"}],
            }
        ]
        by_guid, by_name = package_index(packages)
        want = {"name": "LDAP-Auth", "guid": "958aad66-3784-4d2a-b89a-a7b6fab6e25c"}
        pkg = find_package(want, by_guid, by_name)
        self.assertIsNotNone(pkg)
        self.assertEqual(pkg["name"], "LDAP Authentication")

    def test_policy_with_ldap_provider(self) -> None:
        policy = policy_with_ldap_provider({"IsAdministrator": True, "AuthenticationProviderId": "Default"})
        self.assertTrue(policy["IsAdministrator"])
        self.assertEqual(policy["AuthenticationProviderId"], LDAP_AUTH_PROVIDER)
        self.assertTrue(is_ldap_provider(LDAP_AUTH_PROVIDER))
        self.assertFalse(is_ldap_provider("Jellyfin.Server.Implementations.Users.DefaultAuthenticationProvider"))

    def test_remember_secret_writes_state_when_env_file_is_readonly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config"
            config.mkdir()
            env_file = Path(tmp) / ".env"
            env_file.write_text("JELLYFIN_API_KEY=\n")
            env_file.chmod(0o444)
            env = {"JELLYFIN_CONFIG_DIR": str(config)}
            remember_secret(env, env_file, "JELLYFIN_API_KEY", "abc123")
            state = config / "homelab-bootstrap.env"
            self.assertTrue(state.is_file())
            self.assertIn("JELLYFIN_API_KEY=abc123", state.read_text())

    def test_upsert_env_key_replaces_and_appends(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("FOO=1\nBAR=2\n")
            upsert_env_key(path, "BAR", "3")
            upsert_env_key(path, "BAZ", "4")
            text = path.read_text()
            self.assertIn("FOO=1\n", text)
            self.assertIn("BAR=3\n", text)
            self.assertIn("BAZ=4\n", text)
            self.assertNotIn("BAR=2", text)

    def test_package_version_reads_versions_array(self) -> None:
        from bootstrap.jellyfin import package_version

        self.assertEqual(
            package_version({"versions": [{"version": "14.0.0.0"}]}),
            "14.0.0.0",
        )

    def test_ensure_libraries_skips_existing_and_creates_missing(self) -> None:
        calls: list[tuple] = []

        def fake_list(_base: str, _token: str) -> list[dict]:
            return [{"Name": "Shows"}]

        def fake_add(
            _base: str,
            _token: str,
            *,
            name: str,
            collection_type: str,
            paths: list[str],
            refresh_library: bool = True,
        ) -> bool:
            calls.append((name, collection_type, paths, refresh_library))
            return True

        import bootstrap.jellyfin as jf

        original_list = jf.list_virtual_folders
        original_add = jf.add_virtual_folder
        jf.list_virtual_folders = fake_list  # type: ignore[assignment]
        jf.add_virtual_folder = fake_add  # type: ignore[assignment]
        try:
            ensure_libraries(
                "http://jellyfin",
                "token",
                [
                    {"name": "Shows", "collection_type": "tvshows", "paths": ["/mnt/media/media/tv"]},
                    {
                        "name": "Anime",
                        "collection_type": "mixed",
                        "paths": ["/mnt/media/media/anime"],
                    },
                ],
            )
        finally:
            jf.list_virtual_folders = original_list  # type: ignore[assignment]
            jf.add_virtual_folder = original_add  # type: ignore[assignment]

        self.assertEqual(calls, [("Anime", "mixed", ["/mnt/media/media/anime"], True)])

    def test_add_virtual_folder_uses_query_params(self) -> None:
        seen: dict[str, object] = {}

        def fake_request(method: str, url: str, *, token: str = "", body=None):
            seen["method"] = method
            seen["url"] = url
            seen["token"] = token
            seen["body"] = body
            return 204, None

        import bootstrap.jellyfin as jf

        original = jf.jellyfin_request
        jf.jellyfin_request = fake_request  # type: ignore[assignment]
        try:
            ok = add_virtual_folder(
                "http://jellyfin:8096",
                "tok",
                name="Anime",
                collection_type="mixed",
                paths=["/mnt/media/media/anime"],
            )
        finally:
            jf.jellyfin_request = original  # type: ignore[assignment]

        self.assertTrue(ok)
        self.assertEqual(seen["method"], "POST")
        self.assertIsNone(seen["body"])
        url = str(seen["url"])
        self.assertIn("name=Anime", url)
        self.assertIn("collectionType=mixed", url)
        self.assertIn("paths=%2Fmnt%2Fmedia%2Fmedia%2Fanime", url)


if __name__ == "__main__":
    unittest.main()
