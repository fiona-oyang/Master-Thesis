from __future__ import annotations

"""
Munich main hypothesis tests (H1-H6) and cross-city H3.

Final analytical decisions implemented here
-------------------------------------------
1. Munich H2 uses annual 2025 RE-LETTING apartment listings once per district.
2. Munich H5 uses LISTING counts derived directly from listing-level
   professional_host_dummy in the Q2/Q3 entire-home files. It never uses the
   workbook's old unique-professional-host counts.
3. H5 professional and non-professional intensities therefore refer to
   professional/non-professional entire-home listings per 1,000 dwellings.
4. Asking-rent models use the two-period Q2/Q3 panel and district-clustered SEs.
5. Annual LTR models use one cross-section per district and HC3 SEs.
6. Munich H4 uses distance to Marienplatz.
7. Berlin is loaded only for H3; no Munich geography is used for Berlin.
8. All estimates are associational rather than causal.

Required input files
--------------------
- Chapter 4_housing_availability_Berlin_Munich_Q2_Q3_2025.xlsx
- average Berlin_rents 2025.xlsx
- average Munich_rents_Q2_and_Q3_2025.xlsx
- München_Stadtbezirke.geojson
- Munich_housing_stock_2022_by_district.csv
- Q2_Munich_entire_homes_only.csv
- Q3_Munich_entire_homes_only.csv
- regulation_enforcement_variables_Berlin_Munich_2025.xlsx
"""

import posixpath
import re
import warnings
import zipfile
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

import geopandas as gpd
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy.stats import spearmanr
from shapely.geometry import Point


# ============================================================
# 1. FILES AND CONSTANTS
# ============================================================

HOUSING = Path(
    r"Chapter 4_housing_availability_Berlin_Munich_Q2_Q3_2025.xlsx"
)
BERLIN_RENTS = Path(r"average Berlin_rents 2025.xlsx")
MUNICH_RENTS = Path(r"average Munich_rents_Q2_and_Q3_2025.xlsx")
MUNICH_GEO = Path(r"München_Stadtbezirke.geojson")
MUNICH_STOCK_2022 = Path(r"Munich_housing_stock_2022_by_district.csv")
MUNICH_AIRBNB_Q2 = Path(r"Q2_Munich_entire_homes_only.csv")
MUNICH_AIRBNB_Q3 = Path(r"Q3_Munich_entire_homes_only.csv")
MUNICH_REGULATION = Path(
    r"regulation_enforcement_variables_Berlin_Munich_2025.xlsx"
)

OUT = Path("munich_hypotheses_with_robustness")

# Marienplatz, Munich
CENTRE_LON = 11.5755
CENTRE_LAT = 48.1374

MUNICH_DISTRICT_NUMBER_BY_NAME = {
    "Altstadt-Lehel": 1,
    "Ludwigsvorstadt-Isarvorstadt": 2,
    "Maxvorstadt": 3,
    "Schwabing-West": 4,
    "Au-Haidhausen": 5,
    "Sendling": 6,
    "Sendling-Westpark": 7,
    "Schwanthalerhöhe": 8,
    "Neuhausen-Nymphenburg": 9,
    "Moosach": 10,
    "Milbertshofen-Am Hart": 11,
    "Schwabing-Freimann": 12,
    "Bogenhausen": 13,
    "Berg am Laim": 14,
    "Trudering-Riem": 15,
    "Ramersdorf-Perlach": 16,
    "Obergiesing-Fasangarten": 17,
    "Untergiesing-Harlaching": 18,
    "Thalkirchen-Obersendling-Forstenried-Fürstenried-Solln": 19,
    "Hadern": 20,
    "Pasing-Obermenzing": 21,
    "Aubing-Lochhausen-Langwied": 22,
    "Allach-Untermenzing": 23,
    "Feldmoching-Hasenbergl": 24,
    "Laim": 25,
}

MUNICH_DISTRICT_ALIASES = {
    "Tudering-Riem": "Trudering-Riem",
    "Obergiesing": "Obergiesing-Fasangarten",
}

REGULATION_PROXY_COLUMNS = [
    "STR returned per 1,000 dwellings",
    "Total returned per 1,000 dwellings",
    "New suspected vacancy WE per 1,000 dwellings",
]


# ============================================================
# 2. XML-SAFE XLSX READER
# ============================================================

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PNS = "http://schemas.openxmlformats.org/package/2006/relationships"


def _col_index(reference: str) -> int:
    match = re.match(r"[A-Z]+", reference.upper())
    if match is None:
        raise ValueError(f"Invalid Excel reference: {reference}")
    value = 0
    for character in match.group():
        value = value * 26 + ord(character) - 64
    return value - 1


@lru_cache(maxsize=None)
def _read_xlsx(path_text: str, sheet: str, header: int = 0) -> pd.DataFrame:
    """Read cached worksheet values without opening xl/styles.xml."""
    path = Path(path_text)
    if not path.exists():
        raise FileNotFoundError(f"Missing file: {path.resolve()}")

    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as error:
        raise ValueError(f"Not a valid XLSX archive: {path}") from error

    with archive:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = [
                "".join(node.text or "" for node in item.iter(f"{{{NS}}}t"))
                for item in root.iter(f"{{{NS}}}si")
            ]

        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        sheets = [
            (node.attrib["name"], node.attrib[f"{{{RNS}}}id"])
            for node in workbook.iter(f"{{{NS}}}sheet")
        ]
        selected = next((item for item in sheets if item[0] == sheet), None)
        if selected is None:
            selected = next(
                (item for item in sheets if item[0].strip() == sheet.strip()),
                None,
            )
        if selected is None:
            raise KeyError(
                f"Worksheet {sheet!r} not found in {path.name}. "
                f"Available: {[name for name, _ in sheets]}"
            )

        relationships = ET.fromstring(
            archive.read("xl/_rels/workbook.xml.rels")
        )
        targets = {
            node.attrib["Id"]: node.attrib["Target"]
            for node in relationships.iter(f"{{{PNS}}}Relationship")
        }
        target = targets[selected[1]]
        worksheet_path = (
            target.lstrip("/")
            if target.startswith("/")
            else target
            if target.startswith("xl/")
            else posixpath.normpath(posixpath.join("xl", target))
        )
        worksheet = ET.fromstring(archive.read(worksheet_path))

    rows: dict[int, dict[int, object]] = {}
    maximum_column = -1

    for row in worksheet.iter(f"{{{NS}}}row"):
        row_number = int(row.attrib["r"])
        values: dict[int, object] = {}

        for cell in row.findall(f"{{{NS}}}c"):
            column = _col_index(cell.attrib["r"])
            cell_type = cell.attrib.get("t")

            if cell_type == "inlineStr":
                node = cell.find(f"{{{NS}}}is")
                value = (
                    "".join(
                        text.text or ""
                        for text in node.iter(f"{{{NS}}}t")
                    )
                    if node is not None
                    else None
                )
            else:
                node = cell.find(f"{{{NS}}}v")
                if node is None or node.text is None:
                    value = None
                elif cell_type == "s":
                    value = shared[int(node.text)]
                elif cell_type == "b":
                    value = node.text == "1"
                else:
                    try:
                        value = float(node.text)
                        if value.is_integer():
                            value = int(value)
                    except ValueError:
                        value = node.text

            if value not in (None, ""):
                values[column] = value
                maximum_column = max(maximum_column, column)

        if values:
            rows[row_number] = values

    header_row = header + 1
    if header_row not in rows:
        raise ValueError(
            f"Header row {header_row} is empty in worksheet {sheet!r}."
        )

    names: list[str] = []
    seen: dict[str, int] = {}
    for column in range(maximum_column + 1):
        name = str(
            rows[header_row].get(column, f"Unnamed: {column}")
        ).replace("\xa0", " ").strip()
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name}.{seen[name] - 1}")

    values = [
        [rows[row].get(column) for column in range(maximum_column + 1)]
        for row in sorted(rows)
        if row > header_row
    ]

    return (
        pd.DataFrame(values, columns=names)
        .dropna(how="all")
        .dropna(axis=1, how="all")
    )


def read_xlsx(path: Path, sheet: str, header: int = 0) -> pd.DataFrame:
    return _read_xlsx(str(path), sheet, header).copy()


# ============================================================
# 3. GENERAL HELPERS
# ============================================================


def numeric(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")

    def convert(value: object) -> float:
        if value is None or pd.isna(value):
            return np.nan
        text = (
            str(value)
            .strip()
            .replace("\xa0", "")
            .replace("€", "")
            .replace("%", "")
            .replace(" ", "")
        )
        if text in {"", "-", "–", "—", "nan", "None", "n.e.", "n.e"}:
            return np.nan
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        elif text.count(".") > 1:
            text = text.replace(".", "")
        return pd.to_numeric(text, errors="coerce")

    return series.map(convert)


def clean_name(series: pd.Series) -> pd.Series:
    return (
        series.astype(str)
        .str.replace("\xa0", " ", regex=False)
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )


def _normalized(value: object) -> str:
    return re.sub(r"\W+", "", str(value).casefold())


def pick(data: pd.DataFrame, *candidates: str) -> str:
    lookup = {_normalized(column): column for column in data.columns}
    for candidate in candidates:
        key = _normalized(candidate)
        if key in lookup:
            return lookup[key]
    raise KeyError(
        f"None of {candidates} was found. Available columns: "
        f"{list(data.columns)}"
    )


def weighted_mean(values: pd.Series, weights: pd.Series) -> float:
    valid = values.notna() & weights.notna() & (weights > 0)
    if not valid.any():
        return np.nan
    return float(np.average(values[valid], weights=weights[valid]))


def fit(formula: str, data: pd.DataFrame, cluster: str | None = None):
    """Clustered SEs for two-period panels; HC3 for cross-sections."""
    sample = data.reset_index(drop=True).copy()
    specification = smf.ols(formula, data=sample, missing="drop")

    if cluster is None:
        return specification.fit(cov_type="HC3")

    used = specification.data.row_labels
    groups = sample.loc[used, cluster]
    if groups.nunique() < 2:
        raise ValueError(f"Fewer than two clusters remain for: {formula}")

    return specification.fit(
        cov_type="cluster",
        cov_kwds={"groups": groups},
    )


def add_coefficient(
    results: list[dict],
    models: dict,
    *,
    hypothesis: str,
    role: str,
    model_id: str,
    outcome: str,
    sample: str,
    stock_basis: str,
    specification: str,
    model,
    term: str,
    expected: str,
    note: str = "",
) -> None:
    interval = model.conf_int().loc[term]
    results.append(
        {
            "hypothesis": hypothesis,
            "role": role,
            "model_id": model_id,
            "outcome": outcome,
            "sample": sample,
            "stock_basis": stock_basis,
            "specification": specification,
            "term": term,
            "coefficient": model.params[term],
            "std_error": model.bse[term],
            "p_value": model.pvalues[term],
            "ci_low": interval.iloc[0],
            "ci_high": interval.iloc[1],
            "r_squared": model.rsquared,
            "n": int(model.nobs),
            "expected_direction": expected,
            "note": note,
        }
    )
    models[model_id] = model


def add_wald(
    results: list[dict],
    models: dict,
    *,
    hypothesis: str,
    role: str,
    model_id: str,
    outcome: str,
    stock_basis: str,
    specification: str,
    model,
    professional_term: str,
    nonprofessional_term: str,
    expected: str,
    note: str = "",
) -> None:
    test = model.wald_test(
        f"{professional_term} = {nonprofessional_term}",
        scalar=True,
    )
    results.append(
        {
            "hypothesis": hypothesis,
            "role": role,
            "model_id": model_id,
            "outcome": outcome,
            "sample": "Munich",
            "stock_basis": stock_basis,
            "specification": specification,
            "term": f"{professional_term} - {nonprofessional_term}",
            "coefficient": (
                model.params[professional_term]
                - model.params[nonprofessional_term]
            ),
            "std_error": np.nan,
            "p_value": float(test.pvalue),
            "ci_low": np.nan,
            "ci_high": np.nan,
            "r_squared": model.rsquared,
            "n": int(model.nobs),
            "expected_direction": expected,
            "note": note,
        }
    )
    models[model_id] = model


def add_spearman(
    results: list[dict],
    *,
    hypothesis: str,
    model_id: str,
    outcome: str,
    x: pd.Series,
    y: pd.Series,
    expected: str,
    note: str,
) -> None:
    valid = x.notna() & y.notna()
    if valid.sum() < 3:
        return
    rho, p_value = spearmanr(x[valid], y[valid])
    results.append(
        {
            "hypothesis": hypothesis,
            "role": "Robustness",
            "model_id": model_id,
            "outcome": outcome,
            "sample": "Munich",
            "stock_basis": "2025",
            "specification": "Spearman rank correlation",
            "term": "Spearman rho",
            "coefficient": rho,
            "std_error": np.nan,
            "p_value": p_value,
            "ci_low": np.nan,
            "ci_high": np.nan,
            "r_squared": np.nan,
            "n": int(valid.sum()),
            "expected_direction": expected,
            "note": note,
        }
    )


def leave_one_out(
    data: pd.DataFrame,
    formula: str,
    term: str,
    cluster: str | None,
    label: str,
) -> pd.DataFrame:
    rows: list[dict] = []
    for unit in sorted(data["unit"].dropna().unique()):
        reduced = data[data["unit"].ne(unit)].copy()
        try:
            model = fit(formula, reduced, cluster)
            rows.append(
                {
                    "model": label,
                    "excluded_district": unit,
                    "coefficient": model.params.get(term, np.nan),
                    "p_value": model.pvalues.get(term, np.nan),
                    "n": int(model.nobs),
                }
            )
        except Exception as error:
            rows.append(
                {
                    "model": label,
                    "excluded_district": unit,
                    "coefficient": np.nan,
                    "p_value": np.nan,
                    "n": np.nan,
                    "error": str(error),
                }
            )
    return pd.DataFrame(rows)


# ============================================================
# 4. H5 PROFESSIONAL-LISTING CONSTRUCTION FROM RAW LISTINGS
# ============================================================


def _clean_munich_district_name(value: object) -> str:
    text = str(value).replace("\xa0", " ").strip()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"^\s*\d{1,2}\s*[-.:]?\s*", "", text)
    return MUNICH_DISTRICT_ALIASES.get(text, text)


def _district_series_from_raw_munich(raw: pd.DataFrame, path: Path) -> pd.Series:
    """Choose a district field only if every non-empty value maps to Munich."""
    candidates = [column for column in ["quarter", "district", "District"] if column in raw.columns]
    if not candidates:
        raise KeyError(
            f"No district field ('quarter'/'district') found in {path}. "
            f"Available columns: {list(raw.columns)}"
        )

    diagnostics: list[str] = []
    for column in candidates:
        cleaned = raw[column].map(_clean_munich_district_name)
        nonempty = cleaned[~cleaned.isin(["", "nan", "None"])]
        mapped = nonempty.map(MUNICH_DISTRICT_NUMBER_BY_NAME)
        diagnostics.append(
            f"{column}: {mapped.notna().sum()}/{len(nonempty)} recognized"
        )
        if len(nonempty) > 0 and mapped.notna().all():
            return cleaned

    raise ValueError(
        f"No district column in {path} maps cleanly to Munich's 25 districts. "
        + " | ".join(diagnostics)
    )


@lru_cache(maxsize=2)
def munich_professional_listing_counts(path_text: str, suffix: str) -> pd.DataFrame:
    """
    Count professional and non-professional entire-home LISTING RECORDS.

    The processed Munich entire-home files do not contain a genuine Airbnb
    listing identifier. Therefore, no synthetic row number is treated as an
    Airbnb ID and no attempt is made to deduplicate observations by an
    invented identifier. Each row in the snapshot file is treated as one
    listing record, which is consistent with how these entire-home files were
    constructed by filtering the original snapshot data.

    professional_host_dummy is a listing-level classification of the host;
    H5 therefore counts rows by district and professional status.
    """
    path = Path(path_text)
    if not path.exists():
        raise FileNotFoundError(f"Missing Munich Airbnb file: {path.resolve()}")

    raw = pd.read_csv(path, low_memory=False)
    raw.columns = [str(column).strip() for column in raw.columns]

    professional_column = pick(raw, "professional_host_dummy")

    # These files should already contain only entire homes. If room_type is
    # present, verify/filter explicitly rather than relying on the filename.
    if "room_type" in raw.columns:
        raw = raw[
            raw["room_type"]
            .astype(str)
            .str.strip()
            .str.casefold()
            .eq("entire home/apt")
        ].copy()

    if raw.empty:
        raise ValueError(f"No entire-home listing records remain in {path.name}.")

    raw["district_name"] = _district_series_from_raw_munich(raw, path)
    raw["district_no"] = raw["district_name"].map(
        MUNICH_DISTRICT_NUMBER_BY_NAME
    )

    if raw["district_no"].isna().any():
        bad = sorted(
            raw.loc[raw["district_no"].isna(), "district_name"]
            .dropna()
            .unique()
            .tolist()
        )
        raise ValueError(
            f"Unmatched Munich district names in {path.name}: {bad}"
        )

    raw["professional_binary"] = numeric(raw[professional_column])
    invalid_status = raw[
        raw["professional_binary"].isna()
        | ~raw["professional_binary"].isin([0, 1])
    ]
    if not invalid_status.empty:
        raise ValueError(
            "professional_host_dummy contains missing or non-binary values in "
            f"{path.name}. Rows affected: {len(invalid_status)}"
        )

    raw["professional_binary"] = raw["professional_binary"].astype(int)

    # No genuine listing ID exists in these processed files. Each row is one
    # listing record in the corresponding Inside Airbnb snapshot. Count rows.
    grouped = (
        raw.groupby(["district_no", "professional_binary"])
        .size()
        .unstack(fill_value=0)
        .reindex(index=range(1, 26), fill_value=0)
    )

    if 0 not in grouped.columns:
        grouped[0] = 0
    if 1 not in grouped.columns:
        grouped[1] = 0

    result = (
        grouped[[1, 0]]
        .reset_index()
        .rename(
            columns={
                1: f"professional_{suffix}",
                0: f"nonprofessional_{suffix}",
            }
        )
    )
    result[f"h5_total_{suffix}"] = (
        result[f"professional_{suffix}"]
        + result[f"nonprofessional_{suffix}"]
    )

    # Identity check within the same row-based listing universe.
    counted_rows = int(result[f"h5_total_{suffix}"].sum())
    if counted_rows != len(raw):
        raise RuntimeError(
            f"H5 row-count identity failed for {path.name}: "
            f"counted {counted_rows}, expected {len(raw)}."
        )

    print(
        f"{path.name}: H5 counted {len(raw):,} entire-home listing records; "
        f"professional = {int(result[f'professional_{suffix}'].sum()):,}, "
        f"non-professional = {int(result[f'nonprofessional_{suffix}'].sum()):,}."
    )

    return result


@lru_cache(maxsize=1)
def munich_h5_listing_counts() -> pd.DataFrame:
    q2 = munich_professional_listing_counts(str(MUNICH_AIRBNB_Q2), "q2")
    q3 = munich_professional_listing_counts(str(MUNICH_AIRBNB_Q3), "q3")
    result = q2.merge(q3, on="district_no", how="outer", validate="one_to_one")
    if len(result) != 25:
        raise ValueError(f"Expected 25 Munich H5 district rows; found {len(result)}.")
    return result


# ============================================================
# 5. SOURCE DATA
# ============================================================


@lru_cache(maxsize=None)
def housing_source(city: str) -> pd.DataFrame:
    data = read_xlsx(HOUSING, city, header=3)
    data.columns = [str(column).strip() for column in data.columns]
    data = data[
        data[pick(data, "City")].astype(str).str.strip().eq(city)
    ].copy()

    if city == "Munich":
        unit_column = pick(data, "District")
        district_column = unit_column
        stock_column = pick(data, "Housing Stock 2025")
        ltr_column = pick(
            data,
            "Rental listings of re-letting apartments 2025",
        )
    elif city == "Berlin":
        unit_column = pick(data, "Ortsteil")
        district_column = pick(data, "District")
        stock_column = pick(data, "Housing stock 2025")
        ltr_column = pick(data, "Rental listings 2025")
    else:
        raise ValueError(f"Unsupported city: {city}")

    data["unit"] = clean_name(data[unit_column])
    data["district"] = clean_name(data[district_column])

    if city == "Munich":
        data["district_no"] = pd.to_numeric(
            data["unit"].str.extract(r"^(\d{2})", expand=False),
            errors="coerce",
        )
        data = data[data["district_no"].between(1, 25)].copy()
    else:
        data["district_no"] = np.nan

    columns = {
        "stock_2025": stock_column,
        "ltr": ltr_column,
        "total_q2": pick(data, "Number of Airbnb listings in June 2025"),
        "total_q3": pick(data, "Number of Airbnb listings in September 2025"),
    }
    for new_name, old_name in columns.items():
        data[new_name] = numeric(data[old_name])

    if city == "Munich":
        if data["district_no"].duplicated().any():
            raise ValueError("Duplicate Munich district rows in housing workbook.")

        # Correct H5 source: listing-level professional_host_dummy.
        h5 = munich_h5_listing_counts()
        data = data.merge(h5, on="district_no", how="left", validate="one_to_one")

        h5_columns = [
            "professional_q2",
            "nonprofessional_q2",
            "h5_total_q2",
            "professional_q3",
            "nonprofessional_q3",
            "h5_total_q3",
        ]
        if data[h5_columns].isna().any().any():
            raise ValueError("Corrected Munich H5 listing counts do not match all districts.")

        # 2022 stock sensitivity.
        old_stock = pd.read_csv(MUNICH_STOCK_2022, encoding="utf-8-sig")
        old_stock["district_no"] = numeric(
            old_stock[pick(old_stock, "District number")]
        )
        old_stock["stock_2022"] = numeric(
            old_stock[pick(old_stock, "Housing stock 2022")]
        )
        if old_stock["district_no"].duplicated().any():
            raise ValueError("Duplicate district numbers in Munich 2022 stock file.")
        data = data.merge(
            old_stock[["district_no", "stock_2022"]],
            on="district_no",
            how="left",
            validate="one_to_one",
        )
    else:
        # Berlin enters only H3. Professional-status variables are not used there.
        data["stock_2022"] = np.nan
        data["professional_q2"] = np.nan
        data["nonprofessional_q2"] = np.nan
        data["h5_total_q2"] = np.nan
        data["professional_q3"] = np.nan
        data["nonprofessional_q3"] = np.nan
        data["h5_total_q3"] = np.nan

    data = data[
        data["unit"].notna()
        & data["stock_2025"].notna()
        & data["total_q2"].notna()
        & data["total_q3"].notna()
    ].copy()

    if city == "Munich":
        if len(data) != 25:
            raise ValueError(f"Expected 25 Munich districts; found {len(data)}.")
        if data["stock_2022"].isna().any():
            raise ValueError("The 2022 stock does not match all Munich districts.")

    return data[
        [
            "unit",
            "district",
            "district_no",
            "stock_2025",
            "stock_2022",
            "ltr",
            "total_q2",
            "total_q3",
            "professional_q2",
            "nonprofessional_q2",
            "h5_total_q2",
            "professional_q3",
            "nonprofessional_q3",
            "h5_total_q3",
        ]
    ].copy()


@lru_cache(maxsize=None)
def rent_source(city: str) -> pd.DataFrame:
    if city == "Munich":
        q2 = read_xlsx(MUNICH_RENTS, "Q2 2025_district level")
        q3 = read_xlsx(MUNICH_RENTS, "Q3 2025_district level")
        q2_data = pd.DataFrame(
            {
                "district_no": numeric(
                    q2[pick(q2, "district no.", "district no", "district_no")]
                ),
                "rent_q2": numeric(
                    q2[
                        pick(
                            q2,
                            "avg_cold_rent_sqm in € of apartments",
                            "avg_cold_rent_sqm in €",
                        )
                    ]
                ),
            }
        )
        q3_data = pd.DataFrame(
            {
                "district_no": numeric(
                    q3[pick(q3, "district no.", "district no", "district_no")]
                ),
                "rent_q3": numeric(
                    q3[
                        pick(
                            q3,
                            "avg_cold_rent_sqm in €",
                            "avg_cold_rent_sqm in € of apartments",
                        )
                    ]
                ),
            }
        )
        q2_data = q2_data[q2_data["district_no"].between(1, 25)].copy()
        q3_data = q3_data[q3_data["district_no"].between(1, 25)].copy()
        if q2_data["district_no"].duplicated().any() or q3_data["district_no"].duplicated().any():
            raise ValueError("Duplicate Munich district rows in asking-rent workbook.")
        return q2_data.merge(
            q3_data,
            on="district_no",
            how="outer",
            validate="one_to_one",
        )

    if city != "Berlin":
        raise ValueError(f"Unsupported city: {city}")

    q2 = read_xlsx(BERLIN_RENTS, "Q2 2025_Ortsteil level")
    q3 = read_xlsx(BERLIN_RENTS, "Q3 2025_Ortsteil level ")
    q2_data = pd.DataFrame(
        {
            "unit": clean_name(q2[pick(q2, "Ortsteil")]),
            "rent_q2": numeric(
                q2[
                    pick(
                        q2,
                        "avg_cold_rent_sqm of apartments in €",
                        "avg_cold_rent_sqm in €",
                    )
                ]
            ),
        }
    )
    q3_data = pd.DataFrame(
        {
            "unit": clean_name(q3[pick(q3, "Ortsteil")]),
            "rent_q3": numeric(
                q3[
                    pick(
                        q3,
                        "avg_cold_rent_sqm of apartments in €",
                        "avg_cold_rent_sqm in €",
                    )
                ]
            ),
        }
    )
    q2_data = q2_data[q2_data["unit"].notna()].drop_duplicates("unit")
    q3_data = q3_data[q3_data["unit"].notna()].drop_duplicates("unit")
    return q2_data.merge(q3_data, on="unit", how="outer", validate="one_to_one")


def base_data(
    city: str,
    stock_basis: str = "2025",
    berlin_level: str = "Ortsteil",
) -> pd.DataFrame:
    source = housing_source(city)
    rents = rent_source(city)
    merge_key = "district_no" if city == "Munich" else "unit"
    data = source.merge(rents, on=merge_key, how="left")

    if stock_basis not in {"2025", "2022"}:
        raise ValueError(f"Unsupported stock basis: {stock_basis}")
    if city == "Berlin" and stock_basis == "2022":
        raise ValueError("Berlin 2022 stock is not used in this Munich/H3 script.")

    data["stock"] = (
        data["stock_2022"] if stock_basis == "2022" else data["stock_2025"]
    )

    # Berlin is aggregated only for the harmonized H3 district robustness.
    if city == "Berlin" and berlin_level == "District":
        records: list[dict] = []
        for district, group in data.groupby("district", dropna=False):
            records.append(
                {
                    "unit": district,
                    "district": district,
                    "district_no": np.nan,
                    "stock": group["stock"].sum(min_count=1),
                    "stock_2025": group["stock_2025"].sum(min_count=1),
                    "stock_2022": np.nan,
                    "ltr": group["ltr"].sum(min_count=1),
                    "total_q2": group["total_q2"].sum(min_count=1),
                    "total_q3": group["total_q3"].sum(min_count=1),
                    "professional_q2": np.nan,
                    "nonprofessional_q2": np.nan,
                    "h5_total_q2": np.nan,
                    "professional_q3": np.nan,
                    "nonprofessional_q3": np.nan,
                    "h5_total_q3": np.nan,
                    "rent_q2": weighted_mean(group["rent_q2"], group["stock"]),
                    "rent_q3": weighted_mean(group["rent_q3"], group["stock"]),
                }
            )
        data = pd.DataFrame(records)

    data["city"] = city
    data["stock_basis"] = stock_basis

    invalid = data[data["stock"].isna() | data["stock"].le(0)]
    if not invalid.empty:
        if city == "Berlin":
            warnings.warn(
                "The following Berlin units have missing/non-positive stock and are excluded from H3:\n"
                + invalid[["unit", "stock"]].to_string(index=False)
            )
            data = data[data["stock"].notna() & data["stock"].gt(0)].copy()
        else:
            raise ValueError(
                f"Invalid Munich {stock_basis} stock:\n"
                + invalid[["unit", "stock"]].to_string(index=False)
            )

    return data


def panel_data(
    city: str,
    stock_basis: str = "2025",
    berlin_level: str = "Ortsteil",
) -> pd.DataFrame:
    base = base_data(city, stock_basis, berlin_level)
    periods: list[pd.DataFrame] = []

    for period, suffix in [("Q2_2025", "q2"), ("Q3_2025", "q3")]:
        current = base.copy()
        current["period"] = period
        current["asking_rent"] = current[f"rent_{suffix}"]

        # Main Airbnb exposure used by H1/H2/H3/H4/H6: workbook total listings.
        current["total"] = current[f"total_{suffix}"]
        current["airbnb_intensity"] = current["total"] / current["stock"] * 1000
        current["log_airbnb_intensity"] = np.log1p(current["airbnb_intensity"])

        # H5 uses a separate, internally consistent entire-home listing universe.
        current["professional"] = current[f"professional_{suffix}"]
        current["nonprofessional"] = current[f"nonprofessional_{suffix}"]
        current["h5_total"] = current[f"h5_total_{suffix}"]
        current["professional_intensity"] = (
            current["professional"] / current["stock"] * 1000
        )
        current["nonprofessional_intensity"] = (
            current["nonprofessional"] / current["stock"] * 1000
        )
        current["h5_total_intensity"] = (
            current["h5_total"] / current["stock"] * 1000
        )
        current["professional_share"] = np.where(
            current["h5_total"].gt(0),
            current["professional"] / current["h5_total"],
            np.nan,
        )
        periods.append(current)

    panel = pd.concat(periods, ignore_index=True)
    panel["unit_id"] = panel["city"] + "|" + panel["unit"]

    if city == "Munich":
        invalid_h5 = panel[
            panel["professional"].lt(0)
            | panel["nonprofessional"].lt(0)
            | ~np.isclose(
                panel["professional"] + panel["nonprofessional"],
                panel["h5_total"],
                rtol=0,
                atol=0,
                equal_nan=False,
            )
        ]
        if not invalid_h5.empty:
            raise ValueError(
                "Munich H5 professional/non-professional listing identity failed:\n"
                + invalid_h5[
                    ["unit", "period", "professional", "nonprofessional", "h5_total"]
                ].to_string(index=False)
            )

    return panel.replace([np.inf, -np.inf], np.nan)


def annual_data(panel: pd.DataFrame) -> pd.DataFrame:
    keys = [
        "city",
        "unit",
        "unit_id",
        "district",
        "district_no",
        "stock_basis",
    ]
    static = panel.groupby(keys, dropna=False, as_index=False).agg(
        stock=("stock", "first"),
        stock_2025=("stock_2025", "first"),
        stock_2022=("stock_2022", "first"),
        ltr=("ltr", "first"),
    )

    period_frames: list[pd.DataFrame] = []
    for period, suffix in [("Q2_2025", "q2"), ("Q3_2025", "q3")]:
        columns = [
            "total",
            "airbnb_intensity",
            "professional",
            "nonprofessional",
            "h5_total",
            "professional_intensity",
            "nonprofessional_intensity",
            "h5_total_intensity",
            "professional_share",
        ]
        current = panel[panel["period"].eq(period)][keys + columns].copy()
        current = current.rename(
            columns={column: f"{column}_{suffix}" for column in columns}
        )
        period_frames.append(current)

    annual = static.merge(
        period_frames[0], on=keys, validate="one_to_one"
    ).merge(
        period_frames[1], on=keys, validate="one_to_one"
    )

    for variable in [
        "total",
        "airbnb_intensity",
        "professional",
        "nonprofessional",
        "h5_total",
        "professional_intensity",
        "nonprofessional_intensity",
        "h5_total_intensity",
        "professional_share",
    ]:
        annual[variable] = annual[
            [f"{variable}_q2", f"{variable}_q3"]
        ].mean(axis=1)

    annual["ltr_per_1000"] = annual["ltr"] / annual["stock"] * 1000
    annual["ltr_100"] = annual["ltr"] / 100
    annual["airbnb_count_100"] = annual["total"] / 100
    annual["professional_count_100"] = annual["professional"] / 100
    annual["nonprofessional_count_100"] = annual["nonprofessional"] / 100
    annual["stock_10000"] = annual["stock"] / 10000

    return annual.replace([np.inf, -np.inf], np.nan)


def pooled(berlin: pd.DataFrame, munich: pd.DataFrame) -> pd.DataFrame:
    data = pd.concat([berlin, munich], ignore_index=True)
    data["city"] = pd.Categorical(
        data["city"], categories=["Berlin", "Munich"]
    )
    return data


# ============================================================
# 6. MUNICH GEOGRAPHY FOR H4
# ============================================================


@lru_cache(maxsize=1)
def munich_geography() -> pd.DataFrame:
    if not MUNICH_GEO.exists():
        raise FileNotFoundError(f"Missing Munich GeoJSON: {MUNICH_GEO.resolve()}")

    geometry = gpd.read_file(MUNICH_GEO)
    if geometry.crs is None:
        raise ValueError("Munich district GeoJSON has no CRS.")
    geometry["district_no"] = pd.to_numeric(
        geometry[pick(geometry, "sb_nummer")], errors="coerce"
    )
    geometry = geometry[
        geometry["district_no"].between(1, 25)
    ].copy()
    geometry = geometry.dissolve("district_no", as_index=False).to_crs(25832)

    centre = (
        gpd.GeoSeries([Point(CENTRE_LON, CENTRE_LAT)], crs=4326)
        .to_crs(25832)
        .iloc[0]
    )

    geometry["distance_km"] = geometry.geometry.centroid.distance(centre) / 1000
    geometry["area_km2"] = geometry.geometry.area / 1_000_000

    lower, upper = geometry["distance_km"].quantile([0.25, 0.75])
    geometry["regime"] = np.select(
        [
            geometry["distance_km"].le(lower),
            geometry["distance_km"].ge(upper),
        ],
        ["central", "peripheral"],
        default="middle",
    )

    if len(geometry) != 25:
        raise ValueError(f"Expected 25 Munich district geometries; found {len(geometry)}.")

    return geometry[["district_no", "distance_km", "area_km2", "regime"]].copy()


def add_geography(data: pd.DataFrame) -> pd.DataFrame:
    result = data.merge(
        munich_geography(), on="district_no", how="left", validate="many_to_one"
    )
    if result[["distance_km", "area_km2", "regime"]].isna().any().any():
        raise ValueError("Munich geography did not match all model observations.")
    result["airbnb_c"] = result["airbnb_intensity"] - result["airbnb_intensity"].mean()
    result["distance_c"] = result["distance_km"] - result["distance_km"].mean()
    result["airbnb_density_km2"] = result["total"] / result["area_km2"]
    result["density_c"] = (
        result["airbnb_density_km2"] - result["airbnb_density_km2"].mean()
    )
    return result


# ============================================================
# 7. H1: MUNICH
# ============================================================


def run_h1(
    results: list[dict],
    models: dict,
    panel_2025: pd.DataFrame,
    panel_2022: pd.DataFrame,
    loo_tables: list[pd.DataFrame],
) -> None:
    main = fit(
        "asking_rent ~ airbnb_intensity + C(period)",
        panel_2025,
        cluster="unit_id",
    )
    add_coefficient(
        results,
        models,
        hypothesis="H1",
        role="Main",
        model_id="H1_Munich_panel",
        outcome="Asking rent €/m²",
        sample="Munich",
        stock_basis="2025",
        specification="Two-quarter OLS, period FE, district-clustered SE",
        model=main,
        term="airbnb_intensity",
        expected="positive",
    )

    log_model = fit(
        "asking_rent ~ log_airbnb_intensity + C(period)",
        panel_2025,
        cluster="unit_id",
    )
    add_coefficient(
        results,
        models,
        hypothesis="H1",
        role="Robustness",
        model_id="H1_Munich_log",
        outcome="Asking rent €/m²",
        sample="Munich",
        stock_basis="2025",
        specification="Log(1 + Airbnb intensity), period FE",
        model=log_model,
        term="log_airbnb_intensity",
        expected="positive",
    )

    for period in ["Q2_2025", "Q3_2025"]:
        quarter = panel_2025[panel_2025["period"].eq(period)]
        model = fit("asking_rent ~ airbnb_intensity", quarter)
        add_coefficient(
            results,
            models,
            hypothesis="H1",
            role="Robustness",
            model_id=f"H1_Munich_{period}",
            outcome="Asking rent €/m²",
            sample=f"Munich, {period}",
            stock_basis="2025",
            specification="Quarter-specific OLS with HC3 SE",
            model=model,
            term="airbnb_intensity",
            expected="positive",
        )
        add_spearman(
            results,
            hypothesis="H1",
            model_id=f"H1_Munich_{period}_Spearman",
            outcome="Asking rent €/m²",
            x=quarter["airbnb_intensity"],
            y=quarter["asking_rent"],
            expected="positive",
            note="Non-parametric outlier-robust check.",
        )

    wide = panel_2025.pivot(
        index="unit",
        columns="period",
        values=["asking_rent", "airbnb_intensity"],
    )
    wide.columns = [f"{variable}_{period}" for variable, period in wide.columns]
    wide = wide.reset_index()
    wide["delta_rent"] = wide["asking_rent_Q3_2025"] - wide["asking_rent_Q2_2025"]
    wide["delta_airbnb"] = (
        wide["airbnb_intensity_Q3_2025"] - wide["airbnb_intensity_Q2_2025"]
    )
    difference = fit("delta_rent ~ delta_airbnb", wide)
    add_coefficient(
        results,
        models,
        hypothesis="H1",
        role="Robustness",
        model_id="H1_Munich_first_difference",
        outcome="Q3–Q2 change in asking rent",
        sample="Munich",
        stock_basis="2025",
        specification="First-difference OLS with HC3 SE",
        model=difference,
        term="delta_airbnb",
        expected="positive",
    )

    stock_sensitivity = fit(
        "asking_rent ~ airbnb_intensity + C(period)",
        panel_2022,
        cluster="unit_id",
    )
    add_coefficient(
        results,
        models,
        hypothesis="H1",
        role="Sensitivity",
        model_id="H1_Munich_stock2022",
        outcome="Asking rent €/m²",
        sample="Munich",
        stock_basis="2022",
        specification="Main model recalculated with original 2022 stock",
        model=stock_sensitivity,
        term="airbnb_intensity",
        expected="positive",
    )

    loo_tables.append(
        leave_one_out(
            panel_2025,
            "asking_rent ~ airbnb_intensity + C(period)",
            "airbnb_intensity",
            "unit_id",
            "H1 main",
        )
    )


# ============================================================
# 8. H2: MUNICH
# ============================================================


def run_h2(
    results: list[dict],
    models: dict,
    annual_2025: pd.DataFrame,
    annual_2022: pd.DataFrame,
    loo_tables: list[pd.DataFrame],
) -> None:
    main = fit("ltr_per_1000 ~ airbnb_intensity", annual_2025)
    add_coefficient(
        results,
        models,
        hypothesis="H2",
        role="Main",
        model_id="H2_Munich_rate",
        outcome="LTR listings per 1,000 dwellings",
        sample="Munich",
        stock_basis="2025",
        specification="Annual re-letting listings on mean June-September Airbnb intensity",
        model=main,
        term="airbnb_intensity",
        expected="negative",
        note="The annual re-letting outcome is used once per district.",
    )

    for suffix, label in [("q2", "June"), ("q3", "September")]:
        model = fit(f"ltr_per_1000 ~ airbnb_intensity_{suffix}", annual_2025)
        add_coefficient(
            results,
            models,
            hypothesis="H2",
            role="Robustness",
            model_id=f"H2_Munich_{suffix}_exposure",
            outcome="LTR listings per 1,000 dwellings",
            sample="Munich",
            stock_basis="2025",
            specification=f"Annual re-letting rate using {label} Airbnb exposure",
            model=model,
            term=f"airbnb_intensity_{suffix}",
            expected="negative",
        )

    raw = fit("ltr_100 ~ airbnb_count_100 + stock_10000", annual_2025)
    add_coefficient(
        results,
        models,
        hypothesis="H2",
        role="Robustness",
        model_id="H2_Munich_raw_counts",
        outcome="LTR listings, hundreds",
        sample="Munich",
        stock_basis="2025",
        specification="Raw counts with housing-stock control",
        model=raw,
        term="airbnb_count_100",
        expected="negative",
        note="Avoids using the same housing-stock denominator on both axes.",
    )

    add_spearman(
        results,
        hypothesis="H2",
        model_id="H2_Munich_Spearman",
        outcome="LTR listings per 1,000 dwellings",
        x=annual_2025["airbnb_intensity"],
        y=annual_2025["ltr_per_1000"],
        expected="negative",
        note="Non-parametric outlier-robust check.",
    )

    stock_sensitivity = fit(
        "ltr_per_1000 ~ airbnb_intensity",
        annual_2022,
    )
    add_coefficient(
        results,
        models,
        hypothesis="H2",
        role="Sensitivity",
        model_id="H2_Munich_stock2022",
        outcome="LTR listings per 1,000 dwellings",
        sample="Munich",
        stock_basis="2022",
        specification="Main rate model recalculated with original 2022 stock",
        model=stock_sensitivity,
        term="airbnb_intensity",
        expected="negative",
    )

    loo_tables.append(
        leave_one_out(
            annual_2025,
            "ltr_per_1000 ~ airbnb_intensity",
            "airbnb_intensity",
            None,
            "H2 main",
        )
    )


# ============================================================
# 9. H3: CROSS-CITY
# ============================================================


def run_h3(
    results: list[dict],
    models: dict,
    munich_panel_2025: pd.DataFrame,
    munich_annual_2025: pd.DataFrame,
    munich_panel_2022: pd.DataFrame,
    munich_annual_2022: pd.DataFrame,
) -> None:
    berlin_panel_ortsteil = panel_data("Berlin", "2025", "Ortsteil")
    berlin_annual_ortsteil = annual_data(berlin_panel_ortsteil)
    berlin_panel_district = panel_data("Berlin", "2025", "District")
    berlin_annual_district = annual_data(berlin_panel_district)

    interaction = "airbnb_intensity:C(city)[T.Munich]"
    count_interaction = "airbnb_count_100:C(city)[T.Munich]"

    settings = [
        (
            "Main",
            "main",
            "Berlin Ortsteile + Munich districts",
            berlin_panel_ortsteil,
            berlin_annual_ortsteil,
            munich_panel_2025,
            munich_annual_2025,
            "2025",
        ),
        (
            "Sensitivity",
            "stock2022",
            "Berlin Ortsteile + Munich districts",
            berlin_panel_ortsteil,
            berlin_annual_ortsteil,
            munich_panel_2022,
            munich_annual_2022,
            "2022 for Munich",
        ),
        (
            "Robustness",
            "harmonized_districts",
            "Berlin districts + Munich districts",
            berlin_panel_district,
            berlin_annual_district,
            munich_panel_2025,
            munich_annual_2025,
            "2025",
        ),
    ]

    for (
        role,
        suffix,
        scale,
        berlin_panel,
        berlin_annual,
        munich_panel,
        munich_annual,
        stock_basis,
    ) in settings:
        panel = pooled(berlin_panel, munich_panel)
        annual = pooled(berlin_annual, munich_annual)

        rent_model = fit(
            "asking_rent ~ airbnb_intensity * C(city) + C(period)",
            panel,
            cluster="unit_id",
        )
        ltr_model = fit(
            "ltr_per_1000 ~ airbnb_intensity * C(city)",
            annual,
        )

        add_coefficient(
            results,
            models,
            hypothesis="H3",
            role=role,
            model_id=f"H3_rent_{suffix}",
            outcome="Asking rent €/m²",
            sample="Berlin and Munich",
            stock_basis=stock_basis,
            specification=f"City interaction; {scale}",
            model=rent_model,
            term=interaction,
            expected="non-zero",
            note="Coefficient equals the Munich Airbnb slope minus Berlin's.",
        )
        add_coefficient(
            results,
            models,
            hypothesis="H3",
            role=role,
            model_id=f"H3_ltr_{suffix}",
            outcome="LTR listings per 1,000 dwellings",
            sample="Berlin and Munich",
            stock_basis=stock_basis,
            specification=f"City interaction; {scale}",
            model=ltr_model,
            term=interaction,
            expected="non-zero",
            note="Coefficient equals the Munich Airbnb slope minus Berlin's.",
        )

        if suffix in {"main", "harmonized_districts"}:
            raw = fit(
                "ltr_100 ~ airbnb_count_100 * C(city) + stock_10000",
                annual,
            )
            add_coefficient(
                results,
                models,
                hypothesis="H3",
                role="Robustness",
                model_id=f"H3_ltr_raw_{suffix}",
                outcome="LTR listings, hundreds",
                sample="Berlin and Munich",
                stock_basis="2025",
                specification=f"Raw-count city interaction; {scale}",
                model=raw,
                term=count_interaction,
                expected="non-zero",
                note="Avoids the shared-denominator problem.",
            )


# ============================================================
# 10. H4: MUNICH
# ============================================================


def run_h4(
    results: list[dict],
    models: dict,
    panel_2025: pd.DataFrame,
    annual_2025: pd.DataFrame,
    panel_2022: pd.DataFrame,
    annual_2022: pd.DataFrame,
    loo_tables: list[pd.DataFrame],
) -> None:
    for role, basis, panel, annual, suffix in [
        ("Main", "2025", panel_2025, annual_2025, "main"),
        ("Sensitivity", "2022", panel_2022, annual_2022, "stock2022"),
    ]:
        panel_geo = add_geography(panel)
        annual_geo = add_geography(annual)

        rent_distance = fit(
            "asking_rent ~ airbnb_c * distance_c + C(period)",
            panel_geo,
            cluster="unit_id",
        )
        ltr_distance = fit(
            "ltr_per_1000 ~ airbnb_c * distance_c",
            annual_geo,
        )

        add_coefficient(
            results,
            models,
            hypothesis="H4",
            role=role,
            model_id=f"H4_rent_distance_{suffix}",
            outcome="Asking rent €/m²",
            sample="Munich",
            stock_basis=basis,
            specification="Airbnb intensity × distance from Marienplatz",
            model=rent_distance,
            term="airbnb_c:distance_c",
            expected="non-zero",
        )
        add_coefficient(
            results,
            models,
            hypothesis="H4",
            role=role,
            model_id=f"H4_ltr_distance_{suffix}",
            outcome="LTR listings per 1,000 dwellings",
            sample="Munich",
            stock_basis=basis,
            specification="Airbnb intensity × distance from Marienplatz",
            model=ltr_distance,
            term="airbnb_c:distance_c",
            expected="non-zero",
        )

        extremes_panel = panel_geo[
            panel_geo["regime"].isin(["central", "peripheral"])
        ].copy()
        extremes_annual = annual_geo[
            annual_geo["regime"].isin(["central", "peripheral"])
        ].copy()
        extremes_panel["central_dummy"] = (
            extremes_panel["regime"].eq("central").astype(int)
        )
        extremes_annual["central_dummy"] = (
            extremes_annual["regime"].eq("central").astype(int)
        )

        rent_regime = fit(
            "asking_rent ~ airbnb_c * central_dummy + C(period)",
            extremes_panel,
            cluster="unit_id",
        )
        ltr_regime = fit(
            "ltr_per_1000 ~ airbnb_c * central_dummy",
            extremes_annual,
        )

        add_coefficient(
            results,
            models,
            hypothesis="H4",
            role="Robustness" if basis == "2025" else "Sensitivity",
            model_id=f"H4_rent_regime_{suffix}",
            outcome="Asking rent €/m²",
            sample="Munich central and peripheral quartiles",
            stock_basis=basis,
            specification="Central-versus-peripheral Airbnb-slope interaction",
            model=rent_regime,
            term="airbnb_c:central_dummy",
            expected="non-zero",
        )
        add_coefficient(
            results,
            models,
            hypothesis="H4",
            role="Robustness" if basis == "2025" else "Sensitivity",
            model_id=f"H4_ltr_regime_{suffix}",
            outcome="LTR listings per 1,000 dwellings",
            sample="Munich central and peripheral quartiles",
            stock_basis=basis,
            specification="Central-versus-peripheral Airbnb-slope interaction",
            model=ltr_regime,
            term="airbnb_c:central_dummy",
            expected="non-zero",
        )

        if basis == "2025":
            density = fit(
                "asking_rent ~ density_c * distance_c + C(period)",
                panel_geo,
                cluster="unit_id",
            )
            add_coefficient(
                results,
                models,
                hypothesis="H4",
                role="Robustness",
                model_id="H4_rent_density",
                outcome="Asking rent €/m²",
                sample="Munich",
                stock_basis="Not used in Airbnb density",
                specification="Airbnb listings per km² × distance",
                model=density,
                term="density_c:distance_c",
                expected="non-zero",
            )

            raw = annual_geo.copy()
            raw["airbnb_count_c"] = (
                raw["airbnb_count_100"] - raw["airbnb_count_100"].mean()
            )
            raw_model = fit(
                "ltr_100 ~ airbnb_count_c * distance_c + stock_10000",
                raw,
            )
            add_coefficient(
                results,
                models,
                hypothesis="H4",
                role="Robustness",
                model_id="H4_ltr_raw_counts",
                outcome="LTR listings, hundreds",
                sample="Munich",
                stock_basis="2025",
                specification="Raw Airbnb count × distance with stock control",
                model=raw_model,
                term="airbnb_count_c:distance_c",
                expected="non-zero",
            )

    panel_geo = add_geography(panel_2025)
    wide = panel_geo.pivot(
        index=["unit", "distance_km"],
        columns="period",
        values=["asking_rent", "airbnb_intensity"],
    )
    wide.columns = [f"{variable}_{period}" for variable, period in wide.columns]
    wide = wide.reset_index()
    wide["delta_rent"] = wide["asking_rent_Q3_2025"] - wide["asking_rent_Q2_2025"]
    wide["delta_airbnb"] = (
        wide["airbnb_intensity_Q3_2025"] - wide["airbnb_intensity_Q2_2025"]
    )
    wide["delta_airbnb_c"] = wide["delta_airbnb"] - wide["delta_airbnb"].mean()
    wide["distance_c"] = wide["distance_km"] - wide["distance_km"].mean()

    difference = fit("delta_rent ~ delta_airbnb_c * distance_c", wide)
    add_coefficient(
        results,
        models,
        hypothesis="H4",
        role="Robustness",
        model_id="H4_rent_first_difference",
        outcome="Q3–Q2 change in asking rent",
        sample="Munich",
        stock_basis="2025",
        specification="First-difference Airbnb × distance model",
        model=difference,
        term="delta_airbnb_c:distance_c",
        expected="non-zero",
    )

    loo_tables.append(
        leave_one_out(
            panel_geo,
            "asking_rent ~ airbnb_c * distance_c + C(period)",
            "airbnb_c:distance_c",
            "unit_id",
            "H4 rent-distance main",
        )
    )

    munich_geography().to_csv(
        OUT / "munich_H4_distance_regimes.csv",
        index=False,
    )


# ============================================================
# 11. H5: MUNICH -- CORRECTED PROFESSIONAL LISTING COUNTS
# ============================================================


def run_h5(
    results: list[dict],
    models: dict,
    panel_2025: pd.DataFrame,
    annual_2025: pd.DataFrame,
    panel_2022: pd.DataFrame,
    annual_2022: pd.DataFrame,
) -> None:
    for role, basis, panel, annual, suffix in [
        ("Main", "2025", panel_2025, annual_2025, "main"),
        ("Sensitivity", "2022", panel_2022, annual_2022, "stock2022"),
    ]:
        rent = fit(
            "asking_rent ~ professional_intensity "
            "+ nonprofessional_intensity + C(period)",
            panel,
            cluster="unit_id",
        )
        ltr = fit(
            "ltr_per_1000 ~ professional_intensity + nonprofessional_intensity",
            annual,
        )

        add_wald(
            results,
            models,
            hypothesis="H5",
            role=role,
            model_id=f"H5_rent_wald_{suffix}",
            outcome="Asking rent €/m²",
            stock_basis=basis,
            specification="Professional vs non-professional listing-intensity Wald test",
            model=rent,
            professional_term="professional_intensity",
            nonprofessional_term="nonprofessional_intensity",
            expected="positive",
            note="Positive difference means the professional-listing coefficient is larger.",
        )
        add_wald(
            results,
            models,
            hypothesis="H5",
            role=role,
            model_id=f"H5_ltr_wald_{suffix}",
            outcome="LTR listings per 1,000 dwellings",
            stock_basis=basis,
            specification="Professional vs non-professional listing-intensity Wald test",
            model=ltr,
            professional_term="professional_intensity",
            nonprofessional_term="nonprofessional_intensity",
            expected="negative",
            note="Negative difference means the professional-listing coefficient is more adverse.",
        )

        rent_share = fit(
            "asking_rent ~ h5_total_intensity + professional_share + C(period)",
            panel,
            cluster="unit_id",
        )
        ltr_share = fit(
            "ltr_per_1000 ~ h5_total_intensity + professional_share",
            annual,
        )
        add_coefficient(
            results,
            models,
            hypothesis="H5",
            role="Robustness" if basis == "2025" else "Sensitivity",
            model_id=f"H5_rent_share_{suffix}",
            outcome="Asking rent €/m²",
            sample="Munich",
            stock_basis=basis,
            specification="Professional entire-home listing share at fixed entire-home H5 intensity",
            model=rent_share,
            term="professional_share",
            expected="positive",
        )
        add_coefficient(
            results,
            models,
            hypothesis="H5",
            role="Robustness" if basis == "2025" else "Sensitivity",
            model_id=f"H5_ltr_share_{suffix}",
            outcome="LTR listings per 1,000 dwellings",
            sample="Munich",
            stock_basis=basis,
            specification="Professional entire-home listing share at fixed entire-home H5 intensity",
            model=ltr_share,
            term="professional_share",
            expected="negative",
        )

        if basis == "2025":
            raw = fit(
                "ltr_100 ~ professional_count_100 "
                "+ nonprofessional_count_100 + stock_10000",
                annual,
            )
            add_wald(
                results,
                models,
                hypothesis="H5",
                role="Robustness",
                model_id="H5_ltr_raw_count_wald",
                outcome="LTR listings, hundreds",
                stock_basis="2025",
                specification="Raw professional/non-professional entire-home listing counts with stock control",
                model=raw,
                professional_term="professional_count_100",
                nonprofessional_term="nonprofessional_count_100",
                expected="negative",
                note="Avoids using housing stock in both H5 rate variables.",
            )


# ============================================================
# 12. H6: MUNICH
# ============================================================


def regulation_data() -> tuple[pd.DataFrame | None, str]:
    if not MUNICH_REGULATION.exists():
        return None, (
            "H6 was not estimated because "
            f"{MUNICH_REGULATION.name!r} was not found."
        )

    data = read_xlsx(MUNICH_REGULATION, sheet="Munich", header=4)
    data.columns = [str(column).strip() for column in data.columns]

    city_column = pick(data, "City")
    number_column = pick(
        data,
        "Stadtbezirk no.",
        "district_no",
        "District number",
        "district no.",
    )

    data = data[
        data[city_column].astype(str).str.strip().eq("Munich")
    ].copy()
    data["district_no"] = numeric(data[number_column])
    data = data[data["district_no"].between(1, 25)].copy()

    proxies: list[str] = []
    for requested_column in REGULATION_PROXY_COLUMNS:
        actual_column = pick(data, requested_column)
        data[actual_column] = numeric(data[actual_column])
        proxies.append(actual_column)

    if len(data) != 25:
        raise ValueError(
            f"Expected 25 Munich regulation rows, but found {len(data)}."
        )
    if data["district_no"].duplicated().any():
        raise ValueError("Duplicate Munich district numbers in regulation workbook.")
    if data[proxies].isna().any().any():
        missing = data.loc[
            data[proxies].isna().any(axis=1),
            ["district_no"] + proxies,
        ]
        raise ValueError(
            "Missing Munich H6 proxy values:\n" + missing.to_string(index=False)
        )

    return data[["district_no"] + proxies], ""


def run_h6(
    results: list[dict],
    models: dict,
    panel_2025: pd.DataFrame,
    annual_2025: pd.DataFrame,
    panel_2022: pd.DataFrame,
    annual_2022: pd.DataFrame,
) -> str:
    regulation, status = regulation_data()
    if regulation is None:
        results.append(
            {
                "hypothesis": "H6",
                "role": "Status",
                "model_id": "H6_not_estimated",
                "outcome": "Not estimated",
                "sample": "Munich",
                "stock_basis": "Not applicable",
                "specification": "Munich regulation moderation",
                "term": "Not available",
                "coefficient": np.nan,
                "std_error": np.nan,
                "p_value": np.nan,
                "ci_low": np.nan,
                "ci_high": np.nan,
                "r_squared": np.nan,
                "n": np.nan,
                "expected_direction": "non-zero",
                "note": status,
            }
        )
        return status

    proxies = [column for column in regulation.columns if column != "district_no"]
    main_proxy = proxies[0]

    for proxy_index, proxy in enumerate(proxies):
        role = "Main" if proxy_index == 0 else "Robustness"

        for basis, panel, annual, suffix in [
            ("2025", panel_2025, annual_2025, "main"),
            ("2022", panel_2022, annual_2022, "stock2022"),
        ]:
            if basis == "2022" and proxy_index > 0:
                continue

            panel_h6 = panel.merge(
                regulation, on="district_no", how="left", validate="many_to_one"
            )
            annual_h6 = annual.merge(
                regulation, on="district_no", how="left", validate="one_to_one"
            )

            panel_h6["regulation_c"] = panel_h6[proxy] - panel_h6[proxy].mean()
            annual_h6["regulation_c"] = annual_h6[proxy] - annual_h6[proxy].mean()
            panel_h6["airbnb_c"] = (
                panel_h6["airbnb_intensity"] - panel_h6["airbnb_intensity"].mean()
            )
            annual_h6["airbnb_c"] = (
                annual_h6["airbnb_intensity"] - annual_h6["airbnb_intensity"].mean()
            )

            rent = fit(
                "asking_rent ~ airbnb_c * regulation_c + C(period)",
                panel_h6,
                cluster="unit_id",
            )
            ltr = fit(
                "ltr_per_1000 ~ airbnb_c * regulation_c",
                annual_h6,
            )

            model_role = "Sensitivity" if basis == "2022" else role
            add_coefficient(
                results,
                models,
                hypothesis="H6",
                role=model_role,
                model_id=f"H6_rent_{proxy}_{suffix}",
                outcome="Asking rent €/m²",
                sample="Munich",
                stock_basis=basis,
                specification=f"Airbnb intensity × {proxy}",
                model=rent,
                term="airbnb_c:regulation_c",
                expected="non-zero",
                note="Tests whether the Munich Airbnb-rent association varies with enforcement intensity.",
            )
            add_coefficient(
                results,
                models,
                hypothesis="H6",
                role=model_role,
                model_id=f"H6_ltr_{proxy}_{suffix}",
                outcome="LTR listings per 1,000 dwellings",
                sample="Munich",
                stock_basis=basis,
                specification=f"Airbnb intensity × {proxy}",
                model=ltr,
                term="airbnb_c:regulation_c",
                expected="non-zero",
            )

            if basis == "2025" and proxy_index == 0:
                raw = annual_h6.copy()
                raw["airbnb_count_c"] = (
                    raw["airbnb_count_100"] - raw["airbnb_count_100"].mean()
                )
                raw_model = fit(
                    "ltr_100 ~ airbnb_count_c * regulation_c + stock_10000",
                    raw,
                )
                add_coefficient(
                    results,
                    models,
                    hypothesis="H6",
                    role="Robustness",
                    model_id="H6_ltr_raw_counts",
                    outcome="LTR listings, hundreds",
                    sample="Munich",
                    stock_basis="2025",
                    specification=f"Raw Airbnb count × {main_proxy}, stock controlled",
                    model=raw_model,
                    term="airbnb_count_c:regulation_c",
                    expected="non-zero",
                    note="Avoids the shared-denominator problem.",
                )

    return (
        f"H6 estimated with {main_proxy!r} as main proxy and "
        f"{max(len(proxies) - 1, 0)} alternative proxy/proxies."
    )


# ============================================================
# 13. OUTPUT AND MAIN
# ============================================================


def export_h5_count_diagnostics() -> None:
    h5 = munich_h5_listing_counts().copy()
    h5.to_csv(
        OUT / "munich_H5_listing_counts_by_district_period.csv",
        index=False,
    )


def main() -> None:
    warnings.warn(
        "All models are associational. Tourism variables are not used as causal controls. "
        "H6 uses district enforcement proxies, not permits/completions/tourism."
    )

    OUT.mkdir(parents=True, exist_ok=True)

    # Fail early if the required final input files are absent.
    required = [
        HOUSING,
        BERLIN_RENTS,
        MUNICH_RENTS,
        MUNICH_GEO,
        MUNICH_STOCK_2022,
        MUNICH_AIRBNB_Q2,
        MUNICH_AIRBNB_Q3,
    ]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Required input files are missing:\n- " + "\n- ".join(missing)
        )

    export_h5_count_diagnostics()

    munich_panel_2025 = panel_data("Munich", "2025", "District")
    munich_annual_2025 = annual_data(munich_panel_2025)
    munich_panel_2022 = panel_data("Munich", "2022", "District")
    munich_annual_2022 = annual_data(munich_panel_2022)

    results: list[dict] = []
    models: dict = {}
    loo_tables: list[pd.DataFrame] = []

    run_h1(results, models, munich_panel_2025, munich_panel_2022, loo_tables)
    run_h2(results, models, munich_annual_2025, munich_annual_2022, loo_tables)
    run_h3(
        results,
        models,
        munich_panel_2025,
        munich_annual_2025,
        munich_panel_2022,
        munich_annual_2022,
    )
    run_h4(
        results,
        models,
        munich_panel_2025,
        munich_annual_2025,
        munich_panel_2022,
        munich_annual_2022,
        loo_tables,
    )
    run_h5(
        results,
        models,
        munich_panel_2025,
        munich_annual_2025,
        munich_panel_2022,
        munich_annual_2022,
    )
    h6_status = run_h6(
        results,
        models,
        munich_panel_2025,
        munich_annual_2025,
        munich_panel_2022,
        munich_annual_2022,
    )

    table = pd.DataFrame(results)
    table["direction_supported"] = (
        table["expected_direction"].eq("non-zero")
        | (
            table["expected_direction"].eq("positive")
            & table["coefficient"].gt(0)
        )
        | (
            table["expected_direction"].eq("negative")
            & table["coefficient"].lt(0)
        )
    )
    table["significant_5pct"] = table["p_value"].lt(0.05)
    table["supported_at_5pct"] = (
        table["direction_supported"] & table["significant_5pct"]
    )
    table = table.sort_values(
        ["hypothesis", "role", "model_id"],
        na_position="last",
    )

    # Dedicated corrected H5 output requested for verification.
    table[table["hypothesis"].eq("H5")].to_csv(
        OUT / "munich_H5_corrected_results.csv",
        index=False,
    )

    table.to_csv(
        OUT / "all_results_munich_H1_H2_H4_H5_H6_and_cross_city_H3.csv",
        index=False,
    )
    table[table["role"].eq("Main")].to_csv(
        OUT / "main_results_only.csv",
        index=False,
    )
    table[~table["role"].eq("Main")].to_csv(
        OUT / "robustness_sensitivity_and_status.csv",
        index=False,
    )

    munich_panel_2025.to_csv(
        OUT / "munich_quarterly_panel_2025_stock.csv",
        index=False,
    )
    munich_annual_2025.to_csv(
        OUT / "munich_annual_cross_section_2025_stock.csv",
        index=False,
    )
    munich_panel_2022.to_csv(
        OUT / "munich_quarterly_panel_2022_stock_sensitivity.csv",
        index=False,
    )

    stock_check = munich_annual_2025[
        ["district_no", "unit", "stock_2022", "stock_2025"]
    ].drop_duplicates()
    stock_check["absolute_change"] = (
        stock_check["stock_2025"] - stock_check["stock_2022"]
    )
    stock_check["percent_change"] = (
        stock_check["absolute_change"] / stock_check["stock_2022"] * 100
    )
    stock_check.to_csv(
        OUT / "munich_housing_stock_sensitivity_check.csv",
        index=False,
    )

    if loo_tables:
        pd.concat(loo_tables, ignore_index=True).to_csv(
            OUT / "leave_one_district_out_sensitivity.csv",
            index=False,
        )

    with open(OUT / "full_model_summaries.txt", "w", encoding="utf-8") as output:
        for model_id, model in models.items():
            output.write(
                "\n"
                + "=" * 95
                + f"\n{model_id}\n"
                + "=" * 95
                + "\n"
            )
            output.write(model.summary().as_text())
            output.write("\n")

    (OUT / "H6_status.txt").write_text(h6_status, encoding="utf-8")

    print("\nCorrected Munich H5 listing counts:")
    print(munich_h5_listing_counts().to_string(index=False))
    print(
        "\nMunich housing-stock check:"
        f"\n2022 total = {stock_check['stock_2022'].sum():,.0f}"
        f"\n2025 total = {stock_check['stock_2025'].sum():,.0f}"
        f"\nNet change = {stock_check['absolute_change'].sum():,.0f}"
    )
    print(f"\nH6 status: {h6_status}")
    print(
        "\nCorrected H5 results:\n"
        + table[table["hypothesis"].eq("H5")].round(4).to_string(index=False)
    )
    print(f"\nFiles saved in: {OUT.resolve()}")


if __name__ == "__main__":
    main()
