"""Rule tests. Run without Unreal: python -m unittest"""
import unittest
import foliage_audit as fa

MESH = dict(nanite=True, shape="VOXELIZE", masked=True)
MAT = dict(name="MI_Leaves", orphan=False, blend="BLEND_MASKED", two_sided=True, shading="MSM_TWO_SIDED_FOLIAGE", wpo=True, max_wpo=50.0)
TEX = dict(name="T_Leaf_BC", srgb=True, compression="TC_DEFAULT", opacity=True, coverage=True)


class Rules(unittest.TestCase):
    def levels(self, check, good, **change):
        return [level for level, _ in check({**good, **change})]

    def test_good_assets_are_clean(self):
        for check, good in ((fa.check_mesh, MESH), (fa.check_material, MAT), (fa.check_texture, TEX)):
            self.assertEqual(check(good), [])

    def test_mesh(self):
        self.assertEqual(self.levels(fa.check_mesh, MESH, shape="NONE"), ["WARN"])
        self.assertEqual(self.levels(fa.check_mesh, MESH, shape="NONE", masked=False), [])
        self.assertEqual(self.levels(fa.check_mesh, MESH, nanite=False), ["INFO"])
        self.assertEqual(self.levels(fa.check_mesh, MESH, nanite=None), ["SKIP"])

    def test_material(self):
        self.assertEqual(self.levels(fa.check_material, MAT, two_sided=False), ["INFO"])
        self.assertEqual(self.levels(fa.check_material, MAT, two_sided=False, name="MI_Trunk"), [])
        self.assertEqual(self.levels(fa.check_material, MAT, orphan=True, blend=None), ["WARN"])
        self.assertEqual(self.levels(fa.check_material, MAT, blend="BLEND_OPAQUE", two_sided=False), [])
        self.assertEqual(self.levels(fa.check_material, MAT, shading="MSM_DEFAULT_LIT"), ["INFO"])
        self.assertEqual(self.levels(fa.check_material, MAT, max_wpo=0.0), ["INFO"])
        self.assertEqual(self.levels(fa.check_material, MAT, max_wpo=0.0, wpo=False), [])
        self.assertEqual(self.levels(fa.check_material, MAT, wpo=None), ["SKIP"])

    def test_texture(self):
        self.assertEqual(self.levels(fa.check_texture, TEX, coverage=False), ["WARN"])
        self.assertEqual(self.levels(fa.check_texture, TEX, name="T_Bark_ORM", opacity=False), ["WARN"])
        self.assertEqual(self.levels(fa.check_texture, TEX, name="T_Bark_N", opacity=False), ["WARN", "WARN"])
        self.assertEqual(self.levels(fa.check_texture, TEX, name="T_Bark_N", opacity=False, srgb=False,
                                     compression="TC_NORMALMAP"), [])

    def test_report_groups_same_finding(self):
        text = fa.report("/Game/T", 2, [("/Game/T/A.A", "WARN", "bad"), ("/Game/T/B.B", "WARN", "bad")])
        self.assertIn("2 meshes, 2 warnings", text)
        self.assertEqual(text.count("bad"), 1)


if __name__ == "__main__":
    unittest.main()
