"""Minimal Delta Exchange REST client for the trade agent.

Auth follows the documented scheme: the signature is the hex HMAC-SHA256 of

    method + timestamp + requestPath + queryString + body

signed with the API secret, sent with the api-key/timestamp/signature headers.
Signatures are only valid for five seconds, so the client measures the offset
between this machine's clock and Delta's (from the Date header of a cheap
public call) and stamps requests with the corrected time.

Base URLs (each environment has its own keys, product ids and balances):

    india           https://api.india.delta.exchange
    india-testnet   https://cdn-ind.testnet.deltaex.org
    global          https://api.delta.exchange
    global-testnet  https://testnet-api.delta.exchange
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import urllib.parse
from datetime import timezone
from email.utils import parsedate_to_datetime

import requests

logger = logging.getLogger("trade_sync.delta")

BASE_URLS = {
    "india": "https://api.india.delta.exchange",
    "india-testnet": "https://cdn-ind.testnet.deltaex.org",
    "global": "https://api.delta.exchange",
    "global-testnet": "https://testnet-api.delta.exchange",
}

USER_AGENT = "nifty-scanner-trade-sync/1.0"


class DeltaError(RuntimeError):
    """A rejected or unreadable Delta Exchange response."""


def build_signature(
    secret: str,
    method: str,
    timestamp: str,
    path: str,
    query_string: str = "",
    body: str = "",
) -> str:
    """Hex HMAC-SHA256 over the documented prehash string."""

    message = f"{method}{timestamp}{path}{query_string}{body}"
    digest = hmac.new(
        secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha256
    )
    return digest.hexdigest()


def encode_query(pairs) -> str:
    """Query string exactly as requests will serialise the same pairs."""

    if not pairs:
        return ""
    return "?" + urllib.parse.urlencode(pairs, quote_via=urllib.parse.quote_plus)


def dump_body(payload) -> str:
    """Compact JSON, identical to the bytes we send."""

    if payload is None:
        return ""
    return json.dumps(payload, separators=(",", ":"))


class DeltaClient:
    def __init__(
        self,
        api_key: str = "",
        api_secret: str = "",
        environment: str = "india",
        base_url: str | None = None,
        timeout: tuple[float, float] = (3.0, 15.0),
    ):
        self.base_url = (base_url or BASE_URLS.get(environment, "")).rstrip("/")
        if not self.base_url:
            raise DeltaError(f"Unknown Delta environment {environment!r}")

        self.environment = environment
        self.api_key = api_key
        self.api_secret = api_secret
        self.timeout = timeout
        self.session = requests.Session()
        self._clock_offset = 0.0
        self._synced = False
        self._synced_at = 0.0
        self._products: dict[str, dict] = {}

    # -- plumbing ---------------------------------------------------------

    def _timestamp(self) -> str:
        return str(int(time.time() + self._clock_offset))

    def sync_clock(self) -> float:
        """Correct for local clock drift using the server's Date header.

        Measured on a small ticker call and repeated, keeping the fastest round
        trip: the Date header has one-second resolution, so a slow response
        makes the midpoint drift and a bad offset fails every signature.
        """

        samples: list[tuple[float, float]] = []

        for _ in range(3):
            try:
                started = time.time()
                response = self.session.get(
                    f"{self.base_url}/v2/tickers/BTCUSD",
                    timeout=self.timeout,
                    headers={"User-Agent": USER_AGENT},
                )
                response.raise_for_status()
                finished = time.time()
            except requests.RequestException:
                continue

            header = response.headers.get("Date")
            if not header:
                continue

            server = parsedate_to_datetime(header)
            if server.tzinfo is None:
                server = server.replace(tzinfo=timezone.utc)

            midpoint = (started + finished) / 2.0
            samples.append((server.timestamp() - midpoint, finished - started))

        if not samples:
            return self._clock_offset

        offset = min(samples, key=lambda sample: sample[1])[0]

        # The Date header is only second-resolution and different edge nodes
        # disagree by a second or two. Treat a small apparent offset as noise:
        # shifting the timestamp by it would eat into the five-second window.
        if abs(offset) < 5:
            offset = 0.0

        self._clock_offset = offset
        self._synced = True
        self._synced_at = time.time()

        if abs(self._clock_offset) > 2:
            logger.warning(
                "Local clock is %.1fs away from Delta; requests use corrected time",
                self._clock_offset,
            )

        return self._clock_offset

    def _parse(self, response: requests.Response):
        try:
            data = response.json()
        except ValueError:
            raise DeltaError(
                f"HTTP {response.status_code}: {response.text[:200]}"
            ) from None

        if isinstance(data, dict) and data.get("success") is False:
            error = data.get("error") or {}
            code = error.get("code") or ""
            context = error.get("context") or {}
            detail = context.get("error") if isinstance(context, dict) else None
            message = detail or code or "request rejected"
            raise DeltaError(f"{message} ({code})" if code and detail else message)

        if response.status_code >= 400:
            raise DeltaError(f"HTTP {response.status_code}: {response.text[:200]}")

        if isinstance(data, dict):
            return data.get("result", data)
        return data

    def request(
        self,
        method: str,
        path: str,
        payload=None,
        query=None,
        auth: bool = True,
    ):
        pairs = list(query or [])
        query_string = encode_query(pairs)
        body = dump_body(payload)

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }

        if auth:
            if not self.api_key or not self.api_secret:
                raise DeltaError("DELTA_API_KEY / DELTA_API_SECRET are not set")

            # Signatures live for five seconds, so keep the local offset fresh
            # in a long-running listener whose machine clock may drift.
            if not self._synced or time.time() - self._synced_at > 600:
                try:
                    self.sync_clock()
                except Exception:  # public call failing must not block trading
                    logger.debug("Clock sync failed; using local time")

            timestamp = self._timestamp()
            headers.update(
                {
                    "api-key": self.api_key,
                    "timestamp": timestamp,
                    "signature": build_signature(
                        self.api_secret, method, timestamp, path, query_string, body
                    ),
                }
            )

        response = self.session.request(
            method,
            f"{self.base_url}{path}",
            params=pairs or None,
            data=body or None,
            headers=headers,
            timeout=self.timeout,
        )
        return self._parse(response)

    # -- read endpoints ---------------------------------------------------

    def get_products(self, refresh: bool = False) -> list[dict]:
        if refresh or not self._products:
            products = self.request("GET", "/v2/products", auth=False) or []
            for product in products:
                if product.get("symbol"):
                    self._products[product["symbol"].upper()] = product
        return list(self._products.values())

    def find_product(self, symbol: str) -> dict | None:
        """Resolve a symbol, tolerating BTCUSD vs BTCUSDT vs BTC-USD names."""

        wanted = symbol.upper().replace("-", "").replace("/", "")
        products = self.get_products()

        for product in products:
            if product.get("symbol", "").upper() == wanted:
                return product

        # Prefer the perpetual future for the same base asset.
        base = wanted.replace("USDT", "USD").removesuffix("USD")
        candidates = [
            p
            for p in products
            if (p.get("underlying_asset_symbol") or "").upper() == base
            or p.get("symbol", "").upper().startswith(base)
        ]
        perpetuals = [
            p for p in candidates if "perpetual" in (p.get("contract_type") or "")
        ]
        pool = perpetuals or candidates

        if not pool:
            return None

        # Highest 24h volume is the sane default when several contracts match.
        return max(pool, key=lambda p: float(p.get("volume") or 0))

    def product(self, product_id: int) -> dict:
        return self.request("GET", f"/v2/products/{product_id}", auth=False)

    def ticker(self, symbol: str) -> dict:
        return self.request("GET", f"/v2/tickers/{symbol}", auth=False)

    def mark_price(self, symbol: str) -> float:
        data = self.ticker(symbol) or {}
        for key in ("mark_price", "spot_price", "close"):
            value = data.get(key)
            if value is not None:
                try:
                    return float(value)
                except (TypeError, ValueError):
                    continue
        raise DeltaError(f"No price in ticker for {symbol}")

    def balances(self) -> list[dict]:
        return self.request("GET", "/v2/wallet/balances") or []

    def positions(self) -> list[dict]:
        return self.request("GET", "/v2/positions") or []

    def position(self, product_id: int) -> dict | None:
        rows = self.request(
            "GET", "/v2/positions", query=[("product_id", product_id)]
        ) or []
        for row in rows:
            if int(row.get("product_id") or 0) == int(product_id):
                return row
        return rows[0] if rows else None

    def open_orders(self, product_id: int | None = None) -> list[dict]:
        query = [("product_id", product_id)] if product_id else None
        return self.request("GET", "/v2/orders", query=query) or []

    def order(self, order_id) -> dict:
        return self.request("GET", f"/v2/orders/{order_id}")

    # -- trading ----------------------------------------------------------

    def place_order(
        self,
        product_id: int,
        size: int,
        side: str,
        order_type: str = "market_order",
        limit_price: float | None = None,
        stop_price: float | None = None,
        stop_order_type: str | None = None,
        reduce_only: bool = False,
        time_in_force: str | None = None,
        client_order_id: str | None = None,
    ) -> dict:
        order = {
            "product_id": int(product_id),
            "size": int(size),
            "side": side,
            "order_type": order_type,
            "reduce_only": "true" if reduce_only else "false",
        }

        if order_type == "limit_order":
            if limit_price is None:
                raise DeltaError("limit_order needs a limit_price")
            order["limit_price"] = f"{limit_price:.10f}".rstrip("0").rstrip(".")

        if stop_price is not None:
            order["stop_price"] = f"{stop_price:.10f}".rstrip("0").rstrip(".")
            order["stop_order_type"] = stop_order_type or "stop_loss_order"

        if time_in_force:
            order["time_in_force"] = time_in_force

        if client_order_id:
            order["client_order_id"] = client_order_id

        logger.debug("POST /v2/orders %s", order)
        return self.request("POST", "/v2/orders", payload=order)

    def place_stop_loss(
        self, product_id: int, size: int, side: str, stop_price: float
    ) -> dict:
        """Stop-market exit; triggers once the mark/last price crosses."""

        return self.place_order(
            product_id=product_id,
            size=size,
            side=side,
            order_type="market_order",
            stop_price=stop_price,
            stop_order_type="stop_loss_order",
            reduce_only=True,
        )

    def place_take_profit(
        self, product_id: int, size: int, side: str, limit_price: float
    ) -> dict:
        """Resting reduce-only limit that books the target."""

        return self.place_order(
            product_id=product_id,
            size=size,
            side=side,
            order_type="limit_order",
            limit_price=limit_price,
            reduce_only=True,
            time_in_force="gtc",
        )

    def close_position(self, product_id: int, size: int, side: str) -> dict:
        """Market exit. `side` is the closing order's side."""

        return self.place_order(
            product_id=product_id,
            size=size,
            side=side,
            order_type="market_order",
            reduce_only=True,
        )

    def cancel_order(self, product_id: int, order_id) -> dict:
        return self.request(
            "DELETE",
            "/v2/orders",
            payload={"id": int(order_id), "product_id": int(product_id)},
        )

    def cancel_product_orders(self, product_id: int) -> dict:
        return self.request(
            "DELETE",
            "/v2/orders/all",
            payload={"product_id": int(product_id)},
        )

    def set_leverage(self, product_id: int, leverage: int) -> dict:
        return self.request(
            "POST",
            f"/v2/products/{product_id}/orders/leverage",
            payload={"leverage": int(leverage)},
        )

    # -- helpers ----------------------------------------------------------

    def margin_balance(self, asset: str = "") -> tuple[float, str]:
        """Return (balance, asset symbol) from the wallet."""

        rows = self.balances()
        if not rows:
            raise DeltaError("Wallet has no balances")

        def usable(row: dict) -> float:
            for key in ("available_balance", "balance"):
                try:
                    return float(row.get(key) or 0)
                except (TypeError, ValueError):
                    continue
            return 0.0

        if asset:
            wanted = asset.upper()
            for row in rows:
                if (row.get("asset_symbol") or "").upper() == wanted:
                    return usable(row), wanted

        best = max(rows, key=usable)
        return usable(best), (best.get("asset_symbol") or "").upper()
