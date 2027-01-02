"""Load and validate the policy file that holds every threshold."""

from dataclasses import dataclass, fields, replace
from pathlib import Path

from imageqa.policy import (
    PolicyError,
    WarnLimit,
    expect_keys,
    integer,
    number,
    read_policy,
    strings,
    warn_limit,
)

DEFAULT_POLICY = Path(__file__).parent / "policies" / "default.toml"
RULES = ("R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10", "R11", "R12", "R13", "R14")
PRODUCTS = ("S30", "L30")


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


def _bits(value, where):
    if not isinstance(value, list) or not value:
        raise PolicyError(f"{where} must be a non-empty list")
    if not all(0 <= integer(v, where) <= 7 for v in value):
        raise PolicyError(f"{where} must hold bit numbers from 0 to 7")
    return tuple(value)


def _limits(cls, table, where):
    expect_keys(table, [f.name for f in fields(cls)], where)
    limits = cls(**{k: float(number(v, f"{where}.{k}")) for k, v in table.items()})
    if not 0 <= limits.warn_pct <= limits.fail_pct <= 100:
        raise PolicyError(f"{where}: need 0 <= warn_pct <= fail_pct <= 100")
    if isinstance(limits, RangeLimits) and limits.min_reflectance >= limits.max_reflectance:
        raise PolicyError(f"{where}: min_reflectance must be below max_reflectance")
    return limits


def _shift_limits(table, where):
    expect_keys(table, [f.name for f in fields(ShiftLimits)], where)
    limits = ShiftLimits(
        warn_px=float(number(table["warn_px"], f"{where}.warn_px")),
        fail_px=float(number(table["fail_px"], f"{where}.fail_px")),
        min_tiles=integer(table["min_tiles"], f"{where}.min_tiles"),
    )
    if not 0 <= limits.warn_px <= limits.fail_px:
        raise PolicyError(f"{where}: need 0 <= warn_px <= fail_px")
    if not 1 <= limits.min_tiles <= 5:
        raise PolicyError(f"{where}: min_tiles must be from 1 to 5")
    return limits


def _season_limits(table, where):
    expect_keys(table, [f.name for f in fields(SeasonLimits)], where)
    limits = SeasonLimits(
        **{
            k: float(number(table[k], f"{where}.{k}"))
            for k in ("warn_pct", "margin", "min_greenness", "window_days")
        },
        min_years=integer(table["min_years"], f"{where}.min_years"),
    )
    if not 0 <= limits.warn_pct <= 100 or not 0 <= limits.margin <= 2:
        raise PolicyError(f"{where}: need warn_pct from 0 to 100 and margin from 0 to 2")
    if not -1 <= limits.min_greenness < 1:
        raise PolicyError(f"{where}: min_greenness must be from -1 to below 1")
    if not 0 <= limits.window_days <= 180 or not 1 <= limits.min_years <= 50:
        raise PolicyError(f"{where}: need window_days from 0 to 180 and min_years from 1 to 50")
    return limits


def _stripe_limits(table, where):
    expect_keys(table, [f.name for f in fields(StripeLimits)], where)
    limits = StripeLimits(**{k: float(number(v, f"{where}.{k}")) for k, v in table.items()})
    if not 0 <= limits.warn_pct <= 100 or not 0 < limits.min_contrast < 1:
        raise PolicyError(f"{where}: need warn_pct from 0 to 100 and min_contrast from 0 to 1")
    if limits.max_width < 1 or limits.max_width != int(limits.max_width):
        raise PolicyError(f"{where}: max_width must be a whole number, 1 or more")
    return replace(limits, max_width=int(limits.max_width))


def _product(table):
    expect_keys(table, [f.name for f in fields(Product)], "product")
    bands, fmask = table["required_bands"], table["fmask"]
    expect_keys(bands, PRODUCTS, "product.required_bands")
    expect_keys(fmask, [f.name for f in fields(Fmask)], "product.fmask")
    required = {k: strings(v, f"product.required_bands.{k}") for k, v in bands.items()}
    if not all(required.values()):
        raise PolicyError("product.required_bands: each product needs at least one band")
    scale = float(number(table["scale"], "product.scale"))
    resolution = float(number(table["resolution_m"], "product.resolution_m"))
    if scale <= 0 or resolution <= 0:
        raise PolicyError("product: scale and resolution_m must be positive")
    return Product(
        supported_versions=strings(table["supported_versions"], "product.supported_versions"),
        resolution_m=resolution,
        fill_value=integer(table["fill_value"], "product.fill_value"),
        saturated_value=integer(table["saturated_value"], "product.saturated_value"),
        scale=scale,
        optional_layers=strings(table["optional_layers"], "product.optional_layers"),
        required_bands=required,
        fmask=Fmask(
            fill_value=integer(fmask["fill_value"], "product.fmask.fill_value"),
            cloud_bits=_bits(fmask["cloud_bits"], "product.fmask.cloud_bits"),
            shadow_bits=_bits(fmask["shadow_bits"], "product.fmask.shadow_bits"),
            snow_bits=_bits(fmask["snow_bits"], "product.fmask.snow_bits"),
            water_bits=_bits(fmask["water_bits"], "product.fmask.water_bits"),
        ),
    )


def load_policy(path: Path) -> Policy:
    data, sha256 = read_policy(path, RULES, ["product"])
    rules = data["rules"]
    expect_keys(
        rules, ["R3", "R4", "R5", "R6", "R8", "R9", "R10", "R11", "R12", "R13", "R14"], "rules"
    )
    expect_keys(rules["R3"], PRODUCTS, "rules.R3")
    return Policy(
        version=data["version"],
        sha256=sha256,
        required_rules=tuple(data["required_rules"]),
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
        r13=warn_limit(rules["R13"], "rules.R13"),
        r14=warn_limit(rules["R14"], "rules.R14"),
    )
