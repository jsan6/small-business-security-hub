"""No form accepts more text than its column holds.

SQLite ignores a column's length, but PostgreSQL refuses longer text. Every text
field a request can send must be listed here, so a new form can't skip the check.
"""

import typing

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel
from sqlalchemy import String

from app import models, schemas
from app.main import app

# Request schema -> the table its fields are stored in (same names).
STORED_IN = {
    "AssetCreate": models.Asset, "AssetUpdate": models.Asset,
    "AssessmentCreate": models.ControlAssessment, "AssessmentUpdate": models.ControlAssessment,
    "RiskCreate": models.Risk, "RiskUpdate": models.Risk,
    "RemediationCreate": models.RemediationAction, "RemediationUpdate": models.RemediationAction,
    "SetupRequest": models.User, "SignupRequest": models.User, "InviteAccept": models.User,
    "UserCreate": models.User, "UserUpdate": models.User, "NameUpdate": models.User,
    "WorkspaceUpdate": models.WorkspaceSettings,
    "ReminderKey": models.ReminderState, "ReminderSnooze": models.ReminderState,
    "DeviceRename": models.Device, "DeviceIdentity": models.Device,
    "DeviceReportUpload": models.DeviceReport,
    "InviteCreate": models.Invite, "SignupLinkCreate": models.SignupLink,
    "DomainCreate": models.Domain, "DomainScanRequest": models.DomainScan,
    "MobileDeviceCreate": models.MobileDevice, "MobileDeviceUpdate": models.MobileDevice,
    "MobileCheckCreate": models.MobileCheck,
    "EmailSettingsUpdate": models.EmailPreference,
    "FeedbackCreate": models.Feedback, "FeedbackUpdate": models.Feedback,
    "UsageCreate": models.UsageEvent, "PageUsed": models.PageCount,
}

# Fields kept somewhere other than the table above.
STORED_ELSEWHERE = {
    ("SetupRequest", "profile"): models.WorkspaceSettings.profile,
    ("SignupRequest", "profile"): models.WorkspaceSettings.profile,
    ("SetupRequest", "country"): models.WorkspaceSettings.country,
    ("SignupRequest", "country"): models.WorkspaceSettings.country,
    ("DeviceReportUpload", "platform"): models.Device.platform,
    ("ChangeEmail", "new_email"): models.EmailCode.new_address,
    ("NetworkCheckIn", "checker_version"): models.NetworkMac.checker_version,
    ("NetworkCheckIn", "state"): models.NetworkMac.state,
    ("NetworkResults", "problem"): models.NetworkScan.problem,
    ("NetworkDoorResults", "problem"): models.NetworkDoorCheck.problem,
    ("NetworkDeviceAnswers", "answer"): models.NetworkDevice.answer,
    ("NetworkDeviceUpdate", "kind"): models.NetworkDevice.kind,
}

# Never stored: compared with something, or only a hash is kept.
NOT_STORED = {
    ("SetupRequest", "password"), ("SignupRequest", "password"), ("SignupRequest", "signup_token"),
    ("SignupLinkToken", "token"), ("LoginRequest", "email"), ("LoginRequest", "password"),
    ("TwoStepCode", "code"), ("ChangePasswordRequest", "current_password"),
    ("ChangePasswordRequest", "new_password"), ("ChangePasswordRequest", "code"),
    ("UserCreate", "temporary_password"), ("PasswordReset", "temporary_password"),
    ("DevicePairRequest", "code"), ("InviteToken", "token"), ("InviteAccept", "token"),
    ("InviteAccept", "password"), ("EmailUnsubscribeRequest", "token"),
    ("DeleteWorkspaceRequest", "confirm_name"), ("DeleteWorkspaceRequest", "password"),
    ("DeleteWorkspaceRequest", "code"), ("LeaveRequest", "password"), ("LeaveRequest", "code"),
    ("PasswordAgain", "password"), ("PasswordAgain", "code"),
    ("TwoStepPassword", "password"), ("TwoStepConfirm", "password"), ("TwoStepConfirm", "code"),
    ("OwnerCode", "code"), ("TypedCode", "code"), ("HelperCode", "code"), ("WatchCode", "code"),
    ("ChangeEmail", "current_password"), ("ChangeEmail", "code"),
    ("NetworkResults", "stage"), ("NetworkDoorResults", "stage"),  # says what the rest is
    ("NetworkWhose", "kind"),  # says which list the number is from
    ("Ask", "email"), ("ResetCode", "code"), ("NewPassword", "new_password"),
}

# Kept inside a JSON column, which has no length.
IN_JSON = {"DeviceCheck", "LeavingStart", "LeavingChange", "MobileCheckCreate.answers", "BadDaySave", "OnlineAccountAdd", "OnlineAccountChange", "WatchAdd", "GuideSave", "DeviceApp"}


def _routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        inner = getattr(route, "original_router", route)
        if inner is not route or hasattr(route, "routes"):
            yield from _routes(inner.routes)


IN_JSON |= {"NetworkFound", "NetworkBehind", "NetworkAnswers", "NetworkDeviceUpdate.name", "NetworkPersonName.name", "NetworkPersonAdd.name"}


def _models_in(annotation):
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
        for field in annotation.model_fields.values():
            yield from _models_in(field.annotation)
    for part in typing.get_args(annotation):
        yield from _models_in(part)


def _longest_text(field):
    """The longest text this field accepts; None if it isn't text, "any" if there's no limit."""
    kinds = [field.annotation, *typing.get_args(field.annotation)]
    if typing.get_origin(field.annotation) in (dict, list):
        return None
    choices = [v for kind in kinds if typing.get_origin(kind) is typing.Literal for v in typing.get_args(kind)]
    choices += kinds
    choices = [v for v in choices if isinstance(v, str)]  # Literal[True] is a choice, but not text
    if choices:
        return max(len(v) for v in choices)
    if str not in kinds:
        return None
    return next((m.max_length for m in field.metadata if getattr(m, "max_length", None) is not None), "any")


def _fields():
    schemas_used = {
        model
        for route in _routes(app.routes) if route.body_field
        for model in _models_in(route.body_field.field_info.annotation)
    }
    return sorted(
        (schema.__name__, name, _longest_text(field))
        for schema in schemas_used if schema.__name__ not in IN_JSON
        for name, field in schema.model_fields.items()
        if _longest_text(field) is not None and f"{schema.__name__}.{name}" not in IN_JSON
    )


def test_the_check_sees_the_forms():
    names = {schema for schema, _, _ in _fields()}
    assert {"AssetCreate", "DeviceIdentity", "FeedbackCreate", "SignupRequest"} <= names
    assert len(_fields()) > 70


@pytest.mark.parametrize("schema, name, longest", _fields(), ids=lambda value: str(value))
def test_no_form_allows_more_than_its_column_holds(schema, name, longest):
    if (schema, name) in NOT_STORED:
        return
    column = STORED_ELSEWHERE.get((schema, name))
    if column is None:
        assert schema in STORED_IN, f"Add {schema}.{name} to the lists at the top of this file"
        column = getattr(STORED_IN[schema], name, None)
    assert column is not None, f"Say where {schema}.{name} is stored, at the top of this file"

    kind = column.type
    assert isinstance(kind, String)
    if kind.length is not None:
        assert longest != "any" and longest <= kind.length, (
            f"{schema}.{name} accepts {longest} characters, but the column holds {kind.length}"
        )


def test_the_domain_and_feedback_page_limits_match_their_columns():
    def limit(schema, name):
        return _longest_text(schema.model_fields[name])

    assert limit(schemas.DomainCreate, "name") == models.Domain.name.type.length == 253
    assert limit(schemas.FeedbackCreate, "page") == models.Feedback.page.type.length == 100
