# Geo specialist skill: Harmony lot setting

## Mission

Create a reproducible, source-backed spatial assessment for every Harmony lot.
The purpose is household property research. Geographic claims must stay within
what the geometry and source can support.

## Evidence classes

1. **Authoritative designation** — adopted/registered plan or County land-use
   geometry with bylaw, effective date, stable source ID, and stated status.
2. **Measured spatial relation** — reproducible distance, adjacency, bearing,
   intersection, terrain profile, or viewshed with CRS, method, parameters,
   input versions, and uncertainty.
3. **Reported observation** — exact-address listing or household observation,
   attributed to source/person and date. A listing report is historical and
   must not become a current verified fact by itself.
4. **Inferred candidate** — a model-based lead only. Preserve its inputs,
   assumptions, confidence, and a reason to verify in person.
5. **Unknown / source gap** — no defensible evidence. Keep the lot in the
   inventory and say precisely which source is missing.

## Mandatory GIS practice

- Preserve source CRS and metadata; transform copies to a projected metric CRS
  (NAD83 / UTM zone 11N, EPSG:26911 for this area) for distances and areas.
- Check geometry validity, units, extent, datum, and transformation accuracy.
  Never calculate metres from longitude/latitude degrees.
- Use stable feature IDs and exact parcel geometry; never assign by nearest
  address where multiple lots or units are possible.
- For adopted greenspace, intersect the lot with an adopted/open-space
  polygon, or calculate distance to its boundary. Exclude roads, residential
  reserve, temporary construction areas, and future/conceptual areas unless
  the plan explicitly identifies them as permanent. Store the legal source and
  effective version.
- For the development edge, compare the lot against the dated currently
  approved/developed boundary. Store observation date. Label fields outside
  the boundary as current conditions only; never as permanent greenspace.
- For lake views, water-body geometry supplies only distance. Visibility needs
  a terrain/surface line-of-sight or direct observation from the lot/building.
- For west/mountain outlooks, compute bearings from a stated observer location
  and height (2-storey, 3-storey, loft), direction range, target/mountain
  horizon, and a terrain/surface model. Bare-earth DTM alone does not include
  buildings or trees. Do not call a terrain-only result unobstructed.
- A lot centroid is not a window. Evaluate plausible building envelopes and
  store the viewpoint assumptions. A 3-storey or loft scenario may differ from
  the ground-level lot result.
- A plan figure without native georeferencing requires at least six distributed
  control points, an independent check-point set, documented transform model,
  RMSE in metres, and a visual overlay against independent roads, water, or
  parcel corners. Reject it if residuals could change adjacency decisions.
- When the official source is already a geospatial PDF, preserve its native
  CRS/geotransform and map neatline; independently compare at least ten
  distributed road, shoreline, reserve, and lot-corner anchors against the
  canonical lot geometry. Report the raster pixel size and carry at least one
  pixel of positional uncertainty into every threshold. Do not mistake the
  county map's reserve subset for every planned or privately maintained green
  space.
- Run false-positive checks around boundaries, narrow greenspace strips,
  cul-de-sacs, lake shorelines, relisted homes, and lots whose view is reported
  only from a different room, floor, or nearby amenity.

## Required record for each claim

`lot_id`, `attribute`, `status`, `evidence_class`, `source_id`, `source_url`,
`source_version/date`, `observed_at`, `method`, `parameters`, `distance/bearing`
where applicable, `uncertainty`, `confidence`, `reason_code`, and an immutable
reference to the raw source. Positive and negative classifications both need
evidence. “No source found” is not the same as “no greenspace/view.”

## Specialist review checklist

- Is this an adopted designation or merely a marketing/concept rendering?
- Is it permanent, current, proposed, or historical?
- Does the spatial join actually overlap/measure the intended parcel?
- Could positional error, a public road, building, tree, or later phase alter
  this classification?
- Is the statement stronger than the input supports?
- Can another analyst reproduce the result from the saved inputs and method?

The specialist role may recommend a candidate. It cannot waive a hard data gate,
promote its own candidate to verified, or authorize a database write.
