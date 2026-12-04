"""Rootless container discovery and tightly-scoped Debian environment operations."""
from __future__ import annotations
import hashlib,re,shutil,subprocess,sys
from dataclasses import asdict,dataclass
from pathlib import Path
from typing import Sequence
@dataclass(frozen=True)
class ContainerEngine:
    command:str
    kind:str
    version:str
    rootless:bool
@dataclass(frozen=True)
class Environment:
    name:str
    container_name:str
    image:str
    running:bool
def _run(command:Sequence[str],timeout:int=30)->subprocess.CompletedProcess[str]:
    return subprocess.run(list(command),capture_output=True,text=True,timeout=timeout,check=False)
def detect_container_engine()->ContainerEngine|None:
    podman=shutil.which("podman")
    if podman:
        try:
            rootless=_run([podman,"info","--format","{{.Host.Security.Rootless}}"],12)
            version=_run([podman,"version","--format","{{.Client.Version}}"],12)
            if rootless.returncode==0 and rootless.stdout.strip().lower()=="true" and version.returncode==0:return ContainerEngine(podman,"podman",version.stdout.strip(),True)
        except (OSError,subprocess.TimeoutExpired):pass
    docker=shutil.which("docker")
    if docker:
        try:
            security=_run([docker,"info","--format","{{json .SecurityOptions}}"],12)
            version=_run([docker,"version","--format","{{.Client.Version}}"],12)
            if security.returncode==0 and "rootless" in security.stdout.lower() and version.returncode==0:return ContainerEngine(docker,"docker",version.stdout.strip(),True)
        except (OSError,subprocess.TimeoutExpired):pass
    return None
def environment_container_name(name:str)->str:
    slug=re.sub(r"[^a-z0-9-]+","-",name.lower()).strip("-")[:32]
    if not slug:raise ValueError("Environment name must contain letters or numbers")
    return f"distrobridge-{slug}-{hashlib.sha256(name.encode()).hexdigest()[:8]}"
def _container(engine:ContainerEngine,*args:str,timeout:int=60)->subprocess.CompletedProcess[str]:
    return _run([engine.command,*args],timeout)
def _inspect(engine:ContainerEngine,container_name:str,template:str)->str|None:
    result=_container(engine,"inspect","--format",template,container_name,timeout=15)
    return result.stdout.strip() if result.returncode==0 else None
def create_environment(engine:ContainerEngine,name:str,image:str="docker.io/library/debian:stable-slim",*,approved:bool=False)->Environment:
    if not approved:raise PermissionError("Creating a Debian environment requires explicit approval")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}",image):raise ValueError("Invalid container image reference")
    container_name=environment_container_name(name);running=_inspect(engine,container_name,"{{.State.Running}}")
    if running is not None:
        if running.lower()!="true":
            started=_container(engine,"start",container_name)
            if started.returncode!=0:raise RuntimeError(started.stderr.strip() or "Could not start existing environment")
        return Environment(name,container_name,_inspect(engine,container_name,"{{.Config.Image}}") or image,True)
    args=["run","--detach","--name",container_name,"--hostname",container_name,"--pull=missing","--security-opt=no-new-privileges","--cap-drop=ALL","--pids-limit=256","--memory=2g","--network=bridge"]
    if engine.kind=="podman":args.append("--userns=keep-id")
    args.extend([image,"sleep","infinity"]);result=_container(engine,*args,timeout=300)
    if result.returncode!=0:raise RuntimeError(result.stderr.strip() or "Container creation failed")
    return Environment(name,container_name,image,True)
def list_environments(engine:ContainerEngine)->list[Environment]:
    result=_container(engine,"ps","--all","--format","{{.Names}}")
    if result.returncode!=0:raise RuntimeError(result.stderr.strip() or "Could not list containers")
    values=[]
    for name in result.stdout.splitlines():
        if not name.startswith("distrobridge-"):continue
        image=_inspect(engine,name,"{{.Config.Image}}") or "unknown"
        running=(_inspect(engine,name,"{{.State.Running}}") or "").lower()=="true"
        values.append(Environment(name,name,image,running))
    return values
def remove_environment(engine:ContainerEngine,name:str,*,approved:bool=False)->None:
    if not approved:raise PermissionError("Removing a Debian environment requires explicit approval")
    result=_container(engine,"rm","--force",environment_container_name(name),timeout=60)
    if result.returncode!=0:raise RuntimeError(result.stderr.strip() or "Could not remove environment")
def install_deb(engine:ContainerEngine,container_name:str,package_path:str|Path,*,approved:bool=False)->None:
    if not approved:raise PermissionError("Installing a package requires explicit approval")
    package=Path(package_path).expanduser().resolve(strict=True)
    if not package.is_file() or package.suffix.lower()!=".deb":raise ValueError("Expected an existing .deb file")
    copied=_container(engine,"cp",str(package),f"{container_name}:/tmp/distrobridge-package.deb")
    if copied.returncode!=0:raise RuntimeError(copied.stderr.strip() or "Could not copy package into Debian environment")
    update=_container(engine,"exec",container_name,"apt-get","update",timeout=600)
    if update.returncode!=0:raise RuntimeError(update.stderr.strip() or "APT index update failed inside container")
    install=_container(engine,"exec",container_name,"apt-get","install","-y","--no-install-recommends","/tmp/distrobridge-package.deb",timeout=900)
    if install.returncode!=0:raise RuntimeError(install.stderr.strip() or "Package installation failed inside container")
def package_executables(engine:ContainerEngine,container_name:str,package_name:str)->list[str]:
    if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*",package_name):raise ValueError("Invalid Debian package name")
    result=_container(engine,"exec",container_name,"dpkg-query","-L",package_name,timeout=30)
    if result.returncode!=0:raise RuntimeError(result.stderr.strip() or "Could not list installed package files")
    candidates=[p for p in result.stdout.splitlines() if p.startswith(("/usr/bin/","/usr/games/","/opt/")) and not p.endswith("/")]
    return sorted({p for p in candidates if _container(engine,"exec",container_name,"test","-x",p,timeout=10).returncode==0})
def run_application(engine:ContainerEngine,container_name:str,executable:str,args:Sequence[str]=())->int:
    if not executable.startswith(("/usr/bin/","/usr/games/","/opt/")) or ".." in Path(executable).parts:raise ValueError("Application executable must be an absolute path inside an allowed application directory")
    result=_container(engine,"exec","--user","65534:65534",container_name,"env","HOME=/tmp",executable,*args,timeout=3600)
    if result.stdout:print(result.stdout,end="")
    if result.stderr:print(result.stderr,end="",file=sys.stderr)
    return result.returncode
def engine_dict(engine:ContainerEngine)->dict[str,object]:return asdict(engine)
def environment_dict(environment:Environment)->dict[str,object]:return asdict(environment)
