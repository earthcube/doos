# SPARQL UPDATE: add the OIH canonical depth name to sampling-depth variables.
# Generated from SHACL/depth_vocab.yaml by scripts/scoreboard/build_depth_vocab.py. Do not edit.
#
# For each schema:variableMeasured value classified as sampling depth by
# SHACL/depth_vocab.yaml (curated names, NERC/CF ids; never seafloor depth,
# pressure or below-seafloor depth), INSERT schema:name "DepBelowSurf" in the
# same named graph. Original names, ranges and units are left unchanged.
#
# Apply against Oxigraph (or any SPARQL 1.1 Update endpoint), e.g.:
#   python scripts/loadToOxigraph/loadToOxigraph.py --export-only --alias
#   ./SPARQL/alias_depthbelowsurf.sh http://localhost:7878
#
# Re-running is safe: FILTER NOT EXISTS skips values that already have it.

INSERT {
  GRAPH ?g { ?pv <https://schema.org/name> "DepBelowSurf" . }
}
WHERE {
  GRAPH ?g {
    ?d <https://schema.org/variableMeasured> ?pv .
    { { ?pv <https://schema.org/name> ?n_1 . FILTER(REGEX(STR(?n_1), "^ *(actual_depth|btl_depth|ctd_depth|ctddepth|depbelowsurf|depsm|depth|depth [(]m[)]|depth_actual|depth_begin|depth_close|depth_ctd|depth_end|depth_feet|depth_ft|depth_geotrc_ctd|depth_m|depth_max|depth_mid|depth_min|depth_n|depth_open|depth_pi|depth_r|depth_sample|depth_start|depth_target|depth_tow|depth_trap|fmdepth|maxdepth|maximumdepthinmeters|min_depth|min_sample_depth|mindepth|minimumdepthinmeters|package_depth|sample_depth|sampling_depth|smdepth|start_depth|target_depth) *$", "i")) } UNION { ?pv (<https://schema.org/propertyID>|<https://schema.org/url>) ?m_2 . FILTER(REGEX(STR(?m_2), "(/standard_name/depth/?[ ]*$)|(/cf-standard-names/depth/?[ ]*$)|(/P09/current/DEPH/?[ ]*$)|(/P01/current/ADEPZZ01/?[ ]*$)|(/OG1/current/DEPTH/?[ ]*$)|(^depth$)", "i")) MINUS { ?pv <https://schema.org/name> ?n_3 . FILTER(REGEX(STR(?n_3), "^ *(ctd_pressure|ctd_pressure_raw|downcast_pressure|prdm|pres|press|press_max|pressure|prsm|rev_pressure) *$", "i")) } MINUS { ?pv (<https://schema.org/propertyID>|<https://schema.org/url>) ?m_4 . FILTER(REGEX(STR(?m_4), "(sea_water_pressure)|(/P01/current/PRESPR01/?[ ]*$)|(/P01/current/PRESPS)|(/P01/current/PRESABS)", "i")) } } MINUS { ?pv <https://schema.org/name> ?n_5 . FILTER(REGEX(STR(?n_5), "^ *(bathy|bathymetry|bot_depth|bottom depth|bottom_depth|btm_depth|btmdepth|depth_bot|depth_bottom|depth_cs|depth_w|depth_water|multibeam_depth|sea_floor_depth|seafloor_depth|site_depth|site_depth_0_tide|station_depth|water depth|water_depth|water_depth_m) *$", "i")) } MINUS { ?pv (<https://schema.org/propertyID>|<https://schema.org/url>) ?m_6 . FILTER(REGEX(STR(?m_6), "(sea_floor_depth)|(/P01/current/BATHDPTH/?[ ]*$)|(/P01/current/MBAN)", "i")) } MINUS { ?pv <https://schema.org/name> ?n_7 . FILTER(REGEX(STR(?n_7), "^ *(cmbsf|core_depth|depth_cmbsf|depth_core|depth_in_core|depth_mbsf|depth_sed|mbsf|sed_depth|sediment_depth) *$", "i")) } MINUS { ?pv (<https://schema.org/unitText>|<https://schema.org/unitCode>) ?m_8 . FILTER(REGEX(STR(?m_8), "(mbsf)|(cmbsf)|(below[ ]*sea[ ]*floor)|(below[ ]*seabed)", "i")) } }
    FILTER NOT EXISTS { ?pv <https://schema.org/name> "DepBelowSurf" }
  }
}
