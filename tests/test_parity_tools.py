"""R5 operational parity tests; all ServiceNow HTTP is mocked."""

from unittest.mock import MagicMock, patch

import pytest


def response(payload):
    value = MagicMock()
    value.text = "json"
    value.headers = {"Content-Type": "application/json"}
    value.json.return_value = payload
    return value


def test_ritm_draft_cycle_requires_read_token_before_submit(server_config):
    from servicenow_mcp.server import init_services

    init_services(server_config)
    from servicenow_mcp.tools.catalog_tools import (
        ConfirmationRequiredError,
        ritm_draft_create,
        ritm_draft_read,
        ritm_draft_submit,
    )

    with patch("servicenow_mcp.tools.catalog_tools.make_sn_request") as request:
        request.side_effect = [
            response({"result": {"sys_id": "cart-1"}}),
            response({"result": {"sys_id": "cart-1", "variables": {"purpose": "vpn"}}}),
            response({"result": {"request_number": "REQ1", "request_id": "req-1"}}),
        ]
        draft = ritm_draft_create("item-1", {"purpose": "vpn"}, "claudio")
        reread = ritm_draft_read(draft["handle"])
        with pytest.raises(ConfirmationRequiredError):
            ritm_draft_submit(draft["handle"], "wrong")
        submitted = ritm_draft_submit(draft["handle"], reread["confirm_token"])

    assert draft["submitted"] is False
    assert reread["variables"] == {"purpose": "vpn"}
    assert submitted["request_number"] == "REQ1"
    assert request.call_args_list[0].args[0:2] == (
        "POST",
        "https://test.service-now.com/api/sn_sc/servicecatalog/items/item-1/add_to_cart",
    )
    assert request.call_args_list[-1].args[0:2] == (
        "POST",
        "https://test.service-now.com/api/sn_sc/servicecatalog/cart/checkout",
    )


def test_ritm_create_requires_explicit_confirmation():
    from servicenow_mcp.tools.catalog_tools import (
        ConfirmationRequiredError,
        ritm_create,
    )

    with patch("servicenow_mcp.tools.catalog_tools.make_sn_request") as request:
        with pytest.raises(ConfirmationRequiredError):
            ritm_create("item-1")
        request.assert_not_called()


def test_incident_report_uses_record_producer_endpoint(server_config):
    from servicenow_mcp.server import init_services

    init_services(server_config)
    from servicenow_mcp.tools.itsm_tools import incident_report

    with patch("servicenow_mcp.tools.itsm_tools.make_sn_request") as request:
        request.return_value = response(
            {"result": {"sys_id": "inc-1", "number": "INC001"}}
        )
        result = incident_report(
            "Outage", "Portal unavailable", producer_sys_id="producer-1"
        )

    assert result["number"] == "INC001"
    assert request.call_args.args[0:2] == (
        "POST",
        "https://test.service-now.com/api/now/table/sc_cat_item_producer",
    )
    assert request.call_args.kwargs["json_data"]["sys_id"] == "producer-1"


def test_change_create_rejects_missing_fields_before_http():
    from servicenow_mcp.tools.itsm_tools import ChangeValidationError, change_create

    with patch("servicenow_mcp.tools.itsm_tools.make_sn_request") as request:
        with pytest.raises(ChangeValidationError) as caught:
            change_create(short_description="Deploy")
        request.assert_not_called()
    assert set(caught.value.fields) == {
        "implementation_plan",
        "risk_impact_analysis",
        "backout_plan",
        "test_plan",
        "start_date",
        "end_date",
    }


def test_change_create_validates_utc_schedule_and_order_before_http():
    from servicenow_mcp.tools.itsm_tools import ChangeValidationError, change_create

    kwargs = {
        "short_description": "Deploy",
        "implementation_plan": "Implement",
        "risk_impact_analysis": "Low risk",
        "backout_plan": "Rollback",
        "test_plan": "Smoke test",
    }
    with patch("servicenow_mcp.tools.itsm_tools.make_sn_request") as request:
        with pytest.raises(ChangeValidationError):
            change_create(
                **kwargs,
                start_date="2027-01-02 10:00:00-03:00",
                end_date="2027-01-02 11:00:00-03:00",
            )
        with pytest.raises(ChangeValidationError):
            change_create(
                **kwargs,
                start_date="2027-01-02 12:00:00",
                end_date="2027-01-02 11:00:00",
            )
        request.assert_not_called()


def test_ticket_get_resolves_prefix_and_ticket_comment_field(server_config):
    from servicenow_mcp.server import init_services

    init_services(server_config)
    from servicenow_mcp.tools.ticket_tools import ticket_comment, ticket_get

    with patch("servicenow_mcp.tools.ticket_tools.make_sn_request") as request:
        request.side_effect = [
            response(
                {"result": [{"sys_id": "r1", "number": "RITM001", "state": "open"}]}
            ),
            response(
                {"result": [{"sys_id": "r1", "number": "RITM001", "state": "open"}]}
            ),
            response({"result": {"number": "RITM001"}}),
        ]
        assert ticket_get("RITM001")["number"] == "RITM001"
        ticket_comment("RITM001", "private", internal=True)

    assert "/table/sc_req_item" in request.call_args_list[0].args[1]
    assert request.call_args_list[2].kwargs["json_data"] == {"work_notes": "private"}


def test_my_tickets_filters_authenticated_user_by_default(server_config):
    from servicenow_mcp.server import init_services

    init_services(server_config)
    from servicenow_mcp.tools.ticket_tools import my_tickets

    with patch("servicenow_mcp.tools.ticket_tools.make_sn_request") as request:
        request.return_value = response({"result": []})
        my_tickets()
    query = request.call_args.kwargs["params"]["sysparm_query"]
    assert "javascript:getMyAssignments()" in query
    assert "active=true" in query


def test_pronto_aliases_delegate_without_duplicating_domain_logic():
    from servicenow_mcp.tools import pronto_tools

    with patch.object(
        pronto_tools, "ritm_draft_read", return_value={"ok": True}
    ) as real:
        assert pronto_tools.pronto_read_draft("cart-1") == {"ok": True}
        real.assert_called_once_with("cart-1")
