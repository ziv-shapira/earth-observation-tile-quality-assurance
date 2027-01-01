"""Load and validate the policy file that holds every threshold."""

import hashlib
import tomllib
from dataclasses import dataclass, fields, replace
from pathlib import Path

DEFAULT_POLICY = Path(__file__).parent / "policies" / "default.toml"
RULES = ("R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10", "R11", "R12", "R13", "R14")
PRODUCTS = ("S30", "L30")


class PolicyError(ValueError):
    """The policy file is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class Limits:
    warn_pct: float
    fail_pct: float


@dataclass(frozen=True)
class RangeLimits(Limits):
    min_reflectance: float
    max_reflectance: float


@dataclass(frozen=True)
class SeasonLimits:
    warn_pct: float
    margin: float
    min_greenness: float
    window_days: float
    min_years: int


@dataclass(frozen=True)
class StripeLimits:
    warn_pct: float
    min_contrast: float
    max_width: int


@dataclass(frozen=True)
class WarnLimit:
    warn_pct: float


@dataclass(frozen=True)
class Fmask:
    fill_value: int
    cloud_bits: tuple[int, ...]
    shadow_bits: tuple[int, ...]
    snow_bits: tuple[int, ...]
    water_bits: tuple[int, ...]


@dataclass(frozen=True)
class Product:
    supported_versions: tuple[str, ...]
    resolution_m: float
    fill_value: int
    saturated_value: int
    scale: float
    optional_layers: tuple[str, ...]
    required_bands: dict[str, tuple[str, ...]]
    fmask: Fmask


@dataclass(frozen=True)
class ShiftLimits:
    warn_px: float
    fail_px: float
    min_tiles: int


@dataclass(frozen=True)
class Policy:
    version: str
    sha256: str
    required_rules: tuple[str, ...]
    product: Product
    r3: dict[str, Limits]  # by product
    r4: RangeLimits
    r5: Limits
    r6: Limits
    r8: ShiftLimits
    r9: SeasonLimits
    r10: StripeLimits
    r11: Limits
    r12: Limits
    r13: WarnLimit
    r14: WarnLimit


def _expect_keys(table, expected, where):
    if not isinstance(table, dict):
        raise PolicyError(f"{where} must be a table")
    missing, unknown = set(expected) - set(table), set(table) - set(expected)
    if missing:
        raise PolicyError(f"{where}: missing {', '.join(sorted(missing))}")
    if unknown:
        raise PolicyError(f"{where}: unknown {', '.join(sorted(unknown))}")


def _number(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PolicyError(f"{where} must be a number")
    return value


def _integer(value, where):
    if isinstance(value, bool) or not isinstance(value, int):
        raise PolicyError(f"{where} must be an integer")
    return value


def _strings(value, where):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise PolicyError(f"{where} must be a list of strings")
    return tuple(value)


def _bits(value, where):
    if not isinstance(value, list) or not value:
        raise PolicyError(f"{where} must be a non-empty list")
    if not all(0 <= _integer(v, where) <= 7 for v in value):
        raise PolicyError(f"{where} must hold bit numbers from 0 to 7")
    return tuple(value)


def _limits(cls, table, where):
    _expect_keys(table, [f.name for f in fields(cls)], where)
    limits = cls(**{k: float(_number(v, f"{where}.{k}")) for k, v in table.items()})
    if not 0 <= limits.warn_pct <= limits.fail_pct <= 100:
        raise PolicyError(f"{where}: need 0 <= warn_pct <= fail_pct <= 100")
    if isinstance(limits, RangeLimits) and limits.min_reflectance >= limits.max_reflectance:
        raise PolicyError(f"{where}: min_reflectance must be below max_reflectance")
    return limits


def _shift_limits(table, where):
    _expect_keys(table, [f.name for f in fields(ShiftLimits)], where)
    limits = ShiftLimits(
        warn_px=float(_number(table["warn_px"], f"{where}.warn_px")),
        fail_px=float(_number(table["fail_px"], f"{where}.fail_px")),
        min_tiles=_integer(table["min_tiles"], f"{where}.min_tiles"),
    )
    if not 0 <= limits.warn_px <= limits.fail_px:
        raise PolicyError(f"{where}: need 0 <= warn_px <= fail_px")
    if not 1 <= limits.min_tiles <= 5:
        raise PolicyError(f"{where}: min_tiles must be from 1 to 5")
    return limits


def _season_limits(table, where):
    _expect_keys(table, [f.name for f in fields(SeasonLimits)], where)
    limits = SeasonLimits(
        **{
            k: float(_number(table[k], f"{where}.{k}"))
            for k in ("warn_pct", "margin", "min_greenness", "window_days")
        },
        min_years=_integer(table["min_years"], f"{where}.min_years"),
    )
    if not 0 <= limits.warn_pct <= 100 or not 0 <= limits.margin <= 2:
        raise PolicyError(f"{where}: need warn_pct from 0 to 100 and margin from 0 to 2")
    if not -1 <= limits.min_greenness < 1:
        raise PolicyError(f"{where}: min_greenness must be from -1 to below 1")
    if not 0 <= limits.window_days <= 180 or not 1 <= limits.min_years <= 50:
        raise PolicyError(f"{where}: need window_days from 0 to 180 and min_years from 1 to 50")
    return limits


def _stripe_limits(table, where):
    _expect_keys(table, [f.name for f in fields(StripeLimits)], where)
    limits = StripeLimits(**{k: float(_number(v, f"{where}.{k}")) for k, v in table.items()})
    if not 0 <= limits.warn_pct <= 100 or not 0 < limits.min_contrast < 1:
        raise PolicyError(f"{where}: need warn_pct from 0 to 100 and min_contrast from 0 to 1")
    if limits.max_width < 1 or limits.max_width != int(limits.max_width):
        raise PolicyError(f"{where}: max_width must be a whole number, 1 or more")
    return replace(limits, max_width=int(limits.max_width))


def _warn_limit(table, where):
    _expect_keys(table, [f.name for f in fields(WarnLimit)], where)
    limits = WarnLimit(warn_pct=float(_number(table["warn_pct"], f"{where}.warn_pct")))
    if not 0 <= limits.warn_pct <= 100:
        raise PolicyError(f"{where}: need warn_pct from 0 to 100")
    return limits


def _product(table):
    _expect_keys(table, [f.name for f in fields(Product)], "product")
    bands, fmask = table["required_bands"], table["fmask"]
    _expect_keys(bands, PRODUCTS, "product.required_bands")
    _expect_keys(fmask, [f.name for f in fields(Fmask)], "product.fmask")
    required = {k: _strings(v, f"product.required_bands.{k}") for k, v in bands.items()}
    if not all(required.values()):
        raise PolicyError("product.required_bands: each product needs at least one band")
    scale = float(_number(table["scale"], "product.scale"))
    resolution = float(_number(table["resolution_m"], "product.resolution_m"))
    if scale <= 0 or resolution <= 0:
        raise PolicyError("product: scale and resolution_m must be positive")
    return Product(
        supported_versions=_strings(table["supported_versions"], "product.supported_versions"),
        resolution_m=resolution,
        fill_value=_integer(table["fill_value"], "product.fill_value"),
        saturated_value=_integer(table["saturated_value"], "product.saturated_value"),
        scale=scale,
        optional_layers=_strings(table["optional_layers"], "product.optional_layers"),
        required_bands=required,
        fmask=Fmask(
            fill_value=_integer(fmask["fill_value"], "product.fmask.fill_value"),
            cloud_bits=_bits(fmask["cloud_bits"], "product.fmask.cloud_bits"),
            shadow_bits=_bits(fmask["shadow_bits"], "product.fmask.shadow_bits"),
            snow_bits=_bits(fmask["snow_bits"], "product.fmask.snow_bits"),
            water_bits=_bits(fmask["water_bits"], "product.fmask.water_bits"),
        ),
    )


def load_policy(path: Path) -> Policy:
    try:
        raw = Path(path).read_bytes()
        data = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"cannot read {path}: {exc}") from exc

    _expect_keys(data, ["version", "required_rules", "product", "rules"], "policy")
    if not isinstance(data["version"], str) or not data["version"]:
        raise PolicyError("version must be a non-empty string")
    required = _strings(data["required_rules"], "required_rules")
    if unknown := set(required) - set(RULES):
        raise PolicyError(f"required_rules: not available: {', '.join(sorted(unknown))}")
    rules = data["rules"]
    _expect_keys(
        rules, ["R3", "R4", "R5", "R6", "R8", "R9", "R10", "R11", "R12", "R13", "R14"], "rules"
    )
    _expect_keys(rules["R3"], PRODUCTS, "rules.R3")
    return Policy(
        version=data["version"],
        sha256=hashlib.sha256(raw).hexdigest(),
        required_rules=required,
        product=_product(data["product"]),
        r3={p: _limits(Limits, rules["R3"][p], f"rules.R3.{p}") for p in PRODUCTS},
        r4=_limits(RangeLimits, rules["R4"], "rules.R4"),
        r5=_limits(Limits, rules["R5"], "rules.R5"),
        r6=_limits(Limits, rules["R6"], "rules.R6"),
        r8=_shift_limits(rules["R8"], "rules.R8"),
        r9=_season_limits(rules["R9"], "rules.R9"),
        r10=_stripe_limits(rules["R10"], "rules.R10"),
        r11=_limits(Limits, rules["R11"], "rules.R11"),
        r12=_limits(Limits, rules["R12"], "rules.R12"),
        r13=_warn_limit(rules["R13"], "rules.R13"),
        r14=_warn_limit(rules["R14"], "rules.R14"),
    )
