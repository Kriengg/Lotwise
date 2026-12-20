# Data licences

Checked Dec 20 2026. Re-check before a commercial launch, and whenever we add a dataset.

## City of Hamilton Open Data Licence (v1.1, January 2017)

Source: <https://www.hamilton.ca/city-council/data-maps/open-data/open-data-licence-terms-and-conditions>

Applies to the layers we use: Addresses, Zoning By-law Boundary, Buildings.

| Question | Answer from the licence |
| --- | --- |
| Commercial use? | **Yes**: "worldwide, royalty-free, perpetual, non-exclusive licence to use the Data, including for commercial purposes" |
| Copy, modify, redistribute? | Yes, "in any medium, mode or format for any lawful purpose" |
| Attribution | Required, verbatim: "Contains public sector Data made available under the City of Hamilton's Open Data Licence" (the City may ask us to remove it) |
| Endorsement | Must not suggest "any official status or endorsement" from the City |
| Logos and marks | Not licensed: no City names, crests, logos or marks |
| Personal information | Not licensed (MFIPPA / PHIPA) |
| Third-party rights | Not licensed where the City can't licence them |
| Warranty | None: data is "AS IS"; the City is not liable for errors or omissions and may change or stop the data at any time |
| Cancellation | The City may cancel or suspend access at its discretion |
| Law | Ontario; courts in Hamilton |

The page also says use of the catalogue is governed by the City's **Acceptable Use Agreement**
(<https://www.hamilton.ca/acceptable-use-agreement>). That page refused automated access, so it
is **not yet reviewed**; read it in a browser before launch.

The zoning dataset's own description says the City does not guarantee its accuracy and
recommends a **Zoning Verification Certificate** to confirm a property's zoning.

## What this means for Lotwise

- Our use (look up zone and by-law, show it in a paid report) is allowed.
- Every report that uses live data shows the attribution line (already in `lookup_parcel`).
- Reports must not use City branding or imply the City endorses or verified the result.
- Reports must tell the homeowner to confirm zoning with the City (Zoning Verification
  Certificate) and to get professional review.
- Not usable: `Hamilton_Assessment_Parcel` (Teranet, token-gated). Lot dimensions need a
  licensed source (e.g. Teranet or MPAC) or homeowner input.
