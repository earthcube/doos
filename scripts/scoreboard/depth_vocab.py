"""Build SPARQL depth-classification fragments from ``SHACL/depth_vocab.yaml``.

One vocabulary drives the SHACL shapes, the load-time alias UPDATE and the
scoreboard queries, so "is this sampling depth?" has one answer everywhere.
The fragments are plain SPARQL 1.1 (UNION, MINUS, REGEX, isNumeric)
and run unchanged in QLever, Oxigraph and pyshacl/rdflib.

Classification of a ``schema:variableMeasured`` value ``?pv`` (first match wins;
expressed with UNION and MINUS so QLever can evaluate it at catalog scale):

1. seafloor  -- curated seafloor name, or seafloor id
2. excluded  -- below-seafloor name or unit (out of scope, never counted)
3. sampling  -- curated sampling name
4. pressure  -- curated pressure name, or pressure id
5. sampling  -- sampling id
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
VOCAB_PATH = REPO_ROOT / "SHACL" / "depth_vocab.yaml"

SCHEMA = "https://schema.org/"
NAME = f"<{SCHEMA}name>"
VM = f"<{SCHEMA}variableMeasured>"
ID_PATH = f"(<{SCHEMA}propertyID>|<{SCHEMA}url>)"
UNIT_PATH = f"(<{SCHEMA}unitText>|<{SCHEMA}unitCode>)"
MIN = f"<{SCHEMA}minValue>"
MAX = f"<{SCHEMA}maxValue>"
DATASET = f"<{SCHEMA}Dataset>"


def _lit(value: str) -> str:
    """Quote a SPARQL string literal (no backslashes are expected in the vocab)."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


_REGEX_SPECIAL = set("()[]{}.*+?^$|")


def _exact_any(values: tuple[str, ...]) -> str:
    """Anchored, space-tolerant alternation matching any of ``values`` exactly.

    Used with REGEX(..., "i") instead of LCASE(REPLACE(...)) IN (...): on the
    public QLever graph the regex form ran in under a second where the
    LCASE/IN form took ~96 s over all schema:name values. Special characters
    become one-character classes ("(" -> "[(]") so no backslashes are needed.
    """
    def esc(value: str) -> str:
        return "".join(f"[{c}]" if c in _REGEX_SPECIAL else c for c in value)

    return "^ *(" + "|".join(esc(v) for v in values) + ") *$"


@dataclass(frozen=True)
class DepthVocab:
    """Parsed vocabulary with SPARQL fragment builders."""

    sampling_ids: tuple[str, ...]
    sampling_names: tuple[str, ...]
    seafloor_ids: tuple[str, ...]
    seafloor_names: tuple[str, ...]
    below_names: tuple[str, ...]
    below_units: tuple[str, ...]
    pressure_ids: tuple[str, ...]
    pressure_names: tuple[str, ...]
    units: tuple[str, ...]
    # "minus" for QLever / Oxigraph (fast set difference); "not_exists" for SHACL,
    # which forbids MINUS in SPARQL-based constraints (pre-binding rules). Both
    # forms are equivalent here because ?pv is always bound before the negation.
    negation: str = "minus"

    def with_negation(self, negation: str) -> DepthVocab:
        """Return a copy that renders negations as ``minus`` or ``not_exists``."""
        if negation not in ("minus", "not_exists"):
            raise ValueError("negation must be 'minus' or 'not_exists'")
        return replace(self, negation=negation)

    @classmethod
    def load(cls, path: Path = VOCAB_PATH) -> DepthVocab:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))

        def names(section: str) -> tuple[str, ...]:
            return tuple(sorted({str(n).strip().lower() for n in raw[section]["names"]}))

        def patterns(section: str, key: str = "id_patterns") -> tuple[str, ...]:
            items = tuple(str(p) for p in raw[section][key])
            for item in items:
                if "\\" in item:
                    raise ValueError(f"{section}.{key}: no backslashes allowed: {item!r}")
            return items

        return cls(
            sampling_ids=patterns("sampling"),
            sampling_names=names("sampling"),
            seafloor_ids=patterns("seafloor"),
            seafloor_names=names("seafloor"),
            below_names=names("below_seafloor"),
            below_units=patterns("below_seafloor", "unit_patterns"),
            pressure_ids=patterns("pressure"),
            pressure_names=names("pressure"),
            units=tuple(sorted({str(u).strip().lower() for u in raw["units"]["accepted"]})),
        )

    # -- graph-pattern builders ------------------------------------------------
    #
    # Each builder returns a group graph pattern that binds ``pv`` to the
    # PropertyValues in one class. By default negation uses MINUS on ``pv``
    # (not correlated EXISTS): QLever evaluates set operations with hash joins,
    # whereas per-row EXISTS over ~300k names timed out (see ``negation``). Every helper variable
    # gets a unique suffix so MINUS only shares ``pv`` with its left side.

    def __post_init__(self) -> None:  # dataclass(frozen) hook for the counter
        object.__setattr__(self, "_seq", [0])

    def _var(self, stem: str) -> str:
        self._seq[0] += 1
        return f"?{stem}_{self._seq[0]}"

    def _by_name(self, pv: str, names: tuple[str, ...]) -> str:
        var = self._var("n")
        return f'{pv} {NAME} {var} . FILTER(REGEX(STR({var}), {_lit(_exact_any(names))}, "i"))'

    def _by_regex(self, pv: str, path: str, patterns: tuple[str, ...]) -> str:
        var = self._var("m")
        regex = "|".join(f"({p})" for p in patterns)
        return f'{pv} {path} {var} . FILTER(REGEX(STR({var}), {_lit(regex)}, "i"))'

    def _not(self, pattern: str) -> str:
        """Negate a pattern on an already-bound ``pv``."""
        keyword = "MINUS" if self.negation == "minus" else "FILTER NOT EXISTS"
        return f"{keyword} {{ {pattern} }}"

    def _minus_seafloor_and_below(self, pv: str) -> str:
        return " ".join(
            self._not(p)
            for p in (
                self._by_name(pv, self.seafloor_names),
                self._by_regex(pv, ID_PATH, self.seafloor_ids),
                self._by_name(pv, self.below_names),
                self._by_regex(pv, UNIT_PATH, self.below_units),
            )
        )

    def sampling_group(self, pv: str = "?pv") -> str:
        """Group pattern binding ``pv`` to sampling-depth variables (rules 1-5)."""
        by_name = self._by_name(pv, self.sampling_names)
        by_id = (
            f"{self._by_regex(pv, ID_PATH, self.sampling_ids)} "
            f"{self._not(self._by_name(pv, self.pressure_names))} "
            f"{self._not(self._by_regex(pv, ID_PATH, self.pressure_ids))}"
        )
        return (
            f"{{ {{ {by_name} }} UNION {{ {by_id} }} "
            f"{self._minus_seafloor_and_below(pv)} }}"
        )

    def seafloor_group(self, pv: str = "?pv") -> str:
        """Group pattern binding ``pv`` to seafloor (water) depth variables."""
        return (
            f"{{ {{ {self._by_name(pv, self.seafloor_names)} }} UNION "
            f"{{ {self._by_regex(pv, ID_PATH, self.seafloor_ids)} }} }}"
        )

    def pressure_group(self, pv: str = "?pv") -> str:
        """Group pattern binding ``pv`` to sea-water pressure variables."""
        return (
            f"{{ {{ {self._by_name(pv, self.pressure_names)} }} UNION "
            f"{{ {self._by_regex(pv, ID_PATH, self.pressure_ids)} }} "
            f"{self._not(self._by_name(pv, self.sampling_names))} "
            f"{self._minus_seafloor_and_below(pv)} }}"
        )

    def range_pattern(self, pv: str = "?pv") -> str:
        """Numeric schema:minValue and schema:maxValue on ``pv``."""
        mn, mx = self._var("mn"), self._var("mx")
        return f"{pv} {MIN} {mn} ; {MAX} {mx} . FILTER(isNumeric({mn}) && isNumeric({mx}))"

    def unit_pattern(self, pv: str = "?pv") -> str:
        """A recognised depth unit (unitText or unitCode) on ``pv``."""
        var = self._var("u")
        regex = _lit(_exact_any(self.units))
        return f'{pv} {UNIT_PATH} {var} . FILTER(REGEX(STR({var}), {regex}, "i"))'

    def tier_pattern(self, level: int, dataset: str = "?d", pv: str = "?pv") -> str:
        """Graph pattern matching when ``dataset`` reaches tier ``level`` (1-3).

        L2 and L3 must hold on the same variable that satisfies L1.
        """
        if level not in (1, 2, 3):
            raise ValueError("level must be 1, 2 or 3")
        parts = [f"{dataset} {VM} {pv} .", self.sampling_group(pv)]
        if level >= 2:
            parts.append(self.range_pattern(pv))
        if level >= 3:
            parts.append(self.unit_pattern(pv))
        return " ".join(parts)


TIER_LABELS = {
    1: "L1: sampling-depth variable identified",
    2: "L2: sampling depth with numeric minValue and maxValue",
    3: "L3: sampling depth with numeric range and a recognised unit",
}
