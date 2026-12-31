"""tools/pak/conflicts.py on made-up container listings (no kit needed).

    py -I tests/test_conflicts.py
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "pak"))
import conflicts as C  # noqa: E402

GD = "Stalker2/Content/GameLite/GameData/"
LISTING = {
    "zzzz_Mine_P.pak": {
        "Stalker2/Content/_Stalker_2/Player/AnimBP_Player.uasset": "AA",
        "Stalker2/Content/_Stalker_2/UI/W_Map.uasset": "11",
        GD + "CoreVariables.cfg": "C1",
        GD + "WeaponData/WeaponGeneralSetupPrototypes/Mine.cfg": "",
    },
    "OtherMod_P.pak": {
        "Stalker2/Content/_Stalker_2/Player/AnimBP_Player.uasset": "BB",
        "Stalker2/Content/_Stalker_2/UI/W_Map.uasset": "11",
        "Stalker2/Content/_Stalker_2/UI/W_Hud.uasset": "22",
        GD + "CoreVariables.cfg": "C2",
        GD + "WeaponData/WeaponGeneralSetupPrototypes/Other.cfg": "",
    },
    "Third_1_P.pak": {
        "Stalker2/Content/_Stalker_2/UI/W_Hud.uasset": "33",
    },
    "__text__": {
        f"zzzz_Mine_P.pak:{GD}WeaponData/WeaponGeneralSetupPrototypes/Mine.cfg":
            "GunAK74_ST : struct.begin {bpatch}\n   Damage = 10\n   Recoil : struct.begin {bpatch}\n      Up = 1\n"
            "   struct.end\nstruct.end\n",
        f"OtherMod_P.pak:{GD}WeaponData/WeaponGeneralSetupPrototypes/Other.cfg":
            "GunAK74_ST : struct.begin {bpatch}\n   Recoil : struct.begin\n      Side = 2\n   struct.end\n"
            "   Weight = 3\nstruct.end\n",
    },
}


class Lister(C.Lister):
    def __init__(self):  # noqa: D401 (no cache file, the listing above)
        self.fixed, self.cache, self.dirty, self.cache_path = LISTING, {}, False, ""


class Conflicts(unittest.TestCase):
    def report(self, only_yours=False):
        mods = C.gather([("yours: Mine", ["x/zzzz_Mine_P.pak"], True),
                         ("installed", ["m/OtherMod_P.pak", "m/Third_1_P.pak"], False)])
        return C.scan(mods, Lister(), only_yours)

    def find(self, rep, what):
        return [c for c in rep["conflicts"] if what in c["what"]]

    def test_priority_and_names(self):
        self.assertEqual(C.priority("x_P.pak"), 103)
        self.assertEqual(C.priority("x_1_P.utoc"), 203)
        self.assertEqual(C.priority("MyModStalker2-Windows-NewContent.pak"), 3)
        self.assertEqual(C.mod_name_of("zzzz_MyMod_P"), "MyMod")
        self.assertEqual(C.mod_name_of("MyModStalker2-Windows-OverrideContent"), "MyMod")

    def test_cfg_targets(self):
        self.assertEqual(C.cfg_target(GD + "CoreVariables.cfg_patch_X"), ("patch", "corevariables.cfg"))
        self.assertEqual(C.cfg_target(GD + "ObjPrototypes/ObjPrototypes.cfg_patch_X.cfg"), ("patch", "objprototypes.cfg"))
        self.assertEqual(C.cfg_target(GD + "A/BPrototypes/Mine.cfg"), ("patch", "a/bprototypes.cfg"))
        self.assertEqual(C.cfg_target(GD + "CoreVariables.cfg"), ("file", "corevariables.cfg"))
        self.assertIsNone(C.cfg_target("Stalker2/Content/X.uasset"))

    def test_asset_conflicts(self):
        rep = self.report()
        anim = self.find(rep, "animbp_player")[0]
        self.assertEqual(anim["verdict"], "risky")  # heavily shared asset
        self.assertEqual(anim["mods"][0]["name"], "Mine")  # in a .pak: zzzz_ ties at 103 and sorts after OtherMod
        self.assertTrue(anim["isYours"])
        self.assertEqual(self.find(rep, "w_map")[0]["verdict"], "same")
        hud = self.find(rep, "w_hud")[0]
        self.assertEqual(hud["verdict"], "wins")
        self.assertEqual(hud["mods"][0]["name"], "Third")  # _1_P beats _P
        self.assertFalse(hud["isYours"])

    def test_cfg_conflicts(self):
        rep = self.report()
        self.assertEqual(self.find(rep, "corevariables.cfg")[0]["kind"], "cfg-file")
        fields = [c["what"] for c in rep["conflicts"] if c["kind"] == "cfg"]
        # Other's Recoil has no {bpatch}: it replaces the node, so it overlaps Mine's Recoil.Up; Damage and Weight don't
        self.assertEqual(len(fields), 1)
        self.assertIn("Recoil", fields[0])

    def scan(self, listing, mods):
        lister = Lister()
        lister.fixed = listing
        return C.scan(C.gather([(n, [f"m/{f}" for f in fs], False) for n, fs in mods.items()]), lister)

    def test_mount_point_and_hashes(self):
        pak = ('LogPakFile: Display: Listing A_P.pak with mount point "../../../Stalker2/Content/GameLite/GameData/"\n'
               'LogPakFile: Display: "ItemPrototypes/A.cfg" offset: 0, size: 10 bytes, sha1: AB12, compression: None.\n')
        self.assertEqual(C.parse_listing(pak), {GD + "ItemPrototypes/A.cfg": "AB12"})
        toc = ('LogIoStore: Display: Mount point ../../../Stalker2/Content/\n'
               'LogIoStore: Display: "../../../Stalker2/Content/UI/W.uasset" offset: 0, size: 5 bytes, hash: cd34, x\n')
        self.assertEqual(C.parse_listing(toc), {"Stalker2/Content/UI/W.uasset": "CD34"})

    def test_ties(self):
        w = {"Stalker2/Content/UI/W.uasset": ""}
        names = lambda ext: [m["name"] for m in self.scan(  # noqa: E731
            {f"A_P.{ext}": w, f"B_P.{ext}": w}, {"x": [f"A_P.{ext}"], "y": [f"B_P.{ext}"]})["conflicts"][0]["mods"]]
        self.assertEqual(names("pak"), ["B", "A"])
        self.assertEqual(names("utoc"), ["A", "B"])
        for mods in ({"x": ["A_P.pak"], "y": ["B_P.utoc"]}, {"y": ["B_P.utoc"], "x": ["A_P.pak"]}):  # one of each kind
            c = self.scan({"A_P.pak": w, "B_P.utoc": w}, mods)["conflicts"][0]
            self.assertEqual((c["verdict"], c["isWinnerKnown"], [m["name"] for m in c["mods"]]), ("tie", False, ["A", "B"]))

    def test_every_patch_file_counts_and_the_cfg_name_decides(self):
        item = GD + "ItemPrototypes/"
        cost = lambda sid: f"{sid} : struct.begin {{bpatch}}\n   Cost = 1\nstruct.end\n"  # noqa: E731
        listing = {"zz_P.pak": {item + "a1.cfg": "", item + "a2.cfg": ""}, "aa_P.pak": {item + "b1.cfg": ""},
                   "__text__": {f"zz_P.pak:{item}a1.cfg": cost("Bread"), f"zz_P.pak:{item}a2.cfg": cost("Vodka"),
                                f"aa_P.pak:{item}b1.cfg": cost("Vodka")}}
        found = self.scan(listing, {"x": ["zz_P.pak"], "y": ["aa_P.pak"]})["conflicts"]
        self.assertEqual([c["what"] for c in found], ["itemprototypes.cfg › Vodka › Cost"])
        self.assertEqual((found[0]["mods"][0]["name"], found[0]["verdict"]), ("aa", "wins"))  # b1.cfg is read after a2.cfg
        e = lambda p: {"inner": GD + p}  # noqa: E731
        self.assertIsNone(C.last_read(e("ItemPrototypes/zzSub/a.cfg"), e("ItemPrototypes/z_x.cfg")))  # not known
        self.assertEqual(C.last_read(e("ItemPrototypes/Sub/a.cfg"), e("ItemPrototypes/z_x.cfg"))["inner"],
                         GD + "ItemPrototypes/z_x.cfg")

    def test_dlc_and_mod_data(self):
        lite = "Stalker2/Content/GameLite/"
        self.assertEqual(C.cfg_target(lite + "DLCGameData/DLC1/ItemPrototypes/X.cfg"),
                         ("patch", "dlcgamedata/dlc1/itemprototypes.cfg"))
        self.assertIsNone(C.cfg_target(lite + "ModGameData/A/readme.txt"))
        own = lite + "ModGameData/A/ItemPrototypes/A.cfg"
        kinds = lambda a, b: [(c["kind"], c["verdict"]) for c in self.scan(  # noqa: E731
            {"A_P.pak": {own: a}, "AddOn_P.pak": {own: b}}, {"x": ["A_P.pak"], "y": ["AddOn_P.pak"]})["conflicts"]]
        self.assertEqual(kinds("11", "22"), [("cfg-file", "risky")])
        self.assertEqual(kinds("11", "11"), [("cfg-file", "same")])
        npc = "Content/GameLite/ModGameData/SpawnActorPrototypes/WorldMap/x.cfg"  # each mod's own, not the same file
        self.assertEqual(self.scan({"A_P.pak": {f"Stalker2/Mods/A/{npc}": "11"}, "B_P.pak": {f"Stalker2/Mods/B/{npc}": "22"}},
                                   {"x": ["A_P.pak"], "y": ["B_P.pak"]})["conflicts"], [])

    def test_only_yours(self):
        rep = self.report(only_yours=True)
        self.assertTrue(all(c["isYours"] for c in rep["conflicts"]))
        self.assertFalse(self.find(rep, "w_hud"))


if __name__ == "__main__":
    unittest.main()
