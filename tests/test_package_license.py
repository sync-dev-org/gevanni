"""The published packages carry the project's license."""

from importlib.metadata import distribution

import pytest


@pytest.mark.req("SP-GEVANNI-151")
@pytest.mark.parametrize("package", ["gevanni", "gevanni-cli"])
def test_published_packages_declare_the_mit_license(package):
    """Installers and package indexes read MIT from the metadata of both packages."""
    assert distribution(package).metadata.get_all("License-Expression") == ["MIT"]


@pytest.mark.req("SP-GEVANNI-151")
@pytest.mark.parametrize("name", ["gevanni", "gevanni-cli"])
def test_published_packages_ship_the_mit_license_text(name):
    """A copy of each package includes the license text it is distributed under."""
    package = distribution(name)
    [license_file] = package.metadata.get_all("License-File", [])
    text = package.read_text(f"licenses/{license_file}")
    assert text.startswith("MIT License\n")
    assert "Permission is hereby granted, free of charge" in text
