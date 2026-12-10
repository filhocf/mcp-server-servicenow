"""Thin PRONTO-compatible aliases over domain tools."""

from typing import Any, Dict

from servicenow_mcp.server import mcp
from servicenow_mcp.tools.catalog_tools import (
    ritm_draft_create,
    ritm_draft_read,
    ritm_draft_submit,
    ritm_search,
)
from servicenow_mcp.tools.itsm_tools import change_create, incident_report
from servicenow_mcp.tools.ticket_tools import my_tickets, ticket_comment, ticket_get


@mcp.tool(tags={"read", "pronto"})
def pronto_get_ritm_status(number: str) -> Dict[str, Any]:
    """Get the status and operational fields of a RITM or other ticket."""
    return ticket_get(number)


@mcp.tool(tags={"read", "pronto"})
def pronto_list_drafts(limit: int = 50) -> Dict[str, Any]:
    """List catalog drafts."""
    return ritm_search(state=[-10], limit=limit)


@mcp.tool(tags={"read", "pronto"})
def pronto_read_draft(handle: str) -> Dict[str, Any]:
    """Read a catalog draft and obtain its confirmation token."""
    return ritm_draft_read(handle)


@mcp.tool(tags={"write", "pronto", "draft"})
def pronto_save_draft(
    cat_item_sys_id: str,
    variables: Dict[str, Any] | None = None,
    requested_for: str | None = None,
) -> Dict[str, Any]:
    """Save a reversible catalog draft without submitting it."""
    return ritm_draft_create(cat_item_sys_id, variables, requested_for)


@mcp.tool(tags={"write", "pronto"})
def pronto_order_draft(handle: str, confirm_token: str) -> Dict[str, Any]:
    """Order a re-read draft using its confirmation token."""
    return ritm_draft_submit(handle, confirm_token)


@mcp.tool(tags={"write", "pronto"})
def pronto_create_incident(
    short_description: str,
    description: str | None = None,
    producer_sys_id: str | None = None,
) -> Dict[str, Any]:
    """Create an incident through the configured record producer."""
    return incident_report(short_description, description, producer_sys_id)


@mcp.tool(tags={"write", "pronto"})
def pronto_create_change_baseline(
    short_description: str,
    implementation_plan: str,
    risk_impact_analysis: str,
    backout_plan: str,
    test_plan: str,
    start_date: str,
    end_date: str,
) -> Dict[str, Any]:
    """Create a baseline change after four-plan and UTC validation."""
    return change_create(
        short_description,
        implementation_plan=implementation_plan,
        risk_impact_analysis=risk_impact_analysis,
        backout_plan=backout_plan,
        test_plan=test_plan,
        start_date=start_date,
        end_date=end_date,
    )


@mcp.tool(tags={"read", "pronto"})
def pronto_list_my_tickets(
    table: str = "task", only_open: bool = True
) -> Dict[str, Any]:
    """List the authenticated user's tickets."""
    return my_tickets(table, only_open)


@mcp.tool(tags={"write", "pronto"})
def pronto_comment(number: str, text: str, internal: bool = False) -> Dict[str, Any]:
    """Add a public comment or internal note to a ticket."""
    return ticket_comment(number, text, internal)
