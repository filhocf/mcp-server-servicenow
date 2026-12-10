"""ServiceNow Service Catalog tools."""

from datetime import datetime, timezone
import hashlib
import hmac
import secrets
from typing import Annotated, Any, Dict, List, Optional

from pydantic import Field

from servicenow_mcp.server import mcp, get_config, make_sn_request
from servicenow_mcp.utils.http import parse_json_response


class ConfirmationRequiredError(ValueError):
    """Raised when an irreversible catalog operation lacks confirmation."""


_DRAFTS: Dict[str, Dict[str, Any]] = {}
_DRAFT_SECRET = secrets.token_bytes(32)


def _confirmation_token(handle: str, variables: Dict[str, Any]) -> str:
    material = f"{handle}:{repr(sorted(variables.items()))}".encode()
    return hmac.new(_DRAFT_SECRET, material, hashlib.sha256).hexdigest()


@mcp.tool(tags={"read", "catalog"})
def catalog_items(
    category: Annotated[Optional[str], Field(description="Category title")] = None,
    query: Annotated[Optional[str], Field(description="Text search on name")] = None,
    limit: Annotated[int, Field(description="Max results")] = 50,
) -> Dict[str, Any]:
    """List service catalog items."""
    config = get_config()
    query_parts = ["active=true"]
    if category:
        query_parts.append(f"category.title={category}")
    if query:
        query_parts.append(f"nameLIKE{query}")
    query_parts.append("ORDERBYDESCsys_created_on")
    params = {
        "sysparm_query": "^".join(query_parts),
        "sysparm_display_value": "true",
        "sysparm_limit": limit,
    }
    url = f"{config.api_url}/table/sc_cat_item"
    result = (
        parse_json_response(
            make_sn_request("GET", url, config.timeout, params=params), url
        ).get("result")
        or []
    )
    return {"count": len(result), "items": result}


@mcp.tool(tags={"read", "catalog"})
def ritm_search(
    requested_for: Annotated[
        Optional[str], Field(description="Requested for username")
    ] = None,
    assignment_group: Annotated[
        Optional[str], Field(description="Assignment group name")
    ] = None,
    state: Annotated[
        Optional[List[int]], Field(description="List of state values")
    ] = None,
    cat_item: Annotated[Optional[str], Field(description="Catalog item name")] = None,
    text_search: Annotated[Optional[str], Field(description="Text search")] = None,
    limit: Annotated[int, Field(description="Max results")] = 50,
) -> Dict[str, Any]:
    """Search requested items (RITMs)."""
    config = get_config()
    query_parts = []
    if requested_for:
        query_parts.append(f"requested_for.user_name={requested_for}")
    if assignment_group:
        query_parts.append(f"assignment_group.name={assignment_group}")
    if state:
        query_parts.append(f"stateIN{','.join(str(s) for s in state)}")
    if cat_item:
        query_parts.append(f"cat_item.name={cat_item}")
    if text_search:
        query_parts.append(f"short_descriptionLIKE{text_search}")
    query_parts.append("ORDERBYDESCsys_created_on")
    params = {
        "sysparm_query": "^".join(query_parts),
        "sysparm_display_value": "true",
        "sysparm_limit": limit,
    }
    url = f"{config.api_url}/table/sc_req_item"
    result = (
        parse_json_response(
            make_sn_request("GET", url, config.timeout, params=params), url
        ).get("result")
        or []
    )
    return {"count": len(result), "ritms": result}


@mcp.tool(tags={"write", "catalog", "draft"})
def ritm_draft_create(
    cat_item_sys_id: Annotated[str, Field(description="Catalog item sys_id")],
    variables: Annotated[
        Optional[Dict[str, Any]], Field(description="Item variables")
    ] = None,
    requested_for: Annotated[
        Optional[str], Field(description="Requested for username")
    ] = None,
    quantity: Annotated[int, Field(description="Quantity")] = 1,
) -> Dict[str, Any]:
    """Add a catalog item to the cart without submitting it."""
    config = get_config()
    vars_dict = dict(variables or {})
    if requested_for:
        vars_dict["requested_for"] = requested_for
    payload = {"sysparm_quantity": quantity, "variables": vars_dict}
    url = f"{config.instance_url}/api/sn_sc/servicecatalog/items/{cat_item_sys_id}/add_to_cart"
    result = (
        parse_json_response(
            make_sn_request("POST", url, config.timeout, json_data=payload), url
        ).get("result")
        or {}
    )
    handle = result.get("sys_id") or result.get("cart_item_id")
    if not handle:
        raise ValueError("ServiceNow did not return a cart item handle")
    dossier = {
        "handle": handle,
        "cat_item_sys_id": cat_item_sys_id,
        "variables": vars_dict,
        "requested_for": requested_for,
        "quantity": quantity,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _DRAFTS[handle] = dossier
    return {**dossier, "submitted": False, "record": result}


@mcp.tool(tags={"read", "catalog", "draft"})
def ritm_draft_read(
    handle: Annotated[str, Field(description="Cart item handle")],
) -> Dict[str, Any]:
    """Re-read a cart item and mint the token required to submit its current content."""
    config = get_config()
    url = f"{config.instance_url}/api/sn_sc/servicecatalog/cart/{handle}"
    result = (
        parse_json_response(make_sn_request("GET", url, config.timeout), url).get(
            "result"
        )
        or {}
    )
    local = _DRAFTS.get(handle, {})
    variables = result.get("variables") or local.get("variables") or {}
    missing = result.get("missing_mandatory") or result.get("mandatory_missing") or []
    conflicts = result.get("conflicts") or []
    token = _confirmation_token(handle, variables)
    if local:
        local["last_read_variables"] = variables
        local["confirm_token"] = token
    return {
        "handle": handle,
        "variables": variables,
        "missing_required": missing,
        "conflicts": conflicts,
        "confirm_token": token,
        "record": result,
    }


@mcp.tool(tags={"write", "catalog"})
def ritm_draft_submit(
    handle: Annotated[str, Field(description="Cart item handle")],
    confirm_token: Annotated[
        str, Field(description="Token returned by ritm_draft_read")
    ],
) -> Dict[str, Any]:
    """Submit a previously re-read cart item with its one-use confirmation token."""
    dossier = _DRAFTS.get(handle)
    expected = dossier and dossier.get("confirm_token")
    if (
        dossier is None
        or not expected
        or not hmac.compare_digest(str(expected), str(confirm_token))
    ):
        raise ConfirmationRequiredError(
            "Invalid confirmation token; re-read the draft before submission"
        )
    if dossier.get("missing_required") or dossier.get("conflicts"):
        raise ConfirmationRequiredError(
            "Draft has missing required variables or conflicts"
        )
    config = get_config()
    url = f"{config.instance_url}/api/sn_sc/servicecatalog/cart/checkout"
    result = (
        parse_json_response(
            make_sn_request(
                "POST", url, config.timeout, json_data={"cart_item_sys_id": handle}
            ),
            url,
        ).get("result")
        or {}
    )
    dossier.pop("confirm_token", None)
    dossier["submitted_at"] = datetime.now(timezone.utc).isoformat()
    return {
        "request_number": result.get("request_number"),
        "request_id": result.get("request_id"),
        "result": result,
    }


@mcp.tool(tags={"write", "catalog", "legacy"})
def ritm_create(
    cat_item_sys_id: Annotated[str, Field(description="Catalog item sys_id")],
    requested_for: Annotated[
        Optional[str], Field(description="Requested for username")
    ] = None,
    quantity: Annotated[int, Field(description="Quantity")] = 1,
    variables: Annotated[
        Optional[Dict[str, Any]], Field(description="Item variables")
    ] = None,
    confirm: Annotated[
        bool, Field(description="Explicitly confirm irreversible order")
    ] = False,
) -> Dict[str, Any]:
    """Legacy immediate order; prefer the draft cycle."""
    if confirm is not True:
        raise ConfirmationRequiredError(
            "ritm_create is irreversible and requires confirm=true"
        )
    config = get_config()
    vars_dict = dict(variables or {})
    if requested_for:
        vars_dict["requested_for"] = requested_for
    payload = {"sysparm_quantity": quantity, "variables": vars_dict}
    url = f"{config.instance_url}/api/sn_sc/servicecatalog/items/{cat_item_sys_id}/order_now"
    result = (
        parse_json_response(
            make_sn_request("POST", url, config.timeout, json_data=payload), url
        ).get("result")
        or {}
    )
    return {
        "request_number": result.get("request_number"),
        "request_id": result.get("request_id"),
        "result": result,
        "warning": "LEGACY: immediate irreversible order; use the draft cycle",
    }
