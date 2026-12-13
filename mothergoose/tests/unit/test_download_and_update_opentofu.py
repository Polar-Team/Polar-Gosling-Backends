import os
import platform
import tempfile

import requests
import requests_mock
import pytest

from pydantic import ValidationError
from app.services.binary_service import (
    DownloadGithub,
    DownloadFromOtherSource,
    UpdateGithub,
    UpdateOtherSource,
)
from app.schema.binary_schemas import BinFileInfo
from app.model.opentofu_models import OpenTofuVersionTableYDB
from app.schema.ydb_schemas import YDBConfig, YDBSchema, OpenTofuModelYDB
from app.schema.url_schemas import URLAuthSchema
from ydb import AnonymousCredentials
from ydb.issues import GenericError as AsyncGenericError
from app.db.ydb_connection import AsyncYDBOperations
from app.db.manage_db import AsyncYDBFunctionsCollections

OpenTofuBinFileInfo = BinFileInfo

# SHA256 sums for the OpenTofu release archives used in these tests, keyed by
# version and by "<system>_<arch>" (see tofu_<version>_SHA256SUMS in each release).
OPENTOFU_ARCHIVE_SHA256 = {
    "1.12.13": {
        "darwin_amd64": "c7bb675921e5d6e08b237fd418f0fc68001a77bf2e7f2fd736ec04300f5386d2",
        "darwin_arm64": "54fb461a4c6da501435bc5c00e3f53da8c99a2a1f5df776100aa5c888228799d",
        "linux_amd64": "5ecb4247850b1babdf99ae2586a8492170eab19ebee95ce45d9b498a9185c2ee",
        "linux_arm64": "924939cffb3c2b02d2857b25faa5632ddf3dc09999b69ed0365f32cc3a90be28",
        "windows_amd64": "e435ed246eaef1f0bb9fe331c52d3da9f6e20cd0fbb16f6f7c39d6d3bf082664",
    },
    "1.12.12": {
        "darwin_amd64": "b6bc144a5b42713bef7fa2c841edff41835bd4881dbd85d4770529f397c44edd",
        "darwin_arm64": "47f72f1662dfbf5c0f39b213f189be04df6a44f1c666f455ceb54390eb5dbb0a",
        "linux_amd64": "b2a2e0ebdebf410d07706e67fb1b6ffc27e049dd80600188d9acc9634035e3a7",
        "linux_arm64": "6fff506545782de496d7cb29653359b9fca29b0b9979eb9e985fd8092e89f289",
        "windows_amd64": "237c29f25bee7e6606ab07fd7c09c6ae90b41466b0d9e4bdd53e499c627d7b96",
    },
    "1.12.11": {
        "darwin_amd64": "9ea5fe7cdf9527e38a742c210c32c0f475bc0821279c38bfa3f326a3d957b7a0",
        "darwin_arm64": "74c31a213e6db90bd47e2474494fdd69066db73665281c7b7386f948c21af0bb",
        "linux_amd64": "3784d21c41271ffe202a5a92f16764db72e087e84f9c03ebe76812411ae1334e",
        "linux_arm64": "7349fa15ff6a9f85b394645a880b6a1f7c123ac8dbfccb5314a33aa1d64d0b30",
        "windows_amd64": "e568066584decfc67886bc97493acacb62c26ffcf81a62a7d7db17ece519ba49",
    },
}


class OpenTofuUpdateGithub(UpdateGithub):
    """UpdateGithub pre-wired for OpenTofu."""

    def __init__(self, schema, install_dir=None):
        super().__init__(
            schema=schema,
            github_repo="opentofu/opentofu",
            binary_name="tofu",
            table_name="opentofu_version",
            install_dir=install_dir,
        )


class OpenTofuUpdateOtherSource(UpdateOtherSource):
    """UpdateOtherSource pre-wired for OpenTofu."""

    def __init__(self, schema, files, install_dir=None):
        super().__init__(
            schema=schema,
            files=files,
            binary_name="tofu",
            table_name="opentofu_version",
            install_dir=install_dir,
        )


class MockDownloader:
    def __init__(self, token: str, auth_header: str, bearer: bool) -> None:
        self.token = token
        self.auth_header = auth_header
        self.bearer = bearer

    def download(self) -> str:
        if self.auth_header == "PRIVATE-TOKEN":
            return f"Downloaded with GitLab token: {self.token}"
        elif self.auth_header == "Authorization" and self.token.startswith("ghp_"):
            return f"Downloaded with GitHub token: {self.token}"
        elif self.auth_header == "Authorization" and self.bearer:
            return f"Downloaded with Bearer token: {self.token}"
        else:
            return f"Downloaded with JWT token: {self.token}"


class TestOpenTofuDownloadGithub(DownloadGithub):
    """Test class for OpenTofuDownload."""

    __test__ = False

    def __init__(self, version=None, install_dir=None):
        super().__init__(
            github_repo="opentofu/opentofu",
            binary_name="tofu",
            version=version,
            install_dir=install_dir,
        )
        self.py_test_enabled = os.environ.get("PY_TEST") == "True"

    def tests_get_download_url(self):
        if self.py_test_enabled:
            return self._get_download_url()
        return None

    def tests_download_and_extract(self):
        if self.py_test_enabled:
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    self._download_and_extract(tmpdir)
                    return os.listdir(tmpdir)
            except RuntimeError:
                # GitHub API rate limit or network error — skip gracefully
                return None
        return None

    def tests_store_downloaded_bin(self):
        if self.py_test_enabled:
            return self.store_downloaded_bin()
        return None


class TestOpenTofuDownloadFromOtherSource(DownloadFromOtherSource):
    """Test class for OpenTofuDownloadFromOtherSource."""

    __test__ = False

    def __init__(self, version, url, hash_sha256, install_dir=None, **kwargs):
        super().__init__(
            version=version,
            download_url=url,
            hash_sha256=hash_sha256,
            binary_name="tofu",
            install_dir=install_dir,
            **kwargs,
        )
        self.py_test_enabled = os.environ.get("PY_TEST") == "True"

    def tests_download_and_extract_with_token(self):
        if self.py_test_enabled:
            with tempfile.TemporaryDirectory() as tmpdir:
                self._download_and_extract(tmpdir)
                return os.listdir(tmpdir)
        return None

    def tests_store_downloaded_bin(self):
        if self.py_test_enabled:
            return self.store_downloaded_bin()
        return None


@pytest.fixture(scope="module", name="clear_bin_files_info", autouse=True)
def clear_registries():
    DownloadGithub.clear_bin_files_info()
    DownloadGithub.clear_sha256_registry()
    DownloadFromOtherSource.clear_bin_files_info()
    yield
    DownloadGithub.clear_bin_files_info()
    DownloadGithub.clear_sha256_registry()
    DownloadFromOtherSource.clear_bin_files_info()


@pytest.fixture(scope="module", name="ydb_schema")
def ydb_schema(ydb_container) -> YDBSchema:
    config = YDBConfig(
        endpoint=(
            f"grpc://{ydb_container.get_container_host_ip()}:"
            f"{ydb_container.get_exposed_port(2136)}"
        ),
        database="/local",
        credentials=AnonymousCredentials(),
    )
    model = OpenTofuModelYDB(tables=[OpenTofuVersionTableYDB()])
    return YDBSchema(config=config, model=model)


@pytest.fixture(scope="module", name="inst_download")
def inst_download():
    client = TestOpenTofuDownloadGithub(version="1.12.12")
    yield client


@pytest.mark.dependency()
def test_tofu_get_download_get_download_url(inst_download):
    # pylint: disable=protected-access
    if download_url := inst_download.tests_get_download_url():
        assert isinstance(download_url, str)
        assert download_url.startswith(
            "https://github.com/opentofu/opentofu/releases/download/v1.12.12/"
        )
    else:
        assert False, "Download URL is not generated correctly."


@pytest.mark.dependency(depends=["test_tofu_get_download_get_download_url"])
def test_tofu_get_download_and_extract(inst_download):
    if file := inst_download.tests_download_and_extract():
        assert isinstance(file, list)
        assert len(file) > 0
    else:
        raise AssertionError(
            "Github API rate limit or network error — skipping test gracefully."
        )


@pytest.mark.dependency(depends=["test_tofu_get_download_and_extract"])
def test_tofu_download_different_version_and_check_property(inst_download):
    new_instance = TestOpenTofuDownloadGithub(version="1.12.13")

    if files := new_instance.tests_download_and_extract():
        assert inst_download._github_sha256_hash_of_bundle == {
            "1.12.12": inst_download._github_sha256_hash_of_bundle["1.12.12"],
            "1.12.13": inst_download._github_sha256_hash_of_bundle["1.12.13"],
        }
        assert (
            new_instance.get_packages_sha256_hash
            == inst_download.get_packages_sha256_hash
        )
        assert isinstance(files, list)
        assert len(files) > 0
    else:
        assert False, "Files were not downloaded and extracted correctly."


@pytest.mark.dependency(
    depends=["test_tofu_download_different_version_and_check_property"]
)
def test_store_downloaded_bin(inst_download):
    inst_download.install_dir = tempfile.mkdtemp(prefix="opentofu_test_")
    inst_download.tests_store_downloaded_bin()

    inst2_download = TestOpenTofuDownloadGithub(version="1.12.13")
    inst2_download.install_dir = inst_download.install_dir
    inst2_download.tests_store_downloaded_bin()

    binaries_list = DownloadGithub.get_bin_files_info()
    assert isinstance(
        binaries_list[0], OpenTofuBinFileInfo
    ), "First item in binaries list is not instance of OpenTofuBinFileInfo."
    assert isinstance(
        binaries_list[1], OpenTofuBinFileInfo
    ), "Second item in binaries list is not instance of OpenTofuBinFileInfo."
    assert (
        binaries_list[0].bin_version == "1.12.12"
    ), "Version of first binary is not correct."
    assert (
        binaries_list[1].bin_version == "1.12.13"
    ), "Version of second binary is not correct."

    hash_prev = inst_download.get_packages_sha256_hash["1.12.12"]
    hash_curr = inst_download.get_packages_sha256_hash["1.12.13"]
    assert (
        binaries_list[0].bin_sha256 == hash_prev
    ), "SHA256 hash of version 1.12.12 is not correct."
    assert (
        binaries_list[1].bin_sha256 == hash_curr
    ), "SHA256 hash of version 1.12.13 is not correct."
    assert binaries_list[0].bin_url.startswith(
        "https://github.com/opentofu/opentofu/releases/download/v1.12.12"
    ), "Url of version v1.12.12 is not correct."
    assert binaries_list[1].bin_url.startswith(
        "https://github.com/opentofu/opentofu/releases/download/v1.12.13"
    ), "Url of version v1.12.13 is not correct."


@pytest.fixture(scope="module", name="inst_other")
def test_tofu_get_download_and_extract_from_other_source(mock_server_url):
    binaries_list = DownloadGithub.get_bin_files_info()

    url, token = mock_server_url
    client = TestOpenTofuDownloadFromOtherSource(
        version="1.12.13",
        url=url,
        hash_sha256=binaries_list[1].bin_sha256,
    )
    client.auth_header_name = "Authorization"
    client.bearer_token = True
    client.token = token
    yield client


@pytest.mark.dependency(depends=["test_store_downloaded_bin"])
def test_tofu_download_and_extract_other(inst_other, mock_server_url):
    if (system := platform.system().lower()) == "linux" or (
        system := platform.system().lower()
    ) == "darwin":
        arch = "amd64" if platform.machine().lower() in ("x86_64", "amd64") else "arm64"
        dpath = f"v1.12.13/tofu_1.12.13_{system}_{arch}.tar.gz"
    else:
        arch = "amd64"
        dpath = f"v1.12.13/tofu_1.12.13_{system}_{arch}.zip"

    response = requests.get(
        f"https://github.com/opentofu/opentofu/releases/download/{dpath}"
    )
    url, token = mock_server_url
    with requests_mock.Mocker() as m:
        m.get(
            url,
            content=response.content,
            request_headers={"Authorization": f"Bearer {token}"},
        )

        if files := inst_other.tests_download_and_extract_with_token():
            assert isinstance(files, list)
            assert len(files) > 0
        else:
            assert False, "Files were not downloaded and extracted correctly."

        inst_other.install_dir = tempfile.mkdtemp(prefix="opentofu_test_")
        inst_other.tests_store_downloaded_bin()

        blist = DownloadFromOtherSource.get_bin_files_info()
        binaries_list = DownloadGithub.get_bin_files_info()
        assert isinstance(
            blist[0], OpenTofuBinFileInfo
        ), "First item in binaries list is not inst of OpenTofuBinFileInfo."
        assert (
            blist[0].bin_version == "1.12.13"
        ), "Version of first binary is not correct."
        hash_curr = binaries_list[1].bin_sha256
        assert (
            blist[0].bin_sha256 == hash_curr
        ), "SHA256 hash of version 1.12.13 is not correct."
        assert blist[0].bin_url == url, "Url of version 1.12.13 is not correct."


@pytest.mark.dependency(depends=["test_tofu_download_and_extract_other"])
def test_tofu_store_downloaded_bin_other(inst_other, mock_server_url):
    if (system := platform.system().lower()) == "linux" or (
        system := platform.system().lower()
    ) == "darwin":
        arch = "amd64" if platform.machine().lower() in ("x86_64", "amd64") else "arm64"
        dpath = f"v1.12.13/tofu_1.12.13_{system}_{arch}.tar.gz"
        url_new = "https://mockserver.com/1.12.13/tofu.tar.gz"
    else:
        arch = "amd64"
        dpath = f"v1.12.13/tofu_1.12.13_{system}_{arch}.zip"
        url_new = "https://mockserver.com/1.12.13/tofu.zip"
    binhash = OPENTOFU_ARCHIVE_SHA256["1.12.13"][f"{system}_{arch}"]

    response = requests.get(
        f"https://github.com/opentofu/opentofu/releases/download/{dpath}"
    )
    _, token = mock_server_url

    inst_other.url = url_new
    inst_other.version = "1.12.13"
    inst_other._bin_files_info.append(
        OpenTofuBinFileInfo(bin_version="1.12.13", bin_url=url_new, bin_sha256=binhash)
    )
    with requests_mock.Mocker() as m:
        m.get(
            url_new,
            content=response.content,
            request_headers={"Authorization": f"Bearer {token}"},
        )
        inst_other.install_dir = tempfile.mkdtemp(prefix="opentofu_test_")
        inst_other.tests_store_downloaded_bin()

        blist = DownloadFromOtherSource.get_bin_files_info()
        assert isinstance(
            blist[2], OpenTofuBinFileInfo
        ), "First item in binaries list is not inst of OpenTofuBinFileInfo."
        assert (
            blist[2].bin_version == "1.12.13"
        ), "Version of first binary is not correct."


@pytest.mark.dependency(depends=["test_tofu_store_downloaded_bin_other"])
@pytest.mark.asyncio
async def test_ydb_create_tofu_version_table(ydb_schema):
    operation = AsyncYDBOperations(
        ydb_schema, AsyncYDBFunctionsCollections.create_tables
    )
    operation.fail_fast = True
    await operation.process()

    with pytest.raises(AsyncGenericError):
        await operation.process()

    await operation.check_tables_exist()
    assert (
        operation.result[0].name == "opentofu_version"
    ), "Table 'opentofu_version' was not created."
    assert operation.result[0].type == 2, "Created target is not a table."


@pytest.mark.dependency(depends=["test_ydb_create_tofu_version_table"])
@pytest.mark.asyncio
async def test_opentofu_update_github(ydb_schema):
    updater = OpenTofuUpdateGithub(
        ydb_schema, install_dir=tempfile.mkdtemp(prefix="opentofu_test_")
    )
    try:
        await updater.start_update()
    except RuntimeError as e:
        if "rate limit" in str(e).lower() or "unexpected response" in str(e).lower():
            pytest.skip(f"GitHub API unavailable (rate limit or network error): {e}")
        raise
    await updater.sync_version()

    checker = OpenTofuUpdateGithub(
        ydb_schema, install_dir=tempfile.mkdtemp(prefix="opentofu_test_")
    )
    await checker.sync_version()

    assert (
        checker.c_version[1] == updater.c_version[1]
    ), "Current version is not correct in OpenTofuUpdateGithub."


@pytest.mark.parametrize(
    "token,bearer,auth_header,expected",
    [
        ("sometoken", True, "Authorization", "Downloaded with Bearer token: sometoken"),
        (
            "header.payload.signature",
            False,
            "Authorization",
            "Downloaded with JWT token: header.payload.signature",
        ),
        (
            "ghp_" + "a" * 40,
            False,
            "Authorization",
            "Downloaded with GitHub token: " + "ghp_" + "a" * 40,
        ),
        (
            "glpat-" + "a" * 60,
            False,
            "PRIVATE-TOKEN",
            "Downloaded with GitLab token: " + "glpat-" + "a" * 60,
        ),
    ],
)
def test_auth_types_valid(token, bearer, auth_header, expected):
    schema = URLAuthSchema(token=token, bearer=bearer, auth_header=auth_header)
    downloader = MockDownloader(schema.token, schema.auth_header, bearer)
    assert downloader.download() == expected


@pytest.mark.parametrize(
    "token,bearer,auth_header",
    [
        ("", True, "Authorization"),
        ("invalid.jwt", False, "Authorization"),
        ("ghp_" + "a" * 10, False, "Authorization"),
        ("glpat-" + "a" * 10, False, "PRIVATE-TOKEN"),
        ("glpb-" + "a" * 60, False, "PRIVATE-TOKEN"),
    ],
)
def test_auth_types_invalid(token, bearer, auth_header):
    with pytest.raises(ValidationError):
        URLAuthSchema(token=token, bearer=bearer, auth_header=auth_header)


@pytest.mark.dependency(depends=["test_opentofu_update_github"])
@pytest.mark.asyncio
async def test_opentofu_update_other(ydb_schema):
    system = platform.system().lower()
    arch = "amd64" if platform.machine().lower() in ("x86_64", "amd64") else "arm64"
    ext = "tar.gz" if system in ("linux", "darwin") else "zip"
    if system not in ("linux", "darwin"):
        arch = "amd64"

    start_version = "1.12.12"
    rollback_version = "1.12.11"
    next_version = "1.12.13"
    arch_key = f"{system}_{arch}"

    def dpath(version: str) -> str:
        return f"v{version}/tofu_{version}_{system}_{arch}.{ext}"

    url_start = f"https://mockserver.com/{start_version}/tofu.{ext}"
    url_rollback = f"https://mockserver.com/{rollback_version}/tofu.{ext}"
    url_next = f"https://mockserver.com/{next_version}/tofu.{ext}"

    hash_start = OPENTOFU_ARCHIVE_SHA256[start_version][arch_key]
    hash_rollback = OPENTOFU_ARCHIVE_SHA256[rollback_version][arch_key]
    hash_next = OPENTOFU_ARCHIVE_SHA256[next_version][arch_key]

    response_start = requests.get(
        f"https://github.com/opentofu/opentofu/releases/download/{dpath(start_version)}"
    )
    response_rollback = requests.get(
        f"https://github.com/opentofu/opentofu/releases/download/"
        f"{dpath(rollback_version)}"
    )

    updater_1 = OpenTofuUpdateOtherSource(
        ydb_schema,
        files=[
            OpenTofuBinFileInfo(
                bin_version=start_version, bin_url=url_start, bin_sha256=hash_start
            ),
            OpenTofuBinFileInfo(
                bin_version=rollback_version,
                bin_url=url_rollback,
                bin_sha256=hash_rollback,
            ),
        ],
        install_dir=tempfile.mkdtemp(prefix="opentofu_test_"),
    )

    with requests_mock.Mocker() as m:
        m.get(url_start, content=response_start.content)
        m.get(url_rollback, content=response_rollback.content)
        updater_1.rollback = True
        await updater_1.start_update()
        await updater_1.sync_version()

    # ``rollback=True`` only pre-downloads previous releases and stores them as
    # inactive for a later rollback; the active/current version stays the newest.
    assert (
        updater_1.c_version[1] == start_version
    ), "Update to the newest version did not work."

    operation = AsyncYDBOperations(
        ydb_schema, AsyncYDBFunctionsCollections.select_parameterized_query
    )
    await operation.process(
        selected_columns=["version_id", "version", "active"],
        searching_columns=["version", "source", "active"],
        searching_values=[rollback_version, "other", False],
    )
    rollback_rows = operation.result[0][0].rows
    assert rollback_rows, "Rollback version was not stored in the version table."
    assert (
        rollback_rows[0].version == rollback_version
    ), "Stored rollback version is not correct."
    assert rollback_rows[0].active is False, "Rollback version must stay inactive."

    response_next = requests.get(
        f"https://github.com/opentofu/opentofu/releases/download/{dpath(next_version)}"
    )

    updater_2 = OpenTofuUpdateOtherSource(
        ydb_schema,
        files=[
            OpenTofuBinFileInfo(
                bin_version=next_version,
                bin_url=url_next,
                bin_sha256=hash_next,
            )
        ],
        install_dir=tempfile.mkdtemp(prefix="opentofu_test_"),
    )

    with requests_mock.Mocker() as mocker:
        mocker.get(url_next, content=response_next.content)
        await updater_2.start_update(
            auth_url=URLAuthSchema(
                auth_header="PRIVATE-TOKEN",
                bearer=False,
                token="glpat-" + "a" * 60,
            )
        )
        await updater_2.sync_version()

    assert updater_2.c_version[1] == next_version, (
        f"updater_2 should have updated to {next_version}, "
        f"but got {updater_2.c_version[1]}"
    )

    checker = OpenTofuUpdateOtherSource(
        ydb_schema,
        files=[
            OpenTofuBinFileInfo(
                bin_version=next_version,
                bin_url=url_next,
                bin_sha256=hash_next,
            ),
            OpenTofuBinFileInfo(
                bin_version=start_version,
                bin_url=url_start,
                bin_sha256=hash_start,
            ),
            OpenTofuBinFileInfo(
                bin_version=rollback_version,
                bin_url=url_rollback,
                bin_sha256=hash_rollback,
            ),
        ],
        install_dir=tempfile.mkdtemp(prefix="opentofu_test_"),
    )
    await checker.sync_version()

    assert checker.c_version[1] == updater_2.c_version[1], (
        f"Current version is not correct in OpenTofuUpdateOtherSource. "
        f"updater_2.c_version[1]={updater_2.c_version[1]}, "
        f"checker.c_version[1]={checker.c_version[1]}"
    )
