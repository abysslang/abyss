import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr


def package(source: Path, server: str) -> None:
    manifest = json.loads((source / "package.json").read_text())
    name, version, publisher = (quoteattr(manifest[key]) for key in ("name", "version", "publisher"))
    engine = quoteattr(manifest["engines"]["vscode"])
    with zipfile.ZipFile(source / "abyssls.vsix", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("extension.vsixmanifest", f"""<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Id={name} Version={version} Publisher={publisher} Language="en-US"/>
    <DisplayName>{escape(manifest['displayName'])}</DisplayName>
    <Description>{escape(manifest['description'])}</Description>
    <Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value={engine}/></Properties>
  </Metadata>
  <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
  <Dependencies/>
  <Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>""")
        archive.writestr("extension/installation.json", json.dumps({"serverPath": server}))
        files = [source / "package.json", source / "extension.js"]
        files.extend(path for path in (source / "node_modules").rglob("*") if path.is_file() and not path.is_symlink())
        suffixes = {path.suffix.lower().removeprefix(".") for path in files if path.suffix}
        defaults = "".join(f'<Default Extension={quoteattr(suffix)} ContentType="application/octet-stream"/>'
                           for suffix in sorted(suffixes | {"vsixmanifest"}))
        archive.writestr("[Content_Types].xml", f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">{defaults}</Types>')
        for path in sorted(files):
            archive.write(path, "extension/" + path.relative_to(source).as_posix())


if __name__ == "__main__":
    package(Path(sys.argv[1]), sys.argv[2])
