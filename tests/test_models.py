"""Tests for all stare pydantic models."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path

import pytest
from rich.console import Console
from rich.panel import Panel

from stare.exceptions import ResponseParseError
from stare.models.analysis import Analysis, AnalysisMetadata, AnalysisPhase0
from stare.models.common import (
    AmiGlanceLink,
    AnalysisFramework,
    AnalysisTeam,
    AnalysisTeamMember,
    Collision,
    Collisions,
    Dataset,
    Documentation,
    EditorialBoard,
    EditorialBoardMember,
    Group,
    Groups,
    Link,
    Meeting,
    Metadata,
    Person,
    RelatedPublication,
    RequiredLink,
    Team,
    TeamMember,
    _extract_context,
)
from stare.models.confnote import ConfNote, ConfNotePhase1
from stare.models.enums import ConfnotePhase1State, MeetingType
from stare.models.errors import ApiErrorResponse
from stare.models.paper import Paper, PaperPhase1, PaperPhase2, PublicationPhase
from stare.models.plot import Plot, PlotPhase1
from stare.models.pubnote import PubNote, PubNotePhase1, Readers
from stare.models.search import (
    AnalysisSearchResult,
    ConfNoteSearchResult,
    LeadingGroup,
    LeadingGroupSearchResult,
    PaperSearchResult,
    PlotSearchResult,
    PublicationSearchResult,
    PublicationSummary,
    PubNoteSearchResult,
    Subgroup,
    SubgroupSearchResult,
    Trigger,
    TriggerSearchResult,
)

# ---------------------------------------------------------------------------
# Common models
# ---------------------------------------------------------------------------


class TestPerson:
    def test_basic_parse(self) -> None:
        p = Person.model_validate(
            {
                "cernCcid": "gstark",
                "firstName": "Giordon",
                "lastName": "Stark",
                "email": "g@cern.ch",
            }
        )
        assert p.cern_ccid == "gstark"
        assert p.first_name == "Giordon"
        assert p.last_name == "Stark"
        assert p.email == "g@cern.ch"

    def test_optional_fields_default_none(self) -> None:
        p = Person.model_validate({})
        assert p.cern_ccid is None
        assert p.email is None

    def test_round_trip(self) -> None:
        data = {
            "cernCcid": "abc",
            "firstName": "A",
            "lastName": "B",
            "email": "a@b.com",
        }
        p = Person.model_validate(data)
        dumped = p.model_dump(by_alias=True, exclude_none=True)
        assert dumped["cernCcid"] == "abc"


class TestTeamMember:
    def test_inherits_person(self) -> None:
        m = TeamMember.model_validate(
            {
                "cernCcid": "x",
                "firstName": "X",
                "lastName": "Y",
                "email": "x@y.com",
                "isContactEditor": True,
            }
        )
        assert m.cern_ccid == "x"
        assert m.is_contact_editor is True
        assert m.is_analysis_contact is None

    def test_is_contact_editor_required(self) -> None:
        with pytest.raises(ResponseParseError):
            TeamMember.model_validate({})

    def test_is_analysis_contact_optional(self) -> None:
        m = TeamMember.model_validate({"isContactEditor": False})
        assert m.is_analysis_contact is None

    def test_is_analysis_contact_accepts_null(self) -> None:
        m = TeamMember.model_validate(
            {"isContactEditor": False, "isAnalysisContact": None}
        )
        assert m.is_analysis_contact is None


class TestAnalysisTeamMember:
    def test_parse_with_is_analysis_contact(self) -> None:
        m = AnalysisTeamMember.model_validate(
            {"isContactEditor": True, "isAnalysisContact": False}
        )
        assert m.is_contact_editor is True
        assert m.is_analysis_contact is False

    def test_is_analysis_contact_required(self) -> None:
        with pytest.raises(ResponseParseError):
            AnalysisTeamMember.model_validate({"isContactEditor": True})

    def test_is_analysis_contact_non_nullable(self) -> None:
        with pytest.raises(ResponseParseError):
            AnalysisTeamMember.model_validate(
                {"isContactEditor": True, "isAnalysisContact": None}
            )


class TestEditorialBoardMember:
    def test_parse(self) -> None:
        m = EditorialBoardMember.model_validate(
            {
                "cernCcid": "abc",
                "firstName": "A",
                "lastName": "B",
                "email": "a@b.com",
                "isChair": True,
                "isExOfficio": False,
            }
        )
        assert m.is_chair is True
        assert m.is_ex_officio is False

    def test_required_flags(self) -> None:
        with pytest.raises(ResponseParseError):
            EditorialBoardMember.model_validate({})


class TestGroups:
    def test_parse(self) -> None:
        g = Groups.model_validate(
            {
                "leadingGroup": {"name": "SUSY"},
                "leadingSubgroup": {"name": "SUSY-Run2"},
                "subgroups": [{"name": "Run2"}],
                "otherGroups": [],
            }
        )
        assert g.leading_group is not None
        assert g.leading_group.name == "SUSY"
        assert g.leading_subgroup is not None
        assert g.leading_subgroup.name == "SUSY-Run2"
        assert g.subgroups[0].name == "Run2"
        assert g.other_groups == []

    def test_leading_subgroup_optional(self) -> None:
        g = Groups.model_validate({"leadingGroup": {"name": "SUSY"}})
        assert g.leading_subgroup is None

    def test_all_optional(self) -> None:
        g = Groups.model_validate({})
        assert g.leading_group is None
        assert g.leading_subgroup is None

    def test_group_name_required(self) -> None:
        with pytest.raises(ResponseParseError):
            Group.model_validate({})

    def test_rich_includes_leading_subgroup(self) -> None:
        g = Groups.model_validate(
            {
                "leadingGroup": {"name": "SUSY"},
                "leadingSubgroup": {"name": "SUSY-Run2"},
            }
        )
        result = g.__rich__()
        assert isinstance(result, Panel)
        console = _make_console()
        console.print(result)
        text = console.export_text()
        assert "Leading Subgroup" in text
        assert "SUSY-Run2" in text


class TestCollision:
    def test_parse(self) -> None:
        c = Collision.model_validate(
            {
                "type": "p-p",
                "year": "2018",
                "run": "2",
                "ecmValue": "13",
                "ecmUnit": "TeV",
                "luminosityValue": "139",
                "luminosityUnit": "fb-1",
            }
        )
        assert c.type == "p-p"
        assert c.ecm_value == "13"
        assert c.luminosity_unit == "fb-1"

    def test_luminosity_value_optional(self) -> None:
        c = Collision.model_validate(
            {
                "type": "p-p",
                "year": "2018",
                "run": "2",
                "ecmValue": "13",
                "ecmUnit": "TeV",
                "luminosityUnit": "fb-1",
            }
        )
        assert c.luminosity_value is None

    def test_all_fields_optional(self) -> None:
        c = Collision.model_validate({})
        assert c.type is None
        assert c.year is None
        assert c.run is None
        assert c.ecm_value is None
        assert c.ecm_unit is None
        assert c.luminosity_value is None
        assert c.luminosity_unit is None

    def test_partial_fields(self) -> None:
        c = Collision.model_validate({"type": "p-p", "year": "2018"})
        assert c.type == "p-p"
        assert c.year == "2018"
        assert c.run is None
        assert c.ecm_value is None
        assert c.ecm_unit is None
        assert c.luminosity_unit is None


class TestMetadata:
    def test_parse_keywords(self) -> None:
        m = Metadata.model_validate(
            {"keywords": [{"name": "Higgs"}, {"name": "di-boson"}]}
        )
        assert m.keywords[0].name == "Higgs"
        assert m.keywords[1].name == "di-boson"

    def test_collisions(self) -> None:
        m = Metadata.model_validate(
            {
                "collisions": [
                    {
                        "type": "p-p",
                        "year": "2018",
                        "run": "2",
                        "ecmValue": "13",
                        "ecmUnit": "TeV",
                        "luminosityValue": "139",
                        "luminosityUnit": "fb-1",
                    }
                ]
            }
        )
        assert m.collisions is not None
        assert len(m.collisions) == 1
        assert m.collisions[0].type == "p-p"

    def test_optional_fields(self) -> None:
        m = Metadata.model_validate({})
        assert m.keywords == []
        assert m.statistical_tools == []
        assert m.mva_ml_tools == []


class TestDocumentation:
    def test_parse(self) -> None:
        d = Documentation.model_validate(
            {
                "repositories": [
                    {
                        "gitlabId": "123",
                        "type": "INT",
                        "url": "https://gitlab.cern.ch/r",
                    }
                ],
                "supportingInternalDocuments": [
                    {"label": "Note", "url": "https://cds.cern.ch/n"}
                ],
            }
        )
        assert d.repositories[0].gitlab_id == "123"
        assert d.supporting_internal_documents[0].label == "Note"


class TestMeeting:
    def test_parse(self) -> None:
        m = Meeting.model_validate(
            {
                "title": "EOI",
                "date": "2023-01-15",
                "comments": "ok",
                "label": "Indico",
                "url": "https://indico.cern.ch/e/1",
            }
        )
        assert m.title == "EOI"
        assert m.link is not None
        assert m.link.label == "Indico"
        assert m.link.url == "https://indico.cern.ch/e/1"

    def test_all_optional(self) -> None:
        m = Meeting.model_validate({})
        assert m.title is None
        assert m.link is None

    def test_date_is_plain_date(self) -> None:
        # the API reports meeting dates as YYYY-MM-DD with no time or offset
        m = Meeting.model_validate({"date": "2018-11-28"})
        assert type(m.date) is date
        assert m.date == date(2018, 11, 28)
        assert m.model_dump(mode="json")["date"] == "2018-11-28"

    def test_label_only_preserves_link(self) -> None:
        m = Meeting.model_validate({"title": "EOI", "label": "Indico"})
        assert m.title == "EOI"
        assert m.link is not None
        assert m.link.label == "Indico"
        assert m.link.url is None


class TestLink:
    def test_parse(self) -> None:
        link = Link.model_validate({"label": "AMI", "url": "https://ami.cern.ch"})
        assert link.label == "AMI"
        assert link.url == "https://ami.cern.ch"

    def test_rich_with_url(self) -> None:
        link = Link.model_validate({"label": "Indico", "url": "https://indico.cern.ch"})
        console = Console(record=True, force_terminal=True, width=120)
        console.print(link)
        output = console.export_text(styles=True)
        assert "Indico" in output

    def test_url_required(self) -> None:
        with pytest.raises(ResponseParseError):
            RequiredLink.model_validate({"label": "No link"})

    def test_label_only_link(self) -> None:
        link = Link.model_validate({"label": "No url"})
        assert link.label == "No url"
        assert link.url is None

    def test_empty_link(self) -> None:
        link = Link.model_validate({})
        assert link.label is None
        assert link.url is None


class TestRequiredLink:
    def test_parse(self) -> None:
        rl = RequiredLink.model_validate({"label": "AMI", "url": "https://ami.cern.ch"})
        assert rl.url == "https://ami.cern.ch"
        assert isinstance(rl, Link)

    def test_url_non_nullable(self) -> None:
        with pytest.raises(ResponseParseError):
            RequiredLink.model_validate({"url": None})

    def test_ami_glance_link_is_required_link(self) -> None:
        a = AmiGlanceLink.model_validate({"label": "AMI", "url": "https://ami.cern.ch"})
        assert isinstance(a, RequiredLink)
        assert isinstance(a, Link)
        assert a.label == "AMI"


class TestRelatedPublication:
    def test_parse(self) -> None:
        r = RelatedPublication.model_validate(
            {"referenceCode": "HDBS-2018-33", "type": "Paper"}
        )
        assert r.reference_code == "HDBS-2018-33"
        assert r.type == "Paper"

    def test_reference_code_optional(self) -> None:
        r = RelatedPublication.model_validate({"type": "Paper"})
        assert r.reference_code is None

    def test_type_required(self) -> None:
        with pytest.raises(ResponseParseError):
            RelatedPublication.model_validate({"referenceCode": "HDBS-2018-33"})


# ---------------------------------------------------------------------------
# Analysis models
# ---------------------------------------------------------------------------


class TestAnalysisPhase0:
    def test_parse_minimal(self) -> None:
        p = AnalysisPhase0.model_validate(
            {"state": "Phase 0 Data", "startDate": "2022-01-01"}
        )
        assert p.state == "Phase 0 Data"
        assert p.start_date == date(2022, 1, 1)

    def test_meetings_parsed(self) -> None:
        p = AnalysisPhase0.model_validate(
            {
                "eoiMeetings": [
                    {
                        "title": "EOI",
                        "date": "2022-03-01",
                        "comments": "",
                        "label": "Indico",
                        "url": "https://indico.cern.ch",
                    }
                ],
                "approvalMeetings": [],
            }
        )
        eoi = [m for m in p.meetings if m.meeting_type == MeetingType.EOI]
        approval = [m for m in p.meetings if m.meeting_type == MeetingType.APPROVAL]
        assert len(eoi) == 1
        assert eoi[0].title == "EOI"
        assert approval == []

    def test_meetings_round_trip(self) -> None:
        p = AnalysisPhase0.model_validate(
            {
                "eoiMeetings": [{"title": "EOI", "date": "2022-03-01", "comments": ""}],
                "approvalMeetings": [{"title": "Approval", "date": "2023-01-01"}],
            }
        )
        dumped = p.model_dump(by_alias=True)
        assert len(dumped["eoiMeetings"]) == 1
        assert dumped["eoiMeetings"][0]["title"] == "EOI"
        assert len(dumped["approvalMeetings"]) == 1
        assert dumped["editorialBoardRequestMeetings"] == []
        assert dumped["preApprovalMeetings"] == []

    def test_editorial_board(self) -> None:
        p = AnalysisPhase0.model_validate(
            {
                "editorialBoard": [
                    {
                        "cernCcid": "x",
                        "firstName": "A",
                        "lastName": "B",
                        "email": "a@b.com",
                        "isChair": True,
                        "isExOfficio": False,
                    }
                ]
            }
        )
        assert len(p.editorial_board) == 1
        assert p.editorial_board[0].is_chair is True

    def test_optional_fields(self) -> None:
        p = AnalysisPhase0.model_validate({})
        assert p.state is None
        assert p.meetings == []


class TestAnalysis:
    def test_minimal_parse(self) -> None:
        a = Analysis.model_validate(
            {
                "referenceCode": "ANA-HION-2018-01",
                "status": "Created",
                "shortTitle": "My analysis",
                "creationDate": "2022-01-01",
            }
        )
        assert a.reference_code == "ANA-HION-2018-01"
        assert a.status == "Created"
        assert a.short_title == "My analysis"

    def test_nested_groups(self) -> None:
        a = Analysis.model_validate(
            {
                "referenceCode": "ANA-SUSY-2020-01",
                "status": "Created",
                "groups": {
                    "leadingGroup": {"name": "SUSY"},
                    "subgroups": [],
                    "otherGroups": [],
                },
            }
        )
        assert a.groups is not None
        assert a.groups.leading_group is not None
        assert a.groups.leading_group.name == "SUSY"

    def test_nested_phase0(self) -> None:
        a = Analysis.model_validate(
            {
                "referenceCode": "ANA-X-2021-01",
                "status": "Created",
                "phase0": {"state": "Approval acceptance", "startDate": "2021-01-01"},
            }
        )
        assert a.phase0 is not None
        assert a.phase0.state == "Approval acceptance"

    def test_analysis_team(self) -> None:
        a = Analysis.model_validate(
            {
                "referenceCode": "ANA-X-2021-01",
                "status": "Created",
                "analysisTeam": [
                    {
                        "cernCcid": "u1",
                        "firstName": "A",
                        "lastName": "B",
                        "email": "a@b.com",
                        "isContactEditor": True,
                        "isAnalysisContact": False,
                    }
                ],
            }
        )
        assert len(a.analysis_team) == 1
        assert a.analysis_team[0].cern_ccid == "u1"

    def test_not_all_optional(self) -> None:
        with pytest.raises(ResponseParseError):
            Analysis.model_validate({})

    def test_extra_metadata_dict_is_preserved(self) -> None:
        a = Analysis.model_validate(
            {
                "referenceCode": "ANA-EXOT-2024-01",
                "status": "Created",
                "extraMetadata": {"key": "value"},
            }
        )
        assert a.extra_metadata == {"key": "value"}

    def test_extra_metadata_none_is_preserved(self) -> None:
        a = Analysis.model_validate(
            {"referenceCode": "ANA-EXOT-2024-01", "status": "Created"}
        )
        assert a.extra_metadata is None

    def test_extra_metadata_non_dict_coerced_with_warning(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="stare"):
            a = Analysis.model_validate(
                {
                    "referenceCode": "ANA-SUSY-2019-04",
                    "status": "Created",
                    "extraMetadata": "invalid JSON",
                }
            )
        assert a.extra_metadata == {}
        assert "ANA-SUSY-2019-04" in caplog.text
        assert "extraMetadata" in caplog.text

    def test_extra_metadata_non_dict_unknown_ref(self, caplog) -> None:
        with (
            caplog.at_level(logging.WARNING, logger="stare"),
            pytest.raises(ResponseParseError),
        ):
            Analysis.model_validate({"extraMetadata": 42})
        assert "<unknown>" in caplog.text

    def test_round_trip_aliases(self) -> None:
        data = {
            "referenceCode": "ANA-X-2021-01",
            "status": "Created",
            "shortTitle": "Short",
            "publicShortTitle": "Public",
        }
        a = Analysis.model_validate(data)
        dumped = a.model_dump(by_alias=True, exclude_none=True)
        assert dumped["referenceCode"] == "ANA-X-2021-01"
        assert dumped["publicShortTitle"] == "Public"

    def test_lenient_status_accepts_unknown(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="stare"):
            a = Analysis.model_validate(
                {
                    "referenceCode": "ANA-HION-2018-01",
                    "status": "Brand New Status",
                }
            )
        assert a.status == "Brand New Status"
        assert "AnalysisStatus" in caplog.text

    def test_unknown_meeting_type_survives_round_trip(self, caplog) -> None:
        # A new API meeting key would surface as an unknown lenient meeting_type;
        # serialization must not silently drop it.
        a = AnalysisPhase0.model_validate(
            {"meetings": [{"title": "Mystery", "meetingType": "brand_new_meeting"}]}
        )
        assert a.meetings[0].meeting_type == "brand_new_meeting"
        with caplog.at_level(logging.WARNING, logger="stare"):
            dumped = a.model_dump(by_alias=True)
        assert any(m["title"] == "Mystery" for m in dumped["meetings"])
        assert "brand_new_meeting" in caplog.text


# ---------------------------------------------------------------------------
# Paper models
# ---------------------------------------------------------------------------


class TestPaperPhase1:
    def test_draft_released_date(self) -> None:
        p = PaperPhase1.model_validate({"draftReleasedDate": "2024-06-01"})
        assert p.draft_released_date is not None
        assert p.draft_released_date == date(2024, 6, 1)

    def test_draft1_cds_url(self) -> None:
        p = PaperPhase1.model_validate(
            {"draft1CdsUrl": "https://cds.cern.ch/record/0000101"}
        )
        assert p.draft1_cds_url == "https://cds.cern.ch/record/0000101"

    def test_all_optional(self) -> None:
        p = PaperPhase1.model_validate({})
        assert p.state is None
        assert p.draft_released_date is None
        assert p.draft1_cds_url is None


class TestPaperPhase2:
    def test_draft2_fields(self) -> None:
        p = PaperPhase2.model_validate(
            {
                "draft2ReleasedDate": "2024-07-01",
                "draft2CernSignOffDate": "2024-08-01",
                "preliminaryPlotsAndResultsReleased": True,
            }
        )
        assert p.draft2_released_date == date(2024, 7, 1)
        assert p.draft2_cern_sign_off_date == date(2024, 8, 1)
        assert p.preliminary_plots_and_results_released is True

    def test_draft2_cds_url(self) -> None:
        p = PaperPhase2.model_validate(
            {"draft2CdsUrl": "https://cds.cern.ch/record/0000102"}
        )
        assert p.draft2_cds_url == "https://cds.cern.ch/record/0000102"

    def test_preliminary_plots_false(self) -> None:
        p = PaperPhase2.model_validate({"preliminaryPlotsAndResultsReleased": False})
        assert p.preliminary_plots_and_results_released is False

    def test_all_optional(self) -> None:
        p = PaperPhase2.model_validate({})
        assert p.draft2_released_date is None
        assert p.draft2_cern_sign_off_date is None
        assert p.preliminary_plots_and_results_released is None
        assert p.draft2_cds_url is None


class TestPublicationPhase:
    def test_arxiv_urls(self) -> None:
        s = PublicationPhase.model_validate(
            {
                "arXivUrls": [
                    {
                        "label": "arXiv:2501.00001",
                        "url": "https://arxiv.org/abs/2501.00001",
                    }
                ]
            }
        )
        assert len(s.arxiv_urls) == 1
        assert s.arxiv_urls[0].label == "arXiv:2501.00001"

    def test_physics_briefings(self) -> None:
        s = PublicationPhase.model_validate(
            {
                "physicsBriefingUrls": [
                    {"label": "Physics Briefing", "url": "https://atlas.cern/pb/1"}
                ]
            }
        )
        assert len(s.physics_briefing_urls) == 1
        assert s.physics_briefing_urls[0].label == "Physics Briefing"

    def test_final_journal_publications(self) -> None:
        s = PublicationPhase.model_validate(
            {
                "finalJournalPublicationUrls": [
                    {"label": "JHEP 01 (2025) 001", "url": "https://doi.org/10.1007/x"}
                ]
            }
        )
        assert len(s.final_journal_publication_urls) == 1
        assert s.final_journal_publication_urls[0].label == "JHEP 01 (2025) 001"

    def test_cern_preprint_urls(self) -> None:
        s = PublicationPhase.model_validate(
            {
                "cernPreprintUrls": [
                    {
                        "label": "CERN-EP-2019-132",
                        "url": "https://cds.cern.ch/record/2682119",
                    }
                ]
            }
        )
        assert len(s.cern_preprint_urls) == 1
        assert s.cern_preprint_urls[0].label == "CERN-EP-2019-132"
        assert s.cern_preprint_urls[0].url == "https://cds.cern.ch/record/2682119"

    @pytest.mark.parametrize(
        ("alias", "attr"),
        [
            ("arXivSubmissionDate", "arxiv_submission_date"),
            ("firstRefereeReportDate", "first_referee_report_date"),
            ("firstProofDate", "first_proof_date"),
            ("publishedOnlineDate", "published_online_date"),
        ],
    )
    def test_datetime_without_seconds_or_offset(self, alias: str, attr: str) -> None:
        # these four fields are reported as YYYY-MM-DDTHH:MM, and the API only
        # accepts that same shape back as a filter value, so the JSON dump must
        # reproduce it exactly
        s = PublicationPhase.model_validate({alias: "2024-03-05T14:30"})
        # naive on purpose: the API reports no offset for these fields
        expected = datetime(2024, 3, 5, 14, 30)  # noqa: DTZ001
        assert getattr(s, attr) == expected
        dumped = s.model_dump(by_alias=True, mode="json")
        assert dumped[alias] == "2024-03-05T14:30"

    @pytest.mark.parametrize(
        "alias",
        [
            "arXivSubmissionDate",
            "firstRefereeReportDate",
            "firstProofDate",
            "publishedOnlineDate",
        ],
    )
    def test_datetime_with_offset_rejected(self, alias: str) -> None:
        # the API holds no timezone for these fields, so an offset means the
        # format changed underneath us; fail loudly rather than carry it along
        with pytest.raises(ResponseParseError, match="timezone"):
            PublicationPhase.model_validate({alias: "2024-03-05T14:30:00+01:00"})

    def test_all_optional(self) -> None:
        s = PublicationPhase.model_validate({})
        assert s.arxiv_urls == []
        assert s.cern_preprint_urls == []
        assert s.physics_briefing_urls == []
        assert s.final_journal_publication_urls == []


# ---------------------------------------------------------------------------
# Search / wrapper models
# ---------------------------------------------------------------------------


class TestAnalysisSearchResult:
    def test_parse(self) -> None:
        r = AnalysisSearchResult.model_validate(
            {
                "numberOfResults": 2,
                "results": [
                    {"referenceCode": "ANA-A-2021-01", "status": "Created"},
                    {"referenceCode": "ANA-B-2021-01", "status": "Closed"},
                ],
            }
        )
        assert r.number_of_results == 2
        assert len(r.results) == 2
        assert r.results[0].reference_code == "ANA-A-2021-01"
        assert r.results[1].reference_code == "ANA-B-2021-01"

    def test_empty_results(self) -> None:
        r = AnalysisSearchResult.model_validate({"numberOfResults": 0, "results": []})
        assert r.number_of_results == 0
        assert r.results == []


class TestPublicationSummary:
    def test_parse_analysis(self) -> None:
        p = PublicationSummary.model_validate(
            {
                "referenceCode": "HDBS-2018-33",
                "type": "Paper",
                "status": "Active",
                "shortTitle": "Test paper",
                "groups": {
                    "leadingGroup": {"name": "HDBS"},
                    "subgroups": [{"name": "Dibosons"}],
                },
            }
        )
        assert p.reference_code == "HDBS-2018-33"
        assert p.temporary_reference_code is None
        assert p.final_reference_code is None
        assert p.type == "Paper"
        assert p.status == "Active"
        assert p.short_title == "Test paper"
        assert p.groups is not None
        assert p.groups.leading_group is not None
        assert p.groups.leading_group.name == "HDBS"

    def test_parse_conf_note(self) -> None:
        p = PublicationSummary.model_validate(
            {
                "temporaryReferenceCode": "CONF-HION-2024-01",
                "finalReferenceCode": "ATLAS-CONF-2024-999",
                "type": "CONF note",
                "shortTitle": "Ion analysis",
            }
        )
        assert p.reference_code is None
        assert p.temporary_reference_code == "CONF-HION-2024-01"
        assert p.final_reference_code == "ATLAS-CONF-2024-999"
        assert p.type == "CONF note"

    def test_optional_fields_default_none(self) -> None:
        p = PublicationSummary.model_validate({})
        assert p.reference_code is None
        assert p.temporary_reference_code is None
        assert p.final_reference_code is None
        assert p.type is None
        assert p.status is None
        assert p.short_title is None
        assert p.groups is None


class TestPublicationSearchResult:
    def test_parse(self) -> None:
        payload = {
            "numberOfResults": 2,
            "results": [
                {"referenceCode": "HDBS-2018-33", "type": "Paper"},
                {"temporaryReferenceCode": "CONF-HION-2024-01", "type": "CONF note"},
            ],
        }
        r = PublicationSearchResult.model_validate(payload)
        assert r.number_of_results == 2
        assert len(r.results) == 2
        assert isinstance(r.results[0], PublicationSummary)
        assert r.results[0].reference_code == "HDBS-2018-33"
        assert r.results[1].temporary_reference_code == "CONF-HION-2024-01"

    def test_empty_result(self) -> None:
        r = PublicationSearchResult.model_validate(
            {"numberOfResults": 0, "results": []}
        )
        assert r.number_of_results == 0
        assert r.results == []


class TestDataset:
    def test_parse(self) -> None:
        d = Dataset.model_validate({"name": "mc20_13TeV"})
        assert d.name == "mc20_13TeV"

    def test_optional_name(self) -> None:
        d = Dataset.model_validate({})
        assert d.name is None


class TestAnalysisMetadataDatasets:
    def test_datasets_parsed(self) -> None:
        m = AnalysisMetadata.model_validate(
            {
                "datasets": [{"name": "mc20_13TeV"}, {"name": "data18_13TeV"}],
            }
        )
        assert len(m.datasets) == 2
        assert m.datasets[0].name == "mc20_13TeV"
        assert m.datasets[1].name == "data18_13TeV"

    def test_datasets_defaults_empty(self) -> None:
        m = AnalysisMetadata.model_validate({})
        assert m.datasets == []

    def test_analysis_with_metadata_datasets(self) -> None:
        # Confirm that analysis.metadata.datasets parses under extra="forbid"
        a = Analysis.model_validate(
            {
                "referenceCode": "ANA-HDBS-2024-01",
                "status": "Created",
                "metadata": {
                    "datasets": [{"name": "mc20_13TeV"}],
                },
            }
        )
        assert a.metadata is not None
        assert a.metadata.datasets[0].name == "mc20_13TeV"


class TestTrigger:
    def test_parse(self) -> None:
        # year is top-level (not inside category) in the new searchTrigger shape
        t = Trigger.model_validate(
            {
                "name": "HLT_e26_lhtight",
                "year": "2018",
                "category": {"name": "electron"},
            }
        )
        assert t.name == "HLT_e26_lhtight"
        assert t.year == "2018"
        assert t.category is not None
        assert t.category.name == "electron"

    def test_missing_required_fields_raises(self) -> None:
        # name, year, category are all required per the spec
        with pytest.raises(ResponseParseError):
            Trigger.model_validate({"name": "HLT_mu26"})


class TestLeadingGroup:
    def test_parse(self) -> None:
        g = LeadingGroup.model_validate({"name": "SUSY"})
        assert g.name == "SUSY"

    def test_missing_name_raises(self) -> None:
        with pytest.raises(ResponseParseError):
            LeadingGroup.model_validate({})

    def test_conveners(self) -> None:
        g = LeadingGroup.model_validate(
            {
                "name": "SUSY",
                "conveners": [
                    {
                        "cernCcid": "123456",
                        "firstName": "Han",
                        "lastName": "Solo",
                        "email": "Han.Solo@star.wars",
                    }
                ],
            }
        )
        assert len(g.conveners) == 1
        assert isinstance(g.conveners[0], Person)
        assert g.conveners[0].cern_ccid == "123456"
        assert g.conveners[0].email == "Han.Solo@star.wars"

    def test_conveners_default_empty(self) -> None:
        g = LeadingGroup.model_validate({"name": "SUSY"})
        assert g.conveners == []


class TestSubgroup:
    def test_parse(self) -> None:
        s = Subgroup.model_validate({"name": "SUSY-1"})
        assert s.name == "SUSY-1"

    def test_missing_name_raises(self) -> None:
        with pytest.raises(ResponseParseError):
            Subgroup.model_validate({})

    def test_conveners(self) -> None:
        s = Subgroup.model_validate(
            {
                "name": "SUSY-1",
                "conveners": [
                    {
                        "cernCcid": "123456",
                        "firstName": "Han",
                        "lastName": "Solo",
                        "email": "Han.Solo@star.wars",
                    }
                ],
            }
        )
        assert len(s.conveners) == 1
        assert isinstance(s.conveners[0], Person)
        assert s.conveners[0].cern_ccid == "123456"
        assert s.conveners[0].email == "Han.Solo@star.wars"

    def test_conveners_default_empty(self) -> None:
        s = Subgroup.model_validate({"name": "SUSY-1"})
        assert s.conveners == []


class TestLeadingGroupSearchResult:
    def test_parse_results(self) -> None:
        r = LeadingGroupSearchResult.model_validate(
            {
                "numberOfResults": 2,
                "results": [{"name": "SUSY"}, {"name": "HDBS"}],
            }
        )
        assert r.number_of_results == 2
        assert len(r.results) == 2
        assert r.results[0].name == "SUSY"
        assert r.results[1].name == "HDBS"

    def test_empty_result(self) -> None:
        r = LeadingGroupSearchResult.model_validate(
            {"numberOfResults": 0, "results": []}
        )
        assert r.number_of_results == 0
        assert r.results == []


class TestSubgroupSearchResult:
    def test_parse_results(self) -> None:
        r = SubgroupSearchResult.model_validate(
            {
                "numberOfResults": 1,
                "results": [{"name": "HDBS-1"}],
            }
        )
        assert r.number_of_results == 1
        assert r.results[0].name == "HDBS-1"

    def test_empty_result(self) -> None:
        r = SubgroupSearchResult.model_validate({"numberOfResults": 0, "results": []})
        assert r.results == []


class TestTriggerSearchResult:
    def test_parse_results(self) -> None:
        r = TriggerSearchResult.model_validate(
            {
                "numberOfResults": 1,
                "results": [
                    {
                        "name": "HLT_e60_lhmedium",
                        "year": "2024",
                        "category": {"name": "electron"},
                    }
                ],
            }
        )
        assert r.number_of_results == 1
        assert r.results[0].name == "HLT_e60_lhmedium"
        assert r.results[0].year == "2024"
        assert r.results[0].category is not None
        assert r.results[0].category.name == "electron"

    def test_empty_result(self) -> None:
        r = TriggerSearchResult.model_validate({"numberOfResults": 0, "results": []})
        assert r.results == []


# ---------------------------------------------------------------------------
# Error response model
# ---------------------------------------------------------------------------


class TestApiErrorResponse:
    def test_parse_401(self) -> None:
        e = ApiErrorResponse.model_validate(
            {
                "status": 401,
                "title": "Invalid authentication token",
                "detail": "Authentication token expired or invalid",
            }
        )
        assert e.status == 401
        assert e.title == "Invalid authentication token"

    def test_parse_403(self) -> None:
        e = ApiErrorResponse.model_validate(
            {
                "status": 403,
                "title": "Action forbidden.",
                "detail": "The current action could not be performed",
            }
        )
        assert e.status == 403

    def test_optional_fields(self) -> None:
        e = ApiErrorResponse.model_validate({})
        assert e.status is None
        assert e.title is None


def test_extracting_context():
    loc_tuple = ("results", 0, "phase0", "state")
    obj = {
        "results": [
            {
                "creationDate": "2023-08-10",
                "referenceCode": "ANA-SUSY-2023-17",
                "status": "Analysis Closed",
                "shortTitle": "NUHM2 reinterpretation",
                "publicShortTitle": "NUHM2 reinterpretation",
                "extraMetadata": {},
                "groups": {
                    "leadingGroup": "SUSY",
                    "subgroups": ["SUSY-EW", "SUSY-Run2"],
                    "otherGroups": [],
                },
                "analysisTeam": [
                    {
                        "cernCcid": "449340",
                        "firstName": "Patrick",
                        "lastName": "Skubic",
                        "isContactEditor": True,
                    },
                    {
                        "cernCcid": "664227",
                        "firstName": "Judita",
                        "lastName": "Mamuzic",
                        "isContactEditor": True,
                    },
                ],
                "metadata": {
                    "collisions": [
                        {
                            "type": "p-p",
                            "year": "2015+2016+2017+2018",
                            "run": "Run 2",
                            "ecmValue": "13",
                            "ecmUnit": "TeV",
                            "luminosityValue": "140",
                            "luminosityUnit": "femtobarn-1",
                        }
                    ],
                    "keywords": [
                        "13 TeV",
                        "2 leptons",
                        ">=3 leptons",
                        "BSM reinterpretation",
                        "Higgsino production",
                        "MET",
                        "NUHM",
                        "R21",
                    ],
                    "mvaMlTools": [],
                    "triggers": [
                        "HLT_xe100_mht_L1XE50",
                        "HLT_xe70_mht",
                        "HLT_xe90_mht_L1XE50",
                        "HLT_xe110_pufit_L1XE50",
                        "HLT_xe110_pufit_L1XE55",
                        "HLT_xe110_pufit_xe65_L1XE50",
                        "HLT_xe110_pufit_xe70_L1XE50",
                        "HLT_xe110_mht_L1XE50",
                    ],
                },
                "amiGlance": [],
                "documentation": {
                    "repositories": [
                        {
                            "gitlabId": "167424",
                            "type": "INT",
                            "url": "https://gitlab.cern.ch/atlas-physics-office/SUSY/ANA-SUSY-2023-17/ANA-SUSY-2023-17-INT1",
                        }
                    ],
                    "supportingInternalDocuments": [],
                },
                "relatedPublications": [],
                "phase0": {
                    "state": "pub_contact_editors_definition",
                    "startDate": "2023-08-10",
                    "mainPhysicsAim": None,
                    "datasetUsed": None,
                    "modelTested": None,
                    "methods": None,
                    "editorialBoardFormedOn": None,
                    "pgcOrSgcSignOffDate": None,
                    "analysisContacts": [],
                },
            }
        ]
    }
    assert _extract_context(obj, loc_tuple) == "referenceCode='ANA-SUSY-2023-17'"


# ---------------------------------------------------------------------------
# PubNoteSearchResult
# ---------------------------------------------------------------------------


def test_pub_note_search_result_round_trip() -> None:
    payload = {
        "numberOfResults": 1,
        "results": [
            {
                "temporaryReferenceCode": "PUB-EXOT-2026-03",
                "finalReferenceCode": "ATL-PHYS-PUB-2024-01",
                "status": "Phase 1 Active",
                "shortTitle": "x",
            }
        ],
    }
    result = PubNoteSearchResult.model_validate(payload)
    assert result.number_of_results == 1
    assert result.results[0].final_reference_code == "ATL-PHYS-PUB-2024-01"


def test_pub_note_search_result_empty() -> None:
    result = PubNoteSearchResult.model_validate({"numberOfResults": 0, "results": []})
    assert result.number_of_results == 0
    assert result.results == []


# ---------------------------------------------------------------------------
# _ListRootModel wrappers — protocol and JSON roundtrip
# ---------------------------------------------------------------------------


class TestListRootModelWrappers:
    def test_editorial_board_protocol(self) -> None:
        eb = EditorialBoard.model_validate(
            [
                {
                    "cernCcid": "x",
                    "firstName": "A",
                    "lastName": "B",
                    "isChair": True,
                    "isExOfficio": False,
                }
            ]
        )
        assert len(eb) == 1
        assert eb[0].is_chair is True
        assert next(iter(eb)).cern_ccid == "x"
        assert bool(eb) is True
        assert bool(EditorialBoard()) is False

    def test_analysis_team_protocol(self) -> None:
        team = AnalysisTeam.model_validate(
            [
                {
                    "cernCcid": "u1",
                    "firstName": "Han",
                    "lastName": "Solo",
                    "isContactEditor": True,
                    "isAnalysisContact": False,
                }
            ]
        )
        assert len(team) == 1
        assert team[0].cern_ccid == "u1"
        assert isinstance(team[0], AnalysisTeamMember)
        assert bool(team) is True
        assert bool(AnalysisTeam()) is False

    def test_team_protocol(self) -> None:
        team = Team.model_validate(
            [
                {
                    "cernCcid": "u2",
                    "firstName": "Leia",
                    "lastName": "Organa",
                    "isContactEditor": False,
                }
            ]
        )
        assert len(team) == 1
        assert team[0].cern_ccid == "u2"
        assert isinstance(team[0], TeamMember)
        assert bool(team) is True
        assert bool(Team()) is False

    def test_collisions_protocol(self) -> None:
        colls = Collisions.model_validate(
            [
                {
                    "type": "p-p",
                    "run": "Run 2",
                    "year": "2015-2018",
                    "ecmValue": "13",
                    "ecmUnit": "TeV",
                    "luminosityValue": "140",
                    "luminosityUnit": "fb-1",
                }
            ]
        )
        assert len(colls) == 1
        assert colls[0].run == "Run 2"
        assert bool(colls) is True
        assert bool(Collisions()) is False

    def test_readers_protocol(self) -> None:
        readers = Readers.model_validate(
            [
                {
                    "cernCcid": "r1",
                    "firstName": "Obi-Wan",
                    "lastName": "Kenobi",
                    "isFirstReader": True,
                    "isSecondReader": False,
                }
            ]
        )
        assert len(readers) == 1
        assert readers[0].first_name == "Obi-Wan"
        assert bool(readers) is True
        assert bool(Readers()) is False

    def test_wrapper_validates_from_flat_list(self) -> None:
        eb = EditorialBoard.model_validate(
            [
                {
                    "firstName": "A",
                    "lastName": "B",
                    "isChair": False,
                    "isExOfficio": False,
                }
            ]
        )
        assert isinstance(eb, EditorialBoard)
        assert isinstance(eb[0], EditorialBoardMember)

    def test_wrapper_dumps_as_flat_list(self) -> None:
        team = AnalysisTeam.model_validate(
            [
                {
                    "cernCcid": "u1",
                    "firstName": "A",
                    "lastName": "B",
                    "isContactEditor": False,
                    "isAnalysisContact": False,
                }
            ]
        )
        raw = json.loads(team.model_dump_json(by_alias=True))
        assert isinstance(raw, list), (
            "should serialize as a flat JSON array, not {root: [...]}"
        )
        assert raw[0]["cernCcid"] == "u1"

    def test_metadata_collisions_field_is_collisions_instance(self) -> None:
        m = Metadata.model_validate(
            {
                "collisions": [
                    {
                        "type": "p-p",
                        "run": "Run 2",
                        "year": "2018",
                        "ecmValue": "13",
                        "ecmUnit": "TeV",
                        "luminosityValue": "140",
                        "luminosityUnit": "fb-1",
                    }
                ]
            }
        )
        assert isinstance(m.collisions, Collisions)
        assert len(m.collisions) == 1


# ---------------------------------------------------------------------------
# __rich__ smoke tests — verify __rich__() returns a Panel without crashing
# ---------------------------------------------------------------------------


def _make_console() -> Console:
    return Console(record=True, width=120, no_color=True)


class TestRichRendering:
    def test_confnote_rich(self) -> None:
        cn = ConfNote.model_validate(
            {
                "temporaryReferenceCode": "CONF-HION-2024-01",
                "status": "Phase 1 Active",
                "shortTitle": "Heavy-ion test",
                "groups": {
                    "leadingGroup": {"name": "HION"},
                    "subgroups": [],
                    "otherGroups": [],
                },
                "metadata": {
                    "collisions": [
                        {
                            "type": "p-p",
                            "run": "Run 2",
                            "year": "2018",
                            "ecmValue": "13",
                            "ecmUnit": "TeV",
                            "luminosityValue": "140",
                            "luminosityUnit": "fb-1",
                        }
                    ],
                    "keywords": [{"name": "13 TeV"}],
                },
                "phase1": {"startDate": "2024-01-01", "releaseDate": "2024-06-01"},
                "analysisTeam": [
                    {
                        "cernCcid": "u1",
                        "firstName": "Han",
                        "lastName": "Solo",
                        "isContactEditor": True,
                        "isAnalysisContact": False,
                    }
                ],
            }
        )
        result = cn.__rich__()
        assert isinstance(result, Panel)

    def test_analysis_rich(self) -> None:
        a = Analysis.model_validate(
            {
                "referenceCode": "ANA-HION-2024-01",
                "status": "Created",
                "shortTitle": "Analysis test",
                "groups": {
                    "leadingGroup": {"name": "HION"},
                    "subgroups": [],
                    "otherGroups": [],
                },
                "metadata": {
                    "collisions": [
                        {
                            "type": "p-p",
                            "run": "Run 3",
                            "year": "2022",
                            "ecmValue": "13.6",
                            "ecmUnit": "TeV",
                            "luminosityValue": "35",
                            "luminosityUnit": "fb-1",
                        }
                    ],
                    "keywords": [{"name": "13.6 TeV"}],
                },
                "analysisTeam": [
                    {
                        "cernCcid": "u1",
                        "firstName": "Leia",
                        "lastName": "Organa",
                        "isContactEditor": False,
                        "isAnalysisContact": False,
                    }
                ],
            }
        )
        result = a.__rich__()
        assert isinstance(result, Panel)

    def test_paper_rich(self) -> None:
        p = Paper.model_validate(
            {
                "referenceCode": "HDBS-2024-01",
                "status": "Phase 1 Active",
                "shortTitle": "Paper test",
                "fullTitle": "A full title",
                "metadata": {
                    "collisions": [
                        {
                            "type": "p-p",
                            "run": "Run 2",
                            "year": "2018",
                            "ecmValue": "13",
                            "ecmUnit": "TeV",
                            "luminosityValue": "140",
                            "luminosityUnit": "fb-1",
                        }
                    ]
                },
                "analysisTeam": [
                    {
                        "cernCcid": "u2",
                        "firstName": "Luke",
                        "lastName": "Skywalker",
                        "isContactEditor": True,
                        "isAnalysisContact": False,
                    }
                ],
                "phase1": {
                    "startDate": "2024-01-01",
                    "editorialBoard": [
                        {
                            "firstName": "Yoda",
                            "lastName": "Master",
                            "isChair": False,
                            "isExOfficio": False,
                        }
                    ],
                },
            }
        )
        result = p.__rich__()
        assert isinstance(result, Panel)

    def test_pubnote_rich(self) -> None:
        pn = PubNote.model_validate(
            {
                "temporaryReferenceCode": "PUB-EXOT-2026-03",
                "status": "Phase 1 Active",
                "shortTitle": "PubNote test",
                "phase1": {
                    "startDate": "2024-03-01",
                    "readers": [
                        {
                            "firstName": "Rey",
                            "lastName": "Skywalker",
                            "isFirstReader": True,
                            "isSecondReader": False,
                        }
                    ],
                },
            }
        )
        result = pn.__rich__()
        assert isinstance(result, Panel)

    def test_plot_rich(self) -> None:
        pl = Plot.model_validate(
            {
                "referenceCode": "PLOT-MUON-2018-08",
                "status": "Phase 1 Finished",
                "shortTitle": "Plot test",
                "groups": {
                    "leadingGroup": {"name": "MUON"},
                    "otherGroups": [],
                },
                "metadata": {
                    "collisions": [
                        {
                            "type": "p-p",
                            "run": "Run 2",
                            "year": "2018",
                            "ecmValue": "13",
                            "ecmUnit": "TeV",
                            "luminosityValue": "140",
                            "luminosityUnit": "fb-1",
                        }
                    ],
                },
                "phase1": {
                    "startDate": "2018-05-14",
                    "state": "Phase 1 Finished",
                    "groupCoordinatorSignOff": "2018-06-01",
                },
                "analysisTeam": [
                    {
                        "cernCcid": "u3",
                        "firstName": "Han",
                        "lastName": "Solo",
                        "isContactEditor": True,
                    }
                ],
            }
        )
        result = pl.__rich__()
        assert isinstance(result, Panel)

    def test_publication_phase_rich_returns_none_when_empty(self) -> None:
        s = PublicationPhase.model_validate({})
        assert s.__rich__() is None

    def test_publication_phase_rich_returns_panel_when_populated(self) -> None:
        s = PublicationPhase.model_validate(
            {
                "arXivUrls": [
                    {
                        "label": "arXiv:2501.00001",
                        "url": "https://arxiv.org/abs/2501.00001",
                    }
                ],
                "finalSubmissionJournal": "JHEP",
            }
        )
        result = s.__rich__()
        assert isinstance(result, Panel)

    def test_publication_phase_rich_includes_preprint_row(self) -> None:
        s = PublicationPhase.model_validate(
            {
                "cernPreprintUrls": [
                    {
                        "label": "CERN-EP-2019-132",
                        "url": "https://cds.cern.ch/record/2682119",
                    }
                ]
            }
        )
        result = s.__rich__()
        assert isinstance(result, Panel)
        console = _make_console()
        console.print(result)
        text = console.export_text()
        assert "Preprint" in text
        assert "CERN-EP-2019-132" in text

    def test_collisions_rich_single(self) -> None:
        colls = Collisions.model_validate(
            [
                {
                    "type": "p-p",
                    "run": "Run 2",
                    "year": "2018",
                    "ecmValue": "13",
                    "ecmUnit": "TeV",
                    "luminosityValue": "140",
                    "luminosityUnit": "fb-1",
                }
            ]
        )
        result = colls.__rich__()
        assert isinstance(result, Panel)

    def test_collisions_rich_multiple(self) -> None:
        colls = Collisions.model_validate(
            [
                {
                    "type": "p-p",
                    "run": "Run 2",
                    "year": "2015-2018",
                    "ecmValue": "13",
                    "ecmUnit": "TeV",
                    "luminosityValue": "140",
                    "luminosityUnit": "fb-1",
                },
                {
                    "type": "p-p",
                    "run": "Run 3",
                    "year": "2022-2024",
                    "ecmValue": "13.6",
                    "ecmUnit": "TeV",
                    "luminosityValue": "35",
                    "luminosityUnit": "fb-1",
                },
            ]
        )
        result = colls.__rich__()
        assert isinstance(result, Panel)

    def test_rich_renders_without_crash(self) -> None:
        """End-to-end: render all five models through a real Console without errors."""
        cn = ConfNote.model_validate(
            {"temporaryReferenceCode": "CONF-HION-2024-01", "status": "Phase 1 Active"}
        )
        a = Analysis.model_validate(
            {"referenceCode": "ANA-HION-2024-01", "status": "Created"}
        )
        p = Paper.model_validate(
            {"referenceCode": "HDBS-2024-01", "status": "Phase 1 Active"}
        )
        pn = PubNote.model_validate(
            {
                "temporaryReferenceCode": "PUB-EXOT-2026-03",
                "status": "Phase 1 Active",
            }
        )
        pl = Plot.model_validate(
            {"referenceCode": "PLOT-MUON-2018-08", "status": "Phase 1 Finished"}
        )

        console = _make_console()
        for model in (cn, a, p, pn, pl):
            console.print(model)


# ---------------------------------------------------------------------------
# ConfNote models
# ---------------------------------------------------------------------------


class TestConfNote:
    def test_round_trip(self) -> None:
        payload = {
            "temporaryReferenceCode": "CONF-HION-2024-01",
            "finalReferenceCode": "ATLAS-CONF-2024-001",
            "status": "Phase 1 Finished",
            "shortTitle": "Test conf note",
        }
        note = ConfNote.model_validate(payload)
        assert note.temp_reference_code == "CONF-HION-2024-01"
        assert note.final_reference_code == "ATLAS-CONF-2024-001"
        assert note.short_title == "Test conf note"
        dumped = note.model_dump(by_alias=True, exclude_none=True)
        assert dumped["temporaryReferenceCode"] == "CONF-HION-2024-01"
        assert dumped["finalReferenceCode"] == "ATLAS-CONF-2024-001"

    def test_lenient_status_accepts_unknown(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="stare"):
            note = ConfNote.model_validate(
                {
                    "temporaryReferenceCode": "CONF-HION-2024-01",
                    "status": "SomeUnknownStatus",
                }
            )
        assert note.status == "SomeUnknownStatus"
        assert "ConfnoteStatus" in caplog.text

    def test_final_reference_code_optional(self) -> None:
        note = ConfNote.model_validate(
            {
                "temporaryReferenceCode": "CONF-EXOT-2024-01",
                "status": "Phase 1 Finished",
            }
        )
        assert note.temp_reference_code == "CONF-EXOT-2024-01"
        assert note.final_reference_code is None


class TestConfNotePhase1:
    def test_phase1_state_uses_confnote_enum(self) -> None:
        p = ConfNotePhase1.model_validate({"state": "Phase 1 Active"})
        assert p.state == ConfnotePhase1State.PHASE1_ACTIVE

    def test_lenient_phase1_state_accepts_unknown(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="stare"):
            p = ConfNotePhase1.model_validate({"state": "UnknownPhaseXYZ"})
        assert p.state == "UnknownPhaseXYZ"
        assert "UnknownPhaseXYZ" in caplog.text

    def test_all_optional(self) -> None:
        p = ConfNotePhase1.model_validate({})
        assert p.state is None


class TestConfNoteSearchResult:
    def test_round_trip(self) -> None:
        payload = {
            "numberOfResults": 1,
            "results": [
                {
                    "temporaryReferenceCode": "CONF-HION-2024-01",
                    "finalReferenceCode": "ATLAS-CONF-2024-001",
                    "status": "Phase 1 Finished",
                    "shortTitle": "x",
                }
            ],
        }
        result = ConfNoteSearchResult.model_validate(payload)
        assert result.number_of_results == 1
        assert result.results[0].final_reference_code == "ATLAS-CONF-2024-001"

    def test_empty_results(self) -> None:
        result = ConfNoteSearchResult.model_validate(
            {"numberOfResults": 0, "results": []}
        )
        assert result.number_of_results == 0
        assert result.results == []


# ---------------------------------------------------------------------------
# PubNote models
# ---------------------------------------------------------------------------


class TestPubNote:
    def test_round_trip(self) -> None:
        payload = {
            "temporaryReferenceCode": "PUB-EXOT-2026-03",
            "finalReferenceCode": "ATL-PHYS-PUB-2024-01",
            "status": "Phase 1 Active",
            "shortTitle": "Test pub note",
        }
        note = PubNote.model_validate(payload)
        assert note.temp_reference_code == "PUB-EXOT-2026-03"
        assert note.final_reference_code == "ATL-PHYS-PUB-2024-01"
        assert note.short_title == "Test pub note"
        dumped = note.model_dump(by_alias=True, exclude_none=True)
        assert dumped["temporaryReferenceCode"] == "PUB-EXOT-2026-03"
        assert dumped["finalReferenceCode"] == "ATL-PHYS-PUB-2024-01"

    def test_lenient_status_accepts_unknown(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="stare"):
            note = PubNote.model_validate(
                {
                    "temporaryReferenceCode": "PUB-EXOT-2026-03",
                    "status": "SomeUnknownStatus",
                }
            )
        assert note.status == "SomeUnknownStatus"
        assert "PubnoteStatus" in caplog.text

    def test_final_reference_code_optional(self) -> None:
        note = PubNote.model_validate(
            {
                "temporaryReferenceCode": "PUB-EXOT-2026-03",
                "status": "Phase 1 Active",
            }
        )
        assert note.temp_reference_code == "PUB-EXOT-2026-03"
        assert note.final_reference_code is None

    def test_missing_temp_reference_code_raises(self) -> None:
        with pytest.raises(ResponseParseError):
            PubNote.model_validate({"finalReferenceCode": "ATL-PHYS-PUB-2024-01"})


class TestPubNotePhase1:
    def test_phase1_state_uses_confnote_enum(self) -> None:
        p = PubNotePhase1.model_validate({"state": "Phase 1 Active"})
        assert p.state == ConfnotePhase1State.PHASE1_ACTIVE

    def test_lenient_phase1_state_accepts_unknown(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="stare"):
            p = PubNotePhase1.model_validate({"state": "UnknownPhaseXYZ"})
        assert p.state == "UnknownPhaseXYZ"
        assert "UnknownPhaseXYZ" in caplog.text

    def test_all_optional(self) -> None:
        p = PubNotePhase1.model_validate({})
        assert p.state is None

    def test_public_web_page_url_alias(self) -> None:
        p = PubNotePhase1.model_validate(
            {"publicWebPageUrlForFiguresAndTables": "https://atlas.cern/pub/x"}
        )
        assert (
            p.public_web_page_url_for_figures_and_tables == "https://atlas.cern/pub/x"
        )
        dumped = p.model_dump(by_alias=True, exclude_none=True)
        assert (
            dumped["publicWebPageUrlForFiguresAndTables"] == "https://atlas.cern/pub/x"
        )


# ---------------------------------------------------------------------------
# Plot models
# ---------------------------------------------------------------------------


class TestPlot:
    def test_round_trip(self) -> None:
        payload = {
            "referenceCode": "PLOT-MUON-2018-08",
            "status": "Phase 1 Finished",
            "shortTitle": "Test plot",
        }
        plot = Plot.model_validate(payload)
        assert plot.reference_code == "PLOT-MUON-2018-08"
        assert plot.status == "Phase 1 Finished"
        assert plot.short_title == "Test plot"
        dumped = plot.model_dump(by_alias=True, exclude_none=True)
        assert dumped["referenceCode"] == "PLOT-MUON-2018-08"
        assert dumped["status"] == "Phase 1 Finished"

    def test_optional_fields_default_none(self) -> None:
        plot = Plot.model_validate({})
        assert plot.reference_code is None
        assert plot.status is None
        assert plot.short_title is None
        assert plot.full_title is None
        assert plot.groups is None
        assert plot.documentation is None
        assert plot.metadata is None
        assert plot.phase1 is None
        assert len(plot.analysis_team) == 0
        assert plot.superseded_by == []


class TestPlotPhase1:
    def test_field_parsing(self) -> None:
        p = PlotPhase1.model_validate(
            {
                "startDate": "2018-05-14",
                "state": "Phase 1 Finished",
                "draftCdsUrl": "https://cds.cern.ch/record/0000202",
                "groupCoordinatorSignOff": "2018-06-01",
                "finalCdsReport": "https://cds.cern.ch/record/0000203",
            }
        )
        assert p.start_date == date(2018, 5, 14)
        assert p.state == "Phase 1 Finished"
        assert p.draft_cds_url == "https://cds.cern.ch/record/0000202"
        assert p.group_coordinator_sign_off == date(2018, 6, 1)
        assert p.final_cds_report == "https://cds.cern.ch/record/0000203"

    def test_all_optional(self) -> None:
        p = PlotPhase1.model_validate({})
        assert p.start_date is None
        assert p.state is None
        assert p.draft_cds_url is None
        assert p.group_coordinator_sign_off is None
        assert p.final_cds_report is None


class TestPlotSearchResult:
    def test_round_trip(self) -> None:
        payload = {
            "numberOfResults": 1,
            "results": [
                {
                    "referenceCode": "PLOT-MUON-2018-08",
                    "status": "Phase 1 Finished",
                    "shortTitle": "x",
                }
            ],
        }
        result = PlotSearchResult.model_validate(payload)
        assert result.number_of_results == 1
        assert result.results[0].reference_code == "PLOT-MUON-2018-08"

    def test_empty_results(self) -> None:
        result = PlotSearchResult.model_validate({"numberOfResults": 0, "results": []})
        assert result.number_of_results == 0
        assert result.results == []


# ---------------------------------------------------------------------------
# api.yml alias alignment tests (TDD: these must fail before model fixes)
# ---------------------------------------------------------------------------


class TestPaperAliases:
    def test_lenient_status_accepts_unknown(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="stare"):
            p = Paper.model_validate(
                {"referenceCode": "HDBS-2024-01", "status": "Brand New Status"}
            )
        assert p.status == "Brand New Status"
        assert "PaperStatus" in caplog.text

    def test_arxiv_submission_date_alias(self) -> None:
        s = PublicationPhase.model_validate({"arXivSubmissionDate": "2024-01-15T00:00"})
        assert s.arxiv_submission_date is not None
        dumped = s.model_dump(by_alias=True, exclude_none=True)
        assert "arXivSubmissionDate" in dumped

    def test_first_referee_report_date_alias(self) -> None:
        s = PublicationPhase.model_validate(
            {"firstRefereeReportDate": "2024-02-01T09:15"}
        )
        assert s.first_referee_report_date is not None
        dumped = s.model_dump(by_alias=True, exclude_none=True)
        assert "firstRefereeReportDate" in dumped

    def test_related_analysis_alias(self) -> None:
        p = Paper.model_validate(
            {
                "referenceCode": "HDBS-2024-01",
                "status": "Phase 1 Active",
                "relatedAnalysis": {
                    "referenceCode": "ANA-HDBS-2024-01",
                    "type": "Analysis",
                },
            }
        )
        assert p.related_analysis is not None
        assert p.related_analysis.reference_code == "ANA-HDBS-2024-01"
        dumped = p.model_dump(by_alias=True, exclude_none=True)
        assert "relatedAnalysis" in dumped


class TestConfNotePhase1Alias:
    def test_public_web_page_url_alias(self) -> None:
        p = ConfNotePhase1.model_validate(
            {"publicWebPageUrlForFiguresAndTables": "https://atlas.cern/conf/x"}
        )
        assert (
            p.public_web_page_url_for_figures_and_tables == "https://atlas.cern/conf/x"
        )
        dumped = p.model_dump(by_alias=True, exclude_none=True)
        assert (
            dumped["publicWebPageUrlForFiguresAndTables"] == "https://atlas.cern/conf/x"
        )


class TestAnalysisFramework:
    def test_list_shape(self) -> None:
        af = AnalysisFramework.model_validate(
            {
                "ntupling": "TopCPToolkit",
                "histogramming": "FastFrames",
            }
        )
        assert af.ntupling == "TopCPToolkit"
        assert af.histogramming == "FastFrames"

    def test_defaults_to_none(self) -> None:
        af = AnalysisFramework.model_validate({})
        assert af.ntupling is None
        assert af.histogramming is None


# ---------------------------------------------------------------------------
# Real-world fixture smoke tests — one result per document type from the API
# ---------------------------------------------------------------------------

_FIXTURES = Path(__file__).parent / "fixtures"


class TestRealWorldAnalysis:
    def test_parses_without_error(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        result = AnalysisSearchResult.model_validate(data)
        assert result.number_of_results == 1
        assert len(result.results) == 1

    def test_reference_code(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        r = AnalysisSearchResult.model_validate(data).results[0]
        assert r.reference_code == "ANA-HDBS-2023-22"

    def test_analysis_team_anonymized(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        r = AnalysisSearchResult.model_validate(data).results[0]
        assert len(r.analysis_team) > 0
        member = r.analysis_team[0]
        assert member.email is not None
        assert member.email.endswith("@star.wars")

    def test_related_publications(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        r = AnalysisSearchResult.model_validate(data).results[0]
        assert r.related_publications is not None
        assert len(r.related_publications) == 1
        assert r.related_publications[0].reference_code == "CONF-HDBS-2023-22"

    def test_cloned_from(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        data["results"][0]["clonedFrom"] = {"referenceCode": "ANA-HDBS-2018-33"}
        r = AnalysisSearchResult.model_validate(data).results[0]
        assert r.cloned_from is not None
        assert r.cloned_from.reference_code == "ANA-HDBS-2018-33"
        assert r.model_dump(by_alias=True)["clonedFrom"] == {
            "referenceCode": "ANA-HDBS-2018-33"
        }

    def test_cloned_from_absent(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        r = AnalysisSearchResult.model_validate(data).results[0]
        assert r.cloned_from is None

    def test_analysis_framework_list_fields(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        r = AnalysisSearchResult.model_validate(data).results[0]
        assert r.metadata is not None
        af = r.metadata.analysis_framework
        assert af is not None
        assert isinstance(af.ntupling, str)
        assert isinstance(af.histogramming, str)

    def test_phase0_editorial_board(self) -> None:
        data = json.loads((_FIXTURES / "analysis_search.json").read_text())
        r = AnalysisSearchResult.model_validate(data).results[0]
        assert r.phase0 is not None
        assert len(r.phase0.editorial_board) == 3


class TestRealWorldPaper:
    def test_parses_without_error(self) -> None:
        data = json.loads((_FIXTURES / "paper_search.json").read_text())
        result = PaperSearchResult.model_validate(data)
        assert result.number_of_results == 1
        assert len(result.results) == 1

    def test_reference_code(self) -> None:
        data = json.loads((_FIXTURES / "paper_search.json").read_text())
        r = PaperSearchResult.model_validate(data).results[0]
        assert r.reference_code == "IDTR-2021-01"

    def test_related_analysis_alias(self) -> None:
        # verifies the relatedAnalysis key (not associatedAnalysis) is parsed
        data = json.loads((_FIXTURES / "paper_search.json").read_text())
        r = PaperSearchResult.model_validate(data).results[0]
        assert r.related_analysis is not None
        assert r.related_analysis.reference_code == "ANA-IDTR-2021-01"

    def test_arxiv_submission_date_alias(self) -> None:
        # verifies arXivSubmissionDate (capital X) is parsed correctly
        data = json.loads((_FIXTURES / "paper_search.json").read_text())
        r = PaperSearchResult.model_validate(data).results[0]
        assert r.publication_phase is not None
        assert r.publication_phase.arxiv_submission_date is not None

    def test_cern_preprint_urls(self) -> None:
        # verifies the cernPreprintUrls key on the paper endpoint is parsed
        data = json.loads((_FIXTURES / "paper_search.json").read_text())
        r = PaperSearchResult.model_validate(data).results[0]
        assert r.publication_phase is not None
        assert len(r.publication_phase.cern_preprint_urls) == 1
        assert r.publication_phase.cern_preprint_urls[0].label == "CERN-EP-2026-099"

    def test_leading_subgroup(self) -> None:
        # verifies the groups.leadingSubgroup key on the paper endpoint is parsed
        data = json.loads((_FIXTURES / "paper_search.json").read_text())
        r = PaperSearchResult.model_validate(data).results[0]
        assert r.groups is not None
        assert r.groups.leading_subgroup is not None
        assert r.groups.leading_subgroup.name == "IDTRACKING-Alignment"

    def test_analysis_team_anonymized(self) -> None:
        data = json.loads((_FIXTURES / "paper_search.json").read_text())
        r = PaperSearchResult.model_validate(data).results[0]
        assert len(r.analysis_team) > 0
        assert r.analysis_team[0].email is not None
        assert r.analysis_team[0].email.endswith("@star.wars")


class TestRealWorldConfNote:
    def test_parses_without_error(self) -> None:
        data = json.loads((_FIXTURES / "confnote_search.json").read_text())
        result = ConfNoteSearchResult.model_validate(data)
        assert result.number_of_results == 1
        assert len(result.results) == 1

    def test_reference_codes(self) -> None:
        data = json.loads((_FIXTURES / "confnote_search.json").read_text())
        r = ConfNoteSearchResult.model_validate(data).results[0]
        assert r.temp_reference_code == "CONF-SUSY-2023-04"
        assert r.final_reference_code == "ATLAS-CONF-2023-009"

    def test_public_web_page_url_alias(self) -> None:
        # verifies publicWebPageUrlForFiguresAndTables is parsed
        data = json.loads((_FIXTURES / "confnote_search.json").read_text())
        r = ConfNoteSearchResult.model_validate(data).results[0]
        assert r.phase1 is not None
        assert r.phase1.public_web_page_url_for_figures_and_tables is not None
        assert (
            "ATLAS-CONF-2023-009" in r.phase1.public_web_page_url_for_figures_and_tables
        )

    def test_editorial_board_anonymized(self) -> None:
        data = json.loads((_FIXTURES / "confnote_search.json").read_text())
        r = ConfNoteSearchResult.model_validate(data).results[0]
        assert r.phase1 is not None
        assert len(r.phase1.editorial_board) == 3
        assert r.phase1.editorial_board[0].email is not None
        assert r.phase1.editorial_board[0].email.endswith("@star.wars")

    def test_draft_cds_url_anonymized(self) -> None:
        data = json.loads((_FIXTURES / "confnote_search.json").read_text())
        r = ConfNoteSearchResult.model_validate(data).results[0]
        assert r.phase1 is not None
        assert r.phase1.draft_cds_url is not None
        assert "cds.cern.ch/record/" in r.phase1.draft_cds_url


class TestRealWorldPubNote:
    def test_parses_without_error(self) -> None:
        data = json.loads((_FIXTURES / "pubnote_search.json").read_text())
        result = PubNoteSearchResult.model_validate(data)
        assert result.number_of_results == 1
        assert len(result.results) == 1

    def test_reference_code(self) -> None:
        data = json.loads((_FIXTURES / "pubnote_search.json").read_text())
        r = PubNoteSearchResult.model_validate(data).results[0]
        assert r.temp_reference_code == "PUB-SUSY-2019-05"

    def test_public_web_page_url_alias(self) -> None:
        # verifies publicWebPageUrlForFiguresAndTables is parsed
        data = json.loads((_FIXTURES / "pubnote_search.json").read_text())
        r = PubNoteSearchResult.model_validate(data).results[0]
        assert r.phase1 is not None
        assert r.phase1.public_web_page_url_for_figures_and_tables is not None
        assert (
            "ATL-PHYS-PUB-2019-029"
            in r.phase1.public_web_page_url_for_figures_and_tables
        )

    def test_readers_anonymized(self) -> None:
        data = json.loads((_FIXTURES / "pubnote_search.json").read_text())
        r = PubNoteSearchResult.model_validate(data).results[0]
        assert r.phase1 is not None
        assert len(r.phase1.readers) == 2
        assert r.phase1.readers[0].email is not None
        assert r.phase1.readers[0].email.endswith("@star.wars")

    def test_analysis_team_anonymized(self) -> None:
        data = json.loads((_FIXTURES / "pubnote_search.json").read_text())
        r = PubNoteSearchResult.model_validate(data).results[0]
        assert len(r.analysis_team) > 0
        assert r.analysis_team[0].email is not None
        assert r.analysis_team[0].email.endswith("@star.wars")


class TestRealWorldPlot:
    def test_parses_without_error(self) -> None:
        data = json.loads((_FIXTURES / "plot_search.json").read_text())
        result = PlotSearchResult.model_validate(data)
        assert result.number_of_results == 1
        assert len(result.results) == 1

    def test_reference_code(self) -> None:
        data = json.loads((_FIXTURES / "plot_search.json").read_text())
        r = PlotSearchResult.model_validate(data).results[0]
        assert r.reference_code == "PLOT-MUON-2018-08"

    def test_analysis_team_anonymized(self) -> None:
        data = json.loads((_FIXTURES / "plot_search.json").read_text())
        r = PlotSearchResult.model_validate(data).results[0]
        assert len(r.analysis_team) > 0
        assert r.analysis_team[0].email is not None
        assert r.analysis_team[0].email.endswith("@star.wars")

    def test_superseded_by(self) -> None:
        data = json.loads((_FIXTURES / "plot_search.json").read_text())
        r = PlotSearchResult.model_validate(data).results[0]
        assert len(r.superseded_by) == 1
        assert r.superseded_by[0].reference_code == "MUON-2020-03"

    def test_no_lenient_fallback_warnings(self, caplog) -> None:
        data = json.loads((_FIXTURES / "plot_search.json").read_text())
        with caplog.at_level(logging.WARNING, logger="stare"):
            PlotSearchResult.model_validate(data)
        assert caplog.text == ""
