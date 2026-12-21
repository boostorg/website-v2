"""
A thin client for the Printful REST API.

Docs: https://developers.printful.com/docs/

Authentication uses a private token (or OAuth access token) passed as a Bearer
token. The token is read from ``settings.PRINTFUL_API_TOKEN`` (populated from the
``PRINTFUL_API_TOKEN`` environment variable) unless one is passed explicitly.
Account-level tokens that can access several stores also need a store id, sent
in the ``X-PF-Store-Id`` header; it can be passed to the constructor or read from
``settings.PRINTFUL_STORE_ID`` if that setting exists.

Every method returns the decoded JSON body from Printful, which has the shape
``{"code": int, "result": ..., "paging": {...}}`` (``paging`` only on list
endpoints).
"""

from typing import Any, Optional

import requests
from django.conf import settings


class PrintfulAPIError(Exception):
    """Raised when the Printful API returns an error response."""

    def __init__(self, status_code: int, message: str, response=None):
        self.status_code = status_code
        self.message = message
        self.response = response
        super().__init__(f"Printful API error {status_code}: {message}")


class PrintfulAPIClient:
    BASE_API_URL = "https://api.printful.com"
    DEFAULT_TIMEOUT = 30  # seconds
    ALLOWED_METHODS = {"get", "post", "put", "delete"}

    def __init__(
        self,
        token: str = "",
        store_id: Optional[str | int] = None,
        timeout: int | float = DEFAULT_TIMEOUT,
    ):
        """
        Initialize the PrintfulAPIClient.

        :param token: str, The secret token for API access. Pulls from
            settings.PRINTFUL_API_TOKEN by default.
        :param store_id: Optional store id, required for account-level tokens
            that span multiple stores. Pulls from settings.PRINTFUL_STORE_ID
            if that setting is defined.
        :param timeout: Request timeout in seconds.
        """
        self.token = token or getattr(settings, "PRINTFUL_API_TOKEN", "")
        if not self.token:
            raise ValueError(
                "A Printful API token is required. Set the PRINTFUL_API_TOKEN "
                "environment variable or pass a token to PrintfulAPIClient."
            )
        self.store_id = store_id or getattr(settings, "PRINTFUL_STORE_ID", None)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(self._build_headers())

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #

    def _build_headers(self) -> dict:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self.store_id:
            headers["X-PF-Store-Id"] = str(self.store_id)
        return headers

    def _make_request(
        self,
        method: str,
        endpoint: str,
        query_params: Optional[dict] = None,
        data: Optional[dict | list] = None,
    ) -> dict:
        """
        Send a request to the Printful API and return the decoded JSON body.

        :param method: HTTP method: get, post, put or delete.
        :param endpoint: Path relative to the API root, e.g. "orders/123".
        :param query_params: Optional query string parameters. None values
            are dropped.
        :param data: Optional JSON body.
        :raises ValueError: for an unsupported HTTP method.
        :raises PrintfulAPIError: when Printful responds with an error status.
        """
        l_method = method.lower()
        if l_method not in self.ALLOWED_METHODS:
            raise ValueError(f"Invalid request method: {method}")

        url = f"{self.BASE_API_URL}/{endpoint.lstrip('/')}"
        params = (
            {k: v for k, v in query_params.items() if v is not None}
            if query_params
            else None
        )

        response = self.session.request(
            l_method, url, params=params, json=data, timeout=self.timeout
        )

        try:
            body = response.json()
        except ValueError:
            body = {}

        if response.status_code >= 400:
            message = self._extract_error_message(body) or response.text
            raise PrintfulAPIError(response.status_code, message, response=response)

        return body

    def _extract_error_message(self, body: Any) -> str:
        if not isinstance(body, dict):
            return ""
        error = body.get("error")
        if isinstance(error, dict):
            return error.get("message") or error.get("reason") or str(error)
        if error:
            return str(error)
        result = body.get("result")
        return result if isinstance(result, str) else ""

    # ------------------------------------------------------------------ #
    # Catalog API
    # ------------------------------------------------------------------ #

    def get_products(self, category_id: Optional[int] = None) -> dict:
        """List all products in the Printful catalog."""
        return self._make_request(
            "get", "products", query_params={"category_id": category_id}
        )

    def get_product(self, product_id: int) -> dict:
        """Get a catalog product and its variants."""
        return self._make_request("get", f"products/{product_id}")

    def get_variant(self, variant_id: int) -> dict:
        """Get information about a single catalog variant."""
        return self._make_request("get", f"products/variant/{variant_id}")

    def get_product_sizes(self, product_id: int, unit: Optional[str] = None) -> dict:
        """Get the size guide for a catalog product. unit: "inches" or "cm"."""
        return self._make_request(
            "get", f"products/{product_id}/sizes", query_params={"unit": unit}
        )

    def get_categories(self) -> dict:
        """List all catalog categories."""
        return self._make_request("get", "categories")

    def get_category(self, category_id: int) -> dict:
        """Get a single catalog category."""
        return self._make_request("get", f"categories/{category_id}")

    # ------------------------------------------------------------------ #
    # Sync Products API (products in a Manual Order / API store)
    # ------------------------------------------------------------------ #

    def get_sync_products(
        self,
        search: Optional[str] = None,
        category_id: Optional[str] = None,
        offset: int = 0,
        limit: int = 20,
    ) -> dict:
        """List the store's sync products."""
        return self._make_request(
            "get",
            "store/products",
            query_params={
                "search": search,
                "category_id": category_id,
                "offset": offset,
                "limit": limit,
            },
        )

    def get_sync_product(self, sync_product_id: int | str) -> dict:
        """
        Get a sync product and its variants. Use an "@" prefix to look up by
        external id, e.g. "@my-external-id".
        """
        return self._make_request("get", f"store/products/{sync_product_id}")

    def create_sync_product(self, sync_product: dict, sync_variants: list) -> dict:
        """Create a new sync product with its variants."""
        return self._make_request(
            "post",
            "store/products",
            data={"sync_product": sync_product, "sync_variants": sync_variants},
        )

    def update_sync_product(
        self,
        sync_product_id: int | str,
        sync_product: Optional[dict] = None,
        sync_variants: Optional[list] = None,
    ) -> dict:
        """Modify an existing sync product and/or its variants."""
        data = {}
        if sync_product is not None:
            data["sync_product"] = sync_product
        if sync_variants is not None:
            data["sync_variants"] = sync_variants
        return self._make_request("put", f"store/products/{sync_product_id}", data=data)

    def delete_sync_product(self, sync_product_id: int | str) -> dict:
        """Delete a sync product and all of its variants."""
        return self._make_request("delete", f"store/products/{sync_product_id}")

    def get_sync_variant(self, sync_variant_id: int | str) -> dict:
        """Get a single sync variant."""
        return self._make_request("get", f"store/variants/{sync_variant_id}")

    # ------------------------------------------------------------------ #
    # Product Templates API
    # ------------------------------------------------------------------ #

    def get_product_templates(self, offset: int = 0, limit: int = 20) -> dict:
        """List the store's product templates (max 100 per page)."""
        return self._make_request(
            "get",
            "product-templates",
            query_params={"offset": offset, "limit": limit},
        )

    def get_product_template(self, template_id: int | str) -> dict:
        """
        Get a single product template. Use an "@" prefix to look up by
        external product id, e.g. "@my-external-id".
        """
        return self._make_request("get", f"product-templates/{template_id}")

    def delete_product_template(self, template_id: int | str) -> dict:
        """
        Delete a product template. Use an "@" prefix to delete by external
        product id.
        """
        return self._make_request("delete", f"product-templates/{template_id}")

    def get_product_template_variant_id(
        self, template: dict | int | str, size: str, color: str
    ) -> Optional[int]:
        """
        Find the catalog variant id for a size and color of a product template.

        :param template: the template's "result" dict from get_product_template,
            or a template id (or "@external_id") to fetch it.
        :param size: size name as the template lists it, e.g. "M" or "2XL".
        :param color: color name (e.g. "Black Heather") or hex color code
            (e.g. "#0b0b0b"). Case is ignored.
        :return: the variant id, or None if the template does not offer that
            size and color.
        """
        if not isinstance(template, dict):
            template = self.get_product_template(template).get("result", {})
        product_id = template.get("product_id")
        if not product_id or not size or not color:
            return None

        size = size.strip().casefold()
        color = color.strip().casefold()
        allowed_ids = set(template.get("available_variant_ids") or [])
        variants = self.get_product(product_id).get("result", {}).get("variants", [])

        for variant in variants:
            if allowed_ids and variant.get("id") not in allowed_ids:
                continue
            if (variant.get("size") or "").casefold() != size:
                continue
            if color in (
                (variant.get("color") or "").casefold(),
                (variant.get("color_code") or "").casefold(),
            ):
                return variant.get("id")
        return None

    # ------------------------------------------------------------------ #
    # Orders API
    # ------------------------------------------------------------------ #

    def get_orders(
        self, status: Optional[str] = None, offset: int = 0, limit: int = 20
    ) -> dict:
        """List orders, optionally filtered by status (e.g. "draft", "fulfilled")."""
        return self._make_request(
            "get",
            "orders",
            query_params={"status": status, "offset": offset, "limit": limit},
        )

    def get_order(self, order_id: int | str) -> dict:
        """Get an order by Printful id, or by external id with an "@" prefix."""
        return self._make_request("get", f"orders/{order_id}")

    def create_order(
        self,
        recipient: dict,
        items: list,
        external_id: Optional[str] = None,
        shipping: Optional[str] = None,
        retail_costs: Optional[dict] = None,
        packing_slip: Optional[dict] = None,
        confirm: bool = False,
        update_existing: bool = False,
        **extra: Any,
    ) -> dict:
        """
        Create a new order. By default orders are created as drafts; pass
        confirm=True to submit the order for fulfillment immediately (this
        charges the account).

        :param recipient: Recipient address dict (name, address1, city,
            state_code, country_code, zip, ...).
        :param items: List of item dicts (sync_variant_id or variant_id +
            files, quantity, ...).
        :param extra: Any other order fields accepted by the API.
        """
        data = {"recipient": recipient, "items": items, **extra}
        if external_id is not None:
            data["external_id"] = external_id
        if shipping is not None:
            data["shipping"] = shipping
        if retail_costs is not None:
            data["retail_costs"] = retail_costs
        if packing_slip is not None:
            data["packing_slip"] = packing_slip
        return self._make_request(
            "post",
            "orders",
            query_params={
                "confirm": str(confirm).lower(),
                "update_existing": str(update_existing).lower(),
            },
            data=data,
        )

    def update_order(
        self, order_id: int | str, order_data: dict, confirm: bool = False
    ) -> dict:
        """Update a draft or failed order."""
        return self._make_request(
            "put",
            f"orders/{order_id}",
            query_params={"confirm": str(confirm).lower()},
            data=order_data,
        )

    def confirm_order(self, order_id: int | str) -> dict:
        """Submit a draft order for fulfillment (this charges the account)."""
        return self._make_request("post", f"orders/{order_id}/confirm")

    def cancel_order(self, order_id: int | str) -> dict:
        """Cancel a pending or draft order."""
        return self._make_request("delete", f"orders/{order_id}")

    def estimate_order_costs(self, recipient: dict, items: list, **extra: Any) -> dict:
        """Estimate the costs of an order without creating it."""
        return self._make_request(
            "post",
            "orders/estimate-costs",
            data={"recipient": recipient, "items": items, **extra},
        )

    # ------------------------------------------------------------------ #
    # Shipping Rate API
    # ------------------------------------------------------------------ #

    def get_shipping_rates(
        self,
        recipient: dict,
        items: list,
        currency: Optional[str] = None,
        locale: Optional[str] = None,
    ) -> dict:
        """
        Calculate shipping rates for a set of items.

        :param items: List of dicts with variant_id (or external_variant_id)
            and quantity.
        """
        data = {"recipient": recipient, "items": items}
        if currency:
            data["currency"] = currency
        if locale:
            data["locale"] = locale
        return self._make_request("post", "shipping/rates", data=data)

    # ------------------------------------------------------------------ #
    # Country / Tax API
    # ------------------------------------------------------------------ #

    def get_countries(self) -> dict:
        """List countries and their states."""
        return self._make_request("get", "countries")

    def get_tax_countries(self) -> dict:
        """List countries for which Printful calculates sales tax."""
        return self._make_request("get", "tax/countries")

    def get_tax_rate(self, recipient: dict) -> dict:
        """Calculate the sales tax rate for a recipient address."""
        return self._make_request("post", "tax/rates", data={"recipient": recipient})

    # ------------------------------------------------------------------ #
    # File Library API
    # ------------------------------------------------------------------ #

    def add_file(
        self,
        url: str,
        filename: Optional[str] = None,
        file_type: Optional[str] = None,
        visible: bool = True,
    ) -> dict:
        """Add a file to the file library from a public URL."""
        data = {"url": url, "visible": visible}
        if filename:
            data["filename"] = filename
        if file_type:
            data["type"] = file_type
        return self._make_request("post", "files", data=data)

    def get_file(self, file_id: int) -> dict:
        """Get information about a file in the file library."""
        return self._make_request("get", f"files/{file_id}")

    # ------------------------------------------------------------------ #
    # Mockup Generator API
    # ------------------------------------------------------------------ #

    def get_printfiles(self, product_id: int) -> dict:
        """List the print files (placements and dimensions) for a product."""
        return self._make_request("get", f"mockup-generator/printfiles/{product_id}")

    def get_mockup_templates(self, product_id: int) -> dict:
        """Get layout templates for generating mockups of a product."""
        return self._make_request("get", f"mockup-generator/templates/{product_id}")

    def create_mockup_task(self, product_id: int, task_data: dict) -> dict:
        """Start an asynchronous mockup generation task."""
        return self._make_request(
            "post", f"mockup-generator/create-task/{product_id}", data=task_data
        )

    def get_mockup_task(self, task_key: str) -> dict:
        """Get the status and results of a mockup generation task."""
        return self._make_request(
            "get", "mockup-generator/task", query_params={"task_key": task_key}
        )

    # ------------------------------------------------------------------ #
    # Store Information API
    # ------------------------------------------------------------------ #

    def get_stores(self) -> dict:
        """List the stores available to this token."""
        return self._make_request("get", "stores")

    def get_store(self, store_id: int) -> dict:
        """Get information about a single store."""
        return self._make_request("get", f"stores/{store_id}")

    # ------------------------------------------------------------------ #
    # Webhook API
    # ------------------------------------------------------------------ #

    def get_webhooks(self) -> dict:
        """Get the store's webhook configuration."""
        return self._make_request("get", "webhooks")

    def set_webhooks(
        self, url: str, types: list[str], params: Optional[dict] = None
    ) -> dict:
        """
        Set up the webhook URL and the event types to receive
        (e.g. ["package_shipped", "order_failed"]).
        """
        data = {"url": url, "types": types}
        if params:
            data["params"] = params
        return self._make_request("post", "webhooks", data=data)

    def disable_webhooks(self) -> dict:
        """Remove the store's webhook configuration."""
        return self._make_request("delete", "webhooks")
