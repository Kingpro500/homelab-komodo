import unittest
from docker_engine_artifact import *

def ev(name, version="1.0", signed=True, meta="signed-meta"):
    return DebEvidence(name, version, name+"-hash", signed, meta)

def tx(**kw):
    old=tuple(ev(p,"1.0") for p in PACKAGES); cand=tuple(ev(p,"2.0") for p in PACKAGES)
    b=BackupEvidence(True, 10, ("vzdump-132.manifest",))
    return Transaction(old,cand,b,RuntimeState(**kw))

class ArtifactTests(unittest.TestCase):
    def setUp(self): self.a=FixedAllowlist()
    def test_extra_package_rejected(self):
        with self.assertRaises(ArtifactError): self.a.validate_transaction(PACKAGES+("curl",))
    def test_removal_hold_pin_rejected(self):
        for key in ("removals", "holds", "pin_breaks"):
            with self.subTest(key=key), self.assertRaises(ArtifactError): self.a.validate_transaction(PACKAGES, **{key:("x",)})
    def test_unsigned_or_wrong_metadata_rejected(self):
        bad=list(tuple(ev(p) for p in PACKAGES)); bad[0]=ev(PACKAGES[0], signed=False)
        with self.assertRaises(ArtifactError): self.a.validate_debs(bad, {p:"1.0" for p in PACKAGES})
        bad[0]=DebEvidence(PACKAGES[0],"1.0","hash",True,"")
        with self.assertRaises(ArtifactError): self.a.validate_debs(bad, {p:"1.0" for p in PACKAGES})
    def test_nas_mount_space_and_manifest_rejected(self):
        for b in (BackupEvidence(False,10,("x",)), BackupEvidence(True,0,("x",)), BackupEvidence(True,10,(),), BackupEvidence(True,10,("x",),full_ct_vzdump_manifest=False)):
            with self.subTest(b=b), self.assertRaises(ArtifactError): self.a.preflight_backup(b)
    def test_backup_permissions_and_other_data_rejected(self):
        with self.assertRaises(ArtifactError): self.a.preflight_backup(BackupEvidence(True,10,("x",),mode=0o644))
        with self.assertRaises(ArtifactError): self.a.preflight_backup(BackupEvidence(True,10,("x",),contains_other_data=True))
    def test_candidate_failure_restores_old_and_data(self):
        t=tx();
        with self.assertRaises(ArtifactError): self.a.rehearse_and_apply(t,candidate_ok=False)
        self.assertEqual(t.state.packages, PACKAGES); self.assertEqual(t.state.appdata,"original")
    def test_rollback_failure_blocks_reinstall_and_enrollment(self):
        t=tx()
        with self.assertRaisesRegex(ArtifactError,"rollback failed"): self.a.rehearse_and_apply(t,rollback_ok=False)
        self.assertEqual(t.state.packages, PACKAGES); self.assertEqual(t.state.appdata,"original")
    def test_identity_app_periphery_health(self):
        for field in ("engine","containerd","app_rrd","periphery"):
            s=RuntimeState(**{field:False})
            self.assertFalse(self.a.health(s))
        t=tx(); result=self.a.rehearse_and_apply(t); self.assertTrue(result["qualified"]); self.assertFalse(result["runtime_installed"])
    def test_backup_integrity_is_not_full_restore(self):
        b=BackupEvidence(True,10,("manifest",),full_ct_vzdump_manifest=True)
        self.a.preflight_backup(b); self.assertFalse(hasattr(b,"restore_tested") and b.restore_tested)

if __name__ == "__main__": unittest.main()
