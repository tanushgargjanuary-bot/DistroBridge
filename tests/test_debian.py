from __future__ import annotations
import io,tarfile
from pathlib import Path
import pytest
from distrobridge.compatibility import analyze_debian_package
from distrobridge.debian import inspect_deb,parse_dependencies
def _ar_member(name:str,data:bytes)->bytes:
    header=((name+"/").ljust(16)+"0".ljust(12)+"0".ljust(6)+"0".ljust(6)+"100644".ljust(8)+str(len(data)).ljust(10)).encode("ascii")+bytes([96,10])
    return header+data+(b"\n" if len(data)%2 else b"")
def _deb(path:Path,control:str="Package: demo-app\nVersion: 1.2-1\nArchitecture: amd64\n")->Path:
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode="w:gz") as archive:
        payload=control.encode();info=tarfile.TarInfo("./control");info.size=len(payload);archive.addfile(info,io.BytesIO(payload))
    path.write_bytes(b"!<arch>\n"+_ar_member("debian-binary",b"2.0\n")+_ar_member("control.tar.gz",buf.getvalue())+_ar_member("data.tar.gz",b""))
    return path
def test_parse_dependency_groups_and_alternatives():
    groups=parse_dependencies("libc6 (>= 2.34), libssl3 | libssl1.1, zlib1g:any")
    assert len(groups)==3 and groups[0][0].operator==">=" and groups[0][0].version=="2.34"
    assert [item.package for item in groups[1]]==["libssl3","libssl1.1"] and groups[2][0].qualifier=="any"
def test_parse_dependency_architecture_and_profile():
    item=parse_dependencies("libfoo [amd64] <stage1>")[0][0]
    assert item.architectures==("amd64",) and item.profiles==("stage1",)
@pytest.mark.parametrize("value",["foo,",",foo","foo (>= 1","foo || bar"])
def test_reject_malformed_dependency(value):
    with pytest.raises(ValueError):parse_dependencies(value)
def test_inspect_deb_reads_metadata_without_extracting(tmp_path:Path):
    path=_deb(tmp_path/"demo.deb","Package: demo-app\nVersion: 1.2-1\nArchitecture: amd64\nMaintainer: Example <dev@example.invalid>\nDepends: libc6 (>= 2.34), libssl3 | libssl1.1\nDescription: Demo app\n A second line\n")
    package=inspect_deb(path)
    assert package.package=="demo-app" and package.version=="1.2-1" and package.architecture=="amd64"
    assert package.depends[0][0].package=="libc6" and len(package.depends[1])==2 and "A second line" in package.description
def test_reject_invalid_deb_signature(tmp_path:Path):
    path=tmp_path/"bad.deb";path.write_bytes(b"not ar")
    with pytest.raises(ValueError):inspect_deb(path)
def test_reject_deb_without_payload_archive(tmp_path:Path):
    path=tmp_path/"incomplete.deb";path.write_bytes(b"!<arch>\n"+_ar_member("debian-binary",b"2.0\n"))
    with pytest.raises(ValueError,match="data.tar"):inspect_deb(path)
def test_reject_control_archive_without_required_metadata(tmp_path:Path):
    with pytest.raises(ValueError,match="Version"):inspect_deb(_deb(tmp_path/"missing-fields.deb","Package: only-name\n"))
def test_architecture_compatibility(tmp_path:Path):
    package=inspect_deb(_deb(tmp_path/"architecture.deb"))
    assert analyze_debian_package(package,"x86_64").architecture_compatible
    assert not analyze_debian_package(package,"aarch64").architecture_compatible
def test_container_mutations_require_approval():
    from distrobridge.containers import ContainerEngine,create_environment,remove_environment
    engine=ContainerEngine("/usr/bin/podman","podman","5.0",True)
    with pytest.raises(PermissionError):create_environment(engine,"test")
    with pytest.raises(PermissionError):remove_environment(engine,"test")
