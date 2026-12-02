"""Synthetic controls: no VM, storage providers or device paths are opened."""
import copy
import hashlib
import struct
import unittest

from scratch_attachment_evidence import CAPACITY, SLOT, assess_attachment, assess_formatted, assess_vmx, descriptor


VPD = "6000c29c0123456789abcdef01234567"
GUID = r"\\?\Volume{55555555-6666-7777-8888-999999999999}" + "\\"
LOCATION = "Integrated : Adapter 0 : Port 2"


def sparse(extra="", *, parent="ffffffff", extent="scratch.vmdk", tail=b""):
    header = struct.pack("<4sIIQQQQ", b"KDMV", 1, 3, CAPACITY // 512, 128, 1, 1).ljust(512, b"\0")
    body = (f'version=1\nparentCID={parent}\ncreateType="monolithicSparse"\n'
            f'RW {CAPACITY//512} SPARSE "{extent}"\nddb.uuid = "{VPD}"\n{extra}').encode("ascii")
    return header + (body + b"\0" + tail).ljust(512, b"\0")


def disk(number, *, boot=False, uid=VPD, location=LOCATION):
    return {"number": number, "size": 64 * 1024**3 if boot else CAPACITY, "bus": "SATA",
            "unique_id": uid, "unique_id_format": "4", "serial": "",
            "pnp_serial": "", "pnp_id": "SCSI\\Disk&Ven_VMware\\" + uid,
            "scsi_port": 0, "scsi_target": 1 if boot else 2, "location": location,
            "partition_style": "GPT" if boot else "RAW", "partitions": 3 if boot else 0,
            "boot": boot, "system": boot, "offline": False, "read_only": False,
            "logical_sector": 512}


def inventory(phase, *disks):
    return {"format": "xavc-scratch-guest-v1", "phase": phase, "nonce": "a"*32,
            "guest_uuid": "22222222-3333-4444-5555-666666666666",
            "disks": list(disks), "network_operational": False, "write_authorized": False}


class ScratchAttachmentTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"format": "xavc-scratch-plan-v1", "state": "unattached-plan",
                     "write_authorized": False, "slot_requested": SLOT, "capacity_bytes": CAPACITY,
                     "nonce": "a"*32, "backing_sha256": "b"*64, "descriptor_sha256": "c"*64,
                     "logical_zero_sha256": "d"*64, "expected_vpd": VPD}
        self.system = disk(0, boot=True, uid="6000c290000000000000000000000001",
                           location="Integrated : Adapter 0 : Port 1")
        self.scratch = disk(1)
        self.before = inventory("baseline", self.system)
        self.after = inventory("attachment", self.system | {"number": 4}, self.scratch)

    def compare(self, changed=None):
        return assess_attachment(self.plan, self.before, self.after if changed is None else changed,
                                 witnessed_location=LOCATION)

    def test_sparse_descriptor_rejects_parent_raw_and_foreign_extents(self):
        self.assertEqual(descriptor(sparse())["expected_vpd"], VPD)
        for malformed in (sparse(parent="00000001"), sparse(extent=r"\\.\PhysicalDrive999"),
                          sparse(f'RDONLY 32 SPARSE "other.vmdk"\n'), sparse('parentFileNameHint = "a.vmdk"\n'),
                          sparse('ddb.rawDevice = "x"\n'), sparse(tail=b"nonzero"), b"short"):
            with self.subTest(malformed=malformed[:20]), self.assertRaises(ValueError):
                descriptor(malformed)

    def test_exact_attached_disk_can_agree_without_becoming_authorized(self):
        result = self.compare()
        self.assertTrue(result["recorded_checks_agree"])
        self.assertEqual(result["disk_number_observed_only"], 1)
        self.assertEqual(result["vpd"], VPD)
        self.assertFalse(result["virtual_backing_attested"])
        self.assertFalse(result["write_authorized"])

    def test_same_capacity_and_number_do_not_identify_the_disk(self):
        for change in ({"unique_id": "6000c29c111111111111111111111111"},
                       {"location": "Integrated : Adapter 0 : Port 3"}, {"bus": "USB"},
                       {"pnp_id": r"USBSTOR\Disk\fixture"}, {"boot": True},
                       {"partition_style": "GPT"}, {"partitions": 1}, {"read_only": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.compare(inventory("attachment", self.system, self.scratch | change))

    def test_refuses_extra_disks_duplicate_slots_or_baseline_drift(self):
        for changed in (inventory("attachment", self.system, self.scratch, disk(2, uid="extra")),
                        inventory("attachment", self.system | {"partitions": 2}, self.scratch),
                        inventory("attachment", self.system | {"location": LOCATION}, self.scratch),
                        inventory("attachment", self.system, self.scratch | {"number": 0}),
                        self.after | {"nonce": "b"*32}, self.after | {"network_operational": True}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.compare(changed)

    def test_formatted_volume_is_joined_by_disk_and_partition_without_write_gate(self):
        after = inventory("formatted", self.system | {"number": 4},
                          self.scratch | {"number": 7, "partition_style": "GPT", "partitions": 2})
        evidence = {"disk_number": 7, "partition_number": 2, "partition_access_paths": [GUID],
                    "guid": GUID, "filesystem": "exFAT", "label": "XAVCLAB",
                    "cluster_bytes": 131072, "serial": "1234abcd"}
        after["volumes"] = [evidence]
        result = assess_formatted(self.plan, self.before, self.after, after, witnessed_location=LOCATION)
        self.assertEqual(result["volume_guid_observed_only"], GUID)
        self.assertEqual(result["volume_serial_observed_only"], "1234abcd")
        self.assertEqual(result["disk_number_at_attachment"], 1)
        self.assertEqual(result["disk_number_observed_only"], 7)
        self.assertFalse(result["remount_attested"])
        self.assertFalse(result["write_authorized"])
        for change in ({"disk_number": 4}, {"cluster_bytes": 4096},
                       {"partition_access_paths": ["Z:\\"]}, {"serial": "00000000"}):
            broken = copy.deepcopy(after)
            broken["volumes"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                assess_formatted(self.plan, self.before, self.after, broken, witnessed_location=LOCATION)
        duplicate = after | {"volumes": [evidence, evidence | {"disk_number": 4}]}
        with self.assertRaisesRegex(ValueError, "exactly one mounted volume"):
            assess_formatted(self.plan, self.before, self.after, duplicate, witnessed_location=LOCATION)

    def test_only_the_exact_vmx_backing_may_change(self):
        backing = r"E:\lab\owned\scratch.vmdk"
        plan = self.plan | {"backing": backing}
        baseline = (b'sata0.present = "TRUE"\nsata0:1.present = "TRUE"\ndisk.enableUUID = "TRUE"\n'
                    b'usb.present = "FALSE"\nusb_xhci.present = "FALSE"\nethernet0.present = "FALSE"\n'
                    b'usb.generic.autoconnect = "FALSE"\nsharedFolder.maxNum = "0"\n'
                    b'isolation.tools.hgfs.disable = "TRUE"\n')
        proposed = baseline + f'sata0:2.present = "TRUE"\nsata0:2.fileName = "{backing}"\n'.encode()
        digest = hashlib.sha256(baseline).hexdigest()
        result = assess_vmx(plan, baseline, proposed, baseline_digest=digest)
        self.assertTrue(result["recorded_checks_agree"])
        self.assertFalse(result["virtual_backing_attested"])
        self.assertFalse(result["write_authorized"])
        for changed in (proposed.replace(b'usb.present = "FALSE"', b'usb.present = "TRUE"'),
                        proposed.replace(b"scratch.vmdk", b"system.vmdk"),
                        proposed + b'sata0:3.present = "TRUE"\n',
                        proposed + b'SATA0:2.PRESENT = "TRUE"\n'):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                assess_vmx(plan, baseline, changed, baseline_digest=digest)
        with self.assertRaisesRegex(ValueError, "independent digest"):
            assess_vmx(plan, baseline, proposed, baseline_digest="0"*64)
        for unsafe in (b'ethernet1.present = "TRUE"\n', b'ehci.present = "TRUE"\n',
                       b'scsi0:0.present = "TRUE"\n', b'serial0.present = "TRUE"\n'):
            with self.subTest(unsafe=unsafe), self.assertRaisesRegex(ValueError, "another enabled"):
                assess_vmx(plan, baseline + unsafe, proposed + unsafe,
                           baseline_digest=hashlib.sha256(baseline + unsafe).hexdigest())
        for alias in (r"E:\lab\..\scratch.vmdk", r"E:\lab/owned\scratch.vmdk",
                      r"E:\LAB~1\owned\scratch.vmdk", r"E:\lab.\scratch.vmdk"):
            with self.subTest(alias=alias), self.assertRaisesRegex(ValueError, "exact recorded local"):
                assess_vmx(plan | {"backing": alias}, baseline, proposed, baseline_digest=digest)
