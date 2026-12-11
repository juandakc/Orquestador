"""Perfil corporativo centralizado y resolución segura de activos de marca."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BrandStyle:
    primary_color: str = "1F3864"
    secondary_color: str = "D9E1F2"
    text_color: str = "1F1F1F"
    muted_color: str = "666666"
    font_name: str = "Calibri"
    title_size: int = 20
    heading_size: int = 13
    body_size: int = 10


@dataclass(frozen=True)
class BrandProfile:
    profile_id: str
    company_name: str
    logo_path: Path
    excel_template_path: Path
    version: str
    default_style: BrandStyle
    report_style_overrides: tuple[tuple[str, BrandStyle], ...] = ()

    def style_for(self, report_type: str) -> BrandStyle:
        return dict(self.report_style_overrides).get(report_type, self.default_style)


class BrandingService:
    """Fuente única de estilos y activos; los generadores no definen marcas."""

    def __init__(
        self,
        assets_root: Path | None = None,
        profiles: tuple[BrandProfile, ...] | None = None,
    ):
        self.assets_root = (
            Path(assets_root).expanduser().resolve()
            if assets_root is not None
            else Path(__file__).resolve().parents[2] / "assets"
        )
        if profiles is None:
            profiles = (
                BrandProfile(
                    profile_id="marina_vital",
                    company_name="Marina Vital",
                    logo_path=Path("marina_vital_logo.png"),
                    excel_template_path=Path("marina_vital_template.xlsx"),
                    version="1.0",
                    default_style=BrandStyle(),
                ),
            )
        self._profiles = {profile.profile_id: profile for profile in profiles}

    def get_profile(
        self,
        profile_id: str,
        *,
        report_type: str = "business_analysis",
    ) -> BrandProfile:
        if not isinstance(profile_id, str) or not profile_id.strip():
            raise ValueError("Se requiere un identificador de perfil corporativo.")
        profile = self._profiles.get(profile_id)
        if profile is None:
            raise ValueError(f"No existe el perfil corporativo {profile_id!r}.")
        return BrandProfile(
            profile_id=profile.profile_id,
            company_name=profile.company_name,
            logo_path=self._resolve_asset(profile.logo_path),
            excel_template_path=self._resolve_asset(profile.excel_template_path),
            version=profile.version,
            default_style=profile.style_for(report_type),
            report_style_overrides=profile.report_style_overrides,
        )

    def require_logo(self, profile: BrandProfile) -> Path:
        return self._require_file(profile.logo_path, "logo corporativo")

    def require_excel_template(self, profile: BrandProfile) -> Path:
        return self._require_file(profile.excel_template_path, "plantilla Excel corporativa")

    def _resolve_asset(self, relative_path: Path) -> Path:
        root = self.assets_root.resolve()
        unresolved = root / relative_path
        if unresolved.is_symlink():
            raise ValueError("Los activos de marca no pueden ser enlaces simbólicos.")
        candidate = unresolved.resolve()
        if root not in candidate.parents:
            raise ValueError("El activo de marca debe permanecer dentro de la carpeta assets.")
        return candidate

    @staticmethod
    def _require_file(path: Path, label: str) -> Path:
        if not path.is_file():
            raise FileNotFoundError(f"No se encontró el {label}: {path}")
        if path.is_symlink():
            raise ValueError(f"El {label} no puede ser un enlace simbólico.")
        return path
