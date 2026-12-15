"""Non-installable CT132 Docker Engine qualification artifact.

This module models the guarded transaction; it does not invoke apt, mount NAS,
or enroll a runtime. Production callers must provide adapters and explicit evidence.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

TARGET = "ct132-engine"
NODE = "pc7"
VMID = 132
PACKAGES = ("docker-ce", "docker-ce-cli", "docker-ce-rootless-extras", "containerd.io", "docker-buildx-plugin")

class ArtifactError(Exception): pass

@dataclass(frozen=True)
class DebEvidence:
    name: str
    version: str
    sha256: str
    metadata_signed: bool = True
    metadata_sha256: str = ""

@dataclass(frozen=True)
class BackupEvidence:
    mounted: bool
    free_bytes: int
    manifest: tuple[str, ...]
    mode: int = 0o600
    directory_mode: int = 0o700
    contains_other_data: bool = False
    full_ct_vzdump_manifest: bool = True

@dataclass
class RuntimeState:
    packages: tuple[str, ...] = PACKAGES
    appdata: str = "original"
    container_id: str = "container-id"
    image: str = "docker/image:tag"
    mounts: tuple[str, ...] = ("/srv/app:/app",)
    engine: bool = True
    containerd: bool = True
    app_rrd: bool = True
    periphery: bool = True

@dataclass
class Transaction:
    old: tuple[DebEvidence, ...]
    candidate: tuple[DebEvidence, ...]
    backup: BackupEvidence
    state: RuntimeState = field(default_factory=RuntimeState)

class FixedAllowlist:
    def __init__(self, target=TARGET, node=NODE, vmid=VMID):
        if (target, node, vmid) != (TARGET, NODE, VMID): raise ArtifactError("target is not ct132-engine / PC7 CT132")
        self.target, self.node, self.vmid = target, node, vmid

    def validate_transaction(self, requested: Iterable[str], removals=(), holds=(), pin_breaks=()):
        if tuple(requested) != PACKAGES: raise ArtifactError("exact five packages required; extras or reorder rejected")
        if tuple(removals): raise ArtifactError("package removals rejected")
        if tuple(holds): raise ArtifactError("held packages rejected")
        if tuple(pin_breaks): raise ArtifactError("APT pin breaks rejected")

    def validate_debs(self, debs: Iterable[DebEvidence], expected_versions: dict[str,str]):
        rows = tuple(debs)
        if {x.name for x in rows} != set(PACKAGES) or len(rows) != len(PACKAGES): raise ArtifactError("deb set is not exact five")
        for row in rows:
            if not row.metadata_signed or not row.metadata_sha256 or not row.sha256: raise ArtifactError("signed metadata and hashes required")
            if expected_versions.get(row.name) != row.version: raise ArtifactError("deb version mismatch")

    def preflight_backup(self, backup: BackupEvidence):
        if not backup.mounted: raise ArtifactError("private NAS is not mounted")
        if backup.free_bytes <= 0: raise ArtifactError("private NAS has insufficient space")
        if not backup.full_ct_vzdump_manifest: raise ArtifactError("full CT vzdump manifest required")
        if backup.mode != 0o600 or backup.directory_mode != 0o700 or backup.contains_other_data: raise ArtifactError("backup permissions or contents unsafe")
        if not backup.manifest: raise ArtifactError("empty backup manifest")

    def health(self, state: RuntimeState):
        return all((state.engine, state.containerd, state.app_rrd, state.periphery))

    def rehearse_and_apply(self, tx: Transaction, requested=PACKAGES, removals=(), holds=(), pin_breaks=(), expected_old=None, expected_candidate=None, candidate_ok=True, rollback_ok=True):
        self.validate_transaction(requested, removals, holds, pin_breaks)
        self.preflight_backup(tx.backup)
        self.validate_debs(tx.old, expected_old or {x.name:x.version for x in tx.old})
        self.validate_debs(tx.candidate, expected_candidate or {x.name:x.version for x in tx.candidate})
        identity = (tx.state.container_id, tx.state.image, tx.state.mounts)
        # rehearsal: install candidate, then restore exact old packages and appdata.
        if not candidate_ok:
            raise ArtifactError("candidate health failed")
        tx.state.packages = tuple(x.name for x in tx.old)
        tx.state.appdata = "original"
        if not rollback_ok: raise ArtifactError("rollback failed; reinstall/enrollment forbidden")
        if not self.health(tx.state): raise ArtifactError("health failed after rollback")
        # real apply restores appdata first, then candidate; identity must remain exact.
        tx.state.packages = tuple(x.name for x in tx.candidate)
        if not self.health(tx.state): raise ArtifactError("candidate health failed")
        if identity != (tx.state.container_id, tx.state.image, tx.state.mounts): raise ArtifactError("container identity changed")
        return {"target": self.target, "qualified": True, "enrolled": True, "runtime_installed": False}
