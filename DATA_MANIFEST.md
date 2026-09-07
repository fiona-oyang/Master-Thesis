# Data Manifest

This file documents the input datasets required to reproduce the empirical
workflow of the master's thesis. Because several source and intermediate
datasets are too large for practical storage in this GitHub repository, the
corresponding data package is supplied separately with the thesis.

The filenames listed below correspond to the filenames expected by the
canonical Python scripts in this repository. Generated intermediate and output
files do not need to be supplied separately when they can be reproduced from
the listed inputs and repository code.

## Input datasets

| Filename | Classification | Source / provenance | Used by | Included in separate data package | Notes |
|---|---|---|---|---|---:|
| `20250620_listings_Berlin_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Berlin snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | Q2 2025 Berlin listing snapshot |
| `20250923_listings_Berlin_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Berlin snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | Q3 2025 Berlin listing snapshot |
| `20250625_listings_Munich_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Munich snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | Q2 2025 Munich listing snapshot |
| `20250927_listings_Munich_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Munich snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | Q3 2025 Munich listing snapshot |
| `20250620_Berlin_reviews.csv` | Raw source data | Inside Airbnb, Berlin reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | Review-level input |
| `20250923_Berlin_reviews.csv` | Raw source data | Inside Airbnb, Berlin reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | Review-level input |
| `20250625_Munich_reviews.csv` | Raw source data | Inside Airbnb, Munich reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | Review-level input |
| `20250927_Munich_reviews.csv` | Raw source data | Inside Airbnb, Munich reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | Review-level input |
| `adressen_berlin.xml` | Raw external data | Berlin address dataset | `00a_prepare_berlin_wohnlage.py` | Yes | Source for address-level Wohnlage preparation |
| `berliner_mietspiegel_2026_strassenverzeichnis_wohnlage.xlsx` | Raw external data | Berlin Mietspiegel street directory | `00a_prepare_berlin_wohnlage.py` | Yes | Used to assign official Wohnlage categories |
| `Median Wohnfläche und Preise nach PLZ.xlsx` | Prepared/source workbook | Berlin PLZ-level dwelling-size and rent data | `00b_prepare_berlin_living_space_base.py`; revenue preparation | Yes | Historical code used an earlier filename for the same retained canonical workbook |
| `Q2+3_Berlin_entire_homes_with_postal_codes.csv` | Retained historical intermediate | Earlier Berlin listing preprocessing | `00b_prepare_berlin_living_space_base.py` | Yes | Exact creation cell is no longer available; retained for reproducibility |
| `gebäudealter_münchen_geoportal_Bayern_2022.geojson` | Raw/external geospatial input | Bavarian Geoportal | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | Exact detailed Munich building-age file used in the analysis |
| `Zensus2022_Baujahr_JZ_100m-Gitter.csv` | Raw external data | Zensus 2022 | `08a_price_missingness_and_hedonic.py` | Yes | 100 m grid building-age data |
| `lor_planungsraeume_2021.geojson` | Raw/external geospatial input | Berlin LOR spatial boundaries | Berlin spatial preprocessing and robustness scripts | Yes | Planungsraum boundaries |
| `München_viertel.geojson` | Raw/external geospatial input | Munich spatial boundaries | Munich/Zensus preprocessing | Yes | Munich quarter polygons |

## Classification

**Raw source data** refers to files obtained from the original data provider
without analytical transformation.

**Prepared/source data** refers to externally prepared or manually retained
inputs that are used directly by the analytical workflow.

**Retained historical intermediate** refers to an intermediate analytical file
that must be supplied because its exact upstream historical preprocessing step
is no longer completely available.

Generated intermediate files and analytical outputs are normally omitted from
the separately supplied input package when they can be reproduced from the
canonical scripts.

## Verification

The complete submitted data package is accompanied by a machine-readable
inventory of file sizes and SHA-256 checksums in
[`data_package_checksums.csv`](data_package_checksums.csv).

The checksum file records the exact filename, human-readable file size, byte
size, and SHA-256 hash for each file in the separately supplied data package.
These hashes can be used to verify that the supplied files are byte-for-byte
identical to the files used for the analysis.
