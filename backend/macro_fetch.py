"""Nhịp 1 kéo dữ liệu vĩ mô & thị trường cho Muse AI: FRED, SSI FastConnect, IMF, World Bank và Vnstock."""

from __future__ import annotations

import asyncio
import datetime as dt
import os
from typing import Any, Literal

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field

from .config import BASE_DIR

load_dotenv(BASE_DIR / ".env")

# Bảng màu biên tập gọn đẹp (tránh màu AI-alien), xoay vòng tự động nếu Muse không truyền color riêng.
DEFAULT_PALETTE = [
    "#D52B1E", "#1D4ED8", "#EA580C", "#0D9488", "#CA8A04",
    "#B91C1C", "#2563EB", "#15803D", "#475569", "#C2410C",
    "#0369A1", "#A16207", "#991B1B", "#334155", "#047857",
]

# Ánh xạ mã quốc gia ISO-2 <-> ISO-3 + tên tiếng Việt chuẩn (khớp 52 cờ vector trong backend/flags.js).
COUNTRY_META: dict[str, tuple[str, str]] = {
    "vn": ("VNM", "Việt Nam"),
    "us": ("USA", "Mỹ"),
    "cn": ("CHN", "Trung Quốc"),
    "jp": ("JPN", "Nhật Bản"),
    "de": ("DEU", "Đức"),
    "in": ("IND", "Ấn Độ"),
    "gb": ("GBR", "Anh"),
    "fr": ("FRA", "Pháp"),
    "it": ("ITA", "Ý"),
    "br": ("BRA", "Brazil"),
    "ca": ("CAN", "Canada"),
    "ru": ("RUS", "Nga"),
    "kr": ("KOR", "Hàn Quốc"),
    "au": ("AUS", "Úc"),
    "es": ("ESP", "Tây Ban Nha"),
    "mx": ("MEX", "Mexico"),
    "id": ("IDN", "Indonesia"),
    "nl": ("NLD", "Hà Lan"),
    "sa": ("SAU", "Ả Rập Xê Út"),
    "tr": ("TUR", "Thổ Nhĩ Kỳ"),
    "ch": ("CHE", "Thụy Sĩ"),
    "pl": ("POL", "Ba Lan"),
    "se": ("SWE", "Thụy Điển"),
    "be": ("BEL", "Bỉ"),
    "th": ("THA", "Thái Lan"),
    "sg": ("SGP", "Singapore"),
    "my": ("MYS", "Malaysia"),
    "ph": ("PHL", "Philippines"),
    "tw": ("TWN", "Đài Loan"),
    "hk": ("HKG", "Hồng Kông"),
    "ae": ("ARE", "UAE"),
    "il": ("ISR", "Israel"),
    "ar": ("ARG", "Argentina"),
    "za": ("ZAF", "Nam Phi"),
    "eg": ("EGY", "Ai Cập"),
    "ng": ("NGA", "Nigeria"),
    "pk": ("PAK", "Pakistan"),
    "ua": ("UKR", "Ukraine"),
    "at": ("AUT", "Áo"),
    "ie": ("IRL", "Ireland"),
    "dk": ("DNK", "Đan Mạch"),
    "no": ("NOR", "Na Uy"),
    "fi": ("FIN", "Phần Lan"),
    "nz": ("NZL", "New Zealand"),
    "cl": ("CHL", "Chile"),
    "co": ("COL", "Colombia"),
    "pt": ("PRT", "Bồ Đào Nha"),
    "gr": ("GRC", "Hy Lạp"),
    "cz": ("CZE", "Séc"),
    "ir": ("IRN", "Iran"),
}
ISO3_TO_ISO2: dict[str, str] = {iso3: iso2 for iso2, (iso3, _) in COUNTRY_META.items()}

IMF_INDICATOR_LABELS: dict[str, tuple[str, str, int]] = {
    "NGDPD": ("GDP danh nghĩa", "tỷ USD", 0),
    "NGDPDPC": ("GDP bình quân đầu người", "USD", 0),
    "NGDP_RPCH": ("Tăng trưởng GDP thực", "%", 1),
    "PCPIPCH": ("Lạm phát CPI", "%", 1),
    "GGXWDG_NGDP": ("Nợ công (% GDP)", "% GDP", 1),
    "LUR": ("Tỷ lệ thất nghiệp", "%", 1),
}

WB_INDICATOR_LABELS: dict[str, tuple[str, str, float, int]] = {
    "NY.GDP.MKTP.CD": ("GDP danh nghĩa", "tỷ USD", 1e-9, 0),
    "NY.GDP.PCAP.CD": ("GDP bình quân đầu người", "USD", 1.0, 0),
    "SP.POP.TOTL": ("Dân số", "triệu người", 1e-6, 1),
    "BX.KLT.DINV.CD.WD": ("Vốn FDI ròng", "tỷ USD", 1e-9, 1),
}


class SeriesItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    id: str = Field(default="", max_length=40)
    symbol: str = Field(default="", max_length=24)
    name: str = Field(default="", max_length=24)
    color: str = Field(default="", max_length=16)
    icon: str | None = Field(default=None, max_length=64)
    scale: float | None = None


class DataFetchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    provider: Literal["fred", "ssi", "imf", "worldbank", "vnstock"]
    # Hành động: "fetch" (lấy chuỗi số liệu chuẩn DataStory) hoặc "search" (tìm mã series trên FRED)
    query_type: Literal["fetch", "search"] = "fetch"
    search_text: str = Field(default="", max_length=120)
    limit: int = Field(default=15, ge=1, le=50)

    # Tham số chung & cho FRED / SSI / Vnstock
    series: list[str | SeriesItem] = Field(default_factory=list, max_length=40)
    symbols: list[str | SeriesItem] = Field(default_factory=list, max_length=40)
    kind: Literal["stock", "index"] = "stock"
    metric: Literal["close", "close_k", "index_100", "invest_100m", "volume", "value_bn"] = "close_k"
    start: str = Field(default="", max_length=10)
    end: str = Field(default="", max_length=10)
    frequency: Literal["yearly", "monthly", "quarterly", "daily"] = "monthly"
    aggregation: Literal["last", "avg", "sum", "max"] = "last"
    transform: Literal["raw", "yoy_pct", "index_100"] = "raw"
    scale: float = Field(default=1.0, gt=0)
    decimals: int | None = Field(default=None, ge=0, le=4)
    unit: str = Field(default="", max_length=24)
    title: str = Field(default="", max_length=70)
    style_preset: Literal["modern", "classy", "playful"] = "classy"

    # Tham số cho IMF / World Bank
    indicator: str = Field(default="", max_length=40)
    countries: list[str] = Field(default_factory=list, max_length=40)
    start_year: int = Field(default=2010, ge=1960, le=2035)
    end_year: int = Field(default=2026, ge=1960, le=2035)

    # Tham số riêng Vnstock Gen 6 (nếu môi trường có cài vnstock)
    vnstock_source: str = Field(default="ssi", max_length=24)
    fallback_to_ssi: bool = True


def _sanitize_name(raw: str) -> str:
    """Làm sạch tên series khớp regex ^[\\w .+-]+$ và tối đa 24 ký tự của DataStory."""
    cleaned = "".join(ch if (ch.isalnum() or ch in " .+-_") else " " for ch in raw).strip()
    cleaned = " ".join(cleaned.split())
    return (cleaned or "Series")[:24].strip()


def _bucket_period(iso_date: str, frequency: str) -> str:
    """Chuyển ngày YYYY-MM-DD sang mốc hợp lệ với DataStory (YYYY, YYYY-MM hoặc YYYY-MM-DD)."""
    if frequency == "yearly":
        return iso_date[:4]
    if frequency == "quarterly":
        y = iso_date[:4]
        m = int(iso_date[5:7])
        q_end = ((m - 1) // 3 + 1) * 3
        return f"{y}-{q_end:02d}"
    if frequency == "monthly":
        return iso_date[:7]
    return iso_date[:10]


def _aggregate_points(points: list[tuple[str, float]], frequency: str, aggregation: str) -> dict[str, float]:
    buckets: dict[str, list[float]] = {}
    for iso_date, val in sorted(points, key=lambda x: x[0]):
        key = _bucket_period(iso_date, frequency)
        buckets.setdefault(key, []).append(val)
    out: dict[str, float] = {}
    for key, vals in buckets.items():
        if aggregation == "avg":
            out[key] = sum(vals) / len(vals)
        elif aggregation == "sum":
            out[key] = sum(vals)
        elif aggregation == "max":
            out[key] = max(vals)
        else:
            out[key] = vals[-1]
    return out


def _align_series(
    raw_series: list[dict[str, Any]],
    decimals: int = 1,
    clamp_non_negative: bool = True,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Căn thẳng tất cả chuỗi về chung mảng periods tăng dần, forward-fill điểm thiếu để Data Race mượt."""
    all_periods = sorted({p for item in raw_series for p in item["points"].keys()})
    if len(all_periods) < 2:
        raise ValueError("Dữ liệu trả về có ít hơn 2 mốc thời gian — hãy mở rộng khoảng ngày start..end.")
    if len(all_periods) > 200:
        # Lấy mẫu đều để không vượt quá giới hạn 200 mốc của DataStory
        step = (len(all_periods) - 1) / 199.0
        idxs = sorted({round(i * step) for i in range(200)})
        all_periods = [all_periods[i] for i in idxs]

    aligned: list[dict[str, Any]] = []
    used_names: set[str] = set()
    for idx, item in enumerate(raw_series):
        pts = item["points"]
        if not pts:
            continue
        # Tìm giá trị đầu tiên có thật để backfill phần đầu nếu thiếu
        first_val = next((pts[p] for p in all_periods if p in pts), 0.0)
        vals: list[float] = []
        last_val = first_val
        for p in all_periods:
            if p in pts:
                last_val = pts[p]
            v = last_val
            if clamp_non_negative and v < 0:
                v = 0.0
            vals.append(round(v, decimals))

        base_name = _sanitize_name(item["name"])
        name = base_name
        suffix = 2
        while name in used_names:
            name = f"{base_name[:21]} {suffix}"
            suffix += 1
        used_names.add(name)

        color = item.get("color") or DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
        if not (isinstance(color, str) and len(color) == 7 and color.startswith("#")):
            color = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]

        entry: dict[str, Any] = {"name": name, "color": color, "values": vals}
        if item.get("icon"):
            entry["icon"] = item["icon"]
        aligned.append(entry)

    if len(aligned) < 2:
        # DataStory cần tối thiểu 2 series; vẫn trả đủ mảng periods + series cho Muse tham khảo.
        pass
    return all_periods, aligned


def _normalize_items(raw_list: list[str | SeriesItem]) -> list[SeriesItem]:
    items: list[SeriesItem] = []
    for x in raw_list:
        if isinstance(x, SeriesItem):
            items.append(x)
        else:
            s = str(x).strip()
            if s:
                items.append(SeriesItem(id=s, symbol=s))
    return items


# -------------------- 1. FRED API --------------------

async def _fetch_fred(req: DataFetchRequest, progress_cb) -> dict[str, Any]:
    api_key = (os.getenv("FRED_API_KEY") or "").strip()
    if not api_key:
        raise ValueError("Thiếu FRED_API_KEY trong .env hoặc GitHub Secrets.")

    async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
        if req.query_type == "search":
            q = req.search_text.strip()
            if not q:
                raise ValueError("Cần truyền search_text khi query_type='search' trên FRED.")
            progress_cb(30, f"Tìm mã FRED: {q}")
            res = await client.get(
                "https://api.stlouisfed.org/fred/series/search",
                params={"search_text": q, "api_key": api_key, "file_type": "json", "limit": req.limit},
            )
            res.raise_for_status()
            rows = res.json().get("seriess") or []
            return {
                "provider": "fred",
                "actual_provider": "fred",
                "query_type": "search",
                "search_text": q,
                "results": [
                    {
                        "id": r.get("id"),
                        "title": r.get("title"),
                        "units": r.get("units_short") or r.get("units"),
                        "frequency": r.get("frequency_short"),
                        "start": r.get("observation_start"),
                        "end": r.get("observation_end"),
                        "popularity": r.get("popularity"),
                    }
                    for r in rows[: req.limit]
                ],
            }

        items = _normalize_items(req.series or req.symbols)
        if not items:
            raise ValueError("Cần truyền series (vd ['FEDFUNDS', 'GS10', 'CPIAUCSL']) khi kéo FRED.")

        start = req.start or "2015-01-01"
        end = req.end or dt.date.today().isoformat()
        raw_series: list[dict[str, Any]] = []
        meta_notes: list[dict[str, Any]] = []

        for idx, item in enumerate(items, 1):
            sid = (item.id or item.symbol).upper()
            progress_cb(15 + int(idx / len(items) * 70), f"FRED · {sid} ({idx}/{len(items)})")
            meta_res, obs_res = await asyncio.gather(
                client.get(
                    "https://api.stlouisfed.org/fred/series",
                    params={"series_id": sid, "api_key": api_key, "file_type": "json"},
                ),
                client.get(
                    "https://api.stlouisfed.org/fred/series/observations",
                    params={
                        "series_id": sid,
                        "api_key": api_key,
                        "file_type": "json",
                        "observation_start": start,
                        "observation_end": end,
                    },
                ),
            )
            obs_res.raise_for_status()
            s_meta = ((meta_res.json().get("seriess") or [{}])[0]) if meta_res.status_code == 200 else {}
            obs = obs_res.json().get("observations") or []

            mult = item.scale if item.scale is not None else req.scale
            pts: list[tuple[str, float]] = []
            for row in obs:
                val_str = str(row.get("value") or "").strip()
                if not val_str or val_str == ".":
                    continue
                try:
                    pts.append((row["date"], float(val_str) * mult))
                except ValueError:
                    continue

            bucketed = _aggregate_points(pts, req.frequency, req.aggregation)
            if req.transform == "index_100" and bucketed:
                first_k = sorted(bucketed)[0]
                base_v = bucketed[first_k]
                if base_v:
                    bucketed = {k: (v / base_v) * 100.0 for k, v in bucketed.items()}
            elif req.transform == "yoy_pct" and bucketed:
                keys = sorted(bucketed)
                step = {"yearly": 1, "quarterly": 4, "monthly": 12}.get(req.frequency, 1)
                yoy: dict[str, float] = {}
                for i in range(step, len(keys)):
                    prev_v = bucketed[keys[i - step]]
                    if prev_v:
                        yoy[keys[i]] = ((bucketed[keys[i]] - prev_v) / abs(prev_v)) * 100.0
                bucketed = yoy

            raw_series.append({
                "name": item.name or sid,
                "color": item.color,
                "icon": item.icon,
                "points": bucketed,
            })
            meta_notes.append({
                "id": sid,
                "title": s_meta.get("title") or sid,
                "units": s_meta.get("units_short") or s_meta.get("units") or "",
                "observations": len(pts),
            })

    decimals = req.decimals if req.decimals is not None else (1 if req.transform in {"yoy_pct", "index_100"} else 2)
    periods, aligned = _align_series(raw_series, decimals=decimals, clamp_non_negative=True)
    unit = req.unit or ("%" if req.transform == "yoy_pct" else "điểm (gốc 100)" if req.transform == "index_100" else (meta_notes[0]["units"][:24] if meta_notes else ""))
    return {
        "provider": "fred",
        "actual_provider": "fred",
        "source_label": "FRED · Federal Reserve Bank of St. Louis",
        "source_url": "https://fred.stlouisfed.org/",
        "series_meta": meta_notes,
        "periods": periods,
        "series": aligned,
        "unit": unit,
        "decimals": decimals,
    }


# -------------------- 2. SSI FASTCONNECT DATA API v2 --------------------

def _parse_ssi_date(ddmmyyyy: str) -> str | None:
    parts = str(ddmmyyyy or "").strip().split("/")
    if len(parts) != 3:
        return None
    d, m, y = parts
    if len(y) == 4:
        return f"{y}-{m.zfill(2)}-{d.zfill(2)}"
    return None


def _date_chunks(start_iso: str, end_iso: str, max_days: int = 1095) -> list[tuple[str, str]]:
    s = dt.date.fromisoformat(start_iso)
    e = dt.date.fromisoformat(end_iso)
    if s > e:
        raise ValueError("Ngày start phải nhỏ hơn hoặc bằng ngày end.")
    chunks: list[tuple[str, str]] = []
    cur = s
    while cur <= e:
        nxt = min(e, cur + dt.timedelta(days=max_days))
        chunks.append((cur.strftime("%d/%m/%Y"), nxt.strftime("%d/%m/%Y")))
        cur = nxt + dt.timedelta(days=1)
    return chunks


async def _ssi_access_token(client: httpx.AsyncClient) -> str:
    cid = (os.getenv("SSI_CONSUMER_ID") or "").strip()
    csec = (os.getenv("SSI_CONSUMER_SECRET") or "").strip()
    if not cid or not csec:
        raise ValueError("Thiếu SSI_CONSUMER_ID hoặc SSI_CONSUMER_SECRET trong .env hoặc GitHub Secrets.")
    res = await client.post(
        "https://fc-data.ssi.com.vn/api/v2/Market/AccessToken",
        json={"consumerID": cid, "consumerSecret": csec},
    )
    res.raise_for_status()
    data = res.json()
    token = (data.get("data") or {}).get("accessToken")
    if not token:
        raise ValueError(f"SSI FastConnect từ chối cấp token: {data.get('message') or 'unknown'}")
    return token


async def _fetch_ssi(req: DataFetchRequest, progress_cb) -> dict[str, Any]:
    items = _normalize_items(req.symbols or req.series)
    if not items:
        raise ValueError("Cần truyền symbols (vd ['FPT', 'VCB', 'HPG', 'VNM', 'MWG']) khi kéo SSI FastConnect.")

    start = req.start or "2020-01-01"
    end = req.end or dt.date.today().isoformat()
    chunks = _date_chunks(start, end, max_days=1000)

    async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
        progress_cb(10, "Đăng nhập SSI FastConnect Data API")
        token = await _ssi_access_token(client)
        headers = {"Authorization": f"Bearer {token}"}

        raw_series: list[dict[str, Any]] = []
        meta_notes: list[dict[str, Any]] = []

        for idx, item in enumerate(items, 1):
            sym = (item.symbol or item.id).upper()
            progress_cb(15 + int(idx / len(items) * 75), f"SSI · {sym} ({idx}/{len(items)})")
            pts: list[tuple[str, float]] = []

            for from_d, to_d in chunks:
                page_idx = 1
                while page_idx <= 10:
                    if req.kind == "index":
                        url = "https://fc-data.ssi.com.vn/api/v2/Market/DailyIndex"
                        params = {"IndexId": sym, "FromDate": from_d, "ToDate": to_d, "PageIndex": page_idx, "PageSize": 1000}
                    else:
                        url = "https://fc-data.ssi.com.vn/api/v2/Market/DailyOhlc"
                        params = {
                            "Symbol": sym,
                            "FromDate": from_d,
                            "ToDate": to_d,
                            "PageIndex": page_idx,
                            "PageSize": 1000,
                            "ascending": "true",
                        }
                    res = await client.get(url, params=params, headers=headers)
                    res.raise_for_status()
                    payload = res.json()
                    rows = payload.get("data") or []
                    if not rows:
                        break
                    for row in rows:
                        iso_d = _parse_ssi_date(row.get("TradingDate", ""))
                        if not iso_d:
                            continue
                        if req.kind == "index":
                            raw_v = row.get("TotalVal") if req.metric == "value_bn" else row.get("IndexValue")
                        else:
                            if req.metric == "volume":
                                raw_v = row.get("Volume")
                            elif req.metric == "value_bn":
                                raw_v = row.get("Value")
                            else:
                                raw_v = row.get("Close")
                        try:
                            val = float(raw_v)
                        except (TypeError, ValueError):
                            continue
                        if req.metric == "close_k" and req.kind == "stock":
                            val = val / 1000.0
                        elif req.metric == "value_bn":
                            val = val / 1e9
                        val *= item.scale if item.scale is not None else req.scale
                        pts.append((iso_d, val))
                    if len(rows) < 1000:
                        break
                    page_idx += 1

            agg = req.aggregation
            if req.metric in {"volume", "value_bn"} and agg == "last":
                agg = "sum"
            bucketed = _aggregate_points(pts, req.frequency, agg)

            if req.metric in {"index_100", "invest_100m"} and bucketed:
                first_k = sorted(bucketed)[0]
                base_v = bucketed[first_k]
                if base_v:
                    bucketed = {k: (v / base_v) * 100.0 for k, v in bucketed.items()}

            raw_series.append({
                "name": item.name or sym,
                "color": item.color,
                "icon": item.icon,
                "points": bucketed,
            })
            meta_notes.append({"symbol": sym, "kind": req.kind, "trading_days": len(pts)})

    default_units = {
        "close": "VNĐ",
        "close_k": "nghìn VNĐ",
        "index_100": "điểm (gốc 100)",
        "invest_100m": "triệu VNĐ (từ 100tr)",
        "volume": "cổ phiếu",
        "value_bn": "tỷ VNĐ",
    }
    default_decimals = {
        "close": 0,
        "close_k": 1,
        "index_100": 1,
        "invest_100m": 1,
        "volume": 0,
        "value_bn": 0,
    }
    decimals = req.decimals if req.decimals is not None else (1 if req.kind == "index" else default_decimals[req.metric])
    unit = req.unit or ("điểm" if req.kind == "index" and req.metric not in {"value_bn", "index_100"} else default_units[req.metric])
    periods, aligned = _align_series(raw_series, decimals=decimals, clamp_non_negative=True)
    return {
        "provider": "ssi",
        "actual_provider": "ssi",
        "source_label": "SSI FastConnect Data API",
        "source_url": "https://www.ssi.com.vn/",
        "series_meta": meta_notes,
        "periods": periods,
        "series": aligned,
        "unit": unit,
        "decimals": decimals,
    }


# -------------------- 3. IMF DATAMAPPER API (MIỄN PHÍ, KHÔNG CẦN KEY) --------------------

def _resolve_country(code: str) -> tuple[str, str, str]:
    c = code.strip()
    low = c.lower()
    up = c.upper()
    if low in COUNTRY_META:
        iso3, vi = COUNTRY_META[low]
        return low, iso3, vi
    if up in ISO3_TO_ISO2:
        iso2 = ISO3_TO_ISO2[up]
        return iso2, up, COUNTRY_META[iso2][1]
    return "", up, up


async def _fetch_imf(req: DataFetchRequest, progress_cb) -> dict[str, Any]:
    indicator = (req.indicator or "NGDPD").strip().upper()
    countries = req.countries or ["US", "CN", "JP", "DE", "IN", "GB", "FR", "VN"]
    resolved = [_resolve_country(c) for c in countries]
    iso3_path = "/".join(iso3 for _, iso3, _ in resolved)

    progress_cb(30, f"IMF DataMapper · {indicator}")
    async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
        res = await client.get(f"https://www.imf.org/external/datamapper/api/v1/{indicator}/{iso3_path}")
        res.raise_for_status()
        values_by_country = ((res.json().get("values") or {}).get(indicator)) or {}

    label, def_unit, def_dec = IMF_INDICATOR_LABELS.get(indicator, (indicator, "", 1))
    raw_series: list[dict[str, Any]] = []
    for iso2, iso3, vi_name in resolved:
        cdata = values_by_country.get(iso3) or {}
        pts: dict[str, float] = {}
        for y_str, val in cdata.items():
            if not y_str.isdigit():
                continue
            y = int(y_str)
            if req.start_year <= y <= req.end_year and val is not None:
                pts[y_str] = float(val) * req.scale
        if pts:
            raw_series.append({
                "name": vi_name,
                "icon": f"flag:{iso2}" if iso2 else None,
                "points": pts,
            })

    decimals = req.decimals if req.decimals is not None else def_dec
    periods, aligned = _align_series(raw_series, decimals=decimals, clamp_non_negative=True)
    return {
        "provider": "imf",
        "actual_provider": "imf",
        "source_label": f"IMF World Economic Outlook ({indicator})",
        "source_url": f"https://www.imf.org/external/datamapper/{indicator}",
        "indicator": indicator,
        "indicator_label": label,
        "periods": periods,
        "series": aligned,
        "unit": req.unit or def_unit,
        "decimals": decimals,
    }


# -------------------- 4. WORLD BANK API v2 (MIỄN PHÍ, KHÔNG CẦN KEY) --------------------

async def _fetch_worldbank(req: DataFetchRequest, progress_cb) -> dict[str, Any]:
    indicator = (req.indicator or "NY.GDP.MKTP.CD").strip()
    countries = req.countries or ["US", "CN", "JP", "DE", "IN", "GB", "FR", "VN"]
    resolved = [_resolve_country(c) for c in countries]
    iso3_join = ";".join(iso3 for _, iso3, _ in resolved)

    progress_cb(30, f"World Bank · {indicator}")
    async with httpx.AsyncClient(timeout=35, follow_redirects=True) as client:
        res = await client.get(
            f"https://api.worldbank.org/v2/country/{iso3_join}/indicator/{indicator}",
            params={"date": f"{req.start_year}:{req.end_year}", "format": "json", "per_page": 2000},
        )
        res.raise_for_status()
        body = res.json()
        rows = body[1] if isinstance(body, list) and len(body) > 1 and isinstance(body[1], list) else []

    label, def_unit, def_scale, def_dec = WB_INDICATOR_LABELS.get(indicator, (indicator, "", 1.0, 1))
    mult = def_scale if req.scale == 1.0 else req.scale
    by_iso3: dict[str, dict[str, float]] = {}
    for row in rows:
        iso3 = str(row.get("countryiso3code") or "").upper()
        y_str = str(row.get("date") or "").strip()
        val = row.get("value")
        if iso3 and y_str.isdigit() and val is not None:
            by_iso3.setdefault(iso3, {})[y_str] = float(val) * mult

    raw_series: list[dict[str, Any]] = []
    for iso2, iso3, vi_name in resolved:
        pts = by_iso3.get(iso3) or {}
        if pts:
            raw_series.append({
                "name": vi_name,
                "icon": f"flag:{iso2}" if iso2 else None,
                "points": pts,
            })

    decimals = req.decimals if req.decimals is not None else def_dec
    periods, aligned = _align_series(raw_series, decimals=decimals, clamp_non_negative=True)
    return {
        "provider": "worldbank",
        "actual_provider": "worldbank",
        "source_label": f"World Bank ({indicator})",
        "source_url": f"https://data.worldbank.org/indicator/{indicator}",
        "indicator": indicator,
        "indicator_label": label,
        "periods": periods,
        "series": aligned,
        "unit": req.unit or def_unit,
        "decimals": decimals,
    }


# -------------------- 5. VNSTOCK GEN 6 (CỤC BỘ HOẶC TỰ ĐỘNG FALLBACK SSI TRÊN CI) --------------------

async def _fetch_vnstock(req: DataFetchRequest, progress_cb) -> dict[str, Any]:
    """Dùng Vnstock Gen 6 nếu môi trường có cài `vnstock`; nếu chạy CI chưa đăng nhập thiết bị thì fallback sang SSI."""
    try:
        from vnstock import Market  # type: ignore[import-not-found]
    except Exception:
        if req.fallback_to_ssi:
            progress_cb(12, "Vnstock chưa cài trên runner CI — tự chuyển sang SSI FastConnect")
            result = await _fetch_ssi(req, progress_cb)
            result["provider"] = "vnstock"
            result["actual_provider"] = "ssi (fallback)"
            return result
        raise ValueError(
            "Thư viện vnstock thế hệ 6 chưa được cài trong môi trường này "
            "(hoặc đặt fallback_to_ssi=true để tự động dùng SSI FastConnect)."
        )

    items = _normalize_items(req.symbols or req.series)
    if not items:
        raise ValueError("Cần truyền symbols (vd ['FPT', 'VCB', 'HPG']) cho provider='vnstock'.")
    start = req.start or "2020-01-01"
    end = req.end or dt.date.today().isoformat()

    def _run_sync():
        mkt = Market(req.vnstock_source)
        out = []
        for idx, item in enumerate(items, 1):
            sym = (item.symbol or item.id).upper()
            progress_cb(15 + int(idx / len(items) * 75), f"Vnstock ({req.vnstock_source}) · {sym}")
            df = mkt.equity(sym).ohlcv(start=start, end=end)
            pts: list[tuple[str, float]] = []
            for _, r in df.iterrows():
                d_str = str(r.get("time") or r.get("date") or "")[:10]
                if not d_str:
                    continue
                raw_v = r.get("volume") if req.metric == "volume" else r.get("close")
                try:
                    val = float(raw_v)
                except (TypeError, ValueError):
                    continue
                if req.metric == "close_k" and val > 1000:
                    val /= 1000.0
                val *= item.scale if item.scale is not None else req.scale
                pts.append((d_str, val))
            bucketed = _aggregate_points(pts, req.frequency, req.aggregation)
            if req.metric in {"index_100", "invest_100m"} and bucketed:
                base_v = bucketed[sorted(bucketed)[0]]
                if base_v:
                    bucketed = {k: (v / base_v) * 100.0 for k, v in bucketed.items()}
            out.append({"name": item.name or sym, "color": item.color, "icon": item.icon, "points": bucketed})
        return out

    raw_series = await asyncio.to_thread(_run_sync)
    decimals = req.decimals if req.decimals is not None else 1
    periods, aligned = _align_series(raw_series, decimals=decimals, clamp_non_negative=True)
    return {
        "provider": "vnstock",
        "actual_provider": f"vnstock:{req.vnstock_source}",
        "source_label": f"Vnstock ({req.vnstock_source.upper()})",
        "source_url": "https://vnstocks.com/",
        "periods": periods,
        "series": aligned,
        "unit": req.unit or ("triệu VNĐ (từ 100tr)" if req.metric == "invest_100m" else "nghìn VNĐ"),
        "decimals": decimals,
    }


# -------------------- ENTRYPOINT NHỊP 1 (`mode: "data_fetch"`) --------------------

async def fetch_macro_data(payload: dict[str, Any], job_id: str, progress_cb) -> dict[str, Any]:
    """Nhịp 1 lấy số liệu thật (FRED / SSI / IMF / World Bank / Vnstock), trả manifest.json + draft_data_story."""
    req = DataFetchRequest.model_validate(payload)
    if req.provider == "fred":
        data = await _fetch_fred(req, progress_cb)
    elif req.provider == "ssi":
        data = await _fetch_ssi(req, progress_cb)
    elif req.provider == "imf":
        data = await _fetch_imf(req, progress_cb)
    elif req.provider == "worldbank":
        data = await _fetch_worldbank(req, progress_cb)
    else:
        data = await _fetch_vnstock(req, progress_cb)

    progress_cb(100, f"Hoàn tất lấy dữ liệu {data['actual_provider']}")

    if data.get("query_type") == "search":
        return {
            "job_id": job_id,
            "mode": "data_fetch",
            "source": "data_fetch",
            "action": "data_fetch",
            "fetched_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            **data,
        }

    periods = data["periods"]
    series = data["series"]
    decimals = data["decimals"]
    unit = data["unit"]
    title = req.title or f"Biến động {data.get('indicator_label') or data['actual_provider'].upper()} ({periods[0]}–{periods[-1]})"

    all_vals = [v for s in series for v in s["values"]]
    max_val = max(all_vals, default=0.0)
    if unit == "%" and max_val <= 100.0:
        draft_mode = "percent"
        draft_unit = "%"
    else:
        draft_mode = "absolute"
        draft_unit = "điểm %" if unit == "%" else unit[:24]

    # Tạo sẵn bản nháp JSON chuẩn mode="data_story" để Muse AI chỉ việc thêm notes / chỉnh title rồi render!
    draft_story = {
        "mode": "data_story",
        "title": title[:70],
        "source_label": data["source_label"][:60],
        "source_url": data.get("source_url", ""),
        "show_source": True,
        "style_preset": req.style_preset,
        "data_mode": draft_mode,
        "unit": draft_unit,
        "top_n": min(len(series), 10) if len(series) >= 2 else 2,
        "scale_mode": "auto",
        "decimals": decimals,
        "compact": False,
        "show_rank": False,
        "show_icons": any(bool(s.get("icon")) for s in series),
        "show_grid": True,
        "time_step": 1 if len(periods[0]) == 4 else None,
        "duration": min(30, max(10, len(periods) * 1.2)),
        "hold_end": 1.2,
        "transition_fraction": 1.0,
        "bgm_track": "cinematic",
        "bgm_volume": 0.25,
        "periods": periods,
        "notes": {},
        "note_min_seconds": 2.5,
        "captions": [],
        "series": series,
    }

    leader_start = max(series, key=lambda s: s["values"][0])["name"] if series else ""
    leader_end = max(series, key=lambda s: s["values"][-1])["name"] if series else ""

    return {
        "job_id": job_id,
        "mode": "data_fetch",
        "source": "data_fetch",
        "action": "data_fetch",
        "fetched_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        **data,
        "summary": {
            "periods_count": len(periods),
            "series_count": len(series),
            "first_period": periods[0],
            "last_period": periods[-1],
            "leader_start": leader_start,
            "leader_end": leader_end,
        },
        "draft_data_story": draft_story,
        "editor_note": (
            "Đây là dữ liệu thật từ Nhịp 1. Muse AI đọc draft_data_story, chỉnh title ngắn gọn, "
            "thêm lời bình vào notes theo các mốc biến động nổi bật (vd khủng hoảng, đảo chiều), "
            "chọn icon (flag:/si:/logo:/domain:) nếu cần rồi gửi vào mode='data_story' để xuất MP4."
        ),
    }
