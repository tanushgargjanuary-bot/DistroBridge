# Security Policy

## Reporting a vulnerability

Do not publish exploit details in a public issue. Use GitHub's private vulnerability reporting flow:

1. Open the repository's **Security** tab.
2. Select **Advisories**.
3. Select **Report a vulnerability**.

Include the affected version, impact, reproduction steps, and any relevant logs. Remove credentials, personal data, and private filesystem paths from reports.

## Security model

DistroBridge is a local application compatibility manager. It is not a general-purpose sandbox or a security boundary for hostile software.

### Trust boundaries

- Artifact metadata is untrusted input. Inspection must not execute the artifact.
- Debian package payloads and maintainer scripts are untrusted. DistroBridge reads package control metadata on the host and installs packages only after explicit approval inside a rootless container.
- The container engine and host kernel remain trusted components.
- Desktop entries and launcher wrappers are user-owned integration assets. DistroBridge must only replace or remove assets carrying its exact ownership markers.
- The application registry is user data. Corrupt or unsupported registry files must be preserved, not silently reset.

### Container constraints

DistroBridge accepts only rootless Podman or rootless Docker. Managed containers drop Linux capabilities by default, enable no-new-privileges, apply PID, memory and CPU limits, and do not mount the host root filesystem. By default, no display/audio sockets are exposed. Wayland and PipeWire forwarding are separately opt-in for Debian and Fedora environments, currently Podman-only, and mount only individually validated sockets rather than the host runtime directory.

Debian package installation and application runtime currently use a bridge-networked environment. Applications launched in that environment may access the network. Do not treat this mode as offline or network-isolated.

Wayland socket access gives an application access to the user's compositor session; PipeWire socket access gives it access to the host audio service subject to PipeWire policy. Enable these only for applications you trust. Forwarded applications run under the mapped host UID/GID. The rootless container engine still shares the host kernel. Kernel vulnerabilities, container-runtime vulnerabilities, exposed user files, network services, and user-approved host mounts can affect the host. DistroBridge does not promise protection from malicious applications.

### Host changes

DistroBridge does not automatically use sudo or install host packages. Registry and desktop integration writes are scoped to the current user. Container creation, package installation, environment removal, registry changes, and desktop integration require explicit approval.

### Safe inspection

- Never use `ldd` on untrusted ELF files.
- Do not execute artifacts during detection, inspection, compatibility analysis, or diagnostics.
- Pass external commands as argument arrays; do not interpolate user input into shell commands.
- Apply timeouts to external processes.
- Do not include environment variables, credentials, or unfiltered application output in diagnostic reports.

## Supported security expectations

Security fixes should preserve the standard-library-only runtime, rootless execution model, explicit approval model, and existing user data. Any change that weakens these guarantees requires a documented rationale and tests.
