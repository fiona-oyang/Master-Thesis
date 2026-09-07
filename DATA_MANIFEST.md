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

| Filename | Classification | Source / provenance | Used by | Included in separate data package | File size | SHA-256 | Notes |
|---|---|---|---|---|---:|---|---|
| `20250620_listings_Berlin_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Berlin snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | To be added | To be added | Q2 2025 Berlin listing snapshot |
| `20250923_listings_Berlin_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Berlin snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | To be added | To be added | Q3 2025 Berlin listing snapshot |
| `20250625_listings_Munich_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Munich snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | To be added | To be added | Q2 2025 Munich listing snapshot |
| `20250927_listings_Munich_InsideAirbnb.csv` | Raw source data | Inside Airbnb, Munich snapshot | `00_prepare_insideairbnb_analysis_files.py`; hedonic workflow | Yes | To be added | To be added | Q3 2025 Munich listing snapshot |
| `20250620_Berlin_reviews.csv` | Raw source data | Inside Airbnb, Berlin reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | To be added | To be added | Review-level input |
| `20250923_Berlin_reviews.csv` | Raw source data | Inside Airbnb, Berlin reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | To be added | To be added | Review-level input |
| `20250625_Munich_reviews.csv` | Raw source data | Inside Airbnb, Munich reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | To be added | To be added | Review-level input |
| `20250927_Munich_reviews.csv` | Raw source data | Inside Airbnb, Munich reviews | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | To be added | To be added | Review-level input |
| `adressen_berlin.xml` | Raw external data | Berlin address dataset | `00a_prepare_berlin_wohnlage.py` | Yes | To be added | To be added | Source for address-level Wohnlage preparation |
| `berliner_mietspiegel_2026_strassenverzeichnis_wohnlage.xlsx` | Raw external data | Berlin Mietspiegel street directory | `00a_prepare_berlin_wohnlage.py` | Yes | To be added | To be added | Used to assign official Wohnlage categories |
| `Median Wohnfläche und Preise nach PLZ.xlsx` | Prepared/source workbook | Berlin PLZ-level dwelling-size and rent data | `00b_prepare_berlin_living_space_base.py`; revenue preparation | Yes | To be added | To be added | Historical code used an earlier filename for the same retained canonical workbook |
| `Q2+3_Berlin_entire_homes_with_postal_codes.csv` | Retained historical intermediate | Earlier Berlin listing preprocessing | `00b_prepare_berlin_living_space_base.py` | Yes | To be added | To be added | Exact creation cell is no longer available; retained for reproducibility |
| `gebäudealter_münchen_geoportal_Bayern_2022.geojson` | Raw/external geospatial input | Bavarian Geoportal | `08a_price_missingness_and_hedonic.py`; `08b_hedonic_mietspiegel_sensitivity.py` | Yes | To be added | To be added | Exact detailed Munich building-age file used in the analysis |
| `Zensus2022_Baujahr_JZ_100m-Gitter.csv` | Raw external data | Zensus 2022 | `08a_price_missingness_and_hedonic.py` | Yes | To be added | To be added | 100 m grid building-age data |
| `lor_planungsraeume_2021.geojson` | Raw/external geospatial input | Berlin LOR spatial boundaries | Berlin spatial preprocessing and robustness scripts | Yes | To be added | To be added | Planungsraum boundaries |
| `München_viertel.geojson` | Raw/external geospatial input | Munich spatial boundaries | Munich/Zensus preprocessing | Yes | To be added | To be added | Munich quarter polygons |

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

File sizes and SHA-256 checksums may be recorded in this manifest for the final
submitted data package. A checksum provides a way to verify that the file
supplied with the thesis is byte-for-byte identical to the file used for the
analysis.

A machine-readable copy of the file sizes and SHA-256 checksums is available
in [`data_package_checksums.csv`](data_package_checksums.csv).
