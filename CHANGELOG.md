# Changelog

All notable changes to DistroBridge are documented here.

## [0.8.0] - Unreleased

### Added
- User-scoped installation and uninstall scripts that do not require pip or a virtual environment.
- CI acceptance checks for installation, CLI startup, and uninstall.
- Automated tagged-release workflow for wheel, source distribution, and checksums.
- Explicit supported-platform and compatibility-boundary documentation.
- Release checklist and versioning policy.

### Security
- Installer refuses to overwrite unrelated launchers or unmarked installation directories.
- Uninstaller removes only paths carrying DistroBridge ownership markers.
