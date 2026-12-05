"""Tests for the stare CLI (typer commands)."""

from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time
from unittest.mock import MagicMock, patch

import pytest
import typer.core
import typer.main
from typer.testing import CliRunner

if sys.platform != "win32":  # pty/termios do not exist on Windows
    import pty

from stare import __version__
from stare.cli import app, utils
from stare.cli._params import OUTPUT_HELP
from stare.cli.triggers import _OBJ_RE, _render_category, _render_trigger_name
from stare.dsl.errors import DSLValidationError
from stare.exceptions import (
    AuthenticationError,
    EnrichedErrorResponse,
    NetworkError,
    NotFoundError,
    ResponseParseError,
)
from stare.models import (
    Analysis,
    AnalysisSearchResult,
    ConfNote,
    ConfNoteSearchResult,
    Paper,
    PaperSearchResult,
    Person,
    Plot,
    PlotSearchResult,
    PubNote,
    PubNoteSearchResult,
)
from stare.models.auth import JwtClaims, SessionInfo, TokenInfo
from stare.models.search import (
    LeadingGroupSearchResult,
    PublicationSearchResult,
    PublicationSummary,
    SubgroupSearchResult,
    TriggerSearchResult,
)

runner = CliRunner()

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

SAMPLE_ANALYSIS = Analysis.model_validate(
    {
        "referenceCode": "ANA-TEST-2024-01",
        "status": "Created",
        "shortTitle": "Test analysis",
    }
)

SAMPLE_PAPER = Paper.model_validate(
    {
        "referenceCode": "HDBS-2024-01",
        "status": "Phase 1 Active",
        "shortTitle": "Test paper",
    }
)

SAMPLE_CONF_NOTE = ConfNote.model_validate(
    {
        "temporaryReferenceCode": "CONF-HION-2024-01",
        "status": "Phase 1 Finished",
        "shortTitle": "Test conf note",
    }
)

SAMPLE_PUB_NOTE = PubNote.model_validate(
    {
        "temporaryReferenceCode": "PUB-EXOT-2026-03",
        "finalReferenceCode": "ATL-PHYS-PUB-2024-01",
        "status": "Phase 1 Finished",
        "shortTitle": "Test pub note",
    }
)

SAMPLE_PLOT = Plot.model_validate(
    {
        "referenceCode": "PLOT-MUON-2018-08",
        "status": "Phase 1 Finished",
        "shortTitle": "Test plot",
    }
)

SAMPLE_SEARCH = AnalysisSearchResult.model_validate(
    {
        "numberOfResults": 1,
        "results": [
            {
                "referenceCode": "ANA-TEST-2024-01",
                "status": "Phase 0 Active",
                "shortTitle": "Test analysis",
            }
        ],
    }
)

SAMPLE_PAPER_SEARCH = PaperSearchResult.model_validate(
    {
        "numberOfResults": 1,
        "results": [
            {
                "referenceCode": "HDBS-2024-01",
                "status": "Phase 2 Active",
                "shortTitle": "Test paper",
            }
        ],
    }
)

SAMPLE_CONF_NOTE_SEARCH = ConfNoteSearchResult.model_validate(
    {
        "numberOfResults": 1,
        "results": [
            {
                "temporaryReferenceCode": "CONF-HION-2024-01",
                "finalReferenceCode": "ATLAS-CONF-2024-001",
                "status": "Phase 1 Finished",
                "shortTitle": "Test conf note",
            }
        ],
    }
)

SAMPLE_PUB_NOTE_SEARCH = PubNoteSearchResult.model_validate(
    {
        "numberOfResults": 1,
        "results": [
            {
                "temporaryReferenceCode": "PUB-EXOT-2026-03",
                "finalReferenceCode": "ATL-PHYS-PUB-2024-01",
                "status": "Phase 1 Finished",
                "shortTitle": "Test pub note",
            }
        ],
    }
)

SAMPLE_PLOT_SEARCH = PlotSearchResult.model_validate(
    {
        "numberOfResults": 1,
        "results": [
            {
                "referenceCode": "PLOT-MUON-2018-08",
                "status": "Phase 1 Finished",
                "shortTitle": "Test plot",
            }
        ],
    }
)

SAMPLE_PUBLICATIONS = PublicationSearchResult.model_validate(
    {
        "numberOfResults": 1,
        "results": [
            {
                "referenceCode": "HDBS-2024-01",
                "type": "Paper",
                "shortTitle": "Test paper",
            }
        ],
    }
)
SAMPLE_PUBLICATION = PublicationSummary.model_validate(
    {"referenceCode": "HDBS-2024-01", "type": "Paper", "shortTitle": "Test paper"}
)

_HAN = {
    "cernCcid": "111111",
    "firstName": "Han",
    "lastName": "Solo",
    "email": "Han.Solo@star.wars",
}
_LEIA = {
    "cernCcid": "222222",
    "firstName": "Leia",
    "lastName": "Organa",
    "email": "Leia.Organa@star.wars",
}

SAMPLE_LEADGROUPS = LeadingGroupSearchResult.model_validate(
    {
        "numberOfResults": 2,
        "results": [
            {"name": "SUSY", "conveners": [_HAN, _LEIA]},
            {"name": "HDBS", "conveners": []},
        ],
    }
)

SAMPLE_SUBGROUPS = SubgroupSearchResult.model_validate(
    {
        "numberOfResults": 3,
        "results": [
            {"name": "HDBS-1", "conveners": [_HAN]},
            {"name": "HDBS-2"},
            {"name": "SUSY-2", "conveners": [_LEIA]},
        ],
    }
)

SAMPLE_TRIGGERS = TriggerSearchResult.model_validate(
    {
        "numberOfResults": 1,
        "results": [
            {"name": "HLT_e60", "year": "2024", "category": {"name": "electron"}}
        ],
    }
)


def _mock_glance(**overrides: object) -> MagicMock:
    """Return a MagicMock shaped like a Glance instance."""
    g = MagicMock()
    # Like the real Glance, entering the context manager yields the same client.
    g.__enter__.return_value = g
    g.analyses.search.return_value = SAMPLE_SEARCH
    g.analyses.get.return_value = SAMPLE_ANALYSIS
    g.papers.search.return_value = SAMPLE_PAPER_SEARCH
    g.papers.get.return_value = SAMPLE_PAPER
    g.confnotes.search.return_value = SAMPLE_CONF_NOTE_SEARCH
    g.confnotes.get.return_value = SAMPLE_CONF_NOTE
    g.pubnotes.search.return_value = SAMPLE_PUB_NOTE_SEARCH
    g.pubnotes.get.return_value = SAMPLE_PUB_NOTE
    g.plots.search.return_value = SAMPLE_PLOT_SEARCH
    g.plots.get.return_value = SAMPLE_PLOT
    g.publications.search.return_value = SAMPLE_PUBLICATIONS
    g.publications.get.return_value = SAMPLE_PUBLICATION
    g.leadinggroups.search.return_value = SAMPLE_LEADGROUPS
    g.subgroups.search.return_value = SAMPLE_SUBGROUPS
    g.triggers.search.return_value = SAMPLE_TRIGGERS
    for k, v in overrides.items():
        setattr(g, k, v)
    return g


# ---------------------------------------------------------------------------
# version
# ---------------------------------------------------------------------------


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


@pytest.mark.skipif(sys.platform == "win32", reason="pty module is POSIX-only")
def test_version_command_renders_ansi_on_a_real_tty() -> None:
    """Regression test for the v0.5.0 color/hyperlink regression.

    `TTY_COMPATIBLE=0` in pixi's test feature activation env used to leak
    into every `pixi run stare ...` invocation (the default environment
    includes the test feature), which disabled Rich's ANSI colors and OSC-8
    hyperlinks even on real terminals. This spawns the CLI in a subprocess
    connected to a real pty, with `TTY_COMPATIBLE` stripped from the child
    env, so it exercises Rich's actual isatty()-based color detection rather
    than whatever env pytest itself happens to run under.
    """
    env = os.environ.copy()
    env.pop("TTY_COMPATIBLE", None)

    master_fd, slave_fd = pty.openpty()
    try:
        proc = subprocess.Popen(
            [sys.executable, "-c", "from stare.cli import app; app()", "version"],
            stdout=slave_fd,
            stderr=slave_fd,
            env=env,
            close_fds=True,
        )
        os.close(slave_fd)
        slave_fd = -1

        chunks: list[bytes] = []
        # Bound the reads with a deadline so a wedged child can never hang
        # the suite: os.read on a pty blocks until the child writes or exits.
        deadline = time.monotonic() + 10
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([master_fd], [], [], remaining)[0]:
                proc.kill()
                break
            try:
                data = os.read(master_fd, 4096)
            except OSError:
                break
            if not data:
                break
            chunks.append(data)
    finally:
        if slave_fd != -1:
            os.close(slave_fd)
        os.close(master_fd)

    proc.wait(timeout=10)
    output = b"".join(chunks)
    assert proc.returncode == 0
    assert b"\x1b[" in output


# ---------------------------------------------------------------------------
# login / logout / auth status
# ---------------------------------------------------------------------------


def test_auth_login_command_calls_token_manager() -> None:
    mock_tm = MagicMock()
    mock_tm.login.return_value = None
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "login"])
    assert result.exit_code == 0
    mock_tm.login.assert_called_once()


def test_auth_login_shows_error_on_failure() -> None:
    mock_tm = MagicMock()
    mock_tm.login.side_effect = AuthenticationError("Auth failed")
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "login"])
    assert result.exit_code != 0
    assert "Auth failed" in result.output


def test_auth_login_manual_code_gives_up_quietly_on_eof() -> None:
    # Issue #101: with a non-interactive stdin, typer.prompt hits EOF and
    # raises Abort. The callback runs in TokenManager.login's background
    # thread, so an escaping Abort prints a traceback; it must return None
    # instead so login keeps waiting for the automatic redirect.
    manual_codes: list[str | None] = []

    def _login(**kwargs: object) -> None:
        get_manual_code = kwargs["get_manual_code"]
        assert callable(get_manual_code)
        manual_codes.append(get_manual_code())

    mock_tm = MagicMock()
    mock_tm.login.side_effect = _login
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "login"], input="")
    assert result.exit_code == 0, result.output
    assert manual_codes == [None]
    assert "Authenticated successfully" in result.output


def test_auth_login_is_not_offline_by_default() -> None:
    mock_tm = MagicMock()
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "login"])
    assert result.exit_code == 0
    assert mock_tm.login.call_args.kwargs["offline"] is False


def test_auth_login_offline_requests_offline_session() -> None:
    mock_tm = MagicMock()
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "login", "--offline"])
    assert result.exit_code == 0
    assert mock_tm.login.call_args.kwargs["offline"] is True
    assert "stare auth export" in result.output


def test_auth_logout_command_calls_token_manager() -> None:
    mock_tm = MagicMock()
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "logout"])
    assert result.exit_code == 0
    mock_tm.logout.assert_called_once()


def test_auth_logout_shows_error_on_failure() -> None:
    mock_tm = MagicMock()
    mock_tm.logout.side_effect = AuthenticationError("keyring locked")
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "logout"])
    assert result.exit_code != 0
    assert "keyring locked" in result.output


def test_auth_status_authenticated() -> None:
    mock_tm = MagicMock()
    mock_tm.is_authenticated.return_value = True
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "status"])
    assert result.exit_code == 0
    assert "authenticated" in result.output.lower()


def test_auth_status_not_authenticated() -> None:
    mock_tm = MagicMock()
    mock_tm.is_authenticated.return_value = False
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "status"])
    assert result.exit_code == 0
    assert "not authenticated" in result.output.lower()


def test_auth_info_shows_claims() -> None:
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = TokenInfo(
        is_expired=False,
        expires_at=int(__import__("time").time()) + 3600,
        claims=JwtClaims(
            preferred_username="kratsg",
            name="Giordon Stark",
            email="kratsg@cern.ch",
            sub="abc123",
        ),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    assert "kratsg" in result.output
    assert "Giordon Stark" in result.output


def test_auth_info_unauthenticated() -> None:
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = None
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code != 0


def test_auth_info_shows_expired_when_token_expired() -> None:
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = TokenInfo(
        is_expired=True,
        expires_at=int(__import__("time").time()) - 3600,
        claims=JwtClaims(preferred_username="kratsg"),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    assert "expired" in result.output.lower()


def test_auth_info_shows_expiring_soon_within_margin() -> None:
    """A token still valid but within the 60s refresh margin reads 'expiring soon'."""
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = TokenInfo(
        # is_expired bakes in a 60s margin, but the expiry is still in the future.
        is_expired=True,
        expires_at=int(__import__("time").time()) + 30,
        claims=JwtClaims(preferred_username="kratsg"),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    out = result.output.lower()
    assert "expiring soon" in out
    assert "expired" not in out


def test_auth_info_shows_audience_string() -> None:
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = TokenInfo(
        is_expired=False,
        expires_at=int(__import__("time").time()) + 3600,
        claims=JwtClaims(preferred_username="han.solo", aud="atlas-glance-api"),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    assert "atlas-glance-api" in result.output


def test_auth_info_shows_audience_list() -> None:
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = TokenInfo(
        is_expired=False,
        expires_at=int(__import__("time").time()) + 3600,
        claims=JwtClaims(preferred_username="han.solo", aud=["api-a", "api-b"]),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    assert "api-a" in result.output
    assert "api-b" in result.output


def test_auth_info_shows_roles() -> None:
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = TokenInfo(
        is_expired=False,
        expires_at=int(__import__("time").time()) + 3600,
        claims=JwtClaims(
            preferred_username="kratsg",
            name="Giordon Stark",
            cern_roles=["stare-user", "default-role"],
        ),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    assert "stare-user" in result.output


def test_auth_info_exchange_shows_claims() -> None:
    mock_tm = MagicMock()
    mock_tm.get_exchange_token_info.return_value = TokenInfo(
        is_expired=False,
        expires_at=int(__import__("time").time()) + 3600,
        claims=JwtClaims(
            preferred_username="han.solo",
            name="Han Solo",
            cern_roles=["stare-user"],
        ),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--exchange"])
    assert result.exit_code == 0
    assert "han.solo" in result.output
    assert "stare-user" in result.output


def test_auth_info_exchange_no_audience_shows_error() -> None:
    mock_tm = MagicMock()
    mock_tm.get_exchange_token_info.return_value = None
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--exchange"])
    assert result.exit_code != 0


def test_auth_info_access_token_prints_raw() -> None:
    mock_tm = MagicMock()
    mock_tm.get_pkce_access_token.return_value = "raw-pkce-access"
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--access-token"])
    assert result.exit_code == 0
    assert "raw-pkce-access" in result.output


def test_auth_info_id_token_prints_raw() -> None:
    mock_tm = MagicMock()
    mock_tm.get_pkce_id_token.return_value = "raw-id-token"
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--id-token"])
    assert result.exit_code == 0
    assert "raw-id-token" in result.output


def test_auth_info_id_token_missing_shows_error() -> None:
    mock_tm = MagicMock()
    mock_tm.get_pkce_id_token.return_value = None
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--id-token"])
    assert result.exit_code != 0


def test_auth_info_exchange_access_token_prints_raw() -> None:
    mock_tm = MagicMock()
    mock_tm.get_exchange_access_token.return_value = "raw-exchange-access"
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--exchange", "--access-token"])
    assert result.exit_code == 0
    assert "raw-exchange-access" in result.output


def test_auth_info_exchange_access_token_no_audience_shows_error() -> None:
    mock_tm = MagicMock()
    mock_tm.get_exchange_access_token.return_value = None
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--exchange", "--access-token"])
    assert result.exit_code != 0


def test_auth_info_exchange_id_token_shows_error() -> None:
    mock_tm = MagicMock()
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--exchange", "--id-token"])
    assert result.exit_code != 0


# ---------------------------------------------------------------------------
# analysis search
# ---------------------------------------------------------------------------


def test_analysis_search_default() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["analysis", "search"])
    assert result.exit_code == 0
    assert "ANA-TEST-2024-01" in result.output


def test_analysis_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["analysis", "search", "--query", "test"])
    assert result.exit_code == 0
    g.analyses.search.assert_called_once()
    call_kwargs = g.analyses.search.call_args.kwargs
    assert call_kwargs["query"] == "test"


def test_analysis_search_no_validate_flag() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["analysis", "search", "--query", "foo", "--no-validate"]
        )
    assert result.exit_code == 0
    call_kwargs = g.analyses.search.call_args.kwargs
    assert call_kwargs["validate_query"] is False


def test_analysis_search_dsl_error_shown_as_bad_parameter() -> None:
    g = _mock_glance()
    g.analyses.search.side_effect = DSLValidationError("unknown field 'foo'")
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["analysis", "search", "--query", "foo = bar"])
    assert result.exit_code != 0
    assert "unknown field" in result.output


def test_analysis_search_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["analysis", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data


def test_analysis_search_with_limit_and_offset() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        runner.invoke(app, ["analysis", "search", "--limit", "10", "--offset", "5"])
    call_kwargs = g.analyses.search.call_args.kwargs
    assert call_kwargs["limit"] == 10
    assert call_kwargs["offset"] == 5


def test_analysis_search_not_enough_results() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["analysis", "search", "--limit", "10", "--offset", "5"]
        )
    assert result.exit_code == 2
    assert "Invalid offset" in result.stderr
    assert "Invalid offset" not in result.stdout


# ---------------------------------------------------------------------------
# Glance client lifecycle
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        ["analysis", "search"],
        ["analysis", "get", "ANA-TEST-2024-01"],
        ["paper", "search", "--json"],
        ["leadinggroups", "search"],
    ],
)
def test_cli_closes_glance_client(args: list[str]) -> None:
    """Each command closes its Glance so pooled SSL sockets are not leaked."""
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    g.__exit__.assert_called_once()


def test_cli_closes_glance_client_on_api_error() -> None:
    g = _mock_glance()
    g.analyses.search.side_effect = AuthenticationError("Not authenticated")
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["analysis", "search"])
    assert result.exit_code == 1
    g.__exit__.assert_called_once()


def test_cli_reports_network_error_cleanly() -> None:
    """A timeout is reported as an error message and exit code 1, not a traceback."""
    g = _mock_glance()
    g.analyses.search.side_effect = NetworkError(
        "Could not reach the Glance API (ReadTimeout): The read operation timed out"
    )
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["analysis", "search"])
    assert result.exit_code == 1
    # Rich may wrap the message at the terminal width.
    assert "timed out" in " ".join(result.stderr.split())
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_cli_closes_glance_client_on_invalid_query() -> None:
    g = _mock_glance()
    g.analyses.search.side_effect = DSLValidationError("unknown field 'foo'")
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["analysis", "search", "-q", "foo = bar"])
    assert result.exit_code == 2
    g.__exit__.assert_called_once()


def test_cli_closes_glance_client_on_get_error() -> None:
    g = _mock_glance()
    g.analyses.get.side_effect = NotFoundError(404, "Not Found", "No such analysis")
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["analysis", "get", "ANA-NOPE-2024-01"])
    assert result.exit_code == 1
    g.__exit__.assert_called_once()


# ---------------------------------------------------------------------------
# analysis get
# ---------------------------------------------------------------------------


def test_analysis_get_command() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["analysis", "get", "ANA-TEST-2024-01"])
    assert result.exit_code == 0
    assert "ANA-TEST-2024-01" in result.output


def test_analysis_get_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["analysis", "get", "ANA-TEST-2024-01", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data.get("referenceCode") == "ANA-TEST-2024-01"


def test_analysis_get_not_found() -> None:
    g = _mock_glance()
    g.analyses.get.side_effect = NotFoundError(404, "Not Found", "No such analysis")
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["analysis", "get", "MISSING"])
    assert result.exit_code != 0


# ---------------------------------------------------------------------------
# paper search
# ---------------------------------------------------------------------------


def test_paper_search_default() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["paper", "search"])
    assert result.exit_code == 0
    assert "HDBS-2024-01" in result.output


def test_paper_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["paper", "search", "--query", "test"])
    assert result.exit_code == 0
    g.papers.search.assert_called_once()
    call_kwargs = g.papers.search.call_args.kwargs
    assert call_kwargs["query"] == "test"


def test_paper_search_no_validate_flag() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["paper", "search", "--query", "foo", "--no-validate"]
        )
    assert result.exit_code == 0
    call_kwargs = g.papers.search.call_args.kwargs
    assert call_kwargs["validate_query"] is False


def test_paper_search_dsl_error_shown_as_bad_parameter() -> None:
    g = _mock_glance()
    g.papers.search.side_effect = DSLValidationError("unknown field 'bar'")
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["paper", "search", "--query", "bar = baz"])
    assert result.exit_code != 0
    assert "unknown field" in result.output


def test_paper_search_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["paper", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data


def test_paper_search_with_limit_and_offset() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        runner.invoke(app, ["paper", "search", "--limit", "10", "--offset", "5"])
    call_kwargs = g.papers.search.call_args.kwargs
    assert call_kwargs["limit"] == 10
    assert call_kwargs["offset"] == 5


def test_paper_search_not_enough_results() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["paper", "search", "--limit", "10", "--offset", "5"]
        )
    assert result.exit_code == 2
    assert "Invalid offset" in result.stderr
    assert "Invalid offset" not in result.stdout


# ---------------------------------------------------------------------------
# paper get
# ---------------------------------------------------------------------------


def test_paper_get_command() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["paper", "get", "HDBS-2024-01"])
    assert result.exit_code == 0
    assert "HDBS-2024-01" in result.output


def test_paper_get_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["paper", "get", "HDBS-2024-01", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data.get("referenceCode") == "HDBS-2024-01"


# ---------------------------------------------------------------------------
# confnote get
# ---------------------------------------------------------------------------


def test_confnote_get_command() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["confnote", "get", "ATLAS-CONF-2024-001"])
    assert result.exit_code == 0
    assert g.confnotes.get.call_args.args[0] == "ATLAS-CONF-2024-001"


def test_confnote_get_json_output() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["confnote", "get", "ATLAS-CONF-2024-001", "--json"]
        )
    assert result.exit_code == 0
    assert g.confnotes.get.call_args.args[0] == "ATLAS-CONF-2024-001"


# ---------------------------------------------------------------------------
# confnote search
# ---------------------------------------------------------------------------


def test_confnote_search_default() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["confnote", "search"])
    assert result.exit_code == 0
    assert "ATLAS-CONF-2024-001" in result.output


def test_confnote_search_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["confnote", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data


def test_confnote_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["confnote", "search", "--query", "test"])
    assert result.exit_code == 0
    call_kwargs = g.confnotes.search.call_args.kwargs
    assert call_kwargs["query"] == "test"


def test_confnote_search_not_enough_results() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["confnote", "search", "--limit", "10", "--offset", "5"]
        )
    assert result.exit_code == 2
    assert "Invalid offset" in result.stderr
    assert "Invalid offset" not in result.stdout


# ---------------------------------------------------------------------------
# pubnote get
# ---------------------------------------------------------------------------


def test_pubnote_get_command() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["pubnote", "get", "ATL-PHYS-PUB-2024-01"])
    assert result.exit_code == 0
    assert "ATL-PHYS-PUB-2024-01" in result.output


def test_pubnote_get_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(
            app, ["pubnote", "get", "ATL-PHYS-PUB-2024-01", "--json"]
        )
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data.get("finalReferenceCode") == "ATL-PHYS-PUB-2024-01"


def test_pubnote_get_not_found() -> None:
    g = _mock_glance()
    g.pubnotes.get.side_effect = NotFoundError(404, "Not Found", "No such pub note")
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["pubnote", "get", "MISSING"])
    assert result.exit_code != 0


# ---------------------------------------------------------------------------
# pubnote search
# ---------------------------------------------------------------------------


def test_pubnote_search_default() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["pubnote", "search"])
    assert result.exit_code == 0
    assert "ATL-PHYS-PUB-2024-01" in result.output


def test_pubnote_search_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["pubnote", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data


def test_pubnote_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["pubnote", "search", "--query", "test"])
    assert result.exit_code == 0
    call_kwargs = g.pubnotes.search.call_args.kwargs
    assert call_kwargs["query"] == "test"


def test_pubnote_search_not_enough_results() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["pubnote", "search", "--limit", "10", "--offset", "5"]
        )
    assert result.exit_code == 2
    assert "Invalid offset" in result.stderr
    assert "Invalid offset" not in result.stdout


# ---------------------------------------------------------------------------
# plot get
# ---------------------------------------------------------------------------


def test_plot_get_command() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["plot", "get", "PLOT-MUON-2018-08"])
    assert result.exit_code == 0
    assert g.plots.get.call_args.args[0] == "PLOT-MUON-2018-08"


def test_plot_get_json_output() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["plot", "get", "PLOT-MUON-2018-08", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data.get("referenceCode") == "PLOT-MUON-2018-08"


# ---------------------------------------------------------------------------
# plot search
# ---------------------------------------------------------------------------


def test_plot_search_default() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["plot", "search"])
    assert result.exit_code == 0
    assert "PLOT-MUON-2018-08" in result.output


def test_plot_search_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["plot", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data


def test_plot_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["plot", "search", "--query", "test"])
    assert result.exit_code == 0
    call_kwargs = g.plots.search.call_args.kwargs
    assert call_kwargs["query"] == "test"


def test_plot_search_not_enough_results() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["plot", "search", "--limit", "10", "--offset", "5"]
        )
    assert result.exit_code == 2
    assert "Invalid offset" in result.stderr
    assert "Invalid offset" not in result.stdout


# ---------------------------------------------------------------------------
# publications search / get
# ---------------------------------------------------------------------------


def test_publications_search_command() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["publications", "search"])
    assert result.exit_code == 0
    assert "HDBS-2024-01" in result.output


def test_publications_search_json() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["publications", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "results" in data


def test_publications_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(
            app, ["publications", "search", "--query", "type = Paper"]
        )
    assert result.exit_code == 0
    call_kwargs = g.publications.search.call_args.kwargs
    assert call_kwargs.get("query") == "type = Paper"


def test_publications_get_command() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["publications", "get", "HDBS-2024-01"])
    assert result.exit_code == 0
    assert "HDBS-2024-01" in result.output


def test_publications_get_json() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["publications", "get", "HDBS-2024-01", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["referenceCode"] == "HDBS-2024-01"


# ---------------------------------------------------------------------------
# leadinggroups search
# ---------------------------------------------------------------------------


def test_leadinggroups_search_command() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["leadinggroups", "search"])
    assert result.exit_code == 0
    assert "SUSY" in result.output


def test_leadinggroups_search_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["leadinggroups", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data
    assert data["results"][0]["name"] == "SUSY"


@pytest.mark.parametrize(
    ("people", "expected"),
    [
        ([], ""),
        ([_HAN], "Han Solo"),
        ([_HAN, _LEIA], "Han Solo, Leia Organa"),
        ([{"lastName": "Solo"}], "Solo"),
        ([{"firstName": "Han", "lastName": None}], "Han"),
    ],
)
def test_format_people(people: list[dict[str, str | None]], expected: str) -> None:
    persons = [Person.model_validate(p) for p in people]
    assert utils.format_people(persons) == expected


def test_leadinggroups_search_no_json_shows_conveners() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(
            app, ["leadinggroups", "search", "--no-json"], terminal_width=200
        )
    assert result.exit_code == 0
    assert "Conveners" in result.output
    assert "Han Solo, Leia Organa" in result.output


def test_leadinggroups_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        runner.invoke(app, ["leadinggroups", "search", "--query", "name = SUSY"])
    call_kwargs = g.leadinggroups.search.call_args.kwargs
    assert call_kwargs.get("query") == "name = SUSY"


# ---------------------------------------------------------------------------
# subgroups search
# ---------------------------------------------------------------------------


def test_subgroups_search_command() -> None:
    # CliRunner is non-TTY → JSON by default; JSON output contains full names
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["subgroups", "search"])
    assert result.exit_code == 0
    assert "HDBS-1" in result.output


def test_subgroups_search_json_output() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["subgroups", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data
    assert data["results"][0]["name"] == "HDBS-1"


def test_subgroups_search_no_json_groups_by_prefix() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["subgroups", "search", "--no-json"])
    assert result.exit_code == 0
    # Prefixes appear as card/panel titles
    assert "HDBS" in result.output
    assert "SUSY" in result.output
    # Suffixes appear as subgroup names within each card
    assert "1" in result.output  # from HDBS-1
    assert "2" in result.output  # from HDBS-2 and SUSY-2
    # Full "PREFIX-suffix" strings should not appear (split into heading + content)
    assert "HDBS-1" not in result.output
    assert "SUSY-2" not in result.output


def test_subgroups_search_no_json_shows_conveners() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(
            app, ["subgroups", "search", "--no-json"], terminal_width=200
        )
    assert result.exit_code == 0
    assert "Han Solo" in result.output
    assert "Leia Organa" in result.output


def test_subgroups_search_no_json_same_prefix_grouped_together() -> None:
    # HDBS-1 and HDBS-2 both appear under a single HDBS card
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["subgroups", "search", "--no-json"])
    # "HDBS" should appear only once (one card per prefix, not two)
    assert result.output.count("HDBS") == 1


def test_subgroups_search_no_json_name_without_dash() -> None:
    nodash = SubgroupSearchResult.model_validate(
        {"numberOfResults": 1, "results": [{"name": "STANDALONE"}]}
    )
    g = _mock_glance()
    g.subgroups.search.return_value = nodash
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["subgroups", "search", "--no-json"])
    assert result.exit_code == 0
    assert "STANDALONE" in result.output


# ---------------------------------------------------------------------------
# triggers search
# ---------------------------------------------------------------------------


def test_triggers_search_command() -> None:
    # CliRunner is non-TTY → JSON by default; JSON output contains full name
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["triggers", "search"])
    assert result.exit_code == 0
    assert "HLT_e60" in result.output


def test_triggers_search_no_json_renders_styled_name() -> None:
    multi = TriggerSearchResult.model_validate(
        {
            "numberOfResults": 1,
            "results": [
                {
                    "name": "HLT_2mu14_lhmedium_L12MU10",
                    "year": "2022",
                    "category": {"name": "primary"},
                }
            ],
        }
    )
    g = _mock_glance()
    g.triggers.search.return_value = multi
    with patch("stare.cli.utils.make_glance", return_value=g):
        result = runner.invoke(app, ["triggers", "search", "--no-json"])
    assert result.exit_code == 0
    assert "2mu14" in result.output
    assert "lhmedium" in result.output
    assert "L12MU10" in result.output


def test_render_trigger_name_plain_text_contains_all_parts() -> None:
    text = _render_trigger_name("HLT_2mu14_lhmedium_L12MU10")
    assert "2mu14" in text.plain
    assert "lhmedium" in text.plain
    assert "L12MU10" in text.plain


def test_render_trigger_name_no_hlt_prefix_returned_verbatim() -> None:
    text = _render_trigger_name("L1_MU10")
    assert text.plain == "L1_MU10"


def test_render_trigger_name_empty_string() -> None:
    text = _render_trigger_name("")
    assert text.plain == ""


def test_obj_re_matches_photon_g_tokens() -> None:
    # g## is already handled — confirm it does NOT accidentally fall through to dim

    assert _OBJ_RE.match("g25") is not None
    assert _OBJ_RE.match("2g20") is not None
    assert _OBJ_RE.match("g0") is not None
    m = _OBJ_RE.match("g25")
    assert m is not None
    assert m.group(2) == "g"


def test_obj_re_matches_xs_tokens() -> None:

    assert _OBJ_RE.match("xs30") is not None
    assert _OBJ_RE.match("xs15") is not None
    m = _OBJ_RE.match("xs30")
    assert m is not None
    assert m.group(2) == "xs"


def test_render_trigger_name_xs_object_in_plain() -> None:
    text = _render_trigger_name("HLT_e18_etcut_xs30_L1EM15_XEHT35")
    assert "e18" in text.plain
    assert "xs30" in text.plain


def test_render_category_plain_text_preserved() -> None:

    assert _render_category("primary").plain == "primary"
    assert _render_category("backup").plain == "backup"
    assert _render_category("disabled").plain == "disabled"
    assert _render_category("support").plain == "support"
    assert _render_category("").plain == ""


def test_triggers_search_no_json_shows_category() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["triggers", "search", "--no-json"])
    assert result.exit_code == 0
    assert "electron" in result.output  # category name from SAMPLE_TRIGGERS


def test_triggers_search_json() -> None:
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["triggers", "search", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data


def test_triggers_search_with_query() -> None:
    g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=g):
        runner.invoke(app, ["triggers", "search", "--query", "year = 2024"])
    call_kwargs = g.triggers.search.call_args.kwargs
    assert call_kwargs.get("query") == "year = 2024"


# ---------------------------------------------------------------------------
# TTY auto-detection
# ---------------------------------------------------------------------------


def test_auto_detect_non_tty_emits_json() -> None:
    """CliRunner captures stdout (not a TTY) → JSON emitted without --json."""
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["analysis", "search"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "numberOfResults" in data


def test_no_json_forces_rich_table() -> None:
    """--no-json overrides auto-detect and renders a Rich table."""
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["analysis", "search", "--no-json"])
    assert result.exit_code == 0
    # Rich table output is not valid JSON
    try:
        json.loads(result.output)
        is_json = True
    except json.JSONDecodeError:
        is_json = False
    assert not is_json
    assert "ANA-TEST-2024-01" in result.output


def test_no_json_paper_search_forces_rich_table() -> None:
    """--no-json on paper search renders a Rich table."""
    with patch("stare.cli.utils.make_glance", return_value=_mock_glance()):
        result = runner.invoke(app, ["paper", "search", "--no-json"])
    assert result.exit_code == 0
    try:
        json.loads(result.output)
        is_json = True
    except json.JSONDecodeError:
        is_json = False
    assert not is_json
    assert "HDBS-2024-01" in result.output


# ---------------------------------------------------------------------------
# ResponseParseError — snippet panels in handle_error
# ---------------------------------------------------------------------------


def _make_parse_error(
    *,
    loc_str: str = "results",
    snippet: object = None,
    raw_data: object = None,
) -> ResponseParseError:
    """Build a ResponseParseError with one enriched detail for testing."""
    detail = EnrichedErrorResponse(
        loc=("results",),
        loc_str=loc_str,
        message="list type expected",
        snippet=snippet,
    )
    return ResponseParseError(
        f"Failed to parse AnalysisSearchResult (1 validation error):\n  1. {loc_str}: list type expected",
        raw_data=raw_data,
        details=[detail],
    )


def test_analysis_search_prints_snippet_panel_on_parse_error() -> None:
    """handle_error renders a JSON snippet panel for each enriched detail."""
    bad_snippet = {"results": "not-a-list"}
    exc = _make_parse_error(snippet=bad_snippet)
    mock_g = _mock_glance()
    mock_g.analyses.search.side_effect = exc
    with patch("stare.cli.utils.make_glance", return_value=mock_g):
        result = runner.invoke(app, ["analysis", "search", "--no-json"])
    assert result.exit_code == 1
    assert "Error:" in result.output
    assert "validation error" in result.output.lower()
    # snippet panel title contains the loc_str
    assert "results" in result.output
    # snippet body contains the bad value
    assert "not-a-list" in result.output
    # raw-response panel not shown without verbose
    assert "Raw API Response" not in result.output


def test_analysis_search_verbose_includes_raw_panel() -> None:
    """With --verbose, a Raw API Response panel is emitted when raw_data is set."""
    bad_snippet = {"results": "not-a-list"}
    exc = _make_parse_error(snippet=bad_snippet, raw_data={"results": "not-a-list"})
    mock_g = _mock_glance()
    mock_g.analyses.search.side_effect = exc
    with patch("stare.cli.utils.make_glance", return_value=mock_g):
        result = runner.invoke(app, ["analysis", "search", "--verbose", "--no-json"])
    assert result.exit_code == 1
    assert "Raw API Response" in result.output


def test_analysis_search_passes_verbose_to_client() -> None:
    """--verbose is forwarded as verbose=True to the resource search call."""
    mock_g = _mock_glance()
    with patch("stare.cli.utils.make_glance", return_value=mock_g):
        runner.invoke(app, ["analysis", "search", "--verbose"])
    assert mock_g.analyses.search.call_args.kwargs.get("verbose") is True


def test_analysis_search_skips_snippet_panel_when_snippet_is_none() -> None:
    """When detail.snippet is None, no panel is emitted for that detail."""
    exc = _make_parse_error(snippet=None)
    mock_g = _mock_glance()
    mock_g.analyses.search.side_effect = exc
    with patch("stare.cli.utils.make_glance", return_value=mock_g):
        result = runner.invoke(app, ["analysis", "search", "--no-json"])
    assert result.exit_code == 1
    assert "Error:" in result.output
    assert "Raw API Response" not in result.output


# ---------------------------------------------------------------------------
# auth info session rows / auth export / auth import
# ---------------------------------------------------------------------------


def _info_tm(session: SessionInfo | None) -> MagicMock:
    mock_tm = MagicMock()
    mock_tm.get_token_info.return_value = TokenInfo(
        is_expired=False,
        expires_at=int(time.time()) + 3600,
        claims=JwtClaims(preferred_username="han.solo"),
    )
    mock_tm.get_session_info.return_value = session
    return mock_tm


def test_auth_info_shows_offline_session() -> None:
    mock_tm = _info_tm(SessionInfo(offline=True, refresh_expires_at=None))
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    assert "Session" in result.output
    assert "offline" in result.output
    assert "idle" in result.output


def test_auth_info_shows_online_session_refresh_expiry() -> None:
    exp = int(time.time()) + 7200
    mock_tm = _info_tm(SessionInfo(offline=False, refresh_expires_at=exp))
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info"])
    assert result.exit_code == 0
    assert "online" in result.output
    assert time.strftime("%Y-%m-%d", time.gmtime(exp)) in result.output


def test_auth_info_exchange_omits_session_row() -> None:
    mock_tm = MagicMock()
    mock_tm.get_exchange_token_info.return_value = TokenInfo(
        is_expired=False,
        expires_at=int(time.time()) + 3600,
        claims=JwtClaims(preferred_username="han.solo"),
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "info", "--exchange"])
    assert result.exit_code == 0
    assert "Session" not in result.output
    mock_tm.get_session_info.assert_not_called()


def test_auth_export_prints_token_to_stdout_and_warning_to_stderr() -> None:
    mock_tm = MagicMock()
    mock_tm.export_refresh_token.return_value = "offline-refresh-token"
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "export"])
    assert result.exit_code == 0
    assert result.stdout == "offline-refresh-token\n"
    assert "one host" in result.stderr
    mock_tm.export_refresh_token.assert_called_once_with(move=False)


def test_auth_export_move_deletes_local_copy() -> None:
    mock_tm = MagicMock()
    mock_tm.export_refresh_token.return_value = "offline-refresh-token"
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "export", "--move"])
    assert result.exit_code == 0
    assert result.stdout == "offline-refresh-token\n"
    assert "deleted" in result.stderr.lower()
    mock_tm.export_refresh_token.assert_called_once_with(move=True)


def test_auth_export_shows_error_for_online_session() -> None:
    mock_tm = MagicMock()
    mock_tm.export_refresh_token.side_effect = AuthenticationError(
        "The stored session is not an offline session"
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "export"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "not an offline session" in result.stderr


def test_auth_import_reads_token_from_stdin() -> None:
    mock_tm = MagicMock()
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "import"], input="offline-refresh-token\n")
    assert result.exit_code == 0
    mock_tm.import_refresh_token.assert_called_once_with("offline-refresh-token\n")
    assert "imported" in result.output.lower()


def test_auth_import_shows_error_on_rejected_token() -> None:
    mock_tm = MagicMock()
    mock_tm.import_refresh_token.side_effect = AuthenticationError(
        "Not an offline refresh token."
    )
    with patch("stare.cli.utils.make_token_manager", return_value=mock_tm):
        result = runner.invoke(app, ["auth", "import"], input="bogus\n")
    assert result.exit_code == 1
    assert "Not an offline refresh token" in result.output


def test_auth_import_prompts_with_hidden_input_on_tty() -> None:
    mock_tm = MagicMock()
    fake_sys = MagicMock()
    fake_sys.stdin.isatty.return_value = True
    with (
        patch("stare.cli.utils.make_token_manager", return_value=mock_tm),
        patch("stare.cli.auth.sys", fake_sys),
        patch("stare.cli.auth.typer.prompt", return_value="pasted-token") as prompt,
    ):
        result = runner.invoke(app, ["auth", "import"])
    assert result.exit_code == 0
    assert prompt.call_args.kwargs["hide_input"] is True
    mock_tm.import_refresh_token.assert_called_once_with("pasted-token")


# ---------------------------------------------------------------------------
# Shared help text
# ---------------------------------------------------------------------------

_SEARCH_APPS = [
    "analysis",
    "paper",
    "confnote",
    "pubnote",
    "plot",
    "publications",
    "leadinggroups",
    "subgroups",
    "triggers",
]


@pytest.mark.parametrize("resource", _SEARCH_APPS)
def test_search_command_uses_shared_output_help(resource: str) -> None:
    """The output-format paragraph comes from one constant, not each docstring."""
    group = typer.main.get_command(app)
    assert isinstance(group, typer.core.TyperGroup)
    sub = group.commands[resource]
    assert isinstance(sub, typer.core.TyperGroup)
    search = sub.commands["search"]
    assert search.epilog == OUTPUT_HELP
    assert "auto-detects" not in (search.help or "")


@pytest.mark.parametrize("resource", _SEARCH_APPS)
def test_search_help_shows_output_help(resource: str) -> None:
    result = runner.invoke(app, [resource, "search", "--help"], env={"COLUMNS": "200"})
    assert result.exit_code == 0
    assert (
        "Output auto-detects: Rich table when stdout is a terminal, JSON when piped."
        in result.output
    )
